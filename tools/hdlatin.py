# -*- coding: utf-8 -*-
"""英文字体的高清图集（德、法、西、葡语共用同样的字体），另有俄语、波兰语用的一种位图字体 cg_34。

这些语言不用 TTF，原版直接画 1 倍位图字体，字形各不相同，不能随便换一种字体代替。
逐字量过位图以后，每种都找到了出处（见 SPEC）：轮廓从那里来，步进、字距、行高、亮度、阴影照抄原版，
所以排版和观感不变，只是变清晰。出处都在游戏自己的文件里，只有 malgun_goth_24 换成了开源的 Selawik，见 hdselawik.py。

  - 原版位图：RGB = K m / A，A = 1 - (1 - m)(1 - h)；m = 字形覆盖率，K = 亮度，h = 黑色阴影。
    h 由 m 经三角核（半宽 R 个单位）模糊、再乘以强度得到。
  - 1.0 倍那一档直接放原版的像素，在这个缩放下与原版完全相同。没有阴影的字体也按 8 + 8 位存，就是为了这个。
  - 位图里的步进是整数，与轮廓真实步进的差平均分到字的两侧，这样放大以后字与字的空隙仍然均匀。
  - 字母上方的符号（é、ñ、ö 等）和字母分开微调，再整行地放到离原版最近、又不粘住字母的高度，见 _seat。
  - cg_16b 的轮廓来自大号的 cg_34，两张位图有几处不一样，一律照小的：问号、连字符重画（_own），% 放宽，ä ö ü 的两点拉开（_marks），
    k、x、s 这些步进比轮廓宽得多的字放宽，句号、逗号、冒号照原版靠近前一个字，% 和 k 也放在原版的位置（_settle）。普通字母仍然放在步进正中，间距比原版匀称。
"""
import hashlib
import os
import pickle
import re
import struct
import unicodedata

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
    'cg_34': dict(src='gfx/fonts/cg_34', em=29.0, slim=.3),       # 只有俄语、波兰语用：星图上的地名、载入画面。照它自己描，不用加粗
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
        self.tga = not os.path.exists(base + '.dds')
        if not self.tga:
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


# ------------------------------------------------- cg_16b、cg_34 的轮廓 ----
def _trace(a):
    return T.trace(a)


def _pixels(b, c):
    """大号位图里的一个字，四周空 1 像素"""
    return np.pad(b.cell(c)[..., 3], 1)


def _kind(u):
    """上方带符号的字母（é、ñ、ö、й 等）-> (符号, 是不是大写, 是不是俄文)，别的字是 None"""
    d = unicodedata.decomposition(chr(u)).split()
    return (d[1], chr(u).isupper(), u > 0x17F) if len(d) == 2 and unicodedata.combining(chr(int(d[1], 16))) == 230 else None


