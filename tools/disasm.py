# -*- coding: utf-8 -*-
"""Look into stellaris.exe: needed when a game update moves the addresses used in src/native/hdui.cpp.
  python tools/disasm.py build                     disassemble everything once into build/disasm (340 MB, a few seconds; needs MSVC's dumpbin)
  python tools/disasm.py fn ADDR [END]             the function around ADDR (or a range), with the strings it uses
  python tools/disasm.py refs TEXT-or-ADDR ...     who uses this exact string / this address
  python tools/disasm.py ids 2F3 [7F ...]          names behind the numbers that the readers of .txt/.gui/.gfx files compare with (hexadecimal)
Addresses are written as in the file: image base 140000000. "RVA 1DCB5A0" in hdui.cpp is 141DCB5A0 here."""
import bisect, glob, mmap, os, re, struct, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); OUT = os.path.join(ROOT, 'build', 'disasm'); EXE = os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris') + '/stellaris.exe'


class PE:
    def __init__(s, path=EXE):
        s.d = d = open(path, 'rb').read(); e = struct.unpack_from('<I', d, 0x3C)[0]; n = struct.unpack_from('<H', d, e + 6)[0]; o = e + 24; z = struct.unpack_from('<H', d, e + 20)[0]
        s.stamp = struct.unpack_from('<I', d, e + 8)[0]; s.size = struct.unpack_from('<I', d, o + 56)[0]; s.base = struct.unpack_from('<Q', d, o + 24)[0]
        s.secs = [(d[b:b + 8].rstrip(b'\0').decode(),) + struct.unpack_from('<IIII', d, b + 8) for b in range(o + z, o + z + 40 * n, 40)]      # name, size, rva, raw size, raw offset
        x, xs = struct.unpack_from('<II', d, o + 112 + 3 * 8); x = s.off(x); s.funcs = sorted(struct.unpack_from('<II', d, x + 12 * i) for i in range(xs // 12)); s.starts = [f[0] for f in s.funcs]
    def off(s, rva):
        for _, vs, va, rs, rp in s.secs:
            if va <= rva < va + max(vs, rs): return rp + rva - va
    def rva(s, off):
        for _, vs, va, rs, rp in s.secs:
            if rp <= off < rp + rs: return va + off - rp
    def func(s, rva):
        i = bisect.bisect_right(s.starts, rva) - 1; return s.funcs[i] if i >= 0 and rva < s.funcs[i][1] else None
    def text(s, va):
        try: o = s.off(va - s.base); b = s.d[o:o + 80]; n = b.index(0)
        except (TypeError, ValueError): return None
        return b[:n].decode() if 3 < n < 79 and all(31 < c < 127 for c in b[:n]) else None
    def refs(s):
        """(rva of instruction, rva it points to) for every rip-relative lea / movss / movaps / movups / movdqa"""
        _, vs, va, rs, rp = [x for x in s.secs if x[0] == '.text'][0]
        for m in re.finditer(rb'(?s)(?:[\x48\x4c]\x8d|[\x48\x4c]\x8b|\x0f\x10|\x0f\x28|\x0f\x6f|\x0f\x11)[\x05\x0d\x15\x1d\x25\x2d\x35\x3d](?=(....))', s.d[rp:rp + rs]):
            r = va + m.start(); yield r, (r + 7 + struct.unpack('<i', m.group(1))[0]) & 0xFFFFFFFF


def build(p, N=48):
    db = sorted(glob.glob(r'C:\Program Files*\Microsoft Visual Studio\*\*\VC\Tools\MSVC\*\bin\Hostx64\x64\dumpbin.exe')); t0 = time.time(); os.makedirs(OUT, exist_ok=True)
    if not db: raise SystemExit('dumpbin not found (MSVC build tools)')
    _, _, lo, n, _ = [s for s in p.secs if s[0] == '.text'][0]; st = [s for s in p.starts if lo <= s < lo + n]; cuts = [lo] + [st[len(st) * i // N] for i in range(1, N)] + [lo + n]
    def one(i):
        with open(OUT + '/d%02d.txt' % i, 'wb') as h:
            q = subprocess.Popen([db[-1], '/NOLOGO', '/DISASM:NOBYTES', '/RANGE:0x%X,0x%X' % (p.base + cuts[i], p.base + cuts[i + 1] - 1), EXE], stdout=subprocess.PIPE)
            for l in q.stdout:
                if l.startswith(b'  00000001'): h.write(l[9:].rstrip().replace(b'0000000000000000', b'0').replace(b'0000000', b'') + b'\n')
            q.wait()
    with ThreadPoolExecutor(12) as ex: list(ex.map(one, range(N)))
    open(OUT + '/cuts.txt', 'w').write('\n'.join('%X' % (p.base + c) for c in cuts)); print('%s, build stamp %08X, image size %X, %.0f s' % (OUT, p.stamp, p.size, time.time() - t0))


def lines(p, a, b):
    if not os.path.exists(OUT + '/cuts.txt'): raise SystemExit('first: python tools/disasm.py build')
    cuts = [int(x, 16) for x in open(OUT + '/cuts.txt')]; i = bisect.bisect_right(cuts, a) - 1
    with open(OUT + '/d%02d.txt' % i, 'rb') as h, mmap.mmap(h.fileno(), 0, access=mmap.ACCESS_READ) as m:
        lo, hi = 0, len(m)
        while lo < hi:
            q = (lo + hi) // 2; s = m.rfind(b'\n', 0, q) + 1; e = m.find(b'\n', s); e = len(m) if e < 0 else e
            if int(m[s:s + 9], 16) < a: lo = e + 1
            else: hi = s
        m.seek(lo)
        for l in iter(m.readline, b''):
            l = l.decode('latin1').rstrip()
            if int(l[:9], 16) >= b: return
            t = re.search(r'\[(14[0-9A-F]{7})h\]', l); t = t and p.text(int(t.group(1), 16)); print(l + ('      ; "%s"' % t if t else ''))
    if b > cuts[i + 1] and i + 2 < len(cuts): lines(p, cuts[i + 1], b)


def ids(p, first=0x185E60, end=0x1C4EB1):      # the function that registers all names; it moves with every game update
    names, c = {}, p.d[p.off(first):p.off(end)]
    for m in re.finditer(rb'(?s)\x4c\x8d\x05(....)', c):                 # lea r8, name ... mov edx, number
        o = p.off(first + m.end() + struct.unpack('<i', m.group(1))[0]); w = c[max(0, m.start() - 14):m.end() + 14]; i = w.find(b'\xba')
        if o and 0 <= i <= len(w) - 5: names.setdefault(struct.unpack_from('<I', w, i + 1)[0], p.d[o:p.d.index(b'\0', o)].decode('latin1'))
    return names


if __name__ == '__main__':
    if len(sys.argv) < 2: raise SystemExit(__doc__)
    p = PE(); c, a = sys.argv[1], sys.argv[2:]
    if c == 'build': build(p)
    elif c == 'fn':
        s = int(a[0], 16); f = p.func(s - p.base) if len(a) == 1 else None
        if len(a) == 1 and not f: raise SystemExit('no function there')
        lines(p, *((p.base + f[0], p.base + f[1]) if f else (s, int(a[1], 16))))
    elif c == 'refs':
        want = {}
        for w in a:
            if re.fullmatch('14[0-9a-fA-F]{7}', w): want[int(w, 16) - p.base] = w
            else: want.update({p.rva(m.start() + 1): w for m in re.finditer(b'\0' + re.escape(w.encode()) + b'\0', p.d)})
        for r, q in p.refs():
            if q in want: f = p.func(r); print('%-40s %X in %s' % (want[q], p.base + r, 'function %X-%X' % (p.base + f[0], p.base + f[1]) if f else 'unknown function'))
    elif c == 'ids':
        names = ids(p); [print(x, names.get(int(x, 16), 'unknown')) for x in a]
    else: raise SystemExit(__doc__)
