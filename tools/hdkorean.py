# -*- coding: utf-8 -*-
"""韩文大标题的图集（build.py 用）：国名、星系名、“일시 정지”、各窗口的标题。原版是 large_title_font 24 px 和 large_title_font_28 20 px。

原版用 ONE Mobile Title 画，它不许修改和再分发，字形不能进模组。这里换成游戏自带的思源黑体 Noto Sans CJK SC Medium（OFL 1.1），
拉宽、加粗、下移，做得和原来的一样大、一样粗、在同一个位置。原来的字体只读数字：步进、字距、行高照抄，所以排版不变。

  - 该多粗，按字算：这个字的笔画平均粗细 t = 面积的两倍 / 周长，做成 a t + b（见 HANGUL、OTHER）。笔画密的字细一些，原来的字体也这样，不会糊成一团。
  - 加粗是把每条边往外推，但韩文笔画的两头不动，否则会顶到旁边的笔画，일、임、합 的中间就没有缝了。
  - 其他字符照原来的步进拉宽或压窄，竖笔画再补回来，和横笔画一样粗。引号、括号等标点，思源黑体画在一格的半边，原来的字体居中，按居中放。
  - 原来的字体没有的字符，原版画成方框。韩文文本里用到的（é、Ò、– 等）也从思源黑体取，用它自己的宽度。
改过的字体只作中间文件，放在 build/cache，不进模组。
"""
import ctypes as C
import os

import numpy as np

import hdfont as H
import hdtrace

OLD, NAME, SOURCE = 'ONE Mobile Title', 'notosanscjksc_title', 'gfx/fonts/NotoSansCJKsc-Medium.otf'
HANGUL = dict(high=1.0, a=1.9, b=-42, right=-9, up=-64)       # 单位都是千分之一字高。韩文统一拉宽 WIDE 倍
OTHER = dict(high=1.02, a=.6, b=57, right=0, up=-56)          # up = 基线往下移多少
DIGIT, CAPITAL = 1.08, 1.05                                   # 数字和大写字母再高一点，原来的字体里它们和韩文差不多高
WIDE, SOLID = 1.08, 140                                       # 比 SOLID 还粗的是实心的符号（■ ★），不加粗
QUOTE = 1.1                                                   # 双引号照原来的步进要压窄，两撇会挨在一起，所以反过来拉宽
LIFT = {':': 95, ';': 95, '-': 95, '–': 95, '.': -40}         # 原来的字体把冒号、短横放在大写字母的半高处，句点压得低一些
EM = 2048
# 引擎内置的 FreeType 2.5.3 微调出来的步进，和这里用的版本不同的：{字号: {步进: 字符}}
ADVANCE = {20: {10: '¹', 19: '¼', 21: ''.join(map(chr, (*range(0x2474, 0x2483), *range(0x249C, 0x24B6))))}, 24: {13: '¹', 14: '?', 25: 'º¾'}}


class _Outline(C.Structure): _fields_ = [('nc', C.c_short), ('np', C.c_short), ('points', C.c_void_p), ('tags', C.c_void_p), ('ends', C.c_void_p), ('flags', C.c_int)]


def _load(font, gis):
    """-> 点 (n, 2)、是不是控制点、每条轮廓最后一点的位置、每个点属于第几个字。CFF 的轮廓都从曲线上的点开始，三次曲线，控制点成对出现"""
    p, tag, end, of, at = [], [], [], [], 0
    assert H._L.FT_Set_Char_Size(font.f, 0, 1000 * 64, 72, 72) == 0
    for i, g in enumerate(gis):
        assert H._L.FT_Load_Glyph(font.f, g, H.NO_HINT) == 0
        o = _Outline.from_address(font.slot.value + H._OUTLINE)
        if o.np:
            p.append(np.frombuffer(C.string_at(o.points, 8 * o.np), np.int32))
            tag.append(np.frombuffer(C.string_at(o.tags, o.np), np.uint8))
            end.append(np.frombuffer(C.string_at(o.ends, 2 * o.nc), np.int16).astype(int) + at)
            of.append(np.full(o.np, i))
            at += o.np
    return np.concatenate(p).reshape(-1, 2) / 64, np.concatenate(tag) & 3 == 2, np.concatenate(end), np.concatenate(of)


def _thick(p, c, on, nxt, of, n):
    """每个字笔画的平均粗细。c = 每段曲线的第一个控制点"""
    p0, p1, p2, p3 = p[c - 1], p[c], p[c + 1], p[nxt[c + 1]]
    q = [p0] + [(1 - u) ** 3 * p0 + 3 * u * (1 - u) ** 2 * p1 + 3 * u * u * (1 - u) * p2 + u ** 3 * p3 for u in (.25, .5, .75)] + [p3]
    s = np.nonzero(on & on[nxt])[0]
    a, b, g = np.concatenate([p[s]] + q[:-1]), np.concatenate([p[nxt[s]]] + q[1:]), np.concatenate([of[s]] + [of[c]] * 4)
    area, length = np.bincount(g, a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1], n), np.bincount(g, np.hypot(*(b - a).T), n)
    return np.abs(area) / np.maximum(length, 1e-9)


