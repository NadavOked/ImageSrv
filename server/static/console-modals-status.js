"use strict";
function dialogKeydown(e) {
  if (e.key !== "Tab") return;
  const root = dialogRoot();
  if (!root) return;
  const items = dialogFocusables(root);
  if (!items.length) { e.preventDefault(); if (root.focus) root.focus(); return; }
  const first = items[0], last = items[items.length - 1], active = document.activeElement;
  if (!root.contains(active) || active === root) { e.preventDefault(); (e.shiftKey ? last : first).focus(); return; }
  if (e.shiftKey && active === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && active === last) { e.preventDefault(); first.focus(); }
}


// נקודת המוצא של האנימציה בלבד (קישוט): כשאין כפתור שפתח — מרכז החלון.
function modalOrigin(modal, mode) {
  const trigger = document.activeElement;
  const box = document.getElementById(mode === "sheet-mode" ? "sheet" : "modalBox");
  const usable = box && typeof box.offsetLeft === "number" && trigger && trigger !== document.body
    && typeof trigger.getBoundingClientRect === "function" && !(modal.contains && modal.contains(trigger))
    && modal.style && typeof modal.style.setProperty === "function";
  if (!usable) {
    if (modal.style && typeof modal.style.removeProperty === "function") modal.style.removeProperty("--origin");
    return;
  }
  const t = trigger.getBoundingClientRect();
  modal.style.setProperty("--origin",
    `${t.left + t.width / 2 - box.offsetLeft}px ${t.top + t.height / 2 - box.offsetTop}px`);
}

/* ‏#1334: חלון שהוא החלטה מחייבת (שמירת ה-VM) — בלי סגירה ב-Esc או ברקע. */
function modalLocked() {
  const modal = document.getElementById("modal");
  return !!(modal && modal.dataset && modal.dataset.locked === "1");
}


function openModalFrame(modal, mode) {
  clearTimeout(modalCleanupTimer);
  dialogRemember();
  if (mode === "sheet-mode") modal.classList.add("sheet-mode");
  else modal.classList.remove("sheet-mode");
  modalOrigin(modal, mode);
  modal.classList.add("show");
  dialogFocusIn();
}

function closeModal() {
  const modal = document.getElementById("modal");
  const wasOpen = hasClass(modal, "show");
  modal.classList.remove("show");
  if (wasOpen) dialogRestoreFocus();
  const form = document.getElementById("sheet");
  if (form) form.onsubmit = null;
  clearTimeout(modalCleanupTimer);
  modalCleanupTimer = setTimeout(() => {
    modal.classList.remove("sheet-mode");
    if (form) form.classList.add("hidden");
  }, MODAL_CLOSE_MS);
}

function toast(message, ms = 2600, kind = "") {
  const el = document.getElementById("toast");
  const text = String(message);
  // שגיאה = הטקסט בא מכשל API שקרה ב-15 השניות האחרונות (ראו noteApiFailure)
  if (!kind && lastApiFailure.text && text.includes(lastApiFailure.text) && Date.now() - lastApiFailure.at < 15000) kind = "err";
  el.setAttribute("role", kind === "err" ? "alert" : "status");
  el.setAttribute("aria-live", kind === "err" ? "assertive" : "polite");
  el.textContent = message;
  el.classList.remove("err", "ok");
  if (kind) el.classList.add(kind);
  el.classList.add("show");
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  clearTimeout(window.__toastTimer);
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  window.__toastTimer = setTimeout(() => {
    el.classList.remove("show");
  }, ms);
}

// #857: הוספה/מחיקה/ייבוא של מכונה מחזירים `network` — האם known-macs
// ו-dnsmasq עודכנו. ה-DB נשמר גם כשלא; המפעיל חייב לדעת שהמכונה לא
// תקבל GRUB (fail-closed של #141) עד שהרשת תתוקן. מחזיר true כשהוצג.
function dhcpNotice(r) {
  if (!r || !r.network || r.network.applied !== false) return false;
  toast("המכונה נשמרה, אבל ה-DHCP לא עודכן — לא תקבל GRUB עד תיקון: "
    + (r.network.error || "סיבה לא ידועה"), 9000);
  return true;
}

function openModalContent(title, body, okLabel = "אישור", okFn = closeModal, danger = false, sub = "", size = "mid") {
  // ‏#1634: okFn הוא פונקציה, לעולם לא מחרוזת — ‏new Function על מחרוזת היה eval לכל מי שיעביר לכאן טקסט.
  if (typeof okFn !== "function") throw new TypeError("openModalContent: okFn must be a function");
  document.getElementById("modalTitle").textContent = title;
  const subEl = document.getElementById("modalSub");
  if (subEl) { subEl.textContent = sub || ""; subEl.hidden = !sub; }
  const hintEl = document.getElementById("modalHint");
  if (hintEl) hintEl.textContent = "";
  const back = document.getElementById("wz-back");   // כפתור "הקודם" של אשף קודם
  if (back && back.remove) back.remove();
  const smReset = document.getElementById("smap-reset");   // #2001: "החזר לברירת המחדל" של חלון המיפוי
  if (smReset && smReset.remove) smReset.remove();
  const bodyEl = document.getElementById("modalBody");
  bodyEl.innerHTML = body;
  const box = document.getElementById("modalBox");
  if (box) box.className = `modal win ${winSizeClass(size)}`;
  const ok = document.getElementById("modalOk");
  ok.textContent = okLabel;
  ok.className = "btn " + (danger ? "danger" : "primary");   // פעולה הרסנית לא נראית כמו אישור רגיל
  ok.disabled = false;
  /* ‏#2840 (המשך): "אישור" שמחכה לשרת = כבוי + גלגל, ולחיצה נוספת נבלעת. מפתח חדש בכל פתיחה, כך שחלון
     שנפתח מתוך okFn (שלב הבא באשף) אינו נחסם על ידי הקודם; והכפתור מנוקה כאן, ולכן ה-finally של הקודם לא נוגע בו. */
  ok._busyGen = 0;
  if (ok.removeAttribute) ok.removeAttribute("aria-busy");
  if (ok.classList) ok.classList.remove("busy");
  const busyKey = {};
  // @ts-ignore -- #4187: call with an argument tsc does not know
  ok.onclick = okFn === closeModal ? closeModal : (event) => withBusy(ok, () => okFn(event), { key: busyKey });   // סגירה בלבד — אין מה לחכות לו
  const modal = document.getElementById("modal");
  const form = document.getElementById("sheet");
  if (form) form.classList.add("hidden");
  wireWindowParts(bodyEl);
  openModalFrame(modal, "box");
}

/* ביקורת 10/10: החיפוש בסרגל סינן רק `.table tbody tr`, אבל כל העמודים שנבנו מחדש (#954) משתמשים ב-`table.dg` —
   אז "build" בדף המחשבים החזיר "0 תוצאות" מול שורה build-01 שעל המסך. עכשיו שני סוגי הטבלאות, ושורת כותרת קבוצה
   (tr.group) לא נספרת כתוצאה: היא מוצגת רק כשיש מתחתיה שורה תואמת. */
const SEARCH_ROWS = ".table tbody tr, table.dg tbody tr";
function doGlobalSearch(value) {
  searchQuery = value;
  const q = value.trim().toLowerCase();
  // @ts-ignore -- #4187: NodeList iteration; lib has no dom.iterable
  const rows = [...document.querySelectorAll(SEARCH_ROWS)];
  if (!q) {
    rows.forEach((r) => { r.style.display = ""; });
    return;
  }
  let hits = 0;
  for (const r of rows) {
    if (r.classList.contains("group")) continue;
    const match = r.textContent.toLowerCase().includes(q);
    r.style.display = match ? "" : "none";
    if (match) hits++;
  }
  rows.forEach((r, i) => {
    if (!r.classList.contains("group")) return;
    let any = false;
    for (let j = i + 1; j < rows.length && !rows[j].classList.contains("group"); j++) if (rows[j].style.display !== "none") any = true;
    r.style.display = any ? "" : "none";
  });
  toast("חיפוש: " + value + " · " + hits + " תוצאות בעמוד");
}

function openUserMenu() { document.getElementById("userMenu").classList.toggle("open"); }
function closeUserMenu() { document.getElementById("userMenu").classList.remove("open"); }

/* ‏#2843 (נדב 11/11, מוקאפ mockups-1112/2843-server-power): הפעלה מחדש וכיבוי של השרת מתפריט המשתמש — למנהל
   בלבד (הפריטים data-admin; השרת מחזיר 403 לשאר). כפתור אדום בלי הקלדה (#1270). המכונות שבאמצע עבודה נקראות
   מחדש בפתיחת החלון (‏/room, ‏/overview, ‏/tasks); השרת הוא שמכריע (409 power_busy) — רשימה שלא נקראה אינה "אין עבודה". */
