# 改完怎么验证

## 准备

需要 Python 3.12 以上、numpy、scipy 和 FreeType。FreeType 用 `pip install freetype-py`，或用环境变量 `FREETYPE_DLL` 指向一个 `freetype.dll`。
用 freetype-py 2.5.1 验证过。换了版本要再比一次，生成的模组应当逐字节相同。
环境变量 `STELLARIS` 可以指定别的游戏目录。

## 每次都要测的

```
python tools/build.py                          生成到 build/mod，不动正在用的模组
python tools/test/shaders.py                   着色器能不能编译
python tools/test/textmodel.py build/mod       取字算法：不能出现 row / col / foreign
python tools/test/game.py profile van --vanilla --size 3840x2160 --scale 1.800001 --lang l_simp_chinese
python tools/test/game.py profile new --mod build/mod --size 3840x2160 --scale 1.800001 --lang l_simp_chinese
python tools/test/game.py start van
python tools/test/game.py start new --dll
python tools/test/layout.py van new -text      布局对比：只应有输入框、音乐条、顶栏（topbar_static 和里面的图标）的不同
python tools/test/fonts.py new                 哪些字体用上了高清图集，-count 统计实际画了哪些字体
python tools/test/game.py do new "key:27;wait:900;key:116;wait:1500;shot:build/test/new.png"
python tools/test/game.py scale new 1.6 1.0 1.8
python tools/test/game.py stop new
python tools/test/game.py clean
```

- 英文用 `--lang l_english`。测 UIOD 时写 `--mod build/mod <创意工坊>/1623423360`，对照组只写 UIOD。
- 改过 DLL 后，把改完缩放的游戏和直接用新缩放启动的游戏做布局对比，应当没有不同。主菜单（`start NAME --menu`）和游戏里都要测。
- 改过 DLL 后还要用测试版跑 `python tools/test/rescale.py NAME`：23 个窗口逐个打开，1.5 -> 2.0 -> 1.8，关掉再改一次。v0.4.0 的崩溃就是没测“窗口开着、选中了东西”漏掉的。
  两个游戏各跑一半（`1/2`、`2/2`）约一分半。不带 UIOD 的游戏后面加 `vanilla`。电脑忙的时候截图会拍早，有不同的窗口再用 `slow` 重跑，它等得更久，也不算正在动的东西；星图上的名牌差 1 到 2 个像素是正常的。两个游戏用同一个 DLL 文件夹时共用一份 `hdui.log`，后启动的会清掉前面的。
  后面加 `deep` 是窗口里的窗口（政府改革、建筑列表、物种权利等约 30 个），加 `again` 是关着窗口改缩放、再打开，查内容有没有填回来。这两种都要跑。
  不带 UIOD 的还要在 2K 跑一遍（`--size 2560x1440 --scale 1.200001`，布局和 4K 的 1.8 倍一样，脚本会自己换算位置）：原版的星球和恒星基地窗口在 4K 不会重读，只有 2K 才测得到。
  再用 `start NAME --dll --menu --clash` 假装别的 DLL 先改过一处，应当打印 inactive，游戏照常进主菜单。
- 看生僻字和别国文字：配置里加上 `tools/test/mod_text`，它只改一条文本，用控制台 `event action.1` 打开。看文字里夹带的图标，就把那条文本换成一串 `£energy£` 之类。
- 英文字体：改了 `hdlatin.py` 或 `hdselawik.py`，用 `matrix.py` 测英、德、法、西、葡语，再看设置窗口，它几乎整个都是 `malgun_goth_24`。`.fnt` 里的步进、字距、行高应当和改之前逐字相同，1.0 倍那一档的图应当逐像素相同。
- 顶栏：改了 `hdgui.py` 的 `topbar`，用 `python tools/test/topbar.py NAME` 量 1.0 到 2.0 的每一档（配置里不带 UIOD，中文和英文都要）。奇数和偶数的画面高度位置不同，只测 1.8 倍会漏掉问题，这个错犯过。
- 图标：改了 `hd_sprite.fxh`、`hdhide.py` 或 `hdicons.py`，还要确认：别的模组换掉图标文件时显示它的图；删掉我们的着色器时图标和原版一样。
- 背景：改了 `hdshader.py` 里和画布有关的部分，用 `tools/test/shift.py` 比较新旧截图的星球窗口和外交窗口，应当是 `[0, 0]`。城市有 5 级，第 3 级有一层靠右对齐，容易错位，
  要单独看：控制台 `effect capital_scope = { create_pop_group = { species = owner_main_species size = 5000 } }`。起源“地下”是另一套图：`effect set_origin = origin_subterranean`。
  `matrix.py` 的 `picture planet` 里有一大块不同（如 `1845:48,0-1428,468`），就是风景没有显示出来。v0.5.0 有这个毛病，是随机的，重开一次就没了（engine.md 第 4 节的 `Offset`）。只出现一次的毛病也要查，不要当成偶然放过。
  人物和房间在一起的窗口：配置里加上 `tools/test/mod_room`，控制台 `event hdt.1`。和其他文明见面用控制台 `communications`。
