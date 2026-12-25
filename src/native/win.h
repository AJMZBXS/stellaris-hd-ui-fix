// The few Win32 declarations hdui needs, so it builds without the Windows SDK and without a C runtime.
#pragma once
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32; typedef unsigned long long u64; typedef long long i64;
typedef void *HANDLE; typedef int BOOL; typedef unsigned long DWORD;
#define IMP extern "C" __declspec(dllimport)
#define WINAPI __stdcall
struct POINT { long x, y; }; struct MSG { HANDLE hwnd; u32 message; u64 wParam; i64 lParam; DWORD time; POINT pt; };
struct SYSTEMTIME { u16 y, mo, dow, d, h, mi, s, ms; };
IMP HANDLE WINAPI GetModuleHandleW(const wchar_t *); IMP DWORD WINAPI GetModuleFileNameW(HANDLE, wchar_t *, DWORD); IMP HANDLE WINAPI LoadLibraryW(const wchar_t *); IMP void *WINAPI GetProcAddress(HANDLE, const char *);
IMP BOOL WINAPI DisableThreadLibraryCalls(HANDLE); IMP u32 WINAPI GetSystemDirectoryW(wchar_t *, u32); IMP BOOL WINAPI VirtualProtect(void *, u64, DWORD, DWORD *); IMP DWORD WINAPI GetCurrentThreadId(); IMP void *WINAPI VirtualAlloc(void *, u64, DWORD, DWORD); IMP BOOL WINAPI VirtualFree(void *, u64, DWORD); IMP u64 WINAPI VirtualQuery(const void *, void *, u64);
IMP HANDLE WINAPI CreateFileW(const wchar_t *, DWORD, DWORD, void *, DWORD, DWORD, HANDLE); IMP BOOL WINAPI WriteFile(HANDLE, const void *, DWORD, DWORD *, void *); IMP BOOL WINAPI CloseHandle(HANDLE); IMP DWORD WINAPI GetFileSize(HANDLE, DWORD *); IMP BOOL WINAPI ReadFile(HANDLE, void *, DWORD, DWORD *, void *); IMP u32 WINAPI GetWindowsDirectoryW(wchar_t *, u32); IMP int WINAPI MultiByteToWideChar(u32, DWORD, const char *, int, wchar_t *, int); IMP void WINAPI GetLocalTime(SYSTEMTIME *); IMP u64 WINAPI GetTickCount64();
IMP HANDLE WINAPI GetProcessHeap(); IMP u64 WINAPI HeapSize(HANDLE, DWORD, const void *);      // (test build only)
extern "C" int __cdecl wsprintfA(char *, const char *, ...); extern "C" int __cdecl wvsprintfA(char *, const char *, char *);
extern "C" int _fltused = 0; extern "C" long _InterlockedExchange(long volatile *, long); extern "C" long _InterlockedIncrement(long volatile *); extern "C" long _InterlockedDecrement(long volatile *); extern "C" void _mm_pause();
#pragma intrinsic(_InterlockedExchange, _InterlockedIncrement, _InterlockedDecrement, _mm_pause)
extern "C" void *memset(void *, int, size_t); extern "C" void *memcpy(void *, const void *, size_t);
#pragma function(memset, memcpy)
extern "C" void *memset(void *d, int c, size_t n) { for (volatile u8 *p = (u8 *)d; n--;) *p++ = (u8)c; return d; }
extern "C" void *memcpy(void *d, const void *s, size_t n) { volatile u8 *p = (u8 *)d; for (const u8 *q = (const u8 *)s; n--;) *p++ = *q++; return d; }
static bool same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }
template <class C> static void put(C *d, const C *s) { while (*d) d++; while ((*d++ = *s++)) {} }
