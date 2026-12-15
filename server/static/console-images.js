"use strict";
/* --- פעולות --- */
/* ‏"פתח סבב עם אימג' זה" (מגירת אימג'): טופס הסבב בדף ההפצה נפתח עם האימג' כבר נבחר (מקור: הספרייה). */
/* ‏16/10 (נדב): "הפץ" על אימג' פותח את הסבב עם האימג' כבר בחלון — נשאר לבחור מגירות ולהתחיל.
   בודקים את החדר מחדש לפני (לא סומכים על מטמון); סבב פעיל = הודעה עם קישור אליו, בלי בחירה חדשה.
   "לא נקרא" ≠ "אין סבב": כשהחדר לא נקרא מוצגת שגיאה ולא חלון ריק. */
function roundBusyNote(idEnc) {
  const r = roomRound(), s = OVERVIEW && OVERVIEW.session;
  const what = r ? `${roomImageLabel(r)} (גל ${r.wave_number || 1})` : s ? esc(sessionImage(s)) : "";
  openModalContent("כבר יש סבב פעיל", UI.note("warn", `כבר יש סבב פעיל${what ? " — " + what : ""}. אי אפשר לפתוח סבב נוסף עד שהוא יסתיים או ייעצר.`) + `<p>${UI.link("עבור לסבב הפעיל", "closeModal();selectPageById('deploy')")}</p>`,
    "עבור לסבב", () => { closeModal(); selectPageById("deploy"); }, false, "", "mid");
}
async function startRoundWith(idEnc) {
  let id = idEnc; try { id = decodeURIComponent(idEnc); } catch (e) {}
  if (!roomOperator()) return;
  closeDrawer();
  try { const v = await api("/room"); ROOM = v && Array.isArray(v.machines) ? v : null; DEPLOY.roomErr = ROOM ? "" : "תשובה שאינה חדר"; }
  catch (e) { ROOM = null; DEPLOY.roomErr = e.message; }
  if (ROOM == null) { selectPageById("deploy"); toast("החדר לא נקרא — לא ניתן לפתוח סבב: " + DEPLOY.roomErr, 6000); return; }
  if (roomRound()) { roundBusyNote(); return; }
  DEPLOY.form.src = "library"; DEPLOY.form.image = id;
  selectPageById("deploy");
  openRoomRound();
}

function openRoundWithImage(idEnc) { return startRoundWith(idEnc); }
function deployImage(id) { return startRoundWith(id); }
/* #4454: חלון אחד לביטול קליטה (עם שם הקליטה והערת ה-PXE) — `cancelCaptureVerified`. */
function cancelCapture(taskId) { cancelCaptureVerified(encodeId(taskId)); }
function deleteFolder(name) {
  if (!isAdmin()) return;
  name = decodeURIComponent(name);
  confirmSheet("למחוק את התיקייה?", name, "מחק את התיקייה",
    async () => { await post(`/folders/${encodeId(name)}/delete`); IMAGES_FOLDER = null; await loadImages(); },
    [["b", "התיקייה הריקה תימחק"], ["ok", "אימג'ים אינם נמחקים לעולם מכאן"]], true);
}
async function scrubImage(id) {
  if (!isAdmin()) return;
  const img = findImage(id); if (!img) return;
  toast(`מאמת sha256 של "${img.name}"…`, 6000);
  try {
    const r = await post("/images/" + encodeId(img.id) + "/scrub");
    for (const one of r.images || []) IMG.scrub[one.id] = one;
    toast(r.intact ? "sha256 תקין." : scrubVerdict(r.images) || "sha256 לא תואם — האימג' פגום!", 6000);
    if (current === "images") renderCurrent();
    openImageDetail(img.id);
  } catch (e) { toast(e.message); }
}
/* #1215: כשהסיבה היחידה ש-intact הוא false היא מיקום לא זמין, אין אימג' פגום
   — יש אימג' שלא נבדק. ‏null = נמצא פגום באמת, וההודעה הרגילה חלה. */
