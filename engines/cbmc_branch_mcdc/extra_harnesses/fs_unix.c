/* All calls use harness_fs_unix's descriptor, allocation and syscall models. */
static void extra(void)
{
    char path[] = "dir", real[PATH_MAX];
    uintptr_t hd = 0;
    VERIFY_ASSERT(SaturatingAddSize(INT64_MAX-2, 3) == INT64_MAX);
    VERIFY_ASSERT(GetDirectorySize(path, -1) == 0);
    VERIFY_ASSERT(GetDirectorySize(path, MAX_PATH_LEN+1) == 0);
    VERIFY_ASSERT(!NormalizeNoFollowPath(NULL));
    VERIFY_ASSERT(!CJ_FS_GetDirHandleAndFirstFile(NULL, &hd));
    VERIFY_ASSERT(!CJ_FS_GetDirHandleAndFirstFile(path, NULL));
    VERIFY_ASSERT(CJ_FS_OpenFileInto(path, CJ_RDONLY, NULL) == EINVAL);
    for (int i = 1; i <= 20000; ++i) {
        g_seed = i * 0x9e3779b97f4a7c15ULL;
        g_errno = g_no_dirs = g_errmsg_pending = 0;
        g_link_len = strlen(path);
        drop(CJ_FS_Link("link", path));
        drop(CJ_FS_SymLink("link", path));
        drop(CJ_FS_DirCreate(path));
        (void)CJ_FS_GetCreationTime(path);
        (void)CJ_FS_GetLastAccessTime(path);
        (void)CJ_FS_GetLastModificationTime(path);
        (void)CJ_FS_IsDir(path);
        (void)CJ_FS_IsFile(path);
        (void)CJ_FS_IsLink(path);
        (void)CJ_FS_IsFileORLinkToFile(path);
        (void)CJ_FS_IsDirORLinkToFDir(path);
        (void)CJ_FS_CanRead(path);
        (void)CJ_FS_IsReadOnly(path);
        (void)CJ_FS_SetExecutable(path, i & 1);
        (void)CJ_FS_SetReadable(path, i & 1);
        (void)CJ_FS_SetWritable(path, i & 1);
        (void)CJ_FS_NormalizePathInto(path, real, NULL);
        int fd = new_fd();
        VERIFY_ASSERT(CJ_FS_GetFileSize(fd) >= -1);
        VERIFY_ASSERT(CJ_FS_Seek(fd, SEEK_SET, 6) == 6);
        VERIFY_ASSERT(CJ_FS_Seek(fd, SEEK_CUR, 3) == 3);
        VERIFY_ASSERT(CJ_FS_Seek(fd, SEEK_END, 0) == 0);
        VERIFY_ASSERT(CJ_FS_Seek(fd, 99, 1) == -1);
        g_errno = EINVAL;
        VERIFY_ASSERT(CJ_FS_Seek(fd, SEEK_SET, -1) == -EINVAL);
        VERIFY_ASSERT(RemoveTreeAt(fd, "child") >= 0);
        s_close(fd);
        FsInfo *f = CJ_FS_OpenFile(path, CJ_RDONLY);
        if (f) {
            if (f->fd >= 0) CJ_FS_CloseFile(f->fd);
            h_free(f->msg);
            h_free(f);
        }
        VERIFY_ASSERT(!g_heap_live && !g_fds && !g_dirs);
    }
}
