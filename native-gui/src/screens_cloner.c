#include <math.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "canceldlg.h"
#include "lcui.h"
#include "screens_rounds.h"
#include "he_time.h"   /* #1503 */

/* #1090 / mockup 10/10 ("מסך מחשב השיכפול"): one card per disk this cloner
 * FOUND -- a drawer of the round or a disk of the idle inventory -- not a
 * fixed three: cloner 1 has two SATA ports. Order is the physical SATA port,
 * never kernel device order. A card is as tall as what it has to say. */

typedef struct {
    int port;
    const Drawer *drawer;
    const IdleDisk *idle;
    const char *insert;   /* #3181: a production line's empty slot -- "הכנס דיסק" and the name the next disk takes */
    int ins_drawer;       /* its drawer from the agent's mapping (pline_insert=), 0 = not mapped */
} ClonerEntry;

static int entry_drawer(const ClonerEntry *e) {
    return e->insert && !e->drawer ? (e->ins_drawer > 0 ? e->ins_drawer : 0) :
           e->drawer ? eff_drawer(e->drawer->drawer, e->port) :
           e->idle ? eff_drawer(e->idle->drawer, e->port) : 0;
}

static int entry_after(const ClonerEntry *a, const ClonerEntry *b) {
    int ad = entry_drawer(a), bd = entry_drawer(b);
    if (ad && bd) return ad > bd;
    if (ad != 0) return 0;
    if (bd != 0) return 1;
    return a->port > b->port;
}

static int drawer_active(const Drawer *d) {   /* #3181: a disk the agent is on now -- the local truth wins over the server's slot */
    return !strcmp(d->state, "writing") || !strcmp(d->state, "verifying") || !strcmp(d->state, "asking") ||
           !strcmp(d->state, "waiting") || !strcmp(d->state, "replacing") || !d->state[0];
}

/* #3181 (Nadav 14/11): the production line's empty slots (pline_insert=). A slot the server reserved for the next
 * name is drawn as "הכנס דיסק": the row of the disk that left it, or a row of its own when the round never had a
 * disk there. A slot where the agent writes, checks or waits is the agent's -- no insert row over it. */
static int cloner_inserts(const State *s, ClonerEntry *out, int n) {
    if (!s->pl_on || s->ndrawers <= 0) return n;
    for (int k = 0; k < s->npl_insert; k++) {
        int port = s->pl_insert[k].port, busy = 0, at = -1;
        for (int i = 0; i < n; i++) {
            if (out[i].port != port || !out[i].drawer) continue;
            if (drawer_active(out[i].drawer)) busy = 1; else if (at < 0) at = i;
        }
        if (busy) continue;
        if (at < 0 && n <= MAX_DRAWERS) { at = n++; out[at] = (ClonerEntry){ port, NULL, NULL, NULL, 0 }; }
        if (at >= 0) { out[at].insert = s->pl_insert[k].name; out[at].ins_drawer = s->pl_insert[k].drawer; }
    }
    return n;
}

static int cloner_entries(const State *s, ClonerEntry *out) {
    int n = 0;
    if (s->ndrawers > 0) {
        for (int i = 0; i < s->ndrawers; i++)
            out[n++] = (ClonerEntry){ s->drawers[i].port, &s->drawers[i],
                                      idle_for_port(s, s->drawers[i].port), NULL, 0 };
        n = cloner_inserts(s, out, n);
    } else {
        for (int i = 0; i < s->nidisks; i++)
            out[n++] = (ClonerEntry){ s->idisks[i].port, NULL, &s->idisks[i], NULL, 0 };
    }
    for (int i = 1; i < n; i++) {
        ClonerEntry v = out[i]; int j = i;
        while (j > 0 && entry_after(&out[j - 1], &v)) { out[j] = out[j - 1]; j--; }
        out[j] = v;
    }
    return n;
}

static void entry_label(const State *s, const ClonerEntry *e, char *out, size_t n) {
    int bay = entry_drawer(e);
    if (bay > 0) cloner_slot_label(s, bay, out, n);
    else {
        const char *name = e->port >= 1 && e->port <= MAX_DRAWERS ? s->cslot_names[e->port - 1] : "";
        const char *conn = e->drawer ? e->drawer->conn : e->idle ? e->idle->conn : "";
        const char *dev = e->drawer ? e->drawer->dev : e->idle ? e->idle->dev : "";
        unmapped_label(name, conn, e->port, dev, out, n);
    }
}

/* The card's name (card_name): the operator's slot name, else "דיסק N" (#2980; was the connection, #2030). */
static void entry_card_name(const State *s, const ClonerEntry *e, char *out, size_t n) {
    int bay = entry_drawer(e);
    const char *conn = e->drawer && e->drawer->conn[0] ? e->drawer->conn : e->idle ? e->idle->conn : "";
    const char *name = "";
    if (bay > 0 && s->ncbays > 0 && bay <= s->ncbays) { name = s->cbays[bay - 1].name; if (!conn[0]) conn = s->cbays[bay - 1].conn; }
    else if (bay > 0 && s->ncbays == 0 && bay <= MAX_DRAWERS) name = s->cslot_names[bay - 1];
    else if (bay <= 0 && e->port >= 1 && e->port <= MAX_DRAWERS) name = s->cslot_names[e->port - 1];
    card_name(name, bay, conn, e->port, out, n);
}

/* Nadav 17/10 ("גרסה ב׳"): the screen is the local clone's progress screen
 * (screens_lcrun.c) -- a hero with the big percent, three metric boxes, and
 * a cage of rows, one per disk, drawn by lcbay.c. A drawer's row says its
 * state in words: writing, waiting for a SMART decision, skipped, failed,
 * done -- the first metal day showed "ממתינה לשידור" while the machine was
 * waiting for an answer, and a failed round said nothing but "אין פעולה". */
static int entry_kind(const State *s, const ClonerEntry *e) {
    const Drawer *d = e->drawer;
    if (e->insert) return BAY_INSERT;   /* #3181 */
    if (!d) return BAY_WAITING;
    /* #3270 (Nadav, metal 14/11): a drawer pulled mid-write is a state of the process -- grey, "pulled", and "returned" once its
     * disk is in a drawer again. It is a failure only when it is one: the round ended with it still out (the agent's `pulled`
     * word is not a verdict; once the end is recorded it reads as the failure it became). */
    if (!strcmp(d->state, "pulled") || !strcmp(d->state, "returned")) return s->end_kind != END_NONE ? BAY_FAILED : BAY_PULLED;
    if (!strcmp(d->state, "asking")) return BAY_SMART;   /* #1808/#1898: orange, waiting for the operator */
    if (!strcmp(d->state, "cancelled")) return BAY_CANCELED;                    /* #1386 */
    if (!strcmp(d->state, "writing") && d->cancel[0]) return BAY_CANCELING;
    if (!strcmp(d->state, "writing") || !strcmp(d->state, "verifying")) return BAY_WRITING;
    if (!strcmp(d->state, "done")) return BAY_DONE;
    if (!strcmp(d->state, "failed")) return BAY_FAILED;
    if (!strcmp(d->state, "skipped")) return BAY_SKIPPED;
    return BAY_WAITING;
}

static int entry_pct(const ClonerEntry *e) {
    const Drawer *d = e->drawer;
    if (e->insert) return -1;   /* #3181: the disk that was here is gone */
    if (d && !strcmp(d->state, "done")) return 100;
    if (!d || !d->total) return -1;
    int pct = (int)floor(100.0 * d->bytes / d->total);
    return pct > 100 ? 100 : pct;
}

/* #1857: snprintf cut a long line at a byte; drop the partial UTF-8 letter it may leave at the end
 * (a cut letter draws a replacement box). */
static void cut_to_whole_char(char *s) {
    size_t n = strlen(s), i = n;
    while (i && ((unsigned char)s[i - 1] & 0xC0) == 0x80) i--;   /* i - 1 = the last letter's first byte */
    if (!i) return;
    unsigned char c = (unsigned char)s[i - 1];
    size_t want = c >= 0xF0 ? 4 : c >= 0xE0 ? 3 : c >= 0xC0 ? 2 : 1;
    if (n - (i - 1) < want) s[i - 1] = 0;
}

