# -*- coding: utf-8 -*-
"""The shaders of the mod without the game: draws with them on a card of your choice, reads the picture back and measures how long the card needs.
  python tools/test/shade.py speed amd [FX FOLDER ...]            nanoseconds per pixel for typical sprites, texts, flags and landscapes; first column: a plain sample.
                                                                  Folders: one column each, by default src/gfx/FX
  python tools/test/shade.py same amd OLD NEW [SCALE ...]         every picture of the interface with both versions, how far are they apart? Half a minute for each scale (1.2 1.8)
amd, nvidia, intel: the card of this maker. Needs no window and no game, only the textures of the installed game and of build/mod.

Direct3D 11 is called through the tables of functions of its objects, so nothing has to be installed. An FX folder is one with hd_sprite.fxh and text.fxh."""
import ctypes as C, glob, os, re, struct, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, os.path.join(ROOT, 'tools')]
import gpu
P, U = C.c_void_p, C.c_uint; GAME = os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris'); MOD = ROOT.replace('\\', '/') + '/build/mod'
BGRA8, RGBA16, BC1, BC2, BC3 = 87, 11, 71, 74, 77; WIDE = {BGRA8: 4, RGBA16: 8}


def call(o, i, *a):
    r = C.WINFUNCTYPE(C.c_long, P, *[type(x) for x in a])(C.cast(C.cast(o, C.POINTER(P))[0], C.POINTER(P))[i])(o, *a)
    if r < 0: raise OSError('function %d: %08X' % (i, r & 0xFFFFFFFF))
    return r


def void(o, i, *a): C.WINFUNCTYPE(None, P, *[type(x) for x in a])(C.cast(C.cast(o, C.POINTER(P))[0], C.POINTER(P))[i])(o, *a)
def ptr(x): return C.cast(C.byref(x), P)
def ints(*v): return C.cast((C.c_uint * len(v))(*v), P)
def raw(form, *v): b = struct.pack('<' + form, *v); return C.cast(C.create_string_buffer(b, len(b)), P)       # a cast of the bytes themselves would not keep them alive


def compiler():
    """compile() of shaders.py; that file reads its folder from the command line, so it must not see ours"""
    keep, sys.argv = sys.argv, sys.argv[:1]
    import shaders; sys.argv = keep; return shaders


