# -*- coding: utf-8 -*-
"""Compile the pixel shaders of src/gfx/FX the way the game does (engine prelude + code, d3dcompiler_47):  python tools/test/shaders.py [MOD FOLDER]
With a mod folder it takes the finished files from there. Run it after every change of a .fxh: a shader error in the game only shows as a line in logs/error.log and missing text."""
import ctypes as C, os, re, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, os.path.join(ROOT, 'tools')); import hdshader; G = os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris') + '/gfx/FX/'; dll = C.WinDLL('d3dcompiler_47.dll')
def compile(src,entry='main',target='ps_5_0',flags=0x8000):   # OPTIMIZATION_LEVEL3
    code,err=C.c_void_p(),C.c_void_p(); b=src.encode(); hr=dll.D3DCompile(b,C.c_size_t(len(b)),b'x.hlsl',None,None,entry.encode(),target.encode(),flags,0,C.byref(code),C.byref(err))
    def blob(p):
        if not p: return b''
        vt=C.cast(C.cast(p,C.POINTER(C.c_void_p))[0],C.POINTER(C.c_void_p)); ptr=C.WINFUNCTYPE(C.c_void_p,C.c_void_p)(vt[3])(p); n=C.WINFUNCTYPE(C.c_size_t,C.c_void_p)(vt[4])(p); return C.string_at(ptr,n)
    return hr&0xffffffff,blob(code),blob(err).decode(errors='replace')
def disasm(c):
    o=C.c_void_p(); dll.D3DDisassemble(c,C.c_size_t(len(c)),0,None,C.byref(o)); vt=C.cast(C.cast(o,C.POINTER(C.c_void_p))[0],C.POINTER(C.c_void_p)); return C.string_at(C.WINFUNCTYPE(C.c_void_p,C.c_void_p)(vt[3])(o)).decode()
def blocks(n): return re.findall(r'\[\[(.*?)\]\]',open(os.path.join(sys.argv[1], 'gfx', 'FX', n),encoding='utf-8-sig').read() if sys.argv[1:] else hdshader.text() if n == 'text.fxh' else open(os.path.join(hdshader.SRC, n),encoding='utf-8-sig').read(),re.S)


TESTS = {'text.fxh': ('text.fxh', 'HdFontSample', '''
Texture2D F_Texture:register(t0); SamplerState F_Sampler:register(s0);
cbuffer c:register(b0){ float4 _TextColorAdd_; };
struct VS_DEFAULT_TEXT_OUTPUT { float4 vPosition:PDX_POSITION; float2 vTexCoord:TEXCOORD0; float4 vColor:TEXCOORD1; float4 vHdGrid:TEXCOORD2; };
%s
float4 main(VS_DEFAULT_TEXT_OUTPUT v):PDX_COLOR { sampler2D F=CreateSampler2D(F_Texture,F_Sampler); return DefaultTextPixelShader( v, F ); }
'''), 'hd_sprite.fxh': ('hd_sprite.fxh', 'HdSprite', '''
Texture2D MapTexture_Texture:register(t0); SamplerState MapTexture_Sampler:register(s0);
%s
struct I { float4 p:PDX_POSITION; float2 vTexCoord:TEXCOORD0; float2 vHdLocal:TEXCOORD3; };
float4 main(I v):PDX_COLOR { sampler2D MapTexture=CreateSampler2D(MapTexture_Texture,MapTexture_Sampler); return HdSprite( MapTexture, v.vTexCoord, v.vHdLocal ); }
''')}
TESTS['hd_sprite.fxh HdEmblem'] = ('hd_sprite.fxh', 'HdSprite', TESTS['hd_sprite.fxh'][2].replace('HdSprite( MapTexture, v.vTexCoord, v.vHdLocal )', 'HdEmblem( MapTexture, v.vTexCoord )'))
TESTS['hd_sprite.fxh HdLayer'] = ('hd_sprite.fxh', 'HdSprite', TESTS['hd_sprite.fxh'][2].replace('HdSprite( MapTexture, v.vTexCoord, v.vHdLocal )', 'HdLayer( MapTexture, v.vTexCoord )'))
for a, b in (('text.fxh', 'hd_sprite.fxh'), ('hd_sprite.fxh', 'text.fxh')):      # the button shaders use both files
    TESTS[a + ' + ' + b] = (a + ' + ' + b, ' + '.join(TESTS[k][1] for k in (a, b)), TESTS['text.fxh'][2])


if __name__ == '__main__':
    pre = open(G + 'defines_hlsl_dx11.fxh').read(); ok = True
    for f, (file, key, frame) in TESTS.items():
        code = '\n'.join([b for b in blocks(n) if key in b][0] for n, key in zip(file.split(' + '), key.split(' + ')))
        for t in ('ps_4_0', 'ps_5_0'):
            t0 = time.time(); hr, c, e = compile(pre + frame % code, target=t); ok = ok and not hr
            print(f, t, 'ok' if not hr else 'ERROR %08x' % hr, re.search(r'// Approximately (.*)', disasm(c)).group(1) if c else '', '%.2f s %d KB' % (time.time() - t0, len(c) >> 10), e.strip()[:1500] if hr else '')
    raise SystemExit(0 if ok else 1)
