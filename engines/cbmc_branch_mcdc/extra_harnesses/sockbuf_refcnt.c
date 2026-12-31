static void extra(void)
{
    g_hook_action = HOOK_NONE;
    g_hook_target = NULL;
    reset_alloc_tracker();
    VERIFY_ASSERT(!CJ_SOCKET_MallocWithInit(0) && !CJ_SOCKET_MallocWithInit(SIZE_MAX));
    VERIFY_ASSERT(!CJ_SOCKET_BufferInit(-1, 1, 1));
    VERIFY_ASSERT(!CJ_SOCKET_BufferInit(1, 0, 1) && !CJ_SOCKET_BufferInit(1, 1, 0));
    VERIFY_ASSERT(!CJ_SOCKET_ClampWindowSize(0, 1, 0));
    SocketBuffer *s = CJ_SOCKET_BufferInit(42, 4, 4);
    char b[4] = "abc";
    for (int timeout = -1; timeout <= 0; ++timeout) {
        VERIFY_ASSERT(CJ_SOCKET_BufferRead(s, 1, 4, timeout, 0) == 1);
        VERIFY_ASSERT(CJ_SOCKET_BufferRecvFrom(s, 1, 4, timeout, NULL, 0) == 1);
        VERIFY_ASSERT(CJ_SOCKET_BufferWrite(s, 2, 4, timeout, 0) == 2);
        VERIFY_ASSERT(CJ_SOCKET_BufferSendto(s, 3, 4, timeout, NULL, 0) == 1);
    }
    for (int i = 0; i < 2; i++) {
        SocketBuffer *p = i ? NULL : s;
        VERIFY_ASSERT(!CJ_SOCKET_BufferRead(p, 4, 4, 0, 0));
        VERIFY_ASSERT(!CJ_SOCKET_BufferRecvFrom(p, 4, 4, 0, NULL, 0));
        VERIFY_ASSERT(!CJ_SOCKET_BufferWrite(p, 4, 4, 0, 0));
        VERIFY_ASSERT(!CJ_SOCKET_BufferSendto(p, 4, 4, 0, NULL, 0));
    }
    VERIFY_ASSERT(!CJ_SOCKET_BufferRCopy(NULL, b, 1, 1));
    VERIFY_ASSERT(!CJ_SOCKET_BufferWCopy(NULL, b, 1, 1));
    VERIFY_ASSERT(!CJ_SOCKET_BufferRCopy(s, b, 0, 1) && !CJ_SOCKET_BufferRCopy(s, b, 1, 0));
    VERIFY_ASSERT(!CJ_SOCKET_BufferWCopy(s, b, 0, 1) && !CJ_SOCKET_BufferWCopy(s, b, 1, 0));
    VERIFY_ASSERT(CJ_SOCKET_BufferRCopy(s, b, 1, 2) == -1 && CJ_SOCKET_BufferRCopy(s, b, 4, 5) == -1);
    VERIFY_ASSERT(CJ_SOCKET_BufferWCopy(s, b, 1, 2) == -1 && CJ_SOCKET_BufferWCopy(s, b, 4, 5) == -1);
    VERIFY_ASSERT(CJ_SOCKET_BufferRCopy(s, NULL, 4, 1) == -1 && CJ_SOCKET_BufferWCopy(s, NULL, 4, 1) == -1);
    VERIFY_ASSERT(CJ_SOCKET_BufferClose(s, -1) == 0 && !g_live_allocs);
    /* Drop the other owner's reference immediately after a successful increment. */
    for (int i = 0; i < 4; ++i) {
        reset_alloc_tracker();
        g_hook_target = s = CJ_SOCKET_BufferInit(42, 4, 4);
        g_hook_fired = false;
        g_hook_action = HOOK_DECREF_AFTER_CAS;
        if (i < 2) VERIFY_ASSERT(!CJ_SOCKET_BufferWCopy(s, b, 4, i ? 1 : 5));
        if (i == 2) VERIFY_ASSERT(!CJ_SOCKET_BufferRead(s, 0, 1, 0, 0));
        if (i == 3) VERIFY_ASSERT(!CJ_SOCKET_BufferRecvFrom(s, 0, 1, 0, NULL, 0));
        VERIFY_ASSERT(g_hook_fired && !g_live_allocs);
    }
}
