/* #2804 -- the photorec wizard, mockup 14 page 11 (approved by Nadav, 23/11).
 * The toolbox's one wizard: source (disk, partition) -> what to look for (the
 * filesystem, free space or all) -> file families -> options -> where the files
 * go -> the live run -> the result, and "continue the earlier run?" before the
 * first step when the agent saw one that did not finish.
 *
 * What the screens may say is what the agent measured (agent/lib/tools/
 * tools_photorec.sh): photorec's log has no percentage, so a run shows its pass
 * and the files really counted in the folder, and "לא ידוע" for the rest --
 * never an invented percent. Two options of the mockup cannot be sent (expert
 * mode never returns without a screen; there is no partial-cylinder word on the
 * command line) and are drawn off, with the reason. Nothing here deletes or
 * overwrites: photorec reads the source and writes a new folder, so no step opens
 * the red window of #1270.
 * The choices become the six-field argument of tool-run|photorec|<arg>| -- the
 * grammar is in tools_photorec.sh. Everything is drawn with the existing tokens. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "screens_rounds.h"
#include "tools.h"
#include "lcui.h"
#include "he_time.h"

enum { OPT_PARANOID = 1, OPT_BRUTE = 2, OPT_KEEP = 4, OPT_LOWMEM = 8 };
static const char *const FAM_KEY[PRW_FAMS] = { "img", "office", "pdf", "txt", "arch", "video", "audio", "exe", "rest" };
static const char *const FAM_TITLE[PRW_FAMS] = { "תמונות", "מסמכי Office", "PDF", "טקסט", "ארכיונים", "וידאו", "שמע", "תוכנות", "כל השאר" };
static const char *const FAM_EXT[PRW_FAMS] = { "jpg, png, psd, tif…", "doc, docx, xls, xlsx, ppt…", "pdf", "txt", "zip, rar, 7z",
                                               "mp4, mov, avi", "mp3, wav", "exe", "כ-400 סוגים נוספים" };
static const char *const OPT_TITLE[6] = { "בדיקת קבצים (Paranoid)", "brute force ל-JPEG", "לשמור גם קבצים פגומים", "זיכרון נמוך",
                                          "Allow partial last cylinder", "מצב מומחה" };
static const char *const OPT_DESC[6] = {
    "בודק כל קובץ שנמצא ודוחה קבצים לא תקינים",
    "מוצא יותר תמונות מקוטעות. כבד מאוד על המעבד (כולל את בדיקת הקבצים)",
    "נשמרים בשם שמתחיל ב-b, כדי שכלי אחר ינסה להציל מהם",
    "רק אם השחזור קרס — במערכות קבצים גדולות ומקוטעות",
    "לא זמין: אין לזה מילה בהרצה אוטומטית של photorec (נבדק 23/11)",
    "לא זמין: photorec לא חוזר מהמצב הזה כשרצים בלי מסך (נבדק 23/11)" };
static const char *const STEP_WORD[7] = { "מקור", "מה לחפש", "סוגי קבצים", "אפשרויות", "יעד", "שחזור", "סיום" };
#define CRUMB "כלים › שחזור קבצים › שחזור קבצים לפי חתימה ›"
/* 960x540 (H < 700) is the same screens, denser: the rows are 46px not 62, the notes go */
static int g_compact;
#define ROWH (g_compact ? 46.0 : 62.0)
#define ROWP (g_compact ? 51.0 : 68.0)

/* a bounded copy, never inside a UTF-8 character (screens_tools.c's cp, no snprintf: gcc has nothing to guess) */
static void cp(char *d, size_t n, const char *s) {
    if (!n) return;
    size_t len = strlen(s);
    if (len > n - 1) { len = n - 1; while (len && ((unsigned char)s[len] & 0xC0) == 0x80) len--; }
    memcpy(d, s, len); d[len] = 0;
}
static int ascii_only(const char *s);
static int starts(const char *l, const char *p) { return !strncmp(l, p, strlen(p)); }   /* byte counts of Hebrew prefixes are not character counts */
/* 1234 -> "1,234" (the mockup's numbers) */
static void fmt_n(char *out, size_t n, long v) {
    char d[24]; snprintf(d, sizeof d, "%ld", v < 0 ? -v : v);
    size_t len = strlen(d), o = 0;
    if (v < 0 && o + 1 < n) out[o++] = '-';
    for (size_t i = 0; i < len && o + 2 < n; i++) { if (i && (len - i) % 3 == 0) out[o++] = ','; out[o++] = d[i]; }
    out[o] = 0;
}

/* "a · b · c", the first part at the right, each its own run: a Latin size never splits a Hebrew word (no bidi marks needed) */
static void dot_row(App *a, cairo_t *cr, double xr, double y, const char *const *parts, int n, double px, Rgb c) {
    for (int i = 0; i < n; i++) {
        Text t = text_make(cr, FONT_SANS, px, 400, parts[i], 0, ascii_only(parts[i]) ? DIR_LTR : DIR_RTL);
        text_draw(cr, &t, xr - t.w, y, c); xr -= t.w; text_free(&t);
        if (i < n - 1) { Text d = text_make(cr, FONT_SANS, px, 400, " · ", 0, DIR_RTL); text_draw(cr, &d, xr - d.w, y, c); xr -= d.w; text_free(&d); }
    }
    (void)a;
}
static int ascii_only(const char *s) { for (; *s; s++) if ((unsigned char)*s >= 0x80) return 0; return 1; }
static const char *bare(const char *dev) { return !strncmp(dev, "/dev/", 5) ? dev + 5 : dev; }

/* ---- the data the steps are built from --------------------------------------------------- */

static int disks(const App *a, ToolDisk *d) { return tools_disks(a, d, MAX_DISKS + LC_MAX_DISKS); }

/* the partitions of the chosen disk: indices into tool_parts */
static int parts_of(const App *a, int *out) {
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d), n = 0;
    if (a->prw.disk < 0 || a->prw.disk >= nd || !a->tool_parts_ok) return 0;
    for (int i = 0; i < a->ntool_parts && n < MAX_TOOL_PARTS; i++)
        if (!strcmp(bare(a->tool_parts[i].disk), bare(d[a->prw.disk].dev))) out[n++] = i;
    return n;
}

static const char *fs_word(const char *t, char *buf, size_t n) {
    if (!t[0]) return "סוג לא מזוהה";
    if (!strcmp(t, "?")) return "לא נקרא";
    if (!strcmp(t, "ntfs")) return "NTFS";
    if (!strcmp(t, "vfat")) return "FAT";
    if (!strcmp(t, "exfat")) return "exFAT";
    snprintf(buf, n, "%s", t);
    return buf;
}

/* "free space only" is photorec's for ext, FAT and NTFS: the same list the agent checks by blkid */
static int free_ok(const App *a) {
    if (a->prw.part < 0 || a->prw.part >= a->ntool_parts) return 0;
    const char *t = a->tool_parts[a->prw.part].fstype;
    return !strcmp(t, "ntfs") || !strcmp(t, "vfat") || !strncmp(t, "ext", 3);
}

static void target_name(const App *a, char *out, size_t n) {   /* "Windows" / "sda1" / the disk's label */
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d);
    if (a->prw.part >= 0 && a->prw.part < a->ntool_parts) {
        const ToolPart *p = &a->tool_parts[a->prw.part];
        cp(out, n, p->label[0] ? p->label : p->dev);
    } else cp(out, n, a->prw.disk >= 0 && a->prw.disk < nd ? d[a->prw.disk].label : "הדיסק");
}

static int nfams(int m) { int c = 0; for (int i = 0; i < PRW_FAMS; i++) c += (m >> i) & 1; return c; }

/* the six ':'-fields of tools_photorec.sh. dev/mode are given: a new run, or the resume of <stamp>. */
static void build_arg(const App *a, const char *stamp, char *out, size_t n) {
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d);
    const char *dev = a->prw.disk >= 0 && a->prw.disk < nd ? bare(d[a->prw.disk].dev) : "";
    if (a->prw.part >= 0 && a->prw.part < a->ntool_parts) dev = a->tool_parts[a->prw.part].dev;
    char fams[96] = "", opts[48] = "";
    for (int i = 0; i < PRW_FAMS; i++)
        if ((a->prw.fams >> i) & 1) snprintf(fams + strlen(fams), sizeof fams - strlen(fams), "%s%s", fams[0] ? "-" : "", FAM_KEY[i]);
    static const char *const ok[4] = { "paranoid", "brute", "keep", "lowmem" };
    for (int i = 0; i < 4; i++)
        if ((a->prw.opts >> i) & 1) snprintf(opts + strlen(opts), sizeof opts - strlen(opts), "%s%s", opts[0] ? "-" : "", ok[i]);
    snprintf(out, n, "/dev/%.31s:%s:%s:%.95s:%.47s:%s%.40s", bare(dev), a->prw.fs_ext ? "ext" : "other", a->prw.free_only ? "free" : "all", fams,
             opts[0] ? opts : "none", stamp[0] ? "resume-" : "new", stamp);
}

