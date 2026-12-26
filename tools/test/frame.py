# -*- coding: utf-8 -*-
"""Which part of the picture costs the graphics card most? Measures every draw of a frame of a running test game, sorted by shader and by picture.
  python tools/test/frame.py start [amd|nvidia|intel] NAME [...]     like "game.py start NAME ...", with the clock in the game (without a maker: the card a game takes by itself)
  python tools/test/frame.py NAME ["commands"] [options]             run the commands (see ghost.py, for example "click:@planet;wait:1600"), wait, measure
      --wait 3     seconds between the commands and the first frame that counts
      --times 8    this many frames, the tables show their average
      --top 25     lines in the table of pictures
      --all        also the draws of one frame one by one, in their order
      --save FILE  everything as JSON
  python tools/test/frame.py diff A.json B.json [--top 25]           two measurements side by side, for example two versions of the mod in the same place
Everything else (do, stop ...) goes through game.py as usual. Needs MSVC once, to build frame.cpp into build/probe/frame.dll.

  Mpixel     million pixels that the shader was run for, as counted by the card (fully transparent ones count too)
  ms, share  time the card needs for these draws, and its part of all draws
  ns/pixel   the same per pixel: what the shader costs, no matter how large the picture is drawn
  on the screen   size and place of the largest draw with this picture. "in 800x400": not on the screen but on a picture of this size, which is shown later
  +          in front of a name: the file comes from a mod. "= 2 more": other files with the same content

A card that has little to do slows down to save power, and everything takes up to four times as long. So measure where it is the card that limits the frames per second, with
the settings that perf.py asks for, and look at the first line: the frames should not differ much.

frame.cpp sits in the game and follows its calls to Direct3D 11. Three kinds of frames are measured in turns: one with two clocks only (the first line: how long the frame
really takes), one with two clocks around every draw, and at the end one where every draw is repeated with a shader that notes the outermost pixels. When the card works on
two draws at once, the later one gets only the time by which it ends later. So the times add up, but very small draws are not exact. The clocks themselves cost up to 1 ms for
1000 draws, compare the first two lines. A picture is recognised by its content, a shader by the source that the game keeps next to the finished code in its shadercache."""
import argparse, collections, ctypes as C, json, os, re, struct, sys, time, types
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE, os.path.join(ROOT, 'tools')]
import game, ghost, gpu
from shade import call, compiler, ints, ptr
P, U, Q, k, u = C.c_void_p, C.c_uint32, C.c_uint64, ghost.k, ghost.u; DLL = os.path.join(ROOT, 'build', 'probe', 'frame.dll')
TOTAL, TIMES, BOXES = 1, 2, 3; DRAWS = (12, 13, 20, 21); OTHER = {47: 'copying pictures', 48: 'filling pictures', 50: 'clearing', 53: 'clearing depths', 57: 'resolving'}
k.CloseHandle.argtypes = [P]; k.SetThreadContext.argtypes = [P, P]
k.K32GetModuleBaseNameW.argtypes = [P, P, C.c_wchar_p, U]; u.CreateWindowExW.restype = P; u.CreateWindowExW.argtypes = [U, C.c_wchar_p, C.c_wchar_p, U] + [C.c_int] * 4 + [P] * 4; u.DestroyWindow.argtypes = [P]


# the same as in frame.cpp
class Item(C.Structure): _fields_ = [('shader', C.c_int), ('texture', C.c_int)] + [(n, U) for n in 'what n w h fmt bind to_w to_h left top right bottom'.split()] + [(n, Q) for n in ('pixels', 'begin', 'end')]
class Texture(C.Structure): _fields_ = [('hash', Q)] + [(n, U) for n in 'w h fmt mips n pad'.split()]
class Shader(C.Structure): _fields_ = [('hash', Q), ('code', P), ('size', Q)]
class Shared(C.Structure):
    _fields_ = [('size', U), ('item_size', U), ('table_device', P), ('table_present', P), ('box_code', P), ('box_size', Q), ('want', C.c_int), ('done', C.c_int), ('error', C.c_int)] + \
               [(n, U) for n in 'unsteady items missed textures shaders'.split()] + [(n, Q) for n in ('begin', 'end', 'per_second')] + [(n, P) for n in ('item', 'texture', 'shader')]


