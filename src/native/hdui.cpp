// hdui: lets Stellaris change its UI scale without a restart.  Built as version.dll (proxy) and loaded from the game folder.
// Everything runs on the game's main thread, from its own message poll, and only calls functions the game itself uses.
#include "win.h"
template <class T> static T &at(void *p, size_t off) { return *(T *)((u8 *)p + off); }

static u8 *g_base;

// --- log (next to the DLL) ------------------------------------------------------------------------------------------------
static wchar_t g_dir[600];
static void logf(const char *f, ...) {
    wchar_t p[620] = {}; put(p, g_dir); put(p, L"\\hdui.log"); SYSTEMTIME t; GetLocalTime(&t); char b[1100]; int n = wsprintfA(b, "%02d:%02d:%02d ", t.h, t.mi, t.s);
    n += wvsprintfA(b + n, f, (char *)(&f + 1)); b[n++] = '\r'; b[n++] = '\n'; DWORD w;
    static bool more; HANDLE h = CreateFileW(p, more ? 4 /*append*/ : 0x40000000, 3, nullptr, more ? 4 /*open or create*/ : 2 /*new*/, 128, nullptr); more = true; if (h != (HANDLE)-1) { WriteFile(h, b, n, &w, nullptr); CloseHandle(h); }
}

// --- live containers (windows and everything nested in them): recorded by their constructor and destructor -----------------
static u8 **g_set; static u32 g_mask, g_count; static volatile long g_lock;
static u8 *g_made[16384]; static int g_making = -1;                 // containers created while an interface file is read again
static void lock() { while (_InterlockedExchange(&g_lock, 1)) _mm_pause(); }
static void unlock() { _InterlockedExchange(&g_lock, 0); }
static u32 slot(u8 *p) { return (u32)(((u64)p >> 4) * 0x9E3779B97F4A7C15ull >> 40) & g_mask; }
static u32 find(u8 *p) { u32 i = slot(p); while (g_set[i] && g_set[i] != p) i = (i + 1) & g_mask; return i; }

static void on_create(u8 *c) {
    lock();
    if (g_count * 2 >= g_mask) {
        u8 **o = g_set; u32 n = o ? g_mask + 1 : 0; g_mask = o ? g_mask * 2 + 1 : 0x7FFF; g_set = (u8 **)VirtualAlloc(nullptr, (g_mask + 1) * 8ull, 0x3000, 4);
        for (u32 i = 0; i < n; i++) if (o[i]) g_set[find(o[i])] = o[i];
        if (o) VirtualFree(o, 0, 0x8000);
    }
    u32 i = find(c); if (!g_set[i]) { g_set[i] = c; g_count++; }
    if (g_making >= 0 && g_making < 16384) g_made[g_making++] = c;
    unlock();
}

static void on_destroy(u8 *c) {
    lock();
    if (g_set) {
        u32 i = find(c);
        if (g_set[i]) {
            g_count--;
            for (u32 j = i;;) {      // close the gap
                g_set[i] = nullptr;
                for (;;) { j = (j + 1) & g_mask; if (!g_set[j]) { unlock(); return; } u32 k = slot(g_set[j]); if (i <= j ? (i < k && k <= j) : (i < k || k <= j)) continue; break; }
                g_set[i] = g_set[j]; i = j;
            }
        }
    }
    unlock();
}

// Run code of ours in the middle of the game's: in + address of fn + out, then the n bytes it replaces (whole, position-independent instructions, >= 5 bytes), then back.
static bool inject(u8 *at_, int n, const void *fn, const u8 *in, int ni, const u8 *out, int no) {
    static u8 *mem; static int used; for (u8 *a = g_base - 0x10000; !mem && a > g_base - 0x70000000; a -= 0x10000) mem = (u8 *)VirtualAlloc(a, 4096, 0x3000, 0x40);      // within reach of a short jump
    if (!mem) return false;
    u8 *s = mem + used, *p = s; auto add = [&](const void *d, int k) { memcpy(p, d, k); p += k; }; auto jump = [](u8 *from, u8 *to) { int d = (int)(to - from - 5); *from = 0xE9; memcpy(from + 1, &d, 4); };
    add(in, ni); add(&fn, 8); add(out, no); add(at_, n); jump(p, at_ + n); used += 64;
    DWORD o; if (!VirtualProtect(at_, n, 0x40, &o)) return false;
    jump(at_, s); for (int i = 5; i < n; i++) at_[i] = 0x90; VirtualProtect(at_, n, o, &o); return true;
}
static bool detour(u8 *at_, int n, void (*fn)(u8 *)) {              // fn(this) at the start of a function: push the volatile registers, call, pop
    static const u8 in[] = {0x51, 0x52, 0x41, 0x50, 0x41, 0x51, 0x48, 0x83, 0xEC, 0x28, 0x48, 0xB8}, out[] = {0xFF, 0xD0, 0x48, 0x83, 0xC4, 0x28, 0x41, 0x59, 0x41, 0x58, 0x5A, 0x59}; return inject(at_, n, (void *)fn, in, 12, out, 12);
}

// --- the limits of "if_scaled_resolution" blocks: decided while an interface file is read, so remember which file asks for which --------
struct Limit { int w, h; char file[152]; };                         // the answer changes between size <= limit and size > limit; 0 = not asked
struct Open { u8 *file; char name[152]; };                          // the interface files being read: file object (the reader knows only this) and name
static Limit *g_limits; static int g_limit_count; enum { LIMITS = 4096 }; static Open g_open[64]; static int g_next;
static void on_open(u8 *file, u8 *name) {                           // constructor of a text file; the name is a std::string at +10h
    u64 n = at<u64>(name, 0x20); if (n < 5 || n > 151) return;
    const char *p = at<u64>(name, 0x28) > 15 ? at<const char *>(name, 0x10) : (char *)name + 0x10; if (p[n - 4] != '.' || p[n - 3] != 'g' || p[n - 2] != 'u' || p[n - 1] != 'i') return;
    lock(); int i = 0; while (i < 64 && g_open[i].file != file) i++;
    if (i == 64) i = g_next++ & 63;
    g_open[i].file = file; memcpy(g_open[i].name, p, n); g_open[i].name[n] = 0; unlock();
}
enum { WITH_DLL = 99999 };                                          // tools/hdgui.py: "min_width = 99999" marks what is only right with this DLL; true for every screen
static void on_limit(u8 *reader, int *number, int kind) {           // 0 min_width, 1 max_width, 2 min_height, 3 max_height
    int v = *number; if (v == WITH_DLL && !kind) { *number = 0; return; }
    u8 *file = at<u8 *>(reader, 0x30); int w = 0, h = 0; (kind < 2 ? w : h) = kind & 1 ? v : v - 1; lock();
    if (!g_limits) g_limits = (Limit *)VirtualAlloc(nullptr, LIMITS * sizeof(Limit), 0x3000, 4);
    for (auto &o : g_open) if (o.file == file) {
        int i = 0; while (i < g_limit_count && !(g_limits[i].w == w && g_limits[i].h == h && same(g_limits[i].file, o.name))) i++;
        if (i == g_limit_count && i < LIMITS) { Limit &l = g_limits[g_limit_count++]; l.w = w; l.h = h; memcpy(l.file, o.name, sizeof l.file); }
    }
    unlock();
}
static bool watch_limits(u32 rva, u8 kind) {                        // at "mov eax,[rsp+30h] / cmp [rbx+..],eax": rdi = the reader, [rsp+30h] = the number just read
    const u8 in[] = {0x48, 0x89, 0xF9, 0x48, 0x8D, 0x54, 0x24, 0x30, 0x41, 0xB8, kind, 0, 0, 0, 0x48, 0x83, 0xEC, 0x20, 0x48, 0xB8}, out[] = {0xFF, 0xD0, 0x48, 0x83, 0xC4, 0x20}; return inject(g_base + rva, 7, (void *)on_limit, in, sizeof in, out, sizeof out);
}

