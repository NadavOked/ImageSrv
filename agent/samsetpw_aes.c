/* AES-128-CBC. FIPS-197 block and SP 800-38A first block are in --selftest. */
#include "samsetpw.h"

#include <string.h>

static const uint8_t SB[256] = {
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16};
static const uint8_t RCON[10] = {0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36};
static uint8_t ISB[256];
static int isb_ready;

static uint8_t xt(uint8_t a)
{
    return (uint8_t)((a << 1) ^ ((a & 0x80) ? 0x1b : 0));
}

static uint8_t mul(uint8_t a, uint8_t b)
{
    uint8_t p = 0;
    for (int i = 0; i < 8; i++) {
        if (b & 1)
            p ^= a;
        a = xt(a);
        b = (uint8_t)(b >> 1);
    }
    return p;
}

static void expand(const uint8_t key[16], uint8_t w[176])
{
    int i = 16, r = 0;
    uint8_t t[4];

    memcpy(w, key, 16);
    while (i < 176) {
        memcpy(t, w + i - 4, 4);
        if (i % 16 == 0) {
            uint8_t a = t[0];
            t[0] = (uint8_t)(SB[t[1]] ^ RCON[r++]);
            t[1] = SB[t[2]];
            t[2] = SB[t[3]];
            t[3] = SB[a];
        }
        for (int j = 0; j < 4; j++, i++)
            w[i] = (uint8_t)(w[i - 16] ^ t[j]);
    }
}

static void add(uint8_t s[16], const uint8_t *rk)
{
    for (int i = 0; i < 16; i++)
        s[i] ^= rk[i];
}

static void shift(uint8_t s[16])
{
    uint8_t t = s[1];
    s[1] = s[5];
    s[5] = s[9];
    s[9] = s[13];
    s[13] = t;
    t = s[2];
    s[2] = s[10];
    s[10] = t;
    t = s[6];
    s[6] = s[14];
    s[14] = t;
    t = s[15];
    s[15] = s[11];
    s[11] = s[7];
    s[7] = s[3];
    s[3] = t;
}

static void ishift(uint8_t s[16])
{
    uint8_t t = s[13];
    s[13] = s[9];
    s[9] = s[5];
    s[5] = s[1];
    s[1] = t;
    t = s[2];
    s[2] = s[10];
    s[10] = t;
    t = s[6];
    s[6] = s[14];
    s[14] = t;
    t = s[3];
    s[3] = s[7];
    s[7] = s[11];
    s[11] = s[15];
    s[15] = t;
}

static void mix(uint8_t s[16])
{
    for (int c = 0; c < 4; c++) {
        uint8_t *p = s + 4 * c, a0 = p[0], a1 = p[1], a2 = p[2], a3 = p[3];
        p[0] = (uint8_t)(xt(a0) ^ xt(a1) ^ a1 ^ a2 ^ a3);
        p[1] = (uint8_t)(a0 ^ xt(a1) ^ xt(a2) ^ a2 ^ a3);
        p[2] = (uint8_t)(a0 ^ a1 ^ xt(a2) ^ xt(a3) ^ a3);
        p[3] = (uint8_t)(xt(a0) ^ a0 ^ a1 ^ a2 ^ xt(a3));
    }
}

static void imix(uint8_t s[16])
{
    for (int c = 0; c < 4; c++) {
        uint8_t *p = s + 4 * c, a0 = p[0], a1 = p[1], a2 = p[2], a3 = p[3];
        p[0] = (uint8_t)(mul(a0, 14) ^ mul(a1, 11) ^ mul(a2, 13) ^ mul(a3, 9));
        p[1] = (uint8_t)(mul(a0, 9) ^ mul(a1, 14) ^ mul(a2, 11) ^ mul(a3, 13));
        p[2] = (uint8_t)(mul(a0, 13) ^ mul(a1, 9) ^ mul(a2, 14) ^ mul(a3, 11));
        p[3] = (uint8_t)(mul(a0, 11) ^ mul(a1, 13) ^ mul(a2, 9) ^ mul(a3, 14));
    }
}

static void enc_block(const uint8_t w[176], uint8_t s[16])
{
    add(s, w);
    for (int r = 1; r <= 9; r++) {
        for (int i = 0; i < 16; i++)
            s[i] = SB[s[i]];
        shift(s);
        mix(s);
        add(s, w + 16 * r);
    }
    for (int i = 0; i < 16; i++)
        s[i] = SB[s[i]];
    shift(s);
    add(s, w + 160);
}

static void dec_block(const uint8_t w[176], uint8_t s[16])
{
    if (!isb_ready) {
        for (int i = 0; i < 256; i++)
            ISB[SB[i]] = (uint8_t)i;
        isb_ready = 1;
    }
    add(s, w + 160);
    for (int r = 9; r >= 1; r--) {
        ishift(s);
        for (int i = 0; i < 16; i++)
            s[i] = ISB[s[i]];
        add(s, w + 16 * r);
        imix(s);
    }
    ishift(s);
    for (int i = 0; i < 16; i++)
        s[i] = ISB[s[i]];
    add(s, w);
}

int sam_aes128_cbc(const uint8_t key[16], const uint8_t iv[16],
                   const uint8_t *in, uint8_t *out, size_t n, int enc)
{
    uint8_t w[176], prev[16];

    if (n == 0 || (n & 15) != 0)
        return -1;
    expand(key, w);
    memcpy(prev, iv, 16);
    for (size_t off = 0; off < n; off += 16) {
        uint8_t b[16], c[16];
        memcpy(c, in + off, 16);
        if (enc) {
            for (int i = 0; i < 16; i++)
                b[i] = (uint8_t)(c[i] ^ prev[i]);
            enc_block(w, b);
            memcpy(out + off, b, 16);
            memcpy(prev, b, 16);
        } else {
            memcpy(b, c, 16);
            dec_block(w, b);
            for (int i = 0; i < 16; i++)
                out[off + i] = (uint8_t)(b[i] ^ prev[i]);
            memcpy(prev, c, 16);
        }
    }
    return 0;
}
