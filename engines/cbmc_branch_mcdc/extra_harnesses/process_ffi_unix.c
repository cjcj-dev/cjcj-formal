static void extra(void)
{
    for (int hooks = 0; hooks <= 1; ++hooks) {
        g_depth = g_io_fail = 0;
        g_hooks = hooks;
        g_enter = hooks ? enter_hook : NULL;
        g_leave = hooks ? exit_hook : NULL;
        g_partial = 1;
        g_eintr = 2;
        g_io_len = 3;
        g_io = "abc";
        g_io_done = 0;
        VERIFY_ASSERT(CJ_OS_FileWrite(5, g_io, 3));
        VERIFY_ASSERT(g_io_done == 3 && !g_depth && !g_eintr);
    }
    g_leave = NULL;
    VERIFY_ASSERT(!EnterBlockingSyscall());
    environ = NULL;
    VERIFY_ASSERT(!GetCurrentProcessEnvironment(42));
    environ = g_args;
    for (int fail = 2; fail <= 3; ++fail) {
        heap_reset(fail);
        VERIFY_ASSERT(!GetCurrentProcessEnvironment(42) && g_alloc_failed && !g_heap_live);
    }
}
