/* MD4 (RFC 1320) and MD5 (RFC 1321). Same padding and IV; the step differs.
 * MD4("") and MD5("") are checked by samsetpw --selftest. */
#include "samsetpw.h"

#include <string.h>

static uint32_t rol(uint32_t x, int n)
{
    return (x << n) | (x >> (32 - n));
}

static void words(const uint8_t blk[64], uint32_t x[16])
{
    for (int i = 0; i < 16; i++)
        x[i] = (uint32_t)blk[4 * i] | ((uint32_t)blk[4 * i + 1] << 8) |
               ((uint32_t)blk[4 * i + 2] << 16) | ((uint32_t)blk[4 * i + 3] << 24);
}

static void md4_block(uint32_t h[4], const uint8_t blk[64])
{
    static const uint8_t idx[48] = {
        0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
        0, 4, 8, 12, 1, 5, 9, 13, 2, 6, 10, 14, 3, 7, 11, 15,
        0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15};
    static const uint8_t sh[12] = {3, 7, 11, 19, 3, 5, 9, 13, 3, 9, 11, 15};
    static const uint32_t k[3] = {0, 0x5a827999, 0x6ed9eba1};
    uint32_t x[16], v[4];

    words(blk, x);
    v[0] = h[0];
    v[1] = h[1];
    v[2] = h[2];
    v[3] = h[3];
    for (int i = 0; i < 48; i++) {
        int a = (4 - (i & 3)) & 3, rnd = i / 16;
        uint32_t b = v[(a + 1) & 3], c = v[(a + 2) & 3], d = v[(a + 3) & 3], f;
        if (rnd == 0)
            f = (b & c) | (~b & d);
        else if (rnd == 1)
            f = (b & c) | (b & d) | (c & d);
        else
            f = b ^ c ^ d;
        v[a] = rol(v[a] + f + x[idx[i]] + k[rnd], sh[rnd * 4 + (i & 3)]);
    }
    for (int i = 0; i < 4; i++)
        h[i] += v[i];
}

static const uint32_t MD5K[64] = {
    0xd76aa478, 0xe8c7b756, 0x242070db, 0xc1bdceee, 0xf57c0faf, 0x4787c62a, 0xa8304613, 0xfd469501,
    0x698098d8, 0x8b44f7af, 0xffff5bb1, 0x895cd7be, 0x6b901122, 0xfd987193, 0xa679438e, 0x49b40821,
    0xf61e2562, 0xc040b340, 0x265e5a51, 0xe9b6c7aa, 0xd62f105d, 0x02441453, 0xd8a1e681, 0xe7d3fbc8,
    0x21e1cde6, 0xc33707d6, 0xf4d50d87, 0x455a14ed, 0xa9e3e905, 0xfcefa3f8, 0x676f02d9, 0x8d2a4c8a,
    0xfffa3942, 0x8771f681, 0x6d9d6122, 0xfde5380c, 0xa4beea44, 0x4bdecfa9, 0xf6bb4b60, 0xbebfbc70,
    0x289b7ec6, 0xeaa127fa, 0xd4ef3085, 0x04881d05, 0xd9d4d039, 0xe6db99e5, 0x1fa27cf8, 0xc4ac5665,
    0xf4292244, 0x432aff97, 0xab9423a7, 0xfc93a039, 0x655b59c3, 0x8f0ccc92, 0xffeff47d, 0x85845dd1,
    0x6fa87e4f, 0xfe2ce6e0, 0xa3014314, 0x4e0811a1, 0xf7537e82, 0xbd3af235, 0x2ad7d2bb, 0xeb86d391};
static const uint8_t MD5S[16] = {7, 12, 17, 22, 5, 9, 14, 20, 4, 11, 16, 23, 6, 10, 15, 21};

static void md5_block(uint32_t h[4], const uint8_t blk[64])
{
    uint32_t x[16], v[4];

    words(blk, x);
    v[0] = h[0];
    v[1] = h[1];
    v[2] = h[2];
    v[3] = h[3];
    for (int i = 0; i < 64; i++) {
        int a = (4 - (i & 3)) & 3, rnd = i / 16, g;
        uint32_t b = v[(a + 1) & 3], c = v[(a + 2) & 3], d = v[(a + 3) & 3], f;
        if (rnd == 0) {
            f = (b & c) | (~b & d);
            g = i;
        } else if (rnd == 1) {
            f = (b & d) | (c & ~d);
            g = (5 * i + 1) & 15;
        } else if (rnd == 2) {
            f = b ^ c ^ d;
            g = (3 * i + 5) & 15;
        } else {
            f = c ^ (b | ~d);
            g = (7 * i) & 15;
        }
        v[a] = b + rol(v[a] + f + x[g] + MD5K[i], MD5S[rnd * 4 + (i & 3)]);
    }
    for (int i = 0; i < 4; i++)
        h[i] += v[i];
}

static void md_sum(const uint8_t *msg, size_t n, uint8_t out[16],
                   void (*block)(uint32_t *, const uint8_t *))
{
    uint32_t h[4] = {0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476};
    uint8_t tail[128];
    size_t off = 0, rem, pad;
    uint64_t bits = (uint64_t)n << 3;

    while (n - off >= 64) {
        block(h, msg + off);
        off += 64;
    }
    rem = n - off;
    memset(tail, 0, sizeof tail);
    if (rem)
        memcpy(tail, msg + off, rem);
    tail[rem] = 0x80;
    pad = rem < 56 ? 56 : 120;
    for (int i = 0; i < 8; i++)
        tail[pad + i] = (uint8_t)(bits >> (8 * i));
    block(h, tail);
    if (pad == 120)
        block(h, tail + 64);
    for (int i = 0; i < 4; i++)
        sam_wu32(out + 4 * i, h[i]);
}

void sam_md4(const uint8_t *msg, size_t n, uint8_t out[16])
{
    md_sum(msg, n, out, md4_block);
}

void sam_md5(const uint8_t *msg, size_t n, uint8_t out[16])
{
    md_sum(msg, n, out, md5_block);
}
