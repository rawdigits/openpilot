# Loaded by `scons --site-dir=.forgejo/prebuilt/site_scons` in Forgejo CI only.
#
# The tizi model compiles (tinygrad QCOM backend) need the comma device's Adreno
# GPU (/dev/kgsl-3d0), which an arm64 build host does not have. For each model
# target listed in $PREBUILT_MODELS (JSON: {abs_target: {"src": path|null,
# "chunked": bool}}) the compile action is replaced by a copy of an upstream
# device-built artifact that models.py pinned and sha256-verified.
# "src": null skips the target. "cpu": true keeps the branch's own command but
# runs it on tinygrad's CPU device; used for metadata extraction, which only
# parses the ONNX and is device independent.
import json
import os
import shutil

import SCons.Action
import SCons.Environment

_MODELS = json.loads(os.environ.get("PREBUILT_MODELS", "{}"))
_orig_command = SCons.Environment.Base.Command


def _abs(t):
  s = str(t)
  return s if os.path.isabs(s) else os.path.join(os.getcwd(), s)


def _make_action(key, spec):
  def install(target, source, env):
    if spec["src"] is None:
      print(f"  [PREBUILT] skipping {key}: no verified prebuilt artifact, not shipped")
      return 0
    if spec["chunked"]:
      from openpilot.common.file_chunker import chunk_file
      shutil.copyfile(spec["src"], key)
      chunk_file(key, [_abs(t) for t in target])
    else:
      shutil.copyfile(spec["src"], _abs(target[0]))
    return 0
  return SCons.Action.Action(install, f"  [PREBUILT] {key}")


def _command(self, target, source, action, **kw):
  names = {_abs(t) for t in (target if isinstance(target, (list, tuple)) else [target])}
  for key, spec in _MODELS.items():
    if key in names and spec.get("cpu"):
      assert isinstance(action, str) and "DEV=QCOM" in action, action
      return _orig_command(self, target, source, action.replace("DEV=QCOM", "DEV=CPU"), **kw)
    if key in names or f"{key}.chunkmanifest" in names:
      if spec["chunked"] and spec["src"] is not None:
        # declare exactly the chunks the artifact needs so they are all cached
        from openpilot.common.file_chunker import get_chunk_targets
        target = get_chunk_targets(key, os.path.getsize(spec["src"]))
      return _orig_command(self, target, source, _make_action(key, spec), **kw)
  return _orig_command(self, target, source, action, **kw)


SCons.Environment.Base.Command = _command
