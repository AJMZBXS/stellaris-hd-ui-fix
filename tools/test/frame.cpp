// The clock of tools/test/frame.py: loaded into a test game, it notes what is drawn in one frame and how long the graphics card works on every draw.
// Direct3D is called through the tables of functions of its objects (no Windows SDK): the numbers are the places in ID3D11Device, ID3D11DeviceContext and IDXGISwapChain.
#include "../../src/native/win.h"
typedef long HR; struct Desc { u32 w, h, mips, layers, fmt, samples, quality, usage, bind, cpu, misc; }; struct Data { const u8 *p; u32 pitch, slice; };
template <class R, class... A> static R call(void *o, int i, A... a) { return ((R(*)(void *, A...))(*(void ***)o)[i])(o, a...); }
static void drop(void *o) { if (o) call<u32>(o, 2); }

struct Item { int shader, texture; u32 what, n, w, h, fmt, bind, to_w, to_h, box[4]; u64 pixels, begin, end; };      // what: the function (12, 13, 20, 21 draw), n: vertices; box: left, top, right, bottom
struct Texture { u64 hash; u32 w, h, fmt, mips, n, pad; };                   // hash of its first picture, n bytes (0: made without a picture)
struct Shader { u64 hash; const u8 *code; u64 size; };
enum { ITEMS = 20000, TEXTURES = 100000, SHADERS = 10000, TOTAL = 1, TIMES = 2, BOXES = 3 };
extern "C" struct Shared {
    u32 size, item_size;                                                     // frame.py compares them with its own
    void **table_device, **table_present; const u8 *box_code; u64 box_size;  // from frame.py. Windows puts its libraries at the same place in every program
    volatile long want, done; HR error; u32 unsteady, items, missed, textures, shaders; u64 begin, end, per_second; Item *item; Texture *texture; Shader *shader;
} __declspec(dllexport) shared = {sizeof(Shared), sizeof(Item)};
static Shared &S = shared;

extern "C" __declspec(dllexport) u64 hash(const u8 *p, u64 n) {              // frame.py uses it for the files. FNV-1a, but 8 bytes at a time: the game loads more than a GB of pictures
    u64 h = 0xCBF29CE484222325ull; for (; n >= 8; p += 8, n -= 8) { h = (h ^ *(const u64 *)p) * 0x100000001B3ull; h ^= h >> 32; }
    for (; n; p++, n--) h = (h ^ *p) * 0x100000001B3ull; return h;
}

// --- every texture and pixel shader gets a number when it is made. It hangs on the object itself: addresses are used again after an object is gone
static const u8 OURS[16] = {0x5A, 0x1C, 0x7E, 0x90, 0x44, 0x2B, 0x6D, 0x4F, 0x91, 0x38, 0xE2, 0x0B, 0x77, 0xC5, 0x1D, 0xA6};
static void mark(void *o, int i) { call<HR>(o, 5, (const void *)OURS, 4u, (const void *)&i); }
static int number(void *o) { int i = -1; u32 n = 4; if (o) call<HR>(o, 4, (const void *)OURS, &n, (void *)&i); return i; }

static HR (*real_texture)(void *, const Desc *, const Data *, void **); static HR (*real_shader)(void *, const u8 *, u64, void *, void **); static HR (*real_present)(void *, u32, u32);
static HR my_texture(void *dev, const Desc *d, const Data *b, void **out) {
    HR r = real_texture(dev, d, b, out); if (r < 0 || !out || !*out) return r;
    bool blocks = (d->fmt >= 70 && d->fmt <= 84) || (d->fmt >= 94 && d->fmt <= 99); u32 n = b && b->p ? b->pitch * (blocks ? (d->h + 3) / 4 : d->h) : 0; int i = (int)_InterlockedIncrement((long *)&S.textures) - 1;
    if (i < TEXTURES) { S.texture[i] = {n ? hash(b->p, n) : 0, d->w, d->h, d->fmt, d->mips, n}; mark(*out, i); }
    return r;
}
static HR my_shader(void *dev, const u8 *code, u64 n, void *link, void **out) {
    HR r = real_shader(dev, code, n, link, out); if (r < 0 || !out || !*out) return r;
    int i = (int)_InterlockedIncrement((long *)&S.shaders) - 1; u8 *c = i < SHADERS ? (u8 *)VirtualAlloc(nullptr, n, 0x3000, 4) : nullptr;
    if (c) { memcpy(c, code, n); S.shader[i] = {hash(code, n), c, n}; mark(*out, i); }
    return r;
}

