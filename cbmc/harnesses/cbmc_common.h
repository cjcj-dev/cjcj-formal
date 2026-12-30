#ifndef CJCJ_FORMAL_CBMC_COMMON_H
#define CJCJ_FORMAL_CBMC_COMMON_H

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

#ifdef __CPROVER__
extern int nondet_int(void);
extern unsigned int nondet_uint(void);
extern unsigned char nondet_uchar(void);
extern int64_t nondet_i64(void);
extern uint64_t nondet_u64(void);
extern _Bool nondet_bool(void);

#define VERIFY_ASSUME(cond) __CPROVER_assume((cond))
#define VERIFY_ASSERT(cond) __CPROVER_assert((cond), #cond)
#define VERIFY_ASSERT_MSG(cond, msg) __CPROVER_assert((cond), (msg))
#else
#define VERIFY_ASSUME(cond) do { if (!(cond)) { return; } } while (0)
#define VERIFY_ASSERT(cond)                                                               \
    do {                                                                                  \
        if (!(cond)) {                                                                    \
            fprintf(stderr, "VERIFY_ASSERT FAILED at %s:%d: %s\n",                        \
                    __FILE__, __LINE__, #cond);                                           \
            fflush(stderr);                                                               \
            abort();                                                                      \
        }                                                                                 \
    } while (0)
#define VERIFY_ASSERT_MSG(cond, msg)                                                      \
    do {                                                                                  \
        if (!(cond)) {                                                                    \
            fprintf(stderr, "VERIFY_ASSERT FAILED at %s:%d: %s (%s)\n",                   \
                    __FILE__, __LINE__, (msg), #cond);                                    \
            fflush(stderr);                                                               \
            abort();                                                                      \
        }                                                                                 \
    } while (0)
#endif

#endif /* CJCJ_FORMAL_CBMC_COMMON_H */
