#!/usr/bin/env python3
"""Check that a stripped release tree is a usable tizi prebuilt.

usage: verify_tree.py LAYOUT TREE PREBUILT_MODELS_JSON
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


def main():
  layout, tree, models = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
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
  so = [f for f in files if f.endswith(".so") and "third_party" not in f]
  elf = []
  for f in files:
    if os.path.isfile(f) and not os.path.islink(f) and os.access(f, os.X_OK):
      with open(f, "rb") as fh:
        if fh.read(4) == b"\x7fELF":
          elf.append(f)
  print(f"prebuilt tree: {len(files)} files, {len(so)} compiled .so, {len(elf)} ELF executables/libs")
  if errors:
    sys.exit("::error::prebuilt tree check failed:\n  " + "\n  ".join(errors))


if __name__ == "__main__":
  main()