function serverPowerWork(room, overview, tasks) {
  const out = [];
  const pct = (d) => (d.bytes_total > 0 ? Math.round(100 * (d.bytes_written || 0) / d.bytes_total) + "%" : "—");
  for (const m of (room && room.machines) || []) {
    const writing = (m.joined && m.drawer_list || []).filter((d) => d.state === "writing");
    if (writing.length) out.push({ name: m.name || m.mac, what: ["שיכפול", ...writing.map((d, i) =>
      `${d.slot_name || "דיסק " + (Number.isInteger(d.drawer) ? d.drawer : i + 1)}: ${pct(d)}`)].join(" · ") });
    else if (m.local_copy) out.push({ name: m.name || m.mac, what: "שיכפול מקומי" });
  }
  const s = overview && overview.session;
  if (s && s.state !== "closed" && s.state !== "failed") for (const m of s.members || [])
    if (m.state !== "done" && m.state !== "failed") out.push({ name: m.hostname || m.name || m.mac, what: "הפצה · " + Progress.view(m).label });
  for (const p of (overview && overview.pulls) || []) for (const m of p.members || [])
    out.push({ name: m.hostname || m.name || m.mac, what: "משיכה · " + Progress.view(m).label });
  for (const t of tasks || []) if (captureInFlight(t))
    out.push({ name: t.machine || t.mac || t.name, what: "קליטה · " + Progress.view(t).label, capture: true });
  return out;
}
async function openServerPower(action) {
  closeUserMenu();
  if (!isAdmin()) return;
  if (SERVER_CTX) { toast("הפעלה מחדש וכיבוי — רק לשרת שהקונסולה מחוברת אליו. חזרו לשרת הראשי."); return; }
  const off = action === "poweroff";
  const what = off ? "כבה את השרת" : "הפעל מחדש את השרת";
  const [room, overview, tasks] = await Promise.allSettled([api("/room"), api("/overview"), api("/tasks")]);
  const unread = [room, overview, tasks].some((r) => r.status !== "fulfilled");
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  const work = serverPowerWork(room.value, overview.value, Array.isArray(tasks.value) ? tasks.value : []);
  const n = work.length;
  let force = n > 0;   // המנהל רואה את הרשימה, והכפתור אומר מה ייקטע
  const warn = (title, body) => `<div class="nw-alert spw-alert" role="alert"><span class="ic" aria-hidden="true">!</span><div><b>${title}</b><span>${body}</span></div></div>`;
  // מוקאפ 2843: "סבב הפצה פעיל" כשיש סבב/שיכפול/משיכה; כשרק קליטה רצה אין סבב — "קליטה פעילה"
  const head = work.length && work.every((w) => w.capture) ? "קליטה פעילה" : "סבב הפצה פעיל";
  const alert = n ? warn(`${head}: ${n === 1 ? "מכונה אחת" : `${n} מכונות`} באמצע עבודה`,
      `${off ? "הכיבוי יקטע" : "ההפעלה מחדש תקטע"} ${n === 1 ? "אותה" : "אותן"}. הדיסקים ${n === 1 ? "שלה" : "שלהן"} יישארו לא שלמים.`)
      + `<ul class="spw-list">${work.map((w) => `<li><b>${esc(w.name)}</b><span>${esc(w.what)}</span></li>`).join("")}</ul>`
    : unread ? warn("לא ניתן היה לקרוא מה רץ עכשיו", "השרת בודק בעצמו, ועוצר אם יש עבודה פעילה.") : "";
  sheet({
    title: off ? "לכבות את השרת?" : "להפעיל מחדש את השרת?",
    sub: `${ME.server_name || "השרת"} · ${off ? "הקונסולה תתנתק, וכדי להדליק צריך גישה פיזית או WoL." : "הקונסולה תתנתק עד שהשרת יעלה בחזרה."}`,
    size: n ? "mid" : "narrow", danger: true,
    note: alert + `<ul class="spw-impact">${[
      off ? "כל המכונות במעבדה מאבדות את השרת ועולות מהדיסק המקומי." : "עד שהשרת יעלה בחזרה, מכונות במעבדה לא ימצאו אותו.",
      `הפעולה נרשמת ביומן על שם ${esc(ME.username)}.`].map((t) => `<li><span aria-hidden="true">•</span><span>${t}</span></li>`).join("")}</ul>`,
    submitLabel: n ? `${what} וקטע ${n === 1 ? "מכונה אחת" : `${n} מכונות`}` : what,
    busy: { label: off ? "מתזמן את הכיבוי…" : "מתזמן את ההפעלה מחדש…" },
    onSubmit: async () => {
      try { await post("/server-power", { action, force }); }
      catch (e) {
        if (e.code !== "power_busy") throw e;
        force = true;   // השרת מצא עבודה שלא הייתה ברשימה; המנהל רואה עכשיו את הסיבה, והלחיצה הבאה היא ההחלטה
        $("#sf-submit").textContent = `${what} וקטע את העבודה`;
        throw new Error(`${e.message}. לחיצה נוספת תקטע אותה.`);
      }
      toast(off ? "השרת ייכבה בעוד כמה שניות — הקונסולה תתנתק" : "השרת יופעל מחדש בעוד כמה שניות — הקונסולה תתנתק עד שיעלה");
    },
  });
  $("#sheet").classList.add("spw-sheet");   // רק לחלון הזה: בלי קו מעל הכפתורים (מוקאפ 2843)
}

/* ‏#915: המגירה מציגה בדיוק את מה שהתג בסרגל סופר (updateAlertBadge):
   מכונות שנכשלו ובדיקות בריאות במצב אזהרה/תקלה. תג בלי רשימה שמסבירה
   אותו הוא מספר שאי אפשר לאמת. */
function topNotifications() {
  const rows = [];
  for (const m of MACHINES || []) {
    if (!machineIsFailed(m)) continue;
    rows.push(`<div class="list-row"><div class="list-main"><strong>${esc(machineName(m) || m.mac)}</strong><small>מכונה במצב כשל</small></div><span class="status err"><i></i>נכשל</span></div>`);
  }
  // ‏#2060: ‏HEALTH שאינו מערך = הבדיקות לא נקראו — "לא נבדק", לא "אין בעיות" (עיקרון 5)
  const healthRead = Array.isArray(HEALTH);
  if (!healthRead) {
    const raw = isRawTechnical(healthError) || isSystemDiagnostic(healthError);
    const detail = raw ? technicalDetails(healthError) : "";
    rows.push(`<div class="list-row"><div class="list-main"><strong>בדיקת הבריאות לא נקראה: ${esc(raw ? "שגיאה בקריאה" : healthError || "עדיין לא נטענה")}</strong><small>אין ראיה שהשרת תקין</small>${detail}</div><span class="status warn"><i></i>לא נבדק</span></div>`);
  }
  for (const c of (healthRead ? HEALTH : [])) {
    if (c.state !== "warn" && c.state !== "bad") continue;
    const detail = isRawTechnical(c.detail) || isSystemDiagnostic(c.detail)
      ? technicalDetails(c.detail) : `<small>${ltrRuns(c.detail || "")}</small>`;
    rows.push(`<div class="list-row"><div class="list-main"><strong>${esc(c.label)}</strong>${detail}</div><span class="status ${healthStatusClass(c.state)}"><i></i>${esc(healthStatusLabel(c.state))}</span></div>`);
  }
  /* ‏#3654 (מוקאפ 18/11): סעיף "שאלות מהמוח" -- הפתוחות בלבד, עם "ענה", וכפתור "לכל שאלות המוח" בתחתית. רק הפתוחות נספרות. */
  const asked = typeof brainAskRows === "function" ? brainAskRows() : "", askOpen = typeof brainAskCount === "function" ? brainAskCount() : 0;
  const count = rows.length + askOpen;
  const list = rows.length ? `<div class="list">${rows.join("")}</div>` : "";
  const body = count
    ? `<div class="page drw">${list}${asked}${askOpen ? brainBellActs() : ""}</div>`
    : UI.empty("אין התראות");
  openDrawer("התראות", body, {
    sub: count ? `${count} ${count === 1 ? "דורשת" : "דורשות"} טיפול` : "אין התראות פתוחות",
    meta: UI.pill(count ? "warn" : "ok", !healthRead ? "לא נבדק" : count ? "פתוחות" : "הכול תקין"),
  });
  if (askOpen && typeof brainDrawerChrome === "function") brainDrawerChrome(`פתוחות ${count}`, "");
}

/* ‏#3039: פתיחה חוזרת של חלון "צעדים ראשונים" / "מה חדש" (welcome.js), למנהל בשרת ראשי בלבד. */
function helpWelcomeHtml() {
  if (typeof welcomeAllowed !== "function" || !welcomeAllowed()) return "";
  return `<div class="section-title">חלונות פתיחה</div><div class="list"><div class="list-row"><div class="list-main"><strong>צעדים ראשונים</strong><small>המתגים של היכולות שכדאי להפעיל אחרי התקנה.</small></div><button class="btn sm" type="button" onclick="closeDrawer();welcomeReopen('first_steps')">פתח</button></div><div class="list-row"><div class="list-main"><strong>מה חדש</strong><small>היכולות החדשות של הגרסה המותקנת.</small></div><button class="btn sm" type="button" onclick="closeDrawer();welcomeReopen('whats_new')">פתח</button></div></div>`;
}
function help() {
  openDrawer("עזרה מהירה", `<div class="section-title">איך משתמשים במערכת?</div><div class="list"><div class="list-row"><div class="list-main"><strong>1. קליטת אימג׳</strong><small>העלה אימג׳ ואמת את קובץ התיאור ואת SHA256.</small></div></div><div class="list-row"><div class="list-main"><strong>2. פתיחת סבב</strong><small>בחר אימג׳, כיתה וכלל התחלה.</small></div></div><div class="list-row"><div class="list-main"><strong>3. מעקב</strong><small>עקוב אחרי הצטרפות, כתיבה וכשלים לכל תחנה.</small></div></div><div class="list-row"><div class="list-main"><strong>4. מחשב שנכשל</strong><small>בודד אותו, בדוק PXE/WoL, וטפל בו בלי לעצור את הסבב.</small></div></div></div>${helpWelcomeHtml()}`, {
    sub: "איך משתמשים בקונסולה",
    meta: UI.pill("info", "מדריך מהיר"),
  });
}

/* ‏"החשבון שלי" (console-full.html P.account), על הנתונים של /me. ‏admin שנוצר בהתקנה (is_builtin) — בכוונה בלי MFA ובלי
   קודי גיבוי: הוא דלת החירום, ולכן רק התווית "מקומי · ללא MFA" והסבר. מנהל רגיל: כרטיס MFA, וכרטיס קודי גיבוי רק כש-MFA פעיל
   (mfa_enabled). ‏"הפעל" רק למנהל — כמו לפני כן. */
function accountCardsHtml(asPage = false) {
  const name = esc(ME && ME.username || "");
  const role = ME && ME.role === "admin" ? "מנהל" : "הפצה";
  const builtin = !!(ME && ME.is_builtin), mfaOn = !!(ME && ME.mfa_enabled), admin = !!(ME && ME.role === "admin");
  const half = asPage ? "c6" : "c12";   // בדף: שני כרטיסים בשורה (console-full.html P.account); במגירה: טור אחד
  const me = (asPage ? "" : UI.card({ title: "חשבון", body: UI.kv([["משתמש", name], ["תפקיד", esc(role)], ["מצב", UI.status("ok", "מחובר")]]) }))
    + UI.card({ title: "סיסמה", cls: half, body: `<button class="btn primary sm" onclick="accountChangePassword()">שנה סיסמה</button>` });
  let mfa, codes = "";
  if (builtin) mfa = UI.pill("", "מקומי · ללא MFA")
    + `<p class="muted" style="margin-top:8px">משתמש המנהל שנוצר בהתקנת השרת אינו משתמש ב-MFA — בכוונה, כדי שתמיד תהיה דרך להיכנס. למשתמשי מנהל אחרים MFA מופעל מכאן.</p>`;
  else if (mfaOn) {
    // נדב 18/10: מי שהפעיל יכול גם לבטל — עם קוד (השרת מסרב כשהחיוב למנהלים דלוק)
    mfa = UI.status("ok", "פעיל") + ` <button class="btn sm" onclick="accountDisableMfa()">בטל…</button>`;
    codes = UI.card({ title: "קודי גיבוי", cls: half, body: `<p class="muted" style="margin-bottom:12px">כל קוד עובד פעם אחת. יצירת קודים חדשים פוסלת את הקיימים.</p><button class="btn sm" onclick="accountNewBackupCodes()">צור קודי גיבוי חדשים</button>` });
  } else mfa = UI.status("", "כבוי") + (admin ? ` <button class="btn sm" onclick="accountEnableMfa()">הפעל</button>` : "");
  return me + UI.card({ title: "אימות דו-שלבי (MFA)", cls: half, body: mfa }) + codes + (asPage ? appearanceCard() : "");
}
/* ‏"מראה" — העדפה של המשתמש (users.theme), לא של השרת: עבר מההגדרות ל"החשבון שלי" (נדב 17/10). */
function appearanceCard() {
  const seg = THEME_CYCLE.map((t) => `<button type="button" onclick="setThemePref('${t}')" aria-pressed="${currentTheme() === t}">${esc(THEME_TITLE[t])}</button>`).join("");
  return UI.card({ title: "מראה", cls: "c6", body: `<div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap"><span>ערכת נושא</span><span class="seg" role="group" aria-label="ערכת נושא">${seg}</span></div><p class="muted" style="margin-top:8px">חל על המשתמש שלך בלבד, בכל מחשב שתיכנס ממנו.</p>` });
}
/* ‏"החשבון שלי" כדף בעץ (ניהול), כמו console-full.html P.account — אותם כרטיסים כמו במגירה. */
function account() {
  const role = ME && ME.role === "admin" ? "מנהל" : "הפצה";
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "ניהול" }, { label: "החשבון שלי" }],
    icon: "t-me", name: "החשבון שלי", sub: esc(ME && ME.username || ""), pill: UI.pill("info", role),
    actions: `<button class="btn" onclick="openSessionInfo()">פרטי החיבור</button>` });
  return `<div class="page acct">${header}<div class="body">${accountCardsHtml(true)}</div></div>`;
}
function openAccountPage() { closeUserMenu(); selectPageById("account"); }

