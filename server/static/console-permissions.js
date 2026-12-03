/* #2475 (פרוסה 2 של פיצול console.js, בלי שינוי התנהגות): דף ההרשאות — טבלת המשתמשים, מטריצת התפקידים וגיליונות המשתמש. נחתך כמות שהוא מ-console.js, בלי שינוי בשורה אחת.
   נטען **לפני** console.js (index.html): טבלת העמודים שם (`PAGES`) מחזיקה את `permissions` ואת `loadUsersData` כערכים בזמן הטעינה, ופונקציה מוצהרת בסקריפט מאוחר לא קיימת עדיין. הסמלים כאן עצמם נקראים רק בזמן ריצה. */

/* ---------- #954 גל 6: הרשאות ----------
   נבנה לפי docs/design/console-redesign/permissions.md: טבלת משתמשים אחת
   (‏/users) במקום שתיים, ומטריצת "מה כל תפקיד רואה" שנגזרת מהקוד — מה
   מחזיר 403 בשרת (‏auth.dependencies: current_user / admin_only, ו-round_operator
   / room_operator = admin+deploy). "כניסה אחרונה" אין ב-/users — לא מומצא.
   המנהל הפעיל האחרון: בלי "תפקיד/השבת/מחיקה" (השרת מסרב; users.py). */
let usersError = "";

/* שורה = אזור; [מנהל], [הפצה] כ-[cls, טקסט]; המקור = ה-Depends של ה-endpoint
   (server/*.py). ‏#1073 (הכרעת נדב 18/09): למשתמש הפצה אין כניסה לקונסולה —
   הכניסה מסרבת לו (deploy_no_console) וכל נתיב ניהול מחזיר לו 403. מה
   שמסומן "ממחשב הבנייה" פתוח לו רק שם — דרך allowlist הקיוסק (kiosk.py). */
const ROLE_MATRIX = [
  ["כניסה לקונסולה (ניהול וובי)", ["ok", "כן"], ["", "לא"], "POST /login — deploy → 403 deploy_no_console; כל /api/console/* — auth.console_only (#1073)"],
  ["אימג'ים, תיקיות, קבוצות — צפייה", ["ok", "כן"], ["ok", "ממחשב הבנייה"], "GET /images, /folders, /groups — allowlist הקיוסק; /overview, /net — קונסולה בלבד"],
  ["חדר המשכפלים: סבב, גל, WoL לחדר; שחזור לדיסק מחשב הבנייה", ["ok", "כן"], ["ok", "ממחשב הבנייה"], "POST /room, /room/start|wake|close — room_operator, allowlist הקיוסק; single_restore (#706/#1073)"],
  ["קליטה, העלאה, מחיקה ועריכה של אימג'ים ותיקיות", ["ok", "כן"], ["", "לא"], "POST /tasks/capture, /images/upload, /images/{id}/delete, PUT /images/{id}, /folders — admin_only"],
  ["מחשבים: צפייה, הוספה, עריכה, הסרה, WoL למחשב, ניקוי דיסק אדום", ["ok", "כן"], ["", "לא"], "GET/POST/PUT/DELETE /machines, /machines/{mac}/wake, /groups/{gid}/wake, /disk-failures — קונסולה בלבד"],
  ["מוניטור", ["ok", "כן"], ["", "לא"], "GET/PUT /monitor/settings, GET /monitor/machines — admin_only"],
  ["דרייברים: צפייה, ייבוא ומחיקה", ["ok", "כן"], ["", "לא"], "GET /drivers, POST /drivers/upload, /drivers/{name}/delete — קונסולה בלבד"],
  ["רשת, פורטים, DHCP, בריאות, עדכון", ["ok", "כן"], ["", "לא"], "/net/config, PUT /net/interfaces/{n}, /health, /update — admin_only"],
  ["הרשאות, הגדרות, יומן", ["ok", "כן"], ["", "לא"], "/users, /settings, /journal — admin_only"],
  ["שרתי משנה", ["ok", "כן"], ["", "לא"], "/storage-nodes… — require_standalone (admin_only)"],
];

