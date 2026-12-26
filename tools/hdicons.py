# -*- coding: utf-8 -*-
"""高清图标：文件名、大小都不变，2 倍大图藏在图标自己每个像素的低 3 位里（格式见 hdhide.py），由着色器还原。不需要 DLL。

所以不管这个图标从哪里显示都有效：精灵定义、按路径贴上去的（科技、建筑……）、程序自己建的（顶栏资源、岗位）、夹在文字里的。
不用改任何精灵定义，不多占显存，也不会和别的模组冲突
  - 别的模组换了图标文件：里面没有记号，照旧用放大算法显示它自己的图。
  - 别的模组换了着色器：看到的是高 5 位，和 1 倍的图标没有两样。
  - 别的模组（如 UI Overhaul Dynamic）自己定义的精灵引用原版图标：一样变清楚。
这些图标不带小一级的贴图（mip），引擎缩小时才会取到它。

流程。只在游戏更新、图标有增减时才需要；结果存在 src/icons，平时 build.py 直接用
  python tools/hdicons.py pack       还没有大图的图标排成大张，放进 assets/icons。画过的不会重复
  python tools/hddraw.py 3 4 14      让 Gemini 照着重画，会用掉账号的额度
  python tools/hdicons.py smooth     Real-ESRGAN 再做一份：Gemini 没画或画错的用它顶上，纯黑的轮廓也从它取。只做新的
  python tools/hdicons.py keep       检查、校正、压缩，存进 src/icons。只做有变化的；加 all 全部重来，约 4 分钟
个别画错的：pack 后面写图标名（可以再加一句英文提示），重画，再 keep。检查误判的：keep 后面写图标名，用法见 keep
Real-ESRGAN 用的是命令行版 realesrgan-ncnn-vulkan，不在源码里：从 https://github.com/xinntao/Real-ESRGAN 的 Releases 下载，解压到 assets/realesrgan，里面要有 realesrgan-ncnn-vulkan.exe 和 models 文件夹
大张、Gemini 画好的图和索引在 assets/icons，不能删，重画要再花额度。随时能重做的（Real-ESRGAN 的结果、转换出来的 bmp）在 build/ai/icons

以原图为准，keep 里逐条把关，都是进游戏看出来的问题：
  - 透明度照原图解释，AI 自己的会在亮底上留一圈黑边（opacity、calm）
  - 横平竖直的边框和纯色的底照原图，AI 画的会忽明忽暗（drawn_straight、exact）
  - 明暗不许超出原图附近的范围，否则就是锐化过头（within）
  - 细节变淡的整张不用，由着色器放大原图：一两个像素宽的花纹、很小的符号（kept）
  - 原图是压缩格式的，宽高补成 4 的倍数，和引擎一样，否则图标会错开一两个像素（filled）
"""
import glob
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(HERE, 'test')]
import hdfont
import hdgui
import hdhide
from img import save

GAME = os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris')
HOME, WORK, KEPT = 'gfx/interface/icons/', os.path.join(ROOT, 'assets', 'icons').replace('\\', '/'), os.path.join(ROOT, 'src', 'icons')
TEMP = os.path.join(ROOT, 'build', 'ai', 'icons').replace('\\', '/')      # 随时能重做的，删了不要紧
ESRGAN = os.path.join(ROOT, 'assets', 'realesrgan')
SIDE, GAP, MOST = 1024, 12, 360                         # 大张边长、格子间距、图标最大边长（更大的是插图，不缺细节）
EFFECTS = '', 'buttonstate', 'buttonstate_onlydisable', 'buttonstate_onlyanim'