/* ‏#1268: החלפת סיסמה עצמית — POST /me/password עם הנוכחית, כמו מסך "בחר סיסמה חדשה". המדיניות נבדקת לפני
   שליחה (passwordPolicy, אותם כללים כמו בשרת), ותשובה בלי ok אינה "הוחלפה" (עיקרון 5). מנהל בלי MFA מקבל
   מהשרת עוגיית הגדרת-MFA בלבד — ולכן עוברים למסך ההגדרה, כמו בכניסה. */
function accountChangePassword() {
  const name = (ME && ME.username) || "";
  sheet({ title: "שינוי סיסמה", sub: name, submitLabel: "שמור",
    fields: [
      { id: "current", label: "סיסמה נוכחית", type: "password", policy: false, autocomplete: "current-password" },
      { id: "next", label: "סיסמה חדשה", type: "password", confirm: "אימות הסיסמה החדשה", policy: true, autocomplete: "new-password" }],
    onSubmit: async (v) => {
      if (!passwordPolicy(v.next).all) throw new Error("הסיסמה החדשה אינה עומדת במדיניות");
      const r = await post("/me/password", { current_password: v.current, new_password: v.next });
      if (!r || r.ok !== true) throw new Error("השרת לא אישר את החלפת הסיסמה");
      if (r.mfa_enrollment_required) { showLogin(); await loginStartSetup({ screen: "setup", username: name }); return; }
      toast("הסיסמה הוחלפה — שאר ההפעלות שלך נותקו");
    } });
}

async function accountEnableMfa() {
  try {
    const setup = await post("/me/mfa/setup");
    sheet({
      title: "הגדרת אימות דו-שלבי",
      sub: "הקלד את הסוד באפליקציה ואז את הקוד שהיא מציגה.",
      note: `<p class="mono" dir="ltr">${esc(secretBlocks(setup.secret || ""))}</p>`
        + (setup.otpauth_url ? `<p><a class="mono" href="${esc(setup.otpauth_url)}">${esc(setup.otpauth_url)}</a></p>` : ""),
      fields: [{ id: "code", label: "הקוד מהאפליקציה", dir: "ltr" }],
      submitLabel: "אמת והפעל",
      onSubmit: async (v) => {
        await post("/me/mfa/verify", { code: v.code });
        const en = await post("/me/mfa/enable", { code: v.code });
        if (ME) ME.mfa_enabled = true;
        showBackupCodesDrawer(en.backup_codes || []);
      },
    });
  } catch (e) { toast(e.message); }
}

/* נדב 18/10: ביטול MFA לעצמי — עם קוד מהאפליקציה או קוד גיבוי (POST /me/mfa/disable). */
function accountDisableMfa() {
  sheet({
    title: "לבטל את האימות הדו-שלבי?",
    sub: "הכניסה הבאה תהיה בסיסמה בלבד. לאישור — הסיסמה הנוכחית, והקוד מהאפליקציה או קוד גיבוי.",
    fields: [{ id: "current_password", label: "הסיסמה הנוכחית", type: "password", autocomplete: "current-password" },
             { id: "code", label: "קוד", dir: "ltr" }],
    danger: true, submitLabel: "בטל MFA",
    onSubmit: async (v) => {
      await post("/me/mfa/disable", { current_password: v.current_password, code: v.code });
      if (ME) ME.mfa_enabled = false;
      toast("האימות הדו-שלבי בוטל");
      if (current === "account") renderCurrent();
    },
  });
}

function accountNewBackupCodes() {
  sheet({
    title: "קודי גיבוי חדשים",
    sub: "הסיסמה הנוכחית והקוד מאפליקציית האימות. הקודים הישנים יבוטלו.",
    // ‏#2470: כמו בביטול — עוגייה לבדה אינה מנפיקה קודי גיבוי.
    fields: [{ id: "current_password", label: "הסיסמה הנוכחית", type: "password", autocomplete: "current-password" },
             { id: "code", label: "הקוד מהאפליקציה", dir: "ltr" }],
    submitLabel: "צור קודים",
    onSubmit: async (v) => {
      const en = await post("/me/mfa/enable", { current_password: v.current_password, code: v.code });
      showBackupCodesDrawer(en.backup_codes || []);
    },
  });
}

function showBackupCodesDrawer(codes) {
  const list = (codes || []).map((c) => `<span class="mono">${esc(c)}</span>`).join("<br>");
  openDrawer("קודי גיבוי", `<p>כל קוד עובד פעם אחת. הם לא יוצגו שוב.</p><div class="backup" style="margin-top:12px">${list}</div>`
    + `<div class="action-strip"><button class="btn sm" onclick='copyBackupCodes(${JSON.stringify(codes || [])})'>העתק</button>`
    + `<button class="btn sm" onclick='printBackupCodes(${JSON.stringify(codes || [])})'>הדפס</button></div>`);
}

function copyBackupCodes(codes) {
  const text = (codes || []).join("\n");
  if (navigator.clipboard && navigator.clipboard.writeText)
    navigator.clipboard.writeText(text).then(() => toast("הקודים הועתקו"), () => toast("ההעתקה נכשלה"));
  else toast("ההעתקה אינה זמינה");
}

function openSessionInfo() {
  closeUserMenu();
  const name = esc(ME && ME.username || "");
  // ‏#703: טביעת האצבע המלאה של תעודת הקונסולה — להשוואה מול "פרטי תעודה" בדפדפן.
  const fp = ME && ME.tls && ME.tls.fingerprint_sha256;
  const tls = fp
    ? `<div class="detail-box"><span class="k">הצפנה (TLS)</span><span class="v">${tlsModeHe(ME.tls)} · SHA-256 <span dir="ltr" style="word-break:break-all">${esc(fp)}</span></span></div>`
    : `<div class="detail-box"><span class="k">הצפנה (TLS)</span><span class="v">כבויה (גישה מהמחשב המקומי בלבד)</span></div>`;
  const role = ME && ME.role === "admin" ? "מנהל" : "הפצה";
  openDrawer("פרטי החיבור", `<div class="detail-grid"><div class="detail-box"><span class="k">משתמש</span><span class="v">${name}</span></div><div class="detail-box"><span class="k">חיבור</span><span class="v">מחובר ומאומת</span></div>${tls}</div>`, {
    sub: `${ME && ME.username || ""} · ${role}`,
    meta: UI.pill("ok", "פעיל"),
  });
}

function logout() {
  closeUserMenu();
  post("/logout").then(() => { ME = null; showLogin(); }).catch(() => { ME = null; showLogin(); });
}


/* #906: המכונה עומדת על שאלה לאדם (SMART/אדום, מסך FAILED) — ה-hello
   ממשיך עם `prompt`, והשאלה מוצגת כאן במקום "לא נראתה". null = לא ממתינה.
   #908/#912: המסכים של מחשב הבנייה שולחים מילה קבועה (הסוכן מדפיס ASCII
   בלבד) — כאן היא מתורגמת; כל טקסט אחר הוא השורה שעל המסך, ומוצג כמו שהוא. */
/* 18/10 (rc6, משכפל 2 בדף המוניטור): גם השאלות הקבועות של מסכי השיכפול המקומי (`attended_start` ב-
   localclone.sh/lcpull.sh) עולות כ-`prompt` באנגלית — הן מתורגמות כאן, מילה במילה מול הסוכן
   (test_hebrew_screen_strings בודק שלכל שאלה כזו יש שורה). */
const PROMPT_HE = { menu: "תפריט", signin: "כניסה",
  "Local clone screen: from the server, or a local clone": "מסך הבחירה: מהשרת או שיכפול מקומי",
  "Local clone at the machine -- not from the server": "שיכפול מקומי במחשב — לא מהשרת",
  "Restore an image from the server onto this machine's drawers": "שחזור אימג' מהשרת למגירות של המחשב הזה" };
/* 17/10 (נדב): סיבות כשל מוצגות בעברית בלבד. שורת ה-hold של הסוכן (ui_error_hold) עולה כ-`prompt`
   באנגלית עם הקידומת "FAILED: "; כאן היא מתורגמת לאותן כותרות שמסך הכשל של המחשב כותב
   (failscreen.sh). שורה שאין לה מקרה → "המשימה נכשלה" (כמו שם) — לא האנגלית הגולמית.
   הסדר חשוב: הראשון שתואם. */
const PROMPT_FAILED_HE = [
  ["all drawers skipped", "כל המגירות דולגו — לא נכתב דבר"], ["the disk was skipped", "הדיסק דולג — לא נכתב דבר"],
  ["no drawer completed", "אף מגירה לא הסתיימה בהצלחה"], ["restore cancelled", "השחזור בוטל, אך טבלת המחיצות לא נמחקה"],
  ["restore did not complete", "השחזור נכשל"], ["capture did not complete", "הקליטה נכשלה"],
  ["direct deployment did not", "השליחה הישירה נכשלה"], ["the work finished but", "המשימה הסתיימה — והשרת לא אישר"],
];
function promptHe(p) {
  if (PROMPT_HE[p]) return PROMPT_HE[p];
  if (typeof p !== "string") return p;
  if (p.startsWith("Replace the flagged disk")) return "החליפו את הדיסק שסומן: כיבוי ידני";
  if (!p.startsWith("FAILED: ")) return p;
  const line = p.slice(8), hit = PROMPT_FAILED_HE.find(([en]) => line.startsWith(en));
  return (hit ? hit[1] : "המשימה נכשלה") + (/server was not told$/.test(line) ? " — והשרת לא יודע" : "");
}

/* #927: אותה אזהרת shrink-restore שב-captureWarningHtml, הפעם ליד
   המחשב עצמו — זה מי שהדיסק שלו נשאר מכווץ. המשימה האחרונה של ה-MAC
   הזה בלבד (CAPTURE_TASKS ממוין created_at DESC מהשרת). */
function machineCaptureWarningHtml(mac) {
  const t = (CAPTURE_TASKS || []).find((x) => x.mac === mac && x.state === "done" && x.error);
  if (!t) return "";
  return `<div class="section-title">אזהרת קליטה אחרונה</div><div class="notice warn">${esc(t.error)}</div>`;
}




