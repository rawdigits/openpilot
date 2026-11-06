#!/usr/bin/env python3
"""Resolve tizi tinygrad model artifacts for the CI prebuilt build.

The QCOM backend compiles models by running them on the comma device's Adreno
GPU (/dev/kgsl-3d0), so they cannot be compiled on an arm64 build host. Each
pinned UPSTREAM entry is a device build from the same compile inputs (the
branch's SConscript, ONNX, tinygrad trees and compile scripts, compared as git
object ids). If every input still matches, its sha256-verified artifacts are
installed in place of the compile step; otherwise the build fails and the pin
must be updated to an upstream build of the new inputs.

usage: models.py LAYOUT SRC CACHE_DIR GUEST_CACHE_DIR GUEST_ROOT
prints the PREBUILT_MODELS JSON consumed by site_scons/site_init.py

The pin whose inputs all match the checkout is used; a layout can have several
(yeet-angle and stock xnor rx-master are both the sunnypilot layout).
"""
import hashlib
import json
import os
import subprocess
import sys
import urllib.parse

COMMA_NIGHTLY = "https://raw.githubusercontent.com/commaai/openpilot/fe9b424f955b34fe5b0d53e6698f2c9e1a12f0f5/selfdrive/modeld/models"
SP_HF = "https://huggingface.co/datasets/sunnypilot/sunnypilot_models_v1/resolve/main/models/defaults"
SP_DM = SP_HF + "/dm/" + urllib.parse.quote("model-dmonitoring_model-(September-14,-2026)-a5f44653-93")
SP_SMALL = SP_HF + "/small/model-CD210-a5f44653-92"
XNOR_DM = SP_HF + "/dm/" + urllib.parse.quote("model-dmonitoring_model-(October-21,-2026)-1aa3a430-122")
XNOR_SMALL = SP_HF + "/small/model-CD210-1aa3a430-121"
XNOR_RX_DEV = "https://raw.githubusercontent.com/xnor-tech/openpilot/77452d63355f31c8f241d556495217d88e21a519/openpilot/selfdrive/modeld/models"

