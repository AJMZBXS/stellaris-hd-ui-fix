# -*- coding: utf-8 -*-
"""Test games for this project. They run off-screen with their own profile and never touch the player's files.
  python tools/test/game.py profile NAME [--vanilla] [--mod DIR ...] [--size 3840x2160] [--scale 1.8] [--lang l_english]     make or change a profile (mods in load order)
  python tools/test/game.py profile NAME --mod build/mod "@list.txt" --save FILE.sav      also .mod files of the launcher (copied as they are), a text file with one per line, another save
  python tools/test/game.py start NAME [--dll] [--menu]              start it; returns when the newest save (or the main menu) is up
  python tools/test/game.py start NAME --dll build/native_strict     with another build of the DLL (this one: build_native.py build/native_strict --strict, finds memory used after it was given back)
  python tools/test/game.py start NAME --dll --menu --clash          the same with a pretended other DLL that was first: ours has to stay inactive
  python tools/test/game.py start NAME --normal                      with normal priority: loads much faster while other programs keep the computer busy
  python tools/test/game.py start NAME --wait 400                    be patient: many large mods
  python tools/test/game.py start NAME --arg=-opengl                 one more launch option for the game (can be repeated)
  python tools/test/game.py do NAME "click:x,y;key:27;shot:a.png"    mouse, keyboard, pictures (commands: see ghost.py)
  python tools/test/game.py scale NAME 1.6 [2.0 ...]                 store new UI scales one after another, as the settings screen does (needs --dll)
  python tools/test/game.py stop NAME
  python tools/test/game.py free                                     wait until Minecraft has been closed for 3 minutes (start refuses while it runs, so that the two games do not disturb each other)
  python tools/test/game.py guard                                    keep running during a test: as soon as Minecraft is started, all test games are stopped
  python tools/test/game.py clean                                    remove the mirror folders again
Everything lives in build/test. The game finds its data through the working directory and would write console_history.txt,
imgui.ini and our hdui.log there, so it is started from a mirror of the game folder: junctions for the folders, copies of
the few files. run = plain game, run_dll = the same with build/native/version.dll, run_X = with build/X/version.dll."""
import argparse, glob, json, os, re, shutil, struct, subprocess, sys, time, _winapi
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); ROOT = os.path.dirname(os.path.dirname(HERE))
WORK = os.path.join(ROOT, 'build', 'test'); GAME = os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris')
USER = os.path.expanduser('~/Documents/Paradox Interactive/Stellaris')


def patiently(f, *a):
    for i in range(40):                                      # a game that was just closed keeps its files locked for a moment
        try: return f(*a)
        except PermissionError: time.sleep(.5)
    raise SystemExit('still in use, stop the game first: %s' % (a,))


def refresh(src, dst):
    if not (os.path.exists(dst) and os.path.getmtime(dst) == os.path.getmtime(src)): shutil.copy2(src, dst)


def mirror(dll):
    d = os.path.join(WORK, 'run' + ('_dll' if os.path.basename(dll) == 'native' else '_' + os.path.basename(dll) if dll else '')); os.makedirs(d, exist_ok=True)
    for e in os.scandir(GAME):
        p = os.path.join(d, e.name)
        if e.name.lower() == 'crash_reporter': os.path.isjunction(p) and os.rmdir(p)      # without it a crash opens no window on the screen; the game writes its report itself
        elif e.is_dir():
            try: os.path.lexists(p) or _winapi.CreateJunction(e.path, p)
            except FileExistsError: pass                     # several games started at once make the same copy
        elif e.name.lower() not in ('console_history.txt', 'imgui.ini', 'version.dll', 'hdui.log'): patiently(refresh, e.path, p)
    if dll:                                                  # (a second game may use the same copy already)
        new, old = os.path.join(ROOT, dll, 'version.dll'), os.path.join(d, 'version.dll')
        if not os.path.exists(old) or open(new, 'rb').read() != open(old, 'rb').read(): patiently(shutil.copy2, new, d)
    return d


def clean():
    for d in glob.glob(os.path.join(WORK, 'run')) + glob.glob(os.path.join(WORK, 'run_*')):
        if not os.path.isdir(d): continue
        for e in list(os.scandir(d)):                        # junctions first and only with rmdir: a recursive delete would empty the real game folder
            if os.path.isjunction(e.path): os.rmdir(e.path)
            elif e.is_file(): patiently(os.remove, e.path)
            else: print('left alone, not a junction:', e.path)
        os.rmdir(d); print('removed', d)