function init() {
  const search = document.getElementById("globalSearch");
  if (search) {
    search.addEventListener("input", (e) => gsInput(e.target.value));
    search.addEventListener("keydown", gsKeydown);
    search.addEventListener("focus", () => { if (search.value.trim()) gsInput(search.value); });
  }
  const gsPanel = document.getElementById("gsPanel");
  if (gsPanel) gsPanel.addEventListener("mousedown", (e) => {
    const t = e.target.closest ? e.target.closest("[data-gs]") : null;
    if (!t) return;
    e.preventDefault();
    gsPick(Number(t.getAttribute("data-gs")));
  });
  document.getElementById("modal").addEventListener("click", (e) => { if (e.target.id === "modal" && !modalLocked()) closeModal(); });
  document.getElementById("detailBackdrop").addEventListener("click", closeDrawer);
  document.addEventListener("click", (e) => {
    // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
    if (!e.target.closest(".user-menu") && !e.target.closest(".user")) closeUserMenu();
    // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
    if (!e.target.closest(".search")) gsClose();
    // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
    if (!e.target.closest("#pageActionMenu") && !e.target.closest("#pageActionBtn")) closeActionMenu();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { if (!modalLocked()) closeModal(); closeDrawer(); closeUserMenu(); closeSidebar(); closeActionMenu(); closeNavFly(); hideNavTip(); }
    dialogKeydown(e);
  });
  document.getElementById("content").addEventListener("keydown", tablistKeydown);
  const tree = document.querySelector(".tree");
  if (tree) tree.addEventListener("keydown", treeKeydown);
  TREE_INITIAL = treeSnapshot();   // נדב 18/10: מצב העץ של index.html — אליו חוזרים בכל כניסה
  wireRail();   // ‏#1300: פס האייקונים — ריחוף, tooltip, תפריט צף ומקלדת
}

window.addEventListener("DOMContentLoaded", () => {
  // המטמון (אם יש) כבר הוחל ב-inline שב-index.html. כאן מעדכנים את
  // הכפתור, ואחרי /me — את העדפת השרת (auto מוחק את המטמון).
  const cached = localStorage.getItem(THEME_KEY);
  applyTheme(cached === "dark" || cached === "light" ? cached : "auto");
  init();
  api("/me").then((me) => { ME = me; return showApp(); }).catch((e) => {
    showLogin();
    const notice = typeof updLoginNotice === "function" ? updLoginNotice() : "";
    if (notice) loginRender({ notice });   // ‏#1301: אחרי עדכון — לא מסך כניסה שקט
    if (e && e.status === 403 && e.message === "password_change_required")
      loginRender({ screen: "change", error: "" });
    else if (e && e.status === 403 && e.message === "mfa_enrollment_required")
      loginStartSetup({ screen: "setup" });
  });
});

/* Restored baseline actions; existing API contracts and sheet confirmations. */
function stuckNote(stuck, mac) {
  const s = stuck && stuck[mac];
  if (!s) return "";
  return s.blocked
    ? `נכשל באתחול ${s.attempts} פעמים — נשלח לדיסק המקומי`
    : `אתחל ${s.attempts} פעמים ולא הצטרף`;
}

/* בריאות SMART וההכרעה על דיסק פגום (#652), לצפייה בלבד. הכותרת היא
   "דיסק N" לפי החריץ (port) ולא שם ההתקן — אותה מוסכמה של הסוכן. רק
   דיסק שאיננו תקין או שנעשתה עליו הכרעה מוצג, כדי לא להציף.
   ‏#1580 (נדב 17/10): שלושה צבעים — fail (SMART תקול) אדום ולא נכתב, failed_last
   (נכשל בשיכפול הקודם) כתום, ok/unchecked ירוק; warn מסוכן ישן — כתום. */
const SMART_HE = {ok: "תקין", warn: SMART_HALF_HE, fail: "ה-BIOS יעצור ב-F1",   // #1366
                  failed_last: "נכשל בשיכפול הקודם", unchecked: "לא נבדק"};
const DECISION_HE = {replace: "להחלפה", rescue: "נכתב שוב", skip: "דולג"};
function disksHtml(disks) {
  if (!Array.isArray(disks) || !disks.length) return "";
  const chips = disks
    .filter((d) => d.verdict !== "ok" || d.decision)
    .map((d) => {
      const name = d.slot_name ? esc(d.slot_name) : d.disk_number != null ? `דיסק ${d.disk_number}` : esc(d.disk);   // #2001
      const health = d.verdict === "fail" ? esc(smartF1Text(d.reason)) : SMART_HE[d.verdict] || "SMART לא נבדק";   // #1861: why F1 / read-only
      const hint = d.reason === "crc" ? " (בדוק כבל)" : "";
      const dec = d.decision ? ` · ${DECISION_HE[d.decision] || esc(d.decision)}` : "";
      return `<span class="disk-smart ${esc(d.verdict)}">${name}: ${health}${hint}${dec}</span>`;
    });
  return chips.length ? `<div class="disks">${chips.join("")}</div>` : "";
}

/* #720: תוצאת ה-staging של הדרייברים בדיווח הסיום. null = השלב לא דיווח
   (סוכן ישן) — לא מוצג; `failed` הוא "הושלם, דרייברים לא הונחו" — מצב
   גלוי ליד המחשב, לא שורת יומן אבודה (עיקרון 5). */
function driversHtml(d) {
  if (!d) return "";
  if (hasLinuxDrivers(d)) return driversTone(d) === "warn" ? `<div class="notice warn">${esc(linuxDriversText(d.linux))}</div>` : `<div class="sub">${esc(linuxDriversText(d.linux))}</div>`;   // ‏#1331 T8
  // ‏#1331: drivers.boot — ב-staged תמיד; ‏#3418: ליד כל state, אבל רק כשל (אדום) — enabled/already ליד no_match לא מוצגים.
  // ‏#1331 (מוקאפ 17/10): אדום רק לדרייבר האחסון שלא הוגדר; "לא הונחו" — כתום, השחזור הושלם (#856).
  const boot = bootStorageText(d.boot), failedBoot = d.boot && d.boot.state === "failed";
  const bootHtml = !boot ? "" : failedBoot ? `<div class="err">${esc(boot)}. ${BOOT_RISK_HE}.</div>` : `<div class="sub">${esc(boot)}</div>`;
  if (d.state === "staged") return `<div class="sub">${esc(driversStagedText(d.packages))}</div>${bootHtml}`;
  const bad = failedBoot ? bootHtml : "";
  if (d.state === "no_match") return `<div class="sub">דרייברים: אין חבילה תואמת לחומרה</div>${bad}`;
  if (d.state === "skipped") return bad;
  return `<div class="notice warn">דרייברים לא הונחו — ${esc(d.error || "סיבה לא ידועה")}. המחשב יעלה בלי הדרייברים של הדגם.</div>${bad}`;
}

/* #856: החבר של ה-MAC הזה בסבב המוצג שהסתיים `done` ועדיין נושא `error`
   — "הושלם, עם אזהרה" — במגירת התחנה. אותו .notice.warn כמו בכרטיס. */
function machineRestoreWarningHtml(mac) {
  const m = (OVERVIEW?.session?.members || []).find((x) => x.mac === mac && (x.done || x.state === "done") && x.error);
  if (!m) return "";
  return `<div class="section-title">אזהרת שחזור אחרונה</div><div class="notice warn">${esc(m.error)}</div>`;
}

function memberRow(m, session, note = "") {
  const progress = Progress.view(m);
  const cls = m.done || m.state === "done" ? "done" : m.state === "failed" || m.state === "lost" ? "failed" : "";   // #2603: lost = אדום
  // ‏#856: `done` שעדיין נושא `error` הוא "הושלם, עם אזהרה" — שם המחשב לא
  // נכתב (hostname.sh), ההרחבה נדחתה (#648) — לא כשל. עד כאן כל `error`
  // נצבע אדום (.err) גם מתחת לכרטיס ירוק, כמו כונן שנכשל. כתום — אותו
  // .notice.warn של captureWarningHtml (#927); אדום נשאר לכשל בלבד.
  const err = !m.error ? (m.state === "lost" ? `<div class="err">${esc(LOST_HE)}</div>` : "") : cls === "done"
    ? `<div class="notice warn">${esc(m.error)}</div>` : `<div class="err">${esc(m.error)}</div>`;
  // מזוהה בשם המחשב שייכתב לו; מכונה שאינה רשומה נופלת חזרה ל-MAC.
  const label = m.hostname || m.name || m.mac;
  const single = session.kind === "unicast"
    ? `<span class="tag">יוניקאסט</span>`
    : session.single ? `<span class="tag">תחנה בודדת</span>` : "";
  return `<div class="member ${cls}">
    <div class="who-line" title="${esc(m.mac)}">
      <b>${esc(label)}</b>${single}
      ${m.hostname ? "" : `<span class="mono sub-mac">${esc(m.mac)}</span>`}
    </div>
    ${Progress.bar(m)}
    <span class="pct">${m.state === "waiting" ? "ממתין" : m.state === "lost" ? "אבד הקשר" : progress.label}</span>
    ${disksHtml(m.disks)}
    ${err}
    ${driversHtml(m.drivers)}
    ${note && !m.done ? `<div class="err">${esc(note)}</div>` : ""}
  </div>`;
}

/* משיכות יוניקאסט — תחנות שמושכות אימג' ב-HTTP, במקביל לשידור (#60).

   הן אינן "הסבב": אין להן קידומת, אין מי שמצטרף אליהן, והן אינן תופסות
   את חריץ השידור. הן כן עבודה אמיתית על השרת — ולכן הן מוצגות. שרת
   ששתי תחנות מושכות ממנו לא ייראה פנוי. */
function pullsHtml(pulls, afterRound) {
  if (!pulls.length) return "";
  const rows = pulls.map((p) => `<div class="pull">
      <div class="sub">מושכת: <b>${esc(p.image_name)}</b>${p.forecast ? ` · ${forecastText(p.forecast, null)}` : ""}</div>
      ${p.members.map((m) => memberRow(m, p)).join("")}
    </div>`).join("");
  return `${afterRound ? `<div class="divide"></div>` : ""}
    <div class="sub">משיכות יוניקאסט (${pulls.length}) — אינן תופסות את חריץ השידור</div>
    <div class="session-members">${rows}</div>`;
}

let SESSION_MACHINES = { group: null, list: [] };
async function sessionClassMachines(groupId) {
  if (SESSION_MACHINES.group !== groupId) {
    try {
      SESSION_MACHINES = {
        group: groupId,
        list: await api("/machines?group=" + encodeURIComponent(groupId)),
      };
    } catch (error) { return null; }   // null = לא נקרא, נבדל מרשימה ריקה (#517)
  }
  return SESSION_MACHINES.list;
}

/* #927: קליטה שהצליחה אבל שההחזרה של דיסק המקור לגודלו נכשלה (#87,
   ‏agent/lib/shrink.sh) מגיעה לשרת כמשימה `done` עם `error` לא-ריק
   (‏reports.py: ה-COALESCE שומר את אזהרת ה-shrink גם אחרי שהמניפסט
   סגר את המשימה). עד כאן `loadCaptures` סינן רק pending/running, אז
   ברגע שהמשימה עברה ל-done האזהרה נעלמה בלי שהמפעיל ראה שדיסק הבנייה
   נשאר מכווץ. כתום ולא אדום (#874: אזהרה, לא כשל קליטה) — אותם
   ‏var(--warn-*) של `.notice.warn` הקיים, בלי CSS חדש. */
