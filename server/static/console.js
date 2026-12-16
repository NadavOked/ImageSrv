// @ts-check
/* ImageSrv — מעטפת הקונסולה: אימות, ניווט, drawer/modal.
   תוכן העמודים (נתונים אמיתיים) נכנס בשלבים הבאים. */
"use strict";

let ME = null;
/* #1081: v1 hides classrooms. v2 turns ME.capabilities.classrooms on. */
function classroomsOn() {
  return !!(ME && ME.capabilities && ME.capabilities.classrooms);
}
/* v1 ships without the toolbox (Nadav, 19/09). v1.1 turns ME.capabilities.tools on. */
function toolsOn() {
  return !!(ME && ME.capabilities && ME.capabilities.tools);
}
let OVERVIEW = null;
let IMAGES = null, FOLDERS = null;
let IMAGES_FOLDER = null;
let MACHINES = null, GROUPS = null;
let DISK_FAILURES = null;   // #874: זיכרון כשלי הכתיבה (דיסקים אדומים)
let SHRINK_RECORDS = null;  // #926: דיסקי מקור שכווצו בקליטה ולא הוחזרו לגודלם (כתום)
let MACHINES_FILTER = null;
/* צומת-אב בעץ (כיתות / מחשבי בנייה / מחשבי שיכפול) — דף המחשבים ממוקד לתפקיד
   אחד, בלי לשונית "נראו ברשת" (נדב 17/09). */
let MACHINES_ROLE = null;
const ROLE_PAGE_HE = { classroom: "כיתות", build: "מחשבי בנייה", cloner: "מחשבי שיכפול" };
let HEALTH = null, NETCFG = null;
let MONITOR = null, monitorError = "";
let PORTS = null, portsError = "";
let USERS = null, JOURNAL = null;   // ‏#954 גל 6: JOURNAL = השורות שנטענו (LOG.rows), USERS = /users

/* ---------- #954: שפת העיצוב המשותפת — רכיבי רינדור לכל עמוד חדש ----------
   המקור: docs/design/console-redesign (README §"שפת העיצוב", המוקאפים
   שנדב אישר 17/09). ה-CSS: החלק ".page" בסוף console.css. כל עמוד שנבנה
   מחדש מרכיב את עצמו מכאן — כותרת אובייקט, לשוניות, KPI, כרטיס, datagrid,
   פס מצב, מפתח-ערך, ציר-זמן, הודעה וריק-מצב. הפונקציות מחזירות HTML;
   טקסט חופשי עובר esc() אצל הקורא כשהוא HTML, וכאן כשהוא מחרוזת. */
const UI = {
  /* כותרת אובייקט: breadcrumb, אייקון, שם, שורת-משנה, תג מצב, פעולות, לשוניות. */
  /* compact (apple-pending-4 · 4): שורה אחת — אייקון, כותרת, פיל מצב, פעולות — ומתחתיה שורת משנה אחת
     (נחתכת עם … ובמלואה ב-title). לא משנה את המבנה של שאר הדפים. */
  objHeader({ crumbs = [], icon = "server", name = "", sub = "", pill = "", actions = "", tabs = [], tab = 0, tabClick = (i) => `activateTab(${i})`, compact = false }) {
    const crumbHtml = crumbs.map((c, i) => {
      const last = i === crumbs.length - 1;
      const label = i === 0 ? serverRootName(c.label) : c.label;   // שורש השביל = שורש העץ (שם השרת), כמו ב-vCenter
      const item = c.onclick && !last
        ? `<a role="link" tabindex="0" onclick="${c.onclick}">${esc(label)}</a>` : `<span>${esc(label)}</span>`;
      return (i ? `<span class="sep" aria-hidden="true">›</span>` : "") + item;   // console-full.html: "שרת אימג'ים › מלאי › מחשבים" (נדב 18/10)
    }).join("");
    const tabHtml = tabs.length > 1 ? `<div class="tabs" role="tablist">${tabs.map((t, i) =>
      `<button type="button" class="tab${i === tab ? " on" : ""}" role="tab" aria-selected="${i === tab}" tabindex="${i === tab ? 0 : -1}" onclick="${tabClick(i)}">${Array.isArray(t) ? `${esc(t[0])}<small>${esc(t[1])}</small>` : esc(t)}</button>`).join("")}</div>` : "";
    // ה-title הוא הטקסט עצמו: בלי תגיות, וישויות שכבר הוברחו מפוענחות לפני הבריחה החוזרת (#1300: "אימג&#39;ים").
    const plain = stripTags(sub).replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
    const subTitle = sub ? ` title="${esc(plain)}"` : "";
    return `<div class="obj${compact ? " compact" : ""}"><div class="crumbs">${crumbHtml}</div><div class="obj-row"><div class="obj-icon">${uiIcon(icon)}</div><div><div class="obj-name">${esc(name)}${pill}</div>${sub ? `<div class="obj-sub"${subTitle}>${sub}</div>` : ""}</div><div class="obj-actions">${actions}</div></div>${tabHtml}</div>`;
  },
  /* KPI: מספר גדול + תווית + שורת משמעות. cls: ok/warn/err/info/"" (אפור = אין/לא נבדק). */
  kpi({ cls = "", label, value, unit = "", sub = "", bar = null, barPct = false }) {
    const barEl = bar == null ? "" : `<div class="bar" style="margin-top:8px" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${bar}"><i style="--w:${bar}%"></i></div>`;
    // ‏barPct (stage 2): פס שימוש מציג גם את האחוז לידו; פס התקדמות רגיל — בלי.
    const barHtml = barEl && barPct ? `<div class="bar-row">${barEl}<span class="pct">${bar}%</span></div>` : barEl;
    return `<div class="kpi ${esc(cls)}"><div class="l">${esc(label)}</div><div class="v"><bdi dir="auto">${esc(value)}</bdi>${unit ? ` <small>${esc(unit)}</small>` : ""}</div>${barHtml}${sub ? `<div class="s">${sub}</div>` : ""}</div>`;
  },
  card({ title, small = "", acts = "", body, cls = "c12", flush = false }) {
    return `<div class="${esc(cls)} card"><div class="card-h"><span>${esc(title)}${small ? ` <small>${esc(small)}</small>` : ""}</span>${acts ? `<div class="acts">${acts}</div>` : ""}</div><div class="card-b${flush ? " flush" : ""}">${body}</div></div>`;
  },
  /* מצב עם נקודה: ok/warn/err/run/"" (אפור = כבוי/לא נבדק). */
  status(cls, text) { return `<span class="st ${esc(cls)}">${esc(text)}</span>`; },
  pill(cls, text) { return `<span class="pill ${esc(cls)}">${esc(text)}</span>`; },
  /* datagrid: columns = תוויות; rows = מערכי HTML לתאים (מוברחים ע"י הקורא). */
  /* שורה: מערך תאים, או {cells, attrs} (תכונות ל-<tr>), או {html} (שורה מוכנה).
     עמודה: מחרוזת (מוברחת) או {html}. */
  datagrid({ columns, rows, empty = "אין נתונים", cls = "", opt = [], optLg = [] }) {
    if (!rows.length) return `<div class="empty">${esc(empty)}</div>`;
    const ccls = (i) => opt.includes(i) ? ` class="c-opt${optLg.includes(i) ? " c-opt-lg" : ""}"` : "";   // optLg (תת-קבוצה של opt): נעלמת כבר בכרטיס בינוני, ולא עוברת שורה (#2903)
    const td = (c, i) => `<td${ccls(i)}>${c}</td>`;   // opt = עמודות משניות: מוסתרות בכרטיס צר
    const tr = (r) => Array.isArray(r) ? `<tr>${r.map(td).join("")}</tr>`
      : r.html != null ? r.html : `<tr ${r.attrs || ""}>${r.cells.map(td).join("")}</tr>`;
    return `<table class="dg${cls ? " " + esc(cls) : ""}"><thead><tr>${columns.map((c, i) => `<th${ccls(i)}>${typeof c === "string" ? esc(c) : c.html}</th>`).join("")}</tr></thead><tbody>${rows.map(tr).join("")}</tbody></table>`;
  },
  name(main, sub = "") { return `<span class="name">${esc(main)}</span>${sub ? `<span class="sub">${esc(sub)}</span>` : ""}`; },
  nameHtml(main, subHtml) { return `<span class="name">${esc(main)}</span>${subHtml ? `<span class="sub">${subHtml}</span>` : ""}`; },
  acts(buttons) { return `<div class="acts">${buttons.map(([label, onclick]) => `<button class="btn sm" onclick="${onclick}">${esc(label)}</button>`).join("")}</div>`; },
  /* פס התקדמות + אחוז. pct=null → פס ריק ו"—" (לא 0%: עיקרון 5). */
  barRow(pct, cls = "", text = null) {
    const known = typeof pct === "number" && Number.isFinite(pct);
    const w = known ? Math.max(0, Math.min(100, Math.round(pct))) : 0;
    const label = text != null ? text : (known ? w + "%" : "—");
    return `<div class="bar-row"><div class="bar ${esc(cls)}"><i style="--w:${w}%"></i></div><span class="pct">${esc(label)}</span></div>`;
  },
  /* שימוש = פס + המספרים עצמם: כמה תפוס מתוך כמה, ואחוז לידו (console-full.html useCell).
     total/free חסרים או total<=0 = "לא נמדד" — לא 0% (עיקרון 5). */
  usage(total, free, withNums = true) {   // #2903: withNums=false -- where the numbers are already in the text next to the bar (the capacity card)
    const t = Number(total), f = Number(free);
    if (total == null || free == null || !Number.isFinite(t) || !Number.isFinite(f) || t <= 0) return `<span class="muted">לא נמדד</span>`;
    const used = Math.max(0, Math.min(t, t - f)), pct = Math.round(100 * used / t);
    return `<div class="usecell"><div class="bar ${pct >= 90 ? "err" : pct >= 75 ? "warn" : ""}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><i style="--w:${pct}%"></i></div><div class="usenums">${withNums ? `<bdi dir="ltr">${esc(fmtBytes(used))} / ${esc(fmtBytes(t))}</bdi>` : ""}<span class="pct">${pct}%</span></div></div>`;
  },
  kv(pairs) { return `<div class="kv">${pairs.map(([k, v]) => `<span class="k">${esc(k)}</span><span class="v">${v}</span>`).join("")}</div>`; },
  note(cls, html) { return `<div class="note ${esc(cls)}"><span aria-hidden="true">●</span><span>${html}</span></div>`; },
  /* הודעה עם שגיאת מערכת (apple-pending-4, דשבורדים): ‏raw — הטקסט הגולמי שהשרת החזיר. כשהוא לטיני בעיקרו
     (נתיב, שם קובץ, שגיאת OS) הוא לא מוצג בגוף ההודעה אלא מאחורי "פרטים טכניים"; משפט עברי נשאר בגוף.
     ‏before/after הם HTML מוכן (הקורא מבריח). */
  noteTech(cls, before, raw, after = "") {
    const hasRaw = raw != null && String(raw) !== "";
    if (hasRaw && isRawTechnical(raw))
      return UI.note(cls, `${before}${after}<details class="tech"><summary>פרטים טכניים</summary><code dir="ltr">${esc(raw)}</code></details>`);
    return UI.note(cls, `${before}${hasRaw ? `: ${esc(raw)}` : ""}${after}`);
  },
  /* #3032 (נדב 12/11, מוקאפ 17 ב-01/12): שתי צורות בלבד. עם פעולה: אייקון, [כותרת], משפט וכפתור; בלי פעולה: שורה אפורה ושקטה (כותרת, אם יש, באותה שורה). */
  empty(text, action = "", title = "") { return action ? `<div class="empty act"><span class="eic">${uiIcon("t-empty")}</span>${title ? `<b class="et">${esc(title)}</b>` : ""}<p>${esc(text)}</p><div class="ea">${action}</div></div>` : `<div class="empty">${title ? `${esc(title)} — ` : ""}${esc(text)}</div>`; },
  /* ציר-זמן: [{t, cls, text(html), who}] */
  timeline(events) {
    return `<div class="timeline">${events.map((e) => `<div class="ev"><span class="t">${esc(e.t)}</span><span class="d ${esc(e.cls || "")}"></span><span>${e.text}</span><span class="who">${esc(e.who || "")}</span></div>`).join("")}</div>`;
  },
  /* מה שאין לו API: הודעה ולא כפתור מנוטרל (README §8). */
  soon(label) { return `<span class="muted" title="עדיין לא זמין בשרת">${esc(label)} — בקרוב</span>`; },
  link(label, onclick) { return `<a role="link" tabindex="0" onclick="${onclick}">${esc(label)}</a>`; },
  /* ‏⋯ בסוף שורה: כל פעולות השורה בתפריט אחד (עמודה דביקה בקצה — ‏console.css .kebab-col).
     items = [[תווית, onclick, "danger"?]]; הפעולה ההרסנית עוברת לתחתית, מופרדת ואדומה.
     הפעולה עצמה לא משתנה: הפעולה ההרסנית פותחת sheet אישור (שאלה, השלכות, כפתור אדום). */
  rowMenu(label, items) {
    const ordered = items.filter((i) => i[2] !== "danger").concat(items.filter((i) => i[2] === "danger"));
    return `<button type="button" class="kebab" aria-haspopup="menu" aria-expanded="false" aria-label="${esc("פעולות עבור " + label)}" data-menu="${esc(JSON.stringify(ordered))}" onclick="event.stopPropagation();openRowMenu(this)" onkeydown="rowMenuTriggerKey(event,this)">⋯</button>`;
  },
};