/* ---- polled files ------------------------------------------------------------------------- */

static void fields_of(char *line, char **f, int max) {
    int n = 0; f[n++] = line;
    for (char *q = line; *q && n < max; q++) if (*q == '|') { *q = 0; f[n++] = q + 1; }
    for (int i = n; i < max; i++) f[i] = "";
}

int prw_poll(App *a) {
    if (!a->tools_dir[0]) return 0;
    PrWiz *w = &a->prw; int dirty = 0; char path[600], line[600];
    snprintf(path, sizeof path, "%s/tool-progress", a->tools_dir);
    int pm = file_mark(path, &w->prog_mark);
    if (pm == 1) {   /* pass|files|ext:n,ext:n -- empty pass = the log has none yet */
        char *t = read_all(path, 1024);
        if (t) {
            cp(line, sizeof line, t); free(t); line[strcspn(line, "\r\n")] = 0;
            char *f[3]; fields_of(line, f, 3);
            w->prog_ok = 1; w->prog_pass = f[0][0] ? atoi(f[0]) : -1; w->prog_files = atoi(f[1]); w->prog_ntypes = 0;
            for (char *tok = strtok(f[2], ","); tok && w->prog_ntypes < PRW_TYPES_SHOWN; tok = strtok(NULL, ",")) {
                char *c = strchr(tok, ':'); if (!c) continue;
                *c = 0; cp(w->prog_type[w->prog_ntypes], sizeof w->prog_type[0], tok); w->prog_count[w->prog_ntypes++] = atoi(c + 1);
            }
            dirty = 1;
        }
    } else if (pm < 0 && w->prog_ok) { w->prog_ok = 0; w->prog_mark.seen = 0; dirty = 1; }
    snprintf(path, sizeof path, "%s/photorec-prev", a->tools_dir);
    pm = file_mark(path, &w->prev_mark);
    if (pm == 1) {   /* stamp|arg|files */
        char *t = read_all(path, 512);
        if (t) {
            cp(line, sizeof line, t); free(t); line[strcspn(line, "\r\n")] = 0;
            char *f[3]; fields_of(line, f, 3);
            w->prev_ok = f[0][0] && f[1][0]; cp(w->prev_stamp, sizeof w->prev_stamp, f[0]); cp(w->prev_arg, sizeof w->prev_arg, f[1]);
            w->prev_files = atoi(f[2]); dirty = 1;
        }
    } else if (pm < 0 && w->prev_ok) { w->prev_ok = 0; w->prev_mark.seen = 0; dirty = 1; }
    snprintf(path, sizeof path, "%s/photorec-dest", a->tools_dir);
    pm = file_mark(path, &w->dest_mark);
    if (pm == 1) {   /* where|path|free */
        char *t = read_all(path, 512);
        if (t) {
            cp(line, sizeof line, t); free(t); line[strcspn(line, "\r\n")] = 0;
            char *f[3]; fields_of(line, f, 3);
            w->dest_ok = f[0][0] && f[1][0]; cp(w->dest_where, sizeof w->dest_where, f[0]); cp(w->dest_path, sizeof w->dest_path, f[1]);
            cp(w->dest_free, sizeof w->dest_free, f[2]); dirty = 1;
        }
    } else if (pm < 0 && w->dest_ok) { w->dest_ok = 0; w->dest_mark.seen = 0; dirty = 1; }
    return dirty;
}

/* ---- pieces ----------------------------------------------------------------------------------- */

static void group_begin(cairo_t *cr, int off) { if (off) cairo_push_group(cr); }
static void group_end(cairo_t *cr, int off) { if (off) { cairo_pop_group_to_source(cr); cairo_paint_with_alpha(cr, .5); } }

/* .wz: the numbered steps, the first at the right; done = green tick, on = blue, the rest outlined */
static void steps_row(App *a, cairo_t *cr, double xr, double y, int cur, int n) {
    const Theme *t = a->theme;
    for (int i = 0; i < n; i++) {
        int done = i < cur, on = i == cur;
        Text lb = text_make(cr, FONT_SANS, 12, on ? 600 : 400, STEP_WORD[i], 0, DIR_RTL);
        double cx = xr - 9, cy = y + 9;
        cairo_new_sub_path(cr); cairo_arc(cr, cx, cy, 9, 0, 2 * M_PI);
        draw_set(cr, on ? t->indigo : done ? t->success_soft : t->surface); cairo_fill_preserve(cr);
        cairo_set_line_width(cr, 1); draw_set(cr, on ? t->indigo : done ? t->led_ok : t->hair); cairo_stroke(cr);
        char num[8]; snprintf(num, sizeof num, done ? "✓" : "%d", i + 1);
        Text nt = text_make(cr, FONT_SANS, 11, done ? 700 : 400, num, 0, DIR_LTR);
        text_draw(cr, &nt, cx - nt.w / 2.0, cy - nt.h / 2.0, on ? t->on_ink : done ? t->success_ink : t->muted); text_free(&nt);
        text_draw_r(cr, &lb, xr - 18 - 5, y + (18 - lb.h) / 2.0, on ? t->action_fg : t->muted);
        xr -= 18 + 5 + lb.w;
        text_free(&lb);
        if (i < n - 1) { cairo_rectangle(cr, xr - 6 - 16, y + 9, 16, 1); draw_set(cr, t->hair); cairo_fill(cr); xr -= 6 + 16 + 6; }
    }
}

/* the risk tag at the title row's far (left) edge: photorec reads the disk and copies out */
static double title_block(App *a, cairo_t *cr, double x0, double cw, double y, const char *h1, const char *sub, int step, int nsteps) {
    steps_row(a, cr, x0 + cw, y, step, nsteps);
    y += 18 + 12;
    Text w = text_make(cr, FONT_SANS, 11.5, 600, "קורא ומעתיק החוצה", 0, DIR_RTL);
    double tagw = w.w + 18; text_free(&w);
    tool_tag(a, cr, x0 + tagw, y + 10, 0, "קורא ומעתיק החוצה");
    return tools_title(a, cr, x0, cw, y, CRUMB, h1, sub, -1, 0);
}

/* .pick: a radio or a check box at the right, the title over its detail; sel = blue, off = half faded */
static void pick(App *a, cairo_t *cr, Rect r, const char *title, const char *detail, int check, int sel, int off, int row, int id) {
    const Theme *t = a->theme;
    int hov = !off && hovered(a, r);
    group_begin(cr, off);
    draw_fill_rrect(cr, r, RADIUS_SM, sel ? t->indigo_soft : t->surface);
    draw_border_rrect(cr, r, RADIUS_SM, sel ? t->indigo : hov ? t->indigo : t->hair, sel ? 2 : 1);
    double xr = r.x + r.w - 14, cy = r.y + r.h / 2;
    if (check) {
        Rect b = { xr - 16, cy - 8, 16, 16 };
        if (sel) {
            draw_fill_rrect(cr, b, 4, t->indigo);
            Text k = text_make(cr, FONT_SANS, 11, 700, "✓", 0, DIR_LTR);
            text_draw(cr, &k, b.x + (b.w - k.w) / 2.0, b.y + (b.h - k.h) / 2.0, t->on_ink); text_free(&k);
        } else draw_border_rrect(cr, (Rect){ b.x + 1, b.y + 1, b.w - 2, b.h - 2 }, 3, t->hair, 2);
    } else {
        cairo_new_sub_path(cr);
        if (sel) { cairo_arc(cr, xr - 8, cy, 5.5, 0, 2 * M_PI); cairo_set_line_width(cr, 5); draw_set(cr, t->indigo); cairo_stroke(cr); }
        else { cairo_arc(cr, xr - 8, cy, 7, 0, 2 * M_PI); cairo_set_line_width(cr, 2); draw_set(cr, t->hair); cairo_stroke(cr); }
    }
    double tx = xr - 16 - 12, iw = r.w - 28 - 28;
    Text tt = tools_line(cr, FONT_SANS, 14, 600, title, iw, 1);
    Text td = ascii_only(detail) ? text_make(cr, FONT_SANS, 12.5, 400, detail, 0, DIR_LTR) : tools_line(cr, FONT_SANS, 12.5, 400, detail, iw, 1);
    double by = cy - (tt.h + (detail[0] ? td.h : 0)) / 2.0;
    text_draw_r(cr, &tt, tx, by, t->ink);
    if (detail[0]) { if (ascii_only(detail)) text_draw(cr, &td, tx - td.w, by + tt.h, t->muted); else text_draw_r(cr, &td, tx, by + tt.h, t->muted); }
    text_free(&tt); text_free(&td);
    group_end(cr, off);
    if (!off) hit_add(a, r, id);
    if (a->prw.kbd && a->prw.row == row) draw_focus_ring(a, cr, r);
}

