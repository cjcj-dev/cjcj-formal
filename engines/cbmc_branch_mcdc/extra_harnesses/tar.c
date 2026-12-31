static void extra(void)
{
    tar_failures();
    VERIFY_ASSERT(CJ_TAR_SetAccessTime(NULL, 0) == -1 && CJ_TAR_SetModificationTime(NULL, 0) == -1);
    for (int i = 0; i < 128; ++i) {
        start();
        g_link.st_mode = S_IFREG;
        g_link.st_rdev = UINT64_MAX;
        VERIFY_ASSERT(CJ_TAR_GetDeviceMajor(g_path) == -1 && CJ_TAR_GetDeviceMinor(g_path) == -1);
        open_errno = ELOOP;
        VERIFY_ASSERT(CJ_TAR_SetMode(g_path, 0600) == -1);
        open_errno = EACCES;
        if (CJ_TAR_SetMode(g_path, 0600) == 0)
            VERIFY_ASSERT((g_target.st_mode & 07777) == 0600);
    }
}