// --- game addresses (4.6.2 build 9281; the DLL stays inactive on any other build) -------------------------------------------
static const u32 BUILD_TIME = 0x6B12A621, BUILD_SIZE = 0x3A68000;               // TimeDateStamp and SizeOfImage of stellaris.exe
struct Size { int w, h; bool operator==(Size b) const { return w == b.w && h == b.h; } Size operator+(Size b) const { return {w + b.w, h + b.h}; } Size operator-(Size b) const { return {w - b.w, h - b.h}; } };
static u8 **g_gui, **g_manager, **g_files;                          // the GUI object, the graphics manager (+70h = settings), the hot-reload registry
static void (*g_layout)(u8 *gui, u64 *screen);                      // recomputes size, matrix and ratios from the screen size and the scale
static void (*g_relayout)(u8 *container, bool children);            // recomputes a container from its size and position rules and passes it on to its children
static Size *(*g_anchor)(Size *out, u64 size, u64 parent, int orientation, int origo);      // the point of the parent that an offset counts from
static void (*g_clear_fonts)(u8 *atlas); static void *(*g_add_font)(u8 *atlas, const void *config); static void *(*g_alloc)(u64); static bool (*g_overlay_device)();      // ImGui: ImFontAtlas::Clear, AddFont, MemAlloc, (re)create its Direct3D objects

enum { SCREEN = 0x28, VIRTUAL = 0x30, ROOT = 0xC0, SCALE = 0x8C, FONTS = 0x3D0,      // GUI object
       FONT_SCREEN = 0x60, FONT_CACHE = 0x14C0,                                       // font: its copy of the virtual size; 40 cached texts of 30h bytes, first field = key
       NODE_LOCAL = 0x60, NODE_NEXT = 0x78, NODE_CHILD = 0x80, NODE_PARENT = 0x90, NODE_DIRTY = 0xBA, V_INSERT_AFTER = 0xE8, V_REMOVE = 0xF0, NODE_POS = 0xCC, NODE_SCREEN = 0xD4, NODE_SIZE = 0x10C,      // view node
       C_LIST = 0x878, C_TYPE = 0xB18, NAME = 0x48, C_SHOW = 0x998, C_HIDE = 0x9C8, C_SHOW_RULE = 0xA28, C_HIDE_RULE = 0xA58, C_OFFSET = 0xA88, C_CLIP = 0xADC, C_TARGET = 0xAEC, C_OUTER_CLIP = 0xB68, C_FRAME = 0xB50, C_CONTENT = 0xB58, C_PARENT = 0xB60, C_ORIENTATION = 0xBD0, C_ORIGO = 0xBD4, C_FORCE = 0xBFC, V_MOVE = 0x30, V_PLACE = 0x38, C_DELETED = 0x40, C_VISIBLE = 0x41, C_SLIDE = 0xBC0, C_BASE = 0x38, V_HIDE = 0x78,           // container (SLIDE: 1 sliding in, 2 sliding out); the last two: its second base class, which can hide it
       SETTINGS = 0x70, GUI_SCALE = 0x12C };
static void on_overlay_frame(u8 *);

// --- input boxes: their text is drawn directly, their background is a window of its own next to them, "hd_bg_" + name (tools/hdgui.py) ---
// The program hides some of the boxes. It does not know about the background, so that has to follow.
enum { BOX_TYPE = 0x38, BOX_NODE = 0x2E0, BOX_OFF = 0x308, TYPE_FONT = 0x1B0, V_SHOW = 0x70 };
static const char *text(u8 *t, int at_) { return at<u64>(t, at_ + 24) > 15 ? at<const char *>(t, at_) : &at<char>(t, at_); }      // the characters of a string inside a definition
static void follow(u8 *box, int f) {
    u8 *type = at<u8 *>(box, BOX_TYPE), *node = at<u8 *>(box, BOX_NODE), *w = nullptr; if (!type || !node) return;
    const char *n = text(type, TYPE_FONT), *mark = "hd_edit_"; while (*mark && *n == *mark) n++, mark++;
    if (*mark) return;                                              // not one of ours
    lock(); for (u32 i = 0; g_set && i <= g_mask && !w; i++) if (g_set[i] && at<u8 *>(g_set[i], C_CONTENT) == node) w = g_set[i]; unlock();
    for (int i = 0; w && i < at<int>(w, C_LIST + 12); i++) {
        u8 *c = at<u8 **>(w, C_LIST)[i], *t = at<u8 *>(c, C_TYPE); if (!t) continue;
        const char *a = text(t, NAME), *b = "hd_bg_"; while (*b && *a == *b) a++, b++;
        if (!*b && same(a, text(type, NAME))) at<void (*)(u8 *)>(at<u8 *>(c, C_BASE), f)(c + C_BASE);
    }
}

