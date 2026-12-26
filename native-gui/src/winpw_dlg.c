/* #5030 (mockup native.html p7/p8, approved by Nadav 10/12): "קבע סיסמה חדשה…" of the Windows reset -- the red window.
 *   the question, the red warning (what a new password deletes), two password fields (F4 shows both), the live
 *   "same / not the same" line, the red button -- off until both are typed and equal -- and "ביטול". No typed word (#1270).
 * The passwords live in App.winpw_new / winpw_again, are never printed or logged, and are wiped when the window closes.
 * The run itself (the file, the record) is winpw_set_run in main.c. */
#include <math.h>
#include <string.h>
#include "tools.h"
#include "widgets.h"
#include "screens_rounds.h"
#include "draw.h"
#include "theme.h"

/* main.c has the real winpw_set_run. This weak no-op is only what the screen-driver tests link (they build every
 * source file of src/ except main.c); the strong one in main.c wins in the real binary. */
__attribute__((weak)) void winpw_set_run(App *a) { (void)a; }

int winpw_set_can(const App *a) {
    return a->tool_sel >= 0 && a->tool_sel < a->ntools && tool_is_winuser(&a->tools[a->tool_sel]) && a->winpw_step == 1 &&
           a->winpw_user_sel >= 0 && a->winpw_user_sel < a->nwinpw_users && a->winpw_users[a->winpw_user_sel].ok;
}

/* memset that the compiler may not drop: a password must really leave memory */
static void wipe(char *p, size_t n) { volatile char *v = p; while (n--) *v++ = 0; }

void winpw_dlg_close(App *a) {
    wipe(a->winpw_new, sizeof a->winpw_new); wipe(a->winpw_again, sizeof a->winpw_again);
    a->winpw_dlg = 0; a->winpw_dfocus = 0; a->winpw_show = 0;
    if (a->focus == HIT_WINPW_NEW || a->focus == HIT_WINPW_AGAIN) a->focus = 0;
}

void winpw_dlg_open(App *a) {
    if (!winpw_set_can(a)) return;
    winpw_dlg_close(a);
    a->tool_error[0] = 0; a->winpw_dlg = 1; a->focus = HIT_WINPW_NEW;
}

int winpw_dlg_match(const App *a) { return a->winpw_new[0] && !strcmp(a->winpw_new, a->winpw_again); }

static char *cur(App *a, size_t *n) {
    if (a->winpw_dfocus) { *n = sizeof a->winpw_again; return a->winpw_again; }
    *n = sizeof a->winpw_new; return a->winpw_new;
}

/* chntpw reads the new password as one line of text: printable ASCII only (the field is English-only, like every
 * password field of the GUI) -- a Hebrew letter or a control character is not typed */
static void type_char(App *a, int ch) {
    size_t n; char *b = cur(a, &n); size_t l = strlen(b);
    if (ch >= 0x20 && ch <= 0x7e && l + 1 < n) { b[l] = (char)ch; b[l + 1] = 0; }
}
static void erase_char(App *a) { size_t n; char *b = cur(a, &n); size_t l = strlen(b); if (l) b[l - 1] = 0; }
static void set_focus(App *a, int second) { a->winpw_dfocus = second; a->focus = second ? HIT_WINPW_AGAIN : HIT_WINPW_NEW; }

/* a field of the window: the label above, the dots (or the text) inside, "F4 הצג" / "F4 הסתר" at its end */
static double field_row(App *a, cairo_t *cr, double x, double y, double w, const char *label, const char *val, int id, int bad) {
    const Theme *t = a->theme;
    Text l = text_make(cr, FONT_SANS, 13, 600, label, 0, DIR_RTL);
    text_draw_r(cr, &l, x + w, y, t->ink); y += l.h + 4; text_free(&l);
    Rect f = { x, y, w, N_FIELD_H };
    draw_field(a, cr, f, val, !a->winpw_show, NULL, id);
    if (bad) draw_border_rrect(cr, f, t->radius_sm, t->danger, 1);
    Text e = text_make(cr, FONT_SANS, 12, 500, a->winpw_show ? "F4 הסתר" : "F4 הצג", 0, DIR_RTL);
    Rect er = { f.x + 8, f.y + (f.h - 24) / 2, e.w + 16, 24 };   /* the left end: the dots start from the right (RTL) */
    text_draw(cr, &e, er.x + 8, er.y + (er.h - e.h) / 2, t->action_fg); hit_add(a, er, HIT_WINPW_EYE); text_free(&e);
    return y + N_FIELD_H;
}

