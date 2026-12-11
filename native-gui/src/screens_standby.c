/* #1304 (Nadav 12/10): the cloner's standby screen -- mockup A "חזית המארז",
 * docs/design/native/standby-a/ (standby-a.html + the four PNGs). One status
 * line on top, then the drawer cage as it stands in the machine (drawer 1 at
 * the top), and IP / MAC / hello in the status bar. No background art.
 *
 * Every value comes from the state file (clonergui.sh): cdisk= (port, model,
 * size, SMART verdict, the server's failure cause), cslot_name= (#704) and
 * hello_age= / hello_rc= (guistate.sh gui_hello_state). What the agent does
 * not send is not drawn -- see the README section of this screen. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "lcui.h"   /* #2030: card_used_text */
#include "screens_rounds.h"
#include "he_time.h"
#include "smarttbl.h"   /* #1859: the table of every SMART attribute, a drawer */

#define SB_CAGE_W   980.0   /* .A .st / .cage / .note width */
#define SB_BAY_H    132.0   /* .A .bay height */
#define SB_BAY_MIN  76.0    /* a fourth drawer and up shrink the bays to fit, not past this */
#define SB_BAY_GAP  10.0
#define SB_NUM_W    110.0   /* .A .num */
#define SB_GRIP_W   56.0    /* .A .grip */
#define SB_FRESH_S  120     /* a 200 older than this is not "connected" (the menu pill's rule) */

int standby_conn(const State *s) {
    if (s->carrier == 0) return STANDBY_OFF;               /* #4649: the cable is out and the agent knows it now -- no waiting for a hello */
    if (s->hello_age < 0) return STANDBY_UNKNOWN;          /* no hello has finished yet */
    if (s->hello_rc == 200 && s->hello_age <= SB_FRESH_S) return STANDBY_OK;
    return STANDBY_OFF;                                     /* no answer, an error, or a stale 200 */
}

/* Market size, as on the disk's label: 500107862016 -> "500 GB". */
void disk_size(unsigned long long b, char *out, size_t n) {
    double v = (double)b;
    if (v >= 999.5e9) snprintf(out, n, "%.3g TB", v / 1e12);
    else              snprintf(out, n, "%.3g GB", v / 1e9);
}

static void ago(int s, char *out, size_t n) { he_ago(s, out, n); }   /* #1503: "לפני שנייה", not "1 שניות" */

/* The wall-clock time <age> seconds ago; --png counts back from the header's 12:45. */
void clock_ago(const App *a, int age, char *out, size_t n) {
    if (a->fixed_clock) {
        int t = ((12 * 3600 + 45 * 60 - age) % 86400 + 86400) % 86400;
        snprintf(out, n, "%02d:%02d", t / 3600, t / 60 % 60);
        return;
    }
    time_t then = time(NULL) - age; struct tm tmv;
#ifdef _WIN32
    if (localtime_s(&tmv, &then) == 0) { strftime(out, n, "%H:%M", &tmv); return; }
#else
    if (localtime_r(&then, &tmv)) { strftime(out, n, "%H:%M", &tmv); return; }
#endif
    snprintf(out, n, "--:--");
}

/* .led: a dot with a 4px ring in the soft tone; ring 0 = the idle dot. */
void sb_led(cairo_t *cr, double cx, double cy, double d, Rgb c, Rgb soft, int ring, double alpha) {
    if (ring) { cairo_arc(cr, cx, cy, d / 2 + 4, 0, 2 * M_PI); draw_set_a(cr, soft, alpha); cairo_fill(cr); }
    cairo_arc(cr, cx, cy, d / 2, 0, 2 * M_PI); draw_set_a(cr, c, alpha); cairo_fill(cr);
}

/* "השרת לא עונה": a red X where the green dot stood. */
static void sb_x(cairo_t *cr, double cx, double cy, Rgb c, Rgb soft) {
    cairo_arc(cr, cx, cy, 12, 0, 2 * M_PI); draw_set(cr, soft); cairo_fill(cr);
    cairo_set_line_width(cr, 2.6); cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND);
    cairo_move_to(cr, cx - 5, cy - 5); cairo_line_to(cr, cx + 5, cy + 5);
    cairo_move_to(cr, cx + 5, cy - 5); cairo_line_to(cr, cx - 5, cy + 5);
    draw_set(cr, c); cairo_stroke(cr);
}

/* #2848: yellow (--clr-yellow) is a fill and a LED; text in it is --clr-yellow-fg (4.5:1 on its soft) */
static Rgb ink_of(const Theme *t, Rgb c) {
    return c.r == t->yellow.r && c.g == t->yellow.g && c.b == t->yellow.b ? t->yellow_fg : c;
}

static Rgb soft_of(const Theme *t, int lvl) {
    return lvl == 2 ? t->danger_soft : lvl == 1 ? t->warning_soft : t->success_soft;
}

/* What the chip says, by the #1580 rule (smart_level, Nadav 17/10): fail red
 * (written only after the red button; no answer skips), failed_last and an old
 * agent's warn orange -- a question comes before writing -- the rest green. */
static const char *chip_he(const char *smart) {
    if (!strcmp(smart, "passed")) return RLM "SMART תקין";   /* RLM: a Latin-first label stays RTL */
    if (!strcmp(smart, "failed_last")) return "נכשל בשיכפול הקודם";
    if (!strcmp(smart, "fail")) return "SMART תקול";
    if (smart_level(smart) == 1) return "SMART חצי תקין";   /* #2848 (Nadav 11/11): the console's word too */
    return RLM "SMART לא נבדק";
}

/* #1858: a disk marked "נצפה F1" (by serial) is red and says what it is -- not "SMART תקול". Marked = the date was
 * sent, or the agent painted it with its own reason. */
static int f1_marked(const IdleDisk *d) {
    return d->f1_date[0] || !strcmp(d->cause, "f1_observed");
}
static const char *chip_of(const IdleDisk *d) {
    return f1_marked(d) ? "נצפה F1" : chip_he(d->smart);
}
const char *standby_chip_he(const char *smart) { return chip_he(smart); }   /* #1859: the table drawer's head says it the same way */

/* The line under the drawer's name: why the chip is not green. fail is only
 * ever health_failed (smart.sh smart_classify); failed_last carries the
 * server's cause (#874, the console's FAILURE_CAUSE_HE words). */