function captureWarningHtml(t) {
  if (t.state !== "done" || !t.error) return "";
  return `<div class="note warn"><span aria-hidden="true">●</span><span><b>${esc(t.name)}</b>: ${esc(t.error)}</span></div>`;
}

async function loadCaptures() {
  // ‏CAPTURE_TASKS מחזיק את כל 20 המשימות האחרונות (לא רק הפעילות) —
  // openMachineDetail, renderActivity והספרייה מסננים כל אחד לפי מה שהוא צריך.
  const all = await api("/tasks");
  if (!Array.isArray(all)) throw new Error("רשימת משימות הקליטה לא התקבלה");   // לא נקרא ≠ אין קליטות (עיקרון 5)
  CAPTURE_TASKS = all;
  if (typeof capDetailRefresh === "function") capDetailRefresh();   // ‏#1505: פאנל הפירוט הפתוח
  CAPTURE_TASKS_READ = true;
  renderActivity();
  // ‏#954 גל 3א: אובייקט הבנייה/השיכפול הפתוח מתרענן כשקליטה משתנה.
  if (typeof groupTasksChanged === "function" && groupTasksChanged(all)) renderCurrent();
  // ‏#927: קליטה שהסתיימה עם אזהרה (המקור לא הוחזר לגודלו) אינה נעלמת —
  // הודעה מעל טבלת הספרייה. קליטה בתהליך היא שורה בטבלה (#954 גל 2), לא כאן.
  const bar = $("#capture-bar");
  if (bar) bar.innerHTML = capturesOnly(all).filter((t) => t.state === "done" && t.error).map(captureWarningHtml).join("");
  if (typeof imagesTasksChanged === "function" && imagesTasksChanged(all)) renderCurrent();
}

async function openCapture(preMac = "", pre = null) {   // ‏pre (#2533, "קלוט מחדש"): {name, description, folder} של האימג' הישן
  if (!isAdmin()) return;
  try { preMac = decodeURIComponent(preMac); } catch (e) {}   // ‏גל 3א: "קלוט מכאן" מכרטיס מחשב בנייה
  /* בוחרים מחשב בנייה ואת הדיסק שהוא דיווח עליו ב-hello — כך אין
     ניחוש של שם התקן, והשרת יודע מה באמת מחובר שם. */
  const machines = await api("/machines");
  const groups = await api("/groups");
  const buildIds = new Set(groups.filter((g) => g.role === "build").map((g) => g.id));
  const builders = machines.filter((m) => buildIds.has(m.group_id));
  if (!builders.length) {
    toast("אין מחשב בנייה רשום — הוסיפו אותו בלשונית המחשבים.");
    return;
  }
  const devices = await api("/net");
  const seen = new Map(devices.map((d) => [d.mac, d]));
  /* ‏#1251 (נדב, 10/10): אימג' חדש נשמר תמיד בתיקייה — אין "ללא תיקייה".
     הרשימה נקראת כאן ולא מ-FOLDERS, שאינו טעון כשפותחים מדף מחשבי הבנייה:
     "לא נטען" אינו "אין תיקיות". */
  const folders = await api("/folders");
  if (!folders.length) {
    toast("אין עדיין תיקיות. צרו תיקייה בקונסולה ← אימג'ים (+ תיקייה), ואז הזמינו קליטה.");
    return;
  }
  const preFolder = pre && folders.some((f) => f.name === pre.folder) ? pre.folder : folders.some((f) => f.name === IMAGES_FOLDER) ? IMAGES_FOLDER : "";

  const selected = builders.find((m) => m.mac === preMac) || builders[0];
  /* ‏#1485: רק כוננים (‏disks) — כונן CD/DVD אינו ברשימה ולעולם אינו מקור; המספר לפי המיפוי. */
  const diskOptions = (m) => (Array.isArray(m && m.disks) ? m.disks : []).map((d) => ({
    value: d.dev,
    label: `${diskLabel(m, d)} · ${marketedDiskSize(d.size_bytes)} · ${d.model || "דגם לא ידוע"}`,
  }));
  sheet({
    title: "קליטה ממחשב בנייה",
    sub: "הדיסק ייקרא ויועלה לספרייה כאימג' חדש",
    note: UI.note("", "המחשב חייב להישאר דלוק ומחובר לרשת לאורך הקליטה (כ-45 דקות ל-\u2066100 GB\u2069).")
      + (pre ? UI.note("warn", "קליטה מחדש: האימג' הישן נשאר בספרייה. מחקו אותו רק אחרי שהחדש נכנס לספרייה.") : ""),
    fields: [
      {
        id: "mac", label: "מחשב בנייה", type: "select", value: preMac || undefined,
        options: builders.map((m) => ({
          value: m.mac,
          label: `${m.suffix} · ${m.mac}` + (seen.has(m.mac) ? "" : " (טרם נראה ברשת)"),
        })),
      },
      { id: "disk", label: "דיסק המקור", type: "select", value: diskOptions(selected)[0]?.value || "",
        options: diskOptions(selected).length ? diskOptions(selected) : [{ value: "", label: "המחשב לא דיווח על דיסקים" }] },
      { id: "name", label: "שם האימג'", placeholder: "למשל: Office 2024 — סטנדרט", value: pre ? pre.name : undefined },
      { id: "description", label: "תיאור (לא חובה)", type: "textarea", value: pre ? pre.description : undefined },
      {
        id: "folder", label: "תיקיית יעד", type: "select", value: preFolder,
        options: [{ value: "", label: "בחרו תיקייה" }].concat(
          folders.map((f) => ({ value: f.name, label: f.name }))),
      },
    ],
    submitLabel: "צור משימת קליטה",
    onSubmit: async (v) => {
      if (!v.disk) throw new Error("מחשב הבנייה לא דיווח על דיסק מקור.");
      if (!v.folder) throw new Error("בחרו תיקיית יעד — אימג' חדש נשמר תמיד בתיקייה.");
      await post("/tasks/capture", v); await loadCaptures();
    },
  });
  const machineSelect = document.getElementById("sf-mac");
  const diskSelect = document.getElementById("sf-disk");
  if (machineSelect && diskSelect) machineSelect.onchange = () => {
    const machine = builders.find((m) => m.mac === machineSelect.value);
    const options = diskOptions(machine);
    diskSelect.innerHTML = (options.length ? options : [{ value: "", label: "המחשב לא דיווח על דיסקים" }])
      .map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("");
  };
}
function editFolderSheet(folder) {
  sheet({
    title: "עריכת תיקייה",
    sub: folder.images
      ? `שינוי השם יעדכן גם את ${folder.images} האימג'ים שבתוכה.`
      : "התיקייה ריקה.",
    fields: [
      { id: "name", label: "שם התיקייה", value: folder.name },
      { id: "description", label: "תיאור", type: "textarea", value: folder.description },
    ],
    onSubmit: async (v) => {
      const result = await put(`/folders/${encodeId(folder.name)}`,
                               { name: v.name, description: v.description });
      IMAGES_FOLDER = result.name;
      await loadImages();
      toast("נשמר.", 2600, "ok");
    },
  });
}

function addFolderSheet() {
  if (!isAdmin()) return;
  if (!isAdmin()) return;
  sheet({
  title: "תיקייה חדשה",
  fields: [
    { id: "name", label: "שם התיקייה", placeholder: "למשל: סייבר" },
    { id: "description", label: "תיאור קצר (לא חובה)", type: "textarea" },
  ],
  submitLabel: "צור תיקייה",
  onSubmit: async (v) => {
    await post("/folders", { name: v.name, description: v.description });
    await loadImages();
  },
});
}


let UPDATE_INFO = {};

function confirmUpdateApply(tag) {
  if (!tag) return;
  // ‏#1273: לחיצה כפולה על "החלת העדכון" — שתי הלחיצות ממתינות לאותה בקשה, ולא שולחות שתיים.
  // סירוב (409 "כבר רץ") מוצג בחלון ומשחרר אותו לניסיון נוסף.
  // ‏#1301 (המוקאפ שאושר 13/10): שלוש השלכות, כפתור אדום, בלי הקלדה; אחרי "החלה" — מסך העדכון.
  let pending = null;
  const from = (HEALTH_UPDATE && HEALTH_UPDATE.current) || (ME && ME.version) || "";
  const session = OVERVIEW && OVERVIEW.session;
  const roundOpen = !!(session && (session.state === "open" || session.state === "running"));
  sheet({
    title: `להחיל עדכון ${tag}?`, sub: from ? `מגרסה ${from}` : "",
    note: `<div class="upd-impact">${impactList([
      ["w", "השרת יופעל מחדש. הקונסולה תראה את שלבי העדכון ותיכנס לבד כשהשרת יחזור — בדרך כלל 8–10 דקות."],
      ["w", "מחשב שיעלה מהרשת בדקות האלה יעלה מהדיסק המקומי."],
      ["ok", `רק גרסה חתומה מותקנת. אם משהו נכשל, השרת נשאר על ${from ? `<span class="mono">${esc(from)}</span>` : "הגרסה הנוכחית"} או חוזר אליה.`],
    ])}</div>`,
    hint: !OVERVIEW ? "" : roundOpen ? "יש סבב פתוח — השרת יסרב לעדכן עד שיסתיים" : "אין סבב פתוח — אפשר לעדכן עכשיו",
    danger: true, submitLabel: "החל את העדכון",
    onSubmit: () => pending || (pending = (async () => {
      try { await post("/update/apply", { tag }); }
      catch (e) { if (e.code === "update_busy") return () => confirmUpdateForce(tag, e.message, from); throw e; }
      return () => updStart({ tag, from: from || null, by: ME && ME.username });
    })().catch((error) => { pending = null; throw error; })),
  });
}
/* ‏#1891 (סקירה): השרת עסוק — חלק מהסיבות הן דיווח של מחשבים, ומחשב תקוע היה
   חוסם עדכון לעד. אזהרה עם הסיבה (והמחשבים), וכפתור אדום בלי הקלדה (נדב 10/10).
   העקיפה נרשמת ביומן בשרת. `revert` — אותו חלון לחזרה לגרסה הקודמת. */
