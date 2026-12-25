# -*- coding: utf-8 -*-
"""高清背景：星球窗口的风景和城市、外交画面的房间、方舟。文件名、大小都不变，2 倍大图藏在图片自己里面（格式见 hdhide.py），由着色器还原。

为什么不直接换成 2 倍大的图：引擎按贴图的尺寸决定画多大，图大一倍，画面也大一倍，只看得到左下角。
放大用本机的 Real-ESRGAN（tools/hdicons.py 开头有说明），不用任何人的额度。颜色和透明度分开放大：透明的地方先填上邻近的颜色，交界处才不会有黑边或白边。
结果存在 src/scenes，平时 build.py 直接用。只在游戏更新、图片有变化时才需要重做，约 10 分钟：
  python tools/hdscene.py            只做有变化的；加 all 全部重来
"""
import glob
import lzma
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, 'test')]
import hdfont
import hdhide
from hdicons import ESRGAN, GAME, ROOT, bitmaps, bmp, bytes8, crc, dds, half, shrink, size, soft, twice
from img import save

WORK, KEPT = os.path.join(ROOT, 'build', 'ai', 'scenes').replace('\\', '/'), os.path.join(ROOT, 'src', 'scenes')
WHERE = 'gfx/portraits/environments/*.dds', 'gfx/portraits/city_sets/*.dds', 'gfx/portraits/arkships/**/*.dds'
flat = lambda f: f[len('gfx/portraits/'):-4].replace('/', '+')               # 临时文件名


def wanted(game=GAME):
    """要大图的文件。4x4 的是空图"""
    return [f for f in sorted(f[len(game) + 1:].replace('\\', '/') for w in WHERE for f in glob.glob(game + '/' + w, recursive=True)) if min(size(game + '/' + f)) > 16]


def bleed(a):
    """直通的颜色，透明的地方填上邻近的颜色，由粗到细"""
    w = (a[..., 3:] > .02).astype(np.float32); c = a[..., :3] * w; L = [(c, w)]
    while min(L[-1][0].shape[:2]) > 2:
        c, w = (np.pad(v, ((0, v.shape[0] % 2), (0, v.shape[1] % 2), (0, 0)), mode='edge') for v in L[-1]); L.append((half(c), half(w)))
    f = L[-1][0] / np.maximum(L[-1][1], 1e-6)
    for c, w in L[-2::-1]: f = soft(f)[:c.shape[0], :c.shape[1]]; f = c / np.maximum(w, 1e-6) * np.minimum(w, 1) + f * (1 - np.minimum(w, 1))
    return np.where(a[..., 3:] > .02, a[..., :3], f).astype(np.float32)


def like(P, o):
    """AI 会偏色、锐化过头：大块的颜色照原图补回去，明暗限制在原图周围 3x3 像素的范围里"""
    from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter
    for _ in range(3): P = P + soft(gaussian_filter(o - half(P), (.8, .8, 0), mode='nearest'))
    lo, hi = (twice(k(o, (3, 3, 1), mode='nearest')) for k in (minimum_filter, maximum_filter)); P = np.clip(P, lo, hi); return np.clip(P + .6 * soft(o - half(P)), lo, hi)


def finish(f):
    """AI 放大 4 倍的颜色和透明度 -> 2 倍大图 -> 藏进原尺寸的图里"""
    from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter
    a = dds(GAME + '/' + f); h, w = a.shape[:2]; o = a[..., 3:]; big = lambda k: '%s/out/%s_%s.bmp' % (WORK, flat(f), k); C = like(shrink(bmp(big('p')) / np.float32(255), 2 * h, 2 * w), bleed(a)); A = np.ones((2 * h, 2 * w, 1), np.float32)
    if o.min() < .98:                                       # 雾、阴影的透明度平滑放大，AI 会画出硬边
        S = soft(o); k = maximum_filter(abs(o - gaussian_filter(o, (.7, .7, 0), mode='nearest')), (3, 3, 1))
        for _ in range(3): S += soft(o - half(S))
        A = like(shrink(bmp(big('a')).mean(2, keepdims=True) / np.float32(255), 2 * h, 2 * w), o); A = np.clip(S + (A - S) * soft(np.clip((k - .012) / .03, 0, 1)), 0, 1); A[twice(maximum_filter(o, (3, 3, 1)) == 0)] = 0; A[twice(minimum_filter(o, (3, 3, 1)) == 1)] = 1
    P = np.concatenate([C * A, A], 2).astype(np.float32); d = hdhide.encode(P, hdhide.lines()); q = np.concatenate([a[..., :3] * o, o], 2); d = hdhide.mark(d); return (f, w, h, crc(GAME + '/' + f)), d.tobytes(), float(np.sqrt(((half(hdhide.decode(d, hdhide.lines())) - q) ** 2).mean()))