static double h3(App *a, cairo_t *cr, double x0, double cw, double y, const char *s) {
    Text q = text_make(cr, FONT_SANS, 14, 600, s, (int)cw, DIR_RTL);
    text_draw_r(cr, &q, x0 + cw, y, a->theme->ink); double h = q.h; text_free(&q);
    return h;
}

static double para(App *a, cairo_t *cr, double x0, double cw, double y, double px, const char *s, int warn) {
    Text q = text_make(cr, FONT_SANS, px, 400, s, (int)cw, DIR_RTL);
    text_draw_r(cr, &q, x0 + cw, y, warn ? a->theme->warning_ink : a->theme->muted); double h = q.h; text_free(&q);
    return h;
}

/* the buttons under a step: the primary at the right, "חזרה Esc" next to it */
static void buttons(App *a, cairo_t *cr, double x0, double cw, double y, const char *primary, int kind, int primary_id, int back) {
    double xr = x0 + cw;
    xr -= tools_btn(a, cr, xr, y, primary, NULL, kind, primary_id) + 10;
    if (back) tools_btn(a, cr, xr, y, "חזרה", "Esc", TB_PLAIN, HIT_PRW_BACK);
}

/* a label : value pair of the summary card (.kv: 150px column) */
static double kv_row(App *a, cairo_t *cr, double x0, double cw, double y, const char *k, const char *v) {
    Text tk = text_make(cr, FONT_SANS, 13, 400, k, 0, DIR_RTL), tv = tools_line(cr, FONT_SANS, 13, 400, v, cw - 150 - 14, 1);
    text_draw_r(cr, &tk, x0 + cw, y, a->theme->muted); text_draw_r(cr, &tv, x0 + cw - 150 - 14, y, a->theme->ink);
    double h = fmax(tk.h, tv.h); text_free(&tk); text_free(&tv);
    return h;
}

/* ---- step 1: the source ------------------------------------------------------------------------ */

enum { ROW_DISK, ROW_ALLDISK, ROW_PART };
typedef struct { int kind, idx; } SrcRow;

static int src_rows(const App *a, SrcRow *rows) {
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d), n = 0, pi[MAX_TOOL_PARTS];
    for (int i = 0; i < nd; i++) rows[n++] = (SrcRow){ ROW_DISK, i };
    if (a->prw.disk >= 0 && a->prw.disk < nd) {
        rows[n++] = (SrcRow){ ROW_ALLDISK, -1 };
        int np = parts_of(a, pi);
        for (int k = 0; k < np; k++) rows[n++] = (SrcRow){ ROW_PART, pi[k] };
    }
    return n;
}

static void step_src(App *a, cairo_t *cr, double x0, double cw, double y, double bottom) {
    const Theme *t = a->theme; PrWiz *w = &a->prw;
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d);
    if (!nd) {
        para(a, cr, x0, cw, y, 14, "לא נמצא דיסק במחשב הזה.", 0);
        buttons(a, cr, x0, cw, y + 40, "המשך", TB_OFF, 0, 1); return;
    }
    SrcRow rows[MAX_DISKS + LC_MAX_DISKS + 1 + MAX_TOOL_PARTS]; int n = src_rows(a, rows);
    double pitch = ROWP, avail = bottom - 38 - 18 - y - 24;
    int per = (int)floor(avail / pitch); if (per < 3) per = 3;
    int first = w->row >= per ? w->row - per + 1 : 0;
    int heading_done = 0;
    for (int i = first; i < n && i < first + per; i++) {
        Rect r = { x0, y, cw, ROWH };
        if (rows[i].kind != ROW_DISK && !heading_done) { y += 4; r.y = y; y += h3(a, cr, x0, cw, y, "איזו מחיצה?") + 6; r.y = y; heading_done = 1; }
        char sz[32], detail[300], small[96], ttl[160], fb[24];
        if (rows[i].kind == ROW_DISK) {
            const ToolDisk *k = &d[rows[i].idx];
            fmt_bytes(sz, sizeof sz, (double)k->size);
            int named = strcmp(k->label, k->model) != 0;
            snprintf(detail, sizeof detail, "%s%s%s", named ? k->model : "", named && k->on[0] ? " · " : "", k->on);
            snprintf(small, sizeof small, "%s", k->model);
            tools_pick_row(a, cr, r, k->label, detail, sz, small, rows[i].idx == w->disk, 0, HIT_PRW_ROW + i, 0, 0);
            if (w->kbd && w->row == i) draw_focus_ring(a, cr, r);
        } else if (rows[i].kind == ROW_ALLDISK) {
            pick(a, cr, r, "כל הדיסק", "גם מקום שלא שייך לאף מחיצה", 0, w->part < 0, 0, i, HIT_PRW_ROW + i);
        } else {
            const ToolPart *p = &a->tool_parts[rows[i].idx];
            snprintf(ttl, sizeof ttl, "%s · %s", p->label[0] ? p->label : p->dev, fs_word(p->fstype, fb, sizeof fb));
            fmt_bytes(sz, sizeof sz, (double)p->size);
            snprintf(detail, sizeof detail, "%s", sz);
            pick(a, cr, r, ttl, detail, 0, w->part == rows[i].idx, 0, i, HIT_PRW_ROW + i);
        }
        y += pitch;
    }
    if (n > per) {
        char more[64]; snprintf(more, sizeof more, "%d–%d מתוך %d · ↑ ↓", first + 1, first + per < n ? first + per : n, n);
        y += para(a, cr, x0, cw, y - 4, 12.5, more, 0);
    }
    if (!a->tool_parts_ok) y += para(a, cr, x0, cw, y, 12.5, "לא הצלחנו לקרוא את המחיצות של המחשב — אפשר לשחזר רק מכל הדיסק.", 1);
    (void)t;
    buttons(a, cr, x0, cw, fmin(y + 6, bottom - 38), "המשך", w->disk >= 0 ? TB_PRIMARY : TB_OFF, HIT_PRW_NEXT, 1);
}

/* ---- step 2: what to look for -------------------------------------------------------------------- */

static void step_fs(App *a, cairo_t *cr, double x0, double cw, double y, double bottom) {
    PrWiz *w = &a->prw; int ok = free_ok(a);
    y += h3(a, cr, x0, cw, y, "איזו מערכת קבצים הייתה כאן?") + 6;
    char det[200], fb[24] = "";
    const char *ft = w->part >= 0 && w->part < a->ntool_parts ? a->tool_parts[w->part].fstype : "";
    if (w->part < 0) snprintf(det, sizeof det, "NTFS, FAT, exFAT, HFS+ ועוד — כשבוחרים כל הדיסק מערכת הקבצים אינה ידועה");
    else snprintf(det, sizeof det, "NTFS, FAT, exFAT, HFS+ ועוד — זוהתה כאן %s", fs_word(ft, fb, sizeof fb));
    pick(a, cr, (Rect){ x0, y, cw, ROWH }, "ext2 / ext3 / ext4", "לינוקס — רק אם בטוחים", 0, w->fs_ext, 0, 0, HIT_PRW_ROW + 0); y += ROWP;
    pick(a, cr, (Rect){ x0, y, cw, ROWH }, "אחרת", det, 0, !w->fs_ext, 0, 1, HIT_PRW_ROW + 1); y += ROWP + 4;
    y += h3(a, cr, x0, cw, y, "איפה לחפש?") + 6;
    pick(a, cr, (Rect){ x0, y, cw, ROWH }, "רק בשטח הפנוי",
         ok ? "רק קבצים שנמחקו. מהיר יותר. אפשרי ב-NTFS, FAT ו-ext." : "זמין רק כשבוחרים מחיצה ש-photorec קורא (NTFS, FAT, ext) — כאן לא.",
         0, w->free_only, !ok, 2, HIT_PRW_ROW + 2); y += ROWP;
    pick(a, cr, (Rect){ x0, y, cw, ROWH }, "בכל המחיצה", "כשמערכת הקבצים הרוסה. מוצא גם קבצים שלא נמחקו.", 0, !w->free_only, 0, 3, HIT_PRW_ROW + 3); y += ROWP;
    buttons(a, cr, x0, cw, fmin(y + 8, bottom - 38), "המשך", TB_PRIMARY, HIT_PRW_NEXT, 1);
}

