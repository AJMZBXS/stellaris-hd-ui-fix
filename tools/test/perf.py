# -*- coding: utf-8 -*-
"""What does the mod cost while playing? Two test games, without and with it, are measured in turns in the same places.
  python tools/test/perf.py VAN NEW                       the places below (Chinese, 4K at 1.8 or 2560x1440 at 1.2, without UI Overhaul Dynamic)
  python tools/test/perf.py VAN NEW "name=commands|..."   other places (commands: see ghost.py)
  python tools/test/perf.py VAN NEW speed 20              how fast the time runs at the highest speed: the dates before and after, as a picture
Before: the same save in both, started with --normal. In settings.txt of both profiles refreshCap=1000 and vsync=no, in pdx_settings.txt vsync enabled=no, or the limit is measured.
While one game is measured the other one is held, a few seconds at a time, and the order is A B B A, so a busier computer hits both.
  fps        frames per second without any limit
  card ms    time the graphics card works on one frame
  main ms    time the main thread of the game needs for one frame; all ms = all its threads together
Frames are counted where the game hands them over (IDXGISwapChain::Present), in the test games only. The pictures in build/test/perf show what was measured."""
import ctypes as C, os, struct, sys, time, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import game, ghost, rescale, soak
from img import save
P, U = C.c_void_p, C.c_uint; k, u, nt, pdh = ghost.k, ghost.u, C.WinDLL('ntdll'), C.WinDLL('pdh'); OUT = os.path.join(game.WORK, 'perf')
k.OpenThread.restype = P; k.GetThreadTimes.argtypes = k.GetProcessTimes.argtypes = [P] * 5; nt.NtSuspendProcess.argtypes = nt.NtResumeProcess.argtypes = [P]
PLACES = {'system': '', 'planet': 'click:3500,550', 'technology': 'click:24,394', 'policies': 'click:24,254;wait:900;click:404,1257', 'colonies': 'click:24,562', 'ship designer': rescale.VANILLA['ship designer'],
          'galaxy map': 'key:77;wait:1500', 'galaxy map, far': ';'.join(['wheel:1920,1080,-10;wait:500'] * 3)}
OPEN = ('system', 'galaxy map', 'galaxy map, far')                       # no windows, nothing to close


def present():
    """(address, content) of the entry for Present in the table of functions of every swap chain: libraries of Windows sit at the same place in all programs until the next restart"""
    class Desc(C.Structure): _fields_ = [(n, U) for n in 'w h num den fmt scan scaling samples quality usage buffers'.split()] + [('window', P), ('windowed', C.c_int), ('effect', U), ('flags', U)]
    u.CreateWindowExW.restype = P; u.CreateWindowExW.argtypes = [U, C.c_wchar_p, C.c_wchar_p, U] + [C.c_int] * 4 + [P] * 4
    d = Desc(w=8, h=8, fmt=28, samples=1, usage=0x20, buffers=1, windowed=1, window=u.CreateWindowExW(0, 'Static', None, 0x80000000, 0, 0, 8, 8, None, None, None, None)); swap, dev = P(), P()      # a window that is never shown
    r = C.WinDLL('d3d11').D3D11CreateDeviceAndSwapChain(None, 1, None, 0, None, 0, 7, C.byref(d), C.byref(swap), C.byref(dev), None, None)
    if r: raise SystemExit('no swap chain: %08X' % (r & 0xFFFFFFFF))
    at = C.cast(swap, C.POINTER(P))[0] + 8 * 8; return at, P.from_address(at).value


class Raw(C.Structure): _fields_ = [('status', U), ('time', U * 2), ('first', C.c_longlong), ('second', C.c_longlong), ('multi', U)]
class Item(C.Structure): _fields_ = [('name', C.c_wchar_p), ('raw', Raw)]


class Card:
    """time that the 3D engines have worked for one program so far, and the clock it is measured against (both in 100 ns)"""
    def __init__(s):
        s.q, s.c = P(), P(); pdh.PdhOpenQueryW(None, None, C.byref(s.q)); r = pdh.PdhAddEnglishCounterW(s.q, r'\GPU Engine(*)\Utilization Percentage', None, C.byref(s.c))
        if r: raise SystemExit('no counter for the graphics card: %08X' % (r & 0xFFFFFFFF))

    def read(s, pid):
        n, m = U(0), U(0); pdh.PdhCollectQueryData(s.q); pdh.PdhGetRawCounterArrayW(s.c, C.byref(n), C.byref(m), None); b = C.create_string_buffer(n.value + 65536); n.value += 65536
        r = pdh.PdhGetRawCounterArrayW(s.c, C.byref(n), C.byref(m), b)
        if r: raise SystemExit('the counter of the graphics card cannot be read: %08X' % (r & 0xFFFFFFFF))
        i = [x.raw for x in C.cast(b, C.POINTER(Item))[:m.value] if x.name.startswith('pid_%d_' % pid) and x.name.endswith('engtype_3D')]
        return sum(x.first for x in i), max((x.second for x in i), default=0)


