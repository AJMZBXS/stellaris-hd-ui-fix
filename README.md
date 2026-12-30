# 高清修复 HD UI Fix

Fixes the blurry text in Stellaris at high resolutions (to some extent).

[简体中文](README.zh.md)

![Original game on the left, HD UI Fix on the right](docs/images/compare.en.png)

This mod was mostly made with Claude Opus 5.6 max and Google Nano Banana 3. If that's not your thing, just ignore it.

I'm not a native speaker, so I used AI to translate this page. If you spot a mistake anywhere, please let me know.

This mod draws text at your screen's actual resolution, and swaps the icons and backgrounds for pictures twice the size. From my own testing, it has pretty much saved my eyes.

## What it changes

- **Text**: Simplified Chinese and English should be sharp at any UI scale from 1.0 to 2.0. Some rare Chinese characters are covered too, but they might not be as crisp as the common ones. German, French, Spanish and Portuguese use the same fonts as English, but so far I've only looked at English myself. ~~Other languages aren't supported yet. I'll add them when I have the time.~~ v0.6.0 now supports Japanese, Korean, Russian and Polish. I can't read any of them, so if there's a problem, please let me know. One thing worth mentioning: the original font for the big Korean titles is copyrighted, so I swapped it for a similar open-source one. As far as I can see, there's not much difference.
- **Icons**: 9239 in total. Resources, jobs, buildings, technologies, traits, and the little ones inside text. I can't promise they're all perfect, though.
- **Backgrounds**: 543 in total. The landscapes and cities in the planet window, the rooms on the diplomacy screen, and the arkships.
- **Flags**: the frames, and the small flags on the map.
- In the original game, the top edge of the screen cuts off part of some resource icons in the top bar. I tried to fix that too.

Character portraits and loading screens are untouched. This is what it looks like at 1440p:

![2560x1440, original game on the left, HD UI Fix on the right](docs/images/compare.2k.png)

## Before you install

- **Windows only for now, and the game has to run on DirectX 11.** That's the default, so if you've never changed it, you're fine. If you've added `-dx9` or `-opengl` to your launch options, all text turns into unreadable stripes. It doesn't work with the native Linux and Mac versions. On Linux, Proton should work, but I haven't tried it.
- **Weak graphics cards lose frames.** I tested with the integrated graphics of a Ryzen 9000 (1440p): ~~normally 42 fps, 31 with the mod. With the planet window open it was 37 fps, and only 13 with the mod. I don't think many people play at 1440p or 4K with graphics that weak, so I'm leaving it for now and might optimise it later.~~ I tried to optimise it a bit in v0.6.0 and tested again: 31 fps without the mod, 29 with it. With the planet window open it was 25 fps without the mod, and 20 with it. On an RTX 5090 there's no difference. I don't have any other cards to test with.
- ~~Japanese, Korean, Russian and Polish text isn't done yet. Icons and backgrounds do get sharper, but the text is only a tiny bit better than the original.~~ Supported since v0.6.0.
- It uses some extra video memory and RAM, which should be under 1 GB each. It takes up about 2.2 GB on disk.
- The first start after installing takes a bit longer, because the game has to compile shaders.
- It currently supports version 4.6.2. After a game update, the mod may stop working.

## Install

### Steam Workshop

1. Subscribe to [高清修复 HD UI Fix](https://steamcommunity.com/sharedfiles/filedetails/?id=3862722435).
2. Add it to your playset in the launcher.
3. Start the game, go to "Graphics" in the settings and set "UI Scaling" to whatever is comfortable for you.

### By hand

1. Download `HD_UI_Fix_v….zip` from the [latest release](../../releases/latest), not the one with `DLL` in its name.
2. Unpack it into `Documents\Paradox Interactive\Stellaris\mod`. The file `hd_ui_text.mod` and the folder `hd_ui_text` have to be directly in there, without another folder around them.
3. Restart the launcher, then do steps 2 and 3 from above.

Pick one of the two, don't install both.

## Other mods

- **UI Overhaul Dynamic**: supported. In your playset, HD UI Fix has to be **above** it.
- **Dark Blue UI Remake**: ~~you can use them together, but for now most of the text probably won't get sharper. I'll look into supporting it later.~~ Supported since v0.6.0. In your playset, HD UI Fix has to be **above** it. The fonts are Dark Blue's own, just sharper.
- **Other mods that change the interface or icons**: just put HD UI Fix at the **very top** of your playset. If the order is wrong, icons end up out of place or only an empty frame is left, for example with "! Immersive Stellaris Collection !".
- You can add or remove the mod at any time. It shouldn't damage your saves (disclaimer: I can't promise nothing will go wrong).

## Extras (need a separate DLL, optional)

- In the original game you have to restart every time you change "UI Scaling". With the DLL you can change it in the game.
- The console's debug menu gets bigger and sharper, and Chinese in it no longer shows up as "???".
- Without the DLL, 3 of the boxes you type in stay as blurry as in the original. They're in the windows where you rename rulers and council positions.

Nothing else needs it, so you can also leave it out.

### How to install it

1. Close the game.
2. Download `HD_UI_Fix_DLL_v….zip` from the [latest release](../../releases/latest) and put the `version.dll` from it into the game folder, next to `stellaris.exe`. If you don't know where the game folder is, right-click Stellaris in Steam, then click "Manage" and "Browse local files".
3. If you want to uninstall it, just delete `version.dll` and `hdui.log`.

