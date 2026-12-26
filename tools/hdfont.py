# -*- coding: utf-8 -*-
"""高清字体生成器（配合 src/gfx/FX/text.fxh 使用）。

原理
  群星的 .fnt 以"排版单位"描述字形，UV = x / scaleW，与贴图真实像素无关；界面缩放（gui_scale）只是把 1 倍
  贴图用双线性放大，所以原版发糊。这里的度量仍按原字号写，排版不变；贴图里则存着每个字在每一档缩放下的成品：
      1.0、1.1 …… 2.0 倍    按该倍率直接光栅化并微调（hinting），1 个像素 = 1 个屏幕像素
      3.0 倍                未微调，供其他倍率做面积平均
  着色器算出当前倍率，命中其中一档就逐像素取用，效果等同按这个分辨率原生渲染。

  界面的虚拟尺寸会取整（例如 4K、1.8 倍：2160 / 1.8 被截成 1199），实际倍率是 1.8015 而不是 1.8。
  若直接按 UV 取整，约 2% 的文字行会有一排像素被画两次。所以着色器由 UV 求出笔位和基线在屏幕上的位置，
  只取整一次，再从那里数像素，笔画不会重复或丢失，同一行字的基线也总是对齐。

贴图不是图片，而是一块按 32 位字编址的内存（无压缩 BGRA，每行 WIDE 个字，字节顺序 b g r a = 低到高）
  字 0       b'HDT2'，认出这是我们的页
  字 1       内容种类 | 字的亮度 << 8 | 格距 << 16
  字 2       列数 | 行数 << 8
  字 8 起    目录，每个字形 ENTRY 个字：
                 0        (矩形左边 + 128) | (矩形顶边 + 128) << 8        单位，相对笔位、基线，向上为正
                 1 + 2k   第 k 档图的首字编号（24 位）| 宽 << 24
                 2 + 2k   高 | (左 + 128) << 8 | (顶 + 128) << 16 | 1 << 24      像素；没有这一档时两个字都是 0
  其后       各图的像素，从左到右、从上到下连着放，每张图从整字开始。内容种类：
                 0  每像素 4 位：覆盖率 0 ~ 15。误差不超过 8/255，比原来的 DXT5 还小
                 1  每像素 16 位：字形覆盖率 m、黑色阴影 h。着色器合成 A = 1 - (1 - m)(1 - h)，RGB = K m / A，
                    K 是字的亮度（原版带阴影的位图字体就是这样画的）
                 2  每像素 32 位：字和阴影已经合成好的 BGRA
  .fnt 里的 x、y 只用来传递字形编号：页面虚拟成 列数 x 行数 个格子，每格 格距 x 格距 个单位，字形矩形放在格子左上角。

约束
  - 矩形必须盖住每一档图的全部像素，算上取整的偏移（见 _rects），否则字的边缘会被切掉。
  - 着色器取整时向左上偏 0.02 像素，避免恰好 .5 时的抖动。
  - 笔画边缘按 Windows 原生渲染（DirectWrite 灰度）逐字拟合：水平方向轻微平滑（SOFT 像素）、
    竖直方向保持对齐、再做 1.8 灰度校正（GAMMA）。只加粗不平滑会显得像锐化过头。
  - TrueType 字体自带微调程序的，就用它来微调（Font.own），和 DirectWrite 几乎逐像素相同；没有的用 FreeType 的自动微调。
    引擎把每个字的步进取整了，和字体设计的差一点。多出来的平分到字的左右，不够的把字收窄，否则放大以后字距忽宽忽窄、
    小字挨在一起（.otf 照引擎的样子，都留在右边）。
"""
import ctypes as C
import os
import struct

import numpy as np

EXACT = tuple(k / 10 for k in range(10, 21))
BASE = 3.0
PICTURES = EXACT + (BASE,)                            # 次序、个数和 text.fxh 一致
WIDE, FIRST, ENTRY = 4096, 8, 1 + 2 * len(PICTURES)
SOFT = 0.8                                            # 水平平滑：三角核半宽（屏幕像素），与 text.fxh 的 HdFontSample 一致
HX = 5                                                # 为此在水平方向多采样的倍数
MAX_TEX = 16384
MAX_FILE = 0x2C00000                                  # 引擎拒绝加载超过 44 MiB 的贴图文件