static const char *reason_he(const IdleDisk *d) {
    /* #1366: fail is what stops an HP BIOS on "press F1"; #1580 (17/10): red */
    if (!strcmp(d->smart, "fail"))
        return !strcmp(d->cause, "readonly") || !strcmp(d->cause, "f1_observed") ? smart_reason_text(d->cause)   /* #1742; #1858 */
             : !strcmp(d->cause, "media_readonly") ? smart_reason_text(d->cause)   /* #1921: NVMe */
             : !strcmp(d->cause, "health_unread") ? smart_reason_text(d->cause)   /* #2078: SMART not read -- not "health failed" */
             /* a red 197/198 (since #1921 the agent says them orange; a record can still carry red): said in words, not as the F1 */
             : !strcmp(d->cause, "pending_sectors") || !strcmp(d->cause, "uncorrectable") ? smart_reason_text(d->cause)
             : "ה-BIOS יעצור ב-F1 — SMART: בדיקת הבריאות נכשלה";
    if (!strcmp(d->smart, "warn") && d->cause[0]) return smart_reason_text(d->cause);   /* #1859: why orange */
    if (!strcmp(d->smart, "failed_last"))
        return !strcmp(d->cause, "cable") ? "סיבה: כבל/חריץ" : !strcmp(d->cause, "disk") ? "סיבה: הדיסק"
             : !strcmp(d->cause, "readonly") ? "סיבה: הדיסק במצב קריאה בלבד" : smart_reason_text("unclassified");   /* #1742; #4654: with the next step */
    return NULL;
}

/* .pill: 24px, fully round, 12/600, a 7px dot at the start (the right). Right edge in, width out. */
/* #5225: sb_bay_pill_h -- the same tag with its height given: a squeezed row (640x480, 3 drawers) cannot hold 24px
 * inside a 3px frame. h = 0 is the regular size. */
double sb_bay_pill_h(cairo_t *cr, double right, double cy, const char *label, Rgb fg, Rgb bg, int emphasis, double h_in) {
    Text v = text_make(cr, FONT_SANS, emphasis ? 13 : h_in && h_in < 24 ? 11 : 12, 600, label, 0, DIR_RTL);
    double pad = emphasis ? 12 : h_in && h_in < 24 ? 8 : 10, dot = emphasis ? 8 : h_in && h_in < 24 ? 6 : 7, h = h_in > 0 ? h_in : emphasis ? 28 : 24;
    double w = pad + dot + 6 + v.w + pad;
    Rect r = { right - w, cy - h / 2, w, h };
    draw_fill_rrect(cr, r, h / 2, bg);
    cairo_arc(cr, right - pad - dot / 2, cy, dot / 2, 0, 2 * M_PI); draw_set(cr, fg); cairo_fill(cr);
    text_draw_r(cr, &v, right - pad - dot - 6, cy - v.h / 2.0, fg);
    text_free(&v); return w;
}

double sb_bay_pill(cairo_t *cr, double right, double cy, const char *label, Rgb fg, Rgb bg, int emphasis) {
    return sb_bay_pill_h(cr, right, cy, label, fg, bg, emphasis, 0);
}

double sb_pill(cairo_t *cr, double right, double cy, const char *label, Rgb fg, Rgb bg) {
    return sb_bay_pill(cr, right, cy, label, fg, bg, 0);
}

/* #1857 (mockup 04) .setname: the disk's set and sticker beside the drawer's name -- 12/600, a 4px
 * round box in the action tint, 6px inside. Right edge in, width out. Display only. */
static double sb_set_chip(cairo_t *cr, const Theme *t, double right, double cy, const char *label) {
    Text v = text_make(cr, FONT_SANS, 12, 600, label, 0, DIR_RTL);
    double w = v.w + 12, h = v.h + 2;
    draw_fill_rrect(cr, (Rect){ right - w, cy - h / 2, w, h }, 4, t->indigo_soft);
    text_draw_r(cr, &v, right - 6, cy - v.h / 2.0, t->action_fg);
    text_free(&v); return w;
}

/* The empty slot: repeating-linear-gradient(135deg, slot 0 10px, sunken 10px 20px). */
void sb_hatch(cairo_t *cr, const Theme *t, Rect r) {
    int dark = t == &THEME_DARK;
    cairo_save(cr);
    cairo_rectangle(cr, r.x, r.y, r.w, r.h); cairo_clip(cr);
    draw_set(cr, t->art_bg); cairo_paint(cr);
    double d = 20 / sqrt(2.0);
    cairo_pattern_t *p = cairo_pattern_create_linear(r.x, r.y, r.x + d, r.y + d);
    Rgb s = dark ? (Rgb){ 0, 0, 0 } : t->art_a;
    double a = dark ? .18 : .35;
    cairo_pattern_add_color_stop_rgba(p, 0, s.r, s.g, s.b, a);
    cairo_pattern_add_color_stop_rgba(p, .5, s.r, s.g, s.b, a);
    cairo_pattern_add_color_stop_rgba(p, .5, s.r, s.g, s.b, 0);
    cairo_pattern_add_color_stop_rgba(p, 1, s.r, s.g, s.b, 0);
    cairo_pattern_set_extend(p, CAIRO_EXTEND_REPEAT);
    cairo_set_source(cr, p); cairo_paint(cr);
    cairo_pattern_destroy(p);
    cairo_restore(cr);
}

/* #2848 (Nadav 11/11): a SATA problem (link_reset / drawer_gone) -- red, not a target, still a source.
 * #3591: the link SPEED (1.5 / 3.0 / 6.0) is the sub line, never a colour. */
static int sata_red(const IdleDisk *d) {   /* #3666: the delivered verdict's reason (diskrule.sh) -- the hw words are not read here */
    return d && d->rule.set && d->rule.color == DR_RED && !strcmp(d->rule.reason, "sata_issue");
}

/* #2848: the one rule on a drawer of the standby screen -- #3666: the verdict the agent delivered (cdisk_rule=, diskrule.sh applies the
 * one table to the facts it holds, #3268's waiting-screen write check among them), not worked out here. None = not checked. */
static DiskRule sb_rule(const IdleDisk *d) {
    return d->rule.set ? d->rule : disk_rule_none();
}

/* #2050: how loud a drawer is -- 2 red, 1 yellow or orange, 0 plain (the colour: sb_rule). #2848: red = SMART
 * failed or a SATA problem; yellow = failed the last clone / a cut write; orange = SMART half-good; the rest of
 * the hardware note (USB 2.0, an ICRC) is words only. */
static int sb_accent(const IdleDisk *d) {
    if (!d) return 0;
    int c = sb_rule(d).color;
    return c == DR_RED ? 2 : c == DR_YELLOW || c == DR_ORANGE ? 1 : 0;
}

/* #3738: the face has two blocks -- the name block at the start (name, sub, the reason), the size / model / "תפוס עכשיו" block at the end --
 * and the tag between them. The name block's lines used to be laid out unbounded, so a long reason (the write check's "בגל הקודם כתב
 * 48MB/s לאורך כל הגל (18/11)...") ran on past the tag into the end block and over its lines. These measure what the end block and the tag
 * take, so the name block gets the rest, wrapped inside it. Measured (text_measure), never laid out: the screen's words are not doubled. */
