static void extra(void)
{
    uint8_t b[48];
    memset(b, 'a', sizeof b);
    for (int n = 0; n <= 40; ++n) {
        VERIFY_ASSERT(CJ_ReadString(b, 0, n) == n);
        for (int j = 0; j < n; ++j)
            for (int c = 0; c < 256; ++c) {
                b[j] = c;
                int structural = c == '[' || c == ']' || c == '{' || c == '}' || c == '"' || c == '\\';
                int stop = c < 32 || c == '"' || (c == '\\' && j+1 == n);
                VERIFY_ASSERT(CJ_JSON_StreamFindStructural(b, 0, n) == (structural ? j : n));
                VERIFY_ASSERT(CJ_JSON_StreamFindStringStop(b, 0, n) == (stop ? j : n));
                if (c == '"') VERIFY_ASSERT(CJ_ReadString(b, 0, n) == j);
                b[j] = 'a';
            }
    }
    VERIFY_ASSERT(CJ_JSON_StreamFindStringStop((const uint8_t*)"a\\\n", 0, 3) == 1);
}
