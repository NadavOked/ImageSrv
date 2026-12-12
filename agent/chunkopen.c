/* chunkopen.c -- an index that grows in segments (#5006, parts C and D; design: docs/design/direct-streaming-index-4280.md).
 *
 * Included by chunkcast.c, after the index struct and cc_dec/cc_hex16/cc_slurp: it fills the SAME `ix` arrays the whole index
 * fills, row by row, so that the receiver (`recv --open DIR`) and the sender (`send --open DIR`) read a chunk's offset, length,
 * XXH64 and BLAKE3 from one place whichever way the index came.
 *
 * What a segment is: a file DIR/seg.<n> of ASCII rows, one a chunk -- `<offset> <zbytes> <xxh64> <blake3 hex>` -- exactly the
 * bytes the server keeps and serves (server/rounds/indexsegments.py). The receiver's shell pulls each one once over HTTPS and
 * keeps that single copy (condition 2); this file reads the rows from it AND chains the same bytes, so what is written is what
 * was chained. The chain is computed here, never taken from the server (condition 1):
 *
 *     chain_0 = BLAKE3(DOMAIN_HEAD || field(image_id) || field(part) || field(each header field))     field(x) = u32le(len) || text
 *     chain_k = BLAKE3(DOMAIN_SEG  || chain_(k-1) || u64le(seq) || u64le(len) || the bytes of the segment)
 *
 * (server/rounds/indexchain.py: the same bytes, pinned by a test that runs both.) The stream id in an ANNOUNCE is the first
 * eight bytes of chain_0 (`ix.self_xxh`): known to both sides before the first byte, committed to the image, the partition
 * and the header, and only a label -- a receiver whose chain_0 differs ignores the packet, as it ignores any ANNOUNCE of another
 * index (`conflict`), and checks every chunk against its own rows.
 *
 * A chunk whose row has not been loaded yet is NOT taken (condition 11): `ix.zlen[k]` is 0 until the row is whole, it is counted
 * `ahead`, and it takes no slot. It is not a `bad_pkt` (that is a packet that contradicts a row we hold) and not `deferred`
 * (that is a chunk waiting for a verifier). Nothing compensates in the pass: a chunk that was not written is not in `have`, so the
 * completion pass fetches it like any chunk that was lost.
 *
 * The header's `file_zbytes` is 0 (#5130): a stream that grows cannot know it. The real value is head_zbytes plus the sum of the
 * rows' lengths, and is said at the end, computed here from the rows.
 */

#define OP_SEG_MAX (256u << 10)         /* the server's SEGMENT_MAX: a longer file is not a segment */
#define OP_SEGS_MAX 4096u               /* the server's SEGMENTS_MAX */
#define OP_ROWS_MAX ((64u << 20) / 36)  /* INDEX_MAX / ROW_BYTES: `chunks` of a header is at most this, before anything is allocated */
static const char OP_DOM_HEAD[] = "imagesrv/direct-index-chain/v1/head";   /* sizeof counts the NUL the server's domain ends with */
static const char OP_DOM_SEG[] = "imagesrv/direct-index-chain/v1/segment";

static uint64_t op_end[OP_SEGS_MAX];    /* rows loaded once segment <s> was taken: the sender finds a chunk's segment by it */
static struct {
    int on, failed, need_ack;           /* need_ack: the SENDER takes a segment only once DIR/ack.<n> says the server took it (part D) */
    const char *dir;
    char why[240];
    unsigned char chain0[32], chain[32];
    uint64_t next, loaded, at, ahead;   /* next segment to read; rows loaded; where the next frame must begin; chunks that came before their row */
    uint64_t cur;                       /* the sender's cursor: the segment of the chunk it is at (chunks go out in order) */
    long long polled_ms;
} op;

