"""Drive a background test instance of the game: private cursor / focus for that process only, posted input, window capture.
usually called through game.py; directly: ghost.py PID "click:x,y;rclick:x,y;move:x,y;key:27;keys:17+70;text:abc;uni:22826,38451;wheel:x,y,n;wait:500;shot:path[,x,y,w,h]"
Instead of x,y also @planet, @planet2, @fleet, @ship, @starbase: the entries of the outliner on the right, wherever the save and the other mods put them (layout.py finds them), if they are in sight. """
import ctypes as C, ctypes.wintypes as W, struct, subprocess, sys, os, re, time, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from img import save
k = C.WinDLL('kernel32', use_last_error=True); u = C.WinDLL('user32', use_last_error=True); g = C.WinDLL('gdi32')
P = C.c_void_p
k.OpenProcess.restype = P; k.VirtualAllocEx.restype = P
k.VirtualAllocEx.argtypes = [P, P, C.c_size_t, W.DWORD, W.DWORD]
k.WriteProcessMemory.argtypes = [P, P, P, C.c_size_t, P]; k.ReadProcessMemory.argtypes = [P, P, P, C.c_size_t, P]
k.VirtualProtectEx.argtypes = [P, P, C.c_size_t, W.DWORD, P]
k.K32EnumProcessModulesEx.argtypes = [P, P, W.DWORD, P, W.DWORD]; k.GetExitCodeProcess.argtypes = [P, P]; k.GetProcessTimes.argtypes = [P] * 5
for n in ('ResumeThread', 'SuspendThread'): getattr(k, n).argtypes = [P]
k.GetThreadContext.argtypes = k.SetThreadContext.argtypes = [P, P]
u.PostMessageW.argtypes = [P, W.UINT, C.c_size_t, C.c_ssize_t]; u.SendMessageTimeoutW.argtypes = [P, W.UINT, C.c_size_t, C.c_ssize_t, W.UINT, W.UINT, P]
u.GetWindowThreadProcessId.argtypes = [P, P]; u.IsWindowVisible.argtypes = [P]; u.GetClientRect.argtypes = [P, P]; u.ClientToScreen.argtypes = [P, P]
u.GetDC.argtypes = [P]; u.GetDC.restype = P; u.ReleaseDC.argtypes = [P, P]; u.PrintWindow.argtypes = [P, P, W.UINT]
u.SetProcessDpiAwarenessContext.argtypes = [P]; u.SetProcessDpiAwarenessContext(P(-4))
g.CreateCompatibleDC.argtypes = [P]; g.CreateCompatibleDC.restype = P; g.SelectObject.argtypes = [P, P]; g.SelectObject.restype = P
g.CreateDIBSection.argtypes = [P, P, W.UINT, P, P, W.DWORD]; g.CreateDIBSection.restype = P; g.DeleteObject.argtypes = [P]; g.DeleteDC.argtypes = [P]
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); EXE = os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris') + '/stellaris.exe'


def imports():
    """name -> IAT RVA, from the file on disk"""
    d = open(EXE, 'rb').read(); pe = struct.unpack_from('<I', d, 0x3C)[0]; ns = struct.unpack_from('<H', d, pe + 6)[0]; oh = struct.unpack_from('<H', d, pe + 20)[0]
    secs = [struct.unpack_from('<IIII', d, pe + 24 + oh + 40 * i + 8) for i in range(ns)]
    def off(r):
        for vs, va, rs, rp in secs:
            if va <= r < va + max(vs, rs): return rp + r - va
    o = off(struct.unpack_from('<I', d, pe + 24 + 112 + 8)[0]); out = {}
    while True:
        ilt, _, _, nm, iat = struct.unpack_from('<IIIII', d, o); o += 20
        if not nm: return out
        q = off(ilt or iat); i = 0
        while True:
            v = struct.unpack_from('<Q', d, q + 8 * i)[0]
            if not v: break
            if not v >> 63:
                a = off(v & 0x7FFFFFFF) + 2; out[d[a:d.index(b'\0', a)].decode('latin1')] = iat + 8 * i
            i += 1


u.GetClassNameW.argtypes = [P, C.c_wchar_p, C.c_int]; u.SetWindowPlacement.argtypes = [P, P]; u.GetWindowPlacement.argtypes = [P, P]; u.IsIconic.argtypes = [P]; u.GetWindowRect.argtypes = [P, P]
u.SetWindowPos.argtypes = [P, P, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT]