// --- the calls of the game. The table of a context lies in the object itself, and Direct3D writes into it: after every flush other functions stand there until the
// first one is called. So its entries are left alone. While a frame is measured, the object points to a table of ours, where all but a few places go on to the real one
enum { NOTHING, WAITING, DRAWING, SHOWN }; static int g_state, g_kind, g_wait, g_got; static bool g_inside;      // WAITING for the first work of the frame, SHOWN: only the results are missing
static void *g_dev, *g_ctx, *g_swap, **g_inner, *g_outer[256];
static void *g_disjoint, *g_first, *g_last, *g_clock[ITEMS][2], *g_count[ITEMS], *g_box, *g_copy, *g_view, *g_at, *g_ps, *g_blend, *g_depth;
template <class R, class... A> static R ctx(int i, A... a) { return ((R(*)(void *, A...))g_inner[i])(g_ctx, a...); }
static void *query(u32 kind) { u32 d[2] = {kind, 0}; void *q = nullptr; HR r = call<HR>(g_dev, 24, (void *)d, &q); if (r < 0) S.error = r; return q; }
static int look(void *view, Desc *d) {                                       // number and size of the texture behind a view
    void *r = nullptr; int kind = 0, i = -1; *d = {}; if (view) call<void>(view, 7, &r);
    if (r) { call<void>(r, 7, &kind); if (kind == 3) call<void>(r, 10, d); i = number(r); drop(r); }
    return i;
}

template <class F> static void boxed(int i, F real) {                        // the same draw again: this shader paints nothing, it notes the outermost pixels
    void *ps = nullptr, *cb = nullptr, *blend = nullptr, *depth = nullptr, *none = nullptr; float f[4]; u32 mask, ref, at[4] = {i * 4u};
    ctx<void>(74, &ps, none, none); ctx<void>(77, 13u, 1u, &cb); ctx<void>(91, &blend, f, &mask); ctx<void>(92, &depth, &ref); ctx<void>(48, g_at, 0u, none, (void *)at, 0u, 0u);
    ctx<void>(9, g_ps, none, 0u); ctx<void>(16, 13u, 1u, &g_at); ctx<void>(35, g_blend, f, ~0u); ctx<void>(36, g_depth, 0u); ctx<void>(34, ~0u, none, none, 7u, 1u, &g_view, none);
    real();
    ctx<void>(34, ~0u, none, none, 7u, 1u, &none, none); ctx<void>(9, ps, none, 0u); ctx<void>(16, 13u, 1u, &cb); ctx<void>(35, blend, f, mask); ctx<void>(36, depth, ref); drop(ps); drop(cb); drop(blend); drop(depth);
}

