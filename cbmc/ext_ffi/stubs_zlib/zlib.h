/* Minimal zlib.h: only what zlib.c uses, with the layout and constants of zlib 1.3.1. */
#ifndef ZLIB_H
#define ZLIB_H
#define z_const const
#define ZLIB_VERSION "1.3.1"
typedef unsigned char Bytef;
typedef unsigned int uInt;
typedef unsigned long uLong;
typedef void* voidpf;
typedef voidpf (*alloc_func)(voidpf, uInt, uInt);
typedef void (*free_func)(voidpf, voidpf);
struct internal_state;
typedef struct z_stream_s {
    z_const Bytef* next_in;
    uInt avail_in;
    uLong total_in;
    Bytef* next_out;
    uInt avail_out;
    uLong total_out;
    z_const char* msg;
    struct internal_state* state;
    alloc_func zalloc;
    free_func zfree;
    voidpf opaque;
    int data_type;
    uLong adler;
    uLong reserved;
} z_stream;
typedef z_stream* z_streamp;
#define Z_NULL 0
#define Z_NO_FLUSH 0
#define Z_FINISH 4
#define Z_OK 0
#define Z_STREAM_END 1
#define Z_STREAM_ERROR (-2)
#define Z_DATA_ERROR (-3)
#define Z_MEM_ERROR (-4)
#define Z_BUF_ERROR (-5)
#define Z_VERSION_ERROR (-6)
#define Z_DEFLATED 8
int deflateInit2_(z_streamp, int, int, int, int, int, const char*, int);
int deflate(z_streamp, int);
int deflateEnd(z_streamp);
int inflateInit2_(z_streamp, int, const char*, int);
int inflate(z_streamp, int);
int inflateEnd(z_streamp);
#define deflateInit2(s, l, m, w, mem, st) \
    deflateInit2_((s), (l), (m), (w), (mem), (st), ZLIB_VERSION, (int)sizeof(z_stream))
#define inflateInit2(s, w) inflateInit2_((s), (w), ZLIB_VERSION, (int)sizeof(z_stream))
#endif
