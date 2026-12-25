# -*- coding: utf-8 -*-
"""Which file does every window definition in a running game come from? Mods change a window of the game by defining it again in a file of their own; after a change
of the UI scale each definition must still belong to the same file (hdui.cpp, on_define).
  python tools/test/owners.py A [B]              A, B = profile names; with two games it lists the definitions that belong to different files
  python tools/test/owners.py A --save X.json    keep the list, to be used in the place of A or B later"""
import collections, json, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import game, ghost


def owners(name):
    if name.endswith('.json'): return json.load(open(name, encoding='utf-8'))
    g = ghost.Ghost(game.pid(name)); store = g.q(g.base + 0x339B5A8) + 0x110; todo = [g.q(store + 8)]; r = {}        # a tree over the letters of the names: value, letter, left, right, next letter
    def s(b, o): n, c = struct.unpack_from('<QQ', b, o + 16); return (b[o:o + n] if c < 16 else g.read(struct.unpack_from('<Q', b, o)[0], n)).decode('utf-8', 'replace')
    while todo:
        a = todo.pop()
        if not a: continue
        v, _, x, y, z = struct.unpack('<QQQQQ', g.read(a, 0x28)); todo += [x, y, z]
        if v: b = g.read(v, 0xA0); r[s(b, 0x48).lower()] = s(b, 0x78)
    return r


def main(a, b=None, to=None):
    x = owners(a)
    if to: json.dump(x, open(to, 'w', encoding='utf-8'), ensure_ascii=False); b = None
    if not b: print(len(x), 'definitions;', collections.Counter(x.values()).most_common(8)); return
    y = owners(b); d = [(x.get(k), y.get(k), k) for k in sorted(set(x) | set(y)) if x.get(k) != y.get(k)]; c = collections.defaultdict(list); [c[p, q].append(k) for p, q, k in d]
    print(len(x), len(y), 'definitions,', len(d), 'belong to different files'); [print('%4d  %s | %s  %s' % (len(v), p, q, ', '.join(v[:4]))) for (p, q), v in sorted(c.items(), key=lambda i: -len(i[1]))]


if __name__ == '__main__': main(*sys.argv[1:]) if len(sys.argv) > 1 else print(__doc__)