/* ---------- תפריט ⋯ (מקלדת: Enter/רווח/↓ פותחים, ↑↓ Home/End מזיזים, Esc סוגר והפוקוס חוזר לכפתור) ---------- */
let ROW_MENU_BTN = null, ROW_MENU_WATCH = null;
function rowMenuEl() {
  let m = document.getElementById("rowMenu");
  if (m) return m;
  m = document.createElement("div");
  m.id = "rowMenu"; m.className = "row-menu"; m.setAttribute("role", "menu");
  m.addEventListener("keydown", rowMenuKey);
  document.body.appendChild(m);
  return m;
}
function rowMenuHtml(items) {
  return items.map(([label, onclick, kind], i) => {
    const sep = kind === "danger" && i > 0 && items[i - 1][2] !== "danger" ? `<hr role="separator">` : "";
    // ‏#1334: פריט כבוי מוצג עם הסיבה (בתווית) ואינו מבצע דבר.
    if (kind === "disabled") return `${sep}<button type="button" role="menuitem" tabindex="-1" aria-disabled="true" disabled>${esc(label)}</button>`;
    return `${sep}<button type="button" role="menuitem" tabindex="-1"${kind === "danger" ? ` class="dg"` : ""} onclick="closeRowMenu(true);${onclick}">${esc(label)}</button>`;
  }).join("");
}
function openRowMenu(btn, focusLast = false) {
  if (ROW_MENU_BTN === btn) { closeRowMenu(true); return; }
  closeRowMenu(false);
  let items = [];
  try { items = JSON.parse(btn.getAttribute("data-menu") || "[]"); } catch (e) { items = []; }
  if (!items.length) return;
  const menu = rowMenuEl();
  if (!ROW_MENU_WATCH && typeof MutationObserver !== "undefined") {   // הדף צויר מחדש — הכפתור שפתח כבר לא קיים
    const host = document.getElementById("content");
    if (host) { ROW_MENU_WATCH = new MutationObserver(() => closeRowMenu(false)); ROW_MENU_WATCH.observe(host, { childList: true }); }
  }
  menu.innerHTML = rowMenuHtml(items);
  menu.setAttribute("aria-label", btn.getAttribute("aria-label") || "");
  menu.classList.remove("open");
  const r = btn.getBoundingClientRect(), w = menu.offsetWidth || 180, h = menu.offsetHeight || 0;
  const rtl = (document.documentElement.getAttribute("dir") || "rtl") === "rtl";
  let left = rtl ? r.left : r.right - w;
  left = Math.max(8, Math.min(left, window.innerWidth - w - 8));
  let top = r.bottom + 4;
  if (h && top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 4);
  menu.style.left = left + "px"; menu.style.top = top + "px";
  menu.style.setProperty("--ox", (r.left + r.width / 2 - left) + "px");
  menu.classList.add("open");
  btn.setAttribute("aria-expanded", "true");
  ROW_MENU_BTN = btn;
  const all = menu.querySelectorAll("[role=menuitem]");
  const first = all[focusLast ? all.length - 1 : 0];
  if (first && first.focus) first.focus();
}
function closeRowMenu(restoreFocus) {
  const btn = ROW_MENU_BTN;
  ROW_MENU_BTN = null;
  const menu = document.getElementById("rowMenu");
  if (menu) menu.classList.remove("open");
  if (!btn) return;
  btn.setAttribute("aria-expanded", "false");
  if (restoreFocus && btn.isConnected !== false && btn.focus) btn.focus();
}
function rowMenuTriggerKey(event, btn) {
  if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); event.stopPropagation(); if (ROW_MENU_BTN === btn) closeRowMenu(false); openRowMenu(btn, event.key === "ArrowUp"); }
}
function rowMenuKey(event) {
  const menu = document.getElementById("rowMenu");
  const items = Array.from(menu.querySelectorAll("[role=menuitem]"));
  const at = items.indexOf(document.activeElement);
  const to = (i) => { event.preventDefault(); items[(i + items.length) % items.length].focus(); };
  if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); closeRowMenu(true); }
  else if (event.key === "ArrowDown") to(at + 1);
  else if (event.key === "ArrowUp") to(at < 0 ? -1 : at - 1);
  else if (event.key === "Home") to(0);
  else if (event.key === "End") to(items.length - 1);
  else if (event.key === "Tab") closeRowMenu(true);
}
if (typeof document !== "undefined" && document.addEventListener) {
  document.addEventListener("click", () => closeRowMenu(false));
  window.addEventListener("scroll", () => closeRowMenu(false), true);
  window.addEventListener("resize", () => closeRowMenu(false));
}

/* תאריך dd/mm/yyyy ושעה hh:mm מחותמת ISO (#829 M11). */
/* רצף מספר+יחידה או תאריך+שעה בתוך משפט עברי: הרווח שביניהם נפתר RTL
   (UBA N1 — מספר נחשב R) והרצף מתהפך ("GB 38.4"). מבודדים אותו כ-LTR. */
function ltr(text) { return `<bdi dir="ltr">${esc(text)}</bdi>`; }
/* ‏#2900: משפט עברי שהשרת הרכיב ("עוד לא רץ גיבוי אל /var/lib/imagesrv/backups", "המקום השמור (24 MB)"): נתיב יוניקס
   ומספר+יחידה בתוכו מבודדים כל אחד כ-LTR, וכל השאר נשאר כמות שהוא (לא מבודדים את כל המשפט). "1/2" או "a/b" אינם נתיב. */
const LTR_RUN = /\/(?:[\w.@~+-]+\/)*[\w.@~+-]*[\w@~+-]\/?|\d+(?:\.\d+)? ?(?:[KMGT]i?B(?:\/s)?|[MG]bps)\b/g;
function ltrRuns(text) {
  const s = String(text);
  let out = "", last = 0;
  s.replace(LTR_RUN, (run, at) => {
    if (run[0] === "/" && at && !/[\s(["':]/.test(s[at - 1])) return run;
    out += esc(s.slice(last, at)) + ltr(run);
    last = at + run.length;
    return run;
  });
  return out + esc(s.slice(last));
}
/* ‏#2900: אותו בידוד כמו ltrRuns, לטקסט פשוט שאינו HTML (option, toast, hint, הודעת שגיאה): כל מספר+יחידה ב-LRI…PDI
   (U+2066/U+2069). בלעדיו "256 GB" בתוך משפט עברי מתהפך ל-"GB 256". הטקסט עצמו לא נבדק ולא נחתך. */
const LTR_NUM_UNIT = /\d+(?:\.\d+)? ?(?:[KMGT]i?B(?:\/s)?|[MG]b(?:ps|\/s))\b/g;
function ltrPlain(text) { return String(text).replace(LTR_NUM_UNIT, (run) => `\u2066${run}\u2069`); }
/* ‏#1933 (נדב 21/10): "עודכן 02:22" כשבישראל היה 05:22 — השעה נחתכה ממחרוזת ה-ISO, שהיא UTC.
   כל זמן למפעיל מוצג באזור הזמן של השרת (‏/me.timezone, ההגדרה של #1447) — לא של הדפדפן (מנהל
   מתחבר מכל מקום) ולא UTC כלשונו. החותמות עצמן נשארות UTC (now_iso). אזור לא ידוע (שרת ישן, או
   אזור שהדפדפן אינו מכיר) → UTC **עם הסימון "UTC"** בשעה — לא UTC בשקט (עיקרון 5). בהקשר שרת משנה
   ‏ME יורש את האזור של הראשי: התצוגה היא של הקונסולה שהמפעיל יושב מולה. */
let TZ_FMT = null;   // [אזור, Intl.DateTimeFormat] — נבנה פעם אחת לכל אזור
function displayZone() { return (ME && typeof ME.timezone === "string" && ME.timezone) || null; }
/* חותמת של השרת → מילישניות. בלי היסט = UTC (ה-DB שומר UTC); תאריך בלבד או זבל → NaN. */
function tsMs(ts) {
  const m = String(ts || "").match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::(\d{2}))?(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$/i);
  if (!m) return NaN;
  const off = !m[4] || /z/i.test(m[4]) ? "Z" : m[4].replace(/^([+-]\d{2})(\d{2})$/, "$1:$2");
  return Date.parse(`${m[1]}T${m[2]}:${m[3] || "00"}${off}`);
}
/* רגע → שדות שעון-הקיר באזור התצוגה; ‏utc=true כשהאזור לא ידוע. */
function zoneParts(ms) {
  const zone = displayZone();
  if (zone) {
    try {
      if (!TZ_FMT || TZ_FMT[0] !== zone) {
        TZ_FMT = [zone, new Intl.DateTimeFormat("en-GB", { timeZone: zone, hourCycle: "h23", year: "numeric",
          month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })];
      }
      const p = {};
      for (const x of TZ_FMT[1].formatToParts(new Date(ms))) p[x.type] = x.value;
      return { y: p.year, mo: p.month, d: p.day, h: p.hour, mi: p.minute, s: p.second, utc: false };
    } catch (e) { /* אזור שהדפדפן אינו מכיר — UTC מסומן */ }
  }
  const iso = new Date(ms).toISOString();
  return { y: iso.slice(0, 4), mo: iso.slice(5, 7), d: iso.slice(8, 10), h: iso.slice(11, 13), mi: iso.slice(14, 16), s: iso.slice(17, 19), utc: true };
}
function zoneDay(ms) { const p = zoneParts(ms); return `${p.y}-${p.mo}-${p.d}`; }
function fmtDate(ts) {
  const ms = tsMs(ts);
  if (Number.isFinite(ms)) { const p = zoneParts(ms); return `${p.d}/${p.mo}/${p.y}`; }
  const m = String(ts || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : "—";
}
function fmtClock(ts) {
  const ms = tsMs(ts);
  if (!Number.isFinite(ms)) return "—";
  const p = zoneParts(ms);
  return `${p.h}:${p.mi}${p.utc ? " UTC" : ""}`;
}
/* "היום" = היום של השרת, באזור התצוגה — לא יום ה-UTC (בין 00:00 ל-03:00 בישראל זה עוד "אתמול"). */
function isToday(ts, now = Date.now()) {
  const ms = tsMs(ts);
  const day = Number.isFinite(ms) ? zoneDay(ms) : (String(ts || "").match(/^\d{4}-\d{2}-\d{2}$/) || [""])[0];
  return !!day && day === zoneDay(now);
}
/* ‏#1933: שעון-קיר באזור התצוגה (‏"YYYY-MM-DD[THH:MM[:SS]]", כמו datetime-local) → ISO ב-UTC, הציר שהשרת
   משווה עליו. ההיסט נמדד ברגע עצמו (פעמיים — שעון קיץ), לא קבוע. */
function wallToUtc(wall) {
  const m = String(wall || "").match(/^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2}))?)?$/);
  if (!m) return "";
  const asUtc = Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
  const offset = (ms) => { const p = zoneParts(ms); return Date.UTC(+p.y, +p.mo - 1, +p.d, +p.h, +p.mi, +p.s) - ms; };
  const guess = asUtc - offset(asUtc);
  return new Date(asUtc - offset(guess)).toISOString().slice(0, 19);
}

