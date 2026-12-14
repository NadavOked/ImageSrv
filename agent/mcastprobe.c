/* imagesrv-mcastprobe -- the receiving half of tools/lab/mcast_probe.py, for a cloner that has no python3 (#5193).
 *
 *   imagesrv-mcastprobe recv --group 239.255.77.1 --iface eth1 [--port 45678] [--vlan 55]
 *                            [--seconds 60] [--wait 10] [--idle 3]
 *
 * The sender stays `python3 tools/lab/mcast_probe.py send ...` on the server. The two halves speak one wire
 * format: "IMCP", run id, seq, TOTAL, sender time in ns since the epoch (!4sIIIQ, network order), padded.
 * Loss is computed from the TOTAL in the packets, not from what arrived. The receiver prints the same JSON line
 * as the Python one (received, expected, lost, loss_pct, duplicates, reordered, delay_ms, delay_suspect, and
 * the source of the numbers). Exit codes are the same: 0 measured; 1 not one packet arrived (100% loss is a
 * measurement, not a crash); 2 could not measure (an argument, a socket, the join) -- never a loss figure.
 * The one-way delay means something only when both clocks are synchronised; delay_suspect says when not.
 * libc only. */
#include <arpa/inet.h>
#include <errno.h>
#include <net/if.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#define HEAD_LEN 24
#define MAX_TOTAL 16000000u   /* a bitmap of 2 MB at most: a garbled total must not ask for gigabytes */

static double mono_s(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}

static uint64_t real_ns(void)
{
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    return (uint64_t)t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec;
}