UPSTREAM = {
  # yeetfollow: comma nightly fe9b424f (2025-04-17, AGNOS 11.13) built with the
  # same tinygrad, compile3.py, SConscript and models.
  "yeetfollow": {
    "layout": "openpilot",
    "inputs": {
      "selfdrive/modeld/SConscript": "cecebfa18b2ca0840d9593e34a50b88990d0b584",
      "sunnypilot/modeld_v2/SConscript": "1a173dcdebd137d245eaa17e7e923e23ac19c9a9",
      "selfdrive/modeld/models/driving_vision.onnx": "aee6d8f1bf39506248799e149ddf8ea54f89de2b",
      "selfdrive/modeld/models/driving_policy.onnx": "3601bbb5dac6f06d7c38f9cdf263e4d9732b07fb",
      "selfdrive/modeld/models/dmonitoring_model.onnx": "dcc727510e3f08d7271bc5f0f35e07d016f0c6b5",
      "sunnypilot/modeld_v2/models/dmonitoring_model.onnx": "dcc727510e3f08d7271bc5f0f35e07d016f0c6b5",
      "tinygrad_repo:tinygrad": "1f79cc496f2073f3751d8c571f9a1e2b3c98e282",
      "tinygrad_repo:extra": "89543089fd156ea890e08ae23800e0daedae33af",
      "tinygrad_repo:examples/openpilot": "0b85479e6adb915cf6715c3e7809e06f4f026074",
    },
    "targets": {
      "selfdrive/modeld/models/driving_vision_tinygrad.pkl":
        (f"{COMMA_NIGHTLY}/driving_vision_tinygrad.pkl", "ec39403735914762c883dde085264d002e4f150b92c68377383408a2c27e4c07"),
      "selfdrive/modeld/models/driving_policy_tinygrad.pkl":
        (f"{COMMA_NIGHTLY}/driving_policy_tinygrad.pkl", "791fb3438e5043ffa65970a2b1ac6459db1b3f0602b192a7c7f5de55cc32b345"),
      "selfdrive/modeld/models/dmonitoring_model_tinygrad.pkl":
        (f"{COMMA_NIGHTLY}/dmonitoring_model_tinygrad.pkl", "37673a3a99874d2b14460f3a82a22a005da227656b28213fcb452799e6c4f4fd"),
      # same ONNX and compile command as the stock DM model above
      "sunnypilot/modeld_v2/models/dmonitoring_model_tinygrad.pkl":
        (f"{COMMA_NIGHTLY}/dmonitoring_model_tinygrad.pkl", "37673a3a99874d2b14460f3a82a22a005da227656b28213fcb452799e6c4f4fd"),
      # Only used when a tinygrad model bundle is selected; those are
      # downloaded by the models manager, so the default build does not ship it.
      "sunnypilot/modeld_v2/models/supercombo_tinygrad.pkl": None,
    },
    "chunked": False,
  },
  # yeet-angle: sunnypilot a5f44653 device builds published to HuggingFace,
  # which is what sunnypilot's own prebuilt workflow ships for these inputs.
  # Its driving model is compiled for both comma cameras (1928x1208 and
  # 1344x760); an on-device scons build on tizi compiles only 1928x1208.
  "yeet-angle": {
    "layout": "sunnypilot",
    "inputs": {
      "openpilot/selfdrive/modeld/SConscript": "d19afd21dd0e6193b8ea67ab8a5f3c0caddfaea6",
      "openpilot/selfdrive/modeld/compile_modeld.py": "d851c3cc86cc11f57299dd2e1f786fed136360ba",
      "openpilot/selfdrive/modeld/compile_dm_warp.py": "16e0d39fbb57802b2768c7f9f498cb7c3298fb61",
      "openpilot/selfdrive/modeld/get_model_metadata.py": "e4c173957a7cf2f92bd8f58f95ac4e8badb3614c",
      "openpilot/selfdrive/modeld/helpers.py": "23eb6cbd21fd21baecb98ef4db2c095ac51e4dcf",
      "openpilot/selfdrive/modeld/constants.py": "0fb09262d0192ee6ae38c2c7e94af052fea3c6a3",
      "openpilot/common/file_chunker.py": "2d080c3fff54970ad251c3d6a05a44ed00c59901",
      "openpilot/common/transformations/model.py": "ea1dff30e8fc4eabd5be0faf5822bb1279e88277",
      "openpilot/common/transformations/camera.py": "17ac226cdbc6277217fecb5ddb9a87502ad4b76b",
      "openpilot/system/camerad/cameras/nv12_info.py": "abd734ba50f38a69a3209f1da7478d1384a1dfd2",
      "openpilot/common/hardware/hw.py": "245856fa16707b158e4073654d9aa5de642a0cd3",
      "openpilot/selfdrive/modeld/models/driving_supercombo.onnx": "f0672eab48566d395e49407293579b817f3e9d22",
      "openpilot/selfdrive/modeld/models/dmonitoring_model.onnx": "1e592e219274d418c4125e4fe98f69750dd79ef4",
      "tinygrad_repo": "f6fc4e3f2c3db5fae1e19cbfbc3ad9fc579a12ae",
    },
    "targets": {
      "openpilot/selfdrive/modeld/models/driving_tinygrad.pkl": ([
        (f"{SP_SMALL}/driving_cd210_tinygrad.pkl.chunk01of04", "55762b946b96afd97bcdf96d2376ee43268708d967a8d488aa860363de31fc74"),
        (f"{SP_SMALL}/driving_cd210_tinygrad.pkl.chunk02of04", "2289014d914829e89e8a5dd8513274de57aacfba4df14abbff204756302c8967"),
        (f"{SP_SMALL}/driving_cd210_tinygrad.pkl.chunk03of04", "8fe606881b5c885f0ce7a13838903e2049f476709c5af745627c349930912445"),
        (f"{SP_SMALL}/driving_cd210_tinygrad.pkl.chunk04of04", "7a0c46860581d7d801d11ea4a1233b2793b5c6ceb7e6179d1e0ea6fb9172b2c2"),
      ], "fe8e79a683ecd56c9abc07aa8e2c34ee84fe408d387d8c57ecef2ffd39c2ffb2"),
      "openpilot/selfdrive/modeld/models/dmonitoring_model_tinygrad.pkl":
        (f"{SP_DM}/dmonitoring_model_tinygrad.pkl.chunk01of01", "e966850e6bc69c883cc83a150bc6d74a3a9f7c3fe5f3d7c1e7415f7b6899eb15"),
      "openpilot/selfdrive/modeld/models/dm_warp_1928x1208_tinygrad.pkl":
        (f"{SP_DM}/dm_warp_1928x1208_tinygrad.pkl", "ce49c3d5c3e6f9cb0f2086a42b619bd1b11b87d36676ee3a445495aaeb717976"),
      # mici (1344x760) warp: SConscript only builds it when not on tizi
      "openpilot/selfdrive/modeld/models/dm_warp_1344x760_tinygrad.pkl": None,
      "openpilot/selfdrive/modeld/models/dmonitoring_model_metadata.pkl": "cpu",
    },
    "chunked": True,
  },
  # stock xnor rx-master (AGNOS 19.9): the bundles its own prebuilt workflow
  # resolves from HF default_models.json (onnx_sha256 + tinygrad_ref 92b742f7).
  # The driving warps have no HF bundle (xnor compiles them on its tici runner);
  # they come from xnor's rx-dev prebuilt 77452d633, built on device from the
  # same SConscript, tinygrad and camera/nv12 files, which also ships exactly
  # the HF driving/DM artifacts below.
  "xnor-rx-master": {
    "layout": "sunnypilot",
    "inputs": {
      "openpilot/selfdrive/modeld/SConscript": "aec903235f801a72644cfba23d0048b643ff039d",
      "openpilot/common/transformations/model.py": "ea1dff30e8fc4eabd5be0faf5822bb1279e88277",
      "openpilot/common/transformations/camera.py": "17ac226cdbc6277217fecb5ddb9a87502ad4b76b",
      "openpilot/system/camerad/cameras/nv12_info.py": "abd734ba50f38a69a3209f1da7478d1384a1dfd2",
      "openpilot/selfdrive/modeld/models/driving_supercombo.onnx": "f030157ccd2bacbdc6d7b98358903cbacc0e0b34",
      "openpilot/selfdrive/modeld/models/dmonitoring_model.onnx": "1d6527cf2c9c973db8727dcd68859e30242507eb",
      "tinygrad_repo": "92b742f711c7d216fd3ed7a46a30a959e3c43bd4",
    },
    "targets": {
      "openpilot/selfdrive/modeld/models/driving_tinygrad.pkl":
        (f"{XNOR_SMALL}/driving_cd210_tinygrad.pkl", "6398a4b0e474eac003280599cef701cd01c670a42c0d74c7df72583bfc923329"),
      "openpilot/selfdrive/modeld/models/dmonitoring_model_tinygrad.pkl":
        (f"{XNOR_DM}/dmonitoring_model_tinygrad.pkl", "acefa66802a7b02bb4ee485725e5b5eb2e96522a3a82ff8efc83dad7568926fc"),
      "openpilot/selfdrive/modeld/models/dm_warp_1928x1208_tinygrad.pkl":
        (f"{XNOR_DM}/dm_warp_1928x1208_tinygrad.pkl", "b296e29eb8c1b88a930e743ba3efb1f0c4b12081ef805112fe1d91faad76e29f"),
      "openpilot/selfdrive/modeld/models/dm_warp_1344x760_tinygrad.pkl":
        (f"{XNOR_DM}/dm_warp_1344x760_tinygrad.pkl", "fbfc371f6cde5ee86eae031301ac169983bf22966fd25c3bb09ce84188ee89f0"),
      "openpilot/selfdrive/modeld/models/driving_warp_1928x1208_tinygrad.pkl":
        (f"{XNOR_RX_DEV}/driving_warp_1928x1208_tinygrad.pkl", "540b7d9c2dccb9b5fd5c8176f50ae57acd9bdd35cd2c82d94b063f7328101953"),
      "openpilot/selfdrive/modeld/models/driving_warp_1344x760_tinygrad.pkl":
        (f"{XNOR_RX_DEV}/driving_warp_1344x760_tinygrad.pkl", "6bfe4ecc35bd7711a36741087efadb52cedfc47fcb727add30708cde3fdcde8a"),
    },
    "chunked": False,
  },
}


