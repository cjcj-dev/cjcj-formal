static void extra(void)
{
    g_open_fails = g_bad_read = 0;
    g_file_len = HEADER + ENTRY + 1;
    heap_reset(0);
    for (int i = 0; i < 5; i++) {
        memset(g_file, 0, sizeof g_file);
        put(16, i == 0 ? HEADER-1 : HEADER+ENTRY);
        g_file[HEADER] = 'Z';
        put(HEADER+40, i == 1 ? UINT32_MAX : i == 2 ? INT32_MAX : 0);
        put(HEADER+44, i == 3 ? 0 : 1);
        if (i == 4) memset(g_file+HEADER, 'Z', ENTRY);
        int64_t n = -1;
        CHECK(!CJ_TIME_GetTzDataById("Z", &n), "malformed entry rejected");
        CHECK(!g_open_fds && !g_heap_live, "cleanup");
    }
}
