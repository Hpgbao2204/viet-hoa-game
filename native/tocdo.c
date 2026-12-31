/* Chỉnh tốc độ game offline: đổi đồng hồ mà game đọc.
   Chỉ sửa bảng import của exe/dll trong thư mục game, không đụng tới dll của Windows.
   Build: python -m ziglang cc -target x86_64-windows-gnu -shared -O2 -s -o viethoa/native/tocdo64.dll native/tocdo.c
          (32-bit: -target x86-windows-gnu, tocdo32.dll) */
#include <windows.h>
#include <psapi.h>
#include <string.h>

typedef struct { volatile double speed; volatile LONG hooked; volatile LONG ready; } Shared;
typedef struct { SRWLOCK lock; LONGLONG real, fake; double speed; } Clock;

static Shared *S;
static Clock Q, T;
static HMODULE self_mod;
static BOOL (WINAPI *rQPC)(LARGE_INTEGER *);
static ULONGLONG (WINAPI *rT64)(void);
static DWORD (WINAPI *rTGT)(void);
static volatile LONG tgt_set;
static LONG tgt_off;

static LONGLONG at(Clock *c, LONGLONG now) {
    LONGLONG d = now - c->real;
    return c->fake + (c->speed == 1.0 ? d : (LONGLONG)((double)d * c->speed));
}

static LONGLONG warp(Clock *c, LONGLONG now) {
    LONGLONG r;
    double want = S->speed;
    if (want != c->speed) {
        AcquireSRWLockExclusive(&c->lock);
        if (want != c->speed) {
            LONGLONG f = at(c, now);
            c->real = now; c->fake = f; c->speed = want;
        }
        ReleaseSRWLockExclusive(&c->lock);
    }
    AcquireSRWLockShared(&c->lock);
    r = at(c, now);
    ReleaseSRWLockShared(&c->lock);
    return r;
}

static BOOL WINAPI hQPC(LARGE_INTEGER *p) {
    LARGE_INTEGER v;
    if (!rQPC(&v)) return FALSE;
    p->QuadPart = warp(&Q, v.QuadPart);
    return TRUE;
}
static ULONGLONG WINAPI hT64(void) { return (ULONGLONG)warp(&T, (LONGLONG)rT64()); }
static DWORD WINAPI hT32(void) { return (DWORD)hT64(); }
static DWORD WINAPI hTGT(void) { return (DWORD)hT64() + (DWORD)tgt_off; }

static int swap(void **slot, void *fn) {
    DWORD old;
    if (*slot == fn) return 0;
    if (!VirtualProtect(slot, sizeof *slot, PAGE_READWRITE, &old)) return 0;
    InterlockedExchangePointer(slot, fn);
    VirtualProtect(slot, sizeof *slot, old, &old);
    return 1;
}

static void patch(HMODULE m) {
    BYTE *b = (BYTE *)m;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(b + ((IMAGE_DOS_HEADER *)b)->e_lfanew);
    IMAGE_DATA_DIRECTORY d = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    IMAGE_IMPORT_DESCRIPTOR *i;
    if (!d.VirtualAddress || !d.Size) return;
    for (i = (void *)(b + d.VirtualAddress); i->Name; i++) {
        IMAGE_THUNK_DATA *n, *a;
        if (!i->OriginalFirstThunk) continue;
        n = (void *)(b + i->OriginalFirstThunk);
        a = (void *)(b + i->FirstThunk);
        for (; n->u1.AddressOfData; n++, a++) {
            const char *s;
            void *fn = 0;
            if (IMAGE_SNAP_BY_ORDINAL(n->u1.Ordinal)) continue;
            s = (const char *)((IMAGE_IMPORT_BY_NAME *)(b + n->u1.AddressOfData))->Name;
            if (!strcmp(s, "QueryPerformanceCounter")) fn = (void *)hQPC;
            else if (!strcmp(s, "GetTickCount64")) fn = (void *)hT64;
            else if (!strcmp(s, "GetTickCount")) fn = (void *)hT32;
            else if (!strcmp(s, "timeGetTime")) {
                if (!InterlockedExchange(&tgt_set, 1)) {
                    rTGT = (void *)a->u1.Function;
                    tgt_off = (LONG)(rTGT() - (DWORD)rT64());
                }
                fn = (void *)hTGT;
            }
            if (fn && swap((void **)&a->u1.Function, fn)) InterlockedIncrement(&S->hooked);
        }
    }
}

static int wanted(HMODULE m) {
    WCHAR p[MAX_PATH], w[MAX_PATH], *n;
    UINT k;
    if (m == self_mod || !GetModuleFileNameW(m, p, MAX_PATH)) return 0;
    k = GetWindowsDirectoryW(w, MAX_PATH);
    if (_wcsnicmp(p, w, k)) return 1;
    n = wcsrchr(p, L'\\');
    return n && !_wcsnicmp(n + 1, L"msvcp", 5);     /* std::chrono của C++ */
}

static DWORD WINAPI work(void *x) {
    HMODULE m[1024];
    DWORD need, i;
    (void)x;
    for (;;) {                                      /* game có thể nạp thêm dll về sau */
        if (EnumProcessModules(GetCurrentProcess(), m, sizeof m, &need))
            for (i = 0; i < need / sizeof *m && i < 1024; i++) {
                HMODULE keep;
                if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, (LPCWSTR)m[i], &keep)) {
                    if (wanted(m[i])) patch(m[i]);
                    FreeLibrary(keep);
                }
            }
        S->ready = 1;
        Sleep(1000);
    }
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD why, void *r) {
    (void)r;
    if (why == DLL_PROCESS_ATTACH) {
        WCHAR name[64];
        LARGE_INTEGER v;
        HANDLE f;
        HMODULE k = GetModuleHandleW(L"kernel32.dll");
        self_mod = h;
        DisableThreadLibraryCalls(h);
        wsprintfW(name, L"Local\\VietHoaTocDo_%u", GetCurrentProcessId());
        f = CreateFileMappingW(INVALID_HANDLE_VALUE, 0, PAGE_READWRITE, 0, sizeof(Shared), name);
        S = f ? MapViewOfFile(f, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(Shared)) : 0;
        if (!S) return FALSE;
        if (S->speed <= 0) S->speed = 1.0;
        rQPC = (void *)GetProcAddress(k, "QueryPerformanceCounter");
        rT64 = (void *)GetProcAddress(k, "GetTickCount64");
        InitializeSRWLock(&Q.lock); InitializeSRWLock(&T.lock);
        rQPC(&v);
        Q.real = Q.fake = v.QuadPart; Q.speed = 1.0;
        T.real = T.fake = (LONGLONG)rT64(); T.speed = 1.0;
        CloseHandle(CreateThread(0, 0, work, 0, 0, 0));
    }
    return TRUE;
}