def _grow(p, on, prv, nxt, ex, ey, stay):
    """竖边往外推 ex / 2，横边推 ey / 2，斜的在两者之间。笔画的两头不动：直的，两端都是凸角，比 stay 短，也比两旁的边短"""
    cross = lambda a, b: a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    d = p[nxt] - p
    l = np.hypot(*d.T)
    u = d / np.maximum(l, 1e-9)[:, None]
    n = np.stack([u[:, 1], -u[:, 0]], 1)                      # 朝外
    turn = cross(u[prv], u)                                   # 起点处的转角，大于 0 是凸角
    end = on & on[nxt] & (turn > .5) & (turn[nxt] > .5) & (l < stay) & (np.minimum(l[prv], l[nxt]) > .8 * l)
    w = np.where(end, 0, (n[:, 0] ** 2 * ex + n[:, 1] ** 2 * ey) / 2)
    a, b, wa, wb = n[prv], n, w[prv], w
    m, k = a + b, cross(a, b)
    half = np.hypot(*m.T) / 2
    flat = m / np.maximum(2 * half, 1e-9)[:, None] * ((wa + wb) / 2 / np.maximum(half, .35))[:, None]        # 平滑的点和太尖的角
    corner = np.stack([wa * b[:, 1] - wb * a[:, 1], wb * a[:, 0] - wa * b[:, 0]], 1) / np.where(k, k, 1)[:, None]        # 两条边推开后的交点
    return p + np.where(((np.abs(k) > .3) & (half > .3))[:, None], corner, flat)


def _quads(p, on, c, nxt):
    """三次曲线各换成两段二次曲线 -> 点、是不是在曲线上、原来的点移到了哪里"""
    p0, p1, p2, p3 = p[c - 1], p[c], p[c + 1], p[nxt[c + 1]]
    l, m, r = (p0 + p1) / 2, (p1 + p2) / 2, (p2 + p3) / 2
    l2, r2 = (l + m) / 2, (m + r) / 2
    mid = (l2 + r2) / 2
    at = np.arange(len(p)) + np.searchsorted(c, np.arange(len(p)))
    q, o = np.empty((len(p) + len(c), 2)), np.zeros(len(p) + len(c), bool)
    q[at], o[at] = p, on
    q[at[c]], q[at[c] + 1], q[at[c] + 2], o[at[c] + 1] = (3 * (l + l2) - p0 - mid) / 4, mid, (3 * (r + r2) - mid - p3) / 4, True
    return q, o, at


def prepare(one, src, chars, dst):
    """把字体文件 src 里 chars 这些字做好，写到 dst，返回 dst。one = 原来的字体，只读字宽"""
    font = H.Font(src)
    assert font.free(), src
    cps = [c for c in chars if font.index(c)]
    gis, n = [font.index(c) for c in cps], len(cps)
    own = [one.index(32 if c == 0xA0 else c) for c in cps]           # 不换行空格和空格一样宽
    old = 1000 * np.array(font.widths(gis))
    new = np.where(own, 1000 * np.array(one.widths(own)), old)
    p, off, end, of = _load(font, gis)
    on, start, c = ~off, np.r_[0, end[:-1] + 1], np.nonzero(off)[0][::2]
    prv, nxt = np.arange(len(p)) - 1, np.arange(len(p)) + 1
    prv[start], nxt[end] = end, start
    t = _thick(p, c, on, nxt, of, n)
    ko = np.array([0xAC00 <= u < 0xD7A4 or 0x3131 <= u <= 0x318E for u in cps])
    k = {q: np.where(ko, HANGUL[q], OTHER[q]) for q in OTHER}
    k['high'] = np.where(ko, HANGUL['high'], [DIGIT if chr(u) in '0123456789%&' else CAPITAL if u < 0x250 and chr(u).isupper() else OTHER['high'] for u in cps])
    wide = np.where(ko, WIDE, np.where([chr(u) in '“”' for u in cps], QUOTE, np.clip(new / old, .85, 1.35)))
    ex, ey = np.where(t > SOLID, 0, k['a'] * t + k['b'] - (wide, k['high']) * t)
    lo, hi = np.full(n, 1e9), np.full(n, -1e9)
    np.minimum.at(lo, of, p[:, 0])
    np.maximum.at(hi, of, p[:, 0])
    mid = np.array([u >> 8 in (0x20, 0x30, 0xFF) and not chr(u).isalnum() for u in cps])
    lift = np.array([LIFT.get(chr(u), 0) for u in cps])
    move = np.stack([(new - wide * np.where(mid, lo + hi, old)) / 2 + k['right'], k['up'] + np.where(ko, 0, ey / 2) + lift], 1)
    p = _grow(p * np.stack([wide, k['high']], 1)[of], on, prv, nxt, ex[of], ey[of], np.where(ko, 1.6 * t, 0)[of]) + move[of]
    q, o, at = _quads(p * EM / 1000, on, c, nxt)
    q = list(zip(*q.T.tolist(), o.tolist()))
    glyphs = {u: (w * EM / 1000, []) for u, w in zip(cps, new)}
    for s, e in zip(start, end):
        glyphs[cps[of[s]]][1].append(q[at[s]:at[e] + 1][::-1])
    hdtrace.write_ttf(dst, glyphs, EM, round(EM * .85), -round(EM * .25))
    return dst


def build(old, src, size, cps, out_dir, name, rank, rare, cache):
    """old = 原来的字体文件，src = 代替它的，cache = 放中间文件的文件夹，其余同 hdfont.build。原来的字体没有的字符，只收韩文文本里用到的（rank 里有的）"""
    one = H.Font(old)
    cps, rare = [c for c in cps if one.index(c) or c in rank], [c for c in rare if one.index(c)]
    os.makedirs(cache, exist_ok=True)
    path = prepare(one, src, sorted({*cps, *rare}), os.path.join(cache, name + '.ttf'))
    return H.build(path, size, cps, out_dir, name, 0.0, rank, rare, one, {ord(c): v for v, q in ADVANCE.get(size, {}).items() for c in q})
