# -*- coding: utf-8 -*-
"""TTF 字体的字符集，每种语言一份（build.py 用）。

常用字（charset）每一档缩放都有逐像素图，中文各字号合计每个约占 46 KB 显存。包括符号、本地化文本里用到的字，和该语言编码标准里的一级字。
生僻字（rare）只存一张大图，显示时现缩，占四分之一。包括用该语言的输入法打得出来的其余的字，玩家起名会用到。
两样都没有的字，和原版一样由引擎现画；字体里也没有的，原版就画成方框。"""
import collections
import glob
import os
import re

TAG = {'l_simp_chinese': '', 'l_japanese': '_ja', 'l_korean': '_ko', 'l_russian': '_ru_pl', 'l_polish': '_ru_pl'}      # 语言 -> 页名的后缀。俄语和波兰语的字体、字号都一样，共用一份
BASE = ((0x20, 0x7E), (0xA0, 0x17F), (0x370, 0x3FF), (0x400, 0x45F), (0x2010, 0x205E), (0x20A0, 0x20BF), (0x2100, 0x23FF), (0x2460, 0x27BF),
        (0x3000, 0x3029), (0x3036, 0x30FF), (0xFF00, 0xFFEF))                                         # 拉丁、希腊、西里尔字母，标点、货币、箭头等符号，假名，全角和半角
MORE = {'_ko': ((0x3130, 0x318F),), '_ru_pl': ((0x192, 0x192), (0x2C6, 0x2DD), (0x460, 0x52F))}         # 单个的韩文字母（ㅋㅋ）；单独的变音符号，哈萨克语等的西里尔字母
FIRST = {'': ('gb2312', 0xB0, 0xD8), '_ja': ('euc_jp', 0xB0, 0xD0), '_ko': ('euc_kr', 0xB0, 0xC9)}      # 一级字：国标 3755 个，JIS X 0208 第一水准 2965 个，KS X 1001 的韩文 2350 个。（编码，首字节的范围）
WHOLE = {'': ('gbk', 0x81, 0xFF), '_ja': ('cp932', 0x81, 0xFD), '_ko': ('cp949', 0x81, 0xFF)}            # Windows 里该语言的编码：国标扩展，日文第二水准等，全部现代韩文和韩国的汉字
EXTRA = {'_ja': '塡頰俠俱吞噓囊姸屛屢幷摑攢瀆焰瘦禱簞繡萊蔣蟬蠟軀醬醱顚驒鷗鹼麴麵黃溫曆虛步每錄淚晚緣擊歷稅'}      # 那个编码里没有、日文输入法却打得出来的：正字和旧字体
FEW = {'jura': 'FRONT_',                                                                              # 只用在一处的字体：只收 ASCII 和键名以这些开头的文本里的字。主菜单按钮的大字，中文省 150 MB
       'load_screen': '(?:START_NEW_GAME|LOAD_SAVE_GAME|LOAD_MAP_GFX|CALCULATING_CACHE|TRANSFERRING_SAVE)'}      # 载入画面


def _codes(codec, first, end):
    """双字节编码里，首字节从 first 到 end 之前的全部字符"""
    s = set()
    for hi in range(first, end):
        for lo in range(0x40, 0xFF):
            try:
                s.update(map(ord, bytes([hi, lo]).decode(codec)))
            except UnicodeDecodeError:
                pass
    return s


def _tidy(s):
    return sorted(c for c in s if 0x20 <= c < 0x10000 and not 0xD800 <= c < 0xF900)


def _texts(game, lang):
    """该语言（和共用同一份图集的语言）的本地化文件，一个一个给出内容"""
    for q in TAG:
        if TAG[q] == TAG[lang]:
            for f in glob.glob(os.path.join(game, 'localisation', q[2:], '**', '*.yml'), recursive=True):
                yield open(f, encoding='utf-8-sig', errors='ignore').read()


_usage = {}


def usage(game, lang):
    """本地化文本里每个字符出现的次数"""
    if TAG[lang] not in _usage:
        _usage[TAG[lang]] = collections.Counter()
        for t in _texts(game, lang):
            _usage[TAG[lang]].update(t)
    return _usage[TAG[lang]]


def charset(game, lang, full=False, few=None):
    """常用字。full = 中文连国标二级字也收（小号字体）；few = FEW 里的一项"""
    tag = TAG[lang]
    if few:
        s = set(range(0x20, 0x7F))
        for t in _texts(game, lang):
            for v in re.findall(r'(?m)^\s*%s\w*:\d*\s*"(.*)"' % few, t):
                s.update(map(ord, v))
        return sorted(s)
    s = {c for a, b in BASE + MORE.get(tag, ()) for c in range(a, b + 1)}
    if tag in FIRST:
        codec, a, b = FIRST[tag]
        s |= _codes(codec, a, 0xF8 if full and not tag else b)
    s.update(map(ord, usage(game, lang)))
    if not tag:                                          # 中文起名常用字
        s.update(map(ord, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'names.txt'), encoding='utf-8').read()))
    return _tidy(s)


def rare(lang):
    """生僻字，可以和 charset 重复"""
    tag = TAG[lang]
    return [c for c in _tidy((_codes(*WHOLE[tag]) if tag in WHOLE else set()).union(map(ord, EXTRA.get(tag, '')))) if tag or c >= 0x3400]