// --- windows that are defined in more than one file ----------------------------------------------------------------------------
// The game keeps the definitions of windows by name, and the file that is read last wins. Mods use that: they define a window of the game again in a file of their own.
// So a file that is read again may only renew what belongs to it, and what other files have replaced has to stay. And if such a file gives another result, the window
// may be made by somebody who listens to the file that defined it first.
struct Over { char first[152], last[152]; };                        // "last" has replaced something of "first"
static Over *g_over; static int g_over_count; enum { OVERS = 1024, FILE_OF = 0x78, STORE = 0x110 };
static u8 *g_others[4096]; static int g_other_count = -1; static const char *g_again;      // while a file is read again: definitions of other files that it has just replaced
static u8 *store() { u8 *types = at<u8 *>(g_base, 0x339B5A8); return types ? types + STORE : nullptr; }
static bool same_file(const char *a, const char *b) { auto low = [](char c) { return c >= 'A' && c <= 'Z' ? (char)(c + 32) : c; }; while (*a && low(*a) == low(*b)) a++, b++; return *a == *b; }
static void on_define(u8 *in, u8 *, const char *name, u8 *type) {   // start of the function that puts a definition into a store; what was there before is not freed
    if (in != store() || !in || !name || !*name || !type) return;
    u8 *old = ((u8 *(*)(u8 *, const char *))(g_base + 0x1D7C8A0))(in, name); if (!old || old == type) return;
    const char *a = text(old, FILE_OF), *b = text(type, FILE_OF); auto fits = [](const char *t) { int n = 0; while (t[n]) n++; return n && n < 152; };
    if (g_other_count >= 0) { if (!same_file(a, g_again) && g_other_count < 4096) g_others[g_other_count++] = old; return; }
    if (same_file(a, b) || !fits(a) || !fits(b)) return;
    lock(); if (!g_over) g_over = (Over *)VirtualAlloc(nullptr, OVERS * sizeof(Over), 0x3000, 4);
    int i = 0; while (i < g_over_count && !(same(g_over[i].first, a) && same(g_over[i].last, b))) i++;
    if (g_over && i == g_over_count && i < OVERS) { Over &o = g_over[g_over_count++]; put(o.first, a); put(o.last, b); }
    unlock();
}
static int give_back() {                                            // after the file: the others get their names again
    int n = g_other_count; g_other_count = -1;
    for (int i = 0; i < n; i++) ((void (*)(u8 *, u8 *, const char *, u8 *))(g_base + 0x1D7CDF0))(store(), store() + 8, text(g_others[i], NAME), g_others[i]);
    return n;
}
static void on_box_show(u8 *box) { if (!at<u8>(box, BOX_OFF)) follow(box, V_SHOW); }
static void on_box_hide(u8 *box) { follow(box, V_HIDE); }
static const u32 VT_NODE = 0x25D54D8, VT_TEXT = 0x2798598;          // the two node classes that remember the virtual screen size
// a window's owner, as the window sees it (second base class, 38h into the object); here: the outliner's tabs and the observer's outliner
static const u32 VT_TAB = 0x26259D8, VT_OBSERVER_TAB = 0x26258E0; enum { C_OWNER = 0x60, TAB_WINDOW = 0x78 - 0x38, TAB_HEIGHT = 0xD4 - 0x38, TAB_DIRTY = 0xE0 - 0x38 };

static bool poke(u32 rva, const char *bytes, int n) { DWORD o; if (!VirtualProtect(g_base + rva, n, 0x40, &o)) return false; memcpy(g_base + rva, bytes, n); VirtualProtect(g_base + rva, n, o, &o); return true; }

// What the game has at the places that are changed below. All of them are checked before the first change: where another DLL has put a jump of its own,
// moving those bytes would send the game to a wrong address. Then this DLL does nothing at all.
static const struct { u32 at; const char *was; int n; } PLACES[] = {
    {0x1E3694B, "\x48\x8B\x49\x28", 4}, {0x1E369E8, "\x4C\x8B\x40\x28", 4}, {0x1E3716D, "\x4C\x8B\x40\x28", 4}, {0x118FE34, "\x0F\x84\xBB\x00\x00\x00", 6}, {0x1239FA3, "\x40\xB5\x01", 3},
    {0x1DC977C, "\x8B\x44\x24\x30\x39\x43\x10", 7}, {0x1DC97BC, "\x8B\x44\x24\x30\x39\x43\x10", 7}, {0x1DC97E9, "\x8B\x44\x24\x30\x39\x43\x14", 7}, {0x1DC9825, "\x8B\x44\x24\x30\x39\x43\x14", 7},
    {0x1D7B610, "\x48\x89\x5C\x24\x20", 5}, {0x1D7CDF0, "\x48\x89\x5C\x24\x18", 5}, {0x1DFEAA0, "\x40\x53\x48\x83\xEC\x20", 6}, {0x1DFEB20, "\x48\x83\xEC\x28\xC6\x41\x09\x00", 8}, {0x2068730, "\x48\x8B\xC4\x53\x56", 5},
    {0x1DD73E0, "\x48\x8B\xC4\x48\x89\x58\x10\x4C\x89\x40\x18\x48\x89\x48\x08", 15}, {0x1DD9440, "\x48\x89\x5C\x24\x08\x48\x89\x6C\x24\x10\x48\x89\x74\x24\x18", 15}};

static bool resolve() {
    u8 *nt = g_base + at<u32>(g_base, 0x3C); if (at<u32>(nt, 8) != BUILD_TIME || at<u32>(nt, 24 + 56) != BUILD_SIZE) { logf("made for another version of the game"); return false; }
    for (auto &p : PLACES) for (int i = 0; i < p.n; i++) if (g_base[p.at + i] != (u8)p.was[i]) { logf("another DLL has already changed the game at %X", p.at); return false; }
    g_gui = (u8 **)(g_base + 0x339B510); g_manager = (u8 **)(g_base + 0x339B050); g_files = (u8 **)(g_base + 0x384A830);
    g_layout = (decltype(g_layout))(g_base + 0x1DCB5A0); g_relayout = (decltype(g_relayout))(g_base + 0x1DDC310); g_anchor = (decltype(g_anchor))(g_base + 0x1DD7170);
    g_clear_fonts = (decltype(g_clear_fonts))(g_base + 0x20BABD0); g_add_font = (decltype(g_add_font))(g_base + 0x20B7C70); g_alloc = (decltype(g_alloc))(g_base + 0x2064D90); g_overlay_device = (decltype(g_overlay_device))(g_base + 0x1CECA90);
    // one element class gives its nodes the real screen size where all others use the virtual one: same result, but not distinguishable at scale 1
    static const u32 BOX[] = {0x1E3694B, 0x1E369E8, 0x1E3716D};
    for (u32 a : BOX) if (!poke(a + 3, "\x30", 1)) return false;
    if (!poke(0x118FE34, "\x66\x0F\x1F\x44\x00\x00", 6)) return false;      // date in the top bar: written even if the day is the same as before, because the bar may be a new one (was: je)
    if (!poke(0x1239FA3, "\x0F\x1F\x00", 3)) return false;         // settings screen: a new scale alone no longer asks for a restart (was: mov bpl, 1)
    static const u32 LIMIT_AT[] = {0x1DC977C, 0x1DC97BC, 0x1DC97E9, 0x1DC9825};
    for (int i = 0; i < 4; i++) if (!watch_limits(LIMIT_AT[i], (u8)i)) return false;
    if (!detour(g_base + 0x1D7B610, 5, (void (*)(u8 *))on_open) || !detour(g_base + 0x1D7CDF0, 5, (void (*)(u8 *))on_define)) return false;
    if (!detour(g_base + 0x1DFEAA0, 6, on_box_show) || !detour(g_base + 0x1DFEB20, 8, on_box_hide)) return false;
    return detour(g_base + 0x1DD73E0, 15, on_create) && detour(g_base + 0x1DD9440, 15, on_destroy) && detour(g_base + 0x2068730, 5, on_overlay_frame);
}

