static void extra(void)
{
    uint8_t img[64] = {127,'E','L','F',2,1};
    g_img = NULL; /* native main freed the last image */
    img[24] = 16;
    img_new(img, sizeof img);
    VERIFY_ASSERT(elfMainLoadBias(0, 48) == 32);
    free(g_img);
}