function findUser(name) {
  try { name = decodeURIComponent(name); } catch (e) {}
  return (USERS || []).find((u) => u.username === name) || null;
}
function activeAdminCount() { return (USERS || []).filter((u) => u.role === "admin" && !u.disabled).length; }

/* ‏stage 3 (console-full.html P.users): עמודת MFA כפיל. המנהל שנוצר בהתקנה — "מקומי · ללא MFA" (בכוונה, דלת חירום);
   מנהל עם MFA — "פעיל"; מנהל בלי — "כבוי" (אזהרה); משתמש הפצה אינו נכנס לקונסולה, ולכן "—" ולא "כבוי". */
function userMfaPill(u) {
  if (u.is_builtin) return UI.pill("info", "מקומי · ללא MFA");
  if (u.mfa_enabled) return UI.pill("ok", "פעיל") + (u.mfa_required ? " " + UI.pill("", "דרוש") : "");
  if (u.role === "deploy") return u.mfa_required ? UI.pill("", "דרוש") : "—";
  // נדב 18/10: מסומן "דרוש" ועוד לא נרשם — יירשם בכניסה הבאה
  return u.mfa_required ? UI.pill("warn", "דרוש · יירשם בכניסה") : UI.pill("warn", "כבוי");
}
function userRowHtml(u) {
  const enc = encodeId(u.username), self = !!ME && u.username === ME.username;
  const lastAdmin = u.role === "admin" && !u.disabled && activeAdminCount() <= 1;
  // ‏⋯ אחד לשורה (UI.rowMenu): ההרסני (מחיקה — חלון אישור) בתחתית, באדום.
  // ‏#1268: אין הקלדת סיסמה בטבלה. למשתמש אחר רק "איפוס סיסמה…" (סיסמה זמנית
  // חד-פעמית, והוא בוחר חדשה בכניסה הבאה); לעצמך — "שנה סיסמה" ב"החשבון שלי".
  // ‏#1262: המנהל שנוצר בהתקנה הוא דלת החירום — השרת מסרב (409) למחיקה,
  // השבתה והורדה, ולכן התפריט מציע רק איפוס סיסמה וניתוק הפעלות.
  const items = [];
  const locked = lastAdmin || u.is_builtin;
  // ‏#1300: שמות הפעולות כמו MENUS.user של console-full.html.
  if (!self && !locked) items.push(["שנה תפקיד…", `userRoleSheet('${enc}')`]);
  if (!self) items.push(["איפוס סיסמה…", `userResetPassword('${enc}')`]);
  if (!self && !locked) items.push([u.disabled ? "הפעל משתמש" : "השבת משתמש…", `userDisable('${enc}', ${u.disabled ? "false" : "true"})`]);
  if (!self && !u.is_builtin) items.push([u.mfa_required ? "הסר את דרישת האימות הדו-שלבי…" : "דרוש אימות דו-שלבי…", `userMfaRequiredSheet('${enc}')`]);   // נדב 18/10
  if (!self && !u.is_builtin && u.mfa_enabled) items.push(["איפוס אימות דו-שלבי…", `userMfaDisable('${enc}')`]);
  if (!self) items.push(["נתק את כל ההפעלות…", `userRevokeSessions('${enc}')`]);
  if (!self && !locked) items.push(["מחק משתמש…", `userDeleteSheet('${enc}')`, "danger"]);
  if (self) items.push(["שנה סיסמה (החשבון שלי)", "openAccountPage()"]);   // ‏#1268: הסיסמה שלך — רק ב"החשבון שלי"
  const note = u.is_builtin ? "נוצר בהתקנה · לא ניתן למחיקה"
    : self ? "זה אתה" : lastAdmin ? "המנהל הפעיל האחרון — לא ניתן למחיקה, להורדה או להשבתה" : "";
  // ‏#1300 (console-full.html P.users): משתמש · תפקיד · נראה לאחרונה · MFA. "מושבת" — פיל ליד השם;
  // תאריך היצירה — ב-title של השם.
  return { attrs: `data-user="${esc(u.username)}"`, cells: [
    `<b class="uname" title="נוצר ${esc(fmtDate(u.created_at))}">${esc(u.username)}</b>${u.disabled ? " " + UI.pill("err", "מושבת") : ""}${note ? `<span class="sub">${esc(note)}</span>` : ""}`,
    esc(u.role === "admin" ? "מנהל" : "הפצה"),
    userLastLoginHtml(u),
    userMfaPill(u),
    items.length ? UI.rowMenu(u.username, items) : ""] };
}
/* ‏#1008: last_login_at/from מ-/users (הכניסה האחרונה שהנפיקה עוגייה). null =
   "לא נרשמה" — משתמש חדש, או שלא נכנס מאז העדכון — לא "מעולם" ולא תאריך. */