def enlarge(files):
    """Real-ESRGAN，颜色和透明度各一份。一次 60 张，中断了可以接着做"""
    os.makedirs(WORK + '/out', exist_ok=True); done = lambda f, k: os.path.exists('%s/out/%s_%s.png' % (WORK, flat(f), k)) and os.path.getmtime('%s/out/%s_%s.png' % (WORK, flat(f), k)) > os.path.getmtime(GAME + '/' + f)
    def write(f):
        a = dds(GAME + '/' + f); n = 0
        if not done(f, 'p'): save('%s/in/%s_p.png' % (WORK, flat(f)), bytes8(bleed(a))); n += 1
        if a[..., 3].min() < .98 and not done(f, 'a'): save('%s/in/%s_a.png' % (WORK, flat(f)), bytes8(a[..., 3:].repeat(3, 2))); n += 1
        return n
    for i in range(0, len(files), 60):
        shutil.rmtree(WORK + '/in', ignore_errors=True); os.makedirs(WORK + '/in')
        with ThreadPoolExecutor(8) as ex: n = sum(ex.map(write, files[i:i + 60]))
        if n: subprocess.run([ESRGAN + '/realesrgan-ncnn-vulkan.exe', '-i', WORK + '/in', '-o', WORK + '/out', '-n', 'realesrgan-x4plus', '-s', '4', '-t', '400', '-m', ESRGAN + '/models'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print('  放大 %d / %d' % (min(i + 60, len(files)), len(files)), flush=True)


def records():
    """scenes.txt：文件、宽、高、原文件的校验值"""
    f = KEPT + '/scenes.txt'; return [(n, int(w), int(h), int(c, 16)) for n, w, h, c in (l.rstrip('\n').split('\t') for l in open(f, encoding='utf-8'))] if os.path.exists(f) else []


def stored(rec):
    with ThreadPoolExecutor(8) as ex: d = np.concatenate([*ex.map(lambda f: np.frombuffer(lzma.open(f).read(), np.uint8), sorted(glob.glob(KEPT + '/scenes_*.xz'))), np.zeros(0, np.uint8)])
    cut = np.cumsum([0] + [r[1] * r[2] * 4 for r in rec]); assert cut[-1] == len(d), 'src/scenes 不完整'; return [d[a:b].reshape(r[2], r[1], 4) for r, a, b in zip(rec, cut, cut[1:])]


def main(again=False):
    t = time.time(); want = wanted(); old = [] if again else records(); keep = {r[0]: (r, d) for r, d in zip(old, stored(old)) if r[0] in want and r[-1] == crc(GAME + '/' + r[0])} if old else {}; todo = [f for f in want if f not in keep]; print('%d 张背景，%d 张要做' % (len(want), len(todo)), flush=True)
    enlarge(todo); bitmaps(['%s/out/%s_%s.png' % (WORK, flat(f), k) for f in todo for k in 'pa' if os.path.exists('%s/out/%s_%s.png' % (WORK, flat(f), k))]); print('  转换完，%.0f 秒' % (time.time() - t), flush=True); os.environ['OPENBLAS_NUM_THREADS'] = '1'
    with ProcessPoolExecutor(12) as ex: done = list(ex.map(finish, todo, chunksize=2))
    for f in glob.glob(WORK + '/out/*.bmp'): os.remove(f)
    for r, d, e in done: keep[r[0]] = r, d
    print('  缩回去和原图最不一样的：' + '、'.join('%s %.3f' % (flat(r[0]), e) for r, _, e in sorted(done, key=lambda v: -v[2])[:8])); os.makedirs(KEPT, exist_ok=True); files, room = [[]], 0
    for f in want:
        if room > 48 << 20: files.append([]); room = 0
        files[-1].append(bytes(keep[f][1])); room += len(files[-1][-1])
    for f in glob.glob(KEPT + '/scenes*'): os.remove(f)
    def pack(k): lzma.open('%s/scenes_%02d.xz' % (KEPT, k), 'wb', preset=6).write(b''.join(files[k]))
    with ThreadPoolExecutor(10) as ex: list(ex.map(pack, range(len(files))))
    open(KEPT + '/scenes.txt', 'w', encoding='utf-8', newline='\n').writelines('%s\t%d\t%d\t%08x\n' % keep[f][0] for f in want); print('%d 张，%.0f MB，%.0f 秒' % (len(want), sum(os.path.getsize(f) for f in glob.glob(KEPT + '/scenes_*.xz')) / 1e6, time.time() - t))


def build(game, out):
    """写进模组目录 out。游戏里已经变了的不动，保持原样"""
    rec = records(); lost = []
    def one(v):
        (f, w, h, c), d = v; g, t = os.path.join(game, f), os.path.join(out, f)
        if not os.path.exists(g) or crc(g) != c: lost.append(f); return 0
        os.makedirs(os.path.dirname(t), exist_ok=True); hdfont.write_dds_bgra(t, d[..., [2, 1, 0, 3]]); return d.nbytes
    with ThreadPoolExecutor(16) as ex: n = list(ex.map(one, zip(rec, stored(rec))))
    print('  高清背景：%d 个文件，%.0f MB' % (sum(k > 0 for k in n), sum(n) / 1e6))
    if lost: print('  %d 张背景在游戏里已经变了，保持原样；重新运行 hdscene.py 可以更新：%s' % (len(lost), ' '.join(lost[:5])))


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['all']): raise SystemExit(__doc__)
    main(sys.argv[1:] == ['all'])
