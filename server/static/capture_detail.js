/* פירוט קליטה חי (#1505) — אותו מידע שמסך מחשב הבנייה מציג: קצב, מחיצות (תפקיד, מערכת קבצים,
   בשימוש / גודל, מצב), שלב, דחיסה, זמן שעבר וזמן שנותר.

   #2974: אחוז וזמן משוערים ("משוער") לפי `used_bytes`, ו"קורא את מפת המחיצה…" בדקה הראשונה — מוקאפ
   m2974-capture-estimate.html (אושר 20/11). הפריסה הבסיסית משקפת את
   מסך השיכפול-המקומי הנייטיבי (native-gui/src/screens_lcrun.c: כותרת, שורת מדדים, מחיצות) בסגנון הקונסולה.

   המקור: `capture_detail` של /api/console/tasks (docs/architecture/interfaces.md). עיקרון 5: מה שלא נמדד נאמר במילים
   ("עוד לא נמדד", "לא נמדד"), לא 0 ולא "—" בלי הסבר. נטען אחרי console.js (esc, UI, fmtBytes, fmtSpan, Progress). */
"use strict";

const CAP_PART_STATE = { waiting: ["", "ממתין"], shrinking: ["warn", "מכווץ"], reading: ["run", "נקרא"], done: ["ok", "הושלם"] };
const CAP_ROLE = { esp: "ESP", msr: "MSR", recovery: "שחזור", windows: "Windows", linux: "Linux", swap: "swap", data: "נתונים" };
let CAPDETAIL_ID = null;

function capBytes(n) { return n == null ? `<span class="muted">לא נמדד</span>` : `<span title="${esc(n)} bytes">${ltr(fmtBytes(n))}</span>`; }

/* בשימוש / גודל, ומצב; מחיצה בקריאה — פס לפי done_bytes (ציר לא דחוס) כשיש מכנה. */
function capPartRows(parts) {
  return parts.map((p) => {
    const [cls, label] = CAP_PART_STATE[p.state] || ["", p.state];
    const known = p.used_bytes != null && p.used_bytes > 0 && p.done_bytes != null;
    const prog = p.state === "done" ? UI.barRow(100, "ok")
      : p.state === "reading" ? (known ? UI.barRow(100 * p.done_bytes / p.used_bytes) : UI.barRow(null, "", "נקרא · היקף לא ידוע"))
      : `<span class="muted">—</span>`;
    const now = p.state === "reading" ? ` <span class="muted">נוכחית</span>` : "";   // #2974
    return [esc(p.index), `${esc(CAP_ROLE[p.role] || p.role)} <span class="mono muted">${esc(p.fs)}</span>${now}`,
      `<bdi dir="ltr">${capBytes(p.used_bytes)} / ${capBytes(p.size_bytes)}</bdi>`, `${UI.status(cls, label)}${prog}`];
  });
}

/* הזמן שנותר — ולמה הוא לא ידוע, כשהוא לא. */
function capEta(t, d) {
  if (t.state !== "running") return `<span class="muted">—</span>`;
  if (d.total_used_bytes == null) return `<span class="muted">לא ידוע — לא כל המחיצות נמדדו</span>`;
  if (d.eta_s == null) return t.forecast && t.forecast.seconds != null   // #1843: מהקליטות הקודמות של המחשב
    ? forecastText(t.forecast, null) : `<span class="muted">עוד לא נמדד</span>`;
  return esc(fmtSpan(d.eta_s));
}

/* "נכתבו X מתוך Y שנקראו" — היחס הדחוס; בלי מכנה, שם האלגוריתם בלבד. */
function capCompression(t, d) {
  const algo = d.compression ? ltr(d.compression) : `<span class="muted">לא דווחה</span>`;
  if (d.read_bytes == null || !(d.read_bytes > 0) || !(t.bytes_written > 0)) return algo;
  return `${algo} · נכתבו ${ltr(fmtBytes(t.bytes_written))} מתוך ${ltr(fmtBytes(d.read_bytes))} שנקראו (${Math.round(100 * t.bytes_written / d.read_bytes)}%)`;
}