- 换一张显卡测：`python tools/test/gpu.py` 列出本机的显卡，`python tools/test/gpu.py amd NAME [--dll]` 让测试游戏用 AMD 的那张。只对这一个游戏有效，不改 Windows 的设置。
  2026-12-24 在 9950X3D 自带的 AMD 核显上测过，文字、图标、星球窗口、外交窗口、改缩放都和 RTX 5090 上一样。AMD 独立显卡和 Intel 没有测过。
- 性能：改过着色器后跑 `python tools/test/perf.py VAN NEW`，约两分钟，数字和办法见下面的“性能”。RTX 5090 和核显都要测，只看 RTX 5090 会漏掉问题。
- 用 `-opengl` 或 `-dx9` 启动时，我们的文字全是横纹，图标正常。这是已知的限制，写在说明里了。要重测就用 `start NAME --arg=-opengl --wait 400`：第一次编译着色器要四分多钟；
  从外面截的图是全白的，要用游戏自己的截图键 `key:122`（F11），图在 `build/test/NAME/screenshots`。
- 布局对比只能在两个游戏都空闲时跑，否则正在动的东西会被当成差别。
- 测试游戏默认用较低的优先级，不影响别的程序。电脑很忙时要两分钟才进得去，`start NAME --normal` 改用普通优先级，约半分钟。

## 兼容性测试

**装进游戏之前，先做兼容性测试。**v0.4.0 的两个错都是装完才发现的，因为只测了自己的组合。

```
python tools/test/conflicts.py                  已装的模组里，谁和我们改了同一个文件、字体、精灵或着色器
python tools/test/game.py profile big --mod build/mod @清单.txt --save 存档.sav      用平时玩的播放集，清单里每行一个 .mod 文件
python tools/test/owners.py big                 每个窗口定义来自哪个文件。改缩放前后必须一样（先 --save 存下来再比）
python tools/test/same.py A B "名字=命令|…"      两个游戏的画面除了清晰度是不是一样，会自己找出缺的、错的、挪位的
python tools/test/matrix.py l_german:3840x2160:1.8 l_russian:2560x1440:1.3      别的语言和分辨率，逐个和原版比
python tools/test/soak.py NAME 20               全速自动玩 20 分钟，不停开窗口、改缩放，看内存和崩溃
python tools/test/game.py guard                 测试时在后台开着：《我的世界》一启动就关掉测试游戏，免得两边互相影响
```

- 2026-12-24 给 v0.5.0 测过的，没改到就不用重来：一份 73 个模组的播放集；十种语言；1920x1080、2560x1440、2560x1600、3440x1440、3840x2160；从 v0.4.0 带着旧缓存升级；连续改缩放 740 次；在主菜单改完再读档、再开新游戏；
  别的 DLL 先改过时自动停用。没测过：联机、成就（会动到 Steam 账号）、和别的 DLL 插件同时用。
- 2026-12-24 给 v0.5.1 测的：换了一套字体，所以测英、德、法、西、葡语，4K 1.8 倍和 2K 1.3 倍各一遍，都和原版对比；五种语言的设置窗口都看过；4K 带 DLL 把 1.0 到 2.0 的每一档都改过一遍。
  改了 `hd_portrait.shader`，所以在游戏里把那个没有初值的数改成非数字，新旧两版各试一次；再比较两版的星球窗口和外交窗口；简体中文 4K 1.8 倍和原版整套对比。
  装之前的检查：v0.5.0 和 v0.5.1 都带 DLL，配上同样的模组对比，只加 UIOD 一次，73 个模组一次。布局、画面、报错都一样，改缩放（1.8 -> 1.6 -> 1.8）正常。
  成品和 v0.5.0 逐个文件比过，只有这套字体、这个着色器、说明类文件不同，其余没有重来。
- 启动器的播放集存在 `launcher-v2.sqlite` 里（`playsets_mods` 的 `enabled`、`position`），只读，不要改；连同 `-wal` 一起复制出来再读，否则可能读到旧的。
- 太空背景自己会飘，对比画面要先切到星图（`key:77`）。
- **深蓝界面（! Dark Blue UI Remake，2411818376）** 把几乎所有字体重新定义了一遍，文件名排在我们后面，启动器里怎么排都是它生效：正文还是原版的字体，标题等换成它自己的，都不经过我们的图集，只是换了更好的放大算法。它没换到的几个字体（政府窗口里统治者的名字等）显示我们的。它还有 1085 张图和我们同名，排在我们后面时显示它的。所以用它时，有效的主要是其余的图标、背景和游戏内改缩放。这是它的设计，不去盖掉。

