/* Patch one account's V: write the NT blob, clear the LM hash.
 * Offsets in the header are relative to the variable data at byte 0xCC.
 * Same length overwrites in place; a different length is appended, so the
 * password-history bytes that follow the old hash stay where they were. */
#include "samsetpw.h"

#include <stdlib.h>
#include <string.h>

#define V_DATA 0xCC
#define LM_OFF 0x9C
#define LM_LEN 0xA0
#define NT_OFF 0xA8
#define NT_LEN 0xAC

static int span_ok(size_t n, uint32_t off, uint32_t len)
{
    if (len == 0)
        return 0;
    if ((size_t)off > n - V_DATA || (size_t)len > n - V_DATA - off)
        return -1;
    return 0;
}

static int overlap(uint32_t a, uint32_t al, uint32_t b, uint32_t bl)
{
    if (al == 0 || bl == 0)
        return 0;
    return (uint64_t)a < (uint64_t)b + bl && (uint64_t)b < (uint64_t)a + al;
}

int sam_patch_v(const uint8_t *v, size_t n, const uint8_t *blob, size_t bl,
                uint8_t **out, size_t *outn)
{
    uint32_t lo, ll, no, nl, new_off;
    int inplace;
    size_t nn;
    uint8_t *b;

    if (n < V_DATA || bl == 0 || bl > 256)
        return -1;
    lo = sam_ru32(v + LM_OFF);
    ll = sam_ru32(v + LM_LEN);
    no = sam_ru32(v + NT_OFF);
    nl = sam_ru32(v + NT_LEN);
    if (span_ok(n, lo, ll) != 0 || span_ok(n, no, nl) != 0)
        return -1;
    inplace = nl == bl;
    if (!inplace && (n - V_DATA > 0xffffffffu || n > (size_t)-1 - bl))
        return -1;
    nn = inplace ? n : n + bl;
    b = malloc(nn);
    if (b == NULL)
        return -1;
    memcpy(b, v, n);
    if (inplace) {
        new_off = no;
    } else {
        if (nl)
            memset(b + V_DATA + no, 0, nl);
        new_off = (uint32_t)(n - V_DATA);
    }
    if (ll && overlap(lo, ll, new_off, (uint32_t)bl)) {
        free(b);
        return -1;
    }
    memcpy(b + V_DATA + new_off, blob, bl);
    if (ll)
        memset(b + V_DATA + lo, 0, ll);
    sam_wu32(b + LM_LEN, 0);
    sam_wu32(b + NT_OFF, new_off);
    sam_wu32(b + NT_LEN, (uint32_t)bl);
    *out = b;
    *outn = nn;
    return 0;
}
