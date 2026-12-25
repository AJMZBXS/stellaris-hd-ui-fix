# -*- coding: utf-8 -*-
"""英文字体的高清图集（德、法、西、葡语共用同样的字体）。

这些语言不用 TTF，原版直接画 1 倍位图字体，字形各不相同，不能随便换一种字体代替。
逐字量过位图以后，每种都找到了出处（见 SPEC）：轮廓从那里来，步进、字距、行高、亮度、阴影照抄原版，
所以排版和观感不变，只是变清晰。出处都在游戏自己的文件里，只有 malgun_goth_24 换成了开源的 Selawik，见 hdselawik.py。

  - 原版位图：RGB = K m / A，A = 1 - (1 - m)(1 - h)；m = 字形覆盖率，K = 亮度，h = 黑色阴影。
    h 由 m 经三角核（半宽 R 个单位）模糊、再乘以强度得到。
  - 1.0 倍那一档直接放原版的像素，在这个缩放下与原版完全相同。没有阴影的字体也按 8 + 8 位存，就是为了这个。
  - 位图里的步进是整数，与轮廓真实步进的差平均分到字的两侧，这样放大以后字与字的空隙仍然均匀。
"""
import hashlib
import os
import pickle
import re
import struct

import numpy as np
from scipy.ndimage import convolve1d, map_coordinates

import hdfont as H
import hdselawik
import hdtrace as T

SELAWIK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'fonts', 'selawk.ttf')
# em、up（基线上移）、slim（笔画收细）、bar（横笔画原来的粗细，只有粗横笔的字体需要）的单位是排版单位；K = 字的亮度；shade = 阴影 (半宽, 强度, 饱和方式)。
# 粗细的标准：原版在 1 倍时一行字发出的光（线性光）算 1，放大到 4K 糊开以后只剩 .7，而清晰的轮廓按实际粗细画出来有 1.25，
# 看上去又粗又亮。slim、ink 和 malgun_goth_24 的 K 就是为了把它调回 1.05~1.15，也就是原版设计时的浓淡。
SPEC = {
    'cg_16b': dict(src='gfx/fonts/cg_34', em=13.0, K=.851, shade=(4.0, 1.25, 'clip'), ink=.88),
    'malgun_goth_24': dict(src=SELAWIK, em=18.0 * 1.0265, up=.5, K=.94, slim=.30, shade=(3.0, 1.20, 'clip')),
    'juralightmedium': dict(src='gfx/fonts/Jura-VariableFont_wght.ttf', weight=500, em=36.0, up=.5, K=.831, slim=.2, shade=(4.0, 2.50, 'exp')),
    'orbitron': dict(src='gfx/fonts/Orbitron-Regular.ttf', em=28.2, slim=.3, bar=2.5),
    'orbitron_28': dict(src='gfx/fonts/Orbitron-Regular.ttf', em=22.4, up=.5, slim=.2, bar=2.0),
}
TRACE_EM = 29                                            # cg_34 的字号（像素）
CORE = [c for c in range(48, 123) if chr(c).isalnum()]


