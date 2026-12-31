/* Runs the real scanners (compiled from the audited commit) against byte loops.
   Buffers end at a PROT_NONE page, so any over-read faults. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
int64_t CJ_JSON_ScanStringStop(const uint8_t*, int64_t, int64_t);
int64_t CJ_JSON_StreamFindStringStop(const uint8_t*, int64_t, int64_t);
int64_t CJ_JSON_StreamFindStructural(const uint8_t*, int64_t, int64_t);
int64_t CJ_ReadString(const uint8_t*, int64_t, int64_t);
#ifdef HAVE_OLD_READSTRING
int64_t old_ReadString(const uint8_t*, int64_t, int64_t);
#endif
static int64_t s1(const uint8_t* d, int64_t p, int64_t n) { for (; p < n; p++) if (d[p] == '"' || d[p] == '\\' || d[p] < 32) return p; return n; }
static int64_t s2(const uint8_t* d, int64_t p, int64_t n) {
    while (p < n) { if (d[p] == '\\') { if (p + 1 >= n || d[p+1] < 32) return p; p += 2; continue; } if (d[p] == '"' || d[p] < 32) return p; p++; }
    return n; }
static int64_t s3(const uint8_t* d, int64_t p, int64_t n) { for (; p < n; p++) if (d[p] && strchr("\"\\[]{}", d[p])) return p; return n; }
static uint64_t cases;
static void one(const uint8_t* d, int64_t f, int64_t n) {
    int64_t rs = CJ_ReadString(d, f, n);
    int64_t a[3] = {CJ_JSON_ScanStringStop(d,f,n), CJ_JSON_StreamFindStringStop(d,f,n), CJ_JSON_StreamFindStructural(d,f,n)};
    int64_t b[3] = {s1(d,f,n), s2(d,f,n), s3(d,f,n)};
    for (int i = 0; i < 3; i++) if (a[i] != b[i]) { printf("MISMATCH fn=%d from=%ld n=%ld got=%ld want=%ld\n", i, (long)f, (long)n, (long)a[i], (long)b[i]); exit(1); }
#ifdef HAVE_OLD_READSTRING
    int64_t old_rs = old_ReadString(d, f, n);
    if (rs != old_rs) { printf("MISMATCH fn=3 from=%ld n=%ld got=%ld want=%ld\n", (long)f, (long)n, (long)rs, (long)old_rs); exit(1); }
    cases += 4;
#else
    (void)rs;
    cases += 3;
#endif
}
int main(void) {
    uint8_t* pg = mmap(0, 8192, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
    mprotect(pg + 4096, 4096, PROT_NONE);
    for (int n = 0; n <= 40; n++) { uint8_t* d = pg + 4096 - n;          /* every byte value at every position */
        for (int h = 0; h < (n ? n : 1); h++) for (int v = 0; v < 256; v++) for (int bg = 0; bg < 2; bg++) {
            memset(d, bg ? '!' : 'a', n); if (n) d[h] = v; one(d, 0, n); if (n > 3) one(d, 3, n); } }
    static const uint8_t al[] = {'"','\\','[',']','{','}',0,1,0x1f,0x20,0x21,0x23,0x5b,0x5d,0x7f,0x80,0xa2,0xdc,0xff,'a','a','a','a',0xc3,0xa9,0xe2,0x82,0xac};
    srand(7);
    for (int r = 0; r < 1500000; r++) { int n = rand() % 60, den = 1 + rand() % 40; uint8_t* d = pg + 4096 - n;
        for (int i = 0; i < n; i++) d[i] = rand() % den ? 'a' : (rand() & 1 ? al[rand() % sizeof al] : rand());
        one(d, n ? rand() % n : 0, n); }
    printf("C-DIFF OK comparisons=%lu\n", (unsigned long)cases); return 0;
}