static double sb_end_block_w(cairo_t *cr, const State *s, const IdleDisk *d) {
    char size[32], ub[96]; int w, h, m = 0;
    disk_size(d->size, size, sizeof size);
    text_measure(cr, FONT_MONO, 22, 600, size, DIR_LTR, &w, &h); m = w;
    if (d->model[0]) text_measure(cr, FONT_MONO, 13, 400, d->model, DIR_LTR, &w, &h); else text_measure(cr, FONT_SANS, 13, 400, "דגם לא דווח", DIR_RTL, &w, &h);
    if (w > m) m = w;
    const CUsed *cu = cused_for_dev(s, d->dev);
    card_used_text(USED_NOW, cu ? cu->used : -1, ub, sizeof ub);
    text_measure(cr, FONT_SANS, 12, 400, ub, DIR_RTL, &w, &h);
    return w > m ? w : m;
}
static double sb_pill_w(cairo_t *cr, const char *label) {   /* sb_bay_pill's own width: 10 + 7 + 6 + the label + 10 */
    int w, h; text_measure(cr, FONT_SANS, 12, 600, label, DIR_RTL, &w, &h);
    return 33 + w;
}

static void sb_bay(App *a, cairo_t *cr, Rect b, int bay,
                   const IdleDisk *d, const COptical *o) {
    const Theme *t = a->theme; const State *s = &a->st;
    int unmapped = bay == 0;
    int lvl = d ? smart_level(d->smart) : 0;
    Rgb col = d ? smart_color(t, d->smart) : t->led_idle;
    int slow = d && !lvl && d->hw[0];   /* #432/#1921: the drawer's note, below a SMART warning (#2846: no absolute CRC) */
    int sred = sata_red(d) && lvl < 2;   /* #2848: the SATA problem is the red's reason, over a SMART half-good */
    int inc = d && !lvl && !strcmp(d->mark, "incomplete");      /* #1798: a cut write -- orange, not usable */
    int acc = sb_accent(d), yel = d && sb_rule(d).color == DR_YELLOW;   /* #2848: yellow -- not SMART's orange */
    Rgb acol = acc == 2 ? t->danger : yel ? t->yellow : lvl ? col : t->warn;   /* #2848: red also for a SATA problem */
    Rgb line = t == &THEME_DARK ? t->art_line : t->art_c;   /* --mark-line: #9AADB8 / #4A5D6B */
    double cy = b.y + b.h / 2;

    cairo_save(cr);
    draw_rrect_path(cr, b, 4); cairo_clip(cr);
    draw_set(cr, acc ? (acc == 2 ? t->danger_soft : yel ? t->yellow_soft : t->warning_soft) : d || o ? t->surface : t->porcelain); cairo_paint(cr);
    Rect face = { b.x + SB_GRIP_W + 1, b.y, b.w - SB_GRIP_W - SB_NUM_W - 2, b.h };
    if (!d && !o) sb_hatch(cr, t, face);
    cairo_rectangle(cr, b.x + b.w - SB_NUM_W, b.y, 1, b.h);   /* .num border-inline-end */
    cairo_rectangle(cr, b.x + SB_GRIP_W, b.y, 1, b.h);        /* .grip border-inline-start */
    if (!acc) { draw_set(cr, t->hair); cairo_fill(cr); } else cairo_new_path(cr);
    cairo_restore(cr);
    draw_border_rrect(cr, b, 4, acc ? acol : t->hair, acc ? 3 : 1);

    /* .num: the drawer's number, big, and "מגירה" */
    char num[16]; if (unmapped) snprintf(num, sizeof num, "%s", "—"); else snprintf(num, sizeof num, "%d", bay);
    Text nb = text_make(cr, FONT_MONO, 44, 600, num, 0, DIR_LTR);
    Text nl = text_make(cr, FONT_SANS, 11, 400, unmapped ? "לא ממופה" : "מגירה", 0, DIR_RTL);
    double nh = 44 + 6 + nl.h, ny = cy - nh / 2, nr = b.x + b.w - 20;
    text_draw_r(cr, &nb, nr, ny + (44 - nb.h) / 2.0, acc == 2 ? t->danger_fg : yel ? t->yellow_fg : acc ? t->warning_ink : t->ink);
    text_draw_r(cr, &nl, nr, ny + 50, t->muted);
    text_free(&nb); text_free(&nl);

    /* .grip: the drawer's LED and the two handle lines */
    double gx = b.x + SB_GRIP_W / 2, gy = cy - 20;
    int green = d && (!strcmp(d->smart, "passed") || !strcmp(d->smart, "ok"));   /* #2897: only a SMART read ok is green */
    sb_led(cr, gx, gy + 5, 10, acc ? acol : d ? col : t->led_idle, yel ? t->yellow_soft : acc || green ? soft_of(t, acc) : t->hover, d != NULL, 1);   /* #2050: the LED says the frame's colour */
    for (int i = 0; i < 2; i++) {
        draw_fill_rrect(cr, (Rect){ gx - 11, gy + 22 + i * 15, 22, 3 }, 1.5, line);
    }

    /* .face, from the right: the name block, the SMART chip; the size and
     * model (or "ריק") at the left end */
    double fr = face.x + face.w - 26, fl = face.x + 26;
    char name[SLOT_NAME_MAX + 16], sub[SLOT_NAME_MAX + 48];
    char lk[48] = "", slow_why[320] = "", conn[64];   /* #432: the link on the sub line, the slow reason (#2848: + the hw note) */
    if (unmapped && d) {
        const char *slot_name = d->port >= 1 && d->port <= MAX_DRAWERS ? s->cslot_names[d->port - 1] : "";
        unmapped_label(slot_name, d->conn, d->port, "", name, sizeof name);   /* #2030: never the device name */
        if (d->link[0]) snprintf(sub, sizeof sub, "%s Gb/s", d->link); else sub[0] = 0;
    } else if (unmapped && o) {
        snprintf(name, sizeof name, "%s", "כונן CD/DVD");
        conn_text(o->conn, 0, "", sub, sizeof sub);
    } else {
        cloner_bay_conn(s, bay, conn, sizeof conn);
        if (d && d->link[0]) snprintf(lk, sizeof lk, "%s Gb/s", d->link);
        else if (d) snprintf(lk, sizeof lk, "קישור לא ידוע");
        int named = s->ncbays > 0 ? s->cbays[bay - 1].name[0] != 0 : s->cslot_names[bay - 1][0] != 0;
        if (o) {
            snprintf(name, sizeof name, "%s", "כונן CD/DVD");
            if (named) snprintf(sub, sizeof sub, "דיסק %d · %s", bay, conn); else snprintf(sub, sizeof sub, "%s", conn);
        }
        else if (named) {   /* the operator's own name for the drawer (#704) */
            cloner_slot_label(s, bay, name, sizeof name);
            snprintf(sub, sizeof sub, "דיסק %d · %s%s%s", bay, conn, lk[0] ? " · " : "", lk);
        } else {   /* #2980 (mockup-gui-unified-1112, decision 3): "דיסק N", as the round's row -- not the connection */
            cloner_slot_label(s, bay, name, sizeof name); snprintf(sub, sizeof sub, "%s", lk);
        }
    }
    char cable_why[160];
    const char *why = d ? reason_he(d) : NULL;
    if (d && !strcmp(d->smart, "failed_last") && !strcmp(d->cause, "cable")) { char nm[SLOT_NAME_MAX + 16]; if (unmapped) mapped_disk_name(d->port >= 1 && d->port <= MAX_DRAWERS ? s->cslot_names[d->port - 1] : "", 0, nm, sizeof nm); else cloner_slot_label(s, bay, nm, sizeof nm); cable_he(nm, cable_why, sizeof cable_why); why = cable_why; }   /* #3008: the connection's, by the operator's name */
    Rgb why_c = ink_of(t, col);
    /* #1858 (mockup 07/11): "נצפה F1 בהדלקה (24/10) · סומן בקונסולה", and under it what the disk's own SMART says */
    char f1_why[160] = "", f1_sub[96] = "";
    if (d && f1_marked(d)) {
        if (d->f1_date[0]) snprintf(f1_why, sizeof f1_why, "נצפה F1 בהדלקה (\xE2\x81\xA6%.2s/%.2s\xE2\x81\xA9) · %s", d->f1_date + 8, d->f1_date + 5,
                                    !strcmp(d->f1_src, "auto") ? "סומן אוטומטית" : "סומן בקונסולה");
        else snprintf(f1_why, sizeof f1_why, "נצפה F1 בהדלקה");
        const char *sm = d->f1_smart;
        snprintf(f1_sub, sizeof f1_sub, "%s", !strcmp(sm, "passed") ? "SMART של הדיסק תקין" : !strcmp(sm, "warn") ? "SMART של הדיסק: חצי תקין"
                 : !strcmp(sm, "fail") ? "גם ה-SMART של הדיסק אדום" : !strcmp(sm, "unchecked") ? "SMART של הדיסק לא נבדק" : "");
        why = f1_why;
    }
    if (sred && !f1_why[0]) {   /* #2848: red -- why, and that it is not written to */
        snprintf(slow_why, sizeof slow_why, "%s — לא כותבים על הדיסק הזה", d->hw[0] ? d->hw : "בעיית SATA במגירה");
        why = slow_why; why_c = t->danger;
    }
    /* #3268: the waiting-screen write check, said before the round: slow = red with the numbers; failed/unchecked = said, never green; checking = grey, "בודק מהירות…" (#3268, 18/11: the sustained write, 10-30 s a disk) */
    static char wc_why[400];   /* #3788: IdleDisk.wtext (320) + the longest words around it, never cut by this snprintf */
    if (d && !f1_why[0] && !sred && d->wstate[0] && strcmp(d->wstate, "ok") && (!why || !strcmp(d->wstate, "slow"))) {
        if (!strcmp(d->wstate, "checking")) {   /* 18/11: the server's memory of the serial is a line beside it (never red: the brain decides on the check now) */
            if (d->wtext[0]) { snprintf(wc_why, sizeof wc_why, "בודק מהירות… — %s", d->wtext); why = wc_why; } else why = "בודק מהירות…";
            why_c = t->muted;
        }
        else if (!strcmp(d->wstate, "history")) { snprintf(wc_why, sizeof wc_why, "%s", d->wtext); why = wc_why; why_c = t->muted; }   /* fell behind in a past wave, passes now: information, no colour */
        else if (!strcmp(d->wstate, "slow")) { snprintf(wc_why, sizeof wc_why, "%s — לא כותבים על הדיסק הזה", d->wtext); why = wc_why; why_c = t->danger; }
        else { snprintf(wc_why, sizeof wc_why, "%s%s", !strcmp(d->wstate, "failed") ? "" : "לא נבדק: ", d->wtext); why = wc_why; why_c = !strcmp(d->wstate, "failed") ? t->danger : t->muted; }
    }
    if (!why && inc && d->rule.color == DR_YELLOW && d->rule.he[0]) { why = d->rule.he; why_c = t->yellow_fg; }   /* #1798; #2848: yellow -- a target, never a source; #3666: the table's own sentence, as delivered */
    if (!why && slow) { why = d->hw; why_c = t->muted; }   /* #1921: USB 2.0, an ICRC -- a note, not a colour (#2848) */
    /* #1798: a mark that could not be read is "not checked" -- said, never drawn as clean */
    if (!why && d && !strcmp(d->mark, "unchecked")) { why = "לא נבדק אם הכתיבה האחרונה הושלמה"; why_c = t->muted; }
    /* #3738: the room the name block has -- from the start edge of the face to the tag (and the end block beyond it) */
    const char *pill_label = !d ? "" : lvl == 2 ? chip_of(d) : sred ? "בעיית SATA" : lvl ? chip_of(d) : inc ? "כתיבה לא הושלמה" : slow ? "אזהרה" : chip_of(d);   /* #2848: the red's reason */
    int avail = (int)fmax(120, (fr - fl) - (d && !o ? sb_end_block_w(cr, s, d) + 16 + 22 + sb_pill_w(cr, pill_label) : 0));
    Text tn = text_make(cr, FONT_SANS, 18, 600, name, avail, DIR_RTL);
    Text ts = sub[0] ? text_make(cr, FONT_SANS, 12, 400, sub, avail, DIR_RTL) : (Text){ NULL, 0, 0 };
    Text tw = why ? lc_reason_text(cr, 12, 400, why, avail) : (Text){ NULL, 0, 0 };
    Text tw2 = f1_sub[0] ? text_make(cr, FONT_SANS, 12, 400, f1_sub, avail, DIR_RTL) : (Text){ NULL, 0, 0 };   /* #1858 */
    if (tw.layout) {   /* the reason is wrapped; only if even the whole row cannot hold its lines does it end in "…" (a crowded cage: 640x480) */
        int lines = pango_layout_get_line_count(tw.layout), lh = lines > 0 ? tw.h / lines : tw.h;
        double room = b.h - 12 - (tn.h + (ts.layout ? 3 + ts.h : 0) + (tw2.layout ? 3 + tw2.h : 0)) - 3;
        int fit = lh > 0 ? (int)floor(room / (lh + 3)) : lines;
        if (fit < 1) fit = 1;
        if (lines > fit) {
            pango_layout_set_ellipsize(tw.layout, PANGO_ELLIPSIZE_END); pango_layout_set_height(tw.layout, -fit);
            pango_layout_get_pixel_size(tw.layout, &tw.w, &tw.h);
        }
    }
    /* #1859 (mockup 1859-smart-table): "כל מאפייני ה-SMART (N) ›" and S -- a click on the drawer opens the table. Only where
     * the agent wrote one, and only where the line fits: four drawers at 4:3 keep their size and the click */
    const SmHead *sh = d ? smt_head(s, d->dev) : NULL;
    if (sh && sh->total <= 0) sh = NULL;   /* #2903: "(0)" was a link to an empty table; the disk reported no attributes -- no link */
    Text ta = sh ? smt_aff_make(cr, sh) : (Text){ NULL, 0, 0 };
    double bh0 = tn.h + (ts.layout ? 3 + ts.h : 0) + (why ? 3 + tw.h : 0) + (tw2.layout ? 3 + tw2.h : 0);
    if (ta.layout && b.h < bh0 + 3 + ta.h + 28) { text_free(&ta); ta = (Text){ NULL, 0, 0 }; }
    double bh = bh0 + (ta.layout ? 3 + ta.h : 0), by = cy - bh / 2;
    double name_cy = by + tn.h / 2, chip_w = 0;
    text_draw_r(cr, &tn, fr, by, t->ink); by += tn.h + 3;
    const char *set_label = d ? disk_label_for_dev(s, d->dev) : "";   /* #1857: "קוריאים · xx-7"; "" = no set, the card as it was */
    if (set_label[0]) chip_w = 8 + sb_set_chip(cr, t, fr - tn.w - 8, name_cy, set_label);
    if (ts.layout) { text_draw_r(cr, &ts, fr, by, t->muted); by += ts.h + 3; }
    if (why) { text_draw_r(cr, &tw, fr, by, why_c); by += tw.h + 3; }
    if (tw2.layout) { text_draw_r(cr, &tw2, fr, by, t->muted); by += tw2.h + 3; }
    if (ta.layout) smt_aff_draw(a, cr, &ta, fr, by);
    if (sh && d >= s->idisks && d < s->idisks + s->nidisks) hit_add(a, b, HIT_SMT_BASE + (int)(d - s->idisks));   /* the whole drawer opens it */
    double names_w = fmax(fmax(tn.w + chip_w, fmax(ts.w, fmax(tw.w, tw2.w))), ta.layout ? smt_aff_width(&ta) : 0);
    text_free(&tn); text_free(&ts); if (why) text_free(&tw); if (tw2.layout) text_free(&tw2); if (ta.layout) text_free(&ta);

    if (o) {
        Text md = o->model[0] ? text_make(cr, FONT_MONO, 13, 400, o->model, 0, DIR_LTR)
                              : (Text){ NULL, 0, 0 };
        Text no = text_make(cr, FONT_SANS, 13, 400, "לא יעד לשיכפול", 0, DIR_RTL);
        double oh = (md.layout ? md.h + 2 : 0) + no.h, oy = cy - oh / 2;
        if (md.layout) { text_draw(cr, &md, fl, oy, t->muted); oy += md.h + 2; text_free(&md); }
        text_draw(cr, &no, fl, oy, t->muted); text_free(&no);
        return;
    }
    if (!d) {
        Text e = text_make(cr, FONT_SANS, 15, 400, "ריק — אפשר להכניס דיסק", 0, DIR_RTL);
        text_draw(cr, &e, fl, cy - e.h / 2.0, t->muted); text_free(&e);
        return;
    }
    sb_bay_pill(cr, fr - names_w - 22, cy, pill_label,
                acc ? (yel ? t->yellow_on : t->on_ink) : green || lvl ? col : t->muted, acc ? acol : green || lvl ? soft_of(t, lvl) : t->hover, 0);   /* #2897 */   /* #2848: dark text on yellow */
    /* #3270 (Nadav 14/11): the tag is "SMART תקין"'s size (24px, 12/600) on every drawer -- the frame's colour is the emphasis, not a bigger pill */
    char size[32]; disk_size(d->size, size, sizeof size);
    Text sz = text_make(cr, FONT_MONO, 22, 600, size, 0, DIR_LTR);
    Text md = d->model[0] ? text_make(cr, FONT_MONO, 13, 400, d->model, 0, DIR_LTR)
                          : text_make(cr, FONT_SANS, 13, 400, "דגם לא דווח", 0, DIR_RTL);
    /* #2030: what is on it now -- what the next round will erase. "לא נמדד" when diskused.sh has no number */
    const CUsed *cu = cused_for_dev(s, d->dev); char ub[96];
    card_used_text(USED_NOW, cu ? cu->used : -1, ub, sizeof ub);
    Text ud = text_make(cr, FONT_SANS, 12, 400, ub, 0, DIR_RTL);
    double mh = sz.h + 2 + md.h + 3 + ud.h, my = cy - mh / 2;
    text_draw(cr, &sz, fl, my, t->ink);
    text_draw(cr, &md, fl, my + sz.h + 2, t->muted);
    text_draw(cr, &ud, fl, my + sz.h + 2 + md.h + 3, t->muted);
    text_free(&sz); text_free(&md); text_free(&ud);
}

