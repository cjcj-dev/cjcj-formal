static void extra(void)
{
    StackMapTableView t = {0};
    VERIFY_ASSERT(!getDerivedPtrRows(&t, 0, 1));
    VERIFY_ASSERT(!getDerivedPtrRows(&t, 2, 1));
    VERIFY_ASSERT(!getDerivedPtrRows(&t, 1, UINT32_MAX));
    g_img = NULL;
    img_new((const uint8_t*)"!_", 2);
    uint64_t s = dmStr(0, 2);
    VERIFY_ASSERT(!dmSub(s, 3, 1));
    VERIFY_ASSERT(dcGetNumber(s) == DM_NPOS);
    free(g_img);
}
