# -*- coding: utf-8 -*-
"""Other languages and resolutions, each against vanilla: is the layout the same, is anything missing or garbled?
  python tools/test/matrix.py l_german:3840x2160:1.8 l_russian:2560x1440:1.3 ...      language:size:scale; as many cases as you like, two at a time if there is memory, about two minutes each
  python tools/test/matrix.py --mod DIR DIR -- l_english:3840x2160:1.8                other mods in both games, loaded after ours
For every case it starts vanilla and build/mod (no DLL, no UI Overhaul Dynamic) with the player's newest save, compares all view nodes and texts, then pictures of some windows over
the galaxy map. Differences that belong to us (input boxes, top bar) are not listed. Pairs of pictures (vanilla | ours) go to build/test/matrix."""
import os, re, subprocess, sys, time, numpy as np
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import game, same
from img import load, save
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(game.WORK, 'matrix'); TOOL = [sys.executable, os.path.join(HERE, 'game.py')]
KNOWN = r'main\.gui:topbar_static|class 142792ca0 142798598|musicplayer_window'       # ours: the top bar, the input boxes; the music is different every time
WINDOWS = {'map': '', 'F1': 'key:112', 'F3': 'key:114', 'F8': 'key:119', 'planet': 'key:49', 'fleet': 'key:50'}


def run(*a): r = subprocess.run(list(a), capture_output=True, text=True, encoding='utf-8', errors='replace'); return (r.stdout + r.stderr).strip()


def half(n, key, x, w, h):
    """one game: start, save the layout, the pictures and the errors, stop"""
    up = run(*TOOL, 'start', n)
    try:
        if 'ready' not in up: return up
        time.sleep(3); run(*TOOL, 'do', n, 'key:77;wait:4000;move:%d,%d;wait:900' % (w * 5 // 8, h * 2 // 3)); run(sys.executable, os.path.join(HERE, 'layout.py'), '-dump', n, os.path.join(OUT, '%s_%s.pkl' % (key, x)))
        for k, v in WINDOWS.items(): run(*TOOL, 'do', n, '%swait:2000;shot:%s%s' % (v and v + ';', os.path.join(OUT, '%s_%s_%s.png' % (key, k, x)), v and ';key:27;wait:700'))
    finally: run(*TOOL, 'stop', n); time.sleep(5)


def case(c, mods):
    lang, size, scale = c.split(':'); key = '%s_%s_%s' % (lang[2:], size, scale); a, b = 'mv_' + key, 'mo_' + key; say = [c]; w, h = map(int, size.split('x'))
    for n, m in ((a, mods), (b, [os.path.join(game.ROOT, 'build', 'mod')] + mods)): run(*TOOL, 'profile', n, *(['--mod', *m] if m else ['--vanilla']), '--size', size, '--scale', '%.6f' % (float(scale) + 1e-6), '--lang', lang)
    bad = [x for x in (half(a, key, 'v', w, h), half(b, key, 'o', w, h)) if x]
    if bad: return '\n'.join(say + bad)
    f = [os.path.join(OUT, '%s_%s.pkl' % (key, x)) for x in 'vo']; say += ['  ' + x[:210] for x in run(sys.executable, os.path.join(HERE, 'layout.py'), *f, '60', '-text').split('\n') if not re.search(KNOWN, x)]; [os.remove(x) for x in f]
    for k in WINDOWS:
        f = [os.path.join(OUT, '%s_%s_%s.png' % (key, k, x)) for x in 'vo']; p, q = map(load, f); g = same.groups(p, q); big = [x for x in g if x[0] >= 4]
        say.append('  picture %-4s %d blocks  %s' % (k, sum(x[0] for x in g), '  '.join('%d:%d,%d-%d,%d' % x for x in big[:6]) or 'same')); save(f[0][:-6] + '.png', np.concatenate([p, np.full((p.shape[0], 8, 3), 255, np.uint8), q], 1)); [os.remove(x) for x in f]
    e = [set(re.sub(r'^\[[\d:]+\]', '', x) for x in open(os.path.join(game.WORK, n, 'logs', 'error.log'), encoding='utf-8', errors='replace')) for n in (a, b)]; say.append('  lines in error.log only with ours: %s' % (sorted(e[1] - e[0])[:4] or 'none'))
    return '\n'.join(say)


if __name__ == '__main__':
    args = sys.argv[1:]; mods = []
    if '--mod' in args: i = args.index('--'); mods = args[1:i]; args = args[i + 1:]
    if not args: raise SystemExit(__doc__)
    os.makedirs(OUT, exist_ok=True); game.mirror('')            # one mirror for all, made before the games start at the same time
    with ThreadPoolExecutor(2 if game.room() > 45 else 1) as ex:
        for r in ex.map(lambda c: case(c, mods), args): print(r, flush=True)
