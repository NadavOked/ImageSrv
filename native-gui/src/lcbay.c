/* One target row of the local clone screen (.tg .bay, screens_lcrun.c), as a
 * shared piece: the local clone draws its targets with it, and since Nadav's
 * 17/10 decision ("גרסה ב׳") the build machine's distribution screen and the
 * cloner's "שיכפול במקביל" draw their drawers with it too -- one look for
 * every screen that writes disks. Also the .met box and the hero (title on
 * the start side, the big number on the end side).
 *
 * The row: the drawer number (big) | the disk's name, size and model, a pill
 * | what is happening, the percent and an 8px bar | an LED. Narrow rows
 * (two machines side by side) shrink the number and LED columns and put the
 * pill under the name. */
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "lcui.h"
#include "screens_rounds.h"

/* #1386: "בטל…" -- small red words with the drawer's key in a chip, no fill
 * (the mockup's .b.danger.xs). Drawn with its inline end at <right>, centred on
 * <cy>; registers its hit. Returns its width. */
static double bay_act(App *a, cairo_t *cr, double left, double cy, const LcBay *g) {
    const Theme *t = a->theme;
    Text l = text_make(cr, FONT_SANS, 12, 500, g->act, 0, DIR_RTL);
    Text k = text_make(cr, FONT_MONO, 11, 500, g->act_key ? g->act_key : "", 0, DIR_LTR);
    double kw = g->act_key ? k.w + 12 + 6 : 0, w = 9 + l.w + kw + 9, h = 28;
    Rect r = { left, cy - h / 2, w, h };
    if (hovered(a, r)) draw_fill_rrect(cr, r, t->radius_sm, t->danger_soft);
    text_draw_r(cr, &l, r.x + r.w - 9, cy - l.h / 2, t->danger_fg);
    if (g->act_key) {
        Rect kr = { r.x + 9, cy - 9, k.w + 12, 18 };
        draw_fill_rrect(cr, kr, 3, t->hover);
        text_draw(cr, &k, kr.x + 6, cy - k.h / 2, t->muted);
    }
    hit_add(a, r, g->act_hit);
    text_free(&l); text_free(&k);
    return w;
}

/* #1331 (mockup v2): the drivers line. Grey = placed or no package, orange =
 * not placed (the restore is done, #856), red = the storage driver of the
 * disk was not made boot-start -- the disk may not boot (0x7B); #3418: next to
 * any drivers state, not only "staged".
 * Linux: lc_bay_linux below (drivers.linux, #1331 T8). */
void lc_bay_drivers(LcBay *y, const char *state, const char *detail, const char *boot,
                    const char *bsvc, const char *berr) {
    char pk[48], sv[32];
    y->drv[0] = 0; y->drv_tone = DRV_NONE;
    if (!state || !state[0]) return;
    snprintf(sv, sizeof sv, "%s%s", bsvc && bsvc[0] ? " " : "", bsvc ? bsvc : "");
    if (boot && !strcmp(boot, "failed")) {
        /* #3418: the storage driver is made boot-start next to every drivers state (#1331, also with no package) --
         * the red line outranks the other words, as on the console (driversTone) */
        snprintf(y->drv, sizeof y->drv, "דרייבר האחסון%s לא הוגדר לעלייה — %s · הדיסק עלול לא לעלות (0x7B) — לבדוק לפני שמחזירים לכיתה",
                 sv, berr && berr[0] ? berr : "סיבה לא ידועה");
        y->drv_tone = DRV_BAD;
    } else if (!strcmp(state, "staged")) {
        int n = detail[0] ? 1 : 0;
        for (const char *p = detail; (p = strstr(p, ", ")); p += 2) n++;
        if (n == 1) snprintf(pk, sizeof pk, "%s", "חבילה אחת"); else snprintf(pk, sizeof pk, "%d חבילות", n);
        snprintf(y->drv, sizeof y->drv, "דרייברים הונחו (%s): %s%s%s%s", pk, detail,
                 boot && !strcmp(boot, "enabled") ? " · דרייבר האחסון" : "", boot && !strcmp(boot, "enabled") ? sv : "",
                 boot && !strcmp(boot, "enabled") ? " הוגדר לעלייה" : "");
        y->drv_tone = DRV_OK;
    } else if (!strcmp(state, "failed")) {
        snprintf(y->drv, sizeof y->drv, "דרייברים לא הונחו — %s · המחשב יעלה בלי הדרייברים של הדגם", detail[0] ? detail : "סיבה לא ידועה");
        y->drv_tone = DRV_WARN;
    } else if (!strcmp(detail, "no_model")) {
        snprintf(y->drv, sizeof y->drv, "%s", "דרייברים: לא נבחר דגם למגירה — לא הונחו"); y->drv_tone = DRV_MUTED;
    } else {
        snprintf(y->drv, sizeof y->drv, "דרייברים דולגו%s%s", detail[0] ? " — " : "",
                 !strcmp(detail, "not_windows") ? "האימג' אינו Windows" : detail);
        y->drv_tone = DRV_MUTED;
    }
    if (y->kind == BAY_DONE && y->drv_tone == DRV_BAD) y->pill = "דרייבר האחסון לא הוגדר";
    else if (y->kind == BAY_DONE && y->drv_tone == DRV_WARN) y->pill = "הושלם בלי דרייברים";
}