/* ‏#1300 (console-full.html P.users "נראה לאחרונה"): "‎10.44.0.7 · לפני 3 דק'" — הכתובת ואחריה מתי; הזמן המלא ב-title. */
function userLastLoginHtml(u) {
  if (!u.last_login_at) return `<span class="muted" title="אין כניסה רשומה בשרת (או שלא נכנס מאז העדכון)">לא נרשמה</span>`;
  const full = `${fmtDate(u.last_login_at)} ${fmtClock(u.last_login_at)}`;
  const recent = Date.now() - Date.parse(u.last_login_at) < 86400000;   // יום אחרון — "לפני N…"; מוקדם יותר — "dd/mm" (כמו המוקאפ)
  return `<span title="${esc(full)}">${u.last_login_from ? `<bdi dir="ltr">${esc(u.last_login_from)}</bdi> · ` : ""}${esc(recent ? ago(u.last_login_at) : fmtDate(u.last_login_at).slice(0, 5))}</span>`;
}

function permissions() {
  if (!USERS && !usersError) return pagePlaceholder();
  const list = USERS || [];
  const deployers = list.filter((u) => u.role === "deploy").length;
  const roleNames = [list.some((u) => u.role === "admin") ? "מנהל" : "", deployers ? "הפצה" : ""].filter(Boolean);
  const sub = USERS
    ? [list.length === 1 ? "משתמש אחד" : `${list.length} משתמשים`, roleNames.length ? `תפקידים: ${roleNames.join(", ")}` : ""].filter(Boolean).map(esc).join(" · ")
    : `‏/users לא נקרא: ${esc(usersError)}`;
  // ‏#2552: "סשנים" — מנהל בלבד, בשרת הראשי (sessions.js; בלעדיו — בלי הלשונית)
  const tabs = typeof sessionsAllowed === "function" && sessionsAllowed() ? ["משתמשים", "סשנים"] : [];
  const tab = tabs.length ? Math.min(currentTab, tabs.length - 1) : 0;
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "ניהול" }, { label: "משתמשים והרשאות" }],
    icon: "t-key", name: "משתמשים והרשאות", sub, pill: USERS ? "" : UI.pill("err", "לא נקרא"), tabs, tab,
    actions: (tab === 0 ? `<button class="btn primary" onclick="openNewUser()">${uiIcon("plus")} משתמש</button>` : "") + `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענון</button>` });
  if (tab === 1) return `<div class="page aligned">${header}<div class="body">${sessionsTab()}</div></div>`;
  const table = !USERS
    ? UI.note("err", `לא הצלחתי לקרוא את המשתמשים: ${esc(usersError)}`)
    : UI.datagrid({ cls: "kebab-col", opt: [2], columns: ["משתמש", "תפקיד", "נראה לאחרונה", "MFA", { html: `<span class="sr">פעולות</span>` }], rows: list.map(userRowHtml), empty: "אין משתמשים — השרת החזיר רשימה ריקה" });
  const usersCard = UI.card({ title: "משתמשים", cls: "c12", body: table, flush: !!USERS && list.length > 0 });
  // ‏#1300: כרטיס לכל תפקיד (כמו המוקאפ). המטריצה המפורטת לא ירדה — מקופלת ב"הרשאות מפורטות".
  const roleCard = (title, text) => UI.card({ title, cls: "c6", body: `<p class="cap">${esc(text)}</p>` });
  const roles = roleCard("מנהל", "גישה מלאה: אימג'ים, מחשבים, תשתית, משתמשים והגדרות.")
    + roleCard("הפצה", "תפקיד לתחנה ולתהליך הטכנאי. אין לו כניסה לקונסולה.");
  const matrix = UI.datagrid({ columns: ["", "מנהל", "הפצה"],
    rows: ROLE_MATRIX.map(([area, a, d, src]) => [`<span title="${esc(src)}">${esc(area)}</span>`, UI.status(a[0], a[1]), UI.status(d[0], d[1])]) })
    + `<div class="cap" style="padding:10px 14px">אין הרשאה שקטה: מה שאינו "כן" מחזיר 403 בשרת, לא רק מוסתר בממשק. למשתמש הפצה אין כניסה לקונסולה (#1073) — הוא עובד ממחשב הבנייה: שיכפול מאימג' בשרת, שיכפול ישיר מהדיסק, ושחזור לדיסק שלו. המנהל הפעיל האחרון אינו ניתן למחיקה או להורדה. ריחוף על אזור מציג את נתיבי ה-API שלו.</div>`;
  const matrixCard = `<details class="c12 card perm-more"><summary class="card-h"><span>הרשאות מפורטות <small>מה כל תפקיד רואה, לפי ההרשאה של כל פעולה</small></span></summary><div class="card-b flush">${matrix}</div></details>`;
  return `<div class="page aligned">${header}<div class="body">${usersCard}${roles}${matrixCard}</div></div>`;
}

