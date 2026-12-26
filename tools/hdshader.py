# -*- coding: utf-8 -*-
"""给原版的界面精灵着色器接上 hd_sprite.fxh（从已安装的游戏文件改出来，游戏更新后重跑即可）。"""
import os
import re

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'src', 'gfx', 'FX')

FILES = ('buttonstate', 'buttonstate_onlydisable', 'buttonstate_onlyanim')


def text():
    """text.fxh 的成品：文字里夹带的图标也用 hd_sprite.fxh 的放大算法，所以把那一段放进来。两个文件都被引用时，HD_SPRITE_CORE 保证只算一份"""
    rd = lambda n: open(os.path.join(SRC, n), encoding='utf-8', newline='').read().replace('\r\n', '\n')
    core = re.search(r'\t#ifndef HD_SPRITE_CORE\n.*?\t#endif\t// HD_SPRITE_CORE\n', rd('hd_sprite.fxh'), re.S).group()
    t, n = re.subn(r'\t//@ hd_sprite\.fxh[^\n]*\n', lambda m: core, rd('text.fxh')); assert n == 1; return t


def one(pat, rep, s, n=1, flags=re.S):
    """替换并核对次数：原版结构变了就直接报错，不输出半成品"""
    s, k = re.subn(pat, rep, s, flags=flags)
    assert k == n if n else k >= 1, (pat, k)
    return s


include = lambda s: one(r'(Includes\s*=\s*\{[^}]*?)\s*\}', r'\1\r\n\t"hd_sprite.fxh"\r\n}', s)


def flag(src):
    """flag_sprite.shader：旗帜的外框被放大时用 HdSprite，遮罩和底纹用 HdPicture（没有藏大图，编译快得多），徽记用 HdEmblem。取徽记的一句要挪到 if 外面，里面不能求导数"""
    s = one(r'float4\s+AddFrame\(\s*float4\s+vColor\s*,\s*float2\s+vUV\s*\)', 'float4 AddFrame( float4 vColor, float2 vUV, float2 vLocal )', include(src))
    s = one(r'tex2D\(\s*FrameTexture\s*,\s*vUV\s*\)', 'HdSprite( FrameTexture, vUV, vLocal )', s)
    s = one(r'AddFrame\(\s*vColor\s*,\s*v\.vTexCoord\s*\)', 'AddFrame( vColor, v.vTexCoord, v.vFullTexCoord )', s, 4)
    s = one(r'tex2D\(\s*(MaskingTexture|BackgroundTexture)\s*,\s*(\w+)\s*\)', r'HdPicture( \1, \2 )', s, 2)
    s = one(r'float4\s+vSymbol\s*=\s*tex2D\(\s*SymbolTexture\s*,\s*vSymbolUV\s*\);\s*', '', s)
    return one(r'(float2\s+vSymbolUV\s*=[^;]*;)', r'\1\r\n\t\t\tfloat4 vSymbol = HdEmblem( SymbolTexture, vSymbolUV );', s)


def emblems(gfx):
    """地图上的小旗原来用 24x24 的徽记（texture_size = small），放大就糊。改用 128x128 的那套，由 HdEmblem 缩小"""
    b = [m for m in re.findall(r'(?s)\bflagSpriteType\s*=\s*\{(?:[^{}]|\{[^{}]*\})*\}', re.sub(r'#[^\n]*', '', gfx)) if re.search(r'texture_size\s*=\s*small', m)]
    assert b, '找不到 texture_size = small'
    return 'spriteTypes = {\n%s}\n' % ''.join('\t%s\n' % re.sub(r'\s*\n\s*', '\n\t\t', re.sub(r'texture_size\s*=\s*small', '', k)).replace('\n\t\t}', '\n\t}') for k in b)


CANVAS = ('planet', 'empty_room')       # 只有背景、没有人物的画布。人物立绘保持原版


