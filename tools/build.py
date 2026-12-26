# -*- coding: utf-8 -*-
"""生成“高清修复 HD UI Fix”模组。用法：
    python tools/build.py [--out build/mod] [--lang l_simp_chinese l_japanese ...] [--game D:/Steam/steamapps/common/Stellaris]
    python tools/build.py --install      测试通过后，把 build/mod 原样复制到 mod/hd_ui_text，启动器用的是那一份。不重新生成，游戏开着时拒绝
英文是位图字体（德、法、西、葡语也用它），直接顶替原版的同名文件，所以其他模组里的英文也会变清楚。正文的两种另存一份，见 OWN。
--lang 是用 TTF 的语言，默认五种都做（中、日、韩、俄、波兰，字符集见 hdlang.py）：引擎现画的字没法顶替，要给字体定义补上图集。定义写在 zz_hd_ui_text.gfx 里：
同名字体后读的生效，文件按名字顺序读，所以它排在原版和界面模组之后，不用覆盖它们的文件，也不挑加载顺序。
FONTS 列出要补的定义来自哪里。深蓝界面的排在我们后面，另有一套办法，见 hddark.py。游戏或这些模组更新后，重新运行即可。"""
import argparse
import collections
import glob
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hdlang

ROOT = os.path.dirname(HERE)
LIVE = os.path.join(ROOT, 'mod', 'hd_ui_text')          # 启动器用的那一份，只有 --install 会动它
REL = 'gfx/fonts/hd_ui_text'
VERSION = '0.6.0'
FONTS = ['{game}/interface/fonts.gfx',
         '{workshop}/1623423360/interface/ui_overhaul_qhd-gfx/ui_overhaul_qhd_fonts.gfx']         # UI Overhaul Dynamic


OWN = 'cg_16b', 'malgun_goth_24'   # 英文正文的两种位图字体。别的模组会替换原版路径上的文件，为的是多加几个字符（巨型结构加了两个），排在我们后面时英文就变回原版的了。
                                  # 所以在自己的目录里也放一份：定义里先写我们的，再写原版路径，我们没有的字符从那里取


def bold(path, z):
    """笔画加粗量（排版单位）：配合 hdfont.py 的平滑与灰度校正，使笔画重量与 Windows 原生渲染一致。Windows 只给 .otf（CFF 轮廓）加粗，.ttf 不加"""
    if path.lower().endswith('.ttf'):
        return 0.0
    x, y = ((20, 22, 28), (.055, .05, .04)) if 'Medium' in path else ((14, 20, 30), (.11, .07, .03) if 'DemiLight' in path else (.15, .10, .04))
    return float(np.interp(z, x, y))


def blocks(text, key):
    """顶层或嵌套的 key = { ... }，返回 (起, 止)"""
    for m in re.finditer(r'(?mi)^[ \t]*' + key + r'\s*=\s*\{', text):
        i, d = m.end(), 1
        while d:
            c = text[i]
            d += (c == '{') - (c == '}')
            i += 1
        yield m.start(), i


val = lambda b, k: (re.search(r'(?m)^\s*%s\s*=\s*"([^"]+)"' % k, b) or [None, None])[1]


def definitions(path):
    """一个 .gfx 里每个字体的基础块和各语言的覆盖块（引擎取第一个匹配的覆盖）"""
    src = open(path, encoding='utf-8-sig', newline='').read()
    base, over = {}, collections.defaultdict(list)
    for s, e in blocks(src, 'bitmapfont'):
        base[val(src[s:e], 'name')] = src[s:e]
    for s, e in blocks(src, 'bitmapfont_override'):
        b = src[s:e]
        for lang in re.findall(r'"(l_\w+)"', b):
            if all(lang != q for q, _ in over[val(b, 'name')]):
                over[val(b, 'name')].append((lang, re.sub(r'(?s)(languages\s*=\s*\{)[^}]*', lambda m: m.group(1) + ' "%s" ' % lang, b)))
    return base, over