def _marks(q, u, v, K, z):
    """字母上方的符号挪到原版小号位图 v 里的高度：大号位图里它们离字母近，缩小以后会粘住。俄文不挪，原版小号的俄文整个高 1 个单位。
    两点（ä ö ü）的距离也照小号位图，不然缩小以后连成一条。
    q = 一个字的轮廓，z = v 的一个像素多大 -> (轮廓, 每条是不是符号, 符号的中心有多高)，分不出符号时高度是 None"""
    P = [np.array([p[:2] for p in k], float) / z for k in q]
    top = max(P, key=lambda p: abs(T.area(p)))[:, 1].max()            # 字母本身到多高
    up = [p[:, 1].min() > top - .5 for p in P]
    c = next(c for c in v.ch if uni(c) == u)
    m = v.layers(c, K)[0]                                             # 小号位图每行的墨，y = 这一行的高度
    y = v.base - v.ch[c][5] - np.arange(len(m)) - .5
    dots = (m * (y > np.ceil(top - .15))[:, None]).sum(0)
    m = m.sum(1) * (y > np.ceil(top - .15))
    a = r = 0
    for p, t in zip(P, up):                                           # 符号的面积 a，中心在 r / a 高
        n = np.roll(p, -1, 0)
        w = (p[:, 0] * n[:, 1] - n[:, 0] * p[:, 1]) * t
        a, r = a + w.sum() / 2, r + ((p[:, 1] + n[:, 1]) * w).sum() / 6
    if not (a and m.any()):
        return q, up, None
    high = (m * y).sum() / m.sum() if u < 0x180 else r / a
    far = [0.0] * len(q)
    if _kind(u)[0] == '0308' and sum(up) == 2:
        x = np.arange(len(dots)) + .5
        x -= (dots * x).sum() / dots.sum()
        want = abs((dots * x)[x > 0].sum() / dots[x > 0].sum() - (dots * x)[x < 0].sum() / dots[x < 0].sum())
        at = [(p[:, 0].min() + p[:, 0].max()) / 2 if t else 0 for p, t in zip(P, up)]
        two = [i for i, t in enumerate(up) if t]
        for i in two:
            far[i] = (want - abs(at[two[0]] - at[two[1]])) / 2 * (1 if at[i] == max(at[j] for j in two) else -1)
    return [[(px + f * z, py + (high - r / a) * z * t, on) for px, py, on in k] for k, t, f in zip(q, up, far)], up, high


def _own(v, K, dot, w):
    """cg_34 里样子不同的几个字，照小号位图 v 重画 -> {Unicode: [轮廓点列]}，排版单位，y 向上。dot = 句号的轮廓，w = 竖笔画的粗细。
    cg_34 的问号下面多一道卷尾，cg_16b 是普通的问号；连字符在 cg_34 里又细又长"""
    arc = [(3.1 - 2 * np.cos(a), 6.95 + 1.55 * np.sin(a), 2 * np.sin(a), 1.55 * np.cos(a)) for a in np.linspace(0, np.pi, 9)]
    b = np.array([[5.1, 6.95], [5.1, 5.3], [3.1, 5.2], [3.1, 3.4]])       # 从右边拐回正中，再往下
    turn = [(*((1 - t) ** 3 * b[0] + 3 * t * (1 - t) ** 2 * b[1] + 3 * t * t * (1 - t) * b[2] + t ** 3 * b[3]),
             *((1 - t) ** 2 * (b[1] - b[0]) + 2 * t * (1 - t) * (b[2] - b[1]) + t * t * (b[3] - b[2]))) for t in np.linspace(0, 1, 9)[1:]]
    line = [(1.1, 6.6, 0, 1)] + arc + turn + [(3.1, 2.65, 0, -1)]

    def side(s):
        """中心线往旁边移 s；两点之间是二次曲线，控制点在切线的交点"""
        q, out = [(x - dy / np.hypot(dx, dy) * s, y + dx / np.hypot(dx, dy) * s, dx, dy) for x, y, dx, dy in line], []
        for (x, y, a, b), (x2, y2, c, d) in zip(q, q[1:]):
            k = a * d - b * c
            out += [(x, y, 1)] + ([(x + a * ((x2 - x) * d - (y2 - y) * c) / k, y + b * ((x2 - x) * d - (y2 - y) * c) / k, 0)] if abs(k) > 1e-6 else [])
        return out + [(*q[-1][:2], 1)]
    mid = (min(p[0] for k in dot for p in k) + max(p[0] for k in dot for p in k)) / 2
    ask = [side(w / 2) + side(-w / 2)[::-1]] + [[(x + 3.1 - mid, y, on) for x, y, on in k] for k in dot]
    m = v.layers(45, K)[0]
    (x, i), (y, j) = ((a, np.nonzero(a > .1)[0]) for a in (m.max(0), m.max(1)))
    l, r = v.ch[45][4] + i[0] + 1 - x[i[0]], v.ch[45][4] + i[-1] + x[i[-1]]
    t, b = v.base - v.ch[45][5] - j[0] - 1 + y[j[0]], v.base - v.ch[45][5] - j[-1] - y[j[-1]]
    bar = [[(l, b, 1), (l, t, 1), (r, t, 1), (r, b, 1)]]
    return {63: ask, 191: [[(v.ch[63][6] - x, 7.2 - y, on) for x, y, on in k] for k in ask], 45: bar, 173: bar}