If there already is a `version.dll` in the game folder, it may have come with another mod. Don't overwrite it. The two probably can't be used together.

### Before you install the DLL

- It only supports version 4.6.2 of the game for now. With another version, or if another DLL has changed the same place first, it won't work. To see whether the DLL is working, look at `hdui.log` in the game folder: `active` means it is, `inactive` means it isn't.
- ~~Update the DLL and the mod together.~~ For now you don't have to update the DLL every time the mod is updated. If the DLL changes, I'll say so in the release notes.
- It doesn't go online, and it writes no file except `hdui.log`. It has no digital signature, so Windows or your antivirus may warn you. If you don't trust it, the source is in [src/native](src/native) and you can compile it yourself.
- Every time you change the scale, the game takes up a bit more memory until you restart it. Usually that's 1 to 3 MB. With UI Overhaul Dynamic it's about 150 MB the first time and about 12 MB each time after that.

## Testing

- Stellaris 4.6.2 on Windows 11. I've tried 1920x1080, 2560x1440, 2560x1600, 3440x1440 and 3840x2160. I've looked at Chinese and English in the game myself, and Claude checked the other languages. If there's a problem, I'll deal with it.
- It has run in a setup with 73 mods, but I can't guarantee compatibility.
- The only GPUs I've tested are an RTX 5090 and AMD integrated graphics. No dedicated AMD card and no Intel graphics yet.
- I haven't actually tested achievements or multiplayer. The game only checks the `common`, `events` and `map` folders, and this mod only changes the interface and pictures, so in theory they shouldn't be affected.

## How to fix some problems

- **Your text turns into stripes:** First check whether `-dx9` or `-opengl` is in your launch options, and remove it. If it isn't there, some mod below this one most likely has its own `gfx/FX/text.fxh`. Move that mod above HD UI Fix and you should be fine.
- **Nothing looks different:** Check whether the mod is in the playset you started the game with.
- **Some windows still have the old text:** Another mod uses its own fonts for those windows.
- **Font mods don't do anything:** The text was drawn in advance to match the game's original fonts, so HD UI Fix probably can't be used together with mods that change the font. Dark Blue UI Remake is the exception. If its fonts don't show up, just move HD UI Fix above it.
- **The whole picture is blurry, not just the interface:** If Windows display scaling isn't at 100%, Windows stretches the whole picture once more. Right-click `stellaris.exe`, open "Properties", go to "Compatibility", click "Change high DPI settings", tick "Override high DPI scaling behavior" and choose "Application".

## Compile it from source (most players can skip this)

You can just download the finished mod and play. This part is for people who want to change the code, or who don't trust the ready-made DLL and want to compile it themselves.

You need Windows, Python 3.12 or newer, and your own copy of Stellaris 4.6.2. The source comes with the redrawn icons, the backgrounds and the Selawik font. The scripts read everything else from your game folder.

```
pip install numpy scipy freetype-py==2.5.1
python tools/build.py --game "C:\Program Files (x86)\Steam\steamapps\common\Stellaris"
python tools/build_native.py
```

The second line builds the mod into `build/mod`, which takes about five minutes the first time. For the first few minutes it prints almost nothing, which is normal. It also works if you aren't subscribed to UI Overhaul Dynamic or Dark Blue UI Remake, but the fonts made for them will be missing and the version number will end in `-partial`. The third line compiles `version.dll` into `build/native` and needs the MSVC compiler.
How it works, and what's known about the engine, is written down in [docs/engine.md](docs/engine.md) (in Chinese).

## Sources and licences

- Nano Banana 3 redrew the icons from the game's originals. 20 of the icons and all of the backgrounds were upscaled with Real-ESRGAN instead.
- Noto Sans, Noto Sans CJK, Source Han Serif, Rounded Mgen+, Jura, Orbitron and Selawik are open-source fonts, used under the SIL Open Font License 1.1. The licences are in [licenses](licenses).
- `cg_16b`, the main font for English, German, French, Spanish and Portuguese, and `cg_34`, which Russian and Polish use for the names on the galaxy map and for the loading screen, were traced from a picture that comes with the game (Century Gothic by Monotype). Another font, `malgun_goth_24`, is drawn from Microsoft's Selawik.
  At a scale of 1.0, these letters are still the game's own pictures. Whatever comes from the game isn't covered by the licence above.
- Part of the algorithm that enlarges the icons comes from AMD's open-source FidelityFX Super Resolution 1 (MIT licence). Its copyright notice is in [licenses](licenses) too.
- The source code is released under the [MIT licence](LICENSE). Material and code that come from the game are not covered.
- The mod is free. Stellaris and all material that comes from it belong to Paradox Interactive.

## A few words from the author

I think this is the first thing I've ever published.

For years, blurry text at high resolutions has been one of the main things keeping me from enjoying this game (the biggest one is performance, of course). With how far AI has come in the last two years, even I can now quite easily solve all kinds of problems I run into. I think we're at another turning point, just like when smartphones were first taking off back when I was a kid.

If this mod helps you, then I've made a small contribution to the community of a game I love.

And lastly, I hope that one day we'll get to pick the Prosperous Unification origin on our real blue planet, too.