/* #2974: זמן שנותר משוער, ושעת סיום רק כשהשעון הוכח (כמו forecastText: שעה שגויה גרועה מהיעדר שעה). */
function capEtaKpi(t, d, running) {
  const live = d && d.eta_s != null && running;
  if (live) {
    const at = t.forecast && t.forecast.clock === true ? fmtEndsAt(Date.now() + d.eta_s * 1000) : null;
    return { value: `כ-${fmtSpan(d.eta_s)}${d.estimate ? " · משוער" : ""}`, sub: at ? `יסתיים ב-${ltr(at)}` : "" };
  }
  if (d && d.phase === "map" && running) return { value: "—", sub: "יוצג אחרי קריאת המפה" };
  return { value: "—", sub: d ? capEta(t, d) : "" };
}

/* #2558 (מוקאפ 20, נדב 01/12): אזהרת סוכני אבטחה וניטור — הערה אחת בשדה השגיאה של היעד (agent/lib/capture/secagents.sh):
     <ראש>: <שם> (<נתיב>); <שם> (<נתיב>). אחרי שיכפול, … לא שונה דבר בדיסק.
   כאן היא מצוירת כטבלה (סוכן / נמצא ב) בתוך אותו קופסה כתומה, ושאר השגיאה נשארת הערה כמו קודם. אותו דקדוק קורא
   native-gui/src/agentsnote.c; הצורה מתועדת ב-interfaces.md. לא חוסמת ולא משנה דיסק. */
const CAP_AGENTS_RE = /(נמצאו (?:\d+) סוכנים שנרשמו|נמצא סוכן אחד שנרשם) באימג' עם זהות מכונה: (.+?)\. (אחרי שיכפול.*?לא שונה דבר בדיסק\.)/;
const CAP_AGENTS_TODO = "מה עושים: להריץ sysprep בלי הסוכנים, או להסיר את הרישום ולצלם מחדש. אפשר גם להמשיך, אם הסוכנים אמורים להירשם מחדש בהפעלה הראשונה.";

/* → {head, rows:[[name, path]], tail, rest} ; `null` = אין הערת סוכנים. `rest` = שאר השגיאה בלי ההערה. */
function capAgentsParse(error) {
  const m = CAP_AGENTS_RE.exec(error || "");
  if (!m) return null;
  const rows = m[2].split("; ").map((e) => { const k = /^(.*?) \((\/.*)\)$/.exec(e); return k ? [k[1], k[2]] : [e, ""]; });
  const rest = error.slice(0, m.index) + error.slice(m.index + m[0].length);
  return { head: m[1] + " באימג' עם זהות מכונה.", rows, tail: m[3],
    rest: rest.replace(/^(?:[A-Za-z0-9_./-]+: )?(?: · )*/, "").replace(/(?: · )+$/, "").replace(/ · {2,}/g, " · ").trim() };
}

function capAgentsBox(a) {
  const table = UI.datagrid({ columns: ["סוכן", "נמצא ב"], rows: a.rows.map(([n, p]) => [esc(n), `<span class="mono muted" dir="ltr">${esc(p)}</span>`]), empty: "" });
  return UI.note("warn", `<b>${esc(a.head)}</b> ${esc(a.tail)}<div class="cap-agents">${table}</div><div>${esc(CAP_AGENTS_TODO)}</div>`);
}

function capErrorHtml(t) {
  if (!t.error) return "";
  const a = capAgentsParse(t.error), plain = a ? a.rest : t.error;
  return (plain ? UI.note(t.state === "failed" ? "err" : "warn", esc(plain)) : "") + (a ? capAgentsBox(a) : "");
}