template <class F> static void item(u32 what, u32 n, void *onto, F real) {   // onto: the view that is cleared or the texture that is written, nothing for a draw
    if (g_inside) return real();                                             // Direct3D may call its own functions through the same table
    if (g_state == WAITING) { ctx<void>(28, g_first); g_state = DRAWING; }   // not at the start of the frame: until now the card may have had nothing to do
    if (g_kind == TOTAL) { *(void ***)g_ctx = g_inner; return real(); }
    int i = S.items; if (g_kind == TIMES && i < ITEMS && !g_count[i]) { g_clock[i][0] = query(2); g_clock[i][1] = query(2); g_count[i] = query(4); }
    if (i >= ITEMS || S.error < 0) { S.missed++; return real(); }
    g_inside = true; Item &d = S.item[i]; d = {-1, -1, what, n}; Desc e; bool draw = !onto; void *s = nullptr, *v = nullptr, *t = nullptr, *z = nullptr;
    if (draw) {
        ctx<void>(74, &s, (void *)nullptr, (void *)nullptr); d.shader = number(s); drop(s); ctx<void>(73, 0u, 1u, &v); d.texture = look(v, &e); d.w = e.w; d.h = e.h; d.fmt = e.fmt; d.bind = e.bind; drop(v);
        ctx<void>(89, 1u, &t, &z); look(t ? t : z, &e); d.to_w = e.w; d.to_h = e.h; drop(t); drop(z);
    }
    if (g_kind == TIMES) { ctx<void>(27, g_count[i]); ctx<void>(28, g_clock[i][0]); real(); ctx<void>(28, g_clock[i][1]); ctx<void>(28, g_count[i]); }      // the count is outside of the two times, so that it does not add to them
    else { real(); if (draw) boxed(i, real); if (i % 16 == 15) ctx<void>(111); }      // in small portions: Windows restarts the driver of a card that works on one of them for 2 s
    S.items = i + 1; g_inside = false;
}
static void draw0(void *, u32 n, u32 a, int b) { item(12, n, nullptr, [&] { ctx<void>(12, n, a, b); }); }
static void draw1(void *, u32 n, u32 a) { item(13, n, nullptr, [&] { ctx<void>(13, n, a); }); }
static void draw2(void *, u32 n, u32 m, u32 a, int b, u32 c) { item(20, n * m, nullptr, [&] { ctx<void>(20, n, m, a, b, c); }); }
static void draw3(void *, u32 n, u32 m, u32 a, u32 b) { item(21, n * m, nullptr, [&] { ctx<void>(21, n, m, a, b); }); }
static void copy(void *, void *to, void *from) { item(47, 0, to, [&] { ctx<void>(47, to, from); }); }
static void update(void *, void *to, u32 a, void *box, const void *p, u32 pitch, u32 slice) {
    int kind = 0; auto real = [&] { ctx<void>(48, to, a, box, p, pitch, slice); }; call<void>(to, 7, &kind); if (kind == 1) real(); else item(48, 0, to, real);      // 1: the numbers for a shader, before nearly every draw
}
static void clear(void *, void *view, const float *c) { item(50, 0, view, [&] { ctx<void>(50, view, c); }); }
static void clear_depth(void *, void *view, u32 a, float z, u8 s) { item(53, 0, view, [&] { ctx<void>(53, view, a, z, s); }); }
static void resolve(void *, void *to, u32 a, void *from, u32 b, u32 fmt) { item(57, 0, to, [&] { ctx<void>(57, to, a, from, b, fmt); }); }
static const struct { int place; void *fn; } MINE[] = {{12, draw0}, {13, draw1}, {20, draw2}, {21, draw3}, {47, copy}, {48, update}, {50, clear}, {53, clear_depth}, {57, resolve}};

static HR prepare(void *swap) {
    static const u8 DEVICE[16] = {0xDB, 0x6D, 0x6F, 0xDB, 0x77, 0xAC, 0x88, 0x4E, 0x82, 0x53, 0x81, 0x9D, 0xF9, 0xBB, 0xF1, 0x40}; void *dev = nullptr; HR r = call<HR>(swap, 7, (const void *)DEVICE, &dev); if (r < 0) return r;
    g_swap = swap; if (g_dev) { drop(dev); return dev == g_dev ? 0 : (HR)0x80004005; }      // the game has begun anew with another device: all that is ours belongs to the first one
    g_dev = dev; call<void>(g_dev, 40, &g_ctx); g_inner = *(void ***)g_ctx; g_disjoint = query(3); g_first = query(2); g_last = query(2);
    u8 *p = (u8 *)VirtualAlloc(nullptr, 4096, 0x3000, 0x40);                 // mov rax, place in the real table; jmp [rax]
    for (int i = 0; i < 256; i++, p += 16) { void **at = g_inner + i; p[0] = 0x48; p[1] = 0xB8; memcpy(p + 2, &at, 8); p[10] = 0xFF; p[11] = 0x20; g_outer[i] = p; }
    for (auto &m : MINE) g_outer[m.place] = m.fn;
    return S.error;
}
static HR prepare_boxes() {
    u32 box[6] = {ITEMS * 16, 0, 0x80}, copy_[6] = {ITEMS * 16, 3, 0, 0x20000}, at[6] = {16, 0, 4}, view[5] = {42, 1, 0, ITEMS * 4}, blend[66] = {0, 0, 0, 2, 1, 1, 2, 1, 1, 0}, depth[13] = {0, 0, 8, 0, 0, 1, 1, 1, 8, 1, 1, 1, 8}; void *none = nullptr;
    HR r = real_shader(g_dev, S.box_code, S.box_size, nullptr, &g_ps); if (r < 0) return r;
    if ((r = call<HR>(g_dev, 3, (void *)box, none, &g_box)) < 0 || (r = call<HR>(g_dev, 3, (void *)copy_, none, &g_copy)) < 0 || (r = call<HR>(g_dev, 3, (void *)at, none, &g_at)) < 0) return r;
    if ((r = call<HR>(g_dev, 8, g_box, (void *)view, &g_view)) < 0 || (r = call<HR>(g_dev, 20, (void *)blend, &g_blend)) < 0) return r;
    return call<HR>(g_dev, 21, (void *)depth, &g_depth);
}