static int pl_ready(const State *s, int port) {   /* #3181: pline_ready= -- only in a production line */
    for (int i = 0; s->pl_on && i < s->npl_ready; i++) if (s->pl_ready[i] == port) return 1;
    return 0;
}

static void entry_bay(const App *a, const ClonerEntry *e, LcBay *y) {
    const Theme *t = a->theme; const Drawer *d = e->drawer; const IdleDisk *idle = e->idle;
    memset(y, 0, sizeof *y);
    y->kind = entry_kind(&a->st, e);
    y->drawer = entry_drawer(e);
    if (y->kind == BAY_INSERT) {   /* #3181 (mockup c1): the empty drawer, and the name its next disk takes */
        snprintf(y->name, sizeof y->name, "%s", "הכנס דיסק");
        snprintf(y->sub, sizeof y->sub, "%s", "הדיסק הבא יקבל את השם");
        snprintf(y->line, sizeof y->line, "%s", "ממתין לדיסק");
        snprintf(y->pct, sizeof y->pct, "%s", e->insert); y->share = -1;
        return;
    }
    entry_card_name(&a->st, e, y->name, sizeof y->name);   /* #2980: "דיסק N", the title's name for it (card_name) */
    /* #2030: the size -- from the cused record (any disk, round or idle), else the idle inventory's;
     * the model when the idle inventory has it. Never the device name. */
    const CUsed *cu = cused_for_dev(&a->st, d ? d->dev : idle ? idle->dev : "");
    unsigned long long size = cu ? cu->size : idle ? idle->size : 0;
    if (size) {
        char sz[32], mi[96]; disk_size(size, sz, sizeof sz);
        if (idle && idle->model[0]) { bidi_isolate(idle->model, mi, sizeof mi); snprintf(y->sub, sizeof y->sub, "%s · %s", sz, mi); }
        else snprintf(y->sub, sizeof y->sub, "%s", sz);
    } else snprintf(y->sub, sizeof y->sub, "%s", d || idle ? "גודל הדיסק לא נקרא" : "לא זוהה דיסק בפורט הזה");
    /* #1857 (mockup 04): the disk's set and sticker lead the line, "קוריאים · xx-7 · 500 GB · ..."; no set = as it was */
    const char *set_label = disk_label_for_dev(&a->st, d ? d->dev : idle ? idle->dev : "");
    if (set_label[0]) { char lb[DISK_LABEL_MAX + 8], rest[sizeof y->sub];
        bidi_isolate(set_label, lb, sizeof lb); snprintf(rest, sizeof rest, "%s", y->sub);
        /* "500 GB" after a Hebrew run would read "GB 500": a known size keeps its own left-to-right isolate */
        int n = size ? snprintf(y->sub, sizeof y->sub, "%s · \xE2\x81\xA6%s\xE2\x81\xA9", lb, rest)
                     : snprintf(y->sub, sizeof y->sub, "%s · %s", lb, rest);
        if (n >= (int)sizeof y->sub) cut_to_whole_char(y->sub); }   /* a long set name: cut, never mid-letter */
    if (d || idle) {   /* #2030: before the write -- what it will erase; after -- what it wrote */
        int k = y->kind;
        if (k == BAY_DONE) card_used_text(USED_WRITTEN, d ? (long long)d->bytes : -1, y->used, sizeof y->used);
        else if (k == BAY_WRITING || k == BAY_FAILED || k == BAY_PULLED) card_used_text(USED_SO_FAR, d ? (long long)d->bytes : -1, y->used, sizeof y->used);
        else if (k == BAY_CANCELED || k == BAY_CANCELING) card_used_text(USED_NOW, -1, y->used, sizeof y->used);   /* its table is gone: nothing measured since */
        else card_used_text(USED_NOW, cu ? cu->used : -1, y->used, sizeof y->used);
    }
    /* the SMART the disk reported (#652), in words and in the one colour mapping:
     * green ok, grey unchecked (#2897), orange warn, yellow failed_last (#2848), red fail */
    if (idle) { if (!strcmp(idle->cause, "readonly")) snprintf(y->note_buf, sizeof y->note_buf, "%s", smart_he_why(idle->smart, idle->cause));   /* #1742 */
                else snprintf(y->note_buf, sizeof y->note_buf, "SMART %s", smart_he(idle->smart));
                y->toned = 1; y->tone = smart_color(t, idle->smart); y->note = y->note_buf; }
    int pct = entry_pct(e);
    if (pct >= 0 && y->kind != BAY_SKIPPED && y->kind < BAY_CANCELED) { snprintf(y->pct, sizeof y->pct, "%d%%", pct); y->share = pct / 100.0; }
    else { snprintf(y->pct, sizeof y->pct, "%s", "—"); y->share = -1; }
    switch (y->kind) {
    case BAY_SMART:   /* #1808/#1898: "asking" -- what was found, in the agent's words */
        y->pill = "ממתין להכרעה";
        snprintf(y->line, sizeof y->line, "%s", d->error[0] ? d->error : "ממתין להחלטת המפעיל");
        break;
    case BAY_WRITING:
        if (!strcmp(d->state, "verifying")) snprintf(y->line, sizeof y->line, "בודק את מה שנכתב…");
        else if (d->rate_bps > 0) { char r[48], ri[64], pw[64] = "כותב";
            snprintf(r, sizeof r, "%.0f MB/s", d->rate_bps / 1e6);
            /* #4645 (the approved mockup 17/10, screen 2): "כותב מחיצה 3 · Windows · 68 MB/s" -- the partition this drawer is in, from the strip's record */
            for (int k = 0; d->part > 0 && k < a->st.nwparts; k++)
                if (a->st.wparts[k].idx == d->part) snprintf(pw, sizeof pw, "כותב מחיצה %d · %s", d->part, a->st.wparts[k].label);
            bidi_isolate(r, ri, sizeof ri); snprintf(y->line, sizeof y->line, "%s · %s", pw, ri); }
        else if (d->rate_bps == 0) { char ri[32]; bidi_isolate("0 MB/s", ri, sizeof ri);   /* #2055: measured still */
            snprintf(y->line, sizeof y->line, "ממתין לזרם מהשרת · %s", ri); y->line_warn = 1; }   /* #3274: isolated, or it reads "MB/s 0" */
        else snprintf(y->line, sizeof y->line, "כותב · הקצב טרם נמדד");
        /* #2988, #3680 (the approved mockup 06-bay-states): the agent says this drawer stands -- drawer_stall= has which wait it is and
         * how long it stands. Orange, the pill says it, and the speed is "—": measured still, not the last one. Only the time that
         * has passed (Nadav 12/11, PR #2997, #3726): the agent's limit is never shown -- it is a number that mostly does not hold.
         * No record = it moves, and nothing here is drawn */
        if (strcmp(d->state, "verifying") && d->stall[0]) {
            char st[48] = "", w[32];
            if (d->stall_s >= 0) { he_secs(d->stall_s, w, sizeof w); snprintf(st, sizeof st, " %s", w); }
            if (!strcmp(d->stall, "waiting_net")) { snprintf(y->line, sizeof y->line, "הרשת נותקה — ממתין%s · הדיסק לא נמחק", st); y->pill = "ממתין לרשת"; }
            else { snprintf(y->line, sizeof y->line, "ממתין לדיסק…%s%s · מהירות —", st[0] ? " הכתיבה עומדת" : "", st); y->pill = "ממתין"; }
            y->flag = 1; y->line_warn = 0;
        }
        /* #4644 (Nadav 03/12, replaces R5's "מצטרף ומשלים" tag): a returned drawer that completes is a plain writing row -- its tag, its
         * rate, its one bar and its one time are the disk's -- and under the line, a second one: how many chunks it still lacks, falling
         * as they are written (drawerfill.sh _fl_tick). Gone at 0. A drawer that stands (the wait words above, or a measured 0 rate) is
         * not "completing": no line. #4658: the completion has no bar and no time of its own */
        if (d->fill && d->fill_missing > 0 && !strcmp(d->state, "writing") && !d->stall[0] && d->rate_bps != 0) {
            size_t n = strlen(y->line);
            snprintf(y->line + n, sizeof y->line - n, "\nמשלים: נשארו %lld חתיכות", d->fill_missing);
            y->line2 = 1;
        }
        break;
    case BAY_CANCELED: {
        /* #1386: grey like skipped, the bar empty -- the disk is empty now, not "16%" */
        char at[16] = ""; time_t w = (time_t)d->cancel_at; struct tm tm;
        if (w > 0 && localtime_r(&w, &tm)) strftime(at, sizeof at, " · %H:%M", &tm);
        y->pill = "בוטל"; y->toned = 0;
        snprintf(y->line, sizeof y->line, "בוטל %s%s · %s", d->cancel[0] ? d->cancel : "", at,
                 d->error[0] ? d->error : "טבלת המחיצות נמחקה, הדיסק יוצג ריק");
        y->line_warn = d->error[0] != 0;
        break; }
    case BAY_CANCELING:
        y->pill = "מבטל…"; y->toned = 0; y->share = -1;
        snprintf(y->line, sizeof y->line, "עוצר את הכתיבה ומוחק את טבלת המחיצות…");
        break;
    case BAY_DONE:
        /* #943: done with an error is a warning in the line, not a failed disk */
        y->pill = "הושלם";
        if (d->error[0]) { snprintf(y->line, sizeof y->line, "הושלם — %s", d->error); y->line_warn = 1; }
        /* #1907 (Nadav 22/10): written, not read back -- the server's check list did not come down */
        else if (d->rb_nolist) { snprintf(y->line, sizeof y->line, "הושלם · לא אומת — הרשימה לא הורדה"); y->line_warn = 1; }
        /* #2613: "נבדק" only for what the agent's verdict (readback.sh) says was read back; a verdict that is not there says nothing */
        else if (!strcmp(d->rb.verdict, "unverified")) { snprintf(y->line, sizeof y->line, "הושלם · לא אומת"); y->line_warn = 1; }
        else if (!strcmp(d->rb.verdict, "sampled")) snprintf(y->line, sizeof y->line, "הושלם · נבדק במדגם");
        else if (!strcmp(d->rb.verdict, "verified")) snprintf(y->line, sizeof y->line, "הושלם · נבדק");   /* lc_bay_readback below: "אומת — זהה לאימג׳" */
        else snprintf(y->line, sizeof y->line, "הושלם");
        break;
    case BAY_FAILED:
        y->pill = "נכשל";
        snprintf(y->line, sizeof y->line, "נכשל: %s", d->error[0] ? d->error : !strcmp(d->state, "failed") ? "סיבה לא ידועה" : "הדיסק נשלף ולא חזר בזמן");   /* #3270 */
        break;
    case BAY_PULLED:   /* #3270: grey, in the words of the process -- never "נכשל" while the disk may still come back */
        if (!strcmp(d->state, "returned")) { y->pill = "הוחזר"; snprintf(y->line, sizeof y->line, "הוחזר · ממתין להצטרפות"); }
        else { y->pill = "נשלף"; snprintf(y->line, sizeof y->line, "נשלף · ממתין להחזרה"); }
        break;
    case BAY_SKIPPED:
        y->pill = "דולג";
        snprintf(y->line, sizeof y->line, "דולג — %s", d->error[0] ? d->error : "הדיסק לא נכתב");
        break;
    default:
        snprintf(y->line, sizeof y->line, "%s", d && !strcmp(d->state, "replacing") ? "ממתין להחלפה" : "ממתין לשידור");
    }
    /* #2046 (mockup 11): the check after the write -- green over the blue, "אומת" only for a full read */
    if (d && strcmp(d->state, "writing")) lc_bay_readback(y, &d->rb, "לאימג׳", d->error);
    /* #3167 (Nadav 14/11): a note on a done drawer -- after its line, in the line's own grey; the row stays green */
    if (d && y->kind == BAY_DONE && d->note[0]) {
        size_t n = strlen(y->line);
        snprintf(y->line + n, sizeof y->line - n, " · %s", d->note);
        y->line2 = 1;
    }
    /* #1331 (mockup v2): the drawer's drivers, under its bar */
    if (d && d->drv_state[0]) lc_bay_drivers(y, d->drv_state, d->drv_detail, d->drv_boot, d->drv_bsvc, d->drv_berr);
    if (d && d->drv_lstate[0]) lc_bay_linux(y, d->drv_lstate, d->drv_lmod, d->drv_ldet);   /* #1331 T8 */
    /* #2024: this drawer holds the end -- highlighted, and its line is the agent's reason */
    int red = 0; const char *why = d ? end_problem_of(&a->st, d->dev, &red) : NULL;
    if (why) { y->flag = red ? 2 : 1; snprintf(y->line, sizeof y->line, "%s", why); }
    /* #3181 (mockup c1): a done disk the server counted removable -- the safe detach succeeded. The line says so;
     * the green "אפשר להוציא" only on a plain green done row (a done row with a warning keeps its tag and colour) */
    if (y->kind == BAY_DONE && pl_ready(&a->st, e->port)) {
        size_t u = strlen(y->line);
        snprintf(y->line + u, sizeof y->line - u, "%s", " · נותק בבטחה");
        if (!y->done_warn && !y->line_warn && !y->flag && y->drv_tone != DRV_BAD && y->drv_tone != DRV_WARN && y->drv_tone != DRV_LWARN) {
            y->pill = "אפשר להוציא"; y->ready = 1;
        }
    }
}