function captureDetailHtml(t) {
  const d = t.capture_detail, waiting = t.state === "pending", running = t.state === "running";
  const who = typeof taskWho === "function" ? taskWho(t) : (t.machine || t.mac || "");
  const stage = typeof captureStagesHtml === "function" ? captureStagesHtml(t) : "";
  const cancel = typeof isAdmin === "function" && isAdmin() && (waiting || running)
    ? `<div class="acts"><button class="btn danger" onclick="cancelCaptureVerified('${encodeId(t.id)}')">בטל קליטה…</button></div>` : "";
  const sub = `<div class="obj-sub">${esc(who)} · <span class="mono">${esc(t.disk || "—")}</span> · ${esc(captureStateView(t).label)}</div>`;
  if (waiting) return `<div class="page drw cap-detail" data-task="${esc(t.id)}">${sub}${UI.note("warn", `ממתין ש${esc(who)} יעלה ב-PXE ויקבל את המשימה`)}${cancel}</div>`;

  const total = d && d.total_used_bytes, read = d && d.read_bytes;
  const pct = total > 0 && read != null ? Math.min(100, Math.round(100 * read / total)) : null;
  const rate = d && d.rate_bps != null ? `${fmtBytes(d.rate_bps)}/s` : null;
  const elapsed = d && d.elapsed_s != null ? fmtSpan(d.elapsed_s) : null;
  const mapping = !!d && running && d.phase === "map";   // #2974: partclone קורא את מפת המחיצה — עוד אין בייט שנקרא
  const est = !!d && d.estimate === true;
  const eta = capEtaKpi(t, d, running);
  const kpis = `<div class="kpis">`
    + UI.kpi({ cls: "info", label: "התקדמות",
               value: mapping ? "—" : pct != null ? pct + "%" + (est ? " · משוער" : "") : fmtBytes(t.bytes_written), bar: mapping ? null : pct,
               sub: mapping ? "קורא את מפת המחיצה…"
                 : pct != null ? `${ltr(fmtBytes(read))} מתוך ${ltr(fmtBytes(total))} בשימוש${est ? " · הסך משוער" : ""}`
                 : "בייטים דחוסים שנכתבו · הסך לא ידוע" })
    + UI.kpi({ label: "קצב", value: rate || "עוד לא נמדד", sub: rate ? "דחוס · חלון של 30 שנ'" : mapping ? "יופיע עם הבית הראשון" : "" })
    + UI.kpi({ label: "זמן שעבר", value: elapsed || "לא נמדד" })
    + UI.kpi({ label: "זמן שנותר", value: eta.value, sub: eta.sub })
    + `</div>`;
  const parts = d
    ? `<div class="sec">מחיצות</div>` + UI.datagrid({ columns: ["#", "תפקיד · מערכת קבצים", "בשימוש / גודל", "מצב"],
        rows: capPartRows(d.partitions), empty: "אין מחיצות" })
    : UI.note("warn", "הסוכן לא דיווח פירוט מחיצות (סוכן ישן, או טבלה פגומה שנזרקה) — מוצג רק מה שנכתב לשרת.");
  const kv = UI.kv([
    ["שלב", mapping ? "קורא את מפת המחיצה"
      : d && d.partition_seq != null && d.phase === "read" ? `${stage} · מחיצה ${d.partition_seq} מתוך ${d.partitions_total}` : stage],
    ["דחיסה", d ? capCompression(t, d) : `<span class="muted">לא דווחה</span>`],
    ["נכתבו לשרת", ltr(fmtBytes(t.bytes_written))],
  ]);
  return `<div class="page drw cap-detail" data-task="${esc(t.id)}">${sub}${capErrorHtml(t)}${kpis}${kv}${parts}${cancel}</div>`;
}

function openCaptureDetail(id) {
  let tid = id; try { tid = decodeURIComponent(id); } catch (e) { /* מזהה גולמי */ }
  const t = (CAPTURE_TASKS || []).find((x) => x.id === tid);
  if (!t) { toast("הקליטה לא נמצאה ברשימה"); return; }
  CAPDETAIL_ID = t.id;
  openDrawer(`קליטה: ${t.name || t.id}`, captureDetailHtml(t), { sub: "" });
}

/* נקרא בסוף loadCaptures (כל ~2 שניות): הפאנל הפתוח מתעדכן במקום; מגירה אחרת שנפתחה אחריו — לא נוגעים. */
function capDetailRefresh() {
  if (!CAPDETAIL_ID) return;
  const body = document.getElementById("drawerBody");
  const shown = body && body.querySelector && body.querySelector(".cap-detail");
  if (!shown || shown.getAttribute("data-task") !== CAPDETAIL_ID) { CAPDETAIL_ID = null; return; }
  const t = (CAPTURE_TASKS || []).find((x) => x.id === CAPDETAIL_ID);
  if (t) setDrawerBody(captureDetailHtml(t));
}