def job(a):
    t = time.time()
    import hdfont
    import hdkorean
    import hdlatin
    import hdshape
    r = {'ttf': hdfont.build, 'korean': hdkorean.build, 'latin': hdlatin.build, 'shape': hdshape.rebuild}[a[0]](*a[1:])
    r['s'] = round(time.time() - t, 1)
    return r


def playing():
    """《群星》开着吗？测试用的也算。查不出来就报错，不当成没开"""
    return b'stellaris.exe' in subprocess.run(['tasklist', '/FI', 'IMAGENAME eq stellaris.exe', '/NH'], capture_output=True, check=True, creationflags=0x08000000).stdout.lower()


def number(d):
    """d 里的 descriptor.mod 记着的创意工坊编号。第一次上传后由启动器写进 LIVE，丢了的话再上传就成了另一个新条目"""
    f = os.path.join(d, 'descriptor.mod')
    m = os.path.exists(f) and re.search(r'(?m)^\s*remote_file_id\s*=\s*"(\d+)"', open(f, encoding='utf-8-sig').read())
    return m[1] if m else ''


def install(src):
    """把生成好、测试过的 src 原样复制到 LIVE。不先清空，只动有变化的文件；装完逐个核对，中途断了再运行一次就行"""
    for f, why in (('descriptor.mod', '没有生成完'), ('gfx/interface', '没有高清图标，是加了 --no-icons 生成的')):
        if not os.path.exists(os.path.join(src, f)):
            sys.exit('没有装：%s %s' % (src, why))
    if number(LIVE) and '-partial' in open(os.path.join(src, 'descriptor.mod'), encoding='utf-8').read():      # 有编号的是要上传的那一份
        sys.exit('没有装：%s 只做了一部分语言，或者没找到 UIOD、深蓝界面的字体，不能拿去上传' % src)
    if playing():
        sys.exit('没有装：《群星》开着（测试用的也算），关掉以后再装')
    if number(LIVE) and number(src) != number(LIVE):            # src 是上传之前生成的，把编号补给它
        f = os.path.join(src, 'descriptor.mod')
        t = ''.join(q for q in open(f, encoding='utf-8') if 'remote_file_id' not in q)
        open(f, 'w', encoding='utf-8', newline='').write('%sremote_file_id="%s"\n' % (t, number(LIVE)))
    files = lambda d: {os.path.relpath(os.path.join(r, f), d) for r, _, fs in os.walk(d) for f in fs}
    want = sorted(files(src))
    old = [f for f in files(LIVE) - set(want) if f.split(os.sep)[0] in ('interface', 'gfx', 'licenses')]      # 多出来的，或大小写变了的。别处的文件不动

    def differs(f):
        a, b = os.path.join(src, f), os.path.join(LIVE, f)
        return not os.path.exists(b) or os.path.getsize(a) != os.path.getsize(b) or open(a, 'rb').read() != open(b, 'rb').read()

    def copy(f):
        os.makedirs(os.path.dirname(os.path.join(LIVE, f)), exist_ok=True)
        shutil.copy2(os.path.join(src, f), os.path.join(LIVE, f))
    with ThreadPoolExecutor(16) as ex:
        changed = lambda: [f for f, k in zip(want, ex.map(differs, want)) if k]
        try:
            for f in old:
                os.remove(os.path.join(LIVE, f))
            todo = changed()
            list(ex.map(copy, todo))
            left = changed()
        except OSError as e:
            sys.exit('没有装完：%s\n关掉占用它的程序，再运行一次 --install' % e)
    if left:
        sys.exit('没有装完，%d 个文件和 %s 不一样，再运行一次 --install：%s' % (len(left), src, ' '.join(left[:5])))
    version = re.search(r'(?m)^version="(.*?)"', open(os.path.join(src, 'descriptor.mod'), encoding='utf-8').read())[1]
    print('装好了 v%s：%d 个文件，更新 %d 个，删掉旧的 %d 个，和 %s 逐字节相同' % (version, len(want), len(todo), len(old), src))


