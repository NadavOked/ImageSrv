/* ImageSrv — לשונית "ISO" בדף ספריית האימג'ים (#404; מוקאפ מאושר 07/11:
   docs/design/mockups-1107b/404-iso.html בענף docs/mockups-1107b).

   העלאה, רשימה ומחיקה של קובצי ISO, באותו מבנה כמו האימג'ים: עץ תיקיות מימין, טבלה משמאל, חיפוש.
   ה-API (interfaces.md סעיף 46): ‏GET /isos, ‏POST /isos/upload (גוף = הקובץ; name/folder/filename ב-query),
   ‏POST /isos/{id}/delete, ‏POST /iso-folders, ‏POST /iso-folders/{name}/delete. הכול למנהל, ורק בשרת הראשי.

   אתחול מחשב מה-ISO (#404, מוקאפ 21 בחבילה ב׳ של 01/12): כפתור "אתחל מחשב מה-ISO…" בכל שורה, חלון בחירת מחשב
   (מחוברים בלבד) עם אישור כחול — ImageSrv עצמו לא מוחק דבר, והמתקין שב-ISO שואל לפני שהוא מוחק — ושורת מצב
   מעל הטבלה: ממתין עם ספירה לאחור של 15 דקות, או נכשל עם הסיבה מהשרת. ה-API: ‏GET/POST /iso-boot, ‏POST /iso-boot/cancel.
   אין הורדה של ה-ISO.

   מחיקה: כפתור אדום בחלון אישור, בלי הקלדת מילה (#1270). ‏"לא נקרא" (null) אינו "אין ISO" (עיקרון 5).
   משתמש ב-UI/api/post/sheet/toast/esc/ltr מ-console.js. */
"use strict";

let ISOS = null, ISO_FOLDERS = null, isoErr = "", ISO_FOLDER = null, ISO_FILTER = "", ISO_KEY = "";
let ISO_BOOT = null, ISO_BOOT_KEY = "", ISO_BOOT_SKEW = 0;   // ‏null = "לא נקרא" (עיקרון 5); ‏SKEW = שעון השרת פחות שעון הדפדפן, בשניות
const ISO_TAB = 3;
const ISO_NAME_RULE = "אותיות אנגליות או עבריות, ספרות, רווח, נקודה, מקף, מקף ארוך (—), גרש עברי (׳), גרשיים (״) וקו תחתון; עד 48 תווים";

function isoAllowed() { return isAdmin() && !SERVER_CTX; }
function isoTabOpen() { return current === "images" && isoAllowed() && currentTab === ISO_TAB; }
function isoTabs() { return isoAllowed(); }
function isoTabEntry() { return ISOS == null ? "ISO" : ["ISO", ISOS.length]; }

async function loadIsos() {
  let key;
  try {
    const got = await api("/isos");
    ISOS = Array.isArray(got && got.isos) ? got.isos : null;
    ISO_FOLDERS = Array.isArray(got && got.folders) ? got.folders : null;
    isoErr = ISOS == null ? "התשובה מהשרת אינה רשימה" : "";
    key = JSON.stringify([ISOS, ISO_FOLDERS]);
  } catch (e) {
    ISOS = null; ISO_FOLDERS = null; isoErr = e.message;   // "לא נקרא" אינו "אין ISO" (עיקרון 5)
    key = "err:" + e.message;
  }
  if (ISO_FOLDER != null && !(ISO_FOLDERS || []).some((f) => f.name === ISO_FOLDER) && ISO_FOLDER !== "") ISO_FOLDER = null;
  const bootChanged = await loadIsoBoot();
  const changed = key !== ISO_KEY || bootChanged;
  ISO_KEY = key;
  if (changed && current === "images") renderCurrent();   // אחרת הבחירה והחיפוש היו נמחקים בכל רענון שלא שינה דבר
}