/* ---- step 3: the families ------------------------------------------------------------------------- */

/* .n-btn.wr-t: 26px, 12px, padding 0 10 -- the toolbar over the families */
static double small_btn(App *a, cairo_t *cr, double x_right, double y, const char *label, int id) {
    const Theme *t = a->theme;
    Text l = text_make(cr, FONT_SANS, 12, 600, label, 0, DIR_RTL);
    Rect b = { x_right - (l.w + 22), y, l.w + 22, 26 };
    int hov = hovered(a, b);
    draw_fill_rrect(cr, b, RADIUS_SM, t->surface); draw_border_rrect(cr, b, RADIUS_SM, hov ? t->indigo : t->hair, 1);
    text_draw_r(cr, &l, b.x + b.w - 11, b.y + (b.h - l.h) / 2.0, t->action_fg);
    hit_add(a, b, id);
    double w = b.w; text_free(&l);
    return w;
}

static void step_types(App *a, cairo_t *cr, double x0, double cw, double y, double bottom) {
    PrWiz *w = &a->prw;
    double xr = x0 + cw;
    xr -= small_btn(a, cr, xr, y, "סמן הכול", HIT_PRW_ALL) + 8;
    small_btn(a, cr, xr, y, "נקה הכול", HIT_PRW_NONE);
    y += 26 + 10;
    double gap = 6, tw = (cw - 2 * gap) / 3, th = g_compact ? 46 : 55;
    for (int i = 0; i < PRW_FAMS; i++) {
        int col = i % 3, row = i / 3;
        pick(a, cr, (Rect){ x0 + cw - tw - col * (tw + gap), y + row * (th + gap), tw, th }, FAM_TITLE[i], FAM_EXT[i], 1, (w->fams >> i) & 1, 0, i, HIT_PRW_ROW + i);
    }
    y += 3 * (th + gap) + 2;
    if (!g_compact) y += para(a, cr, x0, cw, y, 12, "החלוקה למשפחות היא שלנו: כל משפחה היא רשימת סוגים של photorec עצמו (File Opt). \"כל השאר\" מפעיל את כל הסוגים האחרים שהוא מכיר.", 0) + 6;
    buttons(a, cr, x0, cw, fmin(y + 8, bottom - 38), "המשך", w->fams ? TB_PRIMARY : TB_OFF, HIT_PRW_NEXT, 1);
}

/* ---- step 4: the options ---------------------------------------------------------------------------- */

static void toggle(App *a, cairo_t *cr, double x_left, double cy, int on, int off) {
    const Theme *t = a->theme;
    Rect r = { x_left, cy - 10, 36, 20 };
    group_begin(cr, off);
    draw_fill_rrect(cr, r, 10, on ? t->indigo : t->hair);
    cairo_new_sub_path(cr); cairo_arc(cr, on ? r.x + 10 : r.x + 26, cy, 8, 0, 2 * M_PI); draw_set(cr, (Rgb){ 1, 1, 1 }); cairo_fill(cr);
    group_end(cr, off);
}

static void step_opts(App *a, cairo_t *cr, double x0, double cw, double y, double bottom) {
    const Theme *t = a->theme; PrWiz *w = &a->prw;
    double rh = g_compact ? 38 : 53, ch = 6 * rh + 4;
    Rect card = { x0, y, cw, ch };
    draw_fill_rrect(cr, card, RADIUS_SM, t->surface); draw_border_rrect(cr, card, RADIUS_SM, t->hair, 1);
    for (int i = 0; i < 6; i++) {
        Rect r = { x0, y + 2 + i * rh, cw, rh };
        int off = i >= 4, on = !off && (w->opts >> i) & 1;
        if (i) { cairo_rectangle(cr, x0 + 16, r.y, cw - 32, 1); draw_set(cr, t->track); cairo_fill(cr); }
        Text tt = text_make(cr, FONT_SANS, 13.5, 500, OPT_TITLE[i], 0, off ? DIR_LTR : DIR_RTL), td = tools_line(cr, FONT_SANS, 12, 400, OPT_DESC[i], cw - 32 - 36 - 14, 1);
        if (ascii_only(OPT_TITLE[i])) { text_free(&tt); tt = text_make(cr, FONT_SANS, 13.5, 500, OPT_TITLE[i], 0, DIR_RTL); }
        double by = r.y + (rh - tt.h - td.h) / 2.0;
        group_begin(cr, off);
        text_draw_r(cr, &tt, x0 + cw - 16, by, t->ink); text_draw_r(cr, &td, x0 + cw - 16, by + tt.h, off ? t->warning_ink : t->muted);
        group_end(cr, off);
        toggle(a, cr, x0 + 16, r.y + rh / 2, on, off);
        if (!off) hit_add(a, r, HIT_PRW_ROW + i);
        if (w->kbd && w->row == i) draw_focus_ring(a, cr, (Rect){ r.x + 1, r.y + 1, r.w - 2, r.h - 2 });
        text_free(&tt); text_free(&td);
    }
    y += ch + 14;
    buttons(a, cr, x0, cw, fmin(y + 4, bottom - 38), "המשך", TB_PRIMARY, HIT_PRW_NEXT, 1);
}

/* ---- step 5: where it goes --------------------------------------------------------------------------- */

static void summary_texts(const App *a, char *src, size_t ns, char *types, size_t nt, char *opts, size_t no) {
    char tn[120]; target_name(a, tn, sizeof tn);
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d);
    snprintf(src, ns, "%s · %s · %s", a->prw.disk >= 0 && a->prw.disk < nd ? d[a->prw.disk].label : "", a->prw.part >= 0 ? tn : "כל הדיסק",
             a->prw.free_only ? "שטח פנוי" : "כל המחיצה");
    types[0] = 0;
    for (int i = 0; i < PRW_FAMS; i++)
        if ((a->prw.fams >> i) & 1) snprintf(types + strlen(types), nt - strlen(types), "%s%s", types[0] ? ", " : "", FAM_TITLE[i]);
    static const char *const ow[4] = { "בדיקת קבצים", "brute force", "קבצים פגומים נשמרים", "זיכרון נמוך" };
    opts[0] = 0;
    for (int i = 0; i < 4; i++)
        if ((a->prw.opts >> i) & 1) snprintf(opts + strlen(opts), no - strlen(opts), "%s%s", opts[0] ? ", " : "", ow[i]);
    if (!opts[0]) snprintf(opts, no, "בלי בדיקה נוספת");
}

static double dest_line(App *a, cairo_t *cr, double x0, double cw, double y) {
    const Theme *t = a->theme; PrWiz *w = &a->prw;
    double h = 38, xr = x0 + cw - 14;
    Rect r = { x0, y, cw, h };
    draw_fill_rrect(cr, r, RADIUS_SM, t->surface); draw_border_rrect(cr, r, RADIUS_SM, t->hair, 1);
    draw_led(cr, xr - 5, y + h / 2, 10, w->dest_ok ? t->led_ok : t->warning_line); xr -= 10 + 10;
    if (!w->dest_ok) {
        Text n = text_make(cr, FONT_SANS, 13.5, 400, "לא נמצא יעד לשמירה — אי אפשר להתחיל שחזור.", 0, DIR_RTL);
        text_draw_r(cr, &n, xr, y + (h - n.h) / 2, t->warning_ink); text_free(&n); return h;
    }
    char sentence[200]; snprintf(sentence, sizeof sentence, "הקבצים יישמרו %s", w->dest_where);
    Text s = tools_line(cr, FONT_SANS, 13.5, 400, sentence, cw / 2.2, 1);
    text_draw_r(cr, &s, xr, y + (h - s.h) / 2, t->ink); xr -= s.w + 10; text_free(&s);
    double fw = 0;
    if (w->dest_free[0]) {   /* "פנוי: 41 GB": the label at the right of its number, each its own run */
        Text v = text_make(cr, FONT_SANS, 12, 400, w->dest_free, 0, DIR_LTR), lb = text_make(cr, FONT_SANS, 12, 400, "פנוי:", 0, DIR_RTL);
        text_draw(cr, &v, x0 + 14, y + (h - v.h) / 2, t->muted); text_draw(cr, &lb, x0 + 14 + v.w + 5, y + (h - lb.h) / 2, t->muted);
        fw = v.w + 5 + lb.w + 14; text_free(&v); text_free(&lb);
    }
    Text p = text_make(cr, FONT_MONO, 11.5, 400, w->dest_path, 0, DIR_LTR);
    pango_layout_set_width(p.layout, (int)fmax(10, xr - (x0 + 14 + fw + 10)) * PANGO_SCALE); pango_layout_set_ellipsize(p.layout, PANGO_ELLIPSIZE_START);
    pango_layout_get_pixel_size(p.layout, &p.w, &p.h);
    text_draw(cr, &p, xr - p.w, y + (h - p.h) / 2, t->muted); text_free(&p);
    return h;
}