def outline(game, src, want, cache, name, ex=None, fit=True, like=None):
    """从大号位图 src 描出 name.ttf，只要 want = {字符: 墨量（em 平方）} 里的字，粗细按墨量调整（fit）。全部字描一遍要三分多钟，结果缓存在 cache 目录。
    like = (原版小号位图, 亮度, 字号)：字母上方的符号照它的高度。这时多写两个字体：带符号的字在 name_letters.ttf 里只有字母，在 name_marks.ttf 里只有符号，见 _seat"""
    b = Bitmap(os.path.join(game, src))
    key = hashlib.sha1(open(T.__file__, 'rb').read() + b.tex.tobytes()).hexdigest()[:12]
    raw = os.path.join(cache, '%s-%s.pickle' % (os.path.basename(src), key))
    cps = sorted((c for c in b.ch if b.cell(c).size and b.cell(c)[..., 3].max() > .5), key=lambda c: -b.ch[c][2] * b.ch[c][3])
    if os.path.exists(raw):
        paths = pickle.load(open(raw, 'rb'))
    else:
        print('  描英文字体的轮廓，只有第一次要做，要几分钟', flush=True)
        paths = dict(zip(cps, (ex.map if ex else map)(_trace, [_pixels(b, c) for c in cps])))
        with open(raw + '.part', 'wb') as fh:             # 写完再改名：中途断了不会留下半个文件
            pickle.dump(paths, fh)
        os.replace(raw + '.part', raw)
    cps = [c for c in cps if c in want]
    ink = lambda c, d: abs(sum(T.area(p.P) for p in T.embolden(paths[c], d))) / TRACE_EM ** 2

    def solve(cs, lo=0.0, hi=1.2):
        w = sum(want[c] for c in cs)
        for _ in range(9):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if sum(ink(c, mid) for c in cs) < w else (lo, mid)
        return (lo + hi) / 2

    bad = ''.join(chr(c) for c in cps if T.error(paths[c], _pixels(b, c)) > T.ODD)
    if like:                                             # % 在小号位图里宽得多
        wide = lambda a: (lambda i: i[-1] - i[0] + a[i[0]] + a[i[-1]] - 1)(np.nonzero(a > .1)[0])
        k = wide(like[0].layers(37, like[1])[0].max(0)) / wide(b.cell(37)[..., 3].max(0)) * TRACE_EM / like[2]
        paths = {**paths, 37: [T.Path(p.P * (k, 1), p.N) for p in paths[37]]}
    bold = solve([c for c in CORE if c in want]) if fit else 0.0         # 字母和数字共用一个加粗量，笔画才会一样粗
    U, glyphs, letters, only, marks = 100, {}, {}, {}, {}
    for c in cps:
        d = bold
        if fit and c not in CORE:                        # 笔画密的符号（% @ & 等）另算，否则会糊成一团
            d = min(bold, solve([c], -.6) + .06)
        x, y, w, h, xo, yo, ad = b.ch[c]
        q = [[((px + xo - 1) * U, (b.base - yo + 1 - py) * U, on) for px, py, on in T._quads(p)] for p in T.embolden(paths[c], d)]
        big = max(q, key=lambda v: abs(T.area(np.array([p[:2] for p in v], float))))
        if T.area(np.array([p[:2] for p in big], float)) > 0:
            q = [v[::-1] for v in q]
        if like and _kind(c):
            z = U * TRACE_EM / like[2]
            q, up, marks[c] = _marks(q, c, *like[:2], z)
            letters[c] = ad * U, [k for k, t in zip(q, up) if not t]
            # 符号抬高 3 个单位：不然自动微调会把它的顶边也拉去对齐字母的高度，ã、ñ、õ 的波浪线会变形
            only[c] = ad * U, [[(px, py + 3 * z, on) for px, py, on in k] for k, t in zip(q, up) if t]
        glyphs[c] = (ad * U, q)
    if like:
        z = U * TRACE_EM / like[2]
        l = [p[0] for p in glyphs[108][1][0]]
        for c, q in _own(*like[:2], [[(x / z, y / z, on) for x, y, on in k] for k in glyphs[46][1]], (max(l) - min(l)) / z).items():
            q = [[(x * z, y * z, on) for x, y, on in k] for k in q]
            glyphs[c] = like[0].ch[c][6] * z, [k if T.area(np.array([p[:2] for p in k])) < 0 else k[::-1] for k in q]
    for c, v in b.ch.items():
        if c in want or c == 32:
            glyphs.setdefault(c, (v[6] * U, []))
    ttf = os.path.join(cache, name + '.ttf')
    for n, g in ((ttf, glyphs), (ttf[:-4] + '_letters.ttf', letters), (ttf[:-4] + '_marks.ttf', only)):
        if g:                                            # 别的字也都要写进去，自动微调靠它们定对齐的高度
            T.write_ttf(n, {**glyphs, **g}, U * TRACE_EM, U * 28, -U * 6)
    return ttf, bold, bad, marks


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