function isoVisible() {
  let list = ISOS || [];
  if (ISO_FOLDER != null) list = list.filter((m) => (m.folder || "") === ISO_FOLDER);
  const q = ISO_FILTER.trim().toLowerCase();
  return q ? list.filter((m) => [m.name, m.filename, m.folder].some((v) => String(v || "").toLowerCase().includes(q))) : list;
}
function selectIsoFolder(key) {
  ISO_FOLDER = key == null ? null : decodeURIComponent(key);
  if (current === "images") renderCurrent();
}
function isoFilter(value) {
  ISO_FILTER = value || "";
  const box = document.getElementById("iso-table");
  if (box) box.innerHTML = isoTableHtml();
}

/* ‏sha256 מקוצר לתצוגה (ה-64 המלאים ב-tooltip); ‏LTR מבודד. */
function isoShortHash(hash) { return hash && hash.length > 12 ? hash.slice(0, 4) + "…" + hash.slice(-4) : hash || "—"; }

function isoRow(m) {
  const idEnc = encodeId(m.id);
  const verified = m.present
    ? `<span title="${esc(m.sha256)}"><bdi dir="ltr" class="mono">${esc(isoShortHash(m.sha256))}</bdi></span> ${UI.status("ok", "אומת")}`
    : `<span title="${esc(m.sha256)}"><bdi dir="ltr" class="mono">${esc(isoShortHash(m.sha256))}</bdi></span> ${UI.status("err", "הקובץ חסר או השתנה בדיסק")}`;
  return { attrs: `data-id="${esc(m.id)}"`, cells: [
    UI.nameHtml(m.name, m.filename ? `<bdi dir="ltr" class="mono">${esc(m.filename)}</bdi>` : "") + isoBootOffer(m),
    ltr(fmtBytes(m.size)), verified,
    ltr(`${fmtDate(m.uploaded_at)} ${fmtClock(m.uploaded_at)}`),
    UI.rowMenu(m.name, [["מחק…", `deleteIso('${idEnc}')`, "danger"]]),
  ] };
}

function isoTableHtml() {
  if (ISOS == null) return UI.note("err", `רשימת ה-ISO לא נקראה${isoErr ? ": " + esc(isoErr) : ""}. ״רענון״ מנסה שוב.`);
  if (!ISOS.length) {
    return UI.empty("אין קובצי ISO בספרייה — העלו את הראשון.", `<button class="btn primary" onclick="openIsoUpload()">העלה ISO</button>`);
  }
  const list = isoVisible();
  if (!list.length) return ISO_FILTER ? UI.empty("אין ISO שתואמים לחיפוש") : UI.empty("גררו אליה ISO, או בחרו אותה בהעלאה הבאה.", "", "התיקייה ריקה");
  return UI.datagrid({ cls: "kebab-col", columns: ["ISO", "גודל", "sha256", "הועלה", { html: `<span class="sr">פעולות</span>` }], opt: [3], rows: list.map(isoRow) });
}

function isoTree() {
  const all = ISOS || [], folders = ISO_FOLDERS || [];
  const node = (label, key, cnt, muted = false) => {
    const on = ISO_FOLDER === key, keyJs = key == null ? "null" : `'${encodeId(key)}'`;
    return `<div class="f${on ? " on" : ""}${muted ? " muted" : ""}" role="treeitem" tabindex="0" aria-selected="${on}" onclick="selectIsoFolder(${keyJs})" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();selectIsoFolder(${keyJs})}">${uiIcon("folder")}<span>${esc(label)}</span><span class="cnt">${cnt}</span></div>`;
  };
  const none = all.filter((m) => !m.folder).length;
  return `<div class="ftree" role="tree" aria-label="תיקיות ISO">${node("כל ה-ISO", null, all.length)}<div class="kids">${folders.map((f) => node(f.name, f.name, f.isos || 0)).join("")}${none && folders.length ? node("ללא תיקייה", "", none, true) : ""}</div></div>`;
}

