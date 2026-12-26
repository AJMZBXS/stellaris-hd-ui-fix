# -*- coding: utf-8 -*-
"""从位图字体描出矢量轮廓，写成 TTF。

英文正文字体 cg_16b 是 Century Gothic 的 1 倍位图，游戏里没有它的字体文件，但有一张同字形的 34 像素大图 cg_34。
这里把大图里的每个字还原成"直线 + 曲率变化最小的曲线 + 真正的转角"，要求按面积采样后与原图逐像素相符：多数字最差的像素差 .12 上下，差到 ODD 以上的由 hdlatin.py 列出来。
得到的 TTF 只作中间文件，之后和其他字体一样由 FreeType 微调、光栅化（见 hdlatin.py）。

坐标：像素，y 向下。一条轮廓 = 点列 P + 节点 N，节点把轮廓分段，每段是直线或曲线。"""
import struct

import numpy as np
from scipy.ndimage import binary_fill_holes, label, map_coordinates
from scipy.sparse import coo_matrix, diags, vstack
from scipy.sparse.linalg import splu

SMOOTH, CORNER = 0, 1                                    # 节点：平滑相接 / 转角
CURVE, LINE, LEVEL, UPRIGHT = 0, 1, 2, 3                 # 段：曲线 / 斜线 / 水平线 / 竖直线


# ------------------------------------------------------------------ 几何 ----
def contours(V, iso=.5):
    """等值线（marching squares，线性插值），内部在前进方向左侧"""
    V = np.pad(V, 1)
    c = V > iso
    c = c[:-1, :-1] * 1 + c[:-1, 1:] * 2 + c[1:, 1:] * 4 + c[1:, :-1] * 8
    T, R, B, L = range(4)
    tab = {1: [(L, T)], 2: [(T, R)], 3: [(L, R)], 4: [(R, B)], 5: [(L, T), (R, B)], 6: [(T, B)], 7: [(L, B)], 8: [(B, L)], 9: [(B, T)],
           10: [(T, R), (B, L)], 11: [(B, R)], 12: [(R, L)], 13: [(R, T)], 14: [(T, L)]}
    nxt, pt = {}, {}
    for y, x in zip(*np.nonzero((c > 0) & (c < 15))):
        k = {T: (0, y, x), B: (0, y + 1, x), L: (1, y, x), R: (1, y, x + 1)}
        for a, b in tab[int(c[y, x])]:
            nxt[k[a]] = k[b]
            for q in (k[a], k[b]):
                o, i, j = q
                v, w = V[i, j], V[i + o, j + 1 - o]
                pt[q] = (j - 1 + (iso - v) / (w - v), i - 1) if o == 0 else (j - 1, i - 1 + (iso - v) / (w - v))
    out = []
    while nxt:
        k, path = next(iter(nxt)), []
        while k in nxt:
            path.append(pt[k])
            k = nxt.pop(k)
        if len(path) > 8:
            out.append(np.array(path))
    return out


def area(P):
    return .5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])


def _pieces(P):
    """闭合折线（每步短于 1 像素）在像素边界处切开 -> 边号, 中点在边上的位置, 中点, 向量"""
    d = np.roll(P, -1, 0) - P
    ts = np.zeros((len(P), 4))
    ts[:, 3] = 1
    for a in (0, 1):
        lo, hi = np.minimum(P[:, a], P[:, a] + d[:, a]), np.maximum(P[:, a], P[:, a] + d[:, a])
        g = np.ceil(lo)
        cut = (g > lo) & (g < hi)
        ts[cut, 1 + a] = (g[cut] - P[cut, a]) / d[cut, a]
    ts[:, 1:3] = np.sort(ts[:, 1:3], 1)
    e, k = np.nonzero(ts[:, 1:] - ts[:, :3] > 1e-12)
    t0, t1 = ts[e, k], ts[e, k + 1]
    m = (t0 + t1) / 2
    return e, m, P[e] + m[:, None] * d[e], d[e] * (t1 - t0)[:, None]


def cover(polys, h, w):
    """折线围成的面积在每个像素里的比例（符号随方向）"""
    A = np.zeros((h, w + 1))
    for P in polys:
        _, _, m, v = _pieces(P)
        i, j = np.floor(m[:, 0]).astype(int), np.floor(m[:, 1]).astype(int)
        ok = (i >= 0) & (i < w) & (j >= 0) & (j < h)
        i, j, m, v = i[ok], j[ok], m[ok], v[ok]
        np.add.at(A, (j, i), v[:, 1] * (i + 1 - m[:, 0]))
        np.add.at(A, (j, i + 1), v[:, 1] * (m[:, 0] - i))
    return np.cumsum(A, 1)[:, :w]


def _bend(P):
    """每点的前一点、后一点、切向、法向、步长、曲率"""
    k = np.arange(len(P))
    pr, nx = np.roll(k, 1), np.roll(k, -1)
    T = P[nx] - P[pr]
    T /= np.maximum(np.hypot(*T.T), 1e-9)[:, None]
    V = np.stack([T[:, 1], -T[:, 0]], 1)
    h = np.maximum(np.hypot(*(P[nx] - P).T), .02)
    h = (h + h[pr]) / 2
    return pr, nx, T, V, h, ((P[pr] - 2 * P + P[nx]) * V).sum(1) / h ** 2