/* #1331 T8: drivers.linux (docs/architecture/interfaces.md section 4/17) -- what the check of the
 * initramfs of a Linux target found. Only "generic" is evidence the disk boots on
 * another bus (grey); hostonly / unsupported / failed are orange ("not checked" is
 * not "fine", principle 5); skipped with unknown_bus is said out loud. The same words
 * as linuxDriversText in console.js (tests/test_linux_drivers_line_1331.py). It
 * replaces the Windows line, which for a Linux image only says "not Windows". */
void lc_bay_linux(LcBay *y, const char *state, const char *module, const char *detail) {
    const char *why = detail && detail[0] ? detail : "סיבה לא ידועה";
    char mod[24] = "";
    if (!state || !state[0]) return;
    if (module && module[0]) snprintf(mod, sizeof mod, " (%s)", module);
    y->drv_tone = DRV_LWARN;
    if (!strcmp(state, "generic"))
        snprintf(y->drv, sizeof y->drv, "לינוקס: קובץ האתחול כולל את מודול הדיסק%s — נבדק, הדיסק אמור לעלות גם על בקר אחר", mod);
    else if (!strcmp(state, "hostonly"))
        snprintf(y->drv, sizeof y->drv, "לינוקס: קובץ האתחול כולל רק את בקר הדיסק של המחשב המקורי — עלול לא לעלות כאן");
    else if (!strcmp(state, "unsupported"))
        snprintf(y->drv, sizeof y->drv, "לינוקס: קובץ האתחול לא נבדק (%s) — לא ידוע אם הדיסק יעלה כאן", why);
    else if (!strcmp(state, "failed"))
        snprintf(y->drv, sizeof y->drv, "לינוקס: בדיקת קובץ האתחול נכשלה — %s · לא ידוע אם הדיסק יעלה כאן", why);
    else if (!strcmp(state, "skipped") && detail && !strcmp(detail, "unknown_bus"))
        snprintf(y->drv, sizeof y->drv, "לינוקס: סוג החיבור של הדיסק לא מוכר — קובץ האתחול לא נבדק");
    else snprintf(y->drv, sizeof y->drv, "לינוקס: בדיקת קובץ האתחול דולגה — %s", why);
    if (!strcmp(state, "generic") || !strcmp(state, "skipped")) y->drv_tone = DRV_LGREY;
}

/* #2046: the check's own words and bar on a row. r->has is the only thing that draws a bar -- a disk the agent
 * has no count for keeps the row it had (the blue, "בודק את מה שנכתב"): no invented progress. */
void lc_bay_readback(LcBay *y, const RbBar *r, const char *same_as, const char *why) {
    if (y->kind == BAY_DONE && !strcmp(r->verdict, "verified") && !y->done_warn && !y->line_warn) {
        y->pill = "אומת";   /* every chunk was read back and matched -- not "הושלם", not a sample */
        snprintf(y->line, sizeof y->line, "אומת — זהה %s", same_as);
        return;
    }
    if (!r->has || (y->kind != BAY_WRITING && y->kind != BAY_FAILED)) return;
    double share = (double)r->done / (double)r->total;
    y->rb = 1; y->rb_share = share; y->share = 1;
    lc_pct(y->pct, sizeof y->pct, share);
    if (y->kind == BAY_WRITING) snprintf(y->line, sizeof y->line, "%s", "בודק");
    else {
        y->rb_mark = 1;
        snprintf(y->line, sizeof y->line, "הבדיקה נכשלה ב-%s: %s", y->pct, why && why[0] ? why : "סיבה לא ידועה");
    }
}

/* the check across a screen's disks: the title, the big number, the speed, the count */
void rb_sum_add(RbSum *s, const RbBar *r, const char *state) {
    int chk = !strcmp(state, "verifying"), dn = !strcmp(state, "done"), fl = !strcmp(state, "failed") && r->has && !r->verdict[0];
    if (!chk && !dn && !fl) return;
    s->n++; s->verifying += chk; s->done += dn; s->failed += fl;
    if (dn && !strcmp(r->verdict, "sampled")) s->sampled++;
    double share = dn ? 1 : r->has ? (double)r->done / (double)r->total : -1;
    if (share >= 0) { s->sum += share; s->bars++; }
    if (chk && r->has) s->vbars++;
    if (chk && r->rate > 0) s->rate += r->rate;
}

/* the drawer number column: the big number and "מגירה" under it, ending at <right>, centred on <cy>.
 * Shared with the local clone's end list (screens_lcrun.c) -- one drawing of it. */
void lc_bay_number(App *a, cairo_t *cr, double right, double cy, double big, int drawer, Rgb col) {
    char num[16]; if (drawer > 0) snprintf(num, sizeof num, "%d", drawer); else snprintf(num, sizeof num, "%s", "—");
    Text nb = text_make(cr, FONT_MONO, big, 600, num, 0, DIR_LTR), nl = text_make(cr, FONT_SANS, 11, 400, "מגירה", 0, DIR_RTL);
    const double gap = big > 18 && big <= 24 ? 2 : 6;   /* #5225: a squeezed row's number is small and its caption close under it */
    double ny = cy - (big + gap + nl.h) / 2;
    text_draw_r(cr, &nb, right, ny + (big - nb.h) / 2, col);
    text_draw_r(cr, &nl, right, ny + big + gap, a->theme->muted);
    text_free(&nb); text_free(&nl);
}