// --- the change itself ----------------------------------------------------------------------------------------------------
// nodes keep their place relative to their parent; only their copy of the screen size and the position that includes half of it change
static int fix_nodes(u8 *v, Size o, Size n) {
    int c = 0;
    for (; v; v = at<u8 *>(v, NODE_NEXT)) {
        u64 t = at<u64>(v, 0) - (u64)g_base;
        if ((t == VT_NODE || t == VT_TEXT) && at<short>(v, NODE_SCREEN) == o.w && at<short>(v, NODE_SCREEN + 2) == o.h) {
            float *q = &at<float>(v, NODE_POS), *l = &at<float>(v, NODE_LOCAL); c++;
            if (q[0] == l[0] + o.w * .5f && q[1] == o.h * .5f - l[1]) {
                q[0] += (float)(n.w / 2 - o.w / 2); q[1] += (float)(n.h / 2 - o.h / 2); l[0] = q[0] - n.w * .5f; l[1] = n.h * .5f - q[1]; at<u8>(v, NODE_DIRTY) = 1;
            }
            at<short>(v, NODE_SCREEN) = (short)n.w; at<short>(v, NODE_SCREEN + 2) = (short)n.h;
        }
        if (t == VT_NODE && at<Size>(v, NODE_SIZE) == o) at<Size>(v, NODE_SIZE) = n;      // full-screen layers
        if (u8 *k = at<u8 *>(v, NODE_CHILD)) c += fix_nodes(k, o, n);
    }
    return c;
}

enum { RULE, MOVED, LISTED, LOST };                                 // how a window got its place: from its position rule, from the program, from the list it sits in; or its parent is gone
struct Item { u8 *c; Size at, anchor, frame, content; short depth; char form; bool nested; };
static Size anchor(u8 *c) { Size a; g_anchor(&a, at<u64>(at<u8 *>(c, C_FRAME), NODE_SIZE), at<u64>(at<u8 *>(c, C_PARENT), NODE_SIZE), at<int>(c, C_ORIENTATION), at<int>(c, C_ORIGO)); return a; }
static Size place(u8 *c) { float *l = &at<float>(at<u8 *>(c, C_FRAME), NODE_LOCAL); auto r = [](float v) { int i = (int)(v += .6f); return i > v ? i - 1 : i; }; return {r(l[0]), r(-l[1])}; }      // half a pixel less than asked for where the screen size is odd
static void call(u8 *c, int f, Size p) { at<u8>(c, C_FORCE) = 1; at<void (*)(u8 *, Size)>(at<u8 *>(c, 0), f)(c, p); }      // without the flag a position equal to the old offset is ignored

// The engine's own relayout goes through everything inside. All rules in there depend on the size of the container only, and going through
// them would reset what the program has moved since: so stop where the size stays the same.
static int lay_out(u8 *c) {
    static const struct { short list, resize; } ELEMENTS[] = {{0x668, 0x388}, {0x698, 0x3B8}, {0x6F8, 0x2A8}, {0x728, 0x308}, {0x758, 0x288}, {0x788, 0x48}};      // buttons, icons, texts ...
    Size &f = at<Size>(at<u8 *>(c, C_FRAME), NODE_SIZE), &k = at<Size>(at<u8 *>(c, C_CONTENT), NODE_SIZE), f0 = f, k0 = k; g_relayout(c, false);
    if (f == f0 && k == k0) return 0;
    int done = 1;
    for (auto &e : ELEMENTS) for (int i = 0; i < at<int>(c, e.list + 12); i++) { u8 *x = at<u8 **>(c, e.list)[i]; Size s = k; at<void (*)(u8 *, Size *)>(at<u8 *>(x, 0), e.resize)(x, &s); }
    for (int i = 0; i < at<int>(c, C_LIST + 12); i++) done += lay_out(at<u8 **>(c, C_LIST)[i]);
    return done;
}

static const int CLIPS[] = {C_CLIP, C_OUTER_CLIP};
static const char *const ALWAYS[] = {"interface/select_empire_design.gui", "interface/customize_species.gui", "interface/frontend.gui", "interface/frontend_dlc.gui"};      // to be read again after every change: the program lays their windows out while it creates them

