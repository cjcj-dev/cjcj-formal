static void extra(void)
{
    VERIFY_ASSERT(!CJ_STRTOD("") && !CJ_STRTOD("xyz") && !CJ_STRTOD("2a"));
    g_malloc_fail = 1;
    VERIFY_ASSERT(!CJ_STRTOD("2"));
    g_malloc_fail = 0;
}