def _turning(P, win):
    """每点周围 win 长度内的总转角（度）"""
    n = len(P)
    e = np.roll(P, -1, 0) - P
    a = np.arctan2(e[:, 1], e[:, 0])
    d = np.angle(np.exp(1j * (a - np.roll(a, 1))))
    k = max(1, int(round(win / np.hypot(*e.T).mean() / 2)))
    c = np.concatenate([[0], np.cumsum(np.concatenate([d[-k:], d, d[:k]]))])
    return np.degrees(c[2 * k + 1:2 * k + 1 + n] - c[:n])


class Path:
    """P = 点列（闭合），N = [(点号, 节点类型, 从这里开始的段的类型)]"""

    def __init__(self, P, N=()):
        self.P, self.N = P, list(N)

    def resample(self, h):
        Q = np.vstack([self.P, self.P[:1]])
        S = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(Q, axis=0).T))])
        at = lambda t: np.stack([np.interp(t % S[-1], S, Q[:, a]) for a in (0, 1)], 1)
        if not self.N:
            n = max(16, int(round(S[-1] / h)))
            return Path(at(np.arange(n) * S[-1] / n))
        out, N, o = [], [], 0
        for q, (i, k, g) in enumerate(self.N):
            j = self.N[(q + 1) % len(self.N)][0]
            a, b = S[i], S[j] + (S[-1] if j <= i else 0)
            n = max(5, int(round((b - a) / h)))
            out.append(at(a + np.arange(n) * (b - a) / n))
            N.append((o, k, g))
            o += n
        return Path(np.vstack(out), N)

    def seg(self, q):
        """第 q 段的点号，含两端节点"""
        n = len(self.P)
        i, j = self.N[q][0], self.N[(q + 1) % len(self.N)][0]
        return np.arange(i, j + 1 if j > i else j + n + 1) % n


# ------------------------------------------------------------------ 描边 ----
def _step(paths, C, lam, tol, win, far=.3, ridge=1e-2):
    """一步阻尼高斯-牛顿：让面积采样与 C 相符（误差小于 tol 的像素只占 win 的权重），同时让曲率的变化最小。
    曲线和直线上的点只沿法向移动，转角可以自由移动"""
    h, w = C.shape
    cov = cover([p.P for p in paths], h, w)
    r = C - np.abs(cov)
    sg, a = (1 if cov.sum() > 0 else -1), np.abs(r)
    wt = np.where(a > tol, 1., win).ravel()
    tgt = np.where(a > tol, np.sign(r) * (a - tol * .9), 0.).ravel()
    N = sum(len(p.P) for p in paths)
    ai, aj, av, B, c0, zi, zj, zv = [], [], [], [], [], [], [], []
    o = u0 = 0

    def add(i, j, v, m, rhs):
        B.append(coo_matrix((v, (i, j)), (m, 2 * N)).tocsr())
        c0.append(rhs)

    for p in paths:
        P, n = p.P, len(p.P)
        e, t, m, v = _pieces(P)
        c = np.floor(m[:, 1]).astype(int).clip(0, h - 1) * w + np.floor(m[:, 0]).astype(int).clip(0, w - 1)
        for q, u in ((e, 1 - t), ((e + 1) % n, t)):
            ai += [c, c]
            aj += [o + q, o + q + N]
            av += [-sg * v[:, 1] * u, sg * v[:, 0] * u]
        k = np.arange(n)
        pr, nx, T, V, hm, ka = _bend(P)
        cor, smo, lin = np.zeros((3, n), bool)
        for q, (i, kd, g) in enumerate(p.N):
            (cor if kd == CORNER else smo)[i] = True
            s = p.seg(q)
            if g:
                lin[s[1:-1]] = True
            if g in (LEVEL, UPRIGHT):
                z = 0 if g == UPRIGHT else 1
                add(np.repeat(np.arange(len(s) - 1), 2), (o + z * N + np.stack([s[:-1], s[1:]], 1)).ravel(), np.tile([-20., 20.], len(s) - 1), len(s) - 1, 20 * (P[s[1:], z] - P[s[:-1], z]))

        def curv(i, s, R):                               # 曲率对位移的导数（含步长的变化）
            a, b = V[i] / hm[i, None] ** 2, ka[i, None] * T[i] / hm[i, None]
            z = np.stack([pr[i], i, nx[i]], 1)
            return np.repeat(R, 6), np.stack([z + o, z + o + N], 2).ravel(), (np.stack([a + b, -2 * a, a - b], 1) * s[:, None, None]).ravel()

        ok = ~cor
        g = k[ok & ok[nx] & ~(lin & smo[nx]) & ~(smo & lin[nx]) & ~(lin & lin[nx])]
        s, R = np.sqrt(lam / hm[g]), np.arange(len(g))
        add(*[np.concatenate(z) for z in zip(curv(nx[g], s, R), curv(g, -s, R))], len(g), s * (ka[nx[g]] - ka[g]))
        i = k[lin]
        add(*curv(i, 30 * hm[i], np.arange(len(i))), len(i), 30 * hm[i] * ka[i])
        i, j = k[ok], k[cor]
        zi += [o + i, o + i + N, o + j, o + j + N]
        zj += [u0 + np.arange(len(i))] * 2 + [u0 + len(i) + np.arange(len(j)), u0 + len(i) + len(j) + np.arange(len(j))]
        zv += [V[i, 0], V[i, 1], np.ones(2 * len(j))]
        u0 += len(i) + 2 * len(j)
        o += n
    cat = np.concatenate
    A = coo_matrix((cat(av), (cat(ai), cat(aj))), (h * w, 2 * N)).tocsr()
    Z = coo_matrix((cat(zv), (cat(zi), cat(zj))), (2 * N, u0)).tocsr()
    A, B = A @ Z, vstack(B).tocsr() @ Z
    d = Z @ splu((A.T @ diags(wt) @ A + B.T @ B + diags(np.full(u0, ridge))).tocsc()).solve(A.T @ (wt * tgt) - B.T @ cat(c0))
    d *= min(1, far / max(np.abs(d).max(), 1e-9))
    out, o = [], 0
    for p in paths:
        n = len(p.P)
        out.append(Path(p.P + np.stack([d[o:o + n], d[o + N:o + N + n]], 1), p.N))
        o += n
    return out


