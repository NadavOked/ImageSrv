/* #649 -- the toolbox's keys and clicks, mockup 14 page 2's table:
 *   arrows       the tiles (five a row, the first at the right) / the rows of a list
 *   Enter        opens the tile, the tool; runs it on the run view
 *   PgUp PgDn    a page of a list (eight tools), or of the tool's text
 *   a letter, /  the search over every category, with the letter typed
 *   Esc          one step back; on the home: out of the toolbox
 *   F3           out of the toolbox from anywhere in it (Nadav 31/10) -- main.c
 * What needs the bridge (the list, a run) goes back to main.c as an action. */
#include <string.h>
#include "tools.h"
#include "utf8.h"

/* the one tool with a wizard of its own (#2804) */
static int is_wizard(const App *a) { return a->tool_sel >= 0 && a->tool_sel < a->ntools && !strcmp(a->tools[a->tool_sel].id, "photorec"); }

void tools_enter(App *a) {
    a->tools_view = a->tool_running && a->tool_sel >= 0 ? (is_wizard(a) ? TOOLS_WIZARD : TOOLS_OUTPUT) : TOOLS_HOME;   /* a run still going: its card */
    a->tool_searching = 0; a->tool_q[0] = 0; a->tool_row = 0; a->tool_error[0] = 0;
    if (a->tool_tile < 0 || a->tool_tile >= TOOL_NCATS || !tools_cat_count(a, a->tool_tile)) a->tool_tile = tools_first_tile(a);
    a->focus = 0;
}

static void open_cat(App *a, int cat) {
    a->tool_tile = a->tool_cat = cat; a->tools_view = TOOLS_CAT; a->tool_row = 0;
    a->tool_searching = 0; a->tool_q[0] = 0;
}

static void search_start(App *a) { a->tool_searching = 1; a->tool_row = 0; a->focus = HIT_TOOL_SEARCH; a->tools_view = TOOLS_HOME; }
static void search_stop(App *a) { a->tool_searching = 0; a->tool_q[0] = 0; a->tool_row = 0; a->focus = 0; }

/* back from a tool: to the list it was opened from -- the search, or its category */
static void back_to_list(App *a) {
    a->tools_view = a->tool_searching ? TOOLS_HOME : TOOLS_CAT;
    a->tool_error[0] = 0; a->focus = a->tool_searching ? HIT_TOOL_SEARCH : 0;
}

static int list_len(const App *a) { int tmp[MAX_TOOLS]; return tools_list_now(a, tmp); }

static int open_row(App *a) {
    int items[MAX_TOOLS], n = tools_list_now(a, items);
    if (a->tool_row < 0 || a->tool_row >= n) return TA_NONE;
    a->tool_sel = items[a->tool_row];
    return TA_OPEN;
}

static void page(App *a, int dir) {
    int n = list_len(a), per = a->tool_per_page > 0 ? a->tool_per_page : 8;
    int r = (a->tool_row / per + dir) * per;
    if (r < 0) r = 0;
    if (r >= n) return;
    a->tool_row = r;
}

static int arg_kind(const Tool *t) { return !strncmp(t->args, "disk:", 5) ? 1 : !strncmp(t->args, "part:", 5) ? 2 : tool_is_winuser(t) ? 4 : tool_is_partfile(t) ? 5 : t->args[0] ? 3 : 0; }

/* #3058: on step 2 of the Windows password reset, back is one step back (the partition), not out of the tool */
static int winpw_users_step(const App *a) { return a->tool_sel >= 0 && tool_is_winuser(&a->tools[a->tool_sel]) && a->winpw_step == 1; }