// The new windows of a file appear on top of all others, and the old ones are deleted later: put each new one where the old one of the same name is.
// Some are made visible although the old one was hidden (the list of DLCs in the main menu, species, fleet manager): hide them again. This is how the
// game itself hides a window that it has just made again. The function that is used to close a window (virtual, base +78h) lets the parts inside fade out one by one, and then they
// are missing when the window is opened the next time. A window that is just sliding out (closed a moment ago) counts as hidden.
// Several windows may have the same name (the ship designer and the one for space fauna, the outliner's tabs): what belongs together has the same owner.
struct Window { u8 *node, *owner; u32 name; bool used, hidden; };
static Window window(u8 *c, u8 *root) {
    u8 *f = at<u8 *>(c, C_FRAME), *t = at<u8 *>(c, C_TYPE); if (!f || !t || at<u8>(c, C_DELETED) || at<u8 *>(f, NODE_PARENT) != root) return {};
    u64 n = at<u64>(t, NAME + 16); const char *p = text(t, NAME); u32 h = 2166136261u; for (u64 i = 0; i < n && i < 200; i++) h = (h ^ (u8)p[i]) * 16777619u;
    return {f, at<u8 *>(c, C_OWNER), h, false, !at<u8>(c, C_VISIBLE) || at<int>(c, C_SLIDE) == 2};
}
static void hide(u8 *c) { ((void (*)(u8 *))(g_base + 0x1DE1990))(c); }
// Reading a file again takes two steps, as in the game's own hot reload: its definitions, then all who made windows from it make them anew. The definitions
// of all files come first, because windows also use definitions from other files.
struct Name { int owner, x; u64 y; const char *p; u64 z, size, capacity; Name(const char *s) : owner(0), x(0), y(0), p(s), z(0), size(0) { while (s[size]) size++; capacity = size < 16 ? 16 : size; } };      // the game's string class
static int read_again(const char *file) {
    Name name(file); u8 text[0x140], reader[0x3C0], *types = at<u8 *>(g_base, 0x339B5A8); auto f = [](u32 rva) { return (u64(*)(void *, void *, u64, u64))(g_base + rva); };
    at<u8>(types, 0x318) = 1; f(0x1D7B610)(text, &name, 0, 0); at<u8 *>(text, 0) = g_base + 0x2785E40; f(0x1D72F20)(reader, text, 0, 0);      // 1 = replace what exists
    g_again = file; g_other_count = 0; at<void (*)(u8 *, u8 *)>(at<u8 *>(types, 0), 0x18)(types, reader); int kept = give_back();
    f(0x1DD0490)(types, nullptr, 0, 0); at<u8>(types, 0x318) = 0; f(0x1D73090)(reader, nullptr, 0, 0); f(0x1D7BA30)(text, nullptr, 0, 0); return kept;
}
// A window class makes its windows again. Four of these functions of the game have faults that nobody meets who does not write mods:
// - the research window (10FF530) opens the list of physics technologies even if no list was open (view +78h: the window, +A8h: the list to choose from, +B0h: the list of
//   finished ones; no list open should be area 3, the function starts with 0): close it again.
// - the ship designers' (11CFA00, three classes) keeps a plain pointer to the design on show, throws the windows away and the design with them, and then reads it: a crash as soon as a
//   design has been chosen. So hold the design meanwhile, the way the game does when it copies the pointer: +610h = its counter (users +8, watchers +12; virtual
//   functions: 0 destroy the design, 1 free the memory).
// - the empire editor's page of name lists (vtable 14264B010) writes its examples only when another list is chosen (+3A0h: the one on show, 143357C98 = none): in the new
//   window they stay "???". So let it write them once more; 1415EC380(page, false) does not pick others.
// - the planet window (13148B0) and the synaptic lathe (13DD6A0) forget which slot was chosen, but open the panel for it again (+390h: 5 zones, 7 buildings, 8 to 10 districts
//   and what they are made into), and its list stays empty. Close it the way the game does when another tab is chosen: no panel, then virtual function D8h.
// One more is harmless: the window with the other players of the same empire (11B38D0, part of main.gui) is made twice, and the first one stays, hidden and empty.
// Do not delete it: the object at +80h, which knows the window's shortcuts and focus, still has its address, and that would only be used in a co-op game.
static void make_windows(u8 *who) {
    auto f = at<bool (*)(u8 *)>(at<u8 *>(who, 0), 0x10); u8 *hold = (u8 *)f == g_base + 0x11CFA00 ? at<u8 *>(who, 0x610) : nullptr;
    auto open = [&](int list) { u8 *c = at<u8 *>(who, list); return c && at<u8>(c, C_VISIBLE); }; bool closed = (u8 *)f == g_base + 0x10FF530 && at<u8 *>(who, 0x78) && !open(0xA8) && !open(0xB0);
    if (hold) _InterlockedIncrement(&at<long>(hold, 8));
    f(who);
    int panel = (u8 *)f == g_base + 0x13148B0 || (u8 *)f == g_base + 0x13DD6A0 ? at<int>(who, 0x390) : 0;
    if (panel == 5 || (panel >= 7 && panel <= 10)) { at<int>(who, 0x390) = 0; at<void (*)(u8 *)>(at<u8 *>(who, 0), 0xD8)(who); }
    if (closed && open(0xA8)) hide(at<u8 *>(who, 0xA8));
    if (at<u64>(who, 0) - (u64)g_base == 0x264B010 && at<u8 *>(who, 0x78) && at<u8 *>(who, 0x3A0) != at<u8 *>(g_base, 0x3357C98)) ((void (*)(u8 *, bool))(g_base + 0x15EC380))(who, false);
    if (!hold || _InterlockedDecrement(&at<long>(hold, 8))) return;
    at<void (*)(u8 *)>(at<u8 *>(hold, 0), 0)(hold); if (!_InterlockedDecrement(&at<long>(hold, 12))) at<void (*)(u8 *)>(at<u8 *>(hold, 0), 8)(hold);
}
static void make_again(u8 *root, const char *file) {
    static Window was[2048]; u8 *files = *g_files; int n = 0, k = 0; if (!files) return;
    Name name(file); u8 *e; ((void (*)(u8 *, u8 **, Name *))(g_base + 0x1C00620))(files + 8, &e, &name); if (e == at<u8 *>(files, 8)) return;      // nobody
    lock(); for (u32 i = 0; g_set && i <= g_mask && n < 2048; i++) if (g_set[i]) { was[n] = window(g_set[i], root); if (was[n].node) n++; }
    g_making = 0; unlock();
    for (u8 *v = at<u8 *>(root, NODE_CHILD); v; v = at<u8 *>(v, NODE_NEXT)) for (int i = k; i < n; i++) if (was[i].node == v) { Window w = was[i]; was[i] = was[k]; was[k++] = w; break; }      // from bottom to top
    for (u8 *l = at<u8 *>(at<u8 *>(e, 0x50), 0); l != at<u8 *>(e, 0x50); l = at<u8 *>(l, 0)) make_windows(at<u8 *>(l, 0x10));
    lock(); int m = g_making; g_making = -1; int o = 0; for (int i = 0; i < m; i++) if (g_set[find(g_made[i])] == g_made[i]) g_made[o++] = g_made[i]; unlock();
    for (int i = 0; i < o; i++) {
        Window w = window(g_made[i], root); if (!w.node) continue;
        int best = -1, twins = 0; auto fit = [&](int j) { return was[j].used ? 0 : w.owner && was[j].owner == w.owner ? 2 : 1; };
        for (int j = 0; j < n; j++) if (was[j].name == w.name && (!twins++ || fit(j) > fit(best))) best = j;
        if (best < 0) continue;
        if (fit(best) + (twins == 1) >= 2 && was[best].hidden && !w.hidden) hide(g_made[i]);
        was[best].used = true; at<bool (*)(u8 *)>(at<u8 *>(w.node, 0), V_REMOVE)(w.node); at<void (*)(u8 *, u8 *)>(at<u8 *>(w.node, 0), V_INSERT_AFTER)(w.node, was[best].node);
    }
}

// for pointers the engine may have left behind
static bool readable(void *p) { struct { u64 base, whole; DWORD first, part; u64 size; DWORD state, prot, type, pad; } m; return p && VirtualQuery(p, &m, sizeof m) && m.state == 0x1000 && !(m.prot & 0x101); }