def _primitives(P, tl, ta):
    """用最少的直线和圆弧拼出整条轮廓（动态规划，误差的均方根不超过 tl、ta）。返回 [(起点号, 是否直线, 圆心或方向)]"""
    n = len(P)
    i0 = int(np.abs(_turning(P, 1.3)).argmax())          # 从转得最急的地方断开
    Q = np.vstack([np.roll(P, -i0, 0)] * 2)[:n + 1]
    Q = Q - P.mean(0)
    x, y, z = Q[:, 0], Q[:, 1], (Q ** 2).sum(1)
    S = np.cumsum(np.vstack([np.zeros(9), np.stack([x, y, z, x * x, y * y, x * y, x * z, y * z, z * z], 1)]), 0)
    best, back = np.full(n + 1, np.inf), [None] * (n + 1)
    best[0] = 0
    for j in range(4, n + 1):
        i = np.arange(0, j - 3)
        m = j - i
        k = np.where(m >= 9, 2, 1)                       # 两端各约半像素被采样磨圆，不计
        N = m + 1 - 2 * k
        sx, sy, sz, xx, yy, xy, xz, yz, zz = ((S[j + 1 - k] - S[i + k]) / N[:, None]).T
        cxx, cyy, cxy, cxz, cyz, czz = xx - sx * sx, yy - sy * sy, xy - sx * sy, xz - sx * sz, yz - sy * sz, zz - sz * sz
        el = np.maximum((cxx + cyy) / 2 - np.sqrt((cxx - cyy) ** 2 / 4 + cxy ** 2), 0)         # 直线：较小的特征值
        det = np.maximum(cxx * cyy - cxy ** 2, 1e-12)    # 圆：z = 2ax + 2by + c 的最小二乘
        cx, cy = (cxz * cyy - cyz * cxy) / det / 2, (cyz * cxx - cxz * cxy) / det / 2
        R2 = np.maximum((sz - 2 * cx * sx - 2 * cy * sy) + cx ** 2 + cy ** 2, 1e-6)
        ec = np.maximum(czz - 2 * cx * cxz - 2 * cy * cyz, 0) / (4 * R2)
        cl = np.where(el < np.where(m > 12, tl, .6 * tl) ** 2, 1 + .5 * el / tl ** 2, np.inf)
        ca = np.where((ec < ta ** 2) & (m >= 8) & (R2 > 1.7), 1.35 + .5 * ec / ta ** 2, np.inf)
        c = best[i] + np.minimum(cl, ca)
        q = int(c.argmin())
        if c[q] < best[j]:
            t = .5 * np.arctan2(2 * cxy[q], cxx[q] - cyy[q])
            line = cl[q] <= ca[q]
            best[j], back[j] = c[q], (q, line, np.array([np.cos(t), np.sin(t)]) if line else np.array([cx[q], cy[q]]) + P.mean(0))
    out, j = [], n
    while j > 0:
        i, line, v = back[j]
        out.append(((i + i0) % n, line, v))
        j = i
    return out[::-1]


def _kind(v, L):
    """方向 v、长 L 的直线是不是水平或竖直。越短量得越不准，放得越宽；不校平的话，微调时会对不齐高度"""
    t = max(.035, .42 / L)
    return LEVEL if abs(v[1]) < t else UPRIGHT if abs(v[0]) < t else LINE