static void step_dest(App *a, cairo_t *cr, double x0, double cw, double y, double bottom) {
    const Theme *t = a->theme;
    y += dest_line(a, cr, x0, cw, y) + 12;
    static const char *const notes[2] = {
        "היעד אף פעם אינו הדיסק שמשחזרים ממנו — אחרת הקבצים המשוחזרים דורסים את מה שעוד לא נמצא.",
        "תיקייה חדשה לכל שחזור, ובתוכה recup_dir.1, recup_dir.2… — שום קובץ קיים לא נדרס." };
    for (int i = 0; i < (g_compact ? 1 : 2); i++) y += para(a, cr, x0, cw, y, 12.5, notes[i], 0) + 5;
    y += 8;
    char src[240], types[300], opts[200]; summary_texts(a, src, sizeof src, types, sizeof types, opts, sizeof opts);
    Rect card = { x0, y, cw, 10 + 3 * 22 + 10 };
    draw_fill_rrect(cr, card, RADIUS_SM, t->surface); draw_border_rrect(cr, card, RADIUS_SM, t->hair, 1);
    double ky = y + 10;
    ky += kv_row(a, cr, x0 + 14, cw - 28, ky, "מקור", src) + 6; ky += kv_row(a, cr, x0 + 14, cw - 28, ky, "סוגים", types) + 6;
    kv_row(a, cr, x0 + 14, cw - 28, ky, "אפשרויות", opts);
    y += card.h + 14;
    buttons(a, cr, x0, cw, fmin(y + 4, bottom - 38), "התחל שחזור", a->prw.dest_ok ? TB_PRIMARY : TB_OFF, HIT_PRW_NEXT, 1);
}

/* ---- step 6: the run, live ------------------------------------------------------------------------------- */

static void spinner(cairo_t *cr, Rgb c, double cx, double cy, double r, double angle) {
    cairo_set_line_width(cr, 2.5); cairo_new_sub_path(cr); cairo_arc(cr, cx, cy, r, angle, angle + 1.5 * M_PI); draw_set(cr, c); cairo_stroke(cr);
}

static void step_run(App *a, cairo_t *cr, double x0, double cw, double y, double bottom) {
    const Theme *t = a->theme; PrWiz *w = &a->prw;
    char name[120], sz[40], head[300]; target_name(a, name, sizeof name);
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d);
    double bytes = w->part >= 0 && w->part < a->ntool_parts ? (double)a->tool_parts[w->part].size : w->disk >= 0 && w->disk < nd ? (double)d[w->disk].size : 0;
    fmt_bytes(sz, sizeof sz, bytes);
    snprintf(head, sizeof head, "%s", w->disk >= 0 && w->disk < nd ? d[w->disk].label : "הדיסק");
        /* .wr: the disk bold, what is read muted, the state at the far edge; under it a bar that says "not known" */
    Rect r = { x0, y, cw, g_compact ? 62 : 70 };
    draw_fill_rrect(cr, r, RADIUS_SM, t->surface); draw_border_rrect(cr, r, RADIUS_SM, t->hair, 1);
    double xr = x0 + cw - 16, hy = y + (g_compact ? 9 : 12);
    Text b = text_make(cr, FONT_SANS, 14, 700, head, 0, DIR_RTL);
    Text st = text_make(cr, FONT_SANS, 13.5, 600, "אחוז וזמן נותר: לא ידוע", 0, DIR_RTL);
    text_draw_r(cr, &b, xr, hy, t->ink);
    { const char *const parts[3] = { name, w->free_only ? "שטח פנוי" : "כל המחיצה", sz };
      dot_row(a, cr, xr - b.w - 14, hy + 1, parts, 3, 12.5, t->muted); }
    spinner(cr, t->indigo, x0 + 16 + 8, hy + st.h / 2.0, 7, a->tool_spin);
    text_draw(cr, &st, x0 + 16 + 16 + 8, hy, t->action_fg);
    Rect bar = { x0 + 16, hy + fmax(b.h, st.h) + (g_compact ? 8 : 10), cw - 32, 7 };
    draw_fill_rrect(cr, bar, 4, t->track);
    cairo_save(cr); draw_rrect_path(cr, bar, 4); cairo_clip(cr);   /* .prog.nc: stripes, because there is no number */
    for (double sx = bar.x - 12 + fmod(a->tool_spin * 6, 12); sx < bar.x + bar.w; sx += 12) {
        cairo_move_to(cr, sx, bar.y + bar.h); cairo_line_to(cr, sx + 6, bar.y + bar.h); cairo_line_to(cr, sx + 6 + bar.h, bar.y); cairo_line_to(cr, sx + bar.h, bar.y);
        cairo_close_path(cr); draw_set(cr, t->surface); cairo_fill(cr);
    }
    cairo_restore(cr);
    text_free(&b); text_free(&st);
    y += r.h + 12;
    /* the count, and the types counted from the folder */
    double half = (cw - 12) / 2, mh = g_compact ? 106 : 140;
    Rect mr = { x0 + cw - half, y, half, mh }, tr = { x0, y, half, mh };
    draw_fill_rrect(cr, mr, RADIUS_SM, t->surface); draw_border_rrect(cr, mr, RADIUS_SM, t->hair, 1);
    draw_fill_rrect(cr, tr, RADIUS_SM, t->surface); draw_border_rrect(cr, tr, RADIUS_SM, t->hair, 1);
    char num[64], sub[96];
    if (w->prog_ok) { char fn[24]; fmt_n(fn, sizeof fn, w->prog_files); snprintf(num, sizeof num, "%s קבצים", fn); snprintf(sub, sizeof sub, w->prog_pass >= 0 ? "מעבר %d" : "המעבר לא ידוע עדיין", w->prog_pass); }
    else { snprintf(num, sizeof num, "—"); snprintf(sub, sizeof sub, "עוד לא נספר דבר"); }
    Text l = text_make(cr, FONT_SANS, 12, 400, "נמצאו עד עכשיו", 0, DIR_RTL), n = text_make(cr, FONT_SANS, 22, 600, num, 0, DIR_RTL), s = text_make(cr, FONT_SANS, 12, 400, sub, 0, DIR_RTL);
    text_draw_r(cr, &l, mr.x + mr.w - 14, mr.y + 10, t->muted); text_draw_r(cr, &n, mr.x + mr.w - 14, mr.y + 10 + l.h, t->ink);
    text_draw_r(cr, &s, mr.x + mr.w - 14, mr.y + 10 + l.h + n.h, t->muted);
    text_free(&l); text_free(&n); text_free(&s);
    Text th1 = text_make(cr, FONT_SANS, 11.5, 600, "סוג", 0, DIR_RTL), th2 = text_make(cr, FONT_SANS, 11.5, 600, "נמצאו", 0, DIR_RTL);
    text_draw_r(cr, &th1, tr.x + tr.w - 20, tr.y + 6, t->muted); text_draw(cr, &th2, tr.x + 20, tr.y + 6, t->muted);
    cairo_rectangle(cr, tr.x + 12, tr.y + 6 + th1.h + 2, tr.w - 24, 1); draw_set(cr, t->hair); cairo_fill(cr);
    double ty = tr.y + 6 + th1.h + 5; text_free(&th1); text_free(&th2);
    int rows = (int)((mr.y + mh - ty - 4) / (g_compact ? 19 : 22));
    for (int i = 0; i < w->prog_ntypes && i < rows; i++) {
        char c[24]; fmt_n(c, sizeof c, w->prog_count[i]);
        Text ty1 = text_make(cr, FONT_MONO, 12, 400, w->prog_type[i], 0, DIR_LTR), ty2 = text_make(cr, FONT_MONO, 12, 400, c, 0, DIR_LTR);
        text_draw(cr, &ty1, tr.x + tr.w - 20 - ty1.w, ty, t->ink); text_draw(cr, &ty2, tr.x + 20, ty, t->ink);
        ty += g_compact ? 19 : 22; text_free(&ty1); text_free(&ty2);
    }
    if (!w->prog_ntypes) para(a, cr, tr.x + 14, tr.w - 28, ty + 4, 12, "הספירה לפי סוג מתחילה כשהקובץ הראשון נשמר.", 0);
    y += mh + 10;
    if (!g_compact) y += para(a, cr, x0, cw, y, 12, "photorec לא מדווח אחוזים בהרצה אוטומטית. הספירה היא של הקבצים שנשמרו בתיקייה בפועל.", 0) + 10;
    tools_btn(a, cr, x0 + cw, fmin(y + 4, bottom - 38), "עצור", NULL, TB_PLAIN, HIT_PRW_STOP);
}

