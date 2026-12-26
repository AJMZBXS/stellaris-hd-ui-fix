# -*- coding: utf-8 -*-
"""深蓝界面（! Dark Blue UI Remake，创意工坊 2411818376）的文字，build.py 用。

它把几乎所有字体重新定义了一遍：中文的标题和剧情文字换成思源宋体，正文还是原版的字体，但都不经过我们的图集。它的文件名以“伞”开头，排在
zz_hd_ui_text.gfx 后面，启动器里怎么排都是它生效。所以照它的定义另写一份，放在它后面读：样子不变，只补上图集。

没装它的人不能看到它的样子，而引擎没有“装了某个模组才生效”的写法，只好借它的一个文件当开关。引擎按文件名的字节顺序读，每种语言取第一个匹配的块：
  FIRST    基础块，和两边写法一样的语言块。排在它所有的字体文件后面
  SWITCH   原来的语言块（原版和 UIOD 的样子）。它也有一个同名文件，模组列表里它在我们下面，就会顶掉这一个
  LAST     它的语言块。没装它时，SWITCH 里的先匹配，这里的不生效，图集也不载入
它在 SWITCH 里只有一张图的定义，没有界面用到。所以它排在我们上面、被我们顶掉时也没有坏处，只是文字还是原来的样子。
它更新以后重新生成即可。哪天它没有这个文件了，会打印出来，另挑一个就行：里面只有图、没有界面用到、名字排在它的字体文件后面。"""
import glob
import os
import re

import numpy as np

import hdfont
import hdgui
import hdlang

ID, ZH, MAIN = '2411818376', 'l_simp_chinese', 'zz_hd_ui_text.gfx'
FIRST, SWITCH, LAST = '伞MUI_fonts_zz_hd.gfx', '伞MUI_megastructure_view.gfx', '伞MUI_zz_hd.gfx'
NOTE = {FIRST: 'These fonts are defined once more here, after the files of Dark Blue UI Remake, to give them HD pages.',
        SWITCH: 'With Dark Blue UI Remake below this mod, its file of the same name replaces this one, and the fonts of the next file are used.',
        LAST: 'The fonts of Dark Blue UI Remake with HD pages. Without that mod the file before this one comes first and nothing here is used.'}

# 它的字体文件 -> 图集名。三个都是思源宋体，只是改了文件名。另外两个是商业字体，不能画，也用不着：MUI_bold.ttf 只用在星图地名上，那里本来就不做图集；MUI_brush.ttf 没有界面用到
SERIF = {'MUI_classic.ttf': 'serif_heavy', 'MUI_classic_title.ttf': 'serif_bold', 'MUI_normal_serif.otf': 'serif_medium'}
# 大多数人不用深蓝界面，图集要小。只收游戏和它自己的中文里用到的字，起名用字（names.txt）和常用的标点、符号、希腊字母等（hdlang.BASE）只存大图，其余由引擎现画。拿 136 个带中文的模组试过，每一万个字里只有两个汉字不在其中。
# 五份一共 184 MB，压缩后 78 MB。标题的 22、28 px 也只存大图的话能省 70 MB，但是细横笔画会发软，没有这样做


def bold(path, z):
    """笔画加粗量，标准同 build.py 的 bold：和 Windows 画的一样重。两个 .ttf 不加粗正好（重 0.4%），.otf 照这样加，14、18 px 重 2%"""
    return 0.0 if path.lower().endswith('.ttf') else float(np.interp(z, (14, 18), (.08, .05)))


def plain(b):
    """去掉注释和空白，用来比较两个块"""
    return ' '.join(re.sub(r'#[^\n]*', '', b).split())