# ---------------------------------------------------------------- FreeType ----
_long, _vp = C.c_long, C.c_void_p


class _Gen(C.Structure): _fields_ = [('d', _vp), ('f', _vp)]
class _BBox(C.Structure): _fields_ = [(k, _long) for k in ('x0', 'y0', 'x1', 'y1')]
class _Vec(C.Structure): _fields_ = [('x', _long), ('y', _long)]
class _Bmp(C.Structure): _fields_ = [('rows', C.c_uint), ('width', C.c_uint), ('pitch', C.c_int), ('buf', _vp), ('grays', C.c_ushort), ('mode', C.c_ubyte), ('pal', C.c_ubyte), ('palette', _vp)]
class _Met(C.Structure): _fields_ = [(k, _long) for k in ('w', 'h', 'bx', 'by', 'adv', 'vbx', 'vby', 'vadv')]
class _Slot(C.Structure): _fields_ = [('lib', _vp), ('face', _vp), ('next', _vp), ('gi', C.c_uint), ('gen', _Gen), ('m', _Met), ('lha', _long), ('lva', _long), ('adv', _Vec), ('fmt', C.c_uint), ('bm', _Bmp), ('left', C.c_int), ('top', C.c_int)]
class _SizeM(C.Structure): _fields_ = [('xppem', C.c_ushort), ('yppem', C.c_ushort), ('xs', _long), ('ys', _long), ('asc', _long), ('desc', _long), ('height', _long), ('maxadv', _long)]
class _SizeR(C.Structure): _fields_ = [('face', _vp), ('gen', _Gen), ('m', _SizeM)]
class _Face(C.Structure): _fields_ = [('nf', _long), ('fi', _long), ('ff', _long), ('sf', _long), ('ng', _long), ('fam', C.c_char_p), ('sty', C.c_char_p), ('nfs', C.c_int), ('av', _vp), ('ncm', C.c_int), ('cms', _vp), ('gen', _Gen), ('bbox', _BBox), ('upem', C.c_ushort), ('asc', C.c_short), ('desc', C.c_short), ('height', C.c_short), ('maw', C.c_short), ('mah', C.c_short), ('up', C.c_short), ('ut', C.c_short), ('slot', C.POINTER(_Slot)), ('size', C.POINTER(_SizeR))]


def gamma(a):
    """浅色文字的覆盖率校正，等同 DirectWrite 默认的 1.8 灰度；a 为 0~1"""
    return a + a * (1 - a) * (1.1410 - .7442 * a)


def _kernel():
    n = int(round(SOFT * HX))
    t = np.convolve(np.ones(n), np.ones(n))
    k = np.convolve(np.ones(HX), t)
    return (k / k.sum()).astype(np.float32)


_K = _kernel()
_LUT = np.round(gamma(np.arange(256) / 255) * 255).astype(np.uint8)


class _Mat(C.Structure): _fields_ = [(k, _long) for k in ('xx', 'xy', 'yx', 'yy')]


NO_HINT, FORCE_AUTOHINT, TARGET_LIGHT = 2, 32, 1 << 16
_OUTLINE = _Slot.bm.offset + C.sizeof(_Bmp) + 8          # FT_GlyphSlotRec.outline


def _find_freetype():
    here = os.path.dirname(os.path.abspath(__file__))
    cand = [os.environ.get('FREETYPE_DLL'), os.path.join(here, 'freetype.dll')]
    try:                                                 # pip install freetype-py==2.5.1
        import freetype
        cand.append(os.path.join(os.path.dirname(freetype.__file__), 'libfreetype.dll'))
    except ImportError:
        pass
    note = os.path.join(here, '..', 'build', 'freetype.txt')         # 本机的位置，内容就是一行路径
    if os.path.exists(note):
        cand.append(open(note, encoding='utf-8').read().strip())
    for p in cand:
        if p and os.path.exists(p):
            return p
    raise SystemExit('找不到 FreeType：请设置 FREETYPE_DLL，或 pip install freetype-py==2.5.1')


_L = _lib = None