Text lc_reason_text(cairo_t *cr, int size, int weight, const char *why, int width) {
    /* #2900: keep the amount and its unit together inside the Hebrew agent reason. */
    static GRegex *amount;
    if (!amount) amount = g_regex_new(
        "(שגיאת כתיבה אחרי |אין דיווח מהפיצול לאחר |הכתיבה נכשלה אחרי |איטי — |"
        ", מתחת לסף |, פחות מחצי מ-|איטי — דיסק מכני \\(HDD\\), נמדד )"
        "([0-9]+(?:\\.[0-9]+)? (?:GB|MB/s))\\b", G_REGEX_OPTIMIZE, 0, NULL);
    char *shown = amount ? g_regex_replace(amount, why, -1, 0, "\\1\xE2\x81\xA6\\2\xE2\x81\xA9", 0, NULL) : NULL;
    Text t = text_make(cr, FONT_SANS, size, weight, shown ? shown : why, width, DIR_RTL);
    g_free(shown);
    text_align_start(&t);   /* #5225: a wrapped second line starts at the right, like the first */
    return t;
}

/* #5225: a status line that wraps after its separator leaves the "·" hanging at the end of the first line. The dot
 * separates two facts; where the line breaks, the break is the separator -- so cut there and drop the dot. The second line opens with an RLM: a line of its own is a paragraph of its own, and
 * "98 MB/s" alone would read as left-to-right and sit at the left. */
static void lc_unhang_dot(cairo_t *cr, Text *tl, int size, int weight, int width) {
    if (!tl->layout || pango_layout_get_line_count(tl->layout) < 2) return;
    const char *txt = pango_layout_get_text(tl->layout);
    PangoLayoutLine *l0 = pango_layout_get_line_readonly(tl->layout, 0);
    int end = l0->start_index + l0->length, next = end;
    while (end > 0 && txt[end - 1] == ' ') end--;
    if (end < 2 || (unsigned char)txt[end - 2] != 0xC2 || (unsigned char)txt[end - 1] != 0xB7) return;
    end -= 2;
    while (end > 0 && txt[end - 1] == ' ') end--;
    while (txt[next] == ' ') next++;
    char *cut = g_strdup_printf("%.*s\n\xE2\x80\x8F%s", end, txt, txt + next);
    text_free(tl);
    *tl = text_make(cr, FONT_SANS, size, weight, cut, width, DIR_RTL);
    g_free(cut);
    text_align_start(tl);
}

