#define extra scan_edges
#include "json_stream.c"
#undef extra
static void extra(void)
{
    scan_edges();
    DynMsg d = {true, NULL};
    g_failMask = g_failPoint = 0;
    check_all_suites(INT_MAX, &d);
}