def _init():
    global _L, _lib
    if _L:
        return
    p = _find_freetype()
    os.add_dll_directory(os.path.dirname(p))
    _L, _lib = C.CDLL(p), _vp()
    assert _L.FT_Init_FreeType(C.byref(_lib)) == 0
    _L.FT_Get_Char_Index.argtypes = [_vp, C.c_ulong]
    _L.FT_Load_Glyph.argtypes = [_vp, C.c_uint, C.c_int]
    _L.FT_Render_Glyph.argtypes = [_vp, C.c_int]
    _L.FT_Set_Pixel_Sizes.argtypes = [_vp, C.c_uint, C.c_uint]
    _L.FT_Set_Char_Size.argtypes = [_vp, _long, _long, C.c_uint, C.c_uint]
    _L.FT_New_Memory_Face.argtypes = [_vp, C.c_char_p, _long, _long, _vp]
    _L.FT_Outline_Translate.argtypes = [_vp, _long, _long]
    _L.FT_Outline_EmboldenXY.argtypes = [_vp, _long, _long]
    _L.FT_Outline_Transform.argtypes = [_vp, _vp]
    _L.FT_Set_Transform.argtypes = [_vp, _vp, _vp]
    _L.FT_Load_Sfnt_Table.argtypes = [_vp, C.c_ulong, _long, _vp, _vp]
    _L.FT_Get_Kerning.argtypes = [_vp, C.c_uint, C.c_uint, C.c_uint, _vp]


def _darkening(px):
    """微调前的笔画加粗量（像素，<= 0.5），所有笔画相同；None = FreeType 默认曲线（引擎所用）；0 = 关闭"""
    off = C.c_ubyte(1 if px == 0 else 0)
    curve = (500, 400, 1000, 275, 1667, 275, 2333, 0)
    if px:
        v = min(500, int(round(px * 1000)))
        curve = (500, v, 1000, v, 1667, v, 2333, v)
    for drv in (b'cff', b'autofitter'):
        _L.FT_Property_Set(_lib, drv, b'no-stem-darkening', C.byref(off))
        if px != 0:
            assert _L.FT_Property_Set(_lib, drv, b'darkening-parameters', C.byref((C.c_int * 8)(*curve))) == 0