void lc_bay_draw(App *a, cairo_t *cr, Rect b, const LcBay *g) {
    const Theme *t = a->theme;
    int dwarn = g->kind == BAY_DONE && g->done_warn;   /* #2009: done, orange -- drawn as the SMART question's orange */
    int pulled = g->kind == BAY_PULLED;   /* #3270: grey -- the number, the bar and the LED are the idle grey */
    int bad = g->kind == BAY_FAILED, ok = g->kind == BAY_DONE && !dwarn, ask = g->kind == BAY_SMART || dwarn,
        off = g->kind == BAY_SKIPPED || g->kind == BAY_CANCELED, going = g->kind == BAY_CANCELING;   /* #1386 */
    const int ins = g->kind == BAY_INSERT;   /* #3181 (mockup c1): no colour, the next name big where the percent is, a grey LED */
    int bootbad = g->drv_tone == DRV_BAD, drvwarn = g->drv_tone == DRV_WARN || g->drv_tone == DRV_LWARN;   /* #1331 */
    int toned = g->toned && (g->kind == BAY_WRITING || g->kind == BAY_WAITING);
    /* an orange/red tone (not the healthy green) also colours the bar */
#define SAME_RGB(p, q) ((p).r == (q).r && (p).g == (q).g && (p).b == (q).b)
    /* #2897: green (SMART ok) and grey (SMART not checked, --led-idle) are both plain -- no frame, no colour */
    int neutral = SAME_RGB(g->tone, t->led_ok) || SAME_RGB(g->tone, t->led_idle);
    int warn = toned && !neutral;
    const char *pill = g->pill ? g->pill : toned ? g->note : NULL;
    Rgb tsoft = { g->tone.r * .15 + t->surface.r * .85, g->tone.g * .15 + t->surface.g * .85, g->tone.b * .15 + t->surface.b * .85 };
    int narrow = b.w < 700;
    /* #2849: a cloner behind a KVM switch gets no EDID -- 800x600 or 640x480 -- and its rows are
     * squeezed. Under 72px the row keeps two lines, and the second is "נכתב עד כה" (it replaces
     * the size/model line, which an idle screen already showed); under 48px (more than three
     * drawers on 640x480) only the name, the percent and the bar are left. */
    int tiny = b.h < 48, two = b.h < 72 && g->used[0];
    double numw = narrow ? 64 : 96, ledw = narrow ? 34 : 48, namew = narrow ? 150 : 220, gap = narrow ? 12 : 22;
    double cy = b.y + b.h / 2;
    const int hl = g->flag;   /* #2024 */
    /* #2050: amplify the existing status colours, including verified success.
     * Red > orange > green; a healthy waiting disk is not a verified result. */
    int health = g->toned && (toned || g->kind == BAY_DONE) && !neutral;
    int red = bad || bootbad || hl == 2 || (health && SAME_RGB(g->tone, t->danger));
    int yellow = !red && health && SAME_RGB(g->tone, t->yellow);   /* #2848: failed the last clone -- its own colour */
    int orange = !yellow && (ask || drvwarn || hl == 1 || health || (ok && g->line_warn));
    int emphasis = red || yellow || orange || ok;
    Rgb edge = red ? t->danger : yellow ? t->yellow : orange ? t->warn : ok ? t->led_ok : t->hair;
    Rgb fill = red ? t->danger_soft : yellow ? t->yellow_soft : orange ? t->warning_soft : ok ? t->success_soft : t->surface;
    Rgb number = red ? t->danger_fg : yellow ? t->yellow_fg : orange ? t->warning_ink : ok ? t->success_ink : off || pulled ? t->muted : t->ink;
    cairo_save(cr); draw_rrect_path(cr, b, 4); cairo_clip(cr);
    draw_set(cr, fill); cairo_paint(cr);
    if (!emphasis) {
        cairo_rectangle(cr, b.x + b.w - numw, b.y, 1, b.h); cairo_rectangle(cr, b.x + ledw, b.y, 1, b.h); draw_set(cr, t->hair); cairo_fill(cr);
    }
    cairo_restore(cr); draw_border_rrect(cr, b, 4, edge, emphasis ? 3 : 1);

    /* the drawer number */
    const int squeezed = narrow && !tiny && b.h < 56;   /* #5225: 640x480 with three drawers: ~47px, a 3px frame inside it */
    lc_bay_number(a, cr, b.x + b.w - (narrow ? 14 : 18), cy, tiny ? 18 : squeezed ? 22 : narrow ? 30 : 40, g->drawer, number);

    /* the disk: name, size and model, and its pill */
    double fr = b.x + b.w - numw - 1 - gap, fl = b.x + ledw + 1 + gap;
    if (g->act && g->act_hit) fl += bay_act(a, cr, fl - gap + 6, cy, g) + gap;   /* #1386: the fifth column */
    Text tn = text_make(cr, FONT_SANS, narrow ? 15 : 18, 600, g->name, (int)namew, DIR_RTL);
    text_align_start(&tn);   /* #5225 */
    Text tsb = { NULL, 0, 0 };
    if (!tiny) {
        tsb = text_make(cr, FONT_SANS, 12, 400, two ? g->used : g->sub, (int)namew, DIR_RTL);
        text_align_start(&tsb);   /* #5225 */
        pango_layout_set_ellipsize(tsb.layout, PANGO_ELLIPSIZE_END); pango_layout_set_height(tsb.layout, 0);
    }
    Rgb pfg = bad ? t->danger : bootbad ? t->danger_fg : drvwarn ? t->warning_ink : ok ? t->led_ok : ask || going ? t->warning_ink : toned ? g->tone : t->muted;
    Rgb pbg = bad || bootbad ? t->danger_soft : drvwarn ? t->warning_soft : ok ? t->success_soft : ask || going ? t->warning_soft : toned ? tsoft : t->hover;
    if (emphasis) { pfg = t->on_ink; pbg = edge; }
    /* #2030: the third line -- what is on the disk (before) or what was written (after). It needs
     * the row to be tall enough; a crowded cage (many rows squeezed) drops it rather than overlap. */
    Text tsu = { NULL, 0, 0 };
    if (g->used[0] && b.h >= 72) {
        tsu = text_make(cr, FONT_SANS, 12, 400, g->used, (int)namew, DIR_RTL);
        text_align_start(&tsu);   /* #5225 */
        pango_layout_set_ellipsize(tsu.layout, PANGO_ELLIPSIZE_END); pango_layout_set_height(tsu.layout, 0);
    }
    const int pill_under = pill && narrow && !two && !tiny;   /* #2849: a squeezed row has no third line for it */
    /* #3270 (Nadav 14/11, metal): every disk-state tag is the size of the wait screen's "SMART תקין" (24px, 12/600) --
     * the emphasis keeps its colours (pfg/pbg above), never the bigger 28px pill */
    double pill_h = pill_under ? 24 : 0, used_h = tsu.layout ? 3 + tsu.h : 0;
    double bh = tn.h + (tsb.layout ? 3 + tsb.h : 0) + used_h + pill_h;
    text_draw_r(cr, &tn, fr, cy - bh / 2, off ? t->muted : g->ready && ok ? t->success_ink : t->ink);   /* #3181: .rdy */
    if (tsb.layout) text_draw_r(cr, &tsb, fr, cy - bh / 2 + tn.h + 3, t->muted);
    if (tsu.layout) { text_draw_r(cr, &tsu, fr, cy - bh / 2 + tn.h + 3 + tsb.h + 3, t->muted); text_free(&tsu); }
    if (pill_under) sb_bay_pill(cr, fr, cy - bh / 2 + tn.h + 3 + tsb.h + used_h + pill_h / 2, pill, pfg, pbg, 0);
    else if (pill) sb_bay_pill_h(cr, fr - tn.w - 10, cy - bh / 2 + tn.h / 2, pill, pfg, pbg, 0, squeezed ? 20 : 0);   /* #5225: 20px inside a squeezed row */
    text_free(&tn); text_free(&tsb);

    /* .prog: what is happening, the percent, the bar */
    double px = fl, pw = fr - namew - 16 - fl;
    Text tp = text_make(cr, FONT_MONO, ins ? 24 : 14, 600, g->pct, 0, DIR_LTR);   /* #3181: .pc.nx -- the next name */
    /* #5207: a number stays with its unit when the line wraps ("98 MB/s" never ends a line on "98") */
    char line_nb[560]; size_t ln = 0;
    for (const char *c = g->line; *c && ln + 3 < sizeof line_nb; c++) {
        int unit = narrow && *c == ' ' && c > g->line && c[-1] >= '0' && c[-1] <= '9' && (!strncmp(c + 1, "MB/s", 4) || !strncmp(c + 1, "GB", 2) || !strncmp(c + 1, "MB", 2));
        if (unit) { line_nb[ln++] = (char)0xC2; line_nb[ln++] = (char)0xA0; } else line_nb[ln++] = *c;
    }
    line_nb[ln] = 0;
    const int tl_weight = bad || ask || going || hl ? 600 : 400, tl_width = (int)fmax(10, pw - tp.w - 10);
    Text tl = lc_reason_text(cr, 12, tl_weight, line_nb, tl_width);
    /* #5207: on a narrow card (640x480) the line was cut in its middle ("98 MB/s" gone); a row with no drivers line below the bar says it in two lines first */
    const int two_lines = hl || g->line2 || (narrow && !tiny && !g->drv[0]);
    if (two_lines) lc_unhang_dot(cr, &tl, 12, tl_weight, tl_width);   /* #5225 */
    pango_layout_set_ellipsize(tl.layout, PANGO_ELLIPSIZE_END); pango_layout_set_height(tl.layout, two_lines ? -2 : 0);
    if (two_lines) pango_layout_get_pixel_size(tl.layout, NULL, &tl.h);   /* #2024: the reason gets two lines; #3167: a note too */
    Text td = { NULL, 0, 0 };   /* #1331: the drivers line under the bar */
    if (g->drv[0]) {
        td = text_make(cr, FONT_SANS, 12, g->drv_tone == DRV_WARN || g->drv_tone == DRV_BAD || g->drv_tone == DRV_LWARN ? 600 : 400, g->drv, (int)fmax(10, pw), DIR_RTL);
        text_align_start(&td);   /* #5225 */
        pango_layout_set_ellipsize(td.layout, PANGO_ELLIPSIZE_END); pango_layout_set_height(td.layout, 0);
        pango_layout_get_pixel_size(td.layout, NULL, &td.h);   /* one line now, not the wrapped height */
    }
    double ry = cy - (fmax(tl.h, tp.h) + 6 + 8 + (td.layout ? 6 + td.h : 0)) / 2;
    text_draw_r(cr, &tl, px + pw, ry, hl == 2 || bad ? t->danger_fg : hl || ask || going ? t->warning_ink : g->line_warn ? t->warn
                                      : g->kind == BAY_CANCELED ? t->ink : t->muted);
    text_draw(cr, &tp, px, ry, off ? t->muted : t->ink);
    Rect bar = { px, ry + fmax(tl.h, tp.h) + 6, pw, 8 };
    draw_fill_rrect(cr, bar, 4, t->track);
    double share = g->share < 0 ? 0 : fmin(1, g->share);
    if (g->rb) {   /* #2046: the write's blue stays whole; the green over it is what the check has read back */
        draw_fill_rrect(cr, bar, 4, t->led_write);
        double rs = fmin(1, fmax(0, g->rb_share));
        if (rs > 0) draw_fill_rrect(cr, (Rect){ bar.x + bar.w * (1 - rs), bar.y, bar.w * rs, 8 }, 4, t->led_ok);
        if (g->rb_mark) draw_fill_rrect(cr, (Rect){ bar.x + bar.w * (1 - rs) - 3, bar.y - 2, 6, 12 }, 2, t->danger);
    } else if (share > 0) draw_fill_rrect(cr, (Rect){ bar.x + bar.w * (1 - share), bar.y, bar.w * share, 8 }, 4,
                                   bad ? t->danger : ok ? t->led_ok : dwarn ? t->warn : warn ? g->tone : pulled ? t->led_idle : t->led_write);
    if (td.layout) {
        Rgb dc = g->drv_tone == DRV_BAD ? t->danger_fg : g->drv_tone == DRV_WARN || g->drv_tone == DRV_LWARN ? t->warning_ink : g->drv_tone == DRV_OK ? t->ink : t->muted;
        text_draw_r(cr, &td, px + pw, bar.y + 8 + 6, dc); text_free(&td);
    }
    text_free(&tp); text_free(&tl);

    /* the LED */
    double gx = b.x + ledw / 2;
    Rgb led = bad || bootbad ? t->danger : drvwarn ? t->warn : ok ? t->led_ok : ask || going ? t->warn : off || pulled || ins ? t->led_idle : toned ? g->tone : t->led_write;
    Rgb soft = bad || bootbad ? t->danger_soft : drvwarn ? t->warning_soft : ok ? t->success_soft : ask || going ? t->warning_soft : ins ? t->hover : toned ? tsoft : t->indigo_soft;   /* #3181: .lv.idle */
    if (emphasis) { led = edge; soft = fill; }
    double ly = tiny ? cy : cy - 15, ly_min = b.y + (emphasis ? 3 : 1) + 9 + 1;   /* #5225: the ring (radius 9) stays inside the frame */
    if (ly < ly_min) ly = ly_min;
    sb_led(cr, gx, ly, 10, led, soft, !off && !pulled, 1);   /* #3270: the grey dot and the two lines stay */
    for (int k = 0; k < (tiny ? 0 : 2); k++) draw_fill_rrect(cr, (Rect){ gx - 10, cy + 2 + k * 14, 20, 3 }, 1.5, t->mark_line);
}

