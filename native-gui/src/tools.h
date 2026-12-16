/* #649 (mockup 14, approved by Nadav 31/10): the toolbox's pieces shared by
 * screens_tools.c (the files, the run view and the result), screens_tools_home.c
 * (the entry button, the home's tiles and search, a category's list) and
 * tools_nav.c (the keys and clicks). ui.h has the data. */
#ifndef IMAGESRV_TOOLS_H
#define IMAGESRV_TOOLS_H
#include <cairo.h>
#include "input.h"
#include "text.h"
#include "ui.h"

/* The ten categories of mockup 14 page 2, in its order: the closed vocabulary
 * of the tools file's domain field. A domain the GUI does not know is shown
 * under "other" -- never dropped. */
enum { TCAT_DISK, TCAT_WIPE, TCAT_NET, TCAT_WINDOWS, TCAT_BOOT, TCAT_HW, TCAT_RECOVER,
       TCAT_SEC, TCAT_OTHER, TCAT_COMBO, TOOL_NCATS };
typedef struct { const char *key, *title, *situation; } ToolCat;
extern const ToolCat TOOL_CATS[TOOL_NCATS];
int tool_cat_of(const Tool *t);
int tools_cat_count(const App *a, int cat);
int tools_cat_list(const App *a, int cat, int *out);   /* indices into a->tools, file order */
int tools_search(const App *a, int *out);              /* the tools whose title or description has tool_q */
int tools_list_now(const App *a, int *out);            /* what the list on screen shows: the category or the search */
int tools_tile_step(const App *a, int from, int key);  /* the tile an arrow moves to (5 a row, the first at the right) */
int tools_first_tile(const App *a);                    /* -1 = no category has a tool */

/* The entry (mockup 14 page 1): 0 = no button here, 1 = the button works,
 * 2 = it is drawn grey and F3 does nothing (a write is running). Asked of the
 * screen under the toolbox, so app_route can close it when the write starts. */
int tools_entry(const App *a, Screen under);
/* "כלים F3" in the top bar at x (its left edge); returns its width */
double draw_tools_btn(App *a, cairo_t *cr, double x, int state);
double tools_hbtn_width(cairo_t *cr);

/* .n-btn (38px): the right edge in, the width out; key = its .kbd chip or NULL */
enum { TB_PLAIN, TB_PRIMARY, TB_DANGER, TB_OFF, TB_GHOST_DANGER, TB_SAFE };   /* safe = ink words, ink line: the usual, non-destructive choice beside a red one (#5030) */   /* ghost = red words and a red line, no fill: the button that OPENS a destructive confirm (01/12) */
double tools_btn(App *a, cairo_t *cr, double x_right, double y, const char *label, const char *key, int kind, int id);
double tools_btn_w(cairo_t *cr, const char *label, const char *key);
/* risk words and the tag box (console .risk) */
const char *tool_risk_word(int level);
double tool_tag(App *a, cairo_t *cr, double x_right, double cy, int level, const char *word);   /* returns its width */
/* #3058 (mockup 19): the two-step Windows password reset -- winpw.c reads the users out of win-users' text */
int tool_is_winuser(const Tool *t);                /* its args are winuser:<label> */
void winpw_reset(App *a);                          /* back to step 1, no users */
int winpw_parse(App *a);                           /* the users of the finished win-users run (tool_out); 0 = none read */
void winpw_listed(App *a);                         /* the win-users run ended: step 2 -- or the card that says why not (screens_tools.c) */
/* the partitions the open tool picks from: tool-parts, or -- for the Windows reset -- only those a Windows install was found on */
const ToolPart *tool_pick_parts(const App *a, int *n, int *ok);
void winpw_preselect(App *a);                      /* exactly one Windows found, on step 1 with nothing chosen: it is chosen */
/* #5030 (mockup native.html p7/p8): "קבע סיסמה חדשה…" -- the window with the two password fields (winpw_dlg.c) */
int winpw_set_can(const App *a);                   /* step 2, a user chosen whose name can travel: the button is on */
void winpw_dlg_open(App *a);                       /* opens the window (only when winpw_set_can) */
void winpw_dlg_close(App *a);                      /* closes it and wipes both passwords */
int winpw_dlg_match(const App *a);                 /* both typed, the same: the red button is on */
void winpw_dlg_draw(App *a, cairo_t *cr, double W, double H);
int winpw_dlg_modal(App *a, const Event *e);       /* 1 = the event was the window's */
void winpw_set_run(App *a);                        /* main.c: write the file, send tool-run set:DEV:USER, wipe */
/* the disks a disk:<label> argument picks from: the build machine's disk=, else the
 * local clone's lc_disk=, else the cloner's idle drawers -- whatever this screen has */
