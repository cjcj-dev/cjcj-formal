static void extra(void)
{
    MatchContext s = {0};
    uint32_t a, b;
    bool x, y;
    heap_reset(0);
    ReleaseTlsMatchData(&s, NULL, 0, false);
    pcre2_match_data *first = AcquireTlsMatchData(&s, 0, &a, &x);
    CHECK(first && x && a >= 1, "minimum size");
    ReleaseTlsMatchData(&s, first, a, x);
    CHECK(AcquireTlsMatchData(&s, 1, &a, &x) == first, "reuse");
    pcre2_match_data *nested = AcquireTlsMatchData(&s, 1, &b, &y);
    CHECK(nested && first != nested, "nested calls have separate storage");
    ReleaseTlsMatchData(&s, nested, b, y);
    ReleaseTlsMatchData(&s, first, a, x);
    first = AcquireTlsMatchData(&s, CJ_REGEX_TLS_OVEC_MAX, &a, &x);
    CHECK(first && x && a == CJ_REGEX_TLS_OVEC_MAX, "grow");
    ReleaseTlsMatchData(&s, first, a, x);
    nested = AcquireTlsMatchData(&s, CJ_REGEX_TLS_OVEC_MAX + 1, &b, &y);
    CHECK(nested && !y, "oversized request stays outside TLS");
    ReleaseTlsMatchData(&s, nested, b, y);
    pcre2_match_data_free(s.matchData);
    CHECK(!g_objects, "no cached data leaked");
}