function isoTabCard() {
  const admin = isAdmin();
  const folder = ISO_FOLDER ? (ISO_FOLDERS || []).find((f) => f.name === ISO_FOLDER) : null;
  const crumb = ISO_FOLDER == null ? `<b>כל ה-ISO</b>`
    : `<a role="link" tabindex="0" onclick="selectIsoFolder(null)">כל ה-ISO</a><span>/</span><b>${esc(ISO_FOLDER === "" ? "ללא תיקייה" : ISO_FOLDER)}</b>`;
  const del = admin && folder && !folder.isos ? `<button class="btn sm danger" onclick="deleteIsoFolder('${encodeId(folder.name)}')">מחק תיקייה…</button>` : "";
  const bar = `<div class="dg-bar"><span class="fcrumb">${crumb}</span><span class="sp"></span><input type="search" value="${esc(ISO_FILTER)}" placeholder="חיפוש ISO" aria-label="חיפוש ISO" oninput="isoFilter(this.value)" style="width:180px">${del}</div>`;
  const title = ISO_FOLDER == null ? "ISO" : ISO_FOLDER === "" ? "ללא תיקייה" : ISO_FOLDER;
  return `<div class="c12 card">${isoBootBanners()}<div class="card-h"><span>${esc(title)}</span></div><div class="split"><div class="side">${isoTree()}</div><div>${bar}<div id="iso-table">${isoTableHtml()}</div>`
    + `<div class="muted" style="margin:10px 4px">ISO הוא קובץ אחד שמוגש כמדיית אתחול, ולא אימג' דיסק. לכן הוא בלשונית משלו, עם אותה צורת תיקיות, בלי מחיצות ובלי "נכנס לדיסק מ-".</div></div></div></div>`;
}

/* כפתורי הכותרת בלשונית: כמו במוקאפ — העלאת ISO, תיקייה, רענון (בלי קליטה ובלי tar). */
function isoActions() {
  /* #3032 (נדב 12/11: "אפשר"; החלטה 10/12): כשהמצב הריק מציג אותה פעולה, הכפתור בו נשאר הראשי והכפתור בכותרת אינו ראשי. */
  const emptyShowsIt = Array.isArray(ISOS) && !ISOS.length;
  return `<button class="btn${emptyShowsIt ? "" : " primary"}" onclick="openIsoUpload()">העלה ISO</button><button class="btn" onclick="addIsoFolderSheet()">+ תיקייה</button>`
    + `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`;
}

/* ---------- אתחול מחשב מה-ISO (#404) ---------- */
const ISO_BOOT_MINUTES = 15;                      // ‏iso_boot.PENDING_SECONDS בשרת; הספירה עצמה מגיעה מ-`expires`
const ISO_BOOT_SHOW_SECONDS = 6 * 3600;           // בקשה שנכשלה או פגה נעלמת מהשורה אחרי שש שעות

/* מה ש-ISO יכול לעשות: מוכן (אפשר לבקש), או סיבה בעברית למה לא. "לא נקרא" אינו "אפשר" (עיקרון 5). */
function isoBootReady(m) {
  if (!m.present) return null;                     // הקובץ חסר: כבר מסומן באדום בעמודת sha256
  if (m.bootable === true) return { ok: true };
  if (m.bootable === false) return { ok: false, why: "ISO של נתונים, בלי רשומת אתחול" };
  return { ok: false, why: "לא הצלחנו לבדוק אם ה-ISO ניתן לאתחול" };
}

function isoBootOffer(m) {
  const ready = isoBootReady(m);
  if (!ready) return "";
  if (!ready.ok) return `<span class="sub">${UI.status("warn", "לא ניתן לאתחול ברשת")} ${esc(ready.why)}</span>`;
  return `<span class="sub">${UI.status("ok", "מוכן לאתחול ברשת")}</span><span class="sub"><button class="btn sm" onclick="openIsoBoot('${encodeId(m.id)}')">אתחל מחשב מה-ISO…</button></span>`;
}

