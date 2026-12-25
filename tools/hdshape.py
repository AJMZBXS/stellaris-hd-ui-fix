# -*- coding: utf-8 -*-
"""把原版 1 倍位图字体（字形 + 渐变 + 阴影）用矢量轮廓重绘成高清字体。

原版位图：RGB = 亮度，A = 1 - (1 - m)(1 - s)，m 为字形覆盖率，s 为黑色阴影；RGB * A = 渐变 * m。
这里用形状最接近的 TTF 轮廓代替 m（统一缩放、加粗，逐字对齐宽度和中心），再按同样公式合成。
"""
import re
import struct

import numpy as np
from scipy.ndimage import convolve1d, distance_transform_edt, gaussian_filter, map_coordinates

import hdfont as H


class VanillaFont:
    def __init__(self, base):
        t = open(base + '.fnt', encoding='latin1').read()
        g = lambda k: int(re.search(k + r'=(-?\d+)', t).group(1))
        self.size, self.line, self.base = abs(g('size')), g('lineHeight'), g('base')
        pat = r'char id=(\d+)\s+x=(\d+)\s+y=(\d+)\s+width=(\d+)\s+height=(\d+)\s+xoffset=(-?\d+)\s+yoffset=(-?\d+)\s+xadvance=(-?\d+)'
        self.ch = {int(q[0]): tuple(map(int, q[1:])) for q in re.findall(pat, t)}
        d = open(base + '.dds', 'rb').read()
        h, w = struct.unpack_from('<II', d, 12)
        self.tex = np.frombuffer(d, np.uint8, w * h * 4, 128).reshape(h, w, 4) / 255.0

    def cell(self, cp):
        x, y, w, h = self.ch[cp][:4]
        return self.tex[y:y + h, x:x + w]


class Shape:
    """字形的有向距离场，单位 em，原点在笔位 / 基线，y 向下"""
    N = 192

    def __init__(self, font, gi):
        (l, t, b), = font.render([gi], self.N, hint=False)
        self.empty = not b.size
        if self.empty:
            return
        p = 24
        v = np.pad(b / 255.0, p)
        inside = v >= .5
        d = np.where(inside, distance_transform_edt(inside) - .5, .5 - distance_transform_edt(~inside))
        edge = (v > .02) & (v < .98) & (np.abs(d) <= 1)
        self.d = gaussian_filter(np.where(edge, v - .5, d), .6)
        self.x0, self.y0 = l - p, -t - p

    def cover(self, sx, sy, tx, ty, bold, s, x0, y0, w, h, q=4):
        """在 s 倍、左上角 (x0, y0) 像素、w x h 的窗口里求覆盖率（q x q 超采样，未平均）"""
        X = (x0 + (np.arange(w * q) + .5) / q) / s
        Y = (y0 + (np.arange(h * q) + .5) / q) / s
        gx, gy = (X - tx) / sx * self.N - self.x0 - .5, (Y - ty) / sy * self.N - self.y0 - .5
        d = map_coordinates(self.d, np.meshgrid(gy, gx, indexing='ij'), order=1, cval=-self.N)
        return np.clip((d * np.sqrt(sx * sy) / self.N + bold / 2) * s * q + .5, 0, 1)


_TRI = np.convolve(np.ones(3), np.ones(3)) / 9.0          # 三角核，半宽 3/4 像素（q = 4）


