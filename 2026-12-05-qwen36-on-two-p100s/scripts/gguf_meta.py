#!/usr/bin/env python3
"""Print selected GGUF metadata keys (header only; stops before the tensor data). Usage: gguf_meta.py FILE [substr ...]"""
import struct, sys
f = open(sys.argv[1], "rb"); want = sys.argv[2:]
def rd(fmt): return struct.unpack("<" + fmt, f.read(struct.calcsize("<" + fmt)))[0]
def rstr(): n = rd("Q"); return f.read(n).decode("utf-8", "replace")
SC = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
def val(t):
    if t in SC: return rd(SC[t])
    if t == 8: return rstr()
    if t == 9:
        et, n = rd("I"), rd("Q")
        items = [val(et) for _ in range(n)]
        return items if n <= 64 else f"[array of {n}]"
    raise ValueError(t)
assert f.read(4) == b"GGUF"; ver = rd("I"); nt = rd("Q"); nkv = rd("Q")
for _ in range(nkv):
    k = rstr(); t = rd("I"); v = val(t)
    if not want or any(w in k for w in want):
        print(f"{k} = {v}")