def _layers(g, p=0):
    """几张 (left, top, 图) 放进同一个框，四周留空 p 像素 -> left, top, 每张一层"""
    l0, t0 = min(l for l, t, a in g) - p, max(t for l, t, a in g) + p
    w = max(l + a.shape[1] for l, t, a in g) + p - l0
    h = t0 - min(t - a.shape[0] for l, t, a in g) + p
    out = np.zeros((len(g), h, w), np.float32)
    for q, (l, t, a) in zip(out, g):
        q[t0 - t:t0 - t + a.shape[0], l - l0:l - l0 + a.shape[1]] = a / 255.0
    return l0, t0, out


def _pair(face, plain, spec, s):
    """(left, top, 字形), (left, top, 未处理的覆盖率) -> (left, top, HxWx2)"""
    l, t, a = _layers((face, plain), int(np.ceil(spec[0] * s)) + 1)
    return _trim(l, t, np.stack([a[0], _shade(a[1], spec, s)], 2))


def _seat(body, mark, high, roof):
    """把同一种符号（É、Ó、Ú 的重音）放到各自的字母上 -> 合成的图。字母和符号分开微调，这里只整行地挪符号，笔画仍然对齐像素。
    几个字的符号一样高，写在一起才不会忽上忽下。首先和字母之间空出一行，其次不超过 roof（再高就碰到上一行字的下伸部），再其次离原版的高度 high 最近"""
    rows = lambda g, v: g[1] - np.nonzero(g[2].max(1) > v)[0]            # 比 v 亮的各行，数字是上沿的高度
    mid = lambda g: g[1] - (g[2].sum(1) * (np.arange(len(g[2])) + .5)).sum() / g[2].sum()
    foot = [rows(m, 76)[-1] - 1 for m in mark]                           # 符号的底边
    near = np.floor(high + np.mean([f - mid(m) for m, f in zip(mark, foot)]) + .5)
    most = roof - max(rows(m, 76)[0] - f for m, f in zip(mark, foot))
    to = int(max(max(rows(b, 200)[0] for b in body) + 1, min(near, most)))
    # Ó、Ö 等圆字母顶上多出来的半行像素（不到 .8 亮）不算高度，不然整组都要再高一行；它正好在要空出来的那一行时就去掉
    both = [_layers(((bl, min(bt, to - 1), b[max(0, bt - to + 1):]), (l, t + int(to - f), a))) for (bl, bt, b), (l, t, a), f in zip(body, mark, foot)]
    return [(l, t, a.max(0) * 255) for l, t, a in both]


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