/* #2080 (mockup 06 section 2, Nadav 25/10): .alert.warn under the status line -- the connections moved since the
 * last power-on -- with "זה מכוון" at its end: whoever stands at the machine says it was on purpose (fw-accept).
 * Draws it and returns its height; 0 = no warning. */
static double sb_fw_banner(App *a, cairo_t *cr, double x0, double y, double cw) {
    const Theme *t = a->theme; const State *s = &a->st;
    if (s->fw_warn_count <= 0 || !s->fw_warn[0]) return 0;
    char body[sizeof s->fw_warn + 64];
    snprintf(body, sizeof body, "%s. בהדלקה הבאה ה-BIOS עלול לעצור על F1.", s->fw_warn);
    double pad = 14, ic = 24, bw = lc_btn_width(cr, "זה מכוון", NULL);
    double tw = cw - 2 * pad - ic - 12 - bw - 16;
    Text th = text_make(cr, FONT_SANS, 14, 600, "החיבורים השתנו מאז ההדלקה הקודמת", (int)tw, DIR_RTL);
    Text tb = text_make(cr, FONT_SANS, 13, 400, body, (int)tw, DIR_RTL);
    double th_h = th.h + 2 + tb.h, bh = fmax(th_h, 34) + 2 * 12;
    {
        Rect r = { x0, y, cw, bh };
        draw_fill_rrect(cr, r, 6, t->warning_soft); draw_border_rrect(cr, r, 6, t->warn, 1);
        double xr = x0 + cw - pad, cy = y + bh / 2;
        sb_led(cr, xr - ic / 2, cy, ic, t->warn, t->warning_soft, 0, 1);
        Text bang = text_make(cr, FONT_SANS, 14, 700, "!", 0, DIR_LTR);
        text_draw(cr, &bang, xr - ic / 2 - bang.w / 2, cy - bang.h / 2, t->on_ink); text_free(&bang);
        double ty = cy - th_h / 2, tr = xr - ic - 12;
        text_draw_r(cr, &th, tr, ty, t->warning_ink);
        text_draw_r(cr, &tb, tr, ty + th.h + 2, t->ink);
        lc_btn(a, cr, x0 + pad + bw, cy - 17, 34, "זה מכוון", NULL, BTN_PLAIN, HIT_FW_ACCEPT, 0);
    }
    text_free(&th); text_free(&tb);
    return bh;
}

