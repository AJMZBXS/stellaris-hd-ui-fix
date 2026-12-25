# -*- coding: utf-8 -*-
"""A test game on another graphics card of this computer. No setting of Windows is changed, only this one game is told which card to use.
  python tools/test/gpu.py                              the cards, in the order in which Windows offers them (a game takes the first)
  python tools/test/gpu.py amd NAME [--dll] [...]       like "game.py start NAME ...", on the card of this maker: amd, nvidia, intel
Everything else (do, stop ...) goes through game.py as usual. Which card it was: "DX11 adapter" in build/test/NAME/logs/system.log, printed after the start.

The game asks for a DX11 device on "the default card" (141EB4E83) and ignores "adapter" in settings.txt, which only its DX9 renderer reads. So the call is
redirected while the game is still held at its entry point: look up the card by its number (LUID), then go on to the real function."""
import ctypes as C, os, re, struct, sys, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import game, ghost

MAKERS = {'amd': 0x1002, 'nvidia': 0x10DE, 'intel': 0x8086}
guid = lambda s: uuid.UUID(s).bytes_le
FACTORY1, FACTORY4, ADAPTER1 = guid('770aae78-f26f-4dba-a829-253c83d1b387'), guid('1bc6ea02-ef36-464f-bf0c-21ca39e5168a'), guid('29038f61-3839-4626-91fd-086879011a05')


def cards():
    """[(maker, name, LUID, MB of its own memory, number of screens)]"""
    class Desc(C.Structure): _fields_ = [('name', C.c_wchar * 128), ('id', C.c_uint * 4), ('own', C.c_size_t), ('sys', C.c_size_t), ('shared', C.c_size_t), ('luid', C.c_ubyte * 8), ('flags', C.c_uint)]
    def call(o, i, *a): return C.WINFUNCTYPE(C.c_long, C.c_void_p, *[type(x) for x in a])(C.cast(C.cast(o, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))[i])(o, *a)
    f = C.c_void_p(); r = []; ptr = lambda x: C.cast(C.byref(x), C.c_void_p)
    if C.WinDLL('dxgi').CreateDXGIFactory1(FACTORY1, C.byref(f)): raise SystemExit('Windows does not list its graphics cards')
    while True:
        a, d, n = C.c_void_p(), Desc(), 0
        if call(f, 12, C.c_uint(len(r)), ptr(a)): return r                # EnumAdapters1
        call(a, 10, ptr(d))                                               # GetDesc1
        while not call(a, 7, C.c_uint(n), ptr(C.c_void_p())): n += 1      # EnumOutputs
        r.append((d.id[0], d.name, bytes(d.luid), d.own >> 20, n))


def redirect(s, luid):
    """s = a game that has not run yet: D3D11CreateDevice(card, 0 = "as the card says", the rest unchanged)"""
    imp = ghost.imports(); m = ghost.k.VirtualAllocEx(s.h, None, 0x1000, 0x3000, 0x40); slot = lambda n: s.base + imp[n]; code = b''; D = 0x800      # data: two real functions, factory, card, LUID, two ids
    s.write(m + D, s.read(slot('CreateDXGIFactory1'), 8) + s.read(slot('D3D11CreateDevice'), 8) + bytes(16) + luid + FACTORY4 + ADAPTER1)
    for op, at in ((b'\x48\x83\xEC\x58\x4C\x89\x44\x24\x30\x4C\x89\x4C\x24\x38', None),      # sub rsp, 58h; keep r8, r9
                   (b'\x48\x8D\x0D', 40), (b'\x48\x8D\x15', 16), (b'\xFF\x15', 0),           # CreateDXGIFactory1(FACTORY4, &factory)
                   (b'\x48\x8B\x0D', 16), (b'\x48\x8B\x15', 32), (b'\x4C\x8D\x05', 56), (b'\x4C\x8D\x0D', 24),
                   (b'\x48\x8B\x01\xFF\x90\xD0\0\0\0', None),                                # factory->EnumAdapterByLuid(LUID, ADAPTER1, &card)
                   (b'\x4C\x8B\x44\x24\x30\x4C\x8B\x4C\x24\x38\x48\x83\xC4\x58', None),
                   (b'\x48\x8B\x0D', 24), (b'\x31\xD2', None), (b'\xFF\x25', 8)):            # card, 0, and on to the real function
        code += op if at is None else op + struct.pack('<i', D + at - (len(code) + len(op) + 4))
    s.write(m, code); s.write(slot('D3D11CreateDevice'), struct.pack('<Q', m), True)


def main(maker, name, *more):
    c = [x for x in cards() if x[0] == MAKERS[maker]]
    if not c: raise SystemExit('no card of this maker')
    was = ghost.Ghost.install
    def install(s): was(s); redirect(s, c[0][2])                          # launch() calls it while the game waits at its entry point
    ghost.Ghost.install = install; sys.argv = ['game.py', 'start', name, *more]
    ap = game.argparse.ArgumentParser(); ap.add_argument('c'); ap.add_argument('name'); ap.add_argument('--dll', nargs='?', const='build/native', default=''); ap.add_argument('--wait', type=int, default=300); ap.add_argument('--arg', action='append', default=[])
    for o in ('--menu', '--clash', '--normal'): ap.add_argument(o, action='store_true')
    try: game.start(ap.parse_args())
    finally:
        log = os.path.join(game.WORK, name, 'logs', 'system.log')
        if os.path.exists(log): print('\n'.join(re.findall(r'DX11 (?:adapter|driver).*', open(log, encoding='utf-8', errors='replace').read())))


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] in MAKERS: main(*sys.argv[1:])
    elif len(sys.argv) > 1: raise SystemExit(__doc__)
    else:
        for i, (v, n, l, mb, screens) in enumerate(cards()): print('%d  %-8s %-36s %6d MB, %d screens' % (i, next((k for k, x in MAKERS.items() if x == v), '%04X' % v), n, mb, screens))