/* .met: a metric box -- label, value, the small line under it */
void lc_met(App *a, cairo_t *cr, Rect r, const char *l, const char *v, const char *h, Rgb hc) {
    const Theme *t = a->theme;
    draw_fill_rrect(cr, r, 4, t->surface); draw_border_rrect(cr, r, 4, t->hair, 1);
    int latin = (unsigned char)v[0] < 0x80;   /* "163 MB/s", "118 / 149 GB": one left-to-right value */
    Text tl = text_make(cr, FONT_SANS, 12, 400, l, 0, DIR_RTL), tv = latin ? text_make_ltr(cr, FONT_SANS, 20, 600, v, 0) : text_make(cr, FONT_SANS, 20, 600, v, 0, DIR_RTL);
    double right = r.x + r.w - 14;
    text_draw_r(cr, &tl, right, r.y + 11, t->muted); text_draw_r(cr, &tv, right, r.y + 11 + tl.h + 1, t->ink);
    if (h && h[0]) { Text th = text_make(cr, FONT_SANS, 11, 400, h, (int)(r.w - 28), DIR_RTL); text_align_start(&th); text_draw_r(cr, &th, right, r.y + 11 + tl.h + 1 + tv.h + 1, hc); text_free(&th); }
    text_free(&tl); text_free(&tv);
}