static uint32_t be32(const unsigned char *p)
{
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

/* 0 = not ours (too short, another magic, total 0, seq >= total, a total no sender makes). */
static int parse(const unsigned char *d, ssize_t n, uint32_t *run, uint32_t *seq, uint32_t *total, uint64_t *t_ns)
{
    if (n < HEAD_LEN || memcmp(d, "IMCP", 4)) return 0;
    *run = be32(d + 4);
    *seq = be32(d + 8);
    *total = be32(d + 12);
    *t_ns = (uint64_t)be32(d + 16) << 32 | be32(d + 20);
    return *total > 0 && *total <= MAX_TOTAL && *seq < *total;
}

static void json_str(const char *s)
{
    putchar('"');
    for (; *s; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\') printf("\\%c", c);
        else if (c < 0x20) printf("\\u%04x", c);
        else putchar(c);
    }
    putchar('"');
}

static int num(const char *s, double *out, double lo)
{
    char *end;
    errno = 0;
    *out = strtod(s, &end);
    return !errno && end != s && !*end && *out >= lo && *out < 1e9;
}

static int die(const char *msg, const char *arg)
{
    fprintf(stderr, "mcastprobe: %s%s%s\n", msg, arg ? ": " : "", arg ? arg : "");
    return 2;
}

int main(int argc, char **argv)
{
    const char *group = NULL, *iface = NULL, *vlan = "unknown";
    double port = 45678, seconds = 60, wait_s = 10, idle = 3;
    if (argc < 2 || strcmp(argv[1], "recv"))
        return die("only 'recv' runs here; the sender is python3 tools/lab/mcast_probe.py send on the server", NULL);
    for (int i = 2; i < argc; i += 2) {
        const char *k = argv[i], *v = i + 1 < argc ? argv[i + 1] : NULL;
        if (!v) return die("a flag without a value", k);
        if (!strcmp(k, "--group")) group = v;
        else if (!strcmp(k, "--iface")) iface = v;
        else if (!strcmp(k, "--vlan")) vlan = v;
        else if (!strcmp(k, "--port")) { if (!num(v, &port, 1) || port > 65535) return die("bad --port", v); }
        else if (!strcmp(k, "--seconds")) { if (!num(v, &seconds, 0)) return die("bad --seconds", v); }
        else if (!strcmp(k, "--wait")) { if (!num(v, &wait_s, 0)) return die("bad --wait", v); }
        else if (!strcmp(k, "--idle")) { if (!num(v, &idle, 0)) return die("bad --idle", v); }
        else return die("unknown flag", k);
    }
    if (!group || !iface) return die("--group and --iface are required", NULL);
    struct in_addr ga;
    if (inet_pton(AF_INET, group, &ga) != 1) return die("not an IPv4 address", group);
    if (!IN_MULTICAST(ntohl(ga.s_addr))) return die("not a multicast group (224.0.0.0/4)", group);
    unsigned ifx = if_nametoindex(iface);
    if (!ifx) return die("no such interface", iface);

    int s = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0), one = 1;
    struct sockaddr_in sin = { .sin_family = AF_INET, .sin_port = htons((uint16_t)port), .sin_addr = ga };
    struct ip_mreqn mr = { .imr_multiaddr = ga, .imr_ifindex = (int)ifx };
    if (s < 0 || setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one) ||
        bind(s, (struct sockaddr *)&sin, sizeof sin) ||
        setsockopt(s, IPPROTO_IP, IP_ADD_MEMBERSHIP, &mr, sizeof mr)) {
        char why[160];
        snprintf(why, sizeof why, "%s: %s", group, strerror(errno));
        return die("could not join", why);
    }

    unsigned char buf[2048], *seen = NULL;
    uint32_t run = 0, total = 0, got = 0, dup = 0, reordered = 0, last = 0;
    double dmin = 0, dmax = 0, dsum = 0, cap = seconds > wait_s ? seconds : wait_s;
    double t_end = mono_s() + wait_s, hard_end = 0, now;
    while ((now = mono_s()) < t_end) {
        struct pollfd p = { .fd = s, .events = POLLIN };
        int ms = (int)((t_end - now) * 1000) + 1, r = poll(&p, 1, ms);
        if (r < 0 && errno == EINTR) continue;
        if (r < 0) return die("poll failed", strerror(errno));
        if (r == 0) break;
        ssize_t n = recv(s, buf, sizeof buf, 0);
        uint32_t rn, seq, tot;
        uint64_t t_ns;
        if (n < 0) { if (errno == EINTR || errno == EAGAIN) continue; return die("recv failed", strerror(errno)); }
        if (!parse(buf, n, &rn, &seq, &tot, &t_ns) || (seen && rn != run)) continue;   /* not ours, or another run */
        if (!seen) {
            if (!(seen = calloc((tot + 7) / 8, 1))) return die("out of memory", NULL);
            run = rn;
            total = tot;
            hard_end = mono_s() + cap;
        }
        if (seq >= total) continue;   /* a packet of this run that disagrees with its own total: not counted */
        if (seen[seq >> 3] & (1 << (seq & 7))) { dup++; continue; }
        seen[seq >> 3] |= (unsigned char)(1 << (seq & 7));
        double d = (double)(int64_t)(real_ns() - t_ns) / 1e6;
        if (!got || d < dmin) dmin = d;
        if (!got || d > dmax) dmax = d;
        dsum += d;
        got++;
        if (seq < last) reordered++;
        if (seq > last) last = seq;
        if (got == total) break;
        t_end = idle > 0 && now + idle < hard_end ? mono_s() + idle : hard_end;
    }
    close(s);

    char host[256] = "", date[32];
    gethostname(host, sizeof host - 1);
    time_t tt = time(NULL);
    strftime(date, sizeof date, "%Y-%m-%dT%H:%M:%SZ", gmtime(&tt));
    if (got) {
        printf("{\"received\": %u, \"expected\": %u, \"lost\": %u, \"loss_pct\": %.3f, \"duplicates\": %u, "
               "\"reordered\": %u, \"delay_ms\": {\"min\": %.3f, \"avg\": %.3f, \"max\": %.3f}, \"delay_suspect\": %s",
               got, total, total - got, 100.0 * (total - got) / total, dup, reordered, dmin, dsum / got, dmax,
               dmin < 0 ? "true" : "false");
    } else {
        printf("{\"received\": 0, \"loss_pct\": 100.0");
    }
    printf(", \"host\": "); json_str(host);
    printf(", \"iface\": "); json_str(iface);
    printf(", \"vlan\": "); json_str(vlan);
    printf(", \"group\": "); json_str(group);
    printf(", \"port\": %u, \"date\": \"%s\", \"clock_note\": \"one-way delay is valid only when the sender and "
           "receiver clocks are synchronised\"}\n", (unsigned)port, date);
    return got ? 0 : 1;
}