function confirmUpdateForce(tag, reason, from, revert = false) {
  let pending = null;
  sheet({
    title: "השרת עסוק — לעדכן בכל זאת?", sub: tag,
    note: impactList([["w", esc(reason)],
      ["w", "עדכון עכשיו יפעיל מחדש את השרת באמצע העבודה הזו. העקיפה תירשם ביומן."]]),
    danger: true, submitLabel: "עדכן בכל זאת",
    onSubmit: () => pending || (pending = (async () => {
      await post(revert ? "/update/revert" : "/update/apply", revert ? { force: true } : { tag, force: true });
      return () => updStart({ tag, from: from || null, by: ME && ME.username });
    })().catch((error) => { pending = null; throw error; })),
  });
}
function confirmUpdateRevert(tag) {
  if (!tag) return;
  // ‏#1778 (הכרעת #1270): כפתור אדום בלי הקלדה ובלי שם שרת בגוף — החזרה הפיכה כמו "החל" (#1192).
  sheet({
    title: "לחזור לגרסה הקודמת?", sub: tag,
    note: impactList([["w", `השרת יחזור ל-${esc(tag)} ויופעל מחדש`]]),
    danger: true, submitLabel: "חזור לגרסה",
    onSubmit: async () => {
      // ‏#1301: אותו סקריפט ואותו restart — אותו מסך.
      const from = (HEALTH_UPDATE && HEALTH_UPDATE.current) || (ME && ME.version) || null;
      try { await post("/update/revert"); }
      catch (e) { if (e.code === "update_busy") return () => confirmUpdateForce(tag, e.message, from, true); throw e; }
      return () => updStart({ tag, from, by: ME && ME.username });
    },
  });
}
function openNewUser() { sheet({
  title: "משתמש חדש",
  fields: [
    { id: "username", label: "שם משתמש", dir: "ltr" },
    {
      id: "password", label: "סיסמה (8 תווים לפחות)", type: "password",
      confirm: "אימות סיסמה",
    },
    {
      id: "role", label: "תפקיד", type: "radio", value: "deploy",
      options: [
        { value: "admin", label: "מנהל", hint: "הכול, כולל משתמשים והגדרות" },
        { value: "deploy", label: "הפצה", hint: "לתחנה ולכלי הטכנאי — בלי כניסה לקונסולה" },
      ],
    },
    // נדב 18/10: מנהל מסומן יירשם ל-MFA בכניסה הראשונה, גם כשהחיוב הכללי כבוי
    { id: "mfa_required", label: "דרוש אימות דו-שלבי", type: "checkbox", value: false,
      help: "המשתמש יירשם לאימות דו-שלבי בכניסה הראשונה ולא יוכל לבטל אותו בעצמו. חל על מנהלים." },
  ],
  submitLabel: "צור משתמש",
  onSubmit: async (v) => { await post("/users", { ...v, mfa_required: !!v.mfa_required }); toast(`המשתמש ${v.username} נוצר`); await loadUsersData(); },
}); }

function isAdmin() { return !!ME && ME.role === "admin"; }
/* #2554: דרייברים — עד שהם עובדים (#720/#1331) הלשונית והבלוק בחלון הסבב מוסתרים. ME.capabilities.drivers מדליק. */
function driversOn() { return !!(ME && ME.capabilities && ME.capabilities.drivers); }
function pageAllowed(id) {
  if (!ME) return false;
  // 16/10: גם בלי שרת משנה — ראשי/עצמאי (enroll_secondary) צריך את הדף כדי לרשום את **הראשון**
  if (id === "branches") return isAdmin() && !!(ME.capabilities?.interbranch_transfer || ME.capabilities?.enroll_secondary);
  if (id === "tools") return isAdmin() && toolsOn();   // v1 בלי ארגז הכלים; v1.1 מדליק
  if (id === "drivers") return isAdmin() && driversOn();
  return ["home", "images", "deploy"].includes(id) || isAdmin();
}
function wireRestoredPage() {
  if (current === "images") loadCaptures().catch(e => toast(e.message));
  if (current === "branches") wireBranchesGroupsTab();   // ‏own page: הטעינה עצמה דרך page.load (loadBranchesData)
}
let pollTimer = null, overviewBusy = false, overviewError = "", overviewLastOk = null;
/* ‏#2061 C7: הדגימה רצה כל 2 ש' וה-toast נשאר 2.6 ש' — שרת שלא עונה הדליק את אותה שגיאה בלי הפסקה. ה-toast רק כשהכשל חדש
   (הדגימה הקודמת הצליחה, או שהסיבה אחרת); הכשל עצמו נשאר ב-HOME.err.tasks, ו"לא נקראו: משימות" מציג אותו כל עוד הוא נמשך. */
function captureTickFailed(e) {
  const fresh = HOME.err.tasks !== e.message;
  HOME.err.tasks = e.message;
  if (fresh) toast(e.message);
}
let CAPTURE_TASKS = [];
let drawerGeneration = 0;
function startStatusWatch() {
  clearInterval(pollTimer);
  pollTimer = setInterval(() => {
    if (!ME || document.hidden) return;
    refreshStatus();
    // ‏#1253: כשל בדגימה = הרשימה שבזיכרון אינה ראיה שקליטה עדיין רצה (HOME.err.tasks).
    if (isAdmin() || current === "images") loadCaptures().then(() => { delete HOME.err.tasks; }, captureTickFailed);
    if ((current === "machines" && MACHINES_CLASS) || current === "deploy") refreshGroupLive().catch(() => {});
    if (current === "machines" && Date.now() - BOOT_PREVIEW_AT > BOOT_PREVIEW_EVERY_MS) loadBootPreview();   // ‏#2550: קריאה אחת לכל החדר, לא קריאה לכל מחשב
    if (current === "monitor") pollMonitorList();   // ‏#1851: הרשימה מתעדכנת לבד, כל MONITOR_POLL_MS — בלי לגעת בצופה   // ‏גל 3א/4: /room חי באובייקט המשכפלים ובחדר
    refreshServerDots();   // נדב 18/10: רק שרת שהמדידה שלו ישנה מ-SERVER_DOT_TTL
    if (typeof brainAsksTick === "function") brainAsksTick();   // ‏#3654: שאלות המוח, כל 10 שניות
    if (typeof vmuTick === "function") vmuTick();   // ‏#1334: עדכון ב-VM — הפס הגלובלי ועמוד ה-VM (vmupdate.js)
  }, 2000);
}
/* ‏#1255: פאנל "משימות אחרונות" (כמו Recent Tasks של vCenter). התחלה / משך / יוזם היו "-" קבוע בקוד
   למרות שהנתונים קיימים. עיקרון 5: ערך שהשרת לא החזיר = "לא ידוע", לא "-" ולא ריק.
   התחלה: ‏`taskWhen` (היום HH:MM / dd/mm/yyyy HH:MM). משך: עכשיו פחות התחלה, מתעדכן בכל רענון;
   למשימה שהסתיימה "הסתיים אחרי X". יוזם: המשתמש; ‏`deploy` אינו נכנס לקונסולה (#1073) ולכן
   ההפעלה שלו היא ממחשב הבנייה — "מחשב בנייה ‹שם›". */
const ACTIVITY_UNKNOWN = "לא ידוע";
function fmtSpan(seconds) {
  const s = Number(seconds);
  if (seconds == null || !Number.isFinite(s) || s < 0) return null;
  if (s < 60) return `${Math.floor(s)} שנ'`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} דק'`;
  const h = Math.floor(m / 60), r = m % 60;
  return r ? `${h} שע' ${r} דק'` : `${h} שע'`;
}
/* end = null → עדיין רץ (משך = עכשיו - התחלה). ‏ts חסר/פגום = "לא ידוע". */
function activityDuration(startTs, endTs) {
  const a = Date.parse(startTs || "");
  if (!Number.isFinite(a)) return ACTIVITY_UNKNOWN;
  const b = endTs ? Date.parse(endTs) : Date.now();
  const d = Number.isFinite(b) ? fmtSpan((b - a) / 1000) : null;
  if (d == null) return ACTIVITY_UNKNOWN;
  return endTs ? `הסתיים אחרי ${d}` : d;
}
function activityStart(ts) { return ts ? taskWhen({ created_at: ts }) : ACTIVITY_UNKNOWN; }
function activityInitiator(user, role, machine) {
  if (!user) return ACTIVITY_UNKNOWN;
  if (role === "deploy") return machine ? `מחשב בנייה ${machine}` : `מחשב בנייה (${user})`;
  return user;
}
const ACTIVITY_PILL = { pending: "info", running: "info", verifying: "info", open: "info", done: "ok", closed: "", failed: "err", cancelled: "" };
/* ‏#2781: משימה שהסתיימה מציגה מצב סופי — לא "טרם נקראו בייטים" ולא פס. ‏`error` בהצלחה הוא אזהרה (#927), לא סיבת כישלון. */
function activityEndLabel(t) {
  if (t.state === "done") return "הושלם";
  if (t.state === "cancelled") return "בוטל";
  const why = String(t.error || "").trim();
  return why ? "נכשל · " + (why.length > 80 ? why.slice(0, 80) + "…" : why) : "נכשל";
}
/* ‏#2885: הפצה ישירה — היעד הוא מגירות הסבב שהיא פתחה (`/tasks[].round`), לא ספריית האימג'ים. בשורה אחת: כמה
   נכתבו מתוך כמה; סבב שנכשל — "נכשל · <סיבה>" גם כשהמשימה עצמה done (המקור שידר, המגירות לא נכתבו). אין סבב = "לא ידוע". */
function directTaskRound(t) {
  const r = t.round, num = (v) => (typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : null);
  if (!r) return { target: ACTIVITY_UNKNOWN, label: null };
  const n = num(r.written_drives), of = num(r.target_drives);
  const target = n != null && of != null ? `${n} מתוך ${of} דיסקים נכתבו` : ACTIVITY_UNKNOWN;
  const why = String(r.failed_reason || "").trim(), failedLabel = why ? "נכשל · " + (why.length > 80 ? why.slice(0, 80) + "…" : why) : "נכשל";
  if (Array.isArray(r.drawers) && r.drawers.length) return directDrawersRound(r, failedLabel);   // ‏#2885 (01/12): תוצאה לכל מגירה
  if (r.state !== "failed") return { target, label: null };
  return { target, label: failedLabel };
}
/* ‏#2885 (חבילת 01/12 פריט 3): שורה אחת לסבב — יעד "מחשב שיכפול 1, 3 מגירות", שורת סיכום מתחת לשם ושורה לכל מגירה:
   ✓ נכתב ואומת / ✗ נכשל + סיבה / ⚠ הפסיק לדווח (`/tasks[].round.drawers`, מ-`direct_result`). הכול נכתב = "הושלם"; סבב שנכשל = "נכשל · סיבה";
   אחרת "הסתיים עם בעיות" (כתום). מגירה שלא ידוע מה קרה לה לא נספרת כנכתבה. */