def _settle(font, gi, em, up, slim, v, c, K, d, free):
    """在 1 倍下逐像素比，找出横着放在哪里、放宽几倍最像原版 -> (右移, 几倍)。d = 从哪里找起；free = 宽度能不能变"""
    m = np.pad(v.layers(c, K)[0], 6)
    w = font.widths([gi])[0] * em

    def off(d, k):
        z = np.zeros_like(m)
        l, t, a = font.render([gi], em, dx=[d], dy=np.floor(up + .5), slim=slim, fit=[k])[0]
        i, j = v.base - v.ch[c][5] - t + 6, l - v.ch[c][4] + 6
        if not a.size or min(i, j) < 0 or i + a.shape[0] > z.shape[0] or j + a.shape[1] > z.shape[1]:
            return 9.0
        z[i:i + a.shape[0], j:j + a.shape[1]] = a / 255.0
        return ((z * np.clip(m.sum() / z.sum(), .6, 1.6) - m) ** 2).sum() / (m ** 2).sum() + .25 * (k - 1) ** 2      # 没有明显的好处就不变宽
    best = off(d, 1.0), d, 1.0
    for a, b, n in ((.25, .05, 6), (.08, .02, 4), (.03, .007, 3)):
        _, d, k = best
        best = min([best] + [(off(q, r), q, r) for r in (k + b * np.arange(-n, n + 1) if free else [1.0]) for q in d + a * np.arange(-n, n + 1) + w * (k - r) / 2])
    return best[1:]