/* #2054: current states wrap inside the tile. Only the failed count is red. */
void lc_disks_met(App *a, cairo_t *cr, Rect r, const char *value, const char *hint) {
    const Theme *t = a->theme;
    draw_fill_rrect(cr, r, 4, t->surface); draw_border_rrect(cr, r, 4, t->indigo, 1);
    Text label = text_make(cr, FONT_SANS, 12, 400, "דיסקים", 0, DIR_RTL);
    Text v = text_make(cr, FONT_SANS, 19, 600, value, (int)(r.w - 28), DIR_RTL);
    text_align_start(&v);   /* #5225 */
    PangoAttrList *attrs = pango_attr_list_new();
    const char *failed = strstr(value, "נכשל");
    if (failed) {
        const char *start = value;
        for (const char *p = value; (p = strstr(p, " · ")) && p < failed; p += strlen(" · ")) start = p + strlen(" · ");
        const char *end = strstr(failed, " · ");
        PangoAttribute *fg = pango_attr_foreground_new(t->danger_fg.r * 65535, t->danger_fg.g * 65535, t->danger_fg.b * 65535);
        fg->start_index = (unsigned)(start - value); fg->end_index = end ? (unsigned)(end - value) : (unsigned)strlen(value);
        pango_attr_list_insert(attrs, fg);
    }
    pango_layout_set_attributes(v.layout, attrs); pango_attr_list_unref(attrs);
    double right = r.x + r.w - 14, y = r.y + 11;
    text_draw_r(cr, &label, right, y, t->muted); y += label.h + 1;
    text_draw_r(cr, &v, right, y, t->ink); y += v.h + 1;
    Text h = text_make(cr, FONT_SANS, 11, 400, hint, (int)(r.w - 28), DIR_RTL);
    text_align_start(&h);   /* #5225 */
    text_draw_r(cr, &h, right, y, t->muted);
    text_free(&label); text_free(&v); text_free(&h);
}

/* the hero of the local clone screen: a small label, the title and a line
 * under it at the start; the big number and the line under it at the end.
 * Returns its height. */
double lc_hero(App *a, cairo_t *cr, double x0, double xr, double y, const char *label, const char *h1,
               const char *s2, const char *big, const char *left, int alarm) {
    const LcEta e = { "", left, "", 0 };
    return lc_hero_eta(a, cr, x0, xr, y, label, h1, s2, big, &e, alarm);
}

/* #1843 (mockup 07/11): the hero whose end side carries an expected end -- under the number,
 * "צפוי להסתיים ב-HH:MM" (the time in mono, the action colour) and up to two small lines, the
 * whole stack centred on its widest line (the mockup's .hero-eta). No time and no second line =
 * the one right-aligned line the hero always had.
 * #4643 (Nadav 02/12): with BOTH an hour and the minutes left (l2) the minutes are the big line and
 * the hour is the small one under them, then l1 (what the end rests on). An hour alone (the history's,
 * no minutes) stays the big line: there is nothing bigger to say. */
