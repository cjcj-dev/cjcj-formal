/*
 * Native-only half of harness_stackmap_demangle.c: the recursive grammar of
 * packages/rt_eh/src/demangle_decompress.cj (dcHasDup .. dmDecompress), too deep for a 30 s CBMC
 * run, plus its fuzz driver. HEAD logic, unmodified. CBMC proves the arena and expansion kernel.
 */
static uint64_t g_steps, g_depth, g_maxdepth;
#define STEP() VERIFY_ASSERT_MSG(++g_steps < 20000000, "demangle work is bounded")

static bool dmEq(uint64_t a, uint64_t b)
{
    uint64_t n = dmLen(a);
    if (n != dmLen(b)) return false;
    for (uint64_t i = 0; i < n; i++) { STEP(); if (dmAt(a, i) != dmAt(b, i)) return false; }
    return true;
}
static uint64_t dmFindCh(uint64_t s, uint8_t ch, uint64_t begin)
{
    for (uint64_t i = begin; i < dmLen(s); i++) if (dmAt(s, i) == ch) return i;
    return DM_NPOS;
}
static uint64_t dmPairKey(uint64_t s, uint64_t idx)
{
    uint8_t a = dmAt(s, idx), b = dmAt(s, idx + 1);
    if (a < 97 || a > 122 || b < 97 || b > 122) return DM_NPOS;
    return (((uint64_t)a - 97) << 5) + b - 97;
}
/* dmLit8/16/32: only the allocation and the returned length matter here. */
static uint64_t dmLit(uint64_t bytes, uint64_t len)
{
    uint64_t off = dmAlloc(bytes);
    if (off == 0) return 0;
    for (uint64_t i = 0; i < bytes; i += 8) w64(off + i, 0);
    return dmStr(off, len);
}
static uint64_t dmOperator(uint64_t s, uint64_t idx)
{
    switch (dmPairKey(s, idx)) {
        case 279: case 502: case 370: case 562: case 356: case 196: case 144: case 420: case 75: return dmLit(8, 2);
        case 435: case 422: case 395: case 117: case 556: case 491: case 371: case 211: case 13: case 142: case 465:
            return dmLit(8, 1);
        default: return 0;
    }
}
static uint64_t dmStdPkg(uint64_t s, uint64_t idx)
{
    /* literal length by key, 0 = no entry; at most 8 bytes is dmLit8, at most 16 dmLit16, else dmLit32 */
    static const uint8_t L[82] = {
        [0] = 6, 8, 14, 12, 12, 7, 10, 6, 11, 7, 10, 14, 11, 6, 11, 12, 12, 10, 11, 8, 11, 10, 8, 7, 7,
        [32] = 11, 8, 9, 9, 10, 7, 8, 25, 32, 17, 21, 16, 20, 16, 14, 19, 18, 12, 21, 13, 18, 17, 22, 22, 19,
        [64] = 19, 17, 27, 26, 15, 17, 14, 14, 18, 15, 16, 16, 17, 17, 16, 15, 23, 14};
    uint64_t k = dmPairKey(s, idx);
    if (k >= 82 || L[k] == 0) return 0;
    return dmLit(L[k] <= 8 ? 8 : L[k] <= 16 ? 16 : 32, L[k]);
}
static bool dcHasDup(uint64_t s, uint64_t cur, uint64_t skip)
{
    uint64_t n = hg(DM_TN);
    for (uint64_t i = 0; i < n; i++) {
        STEP();
        if (i != skip) { uint64_t e = dcTreeStr(s, i); if (dmLen(e) != 0 && dmEq(e, cur)) return true; }
    }
    return false;
}
static uint64_t dcPush(uint64_t s, uint64_t start, uint64_t len)
{
    if (len != 0 && dcHasDup(s, dmSub(s, start, len), DM_NPOS)) return 0;
    uint64_t n = hg(DM_TN);
    if (n == hg(DM_TC)) {
        uint64_t cap = n == 0 ? 64 : n * 2, off = dmAlloc(cap * 16);
        if (off == 0) return 0;
        if (n != 0) mcopy(off, dcTreeAddr(0), n * 16);
        hs(DM_TB, off);
        hs(DM_TC, cap);
    }
    uint64_t e = dcTreeAddr(n);
    w64(e, start); w64(e + 8, len);
    hs(DM_TN, n + 1);
    return 1;
}
static void dcPushCount(uint64_t s, uint64_t start, uint64_t len, uint64_t cp) { w64(cp, wadd(m64(cp), dcPush(s, start, len))); }
static void dcPop(uint64_t cp, uint64_t to)
{
    while (m64(cp) > to && hg(DM_OVF) == 0) {
        STEP();
        uint64_t n = hg(DM_TN);
        if (n != 0) hs(DM_TN, n - 1);
        w64(cp, m64(cp) - 1);
    }
}
static void dcPopIfRec(uint64_t cp, uint64_t to) { if (hg(DM_REC) != 0) dcPop(cp, to); }
static void dcSetLen(uint64_t id, uint64_t len) { if (id < hg(DM_TN)) w64(dcTreeAddr(id) + 8, len); }
static void dcAssign(uint64_t mp, uint64_t copyP, uint64_t id, uint64_t cp, uint64_t idx, uint64_t nxt)
{
    dcSetLen(id, wsub(nxt, idx));
    uint64_t n = hg(DM_TN);
    if (id >= n) return;
    uint64_t s = m64(mp);
    if (dcHasDup(s, dcTreeStr(s, id), id)) {
        for (uint64_t i = id; i + 1 < n; i++) {
            uint64_t from = dcTreeAddr(i + 1);
            w64(dcTreeAddr(i), m64(from));
            w64(dcTreeAddr(i) + 8, m64(from + 8));
        }
        hs(DM_TN, n - 1);
        dcExpandRange(copyP, idx, dmLen(m64(copyP)));
        w64(cp, wsub(m64(cp), 1));
        w64(mp, m64(copyP));
    }
}
static bool dcIsOperator(uint64_t s, uint64_t idx) { return dmLen(dmOperator(s, idx)) != 0; }
static bool dcIsProp(uint64_t s, uint64_t idx)
{
    uint8_t b = dmAt(s, idx + 1);
    return dmAt(s, idx) == 'p' && (b == 's' || b == 'g');
}
static uint64_t dcName(uint64_t s, uint64_t idx)
{
    uint64_t end = dmLen(s);
    if (idx >= end) return idx;
    if (dcIsOperator(s, idx) || dcIsProp(s, idx)) return idx + 2;
    if (dmAt(s, idx) == '0') return idx + 1;
    uint64_t pos = idx, length = 0;
    while (pos < end && dmIsDigit(dmAt(s, pos))) {
        uint64_t digit = (uint64_t)dmAt(s, pos) - 48;
        pos = pos + 1;
        uint64_t remaining = end - pos;
        if (digit > remaining || length > (remaining - digit) / 10) return idx;
        length = length * 10 + digit;
    }
    return pos + length;
}
static uint64_t dcFileNumber(uint64_t s, uint64_t idx)
{
    uint64_t cur = idx;
    while (true) {
        if (cur >= dmLen(s)) return idx;
        if (dmAt(s, cur) == '$') return cur + 1;
        if (cur + 1 - idx == 13) break;
        cur = cur + 1;
    }
    for (uint64_t i = idx; i <= cur; i++) if (!dcIsAlnum(dmAt(s, i))) return idx;
    return cur + 1;
}
static uint64_t dcPackage(uint64_t mp, uint64_t cp, uint64_t idx)
{
    uint64_t s = m64(mp);
    bool rec = hg(DM_REC) != 0;
    uint64_t cur = dmLen(dmStdPkg(s, idx)) != 0 ? idx + 2 : dcName(s, idx);
    if (rec && cur != idx) dcPushCount(s, idx, cur - idx, cp);
    if (dmAt(s, cur) == 'U') {
        uint64_t fid = dcFileNumber(s, cur + 1);
        if (rec && fid != cur + 1) dcPushCount(s, cur, fid - cur, cp);
        cur = fid;
    }
    return cur;
}
static uint64_t dcType(uint64_t mp, uint64_t cp, uint64_t idx);
static uint64_t dcTypes(uint64_t mp, uint64_t cp, uint64_t start)
{
    uint64_t idx = start;
    while (idx < dmLen(m64(mp)) && dmAt(m64(mp), idx) != 'E') {
        STEP();
        uint64_t cur = dcType(mp, cp, idx);
        if (cur == idx) return cur;
        idx = cur;
    }
    return idx;
}
static uint64_t dcClassType(uint64_t mp, uint64_t cp, uint64_t idx)
{
    uint64_t saved = m64(cp);
    if (idx + 2 >= dmLen(m64(mp)) || dmAt(m64(mp), idx + 1) != 'N') return idx;
    (void)dcExpandAt(mp, idx + 2);
    uint64_t fid = dcPackage(mp, cp, idx + 2);
    (void)dcExpandAt(mp, fid);
    uint64_t cur = dcName(m64(mp), fid);
    if (hg(DM_REC) != 0 && cur != fid) dcPushCount(m64(mp), fid, cur - fid, cp);
    uint8_t ch = dmAt(m64(mp), cur);
    if (ch == 'I') {
        uint64_t inner = m64(cp), end = dcTypes(mp, cp, cur + 1);
        if (dmAt(m64(mp), end) == 'E') return end + 1;
        dcPopIfRec(cp, inner);
    } else if (ch == 'E') {
        return cur + 1;
    }
    dcPopIfRec(cp, saved);
    return idx;
}
static uint64_t dcFunctionType(uint64_t mp, uint64_t cp, uint64_t idx)
{
    uint64_t saved = m64(cp), ret = dcType(mp, cp, idx + 2), cur = dcTypes(mp, cp, ret);
    if (dmAt(m64(mp), cur) == 'E') return cur + 1;
    dcPopIfRec(cp, saved);
    return idx;
}
static uint64_t dcTupleType(uint64_t mp, uint64_t cp, uint64_t idx)
{
    uint64_t s = m64(mp), cur = dcNumber(s, idx + 1);
    if (cur == idx + 1 || cur >= dmLen(s)) return idx;
    uint64_t saved = m64(cp), left = dcGetNumber(dmSub(s, idx + 1, cur - idx - 1)), end = cur;
    while (end < dmLen(m64(mp)) && dmAt(m64(mp), end) != 'E' && left != 0) {
        STEP();
        uint64_t nx = dcType(mp, cp, end);
        if (nx == end) break;
        end = nx;
        left = left - 1;
    }
    if (cur != end && dmAt(m64(mp), end) == 'E') return end + 1;
    dcPopIfRec(cp, saved);
    return idx;
}
static uint64_t dcArrayType(uint64_t mp, uint64_t cp, uint64_t idx)
{
    uint64_t saved = m64(cp);
    if (idx + 1 < dmLen(m64(mp))) {
        uint64_t cur = dcNumber(m64(mp), idx + 1);
        if (cur < dmLen(m64(mp))) {
            uint64_t end = dcType(mp, cp, cur);
            if (end != cur) return end;
        }
    }
    dcPopIfRec(cp, saved);
    return idx;
}
static uint64_t dcTypeBody(uint64_t mp, uint64_t cp, uint64_t idx)
{
    uint64_t s = m64(mp);
    if (idx >= dmLen(s) || hg(DM_OVF) != 0) return idx;
    uint8_t ch = dmAt(s, idx);
    uint64_t saved = m64(cp), id = hg(DM_TN);
    bool rec = hg(DM_REC) != 0;
    if (rec) dcPushCount(s, idx, 0, cp);
    uint64_t nx = idx;
    if (ch == 'C' || ch == 'R' || ch == 'N') nx = dcClassType(mp, cp, idx);
    else if (ch == 'F') { uint8_t k = dmAt(s, idx + 1); if (k == '0' || k == 'C') nx = dcFunctionType(mp, cp, idx); }
    else if (ch == 'T') nx = dcTupleType(mp, cp, idx);
    else if (ch == 'P') nx = dcType(mp, cp, idx + 1);
    else if (ch == 'A' || ch == 'V') nx = dcArrayType(mp, cp, idx);
    else if (ch == 'k') { dcPopIfRec(cp, saved); return idx + 1; }
    else if (ch == 'G') { uint64_t end = dcNumber(s, idx + 1); nx = end != idx + 1 ? end : idx; }
    else if (ch == 'Y') {
        uint64_t changed = dcExpandAt(mp, idx), end = hg(DM_OUTIDX);
        dcPopIfRec(cp, saved);
        return changed == 0 ? idx : end;
    } else if (ch != 0 && strchr("nucbfdasilqhtjmrDv", ch)) {
        dcPopIfRec(cp, saved);
        if (ch != 'D') return idx + 1;
        return dmAt(s, idx + 1) == 'h' ? idx + 2 : idx;
    }
    if (rec) { if (nx != idx) dcAssign(mp, dmCell(s), id, cp, idx, nx); else dcPop(cp, saved); }
    return nx;
}
static uint64_t dcType(uint64_t mp, uint64_t cp, uint64_t idx)
{
    STEP();
    if (++g_depth > g_maxdepth) g_maxdepth = g_depth;
    uint64_t r = dcTypeBody(mp, cp, idx);
    g_depth--;
    return r;
}
static bool dcIsCompressed(uint64_t s)
{
    for (uint64_t pos = dmFindCh(s, 'Y', 0); pos != DM_NPOS; pos = dmFindCh(s, 'Y', pos + 1))
        if (dcNumber(s, pos + 1) != pos + 1) return true;
    return false;
}
static bool dcIsVarDecl(uint64_t s)
{
    hs(DM_REC, 0);
    uint8_t ch = dmAt(s, 0);
    uint64_t idx = 0;
    if (ch == 'E') return true;
    if (ch == 'Y' || ch == 'K') idx = dcNumber(s, 1);
    else if (dmIsDigit(ch)) { idx = dcName(s, 0); if (dmAt(s, idx) == 'K') idx = dcNumber(s, idx + 1); }
    else return false;
    return dmAt(s, idx) == 'E';
}
static void dcSpanVar(void)
{
    uint64_t mp = DM_DEC, start = hg(DM_DCI);
    if (start >= dmLen(m64(mp))) { hs(DM_REC, 0); return; }
    hs(DM_REC, 1);
    uint64_t change = dcExpandAt(mp, start), s = m64(mp);
    if (dmIsDigit(dmAt(s, start))) {
        uint64_t idx = dcName(s, start);
        if (idx != start && change == 0) (void)dcPush(s, start, idx - start);
    }
    hs(DM_REC, 0);
}
static void dcSpanFunc(void)
{
    uint64_t mp = DM_DEC, start = hg(DM_DCI);
    if (start >= dmLen(m64(mp)) || dmAt(m64(mp), start) == 'L') return;
    hs(DM_REC, 1);
    uint64_t idx = start, change = dcExpandAt(mp, idx), s = m64(mp);
    if (dmIsDigit(dmAt(s, idx)) || dcIsOperator(s, idx) || dcIsProp(s, idx)) {
        idx = dcName(s, idx);
        if (idx != start && change == 0) {
            (void)dcPush(s, start, dmLen(s) - start);
            (void)dcPush(s, start, idx - start);
        }
    }
    change = dcExpandAt(mp, idx);
    if (dmAt(m64(mp), idx) == 'K') {
        uint64_t nx = dcNumber(m64(mp), idx + 1);
        if (nx != idx + 1 && change == 0) { (void)dcPush(m64(mp), idx, nx - idx); idx = nx; }
    }
    if (dmAt(m64(mp), idx) == 'I') {
        uint64_t nx = dcTypes(mp, dmCell(0), idx + 1);
        if (nx != idx + 1) idx = nx;
    }
    if (dmAt(m64(mp), idx) == 'H') (void)dcTypes(mp, dmCell(0), idx + 1);
    hs(DM_REC, 0);
}
static uint64_t dcExtendPath(uint64_t mp, uint64_t cp, uint64_t idx, uint64_t entity)
{
    uint64_t copyP = dmCell(m64(mp)), ty = dcType(mp, cp, idx + 1), change = dcExpandAt(mp, ty);
    if (dmAt(m64(mp), ty) != 'U') return ty;
    uint64_t lid = dcFileNumber(m64(mp), ty + 1);
    if (lid != ty + 1 && change == 0) dcPushCount(m64(mp), ty, lid - ty, cp);
    change = dcExpandAt(mp, lid);
    if (dmAt(m64(mp), lid) != 'K') return idx;
    uint64_t nx = dcNumber(m64(mp), lid + 1);
    dcAssign(mp, copyP, entity, cp, idx, nx);
    if (nx != lid + 1 && change == 0) dcPushCount(m64(mp), lid, nx - lid, cp);
    return nx;
}
static uint64_t dcLambdaPath(uint64_t mp, uint64_t cp, uint64_t idx, uint64_t entity, uint64_t change)
{
    uint64_t s = m64(mp), nx = dcNumber(s, idx + 1);
    if (nx == dmLen(s) - 1 && dmAt(s, nx) == 'E') return idx;
    if (nx == idx + 1) nx = idx;
    if (nx != idx || change > 0) dcAssign(mp, dmCell(s), entity, cp, idx, nx);
    return nx;
}
static uint64_t dcParamsPath(uint64_t mp, uint64_t cp, uint64_t copyP, uint64_t idx, uint64_t entity, uint64_t from)
{
    uint64_t end = dcTypes(mp, cp, from);
    if (dmAt(m64(mp), end) == 'E') { dcAssign(mp, copyP, entity, cp, idx, end + 1); return end + 1; }
    if (end == dmLen(m64(mp))) { dcAssign(mp, copyP, entity, cp, idx, end); return end; }
    return idx;
}
static uint64_t dcGenericPath(uint64_t mp, uint64_t cp, uint64_t idx, uint64_t entity, uint64_t from)
{
    uint64_t copyP = dmCell(m64(mp)), end = dcTypes(mp, cp, from + 1);
    uint8_t ch = dmAt(m64(mp), end);
    if (ch == 'E') { dcAssign(mp, copyP, entity, cp, idx, end + 1); return end + 1; }
    if (ch == 'H') return dcParamsPath(mp, cp, copyP, idx, entity, end + 1);
    return idx;
}
static uint64_t dcNamePath(uint64_t mp, uint64_t cp, uint64_t idx, uint64_t entity, uint64_t change0)
{
    uint64_t copyP = dmCell(m64(mp)), nameIdx = dcName(m64(mp), idx), nx = nameIdx;
    if (dmAt(m64(mp), nx) == 'K') nx = dcNumber(m64(mp), nx + 1);
    if (nx != idx && change0 == 0) dcPushCount(m64(mp), idx, nx - idx, cp);
    if (nx < dmLen(m64(mp))) {
        uint64_t flag = nx, change = dcExpandAt(mp, flag);
        uint8_t ch = dmAt(m64(mp), flag);
        if (ch == 'U') {
            nx = dcFileNumber(m64(mp), nameIdx + 1);
            dcAssign(mp, copyP, entity, cp, idx, nx);
            if (nx != flag + 1 && change == 0) dcPushCount(m64(mp), flag, wsub(nx, flag), cp);
            if (nx == nameIdx + 1) nx = nameIdx;
        } else if (ch == 'I') nx = dcGenericPath(mp, cp, idx, entity, flag);
        else if (ch == 'H') nx = dcParamsPath(mp, cp, copyP, idx, entity, nameIdx + 1);
        else nx = nameIdx;
    }
    if (nx == nameIdx) { dcSetLen(entity, nameIdx - idx); dcPop(cp, 1); }
    return nx;
}
static uint64_t dcParsePath(uint64_t text)
{
    uint64_t mp = dmCell(text), cp = dmCell(0), idx = 0;
    hs(DM_REC, 1);
    while (idx < dmLen(m64(mp)) && hg(DM_OVF) == 0) {
        STEP();
        uint8_t ch = dmAt(m64(mp), idx);
        uint64_t change = dcExpandAt(mp, idx), s = m64(mp), copyP = dmCell(s);
        w64(cp, dcPush(s, idx, 0));
        uint64_t entity = wsub(hg(DM_TN), 1), nx = idx;
        if (ch == '0') {
            nx = dcNumber(s, idx + 1);
            if (nx != idx + 1) dcAssign(mp, copyP, entity, cp, idx, nx);
            if (nx == idx + 1 || change > 0) nx = idx;
        } else if (dmIsDigit(ch) || dcIsOperator(s, idx) || dcIsProp(s, idx)) nx = dcNamePath(mp, cp, idx, entity, change);
        else if (ch == 'X') nx = dcExtendPath(mp, cp, idx, entity);
        else if (ch == 'L') nx = dcLambdaPath(mp, cp, idx, entity, change);
        else if (dmLen(dmStdPkg(s, idx)) != 0) {
            nx = dcPackage(mp, cp, idx);
            if (nx != idx || change == 0) dcAssign(mp, copyP, entity, cp, idx, nx);
        }
        if (nx == idx) { dcPop(cp, 0); break; }
        idx = nx;
    }
    hs(DM_DEC, m64(mp));
    hs(DM_REC, 0);
    return idx;
}
static uint64_t dmDecompress(uint64_t name)
{
    if (!dcIsCompressed(name) || dmAt(name, 0) != '_' || dmAt(name, 1) != 'C') return name;
    uint64_t pid = dmAt(name, 2) == 'V' ? 3 : 2;
    uint8_t a = dmAt(name, pid), b = dmAt(name, pid + 1);
    if (a == 'G' && (b == 'V' || b == 'P' || b == 'F')) return name;
    if (a == 'P' && b == 'I') {
        pid = pid + 2;
        hs(DM_DCI, dcParsePath(dmFrom(name, pid)));
        if (dcIsCompressed(hg(DM_DEC))) dcSpanFunc();
        return dmCat(dmSub(name, 0, pid), hg(DM_DEC));
    }
    if (a != 'N') return dmFrom(name, pid);
    pid = pid + 1;
    hs(DM_DCI, dcParsePath(dmFrom(name, pid)));
    uint64_t rest = dmFrom(hg(DM_DEC), hg(DM_DCI));
    if (dcIsCompressed(rest)) { if (dcIsVarDecl(rest)) dcSpanVar(); else dcSpanFunc(); }
    return dmCat(dmSub(name, 0, pid), hg(DM_DEC));
}
/* ehDemangle's arena set-up (demangler.cj), then dmDecompress. */
static uint64_t dem_run(const uint8_t *name, uint64_t len, uint64_t cap)
{
    free(g_img);
    g_img = calloc(1, cap);
    if (!g_img) abort();
    g_size = cap;
    g_steps = 0;
    hs(DM_CAP, cap & ~7ULL);
    hs(DM_USED, DM_HDR_BYTES);
    if (len > cap - DM_HDR_BYTES) return 0;
    uint64_t off = dmAlloc(len);
    if (off == 0) return 0;
    if (len) memcpy(g_img + off, name, len);
    uint64_t r = dmDecompress(dmStr(off, len));
    VERIFY_ASSERT_MSG(dmLen(r) == 0 || bp_in(r >> 32, dmLen(r)), "decompressed name inside arena");
    return r;
}
static void demangle_selftest(void)
{
    static const char in[] = "_CN3foo3barY_Y0_E", want[] = "_CN3foo3bar3foo3barE";
    uint64_t r = dem_run((const uint8_t *)in, sizeof in - 1, 16384);
    if (dmLen(r) != sizeof want - 1 || memcmp(g_img + (r >> 32), want, sizeof want - 1) != 0) {
        fprintf(stderr, "selftest: got '%.*s'\n", (int)dmLen(r), (const char *)g_img + (r >> 32));
        VERIFY_ASSERT_MSG(false, "well-formed compressed name expands");
    }
}
/* Each back-reference copies the whole string, so the arena fills quadratically. */
static void demangle_bomb(void)
{
    uint8_t n[1023];
    uint64_t l = 0;
    memcpy(n, "_CN200", 6); l = 6;
    while (l < 206) n[l++] = 'a';
    while (l + 3 <= sizeof n) { n[l++] = 'Y'; n[l++] = '0'; n[l++] = '_'; }
    (void)dem_run(n, l, 4096);
}
/* 2^64 in base 62 followed by '_': v wraps to 0 and the reference silently means entry 1. */
static void demangle_wrap(void) { (void)dem_run((const uint8_t *)"_CN3foo3barYLygHa16AHYG_E", 25, 16384); }
static void demangle_fuzz(void)
{
    static const char *const T[] = {"Y0_", "Y1_", "Y2_", "YZ_", "Y_", "3foo", "3bar", "1a", "0", "K0_", "U", "I", "E", "H", "CN",
        "RN", "NN", "F0", "FC", "T1_", "T2_", "A0_", "V3_", "P", "k", "G0_", "l", "i", "Dh", "X", "L", "L0_", "aa", "cx", "ps",
        "pl", "abc$", "0123456789abc", "9", "99", "_", "ix", "YLygHa16AHYG_", "Yzzzzzzzzzzzz_"};
    static const char *const P[] = {"_CN", "_CN", "_CN", "_CPI", "_CVN", "_CP", "_CGV", ""};
    static const uint16_t C[] = {512, 520, 560, 700, 1024, 1536, 1800, 2048, 3000, 4096, 4096, 8192, 16384, 16384};
    uint8_t n[1023];
    g_maxdepth = 0;
    for (uint64_t it = 0; it < 60000; it++) {
        uint64_t l = 0, want = it % 50 == 0 ? 1000 : 4 + rnd() % 60;
        const char *p = P[rnd() % 8];
        memcpy(n, p, strlen(p)); l = strlen(p);
        const char *only = it % 200 == 0 ? T[rnd() % (sizeof T / sizeof T[0])] : NULL;
        while (l < want) {
            const char *t = only && l > 8 ? only : T[rnd() % (sizeof T / sizeof T[0])];
            uint64_t k = strlen(t);
            if (l + k > sizeof n) break;
            memcpy(n + l, t, k); l += k;
        }
        if (rnd() % 10 == 0) n[rnd() % l] = (uint8_t)rnd();
        (void)dem_run(n, l, C[rnd() % (sizeof C / sizeof C[0])]);
    }
    demangle_bomb();
    VERIFY_ASSERT_MSG(hg(DM_OVF) != 0, "expansion bomb stops at the arena limit");
    demangle_wrap();
    uint64_t l = 9;
    memcpy(n, "_CN1aY0_F", 9);
    memset(n + l, 'P', sizeof n - l);
    memcpy(n, "_CN1aHPPP", 9); memcpy(n + 1020, "Y0_", 3);
    (void)dem_run(n, sizeof n, 16384);
    printf("demangle: deepest dcType recursion %llu (1023-byte name, 16384-byte arena)\n", (unsigned long long)g_maxdepth);
}