typedef struct { char dev[32], label[SLOT_NAME_MAX + 16], model[80], on[200]; unsigned long long size; } ToolDisk;
int tools_disks(const App *a, ToolDisk *out, int max);
/* #3995: a destructive tool that takes a disk takes several -- checkboxes, "all", one dialog. 1 = this tool. */
int tool_multi(const Tool *t);
int tool_disks_ticked(const App *a, int n);   /* how many of the first n disks are ticked */
/* the #1270 dialog's words for such a tool, every ticked disk named; 0 = not such a tool (screens.c keeps its own) */
int tools_multi_dialog(const App *a, char *title, size_t tn, char *what, size_t wn, char *list, size_t ln, char *ok, size_t on);
/* a one-line text cut with "…" to w px, or a block of at most <lines> lines */
Text tools_line(cairo_t *cr, Font f, double px, int weight, const char *s, double w, int lines);
/* the shared column: x0..x0+cw, the title row (crumb, h1, sub, side) -- returns the y under it */
double tools_col(double W, double *x0, double *cw, int wide);
double tools_title(App *a, cairo_t *cr, double x0, double cw, double y, const char *crumb, const char *h1,
                   const char *sub, int level_tag, int esc_btn);

void tools_home_view(App *a, cairo_t *cr, double W, double H, double head_h);
void tools_cat_view(App *a, cairo_t *cr, double W, double H, double head_h);
/* a list of tools with its pager (a category, or the search's results) */
void tools_list_draw(App *a, cairo_t *cr, double x0, double cw, double y, double bottom, const int *items, int n, int with_cat);

/* tools_nav.c: the toolbox's keys and clicks. What needs the bridge comes back
 * to main.c as an action (it owns the records); the rest is done here. */
enum { TA_NONE, TA_EXIT, TA_OPEN, TA_RUN, TA_AGAIN,
       TA_WIZ_RUN,    /* the photorec wizard asks main.c to send prw.started_arg */
       TA_WIZ_STOP,   /* ... and to send tool-stop|photorec */
       TA_BACK };     /* ... or to go back to the list the tool was opened from */
int tools_nav(App *a, const Event *e, int hit);   /* hit = the click's id, -1 for a key */
void tools_enter(App *a);
/* screens_tools.c, shared with the photorec wizard (screens_photorec.c, #2804) */
void tools_pick_row(App *a, cairo_t *cr, Rect r, const char *title, const char *detail, const char *size,
                    const char *small, int sel, int red, int id, int check, int cursor);
double dest_box(App *a, cairo_t *cr, double x0, double cw, double y, const char *rec);
const char *dest_rec(const char *l, char *buf, size_t n);
/* screens_photorec.c */
void prw_view(App *a, cairo_t *cr, double W, double H, double head_h);
void prw_open(App *a);                           /* the tool photorec was opened: the resume question, or step 1 */
int prw_click(App *a, int hit);                  /* -> TA_* */
int prw_key(App *a, int key, int ch);            /* ch = the typed character, ' ' marks the focused row */
const char *prw_status_keys(const App *a);
void prw_sample(App *a, int step);               /* --png: the mockup's own sample */                         /* the toolbox opens: the home, the first tile */
const char *tools_status_keys(const App *a);      /* the status bar's keys for the view on screen */

int tool_is_partfile(const Tool *t);              /* #3058: its args are partfile:<label> -- a partition card, and a path typed under it */

/* #2558 (mockup 20): the security / monitoring agents a capture found, as the orange box with its table */
int agents_note_parse(const char *error, AgentsNote *out);   /* 1 = the error holds the agents sentence; out->rest = the rest of it */
double agents_box(App *a, cairo_t *cr, double x0, double y, double w, const AgentsNote *n, int draw);   /* its height */
#endif