# ---------------------------------------------------------------- 图像 ----
def dds(path, whole=False):
    """DXT1、DXT3、DXT5 或无压缩 -> 高 x 宽 x RGBA，0 到 1。whole：压缩格式连同补成 4 的倍数的那几行一起给"""
    d = open(path, 'rb').read(); h, w = map(int, np.frombuffer(d, '<u4', 2, 12)); four = d[84:88]; bw, bh = (w + 3) // 4, (h + 3) // 4
    if four not in (b'DXT1', b'DXT3', b'DXT5'):
        n = int(np.frombuffer(d, '<u4', 1, 88)[0]) // 8; m = [int(k) for k in np.frombuffer(d, '<u4', 4, 92)]; b = np.frombuffer(d, np.uint8, w * h * n, 128).reshape(h, w, n)
        v = sum(b[..., i].astype(np.uint32) << 8 * i for i in range(n)); low = lambda k: k & -k
        return np.stack([(v & k) // low(k) / (k // low(k)) if k else np.ones((h, w)) for k in m], 2).astype(np.float32)
    b = np.frombuffer(d, np.uint8, bw * bh * (8 if four == b'DXT1' else 16), 128).reshape(bw * bh, -1).astype(np.int64); c = b[:, -8:]
    c0, c1 = c[:, 0] | c[:, 1] << 8, c[:, 2] | c[:, 3] << 8; ex = lambda v: np.stack([(v >> 11) / 31, (v >> 5 & 63) / 63, (v & 31) / 31], 1)
    e0, e1 = ex(c0), ex(c1); f = ((c0 > c1) | (four != b'DXT1'))[:, None]
    pal = np.stack([e0, e1, np.where(f, (2 * e0 + e1) / 3, (e0 + e1) / 2), np.where(f, (e0 + 2 * e1) / 3, 0)], 1)
    ix = np.stack([c[:, 4 + i // 4] >> 2 * (i % 4) & 3 for i in range(16)], 1); rgb = np.take_along_axis(pal, ix[..., None].repeat(3, 2), 1)
    if four == b'DXT1': a = np.where((ix == 3) & ~f, 0., 1.)
    elif four == b'DXT3': a = np.stack([(b[:, i // 2] >> 4 * (i % 2) & 15) / 15 for i in range(16)], 1)
    else:
        a0, a1 = b[:, :1] / 255, b[:, 1:2] / 255; bits = sum(b[:, 2 + i] << 8 * i for i in range(6)); ai = np.stack([bits >> 3 * i & 7 for i in range(16)], 1)
        p8 = np.concatenate([a0, a1] + [((7 - i) * a0 + i * a1) / 7 for i in range(1, 7)], 1); p6 = np.concatenate([a0, a1] + [((5 - i) * a0 + i * a1) / 5 for i in range(1, 5)] + [a0 * 0, a0 * 0 + 1], 1)
        a = np.take_along_axis(np.where(b[:, :1] > b[:, 1:2], p8, p6), ai, 1)
    return np.concatenate([rgb, a[..., None]], 2).reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)[:None if whole else h, :None if whole else w].astype(np.float32)


def bmp(path):
    d = np.fromfile(path, np.uint8); o, w, h = [int(d[i:i + 4].view('<i4')[0]) for i in (10, 18, 22)]; return d[o:].reshape(h, -1)[::-1, :w * 3].reshape(h, w, 3)[..., ::-1]


def bitmaps(files, workers=8, to=None):
    """jpg、png -> 同名 .bmp，放在原图旁边，或放进文件夹 to。用 Windows 自带的解码器，纯 Python 太慢"""
    at = lambda f: (to + '/' + os.path.basename(f) if to else f)[:-4] + '.bmp'; to and os.makedirs(to, exist_ok=True)
    todo = [(f + '|' + at(f)).replace('/', '\\') for f in files if not os.path.exists(at(f)) or os.path.getmtime(at(f)) < os.path.getmtime(f)]
    def run(part):
        if part: subprocess.run(['powershell', '-NoProfile', '-Command', "Add-Type -AssemblyName System.Drawing; foreach ($p in @(%s)) { $f, $t = $p.Split('|'); $i = New-Object System.Drawing.Bitmap $f; $c = $i.Clone((New-Object System.Drawing.Rectangle 0, 0, $i.Width, $i.Height), 'Format24bppRgb'); $c.Save($t, [System.Drawing.Imaging.ImageFormat]::Bmp); $c.Dispose(); $i.Dispose() }" % ','.join("'%s'" % f for f in part)], check=True)
    with ThreadPoolExecutor(workers) as ex: list(ex.map(run, [todo[i::workers * 2] for i in range(workers * 2)]))


def grid(P, H, W, s):
    h, w = P.shape[:2]; y, x = np.meshgrid((np.arange(H) + .5) / s - .5, (np.arange(W) + .5) / s - .5, indexing='ij'); j, i = np.floor(y).astype(int), np.floor(x).astype(int)
    return lambda dx, dy: P[np.clip(j + dy, 0, h - 1), np.clip(i + dx, 0, w - 1)], x - i, y - j


def shrink(P, H, W):
    """按面积缩小；放大时等于重复像素，只用于比目标大的图"""
    if P.shape[:2] == (2 * H, 2 * W): return half(P)        # 正好一半：快几十倍
    def m(n, N):
        e = np.arange(N + 1) * n / N; k = np.arange(n); return np.clip(np.minimum(e[1:, None], k + 1) - np.maximum(e[:-1, None], k), 0, None) * N / n
    return np.einsum('lk,ikc->ilc', m(P.shape[1], W), np.einsum('ij,jkc->ikc', m(P.shape[0], H), P))


def cubic(P, H, W, dy=0., dx=0.):
    """Catmull-Rom 缩放到 H x W，缩小时按比例放宽；dy、dx 是内容要移动的距离（P 的像素）"""
    def m(n, N, d):
        r = n / N; s = max(r, 1); c = (np.arange(N) + .5) * r - .5 - d; k = np.floor(c - 2 * s).astype(int)[:, None] + np.arange(int(4 * s) + 3); t = abs(k - c[:, None]) / s
        w = np.where(t < 1, (1.5 * t - 2.5) * t * t + 1, np.where(t < 2, ((2.5 - .5 * t) * t - 4) * t + 2, 0)); M = np.zeros((N, n)); np.add.at(M, (np.arange(N)[:, None], np.clip(k, 0, n - 1)), w / w.sum(1, keepdims=True)); return M
    return np.clip(np.einsum('lk,ikc->ilc', m(P.shape[1], W, dx), np.einsum('ij,jkc->ikc', m(P.shape[0], H, dy), P)), 0, 1)


def faithful(P, a, blur=.8, times=3):
    """AI 的结果会偏色、改明暗。缩回原尺寸与原图比较，把差的大面积部分补回去；边缘和细节听 AI 的（blur 越小越贴原图，也越会带回原图的锯齿）"""
    if times > 1: P = faithful(P, a, blur, times - 1)
    from scipy.ndimage import gaussian_filter
    h, w = a.shape[:2]; k = P.shape[0] // h; n = gaussian_filter(np.pad(np.ones((h, w)), 6, mode='edge'), blur)[6:-6, 6:-6]
    d = np.stack([gaussian_filter((a - shrink(P, h, w))[..., c], blur, mode='nearest') / n for c in range(4)], 2); t, u, v = grid(d, h * k, w * k, k); u, v = u[..., None], v[..., None]
    seen = np.minimum(P[..., 3:] * 4, 1)                    # 完全透明的地方不要补出东西来
    P = np.clip(P + ((t(0, 0) * (1 - u) + t(1, 0) * u) * (1 - v) + (t(0, 1) * (1 - u) + t(1, 1) * u) * v) * seen, 0, 1); return np.concatenate([np.minimum(P[..., :3], P[..., 3:]), P[..., 3:]], 2)


twice = lambda m: m.repeat(2, 0).repeat(2, 1)
half = lambda P: P.reshape(P.shape[0] // 2, 2, P.shape[1] // 2, 2, *P.shape[2:]).mean((1, 3))


def soft(v):
    """放大一倍，双线性"""
    q = np.pad(v.reshape(*v.shape[:2], -1), ((1, 1), (1, 1), (0, 0)), mode='edge')
    for _ in range(2): m = np.empty((2 * len(q) - 4,) + q.shape[1:]); m[::2] = .75 * q[1:-1] + .25 * q[:-2]; m[1::2] = .75 * q[1:-1] + .25 * q[2:]; q = m.swapaxes(0, 1)
    return q.reshape(2 * v.shape[0], 2 * v.shape[1], *v.shape[2:])


def calm(P, o):
    """原图里半透明又平滑的地方是光晕、阴影，大图也照原图平滑放大。AI 会在那里画出硬边"""
    from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter
    k = maximum_filter(abs(o - gaussian_filter(o, (.7, .7, 0), mode='nearest')).max(2), 3); k = np.maximum(np.clip((k - .012) / .03, 0, 1), minimum_filter(o[..., 3], 3) > .97)
    if k.min() == 1: return P
    S = soft(o)
    for _ in range(3): S += soft(o - half(S))
    return np.clip(S + (P - S) * soft(k.astype(float))[..., None], 0, 1)


def runs(same, n):
    """每行里连着至少 n 个像素不变的地方。same：和右边一个像素相同，少一列"""
    r = np.zeros((same.shape[0], same.shape[1] + 1), bool); d = np.diff(np.pad(same, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    for y, a, b in zip(*np.nonzero(d == 1), np.nonzero(d == -1)[1]):
        if b - a >= n - 1: r[y, a:b + 1] = True
    return r


def drawn_straight(o):
    """原图里横平竖直的边框和纯色的底，AI 画出来会忽明忽暗，这些地方照原图。边框：相邻两行（列）都不变，中间有落差，加起来占到整边的七成。一条边要么全照原图，要么全用重画的，否则粗细不一。o：一帧"""
    from scipy.ndimage import maximum_filter, minimum_filter
    c = (maximum_filter(o, (3, 3, 1)) - minimum_filter(o, (3, 3, 1))).max(2); line = np.zeros(o.shape[:2], bool); flat = line.copy()
    for v, e, l, f in ((o, c, line, flat), (o.swapaxes(0, 1), c.T, line.T, flat.T)):
        same = abs(np.diff(v, axis=1)).max(2) < np.maximum(.012, .03 * np.maximum(e[:, 1:], e[:, :-1])); f |= runs(same, 8) & (e < .03)
        q = np.pad(v, ((1, 1), (0, 0), (0, 0))); t = np.pad(same, ((1, 1), (0, 0)), constant_values=True); step = abs(np.diff(q, axis=0)).max(2) > .03
        both = runs(t[1:] & t[:-1] & step[:, 1:] & step[:, :-1], 5) & step
        for y in np.nonzero(both.mean(1) >= .7)[0]: a, b = np.nonzero(both[y])[0][[0, -1]]; l[max(y - 1, 0):y + 1, a:b + 1] = True
    return line | (minimum_filter(np.pad(flat, 2, constant_values=True), 5)[2:-2, 2:-2])


def exact(o):
    """照原图放大一倍：有边缘的地方重复像素，平缓的地方双线性。缩回去和原图一样"""
    from scipy.ndimage import gaussian_filter, maximum_filter
    S = soft(o)
    for _ in range(3): S += soft(o - half(S))
    return np.where(twice(maximum_filter(abs(o - gaussian_filter(o, (.7, .7, 0), mode='nearest')).max(2), 3) > .012)[..., None], twice(o), np.clip(S, 0, 1))


def within(P, o):
    """AI 会锐化过头：边上比原图还亮，粗线中间反而发暗。把明暗限制在原图周围 3x3 像素的范围里，再把平均值补回来一些"""
    from scipy.ndimage import maximum_filter, minimum_filter
    lo, hi = (twice(k(o, (3, 3, 1), mode='nearest')) for k in (minimum_filter, maximum_filter)); P = np.clip(P, lo, hi); P = np.clip(P + .6 * soft(o - half(P)), lo, hi)
    P[..., :3] = np.minimum(P[..., :3], P[..., 3:]); return P


def kept(o, m):
    """大图缩回原大小后，原图自己的细节还剩多少：1 是一点没少，明显小于 1 就是画淡了。o：原图，m：缩回来的大图，都预乘"""
    from scipy.ndimage import gaussian_filter
    a, b = (v - gaussian_filter(v, (.8, .8, 0), mode='nearest') for v in (o, m)); s = (a * a).sum(); return (a * b).sum() / s if s > 2e-5 * o[..., 0].size else 1.


def opacity(C, o, A):
    """大图的透明度。C：大图的颜色，预乘；o：原图，预乘；A：AI 单独放大的透明度。
    AI 会把柔和的阴影变成硬边的底板，边缘也和颜色对不齐，在亮底上就是一圈黑框。所以先在原图每个像素周围用颜色解释透明度（a = w c + b），套到大图上，边缘就跟着大图的颜色走；
    解释不了的部分是阴影，照原图平滑放大。只有和颜色无关、原图里就很陡的边缘（黑色的轮廓）才用 AI 的"""
    from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter
    c, a = o[..., :3], o[..., 3]; g = lambda v: gaussian_filter(v, (1., 1.) + (0,) * (v.ndim - 2), mode='nearest', truncate=2.); mc, ma = g(c), g(a)
    w = np.linalg.solve(g(c[..., :, None] * c[..., None, :]) - mc[..., :, None] * mc[..., None, :] + np.eye(3) * .002, (g(c * a[..., None]) - mc * ma[..., None])[..., None])[..., 0]; w = g(w)
    u = a - (w * c).sum(2); t = np.clip((maximum_filter(u, 3) - minimum_filter(u, 3) - .5) / .35, 0, 1); rest = soft(u)
    for _ in range(3): rest += soft(u - half(rest))
    G = (soft(w) * C).sum(2) + rest; return np.clip(G + (A - G) * soft(t * t * (3 - 2 * t)), C.max(2), 1)


def repainted(C, o, s):
    """about.txt 里的帧：原图是锯齿，不能逐像素对照。颜色只核对大块的，透明度照抹平的原图。C：画出来的颜色；o：原图，预乘；s：送去之前抹平了多少"""
    from scipy.ndimage import maximum_filter, minimum_filter
    A = soft(evened(o, .8)[..., 3]); P = faithful(np.concatenate([C, np.maximum(A, C.max(2))[..., None]], 2), evened(o, s), 3.); P[..., 3] = opacity(P[..., :3], evened(o, .8), P[..., 3])
    P[twice(maximum_filter(o[..., 3], 3) == 0)] = 0; P[..., 3][twice(minimum_filter(o[..., 3], 3) == 1)] = 1; return P


premult = lambda a: np.concatenate([a[..., :3] * a[..., 3:], a[..., 3:]], 2)
bytes8 = lambda v: (np.clip(v, 0, 1) * 255 + .5).astype(np.uint8)
size = lambda path: tuple(map(int, np.frombuffer(open(path, 'rb').read(20), '<u4', 2, 12)))[::-1]
crc = lambda path: zlib.crc32(open(path, 'rb').read())
folder = lambda f: (f.split('/') + [''])[3]


# ---------------------------------------------------------------- 有哪些图标 ----
def sprites(text):
    """一个 .gfx 里的 spriteType：名字 -> (贴图, 原文, 遮罩, 着色器, 帧数)。同名的以后面的为准，和引擎一样"""
    out = {}
    for m in re.finditer(r'(?i)\bspriteType\s*=\s*\{', text):
        if '#' in text[text.rfind('\n', 0, m.start()) + 1:m.start()]: continue
        b = text[m.start():hdgui._end(text, m.end())]; code = re.sub(r'#[^\n]*', '', b); val = lambda k: (re.search(r'(?i)\b%s\s*=\s*"?([^"\s}]+)' % k, code) or [0, ''])[1]
        if val('name'): out[val('name')] = re.sub(r'[\\/]+', '/', val('textureFile')).lower(), b, val('masking_texture'), re.sub(r'.*[\\/]|\.\w+$', '', val('effectFile').lower()), int(val('noOfFrames') or 1) if (val('noOfFrames') or '1').isdigit() else 1
    return out


gfx = lambda root: sorted(glob.glob(os.path.join(root, 'interface', '**', '*.gfx'), recursive=True))
read = lambda f: open(f, encoding='utf-8-sig', errors='surrogateescape').read()


def wanted():
    """要大图的文件 -> 帧数。图标文件夹里的全部，加上别处当图标用的小精灵；内容相同的只留第一个。只当动画光效、遮罩用的不要：着色器在那里直接取样，看不到大图。grid_box 是进度格子，不是图。公司和网站的标志不重画，沿用原图"""
    use = {}; out = {}; seen = set(); glow = set()
    for f in gfx(GAME):
        text = read(f); glow |= {re.sub(r'[\\/]+', '/', v).lower() for v in re.findall(r'(?i)(?:animationmaskfile|animationtexturefile|masking_texture)\s*=\s*"([^"]+)"', text)}
        for t, _, mask, effect, n in sprites(text).values(): use.setdefault(t, []).append((not mask and effect in EFFECTS, n))
    files = sorted((not f.startswith(HOME), f) for f in (f[len(GAME) + 1:].replace('\\', '/') for f in glob.glob(GAME + '/gfx/interface/**/*.dds', recursive=True)))
    for other, f in files:
        u = use.get(f.lower(), [])
        if os.path.getsize(GAME + '/' + f) < 128 or f.lower() in glow and not u or re.search('/old_tech_icons/|/grid_box/|logo|/main_menu_|/pi_icon', f) or other and (not any(ok for ok, _ in u) or re.search('removed|transp|invisible|blank|empty|cursor|loading|pink_box|/fonts?/', f)): continue
        w, h = size(GAME + '/' + f); n = {n for _, n in u}; n = n.pop() if len(n) == 1 else 1; n = 1 if w % n else n; c = crc(GAME + '/' + f)
        if w < 8 or max(w // n, h) > (130 if other else MOST) or other and min(w // n, h) < 10 or c in seen: continue
        seen.add(c); out[f] = n
    return out


# ---------------------------------------------------------------- 送去放大 ----
def named(names, files):
    """命令行里的图标名 -> 文件。写到能分清就行：trait_strong 或 tree_icons/icon_32"""
    out = {a: [f for f in files if f[:-4].endswith('/' + a)] for a in names}; lost = [a for a in out if not out[a]]
    if lost: raise SystemExit('没有这个图标：' + ' '.join(lost))
    return out


def about():
    """src/icons/about.txt：(文件, 第几帧) -> (抹平多少, 它在《群星》里是什么)。列在里面的帧，原图本身是锯齿"""
    return {(f, int(i) - 1): (float(s), t) for f, i, s, t in (l.rstrip('\n').split('\t') for l in open(KEPT + '/about.txt', encoding='utf-8') if l[0] != '#')}


evened = lambda q, s: __import__('scipy.ndimage').ndimage.gaussian_filter(q, (s, s, 0), mode='nearest')      # 抹平原图的锯齿


def pack(*names):
    """还没有大图的图标 -> 大张，接着已有的编号往下排。黑底，颜色乘好透明度。纯黑的图标画成白色轮廓，太暗的先提亮，免得 AI 看不清。
    给出图标名就只排这些，放得更大，用来重画画错的；带空格的参数是加给 Gemini 的英文提示。同一个图标以编号大的那张为准。名字后面写 :2,5 就只重画第 2、5 帧。
    about.txt 里有说明的图标，只重画有说明的帧，说明一起交给 Gemini"""
    os.makedirs(WORK + '/out', exist_ok=True); path = WORK + '/index.json'; index = json.load(open(path)) if os.path.exists(path) else []
    on = {(i[0], i[1]) for s in index for i in s['items']}; many = {i[0]: i[2] for s in index for i in s['items']}; kept = {r[0]: r[-1] for r in records()}; groups = {}; want = wanted(); told = about(); note = ''.join(' ' + a for a in names if ' ' in a); only = dict(a.split(':') for a in names if ':' in a and ' ' not in a); again = {f: [int(i) - 1 for i in only.get(a, '').split(',') if i] for a, L in named([a.split(':')[0] for a in names if ' ' not in a], want).items() for f in L}
    for f, n in want.items():
        if f not in again if again else kept.get(f) == crc(GAME + '/' + f): continue
        a = dds(GAME + '/' + f); P = premult(a); n = many.get(f, n); w = a.shape[1] // n
        for i in range(n):
            q = P[:, i * w:(i + 1) * w]; top = float(q[..., :3].max())
            if (f, i) in on and not again or q[..., 3].max() < .02 or again and (i not in again[f] if again[f] else (f, i) not in told and any(t[0] == f for t in told)): continue
            dark = bool(top < .06 and q[..., 3].min() < .9); gain = 1. if dark or top > .4 or top < .02 else round(min(.85 / top, 8), 2); s = max(w, a.shape[0])
            z = 4.5 if s <= 22 else 4 if s <= 30 else 3.3 if s <= 36 else 3 if s <= 52 else 2.6 if s <= 60 else 2.4 if s <= 80 else 2.2 if s <= 110 else 2       # 至少放大几倍，图标越小越多
            groups.setdefault((min(12, max(1, int(SIDE / (w * z + GAP)))), min(12, max(1, int(SIDE / (a.shape[0] * z + GAP))))), []).append((f, i, n, w, a.shape[0], dark, gain))
    if again: L = sum(groups.values(), []); groups = {(min(3 if (L[0][0], L[0][1]) in told else 4, int(np.ceil(len(L) ** .5))),) * 2: L}
    for step in () if again else (1, 2, 3):                 # 凑不满半张的并到格子大一点的里去
        for (nx, ny), L in sorted(groups.items(), key=lambda t: -t[0][0] * t[0][1]):
            k = len(L) % (nx * ny); m = min(nx, ny) - (step > 1); to = (m, m) if step < 3 else (max(1, m - 1),) * 2
            if 0 < k < nx * ny / 2 and to != (nx, ny) and min(to) > 0: L.sort(key=lambda t: (folder(t[0]), t[3:5], t[0], t[1])); groups.setdefault(to, []).extend(L[-k:]); del L[-k:]
    new = 0
    for (nx, ny), L in sorted(groups.items()):
        L.sort(key=lambda t: (folder(t[0]), t[3:5], t[0], t[1]))
        for s in range(0, len(L), nx * ny):
            im = np.full((SIDE, SIDE, 3), 64 / 255); items = []; cw, ch = SIDE / nx, SIDE / ny; part = L[s:s + nx * ny]
            for j, (f, i, n, w, h, dark, gain) in enumerate(part):
                z = min((cw - GAP) / w, (ch - GAP) / h, 12 if again else 7); W, H = int(w * z), int(h * z); x, y = int(j % nx * cw + (cw - W) / 2), int(j // nx * ch + (ch - H) / 2)
                c = premult(dds(GAME + '/' + f)[:, i * w:(i + 1) * w]); c = cubic(evened(c, told[f, i][0]) if (f, i) in told else c, H, W); im[y:y + H, x:x + W] = c[..., 3:] if dark else np.clip(c[..., :3] * gain, 0, 1); items.append((f, i, n, x, y, W, H, dark, gain))
            name = 's%03d' % len(index); save('%s/%s.png' % (WORK, name), bytes8(im)); index.append(dict(sheet=name, nx=nx, ny=ny, size=[int(np.median([t[k] for t in part])) for k in (3, 4)], items=items, note=note, about=[told[t[:2]][1] for t in part if t[:2] in told])); new += 1
    text = json.dumps(index); open(path, 'w').write(text); print('新增 %d 张，共 %d 张' % (new, len(index)))


def smooth():
    """Real-ESRGAN 放大 4 倍，颜色和透明度各一份，只做还没做过的。格子边长能整除工具的分块（500），接缝不会落在图标上"""
    out = TEMP + '/smooth'; path = out + '/index.json'; index = json.load(open(path)) if os.path.exists(path) else []; have = {(v[0], v[1]) for v in index}; first = 1 + max([v[2] for v in index], default=-1); cells = {}
    shutil.rmtree(out + '/in', ignore_errors=True); os.makedirs(out + '/in'); os.makedirs(out + '/out', exist_ok=True)
    for s in json.load(open(WORK + '/index.json')):
        for f, i, n, *_ in s['items']:
            if (f, i) in have: continue
            w, h = size(GAME + '/' + f); cells.setdefault(next(c for c in (50, 100, 125, 250, 500) if max(w // n, h) <= c - 8), []).append((f, i, w // n, h))
    def sheet(job):
        no, cell, part = job; n = 1000 // cell; im = np.zeros((2, 1000, 1000, 3)); r = []
        for j, (f, i, w, h) in enumerate(part): y, x = j // n * cell + (cell - h) // 2, j % n * cell + (cell - w) // 2; q = premult(dds(GAME + '/' + f)[:, i * w:(i + 1) * w]); im[0, y:y + h, x:x + w] = q[..., :3]; im[1, y:y + h, x:x + w] = q[..., 3:]; r.append((f, i, no, x, y, w, h))
        for k, v in zip(('p', 'a'), im):
            if k == 'p' or v.any(): save('%s/in/%03d_%s.png' % (out, no, k), bytes8(v))
        return r
    jobs = [(c, L[k:k + (1000 // c) ** 2]) for c, L in sorted(cells.items()) for k in range(0, len(L), (1000 // c) ** 2)]
    if not jobs: return print('没有新的')
    with ThreadPoolExecutor(12) as ex: index = sum(ex.map(sheet, [(no,) + j for no, j in enumerate(jobs, first)]), index)
    print('%d 张' % len(jobs), flush=True)
    subprocess.run([ESRGAN + '/realesrgan-ncnn-vulkan.exe', '-i', out + '/in', '-o', out + '/out', '-n', 'realesrgan-x4plus', '-s', '4', '-t', '500', '-m', ESRGAN + '/models'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    json.dump(index, open(path, 'w')); print('完成，共 %d 张' % len(glob.glob(out + '/out/*.png')))


# ---------------------------------------------------------------- 检查和校正 ----
def offset(a, b):
    """b 要移动多少才和 a 对齐，单位像素，准到约 0.05"""
    from scipy.ndimage import gaussian_filter
    g = lambda v: gaussian_filter(v @ np.array([.3, .6, .1]), 1.); a, b = g(a), g(b); a, b = a - gaussian_filter(a, 8), b - gaussian_filter(b, 8); w = np.hanning(a.shape[0])[:, None] * np.hanning(a.shape[1])[None]
    c = np.fft.ifft2(np.fft.fft2(a * w) * np.conj(np.fft.fft2(b * w))).real; n = c.shape; p = np.unravel_index(c.argmax(), n); r = []
    for k in (0, 1):
        v = [c[tuple((p[j] + d * (j == k)) % n[j] for j in (0, 1))] for d in (-1, 0, 1)]; t = p[k] + (v[0] - v[2]) / (2 * (v[0] - 2 * v[1] + v[2]) or 1); r.append(t - n[k] if t > n[k] / 2 else t)
    return r


rms = lambda P, o: float(np.sqrt(((shrink(P, *o.shape[:2]) - o) ** 2).mean()))


def _cut(s):
    """一张重画好的大张 -> 每个图标的 2 倍图。画偏了就移回来"""
    from img import load
    im = bmp('%s/out/%s.bmp' % (TEMP, s['sheet'])) / 255.; sent = load('%s/%s.png' % (WORK, s['sheet']))[..., :3] / 255.; out = []; k = im.shape[0] / SIDE
    for f, i, n, x, y, W, H, dark, *g in s['items']:
        w, h = size(GAME + '/' + f); w //= n; q = np.s_[round(y * k):round((y + H) * k), round(x * k):round((x + W) * k)]; c = im[q]; o = cubic(sent[y:y + H, x:x + W], h, w); t = offset(cubic(sent[y:y + H, x:x + W], *c.shape[:2]), c)
        best = min(((0., 0.), tuple(t)) if max(map(abs, t)) < c.shape[0] / h * 1.5 else ((0., 0.),), key=lambda d: rms(cubic(c, h * 2, w * 2, *d), o)); out.append((f, i, bytes8(cubic(c, h * 2, w * 2, *best)), dark, g[0] if g else 1., [v * h / c.shape[0] for v in best]))
    return out


def _cut_smooth(job):
    no, part = job; p = bmp('%s/smooth/out/%03d_p.bmp' % (TEMP, no)); a = '%s/smooth/out/%03d_a.bmp' % (TEMP, no); a = bmp(a) if os.path.exists(a) else p * 0 + 255; out = []
    for f, i, x, y, w, h in part: q = np.s_[y * 4:(y + h) * 4, x * 4:(x + w) * 4]; out.append((f, i, bytes8(shrink(np.concatenate([p[q], a[q].mean(2, keepdims=True)], 2) / 255., h * 2, w * 2))))
    return out


def _finish(job):
    """一个文件：各帧拼起来，配上透明度，校正，压缩"""
    from scipy.ndimage import maximum_filter, minimum_filter
    f, drawn, plain, told = job; a = dds(GAME + '/' + f); o = premult(a); h, w = a.shape[:2]; clear = o[..., 3].min() < .98; E = np.concatenate(plain, 1) / 255.; black = any(d[1] for d in drawn or ())
    if not clear: o[..., 3] = 1; E[..., 3] = 1
    m = a[..., 3] > .1; c = (o[..., :3][m].sum(0) / o[..., 3][m].sum()) if m.any() else np.zeros(3); one = clear and m.any() and c.max() > .2 and np.sqrt((((a[..., :3] - c)[m] ** 2).sum(1) * a[..., 3][m]).sum() / a[..., 3][m].sum()) < .06
    none, full = twice(maximum_filter(o[..., 3], 3) == 0), twice(minimum_filter(o[..., 3], 3) == 1); each = np.split(o, len(plain), 1); line, same = (np.concatenate([k(q) for q in each], 1) for k in (lambda q: twice(drawn_straight(q)), exact))
    def fit(P):
        """配上透明度：单色图标直接由亮度得出，纯黑的看画出来的形状，其他的见 opacity"""
        A = np.clip(P[..., :3] @ c / (c @ c), 0, 1)[..., None] if one else P[..., 3:] if P.shape[2] == 4 else E[..., 3:]; P = faithful(np.concatenate([P[..., :3], np.maximum(A, P[..., :3].max(2, keepdims=True))], 2), o)
        if clear: P = calm(P, o)
        if clear and not one and not black: P[..., 3] = opacity(P[..., :3], o, P[..., 3])
        P[none] = 0; P[..., 3][full] = 1; e = rms(P[..., :3], o[..., :3]); P = within(P, o); P[line] = same[line]; return P, e
    parts = []
    for (P, dark, gain, _), e in zip(drawn or (), plain):   # 有纯黑的帧时，其他帧的透明度取 Real-ESRGAN 的
        P = P / 255. / gain; parts.append(np.concatenate([P.mean(2, keepdims=True) * c, P.mean(2, keepdims=True)], 2) if dark else np.concatenate([P, e[..., 3:] / 255.], 2) if black else P)
    S, s = fit(E); G, g = fit(np.concatenate(parts, 1)) if parts else (S, 9.); how = told or ('g' if g < max(1.6 * s, min(3.2 * s, .037), .02) and g < .06 else 'r'); P = G if how in 'gG' else S; L = hdhide.lines(); w2 = 2 * w // len(plain)
    for (_, i), (s1, _) in ((k, v) for k, v in about().items() if k[0] == f and drawn and how == 'G'): P[:, i * w2:(i + 1) * w2] = repainted(drawn[i][0] / 255. / drawn[i][2], o[:, i * w2 // 2:(i + 1) * w2 // 2], s1)
    d = np.concatenate([hdhide.encode(q, L) for q in np.split(P, len(plain), 1)], 1); k = kept(o, half(hdhide.decode(d, L)))
    if not told and k < (.86 if h <= 16 else .6): how = '-' # 一两个像素宽的花纹、很小的符号：AI 看不懂，不如让着色器放大原图
    return (f, w, h, how, crc(GAME + '/' + f)), hdhide.mark(d).tobytes(), (g, s, max((abs(v) for d in drawn or () for v in d[3]), default=0.))


# ---------------------------------------------------------------- 存放 ----
def records():
    """icons.txt：文件、宽、高、谁画的（g = Gemini，r = Real-ESRGAN，大写的是人看过后定的）、原文件的校验值"""
    f = KEPT + '/icons.txt'; return [(n, int(w), int(h), how, int(c, 16)) for n, w, h, how, c in (l.rstrip('\n').split('\t') for l in open(f, encoding='utf-8'))] if os.path.exists(f) else []


def stored(rec):
    """icons_*.xz：各图标的像素依次相接 -> 每个图标的 (高, 宽, 4)，RGBA"""
    with ThreadPoolExecutor(8) as ex: d = np.concatenate([*ex.map(lambda f: np.frombuffer(lzma.open(f).read(), np.uint8), sorted(glob.glob(KEPT + '/icons_*.xz'))), np.zeros(0, np.uint8)])
    cut = np.cumsum([0] + [r[1] * r[2] * 4 for r in rec]); assert cut[-1] == len(d), 'src/icons 不完整'; return [d[a:b].reshape(r[2], r[1], 4) for r, a, b in zip(rec, cut, cut[1:])]


def keep(*names):
    """重画结果 -> src/icons，只处理有变化的（加 all 就全部重来）。画错的换成 Real-ESRGAN 的，情况写进 assets/icons/report.txt，按误差从大到小。
    检查会看走眼，人看过的以人为准：写图标名就用 Gemini 的，前面加 - 就用 Real-ESRGAN 的，记在 icons.txt 里，以后重做也算数"""
    want = wanted(); told = {r[0]: r[3] for r in records() if r[3] in 'GR'}; new = {f: 'R' if a[0] == '-' else 'G' for a in names if a != 'all' for f in named([a.lstrip('-')], want)[a.lstrip('-')]}; told.update(new)
    index = json.load(open(WORK + '/index.json')); many = {i[0]: i[2] for s in index for i in s['items']}; index = [s for s in index if os.path.exists('%s/out/%s.jpg' % (WORK, s['sheet']))]; fresh = {i[0] for s in index for i in s['items']}; old = [] if 'all' in names else records()
    skip = {r[0] for r in old if r[-1] == crc(GAME + '/' + r[0]) and r[0] not in new and (r[3] != 'r' or r[0] not in fresh)}; index = [s for s in index if any(i[0] not in skip for i in s['items'])]; parts, drawn, plain = {}, {}, {}
    for f, i, no, *v in json.load(open(TEMP + '/smooth/index.json')):
        if f in want and f not in skip: parts.setdefault(no, []).append((f, i, *v))
    bitmaps(['%s/out/%s.jpg' % (WORK, s['sheet']) for s in index], to=TEMP + '/out'); bitmaps(['%s/smooth/out/%03d_%s.png' % (TEMP, no, k) for no in parts for k in 'pa' if os.path.exists('%s/smooth/out/%03d_%s.png' % (TEMP, no, k))]); os.environ['OPENBLAS_NUM_THREADS'] = '1'
    with ProcessPoolExecutor(20) as ex:
        for r in ex.map(_cut, index):
            for f, i, *v in r: drawn.setdefault(f, {})[i] = v
        for r in ex.map(_cut_smooth, sorted(parts.items())):
            for f, i, p in r: plain.setdefault(f, {})[i] = p
        def job(f):
            n = many[f]; e = next(iter(plain[f].values())); d = drawn.get(f, {}); z = np.zeros_like(e)
            return f, [d.get(i, (z[..., :3], False, 1., (0, 0))) for i in range(n)] if set(plain[f]) <= set(d) else None, [plain[f].get(i, z) for i in range(n)], told.get(f)
        done = list(ex.map(_finish, map(job, sorted(plain)), chunksize=8))
    data = {r[0]: (r, d) for r, d in zip(old, stored(old)) if r[0] in want} if old else {}; data.update({r[0]: (r, d) for r, d, _ in done}); order = sorted((f for f in data if data[f][0][3] != '-'), key=lambda f: (folder(f), f)); os.makedirs(KEPT, exist_ok=True)
    files, room = [[]], 0
    for f in order:
        if room > 24 << 20: files.append([]); room = 0                                               # 压缩后约 11 MB
        d = bytes(data[f][1]); files[-1].append(d); room += len(d)
    for f in glob.glob(KEPT + '/icons*'): os.remove(f)
    def pack_one(k): lzma.open('%s/icons_%02d.xz' % (KEPT, k), 'wb', preset=6).write(b''.join(files[k]))
    with ThreadPoolExecutor(8) as ex: list(ex.map(pack_one, range(len(files))))
    open(KEPT + '/icons.txt', 'w', encoding='utf-8', newline='\n').writelines('%s\t%d\t%d\t%s\t%08x\n' % data[f][0] for f in order)
    p = WORK + '/report.txt'; said = {l.split('\t')[1]: l for l in open(p, encoding='utf-8')} if old and os.path.exists(p) else {}; said.update({r[0]: '%s\t%s\t%.4f\t%.4f\t%.2f\n' % (r[3], r[0], g, s, t) for r, _, (g, s, t) in done}); open(p, 'w', encoding='utf-8').writelines(sorted(said.values(), key=lambda l: -float(l.split('\t')[2])))
    print('%d 个图标，其中 Gemini 画的 %d 个，%.0f MB' % (len(order), sum(data[f][0][3] in 'gG' for f in order), sum(os.path.getsize(f) for f in glob.glob(KEPT + '/icons_*.xz')) / 1e6))


# ---------------------------------------------------------------- 写进模组 ----
def filled(path, o):
    """压缩格式的原图，引擎会把宽高补成 4 的倍数（141EC3648），图标的位置按补过的大小算，所以我们也补。补上的就是压缩块里本来有的内容"""
    d = open(path, 'rb').read(88); h, w = map(int, np.frombuffer(d, '<u4', 2, 12))
    if d[84:87] != b'DXT' or not (h % 4 or w % 4): return o
    a = np.round(dds(path, True) * 255).astype(np.uint8); v = np.round(a[..., 3] / 255 * 31).astype(np.uint8); a[..., 3] = np.where(v > 0, v << 3 | 7, 0); a[:h, :w] = o; return a


def build(game, out):
    """写进模组目录 out。内容相同的原图共用一份；游戏里已经变了的不动，保持原样"""
    rec = records(); have = {r[-1]: d for r, d in zip(rec, stored(rec))}; files = [f[len(game) + 1:].replace('\\', '/') for f in glob.glob(os.path.join(game, 'gfx', 'interface', '**', '*.dds'), recursive=True)]
    def one(f):
        c = crc(os.path.join(game, f)); t = os.path.join(out, f)
        if c in have: os.makedirs(os.path.dirname(t), exist_ok=True); hdfont.write_dds_bgra(t, filled(os.path.join(game, f), have[c])[..., [2, 1, 0, 3]])
        return c, have[c].nbytes if c in have else 0
    with ThreadPoolExecutor(16) as ex: done = list(ex.map(one, files))
    lost = [r[0] for r in rec if r[-1] not in {c for c, _ in done}]; print('  高清图标：%d 个文件，%.0f MB' % (sum(n > 0 for _, n in done), sum(n for _, n in done) / 1e6))
    if lost: print('  %d 个图标在游戏里已经变了，保持原样；重新走一遍 hdicons.py 的流程可以更新：%s' % (len(lost), ' '.join(lost[:5])))


if __name__ == '__main__':
    if sys.argv[1:2] not in (['pack'], ['smooth'], ['keep']): raise SystemExit(__doc__)
    {'pack': pack, 'smooth': smooth, 'keep': keep}[sys.argv[1]](*sys.argv[2:])
