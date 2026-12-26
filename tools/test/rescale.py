# -*- coding: utf-8 -*-
"""Change the UI scale while windows are open and after they were closed: does the game survive, and does everything look as before?
  python tools/test/game.py start NAME --dll build/native_strict     (4K, scale 1.800001; the strict build finds use of deleted windows at once)
  python tools/test/rescale.py NAME [PART/OF or "window,window"]      all windows, or for example 1/2 and 2/2 on two games at the same time
  python tools/test/rescale.py NAME "window,window" slow              the same with long waits, and what is moving does not count: for windows that differed
  python tools/test/rescale.py NAME 1/2 vanilla                       for a game without UI Overhaul Dynamic (also together with slow)
  python tools/test/rescale.py NAME "planet=click:@planet|map=key:77"  other places, for example with another interface mod
  python tools/test/rescale.py NAME 1/2 again                         the scale changes while the window is closed, and then it is opened again: is everything in it?
  python tools/test/rescale.py NAME 1/2 deep                          windows inside windows: government reform, lists of buildings, species rights ... (also with again, vanilla, slow)
Each window: open, picture, 1.5 -> 2.0 -> 1.8, picture, close, 2.0 -> 1.8. Pictures that differ go to build/test/rescale (before | after).
The places are those of UI Overhaul Dynamic in Chinese at 4K and scale 1.8; @planet and the like are found by themselves (see ghost.py) and left out if they are not in sight; the fleet and the construction ship are the player's groups 2 and 4. Other screens work too, if the game starts with the
scale that gives the same layout: 2560x1440 with 1.2. The original planet and starbase windows change their form there, at 4K only those of UI Overhaul Dynamic do.
A place called "close" is no window but the way to close one (otherwise Esc)."""
import os, re, struct, subprocess, sys, time, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import game, ghost
from img import save
OUT = os.path.join(game.WORK, 'rescale'); AWAY = (1.500001, 2.000001)
LEFT = {'situations': 201, 'government': 276, 'factions': 346, 'research': 419, 'leaders': 490, 'species': 562, 'planets': 635, 'contacts': 705, 'ships': 779, 'market': 851, 'expansion': 921, 'policies': 994, 'traditions': 1067}
WINDOWS = {**{'left %s' % n: 'click:24,%d' % y for n, y in LEFT.items()}, 'flag': 'click:55,60', 'planet': 'click:@planet', 'fleet': 'key:50', 'construction ship': 'key:52', 'science ship': 'click:@ship2',
           'starbase': 'click:@starbase', 'ship designer': 'key:120;wait:1200;click:538,1816;wait:1500;click:456,1661', 'game menu': 'key:27', 'settings': 'key:27;wait:900;click:1924,916', 'galaxy map': 'key:77'}
VANILLA = {'ship designer': 'key:120;wait:1300;click:414,1262;wait:1600;click:290,420;wait:900'}      # where this is without UI Overhaul Dynamic
def _in(first, **inner): return {k.replace('_', ' '): 'click:%s;wait:900;click:%s' % (first, v) for k, v in inner.items()}
DEEP = {**_in('55,60', reform='409,1621', population='550,1745', advisor='848,1745'), **_in('24,276', agenda='1323,1532', policies='540,1817', one_policy='540,1817;wait:700;click:229,204', factions='853,1817', ideology='1170,1817'),
        **_in('24,346', tradition='499,234', perk='2394,324'), **_in('24,419', technology='569,756', researched='960,549'), **_in('24,490', leader='690,580', assign='1884,1458'),
        **_in('24,562', rights='274,1470', one_right='274,1470;wait:700;click:1700,585', default_rights='448,1691'), **_in('24,779', add_ship='1436,1700'), **_in('24,1067', monthly_trade='1397,686', slaves='540,1813'),
        **_in('@planet', building='288,965', decisions='1817,460', planet_2='537,1833', planet_3='853,1833', planet_4='1170,1833', planet_5='1483,1833'), **_in('@starbase', defence='484,2025', armies='753,2025', shipyard='1012,2025')}
DEEP_VANILLA = {**_in('55,60', reform='424,1092', election='514,778', population='424,1182', advisor='658,1182'), **_in('24,254', agenda='1312,1052', policies='404,1257', one_policy='404,1257;wait:700;click:229,204', factions='618,1257', ideology='833,1257'),
                **_in('24,322', tradition='473,213', perk='1860,811', ambitions='420,1188'), **_in('24,394', technology='474,484', researched='803,214'), **_in('24,490', leader='654,540', assign='1767,1120'),
                **_in('24,562', rights='1763,1051', one_right='1763,1051;wait:700;click:2200,598', default_rights='1369,204'), 'add ship': 'key:120;wait:1200;click:776,658', **_in('24,1067', monthly_trade='1340,540', slaves='420,1184'),
                **_in('@planet', building='373,894', decisions='1867,489', planet_2='533,1364', planet_3='779,1364', planet_4='1024,1364', planet_5='1269,1364'), **_in('@starbase', defence='414,2055', shipyard='653,2055')}
