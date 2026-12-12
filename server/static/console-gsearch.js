/* #2475 (פרוסה 5 של פיצול console.js, בלי שינוי התנהגות): החיפוש הגלובלי של שורת החיפוש העליונה (#554) — נחתך כמות שהוא מ-console.js, בלי שינוי.
   נטען מיד אחרי console.js (index.html), כמו console-wol.js: כל הסמלים נקראים רק בזמן ריצה (מאזיני input/keydown/focus ב-init, ‏`typeof GS` באיפוס מעבר שרת), לא בזמן הטעינה.
   `doGlobalSearch` ו-`searchQuery` (סינון העמוד הנוכחי) נשארו ב-console.js: הם גם נקראים ממקומות אחרים. */

/* ---------- ‏#554: חיפוש גלובלי (שורת החיפוש העליונה) ----------
   הכרעת נדב 11/10: החיפוש חוצה את המערכת — אימג'ים, מחשבי בנייה/שיכפול, משתמשים, שרתי משנה ודפים.
   בלי API חדש: הנתונים הם הרשימות שהקונסולה כבר טוענת (IMAGES/MACHINES/USERS/BRANCH_NODES); מה שעוד לא נטען נקרא
   פעם אחת מאותם נתיבים. ההרשאה לפי pageAllowed/isAdmin — מפעיל הפצה (deploy) רואה אימג'ים ודפים מותרים בלבד.
   היומן אינו נכלל (החלטה פתוחה). השורה הראשונה תמיד "סנן בעמוד הנוכחי" — ההתנהגות הישנה, בלחיצה או Enter. */
