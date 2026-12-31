static void extra(void)
{
    uint8_t b[520];
    VERIFY_ASSERT(CJ_JSON_WriteBufferAppendInt(b, INT64_MIN) == 20);
    VERIFY_ASSERT(!memcmp(b, "-9223372036854775808", 20));
    VERIFY_ASSERT(CJ_JSON_WriteBufferAppendInt(b, 0) == 1 && *b == '0');
    VERIFY_ASSERT(CJ_JSON_WriteBufferAppendUint(b, UINT64_MAX) == 20);
    double values[] = {0.125, 1.0000000000000002, -1.2e-200};
    for (int i = 0; i < 3; i++) {
        int64_t n = CJ_JSON_WriteBufferAppendFloat(b, sizeof b, values[i]);
        VERIFY_ASSERT(n > 0 && CJ_JSON_ParseFloat64(b, 0, n) == values[i]);
        b[0] = '!';
        VERIFY_ASSERT(CJ_JSON_WriteBufferAppendFloat(b, n-1, values[i]) == n && b[0] == '!');
        VERIFY_ASSERT(CJ_JSON_ParseFloat64(b, 0, n) == HUGE_VAL);
    }
    memset(b, '0', sizeof b);
    VERIFY_ASSERT(CJ_JSON_ParseFloat64(b, 0, 512) == 0);
    VERIFY_ASSERT(CJ_JSON_ParseFloat64(b, 1, 1) == 0);
    VERIFY_ASSERT(CJ_JSON_ParseFloat64(NULL, 0, 1) == HUGE_VAL);
    VERIFY_ASSERT(CJ_JSON_ParseFloat64(b, -1, 1) == HUGE_VAL);
    VERIFY_ASSERT(CJ_JSON_ParseFloat64(b, 0, INT32_MAX) == HUGE_VAL);
    for (int n = 0; n <= 40; ++n)
        for (int j = 0; j <= n; ++j)
            for (unsigned c = 0; c < 256; ++c) {
                b[j] = c;
                int stop = c < 32 || c == '"' || c == '\\';
                VERIFY_ASSERT(CJ_JSON_ScanStringStop(b, 0, n) == (stop ? j : n));
                b[j] = '0';
            }
}