def git_object(src, spec):
  repo, _, path = spec.rpartition(":")
  cwd = os.path.join(src, repo) if repo else src
  r = subprocess.run(["git", "rev-parse", "-q", "--verify", f"HEAD:{path}"], cwd=cwd, text=True, capture_output=True)
  return r.stdout.strip() or "(missing)"


def sha256(path):
  h = hashlib.sha256()
  with open(path, "rb") as f:
    for b in iter(lambda: f.read(1 << 20), b""):
      h.update(b)
  return h.hexdigest()


def fetch(url, digest, dest):
  if os.path.isfile(dest) and sha256(dest) == digest:
    return
  tmp = dest + ".tmp"
  subprocess.check_call(["curl", "-fsSL", "--retry", "5", "--retry-all-errors", "--speed-limit", "100000",
                         "--speed-time", "60", "-o", tmp, url])
  if (got := sha256(tmp)) != digest:
    os.unlink(tmp)
    sys.exit(f"::error::sha256 mismatch for {url}: {got} != {digest}")
  os.replace(tmp, dest)


def main():
  layout, src, cache, guest_cache, guest_root = sys.argv[1:]
  bad = {}
  for name, pin in UPSTREAM.items():
    if pin["layout"] == layout:
      bad[name] = [f"{k}: {git_object(src, k)} != {v}" for k, v in pin["inputs"].items() if git_object(src, k) != v]
  matches = [name for name, b in bad.items() if not b]
  if len(matches) != 1:
    sys.exit("::error::model compile inputs match no single pinned upstream build; "
             "update UPSTREAM in .forgejo/prebuilt/models.py:\n" +
             "\n".join(f"  {name}:\n    " + ("\n    ".join(b) or "matches") for name, b in bad.items()))
  print(f"model pin: {matches[0]}", file=sys.stderr)
  up = UPSTREAM[matches[0]]

  out = {}
  for target, art in up["targets"].items():
    spec = {"src": None, "chunked": up["chunked"] and "dm_warp" not in target}
    if art == "cpu":
      spec["cpu"] = True
    elif art is not None:
      name = f"{art[1]}.pkl"
      dest = os.path.join(cache, name)
      if isinstance(art[0], list):
        if not (os.path.isfile(dest) and sha256(dest) == art[1]):
          parts = []
          for i, (url, digest) in enumerate(art[0]):
            parts.append(os.path.join(cache, f"{digest}.part"))
            fetch(url, digest, parts[-1])
          with open(dest + ".tmp", "wb") as f:
            for p in parts:
              with open(p, "rb") as pf:
                f.write(pf.read())
          if sha256(dest + ".tmp") != art[1]:
            sys.exit(f"::error::sha256 mismatch for joined {target}")
          os.replace(dest + ".tmp", dest)
          for p in parts:
            os.unlink(p)
      else:
        fetch(art[0], art[1], dest)
      spec["src"] = os.path.join(guest_cache, name)
    out[os.path.join(guest_root, target)] = spec

  # keep only the artifacts some pin still references
  wanted = {f"{a[1]}.pkl" for u in UPSTREAM.values() for a in u["targets"].values() if isinstance(a, tuple)}
  for f in os.listdir(cache):
    if f not in wanted:
      os.unlink(os.path.join(cache, f))
  print(json.dumps(out))


if __name__ == "__main__":
  main()
