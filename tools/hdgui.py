# -*- coding: utf-8 -*-
"""输入框改为直接绘制。

原版多数输入框写着 instantTextBoxType = no：文字先画进 1 倍大小的贴图，再随界面缩放放大，所以打出来的字是糊的。
改成 yes 后文字直接画到屏幕上，但引擎不再支持 textureFile 底图，文字也从“按行高居中”变成“从 borderSize 开始”。
这里把三件事一起处理：补一个同样大小的底图容器，文字与光标都换算回原来的位置。

行高每种语言都不同，而 .gui 只有一份，所以位置统一按英文的行高算，输入框改用另一组字体名（FONT 前缀）：
内容与原字体相同，只是各语言的 vertical_offset 里多加一个补偿（见 fonts）。
引擎居中时算的是 (框高 - 行高) / 2，零头舍掉，补偿照着取整，就和原版在同一格。例外是俄语、波兰语的 5 个框，高 1 格：框高和英文行高相差奇数的那几个。
要让它们也对齐得再多一组字体名，所有人每次启动都要多读五万行，不值得。"""
import math
import re

# 底图贴图 -> 我们在 zz_hd_ui_text.gfx 里定义的可拉伸精灵
SPRITES = {'gfx/interface/tiles/small_tiles_dialog.dds': ('GFX_hd_editbox', 4),
           'gfx/interface/tiles/small_tiles_dialog2.dds': ('GFX_hd_editbox2', 4)}
FONT = 'hd_edit_'                                               # version.dll 靠它认出我们改过的输入框
# 游戏程序会单独隐藏的输入框（反汇编全部引用后只有这三个）：没有性别的物种没有女性头衔，没有人任职的职位没有人名。
# 底图容器不会自己跟着隐藏，要靠 version.dll（hdui.cpp 的 follow）。所以这三个写两套：平时是原版画法，有 DLL 才换成新画法。
KEEP = {'rename_ruler_dialog/editbox_title_female', 'rename_council_position_dialog/editbox_title_female', 'rename_council_position_dialog/editbox'}
WITH_DLL = 99999                                                # “有 DLL”的写法：没有这么宽的屏幕，条件平时不成立；DLL 读到这个数就当作成立
SHARED = {'largefont_lobby_chat_edit': 'lobby_chat_edit'}        # 大厅聊天框大/小字体二选一：移到同一位置，共用后者的底图
GFX = 'spriteTypes = {\n%s}\n' % ''.join(
    '\tcorneredTileSpriteType = {\n\t\tname = "%s"\n\t\ttextureFile = "%s"\n\t\tborderSize = { x = %d y = %d }\n\t}\n' % (n, t, b, b) for t, (n, b) in SPRITES.items())


def _end(s, i):
    """i 指向 '{' 之后；返回配对 '}' 之后的位置（忽略注释）"""
    d = 1
    while d:
        c = s[i]
        if c == '#':
            i = s.find('\n', i)
            continue
        d += (c == '{') - (c == '}')
        i += 1
    return i


def _vec(b, key, var):
    m = re.search(r'(?i)(?<![\w])%s\s*=\s*\{([^}]*)\}' % key, b)
    if not m:
        return None
    v = dict((k.lower(), t) for k, t in re.findall(r'([A-Za-z]+)\s*=\s*(@?-?[\w.]+)', m.group(1)))
    f = lambda t: float(var[t[1:]] if t.startswith('@') else t)
    return m, f(v.get('x', v.get('width', '0'))), f(v.get('y', v.get('height', '0')))


def fonts(names, base, over, line):
    """输入框专用的字体，形式同参数。names = patch 收集的 used，base[字体] = 基础块，over[字体] = [(语言, 覆盖块)]，line(字体, 语言或 None) = 行高"""
    b2, o2 = {}, {}
    for n in sorted(names):
        name = lambda b: re.sub(r'(?m)^(\s*name\s*=\s*")%s"' % re.escape(n), lambda m: m.group(1) + FONT + n + '"', b, count=1)
        b2[FONT + n], o2[FONT + n] = name(base[n]), []
        for lang, b in over.get(n, []):
            m = re.search(r'(?m)^\s*vertical_offset\s*=\s*"?(-?\d+)"?[^\r\n]*', b)
            up = (int(m.group(1)) if m else 0) + math.ceil((line(n, lang) - line(n, None)) / 2)     # 正数 = 上移
            b = name(b[:m.start()] + b[m.end():] if m else b)
            i = b.rindex('}')
            o2[FONT + n].append((lang, b[:i].rstrip() + '\n\t\tvertical_offset = "%d"\n\t}' % up))
    return b2, o2