static void set_scale(u8 *gui, float scale) {
    Size o = at<Size>(gui, VIRTUAL); u64 screen = at<u64>(gui, SCREEN); u8 *root = gui + ROOT; int forms[4] = {}, fonts = 0, nodes, deep = 0, resized = 0, moved = 0, files = 0;
    u64 t0 = GetTickCount64();
    // 1. note how every window is placed now
    lock(); u32 m = 0, total = g_count; Item *it = (Item *)VirtualAlloc(nullptr, (total + 1) * sizeof(Item), 0x3000, 4); u32 *index = (u32 *)VirtualAlloc(nullptr, (g_mask + 1) * 4ull, 0x3000, 4);
    if (g_set) for (u32 i = 0; i <= g_mask; i++) if (g_set[i] && at<u8 *>(g_set[i], C_FRAME) && at<u8 *>(g_set[i], C_PARENT) && !at<u8>(g_set[i], C_DELETED)) { index[i] = m + 1; it[m++].c = g_set[i]; }
    auto exists = [&](u8 *p) { for (u32 j = 0; j < m; j++) if (at<u8 *>(it[j].c, C_CONTENT) == p || at<u8 *>(it[j].c, C_FRAME) == p) return true; return false; };
    for (u32 i = 0; i < m; i++) {
        Item &e = it[i]; u8 *c = e.c, *f = at<u8 *>(c, C_FRAME), *p = at<u8 *>(c, C_PARENT), *np = at<u8 *>(f, NODE_PARENT); e.frame = at<Size>(f, NODE_SIZE); e.content = at<Size>(at<u8 *>(c, C_CONTENT), NODE_SIZE);
        for (int j = 0; j < at<int>(c, C_LIST + 12); j++) if (u32 x = index[find(at<u8 **>(c, C_LIST)[j])]) it[x - 1].nested = true;
        if (np != p && p != root && !exists(p)) { e.form = LOST; forms[LOST]++; continue; }      // taken out of a window that has been deleted since, and forgotten (the fleet window's automation settings, one each time that window is made again)
        Size a = anchor(c), off = at<Size>(c, C_OFFSET); e.at = place(c);
        for (u8 *q = p; q && e.depth < 60; q = at<u8 *>(q, NODE_PARENT)) e.depth++;
        if (e.depth > deep) deep = e.depth;
        e.form = e.at == a + off ? RULE : np && np != p && !(at<Size>(np, NODE_SIZE) == at<Size>(p, NODE_SIZE)) ? LISTED : MOVED; e.anchor = a; forms[e.form]++;
    }
    unlock();
    // 2. screen size, matrix, fonts
    at<u64>(gui, VIRTUAL) = screen; at<float>(gui, SCALE) = scale; g_layout(gui, &screen);      // the function divides VIRTUAL by the scale
    Size n = at<Size>(gui, VIRTUAL); u8 **tab = at<u8 **>(gui, FONTS + 8); int k = at<int>(gui, FONTS + 4);
    for (int i = 0; i < k; i++) for (u8 *e = tab[i]; e; e = at<u8 *>(e, 8)) { u8 *f = at<u8 *>(e, 0); at<Size>(f, FONT_SCREEN) = n; for (int j = 0; j < 40; j++) at<u32>(f, FONT_CACHE + j * 0x30) = 0; fonts++; }
    // 3. all nodes; the sizes of the containers' own nodes follow from their rules in step 4
    for (u32 i = 0; i < m; i++) at<Size>(at<u8 *>(it[i].c, C_FRAME), NODE_SIZE) = at<Size>(at<u8 *>(it[i].c, C_CONTENT), NODE_SIZE) = {-1, -1};
    for (u8 *v = at<u8 *>(root, NODE_CHILD); v; v = at<u8 *>(v, NODE_NEXT)) if (at<u64>(v, 0) - (u64)g_base == VT_NODE && at<Size>(v, NODE_SIZE).w > 0) {      // single texts on the bare screen: same distance from the nearer edge
        float *l = &at<float>(v, NODE_LOCAL), *q = &at<float>(v, NODE_POS); Size by = {l[0] > o.w * .5f ? n.w - o.w : 0, -l[1] > o.h * .5f ? n.h - o.h : 0}; l[0] += by.w; l[1] -= by.h; q[0] += by.w; q[1] += by.h; at<u8>(v, NODE_DIRTY) = 1;
    }
    nodes = fix_nodes(at<u8 *>(root, NODE_CHILD), o, n);
    for (u32 i = 0; i < m; i++) for (int j = 0; j < 2; j++) {        // windows that are not in the tree now
        u8 *f = at<u8 *>(it[i].c, C_FRAME + 8 * j); if (at<short>(f, NODE_SCREEN) != o.w || at<short>(f, NODE_SCREEN + 2) != o.h) continue;
        u8 *x = at<u8 *>(f, NODE_NEXT); at<u8 *>(f, NODE_NEXT) = nullptr; nodes += fix_nodes(f, o, n); at<u8 *>(f, NODE_NEXT) = x;
    }
    for (u32 i = 0; i < m; i++) { at<Size>(at<u8 *>(it[i].c, C_FRAME), NODE_SIZE) = it[i].frame; at<Size>(at<u8 *>(it[i].c, C_CONTENT), NODE_SIZE) = it[i].content; }
    // 4. sizes first, then the places, outer windows first. Moving a window also renews what it lets show of its content, so all of them are "moved".
    struct Rect { Size a, b; }; for (u32 i = 0; i < m; i++) for (int f : CLIPS) { Rect &r = at<Rect>(it[i].c, f); if (r.a == Size{0, 0} && r.b == o) r.b = n; }
    for (int d = 0; d <= deep; d++) for (u32 i = 0; i < m; i++) if (it[i].depth == d && !it[i].nested && it[i].form != LOST) resized += lay_out(it[i].c);
    for (int d = 0; d <= deep; d++) for (u32 i = 0; i < m; i++) if (it[i].depth == d && it[i].form < LISTED) {
        Item &e = it[i]; u8 *c = e.c; Size a = anchor(c), by = a - e.anchor; bool same = by == Size{0, 0}; if (e.nested && same) continue;
        if (!same) {                                                // windows that slide in and out remember both ends as absolute places
            for (int k = 0; k < 2; k++) { Size &s = at<Size>(c, k ? C_HIDE : C_SHOW), &r = at<Size>(c, k ? C_HIDE_RULE : C_SHOW_RULE); if (r == s && !(e.anchor == Size{0, 0})) r = s + by; s = s + by; }
            Size &t = at<Size>(c, C_TARGET); t = t + by; moved++;
        }
        if (e.form == RULE) call(c, V_PLACE, at<Size>(c, C_OFFSET)); else call(c, V_MOVE, e.at + by);      // MOVED: same distance from the anchor as before
    }
    VirtualFree(it, 0, 0x8000); VirtualFree(index, 0, 0x8000);
    // 5. the outliner's tabs work out their greatest height only when they are created: screen height - margin - top
    lock(); for (u32 i = 0; g_set && i <= g_mask; i++) if (g_set[i] && !at<u8>(g_set[i], C_DELETED)) {
        u8 *c = g_set[i], *p = at<u8 *>(c, C_OWNER); u64 t = readable(p) ? at<u64>(p, 0) - (u64)g_base : 0;
        if ((t == VT_TAB || t == VT_OBSERVER_TAB) && at<u8 *>(p, TAB_WINDOW) == c) { at<int>(p, TAB_HEIGHT) += n.h - o.h; at<u8>(p, TAB_DIRTY) = 1; }
    }
    unlock();
    // 6. read files again whose conditions now give a different result
    static const char *list[1024]; auto want = [&](const char *f) { for (int i = 0; i < files; i++) if (same(list[i], f)) return; if (files < 1024) list[files++] = f; };
    for (const char *f : ALWAYS) want(f);
    for (int i = 0; i < g_limit_count; i++) { Limit &l = g_limits[i]; if ((l.h && (o.h <= l.h) != (n.h <= l.h)) || (l.w && (o.w <= l.w) != (n.w <= l.w))) want(l.file); }
    int read = files, kept = 0; for (int i = 0; i < read; i++) kept += read_again(list[i]);
    for (int i = 0; i < files; i++) for (int j = 0; j < g_over_count; j++) if (same_file(g_over[j].last, list[i])) want(g_over[j].first);
    for (int i = 0; i < files; i++) for (int k = same(list[i], "interface/ship_designer.gui") ? 2 : 1; k--;) make_again(root, list[i]);      // the ship designer's 3D view takes the size of the window that was there before
    logf("scale %d%%: %dx%d -> %dx%d, %d fonts, %d nodes, %d windows (%d by rule, %d moved, %d in lists, %d lost): %d resized, %d moved; %d files (%d definitions left to other files), %d ms", (int)(scale * 100 + .5f), o.w, o.h, n.w, n.h, fonts, nodes, m, forms[0], forms[1], forms[2], forms[3], resized, moved, read, kept, (int)(GetTickCount64() - t0));
}

