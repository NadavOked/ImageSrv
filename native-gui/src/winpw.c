/* #3058 (mockup 19, approved by Nadav 01/12) -- the Windows password reset in two steps:
 *   1. the partition (the same radio cards as every part: picker), "המשך" runs win-users on it;
 *   2. the user, picked from the list win-users printed (chntpw -l), then the red confirm window.
 * This file is the part with no drawing: reading the users out of the tool's text. The cards are drawn in
 * screens_tools.c, the clicks and keys are tools_nav.c, the two runs are main.c. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "tools.h"

int tool_is_winuser(const Tool *t) { return !strncmp(t->args, "winuser:", 8); }

void winpw_reset(App *a) {
    a->nwinpw_users = 0; a->winpw_step = 0; a->winpw_user_sel = -1; a->winpw_listing = 0;
}

static void trim_ends(char *s) {
    char *b = s; while (*b == ' ') b++;
    size_t n = strlen(b); while (n && b[n - 1] == ' ') n--;
    memmove(s, b, n); s[n] = 0;
}

/* a name that can travel as DEV:USER in a tool-run record: the bridge lets only A-Za-z0-9_./:@- through, and
 * a ':' or '/' would break the record's own split */
static int name_travels(const char *s) {
    if (!*s) return 0;
    for (; *s; s++) if (!strchr("_.@-", *s) && !(*s >= '0' && *s <= '9') && !(*s >= 'a' && *s <= 'z') && !(*s >= 'A' && *s <= 'Z')) return 0;
    return 1;
}

/* One table row of `chntpw -l`:  | 03e9 | student    | ADMIN  | dis/lock |   (RID | name | admin? | lock?).
 * The header row ("| RID -|---- Username ----|") has no hex RID and is skipped, so is every other line. */
static int user_row(const char *line, WinUser *u) {
    if (line[0] != '|') return 0;
    char buf[300]; strncpy(buf, line, sizeof buf - 1); buf[sizeof buf - 1] = 0;
    char *f[6]; int n = 0;
    for (char *p = buf; n < 6; ) { f[n++] = p; char *bar = strchr(p, '|'); if (!bar) break; *bar = 0; p = bar + 1; }
    if (n < 5) return 0;                       /* "" | rid | name | admin | lock | "" */
    for (int i = 1; i <= 4; i++) trim_ends(f[i]);
    if (strlen(f[1]) != 4 || strspn(f[1], "0123456789abcdefABCDEF") != 4 || !f[2][0]) return 0;
    memset(u, 0, sizeof *u);
    strcpy(u->rid, f[1]);
    strncpy(u->name, f[2], sizeof u->name - 1);
    u->admin = strstr(f[3], "ADMIN") != NULL;
    const char *st = strstr(f[4], "dis/lock") ? "חשבון מושבת או נעול" : strstr(f[4], "*BLANK*") ? "בלי סיסמה" : "יש סיסמה";
    snprintf(u->state, sizeof u->state, "%s%s", u->admin ? "מנהל · " : "", st);
    u->ok = name_travels(u->name);
    return 1;
}

/* The users of the finished win-users run: the lines of a->tool_out. Returns how many were read; 0 = none --
 * the caller says "could not read", never "no users" (principle 5). */
int winpw_parse(App *a) {
    a->nwinpw_users = 0;
    for (int i = 0; i < a->tool_nlines && a->nwinpw_users < MAX_WINPW_USERS; i++)
        if (user_row(a->tool_out + a->tool_line_off[i], &a->winpw_users[a->nwinpw_users])) a->nwinpw_users++;
    a->winpw_user_sel = -1;
    return a->nwinpw_users;
}

/* The win-users run asked for by "המשך" has ended (screens_tools.c, result_take). Users read -> step 2 of the
 * reset tool. rc 0 with no user row is NOT "no users": the output could not be read as a table -- orange,
 * said. Any other rc stays what the tool said. Either way the screen is the reset tool again. */
void winpw_listed(App *a) {
    a->winpw_listing = 0;
    if (a->winpw_blank < 0 || a->winpw_blank >= a->ntools) return;
    a->tool_sel = a->winpw_blank;
    if (a->tool_rc == 0 && winpw_parse(a) > 0) { a->winpw_step = 1; a->tools_view = TOOLS_CONFIRM; a->tool_error[0] = 0; return; }
    if (a->tool_rc == 0) {
        char *all = malloc(TOOL_OUT_MAX + 256);   /* the tool's own lines, then one more that says what the GUI could not do */
        if (all) {
            size_t n = 0;
            for (int i = 0; i < a->tool_nlines && n < TOOL_OUT_MAX; i++) n += (size_t)snprintf(all + n, TOOL_OUT_MAX + 256 - n, "%s" "\n", a->tool_out + a->tool_line_off[i]);
            snprintf(all + n, 256, "לא נקרא אף משתמש מהטבלה של הכלי, ולכן לא נעשה דבר. אפשר לנסות מחיצה אחרת.");
            tool_output_set(a, all); free(all);
        }
        a->tool_rc = 2;   /* "לא הצלחנו לבדוק" -- orange, never green */
    }
    a->winpw_step = 0;
}

/* #3058 + #3993: the reset's partition cards are the installs the agent found (tool-winparts), not every partition
 * of the machine -- and nobody types a path. Any other tool picks from tool-parts as before. */
const ToolPart *tool_pick_parts(const App *a, int *n, int *ok) {
    int w = a->tool_sel >= 0 && a->tool_sel < a->ntools && tool_is_winuser(&a->tools[a->tool_sel]);
    *n = w ? a->nwin_parts : a->ntool_parts; *ok = w ? a->win_parts_ok : a->tool_parts_ok;
    return w ? a->win_parts : a->tool_parts;
}

/* Exactly one Windows found: it is already chosen (Nadav 02/12). Two or more, or none: the operator chooses. Only
 * on step 1 and only while nothing is chosen -- a choice already made is never taken back. */
void winpw_preselect(App *a) {
    int n, ok;
    if (a->tool_sel < 0 || a->tool_sel >= a->ntools || !tool_is_winuser(&a->tools[a->tool_sel])) return;
    tool_pick_parts(a, &n, &ok);
    if (a->winpw_step == 0 && ok && n == 1 && a->tool_part_sel < 0) a->tool_part_sel = 0;
}