def canvases(settings):
    """星球窗口的风景、外交窗口的房间，游戏都先画在一张固定大小的画布上（800x400、952x340），再拉大到屏幕上。
    这里照抄 00_portraits_main.txt 里有关的几块，只把 CANVAS 的画布放大一倍；图层由 portrait() 放大。返回 {名字: 原来的大小}、风景在房间里的缩放、新文件。
    - 图层不在设置里放大：带人物的房间也用同一组风景，会跟着变大；特殊起源的风景（environment_override）从后加的文件里也改不动。
    - 两种房间的窗外风景从哪里画起，游戏都按 room 这一块算，还会用到风景画布的大小。所以把它写成固定的数，和原版算出来的一样。
    - 同一个块再读一次时，图层清单会先被清空，所以要整块照抄。
    - 文件名要排在原版之后、别的模组之前"""
    text = re.sub(r'[ \t]*#[^\n]*', '', settings)
    xy = r'(\b%s\s*=\s*\{\s*x\s*=\s*)(-?\d+)(\s+y\s*=\s*)(-?\d+)'
    twice = lambda m: '%s%d%s%d' % (m[1], 2 * int(m[2]), m[3], 2 * int(m[4]))
    pair = lambda name, k: tuple(int(re.search(xy % name, k)[i]) for i in (2, 4))
    inner = lambda name, k, f: one(r'(?ms)^\t%s\s*=\s*\{\n.*?^\t\}' % name, lambda m: f(m[0]), k)
    block = {n: re.findall(r'(?ms)^%s\s*=\s*\{.*?^\}' % n, text)[0] for n in (*CANVAS, 'room')}
    size = {n: pair('size', k) for n, k in block.items()}

    zoom, = {float(re.search(r'(?ms)^\tplanet\s*=\s*\{.*?\bscale\s*=\s*([\d.]+)', block[n])[1]) for n in ('room', 'empty_room')}

    def start(k):
        assert 'upper_right' in k
        at = [r - int(p * zoom) + o for r, p, o in zip(size['room'], size['planet'], pair('position', k))]
        return one(xy % 'position', lambda m: '%s%d%s%d' % (m[1], at[0], m[3], at[1]), k.replace('upper_right', 'lower_left'))
    for n in CANVAS:
        block[n] = one(xy % 'size', twice, block[n])
    block['planet'] = re.sub(r'(?ms)^\tenvironment_override\s*=\s*\{.*?^\t\}\n', '', block['planet'])
    block['planet'] = inner('character', block['planet'], lambda k: one(r'(\bscale\s*=\s*)([\d.]+)', lambda m: '%s%g' % (m[1], 2 * float(m[2])), one(xy % 'position', twice, k)))
    block['room'] = inner('planet', block['room'], start)
    assert all(k.count('{') == k.count('}') for k in block.values())
    return size, zoom, ''.join(re.sub(r'\n\s*\n+', '\n', k) + '\n' for k in block.values())


def portrait(src, size, zoom):
    """portrait.shader：星球窗口的风景和城市、外交画面的房间、方舟用 HdLayer。人物不动。
    在放大了一倍的画布上，游戏仍按原来的大小摆图层，在这里放大：
    - 风景：靠着画布的左下角，或者右边。
    - 房间：和原版的位置一样，全部乘以 2。只有右对齐的那层城市，会因为风景画布变宽而整层跑到房间外面，先移回来；没放大的房间也要移。
    画布多大是从矩阵算出来的：别的模组把它改回原来的大小时，图层也照原样画。
    这个矩阵里已经乘过图层自己的位置和缩放（房间的窗外风景是 zoom，其余是 1），顶点坐标是贴图的像素"""
    s = one(r'float4\s+vColor\s*=\s*tex2D\(\s*DiffuseTexture\s*,\s*v\.vUV\s*\);', r'#ifdef IS_CHARACTER\r\n\t\t\t\g<0>\r\n\t\t#else\r\n\t\t\tfloat4 vColor = HdLayer( DiffuseTexture, v.vUV );\r\n\t\t#endif', include(src))
    (w, h), (rw, rh) = size['planet'], size['empty_room']
    return one(r'Out\.vPosition\s*=\s*mul\(\s*ViewProjectionMatrix\s*,\s*vPos\s*\);', lambda m: m.group() + ("""
		#ifndef IS_CHARACTER
			float2 vCanvas = 2.0 / max( abs( float2( ViewProjectionMatrix[0][0], ViewProjectionMatrix[1][1] ) ), 0.00001 );		// size of the canvas in pixels of this layer
			float2 vStart = mul( ViewProjectionMatrix, float4( 0.0, 0.0, 0.0, 1.0 ) ).xy;		// lower left corner of this layer; the canvas goes from -1 to 1
			#ifndef IS_ROOM
			if ( all( abs( vCanvas - float2( %(w2)d.0, %(h2)d.0 ) ) < 1.0 ) )		// the landscape
				Out.vPosition.xy = 2.0 * Out.vPosition.xy + 1.0 - clamp( floor( 2.0 * vStart + 2.5 ), 0.0, 2.0 );		// 0: left/bottom, 1: centre, 2: right/top
			vCanvas *= %(zoom)s;		// the landscape in a room
			#endif
			vCanvas /= float2( %(rw)d.0, %(rh)d.0 );
			float fTimes = floor( vCanvas.x + 0.5 );
			if ( ( fTimes == 1.0 || fTimes == 2.0 ) && all( abs( vCanvas - fTimes ) < 0.01 ) )		// a room, 2: enlarged
			{
				if ( ( vStart.x + 1.0 ) * fTimes > 2.0 )		// begins to the right of the room
					Out.vPosition.x -= 2.0 * %(w)d.0 / ( fTimes * %(rw)d.0 );
				Out.vPosition.xy = Out.vPosition.xy * fTimes + fTimes - 1.0;
			}
		#endif""" % dict(w=w, w2=2 * w, h2=2 * h, rw=rw, rh=rh, zoom=zoom)).replace('\n', '\r\n'), s)


