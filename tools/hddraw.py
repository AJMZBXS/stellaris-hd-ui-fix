# -*- coding: utf-8 -*-
"""让 Gemini 重画 hdicons.py pack 排好的大张，结果放进 assets/icons/out。

  python tools/hddraw.py 同时几个对话 每个对话几张 剩多少额度就停(%) [大张编号 ...]        例如 python tools/hddraw.py 3 4 14

用的是自己登录好的 agy（Antigravity 命令行），画图模型是 Nano Banana 3。会用掉账号的额度，也会在 agy 的历史里留下对话。
- 每张固定 1024x1024，约 50 秒。画图模型另有限额，agy usage 里看不到：5 小时 100 张，从这一轮的第一张开始算。满了会自己等到恢复再接着画。
- agy 的主代理没有画图工具，要让它的 image-generator 子代理去画，而且一张画完再画下一张，同时画容易报 503。
- 中断后重跑会先捡回已经画好的，不会重画。没画成的自动再试。
- 整张要重画：把 out 里的旧图移到 old，再更新一下 assets/icons 里那张 .png 的时间，否则会把旧的捡回来。"""
import collections, glob, json, os, re, shutil, subprocess, sys, threading, time
from hdicons import ROOT, WORK, folder, wanted
BRAIN, RUN = os.path.expanduser('~/.gemini/antigravity-cli/brain/').replace('\\', '/'), os.path.join(ROOT, 'build', 'ai', 'run').replace('\\', '/') + '/'
# 先画常见的
FIRST = '''technologies buildings ethics traits governments traditions ascension_perks ship_parts (top) resources modifiers jobs pop_categories text_icons buttons fleet_view planetview outliner districts deposits planet_modifiers message alerts
situation_log modules megastructures main system planet_backgrounds origins decisions federation diplomacy resolutions factions leaders toasts agenda_icons council_view ship_designer ship_categories espionage galacticcommunity anomaly archaeology subjugation intel mutations tenets relics specimens'''.split()
PROMPT = '''This sheet shows %d small icons of a science fiction strategy game in a grid of %d columns and %d rows on grey. They were enlarged from %d x %d pixels, so they look blurry. Produce the same sheet, 1024 x 1024 pixels, with every icon crisp and clean, as if it had been painted at this size. This is a restoration, not a redesign: keep every shape, line, count, position, size, colour and brightness exactly where it is. Do not add, remove, merge or reinterpret anything. Patterns of small cells keep the same number of cells in the same places, thin separate lines stay separate. Keep the grey gaps, the black around the icons and the exact grid position of each icon. No text that is not there already, no frames, no extra glow.'''
# 有说明的（src/icons/about.txt）：告诉它每一格在《群星》里是什么
KNOWN = '''This sheet shows %d pictures from Stellaris, the science fiction strategy game by Paradox, in a grid of %d columns and %d rows on grey. The game shows such a picture next to the name of a planet or space structure. The originals are only %d x %d pixels and were scaled down badly, so they look blotchy: jagged patches, straight-edged blocks and stair steps are damage, not features: replace them with natural shapes. Paint the same sheet, 1024 x 1024 pixels, with every picture as sharp, detailed and natural as the game's own concept art. Keep what makes each picture recognisable: its exact position, size and outline, the direction of the light and the side that lies in shadow, the overall colours and brightness, where the large bright and dark areas are, and the thin blue glow around it. Do not add stars, rings, moons, frames or text. Keep the grey gaps, the black around the pictures and the exact grid position of each one. What the cells show, row by row from the top left: '''
ORDER = '''Let the image-generator subagent make %d pictures, one call of its generate_image tool for each, one call after the other, never two at the same time. If a call fails because the server has no capacity (HTTP 503) or is busy (HTTP 429), try that call again, up to 3 times. Every call uses one sheet of this folder as the input image (ImagePaths), AspectRatio 1:1, the ImageName given here, and the prompt given here word for word. Do not mix the sheets. Then stop: do not look at the pictures, do not make them again, do not copy, convert or save anything, no other files, no commands, no web search. Wait until all pictures are made.\n'''
sheets = {s['sheet']: s for s in json.load(open(WORK + '/index.json')) if s['items']}; result = lambda n: '%s/out/%s.jpg' % (WORK, n); lock = threading.Lock(); state = dict(stop=False, done=0, bad=0, until=0); t0 = time.time()


def say(*a):
    with lock: print('%5.0fs' % (time.time() - t0), *a, flush=True)