const DRAWER_CHIP = { written: ["ok", "✓ נכתב ואומת"], failed: ["err", "✗ נכשל"], silent: ["warn", "⚠ הפסיק לדווח"], cancelled: ["", "בוטל"], unknown: ["", "לא ידוע"] };
function directDrawersRound(r, failedLabel) {
  const d = r.drawers, count = (st) => d.filter((x) => x.state === st).length;
  const written = count("written"), failed = count("failed"), silent = count("silent"), cancelled = count("cancelled"), unknown = count("unknown");
  const machines = [...new Set(d.map((x) => x.machine))];
  const one = (n, sg, pl) => `${n} ${n === 1 ? sg : pl}`;
  const summary = [`${written} מתוך ${d.length} נכתבו`, failed ? one(failed, "נכשלה", "נכשלו") : "", silent ? one(silent, "לא דווחה", "לא דווחו") : "",
    cancelled ? one(cancelled, "בוטלה", "בוטלו") : "", unknown ? one(unknown, "לא ידועה", "לא ידועות") : ""].filter(Boolean).join(" · ");
  const label = written === d.length ? null : r.state === "failed" && !written ? failedLabel : "הסתיים עם בעיות";
  const sub = d.map((x) => ({ label: machines.length > 1 ? `${x.machine} · מגירה ${x.drawer}` : `מגירה ${x.drawer}`,
    chip: (DRAWER_CHIP[x.state] || DRAWER_CHIP.unknown)[1], cls: (DRAWER_CHIP[x.state] || DRAWER_CHIP.unknown)[0], detail: x.reason || "" }));
  return { target: `${machines.join(", ")}, ${one(d.length, "מגירה", "מגירות")}`, label, cls: label === "הסתיים עם בעיות" ? "warn" : "err", summary, sub };
}
/* ‏#2781: "נקה משימות שהסתיימו" — תצוגה בלבד, ביומן/בשרת לא נוגעים. נשמר זמן הניקוי (updated_at של השרת,
   בלי סטיית שעונים) ב-localStorage: שורד רענון ועובד בכל דפדפן. הפיך: משימה שהסתיימה אחריו חוזרת להופיע. */
const ACTIVITY_CLEARED_KEY = "imagesrv.activity.cleared";
const ACTIVITY_RECENT_MS = 10 * 60 * 1000;   // ‏#2781: כמו Recent Tasks ב-vCenter — משימה שהסתיימה נשארת 10 דקות
function activityClearedAt() {
  try { const v = Date.parse(localStorage.getItem(ACTIVITY_CLEARED_KEY) || ""); return Number.isFinite(v) ? v : 0; } catch (e) { return 0; }
}
function clearFinishedTasks() {
  const times = (CAPTURE_TASKS || []).filter(t => !["pending", "running", "verifying"].includes(t.state))
    .map(t => Date.parse(t.updated_at || "")).filter(Number.isFinite);
  if (!times.length) return;
  try { localStorage.setItem(ACTIVITY_CLEARED_KEY, new Date(Math.max(...times, activityClearedAt())).toISOString()); }
  catch (e) { toast("לא ניתן לשמור את הניקוי בדפדפן הזה"); return; }
  renderActivity();
}
function activityRows() {
  const rows = [], recent = [], cleared = activityClearedAt();
  const s = OVERVIEW?.session;
  if (s) {
    const ended = s.state === "closed" || s.state === "failed";
    rows.push({ name: sessionImage(s), target: sessionGroup(s), start: s.started_at || s.created_at, end: ended ? s.closed_at : null,
      label: sessionStateText(s), cls: ACTIVITY_PILL[s.state] || "", by: activityInitiator(s.opened_by, s.opened_by_role, ""), ended,
      pct: ended ? null : sessionProgressPct(s) });
  }
  // משיכה (pull) מתחילה מהמחשב עצמו — הוא היוזם
  for (const p of OVERVIEW?.pulls || []) for (const m of p.members || []) {
    const who = m.hostname || m.name || m.mac;
    rows.push({ name: p.image_name, target: who, start: p.started_at || p.created_at, end: null, label: Progress.view(m).label, cls: "info",
      by: who ? `מחשב ${who}` : ACTIVITY_UNKNOWN, pct: Progress.view(m).percent });
  }
  // ‏#1300: סבב שיכפול פעיל והעברות בין-אתרים הם פעילות של הדוק — גם הם פותחים אותו מעצמו
  // בסקירה (homeDockAuto). ‏HOME.transfers נקרא ב-loadHome; ‏null = לא נקרא — אין שורה, לא "אין".
  const room = OVERVIEW?.room;
  // ‏#2885 (01/12): הפצה ישירה = משימה + סבב, **שורה אחת** — השורה של הסבב הפעיל נושאת את שם המשימה, ההתחלה והיוזם שלה
  const roomTask = room && room.state === "active" ? (CAPTURE_TASKS || []).find((t) => t.type === "direct_send" && t.round && t.round.id === room.id) : null;
  if (room && room.state === "active") {
    rows.push({ name: (roomTask && roomTask.name) || room.image_name || "סבב שיכפול", target: `${room.written_drives || 0}/${room.target_drives || 0} דיסקים`,
      start: room.started_at || (roomTask && roomTask.created_at) || null, end: null, label: stateLabel(room.wave_state), cls: "info",
      by: activityInitiator(room.opened_by || (roomTask && roomTask.created_by), null, ""), pct: room.target_drives ? Math.round(100 * (room.written_drives || 0) / room.target_drives) : null });
  }
  for (const t of (typeof HOME !== "undefined" && Array.isArray(HOME.transfers)) ? HOME.transfers : []) {
    if (!["queued", "sending", "verifying"].includes(t.state)) continue;
    const pull = t.direction === "pull";   // ‏#1781: משיכה — היעד הוא הראשי, ושרת המשנה במקור
    rows.push({ name: (pull ? "משיכה מ" + (/^[֐-׿]/.test(t.node_label || t.node_id || "") ? "" : "-") + (t.node_label || t.node_id) + ": " : "") + (t.image_name || t.image_id),
      target: pull ? (ME.server_name || "ראשי") : t.node_label || t.node_id, start: t.created_at, end: null,
      label: { queued: "ממתין בתור", sending: "שולח", verifying: "מאמת" }[t.state], cls: "info",
      by: activityInitiator(t.started_by, null, ""), pct: t.bytes_total ? Math.round(100 * (t.bytes_sent || 0) / t.bytes_total) : null });
  }
  // ‏#1391: עדכון ב-VM (vmupdate.js) — הכנה, ריצה ושמירה הן משימה; לחיצה מחזירה לעמוד ה-VM.
  const vm = typeof vmuActivityRow === "function" ? vmuActivityRow() : null;
  if (vm) rows.push({ ...vm, by: vm.by || ACTIVITY_UNKNOWN });
  // ‏#927: CAPTURE_TASKS מחזיק גם משימות שהסתיימו (לאזהרת ה-shrink) — "העברה פעילה" רק pending/running;
  // שהסתיימו (עד 5 אחרונות) מופיעות מתחת, בלי להיספר.
  if (isAdmin()) for (const t of CAPTURE_TASKS) {
    const active = ["pending", "running", "verifying"].includes(t.state);   // = captureInFlight; inline: this block is also loaded alone (capture_shrink_warning.test.cjs)
    const direct = t.type === "direct_send" ? directTaskRound(t) : null;   // ‏#2885
    const ended = !active && direct && direct.label;   // the round failed: its reason, red
    if (active && roomTask === t) continue;   // ‏#2885: השורה של הסבב הפעיל כבר מציגה אותה
    const row = { name: t.name, target: direct ? direct.target : t.folder ? `תיקיית ${t.folder}` : "ספריית האימג'ים", start: t.created_at,
      end: active ? null : t.updated_at, label: active ? Progress.view(t).label : ended || activityEndLabel(t), cls: ended ? direct.cls || "err" : ACTIVITY_PILL[t.state] || "",
      by: activityInitiator(t.created_by || (t.round && t.round.opened_by), t.created_by_role, t.machine || t.mac), ended: !active, pct: active ? Progress.view(t).percent : null,
      summary: (direct && direct.summary) || "", sub: (direct && direct.sub) || null,   // ‏#2885
      open: `openCaptureDetail('${encodeURIComponent(t.id).replace(/'/g, "%27")}')` };   // ‏#1505: פירוט קליטה
    if (active) rows.push(row);
    else if (["done", "failed", "cancelled"].includes(t.state) && !(Date.parse(t.updated_at || "") <= cleared)
      && !(Date.parse(t.updated_at || "") < serverNow() - ACTIVITY_RECENT_MS)) recent.push(row);
  }
  return { rows, recent };
}
function activityRowHtml(r) {
  const duration = r.ended && !r.end ? ACTIVITY_UNKNOWN : activityDuration(r.start, r.end);
  const bar = r.pct == null || !Number.isFinite(Number(r.pct)) ? ""
    : `<div class="bar${r.cls === "err" ? " err" : ""}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(r.pct)}"><i style="--w:${Math.round(r.pct)}%"></i></div>`;
  // ‏#1391: שורה עם `open` (קוד JS קבוע מהקוד שלנו, לא מהשרת) — לחיצה/Enter פותחים את המשימה.
  const cls = [r.cls === "err" ? "fail" : "", r.open ? "go" : ""].filter(Boolean).join(" ");
  const go = r.open ? ` tabindex="0" onclick="${r.open}" onkeydown="if(event.key==='Enter'){${r.open}}"` : "";
  // ‏#2885: התחלה ומשך בתוך `<bdi dir="rtl">` — התא עצמו LTR (מספרים מיושרים), והמשפט העברי "4 דק'" לא מתהפך ל"דק' 4"
  const sub = r.summary ? `<div class="tsum">${esc(r.summary)}</div>` : "";
  const kids = (r.sub || []).map((x) => `<tr class="tsub"><td>${esc(x.label)}</td><td><span class="pill ${x.cls}">${esc(x.chip)}</span></td><td colspan="4">${esc(x.detail)}</td></tr>`).join("");
  return `<tr${cls ? ` class="${cls}"` : ""}${go}><td>${esc(r.name)}${sub}${bar}</td><td>${esc(r.target)}</td><td class="num"><bdi dir="rtl">${esc(activityStart(r.start))}</bdi></td><td class="num"><bdi dir="rtl">${esc(duration)}</bdi></td>`
    + `<td><span class="pill ${r.cls}">${esc(r.label)}</span></td><td>${esc(r.by)}</td></tr>${kids}`;
}
function renderActivity() {
  const { rows, recent } = activityRows();
  const body = document.querySelector("#taskPanel tbody");
  if (body) body.innerHTML = (rows.length ? rows.map(activityRowHtml).join("") : '<tr><td colspan="6">אין העברות פעילות</td></tr>')
    + recent.map(activityRowHtml).join("");
  if (typeof syncTaskPanel === "function") syncTaskPanel();
  const all = document.getElementById("allTasksLink"); if (all) all.hidden = !isAdmin();   // ‏#2781: היומן למנהל בלבד
  const count = $(".task-count"); if (count) count.textContent = String(rows.length);
  const summary = $(".task-summary"); if (summary) summary.textContent = overviewError || (rows.length ? rows.length + " העברות פעילות" : "אין העברות פעילות");
}
function editImageDescription(id) {
  const img = findImage(id); if (!img || !isAdmin()) return;
  sheet({title:"תיאור האימג'", fields:[{id:"description",label:"תיאור",type:"textarea",value:img.description}], onSubmit:async v => {
    await put("/images/"+encodeId(img.id), v); await loadImages(); openImageDetail(img.id);
  }});
}
function monitorMachine(mac) {
  const m=findMachine(mac), g=(GROUPS || []).find(g=>g.id===machineGroupId(m));
  if (!isAdmin() || !m || !["build","cloner"].includes(g?.role)) return;
  window.open("monitor.html?mac="+encodeId(m.mac)+"&name="+encodeId(machineName(m)),"imagesrv-monitor-"+m.mac);
}