def patch(src, line_height, used=None):
    """返回 (新文本, 修改的输入框个数)。line_height[字体名] = 英文的行高（排版单位）；used 收集要另起名字的字体和遇到的 KEEP"""
    var = dict(re.findall(r'(?m)^\s*@(\w+)\s*=\s*"?([\w.-]+)"?', src))
    out, pos, n, seen = [], 0, 0, {}
    for m in re.finditer(r'(?i)(?<![\w])editBoxType\s*=\s*\{', src):
        e = _end(src, m.end())
        b = src[m.start():e]
        bare = re.sub(r'#[^\r\n]*', lambda q: ' ' * len(q.group(0)), b)       # 去注释，保持偏移不变
        no = re.search(r'(?i)instantTextBoxType\s*=\s*(no)\b', bare)
        tex = re.search(r'(?i)textureFile\s*=\s*"([^"]*)"', bare)
        g = lambda k: re.search(r'(?i)(?<![\w])%s\s*=\s*"?(@?\w+)"?' % k, bare)
        name = g('name').group(1)
        window = re.findall(r'(?m)^\tcontainerWindowType\s*=\s*\{\s*name\s*=\s*"(\w+)"', src[:m.start()])
        keep = '%s/%s' % (window[-1] if window else '', name) in KEEP
        if not no or (tex and tex.group(1) not in SPRITES):
            continue
        font = g('font').group(1)
        font = var[font[1:]] if font.startswith('@') else font
        P, S, B, C = (_vec(bare, k, var) for k in ('position', 'size', 'borderSize', 'cursor'))
        if not tex:                                                           # 没有底图的，原版本来就从 borderSize 开始，位置不用换算
            out += [src[pos:m.start()], b[:no.start(1)] + 'yes' + b[no.end(1):]]
            pos = e
            n += 1
            continue
        bx, by = (B[1], B[2]) if B else (0, 0)
        ty = int((S[2] - line_height[font]) / 2)                              # 原版：按行高垂直居中，零头舍掉
        num = lambda v: '%g' % v
        ed = [(no.start(1), no.end(1), 'yes'), g('font').span() + ('font = "%s"' % (FONT + font),), (tex.start(), tex.end(), '')]
        if used is not None:
            used.add(font)
        new_b = 'borderSize = { x = %s y = %s }' % (num(bx), num(ty))
        new_c = 'cursor = { x = %s y = %s }' % (num(C[1] if C else 0), num((C[2] if C else 0) + CARET(by, ty)))
        ed.append((B[0].start(), B[0].end(), new_b) if B else (no.end(1), no.end(1), ' ' + new_b))
        ed.append((C[0].start(), C[0].end(), new_c) if C else (no.end(1), no.end(1), ' ' + new_c))
        seen[name] = P
        if name in SHARED:
            q = seen[SHARED[name]]
            ed.append((P[0].start(), P[0].end(), 'position = { x = %s y = %s }' % (num(q[1]), num(q[2]))))
        if keep:
            used is not None and used.add('%s/%s' % (window[-1], name))
            ed = [(len(b) - 1, len(b) - 1, '\tif_scaled_resolution = { min_width = %d instantTextBoxType = yes textureFile = "" font = "%s" %s %s }\n\t\t' % (WITH_DLL, FONT + font, new_b, new_c))]
        for i, j, t in sorted(ed, key=lambda q: -q[0]):
            b = b[:i] + t + b[j:]
        out.append(src[pos:m.start()])
        if name not in SHARED:
            o = g('orientation')
            out.append('containerWindowType = { name = "hd_bg_%s" position = { x = %s y = %s } size = { width = %s height = %s }%s '
                       '%sbackground = { name = "bg" quadTextureSprite = "%s" alwaysTransparent = yes } }%s\n\t\t' % (
                           name, num(P[1] if P else 0), num(P[2] if P else 0), num(S[1] - bx), num(S[2] - by),
                           ' orientation = %s' % o.group(1).lower() if o else '', 'if_scaled_resolution = { min_width = %d ' % WITH_DLL if keep else '', SPRITES[tex.group(1)][0], ' }' if keep else ''))
        out.append(b)
        pos = e
        n += 1
    return ''.join(out) + src[pos:], n


def CARET(by, ty):
    """文字下移后光标要补回的量"""
    return by - ty


