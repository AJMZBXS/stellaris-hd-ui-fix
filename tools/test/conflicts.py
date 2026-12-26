# -*- coding: utf-8 -*-
"""Which installed mods touch the same things as ours? Reads only, about 20 s for 240 mods.
  python tools/test/conflicts.py [MOD_FOLDER]        our build, default build/mod
Three ways to collide:
  files    the same path: the game takes the file of the mod that is loaded last
  names    a font or a sprite with the same name in a .gfx file: the file whose path sorts last wins, whatever the load order of the mods.
           Fonts of one language (bitmapfont_override) are added to the last bitmapfont of that name, and there the first one that fits wins
  shaders  a mod with its own copy of a shader that draws text or icons: our font pages are not pictures, an old copy shows them as noise
For each mod it says what is lost on which side when ours is loaded first (as the readme asks for) and when it is loaded last."""
import collections, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); GAME = os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris')
SHOP = os.path.join(os.path.dirname(os.path.dirname(GAME)), 'workshop', 'content', '281990'); USER = os.path.expanduser('~/Documents/Paradox Interactive/Stellaris/mod')
NAME = re.compile(r'\b(\w*(?:sprite|bitmapfont|Font)\w*)\s*=\s*\{(?:[^{}]|\{[^{}]*\})*?\bname\s*=\s*"?([^"\s}]+)', re.I)


def text(p):
    b = open(p, 'rb').read()
    try: s = b.decode('utf-8-sig')
    except UnicodeDecodeError: s = b.decode('cp1252', 'replace')
    return re.sub(r'#[^\n]*', '', s)


def files(d):
    r = {}
    for a, _, f in os.walk(d):
        for n in f: p = os.path.join(a, n); r[os.path.relpath(p, d).replace('\\', '/').lower()] = p
    return r


def names(fs):
    """name of a font or sprite -> [(kind, file)] for all .gfx files"""
    r = collections.defaultdict(list)
    for rel, p in fs.items():
        if rel.endswith('.gfx'):
            for k, n in NAME.findall(text(p)): r[n.lower()].append((k.lower(), rel))
    return r


def winner(mine, theirs):
    base = lang = None
    for r, k, who in sorted([(r, k, 'ours') for k, r in mine] + [(r, k, 'theirs') for k, r in theirs]):
        if k == 'bitmapfont_override': lang = lang or who
        else: base, lang = who, None                                      # a new definition starts without the languages of the old one
    return lang or base


def title(d):
    p = os.path.join(d, 'descriptor.mod'); m = re.search(r'(?m)^\s*name\s*=\s*"(.*)"', open(p, encoding='utf-8-sig', errors='replace').read()) if os.path.exists(p) else None
    return m.group(1) if m else os.path.basename(d)


def installed():
    for i in sorted(os.listdir(SHOP)) if os.path.isdir(SHOP) else []: yield i, os.path.join(SHOP, i)
    for i in sorted(os.listdir(USER)) if os.path.isdir(USER) else []:
        if os.path.isdir(os.path.join(USER, i)): yield 'local', os.path.join(USER, i)


def main(ours):
    a = files(ours); an = names(a); shaders = {f for f in a if f.startswith('gfx/fx/')}; stem = {os.path.splitext(f)[0] for f in a if f.startswith('gfx/fonts/')}
    print('ours: %d files, %d names of fonts and sprites, %d shaders' % (len(a), len(an), len(shaders))); quiet = icons = 0
    for ident, d in installed():
        f = files(d); same = sorted(set(a) & set(f) - {'descriptor.mod'}); out = []; g = collections.Counter('/'.join(x.split('/')[:3]) if x.startswith('gfx/interface/') else x for x in same)
        for k, n in sorted(g.items()): out.append(('files    %s' % k) + (' (%d)' % n if n > 1 else ''))
        for x in sorted(f):
            if x.startswith('gfx/fonts/') and os.path.splitext(x)[0] in stem and x not in a: out.append('files    %s (another type of the same font)' % x)
            if x.startswith('gfx/fx/') and x not in a:
                t = text(f[x]); hit = [s for s in shaders if os.path.basename(s) in t.lower()]
                if hit or os.path.basename(x) in ('text.shader', 'mapname.shader', 'pdxgui.shader', 'pdxgui.fxh') or re.search(r'buttonstate|portrait|flag_sprite', x): out.append('shader   %s%s' % (x, ' uses ' + ', '.join(sorted(map(os.path.basename, hit))) if hit else ''))
        b = names(f); wins = collections.defaultdict(list)
        for n in set(an) & set(b):
            if any(r in a for _, r in b[n]): continue                      # the same file: already said
            last = max(b[n], key=lambda x: x[1]); wins[winner(an[n], b[n]), last[0], last[1]].append(n)
        for (w, k, r), n in sorted(wins.items()): out.append('names    %s: %d x %s, %s win: %s' % (r, len(n), k, w, ', '.join(sorted(n)[:6]) + (' ...' if len(n) > 6 else '')))
        if not out: quiet += 1; continue
        print('\n%s  %s' % (ident, title(d))); print('\n'.join('   ' + o for o in out[:40])); len(out) > 40 and print('   ... %d more' % (len(out) - 40))
    print('\n%d mods share nothing with ours' % quiet)


if __name__ == '__main__': sys.stdout.reconfigure(encoding='utf-8'); main(os.path.join(ROOT, sys.argv[1] if len(sys.argv) > 1 else 'build/mod'))      # names of mods may have any letters
