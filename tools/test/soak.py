# -*- coding: utf-8 -*-
"""A long run: the game plays by itself at the highest speed while windows are opened and closed and the UI scale is changed again and again.
  python tools/test/game.py start NAME --dll --normal          (the normal build: the strict one keeps all memory that is given back)
  python tools/test/soak.py NAME MINUTES [vanilla] [still] ["@places.txt"]
                                                               vanilla = without UI Overhaul Dynamic; still = without changes of the scale, to compare the memory;
                                                               @places.txt = "name=commands|name=commands" for a set of mods whose windows are opened elsewhere
The computer takes over the player's empire (console: human_ai), so that no event waits for an answer. Every half minute one line: number of changes, private memory,
video memory, lines in error.log, share of the pixels of the date (4K, 1.8) that changed since the last line (0 = the game stands still)."""
import ctypes as C, os, random, re, subprocess, sys, time, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import game, ghost, rescale
DATE = (3565, 4, 160, 26); NORMAL = 1.800001; SCALES = (1.000001, 1.200001, 1.500001, 1.700001, 2.000001)


class Counters(C.Structure): _fields_ = [('cb', C.c_uint32), ('faults', C.c_uint32)] + [(n, C.c_size_t) for n in ('peak', 'work', 'pp', 'p', 'pn', 'n', 'page', 'peakpage', 'private')]


def memory(g, pid):
    c = Counters(); c.cb = C.sizeof(c); C.WinDLL('psapi').GetProcessMemoryInfo(C.c_void_p(g.h if isinstance(g.h, int) else g.h.value), C.byref(c), c.cb)
    r = subprocess.run(['powershell', '-NoProfile', '-Command', r"((Get-Counter '\GPU Process Memory(pid_%d_*)\Dedicated Usage').CounterSamples | Measure-Object CookedValue -Sum).Sum" % pid], capture_output=True, text=True, creationflags=0x08000000).stdout.strip()
    return c.private / 2 ** 20, float(r or 0) / 2 ** 20


def console(g, *lines): g.run('key:192;wait:500;' + ';'.join('text:%s;wait:150;key:13;wait:250' % l for l in lines) + ';key:192;wait:400')


def main(name, minutes, *how):
    p = game.pid(name); g = ghost.Ghost(p); log = os.path.join(game.WORK, name, 'logs', 'error.log'); lines = lambda: open(log, 'rb').read().count(b'\n'); rnd = random.Random(5); n = stops = 0
    places = {**rescale.WINDOWS, **(rescale.VANILLA if 'vanilla' in how else {})}; f = [h[1:] for h in how if h[0] == '@']
    if f: places = dict(x.split('=', 1) for x in open(f[0], encoding='utf-8').read().strip().split('|'))
    places = {k: v for k, v in places.items() if k not in ('settings', 'game menu', 'menu', 'galaxy map', 'map')}
    try: g.at('planet')                                                       # while the time still stands: nothing may change during the search
    except LookupError: pass
    console(g, 'human_ai'); g.run('key:32;wait:300' + ';key:107;wait:150' * 4); last = g.shot(None, DATE)
    t0 = time.time(); said = 0; print('%5s %8s %10s %10s %8s %6s' % ('min', 'changes', 'memory MB', 'video MB', 'errors', 'date'))
    def step():
        nonlocal n, stops, last, said
        if time.time() - said > 30:
            now = g.shot(None, DATE); m = memory(g, p); print('%5.1f %8d %10.0f %10.0f %8d %5.1f%%' % ((time.time() - t0) / 60, n, *m, lines(), 100 * (np.abs(now.astype(int) - last).max(2) > 40).mean()), flush=True); last = now; said = time.time()
        try: g.run('move:1500,2000;%s;wait:700' % rnd.choice(list(places.values())))
        except (LookupError, subprocess.CalledProcessError): pass             # no such entry in sight
        if 'still' not in how:
            for v in (rnd.choice(SCALES), NORMAL): rescale.scale(g, v); n += 1
        g.run('key:27;wait:350'); d = g.shot(None, DATE); time.sleep(.6)
        if np.abs(g.shot(None, DATE).astype(int) - d).max() < 40: g.run('key:32;wait:200'); stops += 1      # an event or a window has stopped the time
    while time.time() - t0 < float(minutes) * 60 + 1:
        try: step()
        except (OSError, ValueError):                                         # nothing to read, or an empty picture
            if g.alive(): raise
        if not g.alive(): print('THE GAME IS GONE after %.1f minutes and %d changes: a crash, or somebody has stopped it (does "game.py guard" say so?)' % ((time.time() - t0) / 60, n)); return
    g.run('key:32'); print('still running after %.1f minutes and %d changes of the scale; time was stopped %d times' % ((time.time() - t0) / 60, n, stops))


if __name__ == '__main__': main(*sys.argv[1:]) if len(sys.argv) > 2 else print(__doc__)
