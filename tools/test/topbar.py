# -*- coding: utf-8 -*-
"""Vanilla's top bar at every scale: does anything touch? Free rows above each icon, between icon and number, and between number and the line at the bottom.
  python tools/test/topbar.py NAME [1.0 1.1 ...]     NAME: a running test game started with --dll, without UI Overhaul Dynamic; all steps from 1.0 to 2.0 if none are given
  python tools/test/topbar.py picture.png:1.8 ...    the same for screenshots that exist already
Measure all steps: windows are drawn half a unit too high for each of their nodes when the scaled height of the screen is odd, and in the right place when it is even
(4K: even at 1.0, 1.4, 1.7 and 1.9; 1440p: even at 1.0 and 1.4). At 1.0 the bar has to look like vanilla's, where some icons touch the numbers."""
import os, sys, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from img import load
GROUPS = {'energy': 2, 'minerals': 72, 'food': 142, 'consumer goods': 216, 'alloys': 286, 'trade': 356, 'strategic': 426, 'influence': 500, 'unity': 570, 'research': 640,
          'empire size': 714, 'envoys': 784, 'starbases': 854, 'navy': 934}        # x of the group inside topbar_static; navy is 20 wider


def measure(q, s):
    """picture, scale -> {group: (above, between, below)}"""
    r = {}
    for name, x in GROUPS.items():
        c = (x + 92) * s; p = q[:int(38 * s), int(c - 27 * s):int(c + 27 * s), :3].astype(int); w = p.max(2); m = w.shape[1] // 2; ink = w - np.median(w, 1)[:, None] > 28
        above = int(np.argmax(ink[:, m - int(11 * s):m + int(11 * s)].any(1))); between = int((~ink[int(14 * s):int(24 * s)].any(1)).sum())
        bar = np.percentile(w, 20, 1); line = next(y for y in range(int(29 * s), len(w)) if bar[y] - bar[int(27 * s)] > 6)
        r[name] = above, between, line - 1 - int(np.nonzero((p[:line].min(2) > 70).any(1))[0][-1])
    return r


def show(title, r):
    a, b, c = zip(*r.values()); low = [n for n, v in r.items() if min(v) < 1]
    print('%-22s above %d-%d, between %d-%d, below %d-%d%s' % (title, min(a), max(a), min(b), max(b), min(c), max(c), '   touches: ' + ', '.join('%s %d/%d/%d' % (n, *r[n]) for n in low) if low else ''), flush=True)


def main(what, *scales):
    if ':' in what:
        for f in (what,) + scales: p, s = f.rsplit(':', 1); show(os.path.basename(p) + ' ' + s, measure(load(p), float(s)))
        return
    import game, ghost, rescale
    g = ghost.Ghost(game.pid(what)); steps = [float(s) for s in scales] or [1 + i / 10 for i in range(11)]; g.run('move:1700,1300;wait:700')
    for s in steps:
        rescale.scale(g, s + 1e-6 * (s > 1)); g.run('wait:900'); q = g.shot(); h = int(np.float32(q.shape[0]) / np.float32(s + 1e-6 * (s > 1))); show('%.1f  height %d %s' % (s, h, 'odd' if h % 2 else 'even'), measure(q, s))


if __name__ == '__main__': main(*sys.argv[1:]) if len(sys.argv) > 1 else print(__doc__)