// --- the debug window (Dear ImGui 1.85): fonts and style at the UI scale ----------------------------------------------------
// Runs at the start of ImGui's NewFrame, where changing fonts is allowed. Latin text in Consolas, in the size of ImGui's own font (13 px, 7 px per
// letter); for languages it has no letters for, a second font is merged in with the characters of the language's Windows code page.
static const struct { const char *lang; const wchar_t *font; u16 page; float size; } SCRIPTS[] = {      // size: font height per em
    {"l_simp_chinese", L"msyh.ttc", 936, 1.32f}, {"l_japanese", L"YuGothM.ttc", 932, 1.102f}, {"l_korean", L"malgun.ttf", 949, 1.33f}};
static const u8 SIZES[][2] = {{2, 4}, {6, 7}, {11, 11}, {13, 13}, {15, 17}, {19, 34}, {36, 36}, {42, 45}};      // the floats of ImGuiStyle that are lengths
struct FontConfig { void *data; int size; bool owned; int face; float px; int over_x, over_y; bool snap; float extra[2], offset[2]; const u16 *ranges; float min, max; bool merge; u32 flags; float weight; u16 ellipsis; char name[40]; void *font; };
static_assert(sizeof(FontConfig) == 0x88, "ImFontConfig");

static const u16 *letters(u16 page) {       // all characters of a double-byte code page's basic set, as ImGui ranges
    static u16 *r; if (r) return r;
    u8 *has = (u8 *)VirtualAlloc(nullptr, 0x50000, 0x3000, 4); if (!has) return nullptr;
    r = (u16 *)(has + 0x10000);
    for (int a = 0x81; a < 0xFE; a++) for (int b = 0x40; b < 0xFF; b++) {
        if (page != 932 ? a < 0xA1 || b < 0xA1 || (page == 936 && a > 0xF7) : (a > 0x9F && a < 0xE0) || a > 0xEA) continue;      // GB 2312, KS X 1001, JIS X 0208
        char c[2] = {(char)a, (char)b}; wchar_t w; if (MultiByteToWideChar(page, 8, c, 2, &w, 1) == 1 && w >= 0x2000 && (w < 0xE000 || w >= 0xF900)) has[w] = 1;
    }
    int n = 0; for (int i = 0x2000; i < 0xFFFF; i++) if (has[i] && !has[i - 1]) { r[n++] = (u16)i; while (has[i + 1]) i++; r[n++] = (u16)i; }
    return r;
}

static bool add_font(u8 *atlas, const wchar_t *file, float px, const u16 *ranges, bool merge, const char *name) {
    wchar_t p[320] = {}; GetWindowsDirectoryW(p, 280); put(p, L"\\Fonts\\"); put(p, file); HANDLE h = CreateFileW(p, 0x80000000, 1, nullptr, 3, 128, nullptr); if (h == (HANDLE)-1) return false;
    FontConfig c; memset(&c, 0, sizeof c); c.size = (int)GetFileSize(h, nullptr); c.data = g_alloc(c.size); DWORD got = 0; ReadFile(h, c.data, c.size, &got, nullptr); CloseHandle(h);
    c.owned = c.snap = true; c.px = px; c.over_x = c.over_y = 1; c.ranges = ranges; c.max = 3.4e38f; c.merge = merge; c.weight = 1; c.ellipsis = 0xFFFF; for (int i = 0; name[i]; i++) c.name[i] = name[i];
    g_add_font(atlas, &c); return true;
}

static void on_overlay_frame(u8 *) {
    u8 *ctx = at<u8 *>(g_base, 0x2B21E18), *gui = *g_gui; if (!ctx || !gui || at<int (*)()>(g_base, 0x2A42980)() != 1) return;      // 1 = Direct3D 11
    u8 *atlas = at<u8 *>(ctx, 8 + 0xA0); float s = at<float>(gui, SCALE), *style = &at<float>(ctx, 0x1560); char name[40]; wsprintfA(name, "hdui %d", (int)(s * 1000 + .5f));
    const char *now = at<int>(atlas, 0x68) ? at<FontConfig *>(atlas, 0x70)->name : ""; static float plain[50]; static bool off; if (off || same(name, now)) return;
    u64 t0 = GetTickCount64();
    if (!(now[0] == 'h' && now[1] == 'd' && now[2] == 'u')) memcpy(plain, style, sizeof plain);        // a new overlay: its style is not scaled yet
    else {                                                          // its open windows grow or shrink too, and stay on the screen
        int old = 0; for (const char *c = now + 5; *c; c++) old = old * 10 + *c - '0';
        float k = s * 1000 / old, *screen = &at<float>(ctx, 0x10); auto by = [&](float v) { return (float)(int)(v * k + .5f); };
        for (int i = 0; i < at<int>(ctx, 0x1BB0); i++) {
            u8 *w = at<u8 **>(ctx, 0x1BB8)[i]; float *pos = &at<float>(w, 0x10), *size = pos + 2, *full = pos + 4; if (at<u32>(w, 12) & 1 << 24) continue;      // child windows follow by themselves
            for (int j = 0; j < 2; j++) { size[j] = by(size[j]); full[j] = by(full[j]); pos[j] = by(pos[j]); float room = screen[j] - size[j]; if (pos[j] > room) pos[j] = room > 0 ? room : 0; }
        }
    }
    static const u16 LATIN[] = {0x20, 0x52F, 0x1E00, 0x20CF, 0x2100, 0x27BF, 0}; float px = (float)(int)(13 * s + .5f); if ((int)(px * .55f + .5f) > (int)(7 * s + .5f)) px--;
    g_clear_fonts(atlas); if (!add_font(atlas, L"consola.ttf", px, LATIN, false, name)) { off = true; logf("no font for the debug window"); }      // (without any font ImGui adds its own)
    else for (auto &l : SCRIPTS) if (same(l.lang, (char *)g_base + 0x384A250)) add_font(atlas, l.font, px * l.size, letters(l.page), true, l.lang);
    if (!off) for (auto &r : SIZES) for (int i = r[0]; i <= r[1]; i++) style[i] = plain[i] < 1e6f ? (float)(int)(plain[i] * s) : plain[i];
    g_overlay_device(); logf("debug window: %d%%, font %d px, %d ms", (int)(s * 100 + .5f), (int)px, (int)(GetTickCount64() - t0));
}