double lc_hero_eta(App *a, cairo_t *cr, double x0, double xr, double y, const char *label, const char *h1,
                   const char *s2, const char *big, const LcEta *e, int alarm) {
    const Theme *t = a->theme; double cw = xr - x0;
    const char *l1 = e->l1 ? e->l1 : "", *l2 = e->l2 ? e->l2 : "";
    const int stack = e->at[0] || l2[0], col = stack || e->keep;   /* #3270: keep draws the column even for one line */
    const int mins_big = e->at[0] && l2[0];   /* #4643 */
    Text tlb = text_make(cr, FONT_SANS, 12, 500, label, (int)(cw - 260), DIR_RTL), th1 = text_make(cr, FONT_SANS, 26, 600, h1, (int)(cw - 260), DIR_RTL);
    Text ts2 = text_make(cr, FONT_SANS, 13, 400, s2, (int)(cw - 260), DIR_RTL);
    text_align_start(&tlb); text_align_start(&th1); text_align_start(&ts2);   /* #5225: a wrapped line starts at the right */
    /* #5599: the end side has the 260 px the title block leaves it. A line longer than that ("הזמן שנותר לא ידוע — הסך לא נמדד" under
     * a "—") used to hang from the number's end to the left, out of the window; now it wraps, ending where the number ends. */
    Text tb = text_make(cr, FONT_MONO, 64, 400, big, 0, DIR_LTR), tlt = text_make_capped(cr, FONT_SANS, stack ? 12 : 13, 400, l1, 250, DIR_RTL);
    text_align_start(&tlt);   /* no-op for a line that fits */
    Text tl2 = { 0 }, tpre = { 0 }, ttime = { 0 };
    double at_w = 0, at_h = 0, right_h = tb.h + tlt.h, keep_h = 0, keep_w = 0;
    if (col) {
        if (l2[0]) tl2 = mins_big ? text_make(cr, FONT_SANS, 22, 600, l2, 0, DIR_RTL) : text_make(cr, FONT_SANS, 12, 400, l2, 0, DIR_RTL);
        if (e->at[0]) {
            tpre = mins_big ? text_make(cr, FONT_SANS, 13, 400, "צפוי להסתיים ב-", 0, DIR_RTL) : text_make(cr, FONT_SANS, 17, 600, "צפוי להסתיים ב-", 0, DIR_RTL);
            ttime = mins_big ? text_make(cr, FONT_MONO, 13, 600, e->at, 0, DIR_LTR) : text_make(cr, FONT_MONO, 24, 600, e->at, 0, DIR_LTR);
            at_w = tpre.w + 2 + ttime.w; at_h = fmax(tpre.h, ttime.h);
        }
        right_h = tb.h + (e->at[0] ? 6 + at_h : l1[0] ? 4 : 0) + (l1[0] ? tlt.h : 0) + (l2[0] ? tl2.h : 0) + (mins_big ? 2 : 0);
        if (e->keep) {   /* #3270: the room of the tallest and widest saying -- (the hour and) two small lines; measured, not said */
            int lw, lh;
            text_measure(cr, FONT_SANS, 12, 400, "נותרו (0)", DIR_RTL, &lw, &lh);   /* both scripts: the line height of either */
            keep_h = tb.h + 4 + 2 * lh;
            if (e->keep == LC_KEEP_HOUR) {
                int pw, ph, mw, mh;
                text_measure(cr, FONT_SANS, 17, 600, "צפוי להסתיים ב-", DIR_RTL, &pw, &ph);
                text_measure(cr, FONT_MONO, 24, 600, "00:00", DIR_LTR, &mw, &mh);
                int nw, nh, sw, sh, sx, sy;   /* #4643: the minutes line (big) over the small hour, and the history's big hour alone */
                text_measure(cr, FONT_SANS, 22, 600, "פחות מדקה נותרה", DIR_RTL, &nw, &nh);
                text_measure(cr, FONT_SANS, 13, 400, "צפוי להסתיים ב-", DIR_RTL, &sw, &sh);
                text_measure(cr, FONT_MONO, 13, 600, "00:00", DIR_LTR, &sx, &sy);
                keep_h = tb.h + 6 + fmax(fmax(ph, mh) + lh, nh + 2 + fmax(sh, sy)) + lh; keep_w = fmax(pw + 2 + mw, nw);
            }
        }
    }
    double hh = fmax(tlb.h + 2 + th1.h + 3 + ts2.h, fmax(right_h, keep_h));
    double ty = y + hh - (tlb.h + 2 + th1.h + 3 + ts2.h);
    text_draw_r(cr, &tlb, xr, ty, t->muted); ty += tlb.h + 2; text_draw_r(cr, &th1, xr, ty, alarm ? t->danger_fg : t->ink); ty += th1.h + 3; text_draw_r(cr, &ts2, xr, ty, t->muted);
    if (!col) {
        const double ew = fmax(tb.w, tlt.w);   /* #5599: as wide as its wider line; both end at its right edge (tlt.w <= tb.w: as before) */
        text_draw(cr, &tb, x0 + ew - tb.w, y + hh - tlt.h - tb.h, t->ink); text_draw(cr, &tlt, x0 + ew - tlt.w, y + hh - tlt.h, t->muted);
    } else {
        /* #3270: kept -- the column's top and centre are those of its fullest saying, whatever it says now */
        double cx = x0 + fmax(fmax(fmax(tb.w, at_w), fmax(tlt.w, tl2.w)), keep_w) / 2, ry = y + hh - fmax(right_h, keep_h);
        text_draw(cr, &tb, cx - tb.w / 2, ry, t->ink); ry += tb.h;
        if (mins_big) { ry += 6; text_draw(cr, &tl2, cx - tl2.w / 2, ry, t->ink); ry += tl2.h + 2; }   /* #4643 */
        if (e->at[0]) {
            double rx = cx - at_w / 2; if (!mins_big) ry += 6;
            text_draw(cr, &ttime, rx, ry + (at_h - ttime.h) / 2, t->action_fg);
            text_draw(cr, &tpre, rx + ttime.w + 2, ry + (at_h - tpre.h) / 2, mins_big ? t->muted : t->ink); ry += at_h;
        } else if (l1[0]) ry += 4;
        if (l1[0]) { text_draw(cr, &tlt, cx - tlt.w / 2, ry, t->muted); ry += tlt.h; }
        if (l2[0] && !mins_big) text_draw(cr, &tl2, cx - tl2.w / 2, ry, t->muted);
    }
    text_free(&tlb); text_free(&th1); text_free(&ts2); text_free(&tb); text_free(&tlt); text_free(&tl2); text_free(&tpre); text_free(&ttime);
    return hh;
}

/* a cage of bays with its head line ("יעדים" / "מחשב שיכפול 2" at the start,
 * the count at the end); the bays are drawn by the caller. Returns the y of
 * the first bay. */
double lc_cage(App *a, cairo_t *cr, Rect cage, const char *title, const char *count) {
    const Theme *t = a->theme;
    draw_fill_rrect(cr, cage, 6, t->surface); draw_border_rrect(cr, cage, 6, t->hair, 1);
    Text a1 = text_make(cr, FONT_SANS, 12, 400, title, 0, DIR_RTL), a2 = text_make(cr, FONT_SANS, 12, 400, count, 0, DIR_RTL);
    text_draw_r(cr, &a1, cage.x + cage.w - 14, cage.y + 10, t->muted); text_draw(cr, &a2, cage.x + 14, cage.y + 10, t->muted);
    text_free(&a1); text_free(&a2);
    return cage.y + 10 + 16 + 8;
}