/* #1386: the drawers "בטל דיסק זה" can name -- writing now, not verifying, not
 * already asked -- in the screen's row order. A row's button is
 * HIT_BAY_CANCEL_BASE + its index here; its key is the drawer's number. */
int cloner_cancel_picks(const App *a, CancelPick *out, int max) {
    if (a->st.task_direct) return 0;   /* #2849: the build machine shows the cloners' drawers -- it cancels none of them */
    ClonerEntry entries[MAX_DRAWERS + 1]; int n = cloner_entries(&a->st, entries), k = 0;
    for (int i = 0; i < n && k < max; i++) {
        const ClonerEntry *e = &entries[i];
        if (entry_kind(&a->st, e) != BAY_WRITING || strcmp(e->drawer->state, "writing")) continue;
        CancelPick *p = &out[k++]; memset(p, 0, sizeof *p);
        snprintf(p->dev, sizeof p->dev, "%s", e->drawer->dev);
        entry_label(&a->st, e, p->label, sizeof p->label);
        p->drawer = entry_drawer(e);
        if (p->drawer > 0) snprintf(p->where, sizeof p->where, "מגירה %d%s%s", p->drawer,
                                    a->st.machine_name[0] ? " · " : "", a->st.machine_label);
        else snprintf(p->where, sizeof p->where, "%s", a->st.machine_name[0] ? a->st.machine_label : "מחשב השיכפול הזה");
        if (e->idle) { snprintf(p->model, sizeof p->model, "%s", e->idle->model); disk_size(e->idle->size, p->size, sizeof p->size); }
        p->pct = entry_pct(e);
    }
    return k;
}

/* #2054: a present-tense inventory, not a count of successes before the end. */
static void disk_count(char *out, size_t cap, int count, const char *one, const char *many) {
    if (!count) return;
    size_t used = strlen(out);
    snprintf(out + used, cap - used, "%s%d %s", used > strlen(RLM) ? " · " : "", count, count == 1 ? one : many);
}

/* #2067 (mockup 08, Nadav 24/10): the stream's outage in words, over the hero. Red while
 * the bytes stand (roundbeep.sh: no byte for 30 s), green for 5 s after they move again, and
 * then gone ("החלון הירוק צריך להופיע חמש שניות לעולם"). A moment the agent did not say is
 * left out of the sentence -- never a guess (principle 5). */
#define NET_BACK_SHOW_S 5
#define NET_FIXED_AGE_S 40   /* --png: the mockup's "לפני 40 שניות" */