#ifdef STRICT
// Test build (build_native.py OUTDIR --strict): from the first change of the scale on, memory that the game gives back is filled with DDh and kept for a while.
// So whoever still uses a window or anything else that was thrown away crashes at once, and not just once in a while.
extern "C" i64 _InterlockedExchange64(i64 volatile *, i64);
#pragma intrinsic(_InterlockedExchange64)
static BOOL(WINAPI *g_heap_free)(HANDLE, DWORD, void *); static i64 *g_kept; static volatile long g_kept_at; static bool g_strict;
static BOOL WINAPI strict_free(HANDLE h, DWORD flags, void *p) {
    u64 n = g_strict && p && h == GetProcessHeap() ? HeapSize(h, 0, p) : ~0ull; if (n > 1 << 20) return g_heap_free(h, flags, p);
    memset(p, 0xDD, n); void *old = (void *)_InterlockedExchange64(&g_kept[_InterlockedIncrement(&g_kept_at) & 0xFFFFF], (i64)p); return !old || g_heap_free(h, 0, old);
}
#endif

static DWORD g_thread;
static void tick() {
    if (g_thread && GetCurrentThreadId() != g_thread) return;
    u8 *gui = *g_gui, *m = *g_manager; if (!gui || !m) return;
    u8 *set = at<u8 *>(m, SETTINGS); if (!set) return;
    float want = at<float>(set, GUI_SCALE); if (want == at<float>(gui, SCALE) || !(want >= .5f && want <= 5.f)) return;
    g_thread = GetCurrentThreadId();
#ifdef STRICT
    g_strict = true;
#endif
    set_scale(gui, want);
}

// --- hook: import table entry of PeekMessageW -----------------------------------------------------------------------------
static BOOL(WINAPI *g_peek)(MSG *, HANDLE, u32, u32, u32);
static BOOL WINAPI peek(MSG *m, HANDLE h, u32 a, u32 b, u32 f) { tick(); return g_peek(m, h, a, b, f); }

static bool hook(const char *name, void *fn, void **old) {
    u8 *nt = g_base + at<u32>(g_base, 0x3C); u32 dir = at<u32>(nt, 24 + 112 + 8);
    for (u32 *d = (u32 *)(g_base + dir); d[3]; d += 5) {
        u64 *n = (u64 *)(g_base + (d[0] ? d[0] : d[4])), *t = (u64 *)(g_base + d[4]);
        for (; *n; n++, t++) {
            if (*n >> 63 || !same((char *)g_base + *n + 2, name)) continue;
            DWORD p; if (!VirtualProtect(t, 8, 4, &p)) return false;
            *old = (void *)*t; *t = (u64)fn; VirtualProtect(t, 8, p, &p); return true;
        }
    }
    return false;
}

// --- version.dll exports, passed on to the system's own copy --------------------------------------------------------------
static void *real(const char *name) {
    static HANDLE h; if (!h) { wchar_t p[320] = {}; GetSystemDirectoryW(p, 280); put(p, L"\\version.dll"); h = LoadLibraryW(p); }
    return GetProcAddress(h, name);
}
typedef u64 A;
#define FWD(N, P, C) extern "C" __declspec(dllexport) u64 N P { static u64(*f) P; if (!f) f = (decltype(f))real(#N); return f ? f C : 0; }
#define P2 (A a, A b)
#define P3 (A a, A b, A c)
#define P4 (A a, A b, A c, A d)
#define P5 (A a, A b, A c, A d, A e)
#define P8 (A a, A b, A c, A d, A e, A g, A h, A i)
FWD(GetFileVersionInfoA, P4, (a, b, c, d)) FWD(GetFileVersionInfoW, P4, (a, b, c, d)) FWD(GetFileVersionInfoByHandle, P4, (a, b, c, d))
FWD(GetFileVersionInfoExA, P5, (a, b, c, d, e)) FWD(GetFileVersionInfoExW, P5, (a, b, c, d, e)) FWD(GetFileVersionInfoSizeA, P2, (a, b)) FWD(GetFileVersionInfoSizeW, P2, (a, b))
FWD(GetFileVersionInfoSizeExA, P3, (a, b, c)) FWD(GetFileVersionInfoSizeExW, P3, (a, b, c)) FWD(VerQueryValueA, P4, (a, b, c, d)) FWD(VerQueryValueW, P4, (a, b, c, d))
FWD(VerFindFileA, P8, (a, b, c, d, e, g, h, i)) FWD(VerFindFileW, P8, (a, b, c, d, e, g, h, i)) FWD(VerInstallFileA, P8, (a, b, c, d, e, g, h, i)) FWD(VerInstallFileW, P8, (a, b, c, d, e, g, h, i))
FWD(VerLanguageNameA, P3, (a, b, c)) FWD(VerLanguageNameW, P3, (a, b, c))

static bool same_name(const wchar_t *path, const wchar_t *name) {
    const wchar_t *s = path; for (const wchar_t *p = path; *p; p++) if (*p == '\\') s = p + 1;
    for (; *s && *name; s++, name++) if ((*s >= 'A' && *s <= 'Z' ? *s + 32 : *s) != *name) return false;
    return !*s && !*name;
}

extern "C" BOOL WINAPI DllMain(HANDLE self, DWORD why, void *) {
    if (why != 1) return 1;
    DisableThreadLibraryCalls(self); GetModuleFileNameW(self, g_dir, 520); wchar_t *s = g_dir; for (wchar_t *p = g_dir; *p; p++) if (*p == '\\') s = p; *s = 0;
    wchar_t exe[620] = {}; GetModuleFileNameW(nullptr, exe, 600); if (!same_name(exe, L"stellaris.exe")) return 1;      // the launcher's installer in the same folder loads this file too: only pass its calls on
    g_base = (u8 *)GetModuleHandleW(nullptr); bool ok = resolve() && hook("PeekMessageW", (void *)peek, (void **)&g_peek);
#ifdef STRICT
    g_kept = (i64 *)VirtualAlloc(nullptr, 8 << 20, 0x3000, 4); ok = ok && g_kept && hook("HeapFree", (void *)strict_free, (void **)&g_heap_free); logf("STRICT test build");
#endif
    logf("loaded, %s", ok ? "active" : "inactive"); return 1;
}
