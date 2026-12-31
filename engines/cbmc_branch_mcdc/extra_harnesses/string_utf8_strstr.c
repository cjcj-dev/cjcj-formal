static void extra(void)
{
    uint8_t s[1024] = {0};
    VERIFY_ASSERT(CJ_CORE_FromCharToUtf8(0xd800, s) == -1);
    VERIFY_ASSERT(CJ_CORE_FromCharToUtf8(0xdfff, s) == -1);
    VERIFY_ASSERT(CJ_CORE_LastIndexOfByte(NULL, 1, 'a') == -1);
    s[1023] = 'a';
    VERIFY_ASSERT(CJ_CORE_CountOfByte(s, sizeof s, 'a') == 1);
    VERIFY_ASSERT(!CJ_CORE_CountAndIndexOfByte(s, INT64_MAX, 'a'));
}