/* ↑ ↓ on the run view walk the disks or the partitions */
static void pick_step(App *a, int step) {
    const Tool *t = &a->tools[a->tool_sel];
    int kind = arg_kind(t);
    if (kind == 1) {
        ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int n = tools_disks(a, d, MAX_DISKS + LC_MAX_DISKS);
        if (!n) return;
        if (tool_multi(t) && n >= 2) {   /* #3995: -1 is the "all the disks" row, above the first disk */
            int s = a->tool_disk_sel + step;
            a->tool_disk_sel = s < -1 ? -1 : s >= n ? n - 1 : s;
            return;
        }
        int s = a->tool_disk_sel < 0 ? (step > 0 ? 0 : n - 1) : a->tool_disk_sel + step;
        a->tool_disk_sel = s < 0 ? 0 : s >= n ? n - 1 : s;
    } else if (kind == 4 && a->winpw_step == 1) {
        int n = a->nwinpw_users, s = a->winpw_user_sel < 0 ? (step > 0 ? 0 : n - 1) : a->winpw_user_sel + step;
        if (n) a->winpw_user_sel = s < 0 ? 0 : s >= n ? n - 1 : s;
    } else if (kind == 2 || kind == 4 || kind == 5) {
        int n, ok; tool_pick_parts(a, &n, &ok);   /* #3058: the reset walks the Windows installs that were found */
        if (!ok || !n) return;
        int s = a->tool_part_sel < 0 ? (step > 0 ? 0 : n - 1) : a->tool_part_sel + step;
        a->tool_part_sel = s < 0 ? 0 : s >= n ? n - 1 : s;
    }
}

static void type_into(char *buf, size_t n, int cp) { utf8_append(buf, n, cp); }
static void erase_last(char *buf) {
    size_t len = strlen(buf);
    while (len > 0) { len--; if ((buf[len] & 0xC0) != 0x80) break; }   /* whole UTF-8 char */
    buf[len] = 0;
}

/* #3995: tick / untick a disk (i >= 0) or every disk (i = -1: all ticked -> none, else all) of a destructive tool */
static void disk_tick(App *a, int i) {
    ToolDisk d[MAX_DISKS + LC_MAX_DISKS]; int n = tools_disks(a, d, MAX_DISKS + LC_MAX_DISKS);
    unsigned long long all = n >= 64 ? ~0ULL : (1ULL << n) - 1;
    if (i < 0) a->tool_disk_mask = (a->tool_disk_mask & all) == all ? 0 : all;
    else if (i < n) a->tool_disk_mask ^= 1ULL << i;
    a->tool_disk_sel = i; a->tool_error[0] = 0;
}

static int multi_view(const App *a) {
    return a->tools_view == TOOLS_CONFIRM && a->tool_sel >= 0 && a->tool_sel < a->ntools &&
           arg_kind(&a->tools[a->tool_sel]) == 1 && tool_multi(&a->tools[a->tool_sel]);
}

static int nav_click(App *a, int hit) {
    if (hit == HIT_TOOL_DISK_ALL && multi_view(a)) { disk_tick(a, -1); return TA_NONE; }
    if (multi_view(a) && hit >= HIT_TOOL_DISK_BASE && hit < HIT_TOOL_DISK_BASE + MAX_DISKS + LC_MAX_DISKS) { disk_tick(a, hit - HIT_TOOL_DISK_BASE); return TA_NONE; }
    if (a->tools_view == TOOLS_WIZARD && hit >= HIT_PRW_ROW && hit <= HIT_PRW_AGAIN) {
        int r = prw_click(a, hit);
        if (r == TA_BACK) { back_to_list(a); return TA_NONE; }
        return r;
    }
    if (hit >= HIT_TOOL_CAT_BASE && hit < HIT_TOOL_CAT_BASE + TOOL_NCATS) { open_cat(a, hit - HIT_TOOL_CAT_BASE); return TA_NONE; }
    if (hit >= HIT_TOOL_BASE && hit < HIT_TOOL_BASE + MAX_TOOLS) {
        int items[MAX_TOOLS], n = tools_list_now(a, items), i = hit - HIT_TOOL_BASE;
        for (int k = 0; k < n; k++) if (items[k] == i) a->tool_row = k;
        a->tool_sel = i;
        return TA_OPEN;
    }
    if (hit >= HIT_TOOL_DISK_BASE && hit < HIT_TOOL_DISK_BASE + MAX_DISKS + LC_MAX_DISKS) { a->tool_disk_sel = hit - HIT_TOOL_DISK_BASE; return TA_NONE; }
    if (hit >= HIT_TOOL_PART_BASE && hit < HIT_TOOL_PART_BASE + MAX_TOOL_PARTS) { a->tool_part_sel = hit - HIT_TOOL_PART_BASE; return TA_NONE; }
    if (hit >= HIT_WINPW_USER_BASE && hit < HIT_WINPW_USER_BASE + MAX_WINPW_USERS) { a->winpw_user_sel = hit - HIT_WINPW_USER_BASE; return TA_NONE; }
    if (hit >= HIT_TOOL_PAGE_BASE && hit < HIT_TOOL_PAGE_BASE + MAX_TOOLS) {
        int per = a->tool_per_page > 0 ? a->tool_per_page : 8, r = (hit - HIT_TOOL_PAGE_BASE) * per;
        if (r < list_len(a)) a->tool_row = r;
        return TA_NONE;
    }
    switch (hit) {
    case HIT_TOOL_EXIT:   return TA_EXIT;
    case HIT_TOOL_SEARCH: if (!a->tool_searching) search_start(a); break;
    case HIT_TOOL_CLEAR:  search_stop(a); break;
    case HIT_TOOL_ARG:    a->focus = HIT_TOOL_ARG; break;
    case HIT_TOOL_RUN:    return TA_RUN;
    case HIT_WINPW_SET:   winpw_dlg_open(a); break;   /* #5030 */
    case HIT_TOOL_AGAIN:  return TA_AGAIN;
    case HIT_TOOL_LIST:
        if (a->tools_view == TOOLS_CAT) a->tools_view = TOOLS_HOME;
        else if (a->tools_view == TOOLS_CONFIRM && winpw_users_step(a)) { a->winpw_step = 0; a->tool_error[0] = 0; }
        else if (!a->tool_running) back_to_list(a);
        break;
    case HIT_TOOL_DOWN:
        if (a->tools_view == TOOLS_OUTPUT) a->tool_scroll += 8; else page(a, 1);
        break;
    case HIT_TOOL_UP:
        if (a->tools_view == TOOLS_OUTPUT) { a->tool_scroll -= 8; if (a->tool_scroll < 0) a->tool_scroll = 0; }
        else page(a, -1);
        break;
    }
    return TA_NONE;
}

