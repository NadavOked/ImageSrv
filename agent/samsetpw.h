#ifndef SAMSETPW_H
#define SAMSETPW_H

#include <stddef.h>
#include <stdint.h>

#define SAM_REV_RC4 1
#define SAM_REV_AES 2
#define SAM_BLOB_RC4 20
#define SAM_BLOB_AES 56

static inline uint32_t sam_ru32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static inline void sam_wu32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

void sam_md4(const uint8_t *msg, size_t n, uint8_t out[16]);
void sam_md5(const uint8_t *msg, size_t n, uint8_t out[16]);
void sam_rc4(const uint8_t *key, size_t kn, const uint8_t *in, uint8_t *out, size_t n);
void sam_des_ecb(const uint8_t key[8], const uint8_t in[8], uint8_t out[8], int enc);
int sam_aes128_cbc(const uint8_t key[16], const uint8_t iv[16],
                   const uint8_t *in, uint8_t *out, size_t n, int enc);

int sam_hboot(const uint8_t *f, size_t n, const uint8_t boot[16], uint8_t out[16], int *rev);
int sam_nt(const uint8_t *utf8, size_t n, uint8_t out[16]);
int sam_wrap(const uint8_t hboot[16], uint32_t rid, const uint8_t nt[16], int rev,
             const uint8_t iv[16], uint8_t *blob, size_t *blen);
int sam_unwrap(const uint8_t hboot[16], uint32_t rid, const uint8_t *blob, size_t n,
               uint8_t nt[16]);
/* New V image. Offsets are relative to byte 0xCC. *out is malloc'd on success. */
int sam_patch_v(const uint8_t *v, size_t n, const uint8_t *blob, size_t bl,
                uint8_t **out, size_t *outn);
int sam_selftest(void);

#endif
