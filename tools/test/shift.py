# -*- coding: utf-8 -*-
"""两张截图里同一块画面差了多少像素。背景（星球窗口的风景、外交画面的房间）改过以后用它：应当是 [0, 0]，和原版位置相同。

  python tools/test/shift.py 甲.png 乙.png y0 y1 x0 x1

先打印 乙 相对 甲 移动了多少（向下、向右），再打印抹掉细节后的平均差别。画面没变时在 1 以下；里面有会动的人物时大一些。"""
import os, sys
import numpy as np
from scipy.ndimage import gaussian_filter as G
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from img import load


def shift(a, b):
    p, q = (G(i.mean(2).astype(float), 2) for i in (a, b)); w = np.outer(np.hanning(p.shape[0]), np.hanning(p.shape[1]))
    P, Q = (np.fft.fft2((G(i, 1) - G(i, 12)) * w) for i in (p, q)); c = np.fft.ifft2(P.conj() * Q / (abs(P * Q) + 1e-3)).real      # phase correlation
    return [int(k - n if k > n // 2 else k) for k, n in zip(np.unravel_index(c.argmax(), c.shape), c.shape)], abs(p - q).mean()


if __name__ == '__main__':
    if len(sys.argv) < 7: raise SystemExit(__doc__)
    y0, y1, x0, x1 = map(int, sys.argv[3:7]); d, m = shift(*(load(f)[y0:y1, x0:x1, :3] for f in sys.argv[1:3])); print('moved (down, right) %s, mean difference %.2f' % (d, m))