void winpw_dlg_draw(App *a, cairo_t *cr, double W, double H) {
    if (!a->winpw_dlg || !winpw_set_can(a)) return;
    const Theme *t = a->theme; double usable = H - N_STATUS_H;
    char title[200], who[100];
    bidi_isolate(a->winpw_users[a->winpw_user_sel].name, who, sizeof who);
    snprintf(title, sizeof title, "לקבוע סיסמה חדשה ל-%s?", who);
    int typed2 = a->winpw_again[0] != 0, same = winpw_dlg_match(a);
    double dw = fmin(540, W - 64), inner = dw - 56;
    Text h = rtl_block_make(cr, 20, 600, title, inner);
    Text wh = text_make(cr, FONT_SANS, 14, 600, "שימו לב: פעולה הרסנית", 0, DIR_RTL);
    Text wb = rtl_block_make(cr, 14, 400, "סיסמה חדשה מוחקת את הסיסמאות והמפתחות השמורים של המשתמש (דפדפן, Wi-Fi, הצפנת קבצים). ניקוי סיסמה אינו מוחק אותם.", inner - 28);
    const char *msg = !typed2 ? "" : same ? "הסיסמאות זהות." : "הסיסמאות לא זהות. הכפתור יידלק כשיהיו זהות.";
    Text m = rtl_block_make(cr, 12, 400, msg, inner);
    double fh = 13 * 1.4 + 4 + N_FIELD_H, wbox = 10 + wh.h + 2 + wb.h + 10;
    double dh = 28 + h.h + 8 + wbox + 16 + fh + 12 + fh + 8 + (msg[0] ? m.h : 16) + 16 + N_BUTTON_H + 28;
    cairo_rectangle(cr, 0, 0, W, usable); draw_set_a(cr, (Rgb){0,0,0}, .55); cairo_fill(cr);
    a->nhits = 0; a->clip_on = 0;                  /* modal: only its own hits */
    Rect box = { (W - dw) / 2, fmax(8, (usable - dh) / 2), dw, dh };
    draw_fill_rrect(cr, box, t->radius, t->surface); draw_border_rrect(cr, box, t->radius, t->hair, 1);
    double right = box.x + box.w - 28, x = box.x + 28, y = box.y + 28;
    text_draw_r(cr, &h, right, y, t->ink); y += h.h + 8;
    Rect wr = { x, y, inner, wbox };
    draw_fill_rrect(cr, wr, t->radius_sm, t->danger_soft); draw_border_rrect(cr, wr, t->radius_sm, t->danger, 1);
    text_draw_r(cr, &wh, right - 14, y + 10, t->danger_fg); text_draw_r(cr, &wb, right - 14, y + 10 + wh.h + 2, t->ink); y += wbox + 16;
    y = field_row(a, cr, x, y, inner, "סיסמה חדשה", a->winpw_new, HIT_WINPW_NEW, 0) + 12;
    y = field_row(a, cr, x, y, inner, "הקלידו שוב", a->winpw_again, HIT_WINPW_AGAIN, typed2 && !same) + 8;
    if (msg[0]) { text_draw_r(cr, &m, right, y, same ? t->success_ink : t->danger_fg); y += m.h; } else y += 16;
    y += 16;
    Text go = btn_label(cr, "קבע סיסמה"), no = btn_label(cr, "ביטול");
    double gw = btn_width(&go), nw = btn_width(&no);
    draw_btn(a, cr, (Rect){ x, y, gw, N_BUTTON_H }, &go, same ? BTN_DANGER : BTN_OFF, HIT_WINPW_GO);
    draw_btn(a, cr, (Rect){ x + gw + N_ACTION_GAP, y, nw, N_BUTTON_H }, &no, BTN_PLAIN, HIT_WINPW_NO);
    text_free(&h); text_free(&wh); text_free(&wb); text_free(&m); text_free(&go); text_free(&no);
}

int winpw_dlg_modal(App *a, const Event *e) {
    if (!a->winpw_dlg) return 0;
    if (!winpw_set_can(a)) { winpw_dlg_close(a); return 0; }
    if (e->type == UIEV_KEY) {
        if (e->key == KEYSYM_ESC) winpw_dlg_close(a);
        else if (e->key == KEYSYM_ENTER) { if (winpw_dlg_match(a)) winpw_set_run(a); else if (!a->winpw_dfocus && a->winpw_new[0]) set_focus(a, 1); }
        else if (e->key == KEYSYM_TAB || e->key == KEYSYM_BACKTAB) set_focus(a, !a->winpw_dfocus);
        else if (e->key == KEYSYM_BACKSPACE) erase_char(a);
        else if (e->key == KEYSYM_F4) a->winpw_show = !a->winpw_show;
        return 1;
    }
    if (e->type == UIEV_CHAR) { type_char(a, e->ch); return 1; }
    if (e->type == UIEV_CLICK) {
        a->ptr_x = e->x; a->ptr_y = e->y;
        int id = app_hit(a, e->x, e->y);
        if (id == HIT_WINPW_NEW) set_focus(a, 0);
        else if (id == HIT_WINPW_AGAIN) set_focus(a, 1);
        else if (id == HIT_WINPW_EYE) a->winpw_show = !a->winpw_show;
        else if (id == HIT_WINPW_NO) winpw_dlg_close(a);
        else if (id == HIT_WINPW_GO && winpw_dlg_match(a)) winpw_set_run(a);
        return 1;
    }
    return e->type != UIEV_MOVE ? 1 : (a->ptr_x = e->x, a->ptr_y = e->y, 1);
}