/* #3277 (Nadav 17/11: "if the cloner is on 100 it has to tell me, like the IDE message"): the distribution card's link
 * is low. #3663 (G2): WHETHER it is low is the brain's verdict (server/brain/linkverdict.py, K-NICBANNER), carried as nic_warn
 * -- this draws it and holds no threshold. The same orange banner as
 * the IDE one of the local clone screen (screens_local.c, #1914/#1937): warning_soft, a warn line, the led, ink text. No new
 * design. Information only: it asks nothing and blocks nothing; it says what was measured and what to check. 0 = no banner. */
static void sb_speed(char *out, size_t n, int mbps) {
    if (mbps >= 1000 && mbps % 100 == 0) snprintf(out, n, "%g Gb/s", mbps / 1000.0); else snprintf(out, n, "%d Mb/s", mbps);
}
double sb_nic_banner(App *a, cairo_t *cr, double x0, double y, double cw) {
    const Theme *t = a->theme; const State *s = &a->st;
    int slow = s->nic_mbps > 0 && s->nic_warn;
    if (!slow && !s->nic_bus) return 0;
    char now[24], top[24], body[360];
    sb_speed(now, sizeof now, s->nic_mbps); sb_speed(top, sizeof top, s->nic_max);
    /* #3776 (Nadav 19/11, mockups-1119-pcibus, wording a): the bus verdict is the brain's too (link_verdict.bus_banner, nic_bus=1).
     * Both reasons at once = ONE banner that names both, never two stacked. */
    if (slow && s->nic_bus)
        snprintf(body, sizeof body, "כרטיס הרשת מקושר ב-%s ומחובר באפיק PCI ישן — השיכפול יהיה איטי. לבדוק את הכבל או את היציאה בסוויץ', ולשקול כרטיס PCIe.", now);
    else if (s->nic_bus)
        snprintf(body, sizeof body, "%s", "כרטיס הרשת מחובר באפיק ישן (PCI) — המהירות מוגבלת והשיכפול יהיה איטי. מומלץ כרטיס PCIe.");
    else if (s->nic_max > s->nic_mbps)
        snprintf(body, sizeof body, "כרטיס הרשת מקושר ב-%s (היכולת שלו %s) — השיכפול יהיה איטי. לבדוק את הכבל או את היציאה בסוויץ'.", now, top);
    else
        snprintf(body, sizeof body, "כרטיס הרשת מקושר ב-%s — השיכפול יהיה איטי. לבדוק את הכבל או את היציאה בסוויץ'.", now);
    Text p = text_make(cr, FONT_SANS, 14, 600, body, (int)(cw - 44), DIR_RTL);
    double bh = p.h + 20;
    Rect r = { x0, y, cw, bh };
    draw_fill_rrect(cr, r, 3, t->warning_soft); draw_border_rrect(cr, r, 3, t->warn, 1);
    sb_led(cr, r.x + r.w - 16, r.y + 10 + 8, 10, t->warn, t->warning_soft, 1, 1);
    text_draw_r(cr, &p, r.x + r.w - 32, r.y + 10, t->ink);
    text_free(&p);
    return bh;
}