def canvas(src, size):
    """buttonstate_rendertarget.shader：把画好的人物、房间、风景从画布搬到屏幕上。人物和原版完全一样。
    放大了一倍的画布，在精灵定义里注明了界面里的大小（见 types）。别的模组自己定义的没有注明，会按画布的大小显示成两倍大，这里把画面缩回去"""
    big = ' || '.join('( abs( vCanvas.x - %d.0 ) < 0.5 && abs( vCanvas.y - %d.0 ) < 0.5 )' % (2 * size[n][0], 2 * size[n][1]) for n in CANVAS)
    return one(r'float4\s+OutColor\s*=\s*tex2D\(\s*MapTexture\s*,\s*v\.vTexCoord\s*\);', lambda m: ("""#ifdef PDX_DIRECTX_11
			float2 vCanvas;
			MapTexture._Texture.GetDimensions( vCanvas.x, vCanvas.y );
			if ( %s )
			{
				v.vTexCoord *= 2.0;
			#ifdef MASKING
				v.vMaskingTexCoord *= 2.0;
			#endif
				if ( max( v.vTexCoord.x, v.vTexCoord.y ) > 1.0 )
					discard;
			}
			#endif
			""" % big).replace('\n', '\r\n') + m.group(), src, 2)


def display(src):
    """放大过的画布用的着色器，原版 buttonstate_rendertarget 的一份：贴图坐标一律取整张画布，画布比屏幕上小时用同样的放大算法（HdPicture，画布里不会藏大图）。
    不能加原版的 Offset（第几帧）：写了 upper_left 的精灵，引擎没有给它赋初值，偶尔是非数字，整块画面就只剩左上角那个点的颜色，直到重启游戏。画布只有一帧，用不着它。
    另起名字，别的模组改了原版那个也不影响"""
    s = one(r'Out\.vTexCoord\s*=\s*v\.vTexCoord\s*;', 'Out.vTexCoord = saturate( v.vTexCoord * 1000.0 );', include(src))
    s = one(r'[ \t]*Out\.vTexCoord\s*\+=\s*Offset\s*;[^\n]*\n', '', s)
    return one(r'tex2D\(\s*MapTexture\s*,\s*v\.vTexCoord\s*\)', 'HdPicture( MapTexture, v.vTexCoord )', s, 2)


def types(sources, size):
    """这两种画布的精灵定义，注明界面里的大小。sources：原版和 UIOD 的 .gfx，后面的同名定义不重复写"""
    out = {}
    for gfx in sources:
        for k in re.findall(r'(?s)\bportraitType\s*=\s*\{(?:[^{}]|\{[^{}]*\})*\}', re.sub(r'#[^\n]*', '', gfx)):
            t = re.search(r'\btype\s*=\s*(\w+)', k)[1]
            if t in CANVAS and re.search(r'\bcharacter\s*=\s*no\b', k):
                k = one(r'(effectFile\s*=\s*)"gfx/FX/buttonstate_rendertarget\.shader"', r'\1"gfx/FX/hd_portrait.shader"', k)
                out[re.search(r'\bname\s*=\s*"([^"]+)"', k)[1]] = '\t%s\n\t\tupper_left = { x = 0 y = 0 }\n\t\tlower_right = { x = %d y = %d }\n\t}\n' % (re.sub(r'\s*\n\s*', '\n\t\t', k[:-1].rstrip()), *size[t])
    assert len(out) >= 4, list(out)
    return 'spriteTypes = {\n%s}\n' % ''.join(out.values())


def patch(src):
    """三个精灵着色器：取主贴图的地方换成 HdSprite"""
    s = include(src)
    s = one(r'(VertexStruct\s+VS_OUTPUT\s*\{[^}]*?float2\s+vTexCoord\s*:\s*TEXCOORD0;)', r'\1\r\n\tfloat2  vHdLocal : TEXCOORD3;', s)
    s = one(r'(Out\.vTexCoord\s*=\s*v\.vTexCoord\b[^;]*;)', r'\1\r\n\t\t\tOut.vHdLocal = saturate( v.vTexCoord * 1000.0 );', s)
    return one(r'tex2D\(\s*MapTexture\s*,\s*v\.vTexCoord\s*\)', 'HdSprite( MapTexture, v.vTexCoord, v.vHdLocal )', s, 0)
