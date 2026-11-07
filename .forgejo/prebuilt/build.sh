#!/usr/bin/env bash
# Build a release-style prebuilt tree for tizi (comma 3X, AGNOS) on a native
# linux arm64 Forgejo runner, run the branch's Rivian/safety/longitudinal tests,
# and push it to <branch>-prebuilt.
#
# The build runs in the branch's own AGNOS system image (extracted from the
# image listed in its agnos.json) under proot, with the checkout bound at
# /data/openpilot, so compilers, libraries and baked-in paths match the device.
# The flow follows the branch's release build_release.sh: copy release files,
# commit, scons, strip, restore third_party, touch prebuilt, amend.
#
# Env: BRANCH, SHA, REPO_URL (clone/push URL with credentials),
#      GH_PUSH_URL (optional; GitHub URL with credentials for <branch>-prebuilt),
#      PUBLISH (default 1; 0 = build, test and verify only, as for pull requests)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE=${PREBUILT_CACHE:-$HOME/cache}
WORK=${PREBUILT_WORK:-$HOME/work-prebuilt-${BRANCH//\//_}}
JOBS=$(nproc)
# Two branches share the runner's ~55 GB disk; Ryan asked to keep the scons
# caches to ~10 GB total, so each layout gets half.
SCONS_CACHE_MAX=$((5 * 1024 * 1024 * 1024))
PREBUILT_BRANCH="$BRANCH-prebuilt"

PROOT_URL=https://dl-cdn.alpinelinux.org/alpine/v3.24/community/aarch64/proot-static-5.4.0-r2.apk
PROOT_SHA256=05e07c2dca260a720b3c191bb1c85c80126bb28991ba9060115bf19c8ba0a9a0
GIT_LFS_URL=https://github.com/git-lfs/git-lfs/releases/download/v3.8.1/git-lfs-linux-arm64-v3.8.1.tar.gz
GIT_LFS_SHA256=67895dd77b63329796bc5efdd47b57f218e1f7b98717ebaf936a8238dbcaec0f

log() { echo "[prebuilt T=${SECONDS}s] $*"; }
die() { echo "::error::$*" >&2; exit 1; }

fetch_verified() {  # url sha256 dest
  if [ -f "$3" ] && echo "$2  $3" | sha256sum -c --status; then return; fi
  curl -fsSL --retry 3 -o "$3.tmp" "$1"
  echo "$2  $3.tmp" | sha256sum -c --quiet || die "sha256 mismatch for $1"
  mv "$3.tmp" "$3"
}

rm -rf "$WORK"
mkdir -p "$CACHE/bin" "$CACHE/agnos" "$CACHE/models" "$CACHE/scons" "$WORK/tmp"
SRC=$WORK/src OUT=$WORK/openpilot

# *** tools ***
if ! echo "$PROOT_SHA256  $CACHE/bin/proot" | sha256sum -c --status 2>/dev/null; then
  # Ubuntu 24.04's proot 5.1 segfaults on arm64 hosts; 5.4 works.
  curl -fsSL -o "$WORK/proot.apk" "$PROOT_URL"
  tar -xzf "$WORK/proot.apk" -C "$WORK" usr/bin/proot.static 2>/dev/null
  echo "$PROOT_SHA256  $WORK/usr/bin/proot.static" | sha256sum -c --quiet || die "proot sha256 mismatch"
  install -m755 "$WORK/usr/bin/proot.static" "$CACHE/bin/proot"
fi
if [ ! -x "$CACHE/bin/git-lfs" ]; then
  fetch_verified "$GIT_LFS_URL" "$GIT_LFS_SHA256" "$WORK/git-lfs.tgz"
  tar -xzf "$WORK/git-lfs.tgz" -C "$WORK"
  install -m755 "$WORK"/git-lfs-*/git-lfs "$CACHE/bin/git-lfs"
fi
export PATH="$CACHE/bin:$PATH"

# *** source checkout (submodules + LFS) ***
log "checking out $BRANCH@$SHA"
git init -q "$SRC"
git -C "$SRC" fetch -q --depth 1 "$REPO_URL" "$SHA" 2>/dev/null || git -C "$SRC" fetch -q --depth 20 "$REPO_URL" "refs/heads/$BRANCH"
git -C "$SRC" checkout -q "$SHA"
git -C "$SRC" submodule update -q --init --recursive --depth 1 --jobs 4
git -C "$SRC" lfs install --local >/dev/null
# The big (chestnut) model is excluded from releases unless INCLUDE_BIG_MODEL
# (release_files.py drops openpilot/selfdrive/modeld/models/big_*). Other big_*
# files, e.g. xnor's modeld_v2 warps, ship.
git -C "$SRC" lfs pull --exclude='*big_driving_supercombo*,openpilot/selfdrive/modeld/models/big_*'
git -C "$SRC" submodule foreach -q --recursive 'git lfs install --local >/dev/null && git lfs pull'

if [ -f "$SRC/tools/release/release_files.py" ]; then
  LAYOUT=sunnypilot   # yeet-angle: tree under openpilot/, opendbc in-tree
else
  LAYOUT=openpilot    # yeetfollow: classic layout
fi
log "layout: $LAYOUT"

# *** models ***
# tinygrad QCOM model compiles need the device GPU (/dev/kgsl-3d0). Use the
# upstream artifact built from byte-identical inputs instead; refuse to build
# if any compile input differs from the pinned upstream build.
MODELS_ENV=$(python3 "$HERE/models.py" "$LAYOUT" "$SRC" "$CACHE/models" /data/models /data/openpilot)

# *** AGNOS rootfs ***
extract_agnos() {  # url sha256 -> prints rootfs path
  local root=$CACHE/agnos/root-$2
  if [ ! -f "$root/.complete" ]; then
    log "extracting AGNOS system image $2" >&2
    rm -rf "$root" "$CACHE/agnos/system.img"
    curl -fsSL --retry 3 "$1" | xz -dc -T0 | python3 "$HERE/simg2img.py" - "$CACHE/agnos/system.img"
    echo "$2  $CACHE/agnos/system.img" | sha256sum -c --quiet || die "AGNOS system image hash mismatch"
    mkdir -p "$root"
    /usr/sbin/debugfs -R "rdump / $root" "$CACHE/agnos/system.img" >/dev/null 2>&1 || true
    rm -f "$CACHE/agnos/system.img"
    [ -x "$root/usr/local/venv/bin/python3" ] || die "AGNOS rootfs extraction failed"
  fi
  touch "$root/.complete"
  echo "$root"
}
for AGNOS_JSON in system/hardware/tici/agnos.json openpilot/common/hardware/comma/agnos.json; do
  [ -f "$SRC/$AGNOS_JSON" ] && break
done
read -r SYS_URL SYS_HASH < <(python3 -c 'import json,sys; p=[p for p in json.load(open(sys.argv[1])) if p["name"]=="system"][0]; print(p["url"], p["hash_raw"])' "$SRC/$AGNOS_JSON")
ROOT=$(extract_agnos "$SYS_URL" "$SYS_HASH")
# Older AGNOS the bundled updater must run on (automotive/openpilot#6): it is
# started by the *current* OS's python, before the update is installed.
OLD_AGNOS_ROOTS=()
if [ $LAYOUT = sunnypilot ]; then
  # 11.13 (f3c142702), what the comma 3X was on when #6 was found
  OLD_AGNOS_ROOTS+=("$(extract_agnos https://commadist.azureedge.net/agnosupdate/system-02a6f40cc305faf703ab8f993a49d720043e4df1c0787d60dcf87eedb9f2ffde.img.xz \
    02a6f40cc305faf703ab8f993a49d720043e4df1c0787d60dcf87eedb9f2ffde)")
  # 19.7 (yeet-angle), what the comma runs before switching to a 19.9 branch
  AGNOS_19_7=3c271e2b3d20d2f0a8bf6555a1319f3efb12845490967d6151195174a01e912f
  if [ "$SYS_HASH" != $AGNOS_19_7 ]; then
    OLD_AGNOS_ROOTS+=("$(extract_agnos https://commadist.azureedge.net/agnosupdate/system-$AGNOS_19_7.img.xz $AGNOS_19_7)")
  fi
fi
# drop rootfs images no branch has used for two weeks
find "$CACHE/agnos" -maxdepth 1 -name 'root-*' ! -newermt '-14 days' -exec rm -rf {} +
log "AGNOS $(cat "$ROOT/VERSION")"

printf 'comma tizi\0' > "$WORK/dt_model"
# msgq's SConscript picks the VisionBuf allocator by probing the build host:
# File('/dev/ion').exists() -> visionbuf_ion.cc, else the /dev/shm one. The
# runner has no /dev/ion, and the AGNOS camera driver can't import shm fds
# (automotive/openpilot#7), so make the build see the device's /dev/ion.
: > "$WORK/dev_ion"
mkdir -p "$CACHE/scons/$LAYOUT"
run() {  # cmd [extra proot args]
  local cmd=$1; shift
  proot -0 -r "$ROOT" -b /proc -b /dev -b /sys "$@" \
    -b "$WORK/dt_model:/sys/firmware/devicetree/base/model" \
    -b "$OUT:/data/openpilot" -b "$CACHE/scons/$LAYOUT:/data/scons_cache" \
    -b "$CACHE/models:/data/models" -b "$HERE:/ci" -b "$WORK/tmp:/tmp" \
    -w /data/openpilot \
    /usr/bin/env -i HOME=/tmp TERM=dumb CI=1 LANG=C.UTF-8 \
      PATH=/usr/local/venv/bin:/usr/local/bin:/usr/bin:/bin \
      PYTHONPATH="$PYTHONPATH_IN" PREBUILT_MODELS="$MODELS_ENV" \
      /bin/bash -euo pipefail -c "$cmd"
}
# Tests run as on a PC (comma CI does the same): hide the AGNOS/TICI markers so
# they don't try to drive device hardware. The build itself sees the device.
run_pc() { run "$1" -b /dev/null:/TICI -b /dev/null:/AGNOS; }

# *** release tree ***
log "copying release files"
mkdir -p "$OUT"
cd "$SRC"
if [ $LAYOUT = openpilot ]; then
  ./release/release_files.py | grep -v '^\.forgejo/' | xargs -d '\n' cp -pR --parents -t "$OUT" --
  rm -f "$OUT/panda/board/obj/panda.bin.signed" "$OUT/panda/board/obj/panda_h7.bin.signed"
  VERSION=$(awk -F'["-]' '/COMMA_VERSION/{print $2}' common/version.h)
  PYTHONPATH_IN=/data/openpilot
  SCONS_ARGS=--minimal
else
  ./tools/release/release_files.py | python3 -c 'import sys; sys.stdout.buffer.write(b"\0".join(p for p in sys.stdin.buffer.read().split(b"\0") if p and not p.startswith(b".forgejo/")))' \
    | xargs -0 cp -pR --parents -t "$OUT" --
  VERSION=$(awk -F'["-]' '/SUNNYPILOT_VERSION/{print $2}' openpilot/sunnypilot/common/version.h)
  PYTHONPATH_IN=/data/openpilot:/data/openpilot/msgq_repo:/data/openpilot/opendbc_repo:/data/openpilot/rednose_repo:/data/openpilot/teleoprtc_repo:/data/openpilot/tinygrad_repo
  SCONS_ARGS=
fi
cd "$OUT"

# *** AGNOS updater ***
# The updater zipapp is an upstream LFS blob whose wifi_manager imports jeepney,
# which older AGNOS pythons lack (automotive/openpilot#6). Vendor it, then run
# the zipapp's imports under each older AGNOS's own python, as the device does.
if [ $LAYOUT = sunnypilot ]; then
  UPDATER=openpilot/common/hardware/comma/updater
  head -c2 "$UPDATER" | grep -q '#!' || die "$UPDATER is not a zipapp (LFS pointer?)"
  cp "$UPDATER" "$WORK/tmp/updater.upstream"
  python3 -I "$HERE/updater.py" vendor "$UPDATER" "$SRC/uv.lock" jeepney
  for OLD_ROOT in "${OLD_AGNOS_ROOTS[@]}"; do
    log "checking $UPDATER imports on AGNOS $(cat "$OLD_ROOT/VERSION")"
    if ROOT=$OLD_ROOT run "python3 -I /ci/updater.py check /tmp/updater.upstream" >/dev/null 2>&1; then
      log "note: upstream $UPDATER no longer needs vendoring on AGNOS $(cat "$OLD_ROOT/VERSION")"
    fi
    ROOT=$OLD_ROOT run "python3 -I /ci/updater.py check /data/openpilot/$UPDATER" \
      || die "$UPDATER does not import on AGNOS $(cat "$OLD_ROOT/VERSION")"
  done
  rm -f "$WORK/tmp/updater.upstream"
fi

export GIT_AUTHOR_NAME="Ryan Huber" GIT_AUTHOR_EMAIL="rhuber@gmail.com"
export GIT_COMMITTER_NAME="Ryan Huber" GIT_COMMITTER_EMAIL="rhuber@gmail.com"
git init -q -b "$PREBUILT_BRANCH"
git -c core.compression=0 add -f .
git -c core.compression=0 commit -q -m "openpilot v$VERSION release"

# *** build ***
log "scons build ($SCONS_ARGS)"
run "scons -j$JOBS $SCONS_ARGS --site-dir=/ci/site_scons cache_dir=/data/scons_cache" -b "$WORK/dev_ion:/dev/ion"
# no release signing cert in CI: same as build_release.sh with PANDA_DEBUG_BUILD
run "scons -j$JOBS $SCONS_ARGS --site-dir=/ci/site_scons cache_dir=/data/scons_cache panda/" -b "$WORK/dev_ion:/dev/ion"
log "build done"

# *** tests (in the built tree, before stripping) ***
log "running tests"
if [ $LAYOUT = openpilot ]; then
  # same flags as opendbc's libsafety SConscript (only built in non --minimal builds)
  LIBSAFETY=opendbc_repo/opendbc/safety/tests/libsafety
  run "cd $LIBSAFETY && gcc -Wall -Wextra -Werror -nostdlib -fno-builtin -std=gnu11 -Wfatal-errors \
    -Wno-pointer-to-int-cast -I. -I../../board/ -I../../ -fPIC -shared safety.c -o libsafety.so"
  run_pc "pytest -n $JOBS -p no:cacheprovider \
    opendbc_repo/opendbc/car/rivian/tests \
    opendbc_repo/opendbc/safety/tests/test_rivian.py \
    selfdrive/car/tests/test_cruise_speed.py \
    selfdrive/controls/tests/test_following_distance.py \
    selfdrive/controls/tests/test_longcontrol.py \
    selfdrive/test/longitudinal_maneuvers/test_longitudinal.py"
  rm -f $LIBSAFETY/libsafety.so
elif [[ $BRANCH == xnor-* ]]; then
  # stock xnor: none of Ryan's customizations or their tests, xnor's own Rivian tests instead
  run_pc "python3 tools/test_runner.py -j$JOBS \
    opendbc_repo/opendbc/car/rivian/tests \
    opendbc_repo/opendbc/safety/tests/test_rivian.py \
    openpilot/selfdrive/car/tests/test_cruise_speed.py \
    openpilot/selfdrive/controls/tests/test_following_distance.py \
    openpilot/selfdrive/controls/tests/test_longcontrol.py \
    openpilot/selfdrive/controls/tests/test_offtrack.py \
    openpilot/selfdrive/test/longitudinal_maneuvers/test_longitudinal.py \
    openpilot/sunnypilot/mads/tests/test_rivian_geometry.py \
    openpilot/sunnypilot/selfdrive/car/tests/test_custom_cruise.py \
    openpilot/sunnypilot/selfdrive/controls/lib/tests/test_offtrack.py"
else
  run_pc "python3 tools/test_runner.py -j$JOBS \
    opendbc_repo/opendbc/car/rivian/tests \
    opendbc_repo/opendbc/safety/tests/test_rivian.py \
    openpilot/selfdrive/car/tests/test_cruise_speed.py \
    openpilot/selfdrive/car/tests/test_rivian_cruise_speed.py \
    openpilot/selfdrive/controls/tests/test_follow_levels.py \
    openpilot/selfdrive/controls/tests/test_following_distance.py \
    openpilot/selfdrive/controls/tests/test_hard_brake_parity.py \
    openpilot/selfdrive/controls/tests/test_longcontrol.py \
    openpilot/selfdrive/controls/tests/test_ryan_customizations.py \
    openpilot/selfdrive/controls/tests/test_rivian_angle_kit.py \
    openpilot/selfdrive/test/longitudinal_maneuvers/test_longitudinal.py \
    openpilot/sunnypilot/selfdrive/car/tests/test_custom_cruise.py"
fi
if [ -f openpilot/selfdrive/test/longitudinal_maneuvers/tune_report.py ]; then
  # yeet-angle-tune: log the aggressive closing / pull-away scenario metrics
  run_pc "python3 openpilot/selfdrive/test/longitudinal_maneuvers/tune_report.py"
fi
log "tests passed"

# *** strip, as the branch's build_release.sh does ***
find . -name '*.a' -delete
find . -name '*.o' -delete
find . -name '*.os' -delete
find . -name '*.pyc' -delete
find . -name '__pycache__' -prune -exec rm -rf {} +
if [ $LAYOUT = openpilot ]; then
  find . -name 'moc_*' -delete
  rm -rf .sconsign.dblite Jenkinsfile release/
  rm -f selfdrive/modeld/models/driving_vision.onnx selfdrive/modeld/models/driving_policy.onnx
  rm -f sunnypilot/modeld*/models/supercombo.onnx
  find third_party/ -name '*x86*' -exec rm -r {} +
  find third_party/ -name '*Darwin*' -exec rm -r {} +
  git checkout third_party/
else
  rm -rf .sconsign.dblite Jenkinsfile tools/release/
  rm -f openpilot/selfdrive/modeld/models/*.onnx*
  rm -f openpilot/sunnypilot/modeld*/models/*.onnx*
  find openpilot/third_party/ -name '*x86*' -exec rm -r {} +
  find openpilot/third_party/ -name '*Darwin*' -exec rm -r {} +
  git checkout openpilot/third_party/
fi
touch prebuilt
git -c core.compression=0 add -f .
git -c core.compression=0 commit -q --amend -m "openpilot v$VERSION prebuilt for tizi

Built from $BRANCH $SHA by Forgejo CI on AGNOS $(cat "$ROOT/VERSION")."

# *** verify the tree is a usable prebuilt ***
python3 "$HERE/verify_tree.py" "$LAYOUT" "$OUT" "$MODELS_ENV" "$ROOT"

# *** publish ***
if [ "${PUBLISH:-1}" = 0 ]; then
  log "PUBLISH=0: not pushing $PREBUILT_BRANCH"
else
  log "pushing $PREBUILT_BRANCH"
  git -c http.postBuffer=1048576000 -c pack.window=0 -c pack.depth=0 -c pack.compression=0 \
    push -q -f "$REPO_URL" "HEAD:refs/heads/$PREBUILT_BRANCH"
  if [ -n "${GH_PUSH_URL:-}" ]; then
    git -c http.postBuffer=1048576000 push -q -f "$GH_PUSH_URL" "HEAD:refs/heads/$PREBUILT_BRANCH"
    log "pushed $PREBUILT_BRANCH to GitHub"
  else
    echo "::warning::no GH_PREBUILT_TOKEN repo secret; $PREBUILT_BRANCH was not pushed to GitHub rawdigits/openpilot"
  fi
fi
echo "prebuilt commit: $(git rev-parse HEAD)"

# *** bound the caches ***
python3 - "$CACHE/scons/$LAYOUT" "$SCONS_CACHE_MAX" <<'EOF'
import os, sys
root, limit = sys.argv[1], int(sys.argv[2])
files = sorted((os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs), key=os.path.getmtime)
size = sum(os.path.getsize(f) for f in files)
for f in files:
  if size <= limit:
    break
  size -= os.path.getsize(f)
  os.unlink(f)
print(f"scons cache {root}: {size / 1e9:.2f} GB")
EOF
cd /
rm -rf "$WORK"
log "done"