/* ---- step 7: the result ------------------------------------------------------------------------------------ */

static const char *out_value(const App *a, const char *prefix) {   /* the tool's line that starts with <prefix> */
    for (int i = 0; i < a->tool_nlines; i++) {
        const char *l = a->tool_out + a->tool_line_off[i];
        if (!strncmp(l, prefix, strlen(prefix))) return l + strlen(prefix);
    }
    return NULL;
}

static void step_res(App *a, cairo_t *cr, double x0, double cw, double y, double bottom) {
    const Theme *t = a->theme; int rc = a->tool_rc;
    const char *cnt = out_value(a, "נספרו ביעד: "), *types = out_value(a, "לפי סוג: "), *dur = out_value(a, "משך: ");
    int files = cnt ? atoi(cnt) : -1;
    char head[80], word[80];
    { char fn[24]; fmt_n(fn, sizeof fn, files); snprintf(head, sizeof head, files >= 0 ? "%s קבצים" : "לא נספר", fn); }
    Rgb bg = t->success_soft, line = t->led_ok, ink = t->success_ink;
    snprintf(word, sizeof word, "✓ נספרו ביעד, והכלי סיים את החיפוש");
    if (rc == 1) { bg = t->warning_soft; line = t->warn; ink = t->warning_ink; snprintf(word, sizeof word, "! הסריקה הסתיימה ולא נמצא אף קובץ"); }
    else if (rc == 2) { bg = t->surface; line = t->warning_line; ink = t->warning_ink; snprintf(word, sizeof word, "? חלקי — מה שנשמר עד כאן נשאר ביעד"); }
    else if (rc != 0) { bg = t->danger_soft; line = t->danger; ink = t->danger_fg; snprintf(word, sizeof word, "✕ נכשל"); }
    /* the tool's own verdict sentence: the line under the destination line */
    char verdict[300] = "";
    for (int i = 0; i < a->tool_nlines; i++) {
        const char *l = a->tool_out + a->tool_line_off[i];
        if (!l[0] || starts(l, "יעד השמירה") || starts(l, "מקור:") || starts(l, "נספרו") || starts(l, "לפי סוג") || starts(l, "תיקיות") || starts(l, "משך")) continue;
        if (starts(l, "מה זה אומר")) break;
        cp(verdict, sizeof verdict, l); break;
    }
    double ch = 12 + 20 + 10 + (rc != 0 && verdict[0] ? 24 : 0) + 6;
    Rect r = { x0, y, cw, ch };
    draw_fill_rrect(cr, r, RADIUS_SM, bg);
    if (rc == 2) { double dd[] = { 6, 4 }; cairo_set_dash(cr, dd, 2, 0); }
    draw_border_rrect(cr, r, RADIUS_SM, line, 3); cairo_set_dash(cr, NULL, 0, 0);
    Text hb = text_make(cr, FONT_SANS, 15, 700, head, 0, DIR_RTL), ws = text_make(cr, FONT_SANS, 13.5, 600, word, 0, DIR_RTL);
    text_draw_r(cr, &hb, x0 + cw - 16, y + 12, t->ink); text_draw(cr, &ws, x0 + 16, y + 12 + (hb.h - ws.h) / 2.0, ink);
    if (types && types[0]) {
        Text ty = tools_line(cr, FONT_MONO, 12, 400, types, cw - 32 - hb.w - ws.w - 40, 1);
        text_draw_r(cr, &ty, x0 + cw - 16 - hb.w - 14, y + 12 + (hb.h - ty.h) / 2.0, t->muted); text_free(&ty);
    }
    if (rc != 0 && verdict[0]) { Text vt = tools_line(cr, FONT_SANS, 12.5, 400, verdict, cw - 32, 1); text_draw_r(cr, &vt, x0 + cw - 16, y + 12 + hb.h + 6, ink); text_free(&vt); }
    text_free(&hb); text_free(&ws);
    y += ch + 12;
    char folder[120] = "", bad[100];
    snprintf(bad, sizeof bad, (a->prw.opts & OPT_KEEP) ? "נשמרו בשם שמתחיל ב-b" : "לא נשמרו (האפשרות כבויה)");
    const char *dirs = out_value(a, "תיקיות: ");
    snprintf(folder, sizeof folder, "%s", dirs && dirs[0] ? dirs : "—");
    char dd2[40] = "";
    if (dur) { int sec = atoi(dur); if (sec < 60) he_secs(sec, dd2, sizeof dd2);   /* #1503: "שנייה", not "1 שניות" */
               else snprintf(dd2, sizeof dd2, sec >= 3600 ? "%d שעות %d דק׳" : "%d דק׳ %d שנ׳", sec >= 3600 ? sec / 3600 : sec / 60, sec >= 3600 ? (sec % 3600) / 60 : sec % 60); }
    y += kv_row(a, cr, x0, cw, y, "תיקייה", folder) + 8; y += kv_row(a, cr, x0, cw, y, "קבצים פגומים", bad) + 8;
    y += kv_row(a, cr, x0, cw, y, "משך", dd2[0] ? dd2 : "לא ידוע") + 12;
    const char *dest = NULL; char dbuf[700];
    for (int i = 0; i < a->tool_nlines; i++) { const char *l = a->tool_out + a->tool_line_off[i]; if ((dest = dest_rec(l, dbuf, sizeof dbuf))) break; }
    if (dest) y += dest_box(a, cr, x0, cw, y, dest) + 12;
    double xr = x0 + cw;
    xr -= tools_btn(a, cr, xr, fmin(y + 4, bottom - 38), "סיום", NULL, TB_PRIMARY, HIT_PRW_DONE) + 10;
    tools_btn(a, cr, xr, fmin(y + 4, bottom - 38), "הרץ שוב", NULL, TB_PLAIN, HIT_PRW_AGAIN);
}

/* ---- "continue the earlier run?" ------------------------------------------------------------------------------ */

static void prev_disk_name(const App *a, char *out, size_t n) {
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d);
    char dev[48]; cp(dev, sizeof dev, bare(a->prw.prev_arg)); dev[strcspn(dev, ":")] = 0;
    for (int i = 0; i < a->ntool_parts; i++) if (!strcmp(a->tool_parts[i].dev, dev)) { cp(out, n, a->tool_parts[i].label[0] ? a->tool_parts[i].label : dev); return; }
    for (int i = 0; i < nd; i++) if (!strcmp(bare(d[i].dev), dev)) { cp(out, n, d[i].label); return; }
    cp(out, n, dev);
}

static void step_resume(App *a, cairo_t *cr, double x0, double cw, double y, double bottom) {
    const Theme *t = a->theme; PrWiz *w = &a->prw;
    char nm[120], arg[160]; prev_disk_name(a, nm, sizeof nm); cp(arg, sizeof arg, w->prev_arg);
    char *f[6] = { arg, "", "", "", "", "" }; int k = 0;
    for (char *q = arg; *q && k < 5; q++) if (*q == ':') { *q = 0; f[++k] = q + 1; }
    int fm = 0; for (char *tok = strtok(f[3], "-"); tok; tok = strtok(NULL, "-")) for (int i = 0; i < PRW_FAMS; i++) if (!strcmp(tok, FAM_KEY[i])) fm |= 1 << i;
    double xr = x0 + cw - 16, iw = cw - 32 - 24 - 12;
    Text b = text_make(cr, FONT_SANS, 15, 600, "נמצא שחזור שלא הסתיים", (int)iw, DIR_RTL);
    double h = 12 + b.h + 20 + 12;
    Rect r = { x0, y, cw, h };
    draw_fill_rrect(cr, r, RADIUS_SM, t->indigo_soft); draw_border_rrect(cr, r, RADIUS_SM, t->indigo, 1);
    cairo_new_sub_path(cr); cairo_arc(cr, xr - 12, y + 12 + 13, 12, 0, 2 * M_PI); draw_set(cr, t->indigo); cairo_fill(cr);
    Text ex = text_make(cr, FONT_SANS, 14, 700, "i", 0, DIR_LTR); text_draw(cr, &ex, xr - 12 - ex.w / 2.0, y + 12 + 13 - ex.h / 2.0, t->on_ink); text_free(&ex);
    text_draw_r(cr, &b, xr - 24 - 12, y + 12, t->ink);
    { char fn[24], nf[48], nfl[64]; fmt_n(fn, sizeof fn, w->prev_files);
      snprintf(nf, sizeof nf, "%d משפחות", nfams(fm)); snprintf(nfl, sizeof nfl, "%s קבצים כבר ביעד", fn);
      const char *const parts[4] = { nm, !strcmp(f[2], "free") ? "שטח פנוי" : "כל המחיצה", nf, nfl };
      dot_row(a, cr, xr - 24 - 12, y + 12 + b.h + 1, parts, 4, 14, t->ink); }
    text_free(&b);
    y += h + 10;
    y += para(a, cr, x0, cw, y, 12, "photorec אינו ממשיך מהמקום שבו נעצר: ההמשך סורק שוב מההתחלה לאותה תיקייה, והקבצים שכבר נשמרו נשארים בה.", 0) + 14;
    double bx = x0 + cw;
    bx -= tools_btn(a, cr, bx, fmin(y, bottom - 38), "המשך באותה תיקייה", NULL, TB_PRIMARY, HIT_PRW_RESUME) + 10;
    tools_btn(a, cr, bx, fmin(y, bottom - 38), "התחל מחדש", NULL, TB_PLAIN, HIT_PRW_FRESH);
}