def dds(f):
    """(format, width, height, data, bytes per row) the way the game reads a file: only the first picture, DXT sizes filled up to multiples of 4"""
    b = open(f, 'rb').read()
    if f.endswith('.tga'): w, h = struct.unpack('<HH', b[12:16]); return BGRA8, w, h, b[18:], w * 4                    # ours: 32 bits, rows from the top
    h, w = struct.unpack('<II', b[12:20]); four = b[84:88]; bits, r, g, bl, a = struct.unpack('<IIIII', b[88:108])
    if four in (b'DXT1', b'DXT3', b'DXT5'): n, fmt = {b'DXT1': (8, BC1), b'DXT3': (16, BC2), b'DXT5': (16, BC3)}[four]; x, y = (w + 3) // 4, (h + 3) // 4; return fmt, x * 4, y * 4, b[128:128 + x * y * n], x * n
    if struct.unpack('<I', b[80:84])[0] & 4 or bits not in (24, 32): raise ValueError('format')
    p = np.frombuffer(b, np.uint8, w * h * bits // 8, 128).reshape(h, w, bits // 8); at = lambda m: (m & -m).bit_length() // 8 if m else None
    q = np.full((h, w, 4), 255, np.uint8)
    for k, m in enumerate((bl, g, r, a)):
        if at(m) is not None and (k < 3 or bits == 32): q[..., k] = p[..., at(m)]
    return BGRA8, w, h, q.tobytes(), w * 4


class Card:
    def __init__(s, maker):
        n = [i for i, c in enumerate(gpu.cards()) if c[0] == gpu.MAKERS[maker]]
        if not n: raise SystemExit('no card of this maker')
        f, a, s.dev, s.ctx = P(), P(), P(), P(); C.WinDLL('dxgi').CreateDXGIFactory1(gpu.FACTORY1, C.byref(f)); call(f, 12, U(n[0]), ptr(a)); create = C.WinDLL('d3d11').D3D11CreateDevice
        create.argtypes = [P, U, P, U, P, U, U, P, P, P]; r = create(a, 0, None, 0, None, 0, 7, ptr(s.dev), None, ptr(s.ctx))
        if r: raise SystemExit('no device: %08X' % (r & 0xFFFFFFFF))
        s.shaders = compiler(); s.pre = open(GAME + '/gfx/FX/defines_hlsl_dx11.fxh').read(); s.cb = s.buffer(256); s.used = {}
        s.vs = s.stage('vs', '''cbuffer Q:register(b1){ float4 R,T,L,G,A,N; };
struct O { float4 p:SV_POSITION; float2 vTexCoord:TEXCOORD0; float2 vHdLocal:TEXCOORD3; float4 vColor:TEXCOORD1; float4 vHdGrid:TEXCOORD2; };
O main(uint i:SV_VertexID,uint n:SV_InstanceID){ float2 k=float2(i&1,i>>1); O o; float2 q=(R.zw-R.xy)*(k-.5); o.p=float4((R.xy+R.zw)*.5+float2(q.x*A.x-q.y*A.y/A.z,q.x*A.y*A.z+q.y*A.x),0,1);
n%=(uint)N.y; o.p.xy+=(R.zw-R.xy)*float2(n%(uint)N.x,n/(uint)N.x); o.vTexCoord=lerp(T.xy,T.zw,k); o.vHdLocal=lerp(L.xy,L.zw,k); o.vColor=1; o.vHdGrid=float4(o.p.xy,G.xy); return o; }''')
        x = P(); call(s.dev, 23, raw('IIIIfIIffffff', 0x14, 3, 3, 3, 0., 1, 1, 0., 0., 0., 0., 0., 1024.), ptr(x)); s.linear = x       # linear, nearest mip, clamp
        x = P(); call(s.dev, 22, ints(3, 1, 0, 0, 0, 0, 1, 0, 0, 0), ptr(x)); void(s.ctx, 43, x)                                               # solid, both sides
        s.blend = P(); call(s.dev, 20, raw('II' + 'IIIIIIII' * 8, 0, 0, *(1, 5, 6, 1, 2, 1, 1, 15) * 8), ptr(s.blend))         # alpha blending; the alpha of the target does not matter
        void(s.ctx, 24, U(5)); void(s.ctx, 11, s.vs, P(), U(0)); void(s.ctx, 10, U(0), U(1), ptr(s.linear)); void(s.ctx, 7, U(1), U(1), ptr(s.cb))
        s.clock = []; s.disjoint = s.query(3)

    def query(s, kind): q = P(); call(s.dev, 24, ints(kind, 0), ptr(q)); return q
    def buffer(s, n): b = P(); call(s.dev, 3, ints(n, 0, 4, 0, 0, 0), P(), ptr(b)); return b

    def stage(s, kind, code):
        hr, c, e = s.shaders.compile(code, target=kind + '_5_0')
        if hr: raise SystemExit(e)
        x = P(); call(s.dev, 12 if kind == 'vs' else 15, C.cast(c, P), C.c_size_t(len(c)), P(), ptr(x)); return x

    def pixel(s, folder, what='HdSprite( MapTexture, v.vTexCoord, v.vHdLocal )'):
        """a pixel shader that returns this expression, with hd_sprite.fxh of this folder"""
        code = [b for b in re.findall(r'\[\[(.*?)\]\]', open(folder + '/hd_sprite.fxh', encoding='utf-8-sig').read(), re.S) if 'HdSprite' in b][0]
        return s.stage('ps', s.pre + '\nTexture2D T:register(t0); SamplerState S:register(s0);\n' + code + '''
struct I { float4 p:PDX_POSITION; float2 vTexCoord:TEXCOORD0; float2 vHdLocal:TEXCOORD3; };
float4 main(I v):PDX_COLOR { sampler2D MapTexture=CreateSampler2D(T,S); return %s; }''' % what)

    def text(s, folder, what='DefaultTextPixelShader( v, F )'):
        """the same for text.fxh; what='DefaultFontTextureSample( F, v.vTexCoord )': the way of the names on the galaxy map"""
        core = re.search(r'\t#ifndef HD_SPRITE_CORE\n.*?\t#endif\t// HD_SPRITE_CORE\n', open(folder + '/hd_sprite.fxh', encoding='utf-8-sig').read(), re.S)[0]
        code = [b for b in re.findall(r'\[\[(.*?)\]\]', re.sub(r'\t//@ hd_sprite\.fxh[^\n]*\n', lambda m: core, open(folder + '/text.fxh', encoding='utf-8-sig').read()), re.S) if 'HdFontSample' in b][0]
        return s.stage('ps', s.pre + '''
Texture2D T:register(t0); SamplerState S:register(s0); cbuffer c:register(b0){ float4 _TextColorAdd_; };
struct VS_DEFAULT_TEXT_OUTPUT { float4 vPosition:PDX_POSITION; float2 vTexCoord:TEXCOORD0; float4 vColor:TEXCOORD1; float4 vHdGrid:TEXCOORD2; };
''' + code + '\nfloat4 main(VS_DEFAULT_TEXT_OUTPUT v):PDX_COLOR { sampler2D F=CreateSampler2D(T,S); return %s; }' % what)

    def texture(s, fmt, w, h, data, pitch):
        t, v = P(), P(); b = C.create_string_buffer(data, len(data)); call(s.dev, 5, ints(w, h, 1, 1, fmt, 1, 0, 1, 8, 0, 0), raw('QII', C.addressof(b), pitch, 0), ptr(t)); call(s.dev, 7, t, P(), ptr(v)); s.free(t); v.size = w, h; return v

    def free(s, *o):
        for x in o: C.WINFUNCTYPE(U, P)(C.cast(C.cast(x, C.POINTER(P))[0], C.POINTER(P))[2])(x)

    def target(s, w, h, fmt=BGRA8):
        """a picture to draw on; .copy is the same in memory that can be read"""
        t, v, c = P(), P(), P(); call(s.dev, 5, ints(w, h, 1, 1, fmt, 1, 0, 0, 0x28, 0, 0), P(), ptr(t)); call(s.dev, 9, t, P(), ptr(v)); call(s.dev, 5, ints(w, h, 1, 1, fmt, 1, 0, 3, 0, 0x20000, 0), P(), ptr(c))
        v.size, v.fmt, v.own, v.copy = (w, h), fmt, t, c; return v

    def onto(s, t, blend=False, clear=True):
        void(s.ctx, 33, U(1), ptr(t), P()); void(s.ctx, 44, U(1), raw('ffffff', 0, 0, *t.size, 0, 1)); void(s.ctx, 35, s.blend if blend else P(), P(), U(0xFFFFFFFF)); s.at, s.mix = t, blend
        if clear: void(s.ctx, 50, t, raw('ffff', 0, 0, 0, 0))

    def draw(s, shader, texture, x, y, w, h, uv=(0., 0., 1., 1.), local=(0., 0., 1., 1.), grid=(0., 0.), turn=0., row=1, many=1, times=1):
        """one sprite, from x, y in pixels of the target. grid: only for texts, screen halves per unit of the layout; turn: degrees, around its middle.
        many: so many of them side by side, row in a row, and all of that times over, in a single call: the card never waits for Python"""
        turn = np.radians(turn)
        a, b = s.at.size; void(s.ctx, 48, s.cb, U(0), P(), raw('64f', x * 2 / a - 1, 1 - y * 2 / b, (x + w) * 2 / a - 1, 1 - (y + h) * 2 / b, *uv, *local, *grid, 0, 0, np.cos(turn), np.sin(turn), a / b, 0, row, many, *[0] * 42), U(0), U(0))
        void(s.ctx, 9, shader, P(), U(0)); void(s.ctx, 8, U(0), U(1), ptr(texture)); void(s.ctx, 21, U(4), U(many * times), U(0), U(0))

    def read(s, t):
        """height x width x 4; the order of the colours is that of the format"""
        void(s.ctx, 47, t.copy, t.own); m = (C.c_uint64 * 2)(); call(s.ctx, 14, t.copy, U(0), U(1), U(0), C.cast(m, P)); w, h = t.size; pitch = m[1] & 0xFFFFFFFF; n = WIDE[t.fmt]
        a = np.frombuffer(C.string_at(m[0], pitch * h), np.uint8).reshape(h, pitch)[:, :w * n]; void(s.ctx, 15, t.copy, U(0)); return a.copy().view(np.uint8 if n == 4 else np.uint16).reshape(h, w, 4)

    CORNER = 320, 180

    def time(s, *jobs, times=None):
        """milliseconds of the card for each job (a function that draws). None if its clock changed meanwhile.
        Windows restarts the driver of a card that is busy with one thing for more than two seconds. So a corner of the picture comes first: it shows
        whether the whole would take too long. times: how much larger the whole is than what lies in this corner.
        All jobs run once in advance: a card that had nothing to do works slowly at first, and whatever came first would seem slow"""
        t, (w, h) = s.at, s.CORNER; s.small = getattr(s, 'small', None) or s.target(w, h); s.onto(s.small, s.mix); times = times or max(t.size[0] * t.size[1] / (w * h), 1)
        for _ in range(4):
            r = s.clocks(*jobs); all_ = sum(r) * times if r else 0
            if all_ < 500: break
        else: raise SystemExit('too much work for one go: about %d ms' % all_)
        s.onto(t, s.mix, False); r = s.clocks(*jobs, *jobs); return r and r[len(jobs):]

    def clocks(s, *jobs):
        while len(s.clock) <= len(jobs): s.clock.append(s.query(2))
        void(s.ctx, 27, s.disjoint); void(s.ctx, 28, s.clock[0])
        for j, q in zip(jobs, s.clock[1:]): j(); void(s.ctx, 28, q)
        void(s.ctx, 28, s.disjoint); void(s.ctx, 111)
        def get(q, n):
            b = (C.c_uint64 * n)()
            while call(s.ctx, 29, q, C.cast(b, P), U(8 * n if n == 1 else 16), U(0)): time.sleep(.0005)
            return b
        f, off = get(s.disjoint, 2); t = [get(q, 1)[0] for q in s.clock[:len(jobs) + 1]]; return None if off & 0xFF else [(b - a) * 1e3 / f for a, b in zip(t, t[1:])]


def frames():
    """how many pictures lie side by side in a file, from the sprite definitions of the game"""
    r = {}
    for f in glob.glob(GAME + '/interface/**/*.gfx', recursive=True):
        t = re.sub(r'#[^\n]*', '', open(f, encoding='utf-8-sig', errors='replace').read())
        for k in re.findall(r'(?s)\w+\s*=\s*\{((?:[^{}]|\{[^{}]*\})*)\}', t):
            a, b = re.search(r'(?i)\btexturefile\s*=\s*"([^"]+)"', k), re.search(r'(?i)\bnoOfFrames\s*=\s*(\d+)', k)
            if a and b: r[a[1].replace('//', '/').lower()] = max(int(b[1]), 1)
    return r


def pictures(where='gfx/interface'):
    """every picture of the interface the way the player gets it: ours if there is one, or that of the game"""
    r = {}
    for d in (GAME, MOD):
        for f in glob.glob(d + '/' + where + '/**/*.dds', recursive=True): r[f[len(d) + 1:].replace('\\', '/')] = f.replace('\\', '/')
    return r


def same(c, old, new, scales, what='HdSprite( MapTexture, v.vTexCoord, v.vHdLocal )', files=None, side=4096, limit=2 ** 22):
    """draws every picture with both shaders and compares: the differences in steps of 255, colours multiplied by alpha"""
    a, b = c.pixel(old, what), c.pixel(new, what); A, B = c.target(side, side, RGBA16), c.target(side, side, RGBA16); n = frames(); files = files or pictures(); worst = []; total = np.zeros(4096, np.int64); skipped = 0
    for scale in scales:
        x = y = row = 0; page = []
        def flush():
            nonlocal x, y, row, page, total
            if not page: return
            r = []
            for t, s in ((A, a), (B, b)):
                c.onto(t)
                for f, v, box, uv in page: c.draw(s, v, *box, uv)
                p = c.read(t).astype(np.float32) / 65535; r.append(np.concatenate([p[..., :3] * p[..., 3:], p[..., 3:]], 2))
            d = np.abs(r[0] - r[1]).max(2) * 255
            for f, v, (X, Y, W, H), uv in page: q = d[int(Y):int(Y + H) + 1, int(X):int(X + W) + 1]; total += np.bincount(np.minimum(q * 8, 4095).astype(int).ravel(), minlength=4096); worst.append((float(q.max()), float((q > 2).mean()), f, scale)); c.free(v)
            x = y = row = 0; page = []
        for f, p in files.items():
            try: g = dds(p)
            except (ValueError, struct.error, IndexError): skipped += 1; continue
            k = n.get(f.lower(), 1); w, h = g[1] / k * scale, g[2] * scale
            if w * h > limit or min(g[1:3]) < 2 or max(w, h) > side - 2: skipped += 1; continue
            if x + w + 2 > side: x, y, row = 0, y + row, 0
            if y + h + 2 > side: flush()
            i = k // 2; page.append((f, c.texture(*g), (float(x), float(y), w, h), (i / k, 0., (i + 1) / k, 1.))); x += int(w) + 2; row = max(row, int(h) + 2)
        flush()
    q = np.cumsum(total) / total.sum(); at = lambda v: 100 * (1 - q[int(v * 8) - 1])
    print('%d pictures, %d left out, %.0f million pixels. Further apart than 0.5 step of 255: %.3f %%, 1: %.3f %%, 2: %.4f %%, 4: %.4f %%, 8: %.5f %%' % (len(worst), skipped, total.sum() / 1e6, at(.5), at(1), at(2), at(4), at(8)))
    return sorted(worst, reverse=True)


SPRITES = {'main/main_screen_bg': 'dark picture', 'planetview/planet_view_mask': 'empty', 'tiles/faded_gradient_tile': 'frame of a window', 'tiles/black_bg_green_frame_tile': 'frame, smaller',
           'icons/technologies/tech_lasers_1': 'icon', 'icons/resources/energy': 'small icon', 'icons/buildings/building_capital': 'building'}


def speed(c, folders):
    W, H = 1920, 1080; t = c.target(W, H); find = lambda n: next(p for p in (d + '/gfx/' + n + '.dds' for d in (MOD, GAME)) if os.path.exists(p)); plain = 'tex2D( MapTexture, v.vTexCoord )'
    print('nanoseconds per pixel'.ljust(44) + ''.join('%12s' % n[-11:] for n in ('plain', *(os.path.basename(f.rstrip('/')) or f for f in folders))))
    def row(name, shaders, file, w, h, **k):
        x = c.texture(*dds(file)) if isinstance(file, str) else file; nx = max(1, int(W / w)); many = min(100, nx * max(1, int(H / h))); c.onto(t, True)
        area = lambda W, H: sum(max(min(w, W - i % nx * w), 0) * max(min(h, H - i // nx * h), 0) for i in range(many))
        def go(n):
            while True:
                r = c.time(*[lambda s=s: c.draw(s, x, 0., 0., w, h, row=nx, many=many, times=n, **k) for s in shaders], times=area(W, H) / area(*c.CORNER))
                if r: return r
        r = go(1); n = max(1, min(int(8 / min(r[1:])), int(25 / max(r)))); r = np.median([go(n) for _ in range(7)], 0) * 1e6 / n / area(W, H)       # long enough for a steady clock, short enough for Windows
        print(name.ljust(44) + ''.join('%12.2f' % v for v in r), flush=True); return r * min(w, W) * min(h, H) / 1e6
    base = c.pixel(folders[0], plain); own = lambda what: [base] + [c.pixel(f, what) for f in folders]
    k = own('HdSprite( MapTexture, v.vTexCoord, v.vHdLocal )')
    for n, what in SPRITES.items():
        f = find('interface/' + n); w, h = dds(f)[1:3]
        for z in (1.2, 1.8): row('%s, x%.1f' % (what, z), k, f, w * z, h * z)
    row('icon, x0.7', k, find('interface/icons/technologies/tech_lasers_1'), 52 * .7, 52 * .7)
    for n, what, zs in (('hd_ui_text/notosanscjksc_regular_20_0', 'Chinese text', (1.2, 1.23)), ('hd_ui_text/cg_16b', 'English text', (1.2, 1.23)), ('orbitron', 'name on the galaxy map', (2.,))):
        d = dds(next(p for p in (MOD + '/gfx/fonts/' + n + e for e in ('.dds', '.tga')) if os.path.exists(p))); cell, nx, ny = (int(d[3][i]) for i in (6, 8, 9)); turned = 'map' in what; k2 = [base] + [c.text(f, *['DefaultFontTextureSample( F, v.vTexCoord )'] * turned) for f in folders]
        for z in zs: row('%s, x%.2f' % (what, z), k2, c.texture(*d), nx * cell * z, ny * cell * z, grid=(2 * z / W, 2 * z / H), turn=14. * turned)
    k = own('HdEmblem( MapTexture, v.vTexCoord )'); f = sorted(glob.glob(GAME + '/flags/human/*.dds'))[0]
    for px in (26.4, 48.): row('emblem of a flag, %.0f pixels' % px, k, f, px, px)
    k = own('HdLayer( MapTexture, v.vTexCoord )'); P_ = MOD + '/gfx/portraits/'; n = [P_ + 'environments/pc_continental_%s.dds' % x for x in ('sky', 'l01', 'l02', 'l03', 'l04')] + sorted(glob.glob(P_ + 'city_sets/mammalian_01_city_l0?.dds'))
    r = sum(row(os.path.basename(f)[:-4], k, f, 1600, 800) for f in n); print('the whole landscape of a colony, milliseconds'.ljust(44) + ''.join('%12.2f' % v for v in r))


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) < 2 or a[0] not in ('speed', 'same') or a[0] == 'same' and len(a) < 4: raise SystemExit(__doc__)
    if a[0] == 'speed': speed(Card(a[1]), a[2:] or [ROOT.replace('\\', '/') + '/src/gfx/FX'])
    else:
        for r in same(Card(a[1]), a[2], a[3], [float(x) for x in a[4:]] or [1.2, 1.8])[:20]: print('largest %6.2f, %.4f of its pixels above 2   %s x%s' % r)
