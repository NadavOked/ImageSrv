/* #4681: the one switch for packet repair. OFF unless it is asked for.
 *
 * CHUNKCAST_FEC=on does what `--fec` does (XOR parity, chunkcast_fec.h); =rs is Reed-Solomon, interleaved codewords,
 * ~5% extra packets, that rebuilds several lost packets of a codeword (chunkcast_rs.h) -- *fec = 2. Both for `send` and
 * `recv` (no negotiation: each side reads its own; a receiver ignores the parity kind it was not asked for).
 * Unset or "off" leaves the flag as the command line had it, so a release with this header and no variable
 * puts the same bytes on the wire as the release before it. Any other value is refused before anything starts,
 * as the other CHUNKCAST_* values are (#3522): "onn" must not run as "off" and leave the room unrepaired.
 * The variable never turns an explicit `--fec` off. 0 = go on, -1 = refused (the caller exits 2). */
#ifndef CHUNKCAST_FECMODE_H
#define CHUNKCAST_FECMODE_H
#include <stdlib.h>
#include <string.h>

static int cc_fec_mode(int *fec)
{
    const char *v = getenv("CHUNKCAST_FEC");
    if (!v || !strcmp(v, "off")) return 0;
    if (!strcmp(v, "on")) { *fec = 1; return 0; }
    if (!strcmp(v, "rs")) { *fec = 2; return 0; }
    ir_say("chunkcast: CHUNKCAST_FEC=%s is not off or on (nor rs) -- nothing is started\n", v);
    return -1;
}
#endif