MENU = 620, 1560, 1760, 2090      # where the game menu stands


def scale(g, v):
    """store a new scale and wait until the game has applied it and drawn some frames"""
    want = struct.pack('<f', v); gui = g.q(g.base + 0x339B510); g.write(g.q(g.q(g.base + 0x339B050) + 0x70) + 0x12C, want); t = time.time()
    while g.alive() and g.read(gui + 0x8C, 4) != want and time.time() - t < 20: time.sleep(.05)
    time.sleep(.5)


def blocks(a, b):
    h, w = a.shape[0] // 32, a.shape[1] // 32; r = (np.abs(a.astype(np.int16) - b).max(2) > 48)[:h * 32, :w * 32].reshape(h, 32, w, 32).mean((1, 3)) > .2
    r[:2, w * 9 // 10:w * 37 // 40] = False      # the red light behind the pause sign swells and fades
    return r


def closer(g):
    """Esc until the game menu appears, and once more: closes whatever is open. The first call must come while nothing is open."""
    ref = []; k = g.shot().shape[0] / 2160; m = [round(v * k) for v in MENU]; look = lambda: g.shot()[m[0]:m[1], m[2]:m[3]].astype(np.int16)
    def close():
        for _ in range(7):
            g.run('key:27;wait:450'); b = look(); ref or ref.append(b)
            if np.abs(b - ref[0]).mean() < 6 or np.corrcoef(b.ravel(), ref[0].ravel())[0, 1] > .97: return g.run('key:27;wait:450')      # what is behind the menu shines through a little
        print('cannot close the windows')
    return close


def main(name, *how):
    part = next((h for h in how if h not in ('vanilla', 'slow', 'deep', 'again')), '1/1'); slow = 'slow' in how; again = 'again' in how; esc = 'key:27;wait:500'; WINDOWS.update(VANILLA if 'vanilla' in how else {})
    if 'deep' in how: WINDOWS.clear(); WINDOWS.update(DEEP_VANILLA if 'vanilla' in how else DEEP)
    t1, t2 = (4500, 1200) if slow else (1300, 500); p = game.pid(name); g = ghost.Ghost(p); os.makedirs(OUT, exist_ok=True); bad = []
    k = g.shot().shape[0] / 2160; normal = round(1.8 * k, 1) + .000001; go = lambda s: g.run(re.sub(r'(click|move):(\d+),(\d+)', lambda m: '%s:%d,%d' % (m[1], round(int(m[2]) * k), round(int(m[3]) * k)), s))
    if '=' in part: own = dict(x.split('=', 1) for x in part.split('|')); esc = own.pop('close', esc); WINDOWS.update(own); todo = list(own)
    else: todo = list(WINDOWS)[int(part.split('/')[0]) - 1::int(part.split('/')[1])] if '/' in part else part.split(',')
    if 'deep' in how: close = closer(g); close()
    else: close = lambda: go(esc + (';key:27;wait:400' if w == 'settings' else ''))
    for w in todo:
        try: go('move:1500,2000;%s;wait:%d;move:1700,2100;wait:%d' % (WINDOWS[w], t1, t2)); a = g.shot()
        except (LookupError, subprocess.CalledProcessError) as e: print('%-18s not tested: %s' % (w, e), flush=True); continue
        if again: close()
        for v in AWAY + (normal,): scale(g, v)
        if not g.alive(): print(w, ': CRASH', 'after' if again else 'with', 'the window', 'was closed' if again else 'open'); return
        if again: go('move:1500,2000;%s;wait:%d' % (WINDOWS[w], t1))
        go('move:1690,2100;wait:60;move:1700,2100;wait:%d' % (t1 if slow else 900)); b = g.shot(); h = blocks(a, b)
        if slow: g.run('wait:900'); h &= ~blocks(b, g.shot())
        y, x = np.where(h); t = 'same' if len(y) < 3 else '%d blocks differ, x %d-%d y %d-%d' % (len(y), x.min() * 32, x.max() * 32 + 32, y.min() * 32, y.max() * 32 + 32)
        if len(y) >= 3: save(os.path.join(OUT, name + '_' + w.replace(' ', '_') + '.png'), np.concatenate([a[::2, ::2], np.full((a[::2].shape[0], 16, 3), 255, np.uint8), b[::2, ::2]], 1)); bad.append(w)
        close()
        for v in () if again else (AWAY[1], normal): scale(g, v)
        if not g.alive(): print(w, ': CRASH after the window was closed'); return
        print('%-18s %s' % (w, t), flush=True)
    print('no crash; to look at:', ', '.join(bad) or 'nothing')


if __name__ == '__main__': main(*sys.argv[1:]) if len(sys.argv) > 1 else print(__doc__)
