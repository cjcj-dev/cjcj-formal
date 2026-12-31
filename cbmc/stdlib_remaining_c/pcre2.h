/*
 * Model header standing in for the generated pcre2.h: only what regex_match.c uses. The runner compares every constant
 * below with stdlib/third_party/pcre2/pcre2/src/pcre2.h.generic when that file is present.
 */
#ifndef MODEL_PCRE2_H
#define MODEL_PCRE2_H
#include <stddef.h>
#include <stdint.h>

#define PCRE2_ANCHORED 0x80000000u
#define PCRE2_UTF 0x00080000u
#define PCRE2_JIT_COMPLETE 0x00000001u
#define PCRE2_NEWLINE_LF 2
#define PCRE2_ERROR_NOMATCH (-1)
#define PCRE2_ERROR_BADDATA (-29)
#define PCRE2_ERROR_JIT_STACKLIMIT (-46)
#define PCRE2_ERROR_MATCHLIMIT (-47)
#define PCRE2_ERROR_NOMEMORY (-48)
#define PCRE2_ERROR_RECURSIONLIMIT (-53)
#define PCRE2_ERROR_HEAPLIMIT (-63)
#define PCRE2_INFO_ALLOPTIONS 0
#define PCRE2_INFO_CAPTURECOUNT 4
#define PCRE2_INFO_JITSIZE 10
#define PCRE2_INFO_MATCHLIMIT 14
#define PCRE2_INFO_NAMECOUNT 17
#define PCRE2_INFO_NAMEENTRYSIZE 18
#define PCRE2_INFO_NAMETABLE 19
#define PCRE2_INFO_NEWLINE 20
#define PCRE2_INFO_DEPTHLIMIT 21
#define PCRE2_INFO_SIZE 22
#define PCRE2_INFO_HEAPLIMIT 25
#define PCRE2_CONFIG_JIT 1
#define PCRE2_SIZE size_t
#define PCRE2_UNSET (~(PCRE2_SIZE)0)
#define PCRE2_SPTR const unsigned char*

typedef struct pcre2_code pcre2_code;
typedef struct pcre2_match_data pcre2_match_data;
typedef struct pcre2_match_context pcre2_match_context;
typedef struct pcre2_jit_stack pcre2_jit_stack;

pcre2_code* pcre2_compile(PCRE2_SPTR, PCRE2_SIZE, uint32_t, int*, PCRE2_SIZE*, void*);
pcre2_code* pcre2_code_copy(const pcre2_code*);
void pcre2_code_free(pcre2_code*);
int pcre2_pattern_info(const pcre2_code*, uint32_t, void*);
int pcre2_config(uint32_t, void*);
int pcre2_jit_compile(pcre2_code*, uint32_t);
pcre2_jit_stack* pcre2_jit_stack_create(size_t, size_t, void*);
void pcre2_jit_stack_assign(pcre2_match_context*, void*, void*);
void pcre2_jit_stack_free(pcre2_jit_stack*);
pcre2_match_context* pcre2_match_context_create(void*);
void pcre2_match_context_free(pcre2_match_context*);
int pcre2_set_match_limit(pcre2_match_context*, uint32_t);
int pcre2_set_recursion_limit(pcre2_match_context*, uint32_t);
pcre2_match_data* pcre2_match_data_create(uint32_t, void*);
pcre2_match_data* pcre2_match_data_create_from_pattern(const pcre2_code*, void*);
void pcre2_match_data_free(pcre2_match_data*);
PCRE2_SIZE* pcre2_get_ovector_pointer(pcre2_match_data*);
uint32_t pcre2_get_ovector_count(pcre2_match_data*);
int pcre2_match(const pcre2_code*, PCRE2_SPTR, PCRE2_SIZE, PCRE2_SIZE, uint32_t, pcre2_match_data*,
    pcre2_match_context*);
int pcre2_get_error_message(int, unsigned char*, PCRE2_SIZE);
#endif
