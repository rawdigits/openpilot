#!/usr/bin/env python3
"""Check that a stripped release tree is a usable tizi prebuilt.

usage: verify_tree.py LAYOUT TREE PREBUILT_MODELS_JSON AGNOS_ROOT
"""
import json
import os
import subprocess
import sys

# Outputs the device would otherwise build on boot; missing any of them means
# launch_chffrplus.sh would start manager against an incomplete tree.
REQUIRED = {
  "openpilot": [
    "common/params_pyx.so",
    "msgq_repo/msgq/ipc_pyx.so",
    "msgq_repo/msgq/visionipc/visionipc_pyx.so",
    "opendbc_repo/opendbc/can/libdbc.so",
    "selfdrive/controls/lib/longitudinal_mpc_lib/c_generated_code/acados_ocp_solver_pyx.so",
    "selfdrive/controls/lib/lateral_mpc_lib/c_generated_code/acados_ocp_solver_pyx.so",
    "selfdrive/modeld/models/commonmodel_pyx.so",
    "selfdrive/pandad/pandad",
    "selfdrive/ui/ui",
    "system/camerad/camerad",
    "system/loggerd/loggerd",
    "system/loggerd/encoderd",
    "panda/board/obj/panda_h7.bin.signed",
  ],
  "sunnypilot": [
    "openpilot/selfdrive/controls/lib/longitudinal_mpc_lib/c_generated_code/acados_ocp_solver_pyx.so",
    "openpilot/selfdrive/pandad/pandad",
    "openpilot/system/camerad/camerad",
    "openpilot/system/loggerd/loggerd",
    "openpilot/system/loggerd/encoderd",
    "panda/board/obj/panda_h7.bin.signed",
  ],
}


LFS_POINTER = b"version https://git-lfs.github.com/spec/v1\n"

# VisionBuf allocators in msgq; their marker strings end up in every binary
# that links visionipc (camerad, encoderd, visionipc_pyx.so, ...).
VISIONBUF_ALLOCATE = b"_ZN9VisionBuf8allocateEm"
ION_MARKERS = (b"/dev/ion", b"IonFileHandle")
SHM_MARKER = b"/dev/shm/msgq_visionbuf"


def check_visionbuf(elf, agnos_root):
  """The camera/ISP driver on AGNOS only maps ion buffers (CAM_REQ_MGR_MAP_BUF
  imports the fd as ion). A visionipc built with the /dev/shm allocator makes
  camerad abort in config_ife (automotive/openpilot#7)."""
  if not os.path.isfile(os.path.join(agnos_root, "usr/include/linux/ion.h")):
    return [f"AGNOS {agnos_root} has no linux/ion.h; recheck which VisionBuf allocator it needs"]
  errors, users = [], []
  for f in elf:
    with open(f, "rb") as fh:
      data = fh.read()
    if VISIONBUF_ALLOCATE not in data:
      continue
    users.append(f)
    if SHM_MARKER in data or not all(m in data for m in ION_MARKERS):
      errors.append(f"{f} uses the /dev/shm VisionBuf allocator, AGNOS needs ion (visionbuf_ion.cc)")
  if not any(u.endswith("system/camerad/camerad") for u in users):
    errors.append("camerad not found among VisionBuf users")
  print(f"VisionBuf ion allocator: {len(users) - len(errors)}/{len(users)} binaries ({', '.join(users)})")
  return errors


def main():
  layout, tree, models = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
  agnos_root = os.path.abspath(sys.argv[4])
  os.chdir(tree)
  errors = []
  if not os.path.isfile("prebuilt"):
    errors.append("prebuilt marker missing")
  errors += [f"missing {p}" for p in REQUIRED[layout] if not os.path.exists(p)]
  for target, spec in models.items():
    rel = os.path.relpath(target, "/data/openpilot")
    present = os.path.exists(rel) or os.path.exists(rel + ".chunkmanifest")
    if (spec["src"] is not None or spec.get("cpu")) and not present:
      errors.append(f"missing model {rel}")
  for d, _, fs in os.walk("."):
    if d.startswith(("./third_party", "./openpilot/third_party", "./.git")):
      continue
    errors += [f"unstripped {d}/{f}" for f in fs if f.endswith((".o", ".os", ".a", ".pyc"))]
  if subprocess.check_output(["git", "status", "--porcelain"], text=True).strip():
    errors.append("tree has uncommitted changes")

  files = subprocess.check_output(["git", "ls-files"], text=True).splitlines()
  for f in files:
    if os.path.isfile(f) and not os.path.islink(f) and os.path.getsize(f) < 1024:
      with open(f, "rb") as fh:
        if fh.read(len(LFS_POINTER)) == LFS_POINTER:
          errors.append(f"{f} is an LFS pointer, not the file (LFS pull skipped it?)")
  so = [f for f in files if f.endswith(".so") and "third_party" not in f]
  elf = []
  for f in files:
    if os.path.isfile(f) and not os.path.islink(f) and os.access(f, os.X_OK):
      with open(f, "rb") as fh:
        if fh.read(4) == b"\x7fELF":
          elf.append(f)
  print(f"prebuilt tree: {len(files)} files, {len(so)} compiled .so, {len(elf)} ELF executables/libs")
  errors += check_visionbuf(elf, agnos_root)
  if errors:
    sys.exit("::error::prebuilt tree check failed:\n  " + "\n  ".join(errors))


if __name__ == "__main__":
  main()
