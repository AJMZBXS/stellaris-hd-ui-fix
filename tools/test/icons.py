# -*- coding: utf-8 -*-
"""图标效果对比：原版 | 着色器放大 | 大图（从 src/icons 还原）。只做图给人看，不改模组。

  python tools/test/icons.py 图.png 放大倍数 文件 [文件 ...]      文件写 gfx/interface/icons/ 后面的部分，不带 .dds
  python tools/test/icons.py 图.png 放大倍数 worst [从第几个] [几个]   按误差从大到小看，检查有没有画错。数据来自 assets/icons/report.txt

每个图标按 1.8 倍界面缩放的实际大小画，再整体放大几倍方便看。
“着色器放大”是 src/gfx/FX/hd_sprite.fxh 里 HdEnlarge 的逐步复刻，改了着色器要一起改这里的 shader()。"""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, os.path.join(ROOT, 'tools')]
import hdfont, hdhide, hdicons
from hdicons import HOME, WORK, cubic, dds, grid
from img import save
GAME = hdicons.GAME; SCALE, BACK = 1.8, (30, 38, 36)


def vanilla(a, H, W, s):
    """原版：对未乘透明度的颜色做双线性"""
    t, u, v = grid(a, H, W, s); u, v = u[..., None], v[..., None]
    c = (t(0, 0) * (1 - u) + t(1, 0) * u) * (1 - v) + (t(0, 1) * (1 - u) + t(1, 1) * u) * v
    return np.concatenate([c[..., :3] * c[..., 3:], c[..., 3:]], 2)


def smooth(a, b, x): t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)


def shader(a, H, W, s, sharp=.35, cubic=.5):
    """hd_sprite.fxh 的 HdEnlarge。周围四个点差不多的地方，着色器直接用普通采样"""
    tex, fx, fy = grid(np.concatenate([a[..., :3] * a[..., 3:], a[..., 3:]], 2), H, W, s); K = np.array([.5, 1, .5, .7])
    T = {(i, j): tex(i, j) for j in range(-1, 3) for i in range(-1, 3)}; L = {k: v @ K for k, v in T.items()}; dx = dy = edge = jx = jy = jz = 0
    for ox, oy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        A, B, C, D, E = [L[ox + i, oy + j] for i, j in ((0, -1), (-1, 0), (0, 0), (1, 0), (0, 1))]; gx, gy = D - B, E - A
        q = lambda g, m, n: np.clip(abs(g) / np.maximum(np.maximum(abs(m), abs(n)), .05), 0, 1) ** 2
        dx, dy, edge = dx + gx * w, dy + gy * w, edge + (q(gx, D - C, C - B) + q(gy, E - C, C - A)) * w; jx, jy, jz = jx + gx * gx * w, jy + gy * gy * w, jz + gx * gy * w
    n = dx * dx + dy * dy; flat = n < 3e-5; n = np.maximum(n, 3e-5) ** -.5; dx, dy = np.where(flat, 1, dx * n), np.where(flat, 0, dy * n)
    coh = smooth(.7, .98, np.sqrt((jx - jy) ** 2 + 4 * jz * jz) / np.maximum(jx + jy, 1e-6)); edge = (edge * .5) ** 2 * coh
    lx, ly, lob = 1 + (1 / np.maximum(abs(dx), abs(dy)) - 1) * edge, 1 - .5 * edge, .5 - .29 * edge; c = tot = 0
    for i, j in ((0, -1), (1, -1), (-1, 0), (0, 0), (1, 0), (2, 0), (-1, 1), (0, 1), (1, 1), (2, 1), (0, 2), (1, 2)):
        x, y = i - fx, j - fy; d2 = np.minimum(((x * dx + y * dy) * lx) ** 2 + ((y * dx - x * dy) * ly) ** 2, 1 / lob)
        w = (1.5625 * (.4 * d2 - 1) ** 2 - .5625) * (lob * d2 - 1) ** 2; c, tot = c + T[i, j] * w[..., None], tot + w
    near = [T[k] for k in ((0, 0), (1, 0), (0, 1), (1, 1))]; lo, hi = np.min(near, 0), np.max(near, 0)
    def cub(f): g = 1 - f; a, d, b = -cubic * f * g * g, -cubic * g * f * f, ((2 - cubic) * f + cubic - 3) * f * f + 1; return a, b, 1 - a - b - d, d
    def spl(f): g = 1 - f; a, d, b = g ** 3 / 6, f ** 3 / 6, (4 - 6 * f * f + 3 * f ** 3) / 6; return a, b, 1 - a - b - d, d
    both = lambda f: sum(T[i - 1, j - 1] * (f(fx)[i] * f(fy)[j])[..., None] for i in range(4) for j in range(4))
    k = (smooth(.08, .3, np.minimum(abs(dx), abs(dy))) * coh)[..., None]; c = np.clip(both(cub) * (1 - k) + c / tot[..., None] * k, lo, hi)
    d = (c - both(spl)) * sharp * smooth(.03, .12, (hi - lo).max(2))[..., None] * min(max((s - 1) * 4, 0), 1)
    share = np.clip(np.where(d > 0, hi - c, c - lo) / np.maximum(abs(d), .0005), 0, 1); w = abs(d) * K
    c = np.clip(np.clip(c + d * ((share * w).sum(2) / np.maximum(w.sum(2), 1e-6))[..., None], lo - .02, hi + .02), 0, 1); a0, a1 = np.ones(c.shape[:2] + (3,)), np.zeros(c.shape[:2] + (3,))
    for t in near: ok = t[..., 3:] > .02; v = t[..., :3] / np.maximum(t[..., 3:], .02); a0, a1 = np.where(ok, np.minimum(a0, v), a0), np.where(ok, np.maximum(a1, v), a1)
    c = np.concatenate([np.clip(c[..., :3], np.minimum(a0, a1) * c[..., 3:], a1 * c[..., 3:]), c[..., 3:]], 2)
    plain = sum(t * w[..., None] for t, w in zip(near, ((1 - fx) * (1 - fy), fx * (1 - fy), (1 - fx) * fy, fx * fy)))
    return np.where((hi - lo).max(2, keepdims=True) <= .03, plain, c)


