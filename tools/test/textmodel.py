# -*- coding: utf-8 -*-
"""Model of HdFontSample (text.fxh) in single precision with the real glyph pages:  python tools/test/textmodel.py [MODDIR] [LINES]
Puts lines of 24 random glyphs at random places, for every font, screen size and scale, and follows the shader for each pixel. Counts
  row / col   a row or column of the finished picture that is drawn twice or not at all
  cell        a pixel that looks up the wrong glyph
  line        a glyph that stands on another row of pixels than the rest of its line
  soft        a pixel for which the shader does not see that the scale has finished pictures
Must print none of them (a few seconds). Keep it in step with text.fxh and hdfont.py: it is the only test that finds a rounding error
which hits 1 line in 50."""
import collections, glob, os, re, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, os.path.join(ROOT, 'tools')); import hdfont as H
F, SHIFT = np.float32, 1 / 256
SCREENS = (3840, 2160), (2560, 1440), (3440, 1440), (3840, 1600), (5120, 2880), (2560, 1600), (1920, 1080), (1920, 1200), (1600, 900), (1366, 768)


def page(fnt):
    """-> glyph rectangles (n x 7), directory (n x ENTRY), header"""
    t = open(fnt, encoding='utf-8').read(); g = np.array(re.findall(r'char i=(\d+) x=(\d+) y=(\d+) w=(\d+) h=(\d+) l=(-?\d+) t=(-?\d+)', t), int); g = g[g[:, 3] > 0]
    d = H.pixels(next(p for p in (fnt[:-4] + '.dds', fnt[:-4] + '.tga') if os.path.exists(p)), H.FIRST + 300 * 300 * H.ENTRY); assert d[0] == int.from_bytes(b'HDT2', 'little'); pitch, cols, rows = int(d[1] >> 16), int(d[2] & 255), int(d[2] >> 8)
    assert [int(v) for v in re.search(r'scaleW=(\d+) scaleH=(\d+)', t).groups()] == [pitch * cols, pitch * rows]
    n = g[:, 2] // pitch * cols + g[:, 1] // pitch; return g, d[H.FIRST:H.FIRST + (n.max() + 1) * H.ENTRY].reshape(-1, H.ENTRY)[n].astype(np.int64), n, (pitch, cols, rows)


def axis(place, size, at, cells, pitch, cell, lead, real, step, rng):
    """one direction for many glyphs: place = pen or baseline (units), at = left edge of the rectangle on the page. Returns the pixels, which of them are
    covered, the pixel numbers p counted from the pen, whether the right cell was found, the derivative in units per pixel"""
    a = (place + lead) * real; first = np.ceil(a - .5).astype(int); last = np.ceil(a + size * real - .5).astype(int) - 1; k = first[:, None] + np.arange((last - first).max() + 1); seen = k <= last[:, None]
    total = pitch * cells; uv = lambda k: ((at[:, None] + (k + .5 - a[:, None]) / real) / total).astype(F); noise = lambda u: (u + rng.integers(-1, 2, u.shape) * np.spacing(u)).astype(F)
    u = noise(uv(k)); d = np.where(k % 2 == 0, noise(uv(k + 1)) - u, u - noise(uv(k - 1))); c = np.floor(u * F(cells) + F(.004)); pen = u * F(total) - c.astype(F) * F(pitch) + lead[:, None].astype(F); s = (k + .5).astype(F); r = F(real)
    q = np.round((s / r - pen) * F(64)) / F(64); return k, seen, np.floor(s - q * r - F(.02)).astype(int), c == cell[:, None], np.abs(d * F(total)) * r


def run(a):
    fnt, jobs, lines = a; g, book, n, (pitch, cols, rows) = page(fnt); out = collections.Counter(); bad = []
    for seed, (w, h), scale in jobs:
        rng = np.random.default_rng(seed); f = F(scale); vw, vh = int(F(w) / f), int(F(h) / f); real = w / vw, h / vh; step = int(np.floor(F(np.round((F(real[0]) + F(real[1])) * F(5)) * F(.1)) * F(10) + F(.5))); s = step / 10
        k = H.PICTURES.index(s); have = np.nonzero(book[:, 2 + 2 * k])[0]
        if not len(have): continue                       # a page of rare glyphs: large pictures only
        i = have[rng.integers(0, len(have), lines * 24)]; B = book[i]; A, C = B[:, 1 + 2 * k], B[:, 2 + 2 * k]; line = np.arange(lines).repeat(24)
        half = lambda top, m: rng.integers(20, top - 60, m) + rng.choice([0, .5, .25], m)
        x, y = half(vw, lines * 24), half(vh, lines)[line]; lead = (B[:, 0] & 255) - 128, 128 - (B[:, 0] >> 8 & 255); size, start = (A >> 24, C & 255), ((C >> 8 & 255) - 128, 128 - (C >> 16 & 255)); off = []; e = np.zeros(len(i), int)
        for j, (place, name) in enumerate(((x, 'col'), (y, 'row'))):
            px, seen, p, right, rate = axis(place, g[i, 3 + j], g[i, 1 + j], (cols, rows)[j], pitch, g[i, 1 + j] // pitch, lead[j], real[j], s, rng); q = p - start[j][:, None]; jump = (np.diff(q) != 1) & seen[:, 1:]; last = seen.sum(1) - 1
            wrong = jump.any(1) | (q[:, 0] > 0) | (np.take_along_axis(q, last[:, None], 1)[:, 0] < size[j] - 1); miss = (~right & seen).any(1); off.append((abs(real[j] - s) / .0025 + np.abs(rate - 1) * s / .01) * seen); out[name] += wrong.sum(); out['cell'] += miss.sum(); e += wrong + miss
            if j: ground = (px - p)[:, 0]; ref = np.full(lines, -1); ref[line] = ground; out['line'] += (ground != ref[line]).sum(); e += ground != ref[line]
        soft = (off[0].max(1) >= s) | (off[1].max(1) >= s); out['soft'] += soft.sum(); out['glyphs'] += len(i); e += soft
        if e.any() and len(bad) < 3: z = np.nonzero(e)[0][0]; bad.append((os.path.basename(fnt), (w, h), scale, 'U+%04X' % g[i[z], 0], float(x[z]), float(y[z])))
    return out, bad


if __name__ == '__main__':
    mod = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'build', 'mod'); lines = int(sys.argv[2]) if len(sys.argv) > 2 else 12; t0 = time.time(); tot, bad = collections.Counter(), []; jobs = []
    def arrows(target):      # the settings screen adds .1 again and again
        v = F(1)
        while v < target - .05: v = F(v + F(.1))
        return float(v)
    for scr in SCREENS:
        for s in H.PICTURES:
            if scr[1] / s >= 540: jobs += [(len(jobs) * 7 + z, scr, v) for z, v in enumerate(sorted({s, arrows(s), float(F(s) + F(2e-6))}))]
    files = sorted(f for f in glob.glob(mod + '/gfx/fonts/**/*.fnt', recursive=True))
    if not files: raise SystemExit('no glyph pages (gfx/fonts/**/*.fnt) in ' + mod)
    with ProcessPoolExecutor(8) as ex:
        for o, b in ex.map(run, [(f, jobs, lines) for f in files]): tot += o; bad += b
    print(len(files), 'pages,', len(jobs), 'screens and scales;', dict(tot), '%.0fs' % (time.time() - t0)); print(*bad[:12], sep='\n'); raise SystemExit(any(tot[k] for k in ('row', 'col', 'cell', 'line', 'soft')))
