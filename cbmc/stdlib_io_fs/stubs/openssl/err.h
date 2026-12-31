#include "../opensslSymbols.h"
#ifndef X509_R_CERT_ALREADY_IN_HASH_TABLE
#define X509_R_CERT_ALREADY_IN_HASH_TABLE 101
#endif
static inline int ERR_GET_REASON(unsigned long e) { return (int)(e & ((e & 0x80000000UL) != 0 ? 0x7FFFFFFFUL : 0x7FFFFFUL)); }