def aside(): return u.GetSystemMetrics(76) + u.GetSystemMetrics(78) + 200      # right of all screens


def park(h):
    """move a test window off-screen without activating it (it keeps rendering, the desktop stays free)"""
    class WP(C.Structure): _fields_ = [('n', W.UINT), ('f', W.UINT), ('show', W.UINT), ('mi', W.POINT), ('ma', W.POINT), ('r', W.RECT)]
    w = WP(); w.n = C.sizeof(w); u.GetWindowPlacement(h, C.byref(w)); r = w.r; X = aside()
    if u.IsIconic(h):
        W_, H_ = r.right - r.left, r.bottom - r.top; w.r = W.RECT(X, 50, X + W_, 50 + H_); w.show = 4; w.f = 0; u.SetWindowPlacement(h, C.byref(w))
    q = W.RECT(); u.GetWindowRect(h, C.byref(q))
    if q.left < X - 50: u.SetWindowPos(h, P(1), X, 50, 0, 0, 0x1 | 0x10)      # NOSIZE | NOACTIVATE, bottom of the z-order


def ours(pid):
    """is this process one of the test games? Windows gives old numbers to other programs, even to the player's own game"""
    h = k.OpenProcess(0x1000, False, pid); b = C.create_unicode_buffer(1024); n = W.DWORD(1024); real = lambda p: os.path.normcase(os.path.realpath(p))      # Windows names the real folder, also when the project is reached through a junction
    if h: k.QueryFullProcessImageNameW(P(h), 0, b, C.byref(n)); k.CloseHandle(P(h))
    return bool(b.value) and real(b.value).startswith(real(os.path.join(ROOT, 'build', 'test', 'run')))