class Font:
    own = False                                          # 用字体自带的微调程序

    def __init__(self, path, weight=None):
        _init()
        self.f = C.POINTER(_Face)()
        with open(path, 'rb') as fh:                     # 整个读进来再打开：文件夹的名字里有系统代码页没有的字也行
            self.data = fh.read()
        assert _L.FT_New_Memory_Face(_lib, self.data, len(self.data), 0, C.byref(self.f)) == 0, path
        self.slot = C.cast(self.f.contents.slot, _vp)
        self.cff = self.data[:4] == b'OTTO'
        if weight:                                       # 可变字体
            assert _L.FT_Set_Var_Design_Coordinates(self.f, 1, (_long * 1)(int(weight * 65536))) == 0
        assert _L.FT_Set_Char_Size(self.f, 0, 1000 * 64, 72, 72) == 0 and _L.FT_Load_Glyph(self.f, self.index(ord('l')), NO_HINT) == 0
        self.stem = self.f.contents.slot.contents.m.w / 64000        # 竖笔画的粗细（em）：小写 l 就是一竖

    def index(self, cp):
        return _L.FT_Get_Char_Index(self.f, cp)

    def table(self, tag):
        """字体文件里的一张表，没有就是空的"""
        n = C.c_ulong(0)
        if _L.FT_Load_Sfnt_Table(self.f, int.from_bytes(tag, 'big'), 0, None, C.byref(n)):
            return b''
        b = C.create_string_buffer(n.value)
        assert _L.FT_Load_Sfnt_Table(self.f, int.from_bytes(tag, 'big'), 0, b, C.byref(n)) == 0
        return b.raw

    def says(self, text):
        """字体文件自己写的名称、许可证里有没有这几个字"""
        return any(text.encode(e) in self.table(b'name') for e in ('utf-16-be', 'latin-1'))

    def free(self):
        """是不是开源字体（SIL OFL）。图集里差不多是整套字，不是开源的不能放"""
        return self.says('SIL Open Font License')

    def metrics(self, size):
        """行高、下伸部：与引擎 TTF 路径相同的取整"""
        assert _L.FT_Set_Pixel_Sizes(self.f, 0, size) == 0
        m = self.f.contents.size.contents.m
        ys, face = m.ys, self.f.contents
        mul = lambda v: (abs(v) * ys + 0x8000 >> 16) * (1 if v >= 0 else -1)
        return mul(face.height) >> 6, mul(face.desc) >> 6

    def advances(self, gis, size):
        """引擎里的步进：FT_Load_Glyph(默认标志) 后 advance.x >> 6"""
        _darkening(None)
        assert _L.FT_Set_Pixel_Sizes(self.f, 0, size) == 0
        out = []
        for g in gis:
            assert _L.FT_Load_Glyph(self.f, g, 0) == 0
            out.append(self.f.contents.slot.contents.adv.x >> 6)
        return out

    def kerning(self, cps, size):
        """引擎里的字距。它只看 kern 表，不看 GPOS。-> [(前字, 后字, 字距)]"""
        t, at, out, v, of = self.table(b'kern'), 4, [], _Vec(), {}
        if not t:
            return out
        for c in cps:
            of.setdefault(self.index(c), []).append(c)
        assert _L.FT_Set_Pixel_Sizes(self.f, 0, size) == 0
        for _ in range(struct.unpack_from('>H', t, 2)[0]):
            n, form, pairs = struct.unpack_from('>HHH', t, at + 2)
            for a, b in struct.iter_unpack('>HH2x', t[at + 14:at + 14 + 6 * pairs] if form >> 8 == 0 else b''):
                assert _L.FT_Get_Kerning(self.f, a, b, 0, C.byref(v)) == 0
                if v.x >> 6:
                    out += [(c, d, v.x >> 6) for c in of.get(a, ()) for d in of.get(b, ())]
            at += n
        return sorted(set(out))

    def widths(self, gis):
        """未取整的步进（em）"""
        assert _L.FT_Set_Char_Size(self.f, 0, 1000 * 64, 72, 72) == 0
        out = []
        for g in gis:
            assert _L.FT_Load_Glyph(self.f, g, NO_HINT) == 0
            out.append(self.f.contents.slot.contents.adv.x / 64000)
        return out

    def render(self, gis, ppem, hint=True, bold=0.0, soft=False, dx=None, dy=0.0, slim=0.0, low=0, fit=None):
        """-> [(left, top, HxW uint8)]；bold = 笔画加粗量（像素）；soft = 按原生效果平滑并校正灰度；
        dx[i] = 第 i 个字右移、dy = 全体上移的像素数；slim = 笔画收细的像素数（微调过的字只收竖笔画），
        low = 横笔画再收细的整像素数（底边不动，仍然对齐）；fit[i] = 第 i 个字横向收窄到几倍，笔画粗细不变"""
        _darkening(bold if hint else 0)
        assert _L.FT_Set_Char_Size(self.f, 0, int(round(ppem * 64)), 72, 72) == 0
        m = _Mat((HX if soft else 1) << 16, 0, 0, 1 << 16)       # 微调之后再横向放大，不影响竖直对齐
        _L.FT_Set_Transform(self.f, C.byref(m), None)
        unit, all_ = m.xx / 1024, slim
        flags = NO_HINT if not hint else (0 if self.cff or self.own else FORCE_AUTOHINT | TARGET_LIGHT)
        slot, sp, e, out = self.f.contents.slot.contents, self.slot, 0 if hint else int(round(bold * 64)), []
        for i, g in enumerate(gis):
            first = soft and fit is not None and fit[i] > 1.2    # 放宽得多的字（英文小字体的 k）先收细再横向放大：放大以后脚尖太尖，FreeType 收不动，会碰到后面的字
            if fit is not None:
                m.xx, slim = int(round((64 if first else unit) * 1024 * fit[i])), all_ - (1 - fit[i]) * self.stem * ppem
                _L.FT_Set_Transform(self.f, C.byref(m), None)
            assert _L.FT_Load_Glyph(self.f, g, flags) == 0
            if first:
                q = int(round(slim * 64))
                _L.FT_Outline_EmboldenXY(sp.value + _OUTLINE, -q, -64 * low)
                _L.FT_Outline_Translate(sp.value + _OUTLINE, q // 2, 0)
                _L.FT_Outline_Transform(sp.value + _OUTLINE, C.byref(_Mat(HX << 16, 0, 0, 1 << 16)))
            if dx is not None:
                _L.FT_Outline_Translate(sp.value + _OUTLINE, int(round(dx[i] * unit)), int(round(dy * 64)))
            if (slim or low) and not first:
                q = int(round(slim * unit))
                r = 64 * low if hint else int(round(slim * 64))      # 没有微调时横竖一起收
                _L.FT_Outline_EmboldenXY(sp.value + _OUTLINE, -q, -r)
                _L.FT_Outline_Translate(sp.value + _OUTLINE, q // 2, 0 if hint else r // 2)
            if e:
                _L.FT_Outline_EmboldenXY(sp.value + _OUTLINE, e, e)
                _L.FT_Outline_Translate(sp.value + _OUTLINE, -(e // 2), -(e // 2))
            _L.FT_Render_Glyph(sp, 0)
            b = slot.bm
            if b.rows and b.width:
                a = np.frombuffer(C.string_at(b.buf, b.rows * b.pitch), np.uint8).reshape(b.rows, b.pitch)[:, :b.width]
            else:
                a = np.zeros((0, 0), np.uint8)
            left = slot.left
            if soft and a.size:
                left, a = _soften(left, a)
            out.append((left, slot.top, a))
        _L.FT_Set_Transform(self.f, None, None)
        return out


def _soften(left, a):
    """横向 HX 倍的覆盖率 -> 1 倍：像素方框 * 三角核，再校正灰度"""
    r = (len(_K) - HX) // 2                                      # 核比像素多出的半宽
    x0 = (left - r) // HX                                        # 第一个受影响的像素
    n = -(-(left + a.shape[1] + r) // HX) - x0
    p = np.zeros((a.shape[0], n * HX + 2 * r + 1), np.float32)
    o = left - x0 * HX + r
    p[:, o:o + a.shape[1]] = a
    q = np.lib.stride_tricks.sliding_window_view(p, len(_K), 1)[:, ::HX][:, :n] @ _K
    q = _LUT[np.minimum(q + .5, 255).astype(np.uint8)]
    c = np.nonzero(q.max(0))[0]
    return (x0 + int(c[0]), q[:, c[0]:c[-1] + 1]) if len(c) else (left // HX, np.zeros((0, 0), np.uint8))


# --------------------------------------------------------------------- DDS ----
def write_dds_bgra(path, a):
    h, w = a.shape[:2]
    assert max(h, w) <= MAX_TEX
    hdr = struct.pack('<4sIIIIIII44x', b'DDS ', 124, 0x100F, h, w, w * 4, 0, 1) + struct.pack('<IIIIIIII', 32, 0x41, 0, 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000) + struct.pack('<I16x', 0x1000)
    assert len(hdr) == 128
    with open(path, 'wb') as f:
        f.write(hdr)
        f.write(a.tobytes())


def write_tga_bgra(path, a):
    """同样的像素写成 .tga：32 位、不压缩、从上往下。引擎读进来（141EC3B50）和 .dds 一个字节都不差"""
    h, w = a.shape[:2]
    with open(path, 'wb') as f:
        f.write(struct.pack('<BBBHHBHHHHBB', 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 0x28))
        f.write(a.tobytes())


def pixels(path, count=-1):
    """上面两种文件 -> 开头 count 个 32 位字"""
    return np.fromfile(path, '<u4', count, offset=128 if path.endswith('.dds') else 18)


# ------------------------------------------------------------------- 排版 ----
def _rects(l, r, t, b, scales):
    """各档图的范围（像素，行 = 档、列 = 字，基线为原点，y 向上）-> 矩形的 左、宽、顶、高（单位）。
    笔位取整后，图最多比实际位置偏左上 .5、偏右下 .52 像素；真实倍率与档位最多差 .25%，位置量化到 1/64 单位"""
    s = np.array(scales)[:, None]
    low = lambda v: np.floor(np.minimum((v - .04) / (s * 1.0025), (v - .04) / (s * .9975)).min(0)).astype(int)
    high = lambda v: np.ceil(np.maximum((v + .06) / (s * 1.0025), (v + .06) / (s * .9975)).max(0)).astype(int)
    xo, top = low(l), high(t)
    return xo, high(r) - xo, top, top - low(b)


def _code(b):
    """一张图 -> 32 位字"""
    b = b.reshape(-1) if b.ndim == 2 else b.reshape(-1, b.shape[2])
    if b.ndim == 1:                                      # 4 位
        v = ((b.astype(np.uint16) * 15 + 127) // 255).astype(np.uint8)
        v = np.concatenate([v, np.zeros(-len(v) % 8, np.uint8)])
        v = v[::2] | v[1::2] << 4
    elif b.shape[1] == 2:                                # 8 + 8 位
        v = np.concatenate([b.reshape(-1), np.zeros(2 * (len(b) % 2), np.uint8)])
    else:
        v = b.reshape(-1)
    return np.frombuffer(v.tobytes(), '<u4')


def assemble(img, cps, adv, base, line, out_dir, name, face, size, rank=None, light=1.0, kern=(), also=None, one=False, tga=False):
    """img[倍率][i] = (left, top, 数组)，没有这一档就是 None（3.0 倍必须有）。数组为 HxW（仅字形）、HxWx2（字形、阴影，
    字的亮度为 light）或 HxWx4（BGRA）。left / top 以笔位、基线为原点（像素，y 向上）；base = 行顶到基线的距离（单位）。
    rank[cp] 越小越常用，常用字排进第一页以减少一行文字跨页。kern = [(前字, 后字, 字距)]，写在前字所在的那一页，引擎只认那里的；
    also[cp] = 同一个字形的其他编号。one = 只允许一页，文件名不加页号（用来顶替原版的同名位图字体）。
    tga = 贴图写成 .tga：顶替的原版位图是哪种扩展名就写哪种，见 docs/engine.md“英文”一段。
    返回页名列表与统计。"""
    n = len(cps)
    idx = [i for i in range(n) if any(img[s][i] and img[s][i][2].size for s in PICTURES)]
    ext = np.zeros((4, len(PICTURES), len(idx)))
    ext[[0, 2]], ext[[1, 3]] = 1e6, -1e6                 # 左、右、底、顶
    for k, s in enumerate(PICTURES):
        for j, i in enumerate(idx):
            if img[s][i] and img[s][i][2].size:
                l, t, b = img[s][i]
                m, q = (2, 1) if s == BASE else (0, 0)   # 面积平均会往外晕开一点
                ext[:, k, j] = l - m, l + b.shape[1] + m, t - b.shape[0] - q, t + q
    xo, W, T, H = _rects(ext[0], ext[1], ext[3], ext[2], PICTURES)
    assert max(-xo.min(), xo.max(), T.max(), -T.min()) < 128 and max(W.max(), H.max()) < 128
    kind = {(): 0, (2,): 1, (4,): 2}[img[BASE][idx[0]][2].shape[2:]]
    todo = sorted(range(len(idx)), key=lambda j: (rank or {}).get(cps[idx[j]], 1 << 30))
    os.makedirs(out_dir, exist_ok=True)
    pages, room = [], (MAX_FILE - 128) // 4 // WIDE * WIDE
    while todo:
        parts, book, at, sel = [], [], 0, []             # 目录里的地址先从 0 算，知道字数以后再加上目录的长度
        for j in todo:
            words, entry = [], [(xo[j] + 128) | (T[j] + 128) << 8]
            for s in PICTURES:
                g = img[s][idx[j]]
                if not g or not g[2].size:
                    entry += [0, 0]
                    continue
                l, t, b = g
                assert b.shape[1] < 256 and b.shape[0] < 256 and -128 <= l < 128 and -128 <= t < 128
                entry += [at + sum(map(len, words)) | b.shape[1] << 24, b.shape[0] | (l + 128) << 8 | (t + 128) << 16 | 1 << 24]
                words.append(_code(b))
            k = sum(map(len, words))
            if FIRST + ENTRY * (len(sel) + 1) + at + k > room:
                break
            parts += words
            book.append(entry)
            sel.append(j)
            at += k
        todo = todo[len(sel):]
        pitch = max(int(W[sel].max()), int(H[sel].max())) + 1
        cols = int(np.ceil(np.sqrt(len(sel))))
        rows = -(-len(sel) // cols)
        assert cols < 256 and sel
        book = np.array(book, np.int64)
        start = FIRST + ENTRY * len(sel)
        book[:, 1::2] += np.where(book[:, 2::2] > 0, start, 0)
        a = np.zeros(-(-(start + at) // WIDE) * WIDE, '<u4')
        a[:3] = struct.unpack('<I', b'HDT2')[0], kind | round(light * 255) << 8 | pitch << 16, cols | rows << 8
        a[FIRST:start] = book.reshape(-1)
        a[start:start + at] = np.concatenate(parts)
        page = name if one else '%s_%d' % (name, len(pages))
        assert not (one and pages)
        image = os.path.join(out_dir, page + ('.tga' if tga else '.dds'))
        (write_tga_bgra if tga else write_dds_bgra)(image, np.frombuffer(a.tobytes(), np.uint8).reshape(-1, WIDE, 4))
        assert os.path.getsize(image) <= MAX_FILE
        rec = [(cps[idx[j]], k % cols * pitch, k // cols * pitch, W[j], H[j], xo[j], base - T[j], adv[idx[j]]) for k, j in enumerate(sel)]
        if not pages:
            rec += [(cps[i], 0, 0, 0, 0, 0, base, adv[i]) for i in sorted(set(range(n)) - set(idx))]
        rec += [(c,) + v[1:] for v in rec for c in (also or {}).get(v[0], ())]
        with open(os.path.join(out_dir, page + '.fnt'), 'w', encoding='utf-8', newline='\n') as f:
            f.write('info face="%s" size=%d bold=0 italic=0 charset="" unicode=1 stretchH=100 smooth=1 aa=1 padding=0,0,0,0 spacing=0,0\n' % (face, size))
            f.write('common lineHeight=%d base=%d scaleW=%d scaleH=%d pages=1\n' % (line, line, pitch * cols, pitch * rows))
            for v in sorted(rec):                        # 编号 x y 宽 高 左 顶 步进。引擎只认次序，不看属性名；每次启动要读一百多万行，所以名字只写一个字母，也不写 page=0
                f.write('char i=%d x=%d y=%d w=%d h=%d l=%d t=%d a=%d\n' % tuple(int(q) for q in v))
            here = {v[0] for v in rec}
            near = [q for q in kern if one or q[0] in here]
            if near:
                f.write('kernings count=%d\n' % len(near) + ''.join('kerning first=%d second=%d amount=%d\n' % tuple(q) for q in near))
        pages.append((page, '%.1f MB' % (a.nbytes / 1e6), len(rec)))
    return dict(pages=[p[0] for p in pages], info=pages, glyphs=n)


def build(path, size, cps, out_dir, name, bold, rank=None, rare=(), like=None, fix={}):
    """TTF/OTF -> name_页号.dds / .fnt。bold = 笔画加粗量（排版单位），各缩放值一致。
    rare = 只存 3.0 倍的生僻字：不逐像素对齐，但显存只占四分之一。
    like = path 代替的是哪个字体（Font）：行高、步进、字距照它的，fix = {字符: 步进} 除外（见 hdkorean.py）"""
    font = Font(path)
    font.own = not font.cff and bool(font.table(b'fpgm'))
    find = lambda s: [(cp, g) for cp, g in ((cp, font.index(cp)) for cp in sorted(s)) if g]
    main = find(set(cps))
    pairs = main + find(set(rare) - set(cps))
    cps, gis = [p[0] for p in pairs], [p[1] for p in pairs]
    line, desc = (like or font).metrics(size)
    adv = font.advances(gis, size)
    if like:                                             # 它没有的字符，用 path 自己的步进
        old = [like.index(c) for c in cps]
        adv = [fix.get(c, b if g else a) for c, g, a, b in zip(cps, old, adv, like.advances(old, size))]
    dx, fit = [0.0] * len(gis), None
    if not font.cff:                                     # 步进比设计的窄：字也收窄，不然 2K 的小字会挨在一起（rn 像 m）。比设计的宽：放在正中
        wide = [w * size for w in font.widths(gis)]
        fit = None if like else [a / w if 0 < a < w else 1.0 for a, w in zip(adv, wide)]
        dx = [(a - w * k) / 2 for a, w, k in zip(adv, wide, fit or [1.0] * len(gis))]
    img = {s: font.render(gis[:len(main)], size * s, True, bold * s, True, [d * s for d in dx], fit=fit) + [None] * (len(pairs) - len(main)) for s in EXACT}
    img[BASE] = font.render(gis, size * BASE, False, bold * BASE, dx=[d * BASE for d in dx], fit=fit)
    r = assemble(img, cps, adv, line + desc, line, out_dir, name, os.path.splitext(os.path.basename(path))[0], size, rank, kern=(like or font).kerning(cps, size))
    r.update(line=line, desc=desc)
    return r