def profile(a):
    u = os.path.join(WORK, a.name); new = not os.path.isdir(u); os.makedirs(os.path.join(u, 'mod'), exist_ok=True); w, h = a.size.split('x')
    rd = lambda p: open(p, encoding='utf-8').read()
    def wr(p, t): open(os.path.join(u, p), 'w', encoding='utf-8', newline='\n').write(t)
    t = rd(os.path.join(USER, 'settings.txt')); t = re.sub(r'(size=\s*\{\s*x=)\d+(\s*y=)\d+', lambda m: m.group(1) + w + m.group(2) + h, t, count=1)
    for k, v in (('gui_scale', a.scale), ('fullScreen', 'no'), ('borderless', 'no'), ('master_volume', '0.000000'), ('dev_master_volume', '0.000000')): t = re.sub(r'(?m)^(\s*)%s=\S+' % k, lambda m: '%s%s=%s' % (m.group(1), k, v), t)
    if a.lang: t = re.sub(r'(?m)^language=\S+', 'language="%s"' % a.lang, t)
    wr('settings.txt', t); t = rd(os.path.join(USER, 'pdx_settings.txt'))      # this file, not settings.txt, decides the size of the window
    for k, v in (('display_mode', 'windowed'), ('windowed_resolution', '%sx%s' % (w, h))): t = re.sub(r'("%s"=\s*\{\s*value=")[^"]*' % k, lambda m: m.group(1) + v, t)
    if a.lang: t = re.sub(r'("language"=\s*\{\s*value=")[^"]*', lambda m: m.group(1) + a.lang, t)
    wr('pdx_settings.txt', t)
    if new or a.vanilla or a.mod:
        dirs = [] if a.vanilla else a.mod or [os.path.join(ROOT, 'build', 'mod')]; dirs = [x for d in dirs for x in (rd(d[1:]).split('\n') if d[0] == '@' else [d]) if x]
        wr('dlc_load.json', json.dumps({'disabled_dlcs': [], 'enabled_mods': ['mod/test_%d.mod' % i for i in range(len(dirs))]}))
        for i, d in enumerate(dirs):
            if d.endswith('.mod'): shutil.copy2(d, os.path.join(u, 'mod', 'test_%d.mod' % i))
            else: wr('mod/test_%d.mod' % i, 'name="Test %d"\npath="%s"\n' % (i, os.path.abspath(d).replace('\\', '/')))
    if new or a.save:                                        # the player's newest save, as a copy
        s = a.save or max(glob.glob(os.path.join(USER, 'save games', '*', '*.sav')), key=os.path.getmtime); r = os.path.join('save games', os.path.basename(os.path.dirname(os.path.abspath(s))), os.path.basename(s)); os.makedirs(os.path.dirname(os.path.join(u, r)), exist_ok=True); shutil.copy2(s, os.path.join(u, r))
        wr('continue_game.json', json.dumps({'title': r[:-4].replace('\\', '/'), 'desc': '', 'date': ''}))
    print(u, a.size, a.scale)


def pid(name): return int(open(os.path.join(WORK, name, 'pid.txt')).read())


def other_dll(s):
    """a hook as another DLL would set it, at a function that ours changes too (it opens the interface files)"""
    import ghost
    at, was = s.base + 0x1D7B610, bytes.fromhex('48895c2420'); assert s.read(at, 5) == was, 'not the version of the game that hdui.cpp is made for'
    m = next(m for m in (ghost.k.VirtualAllocEx(s.h, ghost.P(s.base - d), 0x1000, 0x3000, 0x40) for d in range(0x100000, 0x7000000, 0x10000)) if m)
    s.write(m, was + b'\xE9' + struct.pack('<i', at - m - 5)); s.write(at, b'\xE9' + struct.pack('<i', m - at - 5), True)


def minecraft():
    """is the game Minecraft running (client or server)? Other programs that only use its files do not count: the main class or the window decides"""
    q = r'''@(Get-CimInstance Win32_Process -Filter "name='java.exe' or name='javaw.exe' or name like 'Minecraft%'" | Where-Object { $_.Name -like 'Minecraft.Windows*' -or
        $_.CommandLine -match '\s(cpw\.mods\.(bootstraplauncher\.BootstrapLauncher|modlauncher\.Launcher)|net\.minecraft\.(client|server|launchwrapper|bundler)\S*|net\.fabricmc\.loader\S*|net\.neoforged\S*(Main|Launcher))(\s|$)|win_args\.txt' -or
        (Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue).MainWindowTitle -match 'Minecraft' }).Count'''
    r = subprocess.run(['powershell', '-NoProfile', '-Command', q], capture_output=True, text=True, creationflags=0x08000000)
    return r.stdout.strip() != '0'


