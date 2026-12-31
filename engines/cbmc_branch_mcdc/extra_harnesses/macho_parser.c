static void extra(void)
{
    uint8_t img[48] = {0xcf,0xfa,0xed,0xfe};
    const uint8_t name[] = "0123456789abcdef";
    memcpy(img+32, name, 16);
    g_img = NULL;
    img_new(img, sizeof img);
    VERIFY_ASSERT(machoNameEq(32, name, 16));
    VERIFY_ASSERT(!machoNameEq(32, name, -1) && !machoNameEq(32, name, 17));
    for (int n = 0; n <= 17; n += 17) {
        VERIFY_ASSERT(!machoFindSegment(0, name, n).found);
        VERIFY_ASSERT(!machoFindSection(0, name, n, name, 1).found);
        VERIFY_ASSERT(!machoFindSection(0, name, 1, name, n).found);
    }
    free(g_img);
}