# 原版顶栏：缩放后的画面高度是奇数时（4K 的 1.8 倍是 1199），每层窗口都往上偏 1 格。图标在第三层，偏了 3 格，而它离顶边只有 2 格，就有一截在屏幕外。
# 高度是偶数时（1 倍，4K 的 1.7 倍）不偏。顶栏的底板在第二层，所以奇数时把装着各格的窗口下移 1 格，和底板重新对齐；放大时图标和数字再下移 1 格，离开屏幕边缘。
# 1 倍时两样都不生效，完全是原版。
ODD = range(601, 2400, 2)
DOWN = 1
# 中文的数字比英文高，右边四格的图标会压到或挨着数字，下面的斜线又快到底边。所以这四格的数字不另外下移，图标收小一点。
# 图标大小会取整，零头会让它再往上偏，所以选乘出来是整数的：25 x 0.68 = 17，33 x 0.576 = 19，20 x 0.85 = 17。后面几个的上面本来就有空白，少移一点。
RIGHT = {'empire_size_group', 'leaders_group', 'starbase_group', 'navy_group'}
ICONS = {'GFX_empire_sprawl_icon': (1, '0.8', '0.68'), 'GFX_envoy_icon': (0, '0.65', '0.576'), 'GFX_station_icon': (0, None, '0.85'),      # 图 -> (下移，原版的 scale，改成)
         'GFX_fleet_size_icon': (-1, None, None), 'GFX_research_icon': (0, '0.9', None)}
HEIGHTS = [700]
while HEIGHTS[-1] < 5000:
    HEIGHTS.append(int(HEIGHTS[-1] * 1.1))


def odd(t):
    """只在缩放后的画面高度是奇数时才生效的属性：没有这种条件，只能一个一个列出来，所以只用在一处"""
    return ''.join('if_scaled_resolution = { min_height = %d max_height = %d %s }\n\t\t\t' % (h, h, t) for h in ODD)


def scaled(t):
    """只在界面放大时才生效的属性。也没有这种条件，但可以同时问实际高度和缩放后的高度：一个不低于 E、另一个低于 E，就一定放大了。
    缩放每档差 0.1，相邻的 E 相差不超过 1.1 倍，所以任何分辨率、任何一档都至少有一个 E 落在两者之间"""
    return ''.join('\tif_resolution = { min_height = %d if_scaled_resolution = { max_height = %d %s } }\n\t\t\t\t' % (e, e - 1, t) for e in HEIGHTS)


def topbar(src):
    """原版的 main.gui -> (新文本, 调整的图标、箭头和数字的个数)"""
    var = dict(re.findall(r'(?m)^\s*@(\w+)\s*=\s*"?([\w.-]+)"?', src))
    m = re.search(r'containerWindowType\s*=\s*(\{)\s*name\s*=\s*"topbar_static"([^{}]*\{[^{}]*\})*?[^{}]*?(?=containerWindowType)', src)
    if not m:
        raise SystemExit('原版的顶栏变了，hdgui.topbar 要重新对一遍')
    _, x, y = _vec(m.group(0), 'position', var)
    out, pos, group, n, seen = [src[:m.end()], odd('position = { x = %g y = %g }' % (x, y + 1))], m.end(), '', {}, set()
    for q in re.compile(r'"(\w+_group)"|\b(?:iconType|instantTextBoxType)\s*=\s*(\{)\s*name\s*=\s*"(icon|expand_arrow|situation_progress_icon|amount)"').finditer(src, m.start(), _end(src, m.end(1))):
        if q.group(1):
            group = q.group(1)
            continue
        e = _end(src, q.end(2)) - 1
        b, name = src[q.start():e], q.group(3)
        _, x, y = _vec(b, 'position', var)
        k, t = re.search(r'\bscale\s*=\s*([\d.]+)', b), re.search(r'\bspriteType\s*=\s*"(\w+)"', b)
        down, was, new = ICONS.get(t and t.group(1), (DOWN, None, None))
        if t and t.group(1) in ICONS and (k.group(1) if k else None) == was:
            seen.add(t.group(1))
        if name == 'amount' and group in RIGHT:
            down = 0
            seen.add(group)
        n[name] = n.get(name, 0) + 1
        if down or new:
            out += [src[pos:e], scaled('position = { x = %g y = %g }%s' % (x + bool(new), y + down, ' scale = ' + new if new else ''))]      # 收小的往右补 1 格，仍然居中
            pos = e
    if seen != set(ICONS) | RIGHT or n.get('icon') != n.get('amount'):
        raise SystemExit('原版的顶栏变了，hdgui.topbar 要重新对一遍：%s %s' % (n, sorted((set(ICONS) | RIGHT) - seen)))
    return ''.join(out) + src[pos:], len(out) // 2