/* ---- the view ------------------------------------------------------------------------------------------------------ */

void prw_view(App *a, cairo_t *cr, double W, double H, double head_h) {
    PrWiz *w = &a->prw;
    if (w->step == PRW_RUN && !a->tool_running && a->tool_rc >= 0) w->step = PRW_RES;
    double x0, cw; tools_col(W, &x0, &cw, 0);
    int compact = g_compact = H < 700;
    double y = head_h + (compact ? 16 : 30), bottom = H - N_STATUS_H - (compact ? 10 : 16);
    char h1[200], sub[300], nm[120]; target_name(a, nm, sizeof nm);
    int cur = w->step == PRW_RESUME ? 0 : w->step, nsteps = w->step == PRW_RES ? 7 : 6;
    switch (w->step) {
    case PRW_FS: snprintf(h1, sizeof h1, w->part >= 0 ? "מה לחפש במחיצה %s?" : "מה לחפש ב%s?", nm); snprintf(sub, sizeof sub, "שתי שאלות. התשובה המסומנת מתאימה לרוב המקרים."); break;
    case PRW_TYPES: snprintf(h1, sizeof h1, "אילו קבצים לחפש?"); snprintf(sub, sizeof sub, "פחות סוגים = פחות קבצי זבל ומהר יותר. %d משפחות מסומנות.", nfams(w->fams)); break;
    case PRW_OPTS: snprintf(h1, sizeof h1, "אפשרויות"); snprintf(sub, sizeof sub, "ברירת המחדל מתאימה כמעט תמיד. אפשר לדלג."); break;
    case PRW_DEST: snprintf(h1, sizeof h1, "לאן לשמור?"); snprintf(sub, sizeof sub, "היעד נקבע לפי המחשב (הכרעת נדב 31/10), ואי אפשר לבחור אחר."); break;
    case PRW_RUN: snprintf(h1, sizeof h1, "משחזר מ-%s…", nm);
        if (w->prog_ok && w->prog_pass >= 0) snprintf(sub, sizeof sub, "מעבר %d · אפשר לעצור בכל רגע — מה שנמצא כבר נשמר.", w->prog_pass);
        else snprintf(sub, sizeof sub, "אפשר לעצור בכל רגע — מה שנמצא כבר נשמר.");
        break;
    case PRW_RES: {
        const char *cnt = out_value(a, "נספרו ביעד: "); int files = cnt ? atoi(cnt) : -1;
        char fn[24]; fmt_n(fn, sizeof fn, files);
        if (a->tool_rc == 0 && files >= 0) snprintf(h1, sizeof h1, "השחזור הסתיים — %s קבצים", fn);
        else if (a->tool_rc == 0) snprintf(h1, sizeof h1, "השחזור הסתיים — לא נספר");   /* #5575: no count line = -1 = "not known", never a number (step_res says the same) */
        else if (a->tool_rc == 1) snprintf(h1, sizeof h1, "השחזור הסתיים — לא נמצא אף קובץ");
        else if (a->tool_rc == 2) snprintf(h1, sizeof h1, "השחזור לא הושלם");
        else snprintf(h1, sizeof h1, "השחזור נכשל");
        snprintf(sub, sizeof sub, "קובץ נספר רק כשהוא נמצא ביעד."); break; }
    case PRW_RESUME: { char dn[120]; prev_disk_name(a, dn, sizeof dn);
        snprintf(h1, sizeof h1, "להמשיך את השחזור הקודם?"); snprintf(sub, sizeof sub, "שחזור מ-%s נקטע ב-%.2s/%.2s, בשעה %.2s:%.2s.", dn, w->prev_stamp + 8, w->prev_stamp + 5, w->prev_stamp + 11, w->prev_stamp + 13); break; }
    default: snprintf(h1, sizeof h1, "שחזור קבצים לפי חתימה"); snprintf(sub, sizeof sub, "מחלץ קבצים לפי התוכן שלהם — גם כשהמחיצה או מערכת הקבצים הרוסות. רק קורא מהדיסק."); break;
    }
    y = title_block(a, cr, x0, cw, y, h1, sub, cur, nsteps) + (compact ? 14 : 32);
    switch (w->step) {
    case PRW_FS: step_fs(a, cr, x0, cw, y, bottom); break;
    case PRW_TYPES: step_types(a, cr, x0, cw, y, bottom); break;
    case PRW_OPTS: step_opts(a, cr, x0, cw, y, bottom); break;
    case PRW_DEST: step_dest(a, cr, x0, cw, y, bottom); break;
    case PRW_RUN: step_run(a, cr, x0, cw, y, bottom); break;
    case PRW_RES: step_res(a, cr, x0, cw, y, bottom); break;
    case PRW_RESUME: step_resume(a, cr, x0, cw, y, bottom); break;
    default: step_src(a, cr, x0, cw, y, bottom); break;
    }
}

/* ---- entering, keys and clicks ---------------------------------------------------------------------------------------- */

static void defaults(App *a) {
    PrWiz *w = &a->prw;
    w->part = -1; w->fs_ext = 0; w->free_only = 0; w->fams = 0x7; w->opts = OPT_PARANOID;   /* mockup: images, Office, PDF; the check on */
    w->row = 0; w->kbd = 0; w->started_arg[0] = 0;
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d);
    w->disk = nd == 1 ? 0 : -1;
    (void)d;
}

void prw_open(App *a) {
    defaults(a);
    a->prw.step = a->prw.prev_ok ? PRW_RESUME : PRW_SRC;
}

/* entering step 2: the answers the disk implies are the marked ones (mockup: "התשובה המסומנת מתאימה לרוב המקרים") */
static void enter_fs(App *a) {
    PrWiz *w = &a->prw;
    const char *ft = w->part >= 0 && w->part < a->ntool_parts ? a->tool_parts[w->part].fstype : "";
    w->fs_ext = !strncmp(ft, "ext", 3);
    w->free_only = free_ok(a);
    w->row = w->free_only ? 2 : 3;
}

static int rows_in(const App *a) {
    switch (a->prw.step) {
    case PRW_SRC: { SrcRow r[MAX_DISKS + LC_MAX_DISKS + 1 + MAX_TOOL_PARTS]; return src_rows(a, r); }
    case PRW_FS: return 4;
    case PRW_TYPES: return PRW_FAMS;
    case PRW_OPTS: return 4;
    default: return 0;
    }
}

static void mark(App *a, int i) {   /* a row of the step is chosen (Space, or a click) */
    PrWiz *w = &a->prw;
    switch (w->step) {
    case PRW_SRC: {
        SrcRow r[MAX_DISKS + LC_MAX_DISKS + 1 + MAX_TOOL_PARTS]; int n = src_rows(a, r);
        if (i < 0 || i >= n) return;
        if (r[i].kind == ROW_DISK) { if (w->disk != r[i].idx) { w->disk = r[i].idx; w->part = -1; } }
        else if (r[i].kind == ROW_ALLDISK) w->part = -1;
        else w->part = r[i].idx;
        break; }
    case PRW_FS:
        if (i == 0 || i == 1) w->fs_ext = i == 0;
        else if (i == 2 && free_ok(a)) w->free_only = 1;
        else if (i == 3) w->free_only = 0;
        break;
    case PRW_TYPES: if (i >= 0 && i < PRW_FAMS) w->fams ^= 1 << i; break;
    case PRW_OPTS:   /* brute force includes the check: photorec's paranoid_bf is the stronger of the two */
        if (i == 0) { w->opts ^= OPT_PARANOID; if (!(w->opts & OPT_PARANOID)) w->opts &= ~OPT_BRUTE; }
        else if (i == 1) { w->opts ^= OPT_BRUTE; if (w->opts & OPT_BRUTE) w->opts |= OPT_PARANOID; }
        else if (i == 2) w->opts ^= OPT_KEEP;
        else if (i == 3) w->opts ^= OPT_LOWMEM;
        break;
    }
}

