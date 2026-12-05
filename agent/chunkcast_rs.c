/* #4681: Reed-Solomon over GF(256) (polynomial 0x11d), systematic, Cauchy parity rows. See chunkcast_rs.h for the
 * shape on the wire. Included by chunkcast.c, as fanout.c is: one translation unit, no new object in any build. */
#include <pthread.h>
#include <string.h>
#include "chunkcast_rs.h"

static unsigned char gf_exp[512], gf_log[256], gf_mul[256][256];
static pthread_once_t gf_once = PTHREAD_ONCE_INIT;

static void gf_init(void)
{
    unsigned x = 1;
    for (int i = 0; i < 255; i++) {
        gf_exp[i] = gf_exp[i + 255] = (unsigned char)x;
        gf_log[x] = (unsigned char)i;
        x <<= 1;
        if (x & 0x100) x ^= 0x11d;
    }
    for (unsigned a = 1; a < 256; a++)
        for (unsigned b = 1; b < 256; b++) gf_mul[a][b] = gf_exp[gf_log[a] + gf_log[b]];
}

static unsigned char gf_inv(unsigned char a) { return gf_exp[255 - gf_log[a]]; }

/* The Cauchy entry of parity row j, data packet i of a codeword with r parity rows: j != r + i, so never 0. */
static unsigned char rs_coef(unsigned j, unsigned i, unsigned r) { return gf_inv((unsigned char)(j ^ (r + i))); }

static int rs_bit(const unsigned char *map, uint32_t i) { return map[i >> 3] >> (i & 7) & 1; }

static void rs_axpy(unsigned char *dst, const unsigned char *src, unsigned char c)
{
    if (!c) return;
    const unsigned char *row = gf_mul[c];
    for (size_t b = 0; b < RS_SYM; b++) dst[b] ^= row[src[b]];
}

/* Packet seq of the frame as RS_SYM bytes: in place when whole, else zero-padded in tmp. */
static const unsigned char *rs_sym(const unsigned char *z, uint32_t zlen, uint32_t seq, unsigned char *tmp)
{
    size_t at = (size_t)seq * RS_SYM;
    if (at + RS_SYM <= zlen) return z + at;
    memset(tmp, 0, RS_SYM);
    memcpy(tmp, z + at, zlen - at);
    return tmp;
}

static void cc_rs_encode(unsigned char *out, const unsigned char *z, uint32_t zlen, uint32_t count, unsigned s)
{
    pthread_once(&gf_once, gf_init);
    struct cc_rs_shape sh = cc_rs_shape(count);
    unsigned char tmp[RS_SYM];
    unsigned i = 0, j = s / sh.groups;
    memset(out, 0, RS_SYM);
    for (uint32_t seq = s % sh.groups; seq < count; seq += sh.groups, i++)
        rs_axpy(out, rs_sym(z, zlen, seq, tmp), rs_coef(j, i, sh.parity));
}

static int cc_rs_ok(uint32_t count, uint32_t seq, size_t payload)
{
    return payload == RS_SYM && count && count <= RS_CMAX && seq < cc_rs_total(count);
}

static void cc_rs_reset(struct cc_rs *rs) { memset(rs, 0, offsetof(struct cc_rs, bytes)); }

static int cc_rs_take(struct cc_rs *rs, uint32_t count, uint32_t seq, const unsigned char *payload)
{
    if (rs_bit(rs->have, seq)) return 0;
    memcpy(rs->bytes[seq], payload, RS_SYM);
    rs->have[seq >> 3] |= (unsigned char)(1u << (seq & 7));
    rs->np[seq % cc_rs_shape(count).groups]++;
    return 1;
}

static int cc_rs_unfix(struct cc_rs *rs, uint32_t seq)
{
    if (!rs_bit(rs->fixed, seq)) return 0;
    rs->fixed[seq >> 3] &= (unsigned char)~(1u << (seq & 7));
    return 1;
}

static unsigned cc_rs_repair(struct cc_rs *rs, unsigned char *data, const unsigned char *seen, uint32_t count,
                             uint32_t zlen, uint32_t seq)
{
    pthread_once(&gf_once, gf_init);
    struct cc_rs_shape sh = cc_rs_shape(count);
    unsigned g = seq % sh.groups, e = 0, hole[RS_RMAX], row[RS_RMAX];
    if (!rs->np[g]) return 0;
    unsigned i = 0;
    for (uint32_t q = g; q < count; q += sh.groups, i++) {
        if (rs_bit(seen, q) || rs_bit(rs->fixed, q)) continue;
        if (e == rs->np[g]) return 0;           /* more holes than parity in hand: it waits for more */
        hole[e++] = i;
    }
    if (!e) return 0;
    for (unsigned j = 0, n = 0; j < sh.parity && n < e; j++)
        if (rs_bit(rs->have, j * sh.groups + g)) row[n++] = j;
    /* What the parity rows say about the holes alone: row minus the packets that are known. */
    unsigned char rhs[RS_RMAX][RS_SYM], tmp[RS_SYM];
    for (unsigned a = 0; a < e; a++) memcpy(rhs[a], rs->bytes[row[a] * sh.groups + g], RS_SYM);
    unsigned h = 0;
    i = 0;
    for (uint32_t q = g; q < count; q += sh.groups, i++) {
        if (h < e && hole[h] == i) { h++; continue; }
        const unsigned char *d = rs_sym(data, zlen, q, tmp);
        for (unsigned a = 0; a < e; a++) rs_axpy(rhs[a], d, rs_coef(row[a], i, sh.parity));
    }
    /* Gauss-Jordan on [M | I], M[a][b] = the entry of row a at hole b. A Cauchy piece is never singular. */
    unsigned char m[RS_RMAX][2 * RS_RMAX], swap[2 * RS_RMAX];
    for (unsigned a = 0; a < e; a++)
        for (unsigned b = 0; b < e; b++) {
            m[a][b] = rs_coef(row[a], hole[b], sh.parity);
            m[a][e + b] = a == b;
        }
    for (unsigned c = 0; c < e; c++) {
        unsigned p = c;
        while (p < e && !m[p][c]) p++;
        if (p == e) return 0;
        memcpy(swap, m[c], sizeof swap);
        memcpy(m[c], m[p], sizeof swap);
        memcpy(m[p], swap, sizeof swap);
        unsigned char inv = gf_inv(m[c][c]);
        for (unsigned b = 0; b < 2 * e; b++) m[c][b] = m[c][b] ? gf_mul[inv][m[c][b]] : 0;
        for (unsigned a = 0; a < e; a++)
            if (a != c && m[a][c]) {
                unsigned char f = m[a][c];
                for (unsigned b = 0; b < 2 * e; b++) m[a][b] ^= gf_mul[f][m[c][b]];
            }
    }
    for (unsigned b = 0; b < e; b++) {
        memset(tmp, 0, RS_SYM);
        for (unsigned a = 0; a < e; a++) rs_axpy(tmp, rhs[a], m[b][e + a]);
        uint32_t q = g + hole[b] * sh.groups;
        size_t at = (size_t)q * RS_SYM, n = zlen - at < RS_SYM ? zlen - at : RS_SYM;
        memcpy(data + at, tmp, n);
        rs->fixed[q >> 3] |= (unsigned char)(1u << (q & 7));
    }
    return e;
}