/* ===== מסגרת החלונות האחידה (שלב 1, windows.html) =====
   sheet() / openModalContent() / openDrawer() הם שלוש הכניסות היחידות לחלון, וכולם מציירים אותה מסגרת:
   כותרת + שורת משנה + X תמיד, גוף בסקשנים, פס תחתון קבוע (ראשי בקצה, ביטול לידו, הרסני אדום ומופרד).
   רוחב לפי סוג: narrow 440 · mid 600 · wide 860 (אשף). אין כאן לוגיקה עסקית — רק מסגרת. */
const WIN_SIZES = { narrow: "n-narrow", mid: "n-mid", wide: "n-wide" };
const winSizeClass = (size, dflt = "mid") => WIN_SIZES[size] || WIN_SIZES[dflt];
const winIcon = (d) => `<svg class="n-ic" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
const WIN_ICONS = {
  x: winIcon('<path d="m6 6 12 12M18 6 6 18"/>'),
  err: winIcon('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5h.01"/>'),
  ok: winIcon('<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/>'),
  up: winIcon('<path d="M12 16V4M7 9l5-5 5 5M5 20h14"/>'),
};
const winCloseBtn = (attrs) => `<button type="button" class="n-x" aria-label="סגור" ${attrs}>${WIN_ICONS.x}</button>`;

/* רכיב סיסמה אחד: "הצג/הסתר" + מדיניות חיה. המדיניות זהה לשרת (server/console/users.py validate_password):
   8 תווים, אותיות, ספרות, ותו מהקבוצה !@#$%^&*(),.?":{}|<> — לא "כל תו", אחרת הרשימה תהיה ירוקה והשרת יסרב. */
const PW_RULES = [["לפחות 8 תווים", /.{8,}/], ["אותיות", /[A-Za-z]/], ["ספרות", /[0-9]/], ["תו מיוחד", /[!@#$%^&*(),.?":{}|<>]/]];
/* ‏value + readonly (#1268): סיסמה זמנית שמוצגת פעם אחת — אותו שדה ואותו "הצג", רק לקריאה. */
function passwordFieldHtml({ id, label, policy = false, autocomplete = "new-password", value = "", readonly = false }) {
  const rules = policy ? `<ul class="pw-pol" aria-live="polite">${PW_RULES.map(([name], i) => `<li data-rule="${i}">${LOGIN_CHECK_ICON}${esc(name)}</li>`).join("")}</ul>` : "";
  const shown = (value ? ` value="${esc(value)}"` : "") + (readonly ? " readonly" : "");
  return `<div class="n-f" data-pwf><label for="${id}">${esc(label)}</label><div class="pw-wrap"><input class="n-in" type="password" dir="ltr" id="${id}" autocomplete="${autocomplete}"${shown}><button type="button" class="pw-eye" data-pw="${id}" aria-pressed="false">הצג</button></div>${rules}</div>`;
}
// @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
function passwordPolicyState(value) { return PW_RULES.map(([, re]) => re.test(value)); }
function wirePasswordFields(root) {
  if (!root || !root.querySelectorAll) return;
  root.querySelectorAll("[data-pwf]").forEach((box) => {
    const input = box.querySelector("input"), eye = box.querySelector(".pw-eye");
    if (!input || (box.dataset && box.dataset.wired)) return;
    if (box.dataset) box.dataset.wired = "1";
    if (eye) eye.onclick = () => {
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      eye.textContent = showing ? "הצג" : "הסתר";
      eye.setAttribute("aria-pressed", String(!showing));
    };
    const items = box.querySelectorAll(".pw-pol li");
    if (items.length) input.addEventListener("input", () => {
      const state = passwordPolicyState(input.value);
      items.forEach((li, i) => { li.classList.toggle("ok", state[i]); });
    });
  });
}

/* רכיב העלאה אחד לכל החלונות: גרירה או לחיצה; ה-<input type=file> האמיתי נשאר (id של הקורא) ולכן
   הקוד ששולח את הקובץ לא משתנה. */
function dropzoneHtml({ id, accept = "", label = "גררו קובץ לכאן או לחצו לבחירה", help = "", aria = "בחירת קובץ" }) {
  return `<div class="n-drop" data-dz role="button" tabindex="0" aria-label="${esc(aria)}"><span class="dz-i">${WIN_ICONS.up}</span><strong class="dz-t">${esc(label)}</strong>${help ? `<span class="n-help">${help}</span>` : ""}<input type="file" id="${id}" accept="${esc(accept)}" class="sr-only" tabindex="-1" aria-hidden="true"></div>`;
}
function wireDropzones(root) {
  if (!root || !root.querySelectorAll) return;
  root.querySelectorAll("[data-dz]").forEach((dz) => {
    const input = dz.querySelector("input[type=file]");
    if (!input || (dz.dataset && dz.dataset.wired)) return;
    if (dz.dataset) dz.dataset.wired = "1";
    const title = dz.querySelector(".dz-t"), idle = title ? title.textContent : "";
    const show = () => {
      const f = input.files && input.files[0];
      dz.classList.toggle("has", !!f);
      if (title) title.textContent = f ? f.name : idle;
      let meta = dz.querySelector(".dz-m");
      if (f) {
        if (!meta) { meta = document.createElement("span"); meta.className = "n-help dz-m"; dz.appendChild(meta); }
        meta.innerHTML = `${ltr(fmtBytes(f.size))} · ללחוץ כדי להחליף`;
      } else if (meta) meta.remove();
    };
    dz.addEventListener("click", (e) => { if (e.target !== input) input.click(); });
    dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
    ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("on"); }));
    dz.addEventListener("dragleave", () => dz.classList.remove("on"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault(); dz.classList.remove("on");
      const files = e.dataTransfer && e.dataTransfer.files;
      if (files && files.length) { try { input.files = files; } catch (err) { /* דפדפן שמסרב — הבחירה בלחיצה עדיין עובדת */ } show(); }
    });
    input.addEventListener("change", show);
  });
}
function wireWindowParts(root) { wirePasswordFields(root); wireDropzones(root); }

/* מודאל אחיד במקום prompt/confirm — net.js/netcfg.js קוראים ל-sheet().
   אפשרויות מעבר לקודמות: size (narrow|mid|wide), hint (טקסט בפס התחתון), field.help, field.type="section".
   cancelLabel; ו-onSubmit יכול להחזיר פונקציה — היא רצה אחרי שהחלון נסגר (חלון תוצאה אחרי חלון אישור, #1268). */
/* ‏"מה יקרה" בחלון הרסני (console-full.html .n-impact): [סוג, טקסט HTML מוברח]. ‏b = נמחק/אובד (אדום), w = אזהרה, ok = לא נפגע.
   רק עובדות שהקוד כבר יודע — לא "לא בשימוש" בלי ראיה (עיקרון 5). */
const IMPACT_ICONS = {
  b: '<svg class="n-ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
  w: '<svg class="n-ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 2.8 20h18.4z"/><path d="M12 10v4.5M12 17.5h.01"/></svg>',
  ok: '<svg class="n-ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/></svg>',
};
function impactList(items) {
  return `<ul class="n-impact">${items.map(([kind, html]) => `<li class="${kind === "b" ? "bad" : kind === "ok" ? "imp-ok" : "imp-w"}">${IMPACT_ICONS[kind] || IMPACT_ICONS.w}<span>${html}</span></li>`).join("")}</ul>`;
}
/* נדב 18/10 (rc6f): ‏onSubmit שפותח את החלון הבא בעצמו (רישום שרת משנה: "בדוק SPKI" → שלב 2)
   מצייר אותו לתוך אותו #sheet — וה-close() שאחרי ה-await סגר את **החלון החדש**: שלב 2
   הופיע לשנייה ונעלם, בלי בקשה נוספת לשרת. כל sheet() מקבל מספר; החלון נסגר אחרי
   onSubmit רק אם הוא עדיין החלון שפתוח. */
let SHEET_GEN = 0;

function sheet({ title, sub = "", fields = [], submitLabel = "שמור", cancelLabel = "ביטול",
                 danger = false, note = "", size = "", hint = "", extra = null, busy = null, onSubmit }) {
  const gen = ++SHEET_GEN;
  const modal = $("#modal");
  const form = $("#sheet");
  const help = (f) => (f.help ? `<div class="n-help">${esc(f.help)}</div>` : "");
  const fieldHtml = (f) => {
    if (f.type === "section") return `<h3 class="n-sec-h">${esc(f.label)}</h3>`;
    if (f.type === "html") return f.html;   // ‏#1781: אזור שהקורא מצייר בעצמו (קוד שלנו, לא קלט)
    if (f.type === "select") {
      return `<div class="n-f"><label for="sf-${f.id}">${esc(f.label)}</label>
        <select class="n-in" id="sf-${f.id}">${(f.options || []).map((o) =>
          `<option value="${esc(o.value)}" ${o.value === f.value ? "selected" : ""}${o.disabled ? " disabled" : ""}>${esc(o.label)}</option>`).join("")}</select>${help(f)}</div>`;
    }
    if (f.type === "checkbox") {
      return `<div class="n-f"><label class="n-sw check"><input type="checkbox" role="switch" id="sf-${f.id}" ${f.value ? "checked" : ""}${f.disabled ? " disabled" : ""}><span class="track"></span><span>${esc(f.label)}</span></label>${help(f)}</div>`;
    }
    if (f.type === "radio") {
      return `<fieldset class="n-f radio-group" id="sf-${f.id}">
        ${f.label ? `<legend class="n-lbl">${esc(f.label)}</legend>` : ""}
        <div class="n-opts">${(f.options || []).map((o) =>
          `<label class="n-opt"><input type="radio" name="sf-${f.id}" value="${esc(o.value)}" ${o.value === f.value ? "checked" : ""}><strong>${esc(o.label)}</strong>${o.hint ? `<small>${esc(o.hint)}</small>` : ""}</label>`).join("")}</div>${help(f)}
      </fieldset>`;
    }
    if (f.type === "segment") {
      return `<div class="n-f"><label class="n-lbl" id="sf-${f.id}-label">${esc(f.label)}</label>
        <div class="n-seg" role="group" aria-labelledby="sf-${f.id}-label" data-segment="${esc(f.id)}">${(f.options || []).map((o) =>
          `<button type="button" data-value="${esc(o.value)}" aria-pressed="${o.value === f.value}">${esc(o.label)}</button>`).join("")}</div>
        <input type="hidden" id="sf-${f.id}" value="${esc(f.value || "")}">${help(f)}</div>`;
    }
    if (f.type === "textarea") {
      return `<div class="n-f"><label for="sf-${f.id}">${esc(f.label)}</label>
        <textarea class="n-in" id="sf-${f.id}" rows="3">${esc(f.value || "")}</textarea>${help(f)}</div>`;
    }
    if (f.type === "password") {
      return passwordFieldHtml({ id: "sf-" + f.id, label: f.label, policy: f.policy === undefined ? !!f.confirm : f.policy, autocomplete: f.autocomplete || undefined })
        + (f.confirm ? passwordFieldHtml({ id: "sf-" + f.id + "-confirm", label: f.confirm }) : "");
    }
    return `<div class="n-f"><label for="sf-${f.id}">${esc(f.label)}</label>
      <input class="n-in${f.dir === "ltr" ? " n-mono" : ""}" type="${f.type || "text"}" id="sf-${f.id}" value="${esc(f.value || "")}"
        placeholder="${esc(f.placeholder || "")}" ${f.dir ? `dir="${f.dir}"` : ""}>${help(f)}</div>`;
  };
  const sizeName = size || (fields.length >= 6 ? "mid" : "narrow");
  form.className = `sheet win ${winSizeClass(sizeName, "narrow")}`;
  form.innerHTML = `
    <div class="n-h shead"><div><h2 id="sheetTitle">${esc(title)}</h2>${sub ? `<p>${esc(sub)}</p>` : ""}</div>${winCloseBtn('id="sf-x"')}</div>
    <div class="n-b sbody">${SERVER_CTX ? `<div class="sheet-note${danger ? " danger" : ""}" data-target-server>הפעולה תתבצע על <b>${esc(serverRootName("שרת המשנה"))}</b> (שרת משנה), דרך הערוץ בין השרתים.</div>` : ""}${note}${fields.map(fieldHtml).join("")}<p class="error n-formerr" id="sf-error" role="alert"></p></div>
    <footer class="n-f-bar sfoot">
      <p class="sheet-note n-busy" id="sf-busy" role="status" aria-live="polite" hidden></p>
      <span class="n-hint" id="sf-hint">${esc(hint)}</span>
      <button class="btn" type="button" id="sf-cancel">${esc(cancelLabel)}</button>
      ${extra ? `<button class="btn" type="button" id="sf-extra">${esc(extra.label)}</button>` : ""}
      <button class="btn ${danger ? "danger" : "primary"}" type="submit" id="sf-submit">${esc(submitLabel)}</button>
    </footer>`;
  form.classList.remove("hidden");
  openModalFrame(modal, "sheet-mode");
  const first = form.querySelector("input, textarea, select");
  if (first) first.focus();
  const close = () => {
    document.removeEventListener("keydown", onKey);
    if (gen !== SHEET_GEN) return;   // another sheet owns the window now -- it is not ours to close
    form.onsubmit = null;
    closeModal();
  };
  const onKey = (event) => { if (event.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  $("#sf-cancel").onclick = close;
  $("#sf-x").onclick = close;
  if (extra) $("#sf-extra").onclick = () => { close(); extra.onClick(); };   // כפתור שני בתחתית: סוגר ופותח את הבא
  wireWindowParts(form);
  form.querySelectorAll("[data-segment]").forEach((group) => group.querySelectorAll("button[data-value]").forEach((button) => {
    button.onclick = () => {
      group.querySelectorAll("button[data-value]").forEach((item) => item.setAttribute("aria-pressed", String(item === button)));
      const input = $("#sf-" + group.getAttribute("data-segment"));
      if (input) input.value = button.getAttribute("data-value");
    };
  }));
  /* ‏#2840: לחיצה אחת = בקשה אחת. בלי זה כל לחיצה (או Enter) בזמן ש-onSubmit ממתין
     שלחה עוד בקשה — שמירה אחת של רשת ההפצה הפכה ל-18 ‏PUT ול-15 הפעלות של dnsmasq.
     הכפתור מושבת בזמן הבקשה וחוזר למצבו הקודם (התקינות של הטופס) אחרי שגיאה; הדגל
     עוצר גם submit שאינו דרך הכפתור, ו-sync של טופס שמדליק את הכפתור בהקלדה. */
  let submitting = false;
  form.onsubmit = async (event) => {
    event.preventDefault();
    if (submitting) return;
    for (const f of fields) {
      if (f.type !== "password" || !f.confirm) continue;
      if ($("#sf-" + f.id).value !== $(`#sf-${f.id}-confirm`).value) {
        $("#sf-error").textContent = "הסיסמאות אינן זהות";
        return;
      }
    }
    const values = {};
    fields.forEach((f) => {
      if (f.type === "section" || f.type === "html") return;
      if (f.type === "radio") {
        const checked = form.querySelector(`input[name="sf-${f.id}"]:checked`);
        values[f.id] = checked ? checked.value : "";
        return;
      }
      const el = $("#sf-" + f.id);
      values[f.id] = f.type === "checkbox" ? !!(el && el.checked) : (el ? el.value : "");
    });
    const button = $("#sf-submit");
    const wasDisabled = button.disabled;
    const status = $("#sf-busy");
    submitting = true;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.classList.add("busy");
    /* ‏#2840 (נדב: "הוא לא הציג כלום וחשבתי שזה תקוע"): מה שקורה — גלוי בחלון, לא רק
       כפתור כבוי. ‏busy = { label, slow, after } של החלון; בלעדיו טקסט כללי. */
    const say = (text) => { if (status) { status.textContent = text; status.hidden = !text; } };
    say((busy && busy.label) || "פועל…");
    $("#sf-error").textContent = "";
    const slow = busy && busy.slow
      ? setTimeout(() => { if (submitting) say(`${busy.label || "פועל…"} ${busy.slow}`); }, (busy.after || 5) * 1000) : null;
    let next;
    try { next = await onSubmit(values); close(); }
    catch (error) {
      /* ‏#2891: חלון ארוך (רשת ההפצה, 529px) — השגיאה ישבה מתחת לקפל, והלחיצה נראתה כמו כלום. */
      const shown = $("#sf-error");
      shown.textContent = error.message;
      if (shown.scrollIntoView) shown.scrollIntoView({ block: "nearest" });
      return;
    }
    finally {
      submitting = false;
      if (slow) clearTimeout(slow);
      say("");
      button.disabled = wasDisabled;
      button.removeAttribute("aria-busy");
      button.classList.remove("busy");
    }
    if (typeof next === "function") next();
  };
}

