#!/usr/bin/env python3
"""Make the bundled AGNOS updater zipapp runnable on the AGNOS it updates from.

launch_chffrplus.sh runs openpilot/common/hardware/comma/updater with the
*old* AGNOS's python (e.g. 11.13), whose venv predates openpilot's jeepney
dependency (automotive/openpilot#6). The zipapp is an upstream LFS blob, so
pure-python deps it needs are vendored into it here.

usage: updater.py vendor ZIPAPP UV_LOCK PACKAGE...   (run on the CI host)
       updater.py check ZIPAPP                       (run under the old AGNOS python)
"""
import ast
import hashlib
import io
import os
import sys
import tomllib
import urllib.request
import zipfile


def locked_wheel(uv_lock, name):
  with open(uv_lock, 'rb') as f:
    pkg = next(p for p in tomllib.load(f)['package'] if p['name'] == name)
  whl = next(w for w in pkg.get('wheels', []) if w['url'].endswith('-py3-none-any.whl'))
  data = urllib.request.urlopen(whl['url'], timeout=60).read()
  if 'sha256:' + hashlib.sha256(data).hexdigest() != whl['hash']:
    sys.exit(f'sha256 mismatch for {whl["url"]}')
  return zipfile.ZipFile(io.BytesIO(data))


def vendor(zipapp, uv_lock, packages):
  with open(zipapp, 'rb') as f:
    data = f.read()
  shebang = data[:data.index(b'\n') + 1] if data.startswith(b'#!') else b''
  src = zipfile.ZipFile(io.BytesIO(data))
  names = set(src.namelist())
  out = io.BytesIO()
  out.write(shebang)
  with zipfile.ZipFile(out, 'w') as z:
    for info in src.infolist():
      z.writestr(info, src.read(info))
    for name in packages:
      whl = locked_wheel(uv_lock, name)
      top = name.replace('-', '_') + '/'
      if any(n.startswith(top) for n in names):
        print(f'{zipapp}: already has {top}')
        continue
      for info in whl.infolist():
        if info.filename.startswith(top) and '/tests/' not in info.filename:
          z.writestr(info, whl.read(info))
      print(f'{zipapp}: vendored {name}')
  with open(zipapp, 'wb') as f:
    f.write(out.getvalue())
  os.chmod(zipapp, 0o755)


def check(zipapp):
  # exactly the imports the zipapp's __main__ runs, without starting the UI
  sys.path.insert(0, zipapp)
  tree = ast.parse(zipfile.ZipFile(zipapp).read('__main__.py'))
  imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
  if not imports:
    sys.exit(f'{zipapp}: no imports in __main__.py')
  exec(compile(ast.Module(imports, []), f'{zipapp}/__main__.py', 'exec'), {})
  print(f'{zipapp}: imports OK under python {sys.version.split()[0]} ({sys.prefix})')


if __name__ == '__main__':
  if len(sys.argv) >= 5 and sys.argv[1] == 'vendor':
    vendor(sys.argv[2], sys.argv[3], sys.argv[4:])
  elif len(sys.argv) == 3 and sys.argv[1] == 'check':
    check(sys.argv[2])
  else:
    sys.exit(__doc__)
