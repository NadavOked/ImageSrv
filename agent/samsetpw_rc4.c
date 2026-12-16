#include "samsetpw.h"

void sam_rc4(const uint8_t *key, size_t kn, const uint8_t *in, uint8_t *out, size_t n)
{
    uint8_t s[256];
    unsigned i, j = 0;

    for (i = 0; i < 256; i++)
        s[i] = (uint8_t)i;
    for (i = 0; i < 256; i++) {
        uint8_t t;
        j = (j + s[i] + key[i % kn]) & 255;
        t = s[i];
        s[i] = s[j];
        s[j] = t;
    }
    i = 0;
    j = 0;
    for (size_t k = 0; k < n; k++) {
        uint8_t t;
        i = (i + 1) & 255;
        j = (j + s[i]) & 255;
        t = s[i];
        s[i] = s[j];
        s[j] = t;
        out[k] = (uint8_t)(in[k] ^ s[(s[i] + s[j]) & 255]);
    }
}
