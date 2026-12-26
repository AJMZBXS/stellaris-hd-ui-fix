# -*- coding: utf-8 -*-
"""Do two games show the same thing, apart from sharpness? Finds missing, wrong, moved or garbled pictures and text by themselves.
  python tools/test/same.py A.png B.png                                                   two pictures
  python tools/test/same.py GAME_A GAME_B "planet=click:@planet|map=key:77"               opens each window in both games (at the same time), compares, closes it again with Escape
Sharpening keeps the mean colour of a small area, so both pictures are averaged over blocks of 12 pixels; a block counts when the means differ clearly.
Groups of such blocks are listed as x0,y0-x1,y1; pairs go to build/test/same (left A, right B). What moves by itself (space, portraits, shine) is listed too: look at it."""
import os, subprocess, sys, numpy as np
from scipy import ndimage as nd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from img import load, save
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'build', 'test', 'same'); N = 12


def groups(a, b, limit=14.):
    h, w = min(a.shape[0], b.shape[0]) // N, min(a.shape[1], b.shape[1]) // N; f = lambda x: x[:h * N, :w * N, :3].astype(np.float32).reshape(h, N, w, N, 3).mean((1, 3))
    d = np.abs(f(a) - f(b)).max(2) > limit; l, n = nd.label(nd.binary_dilation(d, iterations=2)); r = []
    for i, s in enumerate(nd.find_objects(l), 1): r.append((int((d[s] & (l[s] == i)).sum()), s[1].start * N, s[0].start * N, s[1].stop * N, s[0].stop * N))
    return sorted(r, reverse=True)


def tell(name, a, b):
    g = groups(a, b); big = [x for x in g if x[0] >= 4]
    print('%-14s %4d blocks  %s' % (name, sum(x[0] for x in g), '  '.join('%d:%d,%d-%d,%d' % x for x in big[:7]) or 'same'), flush=True); return big


def main(a, b, places=''):
    if a.endswith('.png'): tell('', load(a), load(b)); return
    os.makedirs(OUT, exist_ok=True)
    for w in places.split('|'):
        n, c = w.split('=', 1); f = [os.path.join(OUT, '%s_%s.png' % (n, x)) for x in (a, b)]
        [os.remove(y) for y in f if os.path.exists(y)]          # no old picture may stand in for a new one
        p = [subprocess.Popen([sys.executable, os.path.join(HERE, 'game.py'), 'do', x, 'move:2000,1700;%s;wait:1700;move:2010,1710;wait:900;shot:%s;key:27;wait:900' % (c, y)], stdout=subprocess.DEVNULL) for x, y in zip((a, b), f)]
        [x.wait() for x in p]; tell(n, *map(load, f)) if all(map(os.path.exists, f)) else print('%-14s NOT COMPARED, a picture is missing' % n, flush=True)


if __name__ == '__main__': main(*sys.argv[1:]) if len(sys.argv) > 2 else print(__doc__)