BOX = '''RWBuffer<uint> Box : register(u7); cbuffer I : register(b13) { uint at; };
void main( float4 p : SV_POSITION ) {
    uint2 q = uint2( p.xy );
    if ( q.x < Box[at] ) InterlockedMin( Box[at], q.x );
    if ( q.y < Box[at + 1] ) InterlockedMin( Box[at + 1], q.y );
    if ( q.x > Box[at + 2] ) InterlockedMax( Box[at + 2], q.x );
    if ( q.y > Box[at + 3] ) InterlockedMax( Box[at + 3], q.y );
}'''


# --- getting into the game -------------------------------------------------------------------------------------------------
def build():
    import build_native; src = os.path.join(HERE, 'frame.cpp'); new = max(os.path.getmtime(f) for f in (src, os.path.join(build_native.SRC, 'win.h')))
    if not os.path.exists(DLL) or os.path.getmtime(DLL) < new: build_native.main(os.path.dirname(DLL), source=src, dll='frame.dll')


def place(dll, name): return C.addressof(C.c_char.in_dll(dll, name)) - dll._handle      # of an exported name, counted from the start of the library


def modules(g):
    """{name: address} of the libraries in a program"""
    m = (P * 2048)(); n = U(); b = C.create_unicode_buffer(300); r = {}; k.K32EnumProcessModulesEx(g.h, m, C.sizeof(m), C.byref(n), 3)
    for x in m[:n.value // 8]: k.K32GetModuleBaseNameW(g.h, x, b, 300); r[b.value.lower()] = x
    return r


def tables(maker):
    """addresses of the function table of ID3D11Device and of the entry for Present, read from a device of our own on the same card.
    Windows puts its libraries at the same place in all programs until the next restart"""
    class Desc(C.Structure): _fields_ = [(n, U) for n in 'w h num den fmt scan scaling samples quality usage buffers'.split()] + [('window', P), ('windowed', C.c_int), ('effect', U), ('flags', U)]
    n = [i for i, c in enumerate(gpu.cards()) if c[0] == gpu.MAKERS[maker]]
    if not n: raise SystemExit('no card of this maker')
    d3d, dxgi = C.WinDLL('d3d11'), C.WinDLL('dxgi'); f, a, swap, dev = P(), P(), P(), P(); dxgi.CreateDXGIFactory1(gpu.FACTORY1, C.byref(f)); call(f, 12, C.c_uint(n[0]), ptr(a))
    w = u.CreateWindowExW(0, 'Static', None, 0x80000000, 0, 0, 8, 8, None, None, None, None); d = Desc(w=8, h=8, fmt=28, samples=1, usage=0x20, buffers=1, windowed=1, window=w)      # a window that is never shown
    r = d3d.D3D11CreateDeviceAndSwapChain(a, 0, None, 0x20, ints(0xB000, 0xA100, 0xA000), 3, 7, C.byref(d), C.byref(swap), C.byref(dev), None, None)
    if r: raise SystemExit('no device: %08X' % (r & 0xFFFFFFFF))
    device, present = (C.cast(o, C.POINTER(P))[0] for o in (dev, swap)); present += 8 * 8
    for o in (swap, dev, a, f): C.WINFUNCTYPE(U, P)(C.cast(C.cast(o, C.POINTER(P))[0], C.POINTER(P))[2])(o)
    u.DestroyWindow(w)
    for at, lib in ((device, d3d), (present, dxgi)):
        h = lib._handle; size = U.from_address(h + U.from_address(h + 0x3C).value + 80).value
        if not h <= at < h + size: raise SystemExit('this version of Windows keeps its tables elsewhere')
    return device, present


def wait(g, at, what):
    """until the game has written something there"""
    t = time.time()
    while not g.q(at):
        if not g.alive() or time.time() - t > 20: raise SystemExit(what)
        time.sleep(.01)


def attach(g, device, present):
    """load frame.dll into a game that waits at its entry point: it has its libraries, but no Direct3D device yet. Its own first thread does the work, because a new
    thread would run into data of the game that is not ready yet"""
    dll = C.WinDLL(DLL); hr, code, text = compiler().compile(BOX)
    if hr: raise SystemExit(text)
    for n in ('d3d11.dll', 'dxgi.dll'):
        if modules(g).get(n) != C.WinDLL(n)._handle: raise SystemExit('the game has another ' + n)
    m = k.VirtualAllocEx(g.h, None, 0x10000, 0x3000, 0x40); D = m + 0x800; run = b''                 # D: LoadLibraryW, what it returned, setup, what it returned
    for op, at, more in ((b'\x48\x83\xEC\x28\x48\x8D\x0D', m + 0xA00, b''), (b'\xFF\x15', D, b''), (b'\x48\xFF\xC0\x48\x89\x05', D + 8, b''),      # sub rsp, 28h; [D + 8] = LoadLibraryW(path) + 1
                         (b'\xF3\x90\x48\x8B\x05', D + 16, b'\x48\x85\xC0\x74\xF2\x31\xC9\xFF\xD0'), (b'\x48\x89\x05', D + 24, b'\xEB\xFE')):      # wait for [D + 16]; [D + 24] = setup(0); stay here
        run += op + struct.pack('<i', at - (m + len(run) + len(op) + 4)) + more
    g.write(m, run); g.write(D, struct.pack('<Q', C.cast(k.LoadLibraryW, P).value)); g.write(m + 0xA00, DLL.encode('utf-16le') + b'\0\0'); g.write(m + 0x1000, code)
    h = P(); C.WinDLL('ntdll').NtGetNextThread(P(g.h), None, 0x1FFFFF, 0, 0, C.byref(h)); buf = C.create_string_buffer(2 * 1232 + 32); at = C.addressof(buf) + 15 & ~15; flags = U.from_address(at + 0x30); flags.value = 0x10000B
    if not h or not k.GetThreadContext(h, P(at)): raise SystemExit('no way to the first thread of the game')
    was = C.string_at(at, 1232); Q.from_address(at + 0xF8).value = m; k.SetThreadContext(h, P(at)); k.ResumeThread(h)
    wait(g, D + 8, 'the game does not load the clock'); base = g.q(D + 8) - 1
    if not base: raise SystemExit('the game does not load ' + DLL)
    g.write(base + place(dll, 'shared') + Shared.table_device.offset, struct.pack('<4Q', device, present, m + 0x1000, len(code))); g.write(D + 16, struct.pack('<Q', base + place(dll, 'setup'))); wait(g, D + 24, 'the clock does not start')
    k.SuspendThread(h); C.memmove(at, was, 1232); k.SetThreadContext(h, P(at)); k.CloseHandle(h)      # back to where it was


def start(maker, name, *more):
    build(); entry = tables(maker); was = ghost.Ghost.install
    def install(s):                                                           # launch() calls it while the game waits at its entry point
        was(s)
        try: attach(s, *entry)
        except BaseException: k.TerminateProcess(P(s.h), 1); raise
    ghost.Ghost.install = install; gpu.main(maker, name, *more)


# --- measuring -------------------------------------------------------------------------------------------------------------
class Clock:
    def __init__(s, g):
        s.g = g; base = modules(g).get('frame.dll')
        if not base: raise SystemExit('there is no clock in this game: start it with frame.py start')
        s.dll = C.WinDLL(DLL); s.dll.hash.restype = Q; s.dll.hash.argtypes = [C.c_char_p, Q]; s.at = base + place(s.dll, 'shared'); x = s.state()
        if (x.size, x.item_size) != (C.sizeof(Shared), C.sizeof(Item)): raise SystemExit('frame.cpp has changed since this game was started: start it again')
        if not x.shaders: raise SystemExit('the clock has seen no shaders so far: too early, or Direct3D was there before it')

    def state(s): return Shared.from_buffer_copy(s.g.read(s.at, C.sizeof(Shared)))
    def record(s, kind, at, i): return kind.from_buffer_copy(s.g.read(at + i * C.sizeof(kind), C.sizeof(kind)))

    def until(s, done):
        t = time.time()
        while True:
            if not s.g.alive(): raise SystemExit('the game has ended')
            x = s.state()
            if done(x): return x
            if time.time() - t > 30: raise SystemExit('the game has shown no frame for 30 s')
            time.sleep(.005)

    def frame(s, kind):
        """(milliseconds, [(Item, milliseconds)], draws that did not fit in)"""
        for _ in range(5):
            was = s.until(lambda x: not x.want).done; s.g.write(s.at + Shared.want.offset, struct.pack('<i', kind)); x = s.until(lambda x: x.done != was)
            if x.error < 0: raise SystemExit('Direct3D does not want to: %08X' % (x.error & 0xFFFFFFFF))
            if not x.unsteady: break
        else: raise SystemExit('the clock of the card is not steady')
        f = 1e3 / x.per_second; items = (Item * x.items).from_buffer_copy(s.g.read(x.item, x.items * C.sizeof(Item))) if kind != TOTAL and x.items else ()
        return (x.end - x.begin) * f, [(i, (i.end - i.begin) * f) for i in items], x.missed

    def run(s, times):
        """what is needed for a report, from this many frames. The first frame of each kind does not count: the card and its driver are not used to it yet"""
        key = lambda i: (i.shader, i.texture, i.what, i.n); s.frame(TOTAL); s.frame(TIMES); r = [(s.frame(TOTAL)[0], *s.frame(TIMES)) for _ in range(times)]; boxes = collections.defaultdict(list)
        for i, _ in s.frame(BOXES)[1]: boxes[key(i)].append(i)
        for _, _, items, _ in r:                                              # the same draws in the other frame. In between something may have moved or gone
            there = {k: iter(v) for k, v in boxes.items()}
            for i, _ in items: z = next(there.get(key(i), iter(())), None); i.left, i.top, i.right, i.bottom = (z.left, z.top, z.right, z.bottom) if z else (1, 1, 0, 0)
        return r


# --- names -----------------------------------------------------------------------------------------------------------------
def folders(name):
    """where the files of a test game come from, what counts first: the last mod of its list, ..., the first one, the game"""
    d = os.path.join(game.WORK, name); r = []
    for m in json.load(open(os.path.join(d, 'dlc_load.json'), encoding='utf-8'))['enabled_mods']:
        p = re.search(r'(?m)^\s*path\s*=\s*"([^"]+)"', open(os.path.join(d, m), encoding='utf-8-sig').read()); p and os.path.isdir(os.path.join(d, p[1])) and r.insert(0, os.path.join(d, p[1]))
    return r + [game.GAME]


def picture(f):
    """(width, height, what the game hands to Direct3D) for a .dds: the first picture as it is in the file, DXT sizes filled up to multiples of 4, 24 bits with an empty byte in between"""
    b = open(f, 'rb').read()
    if f.lower().endswith('.tga'):                                            # 32 bits, top row first, like our orbitron and cg_34
        if len(b) < 18 or b[1] or b[2] != 2 or b[16] != 32 or not b[17] & 32: return 0, 0, b''
        w, h = struct.unpack_from('<HH', b, 12); return w, h, b[18 + b[0]:18 + b[0] + w * h * 4]
    if len(b) < 128 or b[:4] != b'DDS ': return 0, 0, b''
    h, w = struct.unpack_from('<II', b, 12); flags, four, bits = struct.unpack_from('<I4sI', b, 80); at = 148 if four == b'DX10' else 128
    if flags & 4:
        if four == b'DX10': four = {71: b'DXT1', 72: b'DXT1', 74: b'DXT3', 75: b'DXT3', 77: b'DXT5', 78: b'DXT5'}.get(struct.unpack_from('<I', b, 128)[0], b'')
        w, h = w + 3 & ~3, h + 3 & ~3; return w, h, b[at:at + w * h // (2 if four == b'DXT1' else 1)]
    p = b[at:at + w * h * bits // 8]
    if bits == 24: q = np.zeros((w * h, 4), np.uint8); q[:, :3] = np.frombuffer(p, np.uint8).reshape(-1, 3); p = q.tobytes()
    return w, h, p


class Names:
    def __init__(s, clock, dirs, cache):
        """dirs: folders with gfx, the most important one first. cache: folder of the game with the finished pixel shaders"""
        s.clock, s.dirs, s.files, s.read, s.code, s.parts, s.known = clock, dirs, collections.defaultdict(list), {}, collections.defaultdict(list), [], {}
        def walk(d):
            for e in os.scandir(d):
                if e.is_dir(): yield from walk(e.path)
                elif e.name.lower().endswith(('.dds', '.tga')): yield e
        for i, d in enumerate(dirs):
            for e in walk(d): s.files[e.stat().st_size].append((i, e.path))
        if not os.path.isdir(cache): print('no shaders by name, there is no', cache)
        for e in os.scandir(cache) if os.path.isdir(cache) else ():
            if e.name.endswith('.bin'): s.code[e.stat().st_size].append(e.path)
        seen = set()
        for d in dirs:
            fx = os.path.join(d, 'gfx', 'FX')
            for n in sorted(os.listdir(fx)) if os.path.isdir(fx) else ():
                if n.endswith('.shader') and n.lower() not in seen:
                    seen.add(n.lower()); t = open(os.path.join(fx, n), encoding='utf-8-sig', errors='replace').read()
                    s.parts += [(''.join(m[2].split()), n[:-7], m[1]) for m in re.finditer(r'(?s)MainCode\s+(\w+)(?:(?!\[\[).)*?\[\[(.*?)\]\]', t)]

    def texture(s, i, item):
        """name of a picture: its file, or what is known about it"""
        if i < 0: return 'nothing' if not item.w else 'unknown'
        if ('t', i) not in s.known: s.known['t', i] = s._texture(s.clock.record(Texture, s.clock.state().texture, i), item)
        return s.known['t', i]

    def _texture(s, t, item):
        if not t.n: return 'drawn by the game' if item.bind & 0x60 else 'made by the game'
        size = lambda w, h: (w + 3) // 4 * ((h + 3) // 4) * (8 if t.fmt in (71, 72) else 16) if 70 <= t.fmt <= 84 else w * h * (3 if t.fmt == 88 else 2 if t.fmt in (85, 86) else 4)
        n = 128 + sum(size(max(t.w >> i, 1), max(t.h >> i, 1)) for i in range(t.mips or max(t.w, t.h).bit_length())); hit = []
        for at in sorted((at for at in s.files if n - n // 100 <= at <= n + 20), key=lambda at: at != n):      # some files are a little too short, a DX10 header is 20 bytes longer
            if at not in s.read:                                             # all files of this size at once, the next picture often has the same
                s.read[at] = collections.defaultdict(list)
                for where, f in s.files[at]: w, h, p = picture(f); s.read[at][w, h, s.clock.dll.hash(p, len(p))].append((where, os.path.relpath(f, s.dirs[where]).replace('\\', '/')))
            hit += s.read[at].get((t.w, t.h, t.hash), [])
        if not hit: return 'unknown, %016X, format %d' % (t.hash, t.fmt)
        hit.sort(); names = list(dict.fromkeys(f for _, f in hit)); return ('' if hit[0][0] == len(s.dirs) - 1 else '+ ') + names[0] + (' = %d more' % (len(names) - 1) if names[1:] else '')

    def shader(s, i):
        """name of a pixel shader: file and part, then what is switched on in it"""
        if i < 0: return 'none'
        if ('s', i) not in s.known: x = s.clock.record(Shader, s.clock.state().shader, i); s.known['s', i] = s._shader(s.clock.g.read(x.code, x.size), x.hash)
        return s.known['s', i]

    def _shader(s, code, number):
        hit, on = collections.defaultdict(set), None
        for f in s.code[len(code)]:                                           # different sources can lead to the same code
            if open(f, 'rb').read() == code and os.path.exists(f[:-4] + '.scache'):
                t = open(f[:-4] + '.scache', encoding='utf-8', errors='replace').read(); e = ''.join(t.split())
                for body, file, part in s.parts:
                    if body and e.endswith(body): hit[part.replace('PixelShader', '') or 'PixelShader'].add(file)
                x = [n for n in re.findall(r'#define (\w+)[ \t]*\n', t.split('#define PDX_DIRECTX')[0]) if n != 'PIXEL_SHADER' and not n.startswith('SHADERQUALITY')]; on = [n for n in on if n in x] if on is not None else x
        if hit: return ' '.join([' or '.join('/'.join(sorted(v)) + ' ' + p for p, v in sorted(hit.items(), key=lambda x: sorted(x[1])))] + on)
        q = struct.unpack_from('<%dI' % struct.unpack_from('<I', code, 28)[0], code, 32); part = {code[o:o + 4]: o + 8 for o in q}; names = []      # not from the files we know: the names of its textures
        if b'RDEF' in part:
            o = part[b'RDEF']; n, at = struct.unpack_from('<II', code, o + 8)
            for j in range(n):
                name, kind = struct.unpack_from('<II', code, o + at + 32 * j)
                if kind == 2: names.append(code[o + name:code.index(b'\0', o + name)].decode('latin1').replace('_Texture', ''))
        return '? %016X, %d instructions, %s' % (number, struct.unpack_from('<I', code, part[b'STAT'])[0] if b'STAT' in part else 0, ' '.join(names) or 'no textures')


# --- report ----------------------------------------------------------------------------------------------------------------
def summary(runs, names, **about):
    """the averages of all frames, ready for JSON"""
    n = len(runs); shaders, pictures = {}, {}; other = collections.Counter(); whole = sum(r[1] for r in runs) / n; screen = next(((i.to_w, i.to_h) for i, _ in reversed(runs[-1][2]) if i.what in DRAWS), (0, 0))
    for _, _, items, _ in runs:
        for i, ms in items:
            if i.what not in DRAWS: other[OTHER[i.what]] += ms / n; continue
            a, b = names.shader(i.shader), names.texture(i.texture, i); key = (b, i.w, i.h); size = (i.right - i.left + 1, i.bottom - i.top + 1) if i.left <= i.right else (0, 0)
            for d, q, more in ((shaders, a, {}), (pictures, key, {'size': [i.w, i.h], 'shaders': {}})):
                x = d.setdefault(q, {'name': a if d is shaders else b, 'draws': 0, 'pixels': 0, 'ms': 0, **more}); x['draws'] += 1 / n; x['pixels'] += i.pixels / n; x['ms'] += ms / n
            x['shaders'][a] = x['shaders'].get(a, 0) + ms / n
            if size[0] * size[1] > x.get('box', [0] * 4)[2] * x.get('box', [0] * 4)[3]: x['box'] = [i.left, i.top, *size]; x['on'] = [i.to_w, i.to_h]
    draws = [[names.shader(i.shader), names.texture(i.texture, i), i.n, [i.w, i.h], [i.to_w, i.to_h], [i.left, i.top, i.right - i.left + 1, i.bottom - i.top + 1] if i.left <= i.right else None, i.pixels, ms] if i.what in DRAWS else [OTHER[i.what], ms] for i, ms in runs[-1][2]]
    top = lambda d: sorted(d.values(), key=lambda x: -x['ms']); own = sum(x['ms'] for x in shaders.values())
    return dict(about, screen=screen, frames=[r[0] for r in runs], frame=sum(r[0] for r in runs) / n, with_clocks=whole, draws=own, other=dict(other), between=whole - own - sum(other.values()), missed=max(r[3] for r in runs), shaders=top(shaders), pictures=top(pictures), single=draws)


def cut(t, n): return t if len(t) <= n else t[:n - 3] + '...' if ' ' in t[:n] and not t.startswith('+ ') else '...' + t[3 - n:]      # of a path the end is important, of a shader the beginning
def per(x): return x['ms'] * 1e6 / x['pixels'] if x['pixels'] else 0
def where(x, r): return '' if 'box' not in x else '%dx%d at %d,%d' % (*x['box'][2:], *x['box'][:2]) + ('' if tuple(x['on']) == tuple(r['screen']) else ' in %dx%d' % tuple(x['on']))


def show(r, top=25, single=False):
    print('%s, %dx%d: %.2f ms for a frame (%d frames, %.2f to %.2f)' % (', '.join(r[n] for n in ('name', 'card') if r.get(n)), *r['screen'], r['frame'], len(r['frames']), min(r['frames']), max(r['frames'])))
    print('with a clock at every draw %.2f ms: %.0f draws %.2f%s, between them %.2f' % (r['with_clocks'], sum(x['draws'] for x in r['shaders']), r['draws'], ''.join(', %s %.2f' % x for x in sorted(r['other'].items())), r['between']))
    if r['missed']: print('NOT ALL: %d draws did not fit in' % r['missed'])
    if not r['shaders']: return
    print('\n%-64s %6s %8s %8s %6s %9s' % ('shader', 'draws', 'Mpixel', 'ms', 'share', 'ns/pixel'))
    for x in r['shaders']: print('%-64s %6.0f %8.3f %8.3f %5.1f%% %9.2f' % (cut(x['name'], 64), x['draws'], x['pixels'] / 1e6, x['ms'], 100 * x['ms'] / r['draws'], per(x)))
    print('\n%-72s %-10s %-26s %5s %8s %8s %6s %9s  %s' % ('picture', 'size', 'on the screen', 'draws', 'Mpixel', 'ms', 'share', 'ns/pixel', 'shader'))
    for x in r['pictures'][:top]:
        print('%-72s %-10s %-26s %5.0f %8.3f %8.3f %5.1f%% %9.2f  %s' % (cut(x['name'], 72), '%dx%d' % tuple(x['size']), where(x, r), x['draws'], x['pixels'] / 1e6, x['ms'], 100 * x['ms'] / r['draws'], per(x), max(x['shaders'], key=x['shaders'].get)))
    rest = r['pictures'][top:]; rest and print('%-72s %-10s %-26s %5.0f %8.3f %8.3f %5.1f%%' % ('%d more' % len(rest), '', '', sum(x['draws'] for x in rest), sum(x['pixels'] for x in rest) / 1e6, sum(x['ms'] for x in rest), 100 * sum(x['ms'] for x in rest) / r['draws']))
    if single:
        print()
        for i, x in enumerate(r['single']): print('%5d %8.3f ms  %s' % (i, x[-1], x[0]) if len(x) == 2 else '%5d %8.3f ms %9d pixels  %-26s %-56s %s' % (i, x[7], x[6], where({'box': x[5], 'on': x[4]} if x[5] else {}, r), cut(x[1], 56), x[0]))


def diff(a, b, top=25):
    a, b = (json.load(open(f, encoding='utf-8')) for f in (a, b)); line = lambda n, v, w, more='': print('%-72s %9.3f %9.3f %+9.3f%s' % (cut(n, 72), v, w, w - v, more))
    print('%-72s %9s %9s %9s' % ('milliseconds of the card', 'A', 'B', 'B - A')); line('the frame', a['frame'], b['frame']); line('all draws', a['draws'], b['draws'])
    for n in sorted({*a['other'], *b['other']}): line(n, a['other'].get(n, 0), b['other'].get(n, 0))
    for what in ('shaders', 'pictures'):
        x, y = ({}, {})
        for d, r in ((x, a), (y, b)):                                         # with or without "+": the same file, once from the game and once from a mod
            for q in r[what]: n = re.sub(r'^\+ | = \d+ more$', '', q['name']); o = d.setdefault(n if what == 'shaders' or '/' in n else n + ' %dx%d' % tuple(q['size']), {'ms': 0, 'pixels': 0}); o['ms'] += q['ms']; o['pixels'] += q['pixels']
        none = {'ms': 0, 'pixels': 0}; names = sorted({*x, *y}, key=lambda n: -abs(y.get(n, none)['ms'] - x.get(n, none)['ms'])); print('\n%-72s %9s %9s %9s %17s %19s' % (what, 'A', 'B', 'B - A', 'Mpixel', 'ns/pixel'))
        for n in names[:None if what == 'shaders' else top]: v, w = x.get(n, none), y.get(n, none); line(n, v['ms'], w['ms'], ' %8.3f %8.3f %9.2f %9.2f' % (v['pixels'] / 1e6, w['pixels'] / 1e6, per(v), per(w)))


def main():
    a = sys.argv[1:]; sys.stdout.reconfigure(errors='replace')
    if not a: return print(__doc__)
    if a[0] == 'start':
        first = next(n for n, v in gpu.MAKERS.items() if v == gpu.cards()[0][0]); return start(*a[1:]) if len(a) > 2 and a[1] in gpu.MAKERS else start(first, *a[1:]) if len(a) > 1 else print(__doc__)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('name'); p.add_argument('more', nargs='*'); p.add_argument('--wait', type=float, default=3)
    p.add_argument('--times', type=int, default=8); p.add_argument('--top', type=int, default=25); p.add_argument('--all', action='store_true'); p.add_argument('--save'); a = p.parse_args(a)
    if a.name == 'diff': return diff(*a.more, a.top)
    import perf; g = ghost.Ghost(game.pid(a.name)); clock = Clock(g); pause = lambda ms: perf.Meter.limit(types.SimpleNamespace(g=g), ms); d = os.path.join(game.WORK, a.name)
    for c in a.more: g.run(c)
    pause(0)                                                                  # as in perf.py: no rest between the frames, or the card would save power
    try: time.sleep(a.wait); runs = clock.run(a.times)
    finally: pause(14)
    log = os.path.join(d, 'logs', 'system.log'); card = re.findall(r'DX11 adapter\W+(.*?)\s*\n', open(log, encoding='utf-8', errors='replace').read()) if os.path.exists(log) else []
    r = summary(runs, Names(clock, folders(a.name), os.path.join(d, 'shadercache', 'dx11_win32', 'ps_5_0')), name=a.name, card=card[-1] if card else '', commands=a.more)
    if a.save: json.dump(r, open(a.save, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    show(r, a.top, a.all)


if __name__ == '__main__': main()
