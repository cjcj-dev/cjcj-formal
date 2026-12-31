static void extra(void)
{
    VERIFY_ASSERT(ServerAlpnProtosDataInit(NULL, 1) == NULL);
    VERIFY_ASSERT(ServerAlpnProtosDataInit((const unsigned char *)"", 0) == NULL);
}
