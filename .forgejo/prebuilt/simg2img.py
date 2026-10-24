#!/usr/bin/env python3
# Android sparse image -> raw image (stdin or file -> file); avoids needing root for android-sdk-libsparse-utils.
import struct, sys
src = sys.stdin.buffer if sys.argv[1] == '-' else open(sys.argv[1], 'rb')
dst = open(sys.argv[2], 'wb')
magic, major, minor, fhdr, chdr, blk, total_blks, total_chunks, _ = struct.unpack('<I4H4I', src.read(28))
assert magic == 0xED26FF3A, hex(magic)
src.read(fhdr - 28)
for _ in range(total_chunks):
  ctype, _, csz, tsz = struct.unpack('<2H2I', src.read(12))
  src.read(chdr - 12)
  n = csz * blk
  if ctype == 0xCAC1:
    while n:
      b = src.read(min(n, 1 << 22)); assert b; dst.write(b); n -= len(b)
  elif ctype == 0xCAC2:
    fill = src.read(4)
    if fill == b'\0' * 4:
      dst.seek(n, 1)
    else:
      dst.write(fill * (n // 4))
  elif ctype == 0xCAC3:
    dst.seek(n, 1)
  elif ctype == 0xCAC4:
    src.read(4)
  else:
    raise ValueError(hex(ctype))
dst.truncate(total_blks * blk)