void screen_standby(App *a, cairo_t *cr, double W, double H, double head_h) {
    const Theme *t = a->theme; const State *s = &a->st;
    int conn = standby_conn(s), bays = cloner_bay_count(s), present = 0, unmapped_disks = 0, unmapped_opticals = 0;
    for (int p = 1; p <= bays; p++) {
        const IdleDisk *d = idle_for_bay(s, p);
        present += d != NULL;
    }
    for (int i = 0; i < s->nidisks; i++) unmapped_disks += eff_drawer(s->idisks[i].drawer, s->idisks[i].port) == 0;
    for (int i = 0; i < s->ncopticals; i++) unmapped_opticals += eff_drawer(s->copticals[i].drawer, 0) == 0;
    int n = bays + unmapped_disks + unmapped_opticals;
    double cw = fmin(SB_CAGE_W, W - 2 * N_PAD), x0 = (W - cw) / 2, xr = x0 + cw;
    /* #2849: 800x600 / 640x480 (a KVM switch, no EDID) -- tighter spacing and smaller bays, so a
     * third drawer is not drawn under the status bar */
    const int compact = H < 700;
    double y = head_h + (compact ? 14 : 34);

    /* .st: the one status line */
    const char *h1 = conn == STANDBY_OK ? "מחובר. ממתין לסבב." : conn == STANDBY_OFF ? "השרת לא עונה" : "ממתין לתשובה מהשרת";
    const char *p1 = conn == STANDBY_OFF ? "המחשב ממשיך לנסות לבד. בדקו שכבל הרשת מחובר ושהשרת דולק."
                                         : "המחשב יצטרף לבד כשייפתח סבב — אין צורך לגעת בו.";
    const char *srv = s->server_name[0] ? s->server_name : s->server_addr[0] ? s->server_addr : "לא ידוע";
    char since[48] = "";
    if (conn == STANDBY_OFF && s->hello_rc == 200) {   /* a stale 200: when it last answered is known */
        char hm[16]; clock_ago(a, s->hello_age, hm, sizeof hm); snprintf(since, sizeof since, "מאז %s", hm);
    }
    Text to1 = text_make(cr, FONT_SANS, 12, 400, conn == STANDBY_OK ? "מחובר אל" : conn == STANDBY_OFF ? "אין תשובה מ" : "מתחבר אל", 0, DIR_RTL);
    Text to2 = text_make(cr, FONT_MONO, 15, 600, srv, 0, DIR_LTR);
    Text to3 = since[0] ? text_make(cr, FONT_SANS, 12, 400, since, 0, DIR_RTL) : (Text){ NULL, 0, 0 };
    double to_w = fmax(to1.w, fmax(to2.w, to3.w)), to_h = to1.h + to2.h + to3.h;
    double tw = cw - 32 - to_w - 24;
    Text th = text_make(cr, FONT_SANS, 30, 600, h1, (int)tw, DIR_RTL);
    Text tp = text_make(cr, FONT_SANS, 14, 400, p1, (int)tw, DIR_RTL);
    /* the CSS line boxes (h1 30px/1.15, p 14px/1.3), not Pango's natural
     * line height -- which is taller and pushed the cage 6px down */
    double hh = th.h * 34.5 / text_line_height(cr, FONT_SANS, 30), ph = tp.h * 18.2 / text_line_height(cr, FONT_SANS, 14);
    double block = hh + 4 + ph, row = fmax(block, to_h), cy = y + row / 2;
    if (conn == STANDBY_OFF) sb_x(cr, xr - 8, cy, t->danger, t->danger_soft);
    else {
        double alpha = 1;   /* .live: breathe 2.4s -- a still frame under --png */
        struct timespec ts;
        if (conn == STANDBY_OK && !a->fixed_clock && timespec_get(&ts, TIME_UTC) == TIME_UTC)
            alpha = 1 - .55 * (.5 - .5 * cos((ts.tv_sec % 600 + ts.tv_nsec / 1e9) * 2 * M_PI / 2.4));
        sb_led(cr, xr - 8, cy, 16, conn == STANDBY_OK ? t->led_ok : t->led_idle, t->success_soft, conn == STANDBY_OK, alpha);
    }
    double ty = cy - block / 2;
    text_draw_r(cr, &th, xr - 32, ty + (hh - th.h) / 2, conn == STANDBY_OFF ? t->danger : t->ink);
    text_draw_r(cr, &tp, xr - 32, ty + hh + 4 + (ph - tp.h) / 2, t->muted);
    double oy = cy - to_h / 2;
    text_draw(cr, &to1, x0, oy, t->muted); oy += to1.h;
    text_draw(cr, &to2, x0, oy, t->ink); oy += to2.h;
    if (to3.layout) text_draw(cr, &to3, x0, oy, t->muted);
    text_free(&to1); text_free(&to2); if (to3.layout) text_free(&to3); text_free(&th); text_free(&tp);
    y = floor(y + row + (compact ? 12 : 26) + .5);
    double fwh = sb_fw_banner(a, cr, x0, y, cw);   /* #2080: before the notes and the cage, so the bays shrink to leave it room */
    if (fwh > 0) y += fwh + 12;
    double nbh = sb_nic_banner(a, cr, x0, y, cw);   /* #3277: the card's link is low -- before the notes and the cage, like the one above */
    if (nbh > 0) y += nbh + 12;

    /* .note lines under the cage, measured first: the bays shrink to leave them room */
    Text notes[2 * MAX_DRAWERS]; Rgb note_c[2 * MAX_DRAWERS]; int note_l[2 * MAX_DRAWERS];
    int nn = 0; double notes_h = 0;
    const IdleDisk *disk_rows[MAX_DRAWERS]; int ndisk_rows = 0;
    for (int p = 1; p <= bays && ndisk_rows < MAX_DRAWERS; p++) {
        const IdleDisk *d = idle_for_bay(s, p); if (d) disk_rows[ndisk_rows++] = d;
    }
    for (int i = 0; i < s->nidisks && ndisk_rows < MAX_DRAWERS; i++)
        if (eff_drawer(s->idisks[i].drawer, s->idisks[i].port) == 0) disk_rows[ndisk_rows++] = &s->idisks[i];
    for (int kind = 0; kind < 2; kind++)
    for (int i = 0; i < ndisk_rows && nn < 2 * MAX_DRAWERS; i++) {
        const IdleDisk *d = disk_rows[i];
        if (kind == 0 ? !smart_level(d->smart) : !sata_red(d) && !d->hw[0]) continue;
        char label[SLOT_NAME_MAX + 16], msg[SLOT_NAME_MAX + 120], lmsg[SLOT_NAME_MAX + 300];   /* #1921: + the hw sentence */
        int bay = eff_drawer(d->drawer, d->port);
        if (bay > 0) cloner_slot_label(s, bay, label, sizeof label);
        else {
            const char *slot_name = d->port >= 1 && d->port <= MAX_DRAWERS ? s->cslot_names[d->port - 1] : "";
            unmapped_label(slot_name, d->conn, d->port, d->dev, label, sizeof label);
        }
        if (kind == 0) snprintf(msg, sizeof msg, RLM "%s: %s — לפני כתיבה אליו תופיע שאלה.", label, chip_of(d));
        else snprintf(lmsg, sizeof lmsg, RLM "%s: %s", label, d->hw);   /* #1921: the hardware table's sentence */
        notes[nn] = text_make(cr, FONT_SANS, 13, 400, kind == 0 ? msg : lmsg, (int)(cw - 18), DIR_RTL);
        note_c[nn] = kind == 0 ? smart_color(t, d->smart) : sata_red(d) ? t->danger : t->muted;   /* #2848: only the SATA problem is a colour */
        note_l[nn] = kind == 0 ? smart_level(d->smart) : sata_red(d) ? 2 : 0;
        notes_h += (nn ? 6 : 14) + notes[nn].h; nn++;
    }

    /* .cage */
    Text lr = text_make(cr, FONT_SANS, 12, 400, "מגירות הדיסקים במחשב — מלמעלה למטה", 0, DIR_RTL);
    int troubled = 0;   /* #2050 (mockup 07): "4 מתוך 4 עם דיסק · 2 עם בעיה" -- the same disks the frames mark */
    for (int i = 0; i < s->nidisks; i++) troubled += sb_accent(&s->idisks[i]) > 0;
    char cnt[96]; snprintf(cnt, sizeof cnt, "%d מתוך %d עם דיסק", present, bays);
    if (troubled) { size_t u = strlen(cnt); snprintf(cnt + u, sizeof cnt - u, " · " RLM "%d עם בעיה", troubled); }
    Text ll = text_make(cr, FONT_SANS, 12, 400, cnt, 0, DIR_RTL);
    double lh = 16;   /* .lbl: 12px/1.3, on whole pixels so every hairline below is one crisp row */
    double chrome = 1 + 14 + lh + 10 + 14 + 1, bay_h = SB_BAY_H;
    /* #2080: with the warning on, the bays also leave the way-back button its row (16 + 34) -- it was the 24 that left it room before */
    double room = H - N_STATUS_H - 24 - (fwh > 0 ? 50 : 0) - notes_h - y - chrome - (n - 1) * SB_BAY_GAP;
    if (n * bay_h > room) bay_h = fmax(compact ? 48 : SB_BAY_MIN, floor(room / n));
    Rect cage = { x0, y, cw, chrome + n * bay_h + (n - 1) * SB_BAY_GAP };
    if (conn == STANDBY_OFF) cairo_push_group(cr);   /* [data-conn=off] .cage{opacity:.72} */
    int dark = t == &THEME_DARK;
    draw_box_shadow(cr, cage, 6, 10, 24, -14, dark ? (Rgb){ 0, 0, 0 } : t->header, dark ? .40 : .14);
    draw_fill_rrect(cr, cage, 6, t->surface); draw_border_rrect(cr, cage, 6, t->hair, 1);
    double by = cage.y + 15;
    text_draw_r(cr, &lr, cage.x + cage.w - 18, by + (lh - lr.h) / 2, t->muted);
    text_draw(cr, &ll, cage.x + 18, by + (lh - ll.h) / 2, t->muted);
    by += lh + 10;
    for (int p = 1; p <= bays; p++) {
        const IdleDisk *d = idle_for_bay(s, p);
        sb_bay(a, cr, (Rect){ cage.x + 15, by, cage.w - 30, bay_h }, p,
               d, d ? NULL : optical_for_bay(s, p));
        by += bay_h + SB_BAY_GAP;
    }
    for (int i = 0; i < s->nidisks; i++) if (eff_drawer(s->idisks[i].drawer, s->idisks[i].port) == 0) {
        sb_bay(a, cr, (Rect){ cage.x + 15, by, cage.w - 30, bay_h }, 0, &s->idisks[i], NULL);
        by += bay_h + SB_BAY_GAP;
    }
    for (int i = 0; i < s->ncopticals; i++) if (eff_drawer(s->copticals[i].drawer, 0) == 0) {
        sb_bay(a, cr, (Rect){ cage.x + 15, by, cage.w - 30, bay_h }, 0, NULL, &s->copticals[i]);
        by += bay_h + SB_BAY_GAP;
    }
    if (conn == STANDBY_OFF) { cairo_pop_group_to_source(cr); cairo_paint_with_alpha(cr, .72); }
    text_free(&lr); text_free(&ll);

    y = cage.y + cage.h;
    for (int i = 0; i < nn; i++) {
        y += i ? 6 : 14;
        sb_led(cr, xr - 5, y + notes[i].h / 2.0, 10, note_c[i], soft_of(t, note_l[i]), 1, 1);
        text_draw_r(cr, &notes[i], xr - 18, y, ink_of(t, note_c[i]));
        y += notes[i].h; text_free(&notes[i]);
    }
    /* #2079 (mockup 02, Nadav 24/10): back to the boot choice -- a local clone or an image from
     * the server without a reboot (guibridge.sh choice-back). Not while a round is open for it. */
    y += 16;
    if (y + 34 > H - N_STATUS_H - 12) return;   /* no room under four drawers at 4:3 -- Esc still goes back */
    int locked = standby_back_locked(a);
    char why[200]; const char *img = s->sess_image[0] ? s->sess_image : s->cloner_image;
    if (locked) snprintf(why, sizeof why, "נפתח סבב למחשב הזה%s%s%s — אי אפשר לחזור עד שהסבב ייסגר.",
                         img[0] ? " (" : "", img, img[0] ? ")" : "");
    else snprintf(why, sizeof why, "שיכפול מקומי או שחזור אימג׳, בלי לאתחל.");
    double bw = lc_btn_width(cr, "חזרה למסך הבחירה", "Esc");
    if (locked) cairo_push_group(cr);
    lc_btn(a, cr, xr, y, 34, "חזרה למסך הבחירה", "Esc", BTN_PLAIN, locked ? HIT_NONE : HIT_WAIT_BACK, 0);
    if (locked) { cairo_pop_group_to_source(cr); cairo_paint_with_alpha(cr, .45); }
    Text wt = text_make(cr, FONT_SANS, 13, 400, why, (int)(cw - bw - 14), DIR_RTL);
    text_draw_r(cr, &wt, xr - bw - 14, y + (34 - wt.h) / 2, t->muted); text_free(&wt);
}