/* ‏impacts (אופציונלי): [[סוג, HTML מוברח], ...] — רשימת "מה יקרה" (impactList). בלעדיו: sub כמו קודם. */
function confirmSheet(title, sub, submitLabel, onConfirm, impacts = null, danger = false) {
  sheet({ title, sub: impacts ? sub : sub, submitLabel, danger, onSubmit: onConfirm, note: impacts ? impactList(impacts) : "" });
}

/* מתגי הצגת סיסמה במסך הכניסה — delegation ב-bindLogin. */

/* ---------- ניתוק אוטומטי בחוסר פעילות ---------- */
/* פעילות = עכבר/מקלדת/מגע של אדם. לא בקשות רשת: הלוח מתשאל את השרת
   כל 2 שניות, ואילו זה נחשב פעילות — אף אחד לא היה מנותק לעולם.
   המסך עומד בכיתה; מי שקם והלך לא משאיר קונסולה פתוחה. */
let lastActivity = Date.now();
let idleTimer = null;
let idleWarned = false;

function noteActivity() {
  lastActivity = Date.now();
  idleWarned = false;
}

["pointerdown", "keydown", "wheel", "touchstart", "mousemove"].forEach((type) =>
  document.addEventListener(type, noteActivity, { passive: true }));

/* ‏#1854: קלט בתוך המוניטור (iframe או חלון נפרד) אינו מגיע ל-document הזה —
   ‏monitor.js מודיע עליו ב-BroadcastChannel (אותו origin, הודעת "פעילות" בלי
   תוכן). רק הכיוון מוניטור → קונסולה; דבר אינו נשלח מכאן. */
function listenMonitorActivity() {
  if (typeof BroadcastChannel !== "function") return null;
  const channel = new BroadcastChannel("imagesrv-activity");
  channel.onmessage = () => noteActivity();
  return channel;
}
listenMonitorActivity();

/* ‏#2414: גם השרת מנתק עוגייה שלא נראתה console_idle_seconds (ועוד דקה). לשונית מוסתרת
   אינה מתשאלת (startStatusWatch), ולכן פעילות מחלון מוניטור נפרד (#1854) לא הגיעה לשרת —
   ומי שעובד במוניטור היה מנותק בשרת בזמן שהדפדפן רואה אותו פעיל. לכן: פעילות מאז האות
   הקודם → ‏GET /me, לכל היותר פעם בדקה. אות שנכשל אינו מוסתר — 401 מציג את מסך הכניסה
   (api()), וכל כשל אחר פשוט לא הגיע לשרת: האות הבא בדקה הבאה, ואם גם הוא לא — השרת מנתק
   והמסך אומר "נותקת עקב חוסר פעילות", לא "מחובר". */
let idleLastPing = 0;
function idleKeepAlive(now = Date.now()) {
  if (!document.hidden || lastActivity <= idleLastPing || now - idleLastPing < 60000) return false;
  idleLastPing = now;
  api("/me").catch(() => {});
  return true;
}

/* ‏#2874 (הכרעת נדב 14/11, אפשרות ב): בסבב פעיל, אחרי ה-idle, הקונסולה לא מתנתקת אלא עוברת ל"צפייה בלבד" — הנתונים
   ממשיכים להתעדכן, וכל פעולה דורשת כניסה מחדש. כשהסבב נגמר חוזרת ההתנהגות הרגילה (ניתוק). זו חסימה בלקוח; השרת ממשיך
   לאמת כל בקשה. צבע ההודעה: info (כחול) — הכתום שמור לדיסקים. */
let VIEW_ONLY = false;
function activeRoundNow() { try { return typeof roomRound === "function" && !!roomRound(); } catch (e) { return false; } }
function setViewOnly(on) {
  VIEW_ONLY = !!on;
  document.body.classList.toggle("view-only", VIEW_ONLY);
  let bar = document.getElementById("viewOnlyBar");
  if (!VIEW_ONLY) { if (bar) bar.remove(); return; }
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "viewOnlyBar"; bar.className = "view-only-bar"; bar.setAttribute("role", "status");
    bar.innerHTML = `<span><b>צפייה בלבד.</b> לא הייתה פעילות והסבב עדיין רץ. הנתונים ממשיכים להתעדכן; כדי לפעול יש להיכנס מחדש.</span>`
      + `<button class="btn primary" type="button" id="viewOnlyLogin">היכנס מחדש</button>`;
    document.body.appendChild(bar);
    bar.querySelector("#viewOnlyLogin").addEventListener("click", viewOnlyReenter);
  }
}
async function viewOnlyReenter() {
  try { await post("/logout"); } catch (e) { /* הסשן כבר פג בשרת — המסך הבא הוא כניסה בכל מקרה */ }
  clearInterval(idleTimer); setViewOnly(false); ME = null; showLogin();
}
/* בצפייה בלבד: ניווט וצפייה פתוחים; כל פעולה (כפתור, שדה, מתג) נעצרת ומבקשת כניסה מחדש. */
document.addEventListener("click", (e) => {
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  if (!VIEW_ONLY || !e.target || !e.target.closest) return;
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  const act = e.target.closest("button,.btn,input,select,textarea,[role=switch],label.msw,a[onclick]");
  if (!act || act.closest("#viewOnlyBar,.inventory-node,.rail,.vcenter-tab,.tabs,.tab,summary,.user,.user-menu")) return;
  e.preventDefault(); e.stopPropagation();
  toast("צפייה בלבד — כדי לפעול יש להיכנס מחדש");
}, true);

