/* #4681: Reed-Solomon packet repair, CHUNKCAST_FEC=rs. Interleaved codewords over GF(256), ~5% extra packets.
 *
 * The shape of a chunk is a function of its packet count and nothing else, so nothing is added to the ANNOUNCE:
 *   groups G  = ceil(count / RS_KMAX)             codewords; data packet `seq` belongs to codeword seq % G
 *   parity r  = ceil(ceil(count / G) / RS_RATE)   parity packets of every codeword (>= 1)
 * A burst of L lost packets in a row costs each codeword ceil(L / G) of its r, so a burst is spread, not stacked.
 * Parity packet s (kind CC_RSPAR, `seq` field = s, s < G*r) belongs to codeword s % G and is row s / G of its code.
 * Row j of codeword g is  sum_i C[j][i] * D_i  over its data packets i = 0,1,.. (seq = g + i*G), C a Cauchy matrix
 * 1/(j ^ (r + i)): every square piece of it is invertible, so ANY e of the r parity packets rebuild ANY e lost ones.
 * A short last packet is zero-padded to RS_SYM for the arithmetic, as chunkcast_fec.h pads it. */
#ifndef CHUNKCAST_RS_H
#define CHUNKCAST_RS_H
#include <stdint.h>
#include "chunkcast_fec.h"

#define RS_KMAX 240u                    /* data packets in a codeword; with its parity at most 252 symbols (< 256) */
#define RS_RATE 20u                     /* one parity packet per 20 data packets: 5% */
#define RS_SYM CC_PAYLOAD
#define RS_CMAX 3840u                   /* packets of a chunk the shape below is defined for (a frame is 2,959 at most) */
#define RS_GMAX (RS_CMAX / RS_KMAX)
#define RS_RMAX ((RS_KMAX + RS_RATE - 1) / RS_RATE)
#define RS_PMAX (RS_GMAX * RS_RMAX)

struct cc_rs_shape { unsigned groups, parity; };

static struct cc_rs_shape cc_rs_shape(uint32_t count)
{
    struct cc_rs_shape sh = { (count + RS_KMAX - 1) / RS_KMAX, 0 };
    if (!sh.groups) sh.groups = 1;
    sh.parity = ((count + sh.groups - 1) / sh.groups + RS_RATE - 1) / RS_RATE;
    return sh;
}

/* Parity packets a chunk of `count` data packets is sent with. */
static uint32_t cc_rs_total(uint32_t count)
{
    struct cc_rs_shape sh = cc_rs_shape(count);
    return sh.groups * sh.parity;
}

/* The receiver's side of one chunk. */
struct cc_rs {
    unsigned char np[RS_GMAX];                  /* parity packets in hand, per codeword */
    unsigned char have[RS_PMAX / 8 + 1];        /* parity packet s arrived */
    unsigned char fixed[RS_CMAX / 8 + 1];       /* data packet rebuilt from parity, not received */
    unsigned char bytes[RS_PMAX][RS_SYM];
};

/* The parity packet `s` of a chunk (z, zlen bytes of frame) into out (RS_SYM bytes). */
static void cc_rs_encode(unsigned char *out, const unsigned char *z, uint32_t zlen, uint32_t count, unsigned s);
/* 1 = a parity packet this chunk's shape has and payload is whole; the caller has seen kind and session already. */
static int cc_rs_ok(uint32_t count, uint32_t seq, size_t payload);
static void cc_rs_reset(struct cc_rs *rs);
/* Keeps parity packet seq. 0 = it was already in hand. */
static int cc_rs_take(struct cc_rs *rs, uint32_t count, uint32_t seq, const unsigned char *payload);
/* A real data packet is about to land on seq: 1 = it had been rebuilt (the caller's count of rebuilt ones drops). */
static int cc_rs_unfix(struct cc_rs *rs, uint32_t seq);
/* Rebuilds, in `data`, the holes of the codeword of `seq` (seen: the bitmap of what arrived) when parity in hand
 * covers them all. Returns how many data packets it rebuilt. */
static unsigned cc_rs_repair(struct cc_rs *rs, unsigned char *data, const unsigned char *seen, uint32_t count,
                             uint32_t zlen, uint32_t seq);
#endif
