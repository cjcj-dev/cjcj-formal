static void extra(void)
{
    uint8_t table[] = {255,255,1,4, 0,3,8,1, 1,0};
    VERIFY_ASSERT(!lsdaDecodeBounded(NULL, table).valid);
    VERIFY_ASSERT(!lsdaDecodeBounded(table, NULL).valid);
    VERIFY_ASSERT(!scanEhTableBounded(NULL, 1, 0, 1, 4).hasLandingPad);
    VERIFY_ASSERT(!scanEhTableBounded(table, 0, 0, 1, 4).hasLandingPad);
    VERIFY_ASSERT(!scanEhTableBounded(table, 10, 0, 0, 4).hasLandingPad);
    VERIFY_ASSERT(!scanEhTableBounded(table, 10, 0, 4, 4).hasLandingPad);
    VERIFY_ASSERT(scanEhTableBounded(table, 10, 0, 1, 4).isCaught);
    table[8] = 0;
    VERIFY_ASSERT(scanEhTableBounded(table, 10, 0, 1, 4).landingPad == 8);
    table[7] = 0;
    VERIFY_ASSERT(scanEhTableBounded(table, 10, 0, 1, 4).hasLandingPad);
    table[6] = 0;
    VERIFY_ASSERT(!scanEhTableBounded(table, 10, 0, 1, 4).hasLandingPad);
    uint8_t fixed[] = {255,255,3,13,0,0,0,0,3,0,0,0,8,0,0,0,0};
    VERIFY_ASSERT(scanEhTableBounded(fixed, sizeof fixed, 0, 1, 4).landingPad == 8);
    fixed[3] = 11;
    VERIFY_ASSERT(!scanEhTableBounded(fixed, sizeof fixed, 0, 1, 4).hasLandingPad);
    LsdaHeaderView h = {0};
    uint8_t a[4] = {0};
    VERIFY_ASSERT(!lsdaMatchActionChainBounded(&h, 1, a, a+4, 4));
    h.actionTableStart = a+1;
    h.exceptionTypeStart = a;
    VERIFY_ASSERT(!lsdaMatchActionChainBounded(&h, 1, a, a+4, 4));
    h.actionTableStart = a;
    h.exceptionTypeStart = NULL;
    VERIFY_ASSERT(!lsdaMatchActionChainBounded(&h, 0, a, a+4, 4));
    VERIFY_ASSERT(!lsdaMatchActionChainBounded(&h, 5, a, a+4, 4));
    /* Include cycles, out-of-range jumps, truncated offsets and negative filters. */
    for (unsigned i = 0; i < 65536; ++i) {
        a[0] = i >> 8; a[1] = i;
        for (int n = 1; n <= 4; n++) {
            h.exceptionTypeStart = a+n;
            uint64_t v = lsdaMatchActionChainBounded(&h, 1, a, a+n, 4);
            VERIFY_ASSERT(v == 0 || v == 1 || v == LSDA_ACTION_CLEANUP);
        }
    }
    VERIFY_ASSERT(readUleb128(a, NULL).valid && readSleb128(a, NULL).valid);
}