function scrubVerdict(images) {
  const list = images || [];
  if (!list.length || list.some((i) => i.state !== "intact" && i.state !== "unavailable")) return null;
  return SCRUB_UNAVAILABLE + " — אימג' במיקום אחסון לא זמין לא אומת.";
}
async function scrubLibrary() {
  if (!isAdmin()) return;
  toast("מאמת את כל הספרייה…", 8000);
  try {
    const r = await post("/images/scrub");
    for (const one of r.images || []) IMG.scrub[one.id] = one;
    toast(r.intact ? "כל הספרייה תקינה." : scrubVerdict(r.images) || "נמצא אימג' פגום — ראו את הטבלה.", 6000);
    if (current === "images") renderCurrent();
  } catch (e) { toast(e.message); }
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
scrubLibrary = guarded("scrubLibrary", scrubLibrary);   // ‏#2840: לחיצה כפולה = בקשה אחת

function imageHistory(img) {
  const events = [];
  for (const t of CAPTURE_TASKS || []) {
    if (t.image_id !== img.id || t.state !== "done") continue;
    events.push({ ts: t.updated_at || t.created_at, cls: t.error ? "warn" : "ok",
      text: esc(`נקלט ממחשב הבנייה ${t.machine || t.mac || ""}${t.disk ? " · " + t.disk : ""}`) + (t.error ? ` — ${esc(t.error)}` : ""), who: "" });
  }
  const j = IMG.history[img.id];
  if (Array.isArray(j)) for (const r of j) events.push({ ts: r.ts, cls: journalCls(r), text: esc(r.label || r.event) + (r.text ? ` — ${esc(r.text)}` : ""), who: r.user });
  events.sort((a, b) => String(b.ts).localeCompare(String(a.ts)));
  return events.map((e) => ({ t: isToday(e.ts) ? fmtClock(e.ts) : fmtDate(e.ts), cls: e.cls, text: e.text, who: e.who }));
}
/* ‏#972: מה שהמגירה מציגה מהמניפסט הציבורי (GET /images/{id}). שדה חסר
   (מניפסט ישן) = "לא נרשם"; ‏null = "לא נמדד"/"לא נגזר" — לא ערך מומצא. */
function imageBootCa(m) {
  if (!("boot_ca" in m)) return `<span class="muted">לא נרשם (אימג' מלפני #85)</span>`;
  if (m.boot_ca == null) return `<span class="muted">לא נגזר</span>${m.boot_ca_error ? " — " + esc(m.boot_ca_error) : ""}`;
  return m.boot_ca.length ? esc(m.boot_ca.join(" · ")) : "המטענים נקראו — אין עליהם חתימה";
}
function imageManifestKv(m) {
  const known = (v) => v == null || v === "" ? `<span class="muted">לא נרשם</span>` : esc(v);
  return [
    ["נקלט על ידי", known(m.created_by)],
    ["טבלת מחיצות", `${known(m.scheme)} · סקטור ${m.sector_size == null ? known(null) : ltr(m.sector_size + " B")}`],
    ["רשויות אתחול", imageBootCa(m)],
    ["דחיסה", `${known(m.compression)} · partclone ${known(m.partclone_version)}`],
  ];
}
/* טבלת המחיצות מהמניפסט; עמודת sha256 מתוצאת scrub מהישיבה כשיש, אחרת הערך הצפוי. */
function imagePartitionsGrid(m, s) {
  const scrubbed = new Map(((s && s.files) || []).map((f) => [f.index, f]));
  const bytes = (n) => n == null ? `<span class="muted">לא נמדד</span>` : `<span title="${esc(n)} bytes">${ltr(fmtBytes(n))}</span>`;
  const rows = (m.partitions || []).map((p) => {
    const f = scrubbed.get(p.index);
    const sha = !p.file ? `<span class="muted">לא נשמר (${esc(p.fs || "—")})</span>`
      : f ? UI.status(f.state === "ok" ? "ok" : "err", f.state === "ok" ? "תקין" : f.state)
      : `<span class="mono" title="${esc(p.sha256 || "")}">${esc(String(p.sha256 || "—").slice(0, 12))}…</span>`;
    return [esc(p.index), esc(p.role || "—"), esc(p.fs || "—"), bytes(p.size_bytes), bytes(p.used_bytes),
      p.shrunk_from_bytes == null ? `<span class="muted">—</span>` : bytes(p.shrunk_from_bytes), sha];
  });
  return UI.datagrid({ columns: ["#", "תפקיד", "מערכת קבצים", "גודל", "בשימוש", "כווץ מ-", "sha256"], rows, empty: "אין מחיצות במניפסט" });
}
/* ‏#1300: ראש המגירה (console-full.html W.imgDrawer) — תגיות מצב: sha256 (אותה הכרעה כמו
   imgVerify — scrub מהישיבה, אחריו השמור, אחרת "אומת בכניסה") ו"בשימוש" מ-/overview. */
function imageChips(img, s, use) {
  const saved = img.last_scrub;
  const sha = s ? (s.state === "intact" ? ["", "sha256 אומת"] : s.state === "unavailable" ? ["w", "sha256 לא נבדק"] : ["d", "sha256 לא תואם"])
    : saved && saved.state !== "intact" ? ["d", "sha256 לא תואם"] : ["", "sha256 אומת"];
  return `<span class="n-meta"><span class="n-chip ${sha[0]}">${esc(sha[1])}</span><span class="n-chip n">${esc(use.length ? "בשימוש: " + use.join(" · ") : "לא בסבב פעיל")}</span>${imageFormatProblem(img) ? `<span class="n-chip ${imageFormatTag(img)[1]}" title="${esc(imageFormatReason(img))}">${esc(imageFormatTag(img)[2])}</span>` : ""}${imageHibernated(img) ? `<span class="n-chip w" title="${esc(HIB_TIP)}">${esc(HIB_TAG)}</span>` : ""}${imageBitLocker(img) ? `<span class="n-chip w" title="${esc(BL_NOTE)}">${esc(BL_TAG)}</span>` : ""}${imageNtfsInconsistent(img) ? `<span class="n-chip w" title="${esc(NI_NOTE)}">${esc(NI_TAG)}</span>` : ""}</span>`;
}
/* --- מגירת אימג' (#1300, console-full.html W.imgDrawer): ראש — שם, משנה קצרה ותגיות; לשוניות
   עם מונים; "סקירה" = פרטים (~5 שורות + "כונן מינימלי") והודעת sha256 בתחתית; "מחיצות" =
   הנתונים הטכניים מהמניפסט + טבלת המחיצות; "היסטוריה" = מי קלט, סבבים ב-30 יום, ויומן. --- */
/* ‏#1682 (מוקאפ 18, נדב 01/12): מתג "תקן אתחול לינוקס לכל סוגי הדיסקים" בלשונית הסקירה של אימג' לינוקס. כבוי = ההתנהגות של
   היום (אזהרה כתומה בלבד, הדיסק לא משתנה); דלוק = ה-initramfs נבנה מחדש בתוך האימג' ונבדק בקריאה חוזרת. הערך נשמר במניפסט
   (`fix_linux_boot`, ‏PUT /images/{id}); מתג הוא שורה, לא פעולה הרסנית, ולכן אין חלון אישור. */
function imageLinuxBootHtml(img, admin) {
  if (img.os !== "linux") return "";
  const idEnc = encodeId(img.id), on = img.fix_linux_boot === true;
  return `<div class="mgrp"><div class="grp">אתחול לינוקס</div>`
    + `<label class="msw" id="img-lxfix"><input type="checkbox" role="switch" aria-label="תקן אתחול לינוקס לכל סוגי הדיסקים"${on ? " checked" : ""}${admin ? "" : " disabled"} onchange="setLinuxBootFix('${idEnc}',this)"><span class="track"></span><span>תקן אתחול לינוקס לכל סוגי הדיסקים</span></label>`
    + `<div class="cap">כבוי: אם בדיקת האימג' מצאה שה-initramfs בנוי לחומרה אחת בלבד, תוצג רק אזהרה כתומה והדיסק לא משתנה. דלוק: בכל שיכפול ה-initramfs נבנה מחדש בתוך האימג', והתוצאה נבדקת בקריאה חוזרת. בלי המתג, הסבב לא נוגע בדיסק מעבר לשיכפול.</div>`
    + UI.note("warn", "דלוק: הסבב יארך כ-40 שניות יותר לכל דיסק לינוקס.") + `</div>`;
}
async function setLinuxBootFix(id, box) {
  const img = findImage(id); if (!img || !isAdmin()) return;
  box.disabled = true;
  try {
    await put("/images/" + encodeId(img.id), { fix_linux_boot: box.checked });
    toast(box.checked ? "ההגדרה נשמרה: דלוק" : "ההגדרה נשמרה: כבוי", 3500);   // לא "יתוקן": צד הסוכן עוד לא קורא את השדה (interfaces.md, fix_linux_boot)
  } catch (e) {
    box.checked = !box.checked; box.disabled = false;   // לא נשמר: המתג חוזר למה שהיה, ולא נשאר מציג הצלחה
    toast("לא נשמר: " + e.message, 6000); return;
  }
  await loadImages(); openImageDetail(img.id);
}
function imageDrawerHtml(img) {
  const admin = isAdmin(), idEnc = encodeId(img.id);
  const use = imgUsage(img.id);
  const s = IMG.scrub[img.id];
  // ‏console-full.html S148: פס פעולות קבוע — "פתח סבב עם אימג' זה" (ראשי), "שינוי שם", ו"מחיקה…" (אדום, מופרד). הורדה והעברה — קישורים בגוף.
  const actions = `<div class="acts" style="display:flex;gap:8px;flex-wrap:wrap">${roomOperator() ? (imageFormatProblem(img) ? `<button class="btn primary" disabled title="${esc(imageFormatReason(img))}">פתח סבב עם אימג' זה</button>` : `<button class="btn primary" onclick="openRoundWithImage('${idEnc}')">פתח סבב עם אימג' זה</button>`) : ""}${admin ? `<button class="btn" onclick="renameImage('${idEnc}')">שנה שם</button>` : ""}</div>`;
  const saved = img.last_scrub, again = admin ? ` ${UI.link("הרץ עכשיו", `scrubImage('${idEnc}')`)}` : "";
  const when = (ts) => ltr(`${fmtDate(ts)} ${fmtClock(ts)}`);
  const verify = s
    ? (s.state === "intact" ? UI.note("ok", "sha256 של כל קובץ מחיצה תואם למניפסט — אומת עכשיו.")
      : s.state === "unavailable" ? UI.note("warn", SCRUB_UNAVAILABLE + ".")
      : UI.note("err", "sha256 לא תואם: " + esc((s.files || []).filter((f) => f.state !== "ok").map((f) => `${f.file} (${f.state})`).join(", ")) + " — האימג' פגום, אין להפיץ אותו."))
    : saved
      ? (saved.state === "intact" ? UI.note("ok", `sha256 של כל קובץ מחיצה תואם למניפסט — אימות חוזר אחרון ${when(saved.ts)}.${again}`)
        : UI.note("err", `האימות החוזר האחרון (${when(saved.ts)}) מצא sha256 לא תואם — האימג' פגום, אין להפיץ אותו.${again}`))
      : UI.note("ok", `sha256 של כל מחיצה אומת בכניסה לספרייה · אימות חוזר לא הורץ מאז.${admin ? ` אימות חוזר: ${UI.link("הרץ עכשיו", `scrubImage('${idEnc}')`)}` : ""}`);
  const m = IMG.manifest[img.id], mOk = !!m && !m.error;
  // ‏"מ-<מחשב>" רק כשמשימת הקליטה של האימג' ידועה (/tasks) — לא ניחוש.
  const task = (CAPTURE_TASKS || []).find((t) => t.image_id === img.id && t.state === "done");
  const from = task && (task.machine || task.mac) ? ` מ-${esc(task.machine || task.mac)}` : "";
  const sub = `${esc(imageOsLabel(img.os))} · ${ltr(fmtBytes(img.total_compressed_bytes))} · ${imgUpdatedWord(img)} ${ltr(fmtDate(img.updated || img.created))}${from}`;
  const kv = UI.kv([
    ["תיאור", esc(img.description || "—") + (admin ? ` ${UI.link("ערוך", `editImageDescription('${idEnc}')`)}` : "")],
    ["תיקייה", esc(img.folder || "ללא תיקייה") + (admin ? ` ${UI.link("העבר", `moveImage('${idEnc}')`)}` : "")],
    ["מזהה", `<span class="mono">${esc(img.id)}</span>`],
    ["דיסק מקור", img.source_disk_bytes == null ? `<span class="muted">לא ידוע</span>` : ltr(marketedDiskSize(img.source_disk_bytes))],   /* ‏#1016: בלי "family N" — מונח פנימי */
    ["כונן מינימלי", imgFits(img, true)],
    ["גודל בשרת", `${ltr(fmtBytes(img.total_compressed_bytes))} דחוס <a href="/api/console/images/${idEnc}/download">הורד</a>`],
    imageHibSourceRow(img),   // ‏#2053
    imageBitLockerRow(img),   // ‏#1840
    imageNtfsRow(img),   // ‏#2972
  ].filter(Boolean));
  const tech = UI.kv([
    ["בשימוש במקור", img.used_bytes == null ? `<span class="muted">לא ידוע</span>` : ltr(fmtBytes(img.used_bytes))],
    ...(mOk ? imageManifestKv(m).filter(([k]) => k !== "נקלט על ידי") : []),
  ]);
  // עד שהמניפסט נקרא (או כשלא נקרא) — תוצאת scrub מהישיבה, אם יש, לפי קובץ.
  const scrubGrid = s && (s.files || []).length
    ? UI.datagrid({ columns: ["#", "קובץ", "sha256"], rows: s.files.map((f) => [esc(f.index), `<span class="mono">${esc(f.file)}</span>`, UI.status(f.state === "ok" ? "ok" : "err", f.state === "ok" ? "תקין" : f.state)]) })
    : "";
  const parts = mOk ? imagePartitionsGrid(m, s)
    : (m ? UI.note("warn", "המניפסט לא נקרא: " + esc(m.error)) : UI.note("", "טוען את טבלת המחיצות…")) + scrubGrid;
  const hist = imageHistory(img);
  const jErr = IMG.history[img.id] && IMG.history[img.id].error;
  const history = hist.length ? UI.timeline(hist)
    : jErr ? UI.note("warn", "היומן לא נקרא: " + esc(jErr))
    : `<div class="muted">${admin ? "אין אירועים ביומן לאימג' הזה (20 האחרונים)." : "היסטוריית היומן זמינה למנהל בלבד."}</div>`;
  const who = UI.kv([
    ...(mOk ? imageManifestKv(m).filter(([k]) => k === "נקלט על ידי") : []),
    ["סבבים", imgRounds(img)],
  ]);
  const foot = admin
    ? `<div style="border-top:1px solid var(--hair);padding-top:12px;display:flex;gap:8px;flex-wrap:wrap"><button class="btn sm danger" onclick="deleteImage('${idEnc}')">מחק…</button></div>`
    : "";
  // ‏data-cnt — המונה שבלשונית (drawerEnhance). מחיצות: מה-/images; היסטוריה: מה שנקרא עד עכשיו.
  return `<div class="page drw"><div class="obj-sub">${sub}${imageChips(img, s, use)}</div>${imageFormatAlert(img)}${actions}<div><div class="sec">פרטים</div>${kv}</div>${verify}${imageLinuxBootHtml(img, admin)}`
    + `<div><div class="sec" data-cnt="${esc(img.partitions ?? "")}">מחיצות</div>${tech}${parts}</div>`
    + `<div><div class="sec" data-cnt="${hist.length || ""}">היסטוריה</div>${who}${history}</div>`
    + (typeof vmuDrawerHtml === "function" ? vmuDrawerHtml(img) : "")   // ‏#1334: עדכון ב-VM + גרסאות
    + `${foot}</div>`;
}
function openImageDetail(id) {
  const img = findImage(id);
  if (!img) { toast("אימג' לא נמצא"); return; }
  openDrawer(img.name, imageDrawerHtml(img));
  const gen = drawerGeneration;
  const versions = () => { if (isAdmin() && typeof vmuLoadVersions === "function") vmuLoadVersions(img.id); };   // ‏#1334
  versions();
  const redraw = () => { if (gen === drawerGeneration) { setDrawerBody(imageDrawerHtml(img)); versions(); } };
  // ‏#972: המניפסט נקרא בכל פתיחה (לכל משתמש) — הקודם מוצג עד שהחדש מגיע.
  api("/images/" + encodeId(img.id))
    .then((m) => { IMG.manifest[img.id] = m; })
    .catch((e) => { IMG.manifest[img.id] = { error: e.message }; })
    .then(redraw);
  if (!isAdmin() || IMG.history[img.id]) return;
  api("/journal?q=" + encodeURIComponent(img.name) + "&limit=20")
    .then((rows) => { IMG.history[img.id] = rows; })
    .catch((e) => { IMG.history[img.id] = { error: e.message }; })
    .then(redraw);
}

function renameImage(id) {
  if (!isAdmin()) return;
  const img = findImage(id);
  if (!img) return;
  openModalContent(
    "שינוי שם",
    `<div class="form"><div class="field full"><label>השם החדש</label><input id="renameInput" autocomplete="off"></div></div>`,
    "שמור",
    () => applyRename(img.id)
  );
  const input = document.getElementById("renameInput");
  if (input) { input.value = img.name; input.focus(); }
}

async function applyRename(id) {
  const input = document.getElementById("renameInput");
  const name = input ? input.value : "";
  if (!name) { toast("שם לא יכול להיות ריק"); return; }
  try {
    await put("/images/" + encodeId(id), { name });
    closeModal();
    toast("נשמר.", 2600, "ok");
    await loadImages();
    openImageDetail(id);
  } catch (e) {
    toast(e.message);
  }
}

function moveImage(id) {
  if (!isAdmin()) return;
  const img = findImage(id);
  if (!img) return;
  const options = [`<option value="">ללא תיקייה</option>`]
    .concat((FOLDERS || []).map((f) => `<option value="${esc(f.name)}">${esc(f.name)}</option>`))
    .join("");
  openModalContent(
    "העברה לתיקייה",
    `<div class="form"><div class="field full"><label>תיקייה</label><select id="moveFolder">${options}</select></div></div>`,
    "העבר",
    () => applyMove(img.id)
  );
  const sel = document.getElementById("moveFolder");
  if (sel) sel.value = img.folder || "";
}

async function applyMove(id) {
  const sel = document.getElementById("moveFolder");
  const folder = sel ? sel.value : "";
  try {
    await put("/images/" + encodeId(id), { folder });
    closeModal();
    toast("נשמר.", 2600, "ok");
    await loadImages();
    openImageDetail(id);
  } catch (e) {
    toast(e.message);
  }
}

function deleteImage(id) {
  if (!isAdmin()) return;
  const img = findImage(id);
  if (!img) return;
  const size = img.total_compressed_bytes ? fmtBytes(img.total_compressed_bytes) : "";
  const use = OVERVIEW ? imgUsage(img.id) : null;   // ‏null = /overview לא נקרא: לא ידוע, לא "פנוי"
  sheet({
    title: "למחוק את האימג'?", danger: true, submitLabel: "מחק",
    sub: img.name + (size ? ` · ${size}` : ""),
    note: impactList([["b", size ? `${ltr(size)} יימחקו מהספרייה` : "האימג' וכל קבציו יימחקו מהספרייה"],
      use === null ? ["w", "לא נבדק אם האימג' בשימוש בסבב פעיל"]
        : use.length ? ["w", `האימג' בשימוש עכשיו: ${esc(use.join(" · "))}`] : ["ok", "לא בשימוש בסבב פעיל — אפשר למחוק בבטחה"],
      ["b", "הפעולה אינה הפיכה. מחשבים שכבר שוחזרו לא יושפעו."],
      ["ok", "יישמר סיכום בלשונית 'נמחקו': שם, גודל, יחס דחיסה ותאריך מחיקה"]]),
    onSubmit: async () => {
      await post("/images/" + encodeId(img.id) + "/delete", { confirm_name: img.name });
      closeDrawer();
      toast("האימג׳ נמחק", 2600, "ok");
      loadImages();
    },
  });
}

function openImageIngest() {
  if (!(ME && ME.role === "admin")) { toast("אין הרשאה"); return; }
  sheet({ title: "העלאת קובץ tar", sub: "אימג׳ שנוצר במקום אחר", submitLabel: "העלה", size: "mid",
    note: `<div class="form"><div class="field full">${dropzoneHtml({ id: "imageFile", accept: ".tar,application/x-tar", aria: "בחירת קובץ tar של אימג'" })}</div><div class="field full"><div class="form-note">הקובץ יועלה ויאומת מול קובץ התיאור של האימג׳. אימג׳ פגום לא ייכנס לספרייה.</div></div><div id="imageUploadProgress"></div></div>`,
    onSubmit: startImageUpload });
}

function startImageUpload() {
  const input = document.getElementById("imageFile");
  const file = input && input.files && input.files[0];
  if (!file) { toast("בחר קובץ לפני העלאה"); return; }
  return uploadImage(file);
}

function uploadImage(file) {
  if (secondaryReadOnly()) { toast(SECONDARY_READ_ONLY); return; }   // ‏#1179: XHR עוקף את api()
  const progress = document.getElementById("imageUploadProgress");
  const body = document.getElementById("modalBody");
  const ok = document.getElementById("modalOk") || document.getElementById("sf-submit");
  if (ok) ok.disabled = true;
  const draw = (pct, text) => {
    const html = `<div><div class="list-row"><div class="list-main"><strong>${esc(file.name)}</strong><small>${esc(text)}</small></div><div class="list-side">${pct}%</div></div><div class="progress" style="margin-top:8px"><i style="width:${pct}%"></i></div></div>`;
    if (progress) progress.innerHTML = html;
    if (body && body !== progress) body.innerHTML = html;
  };
  draw(0, "מתחיל…");

  return new Promise((resolve, reject) => { const request = new XMLHttpRequest();
  request.open("POST", "/api/console/images/upload");
  request.setRequestHeader("Content-Type", "application/x-tar");
  request.upload.onprogress = (e) => {
    if (!e.lengthComputable) return;
    const pct = Math.round((100 * e.loaded) / e.total);
    draw(pct, `${pct}% · ${fmtBytes(e.loaded)} מתוך ${fmtBytes(e.total)}`);
  };
  request.onload = () => {
    if (request.status === 200) {
      let name = file.name;
      try { name = JSON.parse(request.responseText).name || name; } catch (e) {}
      toast(`"${name}" נוסף לספרייה.`);
      loadImages();
      resolve();
    } else {
      let message = "שגיאה " + request.status;
      try { message = JSON.parse(request.responseText).detail || message; } catch (e) {}
      if (ok) ok.disabled = false;
      reject(new Error("ההעלאה נכשלה: " + message));
    }
  };
  request.onerror = () => {
    if (ok) ok.disabled = false;
    reject(new Error("ההעלאה נכשלה — החיבור נותק."));
  };
  request.send(file); });
}

async function startRound() {
  if (!ME || !["admin", "deploy"].includes(ME.role)) return;
  const session = OVERVIEW && OVERVIEW.session;
  if (!session || !session.id) return;
  try {
    await post("/sessions/" + encodeId(session.id) + "/start");
    toast("הסבב התחיל");
    refreshStatus();
  } catch (e) {
    toast(e.message);
  }
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
startRound = guarded("startRound", startRound);   // ‏#2840: לחיצה כפולה = בקשה אחת

async function reopenRound() {
  if (!ME || !["admin", "deploy"].includes(ME.role)) return;
  const s = OVERVIEW && OVERVIEW.session;
  if (!s || s.state !== "failed") return;
  const body = { group_id: s.group_id, image_id: s.image_id, prefix: s.prefix,
    expected_clients: s.expected_clients, expand_partition: s.expand_partition };
  if (Array.isArray(s.roster)) body.macs = s.roster;
  try {
    await post("/sessions", body);
    toast("הסבב נפתח מחדש");
    refreshStatus();
  } catch (e) { toast("הסבב לא נפתח מחדש: " + e.message, 6000); }
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
reopenRound = guarded("reopenRound", reopenRound);   // ‏#2840: לחיצה כפולה = בקשה אחת

function stopRound() {
  if (!ME || !["admin", "deploy"].includes(ME.role)) return;
  const session = OVERVIEW && OVERVIEW.session;
  if (!session || !session.id) return;
  const sessionId = session.id;
  const name = sessionImage(session);
  sheet({
    title: "לעצור את הסבב?", danger: true, submitLabel: "עצור סבב",
    sub: `הסבב על "${name}" ייעצר`,
    note: impactList([["b", "השידור ייפסק"], ["w", "לא תתאפשר הצטרפות חדשה"]]),
    onSubmit: async () => {
      await post("/sessions/" + encodeId(sessionId) + "/close", { confirm_name: name });
      toast("הסבב נעצר");
      refreshStatus();
    },
  });
}

/* ---------- #954 גל 3: מחשבים — מגירת מחשב, כיתה כאובייקט ----------
   הטבלה עצמה (נדב 18/10): לפי console-full.html P.machines — שטוחה, לא מקובצת (ראו למטה).
   המגירה והכיתה לפי docs/design/console-redesign (machine-drawer.md, class.md).
   מקורות: /machines, /groups, /net (join לפי MAC: IP, נראה לאחרונה, שלב אתחול),
   /disk-failures, /shrink-records, /monitor/machines ("מחובר" — בנייה/שיכפול
   בלבד, נקבע בשרת), /overview.session (סבב פעיל לכיתה). מה שאין לו API —
   "מחובר עכשיו" לתחנת כיתה, WoL למחשב יחיד, אתחול מרחוק, עריכת MAC, קידומת
   קבועה לכיתה, היסטוריית סבבים — מוצג כ"דורש API", לא מומצא (Issue מרוכז).
   עיקרון 5: `disks` null/[]/רשימה הם שלושה מצבים; "לא נקרא" ≠ ריק; "לא נבדק"
   לעולם לא ירוק. "דיסק 1/2/3 · SATA 0/1/2" — לעולם לא sd*. */
let NET = null, NET_ERR = "";            // ‏/net — null = לא נקרא (≠ רשימה ריקה)
let MONITOR_ROWS = null;                 // ‏/monitor/machines — online מהשרת; null = לא נקרא
let MACHINES_CLASS = null;               // הקבוצה הפתוחה כאובייקט (כיתה) — id
const MCH = { q: "", role: "", sel: new Set(), history: {}, amTab: 0 };
const ROLE_HE = { classroom: "תחנת כיתה", build: "מחשב בנייה", cloner: "מחשב שיכפול", unknown: "ללא קבוצה" };
const ROLE_GROUP_HE = { classroom: "כיתות", build: "מחשבי בנייה", cloner: "מחשבי שיכפול" };
const ROLE_ORDER = { build: 0, cloner: 1, classroom: 2 };

function machineGroup(m) { const id = machineGroupId(m); return (GROUPS || []).find((g) => g.id === id) || null; }
function machineRole(m) { const g = machineGroup(m); return g ? g.role : "unknown"; }
function netFor(mac) { return (NET || []).find((d) => d.mac === mac) || null; }
function monitorRow(mac) { return (MONITOR_ROWS || []).find((r) => r.mac === mac) || null; }
function seenAgo(iso) { return iso ? ago(iso) : "מעולם לא"; }
function groupSession(gid) { const s = OVERVIEW && OVERVIEW.session; return s && gid && s.group_id === gid ? s : null; }
function sessionMember(m) { const s = groupSession(machineGroupId(m)); return s ? (s.members || []).find((x) => x.mac === m.mac) || null : null; }
function machineGroupsInOrder() {
  return (GROUPS || []).slice()
    .filter((g) => classroomsOn() || g.role !== "classroom")
    .sort((a, b) => (ROLE_ORDER[a.role] ?? 9) - (ROLE_ORDER[b.role] ?? 9));
}
/* #2901: a DMI field is text a person can read, or nothing. The VMware firmware reports the string "None" for an empty field;
   the server stopped storing it (inventory.well_formed), but an inventory stored before that still has it -- and
   `product_version || product_name` took "None" over a real product name. */
function dmiReal(v) { return v && String(v).trim().toLowerCase() !== "none" ? v : ""; }
function dmiModel(dmi) { return [dmiReal(dmi.sys_vendor), dmiReal(dmi.product_version) || dmiReal(dmi.product_name)].filter(Boolean).join(" "); }
function machineModel(m) {
  const dmi = m.inventory && m.inventory.dmi;
  return dmi ? dmiModel(dmi) : "";
}
function machineSub(m) {
  const parts = [machineModel(m)];
  const tpm = m.inventory && m.inventory.tpm;
  if (tpm && tpm.present) parts.push(`TPM ${tpm.version || ""}`.trim());
  if (["cloner", "build"].includes(machineRole(m)) && (m.drawer_count != null || Array.isArray(m.drawer_slots))) { const n = drawerSlots(m).length; parts.push(n === 1 ? "חריץ אחד" : `${n} חריצים`); }   // #1485
  if (machineRole(m) === "cloner" && m.nic_speed) parts.push(`כרטיס רשת: ${nicSpeedText(m.nic_speed)}`);
  return parts.filter(Boolean).join(" · ");
}
/* הכרעת נדב 15/10: מהירות כרטיס ההפצה של מכונה (/machines.nic_speed) — ידנית / מדווחת / הנחה.
   הנחה נאמרת כהנחה, לעולם לא כמדידה. */
const NIC_SPEED_SOURCE = { manual: "הוגדר ידנית", reported: "מדווח" };
function nicSpeedText(n) {
  if (!n || typeof n.speed_mbps !== "number") return "לא ידוע";
  if (n.source === "assumed") return `לא ידוע — הונח ${linkSpeedText(n.speed_mbps)}`;
  return `${linkSpeedText(n.speed_mbps)} (${NIC_SPEED_SOURCE[n.source] || n.source})`;
}
/* ‏#2847: מהירות הקישור שנמדדה (/machines.nic_link_mbps) — לא הידנית ולא ההנחה. פחות מ-1000 = כתום:
   הכרטיס עצמו אינו מדווח מה המקסימום שלו, ולכן הסף הוא Gb/s אחד. ‏null = לא נמדד — לא מציגים כלום. */
const NIC_FULL_MBPS = 1000;
function nicLinkMbps(m) { const v = m && m.nic_link_mbps; return typeof v === "number" && v > 0 ? v : null; }
function nicLinkSlow(m) { const v = nicLinkMbps(m); return v != null && v < NIC_FULL_MBPS; }
function nicLinkWarn(m) { return `קישור ${linkSpeedText(nicLinkMbps(m))} — כבל או פורט בסוויץ'`; }
function nicLinkMeta(m) {
  const v = nicLinkMbps(m);
  return v == null ? "" : nicLinkSlow(m) ? UI.pill("warn", `קישור ${linkSpeedText(v)}`) : esc(`קישור ${linkSpeedText(v)}`);
}
function nicLinkNote(m) { return nicLinkSlow(m) ? UI.note("warn", esc(nicLinkWarn(m))) : ""; }
function nicLinkStatus(m) {
  const v = nicLinkMbps(m);
  if (v == null) return `<span class="muted">לא נמדד</span>`;
  return UI.status(nicLinkSlow(m) ? "warn" : "ok", nicLinkSlow(m) ? nicLinkWarn(m) : linkSpeedText(v));
}
/* ‏#3776: סוג האפיק של כרטיס ההפצה (/machines.nic_bus) — עובדה שהמחשב דיווח, בלי באנר ובלי החלטה (ההחלטה היא של המוח, בצל).
   לא דווח או לא נקרא = "לא נקרא", ולעולם לא "תקין". PCI רגיל = כתום. PCIe מוצג כמו שדווח, גם כשהקישור מתחת למקסימום (חיסכון בחשמל). */
function nicBusStatus(m) {
  const b = m && m.nic_bus;
  if (!b || typeof b !== "object" || (b.bus !== "pci" && b.bus !== "pcie")) return `<span class="muted">לא נקרא</span>`;
  if (b.bus === "pci") return UI.status("warn", "PCI רגיל (אפיק ישן)");
  const num = (v) => (typeof v === "number" && v > 0 ? v : null);
  const [cs, cw, ms, mw] = [b.current_link_speed, b.current_link_width, b.max_link_speed, b.max_link_width].map(num);
  const now = cs != null && cw != null ? `PCIe ${cs}GT/s ×${cw}` : "PCIe";
  return UI.status("ok", ms != null && mw != null && (cs !== ms || cw !== mw) ? `${now} (מקסימום ${ms}GT/s ×${mw})` : now);
}
function fmtEta(sec) { return sec < 90 ? `~${Math.round(sec)} שנ'` : sec < 5400 ? `~${Math.round(sec / 60)} דק'` : `~${(sec / 3600).toFixed(1)} שעות`; }
/* פתיחת סבב: מכונות מסומנות על קישור איטי + זמן משוער = גודל האימג' (הדחוס, מה שמשודר) / הקצב — הגל נתקע על האיטית. */
function roomLinkNote(img, kids) {
  const brain = new Set(((DEPLOY.linkWarn || {}).machines || []).map((x) => x.mac));   // ‏#3665: מה שהמוח כבר אמר בראש הגריד -- לא פעמיים
  const slow = [...new Set(roomSelected(kids).map((x) => x.m.mac))].filter((mac) => !brain.has(mac)).map(findMachine).filter((m) => m && nicLinkSlow(m));
  if (!slow.length) return "";
  const low = Math.min(...slow.map(nicLinkMbps)), bytes = img && Number(img.total_compressed_bytes) > 0 ? Number(img.total_compressed_bytes) : 0;
  const eta = bytes ? ` זמן משוער לגל: ${fmtEta(bytes * 8 / (low * 1e6))} (לפי גודל האימג' וקצב ${linkSpeedText(low)}).` : "";
  const names = slow.map((m) => `${esc(machineName(m) || m.mac)} (${ltr(linkSpeedText(nicLinkMbps(m)))})`).join(", ");
  return `<div class="full">${UI.note("warn", `<b>קישור איטי בסבב:</b> ${names} — כבל או פורט בסוויץ'. הגל מתקדם בקצב האיטית.${eta}`)}</div>`;
}
function editNicSpeed(mac) {
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  const cur = m.nic_speed && m.nic_speed.source === "manual" ? String(m.nic_speed.speed_mbps) : "auto";
  sheet({ title: "מהירות כרטיס רשת", sub: `${machineName(m) || m.mac} — תקרת הגל לא תעבור את המחשב האיטי בגל`,
    fields: [{ id: "nic_speed", type: "segment", label: "מהירות", value: cur,
      help: "אוטומטי = מה שהמחשב מדווח; כשאינו מדווח — מניחים 1Gb/s.",
      options: [["auto", "אוטומטי"], ["1000", "1Gb/s"], ["2500", "2.5Gb/s"], ["10000", "10Gb/s"]].map(([value, label]) => ({ value, label })) }],
    onSubmit: async (v) => { await put("/machines/" + encodeId(m.mac), { nic_speed_mbps: v.nic_speed === "auto" ? null : Number(v.nic_speed) }); await loadMachines(); openMachineDetail(m.mac); } });
}
/* ‏#1485 (נדב 16/10): מיפוי מגירה → חיבור לכל משכפל ומחשב בנייה (‏/machines[].drawer_slots).
   איבר i הוא "דיסק i+1": ‏sata:<port> (‏ataN מה-hello; על הלוח "SATA port-1") או nvme:<כתובת PCI
   של הבקר> — יציב בין אתחולים, לא nvme0n1. בלי השדה (שרת ישן) — המוסכמה המוצהרת: דיסק k =
   ‏sata:k עד drawer_count. כונן שהחיבור שלו אינו במיפוי: "SATA n (לא ממופה)" — לעולם לא מספר
   מנוחש. ‏port נשאר הזהות על החוט (‏target_slots), המיפוי הוא המספר שהמפעיל רואה. */
function connKey(d) { return d && d.port != null ? `sata:${Number(d.port)}` : d && d.pci ? `nvme:${d.pci}` : d && d.scsi ? `scsi:${d.scsi}` : null; }   // #3561: scsi = <PCI של ה-HBA>:<ערוץ>:<יעד>
function connText(key) {
  const s = /^sata:(\d+)$/.exec(key || ""), n = /^nvme:(.+)$/.exec(key || ""), a = /^scsi:(.+)$/.exec(key || "");
  return s ? `SATA ${Number(s[1]) - 1}` : n ? `NVMe ${n[1].replace(/^0000:/, "")}` : a ? `SAS ${a[1].replace(/^0000:/, "")}` : "חיבור לא מזוהה";
}
function drawerSlots(m) {
  if (m && Array.isArray(m.drawer_slots)) return m.drawer_slots;
  const n = m && m.drawer_count != null ? Number(m.drawer_count) : 0;
  return Array.from({ length: n }, (_, i) => `sata:${i + 1}`);
}
/* מספר הדיסק של כונן לפי המיפוי; ‏null = לא ממופה. */
function diskNumber(m, d) { const k = connKey(d), i = k ? drawerSlots(m).indexOf(k) : -1; return i >= 0 ? i + 1 : null; }
/* ‏#704: השם שהמפעיל נתן לחיבור (‏/machines[].slot_names). המפתח הוא החיבור —
   ‏sata:<port>, ולכונן בלי port (‏NVMe/USB) ‏serial:<serial> — כמו server/disks/slot_names.py.
   חריץ ריק (d=null) הוא החיבור שהמיפוי נותן לדיסק n. בלי שם: "דיסק N". */
function slotKey(d) { return d.port != null ? `sata:${Number(d.port)}` : d.serial ? `serial:${d.serial}` : null; }
function slotName(m, n, d) {
  const names = (m && m.slot_names) || {}, has = (k) => !!k && Object.prototype.hasOwnProperty.call(names, k);
  /* ‏#2001: חלון "מיפוי חיבורים" נותן שם לחיבור — ‏nvme:<PCI> ל-NVMe; ‏serial: הוא שם ישן (#704). */
  const k = (d ? [connKey(d), slotKey(d)] : [n != null ? drawerSlots(m)[n - 1] : null]).find(has);
  return k ? names[k] : null;
}
function slotLabel(m, n, d) { return slotName(m, n, d) || `דיסק ${n}`; }
/* ‏#2001: "דיסק N" של כונן שידוע רק לפי הפורט (רשומות כיווץ, שאלת SMART, רצפת החדר) — השם
   כשהפורט ממופה; אחרת הטקסט הקודם ("דיסק <port>"), בלי ניחוש. */
function portLabel(m, port) {
  if (port == null) return "דיסק ?";
  const n = m ? drawerSlots(m).indexOf(`sata:${Number(port)}`) + 1 : 0;
  const d = m && Array.isArray(m.disks) ? m.disks.find((x) => x && Number(x.port) === Number(port)) : null;
  return n > 0 ? slotLabel(m, n, d || null) : `דיסק ${port}`;
}
/* "דיסק N" (או שם החריץ) של כונן, ו"SATA n (לא ממופה)" כשהחיבור שלו אינו במיפוי. */
function diskLabel(m, d) { const n = diskNumber(m, d); return n != null ? slotLabel(m, n, d) : rowLabel(m, { n: null, key: connKey(d), disk: d, optical: null }); }
/* שורות החריצים של מכונה: דיסק 1..N לפי המיפוי, אחריהם כוננים שאינם ממופים, ואחריהם כונן
   CD/DVD (‏/machines[].optical) — אף פעם לא חריץ דיסק, לא "ריק", לא מקור ולא יעד. ‏src = הכוננים
   (‏/machines.disks, או drawer_list של /room בסבב). */
function driveRows(m, src) {
  const disks = Array.isArray(src) ? src : [], optical = Array.isArray(m.optical) ? m.optical : [], used = new Set();
  const opticalAt = (key) => optical.find((o) => o && o.port != null && `sata:${Number(o.port)}` === key) || null;
  const rows = drawerSlots(m).map((key, i) => {
    const disk = disks.find((d) => connKey(d) === key) || null;
    if (disk) used.add(disk);
    return { n: i + 1, key, disk, optical: disk ? null : opticalAt(key) };
  });
  disks.forEach((d) => { if (!used.has(d)) rows.push({ n: null, key: connKey(d), disk: d, optical: null }); });
  optical.forEach((o) => { if (o && !rows.some((r) => r.optical === o)) rows.push({ n: null, key: o.port != null ? `sata:${Number(o.port)}` : null, disk: null, optical: o }); });
  return rows;
}
/* החיבור של שורה כטקסט. בלי מפתח (סוכן ישן: NVMe בלי pci, USB, בקר SCSI) — אומרים מה ידוע, לא ממציאים. */
function rowConn(r) {
  if (r.key) return connText(r.key);
  const d = r.disk || {};
  return /^nvme/.test(d.dev || "") ? "NVMe — אין כתובת PCI" : d.removable ? "USB" : "חיבור לא מזוהה";
}
function rowLabel(m, r) {
  if (r.optical) return "כונן CD/DVD";
  if (r.n != null) return slotLabel(m, r.n, r.disk);
  const name = r.disk ? slotName(m, null, r.disk) : null;   // #704: שם לכונן בלי חריץ (serial:) נשאר שלו
  return `${name || rowConn(r)} (לא ממופה)`;
}
/* #874: אדום לפי סידורי (הדיסק נודד) **וגם** לפי מכונה+חריץ (לפעמים הפורט אשם). */
function machineDiskFailures(m, includeCable = false) {
  const serials = new Set((m.disks || []).map((d) => d.serial).filter(Boolean));
  return (DISK_FAILURES || []).filter((f) => f.cause === "cable" ? includeCable && f.mac === m.mac && f.port != null
    : (f.mac === m.mac && f.port != null) || (f.serial && serials.has(f.serial)));
}
/* מספר הדיסק של רשומת כשל לפי המיפוי; ‏null = החיבור אינו ממופה (או הדיסק לא כאן). */
function failureSlot(m, f) {
  if (f.mac === m.mac && f.port != null) { const i = drawerSlots(m).indexOf(`sata:${Number(f.port)}`); return i >= 0 ? i + 1 : null; }
  const d = (m.disks || []).find((x) => x.serial && x.serial === f.serial);
  return d ? diskNumber(m, d) : null;
}
function failureLabel(m, f) {
  const n = failureSlot(m, f);
  return n != null ? slotLabel(m, n, null) : f.port != null ? `SATA ${f.port - 1} (לא ממופה)` : "דיסק ?";
}
/* כשל שייך לשורה: אותו סידורי, או אותה מכונה ואותו חיבור. */
function rowFailure(m, r, fails) {
  return fails.find((f) => (f.cause !== "cable" && r.disk && f.serial && f.serial === r.disk.serial)
    || (f.mac === m.mac && f.port != null && r.key === `sata:${Number(f.port)}`)) || null;
}
/* #3008 (נדב 12/11, נוסח 23/11): כבל/חריץ שייך לחיבור ולא לדיסק — "נכשל בשיכפול הקודם" רק לדיסק (serial).
   השם הוא מה שהמפעיל הגדיר בשרת (שם החיבור, אחרת "דיסק N" של המגירה הממופה); בלי שם — "הדיסק", בלי מספר מנוחש. */
function cableDrawerText(name) { return `חיבור של ${name || "הדיסק"} לא תקין`; }
/* #4654: "לא סווג" לבדו אינו אומר למפעיל מה לעשות. אין ראיה מהקרנל — לכן בודקים, ואין החלפה על ניחוש; הסימון מתנקה לבד
   בכתיבה מוצלחת של אותו דיסק (#1792), ובידי המפעיל ב"נקה". */
const UNCLASSIFIED_NEXT_HE = `לא סווג — אין ראיה לסיבה. בדוק SMART ואת המגירה; הסימון מתנקה בכתיבה מוצלחת של הדיסק, או ב"נקה"`;
function failureCauseText(f) {
  if (f.cause === "unclassified") return UNCLASSIFIED_NEXT_HE;
  const cause = FAILURE_CAUSE_HE[f.cause] || f.cause || "";
  if (f.cause === "cable" && f.port != null) return `${cause} SATA ${f.port - 1}`;
  return cause;
}
/* ‏#402: "0 דיסקים" הם שלושה ממצאים שהפעולה עליהם הפוכה, ו-`disk_probe` מה-hello (ממשק 2) מבחין:
   no_disks = יש פורטי SATA, לא חובר כונן (חברו כונן); no_ports = בקר ה-SATA מדווח 0 פורטים — מנוטרל
   בקושחה (געו בביוס, כבל לא יעזור); unchecked = לא נספר (אין שורת ahci ב-dmesg) ≠ no_disks (עיקרון 5);
   null = סוכן ישן שלא שלח — הטקסט הישן, לא ניחוש. */
const DISK_PROBE_HE = { no_disks: "לא חוברו דיסקים", no_ports: "אין פורטי SATA בקושחה", unchecked: "0 דיסקים · לא נבדק" };
function zeroDisksText(m) { return DISK_PROBE_HE[m.disk_probe] || "דיווח 0 דיסקים"; }
/* עמודת "נפח" בטבלה (‏#1375, נדב 07/11, הכרעת 13/10: נפח במקום מספר הדיסקים). נפח שיווקי לכל כונן, זהים מקובצים
   ("2 × 500GB"); כונן בלי גודל נקרא "גודל לא ידוע", לא מדולג. החריץ, ה-SMART והכשל — במגירה ובתגית המצב. */
function disksCell(m) {
  if (m.disks == null) return `<span class="muted">לא דיווח</span>`;
  if (!m.disks.length) return UI.status("warn", zeroDisksText(m));
  const counts = new Map();
  for (const d of m.disks) { const t = d && Number(d.size_bytes) > 0 ? marketedDiskSize(d.size_bytes) : ""; counts.set(t, (counts.get(t) || 0) + 1); }
  return [...counts].map(([t, n]) => t ? ltr((n > 1 ? n + " × " : "") + t) : `<span class="muted">${n > 1 ? n + " × " : ""}גודל לא ידוע</span>`).join(" · ");
}
function waitingText(m) { return "ממתין למפעיל: " + promptHe(m.prompt); }
/* ‏#1858 (מוקאפ 10, נדב 24/10): "המכונה לא הגיעה" אחרי WoL — ‏/machines[].never_woke, מ-`server/learn/never_woke.py`.
   ‏F1 מוזכר **רק** כשהשרת מצא במכונה דיסק שידוע שעוצר (`f1`: SMART אדום); בלי ראיה כזו — הודעה כללית, בלי מילה על F1
   (עיקרון 5א: השרת לא רואה את מסך ה-BIOS). ‏`state: "unchecked"` = הקריאה נכשלה — אין כאן טענה לשום כיוון.
   מכונה שהמוניטור רואה מחוברת — מחוברת, גם אם הנתון הזה עוד לא התרענן. */
const NEVER_WOKE_HE = "לא הגיע";
function neverWoke(m) {
  const n = m && m.never_woke;
  return n && n.state === "never_woke" && !(monitorRow(m.mac) || {}).online ? n : null;
}
function neverWokeLabel(n) { return n.f1 ? `${NEVER_WOKE_HE} · ייתכן F1` : NEVER_WOKE_HE; }
function heDuration(s) {
  const mins = Math.floor(s / 60), secs = Math.round(s % 60);
  const parts = [];
  if (mins) parts.push(mins === 1 ? "דקה" : `${mins} דקות`);
  if (secs || !mins) parts.push(secs === 1 ? "שנייה" : `${secs} שניות`);
  return parts.join(" ו-");
}
function neverWokeWhen(ts) { return isToday(ts) ? fmtClock(ts) : fmtWhenShort(ts); }
/* הכותרת והגוף כ-HTML בטוח (השם והדגם עוברים esc / ltr). */
function neverWokeText(m, n) {
  const name = esc(machineName(m) || m.mac), sent = neverWokeWhen(n.sent_at);
  if (n.f1) {
    const f = n.f1, where = f.drawer ? `במגירה ${f.drawer}` : "במחשב", why = f1Why(f);
    const clock = `${Math.floor(n.waited_s / 60)}:${String(n.waited_s % 60).padStart(2, "0")}`;
    return { title: `${name} לא הגיע — ייתכן שנעצר במסך F1 של ה-BIOS`,
      body: `${where} יש דיסק שידוע שעוצר ב-F1: ${f.model ? ltr(f.model) : "דיסק"}, ${why}. WoL נשלח ב-${sent}, ועברו ${clock}.` };
  }
  const mins = Math.max(1, Math.floor(n.waited_s / 60)), net = netFor(m.mac);
  const typical = n.typical_s != null ? ` בדרך כלל הוא עונה תוך ${heDuration(n.typical_s)}.` : "";
  const seen = net && net.last_seen ? ` הוא נראה לאחרונה ב-${fmtWhenShort(net.last_seen)}.` : "";
  return { title: `${name} לא הגיע אחרי ${mins === 1 ? "דקה" : `${mins} דקות`}`, body: `WoL נשלח ב-${sent}.${typical}${seen}` };
}
/* ‏#1858 (מוקאפ 07/11): הראיות ל-F1 של דיסק — SMART אדום, ו"נצפה F1 ב-24/10" כשנרשם לו (לפי serial). ‏`f1.basis`
   אומר איזו ראיה גוברת; כאן נאמרות שתיהן, כשיש. */
function f1Date(date) {
  const m = /^\d{4}-(\d{2})-(\d{2})$/.exec(date || "");
  return m ? ltr(`${m[2]}/${m[1]}`) : "";
}
function f1Why(f, sep = ", ") {
  const parts = [];
  if (f.smart_red) parts.push(f.reason === "health_unread" ? "SMART אדום, לא נקרא" : "SMART אדום");
  if (f.observed) parts.push(f.observed.date ? `נצפה F1 ב-${f1Date(f.observed.date)}` : "נצפה F1");
  return parts.join(sep);
}
/* שורת המשנה מתחת לשם בטבלה: המגירה והסיבה, רק עם ראיה (אותה ראיה שמזכירה F1 בהודעה). */
function neverWokeRowSub(n) {
  if (!n || !n.f1) return "";
  return `<span class="sub">${n.f1.drawer ? `מגירה ${n.f1.drawer}: ` : ""}${f1Why(n.f1, " · ")}</span>`;
}

/* ‏#1858 (מוקאפ 07/11, נדב): "סמן F1 לדיסק…" -- אדם שעומד מול המכונה רושם איזה דיסק עצר את ההדלקה ב-F1. הרישום הוא
   לפי המספר הסידורי (הסימון הולך עם הדיסק, לא עם המגירה), בלי הקלדת מילה. דיסק שכבר מסומן אינו מוצע שוב. */
function f1PickDisks(m) {
  return (Array.isArray(m && m.disks) ? m.disks : []).filter((d) => d && typeof d.serial === "string" && d.serial.trim() && !d.f1_observed);
}
function f1DiskWhere(m, d) {
  const n = diskNumber(m, d);
  return n != null ? `מגירה ${n}` : connText(connKey(d));
}
function f1SmartHe(d) {
  return d.smart === "ok" ? "SMART תקין" : d.smart === "fail" && d.smart_reason !== "f1_observed" ? "SMART אדום" : d.smart === "warn" ? SMART_HALF_HE
    : d.smart === "fail" ? "" : "SMART לא נבדק";
}
function f1MarkSheet(macEnc) {
  if (!isAdmin()) return;
  const m = findMachine(macEnc);
  if (!m) { toast("מכונה לא נמצאה"); return; }
  const nw = neverWoke(m), known = nw && nw.f1 ? nw.f1.serial : null, disks = f1PickDisks(m);
  if (!disks.length) { toast("אין דיסק שאפשר לסמן במכונה הזאת — כל הדיסקים מסומנים, או שהמכונה לא דיווחה מספרים סידוריים"); return; }
  sheet({ title: "איזה דיסק עצר את ההדלקה ב-F1?", size: "mid",
    sub: "בוחרים לפי המספר הסידורי, לא לפי המגירה: הסימון נשאר עם הדיסק גם אם יעבור לחריץ אחר, ולא עובר לדיסק חדש שיחליף אותו.",
    fields: [{ id: "serial", type: "radio", label: "", value: known && disks.some((d) => d.serial === known) ? known : "",
      options: disks.map((d) => ({ value: d.serial, label: d.serial, hint: [d.model, f1DiskWhere(m, d), f1SmartHe(d)].filter(Boolean).join(" · ") })) }],
    note: UI.note("info", "<b>מה זה משנה:</b> במשכפל, האזהרה לפני כיבוי מזכירה את הדיסק הזה. בקונסולה, \"ייתכן F1\" מוצג למכונה שהוא בתוכה. הדיסק נצבע אדום בשיכפול ומדולג, כמו כל דיסק שגורם ל-F1. אפשר לנקות את הסימון בעמוד \"דיסקים\"."),
    submitLabel: "רשום F1",
    onSubmit: async (v) => {
      if (!v.serial) throw new Error("בחרו דיסק");
      await post(`/disks/${encodeURIComponent(v.serial)}/f1`, { mac: m.mac });
      toast("נרשם: נצפה F1 — נרשם ביומן");
      await loadMachines();
    } });
}
function neverWokeBanners(list) {
  return (list || []).map((m) => ({ m, n: neverWoke(m) })).filter((x) => x.n).map(({ m, n }) => {
    const t = neverWokeText(m, n), canWake = isAdmin() && ["build", "cloner"].includes(machineRole(m));
    const canMark = isAdmin() && f1PickDisks(m).length > 0;   // #1858
    const acts = (canWake ? `<button class="btn sm" onclick="wakeMachine('${encodeId(m.mac)}')">העֵר שוב</button>` : "")
      + (canMark ? `<button class="btn sm" onclick="f1MarkSheet('${encodeId(m.mac)}')">סמן F1 לדיסק…</button>` : "");
    return `<div class="nw-alert" role="alert" data-mac="${esc(m.mac)}"><span class="ic" aria-hidden="true">!</span><div><b>${t.title}</b>${t.body}</div>${acts ? `<span class="act">${acts}</span>` : ""}</div>`;
  }).join("");
}
/* המצב: נקודה צבעונית + מילים. ירוק רק על ראיה חיובית (השרת אמר "מחובר",
   הסבב הושלם); "לא נבדק"/"לא נקרא" אפורים. */
function machineState(m) {
  if (m.held) return { cls: "warn", text: HELD_HE, held: true };   // #2031: דלוק, לא "לא מחובר"
  if (m.prompt) return { cls: "warn", text: waitingText(m) };
  const nw = neverWoke(m);
  if (nw) return { cls: "warn", text: neverWokeLabel(nw) };   // #1858: WoL נשלח ואין תשובה — ובלי דיסק F1 ידוע, בלי מילה על F1
  const role = machineRole(m), net = netFor(m.mac);
  if (role === "build" || role === "cloner") {
    const mon = monitorRow(m.mac);
    if (!mon) return { cls: "", text: MONITOR_ROWS ? "לא נבדק" : "לא נקרא" };
    return mon.online ? { cls: "ok", text: "מחובר" } : { cls: "", text: net && net.last_seen ? "לא מחובר" : "לא נראה" };
  }
  const member = sessionMember(m);
  if (member) {
    if (member.state === "failed") return { cls: "err", text: "נכשל בסבב" + (member.error ? " — " + member.error : "") };
    if (member.state === "lost") return { cls: "err", text: LOST_HE };   // #2603
    if (member.done) return { cls: member.error ? "warn" : "ok", text: member.error ? "הסבב הושלם עם אזהרה" : "הסבב הושלם" };
    return { cls: "run", text: "בסבב · " + (member.state === "waiting" ? "ממתין להתחלה" : Progress.view(member).label) };
  }
  if (groupSession(machineGroupId(m))) return { cls: "warn", text: "חסר בסבב" };
  if (net && net.last_seen) return { cls: "", text: "נראה " + ago(net.last_seen) };
  return { cls: "", text: NET ? "לא נראה" : "לא נקרא" };
}
/* ---------- דף "מחשבים" לפי המוקאפ המאושר (docs/design/apple-mockups/console-full.html, P.machines;
   נדב 18/10: "גם מחשבים לא לפי המוקאפ") — טבלה שטוחה אחת: ☐ · שם · תפקיד · קבוצה · כתובת · דיסקים ·
   מצב · ⋯, חיפוש ובורר תפקיד, ובחירה → "העבר לקבוצה…" / "הסרה מהרישום…" בקצה פס הסינון. כל מספר
   ותגית מה-API: "מחוברים" מ-/monitor/machines, "דיסק אדום" מ-/disk-failures ומ-SMART של /machines,
   "כתובת" מ-/net. נתון שלא נקרא אינו מוצג כאפס (עיקרון 5). ---------- */
const ROLE_SHORT_HE = { classroom: "כיתה", build: "בנייה", cloner: "שיכפול", unknown: "ללא קבוצה" };
function machineMatches(m) {
  const q = MCH.q.trim().toLowerCase();
  if (q) {
    const net = netFor(m.mac);
    const hay = [machineName(m), m.mac, net && net.ip, machineModel(m)].filter(Boolean).join(" ").toLowerCase();
    if (!hay.includes(q)) return false;
  }
  if (MCH.role && machineRole(m) !== MCH.role) return false;
  return true;
}
function machinesScope() {
  const gid = MACHINES_CLASS || MACHINES_FILTER;
  if (gid) return (MACHINES || []).filter((m) => machineGroupId(m) === gid);
  if (MACHINES_ROLE) return (MACHINES || []).filter((m) => machineRole(m) === MACHINES_ROLE);
  const all = MACHINES || [];
  if (classroomsOn()) return all;
  return all.filter((m) => machineRole(m) !== "classroom");
}
function machinesVisible() { return machinesScope().filter(machineMatches); }
function redrawMachinesTable() {
  const el = document.getElementById("mch-table");
  if (el) el.innerHTML = machinesTableHtml();
  const bulk = document.getElementById("mch-bulk");
  if (bulk) bulk.innerHTML = mchBulkHtml();
}
function mchFilter(key, value) { MCH[key] = value; redrawMachinesTable(); }
/* "דיסק אדום" של מכונה: SMART תקול (#1366) או דיסק לקריאה בלבד (#1742) = אדום; כשל כתיבה בשיכפול
   הקודם = כתום (#1580). "" = אין ראיה לדיסק בעייתי. */
function machineRedDisk(m) {
  const fails = machineDiskFailures(m);
  if ((m.disks || []).some((d) => d.smart === "fail") || fails.some((f) => f.cause === "readonly")) return "err";
  return fails.length ? "warn" : "";
}
/* תגית המצב (המוקאפ: מחובר / לא מחובר / דיסק אדום). מפעיל ממתין גובר — שאלה חייבת תשובה מאדם. */
const STATE_PILL = { ok: "ok", warn: "warn", err: "err", run: "info", "": "" };
function machinePill(m) {
  if (m.prompt) return UI.pill("warn", "ממתין למפעיל");
  const nw = neverWoke(m);
  if (nw) return UI.pill("warn", neverWokeLabel(nw));   // #1858: גובר על "דיסק אדום" — זו אותה ראיה, והמוקאפ אומר "לא הגיע · ייתכן F1"
  const red = machineRedDisk(m);
  if (red === "err") return UI.pill("err", "דיסק אדום");
  if (red === "warn") return UI.pill("warn", "נכשל בשיכפול הקודם");   // #1580: orange
  const st = machineState(m);
  return UI.pill(STATE_PILL[st.cls] ?? "", st.text);
}
/* ---------- ‏#2550: "באתחול הבא" — מה מחשב רשום יקבל כשידליקו אותו ברשת ההפצה ----------
   מ-GET /machines/boot-preview: קריאה אחת לכל החדר, **קריאה בלבד** — אינה נספרת כאתחול, אינה מגינה לולאה
   ואינה נרשמת. ההחלטה היא של השרת (`decide()`, הפונקציה שמייצרת את קובץ ה-GRUB); כאן רק המילים.
   עיקרון 5: לא נקרא, או שהשרת לא הצליח לבדוק = "לא ידוע" — לא ניחוש, וגם לא "דיסק מקומי". */
let BOOT_PREVIEW = null, BOOT_PREVIEW_AT = 0, BOOT_PREVIEW_BUSY = false;
const BOOT_PREVIEW_EVERY_MS = 10000;
const BOOT_TASK_HE = { capture: "קליטה", direct_send: "הפצה ישירה" };
function bootItem(m) { return BOOT_PREVIEW && BOOT_PREVIEW.machines ? BOOT_PREVIEW.machines[m.mac] || null : null; }
/* כותרת (בעמודה ובמגירה), שורה קטנה, ומשפט + סיבות לכרטיס. cls: info = כחול, warn = כתום, "" = אפור. */
function bootView(m) {
  const unknown = (line, lead) => ({ cls: "", title: "לא ידוע", line, lead, why: [] });
  if (!BOOT_PREVIEW) return unknown("התצוגה לא נקראה", "התצוגה לא נקראה מהשרת, ולכן אין כאן ניחוש.");
  const it = bootItem(m);
  if (!it || !it.decided) return unknown("השרת לא הצליח לבדוק", "השרת לא הצליח לקבוע מה המחשב יקבל, ולכן אין כאן ניחוש.");
  const t = it.task, s = it.session, g = it.guard;
  const what = s ? "הסבב" : t ? "המשימה" : "העבודה";
  const open = s ? "הסבב הפתוח" : t ? "המשימה הפתוחה" : "העבודה הפתוחה";
  const sessionState = s && s.state === "running" ? "רץ" : "פתוח";
  const image = s ? ((findImage(s.image_id) || {}).name || s.image_id || "אימג' לא ידוע") : "";
  const loop = g ? `למה: השרת שלח אותו לסוכן ${g.sent} פעמים ברצף והוא חזר בלי להתקדם, אז ${what} לא נמסר לו יותר.` : "";
  switch (it.kind) {
    case "task": {
      const type = BOOT_TASK_HE[t && t.type] || "משימה";
      return { cls: "info", title: `משימה פתוחה: ${type}`, line: `${t && t.name ? t.name + " · " : ""}מחכה שהמחשב יעלה`,
        lead: "המחשב יעלה ל-ImageSrv ויבצע את המשימה.", why: [`למה: יש למחשב משימה פתוחה${t && t.name ? ` (${t.name})` : ""}.`] };
    }
    case "session":
      return { cls: "info", title: "מצטרף לסבב", line: `סבב ${sessionState}: ${image}`,
        lead: "המחשב יעלה ל-ImageSrv ויצטרף לסבב.", why: [`למה: יש סבב ${sessionState} שהמחשב שייך לו.`] };
    case "wait":
      return g ? { cls: "warn", title: "ImageSrv, מסך המתנה", line: `הגנת לולאת אתחול ירתה: ${what} לא נמסר לו`,
          lead: `המחשב יעלה למסך ההמתנה ולא יקבל את ${open}. אין לו דיסק מקומי לעלות ממנו.`, why: [loop] }
        : { cls: "info", title: "ImageSrv, מסך המתנה", line: "אין סבב פתוח: מחכה לסבב",
          lead: "המחשב יעלה ל-ImageSrv וימתין לסבב. אין לו דיסק מקומי לעלות ממנו.", why: ["למה: מחשב שיכפול אינו עולה מדיסק מקומי — המגירות שלו הן הסחורה."] };
    case "auto": {
      const screen = machineRole(m) === "build" ? "מחשב הבנייה" : "התחנה";
      return { cls: "info", title: "ImageSrv, אוטומטי", line: `אין משימה: עולה למסך ${screen}`,
        lead: "המחשב יעלה ישר למסך ImageSrv, בלי בחירה.", why: ["למה: אין לו משימה ואין סבב פתוח, ותפקידו עולה אוטומטית למסך שלו."] };
    }
    case "menu":
      return g ? { cls: "warn", title: "תפריט בחירה", line: "הגנת לולאת אתחול ירתה",
          lead: `המחשב ימתין לאדם. הוא לא יעלה לבד, ולא יקבל את ${open}.`, why: [loop] }
        : { cls: "", title: "תפריט בחירה", line: "דיסק מקומי או ImageSrv",
          lead: "המחשב ימתין לאדם. הוא לא יעלה לבד.", why: ["למה: אין לו משימה, ותפקידו אינו עולה אוטומטית לשום מסך."] };
    case "failure":   // ‏#2682: תשובת שרת שהמחולל אינו מבין, בכרטיס מפיץ — מסך הכישלון (#2666)
      return { cls: "warn", title: "מסך כישלון", line: "תשובת השרת לא הובנה: מסך כישלון ואתחול",
        lead: "המחשב יעלה ל-ImageSrv, יציג מסך כישלון עם הסיבה וכפתור \"אתחל עכשיו\", ויאתחל.",
        why: ["למה: תשובת השרת למחשב הזה אינה מובנת (גרסת ממשק שאינה נתמכת), והמחשב ברשת שבה השרת מפיץ אימג'ים — כשל כזה מסתיים במסך, לא באתחול שקט מהדיסק.",
          "אם המסך יוצג שוב ושוב, ההגנה מלולאה (#75) תשלח אותו לדיסק המקומי."] };
    case "local":
      return { cls: "", title: "דיסק מקומי", line: "השרת לא ישלח אותו לסוכן",
        lead: "המחשב יעלה מהדיסק המקומי.", why: ["למה: השרת עונה למחשב הזה בדיסק מקומי."] };
    default:
      return unknown("השרת החזיר סוג שאינו מוכר", "השרת החזיר החלטה שהקונסולה אינה מכירה, ולכן אין כאן ניחוש.");
  }
}
/* העמודה בטבלה: התשובה בשתיים-שלוש מילים, ומתחתיה הסיבה בקיצור. */
function bootPreviewCell(m) {
  const v = bootView(m);
  return `<span class="boot">${UI.pill(v.cls, v.title)}<span class="why">${esc(v.line)}</span></span>`;
}
/* הכרטיס בראש הסקירה במגירה: מה יקרה, למה, ומה סביבו. "בדיקה מחדש" קוראת שוב — אותה קריאה אחת לכל החדר. */
function bootCardHtml(m) {
  const v = bootView(m), it = bootItem(m), macEnc = encodeId(m.mac);
  const when = BOOT_PREVIEW && BOOT_PREVIEW.checked_at ? `נבדק ${ago(BOOT_PREVIEW.checked_at)}` : "לא נבדק";
  const why = v.why.slice();
  if (it && it.decided && it.session) {
    // מי עוד מצטרף לאותו סבב — מאותה קריאה, לא מחישוב כאן.
    const joining = Object.entries(BOOT_PREVIEW.machines).filter(([mac, o]) => mac !== m.mac && o.decided && o.kind === "session" && o.session && o.session.id === it.session.id)
      .map(([mac]) => machineName(findMachine(mac)) || mac);
    const img = (findImage(it.session.image_id) || {}).name || it.session.image_id;
    why.push(`סבב ${it.session.state === "running" ? "רץ" : "פתוח"} כרגע: ${img}.${joining.length ? ` ${joining.join(" ו-")} ${joining.length === 1 ? "מצטרף" : "מצטרפים"} אליו.` : ""}`);
  }
  why.push("שרת כבוי או PXE שנכשל בקושחה: המחשב ינסה את סדר האתחול הרגיל שלו.");
  return `<div class="bootcard${v.cls ? " " + v.cls : ""}" id="boot-card" data-mac="${esc(m.mac)}">`
    + `<h5>באתחול הבא<span class="x">${esc(when)} · לא נספר כאתחול</span></h5><div class="big">${esc(v.title)}</div><div>${esc(v.lead)}</div>`
    + `<ul>${why.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>`
    + `<div class="bootcard-act"><button class="btn sm" onclick="refreshBootPreview('${macEnc}')">בדוק מחדש</button></div></div>`;
}
function redrawBootCard() {
  const card = document.getElementById("boot-card");
  const m = card && card.dataset ? findMachine(card.dataset.mac) : null;
  if (card && m) card.outerHTML = bootCardHtml(m);
}
/* ‏null בכישלון: "לא נקרא" ≠ מה שנקרא בפעם הקודמת — תצוגה ישנה שנראית עדכנית היא בדיוק השקר שהתצוגה באה למנוע. */
async function loadBootPreview() {
  if (BOOT_PREVIEW_BUSY) return;
  BOOT_PREVIEW_BUSY = true;
  try { BOOT_PREVIEW = await api("/machines/boot-preview"); }
  catch (e) { BOOT_PREVIEW = null; }
  finally { BOOT_PREVIEW_BUSY = false; BOOT_PREVIEW_AT = Date.now(); }
  if (current === "machines") redrawMachinesTable();
  redrawBootCard();
}
function refreshBootPreview(macEnc) {
  loadBootPreview().then(() => { if (!BOOT_PREVIEW) toast("התצוגה לא נקראה מהשרת"); });
}
function mchRowClick(ev, macEnc) {
  if (ev && ev.target && ev.target.closest && ev.target.closest("input,button,a,select,label")) return;
  openMachineDetail(macEnc);
}
function machineRowHtml(m) {
  const macEnc = encodeId(m.mac), net = netFor(m.mac), role = machineRole(m), g = machineGroup(m);
  const name = machineName(m) || m.mac, sel = MCH.sel.has(m.mac);
  // ‏⋯ אחד לשורה (console-full.html MENUS.machine): פרטים, ובמנהל — שם / קבוצה / חריצים (שיכפול) / הסרה (חלון אישור).
  const items = [["פרטים", `openMachineDetail('${macEnc}')`]];
  if (isAdmin()) {
    items.push(["שנה שם…", `renameMachine('${macEnc}')`], ["העבר לקבוצה…", `moveMachineSheet('${macEnc}')`]);
    if (role === "cloner" || role === "build") items.push(["חריצים וחיבורים…", `openMachineDetail('${macEnc}','disks')`]);   // #1485: בלשונית "דיסקים" של הפאנל
    items.push(["הסר מהרישום…", `removeMachine('${macEnc}')`, "danger"]);
  }
  return { attrs: `data-mac="${esc(m.mac)}" class="clk${sel ? " sel" : ""}" onclick="mchRowClick(event,'${macEnc}')"`, cells: [
    `<input type="checkbox" aria-label="בחר ${esc(name)}"${sel ? " checked" : ""} onchange="toggleMchSel('${macEnc}',this.checked)">`,
    `<a class="name" role="link" tabindex="0" onclick="openMachineDetail('${macEnc}')">${esc(name)}</a>${neverWokeRowSub(neverWoke(m))}`,
    esc(ROLE_SHORT_HE[role] || role),
    g ? esc(g.label) : `<span class="muted">—</span>`,
    net && net.ip ? ltr(net.ip) : `<span class="muted">—</span>`,
    disksCell(m), bootPreviewCell(m), machinePill(m) + (m.fw_changes > 0 ? ` ${UI.pill("warn", "קושחה השתנתה")}` : "") + (typeof learningRowPill === "function" ? learningRowPill(m) : ""), UI.rowMenu(name, items)] };
}
function machinesTableHtml() {
  if (!(MACHINES || []).length) {
    const addArgs = MACHINES_ROLE === "build" || MACHINES_ROLE === "cloner" ? `{role:'${MACHINES_ROLE}'}` : "{}";
    return UI.empty("אין מחשבים רשומים — הוסיפו את הראשון, או הדביקו רשימת MAC.",
      isAdmin() ? `<button class="btn primary" onclick="openAddMachine(${addArgs})">+ מחשב</button>` : "");
  }
  const list = machinesVisible();
  const gid = MACHINES_CLASS || MACHINES_FILTER;
  if (!list.length) {
    return UI.empty(MCH.q || MCH.role ? "אין מחשבים שתואמים לסינון"
      : gid ? `אין מחשבים בקבוצה ${groupLabel(gid)} (${MACHINES.length} רשומים בסך הכול)` : "אין מחשבים רשומים");
  }
  const columns = [{ html: `<span class="sr">בחירה</span>` },
    "שם", "תפקיד", "קבוצה", "כתובת", "נפח", "באתחול הבא", "מצב", { html: `<span class="sr">פעולות</span>` }];   // ‏#2550
  // ‏בנייה, אחריה שיכפול (ואחריהן כל כיתה בתורה) — ובתוך כל קבוצה לפי השם; sort יציב.
  const groups = machineGroupsInOrder().map((g) => g.id);
  const order = (m) => { const i = groups.indexOf(machineGroupId(m)); return i < 0 ? groups.length : i; };
  const rows = sortMachinesBySuffix(list).sort((a, b) => order(a) - order(b)).map(machineRowHtml);
  return UI.datagrid({ columns, rows, cls: "kebab-col", opt: [3, 4], optLg: [3] });   // #2903: "קבוצה" נעלמת ראשונה, ולא נשברת לשלוש שורות
}
/* פס הפעולות על הבחירה — בקצה פס הסינון, כמו במוקאפ. */
function mchBulkHtml() {
  const n = machinesVisible().filter((m) => MCH.sel.has(m.mac)).length;
  if (!n) return "";
  return `<span class="n">נבחרו ${n}</span><button class="btn sm" onclick="bulkMoveMachines()">העבר לקבוצה…</button><button class="btn sm danger" onclick="bulkRemoveMachines()">הסר מהרישום…</button>`;
}
function toggleMchSel(macEnc, on) {
  let mac = macEnc; try { mac = decodeURIComponent(macEnc); } catch (e) {}
  if (on) MCH.sel.add(mac); else MCH.sel.delete(mac);
  redrawMachinesTable();
}

function machinesBar(scoped) {
  const opt = (value, label, cur) => `<option value="${esc(value)}"${value === cur ? " selected" : ""}>${esc(label)}</option>`;
  const roles = classroomsOn() ? ["build", "cloner", "classroom"] : ["build", "cloner"];
  const role = scoped ? "" :
    `<select aria-label="תפקיד" onchange="mchFilter('role',this.value)">${opt("", "כל התפקידים", MCH.role)}${roles.map((r) => opt(r, ROLE_SHORT_HE[r], MCH.role)).join("")}</select>`;
  return `<div class="dg-bar"><input type="search" aria-label="חיפוש מחשב" placeholder="חיפוש מחשב" value="${esc(MCH.q)}" oninput="mchFilter('q',this.value)" style="width:220px">${role}<span class="sp"></span><span class="bulk" id="mch-bulk">${mchBulkHtml()}</span></div>`;
}
/* הכרטיס עם הטבלה — בדף "מחשבים" ובאובייקט הקבוצה (מסונן). */
function machinesTableCard(g = null, cls = "c12") {
  const gidEnc = g ? encodeId(g.id) : "";
  const foot = g && isAdmin()
    ? `<div class="dg-bar foot"><span class="n">${g.role === "classroom" ? "הוספה: מספר 01–99 או INS · " : ""}ייבוא בהדבקה (MAC + ${g.role === "classroom" ? "סיומת" : "מספר"} בכל שורה)</span><span class="sp"></span><button class="btn sm" onclick="openAddMachine({group:'${gidEnc}'})">+ מחשב</button><button class="btn sm" onclick="openAddMachine({group:'${gidEnc}',tab:1})">ייבא בהדבקה</button><a class="btn sm" href="/api/console/machines.csv" download>ייצוא CSV</a></div>`
    : "";
  const strip = !g && MACHINES_FILTER
    ? `<div class="c12" role="status">${UI.note("info", `מוצגת קבוצה: <b>${esc(groupLabel(MACHINES_FILTER))}</b> · ${UI.link("הצג את כל המחשבים", "clearMachinesFilter()")}`)}</div>` : "";
  const title = g ? (g.role === "classroom" ? "המחשבים בכיתה" : "המחשבים בקבוצה") : MACHINES_FILTER ? groupLabel(MACHINES_FILTER) : "כל המחשבים";
  const small = g ? 'אותה טבלה כמו ב"מחשבים", מסוננת' : "";
  return strip + UI.card({ title, small, cls, flush: true, body: machinesBar(!!g || !!MACHINES_FILTER) + `<div id="mch-table">${machinesTableHtml()}</div>` + foot });
}
/* הדיסקים האדומים — שורה לכל כשל כתיבה (/disk-failures) ולכל דיסק עם SMART תקול שאין לו כשל
   (/machines[].disks[].smart). ‏null = רשימת הכשלים לא נקראה — לא "אין". */
function redDiskRows() {
  if (DISK_FAILURES == null) return null;
  const rows = DISK_FAILURES.filter((f) => f.cause !== "cable").map((f) => {
    const m = findMachine(f.mac);
    return { m, f, d: m && f.serial ? (m.disks || []).find((x) => x.serial === f.serial) || null : null };
  });
  for (const m of machinesScope()) for (const d of m.disks || []) {
    if (d.smart === "fail" && !rows.some((r) => r.d === d || (r.f && r.f.serial && r.f.serial === d.serial))) rows.push({ m, f: null, d });
  }
  return rows;
}
function machinesTabs() {
  const reds = redDiskRows();
  const red = reds ? ["דיסקים אדומים", String(reds.length)] : "דיסקים אדומים";
  if (MACHINES_ROLE) return [ROLE_PAGE_HE[MACHINES_ROLE], red];   // בלי "נראו ברשת"
  const unreg = NET ? NET.filter((d) => !d.registered).length : null;
  return [MACHINES ? ["כל המחשבים", String(machinesScope().length)] : "כל המחשבים", unreg == null ? "נראו ברשת" : ["נראו ברשת", String(unreg)], red];
}
function machines(tab = 0) {
  if (!classroomsOn()) {
    if (MACHINES_ROLE === "classroom") MACHINES_ROLE = null;
    if (MACHINES_CLASS) {
      const cg = (GROUPS || []).find((x) => x.id === MACHINES_CLASS);
      if (cg && cg.role === "classroom") MACHINES_CLASS = null;
    }
  }
  const crumbs = [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "מלאי" }, { label: "מחשבים" }];
  if (!MACHINES || !GROUPS) {
    return `<div class="page">${UI.objHeader({ crumbs, icon: "t-machines", name: "מחשבים", tabs: machinesTabs(), tab })}<div class="body"><div class="c12">${pagePlaceholder()}</div></div></div>`;
  }
  if (MACHINES_CLASS) {
    const g = GROUPS.find((x) => x.id === MACHINES_CLASS);
    if (g) return groupPage(g, tab);
    MACHINES_CLASS = null;
  }
  /* ‏#1485: העלים "מחשבי בנייה" / "מחשבי שיכפול" בעץ הם הדף של הקבוצה הקבועה (P.build / P.cloners). */
  const fixedGroup = (MACHINES_ROLE === "build" || MACHINES_ROLE === "cloner") ? GROUPS.find((g) => g.role === MACHINES_ROLE) : null;
  if (fixedGroup) return groupPage(fixedGroup, 0);
  // ‏שורת המשנה של המוקאפ: "6 רשומים · 4 מחוברים · 1 דיסק אדום" — כל חלק רק כשהנתון שלו נקרא.
  const all = machinesScope(), reds = redDiskRows();
  const sub = [`${all.length} רשומים`];
  if (MACHINES_ROLE === "classroom") sub.push(`${GROUPS.filter((g) => g.role === "classroom").length} כיתות`);
  if (MONITOR_ROWS) sub.push(`${all.filter((m) => (monitorRow(m.mac) || {}).online).length} מחוברים`);
  if (reds && reds.length) sub.push(`${reds.length} ${reds.length === 1 ? "דיסק אדום" : "דיסקים אדומים"}`);
  const fwChanged = all.filter((m) => m.fw_changes > 0).length;
  const noShow = all.filter((m) => neverWoke(m)).length;   // ‏#1858 (מוקאפ 10)
  const pill = [noShow ? UI.pill("warn", `${noShow} ${NEVER_WOKE_HE}`) : "", fwChanged ? UI.pill("warn", `קושחה השתנתה ב-${fwChanged}`) : ""].filter(Boolean).join(" ");   // ‏#2080 (מוקאפ 06)
  const addRole = MACHINES_ROLE === "build" || MACHINES_ROLE === "cloner" ? `role:'${MACHINES_ROLE}'` : "";
  const actions = (isAdmin()
    ? `<button class="btn primary" onclick="openAddMachine({${addRole}})">+ מחשב</button>${!MACHINES_ROLE && classroomsOn() ? `<button class="btn" onclick="addGroupSheet()">+ כיתה</button>` : ""}<button class="btn" onclick="netDeviceAdd()">התקן ידנית</button>`
    : "") + `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`;
  const name = MACHINES_ROLE ? ROLE_PAGE_HE[MACHINES_ROLE] : "מחשבים";
  const header = UI.objHeader({ crumbs, icon: "machine", name, sub: esc(sub.join(" · ")), pill, actions, tabs: machinesTabs(), tab });
  const redTab = MACHINES_ROLE ? 1 : 2;
  const shrink = SHRINK_RECORDS == null || SHRINK_RECORDS.length ? shrinkRecordsCard() : "";   // #926 — רק כשיש מה להראות (או לא נקרא)
  const body = (!MACHINES_ROLE && tab === 1) ? seenDevicesCard() : tab === redTab ? diskFailuresCard() + shrink : neverWokeBanners(all) + machinesTableCard();
  return `<div class="page">${header}<div class="body">${body}</div></div>`;
}
function clearMachinesFilter() {
  MACHINES_FILTER = null;
  MACHINES_CLASS = null;
  MACHINES_ROLE = null;
  if (current === "machines") renderCurrent();
}
function openMachinesPage() { MACHINES_FILTER = null; MACHINES_CLASS = null; MACHINES_ROLE = null; selectPageById("machines"); }
/* צומת-אב בעץ: אותו דף מחשבים, ממוקד לתפקיד אחד (נדב 17/09: "חלון כמו של המחשבים
   אבל רק של כיתות / שיכפול / בנייה, בלי לשונית נראו ברשת"). */
function selectMachinesRole(role, el) {
  if (role === "classroom" && !classroomsOn()) return;
  MACHINES_ROLE = role; MACHINES_FILTER = null; MACHINES_CLASS = null; MCH.sel.clear();
  // ‏#1300 (console-full.html: "מחשבי בנייה" / "מחשבי שיכפול" הם עלים עם דף משלהם) — העלה עצמו מודגש
  if (el) selectPage(el, "machines"); else selectPageById("machines");
}
/* לחיצה על קבוצה בעץ: כל קבוצה → האובייקט שלה (כיתה — גל 3; בנייה/שיכפול — גל 3א). קבוצה
   שאינה רשומה ב-/groups → הטבלה מסוננת (#916). */
function selectMachinesGroup(groupId) {
  try { groupId = decodeURIComponent(groupId); } catch (e) {}
  const g = (GROUPS || []).find((x) => x.id === groupId);
  MACHINES_ROLE = null;
  if (g) { MACHINES_CLASS = groupId; MACHINES_FILTER = null; }
  else { MACHINES_FILTER = groupId; MACHINES_CLASS = null; }
  MCH.sel.clear();
  selectPageById("machines");
}
function openClass(gidEnc) {
  let gid = gidEnc; try { gid = decodeURIComponent(gidEnc); } catch (e) {}
  MACHINES_CLASS = gid; MACHINES_FILTER = null; MACHINES_ROLE = null; MCH.sel.clear();
  selectPageById("machines");
}

/* ---------- הקבוצה כאובייקט (class.md, cloners.md, builders.md) — groupPage מקבל קבוצה, והתוכן לפי role ---------- */
function groupTabs(g) {
  if (g.role === "classroom") return ["סיכום", "מחשבים", "סבבים"];
  if (g.role === "cloner" || g.role === "build") return [];   // #1485: P.cloners / P.build — דף אחד בלי לשוניות
  return ["סיכום", "מחשבים"];
}
function groupKpis(g, kids) {
  const s = groupSession(g.id);
  const seen = NET ? kids.filter((m) => { const n = netFor(m.mac); return n && n.last_seen && isToday(n.last_seen); }).length : null;
  const red = kids.reduce((n, m) => n + machineDiskFailures(m).length, 0);
  const reported = kids.filter((m) => Array.isArray(m.disks)).length;
  const waiting = kids.filter((m) => m.prompt), failed = s ? (s.members || []).filter((x) => x.state === "failed" || x.state === "lost") : [];   // #2603
  const care = waiting.length + red + failed.length;
  const careSub = [waiting.length ? `${waiting.length} ממתינים למפעיל` : "", red ? `${red} דיסקים אדומים` : "", failed.length ? `${failed.length} נכשלו בסבב` : ""].filter(Boolean).join(" · ");
  const disks = DISK_FAILURES == null ? UI.kpi({ cls: "", label: "דיסקים", value: "לא נקרא", sub: "רשימת הכשלים לא נטענה" })
    : red ? UI.kpi({ cls: "err", label: "דיסקים", value: red, unit: "אדומים", sub: esc(kids.filter((m) => machineDiskFailures(m).length).map(machineName).join(", ")) })
    : UI.kpi({ cls: reported ? "ok" : "", label: "דיסקים", value: reported ? "אין אדומים" : "לא דווחו", sub: `${reported} מתוך ${kids.length} דיווחו על דיסקים` });
  return UI.kpi({ cls: "", label: "מחשבים", value: kids.length, sub: seen == null ? "הרשת לא נקראה" : `${seen} נראו ברשת היום` })
    + (s ? UI.kpi({ cls: s.state === "failed" ? "err" : "info", label: s.state === "failed" ? "סבב נכשל" : "סבב פעיל", value: s.joined || 0, unit: `/ ${sessionExpected(s)}`, sub: `${esc(sessionImage(s))} · ${esc(sessionStateText(s))} · ${UI.link("לסבב", "selectPageById('deploy')")}` })
         : UI.kpi({ cls: "", label: "סבב פעיל", value: "אין", sub: g.role === "classroom" && classroomsOn() ? UI.link("הפץ לכיתה…", `deployToGroup('${encodeId(g.id)}')`) : "" }))
    + disks
    + UI.kpi({ cls: care ? "warn" : "", label: "דורש טיפול", value: care, sub: careSub || "אין ממתינים, אדומים או כשלים" });
}
/* ‏#980 §3: סבבי החדר שהסתיימו, מ-GET /room/history (מהחדש לישן). null = לא נקרא ≠ [] אין סבבים.
   ירוק רק כשנכתבו כל הכוננים שהוצהרו (ראיה מהשרת); סבב שנסגר לפני היעד — אפור. */
/* ‏stage 3 (console-full.html P.deploy "היסטוריה"): טבלה — אימג', נכתבו, משך, תוצאה (פיל), נפתח ע"י, תאריך.
   משך = closed_at − created_at, ו-"—" כשאחד מהם חסר (לא נמדד ≠ 0). תוצאה: נכשל (עם הסיבה) / הצליח כשנכתבו כל היעדים /
   "N מתוך M" כשנסגר לפני היעד. */
function roomRoundMinutes(h) {
  const s = (new Date(h.closed_at).getTime() - new Date(h.created_at).getTime()) / 1000;
  if (!h.created_at || !h.closed_at || !Number.isFinite(s) || s < 0) return "—";
  return s < 60 ? "פחות מדקה" : `${Math.round(s / 60)} דק'`;
}
/* ‏#1889: כמה זמן הסבב חיכה לאדם (‏h.waits) — שורת משנה בעמודת "מצב". פחות מדקה — לא מוצג; ‏null — לא נמדד. */
function roomRoundWaits(h) {
  const w = h.waits || {};
  const parts = [];
  if (w.smart_hold_s >= 60) parts.push(`חיכה ${Math.round(w.smart_hold_s / 60)} דק' לתשובות SMART`);
  if (w.smart_unreleased > 0) parts.push("נסגר בזמן המתנה לתשובת SMART");
  return parts.length ? `<span class="sub">${esc(parts.join(" · "))}</span>` : "";
}
function roomRoundResult(h) {
  if (h.state === "failed") return UI.pill("err", "נכשל") + `<span class="sub">${esc(h.failed_reason || "סיבה לא ידועה")}</span>`;
  if (h.target_drives > 0 && h.written_drives >= h.target_drives) return UI.pill("ok", "הצליח");
  /* ‏#980 §3: ‏stopped_by (מ-journal `room_close`) — "" = נעצר ולא נרשם מי; null/חסר = לא נעצר ב"עצור סבב". */
  const stop = h.stopped_by == null ? "" : `<span class="sub">${esc(h.stopped_by ? `נעצר ידנית על ידי ${h.stopped_by}` : "נעצר ידנית")}</span>`;
  return UI.pill("warn", `${h.written_drives} מתוך ${h.target_drives}`) + stop;
}
// #989: מספר הגלים שהיו — waits.waves; null = לא נמדד
function roomHistoryHtml() {
  if (ROOM_HISTORY == null) return UI.note("warn", "היסטוריית הסבבים לא נקראה");
  const active = roomRound();
  if (!ROOM_HISTORY.length && !active) return UI.note("info", "אין סבבים קודמים בחדר");
  const rounds = active ? [active, ...ROOM_HISTORY.filter((h) => h.id !== active.id)] : ROOM_HISTORY;
  /* #3185: שורה שנפתחת לסיכום: גל, מקלטים, דיסקים והחלטות המוח (memory_ui.js). ‏#3978 (נדב 21/11): עמודת הקצב והאיבוד
     ירדה, ו"הרשת" (roomNetCell) לבדה אומרת מה היה ברשת. */
  const mem = typeof memRoundDetail === "function";
  const cols = ["#", "אימג׳", "מחשבים", "נכתבו", "גלים", "משך", "מצב", "הרשת", "תאריך"];
  const rows = [];
  rounds.forEach((h, i) => {
    const live = active && h === active;
    const cells = [String(h.wave_number || rounds.length - i), esc(h.image_name || h.image_id || ""), String(h.machine_count ?? h.machines ?? "—"),
      `${h.written_drives || 0}/${h.target_drives || 0}`, live ? "—" : h.waits && Number.isFinite(h.waits.waves) ? String(h.waits.waves) : "—",
      live ? "פעיל" : esc(roomRoundMinutes(h)),
      live ? UI.pill("info", WAVE_HE[h.wave_state] || "פעיל") : roomRoundResult(h) + roomRoundWaits(h), roomNetCell(h, live),
      `<span class="mono">${esc(h.created_at ? (isToday(h.created_at) ? fmtClock(h.created_at) : fmtDate(h.created_at)) : "—")}</span>`];
    rows.push(mem && !live ? { attrs: memRoundRowAttrs(h), cells } : cells);
    if (mem && !live && MEM_OPEN_ROUND === h.id) rows.push({ html: memRoundDetail(h, cols.length) });
  });
  return UI.datagrid({ opt: [6, 7, 8], columns: cols, rows });
}
/* ציר הסבבים של קבוצה: הסבב הפעיל (/overview.session) + ההיסטוריה ("דורש API"). סבבי חדר המשכפלים —
   בדף ההפצה (roomHistoryHtml); דף המשכפלים לפי המוקאפ אינו מציג אותם (#1485). */
function groupRoundsCard(g, cls) {
  const s = groupSession(g.id);
  const events = [];
  if (s) events.push({ t: "עכשיו", cls: s.state === "failed" ? "err" : "info", text: `${esc(sessionImage(s))} · ${esc(sessionStateText(s))}, ${s.joined || 0}/${sessionExpected(s)} הצטרפו · ${UI.link("לסבב", "selectPageById('deploy')")}`, who: "" });
  const now = events.length ? UI.timeline(events) + `<div style="margin-top:12px"></div>` : "";
  const what = g.role === "classroom" ? "לכיתה" : "לקבוצה";
  const note = UI.note("info", `היסטוריית סבבים ${what} — <b title="השרת עדיין לא מספק סבבים סגורים לפי קבוצה">עדיין לא זמין</b> (היום רק ${UI.link("ביומן", "selectPageById('logs')")}).`);
  return UI.card({ title: g.role === "classroom" ? "סבבים של הכיתה" : "סבבים", cls, body: now + note });
}
/* הכיתה (class.md): KPI, הטבלה שטוחה, סבבים. */
function classView(g, kids, tab) {
  const gidEnc = encodeId(g.id), s = groupSession(g.id), classroom = g.role === "classroom";
  const seen = NET ? kids.filter((m) => { const n = netFor(m.mac); return n && n.last_seen && isToday(n.last_seen); }).length : null;
  const sub = [classroom ? "קבוצת כיתה" : "קבוצה קבועה", s && s.prefix ? `קידומת ${s.prefix}` : "", `${kids.length} ${kids.length === 1 ? "מחשב" : "מחשבים"}`, seen == null ? "" : `${seen} נראו היום`].filter(Boolean).join(" · ");
  const pill = s ? UI.pill(s.state === "failed" ? "err" : "info", `סבב ${sessionStateText(s)}`) : "";
  const actions = isAdmin() ? (classroom && classroomsOn() ? `<button class="btn primary" onclick="deployToGroup('${gidEnc}')">הפץ לכיתה…</button>` : "")
    + `<button class="btn" onclick="openAddMachine({group:'${gidEnc}'})">+ מחשב${classroom ? " לכיתה" : ""}</button>`
    + (classroom ? `<button class="btn" onclick="renameGroup('${gidEnc}')">שנה שם</button><button class="btn danger" onclick="deleteGroup('${gidEnc}')">מחק…</button>` : "") : "";
  let body;
  if (tab === 1) body = machinesTableCard(g);
  else if (tab === 2) body = groupRoundsCard(g, "c12");
  else body = `<div class="c12 kpis">${groupKpis(g, kids)}</div>` + machinesTableCard(g, "c8") + groupRoundsCard(g, "c4");
  return { sub, pill, actions, body };
}
function groupPage(g, tab = 0) {
  const kids = (MACHINES || []).filter((m) => machineGroupId(m) === g.id);
  const view = g.role === "cloner" ? clonersView(g, kids) : g.role === "build" ? buildersView(g, kids) : classView(g, kids, tab);
  /* ‏#1485: הקבוצות הקבועות הן הדפים "מחשבי בנייה" / "מחשבי שיכפול" של המוקאפ — אותו שם ושביל כמו העלה בעץ. */
  const fixed = g.role === "build" || g.role === "cloner", name = fixed ? ROLE_PAGE_HE[g.role] : g.label;
  const header = UI.objHeader({
    crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "מלאי" }, { label: "מחשבים", onclick: "openMachinesPage()" }].concat(fixed ? [{ label: name }] : [{ label: ROLE_GROUP_HE[g.role] || "קבוצות" }, { label: g.label }]),
    icon: g.role === "classroom" ? "group" : g.role === "build" ? "build" : "copy", name, sub: esc(view.sub), pill: view.pill,
    actions: view.actions + `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`, tabs: groupTabs(g), tab });
  return `<div class="page">${header}<div class="body">${view.body}</div></div>`;
}
function deployToGroup(gidEnc) {
  if (!classroomsOn() || !roomOperator()) return;
  let gid = gidEnc; try { gid = decodeURIComponent(gidEnc); } catch (e) {}
  if (roomRound() || (OVERVIEW && OVERVIEW.session)) { roundBusyNote(); return; }
  selectPageById("deploy");
  toast(`סבב כיתה ל"${groupLabel(gid)}" נפתח מדף ההפצה`);
}
async function wakeRoom() {
  try {
    const r = await post("/room/wake");
    toast(`WoL נשלח ל-${r.sent} מחשבים${r.failed ? `, ${r.failed} נכשלו` : ""}${(r.reasons || []).length ? " — " + r.reasons.join("; ") : ""}`, 6000);
  } catch (e) { toast("WoL נכשל: " + e.message); }
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
wakeRoom = guarded("wakeRoom", wakeRoom);   // ‏#2840: לחיצה כפולה = בקשה אחת

/* ---------- #954 גל 3א: מחשבי שיכפול (חדר השיכפולים) ומחשבי בנייה — הקבוצות הקבועות כאובייקטים ----------
   נבנה לפי docs/design/console-redesign/cloners.md ו-builders.md (מוקאפים מאושרים 17/09),
   על groupPage של גל 3. מקורות: /groups, /machines (drawer_count, disks, inventory, prompt),
   /room (round + machines[].drawer_list — מצב כל מגירה בזמן סבב), /disk-failures
   (#874/#890), /tasks (קליטות), /monitor/machines ("מחובר"), /net (IP, נראה).
   חריץ = "דיסק N · SATA N-1" (מוסכמת נדב: SATA 0 → דיסק 1; לעולם לא sd*). צבע:
   ירוק רק על SMART `ok` או "נכתב"; "לא נבדק" אפור, לא ירוק (עיקרון 5). כיבוי כולם
   (§1), היסטוריית סבבים (§3), שלבי הקליטה (§4, ‏/tasks.stage), מצב הדיסק לפני
   קליטה (§6, ‏/machines.last_capture + probe.ntfs), WoL למחשב (#984) ותיקיית
   הקליטה (#968) — מה-API. */
let ROOM = null;                          // ‏GET /room — null = לא נקרא (≠ חדר בלי סבב)
let ROOM_HISTORY = null;                  // ‏GET /room/history (#980 §3) — null = לא נקרא (≠ [] אין סבבים קודמים)
let ROOM_KEY = "";                        // חתימת התשובה האחרונה — רינדור מחדש רק על שינוי
let CAPTURE_TASKS_READ = false;           // ‏/tasks נקרא לפחות פעם אחת (‏[] ריק ≠ לא נקרא)
/* נדב 17/10: אין אנגלית על המסך. ‏`error` של מגירה מגיע מהסוכן כמחרוזת גולמית, והגולמי נשאר ב-tooltip (diskTitle).
   רוב הסיבות כבר בעברית; האנגלית שנשארה היא (א) הסיבות של `fanout.c` — ‏`fail_target` ו-`t->reason` — שעוטפות
   `_write_fail` (verdict.sh: "partition N: … (fanout: <סיבה>; partclone rc=N; <שורת partclone>)") ו-lc_judge (lccopy.sh);
   (ב) שגיאות מערכת-הפעלה שמגיעות כמות שהן מ-dd (writecheck.sh) ומשורת היומן האחרונה של partclone; (ג) שברי lcsnap.sh.
   הרשימה המלאה ומקורותיה: tests/drawer_error_he.test.cjs (שנופל אם נוספה סיבה ל-fanout.c בלי מיפוי).
   ‏DRAWER_ERROR_HE = ביטוי באנגלית (בגבולות מילה) → עברית; ‏DRAWER_ERROR_RE = סיבות עם מספר או שם בתוכן. שני הניסוחים שחופפים
   ל-`fail_reason_he` של מסך הכשל בסוכן (#1605) — שגיאת I/O ומקום בדיסק — זהים לו. מה שלא מופה — נחתך, ולא מוצג באנגלית. */
const DRAWER_ERROR_HE = {
  "queue overflow: target lost bytes": "הדיסק לא עמד בקצב — אבדו בייטים",
  "write error": "שגיאת כתיבה לדיסק",
  "stalled with no write progress": "הדיסק לא עמד בקצב — הכתיבה נתקעה והוא הוצא מהסבב",
  "stalled the stream (too slow to drain)": "הדיסק לא עמד בקצב — הוא עיכב את הזרם והוצא מהסבב",   // #1796
  "timed out waiting for the writer pipeline": "פג הזמן — צינור הכתיבה של המגירה לא נפתח",
  "could not open": "לא ניתן לפתוח את המגירה לכתיבה",
  "internal error (queue capacity invariant)": "תקלה פנימית בסוכן (תור הכתיבה) — לא תקלת דיסק",
  "empty stream": "הזרם ריק — לא התקבל אף בייט",
  "fsync failed": "שטיפת המאגר לדיסק נכשלה — ייתכן שחלק מהנתונים לא נשמר",
  "close failed": "סגירת הדיסק נכשלה — ייתכן שהבייטים האחרונים אבדו",
  "unknown": "סיבה לא ידועה",
  "dmsetup ls failed -- the views could not be checked": "לא ניתן היה לבדוק את העותקים בזיכרון",
  "rmmod brd failed": "פריקת דיסק הזיכרון נכשלה",
  "brd is still loaded": "דיסק הזיכרון עדיין טעון",
  "Input/output error": "שגיאת קריאה/כתיבה בדיסק",
  "No space left on device": "אין מספיק מקום בדיסק",
  "No such file or directory": "ההתקן לא נמצא",
  "Read-only file system": "הדיסק במצב קריאה בלבד",
  "Permission denied": "אין הרשאה לכתוב להתקן",
  "Device or resource busy": "ההתקן תפוס",
  "Invalid argument": "פרמטר לא תקין",
};
/* הארוך קודם: "internal error (…)" לפני כל שבר שהוא מכיל. גבול מילה לפני ואחרי — "ok" לא נתפס בתוך מילה. */
const DRAWER_ERROR_KEYS = Object.keys(DRAWER_ERROR_HE).sort((a, b) => b.length - a.length)
  .map((k) => [new RegExp("\\b" + k.replace(/[.*+?^$()|[\]\\/]/g, "\\$&") + "(?![A-Za-z])", "g"), DRAWER_ERROR_HE[k]]);
const DRAWER_ERROR_RE = [
  [/\b(short|long) stream \(got (\d+) of (\d+)\)/g, (_, k, a, b) => `הזרם ${k === "short" ? "קצר" : "ארוך"} מהצפוי — התקבלו ${a} מתוך ${b} בייט`],
  [/\bdmsetup remove \S+ failed/g, () => "הסרת עותק מהזיכרון נכשלה"],
  [/\b\S+ is still listed/g, () => "עותק בזיכרון עדיין קיים"],
  [/\bfanout: ok(?![A-Za-z])/g, () => "ההפצה הסתיימה בהצלחה, אך הכתיבה לדיסק נכשלה"],   // verdict.sh: fanout אמר ok, ו-partclone/zstd לא
  [/\bfanout: /g, () => ""],
  [/\b(?:dd|sgdisk|partclone): (?=[A-Za-z])/g, () => ""],   // שם הכלי שפותח הודעה באנגלית ("dd: error writing …")
  [/\bpartition (\d+)/g, (_, n) => `מחיצה ${n}`],
];
/* שמות כלים וקיצורים שהסוכן עצמו כותב בתוך משפט עברי (מאז #1503) — לא "אנגלית". */
const DRAWER_TECH = /\b(?:partclone|zstd|sgdisk|fanout|mkswap|mkfifo|ntfsresize|ntfsfix|ntfs|btrfs|xfs|dd|cmp|umount|blockdev|efibootmgr|openssl|swap|rc|dirty|gpt|esp|guid|smart|uefi|bios|secure boot|windows|linux|mib|gib|gb|mb|dsend|dfanout|dzstd|dpcl)\b/gi;
/* אנגלית = מילה לטינית (2+ אותיות) שאינה כלי מהרשימה ואינה מזהה (מזהה = יש בו ספרה, נקודה, קו נטוי או קו תחתון, או גיבוב הקסדצימלי). */
function drawerEnglish(piece) {
  return /[A-Za-z]{2,}/.test(piece.replace(/[A-Za-z0-9_./-]*[0-9_./][A-Za-z0-9_./-]*|\b[0-9a-f]{8,}\b/gi, " ").replace(DRAWER_TECH, " "));
}
function drawerErrorText(raw) {
  if (!raw) return "נכשל בכתיבה";
  let t = String(raw);
  for (const [re, he] of DRAWER_ERROR_KEYS) t = t.replace(re, he);
  // @ts-ignore -- #4187: overload mismatch tsc cannot see through
  for (const [re, fn] of DRAWER_ERROR_RE) t = t.replace(re, fn);
  /* מה שנשאר: חותכים כל קטע (בין מפרידים) שיש בו אנגלית, ואת המפריד שלפניו; סוגריים שנשארו לא מאוזנים — מתוקנים. */
  const bits = t.split(/(\s·\s|;\s|:\s|\s—\s|[()])/);
  let out = "", dropped = false;
  for (let i = 0; i < bits.length; i += 2) {
    if (drawerEnglish(bits[i])) { dropped = true; continue; }
    out += (out ? bits[i - 1] : "") + bits[i];   // המפריד שלפני קטע שנחתך (או לפני הראשון שנשאר) לא נשאר תלוי
  }
  let d = 0, bal = "";
  for (const c of out) { if (c === ")" && !d) continue; d += c === "(" ? 1 : c === ")" ? -1 : 0; bal += c; }
  out = (bal + ")".repeat(d)).replace(/\(\s*\)/g, "").replace(/\s+/g, " ").trim();
  if (!/[א-ת]/.test(out)) return "הכתיבה נכשלה — הפרטים בריחוף על הדיסק";
  return dropped ? `${out} — הפרטים בריחוף על הדיסק` : out;
}
function isolateDrawerAmounts(reason) {
  return reason.replace(/(שגיאת כתיבה אחרי |אין דיווח מהפיצול לאחר |הכתיבה נכשלה אחרי |איטי — |, מתחת לסף |, פחות מחצי מ-|איטי — דיסק מכני \(HDD\), נמדד )([0-9]+(?:\.[0-9]+)? (?:GB|MB\/s))\b/g, "$1\u2066$2\u2069");
}
function drawerDisplayError(d) {
  return isolateDrawerAmounts(d.error_short || drawerErrorText(d.error));
}
const DRAWER_STATE_HE = { writing: "כותב", done: "נכתב", failed: "נכשל", verifying: "מאמת", waiting: "ממתין", cancelled: "בוטל",
  skipped: "דולג", replacing: "ממתין להחלפה", asking: "ממתין להכרעת המפעיל" };   // #1386; #1861: every state the agent's target_set writes (smartgate.sh, drawergate.sh)
/* ‏#1805: הקריאה החוזרת מהדיסק אחרי הכתיבה. ‏`unverified` = אין רשימת בדיקה — הדיסק נכתב ולא נבדק מולה:
   כתום, במילים, לעולם לא ירוק "אומת". ‏`sampled` = מדגם (ברירת המחדל), ‏`verified` = הכול (`readback_full`);
   שניהם אפורים ושקטים. בלי השדה (סוכן ישן / השלב לא רץ) — כלום.
   כשל של הקריאה הוא `failed` עם הסיבה ב-`error` (drawerErrorText), לא שורה כאן. */
function readbackLine(d) {
  // ‏#1907 (נדב 22/10): הושלם, לא אומת — רשימת הבדיקה לא הורדה מהשרת אחרי כל הניסיונות; סיבה משלו, כתום.
  // ‏#2987 (מוקאפ 05/06, נדב 12/11): הנוסח הקצר של מסך המשכפל; ההסבר הארוך -- בריחוף.
  if (d.readback === "unverified" && d.readback_why === "list_not_fetched") return `<span class="dline warn" title="${esc(d.readback_reason || "רשימת הבדיקה לא הורדה מהשרת")}">הושלם · לא נבדק — רשימת הבדיקה לא הורדה</span>`;
  if (d.readback === "unverified") return `<span class="dline warn" title="${esc(d.readback_reason || "אין עדיין רשימת בדיקה לאימג'")}">הושלם · לא נבדק — הבדיקה אחרי הכתיבה לא רצה</span>`;
  // ‏#1864 (נדב 20/10): ברירת המחדל היא מדגם — "נבדק במדגם", לעולם לא "אומת" סתם.
  if (d.readback === "sampled") return `<span class="dline" title="${esc(d.readback_reason || "חלק מהבלוקים נקרא בחזרה מהדיסק ותאם לאימג'")}">הושלם · נבדק במדגם</span>`;
  if (d.readback === "verified") return `<span class="dline" title="כל הבלוקים נקראו בחזרה מהדיסק ותאמו לאימג'">הושלם · נבדק במלואו</span>`;
  return "";
}

function roomRound() { return ROOM && ROOM.round ? ROOM.round : null; }
function roomMachine(mac) { return ROOM && Array.isArray(ROOM.machines) ? ROOM.machines.find((x) => x.mac === mac) || null : null; }
/* ‏#1366 (נדב 13/10): `fail` = מה שעוצר BIOS של HP על "SMART error, press F1" — שורת הבריאות
   FAILED, או 198/197 מעל 0. ‏#1580 (נדב 17/10): **אדום** — נכתב רק באישור מפורש, בלי תשובה מדלג. */
/* ‏#1798: סימן "כתיבה לא הושלמה" שעל הדיסק (hello `write_mark`, ‏agent/lib/writemark.sh) — כתום:
   אסור כמקור, מותר כיעד. ‏`unchecked` = הסימן לא נקרא — "לא נבדק", לעולם לא "תקין". */
const WRITE_MARK_HE = "כתיבה לא הושלמה — לא שמיש";
const SMART_REASON_HE = { health_failed: "בדיקת הבריאות נכשלה", pending_sectors: "סקטורים ממתינים (197)", uncorrectable: "סקטורים שלא ניתנים לתיקון (198)", media_readonly: "הבקר נעל את הדיסק לקריאה בלבד (NVMe)", health_unread: "ה-SMART לא נקרא — ה-BIOS עלול לעצור ב-F1", f1_observed: "נצפה F1 בהדלקה" };   // #1921: 197/198 orange; NVMe read-only red; #2078: SMART unread red; #1858: a mark by serial (f1_marks.py), red but not a SMART word
/* #1861: the rest of smart.sh's reason words (unchecked) -- with SMART_REASON_HE and FAILURE_CAUSE_HE, every
   word the agent or the server puts in `reason` has Hebrew (tests/test_reasons_he_1861.py). Same words as smart.sh
   smart_reason_he and native-gui smart_reason_text. */
const SMART_UNCHECKED_HE = { no_health: "הדיסק אינו מדווח על בריאות", no_smartctl: "כלי בדיקת SMART חסר בסביבת האתחול", timeout: "כלי בדיקת SMART לא ענה בזמן",
  open_failed: "כלי בדיקת SMART לא הצליח לפתוח את הדיסק", no_smart: "הדיסק אינו תומך ב-SMART", ro_unread: "לא נקרא אם הדיסק במצב קריאה בלבד",
  cmd_failed: "פקודת SMART לדיסק נכשלה", no_attrs: "הדיסק לא החזיר טבלת מאפייני SMART",   /* #1903 */
  no_table: "טבלת הידע של SMART חסרה — לא נבדק",
  standby: "הדיסק במצב המתנה ולא הוער לבדיקת SMART" };   /* #1775: smartctl -n standby */
/* #1859 (Nadav 20/10): the orange -- smart.sh SMART_WARN_REASONS; the learned ones are server/disks/smart_history.py LEARNED_HE. */
const SMART_WARN_HE = { critical_rose: "מאפיין קריטי עלה מאז הסבב הקודם — להחליף את הדיסק", downshift_rose: "ירידות מהירות SATA (183) עלו מאז הסבב הקודם",
  timeout_rose: "פקודות שנתקעו (188) עלו מאז הסבב הקודם", hot: "הדיסק התחמם בכתיבה בסבב הקודם", reported_uncorrectable: "שגיאות שלא תוקנו (187)",
  reallocated: "סקטורים שהועברו (5)", realloc_event: "אירועי העברה (196)", spin_retry: "ניסיונות סיבוב חוזרים (10)", ssd_worn: "הדיסק שחוק — 90% או יותר",
  spare_exhausted: "הרזרבה של הדיסק נגמרה",
  /* #1921 (Nadav 20/10): the knowledge table's orange -- smart.sh smart_reason_he, the same sentences */
  hot_now: "הדיסק חם מעבר לסף שלו עכשיו — לבדוק אוורור", bad_blocks: "הדיסק מצא בלוקים פגומים בזמן עבודה (183)",
  unc_logged: "ביומן הדיסק יש קריאה שלא תוקנה (UNC)", media_errors: "הדיסק דיווח על שגיאות נתונים שלא תוקנו (NVMe)",
  program_fail: "הזיכרון של ה-SSD נכשל בכתיבה או במחיקה", data_path: "שגיאות בנתיב הנתונים בתוך הדיסק",
  selftest_failed: "הבדיקה העצמית האחרונה של הדיסק נכשלה", nvme_reliability: "הבקר מדווח שהאמינות של הדיסק נפגעה (NVMe)" };
function smartReasonHe(r) { return SMART_REASON_HE[r] || FAILURE_CAUSE_HE[r] || SMART_UNCHECKED_HE[r] || SMART_WARN_HE[r] || "סיבה לא מוכרת"; }
function smartF1Text(reason) {
  if (reason === "readonly") return FAILURE_CAUSE_HE.readonly;   // #1742: red like SMART fail, but no F1 and no SMART
  if (reason === "media_readonly") return SMART_REASON_HE.media_readonly;   // #1921: NVMe -- red, no F1
  if (reason === "health_unread") return SMART_REASON_HE.health_unread;   // #2078: not read -- not "the health check failed"
  if (reason === "f1_observed") return SMART_REASON_HE.f1_observed;   // #1858: seen on the BIOS's F1 stop -- not "SMART תקול"
  return `ה-BIOS יעצור ב-F1 — SMART: ${SMART_REASON_HE[reason] || reason || "תקלה"}`;
}
/* #2848 (נדב 11/11): המילה של הכתום — אותה בקונסולה ובמשכפל (native-gui: chip_he/smart_chip). */
const SMART_HALF_HE = "SMART חצי תקין";
/* #2948 (נדב 01/12, מוקאפ ב' פריט 6): המשפט על אחוז השחיקה של דיסק כתום -- אותו משפט בדיוק כמו smart.sh (smart_wear_he) והגואי
   (smart_reason_text_w). האחוז מגיע מהסוכן (`smart_wear_pct` ב-hello); לא נמדד = אין משפט, לעולם לא "0%". הסף נשאר 90% (נדב 15/11). */
function smartWearHe(pct) {
  return Number.isInteger(pct) && pct >= 1 && pct <= 100 ? `שחיקה ${pct}% — עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר.` : "";
}
function smartText(d) {
  if (d.smart === "ok") return "SMART תקין";
  if (d.smart === "warn") return d.smart_reason ? `${SMART_HALF_HE} — ${smartReasonHe(d.smart_reason)}` : SMART_HALF_HE;   // #1859: why orange
  if (d.smart === "fail") return smartF1Text(d.smart_reason);   // #1580: red, never written
  if (d.smart === "failed_last") return "נכשל בשיכפול הקודם";
  /* #2706: the machine did not read SMART since it booted (a cloner woken into a round sends its one hello
     first) -- what the last round read is said beside it, with when; never as the disk's word of now */
  const r = d.smart_round;
  if (r && ["ok", "warn", "fail"].includes(r.verdict))
    return `SMART לא נבדק מאז שהמכונה עלתה · בסבב (${fmtWhen(r.at)}): ${smartText({ smart: r.verdict, smart_reason: r.reason })}`;
  return "SMART לא נבדק";
}
/* #1859 (Nadav 20/10): every SMART attribute of a disk, in Hebrew (server/disks/smart_names.py), the critical
   ones marked, and what rose since this serial's previous round -- a critical one adds "להחליף את הדיסק".
   No previous round is "אין עדיין השוואה", never "stable". Fetched when the machine's panel opens. */
const SMART_ATTRS = {};
function loadSmartAttrs(mac, rerender) {
  if (SMART_ATTRS[mac]) return;
  SMART_ATTRS[mac] = { loading: true };
  api("/machines/" + encodeId(mac) + "/smart").then((v) => { SMART_ATTRS[mac] = v; }, (e) => { SMART_ATTRS[mac] = { error: e.message }; }).then(rerender);
}
function smartAttrRow(a) {
  const marks = [];
  if (a.critical) marks.push(`<span class="n-chip w">קריטי</span>`);
  if (a.rose_by != null) marks.push(`<span class="n-chip ${a.critical ? "d" : "w"}">עלה ב-${ltr(String(a.rose_by))} מאז הסבב הקודם${a.critical ? " — להחליף את הדיסק" : ""}</span>`);
  if (a.failing_now) marks.push(`<span class="n-chip d">בסף היצרן</span>`);
  const nums = a.value != null ? `${ltr(String(a.value))} / ${ltr(String(a.worst ?? "—"))} / ${ltr(String(a.thresh ?? "—"))}` : "—";
  const name = `${esc(a.name_he)}${a.known ? "" : ` <span class="muted">(${esc(a.note_he)})</span>`}`;
  return `<tr><td class="mono">${esc(String(a.id))}</td><td title="${esc(a.note_he)}">${name}${a.vendor ? ` <span class="cap mono">${esc(a.vendor)}</span>` : ""}</td>`
    + `<td>${nums}</td><td class="mono">${a.raw != null ? ltr(String(a.raw)) : "—"}</td><td>${marks.join(" ")}</td></tr>`;
}
function smartAttrsHtml(mac, d) {
  const all = SMART_ATTRS[mac];
  if (!all || all.loading) return `<div class="muted">טוען את מאפייני ה-SMART…</div>`;
  if (all.error) return UI.note("warn", "מאפייני ה-SMART לא נקראו: " + esc(all.error));
  const one = (all.disks || []).find((x) => (d.serial && x.serial === d.serial) || x.dev === d.dev);
  if (!one || !one.read) return `<div class="muted">SMART לא נקרא מהדיסק הזה — לא נבדק</div>`;
  const head = one.compared ? `<div class="cap">הושווה לסבב הקודם (${esc(fmtWhen(one.previous_at))})${one.learned ? ` · <b>${esc(smartReasonHe(one.learned))}</b>` : ""}</div>`
    : `<div class="cap">${esc(all.no_history_he || "אין עדיין השוואה")}</div>`;
  // #2705: the machine did not read SMART since it booted -- the table is the last round's reading, said so
  const from = one.read_from === "round" ? `<div class="cap">נקרא בסבב (${esc(fmtWhen(one.read_at))}) — המכונה לא קראה SMART מאז שעלתה</div>` : "";
  // #1921 (Nadav 20/10): the hardware table's notes (server/disks/smart_names.py, the agent's hw-issues.tsv) -- the
  // cable or the drawer, said beside the disk and never as its colour
  const hw = (one.hw || []).map((h) => UI.note("warn", `הערת חומרה (מגירה/כבל — לא הדיסק): ${esc(h.he || h.word)}`)).join("");
  return hw + `<details class="smart-attrs"><summary>כל מאפייני ה-SMART (${one.attributes.length})</summary>${from}${head}`
    + `<table class="n-tbl smart-attrs-tbl"><thead><tr><th>מזהה</th><th>שם</th><th>ערך / הכי נמוך / סף</th><th>גולמי</th><th></th></tr></thead><tbody>`
    + one.attributes.map(smartAttrRow).join("") + `</tbody></table></details>`;
}
/* מכונה · דיסק N · SATA N-1 של רשומת כשל (#874). */
function failureWhere(f) {
  const m = findMachine(f.mac);
  if (f.port == null) return m ? machineName(m) : f.mac;
  const mapped = m && failureSlot(m, f) != null;
  return (m ? machineName(m) : f.mac) + ` · ${m ? failureLabel(m, f) : `SATA ${f.port - 1}`}${mapped ? ` · SATA ${f.port - 1}` : ""}`;
}
function groupFailures(kids) {
  const macs = new Set(kids.map((m) => m.mac));
  const serials = new Set(kids.flatMap((m) => (m.disks || []).map((d) => d.serial).filter(Boolean)));
  return (DISK_FAILURES || []).filter((f) => f.cause !== "cable" && (macs.has(f.mac) || (f.serial && serials.has(f.serial))));
}
/* החריצים של משכפל, לפי "דיסק N". בסבב — drawer_list מ-/room (מצב, בייטים, SMART,
   CRC לכל מגירה); בלי סבב — /machines[].disks[] (dev, size, model, serial, port, smart).
   ‏#1485: השורות לפי המיפוי (driveRows) — דיסק 1..N, ואחריהם כונן שאינו ממופה (‏n=null,
   "SATA n (לא ממופה)") וכונן CD/DVD. כונן לא ממופה אינו מוסתר ואינו מקבל מספר מנוחש. */
function machineSlots(m) {
  const rm = roomMachine(m.mac);
  const live = !!(roomRound() && rm && Array.isArray(rm.drawer_list));
  const src = live ? rm.drawer_list : m.disks;
  const mm = rm && Array.isArray(rm.drawer_slots) ? { ...m, drawer_slots: rm.drawer_slots } : m;
  const fails = machineDiskFailures(m, true);
  const slots = driveRows(mm, src).map((r) => ({ ...r, live: live && r.disk ? r.disk : null, fail: r.optical ? null : rowFailure(m, r, fails) }));
  return { slots, live, declared: true };
}
/* צבע החריץ (#1580; ‏#2848, נדב 11/11): אדום = SMART תקול / נכשל בסבב / קריאה בלבד / קישור SATA איטי /
   בעיית SATA (‏`sata_issues` מה-hello: הקישור התאפס / המגירה התנתקה) / כתיבה איטית (#447) — לא יעד, כן מקור. כתום = SMART חצי תקין / נכשל בשיכפול הקודם. כל השאר (עליית CRC,
   ממצאי למידה, איטי לדגם) — הערה ב-title, לא צבע. > כחול (כותב/מאמת) > ירוק > אפור (לא נבדק) · מקווקו = ריק. */
const SATA_ISSUE_HE = { link_reset: "הקישור למגירה התאפס", drawer_gone: "המגירה התנתקה בזמן העבודה" };   // hw-issues.tsv
function sataIssues(d) {
  return Array.isArray(d.sata_issues) ? d.sata_issues.filter((w) => w in SATA_ISSUE_HE) : [];
}
function sataText(d) {
  return sataIssues(d).map((w) => SATA_ISSUE_HE[w]).join(" · ");
}
/* ‏#3666 (נדב 18/11, אפיק #3653): הצבע של דיסק, האם מותר להעתיק ממנו וכתוב עליו, והסיבה — **לא נקבעים כאן**. המוח
   (‏`server/brain/diskcolor.py`, ‏K3/DISK_COLOR) מסווג ושולח אותם מוכנים: ‏`drawer_list[].rule` מ-/room ו-`disks[].rule` מ-/machines
   (אדום: לא יעד, כן מקור; צהוב: לא מקור, כן יעד; ‏"איטי" — רק של הסבב הזה). הקונסולה מציגה: אין כאן טבלה, אין עותק של המשפטים,
   ואין "אם ה-SMART תקין אז ירוק". דיסק בלי `rule` לא עבר דרך המוח — **לא נבדק** (אפור), לעולם לא ירוק (עיקרון 5). */
const CRC_ROSE_HE = "שגיאות CRC עלו בשיכפול האחרון — כבל או מגירה חשודים";   // #2848: the one wording
// כמו שורת "לא נבדק" של הטבלה: מותר, ולא ירוק -- השרת הוא השער בפתיחת סבב
const NOT_CHECKED_RULE = { color: "grey", source: true, target: true, reason: null, source_reason: null, target_reason: null,
  reasons: [], by: null, no_decision: true };
function slotRule(s) {
  const r = s.disk && s.disk.rule;
  return r && typeof r === "object" && typeof r.color === "string" ? r : NOT_CHECKED_RULE;
}
function slotClass(s) {
  if (!s.disk) return "empty";
  const d = s.disk;
  if (d.state === "failed" && !drawerPulled(d)) return "err";   // נכשל בסבב הזה -- האדום של הסבב עצמו; #3209: נשלף אינו פסק דין
  const c = slotRule(s).color;   // #2848: red > yellow > orange
  if (c === "red") return "err";
  if (c === "yellow") return "yel";
  if (c === "orange") return "warn";
  if (drawerPulled(d)) return "";   // #3209: grey -- neither "run" nor "ok" (nothing is being written, and it was not read back)
  if (d.state === "writing" || d.state === "verifying") return "run";
  if (c === "green" || d.state === "done") return "ok";   // #3666: green is the brain's word (rule.color), not "smart is ok"
  return "";
}
/* #2050 (mockup 07, Nadav 24/10): how loud a drawer row is -- presentation only. The colour is
   slotClass's (#1580/#1859/#2033) and the existing driver / done-with-a-warning signals, the
   severe one wins; green only on positive evidence that the disk was written AND read back
   (readback verified or sampled, #1805/#1864) -- healthy SMART or "done" alone is not that. */
function bayEmphasis(s) {
  const d = s.disk;
  if (!d || s.optical || d.state === "cancelled" || d.cancelled_round || (d.state === "writing" && d.cancel)) return "";   // #1386: cancelled/cancelling are grey, as on the GUI
  const colour = slotClass(s), drv = d.drivers ? driversTone(d.drivers) : "";
  const done = d.state === "done" || (!!s.live && !d.state && d.fresh === false && !d.skipped_red);
  if (colour === "err" || drv === "bad") return " bay-emphasis err";
  if (colour === "yel") return " bay-emphasis yel";   // #2848: yellow -- its own colour, not SMART's orange
  if (colour === "warn" || drv === "warn" || (done && (d.error || d.readback === "unverified"))) return " bay-emphasis warn";
  return done && (d.readback === "verified" || d.readback === "sampled") ? " bay-emphasis ok" : "";
}
/* ‏#432: קישור ה-SATA של מגירה — ב-/room עם `link_state` מהשרת, ב-/machines (בלי סבב) רק
   המספרים מה-hello. ‏null = לא נקרא: "לא ידוע", לעולם לא תקין (עיקרון 5).
   #3591 (נדב 17/11): המהירות (1.5, 3.0, 6.0) היא **מידע** -- לא אדום, לא חוסמת, ובלי "לבדוק כבל". */
function linkText(d) {
  if (d.link_gbps == null) return "קישור SATA לא ידוע";
  const f = (x) => Number(x).toFixed(1);
  return `קישור ${f(d.link_gbps)}${d.link_max_gbps != null ? ` מתוך ${f(d.link_max_gbps)}` : ""} Gb/s`;
}
/* #1033: מלבן הדיסק בגריד מציג רק שתי שורות — "דיסק N" והקיבולת. כל
   השאר (דגם, מספר סידורי, SATA, SMART, סיבת כשל) עובר ל-title (tooltip)
   ולמגירה (disksHtml) שלא השתנתה. */
function diskTitle(m, s, d) {
  if (s.optical) return ["כונן CD/DVD", rowConn(s), s.optical.model || "", s.n != null ? `ממופה כדיסק ${s.n} — לא יעד` : ""].filter(Boolean).join(" · ");
  if (!d) return `דיסק ${s.n} · ${rowConn(s)} · ${m.disks == null ? "לא דווח" : "ריק"}`;
  /* ‏#704: מלבן עם שם — ה-tooltip פותח ב"דיסק N", כדי שהמספר לא ייעלם. */
  const parts = [s.n != null && slotName(m, s.n, d) ? `דיסק ${s.n}` : "", s.n != null ? rowConn(s) : `${rowConn(s)} — לא ממופה לאף דיסק`, d.set_text || "", d.model || "", d.serial || ""].filter(Boolean);   // #1857: "קוריאים · xx-7" -- איזה דיסק לשלוף
  if (s.fail) parts.push(s.fail.cause === "cable" ? cableDrawerText(s.n != null ? slotLabel(m, s.n, d) : slotName(m, null, d)) : `נכשל בשיכפול הקודם ${fmtDate(s.fail.at)} · ${failureCauseText(s.fail)}`);   // #3008   // #1580: orange
  else if (drawerPulled(d)) parts.push(PULLED_HE);   // #3209
  else if (d.state === "failed") parts.push(`נכשל בסבב${d.error ? " — " + isolateDrawerAmounts(d.error) : ""}`);
  if (s.live && d.state && d.state !== "failed") parts.push(DRAWER_STATE_HE[d.state] || d.state);
  // #2848 (מוקאפ disk-colors, נדב 11/11): CRC רק כשהמונה עלה — בנוסח אחד, הערה ולא צבע
  if ((d.crc_delta != null && d.crc_delta > 0) || d.crc_rise > 0) parts.push(CRC_ROSE_HE);
  if (d.link_state || "link_gbps" in d) parts.push(linkText(d));            // ‏#432: רשומה שנושאת קישור (גם "לא ידוע")
  if (sataIssues(d).length) parts.push(sataText(d));   // #2848: red -- the words of the hello
  for (const w of (slotRule(s).reasons || []).filter((x) => x.word === "write_slow")) parts.push(w.he);   // #2848: red -- in this round only; the brain's sentence (#3666)
  if (d.learned_he) parts.push(d.learned_he);   // #1844: what the server learned on this connection / disk (text from the server)
  if (d.model_speed && d.model_speed.text_he) parts.push(d.model_speed.text_he);   // #1845: slower than the usual for its model
  if (d.write_mbps != null) parts.push(`כתיבה לפני הגל: ${ltrPlain(d.write_mbps + " MB/s")}`);       // #1366: null = not measured, never shown as 0
  if (s.live && d.state === "writing" && d.stalled_s != null && d.stalled_s >= 60) parts.push(`ללא תזוזה ${d.stalled_s} ש'`);
  if (s.live && d.drivers) parts.push(driversOutcomeText(d.drivers));   // ‏#1269: ‏null = השלב לא רץ על המגירה
  if (!s.fail) parts.push(smartText(d));
  if (d.smart_learned) parts.push(smartReasonHe(d.smart_learned));   // #1859: what the server learned since the previous round
  else if (d.smart_compared === false) parts.push("SMART: אין עדיין השוואה לסבב קודם");
  return parts.join(" · ");
}
/* ‏#1269: drawer_list[].drivers — הונחו / לא הונחו (השחזור עצמו הושלם) / דולגו. ‏#1331 (מוקאפ
   מאושר 17/10, גרסה 2): אותן מילים מתחת לכל דיסק בדף החדר (roundDskHtml) וב-tooltip. */
/* ‏#1331 T8 — לינוקס: ‏`drivers.linux` (docs/architecture/interfaces.md סעיף 4/17) — מה בדיקת ה-initramfs מצאה ביעד לינוקס.
   רק ‏generic הוא ראיה שהדיסק יעלה על בקר אחר (אפור); ‏hostonly / unsupported / failed = כתום ("לא נבדק" אינו
   "תקין", עיקרון 5); ‏skipped עם unknown_bus נאמר בגלוי. אותן מילים כמו lc_bay_linux ב-lcbay.c
   (tests/test_linux_drivers_line_1331.py שומר שהן לא נסחפות). השורה מחליפה את "האימג' אינו Windows". */
function linuxDriversText(l) {
  const why = l.error || l.reason || "סיבה לא ידועה", mod = l.module ? ` (${l.module})` : "";
  if (l.state === "generic") return `לינוקס: קובץ האתחול כולל את מודול הדיסק${mod} — נבדק, הדיסק אמור לעלות גם על בקר אחר`;
  if (l.state === "hostonly") return "לינוקס: קובץ האתחול כולל רק את בקר הדיסק של המחשב המקורי — עלול לא לעלות כאן";
  if (l.state === "unsupported") return `לינוקס: קובץ האתחול לא נבדק (${why}) — לא ידוע אם הדיסק יעלה כאן`;
  if (l.state === "failed") return `לינוקס: בדיקת קובץ האתחול נכשלה — ${why} · לא ידוע אם הדיסק יעלה כאן`;
  if (l.state === "skipped" && l.reason === "unknown_bus") return "לינוקס: סוג החיבור של הדיסק לא מוכר — קובץ האתחול לא נבדק";
  return `לינוקס: בדיקת קובץ האתחול דולגה — ${why}`;
}
