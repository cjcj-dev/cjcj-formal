static void extra(void)
{
    char dummy[] = "x";
    VERIFY_ASSERT(!ExpandStr(dummy, 2, 2) && !ExpandStr(NULL, 1, 2));
    for (int i = 0; i < 8; i++) {
        Stream s = {"", 1, 0, 1};
        bool oom = false;
        size_t len = 1;
        heap_reset(i & 1);
        char *p = ReadUntil((FILE*)&s, 0, i & 2 ? &len : NULL, i & 4 ? &oom : NULL);
        VERIFY_ASSERT((p == NULL) == (i & 1));
        if (p) VERIFY_ASSERT(!*p && (!(i & 2) || !len));
        if (i & 4) VERIFY_ASSERT(oom == (i & 1));
        free(p);
        check_clean();
    }
    heap_reset(0);
    Stream partial = {"bad", 3, 0, 1};
    VERIFY_ASSERT(!ReadUntil((FILE*)&partial, 0, NULL, NULL));
    check_clean();
}
