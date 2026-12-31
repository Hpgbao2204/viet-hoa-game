/* Game giả để thử tool. Đọc lệnh từ stdin, in kết quả ra stdout.
   Tiền làm giống As We Descend: 3 bản gốc nằm trong cây bất biến (mỗi lần đổi là cấp ô mới, dời chỗ),
   1 bản chỉ để hiển thị. Mua đồ chỉ được khi cả 3 bản gốc đều đủ tiền, còn màn hình thì đọc bản hiển thị. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#ifdef _WIN32
#include <windows.h>
static double now(void) { LARGE_INTEGER a, f; QueryPerformanceCounter(&a); QueryPerformanceFrequency(&f); return (double)a.QuadPart / f.QuadPart; }
static double tick(void) { return GetTickCount64() / 1000.0; }
#else
#include <time.h>
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
static double tick(void) { return now(); }
#endif
#define STATS 60
#define COPPER 36

typedef struct { int32_t ref, pad[7]; int32_t val; int32_t pad2[7]; } Leaf;      /* số nằm ở +0x20 */
typedef struct { int32_t two, z; Leaf *leaf; int32_t k11, a; void *junk; int32_t one, b, id, c, k11b, d; } Entry;
typedef struct { Entry e[STATS]; } State;
typedef struct { int32_t id, id2, mn, val, mx, tail[3]; } Cache;
typedef struct { char name[16]; float hp, maxhp; double gold; int32_t level; } Player;

static State *st[3];
static Cache *cache;
static Player *pl;
static void *noise[200000];

static Leaf *leaf(int v) { Leaf *l = calloc(1, sizeof *l); l->val = v; return l; }
static void churn(void) { int i; for (i = 0; i < 20000; i++) { int k = rand() % 200000; free(noise[k]); noise[k] = malloc(16 + rand() % 300); memset(noise[k], rand() % 4, 16); } }
static void put(int s, int id, int v) {                 /* bản mới của cả bảng, như cây bất biến */
    State *n = malloc(sizeof *n);
    *n = *st[s];
    n->e[id].leaf = leaf(v);
    memset(st[s]->e[id].leaf, 0xDD, sizeof(Leaf)); free(st[s]->e[id].leaf);
    free(st[s]);
    st[s] = n;
}
#ifdef _MSC_VER
__declspec(noinline)
#else
__attribute__((noinline))
#endif
static void hurt(Player *p, float d) { p->hp -= d; }

int main(void) {
    char cmd[32]; double x; int i, s;
    setvbuf(stdout, 0, _IONBF, 0);
    srand(7);
    for (i = 0; i < 200000; i++) { noise[i] = malloc(16 + rand() % 300); memset(noise[i], rand() % 3, 16); if (i % 9 == 0) *(int *)noise[i] = 137 + rand() % 40; }
    for (s = 0; s < 3; s++) {
        st[s] = calloc(1, sizeof(State));
        for (i = 0; i < STATS; i++) { Entry e = {2, 0, leaf(i == COPPER ? 137 : i * 3), 0x11, 0, noise[i], 1, 0, i, 0, 0x11, 0}; st[s]->e[i] = e; }
    }
    cache = calloc(STATS, sizeof(Cache));
    for (i = 0; i < STATS; i++) { cache[i].id = cache[i].id2 = i; cache[i].mx = 9999; cache[i].val = i == COPPER ? 137 : i * 3; }
    pl = calloc(1, sizeof *pl); strcpy(pl->name, "Bao dung si"); pl->hp = 80; pl->maxhp = 80; pl->gold = 1500; pl->level = 3;
    printf("san sang\n");
    while (scanf("%31s %lf", cmd, &x) == 2) {
        if (!strcmp(cmd, "tieu")) {                     /* mua đồ giá x */
            int ok = 1, v = st[0]->e[COPPER].leaf->val;
            for (s = 0; s < 3; s++) if (st[s]->e[COPPER].leaf->val < x || st[s]->e[COPPER].leaf->val != v) ok = 0;
            if (ok) { for (s = 0; s < 3; s++) put(s, COPPER, v - (int)x); cache[COPPER].val = v - (int)x; }
            churn();
            printf("%s %d\n", ok ? "duoc" : "khong", cache[COPPER].val);
        } else if (!strcmp(cmd, "xem")) {
            printf("%d %d %d %d %.1f %.1f\n", st[0]->e[COPPER].leaf->val, st[1]->e[COPPER].leaf->val, st[2]->e[COPPER].leaf->val, cache[COPPER].val, pl->hp, pl->gold);
        } else if (!strcmp(cmd, "danh")) { hurt(pl, (float)x); churn(); printf("%.1f\n", pl->hp);
        } else if (!strcmp(cmd, "hoi")) { pl->hp += (float)x; churn(); printf("%.1f\n", pl->hp);
        } else if (!strcmp(cmd, "gio")) { printf("%f %f\n", now(), tick());
        } else if (!strcmp(cmd, "ktra")) {              /* các chỉ số khác có bị sửa lây không */
            int bad = 0; for (s = 0; s < 3; s++) for (i = 0; i < STATS; i++) if (i != COPPER && st[s]->e[i].leaf->val != i * 3) bad++;
            printf("hong %d\n", bad);
        } else break;
    }
    return 0;
}