async function loadIsoBoot() {
  let key;
  try {
    const got = await api("/iso-boot");
    ISO_BOOT = Array.isArray(got && got.requests) ? got.requests : null;
    ISO_BOOT_SKEW = got && typeof got.now === "number" ? got.now - Date.now() / 1000 : 0;
    key = JSON.stringify(ISO_BOOT);
  } catch (e) {
    ISO_BOOT = null;                                // לא נקרא: אין שורת מצב, ולא "אין בקשות"
    key = "err";
  }
  const changed = key !== ISO_BOOT_KEY;
  ISO_BOOT_KEY = key;
  return changed;
}

function isoBootMachineName(mac) {
  const m = typeof findMachine === "function" ? findMachine(mac) : null;
  return (m && machineName(m)) || mac;
}
function isoBootIsoName(id) { const m = (ISOS || []).find((x) => x.id === id); return m ? m.name : id; }
function isoBootNow() { return Date.now() / 1000 + ISO_BOOT_SKEW; }
function isoBootLeft(r) {
  const left = Math.max(0, Math.floor(r.expires - isoBootNow()));
  return `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
}

/* מה קורה למחשב כשהאתחול לא הצליח: משכפל אין לו דיסק מקומי (מסך ההמתנה), כל מחשב אחר עולה מהדיסק. */
function isoBootFallback(mac) {
  const m = typeof findMachine === "function" ? findMachine(mac) : null;
  const role = m && typeof machineRole === "function" ? machineRole(m) : "";
  return role === "cloner" ? "הוא חזר למסך ההמתנה" : "הוא עלה מהדיסק המקומי";
}

/* שורת מצב לבקשה אחת, או "" כשאין מה להראות: סיימה, בוטלה, או ישנה. */
function isoBootBanner(r) {
  const who = esc(isoBootMachineName(r.mac)), iso = esc(isoBootIsoName(r.iso));
  const retry = `<button class="btn sm" onclick="isoBootRetry('${encodeId(r.mac)}','${encodeId(r.iso)}')">נסה שוב</button>`;
  if (r.state === "pending") {
    return UI.note("info", `<span class="iso-boot-msg"><b>ממתין לאתחול מ-ISO:</b> ${who} · ${iso}. נשארו <b dir="ltr" class="iso-boot-left" data-mac="${esc(r.mac)}">${esc(isoBootLeft(r))}</b> מתוך ${ISO_BOOT_MINUTES} דקות. המחשב יעלה מה-ISO בפעם הבאה שיאותחל.</span>`
      + `<button class="btn sm" onclick="isoBootCancel('${encodeId(r.mac)}')">בטל בקשה</button>`);
  }
  if (r.state === "armed") {
    return UI.note("info", `<span class="iso-boot-msg"><b>המחשב קיבל את ההוראה:</b> ${who} · ${iso}. הוא מוריד את ה-ISO ועולה ממנו.</span><button class="btn sm" onclick="isoBootCancel('${encodeId(r.mac)}')">בטל בקשה</button>`);
  }
  const fresh = (t) => typeof t !== "number" || isoBootNow() - t < ISO_BOOT_SHOW_SECONDS;
  if (r.state === "failed" && fresh(r.at)) {
    return UI.note("err", `<span class="iso-boot-msg"><b>נכשל:</b> ${esc(r.reason || "הבקשה לא התבצעה")}. ${esc(isoBootFallback(r.mac))}, ושום דבר לא נכתב לדיסק.</span>${retry}`);
  }
  if (r.state === "expired" && fresh(r.expires)) {
    return UI.note("err", `<span class="iso-boot-msg"><b>נכשל:</b> הבקשה ל${who} פגה אחרי ${ISO_BOOT_MINUTES} דקות והמחשב לא אותחל מה-ISO. ${esc(isoBootFallback(r.mac))}, ושום דבר לא נכתב לדיסק.</span>${retry}`);
  }
  return "";
}

function isoBootBanners() {
  if (!isoAllowed() || !Array.isArray(ISO_BOOT)) return "";
  const html = ISO_BOOT.map(isoBootBanner).filter(Boolean).join("");
  return html ? `<div id="iso-boot-banners" class="iso-boot-banners">${html}</div>` : "";
}

/* מדי שנייה: רק המספר. כל חמש שניות, כשיש בקשה חיה, נשאלת הרשימה (השרת הוא שמחליט מתי היא נתפסה או נכשלה). */
let isoBootTicks = 0;
function isoBootTick() {
  if (!isoTabOpen() || !Array.isArray(ISO_BOOT)) return;
  document.querySelectorAll(".iso-boot-left").forEach((el) => {
    const r = ISO_BOOT.find((x) => x.mac === el.getAttribute("data-mac"));
    if (r) el.textContent = isoBootLeft(r);
  });
  if (++isoBootTicks % 5) return;
  if (ISO_BOOT.some((r) => r.state === "pending" || r.state === "armed")) {
    loadIsoBoot().then((changed) => { if (changed && isoTabOpen()) renderCurrent(); }).catch(() => {});
  }
}
setInterval(isoBootTick, 1000);

async function isoBootRequest(mac, isoId) {
  await post("/iso-boot", { mac, iso_id: isoId });
  await loadIsoBoot();
  if (current === "images") renderCurrent();
}
async function isoBootRetry(macEnc, isoEnc) {
  if (!isoAllowed()) return;
  try { await isoBootRequest(decodeURIComponent(macEnc), decodeURIComponent(isoEnc)); toast("הבקשה נשלחה שוב", 2600, "ok"); }
  catch (e) { toast("הבקשה נכשלה: " + e.message); }
}
async function isoBootCancel(macEnc) {
  if (!isoAllowed()) return;
  try {
    await post("/iso-boot/cancel", { mac: decodeURIComponent(macEnc) });
    toast("הבקשה בוטלה", 2600, "ok");
  } catch (e) { toast("הביטול נכשל: " + e.message); }
  await loadIsoBoot();
  if (current === "images") renderCurrent();
}

/* החלון: בחירת מחשב מחובר, והסבר מה יקרה. האישור כחול: ImageSrv עצמו לא מוחק. */
async function openIsoBoot(idEnc) {
  if (!isoAllowed()) return;
  const id = decodeURIComponent(idEnc), m = (ISOS || []).find((x) => x.id === id);
  const ready = m && isoBootReady(m);
  if (!ready || !ready.ok) { toast(ready && ready.why ? ready.why : "ה-ISO אינו זמין"); return; }
  let rows;
  try { rows = await api("/monitor/machines"); if (!Array.isArray(rows)) throw new Error("התשובה אינה רשימה"); }
  catch (e) { toast("רשימת המחשבים לא נקראה: " + e.message); return; }   // לא נקרא אינו "אין מחשבים מחוברים"
  const online = rows.filter((r) => r.online), off = rows.filter((r) => !r.online);
  if (!online.length) { toast("אין מחשב מחובר שאפשר לאתחל מה-ISO"); return; }
  const label = (r) => isoBootMachineName(r.mac) || r.name || r.mac;
  const options = online.map((r) => ({ value: r.mac, label: label(r),
    hint: r.role === "cloner" ? "משכפל · מחובר · אין לו דיסק מקומי: אם האתחול נכשל הוא חוזר למסך ההמתנה"
      : "מחשב בנייה · מחובר · אם האתחול נכשל הוא עולה מהדיסק המקומי" }));
  const hint = off.length ? `${off.map(label).join(", ")} ${off.length > 1 ? "לא מופיעים: הם לא מחוברים" : "לא מופיע: הוא לא מחובר"}` : "";
  sheet({
    title: "אתחול מחשב מה-ISO", size: "mid", hint, submitLabel: "אתחל מה-ISO",
    sub: `${m.name} · ${fmtBytes(m.size)}. המחשב שתבחרו ייעלה ברשת, והמתקין ייטען מהשרת.`,
    note: impactList([
      ["ok", "<b>חד-פעמי.</b> האתחול הבא של המחשב ברשת עולה מה-ISO. אחריו הוא חוזר לאתחול הרגיל, גם אם ההתקנה לא הסתיימה."],
      ["w", `<b>אם המחשב לא יעלה תוך ${ISO_BOOT_MINUTES} דקות</b> הבקשה פגה, ושום דבר לא נשאר מוגדר.`],
      ["w", "<b>המתקין שב-ISO מחליט מה לעשות בדיסק.</b> ImageSrv לא מוחק ולא כותב דבר בעצמו בשלב הזה. אם תאשרו התקנה בתוך המתקין, הוא יימחק מה שתבחרו שם."],
    ]),
    fields: [{ id: "mac", type: "radio", label: "מחשב", value: options[0].value, options }],
    onSubmit: async (v) => {
      if (!v.mac) throw new Error("בחרו מחשב");
      await isoBootRequest(v.mac, id);
      toast("הבקשה נשלחה: המחשב יעלה מה-ISO באתחול הבא", 3200, "ok");
    },
  });
}

/* ---------- העלאה ---------- */
/* הצעת שם מתוך שם הקובץ: רק תווים שהשרת מקבל. זו הצעה בשדה שהמפעיל רואה ויכול לערוך — השרת עצמו לא מנקה. */
function isoSuggestName(filename) {
  const stem = String(filename || "").replace(/\.iso$/i, "");
  return stem.replace(/[^A-Za-z0-9א-ת׳״— ._-]/g, "_").replace(/^[^A-Za-z0-9א-ת]+|[^A-Za-z0-9א-ת׳״]+$/g, "").slice(0, 48);
}

function openIsoUpload() {
  if (!isoAllowed()) { toast("אין הרשאה"); return; }
  const folders = [{ value: "", label: "ללא תיקייה" }].concat((ISO_FOLDERS || []).map((f) => ({ value: f.name, label: f.name })));
  sheet({ title: "העלאת ISO", sub: "הקובץ נשמר רק אחרי שהשרת בדק שהוא ISO תקין ואימת sha256. קובץ אחר נדחה, ולא נשמר.",
    submitLabel: "העלה", size: "mid",
    note: `<div class="form"><div class="field full">${dropzoneHtml({ id: "isoFile", accept: ".iso,application/x-iso9660-image", aria: "בחירת קובץ ISO" })}</div><div id="isoUploadProgress"></div></div>`,
    fields: [
      { id: "name", label: "שם", help: ISO_NAME_RULE },
      { id: "folder", label: "תיקייה", type: "select", value: ISO_FOLDER || "", options: folders },
    ],
    onSubmit: startIsoUpload });
  const input = document.getElementById("isoFile"), name = document.getElementById("sf-name");
  if (input && name) {
    input.addEventListener("change", () => {
      const f = input.files && input.files[0];
      if (f && !name.value) name.value = isoSuggestName(f.name);
    });
  }
}

function startIsoUpload(values) {
  const input = document.getElementById("isoFile");
  const file = input && input.files && input.files[0];
  if (!file) { toast("בחר קובץ לפני העלאה"); return Promise.reject(new Error("לא נבחר קובץ")); }
  return uploadIso(file, values);
}

function isoUploadMessage(request) {
  let detail = "";
  try { detail = JSON.parse(request.responseText).detail; } catch (e) { /* גוף שאינו JSON */ }
  return typeof detail === "string" && detail ? detail : "שגיאה " + request.status;
}

function uploadIso(file, values) {
  if (secondaryReadOnly()) { toast(SECONDARY_READ_ONLY); return Promise.reject(new Error(SECONDARY_READ_ONLY)); }   // ‏XHR עוקף את api()
  const progress = document.getElementById("isoUploadProgress");
  const ok = document.getElementById("sf-submit");
  const draw = (pct, text, stage) => {
    if (progress) progress.innerHTML = `<div class="list-row"><div class="list-main"><strong>${esc(file.name)}</strong><small>${esc(text)}</small></div><div class="list-side">${stage ? "" : pct + "%"}</div></div><div class="progress" style="margin-top:7px"><i style="width:${pct}%"></i></div>`;
  };
  if (ok) ok.disabled = true;
  draw(0, "מתחיל…");
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    const query = new URLSearchParams({ name: values.name || "", folder: values.folder || "", filename: file.name });
    request.open("POST", "/api/console/isos/upload?" + query.toString());
    request.setRequestHeader("Content-Type", "application/octet-stream");
    // ‏"ביטול העלאה": סגירת החלון קוטעת גם את הבקשה — אחרת היא ממשיכה ברקע וה-ISO נכנס בלי שהמפעיל רואה.
    for (const id of ["sf-cancel", "sf-x"]) {
      const button = document.getElementById(id);
      if (!button) continue;
      const close = button.onclick;
      button.onclick = (event) => { request.abort(); if (close) close.call(button, event); };
      if (id === "sf-cancel") button.textContent = "ביטול העלאה";
    }
    request.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      const pct = Math.round((100 * e.loaded) / e.total);
      draw(pct, `מעלה: ${fmtBytes(e.loaded)} מתוך ${fmtBytes(e.total)} (${pct}%)`);
    };
    request.upload.onload = () => draw(100, "ההעלאה הסתיימה. השרת מאמת sha256, בודק את מבנה ה-ISO ומכניס אותו לספרייה…", true);
    request.onload = () => {
      if (request.status === 200) {
        let name = values.name || file.name;
        try { name = JSON.parse(request.responseText).name || name; } catch (e) { /* ברירת המחדל */ }
        toast(`"${name}" נוסף לספרייה.`, 3200, "ok");
        loadIsos();
        resolve();
      } else {
        if (ok) ok.disabled = false;
        if (progress) progress.innerHTML = "";
        reject(new Error(isoUploadMessage(request)));
      }
    };
    request.onerror = () => {
      if (ok) ok.disabled = false;
      if (progress) progress.innerHTML = "";
      reject(new Error("ההעלאה נכשלה — החיבור נותק."));
    };
    request.send(file);
  });
}

/* ---------- מחיקה ותיקיות ---------- */
function deleteIso(idEnc) {
  if (!isoAllowed()) return;
  const id = decodeURIComponent(idEnc), m = (ISOS || []).find((x) => x.id === id);
  if (!m) return;
  sheet({
    title: "למחוק את ה-ISO?", danger: true, submitLabel: "מחק",
    sub: `${m.name} · ${fmtBytes(m.size)}`,
    note: impactList([["b", `${ltr(fmtBytes(m.size))} יימחקו מהשרת`], ["b", "הפעולה אינה הפיכה. כדי להשתמש בו שוב צריך להעלות אותו מחדש."]]),
    onSubmit: async () => {
      await post("/isos/" + encodeId(id) + "/delete");
      toast("ה-ISO נמחק", 2600, "ok");
      await loadIsos();
    },
  });
}

function addIsoFolderSheet() {
  if (!isoAllowed()) return;
  sheet({ title: "תיקיית ISO חדשה", submitLabel: "צור", fields: [{ id: "name", label: "שם התיקייה", help: ISO_NAME_RULE }],
    onSubmit: async (v) => { await post("/iso-folders", { name: v.name }); toast("התיקייה נוצרה", 2600, "ok"); await loadIsos(); } });
}

function deleteIsoFolder(nameEnc) {
  if (!isoAllowed()) return;
  const name = decodeURIComponent(nameEnc);
  sheet({ title: "למחוק את התיקייה?", danger: true, submitLabel: "מחק", sub: name,
    note: impactList([["b", "התיקייה ריקה — רק השם שלה יימחק."]]),
    onSubmit: async () => {
      await post("/iso-folders/" + encodeId(name) + "/delete");
      ISO_FOLDER = null;
      toast("התיקייה נמחקה", 2600, "ok");
      await loadIsos();
    } });
}