def add(a, texts, jobs, ttf, fdir, line):
    """a = build.py 的参数。把 texts[MAIN] 里它也定义了的字体挪进三个新文件，图集登记到 jobs。ttf(语言, 块) = build.py 给原版字体配图集的函数，line(字体, None) = 英文的行高。
    没装它、或者它换了文件，就什么也不改，返回 False；有字体文件不认识，也返回 False"""
    import build
    val, d = build.val, os.path.join(a.workshop, ID)
    if not os.path.isdir(d):
        print('  没找到，跳过：' + d)
        return False
    read = lambda f: open(f, encoding='utf-8-sig', errors='ignore').read()
    find = lambda *p: {os.path.relpath(f, os.path.join(*p[:2])).replace(os.sep, '/'): f for f in glob.glob(os.path.join(*p[:2], '**', p[2]), recursive=True)}      # 相对路径 -> 文件

    # 它的定义，照引擎的规则：基础块后读的生效，以前的语言块都不算；同一种语言取第一个
    base2, over2, last = {}, {}, ''
    for f, path in sorted(find(d, 'interface', '*.gfx').items()):
        b, o = build.definitions(path)
        base2.update(b)
        over2.update({n: {} for n in b})
        last = f if b or o else last
        for n in set(o) & set(over2):
            for lang, t in o[n]:
                over2[n].setdefault(lang, t)
    if not last < FIRST < SWITCH < LAST or not os.path.exists(os.path.join(d, 'interface', SWITCH)):
        print('  深蓝界面换了文件，它的文字先不管：要有 %s，并且排在 %s 后面，见 hddark.py' % (SWITCH, last))
        return False
    # TTF 名 -> 文件。和字体定义相反，同名的先读到的生效，它的 MUI_fonts.asset 排在原版的 fonts.asset 前面。files 只留归它的，有几个顶掉了原版的
    files = {}
    for f, path in sorted({**find(a.game, 'fonts', '*.asset'), **find(d, 'fonts', '*.asset')}.items()):
        for n, p in re.findall(r'(?s)font\s*=\s*\{\s*name\s*=\s*"([^"]+)".*?file\s*=\s*"([^"]+)"', re.sub(r'#[^\n]*', '', read(path))):
            files.setdefault(n, p if path.startswith(d) else None)
    files = {n: p for n, p in files.items() if p}

    # 字
    usage = hdlang.usage(a.game, ZH)
    code = lambda s: {ord(c) for c in s if ' ' <= c < '\ud800' or '\uf900' <= c < '\U00010000'}
    chars = code(usage) | set(range(0x20, 0x7F)).union(*(code(read(f)) for f in find(d, 'localisation', '*l_simp_chinese*.yml').values()))
    names = code(read(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'names.txt'))) | {c for x, y in hdlang.BASE for c in range(x, y + 1)}
    rank = {ord(c): -1 if c.isascii() else i for i, (c, _) in enumerate(usage.most_common())}

    lost = set()

    def paged(lang, b):
        """语言块补上图集。原版的字体和不用深蓝界面时共用一份，没有这个字号就多做一份（俄语、波兰语的 19 px）"""
        f, z = val(b, 'ttf_font'), int(val(b, 'ttf_size') or 99)
        if f not in files:
            name = ttf(lang, b)
        elif lang == ZH and ZH in a.lang and z < 40 and os.path.basename(files[f]) in SERIF:
            name, path = '%s_%d' % (SERIF[os.path.basename(files[f])], z), os.path.join(d, files[f])
            if not hdfont.Font(path).free():
                raise SystemExit('%s 不是开源字体了，不能画，见 hddark.py 的 SERIF' % path)
            jobs[name] = ('ttf', path, z, chars, fdir, name, bold(path, z), rank, names)
        else:
            name = None
            if lang == ZH and ZH in a.lang and z < 40:
                lost.add(files[f])
        return re.sub(r'(?m)^\s*ttf_size\s*=\s*"\d+"', lambda m: '%s\n\t\tfontfiles = { @%s@ }' % (m[0], name), b) if name else b

    # 我们的定义：读一遍，把要挪的从原来的文件里取走
    base, over, cuts, src, before = {}, {}, [], texts[MAIN], set(jobs)
    for s, e in build.blocks(src, 'bitmapfont'):
        base[val(src[s:e], 'name')] = src[s:e]
        cuts.append((s, e))
    for s, e in build.blocks(src, 'bitmapfont_override'):
        over.setdefault(val(src[s:e], 'name'), {})[re.search(r'"(l_\w+)"', src[s:e])[1]] = src[s:e]
        cuts.append((s, e))
    bare = lambda n: {k: re.sub(r'\n\s*fontfiles = \{ @\w+@ \}', '', t) for k, t in over[n].items()}
    # 输入框的（hdgui.FONT）：中文换了 TTF，行高不同，位置照它的重算
    for n in [n for n in base if n.startswith(hdgui.FONT)]:
        m = n[len(hdgui.FONT):]
        t = over2.get(m, bare(m)).get(ZH, '')
        if val(t, 'ttf_font') in files:
            tall = hdfont.Font(os.path.join(d, files[val(t, 'ttf_font')])).metrics(int(val(t, 'ttf_size')))[0]
            over2[n] = {**bare(n), **dict(hdgui.fonts([m], base, {m: [(ZH, t)]}, lambda _, lang: tall if lang else line(m, None))[1][n])}
    # 它没有定义、但用了它换掉的 TTF 的，也要挪（UIOD 的 large_title_font_20）
    move = [n for n in base if n in over2 or val(over.get(n, {}).get(ZH, ''), 'ttf_font') in files]
    for s, e in sorted(cuts, reverse=True):
        if val(src[s:e], 'name') in move:
            src = src[:s] + src[e:].lstrip('\n')
    texts[MAIN] = re.sub(r'\n*bitmapfonts = \{\s*\}\n', '', src)

    out = {FIRST: [], SWITCH: [], LAST: []}
    for n in move:
        new = {k: paged(k, t) for k, t in over2.get(n, bare(n)).items() if k in over[n]}          # 原来没有的语言不能写：没装它时会变成它的样子
        same = [k for k in new if plain(new[k]) == plain(over[n][k])]
        out[FIRST] += [base[n]] + [over[n][k] for k in same]
        out[SWITCH] += [t for k, t in over[n].items() if k not in same]
        out[LAST] += [t for k, t in new.items() if k not in same]
    for f, q in out.items():
        texts[f] = '# HD UI Fix. %s\nbitmapfonts = {\n%s}\n' % (NOTE[f], ''.join('\t%s\n' % t.strip().replace('\r\n', '\n') for t in q))
    skin = lambda b: plain(re.sub(r'(?m)^\s*(?:path\s*=.*|fontfiles\s*=\s*\{[^}]*\})', '', b))
    odd = [n for n in move if n in base2 and skin(base2[n]) != skin(base[n])]
    print('  深蓝界面：%d 个字体，另外的图集：%s%s' % (len(move), ' '.join(sorted(set(jobs) - before)) or '没有', '。基础块和原来的不同，要看一下：' + ' '.join(odd) if odd else ''))
    if lost:
        print('  深蓝界面用了没见过的字体文件，用它的文字没有图集，会糊：%s。查过许可证，加进 hddark.py 的 SERIF' % ' '.join(sorted(lost)))
    return not lost