def main():
    sys.stdout.reconfigure(errors='replace')             # 输出接到文件时，编码里没有的字写成问号，不要停在半路
    ap = argparse.ArgumentParser()
    ap.add_argument('--game', default=os.environ.get('STELLARIS', 'D:/Steam/steamapps/common/Stellaris'))
    ap.add_argument('--workshop', help='创意工坊目录，默认在游戏旁边找')
    ap.add_argument('--out', default=os.path.join(ROOT, 'build', 'mod'), help='生成到哪里，默认 build/mod')
    ap.add_argument('--install', action='store_true', help='只把 --out 里生成好、测试过的模组原样复制到 mod/hd_ui_text，不重新生成')
    ap.add_argument('--lang', nargs='*', default=list(hdlang.TAG), choices=list(hdlang.TAG))
    ap.add_argument('--no-fonts', action='store_true', help='只更新定义、输入框和着色器，沿用已有图集')
    ap.add_argument('--no-icons', action='store_true', help='不放高清图标和背景（见 hdicons.py、hdscene.py），试别的改动时快一些')
    a = ap.parse_args()
    if os.path.normcase(os.path.abspath(a.out)) == os.path.normcase(LIVE):
        sys.exit('不直接往正在用的模组里生成（会先清空它）。去掉 --out，生成到 build/mod，测试通过后用 --install 装上')
    if a.install:
        return install(a.out)
    a.workshop = a.workshop or os.path.join(a.game, '../../workshop/content/281990')
    t0 = time.time()
    import hddark
    import hdfont
    import hdgui
    import hdkorean
    import hdlatin
    import hdshader
    game = lambda *p: os.path.join(a.game, *p)
    fdir = os.path.join(a.out, REL)
    asset = open(game('fonts/fonts.asset'), encoding='utf-8-sig').read()
    files = {n: game(f) for n, f in re.findall(r'(?s)font\s*=\s*\{\s*name\s*=\s*"([^"]+)".*?file\s*=\s*"([^"]+)"', asset)}

    # 位图字体：图集直接顶替原版文件
    cache = os.path.join(ROOT, 'build', 'cache')
    jobs = {n: ('latin', a.game, n, os.path.join(a.out, 'gfx/fonts'), n, cache) for n in hdlatin.SPEC}
    jobs['hoi_16mbs'] = ('shape', game('gfx/fonts/hoi_16mbs'), game('gfx/fonts/NotoSans-Regular.ttf'), os.path.join(a.out, 'gfx/fonts'),       # 星球下方等处的小号数字（所有语言共用）
                         'hoi_16mbs', (16 * .617, 16 * .645), .45, -.39, (4.07, .86, .18, .26), .714)

    # TTF 字体：给覆盖块补上 fontfiles（页名先用 @图集名@ 代替）
    lean = {}                                                       # 图集名 -> 只收哪些文本里的字（见 hdlang.FEW），None = 全收

    def ttf(lang, b):
        """覆盖块 -> 图集名。返回 None 的由游戏自己画：不做的语言；星图地名，44 到 70 px，本身够大；不是开源的字体。韩文标题的 ONE Mobile Title 也不开源，换一种字体画，见 hdkorean.py"""
        f, z = val(b, 'ttf_font'), int(val(b, 'ttf_size') or 99)
        if lang not in a.lang or not f or z >= 40:
            return None
        font = hdfont.Font(files[f])
        title = font.says(hdkorean.OLD)
        if not title and not font.free():
            return None
        name = '%s_%d%s' % (hdkorean.NAME if title else os.path.splitext(os.path.basename(files[f]))[0].lower().replace('-', '_'), z, hdlang.TAG[lang])
        few = hdlang.FEW.get(val(b, 'name'))
        if lean.get(name, few) != few:                              # 别的字体也用这一份
            few = None
        if name not in jobs or lean[name] != few:
            rank = {ord(c): i for i, (c, _) in enumerate(hdlang.usage(a.game, lang).most_common())}
            rank.update({c: -1 for c in range(0x20, 0x7F)})
            chars = hdlang.charset(a.game, lang, z <= 20 and 'Medium' not in files[f], few)
            rare = () if few else hdlang.rare(lang)
            jobs[name] = ('korean', files[f], game(hdkorean.SOURCE), z, chars, fdir, name, rank, rare, cache) if title else ('ttf', files[f], z, chars, fdir, name, bold(files[f], z), rank, rare)
            lean[name] = few
        return name

    def front(b):
        f = lambda m: '%sfontfiles = { "%s/%s" "gfx/fonts/%s" }' % ((m[1], REL) + (m[2] or m[3],) * 2) if (m[2] or m[3]) in OWN else m[0]
        return re.sub(r'(?m)^([ \t]*)(?:path\s*=\s*"gfx/fonts/(\w+)"|fontfiles\s*=\s*\{\s*"gfx/fonts/(\w+)"\s*\})', f, b)

    def convert(base, over, always=False):
        """字体定义：基础块照抄，做了的语言补上图集。没有任何语言要补的字体不写"""
        out = []
        for n, b in base.items():
            q = [(ttf(lang, o), o) for lang, o in over[n]]
            if always or any(k for k, _ in q):
                out += [front(b)] + [re.sub(r'(?m)^\s*ttf_size\s*=\s*"\d+"', lambda m: '%s\n\t\tfontfiles = { @%s@ }' % (m.group(0), k), o) if k else o for k, o in q]
        return 'bitmapfonts = {\n%s}\n' % ''.join('\t%s\n' % b.strip().replace('\r\n', '\n') for b in out)

    base, over = definitions(game('interface/fonts.gfx'))
    texts = {'load_screen_font.gfx': convert(*definitions(game('interface/load_screen_font.gfx')), True), 'zz_hd_ui_text.gfx': hdgui.GFX}       # 载入画面的字体单独先读，只能覆盖
    done, part = set(), '' if set(a.lang) == set(hdlang.TAG) else '-partial'       # 只做了一部分语言，或缺了某个界面模组的字体：写进版本号，这样的不能拿去发布，--install 也不往要上传的文件夹里装
    for f in FONTS:
        f = f.format(game=a.game, workshop=a.workshop)
        if not os.path.exists(f):
            print('  没找到，跳过：' + f)
            part = '-partial'
            continue
        b, o = definitions(f)
        texts['zz_hd_ui_text.gfx'] += '\n' + convert({n: t for n, t in b.items() if n not in done}, o)
        done |= set(b)

    # 输入框：原版先画进 1 倍贴图再放大，改为直接绘制（见 hdgui.py）
    source = lambda n: (re.search(r'(?m)^\s*(?:path\s*=|fontfiles\s*=\s*\{)\s*"gfx/fonts/(\w+)"', base[n]) or [0, ''])[1]
    bitmap = lambda n: hdlatin.Bitmap(game('gfx/fonts', source(n))).line
    line = lambda n, lang: bitmap(n) if lang is None else next(hdfont.Font(files[val(b, 'ttf_font')]).metrics(int(val(b, 'ttf_size')))[0] for q, b in over[n] if q == lang)
    lh, used, guis, nb = {n: bitmap(n) for n in base if source(n) in hdlatin.SPEC}, set(), {}, 0
    read = lambda f: open(f, encoding='utf-8-sig', errors='surrogateescape', newline='').read()
    for f in glob.glob(game('interface/**/*.gui'), recursive=True):
        t, k = hdgui.patch(read(f), lh, used)
        if k:
            guis[os.path.relpath(f, game('interface'))] = t
            nb += k
    guis['main.gui'], moved = hdgui.topbar(guis.get('main.gui') or read(game('interface/main.gui')))      # 放大时原版顶栏的图标有一截在屏幕外
    if hdgui.KEEP - used:
        sys.exit('这些输入框在原版里找不到了，要重新确认哪些框会被程序隐藏：%s' % ' '.join(sorted(hdgui.KEEP - used)))
    used -= hdgui.KEEP
    texts['zz_hd_ui_text.gfx'] += '\n' + convert(*hdgui.fonts(used, base, over, line), True)
    if a.lang and not hddark.add(a, texts, jobs, ttf, fdir, line):             # 深蓝界面的字体，没装它就跳过
        part = '-partial'

    pages = {}
    if a.no_fonts:
        if not os.path.exists(os.path.join(a.out, 'descriptor.mod')):       # 最后才写。没有它，有的图集可能只写了前几页，下面看不出来
            sys.exit('%s 上一次没有生成完，去掉 --no-fonts 重新生成' % a.out)
        pages = {n: sorted(os.path.splitext(os.path.basename(f))[0] for f in glob.glob(os.path.join(fdir, n + '_?.fnt'))) for n in jobs}
        kind = lambda n: '.dds' if os.path.exists(game('gfx/fonts', n + '.dds')) else '.tga'
        lost = [n for n in jobs if not pages[n] and not os.path.exists(os.path.join(a.out, 'gfx/fonts', n + kind(n)))]      # 换过 --lang，字体清单变了，或位图字体的贴图还是以前的扩展名
        if lost:
            sys.exit('%s 里没有这些图集，去掉 --no-fonts 重新生成：%s' % (a.out, ' '.join(lost)))
    # 写文件。输出目录全部由本脚本生成，先清掉旧文件
    item = number(LIVE) or number(a.out)
    if os.path.exists(os.path.join(a.out, 'descriptor.mod')):       # 最后才写，有它才算生成完，install 靠它判断
        os.remove(os.path.join(a.out, 'descriptor.mod'))

    def clear(*dirs):
        """删掉上一次生成的。有删不掉的就停下，免得旧文件混进要发布的模组"""
        for d in dirs:
            shutil.rmtree(os.path.join(a.out, d), ignore_errors=True)
        left = [os.path.join(r, f) for d in dirs for r, _, fs in os.walk(os.path.join(a.out, d)) for f in fs]
        if left:
            sys.exit('没有生成：%d 个旧文件删不掉，多半是别的程序开着它：%s' % (len(left), left[0]))
    if a.no_fonts:
        clear('interface', 'gfx/FX', 'gfx/interface', 'gfx/portraits', 'licenses')
        for f in os.listdir(fdir):                                  # 已经没有字体用的图集
            if os.path.splitext(f)[0] not in sum(pages.values(), []):
                os.remove(os.path.join(fdir, f))
    else:
        clear('interface', 'gfx', 'licenses')
        with ProcessPoolExecutor(6) as ex:
            slow = [n for n in jobs if jobs[n][0] == 'latin' and not hdlatin.SPEC[n]['src'].endswith('.ttf')]      # 描轮廓的放在主进程，它自己会分给进程池
            wait = {n: ex.submit(job, j) for n, j in jobs.items() if n not in slow}
            for n in slow + list(wait):
                r = job(jobs[n] + (ex,)) if n in slow else wait[n].result()
                pages[n] = r['pages']
                print('  %-28s %4.1fs  %5d 字  %s  %s' % (n, r['s'], r['glyphs'], '  '.join('%s(%d)' % q[1:] for q in r['info']), r.get('note', '')), flush=True)

    os.makedirs(fdir, exist_ok=True)
    for n in OWN:
        for e in ('.dds', '.fnt'):
            shutil.copy2(os.path.join(a.out, 'gfx/fonts', n + e), os.path.join(fdir, n + e))

    def write(f, t):
        f = os.path.join(a.out, f)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        open(f, 'w', encoding='utf-8', errors='surrogateescape', newline='').write(t)
    for g, t in texts.items():
        write('interface/' + g, re.sub(r'@(\w+)@', lambda m: ' '.join('"%s/%s"' % (REL, p) for p in pages[m.group(1)]), t))
    for f, t in guis.items():
        write('interface/' + f, t)
    print('  输入框改为直接绘制：%d 个输入框，字体 %s；顶栏调整：%d 处；共 %d 个 .gui 文件' % (nb, ' '.join(sorted(used)), moved, len(guis)))
    # 图标、边框：给原版精灵着色器接上更锐利的放大方式（见 hdshader.py）
    for n in hdshader.FILES:
        write('gfx/FX/%s.shader' % n, hdshader.patch(open(game('gfx/FX', n + '.shader'), encoding='utf-8-sig', newline='').read()))
    write('gfx/FX/flag_sprite.shader', hdshader.flag(open(game('gfx/FX/flag_sprite.shader'), encoding='utf-8-sig', newline='').read()))
    # 星球窗口的风景、外交窗口的房间：游戏先画在一张 1 倍大小的画布上再拉大。画布改成两倍大，界面里的大小不变（见 hdshader.canvases）
    text = lambda f: open(f, encoding='utf-8-sig', errors='surrogateescape').read()
    size, zoom, layers = hdshader.canvases(text(game('gfx/portraits/portraits/00_portraits_main.txt')))
    write('gfx/portraits/portraits/00_portraits_main_hd.txt', layers)
    theirs = os.path.join(a.workshop, '1623423360/interface/ui_overhaul_qhd-gfx/ui_overhaul_qhd_planet_view.gfx')      # UI Overhaul Dynamic
    write('interface/zz_hd_portraits.gfx', hdshader.types([text(f) for f in (game('interface/core.gfx'), theirs) if os.path.exists(f)], size))
    write('gfx/FX/portrait.shader', hdshader.portrait(open(game('gfx/FX/portrait.shader'), encoding='utf-8-sig', newline='').read(), size, zoom))
    show = open(game('gfx/FX/buttonstate_rendertarget.shader'), encoding='utf-8-sig', newline='').read()
    write('gfx/FX/buttonstate_rendertarget.shader', hdshader.canvas(show, size))
    write('gfx/FX/hd_portrait.shader', hdshader.display(show))
    write('interface/mapicons_hd_flag.gfx', hdshader.emblems(open(game('interface/mapicons.gfx'), encoding='utf-8-sig', errors='surrogateescape').read()))
    print('  精灵着色器：%s, flag_sprite, portrait, buttonstate_rendertarget' % ', '.join(hdshader.FILES))
    shutil.copytree(os.path.join(ROOT, 'src', 'gfx'), os.path.join(a.out, 'gfx'), dirs_exist_ok=True)
    write('gfx/FX/text.fxh', hdshader.text())
    if not a.no_icons:
        import hdicons
        import hdscene
        hdicons.build(a.game, a.out)
        hdscene.build(a.game, a.out)
    shutil.copy2(os.path.join(ROOT, 'src', 'thumbnail.png'), a.out)        # 启动器和创意工坊里显示的图：512x512 以上，小于 1 MB
    shutil.copytree(os.path.join(ROOT, 'licenses'), os.path.join(a.out, 'licenses'), dirs_exist_ok=True)      # 字体的许可证要跟着每一份走，创意工坊的也要
    write('descriptor.mod', 'name="高清修复 HD UI Fix"\nversion="%s"\ntags={\n\t"Graphics"\n\t"Font"\n}\npicture="thumbnail.png"\nsupported_version="v4.6.*"\n%s'
          % (VERSION + part, 'remote_file_id="%s"\n' % item if item else ''))
    print('完成，%.0f 秒，%s，共 %.0f MB' % (time.time() - t0, a.out, sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(a.out) for f in fs) / 1e6))
    print('正在用的模组没有动。测试通过后用 --install 装上')


if __name__ == '__main__':
    main()