/* #4645: .parts -- one card per partition of the image, the biggest 2.4 shares as the mockup's Windows. The local clone
 * (screens_lcrun.c, lc_part=), the cloner's "שיכפול במקביל" (wave_part=) and the capture draw this one strip; only the word
 * a finished partition says differs ("✓ הועתקה" / "✓ הועברה"). Returns the height it took (54), 0 = nothing to draw,
 * without the gap below. */
/* a partition's weight in the row: its used bytes, or its size when they were not measured (#1440) */
static long long layout_bytes(const LcPart *p) { return p->bytes >= 0 ? p->bytes : p->size; }

static void part_box(App *a, cairo_t *cr, Rect r, const LcPart *p, const char *done_word) {
    const Theme *t = a->theme; int done = !strcmp(p->state, "done"), now = !strcmp(p->state, "copy"), bad = !strcmp(p->state, "failed");
    draw_fill_rrect(cr, r, 4, bad ? t->danger_soft : t->surface);
    draw_border_rrect(cr, r, 4, now ? t->indigo : bad ? t->danger : t->hair, bad ? 3 : 1);
    double share = done ? 1 : now && p->bytes > 0 ? fmin(1, (double)p->in / (double)p->bytes) : 0;
    char head[64], st[48], d[160], b1[48], b2[48];
    snprintf(head, sizeof head, "%d · %s", p->idx, p->label);
    if (done) snprintf(st, sizeof st, "%s", done_word);
    else if (now && p->bytes < 0) lc_gb(st, sizeof st, (double)p->in);   /* #1440: no share of an unmeasured whole */
    else if (now) lc_pct(st, sizeof st, share);
    else if (bad) snprintf(st, sizeof st, "נכשלה"); else snprintf(st, sizeof st, "ממתינה");
    lc_gb(b1, sizeof b1, (double)p->bytes); lc_gb(b2, sizeof b2, (double)p->size);
    const char *fs = !strcmp(p->fs, "vfat") ? "FAT32" : !strcmp(p->fs, "ntfs") ? "NTFS" : p->fs[0] && strcmp(p->fs, "unknown") ? p->fs : NULL;
    if (!strcmp(p->fs, "swap")) snprintf(d, sizeof d, "swap · נוצרת מחדש");
    else if (!fs) snprintf(d, sizeof d, "ללא מ״ק · %s · מועתקת מלאה", b2);
    else if (p->bytes < 0) snprintf(d, sizeof d, "%s · %s · בשימוש: לא נמדד", fs, b2);   /* #1440 */
    else if (p->bytes < p->size) snprintf(d, sizeof d, "%s · %s בשימוש מתוך %s", fs, b1, b2);
    else snprintf(d, sizeof d, "%s · %s בשימוש", fs, b1);
    Text th = text_make(cr, FONT_SANS, 12, 600, head, 0, DIR_RTL), ts = text_make(cr, FONT_SANS, 12, 500, st, 0, DIR_RTL);
    Text td = text_make(cr, FONT_SANS, 11, 400, d, (int)(r.w - 24), DIR_RTL);
    text_align_start(&td);   /* #5225 */
    pango_layout_set_ellipsize(td.layout, PANGO_ELLIPSIZE_END); pango_layout_set_height(td.layout, 0);
    if (strcmp(p->fs, "swap") && (!fs || p->bytes >= 0) && pango_layout_is_ellipsized(td.layout)) {   /* #2903: a narrow card said "… בשימוש מתוך" -- the short line, whole */
        text_free(&td);
        if (!fs) snprintf(d, sizeof d, "%s · מועתקת מלאה", b2);
        else if (p->bytes < p->size) snprintf(d, sizeof d, "%s · %s מתוך %s", fs, b1, b2);
        else snprintf(d, sizeof d, "%s · %s", fs, b1);
        td = text_make(cr, FONT_SANS, 11, 400, d, (int)(r.w - 24), DIR_RTL);
        text_align_start(&td);   /* #5225 */
        pango_layout_set_ellipsize(td.layout, PANGO_ELLIPSIZE_END); pango_layout_set_height(td.layout, 0);
    }
    double right = r.x + r.w - 12;
    text_draw_r(cr, &th, right, r.y + 8, t->ink); text_draw(cr, &ts, r.x + 12, r.y + 8, t->muted);
    text_draw_r(cr, &td, right, r.y + 8 + th.h + 2, t->muted);
    Rect bar = { r.x + 12, r.y + r.h - 9 - 4, r.w - 24, 4 };
    draw_fill_rrect(cr, bar, 2, t->track);
    if (share > 0) draw_fill_rrect(cr, (Rect){ bar.x + bar.w * (1 - share), bar.y, bar.w * share, 4 }, 2, done ? t->led_ok : t->led_write);
    text_free(&th); text_free(&ts); text_free(&td);
}

double lc_parts_strip(App *a, cairo_t *cr, double x0, double xr, double y, const LcPart *p, int n, const char *done_word) {
    if (n <= 0) return 0;
    int bigi = 0; for (int i = 1; i < n; i++) if (layout_bytes(&p[i]) > layout_bytes(&p[bigi])) bigi = i;
    double shares = n - 1 + 2.4, unit = ((xr - x0) - 6 * (n - 1)) / shares, px = xr;
    for (int i = 0; i < n; i++) {
        double w = unit * (i == bigi ? 2.4 : 1);
        part_box(a, cr, (Rect){ px - w, y, w, 54 }, &p[i], done_word); px -= w + 6;
    }
    return 54;
}