static void finish(HR r) { if (r < 0) S.error = r; S.want = 0; g_state = NOTHING; _InterlockedIncrement(&S.done); }
static void start(void *swap) {
    S.error = 0; HR r = prepare(swap); g_kind = S.want; if (r >= 0 && g_kind == BOXES && !g_depth) r = prepare_boxes(); if (r < 0) return finish(r);
    if (g_kind == BOXES) {
        static u32 empty[ITEMS][4]; for (auto &e : empty) { e[0] = e[1] = ~0u; e[2] = e[3] = 0; }
        ctx<void>(48, g_box, 0u, (void *)nullptr, (void *)empty, 0u, 0u);
    }
    S.items = S.missed = 0; ctx<void>(27, g_disjoint); *(void ***)g_ctx = g_outer; g_state = WAITING;
}
static void stop() {
    *(void ***)g_ctx = g_inner; if (g_state == WAITING) ctx<void>(28, g_first);
    ctx<void>(28, g_last); ctx<void>(28, g_disjoint); if (g_kind == BOXES) ctx<void>(47, g_copy, g_box); g_state = SHOWN; g_wait = g_got = 0;
}
static void collect() {                                                      // some frames later. What is not there yet is asked for again after the next one
    if (++g_wait < 4) return;
    HR r; auto get = [&](void *q, void *p, u32 n) { r = ctx<HR>(29, q, p, n, 0u); return r == 0; }; auto later = [&] { if (r < 0) finish(r); };
    u64 f[2] = {}, n[11]; if (!get(g_disjoint, f, 16) || !get(g_first, &S.begin, 8) || !get(g_last, &S.end, 8)) return later();
    S.per_second = f[0]; S.unsteady = (u32)f[1];
    if (g_kind == TIMES) for (; g_got < (int)S.items; g_got++) { Item &d = S.item[g_got]; if (!get(g_clock[g_got][0], &d.begin, 8) || !get(g_clock[g_got][1], &d.end, 8) || !get(g_count[g_got], n, 88)) return later(); d.pixels = n[7]; }
    if (g_kind == BOXES) {
        Data m = {}; r = ctx<HR>(14, g_copy, 0u, 1u, 0x100000u, &m); if (r == (HR)0x887A000A) return; if (r < 0) return later();
        for (u32 i = 0; i < S.items; i++) memcpy(S.item[i].box, m.p + i * 16, 16); ctx<void>(15, g_copy, 0u);
    }
    finish(0);
}
static HR my_present(void *swap, u32 sync, u32 flags) {
    if (flags & 1) return real_present(swap, sync, flags);                   // only a question, nothing is shown
    if ((g_state == WAITING || g_state == DRAWING) && swap == g_swap) stop();
    HR r = real_present(swap, sync, flags); if (g_state == SHOWN) collect(); else if (g_state == NOTHING && S.want) start(swap); return r;
}

static void put_in(void **place, void *fn, void **real) { DWORD o; VirtualProtect(place, 8, 0x40, &o); *real = *place; *place = fn; VirtualProtect(place, 8, o, &o); }
extern "C" __declspec(dllexport) DWORD WINAPI setup(void *) {
    S.item = (Item *)VirtualAlloc(nullptr, ITEMS * sizeof(Item), 0x3000, 4); S.texture = (Texture *)VirtualAlloc(nullptr, TEXTURES * sizeof(Texture), 0x3000, 4); S.shader = (Shader *)VirtualAlloc(nullptr, SHADERS * sizeof(Shader), 0x3000, 4);
    put_in(S.table_device + 5, my_texture, (void **)&real_texture); put_in(S.table_device + 15, my_shader, (void **)&real_shader); put_in(S.table_present, my_present, (void **)&real_present); return 1;
}
extern "C" BOOL WINAPI DllMain(HANDLE, DWORD, void *) { return 1; }