class Bitmap:
    """原版位图字体（.fnt 加 .dds / .tga）"""

    def __init__(self, base):
        t = open(base + '.fnt', encoding='latin1').read()
        g = lambda k: int(re.search(k + r'=(-?\d+)', t).group(1))
        self.size, self.line, self.base = abs(g('size')), g('lineHeight'), g('base')
        num = lambda *k: r'\s+'.join(q + r'=(-?\d+)' for q in k)
        self.ch = {q[0]: q[1:] for q in (tuple(map(int, q)) for q in re.findall('char ' + num('id', 'x', 'y', 'width', 'height', 'xoffset', 'yoffset', 'xadvance'), t))}
        self.kern = [tuple(map(int, q)) for q in re.findall('kerning ' + num('first', 'second', 'amount'), t)]
        if os.path.exists(base + '.dds'):
            d = open(base + '.dds', 'rb').read()
            h, w = struct.unpack_from('<II', d, 12)
            self.tex = np.frombuffer(d, np.uint8, w * h * 4, 128).reshape(h, w, 4)
        else:
            d = open(base + '.tga', 'rb').read()
            w, h, bits, desc = struct.unpack_from('<HHBB', d, 12)
            self.tex = np.frombuffer(d, np.uint8, w * h * bits // 8, 18 + d[0]).reshape(h, w, bits // 8)[::1 if desc & 32 else -1]

    def cell(self, cp):
        x, y, w, h = self.ch[cp][:4]
        return self.tex[y:y + h, x:x + w] / 255.0

    def layers(self, cp, K):
        """-> 字形覆盖率 m、阴影 h"""
        c = self.cell(cp)
        a = c[..., 3]
        m = np.clip(c[..., 1] * a / K, 0, 1)
        return m, np.clip(1 - (1 - a) / np.maximum(1 - m, 1e-3), 0, 1) * (m < .995)


def uni(cp):
    """字符编号 -> Unicode；128~159 是 CP1252"""
    return ord(bytes([cp]).decode('cp1252', 'replace')) if 128 <= cp < 160 else cp


# ------------------------------------------------------------ cg_16b 的轮廓 ----
def _trace(a):
    return T.trace(a)


def outline(game, src, want, cache, ex=None):
    """从大号位图 src 描出 TTF，只描 want = {字符: 墨量（em 平方）} 里的字，粗细按墨量调整。描边要一两分钟，结果缓存在 cache 目录"""
    b = Bitmap(os.path.join(game, src))
    key = hashlib.sha1(open(T.__file__, 'rb').read() + b.tex.tobytes() + repr(sorted(want)).encode()).hexdigest()[:12]
    raw = os.path.join(cache, '%s-%s.pickle' % (os.path.basename(src), key))
    cps = sorted((c for c in b.ch if c in want and b.cell(c).size and b.cell(c)[..., 3].max() > .5), key=lambda c: -b.ch[c][2] * b.ch[c][3])
    if os.path.exists(raw):
        paths = pickle.load(open(raw, 'rb'))
    else:
        paths = dict(zip(cps, (ex.map if ex else map)(_trace, [np.pad(b.cell(c)[..., 3], 1) for c in cps])))
        pickle.dump(paths, open(raw, 'wb'))
    ink = lambda c, d: abs(sum(T.area(p.P) for p in T.embolden(paths[c], d))) / TRACE_EM ** 2

    def solve(cs, lo=0.0, hi=1.2):
        w = sum(want[c] for c in cs)
        for _ in range(9):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if sum(ink(c, mid) for c in cs) < w else (lo, mid)
        return (lo + hi) / 2

    bold = solve([c for c in CORE if c in want])         # 字母和数字共用一个加粗量，笔画才会一样粗
    U, glyphs, used = 100, {}, {}
    for c in cps:
        d = bold
        if c in want and c not in CORE:                  # 笔画密的符号（% @ & 等）另算，否则会糊成一团
            d = min(bold, solve([c]) + .06)
        used[c] = d
        x, y, w, h, xo, yo, ad = b.ch[c]
        q = [[((px + xo - 1) * U, (b.base - yo + 1 - py) * U, on) for px, py, on in T._quads(p)] for p in T.embolden(paths[c], d)]
        big = max(q, key=lambda v: abs(T.area(np.array([p[:2] for p in v], float))))
        if T.area(np.array([p[:2] for p in big], float)) > 0:
            q = [v[::-1] for v in q]
        glyphs[c] = (ad * U, q)
    for c, v in b.ch.items():
        if c in want or c == 32:
            glyphs.setdefault(c, (v[6] * U, []))
    ttf = os.path.join(cache, os.path.basename(src) + '.ttf')
    T.write_ttf(ttf, glyphs, U * TRACE_EM, U * 28, -U * 6)
    return ttf, bold, used


# ------------------------------------------------------------------ 图集 ----
def _kernel(R):
    n = int(np.ceil(R))
    t = np.maximum(0, R - np.abs(np.arange(-n, n + 1.0)))
    return t / t.sum()


def _shade(m, spec, s):
    """覆盖率（四周已留空）-> 阴影"""
    R, amp, how = spec
    k = _kernel(R * s)
    q = amp * convolve1d(convolve1d(m, k, axis=0), k, axis=1)
    return np.minimum(q, 1) if how == 'clip' else 1 - np.exp(-q)


def _pair(face, plain, spec, s):
    """(left, top, 字形), (left, top, 未处理的覆盖率) -> (left, top, HxWx2)"""
    p = int(np.ceil(spec[0] * s)) + 1
    l0, t0 = min(face[0], plain[0]) - p, max(face[1], plain[1]) + p
    w = max(face[0] + face[2].shape[1], plain[0] + plain[2].shape[1]) + p - l0
    h = t0 - min(face[1] - face[2].shape[0], plain[1] - plain[2].shape[0]) + p
    out = np.zeros((2, h, w), np.float32)
    for q, (l, t, a) in enumerate((face, plain)):
        out[q, t0 - t:t0 - t + a.shape[0], l - l0:l - l0 + a.shape[1]] = a / 255.0
    return _trim(l0, t0, np.stack([out[0], _shade(out[1], spec, s)], 2))


def _trim(l, t, a):
    """0~1 的 HxWx2 -> 去掉空白边的 uint8"""
    a = np.round(a * 255).astype(np.uint8)
    y, x = np.nonzero(a.max(2) > 1)
    if not len(y):
        return l, t, np.zeros((0, 0, 2), np.uint8)
    return l + int(x.min()), t - int(y.min()), a[y.min():y.max() + 1, x.min():x.max() + 1]


def _blow(v, cp, K, s):
    """没有轮廓可用的字：把原版像素放大到 s 倍"""
    m, h = v.layers(cp, K)
    x, y, w, hh, xo, yo, ad = v.ch[cp]
    l, t = int(np.floor(xo * s)), int(np.floor((yo - v.base) * s))
    W, Hh = int(np.ceil((xo + w) * s)) - l, int(np.ceil((yo - v.base + hh) * s)) - t
    g = np.meshgrid((t + np.arange(Hh) + .5) / s - (yo - v.base) - .5, (l + np.arange(W) + .5) / s - xo - .5, indexing='ij')
    return _trim(l, -t, np.stack([map_coordinates(q, g, order=1, cval=0) for q in (m, h)], 2))


def build(game, name, out_dir, out_name, cache, ex=None):
    q = SPEC[name]
    src, em, up, K, shade, slim = q['src'], q['em'], q.get('up', 0.0), q.get('K', 1.0), q.get('shade'), q.get('slim', 0.0)
    v = Bitmap(os.path.join(game, 'gfx/fonts', name))
    note = ''
    os.makedirs(cache, exist_ok=True)
    if src == SELAWIK:
        path = hdselawik.prepare(src, os.path.join(cache, os.path.basename(src)))
    elif src.endswith('.ttf'):
        path = os.path.join(game, src)
    else:                                                # 位图来源
        path, bold, used = outline(game, src, {uni(c): q['ink'] * v.layers(c, K)[0].sum() / em ** 2 for c in v.ch if v.cell(c).size}, cache, ex)
        note = '加粗 %.2f' % bold
    font = H.Font(path, q.get('weight'))
    spare = [(H.Font(os.path.join(game, p)), z) for p, z in (('gfx/fonts/NotoSans-Regular.ttf', 1.0), ('gfx/fonts/NotoSansCJKsc-Regular.otf', 1.08))]
    cps = sorted(c for c in v.ch if c >= 32)
    has = {c for c in cps if v.cell(c).size and v.layers(c, K)[0].max() > .2}
    use = {}                                             # 字符 -> (字体, 字形号, em)
    for c in cps:
        if c in has:
            for f, z in [(font, 1.0)] + spare:
                g = f.index(uni(c)) or (f.index(c) if f is font else 0)
                if g:
                    use[c] = (f, g, em * z)
                    break
    adv = {c: v.ch[c][6] for c in cps}
    # 水平位置：步进差平分到两侧，再加一个全字体共同的偏移（由字母的墨迹中心量出）
    width, dx = {}, {}
    for f in {u[0] for u in use.values()}:
        cs = [c for c in use if use[c][0] is f]
        for c, w in zip(cs, f.widths([use[c][1] for c in cs])):
            width[c] = w * use[c][2]
    mid = lambda a, x: (a.sum(0) * (x + np.arange(a.shape[1]) + .5)).sum() / a.sum()
    ref = [c for c in CORE if c in use and use[c][0] is font]
    off = [mid(v.layers(c, K)[0], v.ch[c][4]) - mid(a / 255.0, l) / 8 - (adv[c] - width[c]) / 2 for c, (l, t, a) in zip(ref, font.render([use[c][1] for c in ref], em * 8, hint=False))]
    for c in use:
        dx[c] = float(np.median(off)) + (adv[c] - width[c]) / 2
    # 与原版逐字比较，量出不像的字（字体版本不同或者编号对错了）
    odd = []
    for f in {u[0] for u in use.values()}:
        cs = [c for c in use if use[c][0] is f]
        for c, (l, t, a) in zip(cs, [f.render([use[c][1]], use[c][2], hint=False, dx=[dx[c]], dy=up)[0] for c in cs]):
            m = v.layers(c, K)[0]
            x, y, w, h, xo, yo, ad = v.ch[c]
            z = np.zeros((h + 40, w + 40))
            i, j = v.base - yo - t + 20, l - xo + 20
            if i >= 0 and j >= 0 and i + a.shape[0] <= z.shape[0] and j + a.shape[1] <= z.shape[1]:
                z[i:i + a.shape[0], j:j + a.shape[1]] = a / 255.0
            e = np.abs(z - np.pad(m, 20)).sum() / max(m.sum(), 1)
            odd.append((round(float(e), 2), chr(uni(c))))
    img, two = {}, lambda a: np.stack([a, a * 0], 2)
    for s in H.PICTURES:
        lift, got = up * s if s == H.BASE else np.floor(up * s + .5), {}
        low = max(0, int(q['bar'] * s + .5) - int((q['bar'] - slim) * s + .5)) if 'bar' in q and s != H.BASE else 0
        for f in {u[0] for u in use.values()}:
            cs = [c for c in use if use[c][0] is f]
            a = [use[c][1] for c in cs], use[cs[0]][2] * s
            d = [dx[c] * s for c in cs]
            face = f.render(*a, hint=s != H.BASE, soft=s != H.BASE, dx=d, dy=lift, slim=slim * s, low=low)
            plain = f.render(*a, hint=False, dx=d, dy=lift) if shade else face
            got.update(zip(cs, [_pair(*z, shade, s) for z in zip(face, plain)] if shade else [(l, t, two(a)) for l, t, a in face]))
        for c in cps:
            if c in has and (s == 1 or c not in got):
                g = _blow(v, c, K, s)
                got[c] = g if shade else (g[0], g[1], two(g[2][..., 0]))
        img[s] = [got.get(c) for c in cps]
    also = {c: [uni(c)] for c in cps if 128 <= c < 160 and uni(c) not in v.ch and uni(c) != 0xFFFD}
    r = H.assemble(img, cps, [adv[c] for c in cps], v.base, v.line, out_dir, out_name, 'HD', v.size, light=K, kern=v.kern, also=also, one=True)
    r.update(note=note, odd=sorted(odd, reverse=True)[:14], blown=[chr(uni(c)) for c in cps if c in has and c not in use], spare=[chr(uni(c)) for c in use if use[c][0] is not font])
    return r


if __name__ == '__main__':                               # 单独生成，看结果用：python tools/hdlatin.py 输出目录 [字体名 ...]
    import sys
    import time
    from concurrent.futures import ProcessPoolExecutor
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with ProcessPoolExecutor(6) as ex:
        for n in sys.argv[2:] or SPEC:
            t = time.time()
            r = build(os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris'), n, sys.argv[1], n, os.path.join(root, 'build', 'cache'), ex)
            print('%-16s %.1fs %d 字 %s %s\n   最不像原版的字：%s\n   借用 Noto：%s  放大原版像素：%s' % (n, time.time() - t, r['glyphs'], r['info'], r['note'], ' '.join('%s%.2f' % (c, e) for e, c in r['odd']), ''.join(r['spare']), ''.join(r['blown'])), flush=True)