/* #2874 (נדב 23/11, אושר המוקאפ: "הסשן לא נסגר"): בסבב פעיל מסך הצפייה בלבד אינו מתנתק, גם לא בשרת. השרת מבטל עוגייה שלא נראתה
   console_idle_seconds (ועוד דקה, #2414), ולשונית מוסתרת אינה מתשאלת, ולכן בלי אות העוגייה נעלמת מתחת לצפייה בלבד. האות: GET /room
   בדקה האחרונה לפני ה-idle ובצפייה בלבד, לכל היותר אחד בדקה. הוא פעילות בשרת (אינו poll של המוניטור, #2493), והוא גם מה שמכריע:
   ROOM נקרא מהשרת, וסבב שנגמר מסיים את הצפייה והניתוק הרגיל חל. האות יוצא רק מהדף הפתוח והמחובר, ובלעדיו השרת מנתק כרגיל.
   כשל בקריאה לא מחזיק כלום: השרת רואה שקט. */
let roundPingAt = 0;
function roundKeepAlive(now = Date.now()) {
  if (!ME || now - roundPingAt < Math.min(60000, ME.idle_seconds * 500)) return false;
  roundPingAt = now;
  api("/room").then((v) => { if (ME) ROOM = v && Array.isArray(v.machines) ? v : null; }, () => {});
  return true;
}

function startIdleWatch() {
  clearInterval(idleTimer);
  if (!ME || !ME.idle_seconds) return;
  noteActivity();
  let inFlight = false;
  idleTimer = setInterval(async () => {
    const idle = (Date.now() - lastActivity) / 1000;
    const left = ME.idle_seconds - idle;
    if (left > 0) idleKeepAlive();
    if (left <= 60 && (left > 0 || activeRoundNow())) roundKeepAlive();   // #2874: קורא את הסבב מהשרת ומחזיק את העוגייה בצפייה בלבד
    if (left <= 0 && activeRoundNow()) { if (!VIEW_ONLY) setViewOnly(true); return; }   // #2874: סבב פעיל — צפייה בלבד, לא ניתוק
    if (left <= 0) {
      if (VIEW_ONLY) setViewOnly(false);   // הסבב נגמר בזמן הצפייה: חוזרים להתנהגות הרגילה
      if (inFlight) return;
      inFlight = true;
      try {
        await post("/logout");
        clearInterval(idleTimer);
        ME = null;
        showLogin();
        $("#login-error").textContent = "נותקת עקב חוסר פעילות.";
      } catch (error) {
        toast("הניתוק לא אושר (" + error.message + ") — הסשן עדיין פעיל. מנסה שוב.");
      } finally {
        inFlight = false;
      }
    } else if (left <= 30 && !idleWarned) {
      idleWarned = true;
      toast(`ניתוק בעוד ${Math.ceil(left)} שניות עקב חוסר פעילות`);
    }
  }, 1000);
}

/* ---------- כניסה (#1085 שלב ב') ----------
   חמשת המסכים מ-loginHtml(state) לפי המוקאפ. ה-API לא משתנה. */