/* A refusal, named once. Returns -1 so a caller can `return op_fail(...)`. */
static int op_fail(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static int op_fail(const char *fmt, ...)
{
    va_list ap;
    if (op.failed) return -1;
    op.failed = 1;
    va_start(ap, fmt);
    vsnprintf(op.why, sizeof op.why, fmt, ap);
    va_end(ap);
    ir_say("chunkcast: open index refused: %s\n", op.why);
    return -1;
}

static void op_field(blake3_hasher *h, const char *text)
{
    unsigned char len[4];
    size_t n = strlen(text);
    for (int i = 0; i < 4; i++) len[i] = (unsigned char)(n >> (8 * i));
    blake3_hasher_update(h, len, sizeof len);
    blake3_hasher_update(h, text, n);
}

static void op_le(unsigned char *p, uint64_t v)
{
    for (int i = 0; i < 8; i++) p[i] = (unsigned char)(v >> (8 * i));
}

/* chain_k from chain_(k-1) and the bytes of segment `seq`. */
static void op_step(unsigned char chain[32], uint64_t seq, const char *bytes, size_t len)
{
    unsigned char num[16];
    blake3_hasher h;
    op_le(num, seq);
    op_le(num + 8, len);
    blake3_hasher_init(&h);
    blake3_hasher_update(&h, OP_DOM_SEG, sizeof OP_DOM_SEG);
    blake3_hasher_update(&h, chain, 32);
    blake3_hasher_update(&h, num, sizeof num);
    blake3_hasher_update(&h, bytes, len);
    blake3_hasher_finalize(&h, chain, 32);
}

static void op_hex(const unsigned char *b, char out[65])
{
    static const char digits[] = "0123456789abcdef";
    for (int i = 0; i < 32; i++) { out[2 * i] = digits[b[i] >> 4]; out[2 * i + 1] = digits[b[i] & 15]; }
    out[64] = 0;
}

/* The header a stream opened with, as the server spells it: "kind,chunk_bytes,head_bytes,head_zbytes,head_xxh64,data_bytes,chunks,
 * file_zbytes" (commas, so that it is ONE word in the agent's argument list). It fills `ix`, allocates the rows -- after the
 * bound on `chunks`, not before (condition 12) -- and computes chain_0. 0, or -1 (said). */
static int cc_open_init(const char *dir, const char *image, const char *hdr)
{
    char buf[256], *tok[8], *save = NULL, *t;
    const char *q;
    uint64_t v[8] = { 0 };
    int n = 0;
    blake3_hasher h;
    char partno[16];
    if (!dir || !image || !hdr || strlen(hdr) >= sizeof buf) return ir_say("chunkcast: --open needs --open-image and --open-header\n"), -1;
    if (!*image || strlen(image) > 120 || strspn(image, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-") != strlen(image))
        return ir_say("chunkcast: --open-image is not an image id\n"), -1;
    memcpy(buf, hdr, strlen(hdr) + 1);
    for (t = strtok_r(buf, ",", &save); t && n < 8; t = strtok_r(NULL, ",", &save)) tok[n++] = t;
    if (n != 8 || t) return ir_say("chunkcast: --open-header is kind,chunk_bytes,head_bytes,head_zbytes,head_xxh64,data_bytes,chunks,file_zbytes\n"), -1;
    for (int i = 0; i < 8; i++) {
        const char *p = tok[i];
        if (i == 0 || i == 4) continue;
        if (cc_dec(&p, 0, &v[i])) return ir_say("chunkcast: --open-header: field %d is not a plain decimal number\n", i + 1), -1;
    }
    if (!strcmp(tok[0], "partclone")) ix.raw = 0;
    else if (!strcmp(tok[0], "raw")) ix.raw = 1;
    else return ir_say("chunkcast: --open-header: the kind is %s, not partclone or raw\n", tok[0]), -1;
    q = tok[4];
    if (ix.raw ? strcmp(tok[4], "-") : (strlen(tok[4]) != 16 || cc_hex16(&q, 0, &ix.head_xxh)))
        return ir_say("chunkcast: --open-header: head_xxh64 is not %s\n", ix.raw ? "-" : "16 lowercase hex digits"), -1;
    ix.head_bytes = v[2]; ix.head_zbytes = v[3]; ix.data_bytes = v[5]; ix.n = v[6]; ix.file_zbytes = v[7];
    if (v[1] != CC_CHUNK) return ir_say("chunkcast: --open-header: chunk_bytes is %llu, not %llu\n", (unsigned long long)v[1], (unsigned long long)CC_CHUNK), -1;
    if (ix.file_zbytes != 0)
        return ir_say("chunkcast: --open-header: file_zbytes is %llu, not 0 -- a stream that grows opens with 0 (#5130)\n", (unsigned long long)ix.file_zbytes), -1;
    if (ix.raw != (ix.head_bytes == 0) || ix.raw != (ix.head_zbytes == 0) || ix.n == 0 || ix.n > OP_ROWS_MAX ||
        ix.data_bytes > ix.n * CC_CHUNK || ix.data_bytes <= (ix.n - 1) * CC_CHUNK || ix.head_bytes > (1ULL << 32))
        return ir_say("chunkcast: --open-header: the header's own sums do not hold\n"), -1;
    ix.off = calloc((size_t)ix.n + 1, sizeof *ix.off);
    ix.xxh = calloc((size_t)ix.n + 1, sizeof *ix.xxh);
    ix.zlen = calloc((size_t)ix.n + 1, sizeof *ix.zlen);
    ix.b3 = calloc((size_t)ix.n * 32 + 1, 1);
    if (!ix.off || !ix.xxh || !ix.zlen || !ix.b3) return ir_say("chunkcast: no memory for %llu rows\n", (unsigned long long)ix.n), -1;
    snprintf(partno, sizeof partno, "%d", cc_part);
    blake3_hasher_init(&h);
    blake3_hasher_update(&h, OP_DOM_HEAD, sizeof OP_DOM_HEAD);
    op_field(&h, image);
    op_field(&h, partno);
    for (int i = 0; i < 8; i++) op_field(&h, tok[i]);
    blake3_hasher_finalize(&h, op.chain0, 32);
    memcpy(op.chain, op.chain0, 32);
    ix.self_xxh = be_get(op.chain0, 8);
    op.dir = dir;
    op.on = 1;
    op.at = ix.head_zbytes;
    return 0;
}

/* The rows of one segment, `commit` = 0: only looked at (a segment is taken whole or not at all). */
static int op_rows(const char *text, size_t len, int commit)
{
    static const char hex[] = "0123456789abcdef";
    const char *p = text;
    uint64_t k = op.loaded, at = op.at;
    if (strlen(text) != len || text[len - 1] != '\n') return op_fail("segment %llu is not text that ends with a newline", (unsigned long long)op.next);
    while (*p) {
        uint64_t off, z, x;
        unsigned char sum[32] = { 0 };
        if (k >= ix.n) return op_fail("segment %llu holds more rows than the header's %llu chunks", (unsigned long long)op.next, (unsigned long long)ix.n);
        if (cc_dec(&p, ' ', &off) || cc_dec(&p, ' ', &z) || cc_hex16(&p, ' ', &x))
            return op_fail("chunk %llu: a row is offset, length, XXH64 and BLAKE3", (unsigned long long)k);
        for (int i = 0; i < 64; i++) {
            const char *d = p[i] ? strchr(hex, p[i]) : NULL;
            if (!d) return op_fail("chunk %llu: no BLAKE3 for it (a chunk is never written on its XXH64 alone)", (unsigned long long)k);
            sum[i / 2] = (unsigned char)(i % 2 ? sum[i / 2] | (d - hex) : (d - hex) << 4);
        }
        if (p[64] != '\n') return op_fail("chunk %llu: the row does not end after its BLAKE3", (unsigned long long)k);
        p += 65;
        if (off != at || z == 0 || z > CC_ZMAX)
            return op_fail("chunk %llu: its frame (%llu, %llu bytes) does not begin where the one before it ended (%llu), or is not a chunk's",
                           (unsigned long long)k, (unsigned long long)off, (unsigned long long)z, (unsigned long long)at);
        if (commit) {
            ix.off[k] = off;
            ix.xxh[k] = x;
            memcpy(ix.b3 + k * 32, sum, 32);
            if (z > ix.zmax) ix.zmax = (uint32_t)z;
            /* #5286, the thread model: this is the only writer of a row, and it runs in the main thread -- op_rows is reached from
             * cc_open_poll, which only the receive loop and cc_data (itself called only from that loop and cc_peer_drain) call. The
             * plain read `!ix.zlen[k]` in cc_data and cc_hand is the same thread, so it needs no acquire. Every OTHER thread (the
             * verifiers, cc_peer_thread; the feeder cannot run: --open and --feed are refused together) meets row k only in a chunk the
             * main thread handed it through vq_mu / peer.mu, after this store: that mutex is the acquire. The release is kept so that
             * a reader that is ever added outside those hand-offs, and does `__atomic_load_n(.., ACQUIRE)`, sees the rest of the row. */
            __atomic_store_n(&ix.zlen[k], (uint32_t)z, __ATOMIC_RELEASE);
        }
        at += z;
        k++;
    }
    if (commit) { op.loaded = k; op.at = at; }
    return 0;
}

/* Does DIR/<name>.<n> exist? */
static int op_exists(const char *name, uint64_t n)
{
    char path[4096];
    struct stat st;
    if (snprintf(path, sizeof path, "%s/%s.%llu", op.dir, name, (unsigned long long)n) >= (int)sizeof path) return 0;
    return stat(path, &st) == 0;
}

/* 1 = one more segment was taken, 0 = it is not there yet, -1 = refused (said). */
static int op_segment(void)
{
    char path[4096];
    struct stat st;
    size_t len = 0;
    char *text;
    if (op.next >= OP_SEGS_MAX) return op_fail("more than %u segments", OP_SEGS_MAX);
    if (op.need_ack && !op_exists("ack", op.next)) return 0;   /* the sender: a row is not its own until the server took the segment */
    if (snprintf(path, sizeof path, "%s/seg.%llu", op.dir, (unsigned long long)op.next) >= (int)sizeof path)
        return op_fail("the directory name is too long");
    if (stat(path, &st)) return errno == ENOENT ? 0 : op_fail("%s: %s", path, strerror(errno));
    if (op.loaded >= ix.n) return op_fail("segment %llu came after the %llu rows the header says the partition has", (unsigned long long)op.next, (unsigned long long)ix.n);
    if (!(text = cc_slurp(path, OP_SEG_MAX, &len))) return op_fail("segment %llu is empty, over %u bytes, or cannot be read whole", (unsigned long long)op.next, OP_SEG_MAX);
    if (op_rows(text, len, 0) || op_rows(text, len, 1)) { free(text); return -1; }
    op_step(op.chain, op.next, text, len);
    free(text);
    op_end[op.next] = op.loaded;
    ir_say("chunkcast: open index: segment %llu taken, %llu of %llu rows\n", (unsigned long long)op.next, (unsigned long long)op.loaded, (unsigned long long)ix.n);
    op.next++;
    return 1;
}

/* Take every segment that is there, in order. Rate-limited: a stat a few milliseconds is all it costs. */
static void cc_open_poll(void)
{
    long long now = now_ms();
    if (!op.on || op.failed || now - op.polled_ms < 5) return;
    op.polled_ms = now;
    while (op_segment() > 0) { }
}

/* The last word of the pass about the index: how far it grew, and -- only when every row is in and none was refused -- the chain
 * this receiver computed and the BLAKE3 of the list of its rows, for the manifest's `index_chain` and `chunk_b3`. `-` is "not
 * computed", never a value. file_zbytes is what `rebuild` will write. */
static void cc_open_say(void)
{
    char chain[65], list[65];
    unsigned char sum[32];
    char zb[24] = "-";
    int whole = !op.failed && op.loaded == ix.n;
    if (whole) {
        snprintf(zb, sizeof zb, "%llu", (unsigned long long)op.at);
        blake3_hasher h;
        blake3_hasher_init(&h);
        blake3_hasher_update(&h, ix.b3, (size_t)ix.n * 32);
        blake3_hasher_finalize(&h, sum, 32);
        op_hex(op.chain, chain);
        op_hex(sum, list);
    }
    printf("open rows=%llu chunks=%llu segments=%llu chain=%s chunk_b3=%s file_zbytes=%s\n", (unsigned long long)op.loaded,
           (unsigned long long)ix.n, (unsigned long long)op.next, whole ? chain : "-", whole ? list : "-", zb);
    if (op.failed) printf("open_refused %s\n", op.why);
    fflush(stdout);
}

/* The SENDER's gate (part D, conditions 4 and 11): may chunk k go out? Its row is here only if the server acked its segment (the
 * sender takes a segment only with its DIR/ack.<n>); and the chunk goes only when the NEXT segment is acked as well -- the index
 * runs at least a segment ahead of the data -- unless its segment is the last, whose own ack is all there is. 1 = yes. */
static int cc_open_sendable(uint64_t k)
{
    cc_open_poll();
    if (op.failed || !ix.zlen[k]) return 0;
    while (op_end[op.cur] <= k) op.cur++;               /* chunks go out in order: the cursor only moves forward */
    return op_end[op.cur] >= ix.n || op_exists("ack", op.cur + 1);
}