/* #2079: a round is open for this machine -- the way back waits for it to close */
int standby_back_locked(const App *a) { return a->st.has_session || a->st.has_round; }

/* #2079: Esc or "חזרה למסך הבחירה" on the wait says choice-back (guibridge.sh). 1 = taken. */
int standby_handle(App *a, const Event *e) {
    if (a->screen != SCREEN_STANDBY) return 0;
    if (smt_handle(a, e)) return 1;   /* #1859: the SMART table -- open, it takes every key; closed, S and a click on a drawer */
    if (e->type == UIEV_CLICK && app_hit(a, e->x, e->y) == HIT_FW_ACCEPT) {   /* #2080: "זה מכוון" (guibridge.sh fw-accept) */
        printf("fw-accept\n\n"); fflush(stdout);
        return 1;
    }
    if (standby_back_locked(a)) return 0;
    if (!((e->type == UIEV_KEY && e->key == KEYSYM_ESC) || (e->type == UIEV_CLICK && app_hit(a, e->x, e->y) == HIT_WAIT_BACK))) return 0;
    printf("choice-back\n\n"); fflush(stdout);
    return 1;
}

/* The status bar's left end on this screen: IP · MAC · the last hello, in
 * place of the key list (the screen takes no keys). Drawn from <left>. */
