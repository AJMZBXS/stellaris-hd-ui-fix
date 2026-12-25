# -*- coding: utf-8 -*-
"""malgun_goth_24 的轮廓：从 src/fonts/selawk.ttf（Selawik Regular，微软的开源字体，OFL 1.1）做出来，给 hdlatin.py 用。

原版这种字是用微软的 Malgun Gothic 画的，它的英文就是放大 1.0265 倍的 Segoe UI。v0.5.0 直接用游戏自带的 malgun.ttf，
但微软不允许把这个字体转成逐字的图片放进游戏，所以从 v0.5.1 起换成 Selawik：它就是微软做来代替 Segoe UI 的，字宽和大写高度都一样。

只有小写字母矮 5%（x 高 476，Segoe UI 是 500，每 1000 单位）。这里把小写字母的主体拉高 LIFT 倍，重音符号、点和竖笔的顶端不动；
大写 J 收到基线上，和原版一样。LIFT = 1.045 是在 1.1 到 2.0 倍十档里量出来的：九档的小写高度和 malgun.ttf 画出来的相同，2.0 倍矮 1 个像素。
OTHER 里的符号，Selawik 画得比原版粗，位置也差一两个像素，所以留空，由 hdlatin.py 改从 Noto Sans 取；它没有的 ª º 也是这样。
德语的开引号 „ 在 Selawik 自己的文件里边框写错了，直接用会偏到前一个字上；这里按轮廓重算边框，位置就对了。
改过的字体只作中间文件，放在 build/cache，不进模组。
"""
import struct

import hdtrace

LIFT = 1.045
LOW = set(range(97, 123)) | set(range(0xDF, 0x100)) - {0xF7} | {0x153, 0x161, 0x17E}
OTHER = set(map(ord, '²³¹@¤¢©®«»‹›'))


class Ttf:
    def __init__(self, path):
        b = self.b = open(path, 'rb').read()
        self.t = {b[12 + 16 * i:16 + 16 * i]: struct.unpack_from('>I', b, 20 + 16 * i)[0] for i in range(struct.unpack_from('>H', b, 4)[0])}
        self.upm, = struct.unpack_from('>H', b, self.t[b'head'] + 18)
        self.long, = struct.unpack_from('>h', b, self.t[b'head'] + 50)
        self.nh, = struct.unpack_from('>H', b, self.t[b'hhea'] + 34)
        self.map, c = {}, self.t[b'cmap']
        for i in range(struct.unpack_from('>H', b, c + 2)[0]):
            pid, _, of = struct.unpack_from('>HHI', b, c + 4 + 8 * i)
            q = c + of
            if pid == 3 and struct.unpack_from('>H', b, q)[0] == 4:
                n = struct.unpack_from('>H', b, q + 6)[0] // 2
                end, start, delta, ro = (struct.unpack_from('>%dH' % n, b, q + 14 + 2 * n * j + (2 if j else 0)) for j in range(4))
                for j in range(n):
                    for u in range(start[j], min(end[j], 0xFFFE) + 1):
                        g = u + delta[j] & 0xFFFF if not ro[j] else struct.unpack_from('>H', b, q + 16 + 6 * n + 2 * j + ro[j] + 2 * (u - start[j]))[0]
                        if ro[j] and g:
                            g = g + delta[j] & 0xFFFF
                        if g:
                            self.map.setdefault(u, g)

    def advance(self, g):
        return struct.unpack_from('>H', self.b, self.t[b'hmtx'] + 4 * min(g, self.nh - 1))[0]

    def outline(self, g):
        """-> [[(x, y, 是否在曲线上)]]；带重音的字由几个部件拼成"""
        b, l = self.b, self.t[b'loca']
        a, e = struct.unpack_from('>II', b, l + 4 * g) if self.long else [2 * v for v in struct.unpack_from('>HH', b, l + 2 * g)]
        if a == e:
            return []
        p = self.t[b'glyf'] + a
        n, = struct.unpack_from('>h', b, p)
        p += 10
        if n < 0:
            out, more = [], 32
            while more:
                fl, gi = struct.unpack_from('>HH', b, p)
                assert fl & 2, '部件按点对齐，没有处理'
                dx, dy = struct.unpack_from('>hh' if fl & 1 else '>bb', b, p + 4)
                p += 8 if fl & 1 else 6
                m = (1, 0, 0, 1)
                if fl & 8:
                    m, p = (struct.unpack_from('>h', b, p)[0] / 16384, 0, 0, struct.unpack_from('>h', b, p)[0] / 16384), p + 2
                elif fl & 64:
                    m, p = (struct.unpack_from('>h', b, p)[0] / 16384, 0, 0, struct.unpack_from('>h', b, p + 2)[0] / 16384), p + 4
                elif fl & 128:
                    m, p = tuple(v / 16384 for v in struct.unpack_from('>4h', b, p)), p + 8
                out += [[(x * m[0] + y * m[2] + dx, x * m[1] + y * m[3] + dy, on) for x, y, on in c] for c in self.outline(gi)]
                more = fl & 32
            return out
        ends = struct.unpack_from('>%dH' % n, b, p)
        p += 2 * n
        p += 2 + struct.unpack_from('>H', b, p)[0]
        fl = []
        while len(fl) <= ends[-1]:
            v = b[p]
            p += 1
            fl.append(v)
            if v & 8:
                fl += [v] * b[p]
                p += 1
        axes = []
        for short, same in ((2, 16), (4, 32)):
            v, s = 0, []
            for q in fl:
                if q & short:
                    v += b[p] if q & same else -b[p]
                    p += 1
                elif not q & same:
                    v += struct.unpack_from('>h', b, p)[0]
                    p += 2
                s.append(v)
            axes.append(s)
        pts = [(x, y, q & 1) for x, y, q in zip(*axes, fl)]
        return [pts[i:j + 1] for i, j in zip([0] + [e + 1 for e in ends[:-1]], ends)]


def prepare(src, dst):
    """改好写到 dst，返回 dst"""
    f = Ttf(src)
    xh = max(y for c in f.outline(f.map[ord('x')]) for _, y, _ in c)
    edge = xh * 1.03                                     # 圆的字母比 x 略高

    def lift(cs):
        out = []
        for c in cs:
            lo, top = min(p[1] for p in c), max(p[1] for p in c)
            if lo > edge:                                # 重音符号、i 和 j 的点
                out.append(c)
                continue
            y2 = lambda y: y if y <= 0 else y * LIFT if y <= edge or top <= xh * 1.05 else edge * LIFT + (y - edge) * (top - edge * LIFT) / (top - edge)
            out.append([(x, round(y2(y)), on) for x, y, on in c])
        return out

    def stand(cs):
        lo, top, to = min(p[1] for c in cs for p in c), max(p[1] for c in cs for p in c), -round(.012 * f.upm)
        return [[(x, round(to + (y - lo) * (top - to) / (top - lo)), on) for x, y, on in c] for c in cs]

    glyphs = {}
    for u, g in f.map.items():
        if u <= 0x2300 and u not in OTHER:
            c = f.outline(g)
            glyphs[u] = f.advance(g), lift(c) if c and u in LOW else stand(c) if u == ord('J') else c
    hdtrace.write_ttf(dst, glyphs, f.upm, round(f.upm * 1.08), -round(f.upm * .27))
    return dst
