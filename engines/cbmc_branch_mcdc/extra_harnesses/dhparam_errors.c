static void extra(void)
{
    ExceptionData e = {0};
    HandleErrorPutFromStack(NULL, NULL);
    VERIFY_ASSERT(!HandleErrorBuildString(NULL, NULL));
    AppendErrorMessage(NULL, NULL, NULL);
    AppendErrorMessage(&e, NULL, NULL);
}