static int nav_char(App *a, const Event *e) {
    int cp = a->lang_he ? e->he : e->ch;
    switch (a->tools_view) {
    case TOOLS_HOME: case TOOLS_CAT:
        if (!a->tool_searching) {                 /* a letter or '/' opens the search, with the letter */
            if (e->ch <= ' ') return TA_NONE;
            search_start(a);
            if (e->ch == '/') return TA_NONE;
        }
        type_into(a->tool_q, sizeof a->tool_q, cp);
        a->tool_row = 0;
        break;
    case TOOLS_WIZARD: if (cp == ' ') { int r = prw_key(a, 0, ' '); return r == TA_BACK ? (back_to_list(a), TA_NONE) : r; } break;
    case TOOLS_CONFIRM:                           /* the argument is one English word for a shell tool */
        if (multi_view(a) && e->ch == ' ') { disk_tick(a, a->tool_disk_sel); break; }   /* #3995: Space ticks the row the cursor is on */
        if (a->focus == HIT_TOOL_ARG) type_into(a->tool_arg, sizeof a->tool_arg, e->ch);
        break;
    default: break;
    }
    return TA_NONE;
}

static int nav_key(App *a, int key) {
    if (key == KEYSYM_LAYOUT) { a->lang_he = !a->lang_he; return TA_NONE; }   /* #1245: Alt+Shift */
    if (a->tools_view == TOOLS_WIZARD) {
        int r = prw_key(a, key, 0);
        if (r == TA_BACK) { back_to_list(a); return TA_NONE; }
        return r;
    }
    switch (a->tools_view) {
    case TOOLS_HOME:
        if (key == KEYSYM_ESC) { if (a->tool_searching) { search_stop(a); return TA_NONE; } return TA_EXIT; }
        if (a->tool_searching) {
            int n = list_len(a);
            if (key == KEYSYM_BACKSPACE) { erase_last(a->tool_q); a->tool_row = 0; }
            else if (key == KEYSYM_DOWN && a->tool_row + 1 < n) a->tool_row++;
            else if (key == KEYSYM_UP && a->tool_row > 0) a->tool_row--;
            else if (key == KEYSYM_PGDN) page(a, 1);
            else if (key == KEYSYM_PGUP) page(a, -1);
            else if (key == KEYSYM_ENTER) return open_row(a);
            return TA_NONE;
        }
        if (key == KEYSYM_ENTER && a->tool_tile >= 0) open_cat(a, a->tool_tile);
        else if (key == KEYSYM_UP || key == KEYSYM_DOWN || key == KEYSYM_LEFT || key == KEYSYM_RIGHT)
            a->tool_tile = tools_tile_step(a, a->tool_tile, key);
        return TA_NONE;
    case TOOLS_CAT: {
        int n = list_len(a);
        if (key == KEYSYM_ESC) a->tools_view = TOOLS_HOME;
        else if (key == KEYSYM_DOWN && a->tool_row + 1 < n) a->tool_row++;
        else if (key == KEYSYM_UP && a->tool_row > 0) a->tool_row--;
        else if (key == KEYSYM_PGDN) page(a, 1);
        else if (key == KEYSYM_PGUP) page(a, -1);
        else if (key == KEYSYM_ENTER) return open_row(a);
        return TA_NONE;
    }
    case TOOLS_CONFIRM:
        if (key == KEYSYM_ESC && winpw_users_step(a)) { a->winpw_step = 0; a->tool_error[0] = 0; }
        else if (key == KEYSYM_ESC) back_to_list(a);
        else if (key == KEYSYM_ENTER) return TA_RUN;
        else if (key == KEYSYM_F2 && winpw_users_step(a)) winpw_dlg_open(a);   /* #5030: "קבע סיסמה חדשה…" */
        else if (key == KEYSYM_DOWN) pick_step(a, 1);
        else if (key == KEYSYM_UP) pick_step(a, -1);
        else if (key == KEYSYM_BACKSPACE && a->focus == HIT_TOOL_ARG) erase_last(a->tool_arg);
        return TA_NONE;
    case TOOLS_OUTPUT:
        if (a->tool_running) return key == KEYSYM_ESC ? TA_EXIT : TA_NONE;   /* the run goes on; its card waits */
        if (key == KEYSYM_ESC || key == KEYSYM_ENTER) back_to_list(a);
        else if (key == KEYSYM_PGDN || key == KEYSYM_DOWN) a->tool_scroll += key == KEYSYM_PGDN ? 8 : 1;
        else if (key == KEYSYM_PGUP || key == KEYSYM_UP) { a->tool_scroll -= key == KEYSYM_PGUP ? 8 : 1; if (a->tool_scroll < 0) a->tool_scroll = 0; }
        return TA_NONE;
    case TOOLS_WIZARD: break;   /* handled above */
    }
    return TA_NONE;
}