def text(im, x, y, t, px):
    F = text.font = getattr(text, 'font', None) or hdfont.Font(GAME + '/gfx/fonts/NotoSansCJKsc-Regular.otf'); g = [F.index(ord(c)) for c in t]
    for (l, top, b), a in zip(F.render(g, px, True, 0., True), F.advances(g, px)):
        if b.size: q = im[y - top:y - top + b.shape[0], x + l:x + l + b.shape[1]]; q[:] = q + (235 - q) * (b[:q.shape[0], :q.shape[1], None] / 255.)
        x += a


def pictures(names):
    """文件 -> (原图, 大图：乘好透明度的 RGBA)。没有大图的给 None"""
    rec = hdicons.records(); data = {r[0]: (r, d) for r, d in zip(rec, hdicons.stored(rec))}; same = {r[-1]: r[0] for r in rec}; out = []
    for f in names:
        a = dds(GAME + '/' + f); g = data.get(same.get(hdicons.crc(GAME + '/' + f))); b = None
        if g: b = hdhide.decode(g[1], hdhide.lines())
        out.append((a, b, g[0][3] if g else '-'))
    return out


def sheet(out, zoom, names, notes=None, across=1600):
    paint = lambda c: np.clip(c[..., :3] * 255 + np.array(BACK) * (1 - c[..., 3:]), 0, 255).repeat(zoom, 0).repeat(zoom, 1); cells = []
    for k, (f, (a, b, how)) in enumerate(zip(names, pictures(names))):
        h, w = a.shape[:2]; H, W = int(round(h * SCALE)), int(round(w * SCALE)); v = [paint(vanilla(a, H, W, SCALE)), paint(shader(a, H, W, SCALE))] + ([paint(cubic(b, H, W))] if b is not None else [])
        x = np.full((H * zoom + 28, sum(p.shape[1] + 6 for p in v) + 14, 3), BACK, float); text(x, 2, 18, os.path.basename(f)[:-4][:int(x.shape[1] / 9)] + (' ' + notes[k] if notes else ''), 14); q = 2
        for p in v: x[24:24 + p.shape[0], q:q + p.shape[1]] = p; q += p.shape[1] + 6
        cells.append(x)
    rows, row = [], []
    for c in cells + [None]:
        if c is None or row and sum(r.shape[1] for r in row) + c.shape[1] > across: h = max(r.shape[0] for r in row); g = np.full((h, max(across, sum(r.shape[1] for r in row)), 3), BACK, float); x = 0; [g.__setitem__(np.s_[:r.shape[0], sum(t.shape[1] for t in row[:i]):sum(t.shape[1] for t in row[:i + 1])], r) for i, r in enumerate(row)]; rows.append(g); row = []
        if c is not None: row.append(c)
    W = max(r.shape[1] for r in rows); save(out, np.concatenate([np.pad(r, ((0, 0), (0, W - r.shape[1]), (0, 0))) for r in rows], 0).astype(np.uint8)); print(out)


if __name__ == '__main__':
    if len(sys.argv) < 4: raise SystemExit(__doc__)
    if sys.argv[3] == 'worst':
        i, n = [int(v) for v in (sys.argv[4:] + ['0', '40'][len(sys.argv) - 4:])[:2]]; L = [l.rstrip('\n').split('\t') for l in open(WORK + '/report.txt', encoding='utf-8')]; L = [l for l in L if float(l[2]) < 9][i:i + n]; sheet(sys.argv[1], int(sys.argv[2]), [l[1] for l in L], ['%s %s/%s' % (l[0], l[2][1:], l[3][1:]) for l in L])
    else: sheet(sys.argv[1], int(sys.argv[2]), [f if f.startswith('gfx/') else HOME + f + '.dds' for f in sys.argv[3:]])
