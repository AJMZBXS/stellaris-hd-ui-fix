"""Build src/native/hdui.cpp -> version.dll.   python tools/build_native.py [OUTDIR] [--strict]      (OUTDIR: build/native if left out; --strict: test build that crashes as soon as the game uses memory it has given back)
Needs only the MSVC compiler (no Windows SDK, no C runtime): the import libraries are generated from the names used."""
import glob, os, re, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); SRC = os.path.join(ROOT, 'src', 'native')
LIBS = {'user32': ['wsprintfA', 'wvsprintfA']}       # everything else that win.h declares comes from kernel32

def main(out, strict=False, source=os.path.join(SRC, 'hdui.cpp'), dll='version.dll'):
    vc = sorted(glob.glob(r'C:\Program Files*\Microsoft Visual Studio\*\*\VC\Tools\MSVC\*\bin\Hostx64\x64'))
    if not vc: raise SystemExit('MSVC not found')
    vc = vc[-1]; os.makedirs(out, exist_ok=True); env = dict(os.environ, PATH=vc + os.pathsep + os.environ['PATH'], INCLUDE=os.path.join(vc, r'..\..\..\include'))
    def run(*a):
        r = subprocess.run([os.path.join(vc, a[0] + '.exe'), *a[1:]], cwd=out, env=env, capture_output=True, text=True, errors='replace')
        if r.returncode: raise SystemExit(' '.join(a) + '\n' + r.stdout + r.stderr)
        t = [l for l in r.stdout.splitlines() if 'warning' in l]; t and print('\n'.join(t))
    names = re.findall(r'^IMP .*?$', open(os.path.join(SRC, 'win.h'), encoding='utf-8').read(), re.M); names = [n for l in names for n in re.findall(r'WINAPI (\w+)\(', l)]
    names = [n for n in names if n not in LIBS['user32']]
    for lib, fn in {**LIBS, 'kernel32': names}.items():
        fn = fn + [n for n in LIBS.get(lib, []) if n not in fn]
        open(os.path.join(out, lib + '.def'), 'w').write('LIBRARY %s.dll\nEXPORTS\n' % lib + '\n'.join(fn) + '\n'); run('lib', '/nologo', '/def:%s.def' % lib, '/machine:x64', '/out:%s.lib' % lib)
    run('cl', '/nologo', '/c', '/O2', '/GS-', '/Zl', '/GR-', '/W3', '/utf-8', *(['/DSTRICT'] if strict else []), source, '/Fo%s.obj' % dll[:-4])
    run('link', '/nologo', '/DLL', '/NODEFAULTLIB', '/ENTRY:DllMain', '/OUT:' + dll, dll[:-4] + '.obj', 'kernel32.lib', 'user32.lib')
    print('%s %d bytes' % (dll, os.path.getsize(os.path.join(out, dll))))

if __name__ == '__main__': a = [x for x in sys.argv[1:] if x != '--strict']; main(a[0] if a else os.path.join(ROOT, 'build', 'native'), '--strict' in sys.argv)