def _nodes(p, tl, ta, corner):
    """由直线、圆弧的接法定出节点：接缝处方向相差超过 corner 度的是转角"""
    P, n, pr = p.P, len(p.P), _primitives(p.P, tl, ta)
    m = len(pr)
    length, tan = [], []
    for q, (i, line, v) in enumerate(pr):
        j = pr[(q + 1) % m][0]
        s = np.arange(i, j + 1 if j > i else j + n + 1) % n
        length.append(np.hypot(*np.diff(P[s], axis=0).T).sum())
        a, b, c = P[s[0]], P[s[-1]], P[s[len(s) // 2]]
        if line:
            t = v if (b - a) @ v > 0 else -v
            tan.append((t, t))
        else:
            d = c - v
            w = 1 if (P[s[len(s) // 2 + 1]] - c) @ np.array([-d[1], d[0]]) > 0 else -1
            tan.append(tuple(w * np.array([-(q_ - v)[1], (q_ - v)[0]]) / max(np.hypot(*(q_ - v)), 1e-9) for q_ in (a, b)))
    cor = [abs(np.degrees(np.arctan2(tan[q - 1][1][0] * tan[q][0][1] - tan[q - 1][1][1] * tan[q][0][0], tan[q - 1][1] @ tan[q][0]))) > corner for q in range(m)]
    keep = []
    for q in range(m):
        v, a, b = pr[q][2], cor[q], cor[(q + 1) % m]
        ok = pr[q][1] and (a and b or (a or b) and length[q] > (5. if _kind(v, length[q]) == LINE else 4.2) or length[q] > 8)       # 圆顶被微调压平的一小段不算直线
        keep.append(_kind(v, length[q]) if ok else CURVE)
    N = sorted((pr[q][0], CORNER if cor[q] else SMOOTH, keep[q]) for q in range(m) if cor[q] or keep[q] or keep[q - 1])
    return Path(P, N if len(N) > 1 or cor[0] else [])


def _segments(p, skip=.9):
    """节点只有转角的轮廓：找出其中的直线。紧挨转角的一段会被采样磨圆，判断时不算"""
    def straight(Q, L):
        c = Q.mean(0)
        u = np.linalg.svd(Q - c, full_matrices=False)[2][0]
        return np.abs((Q - c) @ np.array([-u[1], u[0]])).max(), _kind(u, L)

    N = []
    for q, (i, k, _) in enumerate(p.N):
        s = p.seg(q)
        Q = p.P[s]
        S = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(Q, axis=0).T))])
        L, e = S[-1], len(Q) - 1
        core = Q[(S > skip) & (S < L - skip)]
        d, kind = straight(core if len(core) >= 5 else Q, L)
        if d < (.3 if len(core) < 5 else .12 if L < 4.4 else .14):
            N.append((i, k, kind))
            continue
        run = [None, None]                               # 从两端的转角出发，最长的直线部分
        for back in (0, 1):
            R, z = (Q[::-1], L - S[::-1]) if back else (Q, S)
            for m in range(int(np.searchsorted(z, skip)) + 5, len(R)):
                d, kind = straight(R[int(np.searchsorted(z, skip)):m + 1], z[m])
                if z[m] > L * .94 or d > .085:
                    break
                if z[m] > (5. if kind == LINE else 4.2):
                    run[back] = (m, kind)
        a, b = run
        if a and b and a[0] > e - b[0] - 5:
            a, b = (a, None) if a[0] >= b[0] else (None, b)
        N.append((i, k, a[1] if a else CURVE))
        if a:
            N.append((s[a[0] - 2], SMOOTH, CURVE))
        if b:
            N.append((s[e - b[0] + 2], SMOOTH, b[1]))
    return Path(p.P, N)


def _fit(A, C, steps, h=.25, lam=3., tol=.12):
    """节点已定的轮廓 -> (拟合后的轮廓, 代价)。代价 = 与原图的出入 + 弯曲和曲率的变化 + 转角个数"""
    for i in range(steps):
        A = _step([p.resample(h) for p in A] if i % 2 == 0 else A, C, lam * min(1, .02 * 2 ** i), tol, .03)
    R = np.abs(C - np.abs(cover([p.P for p in A], *C.shape)))
    E = 60 * (np.maximum(R - tol, 0) ** 2).sum() + .5 * (R ** 2).sum()
    for p in A:
        hm, ka = _bend(p.P)[4:]
        for q, (_, k, g) in enumerate(p.N or [(0, SMOOTH, CURVE)]):
            s = p.seg(q)[1:-1] if p.N else np.arange(len(ka))
            E += .05 * (k == CORNER)
            if g == CURVE and len(s) > 1:                # 只算曲率的变化，笔画的方头会被当成一小段圆弧，所以弯曲本身也要计一点（整圈的圆点除外）
                E += lam * (np.diff(ka[s]) ** 2 / hm[s[1:]]).sum() + .1 * bool(p.N) * (ka[s] ** 2 * hm[s]).sum()
    return A, float(E) if np.isfinite(E) else 1e9


ODD = .28                                                # 有像素差得比这还多，就是描得不像


def error(A, C):
    """与原图相差最大的那个像素差多少"""
    return float(np.abs(C - np.abs(cover([p.P for p in A], *C.shape))).max())


def _pinholes(C, A):
    """被墨迹围住的小孔（å ů 的圆圈、¼ 里的 4）只暗了一点，等值线看不见，或者小得被丢掉：各放一个面积相当的小圆，形状由拟合去调"""
    D = np.max([np.where(binary_fill_holes(C >= t, np.ones((3, 3))), t - C, 0) for t in np.linspace(.55, 1, 10)], 0)      # 比围住它的墨迹暗多少
    z, n = label(D > .05)
    outer = area(max(A, key=lambda p: abs(area(p.P))).P)
    seen = {z[int(y), int(x)] for p in A if area(p.P) * outer < 0 for x, y in p.P}
    out, t, (y, x) = [], np.linspace(0, 2 * np.pi, 24, endpoint=False), np.mgrid[:C.shape[0], :C.shape[1]] + .5
    for i in range(1, n + 1):
        w = np.where(z == i, D, 0)
        if w.max() >= .25 and i not in seen:
            s = w.sum()
            out.append(Path(np.stack([(w * x).sum() / s, (w * y).sum() / s], 0) + np.sqrt(max(s, .6) / np.pi) * np.stack([np.cos(t), np.sin(t)], 1)))
    return out


def _flat(p, C):
    """两个像素宽的平头（N、И 斜笔的末端）会被描成一个尖角，伸进没有墨迹的行里：在墨迹边缘处切平，一个角变成两个 -> [切过一处的轮廓]"""
    out, n = [], len(p.P)
    for i in [i for i, k, _ in p.N if k == CORNER]:
        Q = np.roll(p.P, -i, 0)
        x, y = Q[0]
        col = C[:, max(int(x - 1.5), 0):int(x + 2.5)].max(1)
        for d in (1, -1):
            r = int(y)
            while 0 < r < len(col) - 1 and col[r] < .03 and abs(r - int(y)) < 4:
                r += d
            e = r + 1 - col[r] if d == 1 else r + col[r]
            ok = (Q[:, 1] - e) * d > 0                   # 哪些点在边缘以内
            if col[r] < .03 or (e - y) * d < .2 or ok[0] or not ok.any():
                continue
            a, b = int(np.argmax(ok)), n - 1 - int(np.argmax(ok[::-1]))
            u, v = (q + (e - q[1]) / (w[1] - q[1]) * (w - q) for q, w in ((Q[b], Q[(b + 1) % n]), (Q[a - 1], Q[a])))
            top = np.linspace(u, v, max(4, int(np.hypot(*(v - u)) / .25) + 1))
            N = {0, len(top) - 1} | {len(top) - a + j for j in ((k - i) % n for k, t, _ in p.N if t == CORNER) if a <= j <= b}
            out.append(_segments(Path(np.vstack([top, Q[a:b + 1]]), [(j, CORNER, CURVE) for j in sorted(N)])))
    return out


def _sharp(p):
    """曲线段里拐得最急的地方（半径小于 2 像素）也许本来是个角 -> [加上一个角的轮廓]"""
    ka, out = np.abs(_bend(p.P)[5]), []
    for q, (_, _, g) in enumerate(p.N):
        s = p.seg(q)[3:-3]
        if g == CURVE and len(s) and ka[s].max() > .5:
            out.append(_segments(Path(p.P, [(i, CORNER, CURVE) for i in sorted({int(s[ka[s].argmax()])} | {i for i, k, _ in p.N if k == CORNER})])))
    return out


def trace(C, h=.25):
    """C = 覆盖率位图，四周至少空 1 像素。返回 [Path]"""
    up = 4
    g = [(np.arange(n * up) + .5) / up - .5 for n in C.shape]
    A = [Path((c + .5) / up).resample(h) for c in contours(map_coordinates(C, np.meshgrid(*g, indexing='ij'), order=3, mode='constant'))]
    A = [p for p in A if abs(area(p.P)) > .5]
    A, pins = A + [p.resample(h) for p in _pinholes(C, A)], len(A)
    for i in range(24):                                  # 先几乎不加平滑，把转角和直线显出来
        A = _step(A, C, .002, .02, 1.)
        if i % 4 == 3:
            A = [p.resample(h) for p in A]
    guess, cand = [], []                                 # 每条轮廓的几种拆法；没有哪种对所有字都好，所以都试，取代价最小的
    for p in A:
        t = np.abs(_turning(p.P, 1.3))
        n, k = len(t), max(2, int(round(.9 / h)))
        top = [i for i in range(n) if t[i] > 28 and t[i] >= t[np.arange(i - k, i + k + 1) % n].max() - 1e-9 and t[i] > t[i - 1]]
        G = [Path(p.P)] + [_segments(Path(p.P, [(i, CORNER, CURVE) for i in top if t[i] > lim])) for lim in (45, 57, 70)]
        G += [_nodes(p, *z) for z in ((.10, .05, 26), (.08, .04, 30), (.07, .07, 26), (.05, .035, 34), (.12, .08, 26))] if t.max() > 45 and len(guess) < pins else []
        guess.append(G)
        cand.append(sorted({i for g in G for i, k, _ in g.N if k == CORNER} | set(top)))
    cur = [G[3] for G in guess]
    now = 1e9
    for rnd in range(2):
        for q, G in enumerate(guess):
            E = [_fit(cur[:q] + [g] + cur[q + 1:], C, 14)[1] for g in G]
            now, cur[q] = min(E), G[int(np.argmin(E))]
        if len(guess) == 1:
            break
    while True:                                          # 再逐个试着增减转角
        got = []
        for q, p in enumerate(cur):
            have = [i for i, k, _ in p.N if k == CORNER]
            n = len(p.P)
            far = lambda i: min([min((i - j) % n, (j - i) % n) for j in have] or [99])
            for v in [have + [i] for i in cand[q] if far(i) > 3] + [[j for j in have if j != i] for i in have]:
                g = _segments(Path(p.P, [(i, CORNER, CURVE) for i in sorted(v)]))
                got.append((_fit(cur[:q] + [g] + cur[q + 1:], C, 14)[1], q, len(got), g))
        if not got or min(got)[0] > now - .02:
            break
        now, q, _, cur[q] = min(got)

    A, E = _fit(cur, C, 42)
    if E > 2 * now + 1:                                  # 有几个字（š ş）多拟合几轮反而散了，用挑选时的那一次
        A = _fit(cur, C, 14)[0]
    if error(A, C) > ODD:                                # 还是不像：试着切平尖角、补上漏掉的角
        cur, now = _fit(cur, C, 14)
        for _ in range(8):
            got = [(k,) + _fit(cur[:q] + [g] + cur[q + 1:], C, 14)[::-1] for q, p in enumerate(cur) for k, G in ((.1, _flat(p, C)), (-.1, _sharp(p))) for g in G]
            k, E, B = min(got, key=lambda v: v[1] - v[0], default=(0, 9e9, 0))
            if E > now + k:                              # 切平只要不变差就收，加角要明显变好
                break
            now, cur = E, B
        A = min([A, cur, _fit(cur, C, 42)[0]], key=lambda v: _fit(v, C, 0)[1])
    if any(len(_crossed(p.P)) for p in A):
        A = _untangle(A, C)
    return A


def _crossed(P):
    """轮廓和自己交叉的地方"""
    side = lambda O, U, V: (U[..., 0] - O[..., 0]) * (V[..., 1] - O[..., 1]) - (U[..., 1] - O[..., 1]) * (V[..., 0] - O[..., 0])
    a, b = P[:, None], np.roll(P, -1, 0)[:, None]
    c, d = a.swapaxes(0, 1), b.swapaxes(0, 1)
    return P[((side(a, b, c) * side(a, b, d) < 0) & (side(c, d, a) * side(c, d, b) < 0)).any(1)]


def _untangle(A, C):
    """轮廓和自己交叉了：要么是 ю 中间的横杠没了，补上；要么是转角冒出一根小刺（š、ş），挪动或拆开它。都不行就保持原样"""
    now, best = _fit(A, C, 0)[1], []
    for q, p in enumerate(A):
        X, n = _crossed(p.P), len(p.P)
        if not len(X):
            continue
        have = [i for i, k, _ in p.N if k == CORNER]
        new = [_bar(p, i, j) for i, j in zip(have, have[1:] + have[:1]) if (j - i) % n > n / 2 and np.hypot(*(p.P[i] - p.P[j])) < 1]
        for i in () if new else [i for i in have if np.hypot(*(X - p.P[i]).T).min() < 3]:
            for a, b in ((-2, -2), (2, 2), (-4, -4), (4, 4), (-6, -6), (6, 6), (-4, 4), (0, 6), (-6, 0), (-6, 6), (0, 10), (-10, 0), (0, 4), (-4, 0)):
                v = sorted({j for j in have if j != i} | {(i + a) % n, (i + b) % n})
                if all(min((j - k) % n, (k - j) % n) > 3 for j in v for k in v if j != k):
                    new.append(_segments(Path(p.P, [(j, CORNER, CURVE) for j in v])))
        for g in new:
            for steps in (14, 42):
                B, e = _fit(A[:q] + [g] + A[q + 1:], C, steps)
                if e < now + 1 and not any(len(_crossed(r.P)) for r in B):
                    best.append((e, len(best), B))
    return min(best)[2] if best else A


def _bar(p, i, j):
    """转角 i 到 j 是一整个圆圈，两头几乎碰在一起，都在一条竖笔画上（ю）：中间加一根 1 像素长、2 像素高的横杠"""
    n, m = len(p.P), (p.P[i] + p.P[j]) / 2
    ring, rest = (p.P[np.arange(a, b if b > a else b + n) % n] for a, b in ((i, j), (j, i)))
    x = m[0] + np.sign(ring[:, 0].mean() - m[0])
    ring = ring[np.abs(ring[:, 0] - m[0]) > 1.2]
    s = np.sign(ring[0, 1] - m[1])                       # 圆圈从横杠的哪一边开始
    bar = lambda x0, x1, y: np.stack([np.linspace(x0, x1, 5), np.full(5, y)], 1)
    keep = rest[np.where(np.arange(len(rest)) < len(rest) / 2, s * (rest[:, 1] - m[1]) < -1, s * (rest[:, 1] - m[1]) > 1)]
    P = [bar(m[0], x, m[1] + s), ring, bar(x, m[0], m[1] - s)[:4], bar(x, m[0], m[1] - s)[4:], keep]
    o = np.cumsum([0] + [len(v) for v in P])             # o[2]、o[3]：横杠另一边的两个转角
    P = np.vstack(P)
    near = lambda k: int(o[3] + np.hypot(*(P[o[3]:] - p.P[k]).T).argmin())
    N = {near(k): (t, g) for k, t, g in p.N if k not in (i, j) and (k - j) % n < len(rest)}
    N.update({0: (CORNER, LEVEL), 4: (CORNER, CURVE), int(o[2]): (CORNER, LEVEL), int(o[3]): (CORNER, UPRIGHT)})
    return Path(P, [(k, *N[k]) for k in sorted(N)])


# ------------------------------------------------------------------ 加粗 ----
def _meet(a, b, reach):
    """折线 a 的末端与 b 的开头（各沿切向延长 reach）在转角附近的交点 -> (a 保留的点数, b 起始点号, 交点) 或 None"""
    ta, tb = a[-1] - a[-2], b[1] - b[0]
    a, b = np.vstack([a, a[-1] + ta / np.hypot(*ta) * reach]), np.vstack([b[0] - tb / np.hypot(*tb) * reach, b])
    best = None
    for i in range(len(a) - 2, max(-1, len(a) - 16), -1):
        for j in range(min(len(b) - 1, 15)):
            u, v, w = a[i + 1] - a[i], b[j + 1] - b[j], b[j] - a[i]
            D = u[0] * v[1] - u[1] * v[0]
            if abs(D) < 1e-12:
                continue
            s, t = (w[0] * v[1] - w[1] * v[0]) / D, (w[0] * u[1] - w[1] * u[0]) / D
            if -1e-9 <= s <= 1 and -1e-9 <= t <= 1 and (best is None or len(a) - i + j < best[0]):
                best = (len(a) - i + j, i + 1, j, a[i] + s * u)
    return best and best[1:]


def embolden(paths, d):
    """轮廓向外移动 d（像素），转角保持尖锐"""
    if not d:
        return paths
    big = max(paths, key=lambda p: abs(area(p.P))).P
    sg = 1 if abs(area(big + .01 * _bend(big)[3])) > abs(area(big)) else -1
    out = []
    for p in paths:
        if abs(area(p.P)) < 3 and area(p.P) * area(big) < 0:       # 小孔不跟着缩小，否则又糊上了
            out.append(p)
            continue
        if not p.N:
            out.append(Path(p.P + sg * d * _bend(p.P)[3]))
            continue
        S = []
        for q in range(len(p.N)):
            Q = p.P[p.seg(q)]
            T = np.gradient(Q, axis=0)
            if len(Q) > 2:
                T[0], T[-1] = -3 * Q[0] + 4 * Q[1] - Q[2], 3 * Q[-1] - 4 * Q[-2] + Q[-3]
            T /= np.maximum(np.hypot(*T.T), 1e-9)[:, None]
            S.append(Q + sg * d * np.stack([T[:, 1], -T[:, 0]], 1))
        n, lo, hi, at = len(S), [0] * len(S), [len(s) for s in S], [None] * len(S)
        for q in range(n):                               # 节点 q：上一段的末端与本段的开头
            a, b = S[q - 1], S[q]
            c = (a[-1] + b[0]) / 2
            if p.N[q][1] == CORNER:
                m = _meet(a, b, 3 * abs(d) + .5)
                if m and np.hypot(*(m[2] - p.P[p.N[q][0]])) < 2.6 * abs(d):
                    hi[q - 1], lo[q], c = m[0], m[1], m[2]
            at[q] = c
        P, N, o = [], [], 0
        for q in range(n):
            s = S[q][max(1, lo[q]):min(len(S[q]) - 1, hi[q])]
            P += [at[q][None], s]
            N.append((o, p.N[q][1], p.N[q][2]))
            o += 1 + len(s)
        out.append(Path(np.vstack(P), N))
    return out


# ------------------------------------------------------------------- TTF ----
def _quads(p):
    """轮廓 -> [(x, y, 是否在曲线上)]，曲线段用二次贝塞尔：在水平、竖直切线和拐点处分开，每段转角不超过 40 度"""
    out = []
    if not p.N:                                          # 没有节点的闭合曲线：从最高点开始
        k = int(p.P[:, 1].argmin())
        p = Path(np.roll(p.P, -k, 0), [(0, SMOOTH, CURVE)])
    for q, (i, kd, g) in enumerate(p.N):
        Q = p.P[p.seg(q)]
        if len(Q) == 1 or (len(p.N) == 1 and len(Q) < 3):
            continue
        out.append((*Q[0], True))
        if g != CURVE or len(Q) < 5:
            continue
        T = np.gradient(Q, axis=0)
        T[0], T[-1] = -3 * Q[0] + 4 * Q[1] - Q[2], 3 * Q[-1] - 4 * Q[-2] + Q[-3]
        for e, z, r in ((0, q - 1, -1), (-1, (q + 1) % len(p.N), 0)):       # 与直线平滑相接的一端用直线的方向
            if p.N[q if e == 0 else z][1] == SMOOTH and p.N[z][2] != CURVE:
                s = p.P[p.seg(z)]
                T[e] = s[-1] - s[0]
            elif len(p.N) == 1:
                T[e] = Q[1] - Q[-2]
        a = np.unwrap(np.arctan2(T[:, 1], T[:, 0]))
        k = {0, len(Q) - 1}
        b = a / (np.pi / 2)
        for j in range(1, len(Q)):                       # 切线转过水平 / 竖直方向的地方
            r = np.round((b[j - 1] + b[j]) / 2)
            if (b[j - 1] - r) * (b[j] - r) < 0:
                m = j if abs(b[j] - r) < abs(b[j - 1] - r) else j - 1
                if 0 < m < len(Q) - 1:
                    k.add(m)
                    a[m] = r * np.pi / 2
        d = np.convolve(np.diff(a), np.ones(3) / 3, 'same')
        k |= {j for j in range(3, len(d) - 3) if d[j - 1] * d[j] < 0 and abs(a[j] - a[0]) > .1}
        k = sorted(k)
        for u, v in zip(k[:-1], k[1:]):
            turn = np.abs(np.diff(a[u:v + 1])).sum()
            m = max(1, int(np.ceil(turn / np.radians(40))))
            if m > 1:
                c = np.concatenate([[0], np.cumsum(np.abs(np.diff(a[u:v + 1])))])
                k += [u + int(np.searchsorted(c, turn * z / m)) for z in range(1, m)]
        k = sorted(set(k))
        for u, v in zip(k[:-1], k[1:]):
            A, B, w = np.array([np.cos(a[u]), np.sin(a[u])]), np.array([np.cos(a[v]), np.sin(a[v])]), Q[v] - Q[u]
            D = A[0] * B[1] - A[1] * B[0]
            if abs(D) > .02:
                s, t = (w[0] * B[1] - w[1] * B[0]) / D, (A[0] * w[1] - A[1] * w[0]) / D
                if 0 < s < 2 * np.hypot(*w) and 0 < t < 2 * np.hypot(*w):
                    out.append((*(Q[u] + s * A), False))
            if v < len(Q) - 1:
                out.append((*Q[v], True))
    return out


def _table(chars):
    """cmap 第 4 种格式"""
    seg = []
    for c, g in sorted(chars.items()):
        if seg and c == seg[-1][1] + 1 and g - c == seg[-1][2]:
            seg[-1][1] = c
        else:
            seg.append([c, c, g - c])
    seg.append([0xFFFF, 0xFFFF, 1])
    n = len(seg)
    k = 1 << (n.bit_length() - 1)
    body = struct.pack('>HHHH', 2 * n, 2 * k, k.bit_length() - 1, 2 * (n - k)) + struct.pack('>%dH' % n, *[s[1] for s in seg]) + b'\0\0' + struct.pack('>%dH' % n, *[s[0] for s in seg])
    body += struct.pack('>%dH' % n, *[s[2] & 0xFFFF for s in seg]) + bytes(2 * n)
    return struct.pack('>HHHHI', 0, 1, 3, 1, 12) + struct.pack('>HHH', 4, 6 + len(body), 0) + body


def write_ttf(path, glyphs, upem, asc, desc):
    """glyphs = {字符编号: (步进, [轮廓点列 (x, y, 是否在曲线上)])}，单位 1/upem em，y 向上，外轮廓顺时针"""
    order = sorted(glyphs)
    data, loca, hmtx = [], [0], [struct.pack('>Hh', upem // 2, 0)]
    loca.append(0)                                       # 0 号字形为空
    box, most = [0, 0, 1, 1], [1, 1]
    for cp in order:
        adv, cs = glyphs[cp]
        cs = [[(int(round(x)), int(round(y)), o) for x, y, o in c] for c in cs]
        cs = [[p for i, p in enumerate(c) if p != c[i - 1]] for c in cs]
        cs = [c for c in cs if len(c) > 2]
        pts, b = [p for c in cs for p in c], b''
        if pts:
            x, y = [p[0] for p in pts], [p[1] for p in pts]
            b = struct.pack('>hhhhh', len(cs), min(x), min(y), max(x), max(y)) + struct.pack('>%dH' % len(cs), *(np.cumsum([len(c) for c in cs]) - 1)) + b'\0\0' + bytes(int(p[2]) for p in pts)
            b += struct.pack('>%dh' % len(x), *np.diff([0] + x)) + struct.pack('>%dh' % len(y), *np.diff([0] + y))
            b += bytes(-len(b) % 4)
            box = [min(box[0], min(x)), min(box[1], min(y)), max(box[2], max(x)), max(box[3], max(y))]
            most = [max(most[0], len(pts)), max(most[1], len(cs))]
        data.append(b)
        loca.append(loca[-1] + len(b))
        hmtx.append(struct.pack('>Hh', int(round(adv)), min(x) if pts else 0))
    n = len(order) + 1
    tabs = {b'cmap': _table({c: i + 1 for i, c in enumerate(order)}), b'glyf': b''.join(data) or b'\0', b'hmtx': b''.join(hmtx), b'loca': struct.pack('>%dI' % len(loca), *loca),
            b'head': struct.pack('>IIIIHHQQhhhhHHhhh', 0x10000, 0x10000, 0, 0x5F0F3CF5, 3, upem, 0, 0, *box, 0, 8, 2, 1, 0),
            b'hhea': struct.pack('>IhhhHhhhhhhhhhhhH', 0x10000, asc, desc, 0, max(int(round(glyphs[c][0])) for c in order), 0, 0, box[2], 1, 0, 0, 0, 0, 0, 0, 0, n),
            b'maxp': struct.pack('>IHHHHHHHHHHHHHH', 0x10000, n, most[0], most[1], 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0)}
    k = 1 << (len(tabs).bit_length() - 1)
    out, o = [struct.pack('>IHHHH', 0x10000, len(tabs), 16 * k, k.bit_length() - 1, 16 * (len(tabs) - k))], 12 + 16 * len(tabs)
    for t in sorted(tabs):
        out.append(t + struct.pack('>III', 0, o, len(tabs[t])))
        o += len(tabs[t]) + -len(tabs[t]) % 4
    with open(path, 'wb') as f:
        f.write(b''.join(out) + b''.join(tabs[t] + bytes(-len(tabs[t]) % 4) for t in sorted(tabs)))