const PW_SPECIAL_RE = /[!@#$%^&*(),.?":{}|<>]/;
const LOGIN_ALERT_ICON = '<svg class="ui-icon" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg>';
const LOGIN_CHECK_ICON = '<i><svg class="ui-icon" viewBox="0 0 24 24"><path d="M5 13l4 4L19 7"/></svg></i>';

let LOGIN = { screen: "login", username: "", error: "",
              challenge: "", secret: "", otpauth: "", svg: "", backupCodes: [],
              savedAck: false, otpBackup: false, otp: ["", "", "", "", "", ""] };

function passwordPolicy(pw) {
  const v = String(pw || "");
  const len = v.length >= 8;
  const alpha = /[A-Za-z]/.test(v);
  const digit = /\d/.test(v);
  const special = PW_SPECIAL_RE.test(v);
  return { len, alpha, digit, special, all: len && alpha && digit && special };
}

function passwordCanSubmit(current, next, confirm) {
  return !!(passwordPolicy(next).all && String(current || "").length > 0
            && next === confirm && String(next).length > 0);
}

function setupContinueEnabled(ack) { return !!ack; }

function secretBlocks(secret) {
  return String(secret || "").replace(/\s+/g, "").replace(/(.{4})/g, "$1 ").trim();
}

function otpFromPaste(text) {
  const d = String(text || "").replace(/\D/g, "").slice(0, 6).split("");
  while (d.length < 6) d.push("");
  return d;
}

function loginErrorMessage(status, body, retryAfter) {
  body = body || {};
  if (status === 401) return "שם משתמש או סיסמה שגויים";
  if (status === 403 && body.error === "deploy_no_console")
    return body.message_he || "משתמש הפצה עובד ממחשב הבנייה, לא מהקונסולה";
  // #2443: the per-account cap — the server's sentence says what happened and when it opens
  if (status === 429 && body.error === "login_account_capped" && body.message_he)
    return body.message_he;
  if (status === 429) {
    const sec = Number(retryAfter);
    const mins = Number.isFinite(sec) && sec > 0 ? Math.max(1, Math.ceil(sec / 60)) : 15;
    return "החשבון נעול ל-" + mins + " דקות";
  }
  if (status === 403 && retryAfter) {
    const sec = Number(retryAfter);
    const mins = Number.isFinite(sec) && sec > 0 ? Math.max(1, Math.ceil(sec / 60)) : 15;
    return "החשבון נעול ל-" + mins + " דקות";
  }
  return body.message_he || body.detail || ("שגיאה " + status);
}

function loginStateFromResponse(status, body, retryAfter, prev) {
  prev = prev || {};
  body = body || {};
  if (status === 200 && body.must_change_password)
    return { screen: "change", username: prev.username || "", error: "" };
  if (status === 200 && body.mfa_required)
    return { screen: "mfa", username: prev.username || "", challenge: body.challenge,
             otp: ["", "", "", "", "", ""], otpBackup: false, error: "" };
  if (status === 200 && body.mfa_enrollment_required)
    return { screen: "setup", username: prev.username || "", error: "" };
  if (status === 200 && (body.username || body.ok || body.mfa_enabled))
    return { screen: "app" };
  return { screen: "login", username: prev.username || "",
           error: loginErrorMessage(status, body, retryAfter), fieldErr: true };
}

function mfaRejectedState(body, prev) {
  // ‏#1120: קוד שגוי צורך את ה-challenge בשרת — אין למה להישאר במסך
  // הקוד. חזרה לכניסה עם השם שהוקלד ועם הודעת השרת כלשונה.
  prev = prev || {};
  return { screen: "login", username: prev.username || "",
           challenge: "", otp: ["", "", "", "", "", ""], otpBackup: false, fieldErr: false,
           error: (body && body.detail) || "קוד שגוי — היכנס מחדש" };
}

function loginMsg(text) {
  if (!text) return '<p class="msg" id="login-error" role="alert"></p>';
  return `<p class="msg" id="login-error" role="alert">${LOGIN_ALERT_ICON}<span>${esc(text)}</span></p>`;
}

function loginEye(id) {
  return `<button type="button" class="eye pw-eye" data-pw="${id}">הצג</button>`;
}

function loginFormHtml(state) {
  const err = state.fieldErr ? " err" : "";
  const user = esc(state.username || "");
  return `<form id="login-form">
    <h1 class="title">כניסה</h1>
    <div class="f${err}"><label for="login-user">שם משתמש</label>
      <input id="login-user" type="text" dir="ltr" autocomplete="username" value="${user}" autofocus></div>
    <div class="f pw${err}"><label for="login-pass">סיסמה</label>
      <input id="login-pass" type="password" dir="ltr" autocomplete="current-password">${loginEye("login-pass")}</div>
    ${state.notice ? `<p class="msg ok" id="login-notice" role="status"><span>${esc(state.notice)}</span></p>` : ""}${loginMsg(state.error)}
    <button class="btn" type="submit">היכנס</button>
  </form>`;
}

function loginChangeHtml(state) {
  const rules = passwordPolicy(state.next || "");
  const mismatch = !!(state.confirm && state.confirm !== state.next);
  const ready = passwordCanSubmit(state.current, state.next, state.confirm);
  const row = (key, label) =>
    `<li data-rule="${key}" class="${rules[key] ? "ok" : ""}">${LOGIN_CHECK_ICON}${label}</li>`;
  return `<form id="pw-change-form">
    <h1 class="title sub">בחר סיסמה חדשה</h1>
    <p class="lead">הסיסמה הראשונית של <span class="mono">${esc(state.username || "")}</span> חייבת להתחלף לפני הכניסה.</p>
    <div class="f pw"><label for="pw-change-current">סיסמה נוכחית</label>
      <input id="pw-change-current" type="password" dir="ltr" autocomplete="current-password" value="${esc(state.current || "")}">${loginEye("pw-change-current")}</div>
    <div class="f pw"><label for="pw-change-new">סיסמה חדשה</label>
      <input id="pw-change-new" type="password" dir="ltr" autocomplete="new-password" value="${esc(state.next || "")}">${loginEye("pw-change-new")}</div>
    <ul class="rules" id="pw-rules" aria-live="polite">
      ${row("len", "לפחות 8 תווים")}${row("alpha", "אותיות")}${row("digit", "ספרות")}${row("special", "תו מיוחד (‏!@#$…)")}
    </ul>
    <div class="f pw${mismatch ? " err" : ""}" id="pw-change-confirm-wrap"><label for="pw-change-confirm">אימות הסיסמה החדשה</label>
      <input id="pw-change-confirm" type="password" dir="ltr" autocomplete="new-password" value="${esc(state.confirm || "")}">${loginEye("pw-change-confirm")}</div>
    ${mismatch ? `<p class="msg" role="alert">${LOGIN_ALERT_ICON}<span>הסיסמאות אינן זהות</span></p>` : ""}
    ${loginMsg(state.error)}
    <button class="btn" type="submit" id="pw-change-go"${ready ? "" : " disabled"}>שמור והמשך</button>
  </form>`;
}

function loginMfaHtml(state) {
  const otp = (state.otp || otpFromPaste("")).slice(0, 6);
  const cells = otp.map((d, i) =>
    `<input dir="ltr" inputmode="numeric" maxlength="1" aria-label="ספרה ${i + 1}" value="${esc(d)}" data-otp="${i}">`).join("");
  const backup = state.otpBackup
    ? `<div class="f"><label for="mfa-backup">קוד גיבוי</label>
         <input id="mfa-backup" class="mono" type="text" dir="ltr" autocomplete="one-time-code" value="${esc(state.backupCode || "")}"></div>`
    : `<div class="otp" id="otp" aria-label="קוד אימות בן 6 ספרות">${cells}</div>`;
  return `<form id="mfa-form">
    <h1 class="title sub">הקוד מאפליקציית האימות</h1>
    <p class="lead"><span class="mono">${esc(state.username || "")}</span> · שישה תווים, מתחלף כל 30 שניות</p>
    ${backup}
    ${loginMsg(state.error)}
    <button class="btn" type="submit">אמת</button>
    ${state.otpBackup ? "" : `<button type="button" class="link" id="mfa-use-backup">השתמש בקוד גיבוי</button>`}
  </form>`;
}

function loginSetupHtml(state) {
  // ‏#1150: בלי svg = python3-qrcode חסר בשרת. אומרים זאת בשם, לא מסתירים.
  const qr = state.svg
    ? `<div class="qr" aria-label="קוד QR להגדרת האפליקציה">${state.svg}</div>`
    : `<p class="msg" role="alert">${LOGIN_ALERT_ICON}<span>אין QR — החבילה python3-qrcode חסרה בשרת; הקלד את הסוד ידנית</span></p>`;
  const account = `ImageSrv:${state.username || ""}`;
  return `<form id="setup-form">
    <h1 class="title sub">הגדרת אימות דו-שלבי</h1>
    <p class="lead">סרוק באפליקציית אימות (Google Authenticator, Microsoft Authenticator, Aegis) והקלד את הקוד שהיא מציגה.</p>
    <div class="qr-row">${qr}<div class="secret"><span>חשבון: <span class="mono">${esc(account)}</span></span>
      <div class="f pw"><label for="setup-secret">או הקלד את הסוד ידנית</label><input id="setup-secret" class="mono" type="password" dir="ltr" readonly value="${esc(secretBlocks(state.secret))}">${loginEye("setup-secret")}</div>
    </div></div>
    <div class="f"><label for="setup-code">הקוד מהאפליקציה</label>
      <input id="setup-code" class="mono" dir="ltr" inputmode="numeric" maxlength="6" autocomplete="one-time-code" value="${esc(state.setupCode || "")}"></div>
    ${loginMsg(state.error)}
    <button class="btn" type="submit" id="setup-verify">אמת והפעל</button>
  </form>`;
}

function loginCodesHtml(state) {
  const codes = state.backupCodes || [];
  const ready = setupContinueEnabled(state.savedAck);
  return `<form id="codes-form">
    <h1 class="title sub">האימות הדו-שלבי פעיל</h1>
    <p class="lead">מעכשיו כל כניסה תבקש קוד. אם הטלפון אובד, קוד גיבוי הוא הדרך היחידה להיכנס.</p>
    <div class="backup">
      <h2>8 קודי גיבוי — שמור אותם</h2>
      <p>כל קוד עובד פעם אחת. הם לא יוצגו שוב.</p>
      <div class="codes">${codes.map((c) => `<span>${esc(c)}</span>`).join("")}</div>
    </div>
    <div class="actions2">
      <button class="btn sec" type="button" id="codes-print">הדפס</button>
      <button class="btn sec" type="button" id="codes-copy">העתק</button>
    </div>
    <label class="check" style="margin-top:20px"><input type="checkbox" id="saved-ack"${state.savedAck ? " checked" : ""}> שמרתי את הקודים במקום בטוח</label>
    <button class="btn" type="submit" id="setup-done"${ready ? "" : " disabled"}>המשך לקונסולה</button>
  </form>`;
}

function loginHtml(state) {
  const s = state || LOGIN;
  if (s.screen === "change") return loginChangeHtml(s);
  if (s.screen === "mfa") return loginMfaHtml(s);
  if (s.screen === "setup") return loginSetupHtml(s);
  if (s.screen === "codes") return loginCodesHtml(s);
  return loginFormHtml(s);
}

function paintLoginFoot() {
  const host = $("#login-foot-host");
  if (host) host.textContent = (ME && ME.server_name) || (typeof location !== "undefined" && location.hostname) || "";
  const ver = $("#login-foot-ver");
  if (ver) ver.textContent = (ME && ME.version)
    ? `${ME.version}${ME.version_verified === false ? " · לא מאומת" : ""}` : "";
  const label = $("#login-foot-tls-label");
  const tls = $("#login-foot-tls");
  const fp = ME && ME.tls && ME.tls.fingerprint_sha256;
  if (label) label.textContent = fp ? "TLS " + tlsModeHe(ME.tls) : "";
  if (tls) {
    tls.textContent = fp ? fp.slice(0, 23) + "…" : "";
    tls.title = fp ? "SHA-256 " + fp : "";
  }
  /* מפרידים רק בין ערכים שקיימים — לפני כניסה אין גרסה ו-TLS, ואז "host · ·" היה שורה עם נקודות יתומות. */
  const has = (el) => !!(el && el.textContent);
  const sep1 = $("#login-foot-sep1"), sep2 = $("#login-foot-sep2");
  if (sep1) sep1.hidden = !(has(host) && has(ver));
  if (sep2) sep2.hidden = !(has(tls) && (has(ver) || has(host)));
}

function loginRender(state) {
  if (state) Object.assign(LOGIN, state);
  const body = $("#login-body");
  if (body) body.innerHTML = loginHtml(LOGIN);
  paintLoginFoot();
  const first = body && body.querySelector("input:not([type=checkbox])");
  if (first && typeof first.focus === "function") first.focus();
}

function showLogin() {
  ME = null;
  OVERVIEW = IMAGES = FOLDERS = MACHINES = GROUPS = HEALTH = NETCFG = USERS = JOURNAL = SETTINGS = null; LOG.rows = null;
  SERVER_CTX = null; PRIMARY_ME = null;   // ‏#1179
  SESSION_MACHINES = {group:null,list:[]};
  CAPTURE_TASKS = [];
  dockStore(false); HOME_DOCK_HAD = null;   // הכניסה הבאה — דוק סגור
  try {
    const dock = document.getElementById("taskPanel");
    if (dock && dock.classList.contains("open")) { dock.classList.remove("open"); document.body.classList.remove("tasks-open"); }
  } catch (e) { /* קוסמטי */ }
  clearInterval(pollTimer);
  closeDrawer(); closeModal();
  clearInterval(idleTimer);
  // ‏#1853: ‏#app רק מוסתר — צופה מוניטור שנשאר בו ממשיך לרוץ, מחזיק את הגשר ואת המנעול (4409).
  document.querySelectorAll("iframe.mon-frame").forEach((frame) => frame.remove());
  MON_SEL = ""; MON_OUT = false;
  $("#login").classList.remove("hidden");
  $("#app").classList.add("hidden");
  applyTheme("auto");   // #1093/#1499: מסך הכניסה בהיר (ברירת המחדל); המטמון נמחק
  const keptUser = LOGIN.username || "";
  const keptErr = LOGIN.error || "";
  LOGIN = { screen: "login", username: keptUser, error: keptErr,
            challenge: "", secret: "", otpauth: "", svg: "", backupCodes: [],
            savedAck: false, otpBackup: false, otp: ["", "", "", "", "", ""] };
  loginRender();
}

/* נדב 18/10 (TA, b951c1fd: "התחברתי עכשיו, והלשוניות לא היו סגורות"): אחרי **כל** כניסה — העץ במצב
   ההתחלתי של index.html (TA פתוח; מלאי, תשתית וניהול מקופלים; כל שרת משנה מקופל) ו"סקירה כללית" נבחרת
   (showApp). הקונסולה אינה חוזרת לדף אחרון (אין hash, אין זיכרון דף); אבל ה-DOM של העץ נשאר בין
   יציאה לכניסה באותו דף — מה שהמשתמש פתח לפני היציאה (או ניתוק בחוסר פעילות) נשאר פתוח. המצב
   נלכד פעם אחת בטעינת הדף (TREE_INITIAL, init); רענון (F5) בתוך session קיים — init → showApp, בלי איפוס. */
let TREE_INITIAL = null;
function treeBoxOpen(box) { return !(box.hasAttribute("hidden") || (box.style && box.style.display === "none")); }
function treeSnapshot() {
  const srv = document.getElementById("srvTA");
  if (!srv) return null;
  const snap = { srvTA: treeBoxOpen(srv) };
  srv.querySelectorAll(".inventory-children[id]").forEach((box) => { snap[box.id] = treeBoxOpen(box); });
  return snap;
}
function treeSetOpen(box, on) {
  if (on) { box.removeAttribute("hidden"); if (box.style) box.style.removeProperty("display"); }
  else box.setAttribute("hidden", "");
  const owner = box.previousElementSibling;
  if (!owner || !owner.classList || !owner.classList.contains("inventory-node")) return;
  owner.setAttribute("aria-expanded", String(on));
  const arrow = owner.querySelector(".tree-arrow");
  if (arrow) { arrow.dataset.open = String(on); arrow.textContent = on ? "▾" : "▸"; }
}
function resetTreeToInitial() {
  for (const [id, on] of Object.entries(TREE_INITIAL || {})) {
    const box = document.getElementById(id);
    if (box) treeSetOpen(box, on);
  }
  const sec = document.getElementById("secondaryServers");   // כל שרת משנה — מקופל, וכל מה שבתוכו
  if (sec) sec.querySelectorAll(".inventory-children").forEach((box) => treeSetOpen(box, false));
}

async function enterApp() {
  SERVER_CTX = null;
  resetTreeToInitial();   // נדב 18/10: אחרי כניסה — העץ ההתחלתי, לא מה שנשאר מלפני היציאה
  for (const k of Object.keys(SERVER_HEALTH)) delete SERVER_HEALTH[k];   // ונקודות המצב — נמדדות מחדש
  ME = PRIMARY_ME = await api("/me");
  LOGIN = { screen: "login", username: "", error: "",
            challenge: "", secret: "", otpauth: "", svg: "", backupCodes: [],
            savedAck: false, otpBackup: false, otp: ["", "", "", "", "", ""] };
  await showApp();
  restoreTaskDock();
}

async function showApp() {
  applyServerTheme(ME);
  $("#login").classList.add("hidden");
  $("#app").classList.remove("hidden");
  closeUserMenu();
  closeDrawer();
  closeModal();
  restoreNav();
  const userBtn = document.querySelector(".topbar .user");
  if (userBtn) {
    const avatar = userBtn.querySelector(".avatar");
    const label = userBtn.querySelector("span");
    if (avatar) avatar.textContent = ME.username.slice(0, 2);
    if (label) label.textContent = ME.username;
  }
  const menuHead = document.querySelector("#userMenu .user-menu-head strong");
  const menuSub = document.querySelector("#userMenu .user-menu-head small");
  if (menuHead) menuHead.textContent = ME.username;
  if (menuSub) menuSub.textContent = ME.role === "admin" ? "מנהל" : "הפצה";
  // ‏#915: הגרסה מגיעה מ-/me (תג git של עץ השרת) — לא מחרוזת ב-HTML.
  // ‏null = אין תג על העץ, ואז לא מציגים מספר שאין לו מקור.
  const versionEl = document.getElementById("serverVersion");
  if (versionEl) versionEl.textContent = ME.version
    ? `${ME.version}${ME.version_verified === false ? " · לא מאומת" : ""}` : "";
  document.querySelectorAll("[data-admin]").forEach(
    (el) => el.classList.toggle("hidden", ME.role !== "admin"));
  // רכיבים מותנים ביכולת נגזרת-שרת (#655/#723): מוצגים רק כשהדגל
  // המתאים ב-capabilities הוא true. הדגל הוא הסמכות — לא התפקיד לבדו.
  const caps = ME.capabilities || {};
  document.querySelectorAll("[data-cap]").forEach(
    // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
    (el) => el.classList.toggle("hidden", !el.dataset.cap.split("|").some((cap) => caps[cap])));   // "a|b" = אחת מהיכולות
  pages.deploy.tabs = deployTabs();
  applyView();   // ‏#3025: בסיסי/מתקדם, לפי /me — אחרי data-admin/data-cap
  applyServerName();
  renderActivity();
  selectPageById("home");
  if (isAdmin()) { loadMachines(); loadHealth(); loadNetDeploy(); if (typeof loadBrainAsks === "function") loadBrainAsks(); }   // ‏#3654: שאלות המוח בפעמון
  loadImages();
  populateSidebarImages();
  populateSidebarGroups();
  populateSidebarSecondaries().catch((e) => toast("טעינת שרתי המשנה נכשלה: " + e.message))
    .then(() => refreshServerDots());   // נדב 18/10: נקודת המצב של כל שרת בעץ
  if (isAdmin() && typeof loadNet === "function") {
    loadNet().catch((e) => toast("טעינת כרטיסי הרשת נכשלה: " + e.message));
  }
  if (isAdmin() && typeof nicsvcBoot === "function") nicsvcBoot();   // ‏#705: פס "ממתין לאישור" בכל דף
  updateAlertBadge();
  startIdleWatch();
  startStatusWatch();
  if (typeof welcomeBoot === "function") welcomeBoot();   // ‏#3039: "צעדים ראשונים" / "מה חדש" — פעם אחת לכל מנהל ולכל גרסה
  // ‏#1301 (update_screen.js): "עודכן ל-vX ✓" רק אם /me מדווח אותה גרסה; עדכון שרץ — המסך נפתח מעצמו.
  if (typeof updAfterReload === "function") updAfterReload();
  if (typeof updResume === "function") updResume().catch(() => {});
}

async function loginFetch(path, body) {
  const response = await apiFetch("/api/console" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify(body || {}),
  });
  let data = {};
  try { data = await response.json(); } catch (e) {}
  return { ok: response.ok, status: response.status, body: data,
           retryAfter: response.headers.get("Retry-After") };
}

