static void extra(void)
{
    g_stat_ok = 1;
    tar_failures();
    g_st.st_uid = g_st.st_gid = UINT32_MAX;
    VERIFY_ASSERT(CJ_TAR_GetUid("p") == -1 && CJ_TAR_GetGid("p") == -1);
    g_st.st_mode = S_IFREG;
    open_errno = ELOOP;
    VERIFY_ASSERT(CJ_TAR_SetMode("p", 0600) == -1);
    open_errno = EACCES;
    for (g_effect_ok = 0; g_effect_ok <= 1; ++g_effect_ok) {
        VERIFY_ASSERT(CJ_TAR_SetMode("p", 0600) == (g_effect_ok ? 0 : -1));
    }
    g_st.st_rdev = makedev(UINT32_MAX, UINT32_MAX);
    VERIFY_ASSERT(CJ_TAR_GetDeviceMajor("p") == -1 && CJ_TAR_GetDeviceMinor("p") == -1);
    VERIFY_ASSERT(CJ_TAR_SetAccessTime(NULL, 0) == -1 && CJ_TAR_SetModificationTime(NULL, 0) == -1);
    g_lookup_ok = 1;
    g_pw.pw_name = g_gr.gr_name = NULL;
    char *u = CJ_TAR_GetUserName("p"), *g = CJ_TAR_GetGroupName("p");
    VERIFY_ASSERT(u && g && !*u && !*g);
    free(u); free(g);
}