def build(game, name, out_dir, out_name, cache, ex=None):
    q = SPEC[name]
    src, em, up, K, shade, slim = q['src'], q['em'], q.get('up', 0.0), q.get('K', 1.0), q.get('shade'), q.get('slim', 0.0)
    v = Bitmap(os.path.join(game, 'gfx/fonts', name))
    note, marks = '', {}
    os.makedirs(cache, exist_ok=True)
    if src == SELAWIK:
        path = hdselawik.prepare(src, os.path.join(cache, os.path.basename(src)))
    elif src.endswith('.ttf'):
        path = os.path.join(game, src)
    else:                                                # 位图来源
        ink = {uni(c): q.get('ink', 1) * v.layers(c, K)[0].sum() / em ** 2 for c in v.ch if v.cell(c).size}
        path, bold, bad, marks = outline(game, src, ink, cache, name, ex, 'ink' in q, (v, K, em) if 'ink' in q else None)
        whole = ''.join(chr(c) for c in marks if not marks[c])
        note = '加粗 %.2f' % bold + ('，描得不像的字：' + bad if bad else '') + ('，没分出上方符号的字：' + whole if whole else '')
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
    kinds = {}                                           # 上方带符号的字，符号和大小写都相同的归为一组
    for c in use:
        if marks.get(uni(c)):
            kinds.setdefault(_kind(uni(c)), []).append(c)
    parts = [H.Font(path[:-4] + n) for n in ('_letters.ttf', '_marks.ttf') if kinds]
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
    fit = dict.fromkeys(use, 1.0)
    for c in use:
        dx[c] = float(np.median(off)) + (adv[c] - width[c]) / 2
        u = uni(c)
        if marks and use[c][0] is font:
            if chr(u) in '.,:;!%':
                dx[c] = _settle(font, use[c][1], em, up, slim, v, c, K, dx[c], False)[0]
            elif chr(u).isalnum() and u < 0x180 and width[c] > 3 and abs(adv[c] - width[c]) > .3:
                a = int(_kind(u) and unicodedata.decomposition(chr(u)).split()[0] or '%x' % u, 16)      # é 和 e 一样宽
                a = a if a in use and adv[a] == adv[c] else c
                e, k = _settle(font, use[a][1], em, up, slim, v, a, K, float(np.median(off)) + (adv[a] - width[a]) / 2, True)
                fit[c] = float(np.clip(k, *sorted((1, adv[c] / width[c]))))      # 最多放宽到正好占满步进
                # 放宽得多的（k）放在比出来的位置，别的还是居中
                dx[c] = e + width[c] * (k - fit[c]) / 2 if fit[c] > 1.2 else float(np.median(off)) + (adv[c] - width[c] * fit[c]) / 2
    # 与原版逐字比较，量出不像的字（字体版本不同或者编号对错了）
    odd = []
    for f in {u[0] for u in use.values()}:
        cs = [c for c in use if use[c][0] is f]
        for c, (l, t, a) in zip(cs, [f.render([use[c][1]], use[c][2], hint=False, dx=[dx[c]], dy=up, fit=[fit[c]])[0] for c in cs]):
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
            draw = lambda f, cs, **k: f.render([use[c][1] for c in cs], use[cs[0]][2] * s, dx=[dx[c] * s for c in cs], dy=lift, fit=[fit[c] for c in cs], **k)
            fine = dict(hint=s != H.BASE, soft=s != H.BASE, slim=slim * s, low=low)
            face = draw(f, cs, **fine)
            plain = draw(f, cs, hint=False) if shade else face
            if kinds and f is font and s != H.BASE:
                roof = int(v.line * s) + min(t - len(a) for c, (l, t, a) in zip(cs, face) if chr(c) in 'gjpqyç')
                for g in kinds.values():
                    high = lift + s * np.mean([marks[uni(c)] for c in g])
                    for c, p in zip(g, _seat(draw(parts[0], g, **fine), draw(parts[1], g, **fine), high, roof)):
                        face[cs.index(c)] = p
            got.update(zip(cs, [_pair(*z, shade, s) for z in zip(face, plain)] if shade else [(l, t, two(a)) for l, t, a in face]))
        for c in cps:
            if c in has and (s == 1 or c not in got):
                g = _blow(v, c, K, s)
                got[c] = g if shade else (g[0], g[1], two(g[2][..., 0]))
        img[s] = [got.get(c) for c in cps]
    also = {c: [uni(c)] for c in cps if 128 <= c < 160 and uni(c) not in v.ch and uni(c) != 0xFFFD}
    r = H.assemble(img, cps, [adv[c] for c in cps], v.base, v.line, out_dir, out_name, 'HD', v.size, light=K, kern=v.kern, also=also, one=True, tga=v.tga)
    wider = sorted(((round(fit[c], 2), chr(uni(c))) for c in fit if abs(fit[c] - 1) > .03), reverse=True)
    r.update(note=note + ('，横向调整的字：' + ' '.join('%s%.2f' % q[::-1] for q in wider) if wider else ''), odd=sorted(odd, reverse=True)[:14], blown=[chr(uni(c)) for c in cps if c in has and c not in use], spare=[chr(uni(c)) for c in use if use[c][0] is not font])
    return r


if __name__ == '__main__':                               # 单独生成，看结果用：python tools/hdlatin.py 输出目录 [字体名 ...]
    import sys
    sys.stdout.reconfigure(errors='replace')
    import time
    from concurrent.futures import ProcessPoolExecutor
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with ProcessPoolExecutor(6) as ex:
        for n in sys.argv[2:] or SPEC:
            t = time.time()
            r = build(os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris'), n, sys.argv[1], n, os.path.join(root, 'build', 'cache'), ex)
            print('%-16s %.1fs %d 字 %s %s\n   最不像原版的字：%s\n   借用 Noto：%s  放大原版像素：%s' % (n, time.time() - t, r['glyphs'], r['info'], r['note'], ' '.join('%s%.2f' % (c, e) for e, c in r['odd']), ''.join(r['spare']), ''.join(r['blown'])), flush=True)