## 性能

`python tools/test/perf.py VAN NEW` 让没有模组和有模组的两个游戏在同样的画面里轮流跑，测一个时暂停另一个，量不限帧的帧数、每帧占显卡和主线程多久。
后面加 `speed 20` 是比最快速度下日期走得快不快。先按文件开头说的，关掉两份配置里的帧数上限。

2026-12-24 测的 v0.5.1，箭头左边没有模组，右边有：

| 画面 | RTX 5090，4K、1.8 倍：帧数 | 显卡每帧（毫秒） | 9950X3D 的核显，2K、1.2 倍：帧数 | 显卡每帧（毫秒） |
| --- | --- | --- | --- | --- |
| 星系 | 220 → 226 | 0.92 → 1.04 | 42 → 31 | 24 → 33 |
| 星球窗口 | 203 → 210 | 1.01 → 1.47 | 37 → 13 | 27 → 80 |
| 科技 | 225 → 223 | 0.95 → 1.10 | 41 → 27 | 25 → 38 |
| 政策 | 228 → 228 | 0.97 → 1.12 | 41 → 24 | 25 → 41 |
| 殖民地和星域 | 没测 | 没测 | 41 → 24 | 25 → 42 |
| 舰船设计器 | 206 → 216 | 1.24 → 1.46 | 29 → 19 | 34 → 52 |
| 星图 | 240 → 250 | 1.55 → 1.75 | 30 → 25 | 33 → 41 |
| 星图，拉到最远 | 248 → 247 | 0.69 → 0.81 | 49 → 36 | 21 → 28 |

- RTX 5090 卡在主线程，每帧约 4.4 毫秒，两边一样，所以帧数一样，差几帧是波动。核显卡在显卡上，多出来的全变成掉帧。Afterburner 显示的帧数和这里的一致。
- 最快速度走 80 秒，没有模组 5642 天，有模组 5802 天，差别来自随机事件。模组里只有 `gfx` 和 `interface`，不碰游戏规则。
- 逛过同样的窗口后，内存 8018 → 8745 MB，显存 5079 → 5653 MB。
- 从启动到能玩：第一次 39 → 51 秒，第二次起都是 25 秒。
- 核显慢在哪里，是从着色器看出来的，没有逐段量过：放大过的精灵每个像素读 16 次贴图再算一遍，大片纯色的地方也一样；星球风景最多叠 11 层，每层还要还原藏起来的大图。

## 装进游戏

全部通过后，运行 `python tools/build.py --install`：把测试过的 `build/mod` 原样复制到 `mod/hd_ui_text`，不重新生成。游戏开着、没有生成完、没有图标时它会拒绝。
DLL 有改动时，先关掉游戏，再把 `build/native/version.dll` 复制到游戏目录。

启动器靠 `文档\Paradox Interactive\Stellaris\mod\hd_ui_text.mod` 找到模组。第一次装要自己做一个：把 `build/mod/descriptor.mod` 复制过去，改成这个名字，最后加一行 `path="<源码文件夹>/mod/hd_ui_text"`，路径里用 `/`。
以后不用管它：启动器每次打开，都会用模组文件夹里的 `descriptor.mod` 更新它，名字和版本号自己跟上。列表里的名字和上传到工坊的标题都从这里来；播放集记的是文件名，所以改名字不影响播放集。这些是 2026-12-24 从启动器的代码里看的，没有实际试过。

## 看图

- `src/thumbnail.png` 是启动器和创意工坊里显示的图，必须小于 1 MB，否则启动器会不声不响地跳过它。
- `docs/images` 是说明里的对比图，都是同一个存档在原版和我们的版本里拍的真截图，按 1:1 裁剪；README 用的放大了两倍，没有平滑。

图标的效果对比用 `python tools/test/icons.py`，用法写在文件开头。Gemini 画完一批后，先 `hdicons.py keep`，再用它的 `worst` 看误差最大的几十个，确认没有画错。画错的单独重画、误拦的放行，办法在 `hdicons.py` 开头。放行前看一眼 1 倍的样子：那时显示的是大图缩小一半的结果，太小的符号会变淡。进游戏时 1.8 倍和 1.0 倍都要和原版比，1.0 倍应当看不出区别。

看图要按 1:1 裁剪，缩小后的截图看不出清晰度。原版的 `logs/error.log` 本来就有 235 种报错，只看多出来的。没有 UIOD 时会多两行 `planet_view_mask.dds`，那是 UIOD 的图，不影响显示。用控制台 `event action.1` 触发事件后，原版会涨到约 970 种，也是正常的。
