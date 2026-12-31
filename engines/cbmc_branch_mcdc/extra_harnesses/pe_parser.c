static void extra(void)
{
    uint8_t img[24] = "/1234567/\0      abcdefgh";
    PeHeaderInfo h = {0};
    g_img = NULL;
    img_new(img, sizeof img);
    VERIFY_ASSERT(peRvaToAddr(false, 1) == BP_NONE);
    VERIFY_ASSERT(peParseCoffStrOffset(0) == 1234567);
    VERIFY_ASSERT(peParseCoffStrOffset(8) == 0);
    VERIFY_ASSERT(!peMatchSectionName(false, &h, 16, img+16, 0));
    VERIFY_ASSERT(peMatchSectionName(false, &h, 16, img+16, 8));
    free(g_img);
}