def _box(a, q):
    return a.reshape(a.shape[0] // q, q, a.shape[1] // q, q).mean((1, 3))


def _soft(big):
    """4 倍超采样的覆盖率 -> 像素覆盖率，边缘处理与正文字体相同"""
    return H.gamma(_box(convolve1d(big, _TRI, axis=1), 4))


def _soft_bold(font, em, bold, s):
    """平滑 + 灰度校正会让笔画变重：求一个加粗量，使数字的墨量与不处理时相同"""
    sh = [Shape(font, font.index(c)) for c in range(48, 58)]
    w = int(np.ceil(em[0] * s)) + 6
    cov = lambda b: [q.cover(em[0], em[1], 0, 0, b, s, -3, 3 - w, w, w) for q in sh]
    want, lo, hi = sum(_box(q, 4).sum() for q in cov(bold)), bold - .8, bold + .2
    for _ in range(12):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sum(_soft(q).sum() for q in cov(mid)) < want else (lo, mid)
    return (lo + hi) / 2


def rebuild(vanilla, ttf, out_dir, name, em, bold, ty, shadow, flat_height):
    """em = (sx, sy) 排版单位；bold、ty 同为排版单位；shadow = (强度, sigma, dx, dy)；flat_height = 数字高 / em"""
    v = VanillaFont(vanilla)
    font = H.Font(ttf)
    # 渐变：完全不透明像素的亮度随行变化（相对行顶）
    rows = {}
    for cp, (x, y, w, h, xo, yo, ad) in v.ch.items():
        c = v.cell(cp)
        for j in range(h):
            q = c[j, :, :3].max(-1)[c[j, :, 3] > .97]
            if q.size:
                rows.setdefault(j + yo, []).append(q.max())
    keys = sorted(k for k in rows if len(rows[k]) >= 8)
    light = np.array([np.percentile(rows[k], 90) for k in keys])
    grad = lambda y: np.interp(y, np.array(keys) + .5, light)
    k_, sig, dx, dy = shadow
    cps, adv, img, missing = [], [], {s: [] for s in H.PICTURES}, []
    thin = {s: _soft_bold(font, em, bold, s) for s in H.EXACT}
    for cp in sorted(v.ch):
        x, y, w, h, xo, yo, ad = v.ch[cp]
        gi = font.index(cp if not 128 <= cp < 160 else ord(bytes([cp]).decode('cp1252', 'replace')))
        cps.append(cp)
        adv.append(ad)
        shape = Shape(font, gi) if gi else None
        c = v.cell(cp)
        m = np.clip(c[..., :3].max(-1) * c[..., 3] / grad(np.arange(h) + yo + .5)[:, None], 0, 1) if w and h else np.zeros((1, 1))
        if shape is None or shape.empty or m.max() < .2:
            if gi == 0 and m.max() >= .2:
                missing.append(cp)
            for s in img:
                img[s].append(None)
            continue
        # 逐字匹配墨迹的宽度与中心（在 1 倍网格上用同样的度量比较）
        sx, tx, prof = em[0], 0.0, m.max(0)
        for _ in range(4):
            q = _box(shape.cover(sx, em[1], tx, ty, bold, 1.0, xo - 4, yo - v.base - 4, w + 8, h + 8), 4).max(0)
            col = np.arange(w + 8) - 4.0
            wid0, wid1 = prof.sum(), max(q.sum(), .1)
            tx += (prof * np.arange(w)).sum() / wid0 - (q * col).sum() / wid1
            sx = np.clip(sx * (1 + .8 * (wid0 / wid1 - 1)), em[0] * .85, em[0] * 1.15)
        for s in img:
            sy, y1, bd = em[1], ty, bold
            if s != H.BASE:                              # 数字的顶、底边落在整像素行上；边缘与正文字体同样处理
                bd = thin[s]
                sy = (round((flat_height * em[1] + bd) * s) / s - bd) / flat_height
                y1 = round((ty + bd / 2) * s) / s - bd / 2
            pad = int(np.ceil((3 * sig + 1) * s))
            x0, y0 = int(np.floor(xo * s)) - pad, int(np.floor((yo - v.base) * s)) - pad
            W, Hh = int(np.ceil(w * s)) + 2 * pad, int(np.ceil(h * s)) + 2 * pad
            big = shape.cover(sx, sy, tx, y1, bd, s, x0, y0, W, Hh)
            sh = 1 - np.exp(-k_ * gaussian_filter(_shift(big, dy * s * 4, dx * s * 4), sig * s * 4))
            if s == H.BASE:
                a, mm = _box(1 - (1 - big) * (1 - sh), 4), _box(big, 4)
            else:
                mm = _soft(big)
                a = 1 - (1 - mm) * (1 - _box(sh, 4))
            lum = grad((y0 + np.arange(Hh) + .5) / s + v.base)[:, None] * mm / np.maximum(a, 1e-4)
            a8 = np.round(a * 255).astype(np.uint8)
            o = np.concatenate([np.round(np.clip(lum, 0, 1) * 255).astype(np.uint8)[..., None].repeat(3, 2), a8[..., None]], 2)
            ys, xs = np.nonzero(a8 > 2)
            o = o[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            img[s].append((x0 + int(xs.min()), -(y0 + int(ys.min())), o))
    r = H.assemble(img, cps, adv, v.base, v.line, out_dir, name, 'HD', v.size, one=True)
    r['missing'] = [chr(c) for c in missing]
    return r


def _shift(a, dy, dx):
    n = np.arange
    return map_coordinates(a, np.meshgrid(n(a.shape[0]) - dy, n(a.shape[1]) - dx, indexing='ij'), order=1)