def free(quiet=180):
    since = None
    while since is None or time.time() - since < quiet:
        if minecraft(): since = None
        elif since is None: since = time.time()
        time.sleep(10)
    print('Minecraft has been closed for %d minutes' % (quiet // 60))


def running():
    """names of the profiles whose test game is alive"""
    import ghost
    return [os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(WORK, '*', 'pid.txt')) if (n := open(p).read().strip()).isdigit() and ghost.ours(int(n))]


def stop(name):
    import ghost; n = pid(name)
    if ghost.ours(n): subprocess.run(['taskkill', '/F', '/PID', str(n)])        # an old number may belong to another program by now
    j = os.path.join(WORK, 'ghost_%d.json' % n); os.path.exists(j) and os.remove(j)


def guard():
    while not (minecraft() and (time.sleep(4) or minecraft())): time.sleep(5)      # asked twice: a Java tool that only reads its classes is gone by then
    r = running(); [stop(n) for n in r]; print('Minecraft was started, stopped:', ', '.join(r) or 'nothing was running')


def room():
    """GB of memory that programs can still ask for. A test game takes about 9, with a list of 70 mods about 20; the player's own programs need the rest"""
    import ctypes; s = (ctypes.c_uint64 * 8)(); s[0] = 64; ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)); return min(s[2], s[4]) / 2 ** 30


def start(a):
    import ghost
    if not os.path.exists(os.path.join(WORK, a.name, 'settings.txt')): raise SystemExit('no profile %s: make it first (game.py profile %s)' % (a.name, a.name))
    if a.name in running(): raise SystemExit('%s is still running: game.py stop %s first' % (a.name, a.name))
    if minecraft(): raise SystemExit('Minecraft is running, and the two games would disturb each other: wait for it (game.py free)')
    if room() < 25: raise SystemExit('only %.0f GB of memory are free: stop another test game first' % room())
    d, u = mirror(a.dll), os.path.join(WORK, a.name); env = dict(os.environ, __COMPAT_LAYER='HighDpiAware')      # the exe has no DPI manifest; without this Windows stretches the picture
    p = ghost.Ghost.launch(subprocess.list2cmdline([d + '/stellaris.exe', '-gdpr-compliant', '-userdir=' + u + '\\'] + ([] if a.menu else ['--continuelastsave']) + a.arg), d, env, other_dll if a.clash else None)
    a.normal and ghost.k.SetPriorityClass(ghost.P(p.h), 0x20)
    open(os.path.join(u, 'pid.txt'), 'w').write(str(p.pid)); t0 = time.time(); g = None; last = same = 0; low = a.menu
    while time.time() - t0 < a.wait and p.alive():       # ready = the number of windows under the root view stays the same
        time.sleep(.5)
        if g is None:
            h = p.find()
            if h: ghost.park(h); time.sleep(3); g = ghost.Ghost(p.pid); t1 = time.time()
            continue
        ghost.park(g.hwnd); n = 0
        try:
            v = g.q(g.q(g.base + 0x339B510) + 0x140)
            while v: n += 1; v = g.q(v + 0x78)
        except OSError: continue
        same = same + 1 if n == last else 0; last = n; low = low or n < 100 or time.time() - t1 > a.wait * .27
        if low and same >= 5 and n > (100 if a.menu else 180): print('ready after %.0f s, pid %d' % (time.time() - t0, p.pid)); a.dll and print(open(os.path.join(d, 'hdui.log')).read().strip()); return
    raise SystemExit('not ready after %d s' % a.wait if p.alive() else 'the game has ended')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = ap.add_subparsers(dest='c', required=True)
    q = s.add_parser('profile'); q.add_argument('name'); q.add_argument('--vanilla', action='store_true'); q.add_argument('--mod', nargs='*'); q.add_argument('--lang'); q.add_argument('--size', default='3840x2160'); q.add_argument('--scale', default='1.800000'); q.add_argument('--save')
    q = s.add_parser('start'); q.add_argument('name'); q.add_argument('--dll', nargs='?', const='build/native', default=''); q.add_argument('--menu', action='store_true'); q.add_argument('--clash', action='store_true'); q.add_argument('--normal', action='store_true'); q.add_argument('--arg', action='append', default=[]); q.add_argument('--wait', type=int, default=150)
    q = s.add_parser('do'); q.add_argument('name'); q.add_argument('commands')
    q = s.add_parser('scale'); q.add_argument('name'); q.add_argument('value', type=float, nargs='+')
    q = s.add_parser('stop'); q.add_argument('name'); s.add_parser('clean'); s.add_parser('free'); s.add_parser('guard'); a = ap.parse_args()
    if a.c == 'profile': profile(a)
    elif a.c == 'start': start(a)
    elif a.c == 'stop':
        stop(a.name)
    elif a.c == 'guard': guard()
    elif a.c == 'clean': clean()
    elif a.c == 'free': free()
    else:
        import ghost
        g = ghost.Ghost(pid(a.name))
        if a.c == 'do': g.run(a.commands)
        else:
            for v in a.value: g.write(g.q(g.q(g.base + 0x339B050) + 0x70) + 0x12C, struct.pack('<f', v)); time.sleep(1.2)