int tools_nav(App *a, const Event *e, int hit) {
    if (e->type == UIEV_CLICK) return nav_click(a, hit);
    if (e->type == UIEV_CHAR) return nav_char(a, e);
    if (e->type == UIEV_KEY) return nav_key(a, e->key);
    return TA_NONE;
}

/* The status bar's keys -- the keys this file acts on now, nothing it ignores */
const char *tools_status_keys(const App *a) {
    if (a->tools_view == TOOLS_WIZARD) return prw_status_keys(a);
    switch (a->tools_view) {
    case TOOLS_HOME:
        return a->tool_searching ? "Esc  ניקוי החיפוש    ↑ ↓  מעבר    PgUp PgDn  עמוד    Enter  פתיחה    Alt+Shift  שפה    F3  יציאה"
                                 : "Esc  חזרה    ← → ↑ ↓  מעבר    Enter  פתיחה    הקלדה  חיפוש    F3  יציאה";
    case TOOLS_CAT:
        return "Esc  חזרה    ↑ ↓  מעבר    PgUp PgDn  עמוד    Enter  פתיחה    /  חיפוש    F3  יציאה";
    case TOOLS_CONFIRM: {
        int k = a->tool_sel >= 0 && a->tool_sel < a->ntools ? arg_kind(&a->tools[a->tool_sel]) : 0;
        if (multi_view(a)) return "Esc  חזרה    ↑ ↓  מעבר    Space  סימון    Enter  הרץ    F3  יציאה";
        if (k == 4) return a->winpw_step == 1 ? "Esc  חזרה    ↑ ↓  בחירה    Enter  אפס סיסמה    F2  קבע סיסמה חדשה    F3  יציאה" : "Esc  חזרה    ↑ ↓  בחירה    Enter  המשך    F3  יציאה";
        return k == 1 || k == 2 || k == 5 ? "Esc  חזרה    ↑ ↓  בחירה    Enter  הרץ    F3  יציאה" : "Esc  חזרה    Enter  הרץ    F3  יציאה";
    }
    case TOOLS_OUTPUT:
        return a->tool_running ? "Esc / F3  יציאה מהארגז — הכלי ממשיך לרוץ"
                               : "Esc / Enter  חזרה לכלים    PgUp PgDn  גלילה    F3  יציאה";
    case TOOLS_WIZARD: break;   /* above */
    }
    return "F3  יציאה";
}