const GS = { items: [], active: 0, loading: 0, failed: [] };
const GS_LIMIT = 6;
function gsHit(q, ...fields) { return fields.some((f) => String(f == null ? "" : f).toLowerCase().includes(q)); }
function globalSearchGroups(value) {
  const q = String(value || "").trim().toLowerCase();
  if (!q || !ME) return [];
  const out = [];
  const add = (title, rows) => { if (rows.length) out.push({ title, rows: rows.slice(0, GS_LIMIT) }); };
  add("אימג'ים", (IMAGES || []).filter((i) => gsHit(q, i.name, i.id))
    .map((i) => ({ label: i.name || i.id, sub: i.id, go: () => openImageDetail(encodeId(i.id)) })));
  if (isAdmin()) {
    const buildOrCloner = (m) => ["build", "cloner"].includes(machineRole(m));
    add("מחשבים", (MACHINES || []).filter((m) => buildOrCloner(m) && gsHit(q, machineName(m), m.mac))
      .map((m) => ({ label: machineName(m) || m.mac, sub: m.mac, go: () => openMachineDetail(m.mac) })));
    add("משתמשים", (USERS || []).filter((u) => gsHit(q, u.username))
      .map((u) => ({ label: u.username, sub: u.role === "admin" ? "מנהל" : "מפעיל הפצה", go: () => selectPageById("permissions") })));
  }
  if (pageAllowed("branches") && typeof BRANCH_NODES !== "undefined") {
    add("שרתי משנה", (BRANCH_NODES || []).filter((n) => gsHit(q, n.name, n.id))
      .map((n) => ({ label: n.name || n.id, sub: n.url || "", go: () => selectPageById("branches") })));
  }
  add("דפים", Object.keys(pages).filter((id) => pageAllowed(id) && gsHit(q, pages[id].title, pages[id].crumb))
    .map((id) => ({ label: pages[id].title, sub: "", go: () => selectPageById(id) })));
  return out;
}
/* ‏"נקרא" ≠ "ריק": רשימה שלא נטענה מסומנת ב-GS.failed ומוצגת בשם, לא נעלמת בשקט (עיקרון 5). */
function gsEnsureData() {
  if (!ME) return;
  const need = [];
  if (!IMAGES) need.push(["אימג'ים", () => api("/images"), (v) => { if (Array.isArray(v)) IMAGES = v; else throw new Error("bad"); }]);
  if (isAdmin()) {
    if (!MACHINES || !GROUPS) need.push(["מחשבים", () => Promise.all([api("/machines"), api("/groups")]), (v) => { MACHINES = v[0]; GROUPS = v[1]; }]);
    if (!USERS) need.push(["משתמשים", () => api("/users"), (v) => { USERS = v; }]);
    if (pageAllowed("branches") && typeof BRANCH_NODES !== "undefined" && !(BRANCH_NODES && BRANCH_NODES.length))
      need.push(["שרתי משנה", () => api("/storage-nodes"), (v) => { BRANCH_NODES = v; }]);
  }
  GS.failed = GS.failed.filter((n) => !need.some((x) => x[0] === n));
  for (const [name, get, put] of need) {
    GS.loading++;
    // @ts-ignore -- #4187: call of a value tsc does not know is callable
    get().then(put).catch(() => { GS.failed.push(name); })
      .then(() => { GS.loading--; gsRender(); });
  }
}
function gsRender() {
  const panel = document.getElementById("gsPanel"), input = document.getElementById("globalSearch");
  if (!panel || !input) return;
  const value = input.value || "";
  if (!value.trim()) { gsClose(); return; }
  const groups = globalSearchGroups(value);
  const items = [{ label: "סנן בעמוד הנוכחי: " + value.trim(), sub: "", go: () => doGlobalSearch(value), filter: true }];
  const row = (it, i) => `<div class="gs-item${i === GS.active ? " active" : ""}" role="option" id="gsOpt${i}" aria-selected="${i === GS.active}" data-gs="${i}"><span class="gs-label">${esc(it.label)}</span>${it.sub ? `<span class="gs-sub">${esc(it.sub)}</span>` : ""}</div>`;
  let html = row(items[0], 0);
  for (const g of groups) {
    html += `<div class="gs-group" role="presentation">${esc(g.title)}</div>`;
    for (const it of g.rows) { items.push(it); html += row(it, items.length - 1); }
  }
  if (!groups.length) html += `<div class="gs-empty" role="status">${GS.loading ? "טוען…" : "אין תוצאות"}</div>`;
  if (GS.failed.length) html += `<div class="gs-empty" role="status">לא נקרא: ${esc(GS.failed.join(", "))} — התוצאות חלקיות</div>`;
  GS.items = items;
  GS.active = Math.min(GS.active, items.length - 1);
  panel.innerHTML = html;
  panel.hidden = false;
  input.setAttribute("aria-expanded", "true");
}
function gsClose() {
  const panel = document.getElementById("gsPanel"), input = document.getElementById("globalSearch");
  if (panel) { panel.hidden = true; panel.innerHTML = ""; }
  if (input) input.setAttribute("aria-expanded", "false");
  GS.items = []; GS.active = 0;
}
function gsInput(value) {
  GS.active = 0;
  if (!String(value).trim()) { doGlobalSearch(""); gsClose(); return; }
  gsEnsureData();
  gsRender();
}
function gsPick(i) {
  const it = GS.items[i];
  if (!it) return;
  const input = document.getElementById("globalSearch");
  if (it.filter) { gsClose(); it.go(); return; }
  if (input) input.value = "";
  if (searchQuery) doGlobalSearch("");
  gsClose();
  it.go();
}
function gsKeydown(e) {
  if (!GS.items.length) return;
  const n = GS.items.length;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    GS.active = (GS.active + (e.key === "ArrowDown" ? 1 : n - 1)) % n;
    gsRender();
    const opt = document.getElementById("gsOpt" + GS.active);
    if (opt && opt.scrollIntoView) opt.scrollIntoView({ block: "nearest" });
  } else if (e.key === "Enter") { e.preventDefault(); gsPick(GS.active); }
  else if (e.key === "Escape") { gsClose(); }
}
