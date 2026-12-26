# -*- coding: utf-8 -*-
"""Layout check: compare every view node (windows, buttons, icons, texts) of two running test games by class, place and size, and which windows are shown.
  python tools/test/layout.py A B [MAX] [-clip] [-map] [-text]     A, B = profile name, process id or a saved .pkl
  python tools/test/layout.py -dump A file.pkl             save the state of one game
  python tools/test/layout.py -where A [file.json]         where to click on the entries of the outliner, in pixels (ghost.py uses it for @planet, @fleet ...)
Reads the games' memory only. -clip also compares clip rectangles, -map also icons that follow the galaxy map, -text also what the texts say."""
import collections, ctypes as C, ctypes.wintypes as W, json, os, pickle, re, struct, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ghost
from concurrent.futures import ProcessPoolExecutor
k = C.WinDLL('kernel32'); P = C.c_void_p; k.OpenProcess.restype = P; k.VirtualQueryEx.argtypes = [P, P, P, C.c_size_t]; k.VirtualQueryEx.restype = C.c_size_t; k.ReadProcessMemory.argtypes = [P, P, P, C.c_size_t, P]
class MBI(C.Structure): _fields_ = [('base', C.c_uint64), ('abase', C.c_uint64), ('aprot', W.DWORD), ('pid', W.DWORD), ('size', C.c_uint64), ('state', W.DWORD), ('prot', W.DWORD), ('type', W.DWORD), ('p', W.DWORD)]
def regions(h, mx):
    a = 0; m = MBI()
    while k.VirtualQueryEx(h, P(a), C.byref(m), C.sizeof(m)):
        if m.state == 0x1000 and m.prot == 4 and (m.type == 0x20000 or m.type == 0x1000000) and m.size <= mx: yield m.base, m.size
        a = m.base + m.size
        if a >= 1 << 47: break
def part(arg):
    pid, regs, pats = arg; h = k.OpenProcess(0x410, False, pid); out = {p: [] for p in pats}; N = 1 << 22; buf = C.create_string_buffer(N + 256)
    for b, n in regs:
        for o in range(0, n, N):
            z = min(n - o, N + 256)
            if not k.ReadProcessMemory(h, P(b + o), buf, z, None): continue
            r = buf.raw
            for p in pats:
                i = r.find(p, 0, z)
                while i >= 0:
                    if i < N and len(out[p]) < 20000: out[p].append(b + o + i)
                    i = r.find(p, i + 1, z)
    return out
def scan(pid, pats, mx=1 << 26, workers=12):
    h = k.OpenProcess(0x410, False, pid); R = sorted(regions(h, mx), key=lambda r: -r[1]); G = [[] for _ in range(workers)]; S = [0] * workers
    for r in R: i = S.index(min(S)); G[i].append(r); S[i] += r[1]
    res = {p: [] for p in pats}
    with ProcessPoolExecutor(workers) as ex:
        for o in ex.map(part, [(pid, g, pats) for g in G]):
            for p in pats: res[p] += o[p]
    return {p: sorted(set(v)) for p, v in res.items()}, sum(S)


class T:
    def __init__(s, pid): s.G = G = ghost.Ghost(pid); s.D = G.base - 0x140000000; s.gui = s.q(G.base + 0x339B510)
    def q(s, a): return struct.unpack('<Q', s.G.read(a, 8))[0]
    def str(s, d, o):                                   # MSVC std::string inside a block
        n, c = struct.unpack_from('<QQ', d, o + 16)
        if n > 200 or c < n: return None
        try: b = d[o:o + n] if c < 16 else s.G.read(struct.unpack_from('<Q', d, o)[0], n)
        except OSError: return None
        return b.decode('utf-8', 'replace') if all(x >= 32 for x in b) else None
def load(pid):
    t = T(pid); pat = struct.pack('<Q', t.G.base + 0x2789D50); r, _ = scan(pid, [pat]); C = {}
    for a in r[pat]:
        try: d = t.G.read(a, 0xC10)
        except OSError: continue
        if struct.unpack_from('<Q', d, 0x38)[0] != t.G.base + 0x2789AD0: continue
        C[a] = d
    return t, C


def tree(pid):
    t, C = load(pid); G = t.G; own = {}; nm = {}; shown = {struct.unpack_from('<Q', d, 0xB50)[0]: d[0x41] for d in C.values()}
    for a, d in C.items():
        ty = struct.unpack_from('<Q', d, 0xB18)[0]
        if ty not in nm:
            e = G.read(ty, 0xA0); nm[ty] = '%s:%s' % ((t.str(e, 0x78) or '?').split('/')[-1], t.str(e, 0x48))
        f = struct.unpack_from('<Q', d, 0xB50)[0]; own[f] = nm[ty]
    out = {}; seen = collections.Counter(); text = lambda m, v: t.str(G.read(m + 0x168, 32), 0) if v == 0x142798598 else None
    def kids(n):
        r = []; n = t.q(n + 0x80)
        while n and len(r) < 5000: d = G.read(n, 0x118); r.append((n, d)); n = struct.unpack_from('<Q', d, 0x78)[0]
        return r
    todo = [(t.gui + 0xC0, '', '', 0, 0)]
    while todo:
        n, ck, path, X, Y = todo.pop(); i = 0
        for m, d in kids(n):
            v = struct.unpack_from('<Q', d, 0)[0] - t.D; x, y = struct.unpack_from('<ff', d, 0x60); on = X + x, Y - y; w, h = struct.unpack_from('<ii', d, 0x10C) if v in (0x1425D54D8, 0x142798598) else (0, 0)
            if m in own: k = ck + path + '/' + own[m]; seen[k] += 1; k += '#%d' % seen[k] if seen[k] > 1 else ''; out[k] = (v, x, -y, w, h, m, d[0xBB] and struct.unpack_from('<iiii', d, 0xA8), struct.unpack_from('<ff', d, 0x68), text(m, v), shown.get(m), on); todo.append((m, k, '', *on))
            else: p = path + ('.' if path else ':') + str(i); i += 1; out[ck + p] = (v, x, -y, w, h, m, d[0xBB] and struct.unpack_from('<iiii', d, 0xA8), struct.unpack_from('<ff', d, 0x68), text(m, v), shown.get(m), on); todo.append((m, ck, p, *on))
    return out


