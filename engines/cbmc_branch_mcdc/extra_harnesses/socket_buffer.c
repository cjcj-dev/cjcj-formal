static void extra(void)
{
    heap_reset(0);
    CHECK(!CJ_SOCKET_MallocWithInit(0), "reject zero");
    CHECK(!CJ_SOCKET_ClampWindowSize(0, 1, 0), "empty window");
    SocketBuffer *s = CJ_SOCKET_BufferInit(FD, 4, 4);
    CHECK(s && CJ_SOCKET_BufferRCopy(s, NULL, 1, 1) == -1, "null destination");
    CHECK(CJ_SOCKET_BufferWCopy(s, NULL, 1, 1) == -1, "null source");
    CHECK(CJ_SOCKET_BufferClose(s, FD) == 0 && !g_heap_live, "balanced references");
}