/* ‏#1268: איפוס על ידי מנהל — POST /users/{u}/reset-password. אישור בלי הקלדת מילה, ואחריו חלון
   שמציג את הסיסמה הזמנית פעם אחת. תשובה בלי new_password היא כשל גלוי (עיקרון 5), לא חלון ריק. */
function userResetPassword(name) {
  const u = findUser(name); if (!u || !isAdmin() || (ME && u.username === ME.username)) return;
  sheet({ title: "לאפס את הסיסמה?", sub: u.username, danger: true, submitLabel: "איפוס סיסמה",
    note: impactList([["w", "תיווצר סיסמה זמנית חד-פעמית — היא תוצג לך פעם אחת, כדי שתמסור אותה למשתמש"],
      ["b", "בכניסה הבאה המשתמש יחויב לבחור סיסמה חדשה, והוא ינותק מכל הדפדפנים"]]),
    onSubmit: async () => {
      const r = await post(`/users/${encodeId(u.username)}/reset-password`);
      const pw = r && typeof r.new_password === "string" ? r.new_password : "";
      if (!pw) throw new Error("השרת לא החזיר סיסמה זמנית — לא ידוע אם הסיסמה אופסה");
      await loadUsersData();
      return () => userResetResult(u.username, pw);
    } });
}
function userResetResult(username, pw) {
  sheet({ title: "הסיסמה הזמנית", sub: username, submitLabel: "העתקה", cancelLabel: "סגירה", hint: "לא תוצג שוב",
    note: UI.note("info", "מסור אותה למשתמש — בכניסה הבאה הוא יבחר סיסמה חדשה.")
      + passwordFieldHtml({ id: "sf-onetime", label: "סיסמה זמנית", value: pw, readonly: true, autocomplete: "off" }),
    onSubmit: async () => {
      const clip = navigator.clipboard;
      if (!clip || !clip.writeText) throw new Error("ההעתקה אינה זמינה בדפדפן הזה — לחץ \"הצג\" והעתק ידנית");
      try { await clip.writeText(pw); } catch (e) { throw new Error("ההעתקה נכשלה — לחץ \"הצג\" והעתק ידנית"); }
      toast("הסיסמה הועתקה");
    } });
}
function userRoleSheet(name) {
  const u = findUser(name); if (!u || !isAdmin()) return;
  sheet({ title: "שינוי תפקיד", sub: u.username,
    note: UI.note("", "המשתמש יתנתק וייכנס מחדש כדי שההרשאות החדשות יחולו."),
    fields: [{ id: "role", label: "תפקיד", type: "radio", value: u.role,
      options: [{ value: "deploy", label: "הפצה", hint: "לתחנה ולכלי הטכנאי — בלי כניסה לקונסולה" }, { value: "admin", label: "מנהל", hint: "הכול" }] }],
    onSubmit: async (v) => { await put(`/users/${encodeId(u.username)}`, { role: v.role }); toast("התפקיד שונה — נרשם ביומן"); await loadUsersData(); } });
}
/* חסימה אינה מחיקה: הפיכה, ושורות היומן נשארות מצביעות על מישהו. */
function userDisable(name, disable) {
  const u = findUser(name); if (!u || !isAdmin()) return;
  confirmSheet(disable ? "להשבית את המשתמש?" : "להפעיל את המשתמש?", u.username,
    disable ? "השבתת משתמש" : "הפעלת משתמש",
    async () => { await put(`/users/${encodeId(u.username)}`, { disabled: !!disable }); toast(disable ? "המשתמש הושבת" : "המשתמש הופעל"); await loadUsersData(); },
    disable ? [["b", "המשתמש לא יוכל להיכנס"], ["w", "סשן פתוח שלו נסגר מיד"], ["ok", "אפשר להפעיל אותו שוב"]] : [["ok", `${esc(u.username)} יוכל להיכנס שוב`]], !!disable);   // ‏#1016: הפעלה אינה הרסנית
}
function userDeleteSheet(name) {
  const u = findUser(name); if (!u || !isAdmin()) return;
  sheet({ title: "למחוק את המשתמש?", sub: u.username,
    note: impactList([["b", "המשתמש יאבד גישה מיידית"], ["ok", "שורות היומן שלו נשארות"]]),
    danger: true, submitLabel: "מחיקת המשתמש",
    onSubmit: async () => { await del(`/users/${encodeId(u.username)}`); toast(`המשתמש ${u.username} נמחק`); await loadUsersData(); } });
}
/* נדב 18/10: "איפוס אימות דו-שלבי" — כפתור אדום, בלי הקלדת מילה (#1270). השרת מוחק את הסוד וקודי
   הגיבוי ומנתק את כל ההפעלות של המשתמש; בכניסה הבאה — רישום מחדש אם האימות חובה לו, אחרת סיסמה בלבד. */
