# -*- coding: utf-8 -*-
"""把 2 倍大图藏进图标自己：大小不变，每个像素的高 5 位还是图标本来的样子，低 3 位记着这个像素在大图里的四个小像素。

一个像素（R、G、B、A 各 8 位）
  - 高 5 位：大图缩小一半的颜色和透明度。没有我们的着色器时看到的就是它，误差最多 7/255，看不出来。
  - A 的低 3 位选做法。0 到 6：四个小像素都在“本像素的颜色 -> 某个邻居的颜色”这条直线上，邻居见 NEAR；
    R、G、B 的低 3 位合成 0 到 511，查表得到四个小像素各在直线的什么位置（负数朝邻居去，正数相反）。表在 hd_sprite.fxh 的 HD_LINES。
  - 7：四个小像素一样，R、G、B 的 8 位都是颜色本身。用在平坦的地方。
  - A 小于 8：全透明。R、G、B 写着旁边的颜色，别的着色器做双线性时边缘才不会发黑；我们的着色器不看它。
  - 最前面 4 个像素的低位固定写 MARK，着色器凭它认出这种图标。它们的做法都是 7，所以不影响显示。
还原后与大图相比，信噪比约 34（18x18 的小图标）到 45 分贝，比另存一份 DXT1 还准，见 docs/engine.md 第 4 节。"""
import os
import re

import numpy as np

SHADER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'gfx', 'FX', 'hd_sprite.fxh')
NEAR = (-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1)             # (行, 列)，和 HD_NEAR 一致
MARK = 0x0E5, 0x13A, 0x1C6, 0x059                                                # 前 4 个像素的 R、G、B 低位（各 9 位），和 HD_MARK 一致


def lines():
    """HD_LINES：512 x 4，每个小像素在直线上的位置"""
    w = np.array([int(k) for k in re.findall(r'\d+', re.search(r'HD_LINES\[128\]\s*=\s*\{(.*?)\};', open(SHADER, encoding='utf-8').read(), re.S)[1].replace('uint4', ''))], np.uint32); return np.stack([(w >> 8 * k & 255).astype(np.float32) / 64 - 2 for k in range(4)], 1)


def base(v):
    """高 5 位 -> 预乘颜色和透明度"""
    c = (v >> 3).astype(np.float32) / 31; return np.concatenate([c[..., :3] * c[..., 3:], c[..., 3:]], -1)


def encode(P, L, stat=False):
    """P：大图，预乘，0 到 1，(2 高, 2 宽, 4)，一帧。返回 (高, 宽, 4) 的字节，顺序 RGBA"""
    H, W = P.shape[0] // 2, P.shape[1] // 2; t = P.reshape(H, 2, W, 2, 4).transpose(0, 2, 1, 3, 4).reshape(H, W, 4, 4).astype(np.float32); m = t.mean(2); a = m[..., 3:]; c = np.clip(np.concatenate([m[..., :3] / np.maximum(a, 1e-6), a], 2), 0, 1); c[a[..., 0] < .5 / 31] = 0
    v = np.round(c * 31).astype(np.uint8) << 3; B = base(v); raw = (c[..., :3] * 255 + .5).astype(np.uint8); mode, code = np.full((H, W), 7, np.uint8), np.zeros((H, W), int)
    flat = np.concatenate([raw / np.float32(255) * B[..., 3:], B[..., 3:]], 2); best = ((flat[:, :, None] - t) ** 2).sum((2, 3)); D = (t - B[:, :, None]).reshape(-1, 4, 4); Q = np.pad(B, ((1, 1), (1, 1), (0, 0)), constant_values=np.nan); n2 = (L * L).sum(1)[None]; far = []
    for i, (dy, dx) in enumerate(NEAR):                     # 图标外面没有邻居：NaN，下面自然不会选中
        d = (B - Q[1 + dy:H + 1 + dy, 1 + dx:W + 1 + dx]).reshape(-1, 4); l = (d * d).sum(1); k = np.nonzero((l > 1e-6) & (a.reshape(-1) >= .5 / 31))[0]; s = np.einsum('nsc,nc->ns', D[k], d[k]) / l[k, None]
        j = np.concatenate([(n2 - 2 * x @ L.T).argmin(1) for x in np.array_split(s, len(s) // 4096 + 1)]); e = ((np.clip(B.reshape(-1, 1, 4)[k] + L[j][..., None] * d[k, None], 0, 1) - t.reshape(-1, 4, 4)[k]) ** 2).sum((1, 2))
        w = e < best.reshape(-1)[k]; g = k[w]; best.reshape(-1)[g] = e[w]; mode.reshape(-1)[g] = i; code.reshape(-1)[g] = j[w]
        if stat: far.append((g, s[w], l[k][w]))
    o = np.where((mode == 7)[..., None], raw, v[..., :3] | np.stack([code & 7, code >> 3 & 7, code >> 6], 2).astype(np.uint8)); o = np.concatenate([o, v[..., 3:] | mode[..., None]], 2); none = v[..., 3] == 0; o[none] = 0
    q = np.pad(m, ((1, 1), (1, 1), (0, 0))); q = sum(q[1 + dy:H + 1 + dy, 1 + dx:W + 1 + dx] for dy, dx in NEAR + ((1, 1),)); k = none & (q[..., 3] > .01); o[k, :3] = np.round(np.clip(q[k][:, :3] / q[k][:, 3:], 0, 1) * 31).astype(np.uint8) << 3
    return (o, far, mode) if stat else o


def mark(o):
    """写上记号。o：整个文件（各帧横着排好）"""
    for i, k in enumerate(MARK): o[0, i] = o[0, i] & 248 | np.array([k & 7, k >> 3 & 7, k >> 6, 7], np.uint8)
    return o


def decode(o, L):
    """encode 的反过程，和着色器的 HdHidden 一样：字节 -> 预乘的大图"""
    H, W = o.shape[:2]; B = base(o); mode = o[..., 3] & 7; v = o.astype(int); s = L[(v[..., 0] & 7) + (v[..., 1] & 7) * 8 + (v[..., 2] & 7) * 64]; y, x = np.indices((H, W)); r = np.repeat(B[:, :, None], 4, 2)
    for i, (dy, dx) in enumerate(NEAR): k = mode == i; n = B[np.clip(y + dy, 0, H - 1), np.clip(x + dx, 0, W - 1)]; r[k] = np.clip(B[k][:, None] + s[k][..., None] * (B - n)[k][:, None], 0, 1)
    k = mode == 7; r[k, :, :3] = (o[k][:, :3] / np.float32(255) * B[k][:, 3:])[:, None]; r[B[..., 3] == 0] = 0; return r.reshape(H, W, 2, 2, 4).transpose(0, 2, 1, 3, 4).reshape(2 * H, 2 * W, 4)