static void span_words(long long sec, char *out, size_t n) {
    if (sec < 0) sec = 0;
    if (sec < 60)          he_secs(sec, out, n);   /* #1503: the singular lives in he_time.c */
    else if (sec < 120)    snprintf(out, n, "דקה");
    else if (sec < 3600)   snprintf(out, n, "%lld דקות", sec / 60);
    else if (sec < 7200)   snprintf(out, n, "שעה");
    else                   snprintf(out, n, "%lld שעות", sec / 3600);
}

/* The bar's two texts; returns 0 = no bar. Split from the drawing so a test reads them. */
static int net_texts(const App *a, char *title, size_t tn, char *body, size_t bn) {
    const State *s = &a->st; char w[48];
    long long now = (long long)time(NULL);
    if (s->net_kind == NET_LOST) {
        long long age = a->fixed_clock ? NET_FIXED_AGE_S : s->net_since >= 0 ? now - s->net_since : -1;
        if (age >= 0) { span_words(age, w, sizeof w); snprintf(title, tn, "הרשת נותקה לפני %s", w); }
        else snprintf(title, tn, "הרשת נותקה");
        size_t u = (size_t)snprintf(body, bn, "הזרם מהשרת עומד. הדיסקים מחכים ולא נמחקים.");
        if (s->net_ceiling > 0 && u < bn) {
            span_words(s->net_ceiling, w, sizeof w);
            snprintf(body + u, bn - u, " אם הקשר לא חוזר תוך %s, הסבב ייכשל.", w);
        }
        return 1;
    }
    if (s->net_kind == NET_BACK) {
        if (!a->fixed_clock && (s->net_at < 0 || now - s->net_at >= NET_BACK_SHOW_S)) return 0;
        if (s->net_away >= 0) { span_words(s->net_away, w, sizeof w); snprintf(title, tn, "הרשת חזרה אחרי %s", w); }
        else snprintf(title, tn, "הרשת חזרה");
        snprintf(body, bn, "הזרם ממשיך מאיפה שעצר.");
        return 1;
    }
    return 0;
}

/* .alert.bad / .alert.info of the mockup: 12/16 padding, a 24px disc at the start, a 15px
 * title over a 14px line. Returns the height it took (0 = none), without the gap below.
 * #2644: the build machine's restore card draws the same bar (screen_progress). */
double net_bar(App *a, cairo_t *cr, double x0, double xr, double y) {
    char title[96], body[320];
    if (!net_texts(a, title, sizeof title, body, sizeof body)) return 0;
    const Theme *t = a->theme; int bad = a->st.net_kind == NET_LOST;
    Rgb line = bad ? t->danger : t->led_ok, soft = bad ? t->danger_soft : t->success_soft;
    Rgb ink = bad ? t->danger_fg : t->success_ink;
    int tw = (int)(xr - x0 - 2 * 16 - 24 - 12);
    Text h = text_make(cr, FONT_SANS, 15, 600, title, tw, DIR_RTL), b = text_make(cr, FONT_SANS, 14, 400, body, tw, DIR_RTL);
    text_align_start(&h); text_align_start(&b);   /* #5225 */
    Rect r = { x0, y, xr - x0, 2 * 12 + h.h + b.h };
    draw_fill_rrect(cr, r, RADIUS_SM, soft); draw_border_rrect(cr, r, RADIUS_SM, line, 1);
    Rect disc = { xr - 16 - 24, y + 13, 24, 24 };
    draw_fill_rrect(cr, disc, 12, line);
    /* the mark is stroked, not a font glyph: the kiosk's fonts are the two Plex families only */
    cairo_save(cr); draw_set(cr, (Rgb){ 1, 1, 1 }); cairo_set_line_width(cr, 2.2);
    cairo_set_line_cap(cr, CAIRO_LINE_CAP_ROUND); cairo_set_line_join(cr, CAIRO_LINE_JOIN_ROUND);
    if (bad) {
        cairo_move_to(cr, disc.x + 12, disc.y + 6); cairo_line_to(cr, disc.x + 12, disc.y + 13); cairo_stroke(cr);
        cairo_arc(cr, disc.x + 12, disc.y + 17.5, 1.3, 0, 2 * M_PI); cairo_fill(cr);
    } else {
        cairo_move_to(cr, disc.x + 7, disc.y + 12.5); cairo_line_to(cr, disc.x + 10.5, disc.y + 16); cairo_line_to(cr, disc.x + 17, disc.y + 8.5);
        cairo_stroke(cr);
    }
    cairo_restore(cr);
    double tx = xr - 16 - 24 - 12;
    text_draw_r(cr, &h, tx, y + 12, ink); text_draw_r(cr, &b, tx, y + 12 + h.h, t->ink);
    double out = r.h; text_free(&h); text_free(&b);
    return out;
}