static int go_next(App *a) {
    PrWiz *w = &a->prw;
    switch (w->step) {
    case PRW_SRC: if (w->disk < 0) return TA_NONE; w->step = PRW_FS; enter_fs(a); break;
    case PRW_FS: w->step = PRW_TYPES; w->row = 0; break;
    case PRW_TYPES: if (!w->fams) return TA_NONE; w->step = PRW_OPTS; w->row = 0; break;
    case PRW_OPTS: w->step = PRW_DEST; w->row = 0; break;
    case PRW_DEST:
        if (!w->dest_ok) return TA_NONE;
        build_arg(a, "", w->started_arg, sizeof w->started_arg);
        return TA_WIZ_RUN;
    }
    return TA_NONE;
}

static int go_back(App *a) {   /* Esc: one step back; from the first step, out to the list */
    PrWiz *w = &a->prw;
    switch (w->step) {
    case PRW_SRC: case PRW_RESUME: return TA_BACK;
    case PRW_FS: w->step = PRW_SRC; w->row = 0; break;
    case PRW_TYPES: w->step = PRW_FS; w->row = 0; break;
    case PRW_OPTS: w->step = PRW_TYPES; w->row = 0; break;
    case PRW_DEST: w->step = PRW_OPTS; w->row = 0; break;
    case PRW_RUN: return TA_EXIT;                  /* the run goes on; its screen waits */
    case PRW_RES: return TA_BACK;
    }
    return TA_NONE;
}

static int resume_run(App *a) {
    PrWiz *w = &a->prw;
    char arg[160]; cp(arg, sizeof arg, w->prev_arg);
    char *c = strrchr(arg, ':'); if (c) *c = 0;       /* the old mode field out, "resume-<stamp>" in */
    snprintf(w->started_arg, sizeof w->started_arg, "%.150s:resume-%.39s", arg, w->prev_stamp);
    /* the run screen names what is read: the earlier choices, as far as the lists still have them */
    cp(arg, sizeof arg, w->prev_arg);
    char *f[6] = { arg, "", "", "", "", "" }; int k = 0;
    for (char *q = arg; *q && k < 5; q++) if (*q == ':') { *q = 0; f[++k] = q + 1; }
    w->part = -1; w->disk = -1;
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int nd = disks(a, d);
    for (int i = 0; i < a->ntool_parts; i++) if (!strcmp(a->tool_parts[i].dev, bare(f[0]))) { w->part = i; for (int j = 0; j < nd; j++) if (!strcmp(bare(d[j].dev), bare(a->tool_parts[i].disk))) w->disk = j; }
    if (w->part < 0) for (int j = 0; j < nd; j++) if (!strcmp(bare(d[j].dev), bare(f[0]))) w->disk = j;
    w->free_only = !strcmp(f[2], "free");
    return TA_WIZ_RUN;
}

int prw_click(App *a, int hit) {
    PrWiz *w = &a->prw; w->kbd = 0;
    if (hit >= HIT_PRW_ROW && hit < HIT_PRW_NEXT) { int i = hit - HIT_PRW_ROW; w->row = i; mark(a, i); return TA_NONE; }
    switch (hit) {
    case HIT_PRW_NEXT: return go_next(a);
    case HIT_PRW_BACK: return go_back(a);
    case HIT_PRW_STOP: return TA_WIZ_STOP;
    case HIT_PRW_ALL: w->fams = (1 << PRW_FAMS) - 1; break;
    case HIT_PRW_NONE: w->fams = 0; break;
    case HIT_PRW_RESUME: return resume_run(a);
    case HIT_PRW_FRESH: w->step = PRW_SRC; w->row = 0; break;
    case HIT_PRW_DONE: return TA_BACK;
    case HIT_PRW_AGAIN: w->step = PRW_SRC; w->row = 0; a->tool_rc = -1; break;
    }
    return TA_NONE;
}

int prw_key(App *a, int key, int ch) {
    PrWiz *w = &a->prw; w->kbd = 1;
    if (key == KEYSYM_ESC) return go_back(a);
    int n = rows_in(a);
    if (w->step == PRW_RESUME) return key == KEYSYM_ENTER ? resume_run(a) : TA_NONE;
    if (w->step == PRW_RES) return key == KEYSYM_ENTER ? TA_BACK : TA_NONE;
    if (w->step == PRW_RUN) return TA_NONE;
    if (key == KEYSYM_ENTER) return go_next(a);
    if (w->step == PRW_TYPES) {   /* the grid: five a row... three, the first at the right */
        if (key == KEYSYM_LEFT && w->row % 3 < 2 && w->row + 1 < n) w->row++;
        else if (key == KEYSYM_RIGHT && w->row % 3 > 0) w->row--;
        else if (key == KEYSYM_DOWN && w->row + 3 < n) w->row += 3;
        else if (key == KEYSYM_UP && w->row >= 3) w->row -= 3;
    } else if (key == KEYSYM_DOWN && w->row + 1 < n) w->row++;
    else if (key == KEYSYM_UP && w->row > 0) w->row--;
    if (ch == ' ') mark(a, w->row);
    return TA_NONE;
}

const char *prw_status_keys(const App *a) {
    switch (a->prw.step) {
    case PRW_RUN: return "Esc / F3  יציאה מהארגז — השחזור ממשיך לרוץ";
    case PRW_RES: return "Esc / Enter  חזרה לכלים    F3  יציאה";
    case PRW_RESUME: return "Esc  חזרה    Enter  המשך    F3  יציאה";
    default: return "Esc  חזרה    ↑ ↓  מעבר    רווח  סימון    Enter  המשך    F3  יציאה";
    }
}

/* --png: the mockup's own sample (a 500 GB disk, an NTFS "Windows", the run it shows) */
void prw_sample(App *a, int step) {
    PrWiz *w = &a->prw;
    memset(w, 0, sizeof *w);
    defaults(a); w->disk = 0; w->part = 2; w->fs_ext = 0; w->free_only = 1; w->row = 0;
    w->dest_ok = 1; cp(w->dest_where, sizeof w->dest_where, "בדיסק-און-קי שהמחשב עלה ממנו");
    cp(w->dest_path, sizeof w->dest_path, "ImageSrv-USB/recovered/photorec/2026-11-23_091200/"); cp(w->dest_free, sizeof w->dest_free, "41 GB");
    w->step = step;
    if (step == PRW_RUN) {
        a->tool_running = 1; a->tool_spin = 1.2;
        w->prog_ok = 1; w->prog_pass = 1; w->prog_files = 1663; w->prog_ntypes = 5;
        static const char *const ty[5] = { "jpg", "docx", "pdf", "xlsx", "png" }; static const int ct[5] = { 1204, 87, 41, 19, 312 };
        for (int i = 0; i < 5; i++) { cp(w->prog_type[i], sizeof w->prog_type[i], ty[i]); w->prog_count[i] = ct[i]; }
    }
    if (step == PRW_RES) {
        a->tool_running = 0; a->tool_rc = 0;
        tool_output_set(a, "יעד השמירה: בדיסק-און-קי שהמחשב עלה ממנו · ImageSrv-USB/recovered/photorec/2026-11-23_091200/out · פנוי: 41 GB\n"
                           "photorec סיים את החיפוש; היומן שלו: photorec.log\n\nנספרו ביעד: 1702 קבצים, 3118000 KB (out).\n"
                           "לפי סוג: jpg 1231 · png 318 · docx 89 · pdf 41 · xlsx 23\nמשך: 3960 שניות\n");
    }
    if (step == PRW_RESUME) {
        w->prev_ok = 1; w->prev_files = 1663; cp(w->prev_stamp, sizeof w->prev_stamp, "2026-11-22_091200");
        cp(w->prev_arg, sizeof w->prev_arg, "/dev/sda3:other:free:img-office-pdf:paranoid:new");
    }
}