function userMfaDisable(name) {
  const u = findUser(name); if (!u || !isAdmin()) return;
  confirmSheet("לאפס את האימות הדו-שלבי?", u.username,
    "איפוס אימות דו-שלבי",
    async () => { await post(`/users/${encodeId(u.username)}/mfa/disable`); toast("האימות הדו-שלבי אופס — נרשם ביומן"); await loadUsersData(); },
    [["b", "האפליקציה וקודי הגיבוי שלו יפסיקו לעבוד"], ["w", "כל ההפעלות שלו ינותקו מיד"],
     ["w", u.mfa_required ? "בכניסה הבאה יידרש לרשום אימות דו-שלבי מחדש (מסומן לו \"דרוש\")"
                          : "בכניסה הבאה ייכנס בסיסמה בלבד — אלא אם החיוב למנהלים דלוק בהגדרות"]], true);
}
/* נדב 18/10: "דרוש אימות דו-שלבי" למשתמש — מנהל כזה יירשם ל-MFA בכניסה הבאה גם כשהחיוב הכללי כבוי. */
function userMfaRequiredSheet(name) {
  const u = findUser(name); if (!u || !isAdmin()) return;
  sheet({ title: "אימות דו-שלבי", sub: u.username,
    fields: [{ id: "mfa_required", label: "דרוש אימות דו-שלבי", type: "checkbox", value: !!u.mfa_required,
      help: "מסומן: המשתמש חייב לרשום אימות דו-שלבי בכניסה, ולא יוכל לבטל אותו בעצמו. חל על מנהלים." }],
    onSubmit: async (v) => {
      await put(`/users/${encodeId(u.username)}`, { mfa_required: !!v.mfa_required });
      toast(v.mfa_required ? "אימות דו-שלבי נדרש — נרשם ביומן" : "הדרישה הוסרה — נרשם ביומן");
      await loadUsersData();
    } });
}
function userRevokeSessions(name) {
  const u = findUser(name); if (!u || !isAdmin()) return;
  confirmSheet("לנתק את כל ההפעלות?", u.username,
    "ניתוק ההפעלות",
    async () => { await post("/sessions/revoke", { username: u.username }); toast("ההפעלות נותקו"); await loadUsersData(); },
    [["b", "כל הסשנים והדפדפנים הזכורים של המשתמש יבוטלו מיד"]], true);
}