void screen_cloner(App *a, cairo_t *cr, double W, double H, double head_h) {
    const Theme *t = a->theme; const State *s = &a->st;
    ClonerEntry entries[MAX_DRAWERS + 1]; int n = cloner_entries(s, entries);
    /* #2849: a KVM switch passes no EDID, and the work's cloner came up at 800x600 / 640x480 -- the
     * drawers did not fit (no "נכתב עד כה", the third drawer under the status bar). Under 700px the
     * screen drops the summary tiles (the cage counts the disks, the label carries the speed) and
     * the spacing, so every drawer keeps its row. 768 and up: the approved layout, untouched. */
    const int compact = H < 700;
    double cw = fmin(980, W - 48), x0 = (W - cw) / 2, xr = x0 + cw, y = head_h + (compact ? 10 : 22);
    int nw = 0, nd = 0, nf = 0, ns = 0, nc = 0, ncg = 0, pend = 0, sum = 0, known = 0, eta = -1;   /* #1386: cancelled, cancelling */
    int verifying = 0, waiting = 0, asking = 0, unchecked_done = 0, npl = 0, nrt = 0;   /* #3270: pulled, returned */
    char pulled_name[SLOT_NAME_MAX + 64] = "";   /* display counts only; entry_kind is unchanged */
    RbSum rbs = { 0 };                    /* #2046: the check, across the rows */
    int unproven = 0, unver = 0;          /* #2613: done rows whose check the agent did not vouch for / said it did not make */
    long long rate = -1, moved = 0; unsigned long long most = 0, whole = 0; int stalled = 0;   /* #2055 */
    char names[200] = "", failed_name[SLOT_NAME_MAX + 64] = "", skipped_name[SLOT_NAME_MAX + 64] = "";
    char pdisk[SLOT_NAME_MAX + 64] = "";   /* #2347: the drawer that asks (#1808/#1898), by its own row */
    /* #1331: the drivers -- placed, not placed, no model; who may not boot, who boots without them */
    int dv_line = 0, dv_any = 0, dv_ok = 0, dv_no = 0, dv_nomodel = 0, dv_bad = 0, dv_warn = 0;
    char bad_name[SLOT_NAME_MAX + 64] = "", warn_name[SLOT_NAME_MAX + 64] = "";
    for (int i = 0; i < n; i++) {
        const ClonerEntry *e = &entries[i]; int k = entry_kind(s, e), pct = entry_pct(e);
        char nm[SLOT_NAME_MAX + 64]; entry_label(s, e, nm, sizeof nm);
        LcBay dg; entry_bay(a, e, &dg);
        if (dg.drv_tone) dv_line = 1;   /* #1331 T8: the Linux line needs the tall row, not the Windows summary */
        if (dg.drv_tone && dg.drv_tone <= DRV_BAD) {
            dv_any = 1; dv_ok += !strcmp(e->drawer->drv_state, "staged"); dv_no += dg.drv_tone == DRV_WARN;
            dv_nomodel += !strcmp(e->drawer->drv_detail, "no_model") && !strcmp(e->drawer->drv_state, "skipped");
            if (dg.drv_tone == DRV_BAD) { dv_bad++; snprintf(bad_name, sizeof bad_name, "%s", nm); }
            if (dg.drv_tone == DRV_WARN) { dv_warn++; snprintf(warn_name, sizeof warn_name, "%s", nm); }
        }
        if (k == BAY_WRITING) {
            size_t used = strlen(names);
            snprintf(names + used, sizeof names - used, "%s%s", nw ? " ול" : "ל", nm); nw++;
            if (e->drawer->rate_bps > 0 && rate < 0) rate = e->drawer->rate_bps;
            if (e->drawer->eta_s > eta) eta = e->drawer->eta_s;
            stalled += e->drawer->rate_bps == 0;
            if (e->drawer->moved > moved) moved = e->drawer->moved;
        }
        if (k == BAY_DONE) nd++;
        if (k == BAY_DONE && (dg.line_warn || dg.done_warn || dg.flag)) unchecked_done++;
        if (k == BAY_WRITING && !strcmp(e->drawer->state, "verifying")) verifying++;
        if (e->drawer && k != BAY_INSERT) rb_sum_add(&rbs, &e->drawer->rb, e->drawer->state);
        if (k == BAY_DONE) {
            const char *v = e->drawer->rb.verdict;
            unproven += strcmp(v, "verified") && strcmp(v, "sampled");
            unver += !strcmp(v, "unverified") || e->drawer->rb_nolist;
        }
        if (k == BAY_WAITING) waiting++;
        if (k == BAY_SMART) asking++;
        if (k == BAY_FAILED) { nf++; snprintf(failed_name, sizeof failed_name, "%s", nm); }
        if (k == BAY_PULLED) { if (!strcmp(e->drawer->state, "returned")) nrt++; else npl++; snprintf(pulled_name, sizeof pulled_name, "%s", nm); }
        if (k == BAY_SKIPPED) { ns++; snprintf(skipped_name, sizeof skipped_name, "%s", nm); }
        if (k == BAY_SMART) { pend = 1; snprintf(pdisk, sizeof pdisk, "%s", nm); }
        if (k == BAY_CANCELED) nc++;
        if (k == BAY_CANCELING) ncg++;
        if (pct >= 0 && (k == BAY_WRITING || k == BAY_DONE)) { sum += pct; known++; }
        if (e->drawer && k != BAY_INSERT && e->drawer->bytes > most) { most = e->drawer->bytes; whole = e->drawer->total; }
    }
    int ended = s->ndrawers > 0 && !nw && !pend && !ncg && nd + nf + ns + nc == n;
    /* #2046: every disk still writing-kind is in its check -- the screen is about the check (mockup 11) */
    const int checking = nw > 0 && verifying == nw && rbs.vbars > 0 && !pend && !ncg;   /* no count from the agent = the old screen, never an invented 0% */
    const int full = !strcmp(s->rb_mode, "full");

    /* #2067: the outage bar, over the hero; the cage below gives up the room (bh, further down) */
    double nbar = net_bar(a, cr, x0, xr, y);
    if (nbar > 0) y += nbar + 14;

    /* the hero */
    char label[512], title[300], s2[620], big[24], left[96], age[64], image[112];
    /* #2055: while writing, the age of the last progress -- not of the last redraw of this file */
    pace_age(nw && moved > 0 ? moved : s->updated, age, sizeof age);
    if (rate > 0) stalled = 0;            /* one drawer still moving: the stream is not standing */
    /* the name is an isolated run and the line opens with an RLM: a Latin-first
     * name ("Office 2024 — סטנדרט") made auto-dir turn the whole line LTR */
    bidi_isolate(s->cloner_image[0] ? s->cloner_image : "ממתין לשידור מהשרת", image, sizeof image);
    /* #2984: the build machine's direct send, before any cloner reports a drawer -- the source's own numbers fill the
     * hero (percent, speed, bytes, and the end from the clock), and the stage is said: no byte yet = still reading */
    const int src_only = s->task_direct && !n;
    long long elapsed = src_only && a->direct_t0 ? (long long)time(NULL) - a->direct_t0 : -1;
    if (src_only) {
        if (a->capture_rate_bps > 0) rate = (long long)a->capture_rate_bps;
        most = s->bytes; if (s->pct > 0 && s->bytes) whole = (unsigned long long)((double)s->bytes * 100.0 / s->pct);
        eta = s->cap_eta_s;   /* #3667 (G3): the end is the server's (task.estimate.eta_s), not a sum made here; -1 = not measured */
    }
    char speed[48] = "";
    if (compact && rate > 0) snprintf(speed, sizeof speed, " · \xE2\x81\xA6%.0f MB/s\xE2\x81\xA9", rate / 1e6);   /* the tile it came from is gone */
    char head[200], src[160];   /* #2849 (Nadav 11/11): the build machine's direct send -- the one difference is the title */
    direct_src_name(s, src, sizeof src);
    if (s->task_direct) snprintf(head, sizeof head, "הפצה ישירה · משדר את %s", src);   /* #2984: the drawer and model, not "sda" */
    else snprintf(head, sizeof head, "%s", "שיכפול במקביל");
    if (src_only && !s->cloner_image[0]) image[0] = 0;   /* no round yet: no image to name */
    snprintf(label, sizeof label, RLM "%s%s%s%s%s%s%s", head, image[0] ? " · " : "", image, speed, dv_any ? " · חבילת דרייברים לפי דגם המגירה" : "",
             age[0] ? " · " : "", age);
    snprintf(big, sizeof big, "%s", "—"); left[0] = 0;
    LcEta fe = { "", left, "", 0 };   /* #1843: what stands under the number; just `left` unless the writing branch adds an end */
    /* #2081 (mockup 03 section 2, Nadav 24/10: "המשכפל צריך להיראות כמו 1"): a held end of a round
     * is the drawers' list -- a title, one line of what was written, no summary cards, no big number */
    const int held_end = ended && n && s->end_kind != END_NONE && s->end_held;
    if (held_end && !pend) {
        snprintf(title, sizeof title, "הסבב הסתיים — %d מתוך %d נכתבו", nd, n);
        if (whole) snprintf(s2, sizeof s2, RLM "%s · \xE2\x81\xA6%.1f GB\xE2\x81\xA9", image, whole / 1e9);   /* LRI..PDI: "19.5 GB", not "GB 19.5" */
        else snprintf(s2, sizeof s2, RLM "%s", image);
        label[0] = big[0] = 0;
    } else if (pend) {
        snprintf(title, sizeof title, "ממתין להחלטה על %s", pdisk);
        snprintf(s2, sizeof s2, "הכתיבה לדיסק הזה מושהית עד שתחליטו, והוא לא נכתב.");
        snprintf(left, sizeof left, "ממתין לתשובה");
    } else if (!n && s->task_direct) {   /* #2849: the room was not read -- said, never "no disks" */
        snprintf(title, sizeof title, "%s", s->direct_unread ? "מצב המגירות לא נקרא מהשרת" : "ממתין למחשבי השיכפול");
        snprintf(s2, sizeof s2, "%s", s->direct_unread ? "השליחה ממשיכה. המגירות יוצגו כשהמצב שלהן ייקרא — אפשר לעקוב גם מהקונסולה."
                                                        : "המגירות יוצגו כשהמחשבים יצטרפו לסבב.");
        /* #2984: the stage in words -- before the first byte the source is still being read, not sent */
        if (!s->direct_unread) snprintf(title, sizeof title, "%s", s->bytes || s->pct > 0 ? "משדר — ממתין למחשבי השיכפול" : s->task == TASK_PENDING ? "מתחיל את השליחה" : "קורא את הדיסק לפני השידור");
        if (s->pct >= 0) snprintf(big, sizeof big, "%d%%", s->pct > 100 ? 100 : s->pct);
        if (eta >= 0 && eta < 60) snprintf(left, sizeof left, "פחות מדקה נותרה");
        else if (eta >= 0 && s->cap_eta_low_s >= 0 && s->cap_eta_high_s >= s->cap_eta_low_s && s->cap_eta_high_s >= 60) {
            /* #3667 (Nadav 01/12, "the time is shown as a range"): the server's range, worded and rounded as the room screen does; none = the figure */
            int lo_m = s->cap_eta_low_s / 60 > 1 ? s->cap_eta_low_s / 60 : 1, hi_m = (s->cap_eta_high_s + 59) / 60;
            if (hi_m < lo_m) hi_m = lo_m;
            if (lo_m == hi_m && hi_m == 1) snprintf(left, sizeof left, "נותרה בערך דקה");
            else if (lo_m == hi_m) snprintf(left, sizeof left, "נותרו בערך %d דקות", hi_m);
            else snprintf(left, sizeof left, "נותרו בערך %d עד %d דקות", lo_m, hi_m);
        }
        else if (eta >= 0) snprintf(left, sizeof left, "כ-%d דק' נותרו", (eta + 30) / 60);
        else snprintf(left, sizeof left, "%s", s->pct > 0 ? "הזמן שנותר טרם נמדד" : "");
    } else if (!n) {
        snprintf(title, sizeof title, "לא נמצאו דיסקים");
        snprintf(s2, sizeof s2, "המחשב הזה לא דיווח על דיסקים מחוברים. חברו דיסק והפעילו מחדש.");
    } else if (!s->ndrawers) {
        snprintf(title, sizeof title, "ממתין לשידור מהשרת");
        snprintf(s2, sizeof s2, "הדיסקים שלמטה ייכתבו כשהגל יצא.");
    } else if (ended && nf) {
        if (nf == 1) snprintf(title, sizeof title, "השיכפול הסתיים — %s נכשל", failed_name);
        else snprintf(title, sizeof title, "השיכפול הסתיים — %d דיסקים נכשלו", nf);
        snprintf(s2, sizeof s2, "%s", nd ? "הדיסקים שנכשלו אינם שמישים — כותבים אותם שוב בגל הבא." : "אף דיסק לא נכתב.");
        snprintf(big, sizeof big, "%d/%d", nd, n); snprintf(left, sizeof left, "דיסקים תקינים");
    } else if (ended) {
        snprintf(title, sizeof title, "%s", nd ? "השיכפול הסתיים — הדיסקים נכתבו" : "השיכפול הסתיים");
        snprintf(s2, sizeof s2, "%s", ns ? "דיסק שדולג נשאר כפי שהיה." : unver ? "כל היעדים נכתבו — אבל לא כולם נבדקו מול האימג׳."
                                       : unproven ? "כל היעדים נכתבו." : "כל היעדים נכתבו ונבדקו.");   /* #2613: "נבדקו" only on the agent's say */
        if (dv_bad || dv_warn) {   /* #1331: the disk that may not boot first, then the one without drivers */
            char b1[300] = "", b2[300] = "";
            if (dv_bad == 1) snprintf(b1, sizeof b1, "%s: דרייבר האחסון לא הוגדר לעלייה — הדיסק עלול לא לעלות.", bad_name);
            else if (dv_bad) snprintf(b1, sizeof b1, "%d דיסקים: דרייבר האחסון לא הוגדר לעלייה — הם עלולים לא לעלות.", dv_bad);
            if (dv_warn == 1) snprintf(b2, sizeof b2, "%s יעלה בלי דרייברים.", warn_name);
            else if (dv_warn) snprintf(b2, sizeof b2, "%d דיסקים יעלו בלי דרייברים.", dv_warn);
            snprintf(s2, sizeof s2, "%s%s%s", b1, b1[0] && b2[0] ? " " : "", b2);
        }
        if (nd) { snprintf(big, sizeof big, "100%%"); snprintf(left, sizeof left, "הסתיים"); }
    } else {
        if (nw) snprintf(title, sizeof title, "מעתיק %s%s", names, nw > 1 ? " במקביל" : "");
        else if (npl + nrt) snprintf(title, sizeof title, "%s%s", nrt && !npl ? "ממתין להצטרפות " : "ממתין להחזרת ", pulled_name);   /* #3270 */
        else snprintf(title, sizeof title, "ממתין לתחילת הזרם");
        if (nc || ncg) snprintf(s2, sizeof s2, "%s", nc ? "דיסק שבוטל — ריק עכשיו, וייכתב רגיל בסבב הבא. השאר ממשיכים."
                                                           : "מבטל דיסק אחד — השאר ממשיכים בלי עצירה.");   /* #1386 */
        else if (ns == 1) snprintf(s2, sizeof s2, "%s דולג. השאר ממשיכים.", skipped_name);
        else if (ns) snprintf(s2, sizeof s2, "%d דיסקים דולגו. השאר ממשיכים.", ns);
        else if (npl + nrt == 1) snprintf(s2, sizeof s2, nrt ? "%s הוחזר — ממתין להצטרפות. השאר ממשיכים." : "%s נשלף — ממתין להחזרה. השאר ממשיכים.", pulled_name);   /* #3270 */
        else if (npl + nrt) snprintf(s2, sizeof s2, "%d דיסקים נשלפו או הוחזרו — ממתינים. השאר ממשיכים.", npl + nrt);
        else if (s->pl_on) snprintf(s2, sizeof s2, s->pl_named ? "נכתבו %d מתוך %d שמות · נשארו %d" : "נכתבו %d מתוך %d · נשארו %d",
                                    s->pl_written, s->pl_target, s->pl_left);   /* #3181 (mockup c1): the production line's counter */
        else snprintf(s2, sizeof s2, "%s", s->task_direct ? "הזרם מהדיסק הזה נכתב לכל היעדים יחד." : "הזרם מהשרת נכתב לכל היעדים יחד.");   /* #2849 */
        if (s->pl_on) snprintf(title, sizeof title, "%s", "הכנס דיסק, חכה, הוצא");   /* #3181 (mockup c1): the line's own title */
        if (known) snprintf(big, sizeof big, "%d%%", sum / known);
        /* #3270 (Nadav 14/11): a standing stream keeps the end the agent still has -- the wave's average so far
         * (clonergui.sh) -- and says it stands beside it; "ממתין לזרם מהשרת" alone only when there is no end */
        if (eta >= 0) {
            if (s->eta_low_s >= 0 && s->eta_high_s >= s->eta_low_s && s->eta_high_s > 0) {
                /* #5042 (Nadav 01/12, "the time is shown as a range"): the server's range (wave_eta_range=), worded and rounded as the room screen
                 * does (the low end down, the high end up); none said (an old server, a wave not measured) = the figure below. No arithmetic here. */
                int lo_m = s->eta_low_s / 60 > 1 ? s->eta_low_s / 60 : 1, hi_m = (s->eta_high_s + 59) / 60;
                if (hi_m < lo_m) hi_m = lo_m;
                if (s->eta_high_s < 60) snprintf(left, sizeof left, "פחות מדקה נותרה");
                else if (lo_m == hi_m && hi_m == 1) snprintf(left, sizeof left, "נותרה בערך דקה");
                else if (lo_m == hi_m) snprintf(left, sizeof left, "נותרו בערך %d דקות", hi_m);
                else snprintf(left, sizeof left, "נותרו בערך %d עד %d דקות", lo_m, hi_m);
            } else if (eta < 60) snprintf(left, sizeof left, "פחות מדקה נותרה");
            else snprintf(left, sizeof left, "כ-%d דק' נותרו", (eta + 30) / 60);
            if (stalled && !s->fc_clock) snprintf(left + strlen(left), sizeof left - strlen(left), " (הזרם ממתין)");
        } else if (stalled) snprintf(left, sizeof left, "ממתין לזרם מהשרת");   /* #2055 */
        else if (nw) snprintf(left, sizeof left, "הזמן שנותר טרם נמדד");
        if (checking) {   /* #2046 (mockup 11): the check has the screen -- its own title, its own number */
            snprintf(title, sizeof title, "בודק את הדיסקים — %d מתוך %d %s", rbs.done, rbs.n, full ? "אומתו" : "נבדקו");
            snprintf(s2, sizeof s2, "הכתיבה הסתיימה. כל דיסק נקרא עכשיו בחזרה ומושווה לאימג׳.");
            if (rbs.bars) snprintf(big, sizeof big, "%d%%", (int)floor(100.0 * rbs.sum / rbs.bars + 1e-9)); else snprintf(big, sizeof big, "—");
            if (eta >= 0 && eta < 60) snprintf(left, sizeof left, "נבדק · פחות מדקה נותרה");
            else if (eta >= 0) snprintf(left, sizeof left, "נבדק · כ-%d דק' נותרו", (eta + 30) / 60);
            else snprintf(left, sizeof left, "נבדק");
        }
        /* #1843 (mockup 07/11): the expected end under the number -- only on the write's own screen; while the stream
         * stands, only the end the agent still measured (#3270), never history's. An HH:MM is drawn only when the server said its
         * clock is proven synced (#2144): a wrong hour is worse than none. The measured rate decides, as in the console;
         * history speaks until it is measured; with neither, the screen says why there is no estimate.
         * #4643 (Nadav 02/12): with the hour AND the minutes, the minutes are the big line (l2) and the hour the small
         * one under them (lc_hero_eta); history's hour alone (no minutes) and the no-estimate lines stay as they were. */
        /* #3270: while writing the end side keeps its room -- a stream that stops and starts moves nothing */
        fe.keep = !nw || checking ? LC_KEEP_NONE : s->fc_clock ? LC_KEEP_HOUR : LC_KEEP_LINES;   /* no hour room on an unproven clock (#2849) */
        if (nw && !checking && eta >= 0 && s->fc_clock) {   /* #3270: the end stays while the stream stands */
            clock_ago(a, -eta, fe.at, sizeof fe.at); fe.l1 = stalled ? "לפי הקצב הממוצע (הזרם ממתין)" : "לפי הקצב בפועל"; fe.l2 = left;
        } else if (nw && !checking && !stalled) {
            long long now = (long long)time(NULL);
            if (eta < 0 && rate < 0 && s->fc_clock && s->fc_at > now) {
                time_t w = (time_t)s->fc_at; struct tm tm;
                if (localtime_r(&w, &tm)) { strftime(fe.at, sizeof fe.at, "%H:%M", &tm); fe.l1 = "לפי היסטוריה · הקצב עוד לא נמדד"; fe.l2 = ""; }
            } else if (eta < 0 && rate < 0 && s->fc_nohist) {
                fe.l2 = "אין עדיין הערכת סיום (אין היסטוריה)";
            }
        }
    }
    y += lc_hero_eta(a, cr, x0, xr, y, label, title, s2, big, &fe, ended && nf && !held_end) + (compact ? 8 : 16);   /* #2081: the held end title is ink, the rows carry the red */

    /* .mets: speed, what was received, the disks, the time passed -- not on a held end (#2081: no summary cards) */
    double mw = (cw - 36) / 4, mh = held_end || compact ? -12 : 80;   /* #2980: four tiles, as mockup-gui-unified-1112 */
    char v1[48], v2[64], v3[512] = RLM, c3[240], v4[32];
    /* #2980 (Nadav 12/11): "זמן שעבר" as the build machine's room screen says it (screens_room.c) -- mm:ss since the
     * wave started, the server's start of it (wave_elapsed=, clonergui.sh / directgui.sh). Not said, or the write is
     * over: "—", as the room's tile once the wave stops running -- never a number that keeps counting after the end. */
    if (s->wave_elapsed >= 0 && !ended) snprintf(v4, sizeof v4, "%02d:%02d", s->wave_elapsed / 60, s->wave_elapsed % 60);
    else snprintf(v4, sizeof v4, "—");
    if (rate > 0) snprintf(v1, sizeof v1, "%.0f MB/s", rate / 1e6); else snprintf(v1, sizeof v1, "%s", stalled ? "0 MB/s" : nw ? "עוד לא נמדדה" : "—");
    if (whole) snprintf(v2, sizeof v2, "%.1f / %.1f GB", most / 1e9, whole / 1e9);
    else snprintf(v2, sizeof v2, "%s", most ? "" : "—");
    if (!whole && most) snprintf(v2, sizeof v2, "%.1f GB", most / 1e9);
    if (ended) snprintf(v3, sizeof v3, RLM "%d מתוך %d נכתבו", nd, n);
    else if (checking) {   /* #2046: "1 אומת · 2 בבדיקה · 1 נכשל" */
        disk_count(v3, sizeof v3, nd, full ? "אומת" : "נבדק", full ? "אומתו" : "נבדקו");
        disk_count(v3, sizeof v3, verifying, "בבדיקה", "בבדיקה");
    } else {
        disk_count(v3, sizeof v3, nw - verifying, "כותב", "כותבים");
        disk_count(v3, sizeof v3, verifying, "מאמת", "מאמתים");
        disk_count(v3, sizeof v3, waiting, "ממתין", "ממתינים");
        disk_count(v3, sizeof v3, asking, "ממתין להחלטה", "ממתינים להחלטה");
        disk_count(v3, sizeof v3, nd, "הושלם", "הושלמו");
    }
    disk_count(v3, sizeof v3, npl, "נשלף", "נשלפו");   /* #3270: grey words, not the red "נכשל" */
    disk_count(v3, sizeof v3, nrt, "הוחזר", "הוחזרו");
    disk_count(v3, sizeof v3, nf, "נכשל", "נכשלו");
    disk_count(v3, sizeof v3, ns, "דולג", "דולגו");
    disk_count(v3, sizeof v3, nc, "בוטל", "בוטלו");
    disk_count(v3, sizeof v3, ncg, "מבטל", "מבטלים");
    if (!n) snprintf(v3, sizeof v3, "%s", src_only ? "טרם הצטרפו" : "אין דיסקים");
    snprintf(c3, sizeof c3, "%s", !n ? (src_only ? s->direct_unread ? "מצב המגירות לא נקרא מהשרת" : "היעדים יופיעו כשהמחשבים יצטרפו" : "לא נמצאו דיסקים") : !nd ? (ended ? "אף דיסק לא נכתב" : "עוד לא הסתיים אף דיסק") : "");
    if (ended && unchecked_done) snprintf(c3, sizeof c3, "הכתיבה הסתיימה — ראו את ההערות במגירות");
    else if (ended && nd == 1 && !unproven) {   /* #2613: no "נבדקה" over a verdict that is not there */
        for (int i = 0; i < n; i++) if (entry_kind(s, &entries[i]) == BAY_DONE) {
            int bay = entry_drawer(&entries[i]);
            if (bay > 0) snprintf(c3, sizeof c3, "מגירה %d נכתבה ונבדקה", bay);
            else snprintf(c3, sizeof c3, "דיסק אחד נכתב ונבדק");
        }
    } else if (ended && nd > 1 && !unproven) snprintf(c3, sizeof c3, "%d דיסקים נכתבו ונבדקו", nd);
    if (ended && !nf && dv_any) {   /* #1331: only completed outcomes */
        char p1[32] = "", p2[32] = "", p3[32] = "";
        if (dv_ok) snprintf(p1, sizeof p1, "%d הונחו", dv_ok);
        if (dv_no) snprintf(p2, sizeof p2, "%s%d לא", p1[0] ? ", " : "", dv_no);
        if (dv_nomodel) snprintf(p3, sizeof p3, "%s%d בלי דגם", p1[0] || p2[0] ? ", " : "", dv_nomodel);
        snprintf(c3, sizeof c3, "דרייברים: %s%s%s", p1, p2, p3);   /* #2054: "נכתבו" is in the count above */
    }
    if (!held_end && !compact) {
    /* A mixed state may wrap; measure it before laying out all three tiles. */
    Text counts = text_make(cr, FONT_SANS, 19, 600, v3, (int)(mw - 28), DIR_RTL);
    text_align_start(&counts);   /* #5225 */
    Text caption = text_make(cr, FONT_SANS, 11, 400, c3, (int)(mw - 28), DIR_RTL);
    text_align_start(&caption);   /* #5225 */
    mh = fmax(mh, 30 + counts.h + caption.h + 12);
    text_free(&counts); text_free(&caption);
    if (checking) {   /* #2046: the check's speed (all the disks together) and the write that is behind us */
        if (rbs.rate > 0) snprintf(v1, sizeof v1, "%.0f MB/s", rbs.rate / 1e6); else snprintf(v1, sizeof v1, full ? "עוד לא נמדד" : "לא נמדד במדגם");   /* #3071: a sample has no read speed */
        lc_met(a, cr, (Rect){ xr - mw, y, mw, mh }, "קצב בדיקה", v1, "כל הדיסקים יחד", t->muted);
        lc_met(a, cr, (Rect){ xr - 2 * mw - 12, y, mw, mh }, "נכתב", v2, "הכתיבה הסתיימה בכל היעדים", t->muted);
    } else {
    char el[48] = "";
    if (elapsed >= 0) snprintf(el, sizeof el, "זמן שעבר %02lld:%02lld", elapsed / 60, elapsed % 60);   /* #2984: the clock the round's tile has */
    lc_met(a, cr, (Rect){ xr - mw, y, mw, mh }, "מהירות", v1, src_only && el[0] ? el : rate > 0 ? "הקצב שנמדד בדיסק הזה" : stalled ? "ממתין לזרם מהשרת" : "",
           stalled ? t->warn : t->muted);   /* #2055: the stream stands -- orange, the write is not stopped */
    lc_met(a, cr, (Rect){ xr - 2 * mw - 12, y, mw, mh }, src_only ? "נקראו מהמקור" : "התקבלו", v2, whole ? "בזרם הדחוס" : "", t->muted);
    }
    lc_disks_met(a, cr, (Rect){ xr - 3 * mw - 24, y, mw, mh }, v3, c3);
    lc_met(a, cr, (Rect){ x0, y, mw, mh }, "זמן שעבר", v4, "", t->muted);   /* #2980 */
    }
    y += mh + 12;
    { double nbh = sb_nic_banner(a, cr, x0, y, cw); if (nbh > 0) y += nbh + 12; }   /* #3776 (mockup 1119 clone-pci): between the cards and the table, above the "מהירות" it explains */
    /* #4645 (Nadav 02/12): the partitions' strip of the local clone -- one card per partition, "✓ הועברה" on the ones every writing disk holds.
     * Not on a held end (no summary there) and not on a small screen (the drawers' rows need the height, as the local clone's) */
    if (!held_end && !compact && n && s->nwparts) y += lc_parts_strip(a, cr, x0, xr, y, s->wparts, s->nwparts, "✓ הועברה") + 12;

    /* the cage -- #2849: on the build machine's direct send, one per cloner (cloner_group=), its name on it */
    double foot_h = compact ? 24 : 40;
    int ngr = s->ncgroups > 0 ? s->ncgroups : 1;
    double room = H - N_STATUS_H - foot_h - 16 - y - ngr * (10 + 16 + 8 + 10) - (ngr - 1) * 12 - (n > ngr ? (n - ngr) * 10 : 0);
    double bh = dv_line ? LC_BAY_DRV_H : LC_BAY_H;   /* #1331: the row with its drivers line */
    if (n && n * bh > room) bh = fmax(compact ? (n <= 3 ? 48 : 30) : 56, floor(room / n));   /* #2849: lcbay.c keeps a short row whole */
    int ci = 0;                                       /* #1386: the row's index among the cancel picks */
    for (int gi = 0; n && gi < ngr; gi++) {
        int gn = 0, gw = 0, gd = 0;
        for (int i = 0; i < n; i++) {
            int grp = entries[i].drawer ? entries[i].drawer->group : -1;
            if (s->ncgroups && grp != gi) continue;
            gn++; gw += entry_kind(s, &entries[i]) == BAY_WRITING; gd += entry_kind(s, &entries[i]) == BAY_DONE;
        }
        if (!gn) continue;
        Rect cage = { x0, y, cw, 10 + 16 + 8 + gn * bh + (gn - 1) * 10 + 10 };
        char cnt[96]; snprintf(cnt, sizeof cnt, ended ? "%d מתוך %d נכתבו" : checking ? "%d מתוך %d בבדיקה" : "%d מתוך %d כותבים",
                               ended ? (s->ncgroups ? gd : nd) : (s->ncgroups ? gw : nw), s->ncgroups ? gn : n);   /* #1331 mockup v2; #2046 */
        if (!s->ncgroups && (nc || ncg)) { size_t u = strlen(cnt);    /* #1386: "1 מתוך 2 כותבים · 1 בוטל" */
            if (nc) u += snprintf(cnt + u, sizeof cnt - u, " · %d בוטל", nc);
            if (ncg && u < sizeof cnt) snprintf(cnt + u, sizeof cnt - u, " · %d מבטל", ncg); }
        char ctitle[96];
        if (s->ncgroups) snprintf(ctitle, sizeof ctitle, "מחשב שיכפול %s", s->cgroups[gi]);
        else snprintf(ctitle, sizeof ctitle, "%s", "יעדים");
        double by = lc_cage(a, cr, cage, ctitle, cnt);
        for (int i = 0; i < n; i++) {
            int grp = entries[i].drawer ? entries[i].drawer->group : -1;
            if (s->ncgroups && grp != gi) continue;
            LcBay g; entry_bay(a, &entries[i], &g);
            if (g.kind == BAY_WRITING && entries[i].drawer && !strcmp(entries[i].drawer->state, "writing") && !s->task_direct) {
                g.act = "בטל…"; g.act_hit = HIT_BAY_CANCEL_BASE + ci++;
                if (g.drawer > 0 && g.drawer < 10) { snprintf(g.act_key_buf, sizeof g.act_key_buf, "%d", g.drawer); g.act_key = g.act_key_buf; }
            } else if (!entries[i].drawer && entries[i].idle) {
                g.act = "איזו מגירה זו?";
                g.act_hit = HIT_IDENTIFY_BASE + (int)(entries[i].idle - s->idisks);   /* #1966: by index -- port 0 = not mapped */
            }
            lc_bay_draw(a, cr, (Rect){ x0 + 10, by, cw - 20, bh }, &g); by += bh + 10;
        }
        y = cage.y + cage.h + 12;
    }

    /* the line under the cage. The count to power-off and "כבה עכשיו" at the
     * end of a task are drawn over every screen (fix/end-of-task-power, #1560);
     * here only the words. */
    char note[160];
    if (s->idle_poweroff_at > 0) {
        long long l = s->idle_poweroff_at - (long long)time(NULL); if (l < 0) l = 0;
        char secs[32]; he_secs(l, secs, sizeof secs);
        snprintf(note, sizeof note, "המחשב יכבה בעוד %s — כל מקש מבטל.", secs);
    } else snprintf(note, sizeof note, "%s", ended ? (s->task_direct ? "השליחה למגירות הסתיימה." : "הסבב הסתיים במחשב הזה.")
                    : cloner_cancel_picks(a, (CancelPick[MAX_DRAWERS + 1]){ 0 }, MAX_DRAWERS + 1)
                    ? "כשל ביעד אחד לא עוצר את האחרים. לבטל דיסק — המקש של המגירה." : "כשל ביעד אחד לא עוצר את האחרים.");
    /* #2081 (mockup 03, Nadav 24/10): a held end (#2024) -- "כבה את המחשב" is the
     * screen's own button, as on the local clone's result; the bar says only why */
    double ow = 0;
    if (s->end_kind != END_NONE && s->end_held) {
        /* #2081 (mockup 03): on the held end the button opens the row under the list (RTL: the right), no note */
        ow = lc_btn(a, cr, held_end ? xr : x0 + lc_btn_width(cr, "כבה את המחשב", "Enter"), y, 40, "כבה את המחשב", "Enter",
                    BTN_PRIMARY, HIT_END_NOW, 0) + 16;
        a->end_off_own = 1;
        if (held_end) return;
    }
    Text fm = text_make(cr, FONT_SANS, 13, 400, note, (int)(cw - ow), DIR_RTL);
    text_align_start(&fm);   /* #5225 */
    text_draw_r(cr, &fm, xr, y + 8, ended && nf ? t->danger_fg : t->muted); text_free(&fm);
}