class Ghost:
    def __init__(s, pid):
        if not ours(pid): raise OSError('process %d is no test game' % pid)
        s.pid = pid; s.h = k.OpenProcess(0x1F0FFF, False, pid)
        if not s.h: raise OSError('cannot open process')
        m = (P * 1)(); n = W.DWORD(); k.K32EnumProcessModulesEx(s.h, m, C.sizeof(m), C.byref(n), 3); s.base = m[0]
        s.hwnd = s.find(); s.hwnd and park(s.hwnd); st = os.path.join(ROOT, 'build', 'test', 'ghost_%d.json' % pid)
        j = json.load(open(st)) if os.path.exists(st) else {}
        if j: s.mem = j['mem']
        elif s.hwnd: s.install()
        if s.hwnd and not j.get('cap'): s.focus(); s.throttle(); j = {'mem': s.mem, 'cap': 1}; json.dump(j, open(st, 'w'))

    @classmethod
    def launch(cls, cmd, cwd, env, before=None):
        """Start the game without a trace on the desktop: it is held at its entry point until the calls that create, place and activate windows
        are redirected. So its window is born off-screen, has no taskbar button and never takes the focus."""
        import _winapi, subprocess
        hp, ht, pid, _ = _winapi.CreateProcess(None, cmd, None, None, False, 0x4 | 0x8 | 0x200 | 0x4000, env, cwd, subprocess.STARTUPINFO())      # suspended, no console, own group, below normal priority: the player may be playing
        try:
            s = cls.__new__(cls); s.pid = pid; s.h = hp; s.hwnd = None; info = (C.c_uint64 * 6)(); C.WinDLL('ntdll').NtQueryInformationProcess(P(hp), 0, info, 48, None); s.base = s.q(info[1] + 0x10)
            pe = struct.unpack('<I', s.read(s.base + 0x3C, 4))[0]; entry = s.base + struct.unpack('<I', s.read(s.base + pe + 40, 4))[0]; was = s.read(entry, 2)
            if before: before(s)                                 # nothing has run yet, no library is loaded
            s.write(entry, b'\xEB\xFE', True); k.ResumeThread(ht); buf = C.create_string_buffer(1232 + 16); a = C.addressof(buf) + 15 & ~15; t0 = time.time()      # "jump to itself", once all libraries are loaded
            while True:
                time.sleep(.01); k.SuspendThread(ht); C.c_uint32.from_address(a + 0x30).value = 0x100001; k.GetThreadContext(ht, a)
                if C.c_uint64.from_address(a + 0xF8).value == entry: break
                if time.time() - t0 > 20: k.TerminateProcess(P(hp), 1); raise SystemExit('the game did not reach its entry point')
                k.ResumeThread(ht)
            s.install(); s.write(entry, was, True); C.c_uint64.from_address(a + 0xF8).value = s.alone(entry); k.SetThreadContext(ht, a)
            json.dump({'mem': s.mem}, open(os.path.join(ROOT, 'build', 'test', 'ghost_%d.json' % pid), 'w')); k.ResumeThread(ht); return s
        except BaseException: k.TerminateProcess(P(hp), 1); raise            # nobody could stop it later: its number is not written down yet

    def alone(s, entry):
        """The first thing the game does is to ask Windows to keep hooks of other programs out of it: MSI Afterburner and the like would write their numbers over the pictures. Returns where this begins."""
        m = k.VirtualAllocEx(s.h, None, 0x1000, 0x3000, 0x40); D = m + 0x80; c = b'\x51\x52\x41\x50\x41\x51\x48\x83\xEC\x28\xB9\6\0\0\0\x41\xB8\4\0\0\0'      # push rcx, rdx, r8, r9; sub rsp, 28h; ecx = 6, r8d = 4
        for op, at, more in ((b'\x48\x8D\x15', D + 16, b''), (b'\xFF\x15', D, b'\x48\x83\xC4\x28\x41\x59\x41\x58\x5A\x59'), (b'\xFF\x25', D + 8, b'')):      # rdx = flags; SetProcessMitigationPolicy(no extension points); everything back; jmp entry
            c += op + struct.pack('<i', at - (m + len(c) + len(op) + 4)) + more
        s.write(m, c); s.write(D, struct.pack('<QQI', C.cast(k.SetProcessMitigationPolicy, P).value, entry, 1)); return m

    def alive(s): c = W.DWORD(); return bool(k.GetExitCodeProcess(P(s.h), C.byref(c))) and c.value == 259

    def read(s, a, n):
        b = C.create_string_buffer(n)
        if not k.ReadProcessMemory(s.h, P(a), b, n, None): raise OSError('read %x' % a)
        return b.raw

    def q(s, a): return struct.unpack('<Q', s.read(a, 8))[0]

    def at(s, name):
        """a named place in pixels, looked up once for every game and scale"""
        t = (C.c_uint64 * 4)(); a = C.addressof(t); k.GetProcessTimes(s.h, a, a + 8, a + 16, a + 24); d = os.path.join(ROOT, 'build', 'test', 'places'); os.makedirs(d, exist_ok=True)
        f = os.path.join(d, '%d_%d_%.3f.json' % (s.pid, t[0], struct.unpack('<f', s.read(s.q(s.base + 0x339B510) + 0x8C, 4))[0]))
        if not os.path.exists(f): subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'test', 'layout.py'), '-where', str(s.pid), f], check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        w, n = re.match(r'([a-z]+)(\d*)$', name).groups(); r = json.load(open(f))[w]
        if len(r) < int(n or 1): raise LookupError('no @%s: %d of them are in sight in the outliner' % (name, len(r)))
        return r[int(n or 1) - 1]

    def write(s, a, b, code=False):
        old = W.DWORD()
        if code: k.VirtualProtectEx(s.h, P(a), len(b), 0x40, C.byref(old))
        ok = k.WriteProcessMemory(s.h, P(a), b, len(b), None)
        if code: k.VirtualProtectEx(s.h, P(a), len(b), old.value, C.byref(old))
        if not ok: raise OSError('write %x' % a)

    def find(s):
        best = [0, None]
        @C.WINFUNCTYPE(W.BOOL, P, P)
        def cb(h, l):
            p = W.DWORD(); u.GetWindowThreadProcessId(h, C.byref(p))
            if p.value == s.pid and u.IsWindowVisible(h):
                r = W.RECT(); u.GetClientRect(h, C.byref(r)); c = C.create_unicode_buffer(64); u.GetClassNameW(h, c, 64); a = r.right * r.bottom + (1 if c.value == 'SDL_app' else 0)
                if a > best[0]: best[:] = [a, h]
            return True
        u.EnumWindows(cb, None); return best[1]

    def install(s):
        s.mem = k.VirtualAllocEx(s.h, None, 0x1000, 0x3000, 0x40); D = 0x800      # data: +0 pos, +8 hwnd, +0x100 key table
        def rip(code_off, ins_len, target): return struct.pack('<i', target - (code_off + ins_len))
        code = bytearray(0x800); at = {}; o = 0
        def put(name, b):
            nonlocal o; at[name] = o; code[o:o + len(b)] = b; o += (len(b) + 15) & ~15
        put('pos', b'\x48\x8B\x05' + rip(o, 7, D) + b'\x48\x89\x01\xB8\x01\0\0\0\xC3')
        put('one', b'\xB8\x01\0\0\0\xC3')
        put('win', b'\x48\x8B\x05' + rip(o, 7, D + 8) + b'\xC3')
        put('key', b'\x0F\xB6\xC1\x48\x8D\x15' + rip(o + 3, 7, D + 0x100) + b'\x0F\xB6\x04\x10\xC1\xE0\x0F\xC3')
        put('zero', b'\x31\xC0\xC3'); X = struct.pack('<i', aside()); real = lambda c, i: c + b'\xFF\x25' + rip(o + len(c), 6, D + 0x40 + 8 * i)      # ... then on to the real function
        for i, n in enumerate(('CreateWindowExW', 'CreateWindowExA')):      # windows without a parent: off-screen, WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            put(n, real(b'\x48\x83\x7C\x24\x48\x00\x75\x16\xC7\x44\x24\x28' + X + b'\xC7\x44\x24\x30\x32\0\0\0\x81\xC9\x80\0\0\x08', i))
        put('SetWindowPos', real(b'\x41\xB8' + X + b'\x41\xB9\x32\0\0\0\x83\x4C\x24\x38\x10', 2))      # same place, SWP_NOACTIVATE
        put('ShowWindow', real(b'\x85\xD2\x74\x05\xBA\x08\0\0\0', 3))      # SW_SHOWNA unless it hides
        imp = imports(); window = ('CreateWindowExW', 'CreateWindowExA', 'SetWindowPos', 'ShowWindow')
        # the pointer waits over an empty place of the window: outside of it, it would push the map away
        s.write(s.mem, bytes(code)); s.write(s.mem + D, struct.pack('<iiQ', aside() + 300, 950, s.hwnd or 0)); s.write(s.mem + D + 0x40, b''.join(s.read(s.base + imp[n], 8) for n in window))
        for n, t in dict({n: n for n in window}, SetForegroundWindow='one', SetActiveWindow='one', SetFocus='one', FlashWindowEx='one', ChangeDisplaySettingsExW='zero', GetCursorPos='pos', TrackMouseEvent='one', SetCursorPos='one', ClipCursor='one', GetForegroundWindow='win', GetFocus='win', GetActiveWindow='win', GetAsyncKeyState='key', GetKeyState='key').items():
            s.write(s.base + imp[n], struct.pack('<Q', s.mem + at[t]), True)

    def focus(s):
        """tell the game that its window is the active one"""
        s.write(s.mem + 0x808, struct.pack('<Q', s.hwnd))
        for m, w in ((0x86, 1), (0x6, 1), (0x7, 0)): u.PostMessageW(s.hwnd, m, w, 0)      # NCACTIVATE, ACTIVATE, SETFOCUS -> SDL re-reads focus
        time.sleep(.2)

    def throttle(s, ms=14):
        """frame cap: off-screen windows are not vsynced, so every message poll sleeps a little"""
        imp = imports(); rd = lambda n: struct.unpack('<Q', s.read(s.base + imp[n], 8))[0]
        for i, n in enumerate(q for q in ('PeekMessageW', 'PeekMessageA') if q in imp):
            o = 0x600 + 0x60 * i; D = 0xC00 + 0x20 * i
            c = b'\x51\x52\x41\x50\x41\x51\x48\x83\xEC\x28\xB9' + struct.pack('<I', ms)
            c += b'\xFF\x15' + struct.pack('<i', D - (o + len(c) + 6))
            c += b'\x48\x83\xC4\x28\x41\x59\x41\x58\x5A\x59'
            c += b'\xFF\x25' + struct.pack('<i', D + 8 - (o + len(c) + 6))
            s.write(s.mem + D, struct.pack('<QQ', rd('Sleep'), rd(n))); s.write(s.mem + o, c); s.write(s.base + imp[n], struct.pack('<Q', s.mem + o), True)

    def pos(s, x, y):
        p = W.POINT(x, y); u.ClientToScreen(s.hwnd, C.byref(p)); s.write(s.mem + 0x800, struct.pack('<ii', p.x, p.y))

    def move(s, x, y, btn=0):
        s.pos(x, y); u.PostMessageW(s.hwnd, 0x200, btn, (y << 16) | (x & 0xFFFF))

    def click(s, x, y, right=False, hold=.09):
        vk, dn, up, f = (2, 0x204, 0x205, 2) if right else (1, 0x201, 0x202, 1); l = (y << 16) | x
        s.move(x - 3, y - 1); time.sleep(.05); s.move(x, y); time.sleep(.15)
        s.write(s.mem + 0x900 + vk, b'\1'); u.PostMessageW(s.hwnd, dn, f, l); time.sleep(hold)
        s.write(s.mem + 0x900 + vk, b'\0'); u.PostMessageW(s.hwnd, up, 0, l); time.sleep(.05)

    def drag(s, x0, y0, x1, y1):
        l = lambda x, y: (y << 16) | x
        s.move(x0, y0); time.sleep(.1); s.write(s.mem + 0x901, b'\1'); u.PostMessageW(s.hwnd, 0x201, 1, l(x0, y0)); time.sleep(.05)
        for i in range(1, 11): s.move(x0 + (x1 - x0) * i // 10, y0 + (y1 - y0) * i // 10, 1); time.sleep(.03)
        s.write(s.mem + 0x901, b'\0'); u.PostMessageW(s.hwnd, 0x202, 0, l(x1, y1)); time.sleep(.05)

    def key(s, *vks):
        for v in vks:
            sc = u.MapVirtualKeyW(v, 0); s.write(s.mem + 0x900 + v, b'\1'); u.PostMessageW(s.hwnd, 0x100, v, 1 | sc << 16); time.sleep(.04)
        for v in reversed(vks):
            sc = u.MapVirtualKeyW(v, 0); s.write(s.mem + 0x900 + v, b'\0'); u.PostMessageW(s.hwnd, 0x101, v, (1 | sc << 16 | 0xC0000000) - (1 << 32)); time.sleep(.04)

    def shot(s, path=None, box=None):
        if u.IsIconic(s.hwnd): park(s.hwnd); time.sleep(.6)
        r = W.RECT(); u.GetClientRect(s.hwnd, C.byref(r)); w, h = r.right, r.bottom
        dc = u.GetDC(s.hwnd); m = g.CreateCompatibleDC(dc); bi = struct.pack('<IiiHHIIiiII', 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0); bits = P()
        b = g.CreateDIBSection(dc, bi, 0, C.byref(bits), None, 0); o = g.SelectObject(m, b); u.PrintWindow(s.hwnd, m, 3)
        a = np.frombuffer(C.string_at(bits.value, w * h * 4), np.uint8).reshape(h, w, 4)[..., 2::-1].copy()
        g.SelectObject(m, o); g.DeleteObject(b); g.DeleteDC(m); u.ReleaseDC(s.hwnd, dc)
        if box: a = a[box[1]:box[1] + box[3], box[0]:box[0] + box[2]]
        if path: save(path, a)
        return a

    def run(s, commands):
        G = s
        for c in commands.split(';'):
            n, _, v = c.strip().partition(':'); a = G.at(v[1:]) if v[:1] == '@' and n != 'text' else v.split(',')
            if n == 'click': G.click(int(a[0]), int(a[1]))
            elif n == 'rclick': G.click(int(a[0]), int(a[1]), True)
            elif n == 'drag': G.drag(*map(int, a))
            elif n == 'move': G.move(int(a[0]) - 2, int(a[1])); time.sleep(.05); G.move(int(a[0]), int(a[1]))
            elif n == 'wheel':
                G.move(int(a[0]), int(a[1])); time.sleep(.1); p = W.POINT(int(a[0]), int(a[1])); u.ClientToScreen(G.hwnd, C.byref(p))
                for _ in range(abs(int(a[2]))): u.PostMessageW(G.hwnd, 0x20A, ((120 if int(a[2]) > 0 else -120) & 0xFFFF) << 16, (p.y << 16) | (p.x & 0xFFFF)); time.sleep(.05)
            elif n == 'key': G.key(int(v))
            elif n == 'keys': G.key(*[int(q) for q in v.split('+')])
            elif n == 'text':
                for ch in v: u.PostMessageW(G.hwnd, 0x102, ord(ch), 1); time.sleep(.03)
            elif n == 'uni':
                for ch in a: u.PostMessageW(G.hwnd, 0x102, int(ch), 1); time.sleep(.03)
            elif n == 'wait': time.sleep(int(v) / 1000)
            elif n == 'shot': q = G.shot(a[0], [int(t) for t in a[1:]] or None); print('%s %dx%d mean %.1f' % (a[0], q.shape[1], q.shape[0], q.mean()))
            elif n == 'half': q = G.shot(); save(a[0], q[::2, ::2]); print('%s half mean %.1f' % (a[0], q.mean()))


if __name__ == '__main__': Ghost(int(sys.argv[1])).run(sys.argv[2])