def rank(s):
    c = collections.Counter('(top)' if folder(i[0]).endswith('.dds') else folder(i[0]).lower() for i in s['items']).most_common(1)[0][0]; return FIRST.index(c) if c in FIRST else len(FIRST), s['sheet']


def usage():
    """还剩百分之几：{'Weekly': 32, 'Five Hour': 99}"""
    t = subprocess.run(['agy', 'usage'], capture_output=True, text=True, encoding='utf-8').stdout; return {k: int(v) for k, v in re.findall(r'Gemini Models\s+(Weekly|Five Hour) Limit Remaining\s+(\d+)%', t)}


def harvest():
    """之前画好但没来得及收的"""
    for f in glob.glob(BRAIN + '*/out_s???_*.jpg'):
        n = re.search(r'out_(s\d{3})_\d+\.jpg$', f).group(1)
        if n in sheets and os.path.getmtime(f) > os.path.getmtime('%s/%s.png' % (WORK, n)) and not os.path.exists(result(n)): shutil.copy(f, result(n))


def draw(names):
    """一个对话。返回没画成的"""
    harvest(); names = [n for n in names if not os.path.exists(result(n))]
    if not names: return []
    d = '%s%s_%d/' % (RUN, names[0], time.time()); os.makedirs(d); t = time.time(); order = ORDER % len(names)
    for n in names: s = sheets[n]; shutil.copy('%s/%s.png' % (WORK, n), d); k = s.get('about'); order += '\n%s.png, ImageName out_%s, prompt:\n%s\n' % (n, n, (KNOWN if k else PROMPT) % (len(s['items']), s['nx'], s['ny'], *s['size']) + ' '.join('(row %d, column %d) %s' % (j // s['nx'] + 1, j % s['nx'] + 1, t) for j, t in enumerate(k or ())) + s.get('note', ''))
    r = subprocess.run(['agy', '-p', order, '--model', 'gemini-4-carbon-low', '--mode', 'accept-edits', '--sandbox', '--new-project', '--output-format', 'json', '--print-timeout', '9m'], cwd=d, capture_output=True, text=True, encoding='utf-8', stdin=subprocess.DEVNULL); harvest()
    full = re.search(r'RESOURCE_EXHAUSTED|exhausted your capacity', r.stdout) and re.search(r'reset after (?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?', r.stdout)
    if full: state['until'] = max(state['until'], time.time() + sum(int(v or 0) * k for v, k in zip(full.groups(), (3600, 60, 1))) + 90)
    left = [n for n in names if not os.path.exists(result(n))]; state['done'] += len(names) - len(left); say('%s：%d 张里画好 %d 张，%.0f 秒' % (names[0], len(names), len(names) - len(left), time.time() - t), *(('缺', left, (r.stdout[-400:] + r.stderr[-200:]).replace('\n', ' ')) if left else ())); return left


def main(threads, each, low, only):
    harvest(); want = wanted(); todo = [n for n in only or [s['sheet'] for s in sorted(sheets.values(), key=rank) if any(i[0] in want for i in s['items'])] if not os.path.exists(result(n))]; groups = [todo[i:i + each] for i in range(0, len(todo), each)]; tries = collections.Counter(); say('还有 %d 张，额度' % len(todo), usage())
    def work():
        while not state['stop']:
            if time.time() < state['until']: time.sleep(20); continue
            with lock:
                if not groups: return
                g = groups.pop(0); k = len(groups)
            left = draw(g)
            with lock:
                waiting = time.time() < state['until']
                if left: groups.insert(0, left); tries.update(() if waiting else left)
                state['bad'] = 0 if waiting or len(left) < len(g) else state['bad'] + 1; state['stop'] |= any(tries[n] > 5 for n in left) or state['bad'] > 8
            if time.time() < state['until']: say('画图限额满了，等到', time.strftime('%H:%M', time.localtime(state['until'])))
            elif left: time.sleep(20)
            if k % 4 == 0:
                u = usage(); say('额度', u, '已画', state['done'])
                if u and (u.get('Weekly', 99) <= low or u.get('Five Hour', 99) <= 8): state['stop'] = True; say('额度不多了，停下')
    T = [threading.Thread(target=work) for _ in range(threads)]
    for t in T: t.start(); time.sleep(2)
    for t in T: t.join()
    say('结束' if not groups else '停下，还差', sum(groups, []), '额度', usage())


if __name__ == '__main__':
    if len(sys.argv) < 4: raise SystemExit(__doc__)
    main(*map(int, sys.argv[1:4]), sys.argv[4:])