void standby_status_info(App *a, cairo_t *cr, double left, double cy) {
    const Theme *t = a->theme; const State *s = &a->st;
    if (smt_keys(a)[0]) {   /* #1859: the SMART table is open -- its keys, in place of the line */
        Text k = text_make(cr, FONT_SANS, 12, 400, smt_keys(a), 0, DIR_RTL);
        text_draw(cr, &k, left, cy - k.h / 2.0, t->muted); text_free(&k);
        return;
    }
    char hello[160], when[48];
    if (s->hello_age < 0) snprintf(hello, sizeof hello, "טרם נוצר חיבור ראשון לשרת");   /* RLM below: Latin-first lines stay RTL */
    else {
        ago(s->hello_age, when, sizeof when);
        if (s->hello_rc == 200 && standby_conn(s) == STANDBY_OK) snprintf(hello, sizeof hello, "השרת מגיב · %s", when);
        else if (s->hello_rc == 200) { char hm[16]; clock_ago(a, s->hello_age, hm, sizeof hm); snprintf(hello, sizeof hello, RLM "חיבור אחרון שנענה: %s", hm); }
        else if (s->hello_rc >= 0) snprintf(hello, sizeof hello, "השרת החזיר שגיאה %d · %s", s->hello_rc, when);
        else snprintf(hello, sizeof hello, RLM "חיבור אחרון %s · ללא תשובה", when);
    }
    Text h = text_make(cr, FONT_SANS, 12, 400, hello, 0, DIR_RTL);
    text_draw(cr, &h, left, cy - h.h / 2.0, t->muted); left += h.w + 18;
    const char *k[2] = { "MAC", "IP" }, *v[2] = { a->mac[0] ? a->mac : "—", a->ip[0] ? a->ip : "—" };
    for (int i = 0; i < 2; i++) {
        Text tv = text_make(cr, FONT_MONO, 12, 400, v[i], 0, DIR_LTR);
        Text tk = text_make(cr, FONT_SANS, 12, 400, k[i], 0, DIR_LTR);
        text_draw(cr, &tv, left, cy - tv.h / 2.0, t->ink); left += tv.w + 5;
        text_draw(cr, &tk, left, cy - tk.h / 2.0, t->muted); left += tk.w + 18;
        text_free(&tv); text_free(&tk);
    }
    if (s->nsmheads) {   /* #1859: S opens the table of every SMART attribute */
        Text k = text_make(cr, FONT_SANS, 12, 400, "S  מאפייני SMART", 0, DIR_RTL);
        text_draw(cr, &k, left, cy - k.h / 2.0, t->muted); text_free(&k);
    }
    text_free(&h);
}
