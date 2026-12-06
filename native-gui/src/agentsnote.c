/* #2558 (mockup 20, approved by Nadav 01/12) -- the security / monitoring agents found in a captured image, as a table.
 *
 * The agent (agent/lib/capture/secagents.sh) says it in ONE sentence in the task's error field:
 *     <head>: <name> (<path>); <name> (<path>). אחרי שיכפול, … לא שונה דבר בדיסק.
 * with <head> = "נמצאו N סוכנים שנרשמו באימג' עם זהות מכונה" or "נמצא סוכן אחד שנרשם באימג' עם זהות מכונה". The console
 * (server/static/capture_detail.js) and this file read the same grammar; interfaces.md holds it, and
 * test_capture_agents_2558.py runs the real script against the sentence the tests of both readers use.
 * Not an agents note -> 0, and the caller draws the text as it always did. */
#include <stdio.h>
#include <string.h>
#include "tools.h"

#define MID  " באימג' עם זהות מכונה: "
#define STOP ". אחרי שיכפול"
#define END  "לא שונה דבר בדיסק."
#define TODO "מה עושים: להריץ sysprep בלי הסוכנים, או להסיר את הרישום ולצלם מחדש. אפשר גם להמשיך, אם הסוכנים אמורים להירשם מחדש בהפעלה הראשונה."

static void cut(char *dst, size_t n, const char *src, size_t len) {
    if (len > n - 1) { len = n - 1; while (len && ((unsigned char)src[len] & 0xC0) == 0x80) len--; }
    memcpy(dst, src, len); dst[len] = 0;
}

/* "נמצא סוכן אחד שנרשם", or "נמצאו <digits> סוכנים שנרשמו" -- and nothing else */
static int head_ok(const char *s, size_t len) {
    static const char one[] = "נמצא סוכן אחד שנרשם";
    if (len == sizeof one - 1) return !strncmp(s, one, len);
    static const char a[] = "נמצאו ", b[] = " סוכנים שנרשמו";
    if (len <= sizeof a - 1 + sizeof b - 1 || strncmp(s, a, sizeof a - 1) || strncmp(s + len - (sizeof b - 1), b, sizeof b - 1)) return 0;
    for (const char *p = s + sizeof a - 1; p < s + len - (sizeof b - 1); p++) if (*p < '0' || *p > '9') return 0;
    return 1;
}

int agents_note_parse(const char *error, AgentsNote *out) {
    memset(out, 0, sizeof *out);
    const char *mid = strstr(error, MID);
    if (!mid) return 0;
    const char *start = NULL;
    for (const char *q = mid; q >= error && mid - q <= 64; q--)       /* the head begins at one of the "נמצא" before MID */
        if (head_ok(q, (size_t)(mid - q))) start = q;
    if (!start) return 0;
    const char *list = mid + sizeof MID - 1, *stop = strstr(list, STOP);
    if (!stop) return 0;
    const char *end = strstr(stop, END);
    if (!end) return 0;
    end += sizeof END - 1;
    char head[160]; cut(head, sizeof head, start, (size_t)(mid - start));
    snprintf(out->head, sizeof out->head, "%s באימג' עם זהות מכונה.", head);
    cut(out->tail, sizeof out->tail, stop + 2, (size_t)(end - stop - 2));
    char items[1024]; cut(items, sizeof items, list, (size_t)(stop - list));
    for (char *e = items; e && *e && out->n < MAX_AGENTS_NOTE; ) {
        char *sep = strstr(e, "; "), *nx = sep ? sep + 2 : NULL;
        if (sep) *sep = 0;
        char *po = strstr(e, " (/");
        AgentRow *r = &out->rows[out->n++];
        if (po) {
            cut(r->name, sizeof r->name, e, (size_t)(po - e));
            size_t pl = strlen(po + 2); if (pl && po[2 + pl - 1] == ')') pl--;
            cut(r->path, sizeof r->path, po + 2, pl);
        } else cut(r->name, sizeof r->name, e, strlen(e));
        e = nx;
    }
    /* what is left of the error: the text before and after the sentence, the "dev: " prefix and the " · " glue taken off */
    char rest[1100];
    snprintf(rest, sizeof rest, "%.*s%s", (int)(start - error), error, end);
    char *r = rest, *c = rest;
    while (*c && strchr("_./-", *c) ? 1 : (*c >= '0' && *c <= '9') || (*c >= 'a' && *c <= 'z') || (*c >= 'A' && *c <= 'Z')) c++;
    if (c > rest && c[0] == ':' && c[1] == ' ') r = c + 2;
    for (;;) { if (!strncmp(r, " · ", 3)) r += 3; else if (*r == ' ') r++; else break; }
    size_t rl = strlen(r);
    for (;;) { if (rl >= 3 && !strncmp(r + rl - 3, " · ", 3)) rl -= 3; else if (rl && r[rl - 1] == ' ') rl--; else break; }
    cut(out->rest, sizeof out->rest, r, rl);
    return 1;
}