class Meter:
    def __init__(s, name, entry, card):
        s.name, s.pid, s.card, s.held = name, game.pid(name), card, False; g = s.g = ghost.Ghost(s.pid); at, own = entry; was = g.q(at)
        if was != own: print(name, ': Present is not the function of Windows here (%x, normally %x): this game was measured before, or an overlay has changed it' % (was, own))
        m = k.VirtualAllocEx(g.h, None, 0x1000, 0x3000, 0x40)                 # lock inc [count]; jmp [real]
        g.write(m, b'\xF0\x48\xFF\x05' + struct.pack('<i', 0x40 - 8) + b'\xFF\x25' + struct.pack('<i', 0x48 - 14)); g.write(m + 0x40, struct.pack('<QQ', 0, was)); g.write(at, struct.pack('<Q', m), True); s.count = m + 0x40
        s.thread = k.OpenThread(0x40, False, u.GetWindowThreadProcessId(g.hwnd, None))

    def limit(s, ms):
        """the pause that ghost.py puts into every look for messages"""
        for at in (s.g.mem + 0x600, s.g.mem + 0x660):
            if s.g.read(at + 10, 1) == b'\xB9': s.g.write(at + 11, struct.pack('<I', ms))

    def hold(s, yes=True):
        if s.held != yes: (nt.NtSuspendProcess if yes else nt.NtResumeProcess)(s.g.h); s.held = yes

    def cpu(s):
        t = (C.c_uint64 * 4)(); a = C.addressof(t); r = []
        for f, h in ((k.GetThreadTimes, s.thread), (k.GetProcessTimes, s.g.h)): f(h, a, a + 8, a + 16, a + 24); r.append(t[2] + t[3])
        return r

    def measure(s, seconds):
        a = time.perf_counter(), s.g.q(s.count), s.cpu(), s.card.read(s.pid); time.sleep(seconds); b = time.perf_counter(), s.g.q(s.count), s.cpu(), s.card.read(s.pid)
        n = max(b[1] - a[1], 1); fps = n / (b[0] - a[0]); load = (b[3][0] - a[3][0]) / max(b[3][1] - a[3][1], 1)
        return fps, load * 1000 / fps, (b[2][0] - a[2][0]) / 1e4 / n, (b[2][1] - a[2][1]) / 1e4 / n, load * 100


def turns(a, b, times=2):
    """a b b a ..., the other one held"""
    for x in (a, b, b, a) * times:
        (b if x is a else a).hold(); x.hold(False); yield x


def main(van, new, *how):
    os.makedirs(OUT, exist_ok=True); entry = present(); card = Card(); a, b = pair = [Meter(n, entry, card) for n in (van, new)]; h = a.g.shot().shape[0]; f = h / 2160
    scaled = lambda c: ';'.join('%s:%s' % (n, ','.join([str(round(int(x) * f)) for x in v.split(',')[:2]] + v.split(',')[2:])) if n in ('click', 'move', 'wheel') else '%s:%s' % (n, v) for n, _, v in (q.partition(':') for q in c.split(';')) if n)
    places = dict(x.split('=', 1) for x in how[0].split('|')) if how and '=' in how[0] else PLACES
    try:
        for m in pair: m.limit(0)
        if how and how[0] == 'speed': return speed(a, b, float(how[1]) if len(how) > 1 else 20, f)
        print('%-18s %22s %24s %24s %24s' % ('', 'fps', 'card ms', 'main ms', 'all ms')); print('%-18s' % '' + ' %7s %7s %7s' % ('without', 'with', '') * 4)
        for name, c in places.items():
            for m, o in ((a, b), (b, a)):
                o.hold(); m.hold(False); m.g.run(scaled('move:1500,2000;' + c + ';wait:1600;move:1700,2100;wait:500')); save(os.path.join(OUT, '%s_%s.png' % (name.replace(', ', '_').replace(' ', '_'), m.name)), m.g.shot()[::2, ::2])
            r = {a: [], b: []}
            for m in turns(a, b): time.sleep(.35); r[m].append(m.measure(1.4))
            v, w = (np.median(r[m], 0) for m in pair); s = max(np.ptp([x[1] for x in r[m]]) for m in pair)
            print('%-18s' % name + ''.join(' %7.*f %7.*f %+6.1f%%' % (d, v[i], d, w[i], 100 * (w[i] / v[i] - 1)) for i, d in ((0, 0), (1, 2), (2, 2), (3, 2))) + '   load of the card %.0f / %.0f %%, card ms vary by %.2f' % (v[4], w[4], s), flush=True)
            if name not in OPEN:
                for m, o in ((a, b), (b, a)): o.hold(); m.hold(False); m.g.run('key:27;wait:500')
    finally:
        for m in pair: m.hold(False); m.limit(14)


def speed(a, b, seconds, f):
    """no event may stop the time: the player only watches (console: observe)"""
    x, y, w, h = (round(v * f) for v in soak.DATE); rows = {a: [], b: []}
    for m, o in ((a, b), (b, a)): o.hold(); m.hold(False); soak.console(m.g, 'observe'); m.g.run('key:32;wait:300' + ';key:107;wait:150' * 4 + ';wait:1500;key:32;wait:500'); rows[m].append(m.g.shot(None, (x, y, w, h)))
    for m in turns(a, b): time.sleep(.3); m.g.run('key:32'); r = m.measure(seconds); m.g.run('key:32;wait:500'); rows[m].append(m.g.shot(None, (x, y, w, h))); print('%-10s fps %6.1f  card %5.2f ms  main %5.2f ms  all %6.2f ms' % (m.name, *r[:4]), flush=True)
    p = os.path.join(OUT, 'speed.png'); save(p, np.concatenate([np.concatenate(rows[m], 1) for m in (a, b)], 0)); print('the dates, first row without, second row with the mod:', p)


if __name__ == '__main__': main(*sys.argv[1:]) if len(sys.argv) > 2 else print(__doc__)
