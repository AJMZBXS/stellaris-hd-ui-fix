# -*- coding: utf-8 -*-
"""Which fonts does a running test game really use, and are they ours?
  python tools/test/fonts.py NAME [-all]        NAME = profile name; -all also lists other languages and definitions that a later one of the same name replaced
  python tools/test/fonts.py NAME -count        from the first call on, count which fonts are drawn; every later call shows the numbers so far
Reads the font table of the game's GUI object: one line per font with the definition chosen for the current language. HD = the width in the .fnt is not
that of the texture, which only our pages have."""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ghost


def table(pid):
    G = ghost.Ghost(pid); q = G.q; gui = q(G.base + 0x339B510); out = []
    def text(a):                                         # MSVC std::string
        d = G.read(a, 32); n, c = struct.unpack_from('<QQ', d, 16)
        if n > 260 or c < n: return ''
        return (d[:n] if c < 16 else G.read(struct.unpack_from('<Q', d)[0], n)).decode('utf-8', 'replace')
    n, m = struct.unpack('<II', G.read(gui + 0x3D0, 8)); b = struct.unpack('<%dQ' % m, G.read(q(gui + 0x3D8), 8 * m))
    for e in b:
        chain = set()
        while e:
            f, e = struct.unpack('<QQ', G.read(e, 16)); d = G.read(f, 0xB8); a, = struct.unpack_from('<Q', d, 0xA0); k, now = struct.unpack_from('<ii', d, 0xAC); groups = []; name = text(f + 0x18)
            for i in range(k):
                g = G.read(a + 0xC8 * i, 0xC8); o, = struct.unpack_from('<Q', g, 8); L, = struct.unpack_from('<Q', g, 0x68); nl, = struct.unpack_from('<i', g, 0x74); pages = []
                if o:
                    p, = struct.unpack('<Q', G.read(o + 0xC10, 8)); np_, = struct.unpack('<i', G.read(o + 0xC1C, 4))
                    for j in range(np_):
                        x, w, h = struct.unpack('<Qii', G.read(p + 0x40 * j, 16)); W, H = struct.unpack('<ii', G.read(x + 0x20, 8)) if x else (0, 0); pages.append((text(p + 0x40 * j + 0x20) or text(p + 0x40 * j + 0x10), W, H, bool(x) and W != w))
                groups.append(dict(line=struct.unpack_from('<i', g)[0], ttf=text(a + 0xC8 * i + 0x38), size=struct.unpack_from('<i', g, 0x58)[0], off=struct.unpack_from('<i', g, 0x24)[0],
                                   langs=[text(L + 0x30 * j + 0x10) for j in range(max(0, nl))], pages=pages))
            out.append((name, now, groups, name in chain, f)); chain.add(name)
    return n, sorted(out, key=lambda r: r[0]), G


DRAW = {0x1E30DD0: 5, 0x1E32BD0: 5, 0x1E347B0: 5, 0x1E2F6D0: 5}      # the functions that draw text (engine.md), with the length of the instructions moved away; rcx = font


def count(G, n):
    """count the calls of the drawing functions per font; returns {font: calls}, None on the first call"""
    st = os.path.join(ghost.ROOT, 'build', 'test', 'drawn_%d.txt' % n)
    if os.path.exists(st):
        d = G.read(int(open(st).read()), 0x10000); return {f: c for f, c in struct.iter_unpack('<QQ', d) if c}
    k = ghost.k; k.VirtualAllocEx.restype = ghost.P; k.VirtualAllocEx.argtypes = [ghost.P, ghost.P, ghost.C.c_size_t, ghost.W.DWORD, ghost.W.DWORD]; a = G.base + 0x5000000; mem = None
    while not mem: a += 0x100000; mem = k.VirtualAllocEx(ghost.P(G.h), ghost.P(a), 0x11000, 0x3000, 0x40)      # must be near for a 5-byte jump
    nt = ghost.C.WinDLL('ntdll'); nt.NtSuspendProcess(ghost.P(G.h))
    for i, (f, m) in enumerate(DRAW.items()):
        o = mem + 0x10000 + 0x80 * i; c = b'\x50\x52\x9C\x48\x8D\x15' + struct.pack('<i', mem - (o + 10)) + b'\x48\x89\xC8\x48\xC1\xE8\x04\x25\xFF\x0F\0\0\xC1\xE0\x04\x48\x01\xC2\x48\x89\x0A\x48\xFF\x42\x08\x9D\x5A\x58' + G.read(G.base + f, m)
        G.write(o, c + b'\xE9' + struct.pack('<i', G.base + f + m - (o + len(c) + 5))); G.write(G.base + f, b'\xE9' + struct.pack('<i', o - (G.base + f + 5)) + b'\x90' * (m - 5), True)
    nt.NtResumeProcess(ghost.P(G.h)); open(st, 'w').write(str(mem))


if __name__ == '__main__':
    a = sys.argv[1]; pid = int(a) if a.isdigit() else int(open(os.path.join(ghost.ROOT, 'build', 'test', a, 'pid.txt')).read()); n, T, G = table(pid); print(n, 'fonts')
    if '-count' in sys.argv:
        c = count(G, pid); who = {f: '%s %s' % ('HD' if g[now]['pages'] and g[now]['pages'][0][3] else '--', name) for name, now, g, old, f in T}
        raise SystemExit('counting' if c is None else '\n'.join('%9d %s' % (v, who.get(f, '?  %x' % f)) for f, v in sorted(c.items(), key=lambda q: -q[1])))
    for name, now, groups, old, f in T:
        for i, g in enumerate(groups):
            if '-all' in sys.argv or (i == now and not old):
                hd = '  ' if not g['pages'] else 'HD' if g['pages'][0][3] else '--'
                print('%s %s %-24s %-16s %2d  line %-3d off %-4d %-16s %s' % (hd, ' ' if i != now or old else '>', name, g['ttf'] or '-', g['size'], g['line'], g['off'], ' '.join(g['langs']), ' '.join('%s %dx%d' % (os.path.basename(p[0]), p[1], p[2]) for p in g['pages'])))