/* The orange box (.alert.warn of mockup 20): the bold head and its sentence, the two-column table, "מה עושים". Returns its
 * height; draw = 0 only measures. Names at the start edge (right), paths mono and LTR next to them. */
double agents_box(App *a, cairo_t *cr, double x0, double y, double w, const AgentsNote *n, int draw) {
    const Theme *t = a->theme;
    double pad = 14, iw = w - 2 * pad;
    Text th = text_make(cr, FONT_SANS, 15, 600, n->head, (int)iw, DIR_RTL), tt = text_make(cr, FONT_SANS, 14, 400, n->tail, (int)iw, DIR_RTL);
    Text td = text_make(cr, FONT_SANS, 14, 400, TODO, (int)iw, DIR_RTL), c1 = text_make(cr, FONT_SANS, 12.5, 600, "סוכן", 0, DIR_RTL);
    Text c2 = text_make(cr, FONT_SANS, 12.5, 600, "נמצא ב", 0, DIR_RTL);
    double rowh = 26, name_w = iw * 0.38, h = pad + th.h + tt.h + 8 + rowh + n->n * rowh + 8 + td.h + pad;
    if (draw) {
        Rect r = { x0, y, w, h };
        draw_fill_rrect(cr, r, RADIUS_SM, t->warning_soft); draw_border_rrect(cr, r, RADIUS_SM, t->warn, 1);
        double xr = x0 + w - pad, ty = y + pad;
        text_draw_r(cr, &th, xr, ty, t->warning_ink); ty += th.h;
        text_draw_r(cr, &tt, xr, ty, t->ink); ty += tt.h + 8;
        text_draw_r(cr, &c1, xr, ty + (rowh - c1.h) / 2, t->muted);
        text_draw_r(cr, &c2, xr - name_w - 12, ty + (rowh - c2.h) / 2, t->muted);
        ty += rowh;
        for (int i = 0; i < n->n; i++, ty += rowh) {
            cairo_rectangle(cr, x0 + pad, ty, iw, 1); draw_set(cr, t->hair); cairo_fill(cr);
            Text nm = tools_line(cr, FONT_SANS, 13.5, 500, n->rows[i].name, name_w, 1);
            text_draw_r(cr, &nm, xr, ty + (rowh - nm.h) / 2, t->ink); text_free(&nm);
            if (n->rows[i].path[0]) {
                char iso[200];   /* the slashes stay with the path in the RTL row (as tools_confirm_view's ltr_isolate) */
                snprintf(iso, sizeof iso, "\xE2\x80\x8E%s\xE2\x80\x8E", n->rows[i].path);
                Text pt = tools_line(cr, FONT_MONO, 12, 400, iso, iw - name_w - 12, 1);
                text_draw_r(cr, &pt, xr - name_w - 12, ty + (rowh - pt.h) / 2, t->muted); text_free(&pt);
            }
        }
        text_draw_r(cr, &td, xr, ty + 8, t->ink);
    }
    text_free(&th); text_free(&tt); text_free(&td); text_free(&c1); text_free(&c2);
    return h;
}