OUTLINER = {'planet': 'planet', 'fleet': 'fleet', 'ship': 'fleet_civilian', 'starbase': 'starbase', 'army': 'army', 'situation': 'situations'}
def where(pid):
    """a point on every entry of the outliner that is in sight, from top to bottom: near its left upper corner, there it is the same in every interface"""
    g = ghost.Ghost(pid); k = struct.unpack('<f', g.read(g.q(g.base + 0x339B510) + 0x8C, 4))[0]; out = tree(pid)
    def seen(key, p):                                    # the list is often longer than its window
        m = re.match(r'(.*?:outliner_tab_window(#\d+)?)(?=[/:]|$)', key); t = m and out.get(m[1]); return p[9] and t and t[9] and t[10][1] < p[10][1] + 16 < t[10][1] + t[4] - 20
    return {n: [(round((x + 70) * k), round((y + 16) * k)) for y, x in sorted(p[10][::-1] for key, p in out.items() if seen(key, p) and re.search(r':outliner_member_%s_entry_window(#\d+)?$' % w, key))] for n, w in OUTLINER.items()}


if __name__ == '__main__':
    t0 = time.time(); args = [x for x in sys.argv[1:] if x[0] != '-']; name = lambda x: open(os.path.join(ghost.ROOT, 'build', 'test', x, 'pid.txt')).read() if not x.isdigit() and not x.endswith('.pkl') else x
    if '-where' in sys.argv:
        r = None; f = args[1] if args[1:] else None
        for _ in range(8):                               # right after the start the outliner is still being filled: two readings in a row have to agree
            last = r
            try: r = where(int(name(args[0])))
            except (OSError, TypeError): r = None        # something was taken away while it was read
            if r and r == last and any(r.values()): break
            time.sleep(.5)
        if not r: sys.exit('the outliner cannot be read')
        if f: json.dump(r, open(f + '.new', 'w')); os.replace(f + '.new', f)
        else: print(*('%s: %s' % x for x in r.items()), sep='\n')
        sys.exit()
    a, b = map(name, args[:2]); N = int(args[2]) if args[2:] else 60
    if '-dump' in sys.argv: pickle.dump(tree(int(a)), open(b, 'wb')); sys.exit()
    tmp = os.environ.get('TEMP', '.'); fs = [p if p.endswith('.pkl') else os.path.join(tmp, 'tree_%s.pkl' % p) for p in (a, b)]
    ps = [subprocess.Popen([sys.executable, os.path.abspath(__file__), '-dump', p, f], stdin=subprocess.DEVNULL) for p, f in zip((a, b), fs) if not p.endswith('.pkl')]; assert all(p.wait() == 0 for p in ps)
    A, B = [pickle.load(open(f, 'rb')) for f in fs]; [os.remove(f) for p, f in zip((a, b), fs) if not p.endswith('.pkl')]
    ks = [k for k in A if k in B]; oa = [k for k in A if k not in B]; ob = [k for k in B if k not in A]; bad = []
    for k in ks:
        p, q = A[k], B[k]; d = []
        if p[0] != q[0]: d.append('class %x %x' % (p[0], q[0]))
        else:
            if abs(p[1] - q[1]) > .6 or abs(p[2] - q[2]) > .6: d.append('pos %.1f,%.1f | %.1f,%.1f' % (p[1], p[2], q[1], q[2]))
            if p[3:5] != q[3:5]: d.append('size %dx%d | %dx%d' % (p[3:5] + q[3:5]))
        if p[9] != q[9]: d.append('shown %s | %s' % (p[9], q[9]))
        if '-text' in sys.argv and p[8] != q[8]: d.append('text "%s" | "%s"' % (p[8], q[8]))
        if '-clip' in sys.argv and p[6] != q[6] and (not p[6] or not q[6] or max(abs(x - y) for x, y in zip(p[6], q[6])) > 2): d.append('clip %s | %s' % (p[6], q[6]))
        if d and ('-map' in sys.argv or 'mapicons' not in k or abs(p[1] - q[1]) > 2 or abs(p[2] - q[2]) > 2): bad.append((k, d, p[5], q[5]))
    print(len(A), len(B), 'nodes; common', len(ks), 'different', len(bad), 'only A', len(oa), 'only B', len(ob), '%.0fs' % (time.time() - t0))
    grp = collections.OrderedDict()
    for k, d, m, n in bad: grp.setdefault((re.sub(r'#\d+|(?<=[:.])\d+', '*', k), tuple(d)), []).append((k, m, n))
    for (g, d), v in list(grp.items())[:N]: print('%4d  %s  %s  %x/%x' % (len(v), v[0][0][-150:], '; '.join(d), v[0][1], v[0][2]))
    for s, o in (('only A', oa), ('only B', ob)):
        c = collections.Counter(k.split(':')[0] + ':' + k.split(':')[1].split('/')[0] if ':' in k else k for k in o); print(s, c.most_common(12))
