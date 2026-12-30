/* Independent RFC 3629 (Table 3-7) reference used as the oracle by the UTF-8 and JSON harnesses. */
#ifndef STDX_FUZZ_NET_UTF8_REF_H
#define STDX_FUZZ_NET_UTF8_REF_H

#include <stdbool.h>
#include <stdint.h>

static bool ref_in(uint8_t b, uint8_t lo, uint8_t hi)
{
    return b >= lo && b <= hi;
}

/* Length of the well-formed sequence at p, or 0 when ill-formed or truncated. */
static int64_t ref_seq_len(const uint8_t* p, int64_t avail)
{
    uint8_t a = p[0];
    if (a <= 0x7F) {
        return 1;
    }
    if (ref_in(a, 0xC2, 0xDF)) {
        return (avail >= 2 && ref_in(p[1], 0x80, 0xBF)) ? 2 : 0;
    }
    if (ref_in(a, 0xE0, 0xEF)) {
        uint8_t lo = a == 0xE0 ? 0xA0 : 0x80;
        uint8_t hi = a == 0xED ? 0x9F : 0xBF;
        return (avail >= 3 && ref_in(p[1], lo, hi) && ref_in(p[2], 0x80, 0xBF)) ? 3 : 0;
    }
    if (ref_in(a, 0xF0, 0xF4)) {
        uint8_t lo = a == 0xF0 ? 0x90 : 0x80;
        uint8_t hi = a == 0xF4 ? 0x8F : 0xBF;
        return (avail >= 4 && ref_in(p[1], lo, hi) && ref_in(p[2], 0x80, 0xBF) &&
                ref_in(p[3], 0x80, 0xBF)) ? 4 : 0;
    }
    return 0;
}

static bool ref_valid_utf8(const uint8_t* p, int64_t len)
{
    int64_t i = 0;
    while (i < len) {
        int64_t n = ref_seq_len(p + i, len - i);
        if (n == 0) {
            return false;
        }
        i += n;
    }
    return true;
}

#endif