async function loginSubmitCredentials() {
  const username = ($("#login-user") && $("#login-user").value || "").trim();
  const password = ($("#login-pass") && $("#login-pass").value) || "";
  LOGIN.username = username;
  const r = await loginFetch("/login", { username, password });
  const next = loginStateFromResponse(r.status, r.body, r.retryAfter, LOGIN);
  if (next.screen === "app") { await enterApp(); return; }
  if (next.screen === "setup") { await loginStartSetup(next); return; }
  loginRender(next);
}

async function loginSubmitPassword() {
  const current = ($("#pw-change-current") && $("#pw-change-current").value) || "";
  const next = ($("#pw-change-new") && $("#pw-change-new").value) || "";
  const confirm = ($("#pw-change-confirm") && $("#pw-change-confirm").value) || "";
  if (!passwordCanSubmit(current, next, confirm)) return;
  const r = await loginFetch("/me/password", { current_password: current, new_password: next });
  if (!r.ok) { loginRender({ error: r.body.detail || r.body.message_he || "החלפת הסיסמה נכשלה" }); return; }
  if (r.body.mfa_enrollment_required) { await loginStartSetup({ screen: "setup", username: LOGIN.username }); return; }
  await enterApp();
}

function loginReadOtp() {
  if (LOGIN.otpBackup) return (($("#mfa-backup") && $("#mfa-backup").value) || "").trim();
  const cells = document.querySelectorAll("#otp input");
  let code = "";
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  cells.forEach((c) => { code += (c.value || "").replace(/\D/g, "").slice(0, 1); });
  return code;
}

async function loginSubmitMfa() {
  const code = loginReadOtp();
  const r = await loginFetch("/login/mfa", {
    challenge: LOGIN.challenge, code,
  });
  if (r.status === 401) {
    loginRender(mfaRejectedState(r.body, LOGIN));
    return;
  }
  const next = loginStateFromResponse(r.status, r.body, r.retryAfter, LOGIN);
  if (next.screen === "app") { await enterApp(); return; }
  loginRender(next);
}

async function loginStartSetup(base) {
  const r = await loginFetch("/me/mfa/setup", {});
  if (!r.ok) { loginRender({ screen: "setup", username: (base && base.username) || LOGIN.username,
    error: r.body.detail || "הגדרת MFA נכשלה" }); return; }
  loginRender({
    screen: "setup", username: (base && base.username) || LOGIN.username, error: "",
    secret: r.body.secret || "", otpauth: r.body.otpauth_url || "", svg: r.body.svg || "",
    setupCode: "",
  });
}

async function loginSubmitSetup() {
  const code = (($("#setup-code") && $("#setup-code").value) || "").trim();
  const v = await loginFetch("/me/mfa/verify", { code });
  if (!v.ok) { loginRender({ error: "קוד שגוי", setupCode: code }); return; }
  const en = await loginFetch("/me/mfa/enable", { code });
  if (!en.ok) { loginRender({ error: en.body.detail || "קוד שגוי", setupCode: code }); return; }
  loginRender({ screen: "codes", backupCodes: en.body.backup_codes || [], savedAck: false, error: "" });
}

async function loginOnSubmit(event) {
  event.preventDefault();
  const id = event.target && event.target.id;
  try {
    if (id === "login-form") await loginSubmitCredentials();
    else if (id === "pw-change-form") await loginSubmitPassword();
    else if (id === "mfa-form") await loginSubmitMfa();
    else if (id === "setup-form") await loginSubmitSetup();
    else if (id === "codes-form") {
      if (!setupContinueEnabled(LOGIN.savedAck)) return;
      await enterApp();
    }
  } catch (error) {
    loginRender({ error: error.message });
  }
}

function loginToggleEye(eye) {
  const input = document.getElementById(eye.dataset.pw);
  if (!input) return;
  const showing = input.type === "text";
  input.type = showing ? "password" : "text";
  eye.textContent = showing ? "הצג" : "הסתר";
}

function loginOnClick(event) {
  const eye = event.target.closest && event.target.closest("[data-pw]");
  if (eye) { loginToggleEye(eye); return; }
  if (event.target.id === "mfa-use-backup") {
    loginRender({ otpBackup: true, error: "" });
    return;
  }
  if (event.target.id === "codes-copy") {
    const text = (LOGIN.backupCodes || []).join("\n");
    if (navigator.clipboard && navigator.clipboard.writeText)
      navigator.clipboard.writeText(text).then(() => toast("הקודים הועתקו"), () => toast("ההעתקה נכשלה"));
    else toast("ההעתקה אינה זמינה");
    return;
  }
  if (event.target.id === "codes-print") {
    printBackupCodes(LOGIN.backupCodes || []);
  }
}

function printBackupCodes(codes) {
  const w = window.open("", "_blank");
  if (!w) { toast("הדפדפן חסם את חלון ההדפסה"); return; }
  w.document.write("<!doctype html><html dir=\"rtl\"><head><meta charset=\"utf-8\"><title>קודי גיבוי ImageSrv</title></head><body><h1>קודי גיבוי</h1><pre dir=\"ltr\">"
    + codes.map((c) => String(c)).join("\n") + "</pre></body></html>");
  w.document.close();
  w.print();
}

function loginOnInput(event) {
  const t = event.target;
  if (!t) return;
  if (t.id === "pw-change-current" || t.id === "pw-change-new" || t.id === "pw-change-confirm") {
    LOGIN.current = ($("#pw-change-current") && $("#pw-change-current").value) || "";
    LOGIN.next = ($("#pw-change-new") && $("#pw-change-new").value) || "";
    LOGIN.confirm = ($("#pw-change-confirm") && $("#pw-change-confirm").value) || "";
    const focused = t.id;
    loginRender();
    const again = document.getElementById(focused);
    if (again) { again.focus(); if (typeof again.setSelectionRange === "function") again.setSelectionRange(again.value.length, again.value.length); }
    return;
  }
  if (t.id === "saved-ack") {
    LOGIN.savedAck = !!t.checked;
    const btn = $("#setup-done");
    if (btn) btn.disabled = !setupContinueEnabled(LOGIN.savedAck);
    return;
  }
  if (t.dataset && t.dataset.otp != null) {
    t.value = t.value.replace(/\D/g, "").slice(0, 1);
    const i = Number(t.dataset.otp);
    if (t.value && t.parentNode) {
      const next = t.parentNode.querySelector(`[data-otp="${i + 1}"]`);
      if (next) next.focus();
    }
  }
}

function loginOnKeydown(event) {
  const t = event.target;
  if (!t || t.dataset.otp == null) return;
  if (event.key === "Backspace" && !t.value && t.parentNode) {
    const i = Number(t.dataset.otp);
    const prev = t.parentNode.querySelector(`[data-otp="${i - 1}"]`);
    if (prev) prev.focus();
  }
}

function loginOnPaste(event) {
  const t = event.target;
  if (!t || t.dataset.otp == null) return;
  const d = otpFromPaste((event.clipboardData && event.clipboardData.getData("text")) || "");
  if (d.filter(Boolean).length < 2) return;
  event.preventDefault();
  const cells = t.parentNode.querySelectorAll("[data-otp]");
  cells.forEach((c, k) => { c.value = d[k] || ""; });
  const last = Math.min(d.filter(Boolean).length, 5);
  if (cells[last]) cells[last].focus();
}

(function bindLogin() {
  const root = $("#login");
  if (!root || root.dataset.loginBound) return;
  root.dataset.loginBound = "1";
  root.addEventListener("submit", loginOnSubmit);
  root.addEventListener("click", loginOnClick);
  root.addEventListener("input", loginOnInput);
  root.addEventListener("keydown", loginOnKeydown);
  root.addEventListener("paste", loginOnPaste);
  loginRender({ screen: "login" });
})();

/* ‏#1179: בהקשר שרת משנה — לחיצה על צומת **של הראשי** בעץ יוצאת מההקשר לפני ה-onclick שלו
   (רוב הצמתים קוראים ל-selectPageById, שבהקשר שרת משנה היה נשאר בשרת המשנה); חץ פתיחה אינו ניווט.
   קישור הורדה של הקונסולה (CSV, אימג') היה מוריד קובץ של הראשי — נחסם. */
document.addEventListener("click", (event) => {
  const t = event.target;
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  if (!SERVER_CTX || !t || !t.closest) return;
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  const node = t.closest(".inventory-node");
  const handler = node ? node.getAttribute("onclick") || "" : "";
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  if (node && handler && !handler.startsWith("toggleInventoryGroup") && !t.closest(".tree-arrow")
      && node.closest("#sidebar") && !node.closest("#secondaryServers")) setServerContext(null);
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  if (t.closest('a[href^="/api/console/"]')) { event.preventDefault(); event.stopPropagation(); toast(SECONDARY_READ_ONLY); }
}, true);
$("#logout").addEventListener("click", async () => { await post("/logout"); ME = null; showLogin(); });

/* ---------- shell: עמודים, ניווט, drawer, modal ---------- */

function pagePlaceholder() {
  return '<div class="card"><div class="card-b">טוען נתונים…</div></div>';
}

function formatGB(bytes) {
  if (bytes == null) return "-";
  const n = Number(bytes);
  if (!Number.isFinite(n) || n < 0) return "—";
  return (n / (1024 ** 3)).toFixed(1) + " GB";
}

function fmtBytes(n) {
  if (n == null) return "–";
  let v = Number(n);
  if (!Number.isFinite(v) || v < 0) return "–";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return v.toFixed(v >= 100 || i === 0 ? 0 : 1) + " " + units[i];
}

function imageOsLabel(os) {
  if (os === "windows") return "Windows";
  if (os === "linux") return "לינוקס";
  return os && os !== "unknown" ? os : "—";
}

function findImage(id) {
  if (id == null || id === "") return null;
  try { id = decodeURIComponent(id); } catch (e) {}
  return (IMAGES || []).find((x) => x.id === id) || null;
}

function sessionImage(s) {
  return (s && (s.image_name || s.label || s.image_id)) || "";
}

function sessionGroup(s) {
  return (s && (s.group_label || s.group || s.class || s.group_id)) || "";
}

function sessionExpected(s) {
  if (!s) return 0;
  const n = s.expected_clients ?? s.expected;
  return Number(n) || 0;
}

function sessionProgressPct(s) {
  if (!s) return null;
  if (typeof s.progress === "number" && Number.isFinite(s.progress)) {
    return Math.max(0, Math.min(100, Math.round(s.progress)));
  }
  const members = s.members || [];
  let known = 0, sum = 0;
  for (const m of members) {
    if (m.done || m.state === "done") { sum += 100; known++; continue; }
    const p = Progress.view(m);
    if (p.percent != null) { sum += p.percent; known++; }
  }
  if (known) return Math.round(sum / known);
  return null;
}

function stateLabel(state) {
  if (state === "running") return "פעיל";
  if (state === "open") return "פתוח";
  if (state === "failed") return "נכשל";
  if (state === "closed") return "נסגר";
  return state || "—";
}

function sessionStateText(session) {
  if (session && session.state === "failed") return `נכשל: ${session.failed_reason || "סיבה לא ידועה"}`;
  return stateLabel(session && session.state);
}