/* #827: הדלקה דורשת הקלדת
   מילת האישור, כיבוי לא. ‏confirm חייב לתאום בדיוק את מה שהשרת דורש
   (imagesrv.monitor, #690).
   ‏#1227 (עיקרון 5): ההודעה נגזרת מה-`enabled` שחזר בתשובה, לא ממה
   שביקשנו — תשובה בלי `enabled` היא "לא אומת", לא הצלחה בשתיקה. */
function monitorToggle(enabling) {
  if (!isAdmin()) return;
  const send = async (extra) => {
    const result = await put("/monitor/settings", { enabled: enabling, ...extra });
    if (!("enabled" in result)) toast("לא אומת — התשובה לא כללה enabled");
    else if (result.enabled !== enabling)
      toast(`המוניטור לא ${enabling ? "הודלק" : "כובה"}: השרת מחזיר ${result.enabled ? "דלוק" : "כבוי"}`);
    else toast(enabling
      ? "המוניטור הודלק — תופס באתחול הבא של כל תחנה"
      : "המוניטור כובה — תופס באתחול הבא של כל תחנה");
    if (current === "ports") await loadPorts(); else await loadMonitor();
  };
  if (!enabling) {
    send({}).catch((error) => toast(error.message));
    return;
  }
  sheet({
    title: "להפעיל את המוניטור לתחנות?", sub: "",
    danger: true, submitLabel: "הפעל מוניטור",
    note: impactList([["w", "כל מחשב בנייה/שיכפול שיעלה מעכשיו יריץ שירות צפייה מרחוק (RFB, בלי סיסמה)"],
      ["ok", "תופס באתחול הבא של כל תחנה — לא במכונות שכבר רצות"]]) + offMeansNote(PORT_OFF_MEANS.monitor),
    onSubmit: () => send({ confirm: "imagesrv.monitor" }),
  });
}
/* ‏#954 גל 4: אין עוד מגירת סבב — "פרטים" מוביל ללשונית "כיתה" בדף ההפצה. */
function openRoundDetail() { selectPageById("deploy"); activateTab(classroomsOn() ? 1 : 0); }

const UI_ICON_PATHS = {
  up: '<path d="M12 16V4M7 9l5-5 5 5M5 20h14"/>',   // console-full.html n-up ("הורד גיבוי הגדרות")
  tools: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18v3h3l6.3-6.3a4 4 0 0 0 5.4-5.4l-2.4 2.4-2.1-.6-.6-2.1Z"/>',
  "server": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"6\" rx=\"1\"/><rect x=\"3\" y=\"14\" width=\"18\" height=\"6\" rx=\"1\"/><path d=\"M7 7h.01M7 17h.01M11 7h6M11 17h6\"/>",
  "home": "<path d=\"m3 11 9-8 9 8M5 9v12h5v-7h4v7h5V9\"/>",
  "image": "<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/><path d=\"m3 17 6-6 4 4 3-3 5 5\"/><circle cx=\"16\" cy=\"8\" r=\"1\"/>",
  "warn": "<path d=\"M12 4 2.8 20h18.4Z\"/><path d=\"M12 10v4.5M12 17.5h.01\"/>",
  "folder": "<path d=\"M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z\"/>",
  "group": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"1\"/><path d=\"M3 10h18M9 4v16M15 4v16\"/>",
  "build": "<path d=\"m14 5 5 5M3 21l8-8M9 3l12 12-6 6L3 9Z\"/>",
  "copy": "<rect x=\"8\" y=\"8\" width=\"13\" height=\"13\" rx=\"1\"/><path d=\"M16 8V3H3v13h5\"/>",
  "machine": "<rect x=\"3\" y=\"4\" width=\"18\" height=\"13\" rx=\"1\"/><path d=\"M8 21h8M12 17v4\"/>",
  "health": "<path d=\"M3 12h4l3-8 4 16 3-8h4\"/>",
  "network": "<path d=\"M12 7v6M5 17v-4h14v4\"/><rect x=\"9\" y=\"2\" width=\"6\" height=\"5\" rx=\"1\"/><rect x=\"2\" y=\"17\" width=\"6\" height=\"5\" rx=\"1\"/><rect x=\"16\" y=\"17\" width=\"6\" height=\"5\" rx=\"1\"/>",
  "deploy": "<path d=\"M4 6h15l-4-4M20 18H5l4 4M20 6v6M4 18v-6\"/>",
  "user": "<circle cx=\"12\" cy=\"7\" r=\"4\"/><path d=\"M4 21v-2a8 8 0 0 1 16 0v2\"/>",
  "list": "<path d=\"M8 5h13M8 12h13M8 19h13M3 5h.01M3 12h.01M3 19h.01\"/>",
  "settings": "<circle cx=\"12\" cy=\"12\" r=\"7\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/><path d=\"M12 2v3M12 19v3M2 12h3M19 12h3\"/>",
  "refresh": "<path d=\"M20 7a9 9 0 1 0 1 7M20 2v6h-6\"/>",
  "search": "<circle cx=\"10\" cy=\"10\" r=\"7\"/><path d=\"m15 15 6 6\"/>",
  "bell": "<path d=\"M4 17h16l-2-3V8a6 6 0 0 0-12 0v6ZM9 21h6\"/>",
  "close": "<path d=\"m6 6 12 12M18 6 6 18\"/>",
  "brain": '<path d="M12 5.5a3 3 0 0 0-5.2-1.6 3.2 3.2 0 0 0-2.6 4.7 3.3 3.3 0 0 0 .3 5.6 3.4 3.4 0 0 0 3.3 4.6 2.6 2.6 0 0 0 4.2.7Z"/><path d="M12 5.5a3 3 0 0 1 5.2-1.6 3.2 3.2 0 0 1 2.6 4.7 3.3 3.3 0 0 1-.3 5.6 3.4 3.4 0 0 1-3.3 4.6 2.6 2.6 0 0 1-4.2.7Z"/><path d="M12 5.5v14M8.6 9.2c1.2 0 2 .8 2 2M15.4 9.2c-1.2 0-2 .8-2 2M7.8 14.8c1 0 1.8-.6 2-1.5M16.2 14.8c-1 0-1.8-.6-2-1.5"/>',   /* ‏#3968: שאלות המוח */
  "help": "<circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M9 8a3 3 0 0 1 6 0c0 2-3 2-3 5M12 17h.01\"/>",
  "sun": "<circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1 1M18 18l1 1M5 19l1-1M18 6l1-1\"/>",
  "moon": "<path d=\"M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z\"/>",
  "storage": "<ellipse cx=\"12\" cy=\"5\" rx=\"8\" ry=\"3\"/><path d=\"M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3\"/>",
  "plus": "<path d=\"M12 5v14M5 12h14\"/>",
  "lock": "<rect x=\"5\" y=\"11\" width=\"14\" height=\"9\" rx=\"1.5\"/><path d=\"M8 11V8a4 4 0 0 1 8 0v3\"/>",
  /* apple-pending-4 · 3: אייקוני העץ — כל אחד ייחודי (בלי כפילויות), קו 1.6, ‏currentColor */
  "t-home": '<rect x="3" y="3" width="8" height="10" rx="1.5"/><rect x="13" y="3" width="8" height="6" rx="1.5"/><rect x="13" y="11" width="8" height="10" rx="1.5"/><rect x="3" y="15" width="8" height="6" rx="1.5"/>',
  "t-deploy": '<circle cx="12" cy="12" r="2"/><path d="M7.8 7.8a6 6 0 0 0 0 8.4M16.2 7.8a6 6 0 0 1 0 8.4M4.9 4.9a10 10 0 0 0 0 14.2M19.1 4.9a10 10 0 0 1 0 14.2"/>',
  "t-images": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',   /* נדב 17/09: אימג'ים = תיקייה */
  "t-subfolder": '<g stroke-width="1.2"><path d="M5.5 8.5a1.5 1.5 0 0 1 1.5-1.5h2.8l1.4 1.5h5.8a1.5 1.5 0 0 1 1.5 1.5v6.5a1.5 1.5 0 0 1-1.5 1.5H7a1.5 1.5 0 0 1-1.5-1.5Z"/></g>',   /* תיקיות משנה בעץ: וריאנט קטן ודק, שלא ייראה כמו צומת האימג'ים */
  "t-machines": '<rect x="6" y="3" width="12" height="18" rx="2"/><path d="M9 7h6M9 11h6M12 17h.01"/>',
  "t-disks": '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 14h.01M11 14h6"/>',   /* ‏#1857: דיסקים -- ייחודי (כמו הצומת ב-index.html) */
  "t-health": '<path d="M12 20.5S3.5 15.4 3.5 9.3A4.8 4.8 0 0 1 12 6.6a4.8 4.8 0 0 1 8.5 2.7c0 6.1-8.5 11.2-8.5 11.2Z"/><path d="M7 12h3l1.5-2.5 2 5 1.5-2.5h2"/>',
  "t-network": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3.2 3 3.2 15 0 18M12 3c-3.2 3-3.2 15 0 18"/>',
  "t-monitor": '<rect x="3" y="4" width="18" height="13" rx="1.5"/><path d="m10 8.5 5 2.5-5 2.5Z"/><path d="M8 21h8M12 17v4"/>',
  "t-drivers": '<rect x="7" y="7" width="10" height="10" rx="1.5"/><path d="M9 3v4M15 3v4M9 17v4M15 17v4M3 9h4M3 15h4M17 9h4M17 15h4"/>',
  "t-admin": '<path d="M12 3 4 6v6c0 4.5 3.4 8 8 9 4.6-1 8-4.5 8-9V6Z"/><path d="m9 12 2 2 4-4"/>',
  "t-nic": '<rect x="4" y="6" width="16" height="11" rx="1.5"/><path d="M8 17v3M16 17v3M8 10v3M12 10v3M16 10v3"/>',
  "t-ports": '<path d="M9 3v5M15 3v5M6 8h12v4a6 6 0 0 1-12 0Z"/><path d="M12 18v3"/>',
  "t-sliders": '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
  "t-me": '<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a8 8 0 0 1 16 0v1"/>',
  "t-key": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20v-1a6.5 6.5 0 0 1 13 0v1M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 5.5V20"/>',   // ‏#1300: console-full.html n-users (שני אנשים) — השם נשאר, הצורה כמו במוקאפ
  "t-log": '<path d="M6 3h9l4 4v14H6Z"/><path d="M14 3v5h5M9 13h7M9 17h5"/>',
  "t-infra": '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9Z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>',
  "t-empty": '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9M10 13h4"/>',   /* #3032: אייקון המצב הריק עם פעולה */
  "t-usb": '<rect x="7" y="10" width="10" height="11" rx="2"/><path d="M9.5 10V3.5h5V10M11 6.5h.01M13 6.5h.01"/>'   /* ‏#1920 (נדב 07/11, אפשרות א): מקל USB — מחבר וגוף */
};
function uiIcon(name) { return '<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true">'+(UI_ICON_PATHS[name] || UI_ICON_PATHS.list)+'</svg>'; }