function stateClass(state) {
  if (state === "running") return "ok";
  if (state === "open") return "warn";
  if (state === "closed" || state === "failed") return "err";
  return "";
}

/* עיקרון 5 (#517): קריאת /overview שנכשלה מסמנת את הכרטיס כישן — ולא
   חוזרת בשקט. "לא נקרא" ו"נקרא, ריק" הם שני מצבים נבדלים. */
function markStatusStale() {
  overviewError = "מצב השרת לא נקרא. עדכון אחרון: " + (overviewLastOk || "אף פעם");
  if (ME && (current === "home" || current === "deploy")) renderCurrent();
}
function markStatusFresh() {
  overviewError = ""; overviewLastOk = fmtHour(new Date().toISOString());   // #1933: שעון השרת
}
async function refreshStatus() {
  let data;
  try { data = await api("/overview"); } catch (e) {
    // #826: the task panel must show the failed read too — the old loadOverview
    // did this in `finally`, and the rewrite dropped it on the failure path.
    markStatusStale(); if (typeof renderActivity === "function") renderActivity(); return;
  }
  if (!ME) return;
  OVERVIEW = data; markStatusFresh();
  if (current === "home" || current === "deploy") renderCurrent();
  if (typeof renderActivity === "function") renderActivity();
}

async function loadImages() {
  try {
    [IMAGES, FOLDERS] = await Promise.all([api("/images"), api("/folders")]);
    await loadDeletedImages();   // ‏#3185: כשל בו אינו מפיל את הספרייה — הלשונית אומרת "לא נקרא"
    if (typeof loadIsos === "function" && isoTabs()) loadIsos();   // ‏#404: מונה הלשונית; כשל בו אינו מפיל את האימג'ים
    if (IMAGES_FOLDER && !(FOLDERS || []).some((f) => f.name === IMAGES_FOLDER)) {
      IMAGES_FOLDER = null;
    }
    populateSidebarImages();
    if (current === "images") renderCurrent();
  } catch (e) {
    toast("טעינת הספרייה נכשלה: " + e.message);
  }
}

async function loadMachines() {
  try {
    [MACHINES, GROUPS, DISK_FAILURES, SHRINK_RECORDS] = await Promise.all([
      api("/machines"), api("/groups"), api("/disk-failures"), api("/shrink-records")]);
    // ‏#954 גל 3: IP / נראה לאחרונה / שלב אתחול מ-/net, "מחובר" מ-/monitor/machines.
    // קריאה שנכשלה = "לא נקרא" (null), לא רשימה ריקה (עיקרון 5).
    // ‏גל 3א: מצב המגירות בזמן סבב מ-/room (אובייקט המשכפלים); הקליטות מ-/tasks (אובייקט הבנייה).
    const [net, mon, room, hist, boot] = await Promise.allSettled([api("/net"), api("/monitor/machines"), api("/room"), api("/room/history"), api("/machines/boot-preview")]);
    BOOT_PREVIEW = boot.status === "fulfilled" && boot.value && boot.value.machines ? boot.value : null;   // ‏#2550: כישלון = "לא נקרא"
    BOOT_PREVIEW_AT = Date.now();
    ROOM_HISTORY = hist.status === "fulfilled" && Array.isArray(hist.value) ? hist.value : null;   // ‏#980 §3
    NET = net.status === "fulfilled" && Array.isArray(net.value) ? net.value : null;   // תשובה שאינה רשימה = לא נקרא
    NET_ERR = net.status === "rejected" ? (net.reason && net.reason.message) || "" : "";
    MONITOR_ROWS = mon.status === "fulfilled" && Array.isArray(mon.value) ? mon.value : null;
    ROOM = room.status === "fulfilled" && room.value && Array.isArray(room.value.machines) ? room.value : null;
    ROOM_KEY = JSON.stringify(ROOM);
    if (isAdmin()) await loadCaptures().catch(() => {});   // כשל = CAPTURE_TASKS_READ נשאר כפי שהיה
    populateSidebarGroups();
    updateAlertBadge();
    if (current === "machines" || current === "network") renderCurrent();   // ‏#954 גל 8: "רשום"/"הסר" ברשת ההפצה
    redrawBootCard();
  } catch (e) {
    toast("טעינת המחשבים נכשלה: " + e.message);
  }
}

async function loadHealth() {
  try {
    // ‏#1000: fetch ישיר ולא api() — זמן המדידה מגיע בכותרת X-Health-Checked-At
    // (שעון השרת, ISO); הגוף נשאר המערך שכל הקוראים תלויים בו.
    const response = await apiFetch(consoleUrl("/health"), { credentials: "same-origin" });
    if (response.status === 401) { showLogin(); throw new Error("לא מחובר"); }
    if (!response.ok) {
      let detail = "שגיאה " + response.status;
      try { detail = (await response.json()).detail || detail; } catch (e) {}
      // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
      const error = new Error(detail); error.status = response.status; throw error;
    }
    const checkedAt = response.headers.get("X-Health-Checked-At");
    HEALTH = await response.json();
    healthError = "";
    // חותמת שלא הגיעה = "זמן המדידה לא נמסר", לא שעון הדפדפן (עיקרון 5).
    HEALTH_AT = checkedAt ? fmtWhenShort(checkedAt) : "";
    noteServerHealth(SERVER_CTX || "", HEALTH, null);   // נדב 18/10: אותו נתון — הנקודה של השרת המוצג
    updateAlertBadge();
  } catch (e) {
    HEALTH = null;
    healthError = e.message;
    noteServerHealth(SERVER_CTX || "", null, e);
    toast("טעינת הבריאות נכשלה: " + e.message);
  }
  if (current === "home" || current === "health") renderCurrent();
}

/* ‏#954 גל 5 (stage 3: עבר להגדרות): כרטיס "עדכונים" — /update ו-/update/status
   (admin). שם השרת לאישור חזרה מגיע מ-ME.server_name (/me), לא מכתובת הקונסולה. */
async function loadHealthUpdate() {
  try {
    const info = await api("/update");
    HEALTH_UPDATE = info;
    UPDATE_INFO = info;
    UPDATE_STATUS = info.enabled ? await api("/update/status") : null;
    updateError = "";
  } catch (e) {
    HEALTH_UPDATE = null;
    updateError = e.message;
  }
}

async function loadPorts() {
  // #822: כשל קריאה הוא מצב משלו (portsError) ולא "אין פורטים" (עיקרון 5).
  try {
    PORTS = await api("/ports");
    portsError = "";
    PORTS_AT = clockNow();
  } catch (e) {
    PORTS = null;
    portsError = e.message;
    toast("טעינת הפורטים נכשלה: " + e.message);
  }
  // ‏/net/interfaces — הכתובת בכותרת כרטיס רשת ההפצה (#1267). כשל קריאה
  // מוצג "לא נקרא", לא "כבוי" (עיקרון 5).
  // ‏#3028: ועימו כרטיס "שירותים לפי כרטיס" (nicsvc.js): השירותים (NICSVC), וההגדרה שהאזהרות שלו קוראות (NETCFG, NET_DEPLOY).
  // כל אחד נכשל בנפרד; כשל בהגדרה משאיר את הישנה, והאזהרות פחות מדויקות — לא "אין שירותים".
  if (isAdmin()) {
    const [net, , cfg, dep] = await Promise.allSettled([loadNet(), typeof nicsvcLoad === "function" ? nicsvcLoad() : null, api("/net/config"), api("/net/deploy")]);
    PORTS_NICS = net.status === "fulfilled" ? NICS : null;
    portsNicsError = net.status === "fulfilled" ? "" : net.reason.message;
    if (cfg.status === "fulfilled" && cfg.value) NETCFG = cfg.value;
    if (dep.status === "fulfilled" && dep.value && typeof dep.value === "object") NET_DEPLOY = dep.value;
  }
  if (current === "ports") renderCurrent();
  if (current === "network") renderCurrent();
}

async function loadMonitor() {
  // #822: "מחובר" מגיע מהשרת (monitor.py, חלון 90ש'), לא מחישוב בדפדפן.
  // כשל קריאה הוא מצב משלו (monitorError) ולא "אין מכונות" (עיקרון 5).
  try {
    if (!MACHINES || !GROUPS) await loadMachines();   // monitorMachine() נשען עליהם
    const [settings, machines, remote] = await Promise.all([api("/monitor/settings"), api("/monitor/machines"),
      loadMonitorRemote()]);
    MONITOR = { settings, machines, remote };
    monitorError = ""; monitorPollError = ""; monitorPolledAt = Date.now();   // ‏#1851
  } catch (e) {
    MONITOR = null;
    monitorError = e.message;
    toast("טעינת המוניטור נכשלה: " + e.message);
  }
  if (current === "monitor") renderCurrent();
}

/* ‏#1008 (נדב 11/10: שרת המשנה הוא v1): במוניטור של הראשי — גם המכונות של כל שרת משנה,
   באותה רשימה ועם שם השרת (‏GET …/storage-nodes/{id}/machines, תמיד מול הראשי). שרת משנה שלא
   ענה — שורה "לא נקרא" עם הסיבה, לא היעלמות; מושבת — "לא נשאל". בהקשר שרת משנה (#1179) אין
   ענפים: זו רשימת שרת המשנה עצמו. */
async function loadMonitorRemote() {
  const me = PRIMARY_ME || ME;
  if (SERVER_CTX || !(me && me.capabilities && me.capabilities.enroll_secondary)) return [];
  let nodes;
  try { nodes = await api("/storage-nodes", { primary: true }); }
  catch (e) {
    if (e.status === 403 || e.status === 409) return [];
    return [{ node: null, label: "שרתי המשנה", connected: false, error: e.message, machines: [] }];
  }
  return Promise.all(nodes.map(async (n) => {
    if (n.disabled_at) return { node: n.id, label: n.label, connected: false, error: "השרת מושבת — לא נשאל", machines: [] };
    try {
      const a = await api(`/storage-nodes/${encodeId(n.id)}/machines`, { primary: true });
      return { node: n.id, label: n.label, connected: a.connected === true, error: a.error || "",
               machines: a.connected === true && Array.isArray(a.machines) ? a.machines : [] };
    } catch (e) { return { node: n.id, label: n.label, connected: false, error: e.message, machines: [] }; }
  }));
}
/* מכונה ברשימת המוניטור: מקומית (מפתח = MAC) או של שרת משנה (מפתח = "node|MAC", ‏node = שרת המשנה). */
function monitorKey(m) { return m.node ? `${m.node}|${m.mac}` : m.mac; }
function monitorList() {
  const local = MONITOR ? MONITOR.machines || [] : [];
  const remote = (MONITOR && MONITOR.remote || []).flatMap((r) => r.machines.map((m) => ({ ...m, node: r.node, server: r.label })));
  return local.concat(remote);
}

async function loadUsersData() {
  // ‏#954 גל 6: כשל קריאה הוא מצב משלו (usersError), לא "אין משתמשים" (עיקרון 5).
  try { USERS = await api("/users"); usersError = ""; }
  catch (e) { USERS = null; usersError = e.message; toast("טעינת המשתמשים נכשלה: " + e.message); }
  if (current === "permissions") renderCurrent();
  if (typeof sessionsAllowed === "function" && sessionsAllowed()) loadSessions();   // ‏#2552 — הלשונית "סשנים" (sessions.js); לא חוסמת
}

/* ‏#3123: מה שהמפעיל רואה — "משכפל-N" / "בנייה-N" למכונה ממוספרת (display_name מהשרת), אחרת ה-suffix כמו שהוא.
   ה-suffix הטכני (cloner-N) נשאר מה שנשלח כ-confirm_name ונכתב ל-hostname. */
function machineName(m) {
  return (m && (m.display_name || m.suffix || m.name)) || "";
}