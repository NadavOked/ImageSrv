"use strict";

function machineGroupId(m) {
  return (m && (m.group || m.group_id)) || "";
}

function groupLabel(id) {
  const g = (GROUPS || []).find((x) => x.id === id);
  return g ? g.label : (id || "—");
}

function findMachine(mac) {
  if (mac == null || mac === "") return null;
  try { mac = decodeURIComponent(mac); } catch (e) {}
  const want = String(mac).toLowerCase();
  return (MACHINES || []).find((m) => String(m.mac || "").toLowerCase() === want) || null;
}

function sortMachinesBySuffix(list) {
  return list.slice().sort((a, b) => {
    const sa = String(machineName(a));
    const sb = String(machineName(b));
    const na = /^\d+$/.test(sa);
    const nb = /^\d+$/.test(sb);
    if (na !== nb) return na ? 1 : -1;
    if (na && nb) return Number(sa) - Number(sb);
    return sa.localeCompare(sb, "en", { sensitivity: "base", numeric: true });   // ‏#3123: משכפל-2 לפני משכפל-10
  });
}

function sidebarChildOpen(tree) {
  const wasOpen = {};
  tree.querySelectorAll(":scope > .inventory-children").forEach((el) => {
    wasOpen[el.id] = !(el.hasAttribute("hidden") || el.style.display === "none");
  });
  return wasOpen;
}

/* ‏#1179: עצי-המשנה (קבוצות ומחשבים, תיקיות ואימג'ים, כרטיסי רשת) — אותן פונקציות.
   בהקשר שרת משנה הם נכתבים לענף של שרת המשנה בעץ (‏srv-<id>-…), לא לעץ של הראשי, והלחיצה עליהם
   נכנסת קודם להקשר של שרת המשנה — צומת ישן שנשאר בעץ לא יפעל על שרת אחר. */
function sideId(id) { return SERVER_CTX ? `srv-${SERVER_CTX}-${id}` : id; }
function sideClick(handler) {
  return SERVER_CTX ? `inSecondary('${encodeId(SERVER_CTX)}',()=>{${handler}})` : handler;
}
function inSecondary(nidEnc, fn) {
  let nid = nidEnc;
  try { nid = decodeURIComponent(nidEnc); } catch (e) {}
  setServerContext(nid, secondaryLabel(nid));
  fn();
}
function populateSidebarGroups() {
  const groups = GROUPS || [];
  const machines = MACHINES || [];
  fillSidebarTree("classesTree", classroomsOn() ? groups.filter((g) => g.role === "classroom") : [], machines, "group");
  fillSidebarTree("buildTree", groups.filter((g) => g.role === "build"), machines, "build");
  fillSidebarTree("clonerTree", groups.filter((g) => g.role === "cloner"), machines, "copy");
}

function populateSidebarImages() {
  const tree = document.getElementById(sideId("imagesTree"));
  if (!tree || !FOLDERS) return;
  if (!FOLDERS.length) {
    tree.innerHTML = '<div class="inventory-node muted">אין תיקיות</div>';
    return;
  }
  const wasOpen = sidebarChildOpen(tree);
  tree.innerHTML = FOLDERS.map((f, i) => {
    const fid = sideId("imgfolder" + i);
    const imgs = (IMAGES || []).filter((im) => im.folder === f.name);
    const open = !!wasOpen[fid];
    if (!imgs.length) {
      return `<div class="inventory-node" role="treeitem" tabindex="0"><span class="tree-arrow-sp"></span><span>${uiIcon("t-subfolder")}</span><span>${esc(f.name)}</span></div>`;
    }
    const rows = imgs.map((im) => {
      const idEnc = encodeId(im.id || "");
      return `<div class="inventory-node" role="treeitem" tabindex="0" onclick="${sideClick(`openImageDetail('${idEnc}')`)}"><span class="tree-arrow-sp"></span><span>${uiIcon("image")}</span><span>${esc(im.name)}</span></div>`;
    }).join("");
    return `<div class="inventory-node" role="treeitem" tabindex="0" aria-expanded="${open}" onclick="toggleInventoryGroup(this,${jsStr(fid)})"><span class="tree-arrow" data-open="${open}" onclick="event.stopPropagation();toggleInventoryGroup(this.closest('.inventory-node'),${jsStr(fid)})">${open ? "▾" : "▸"}</span><span>${uiIcon("t-subfolder")}</span><span>${esc(f.name)}</span></div><div id="${esc(fid)}" class="inventory-children"${open ? "" : " hidden"}>${rows}</div>`;
  }).join("");
}

function fillSidebarTree(treeId, groups, machines, icon) {
  const tree = document.getElementById(sideId(treeId));
  if (!tree) return;
  const wasOpen = sidebarChildOpen(tree);
  const leaf = (m) => `<div class="inventory-node" role="treeitem" tabindex="0" onclick="${sideClick(`openMachineDetail('${encodeId(m.mac)}')`)}"><span class="tree-arrow-sp"></span><span>${uiIcon("machine")}</span><span>${esc(machineName(m) || m.mac)}</span></div>`;
  /* owner 11/10: one group under the role is a level that says nothing —
     "מחשבי בנייה › מחשב בניית אימג'ים › HP-BUILD"; the machines sit under the role */
  if (groups.length === 1) {
    tree.innerHTML = sortMachinesBySuffix(machines.filter((m) => machineGroupId(m) === groups[0].id)).map(leaf).join("");
    return;
  }
  tree.innerHTML = groups.map((g) => {
    const boxId = sideId("sg-" + g.id);
    const open = !!wasOpen[boxId];
    const kids = sortMachinesBySuffix(machines.filter((m) => machineGroupId(m) === g.id));
    const gidEnc = encodeId(g.id);
    if (!kids.length) {
      return `<div class="inventory-node" role="treeitem" tabindex="0" onclick="${sideClick(`selectMachinesGroup('${gidEnc}')`)}"><span class="tree-arrow-sp"></span><span>${uiIcon(icon)}</span><span>${esc(g.label)}</span></div>`;
    }
    const childHtml = kids.map(leaf).join("");
    return `<div class="inventory-node" role="treeitem" tabindex="0" aria-expanded="${open}" onclick="treeNavToggle(this,${jsStr(boxId)},function(){${sideClick(`selectMachinesGroup('${gidEnc}')`)}})"><span class="tree-arrow" data-open="${open}" onclick="event.stopPropagation();toggleInventoryGroup(this.closest('.inventory-node'),${jsStr(boxId)})">${open ? "▾" : "▸"}</span><span style="display:contents"><span>${uiIcon(icon)}</span><span>${esc(g.label)}</span></span></div><div id="${esc(boxId)}" class="inventory-children"${open ? "" : " hidden"}>${childHtml}</div>`;
  }).join("");
}

function machineIsFailed(m) {
  const s = String((m && (m.status || m.state)) || "").toLowerCase();
  return s === "failed" || s === "fail" || s === "error" || s === "err" || s === "bad" || s === "נכשל";
}

/* נדב 18/10: "למה ליד חיפה יש עיגול ירוק וליד TA אין?" + "אין רשת הפצה בחיפה, והוא מראה ירוק בעץ וכתום
   בסקירה". נקודה אחת לכל שרת בעץ — TA וכל שרת משנה — מחושבת כאן בלבד (serverDotState), מאותן בדיקות
   ‏/health שהסקירה של **אותו** שרת מציגה ב"דורש טיפול": ירוק = מחובר וכל הבדיקות תקינות; כתום = מחובר
   ויש אזהרה (למשל "הגדר את רשת ההפצה"); אדום = תקלה, או שלא ענה; אפור = לא נמדד (עיקרון 5: לא ירוק).
   הקופסה שהייתה בתחתית העץ ("TA · מחובר / כל השירותים פעילים") יצאה — מה שהיה בה עבר לנקודה ול-title שלה.
   המקור: מה שכבר נטען (loadHealth של השרת המוצג), ולשאר השרתים קריאה אחת ל-/health לכל היותר
   פעם ב-SERVER_DOT_TTL (לשרת משנה — דרך ה-relay של הראשי, אותו נתיב שמזין את הסקירה שלו). */
const SERVER_HEALTH = {};   // "" = הראשי; מזהה שרת משנה → {checks, error, down, at}
const SERVER_DOT_TTL = 45000;
let SIDEBAR_NODES = [];
const SERVER_DOTS_INFLIGHT = new Set();   // מפתחות שבקשת /health שלהם עדיין פתוחה
function serverDotState(entry) {
  if (!entry) return { cls: "unk", text: "מצב השירותים לא נבדק" };
  if (entry.down) return { cls: "err", text: "לא מחובר" + (entry.error ? ": " + entry.error : "") };
  if (!Array.isArray(entry.checks)) return { cls: "unk", text: "מצב השירותים לא נקרא" + (entry.error ? ": " + entry.error : "") };
  const line = (c) => (c.label || c.id || "") + (c.detail ? " — " + c.detail : "");
  const bad = entry.checks.filter((c) => c.state === "bad"), warn = entry.checks.filter((c) => c.state === "warn");
  if (bad.length) return { cls: "err", text: [`מחובר · ${bad.length} שירותים בתקלה`, ...bad.map(line), ...warn.map(line)].join("\n") };
  if (warn.length) return { cls: "warn", text: ["מחובר · דורש טיפול", ...warn.map(line)].join("\n") };
  return { cls: "ok", text: "מחובר · כל השירותים פעילים" };
}
function paintServerDot(key) {
  const st = serverDotState(SERVER_HEALTH[key]);
  const el = key ? document.querySelector(`[data-secondary-status="${CSS.escape(key)}"]`) : document.getElementById("primaryServerStatus");
  if (el) { el.className = "status " + st.cls; el.setAttribute("title", st.text); el.setAttribute("aria-label", st.text); }
  if (!key) paintRailFoot(st.cls, st.text);   // ‏#1300: נורית השירותים בתחתית הפס — של הראשי
  return st;
}
/* ‏err.network = הדפדפן לא הגיע לראשי; ‏502 מה-relay = שרת המשנה לא ענה. שאר הכשלים — "לא נקרא" (אפור). */
function noteServerHealth(key, checks, err) {
  const down = !!err && (!!err.network || (!!key && err.status === 502));
  SERVER_HEALTH[key] = { checks: err ? null : checks, error: err ? String(err.message || "") : "", down, at: Date.now() };
  const n = key ? SIDEBAR_NODES.find((x) => x.id === key) : null;
  if (n && (down || !err)) markSecondaryStatus(n, !down, down ? SERVER_HEALTH[key].error : "");
  else paintServerDot(key);
}
async function fetchServerHealth(key) {
  const url = key ? `/api/console/storage-nodes/${encodeId(key)}/console/health` : "/api/console/health";
  const response = await apiFetch(url, { credentials: "same-origin" });
  if (!response.ok) {
    let detail = "שגיאה " + response.status;
    try { const b = await response.json(); detail = b.message_he || b.detail || detail; } catch (e) {}
    // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
    const error = new Error(detail); error.status = response.status; throw error;
  }
  return response.json();
}
/* TA 18/10 (d8763e5b): נעילה אחת לכל הסבב דילגה על הרענון שאחרי בניית העץ כשהדגימה התקופתית עוד מדדה
   את TA — וחיפה נשארה אפורה; בלשונית ברקע (document.hidden) הדגימה אינה רצה, ולא היה ניסיון שני.
   עכשיו "בדרך" הוא לכל שרת: רק שרת שבקשה שלו עדיין פתוחה מדולג. */
async function refreshServerDots(force = false) {
  if (!isAdmin()) return;   // ‏/health הוא admin בלבד — אחרים: אפור "לא נבדק"
  const stale = (k) => !SERVER_DOTS_INFLIGHT.has(k) && (force || !SERVER_HEALTH[k] || Date.now() - SERVER_HEALTH[k].at >= SERVER_DOT_TTL);
  const keys = [""].concat(SIDEBAR_NODES.filter((n) => !n.disabled_at).map((n) => n.id)).filter(stale);
  keys.forEach((k) => SERVER_DOTS_INFLIGHT.add(k));
  await Promise.all(keys.map((k) => fetchServerHealth(k)
    .then((c) => noteServerHealth(k, c, null), (e) => noteServerHealth(k, null, e))
    .finally(() => SERVER_DOTS_INFLIGHT.delete(k))));
}

function updateAlertBadge() {
  const badge = document.getElementById("alertBadge");
  if (!badge) return;
  let n = 0;
  for (const m of MACHINES || []) {
    if (machineIsFailed(m)) n++;
  }
  if (Array.isArray(HEALTH)) {
    for (const c of HEALTH) {
      if (c.state === "warn" || c.state === "bad") n++;
    }
  }
  // נדב 18/10: ההתראות על כל השרתים — שרת משנה שנמדד ולא ענה (SECONDARY_STATUS, markSecondaryStatus)
  for (const st of Object.values(SECONDARY_STATUS || {})) if (st && st.connected === false) n++;
  if (typeof brainAskCount === "function") n += brainAskCount();   // ‏#3654: שאלה פתוחה של המוח מחכה לתשובה (brain_asks.js)
  const navAsk = typeof document !== "undefined" && document.getElementById ? document.getElementById("navAskBdg") : null;
  if (navAsk) { const k = typeof brainAskCount === "function" ? brainAskCount() : 0; navAsk.textContent = String(k); navAsk.hidden = !k; }   // ‏#3654: המספר בעץ
  if (n > 0) {
    badge.textContent = String(n);
    badge.classList.add("has-alerts");
    badge.removeAttribute("hidden");
  } else {
    badge.textContent = "";
    badge.classList.remove("has-alerts");
    badge.setAttribute("hidden", "");
  }
  // #2061 C4: a button with an aria-label is named by it alone -- the badge inside is not read, so the count goes into the name
  const alertBtn = document.getElementById("alertBtn");
  if (alertBtn) alertBtn.setAttribute("aria-label", n > 0 ? `התראות: ${n}` : "התראות");
  if (alertBtn) alertBtn.setAttribute("title", n > 0 ? `התראות: ${n}. ${COUNTER_WHAT.bell}` : "התראות");   // ‏#3032: מה המספר סופר
  if (typeof paintTabAlerts === "function") paintTabAlerts();   // ‏#3025: הנקודות על הלשוניות והקטע הזמני
}

/* ===== #3025: תצוגה בסיסית/מתקדמת (נדב 12/11; mockup-console-basic-advanced-1112, אושר 12/11) =====
   ‏users.view — של המשתמש, נשמר בשרת כמו theme (‏/me, ‏PUT /me/view). בסיסי מסתיר את הלשוניות המסומנות
   ‏data-adv ב-index.html (ו-ISO באימג'ים); מתקדם מציג הכול. ההתראות עצמן לא מסוננות לעולם — הפעמון
   ו"דורש טיפול" מציגים כל תקלה, גם בבסיסי. לשונית מוסתרת עם התראה פתוחה (או שנפתחה מקישור) מוצגת
   בקטע "מוצגות זמנית" בתחתית העץ, כך ששום שורה מעליה לא זזה. נקודה אדומה (תקלה) / כתומה (אזהרה)
   מיד אחרי שם הלשונית. התקלה נפתרה כשהמשתמש בתוכה — "נפתרה", והיא יוצאת כשהוא עובר ללשונית אחרת. */
function viewAdvanced() { const me = PRIMARY_ME || ME; return !!me && me.view === "advanced"; }   // ‏/me בלי view = בסיסי

function toggleView() {
  const me = PRIMARY_ME || ME;
  if (!me) return;
  const next = me.view === "advanced" ? "basic" : "advanced";
  me.view = next;
  if (ME && ME !== me) ME.view = next;
  applyView();
  return put("/me/view", { view: next }).catch((e) => toast(e.message));
}

function applyView() {
  const adv = viewAdvanced();
  const sw = document.getElementById("viewToggle");
  if (sw) {
    sw.setAttribute("aria-checked", String(adv));
    const sub = sw.querySelector && sw.querySelector("small");
    if (sub) sub.textContent = adv ? "כל הלשוניות מוצגות" : "מציג את כל הלשוניות";   // מוקאפ 3 / 4
  }
  if (pages.images) {
    pages.images.tabs = imagesTabs();   // ‏ISO — מתקדם בלבד
    if (current === "images" && currentTab >= pages.images.tabs.length) activateTab(0);
  }
  paintTabAlerts();
}

/* הלשוניות שיש בהן התראה פתוחה, מאותם נתונים שהפעמון ו"דורש טיפול" קוראים. מפתח = data-page של הצומת,
   או net-N ללשונית של דף הרשת (data-net-tab). */
const TAB_NET_CHECKS = new Set(["nics", "servers_nic", "rogue_dhcp", "igmp_querier", "dhcp_port", "dnsmasq"]);
function tabAlerts(src) {
  const out = {};
  const note = (key, level) => { if (level === "err" || (level === "warn" && out[key] !== "err")) out[key] = level; };
  for (const c of Array.isArray(src.health) ? src.health : []) {
    if (c.state !== "warn" && c.state !== "bad") continue;
    const level = c.state === "bad" ? "err" : "warn", id = String(c.id || "");
    note("health", level);
    if (id === "deploy_net" || id === "deploy_nic") note("net-2", level);   // "רשת" מקבלת אותה מהילד (treeDotLevel)
    if (TAB_NET_CHECKS.has(id)) note("network", level);
    if (id.startsWith("storage") || id === "db_space") note("storage", level);
  }
  if (src.storageLevel) note("storage", src.storageLevel);
  for (const m of Array.isArray(src.machines) ? src.machines : []) {
    if (src.isFailed && src.isFailed(m)) note("machines", "err");
    for (const v of Array.isArray(m.probe_verdicts) ? m.probe_verdicts : []) note("machines", v.level === "err" ? "err" : "warn");
    if (m.name_problem) note("machines", "warn");
  }
  for (const d of Array.isArray(src.net) ? src.net : []) if (!d.registered) note("machines", "warn");
  for (const st of Object.values(src.secondary || {})) if (st && st.connected === false) note("branches", "err");
  return out;
}

/* הקטע הזמני: הסדר נשמר (מה שמעל לא זז), חדש נכנס בסוף. ‏here = הלשונית הפתוחה. */
function tempTabsModel(prev, hidden, alerts, here, adv) {
  if (adv) return [];
  const isHidden = new Set(hidden), seen = new Set(), out = [];
  const add = (key, resolved) => { if (!seen.has(key)) { seen.add(key); out.push({ key, level: alerts[key] || "", resolved }); } };
  for (const p of prev || []) {
    if (!isHidden.has(p.key)) continue;
    if (alerts[p.key]) add(p.key, false);
    else if (p.key === here) add(p.key, !!(p.resolved || p.level));   // נפתרה כשהוא בתוכה — נשארת עד שיעבור
  }
  for (const key of hidden) if (alerts[key]) add(key, false);
  if (here && isHidden.has(here)) add(here, false);   // נפתחה מקישור (התראה, חיפוש) — בלי להפעיל מתקדם
  return out;
}

/* נקודה על צומת: דף — שלו או של ילדיו; קבוצה בלי דף — רק כשהיא מכווצת (פתוחה = הילד עצמו מסומן). */
const worstLevel = (levels) => levels.includes("err") ? "err" : levels.includes("warn") ? "warn" : "";
function treeDotLevel(own, kids, isPage, open) {
  return isPage ? worstLevel([own, ...kids]) : open ? "" : worstLevel(kids);
}
function tabDotHtml(level) {
  const label = level === "err" ? "תקלה" : "אזהרה";
  return `<span class="status ${level} tabdot" role="img" aria-label="${label}" title="${label}"><i></i></span>`;
}

/* נדב 12/11 (#3033): אין קבוצה עם פריט אחד — קבוצה שבתצוגה הנוכחית נשאר בה פריט אחד (או אף אחד) מוצגת
   כפריט עצמו, בלי הכותרת. פריט שהקטע הזמני מציג מתוכה נספר בה, ואז הקבוצה חוזרת. */
function groupIsFlat(visible, temp) { return visible + temp <= 1; }

/* ‏data-page בעץ הראשי, data-branch-page בעץ של שרת משנה (#1179); ‏net-N ללשונית של דף הרשת. */
const tabNodeKey = (n) => (n && n.dataset ? (n.dataset.netTab != null ? "net-" + n.dataset.netTab : n.dataset.page || n.dataset.branchPage || "") : "");
const TEMP_TABS = {};    // מפתח העץ ("" = הראשי, אחרת מזהה שרת המשנה) → [{key, level, resolved}]
const TAB_ALERTS = {};   // מפתח העץ → {לשונית: err|warn}
/* ההתראות של עץ: הראשי — כל מה שהפעמון קורא; שרת משנה — בדיקות ה-/health שלו (SERVER_HEALTH, אותו מקור
   כמו הנקודה שליד שמו), ובהקשר שלו גם HEALTH/MACHINES שנטענו ממנו. בהקשר של שרת אחר נשמר מה שנמדד. */
function treeAlerts(key) {
  if (!isAdmin()) return {};
  if ((SERVER_CTX || "") === key) {
    const st = OVERVIEW && OVERVIEW.storage, pct = homeStoragePct(st);
    return tabAlerts({ health: HEALTH, machines: MACHINES, net: Array.isArray(NET) ? NET : HOME.net,
      secondary: key ? {} : SECONDARY_STATUS, storageLevel: pct == null ? "" : homeStorageLevel(pct, st), isFailed: machineIsFailed });
  }
  if (key) { const h = SERVER_HEALTH[key]; return tabAlerts({ health: h && Array.isArray(h.checks) ? h.checks : [] }); }
  return TAB_ALERTS[key] || {};
}

function paintTabAlerts() {
  if (typeof syncNetDeployNode === "function") syncNetDeployNode();   // ‏#3029
  const srv = document.getElementById("srvTA");
  const real = (el, ...fns) => !!el && fns.every((f) => typeof el[f] === "function");   // בלי DOM מלא (טסטים) — רק הפס
  if (!real(srv, "querySelectorAll", "querySelector") || !real(document, "querySelectorAll")) { drawRail(); return; }
  const adv = viewAdvanced();
  document.querySelectorAll("#srvTA [data-adv], #secondaryServers [data-adv]").forEach((el) => {
    el.classList.toggle("view-hide", !adv);
    const box = el.nextElementSibling;   // ‏#3033: הילדים של צומת מתקדם (רשת של שרת משנה) — איתו
    if (hasClass(el, "inventory-node") && box && hasClass(box, "inventory-children")) box.classList.toggle("view-hide", !adv);
  });
  const trees = [{ key: "", root: srv }];
  document.querySelectorAll("#secondaryServers > .inventory-children").forEach((root) => {
    const owner = root.previousElementSibling;
    // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
    if (owner && owner.dataset && owner.dataset.secondary) trees.push({ key: owner.dataset.secondary, root });
  });
  for (const t of trees) paintTree(t.key, t.root, adv);
  drawRail();
}

function paintTree(key, root, adv) {
  const box = root.querySelector(":scope > .tree-temp"), list = box && box.querySelector(".tree-temp-list");
  if (!box || !list || typeof list.contains !== "function") return;
  const alerts = TAB_ALERTS[key] = treeAlerts(key);
  const originals = [...root.querySelectorAll(".inventory-node")].filter((n) => !list.contains(n) && !hasClass(n, "server-node"));
  const offByView = (n) => !!n.closest(".view-hide");
  const shown = (n) => !offByView(n) && !n.closest(".hidden");
  const active = root.querySelector(".inventory-node.active");
  const here = active ? tabNodeKey(active) : "";
  const hidden = [];
  for (const n of originals) {
    const k = tabNodeKey(n);
    if (k && offByView(n) && !n.closest(".hidden") && !hidden.includes(k)) hidden.push(k);
  }
  const prev = TEMP_TABS[key] || [];
  const before = new Map(prev.map((t) => [t.key, t]));
  const temp = TEMP_TABS[key] = tempTabsModel(prev, hidden, alerts, here, adv);
  const inTemp = new Set(temp.map((t) => t.key));
  // קבוצה שנשאר בה פריט אחד — הפריט עצמו (#3033)
  for (const g of originals) {
    if (g.dataset.page || g.dataset.branchPage || g.dataset.netTab != null) continue;   // קבוצה = צומת בלי דף
    const gbox = g.nextElementSibling;
    if (!gbox || !hasClass(gbox, "inventory-children")) continue;
    const kids = [...gbox.children].filter((c) => hasClass(c, "inventory-node"));
    const flat = !adv && groupIsFlat(kids.filter(shown).length, kids.filter((c) => offByView(c) && inTemp.has(tabNodeKey(c))).length);
    g.classList.toggle("view-flat", flat);
    gbox.classList.toggle("view-flat-box", flat);
  }
  // הנקודות בעץ
  root.querySelectorAll(".tabdot, .tab-resolved").forEach((d) => d.remove());
  for (const n of originals) {
    delete n.dataset.al;
    if (!shown(n)) continue;
    const next = n.nextElementSibling;
    const kidsBox = next && hasClass(next, "inventory-children") ? next : null;
    const kids = kidsBox ? [...kidsBox.querySelectorAll(".inventory-node")].filter(shown).map((k) => alerts[tabNodeKey(k)] || "") : [];
    const level = treeDotLevel(alerts[tabNodeKey(n)] || "", kids, !!(n.dataset.page || n.dataset.branchPage || n.dataset.netTab != null),
      !!kidsBox && !kidsBox.hasAttribute("hidden"));
    if (!level) continue;
    n.dataset.al = level;
    n.insertAdjacentHTML("beforeend", tabDotHtml(level));
  }
  // הקטע הזמני: עותק של הצומת (אותו onclick, אותו אייקון), בלי חץ ובלי ילדים
  list.innerHTML = "";
  const hereHidden = !!here && hidden.includes(here);
  for (const t of temp) {
    const orig = originals.find((n) => tabNodeKey(n) === t.key);
    if (!orig) continue;
    const c = orig.cloneNode(true);
    for (const a of ["id", "data-adv", "data-al", "aria-expanded", "aria-current"]) c.removeAttribute(a);
    c.classList.remove("active", "anc", "view-hide");
    c.classList.add("temp");
    const arrow = c.querySelector(".tree-arrow");
    if (arrow) { arrow.className = "tree-arrow-sp"; arrow.textContent = ""; arrow.removeAttribute("onclick"); arrow.removeAttribute("data-open"); }
    if (t.resolved) c.insertAdjacentHTML("beforeend", `<span class="tab-resolved">נפתרה</span>`);
    else if (t.level) { c.dataset.al = t.level; c.insertAdjacentHTML("beforeend", tabDotHtml(t.level)); }
    if (hereHidden && t.key === here) { c.classList.add("active"); c.setAttribute("aria-current", "page"); }
    list.appendChild(c);
    const was = before.get(t.key);
    if (t.resolved && !(was && was.resolved)) toast(`התקלה ב${railLabel(orig)} נפתרה. הלשונית תוסתר כשתעבור ללשונית אחרת.`, 6000, "ok");
  }
  if (temp.length) box.removeAttribute("hidden"); else box.setAttribute("hidden", "");
  // הצומת המוסתר אינו "אתה כאן" — העותק בקטע הזמני הוא; וקבוצת-האב שלו אינה מסומנת
  if (hereHidden && !list.contains(active)) {
    active.classList.remove("active"); active.removeAttribute("aria-current");
    root.querySelectorAll(".inventory-node.anc").forEach((x) => x.classList.remove("anc"));
  }
}

/* ‏#936: שם השרת הראשי בצומת העליון מגיע מ-/me (‏`server_name` = שם המארח,
   נדב 17/10) — לא מחרוזת דמו ב-HTML ולא localStorage. */
function serverRootName(fallback) { return (ME && ME.server_name) || fallback; }
function applyServerName() {
  const el = document.getElementById("primaryServerName");
  const me = PRIMARY_ME || ME;   // ‏#1179: הצומת העליון הוא תמיד הראשי, גם בהקשר שרת משנה
  if (el && me && me.server_name) el.textContent = me.server_name;
}

/* לחיצה כפולה על הצומת העליון בעץ — אותו חלון כמו "שינוי שם…" בהגדרות (נדב 17/10: שם אחד, מקום אחד). */
function renameServer(el) {
  if (!el || !isAdmin()) return;
  hostnameSheet(true);
}

/* ‏#936: צומת שרת לכל שרת משנה מ-GET /storage-nodes, כמו vCenter. הנתיב הוא
   admin+standalone (deploy → 403, שרת משנה → 409): במקרים האלה אין צמתים —
   לא שגיאה אדומה. מצב החיבור נמדד מול שרת המשנה (‏/machines, ‏connected) אחרי
   שהצמתים כבר על המסך; שרת משנה שלא ענה נשאר בעץ עם נקודה אדומה.

   ‏#1179: העץ של שרת משנה = אותו עץ של הראשי (‏#srvTA ב-index.html) עד רמת הדף, וכל
   עלה הוא **אותו עמוד של הראשי** בהקשר שרת המשנה (SERVER_CTX, ‏openSecondaryPage):
   סקירה כללית · סבב הפצה · מלאי ▸ · תשתית ▸ · ניהול ▸. העמוד, הלשוניות והכרטיסים
   זהים מעצם המבנה — הנתונים מגיעים משרת המשנה דרך ה-relay. ההעברות בין הראשי לשרת הזה
   כבר אינן עלה בעץ (#1781, נדב 07/11): הן מתחילות מתפריט ⋯ של אימג' בדף האימג'ים, ורצות במשימות.
   בלי "ארגז כלים" (כבוי ב-v1), "שרתי משנה" (לשרת המשנה אין ילדים) ו"החשבון שלי" (של
   המשתמש בראשי, לא של השרת). */
const BRANCH_TREE = [
  ["home", "סקירה כללית", "t-home"],
  ["deploy", "סבב הפצה", "t-deploy"],
  // נדב 18/10: כמו הראשי בכניסה הראשונה — מלאי, תשתית וניהול מקופלים (index.html)
  { id: "inv", label: "מלאי", icon: "list", open: false, kids: [
    ["images", "אימג'ים", "t-images"], ["machines", "מחשבים", "t-machines"],
    ["disks", "דיסקים", "t-disks"]] },   // ‏#1857: דיסקים וסטים -- אותו עץ כמו בראשי
  { id: "infra", label: "תשתית", icon: "t-infra", open: false, kids: [
    ["health", "בריאות ושירותים", "t-health"], ["storage", "אחסון", "storage"],
    ["network", "רשת", "t-network"], ["monitor", "מוניטור", "t-monitor"],
    ["drivers", "דרייברים", "t-drivers"]] },
  { id: "admin", label: "ניהול", icon: "t-admin", open: false, kids: [
    ["permissions", "משתמשים והרשאות", "t-key"], ["logs", "יומן", "t-log"],
    ["settings", "הגדרות", "t-sliders"]] },
];
const BRANCH_VIEWS = BRANCH_TREE.flatMap((x) => Array.isArray(x) ? [x] : x.kids);
/* ‏#3033 (נדב 12/11): העץ של שרת משנה מסונן לפי ה-view של המשתמש, באותם כללים כמו העץ הראשי (index.html, data-adv). */
const BRANCH_ADVANCED = new Set(["health", "storage", "network", "drivers", "permissions"]);
const branchAdv = (page) => (BRANCH_ADVANCED.has(page) ? " data-adv" : "");

/* צומת שנפתח/נסגר בעץ של שרת משנה — אותו מבנה של הצמתים ב-index.html. */
function branchBox(n, wasOpen, key, head, kids, open = false) {
  const boxId = `srv-${n.id}-${key}`;
  const isOpen = boxId in wasOpen ? wasOpen[boxId] : open;
  return `${head(boxId, isOpen)}<div id="${esc(boxId)}" class="inventory-children" role="group"${isOpen ? "" : " hidden"}>${kids}</div>`;
}
const branchArrow = (boxId, open) => `<span class="tree-arrow" data-open="${open}" onclick="event.stopPropagation();toggleInventoryGroup(this.closest('.inventory-node'),${jsStr(boxId)})">${open ? "▾" : "▸"}</span>`;
/* מתחת לעלה: אימג'ים ← תיקיות (מתמלא משרת המשנה); מחשבים ← כיתות/בנייה/שיכפול ← קבוצות;
   רשת ← חיבורים פיזיים (← כרטיסים) · רשת הפצה · פורטים. כמו #invTA/#netTA בראשי. */
function branchLeafKids(n, page, wasOpen) {
  const idEnc = encodeId(n.id);
  const go = (handler) => `inSecondary('${idEnc}',()=>{${handler}})`;
  const sub = (key, label, icon, handler, cap = "") => branchBox(n, wasOpen, key, (boxId, open) =>
    `<div class="inventory-node${cap && !(ME && ME.capabilities && ME.capabilities[cap]) ? " hidden" : ""}"${cap ? ` data-cap="${cap}"` : ""} role="treeitem" tabindex="0" aria-expanded="${open}" onclick="treeNavToggle(this,${jsStr(boxId)},function(){${go(handler)}})">${branchArrow(boxId, open)}<span>${uiIcon(icon)}</span><span>${esc(label)}</span></div>`, "");
  const plain = (label, icon, handler, attrs = "") =>
    `<div class="inventory-node"${attrs} role="treeitem" tabindex="0" onclick="${handler}"><span class="tree-arrow-sp"></span><span>${uiIcon(icon)}</span><span>${esc(label)}</span></div>`;
  if (page === "images") return "";   // התיקיות עצמן — populateSidebarImages בהקשר שרת המשנה
  if (page === "machines") {
    return sub("classesTree", "כיתות", "group", "selectMachinesRole('classroom')", "classrooms")
      + sub("buildTree", "מחשבי בנייה", "build", "selectMachinesRole('build')")
      + sub("clonerTree", "מחשבי שיכפול", "copy", "selectMachinesRole('cloner')");
  }
  if (page === "network") {
    return plain("תרשים", "t-network", go("openNetwork(0,null,this)"), ` data-net-tab="0"`)
      + `<div class="inventory-node" data-net-tab="1" id="srv-${esc(n.id)}-nicNode" role="treeitem" tabindex="0" onclick="${go("openNetwork(1,null,this)")}"><span class="tree-arrow-sp" id="srv-${esc(n.id)}-nicTreeArrow"></span><span>${uiIcon("t-nic")}</span><span>חיבורים פיזיים</span></div><div id="srv-${esc(n.id)}-nicTree" class="inventory-children" role="group" hidden></div>`
      + plain("רשת הפצה", "deploy", go("openNetwork(2,null,this)"), ` data-net-tab="2"`)
      + plain("שירותים", "t-ports", `openSecondaryPage('${idEnc}','ports',this)`, ` data-branch-page="ports" data-branch-node="${esc(n.id)}" data-adv`);   // ‏#3033
  }
  return null;
}
const BRANCH_TREE_BOXES = { images: "imagesTree", machines: "machineTree", network: "netTA" };

function branchTreeHtml(n, wasOpen) {
  const idEnc = encodeId(n.id);
  const leaf = ([page, label, icon]) => {
    if (BRANCH_TREE_BOXES[page]) {
      return branchBox(n, wasOpen, BRANCH_TREE_BOXES[page], (boxId, open) =>
        `<div class="inventory-node" data-branch-page="${esc(page)}" data-branch-node="${esc(n.id)}"${branchAdv(page)} role="treeitem" tabindex="0" aria-expanded="${open}" onclick="treeNavToggle(this,${jsStr(boxId)},function(){openSecondaryPage('${idEnc}','${page}',this)})">${branchArrow(boxId, open)}<span>${uiIcon(icon)}</span><span>${esc(label)}</span></div>`,
        branchLeafKids(n, page, wasOpen));
    }
    return leafPlain([page, label, icon]);
  };
  const leafPlain = ([page, label, icon]) =>
    `<div class="inventory-node" data-branch-page="${esc(page)}" data-branch-node="${esc(n.id)}"${branchAdv(page)} role="treeitem" tabindex="0" onclick="openSecondaryPage('${idEnc}','${page}',this)"><span class="tree-arrow-sp"></span><span>${uiIcon(icon)}</span><span>${esc(label)}</span></div>`;
  return BRANCH_TREE.map((x) => {
    // @ts-ignore -- #4187: a tuple the signature wants, an array that is passed
    if (Array.isArray(x)) return leaf(x);
    const boxId = `srv-${n.id}-${x.id}`;
    const open = boxId in wasOpen ? wasOpen[boxId] : x.open;
    return `<div class="inventory-node" role="treeitem" tabindex="0" aria-expanded="${open}" onclick="toggleInventoryGroup(this,${jsStr(boxId)})"><span class="tree-arrow" data-open="${open}" onclick="event.stopPropagation();toggleInventoryGroup(this.closest('.inventory-node'),${jsStr(boxId)})">${open ? "▾" : "▸"}</span><span>${uiIcon(x.icon)}</span><span>${esc(x.label)}</span></div><div id="${esc(boxId)}" class="inventory-children" role="group"${open ? "" : " hidden"}>${x.kids.filter(([page]) => page !== "drivers" || (ME && ME.capabilities && ME.capabilities.drivers)).map(leaf).join("")}</div>`;
  }).join("");
}

/* ‏#1179: כניסה ויציאה מהקשר שרת משנה. המטמונים הגלובליים מתאפסים בכל מעבר — אחרת עמוד
   של שרת המשנה היה מצייר נתון של הראשי שכבר נטען (MACHINES/GROUPS משותפים לכמה עמודים).
   ‏ME בהקשר שרת משנה: אותו משתמש ותפקיד (ההרשאה היא של הראשי), שם השרת = שם שרת המשנה,
   ומה שהוא של השרת ואינו נקרא משרת המשנה (גרסה, TLS, זמן פעילות, כתובת הפצה) — null,
   "לא נקרא", לא הערכים של הראשי. בלי "ניהול שרתי משנה" — לשרת המשנה אין ילדים. */
function setServerContext(nid, label) {
  const next = nid || null;
  if (next === SERVER_CTX) return;
  if (!PRIMARY_ME) PRIMARY_ME = ME;
  SERVER_CTX = next;
  resetServerCaches();
  ME = next && PRIMARY_ME ? { ...PRIMARY_ME, server_name: label || next, version: null, tls: null,
    uptime_seconds: null, deploy_ip: null,
    capabilities: { ...(PRIMARY_ME.capabilities || {}), enroll_secondary: false, interbranch_transfer: false } }
    : PRIMARY_ME;
}
function secondaryLabel(nid) {
  const el = document.querySelector(`[data-secondary="${CSS.escape(nid)}"] .server-name`);
  const known = (BRANCH_NODES || []).find((n) => n.id === nid);
  return (known && known.label) || (el && el.textContent) || nid;
}
function resetServerCaches() {
  OVERVIEW = null; IMAGES = null; FOLDERS = null; IMAGES_FOLDER = null;
  MACHINES = null; GROUPS = null; DISK_FAILURES = null; SHRINK_RECORDS = null;
  MACHINES_FILTER = null; MACHINES_ROLE = null; MACHINES_CLASS = null;
  HEALTH = null; HEALTH_AT = ""; healthError = ""; NETCFG = null;
  if (typeof brainAsksReset === "function") brainAsksReset();   // ‏#3654
  MONITOR = null; monitorError = ""; MONITOR_ROWS = null; MON_SEL = ""; MON_OUT = false; MON_SETTINGS = null;
  PORTS = null; portsError = ""; PORTS_NICS = null; portsNicsError = ""; PORTS_AT = "";
  USERS = null; usersError = ""; JOURNAL = null; LOG = logInit();
  HOME = homeInit(); IMG = imgInit(); NETW = netwInit(); NET = null; NET_ERR = ""; NET_DEPLOY = null;
  ROOM = null; ROOM_HISTORY = null; ROOM_KEY = ""; DRIVER_MODELS = null;
  CAPTURE_TASKS = []; CAPTURE_TASKS_READ = false; SESSION_MACHINES = { group: null, list: [] };
  HEALTH_UPDATE = null; UPDATE_STATUS = null; UPDATE_CHECK = null; updateError = ""; UPDATE_INFO = {};
  SETTINGS = null; settingsError = ""; TOOLS = null; toolsError = "";
  // הקבצים שנטענים אחרי console.js (בדפדפן כולם קיימים; ב-node רק חלקם).
  if (typeof DRIVERS !== "undefined") { DRIVERS = null; driversError = ""; }
  if (typeof STORAGE !== "undefined") { STORAGE = null; storageError = ""; clearInterval(STORAGE_TIMER); }
  if (typeof NICS !== "undefined") NICS = [];
  if (typeof NETCFG_TICK !== "undefined") clearInterval(NETCFG_TICK);
  if (typeof stopBranchLivePolling === "function") stopBranchLivePolling();   // #4307: the name was wrong and the typeof hid it
  if (typeof GS !== "undefined") { GS.items = []; GS.active = 0; GS.failed = []; }   // החיפוש הגלובלי — של השרת הנוכחי
}

/* עלה של שרת משנה בעץ → אותו עמוד של הראשי, בהקשר שרת המשנה. */
function openSecondaryPage(nid, page, el) {
  try { nid = decodeURIComponent(nid); } catch (e) {}
  setServerContext(nid, secondaryLabel(nid));
  selectPage(el || document.querySelector(
    `[data-branch-node="${CSS.escape(nid)}"][data-branch-page="${page}"]`)
    || document.querySelector(`[data-secondary="${CSS.escape(nid)}"]`), page);
}

/* ‏#3033: הקטע "מוצגות זמנית" בתחתית העץ של שרת משנה — אותו מבנה כמו #treeTemp של הראשי (index.html). */
const TREE_TEMP_HTML = `<div class="tree-temp" role="group" aria-label="מוצגות זמנית" hidden><div class="tree-temp-label">מוצגות זמנית — יש התראה פתוחה</div><div class="tree-temp-list"></div></div>`;
async function populateSidebarSecondaries() {
  const host = document.getElementById("secondaryServers");
  if (!host) return;
  const me = PRIMARY_ME || ME;   // ‏#1179: הענפים הם של הראשי, גם כשמוצג שרת משנה
  const caps = (me && me.capabilities) || {};
  if (!caps.enroll_secondary) { host.innerHTML = ""; SIDEBAR_NODES = []; return; }
  let nodes = [];
  try { nodes = await api("/storage-nodes", { primary: true }); }
  catch (e) {
    if (e.status === 403 || e.status === 409) { host.innerHTML = ""; SIDEBAR_NODES = []; return; }
    throw e;
  }
  SIDEBAR_NODES = nodes;
  // ‏#1179: גם הקבוצות המקוננות (מלאי/תשתית) שומרות פתוח/סגור בין רינדורים.
  const wasOpen = {};
  host.querySelectorAll(".inventory-children").forEach((el) => {
    wasOpen[el.id] = !(el.hasAttribute("hidden") || el.style.display === "none");
  });
  host.innerHTML = nodes.map((n) => {
    const boxId = "srv-" + n.id;
    const open = !!wasOpen[boxId];
    const idEnc = encodeId(n.id);
    const kids = branchTreeHtml(n, wasOpen);
    const dot = n.disabled_at ? { cls: "", text: "מושבת" } : serverDotState(SERVER_HEALTH[n.id]);   // נדב 18/10: אותה נקודה כמו TA
    return `<div class="inventory-node server-node" data-secondary="${esc(n.id)}" data-conn="${n.disabled_at ? "off" : "checking"}" role="treeitem" tabindex="0" aria-expanded="${open}" onclick="treeNavToggle(this,${jsStr(boxId)},function(){openSecondaryPage('${idEnc}','home',this)})"><span class="tree-arrow" data-open="${open}" onclick="event.stopPropagation();toggleInventoryGroup(this.closest('.inventory-node'),${jsStr(boxId)})">${open ? "▾" : "▸"}</span><span>${uiIcon("server")}</span><strong class="server-name">${esc(n.label)}</strong><span class="status ${dot.cls}" data-secondary-status="${esc(n.id)}" title="${esc(dot.text)}" aria-label="${esc(dot.text)}"><i></i></span></div><div id="${esc(boxId)}" class="inventory-children" role="group"${open ? "" : " hidden"}>${kids}${TREE_TEMP_HTML}</div>`;
  }).join("");
  paintTabAlerts();   // ‏#3033: בסיסי/מתקדם, נקודות וקטע זמני — גם בעץ של כל שרת משנה
  await Promise.all(nodes.filter((n) => !n.disabled_at).map((n) =>
    api(`/storage-nodes/${encodeId(n.id)}/machines`, { primary: true })
      .then((a) => markSecondaryStatus(n, !!a.connected, a.error))
      .catch((e) => markSecondaryStatus(n, false, e.message))));
}

function markSecondaryStatus(n, connected, error) {
  SECONDARY_STATUS[n.id] = { connected, error };   // ‏#954: "דורש טיפול" בסקירה קורא מכאן
  updateAlertBadge();   // נדב 18/10: גם הפעמון — לא רק הסקירה
  // ‏#1179: הענף כולו אדום כששרת המשנה לא ענה — לא רק הנקודה (console.css: data-conn).
  const row = document.querySelector(`[data-secondary="${CSS.escape(n.id)}"]`);
  if (row) row.setAttribute("data-conn", n.disabled_at ? "off" : (connected ? "ok" : "err"));
  // נדב 18/10: הנקודה — serverDotState, כמו TA: "מחובר" לבדו אינו ירוק; הבריאות של שרת המשנה מכריעה.
  if (!connected) SERVER_HEALTH[n.id] = { checks: null, error: error || "", down: true, at: Date.now() };
  else if (SERVER_HEALTH[n.id] && SERVER_HEALTH[n.id].down) delete SERVER_HEALTH[n.id];
  paintServerDot(n.id);
}

/* F13: רענון תקופתי (חדר ההפצה, כל 2 שניות כשהנתונים השתנו) בונה את הדף מחדש
   — בלי זה הפוקוס, הסימון והטקסט שהמפעיל בעיצומו של הקלדה נעלמים. מזהים את
   האלמנט לפי הנתיב שלו מתוך #content (המבנה זהה בין שתי בניות של אותו דף). */
function focusLocator() {
  const host = document.getElementById("content"), a = document.activeElement;
  if (!host || !a || a === document.body || typeof host.contains !== "function" || !host.contains(a)) return null;
  const path = [];
  for (let n = a; n && n !== host; n = n.parentElement) path.unshift(Array.prototype.indexOf.call(n.parentElement.children, n));
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  const text = typeof a.value === "string" && a.type !== "radio" && a.type !== "checkbox";
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  return { path, tag: a.tagName, value: text ? a.value : null, start: a.selectionStart, end: a.selectionEnd };
}
function restoreFocus(loc) {
  if (!loc) return;
  let n = document.getElementById("content");
  for (const i of loc.path) { n = n && n.children[i]; }
  if (!n || n.tagName !== loc.tag || typeof n.focus !== "function") return;
  n.focus({ preventScroll: true });
  if (loc.value !== null && n.value !== loc.value) n.value = loc.value;
  try { if (loc.start != null) n.setSelectionRange(loc.start, loc.end); } catch (e) {}
}
function renderCurrent() {
  const page = pages[current];
  if (!page || !pageAllowed(current)) return;
  // ‏#954: הסקירה נצבעת מחדש כל 2 שניות (refreshStatus) — בלי זה הגלילה
  // קופצת לראש הדף בכל דגימה. הגולל הוא .page (עמוד חדש) או .scroll (ישן).
  const scroller = document.querySelector("#content .page, #content .scroll");
  const scrollTop = scroller ? scroller.scrollTop : 0;
  const focus = focusLocator();
  const html = layout(page, currentTab);
  if (!(current === "monitor" && monitorKeepViewer(html))) document.getElementById("content").innerHTML = html;
  restoreFocus(focus);
  if (scrollTop) {
    const again = document.querySelector("#content .page, #content .scroll");
    if (again) again.scrollTop = scrollTop;
  }
  const search = document.getElementById("globalSearch");
  if (search) search.value = searchQuery || "";
  if (current === "network") wireNetPage();
  wireRestoredPage();
  if (typeof vmuGlobal === "function") vmuGlobal();   // ‏#1334: הפס "VM רץ" נמחק עם העמוד שנבנה מחדש
}

/* ---------- סקירה כללית (#954 גל 1) ----------
   נבנה לפי docs/design/console-redesign/home.md: שלוש שאלות — השרת בסדר?
   מה רץ עכשיו? מה דורש אותי? — מה-API הקיים בלבד. ‏#968 סגר את הפערים:
   uptime_seconds ו-deploy_ip ב-/me, severity ב-/journal, folder ב-/tasks —
   ומה שלא נמדד (null) מוצג בשם ("לא נבדק"), לא כנתון מומצא. הנתונים המתחלפים (‏/overview,
   ‏/tasks) מגיעים מה-polling הקיים; השאר נקרא בכניסה לדף וברענון.
   כל קריאה שנכשלה נשמרת בשם (HOME.err) ומוצגת — לא נקראה ≠ ריקה. */
const homeInit = () => ({ net: null, journal: null, nodes: null, transfers: null, ports: null,
                          mon: null, err: {} });
let HOME = homeInit();
let SECONDARY_STATUS = {};   // ‏id → {connected, error}, נמדד ב-markSecondaryStatus

function homeTabs() { return isAdmin() ? ["סיכום", "משימות", "אירועים"] : ["סיכום", "משימות"]; }

async function loadHome() {
  const jobs = [];
  const grab = (key, path) => jobs.push(api(path)
    .then((v) => { HOME[key] = v; delete HOME.err[key]; })
    .catch((e) => { HOME[key] = null; HOME.err[key] = e.message; }));
  jobs.push(refreshStatus());
  jobs.push(loadCaptures().then(() => { delete HOME.err.tasks; }, (e) => { HOME.err.tasks = e.message; }));
  grab("net", "/net");
  grab("ports", "/ports");
  if (isAdmin()) {
    jobs.push(loadHealth());
    jobs.push(loadNetDeploy());   // ‏#3029: "הגדרת רשת הפצה…" בסקירה תלוי בזה
    grab("journal", "/journal?limit=50");
    grab("mon", "/monitor/machines");   // ‏#1300: "מחשבים מחוברים" (admin_only)
  }
  if (ME && ME.capabilities && ME.capabilities.enroll_secondary) {
    grab("nodes", "/storage-nodes");
    grab("transfers", "/storage-transfers");
  }
  await Promise.all(jobs);
  if (current === "home") renderCurrent();
}

/* #3032: שלושה מונים סמוכים בסקירה (תג הבריאות בכותרת, "דורש טיפול", והפעמון) אינם אמורים להסכים -- כל אחד סופר דבר אחר.
   המספרים לא השתנו; כל מונה נושא עכשיו תווית שאומרת מה הוא סופר (title). */
const COUNTER_WHAT = {
  health: "בדיקות הבריאות של השרת שנכשלו או באזהרה. מחשבים ודיסקים אינם נספרים כאן.",
  attn: "הפריטים ברשימה שמתחת: אחסון, דיסקים, אימג'ים, מכונות, שרתי משנה, בדיקות בריאות ושמות.",
  bell: "התראות על מחשבים כושלים, בדיקות בריאות, שרתי משנה שלא ענו ושאלות פתוחות של המוח.",
};
function homeHealth() {
  // ‏null = לא נקרא (deploy: 403; admin: עוד לא/נכשל) — אפור, לא ירוק.
  if (!Array.isArray(HEALTH)) return { cls: "", label: "לא נבדק", failing: [], total: 0 };
  const failing = HEALTH.filter((c) => c.state === "bad" || c.state === "warn");
  const bad = failing.some((c) => c.state === "bad");
  return { cls: bad ? "err" : (failing.length ? "warn" : "ok"),
           label: bad ? "תקלה" : (failing.length ? "אזהרה" : "תקין"), failing, total: HEALTH.length };
}

/* ‏"מחובר" — מ-/monitor/machines (השרת, monitor.py: חלון 90ש', מחשבי בנייה ושיכפול), לא חישוב בדפדפן.
   ‏null = לא נקרא (deploy: admin_only; או קריאה שנכשלה) — לא 0 (עיקרון 5). */
function homeConnected() {
  return Array.isArray(HOME.mon) ? HOME.mon.filter((m) => m.online).length : null;
}

/* ‏#1300 (הצעה ג', הכרעת נדב 12/10): שלושה KPI — אימג'ים · מחשבים מחוברים · אחסון. "דיסק אדום" ו"סבב
   פעיל" ירדו מהשורה: הדיסק האדום — ב"דורש טיפול", הסבב — בכרטיס "סבב פעיל" ובדוק המשימות.
   ‏null = לא נקרא — "—" אפור, לא 0. */
function homeKpis() {
  const o = OVERVIEW || {};
  const on = homeConnected();
  const images = UI.kpi({ cls: o.images == null ? "" : "info", label: "אימג'ים", value: o.images == null ? "—" : o.images });
  const machines = o.machines == null ? UI.kpi({ label: "מחשבים", value: "—" })
    : on == null ? UI.kpi({ cls: "", label: "מחשבים רשומים", value: o.machines })
    : UI.kpi({ cls: on ? "ok" : "", label: "מחשבים מחוברים", value: `⁦${on} / ${o.machines}⁩` });   // LRI…PDI: "4 / 6" ולא "6 / 4" בתוך RTL
  return `<div class="c12 kpis">${images}${machines}${homeStorageKpi()}</div>`;
}

/* ‏#1300: כרטיס האחסון (כמו ESXi) — פנוי בגדול, פס, בשימוש וקיבולת. המקור: ‏/overview.storage
   (‏shutil.disk_usage על ספריית האימג'ים — אותו מקור של כרטיס האחסון הקודם בסקירה). ‏storage=null =
   השרת לא הצליח לקרוא — "לא ידוע", לא 0 ולא ירוק (עיקרון 5). הספים: כתום מ-90%, אדום מ-95%.
   ‏#1737: ועוד סף במספרים מול ‏`reserve_bytes` (הרזרבה למערכת — השרת מסרב לכל כתיבת אימג' שתרד
   מתחתיה): אדום מתחת לפעמיים הרזרבה, כתום מתחת לחמש פעמים. בדיסק גדול האחוז קובע; בדיסק קטן —
   הרזרבה, שאחרת הייתה נחצית לפני שהכרטיס האדים. ‏reserve_bytes חסר (שרת ישן) = האחוז בלבד. */
function homeStoragePct(st) {
  return st && st.free_bytes != null && Number(st.total_bytes) > 0
    ? Math.max(0, Math.min(100, Math.round(100 * (st.total_bytes - st.free_bytes) / st.total_bytes))) : null;
}
function homeStorageReserve(st) { const r = st ? Number(st.reserve_bytes) : 0; return r > 0 ? r : 0; }
function homeStorageLevel(pct, st) {
  const r = homeStorageReserve(st), free = st ? Number(st.free_bytes) : NaN;
  const byPct = pct >= 95 ? "err" : pct >= 90 ? "warn" : "";
  const byReserve = r && free < 2 * r ? "err" : r && free < 5 * r ? "warn" : "";
  return byPct === "err" || byReserve === "err" ? "err" : byPct || byReserve;
}
/* בדיקת יום ראשון 21/11: "כמעט מלא — 14% בשימוש" סתר את עצמו. כשהשורה נדלקת בגלל הרזרבה למערכת ולא בגלל
   האחוז, היא אומרת כמה נשאר לאימג'ים בפועל: הפנוי פחות הרזרבה = האימג' הגדול ביותר שעוד ייכנס. */
function homeStorageLine(st, spct, keep, keepNote) {
  const free = Number(st.free_bytes);
  if (spct >= 90 || !keep) return `<b>אחסון האימג'ים כמעט מלא</b> — ${ltr(spct + "%")} בשימוש, נשארו ${ltr(fmtBytes(free))} פנויים.${keepNote}`;
  const room = Math.max(0, free - keep);
  return `<b>מעט מקום לאימג'ים חדשים</b> — נשארו ${ltr(fmtBytes(free))}, מתוכם ${ltr(fmtBytes(keep))} שמורים למערכת (ה-DB, היומנים ועדכוני השרת)`
    + (room ? `: אימג' גדול מ-${ltr(fmtBytes(room))} לא ייכנס.` : `: אין מקום לאימג' חדש.`);
}
function homeStorageKpi() {
  const st = OVERVIEW ? OVERVIEW.storage : null, pct = homeStoragePct(st);
  const label = `<div class="l">${esc("אחסון אימג'ים")}</div>`;
  if (pct == null) return `<div class="kpi kpi-store "><div class="v">${OVERVIEW ? "לא ידוע" : "—"}</div>${label}`
    + (OVERVIEW ? `<div class="store-nums"><span>השרת לא החזיר נתוני אחסון</span></div>` : "") + `</div>`;
  const used = Math.max(0, st.total_bytes - st.free_bytes), lvl = homeStorageLevel(pct, st);
  return `<div class="kpi kpi-store ${lvl || "info"}"><div class="v"><bdi dir="ltr">${esc(fmtBytes(st.free_bytes))}</bdi> <small>פנוי</small></div>${label}`
    + `<div class="bar-row"><div class="bar ${lvl}" role="progressbar" aria-label="שימוש באחסון" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><i style="--w:${pct}%"></i></div><span class="pct">${pct}%</span></div>`
    + `<div class="store-nums"><span>בשימוש <bdi dir="ltr">${esc(fmtBytes(used))}</bdi></span><span>קיבולת <bdi dir="ltr">${esc(fmtBytes(st.total_bytes))}</bdi></span></div></div>`;
}

/* משנה הכותרת = סיכום (console-full.html): "N אימג'ים · N מחשבים (N מחוברים) · עודכן HH:MM".
   ‏"עודכן" = שעת השרת בקריאת /overview האחרונה (`now`). מה שלא נקרא — לא מוצג. */
function homeSummary() {
  const o = OVERVIEW;
  if (!o) return "";
  const on = homeConnected(), parts = [];
  if (o.images != null) parts.push(o.images === 1 ? "אימג' אחד" : `${o.images} אימג'ים`);
  if (o.machines != null) parts.push(`${o.machines} מחשבים${on != null ? ` (${on} מחוברים)` : ""}`);
  if (o.now) parts.push(`עודכן ${fmtClock(o.now)}`);
  return esc(parts.join(" · "));
}

/* כרטיס "סבב פעיל" (console-full.html P.home): שם האימג', פס, ושורת משנה — מחשבים · קצב.
   סבב שיכפול: ההתקדמות היא דיסקים שנכתבו מתוך היעד (‏/overview.room — אין בו בייטים), הקצב
   מ-throughput_bps (#989; ‏null = לא נמדד — לא מוצג). אין סבב = כפתור "התחל סבב". */
function homeRoundBlock(name, pct, cls, meta, extra = "") {
  const known = typeof pct === "number" && Number.isFinite(pct);
  const w = known ? Math.max(0, Math.min(100, pct)) : 0;
  return `<div class="round"><div class="rh"><b>${esc(name)}</b><span class="pct">${known ? w + "%" : "—"}</span></div>`
    + `<div class="bar ${cls}" role="progressbar" aria-valuemin="0" aria-valuemax="100"${known ? ` aria-valuenow="${w}"` : ""}><i style="--w:${w}%"></i></div>`
    + `<p class="rm">${meta.filter(Boolean).join(" · ")}</p>${extra}</div>`;
}
/* נדב 17/10 (room_855f6a13): סבב שיכפול חי הופיע פעמיים — כ-`/overview.room` וגל שלו כ-`.session`
   ("0% · 1 מחשבים" מול "19% · 1/3 מחשבים"). הגל של הסבב הוא חלק מהסבב, לא סבב נוסף. */
function overviewSession(o) {
  const s = o.session;
  return s && o.room && o.room.wave_session_id && s.id === o.room.wave_session_id ? null : s;
}
/* האחוז של סבב השיכפול: בזמן שגל משדר — הבייטים של הגל (כמו wavePct במסך החדר); אחרת דיסקים
   שנכתבו מתוך היעד. ‏null = לא נמדד. */
function roomRoundPct(o) {
  const r = o.room, s = o.session;
  if (s && r.wave_session_id && s.id === r.wave_session_id && s.state === "running") {
    const p = sessionProgressPct(s);
    if (p != null) return p;
  }
  return r.target_drives ? Math.round(100 * (r.written_drives || 0) / r.target_drives) : null;
}
function homeRoundCard() {
  const o = OVERVIEW || {};
  const blocks = [];
  let acts = "";
  if (o.room) {
    const r = o.room, failed = r.state === "failed";
    const machines = Array.isArray(r.target_slots) ? r.target_slots.length : null;
    blocks.push(homeRoundBlock(r.image_name || "סבב שיכפול", roomRoundPct(o), failed ? "err" : "", [
      failed ? esc(`נכשל: ${r.failed_reason || "סיבה לא ידועה"}`) : esc(stateLabel(r.wave_state)),
      machines != null ? esc(`${machines} מחשבים`) : "",
      esc(`${r.written_drives || 0}/${r.target_drives || 0} דיסקים נכתבו`),
      r.rate_bps != null ? ltr(fmtBytes(r.rate_bps) + "/s") : ""]));
    acts = `<button class="btn sm" onclick="selectPageById('deploy')">לחדר המשכפלים</button>`;
  }
  if (overviewSession(o)) {
    const s = o.session, failed = s.state === "failed", open = s.state === "open";
    const wait = open && s.starts_in_seconds != null
      ? `מתחיל בעוד ${Math.floor(s.starts_in_seconds / 60)}:${String(s.starts_in_seconds % 60).padStart(2, "0")}` : "";
    blocks.push(homeRoundBlock(sessionImage(s) || "סבב הפצה", sessionProgressPct(s), failed ? "err" : "", [
      esc(failed ? sessionStateText(s) : open ? "ממתין להצטרפות" : "משדר"), esc(sessionGroup(s)),
      esc(`${s.joined || 0}/${sessionExpected(s)} מחשבים`), esc(wait)],
      open ? `<div class="acts"><button class="btn sm" onclick="startRound()">התחל עכשיו</button></div>` : ""));
    if (!acts) acts = `<button class="btn sm" onclick="openRoundDetail()">פרטים</button>`;
  }
  const body = blocks.length ? blocks.join("")
    : UI.empty("בחרו אימג' ומחשבי יעד כדי להתחיל.", `<button class="btn primary" onclick="selectPageById('deploy')">התחל סבב</button>`, "אין סבב פעיל");
  return UI.card({ title: "סבב פעיל", acts, cls: isAdmin() ? "c6" : "c12", body });
}

/* שורות "מה קורה עכשיו": סבב, סבב שיכפול, משיכות, קליטות, העברות לשרתי המשנה. */
function homeNowRows(all = false) {
  const rows = [];
  const o = OVERVIEW || {};
  const s = overviewSession(o);
  if (s) {
    const open = s.state === "open";
    rows.push([UI.name(`סבב הפצה — ${sessionImage(s)}`, `${sessionGroup(s)} · ${sessionStateText(s)}`),
      esc(`${sessionExpected(s)} תחנות`), UI.barRow(sessionProgressPct(s), "", open ? `${s.joined || 0}/${sessionExpected(s)}` : null),
      UI.status(s.state === "failed" ? "err" : open ? "run" : "ok", s.state === "failed" ? sessionStateText(s) : open ? "ממתין להצטרפות" : "משדר"),
      UI.acts(open ? [["התחל עכשיו", "startRound()"], ["פרטים", "openRoundDetail()"]] : [["פרטים", "openRoundDetail()"]])]);
  }
  if (o.room) {
    const r = o.room, machines = Array.isArray(r.target_slots) ? r.target_slots.length : null;
    rows.push([UI.name(`סבב שיכפול — ${r.image_name || ""}`, `גל ${r.wave_number || 1} · פתח ${r.opened_by || ""}`),
      esc(`${machines != null ? machines + " מחשבים · " : ""}${r.target_drives || 0} דיסקים`),
      UI.barRow(roomRoundPct(o), "", `${r.written_drives || 0}/${r.target_drives || 0}`),
      UI.status(r.wave_state === "running" ? "run" : "warn", stateLabel(r.wave_state)),
      UI.acts([["לחדר המשכפלים", "selectPageById('deploy')"]])]);
  }
  for (const p of o.pulls || []) for (const m of p.members || []) {
    const v = Progress.view(m);
    rows.push([UI.name(`משיכה — ${p.image_name || ""}`, m.hostname || m.name || m.mac || ""), "יוניקאסט",
      UI.barRow(v.percent, "", v.label), UI.status("run", "מושכת"), ""]);
  }
  for (const t of capturesOnly(CAPTURE_TASKS)) {
    const active = captureInFlight(t);
    if (!all && !active) continue;
    const v = Progress.view(t);
    const cls = t.state === "failed" ? "err" : t.state === "done" ? (t.error ? "warn" : "ok") : t.state === "pending" ? "warn" : "run";
    const label = t.state === "pending" ? "ממתין שהמחשב יעלה ב-PXE" : t.state === "running" ? "קולט" : t.state === "verifying" ? VERIFYING_LABEL
      : t.state === "done" ? (t.error ? "הושלם עם אזהרה" : "הושלם") : t.state === "failed" ? "נכשל" : t.state;
    // ‏#1253: דיסק המקור כווץ לקליטה הזו — יוחזר בסופה (לא "דורש טיפול"). ‏/tasks שלא נקרא — לא כאן.
    const shrunk = active && t.state !== "verifying" && !HOME.err.tasks ? (SHRINK_RECORDS || []).filter((r) => shrinkOfTask(r, t))
      .map((r) => ` · ${esc(portLabel(findMachine(r.mac), r.port))} מכווץ — יוחזר בסוף הקליטה`).join("") : "";
    rows.push([UI.nameHtml(`קליטת אימג' — ${t.name || ""}`, `${esc(t.machine || t.mac || "")}${t.disk ? " · " + ltr(t.disk) : ""} · ${ltr(fmtDate(t.created_at) + " " + fmtClock(t.created_at))}${shrunk}`),
      t.folder ? esc(`תיקיית ${t.folder}`) : "שורש הספרייה", UI.barRow(v.percent, cls === "err" ? "err" : ""),
      UI.status(cls, label + (t.error ? " — " + t.error : "")), UI.acts([["לספרייה", "selectPageById('images')"]])]);
  }
  for (const t of HOME.transfers || []) {
    const active = ["queued", "sending", "verifying"].includes(t.state);
    if (!all && !active && t.state !== "failed") continue;
    const pct = t.bytes_total ? Math.round(100 * (t.bytes_sent || 0) / t.bytes_total) : null;
    const cls = t.state === "failed" ? "err" : t.state === "done" ? "ok" : t.state === "queued" ? "warn" : "run";
    const label = t.state === "verifying" && typeof transferStateLabel === "function" ? transferStateLabel(t)[0]   // ‏#1781: מי מאמת — הראשי (משיכה) או שרת המשנה
      : { queued: "ממתין בתור", sending: "שולח", verifying: "מאמת", done: "הושלם", failed: "נכשל" }[t.state] || t.state;
    const primary = ME.server_name || "ראשי";
    // ‏#1462: קצב/ETA/זמן שעבר — אותה פונקציה של דף שרתי המשנה (branches.js), רק ממה שנמדד.
    const pace = typeof transferPace === "function" ? transferPace(t) : "";
    const title = t.direction === "pull"
      ? `העברה ${t.node_label || t.node_id} → ${primary} — ${t.image_name || t.image_id}`
      : `העברה לשרת המשנה ${t.node_label || t.node_id} — ${t.image_name || t.image_id}`;
    rows.push([UI.nameHtml(title, `${ltr(fmtDate(t.created_at) + " " + fmtClock(t.created_at))} · ${esc(t.started_by || "")}`),
      esc(t.node_label || t.node_id || ""), UI.barRow(pct, cls === "err" ? "err" : t.state === "verifying" ? "indeterminate" : ""),
      UI.status(cls, label + (pace ? " · " + pace : "") + (t.error ? " — " + t.error : "")),
      UI.acts((t.direction === "pull" && active ? [["ביטול", `cancelBranchTransfer('${encodeId(t.id)}')`]] : []).concat([["לשרתי המשנה", "selectPageById('branches')"]]))]);
  }
  return rows;
}

function homeNowCard(all = false) {
  const unread = [HOME.err.tasks && "משימות", HOME.err.transfers && "העברות"].filter(Boolean);
  const warn = unread.length ? UI.note("warn", esc(`לא נקראו: ${unread.join(", ")} — ${HOME.err.tasks || HOME.err.transfers}`)) : "";
  const grid = UI.datagrid({ columns: ["פעילות", "יעד", "התקדמות", "מצב", ""], rows: homeNowRows(all),
    empty: all ? "אין משימות עדיין" : "אין פעילות עכשיו — פתח סבב הפצה או קלוט אימג'" });
  return UI.card({ title: all ? "משימות" : "מה קורה עכשיו", small: all ? "20 הקליטות האחרונות וכל ההעברות" : "מתעדכן כל 2 שניות",
    cls: all || !isAdmin() ? "c12" : "c6", flush: true, body: warn + grid });   // ‏deploy: בלי "דורש טיפול" לצידו
}

/* "דורש טיפול" (apple-pending-4 · 4; ‏#1300: פתוח כברירת מחדל): שורה מתחת לכותרת עם מונה כתום, וכפתור פעולה לכל פריט.
   דיסקים אדומים, דיסקים מכווצים, מכונות לא רשומות, שרתי משנה שלא מגיבים, בדיקות בריאות
   warn/bad. ריק אמיתי ≠ "לא נקרא" (עיקרון 5). טקסט גולמי באנגלית (שגיאת מערכת מהשרת)
   לא מוצג בגוף: הוא עובר ל"פרטים טכניים" בתוך הפריט. */
let HOME_ATTN_OPEN = true;   // ‏#1300: פתוח כברירת מחדל (console-full.html); סגירה נשמרת בין רענונים
/* ‏#1253: רשומת כיווץ פתוחה מול משימות הקליטה. הרשומה שייכת לקליטה שלה
   (`task_id`); רשומה בלי task_id (מלפני השדה) — לקליטה על אותה מכונה. */
function shrinkOfTask(r, t) { return r.task_id ? t.id === r.task_id : t.mac === r.mac; }
/* "active" רק בראיה חיובית: המשימה של הרשומה ב-pending/running ב-/tasks
   שנקרא עכשיו. ‏/tasks שלא נקרא (או שהקריאה האחרונה נכשלה) = "unknown" —
   לא הסתרה ולא "נשכח" (עיקרון 5). משימה שאינה ברשימה = "stale": האזהרה. */
function shrinkCaptureState(r) {
  if (!CAPTURE_TASKS_READ || HOME.err.tasks) return "unknown";
  return (CAPTURE_TASKS || []).some((t) => (t.state === "pending" || t.state === "running") && shrinkOfTask(r, t)) ? "active" : "stale";
}
/* טקסט גולמי = רוב האותיות לטיניות (שגיאת מערכת/נתיב/שם קובץ): "timeout", "chunkcast לא נמצא".
   משפט עברי שמזכיר "SATA" או שם מכונה נשאר בגוף הפריט. */
function isRawTechnical(text) {
  const t = String(text == null ? "" : text);
  const latin = (t.match(/[A-Za-z]/g) || []).length, hebrew = (t.match(/[֐-׿]/g) || []).length;
  return latin >= 4 && latin > hebrew;
}
function isSystemDiagnostic(text) {
  return /\b(?:Errno\s+\d+|Permission denied)\b/i.test(text || "");
}
function technicalDetails(text) {
  return `<details class="tech"><summary>פרטים טכניים</summary><code dir="ltr">${esc(text)}</code></details>`;
}
/* ‏action = [תווית, onclick] — כפתור בעמודה נפרדת בקצה השורה (console-full.html P.home), לא קישור בתוך הטקסט. */
function attnItem(cls, mainHtml, action = null, tech = "") {
  const techHtml = tech ? `<details class="tech"><summary>פרטים טכניים</summary><code dir="ltr">${esc(tech)}</code></details>` : "";
  const btn = action ? `<button class="btn sm flat" onclick="${action[1]}">${esc(action[0])}</button>` : "";
  return `<li class="attn-i ${cls}"><span class="dot" aria-hidden="true"></span><div class="b">${mainHtml}${techHtml}</div>${btn}</li>`;
}
function homeAttention() {
  const items = [];
  // ‏#1300: אחסון מ-90% — שורה כאן, באותם ספים של כרטיס האחסון (כתום 90%, אדום 95%);
  // ‏#1737: וגם כשהפנוי מתקרב לרזרבה למערכת — אז השורה אומרת מה השרת שומר ולמה.
  const st = OVERVIEW && OVERVIEW.storage, spct = homeStoragePct(st);
  const slvl = spct == null ? "" : homeStorageLevel(spct, st), keep = homeStorageReserve(st);
  const keepNote = keep && st.free_bytes < 5 * keep ? ` השרת שומר ${ltr(fmtBytes(keep))} למערכת (ה-DB, היומנים ועדכוני השרת), ומסרב לכל קליטה, העלאה או העברה של אימג' שתשאיר פחות מזה.` : "";
  if (slvl) items.push(attnItem(slvl, homeStorageLine(st, spct, keep, keepNote), ["לאחסון", "selectPageById('storage')"]));
  // נדב 18/10: שום מידע על דיסקים כאן — לא כשלי כתיבה (אדום/כתום), לא SMART ולא "נקה אחרי החלפה". הם בדף
  // "מחשבים" (לשונית "דיסקים אדומים", עם "נקה"), בחלון המכונה ("נקה אחרי החלפה"), במגירות ובמסכי המשכפל;
  // דף "דיסקים" — #1765.
  for (const r of SHRINK_RECORDS || []) {
    const st = shrinkCaptureState(r);
    if (st === "active") continue;   // ‏#1253: יוחזר בסוף הקליטה — שורה ב"מה קורה עכשיו"
    const where = `${esc(machineName(findMachine(r.mac)) || r.mac)} · ${esc(portLabel(findMachine(r.mac), r.port))}`;
    items.push(attnItem("warn", st === "unknown"
      ? `<b>דיסק מכווץ — לא נבדק</b> — ${where} כווץ לקליטה. רשימת הקליטות לא נקראה, ולכן לא ידוע אם הקליטה עדיין רצה ותחזיר אותו בסופה.`
      : `<b>דיסק מכווץ</b> — ${where} כווץ לקליטה ולא הוחזר לגודלו.`, ["למחשבים", "selectPageById('machines')"]));
  }
  // ‏#2533: השרת מתריע על אימג'ים שאינם מופצים (פורמט ישן / אינדקס לא תואם). ‏IMAGES שלא נקרא = אין שורה.
  const fmtBad = (IMAGES || []).filter(imageFormatProblem);
  const fmtOld = fmtBad.filter((r) => imageFormatProblem(r) === "legacy_format").length, fmtOther = fmtBad.length - fmtOld;
  if (fmtOld) items.push(attnItem("warn", fmtOld === 1 ? `<b>אימג' אחד בפורמט ישן</b> — אינו מופץ עד שייקלט מחדש.` : `<b>${fmtOld} אימג'ים בפורמט ישן</b> — אינם מופצים עד שייקלטו מחדש.`, ["לאימג'ים", "selectPageById('images')"]));
  if (fmtOther) items.push(attnItem("err", fmtOther === 1 ? `<b>אימג' אחד פגום</b> — אינו מופץ; יש לקלוט אותו מחדש.` : `<b>${fmtOther} אימג'ים פגומים</b> — אינם מופצים; יש לקלוט אותם מחדש.`, ["לאימג'ים", "selectPageById('images')"]));
  for (const d of HOME.net || []) {
    if (d.registered) continue;
    items.push(attnItem("warn", `<b>מכונה לא רשומה</b> ברשת ההפצה — <span class="mono">${esc(d.mac)}</span>${d.ip ? ` קיבלה ${ltr(d.ip)}` : ""} · ${ltr(fmtDate(d.last_seen) + " " + fmtClock(d.last_seen))}.`, ["רשום", "openNewMachine()"]));
  }
  for (const n of HOME.nodes || []) {
    const st = SECONDARY_STATUS[n.id];
    if (n.disabled_at || !st || st.connected) continue;
    const raw = st.error && isRawTechnical(st.error);
    items.push(attnItem("err", `<b>שרת משנה ${esc(n.label)} לא מגיב</b>${st.error && !raw ? " — " + esc(st.error) : ""}.`, ["פרטי שרת המשנה", "selectPageById('branches')"], raw ? st.error : ""));
  }
  // נדב 18/10: בלי כרטיס "שרתי משנה" בסקירה — רשימה שלא נקראה נאמרת כאן, גם כשיש פריטים אחרים
  // (עד כאן היא הופיעה רק כשהרשימה ריקה, ובכרטיס). לא נקרא ≠ אין שרתי משנה (עיקרון 5).
  if (HOME.err.nodes) {
    const raw = isRawTechnical(HOME.err.nodes);
    items.push(attnItem("warn", `<b>רשימת שרתי המשנה לא נקראה</b>${raw ? "" : " — " + esc(HOME.err.nodes)} — לא ידוע אם הם עונים.`, ["לשרתי המשנה", "selectPageById('branches')"], raw ? HOME.err.nodes : ""));
  }
  for (const c of Array.isArray(HEALTH) ? HEALTH : []) {
    if (c.state !== "warn" && c.state !== "bad") continue;
    const action = c.id === "deploy_net" ? (netDeployUnset() ? ["הגדר רשת הפצה…", "netPickDeploy()"] : ["הגדר רשת הפצה", "openNetwork(2)"]) : ["לבריאות", "selectPageById('health')"];   // ‏#3029: לא הוגדרה = אין לשונית, הכפתור פותח את החלון
    const raw = c.detail && (isRawTechnical(c.detail) || isSystemDiagnostic(c.detail));
    items.push(attnItem(c.state === "bad" ? "err" : "warn", `<b>${esc(c.label)}</b>${c.detail && !raw ? " — " + ltrRuns(c.detail) : ""}.`, action, raw ? c.detail : ""));
  }
  // ‏#1049 שלב ב': שערי בדיקת המכונה (סוללה, שעון, NVMe, קריסה, כפילות IP, CRC)
  // — מוצגים, אינם עוצרים סבב. רשימה ריקה = לא נמצא במה שנמדד, לא "הכול תקין".
  for (const m of MACHINES || []) {
    for (const v of Array.isArray(m.probe_verdicts) ? m.probe_verdicts : []) {
      if (String(v.key || "").startsWith("nvme:")) continue;   // נדב 18/10: SMART של דיסק — בחלון המכונה, לא כאן
      items.push(attnItem(v.level === "err" ? "err" : "warn", `<b>${esc(machineName(m) || m.mac)}</b> — ${esc(v.text_he || v.key || "")}.`, ["פרטי המכונה", `openMachineDetail('${encodeId(m.mac)}')`]));
    }
  }
  // ‏#1997: שם שנרשם לפני הכלל ואינו שם מחשב — השרת מסמן (name_problem / label_problem /
  // server_name_problem), והפריט פותח את שינוי השם. אין מיגרציה שמשנה שם לבד.
  const nameItem = (what, name, problem, onclick) => attnItem("warn",
    `<b>${what} לא חוקי — ${esc(name)}</b> — ${esc(problem)}.`, ["שנה שם", onclick]);
  if (!SERVER_CTX && ME && ME.server_name_problem) items.push(nameItem("שם השרת", ME.server_name, ME.server_name_problem, "hostnameSheet()"));
  for (const n of HOME.nodes || []) {
    if (n.label_problem) items.push(nameItem("שם שרת משנה", n.label, n.label_problem, `renameBranchNode('${encodeId(n.id)}')`));
  }
  for (const m of MACHINES || []) {
    if (m.name_problem) items.push(nameItem("שם מחשב", machineName(m), m.name_problem, `renameMachine('${encodeId(m.mac)}')`));
  }
  const unread = [!Array.isArray(HEALTH) && "בריאות", HOME.err.net && "רשת"].filter(Boolean);   // שרתי משנה — פריט משלו, למעלה
  if (!items.length) {
    // ריק אמיתי = שורה שקטה שאומרת זאת; "לא נקרא" = הודעה בשם (לא ניתן לומר שאין מה לטפל)
    return unread.length ? `<div class="c12">${UI.note("warn", esc(`לא נקראו: ${unread.join(", ")} — לא ניתן לומר שאין מה לטפל`))}</div>` : `<div class="c12 attn-none">אין פריטים לטיפול</div>`;
  }
  const worst = items.some((i) => i.includes('attn-i err')) ? "err" : "warn";
  return `<details class="c12 attn ${worst}" id="home-attn"${HOME_ATTN_OPEN ? " open" : ""} ontoggle="HOME_ATTN_OPEN=this.open"><summary>${uiIcon("warn")}<span title="${esc(COUNTER_WHAT.attn)}">דורש טיפול</span><span class="cnt">${items.length}</span></summary><ul>${items.join("")}</ul></details>`;
}

/* ‏#968: החומרה מגיעה מהשרת (severity ב-/journal, נקבעת ב-journal_he.py לצד
   התרגום) — לא היוריסטיקה על שם ה-event. כאן רק מיפוי לשם המחלקה בציר-הזמן;
   ערך זר/חסר = "info" (ניטרלי), לא ניחוש. */
const JOURNAL_CLS = { ok: "ok", warn: "warn", err: "err", info: "info" };
function journalCls(row) { return JOURNAL_CLS[row && row.severity] || "info"; }

function homeEvents(limit) {
  const journal = Array.isArray(HOME.journal) ? HOME.journal : null;
  const acts = `<button class="btn sm flat" onclick="selectPageById('logs')">ליומן המלא ←</button>`;
  let body;
  if (!journal) body = UI.note("warn", esc("היומן לא נקרא" + (HOME.err.journal ? ": " + HOME.err.journal : " עדיין")));
  else if (!journal.length) body = UI.empty("אין אירועים עדיין");
  else body = UI.timeline(journal.slice(0, limit).map((r) => ({
    t: isToday(r.ts) ? fmtClock(r.ts) : fmtDate(r.ts), cls: journalCls(r),
    text: esc(r.label || r.text || r.event || ""), who: r.user || "" })));
  return UI.card({ title: limit >= 50 ? "אירועים" : "אירועים אחרונים", small: limit >= 50 ? "50 האחרונים" : "", acts, cls: "c12", body });
}

/* ‏"שירותים" (console-full.html P.home, #1300): ארבעה אריחים קצרים — שם, נקודת מצב ומילה אחת.
   ‏/ports ו-DHCP (‏/net של net.js); הפירוט (פורט, שגיאה) ב-title של האריח ובדף הבריאות.
   לא נקרא נשאר אפור ו"לא נבדק" — לא ירוק (עיקרון 5). שורת המשנה של הכרטיס: זהות השרת
   (שם · כתובת ההפצה · גרסה · זמן פעילות, ‏#968) — שורה שקטה מתחת לאריחים; עברה לכאן מכותרת העמוד. */
const SVC_WORD = { ok: "פעיל", warn: "דורש בדיקה", err: "תקלה" };
function homeServerCard() {
  const ports = Array.isArray(HOME.ports) ? HOME.ports : null;
  const port = (id) => {
    if (!ports) return ["", "לא נבדק", HOME.err.ports ? "לא נקרא: " + HOME.err.ports : "לא נקרא עדיין"];
    const p = ports.find((x) => x.id === id);
    if (!p) return ["", "לא נבדק", "לא מדווח"];
    const cls = healthStatusClass(p.state);
    return [cls, SVC_WORD[cls] || healthStatusLabel(p.state), `${healthStatusLabel(p.state)} · ${p.port}`];
  };
  const nic = (typeof NICS !== "undefined" && Array.isArray(NICS)) ? NICS.find((n) => n.enabled) : undefined;
  const dcls = nic ? dhcpLiveClass(nic.dhcp_live && nic.dhcp_live.state) : "";
  const dhcp = nic ? (dcls === "ok" || dcls === "warn" ? [dcls, SVC_WORD[dcls]] : ["", nic.dhcp_live_label || "לא נבדק"]).concat(`${nic.name} · ${nic.dhcp_live_label || ""}`)
    : (nic === undefined ? ["", "לא נבדק", "לא נקרא"] : ["", "לא מוגדר", "לא מוגדר"]);
  const tiles = [["שרת", ...port("http_console")], ["פורט TFTP", ...port("tftp")], ["DHCP הפצה", ...dhcp], ["מולטיקאסט", ...port("multicast")]];
  const acts = `<button class="btn sm flat" onclick="selectPageById('health')">לבריאות</button>`;
  const body = `<div class="tiles">${tiles.map(([name, cls, word, detail]) => `<div class="tile" title="${esc(detail)}"><span class="led ${cls}"></span><div><div class="tt">${esc(name)}</div><small>${esc(word)}</small></div></div>`).join("")}</div>`;
  const who = [esc(ME && ME.server_name || ""), homeDeployIp(), ME && ME.version ? esc(ME.version) : "", homeUptime()].filter(Boolean).join(" · ");
  return UI.card({ title: "שירותים", acts, cls: "c6", body: body + (who ? `<div class="svc-who">${who}</div>` : "") });
}

/* נדב 18/10: כרטיס "שרתי משנה" יצא מהסקירה — "יש בשביל זה את הלשוניות" (צמתי המשנים בעץ).
   ההתראות נשארות: שרת משנה שלא מגיב או רשימה שלא נקראה — ב"דורש תשומת לב" (homeAttention). */

/* ‏#1300 (הצעה ג'): "מה קורה עכשיו" הוא דוק המשימות — נפתח לבד כשמתחילה פעילות (מעבר מ-0 ליותר),
   ולא נפתח שוב אחרי שהמפעיל סגר אותו באמצע אותה פעילות. הספירה — activityRows של הדוק עצמו. */
let HOME_DOCK_HAD = null;   // null = עוד לא נדגם אחרי כניסה: פעילות שכבר רצה בכניסה לא פותחת את הדוק (נדב 17/10)
function homeDockAuto() {
  try {
    const n = activityRows().rows.length;
    const panel = document.getElementById("taskPanel");
    if (HOME_DOCK_HAD === null) { HOME_DOCK_HAD = n > 0; return; }
    if (n && !HOME_DOCK_HAD && panel && !panel.classList.contains("open")) toggleTaskPanel();
    HOME_DOCK_HAD = n > 0;
  } catch (e) { /* קוסמטי — בלי DOM מלא לא נופלים */ }
}

/* ‏#968: "פעיל 6 ימים 3 שעות" מ-/me.uptime_seconds (המכונה, /proc/uptime);
   ‏null = השרת לא הצליח לקרוא → "זמן פעילות לא נבדק" — בשם, לא 0 (עיקרון 5). */
function fmtUptime(seconds) {
  const s = Number(seconds);
  if (seconds == null || !Number.isFinite(s) || s < 0) return "";
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  if (d) return `${d} ${d === 1 ? "יום" : "ימים"} ${h} ${h === 1 ? "שעה" : "שעות"}`;
  if (h) return `${h} ${h === 1 ? "שעה" : "שעות"} ${m} ${m === 1 ? "דקה" : "דקות"}`;
  return `${m} ${m === 1 ? "דקה" : "דקות"}`;
}
/* ‏#1932: בהקשר שרת משנה — מה-/overview שלו (‏/me אינו עובר בערוץ, ו-ME.uptime_seconds שם null). */
function homeUptime() {
  const s = SERVER_CTX ? (OVERVIEW ? OVERVIEW.uptime_seconds : null) : (ME ? ME.uptime_seconds : null);
  if (s == null) return `<span class="muted">זמן פעילות לא נבדק</span>`;
  return esc(`פעיל ${fmtUptime(s)}`);
}
/* ‏#968: כתובת השרת בעיני התחנות (/me.deploy_ip); ‏null = רשת ההפצה לא הוגדרה (#1088). */
function homeDeployIp() {
  if (!ME || !("deploy_ip" in ME)) return "";
  return ME.deploy_ip ? `<span class="mono">${esc(ME.deploy_ip)}</span>` : `<span class="muted">רשת הפצה לא הוגדרה</span>`;
}

function home(tab = 0) {
  const tabs = homeTabs();
  const o = OVERVIEW;
  const h = homeHealth();
  const pill = isAdmin()
    ? (Array.isArray(HEALTH) ? `<span title="${esc(COUNTER_WHAT.health)}">${UI.pill(h.cls, !h.failing.length ? "שרת פעיל" : h.cls === "err" ? `${h.failing.length} ${h.failing.length === 1 ? "תקלה" : "תקלות"}` : `${h.failing.length} ${h.failing.length === 1 ? "אזהרה" : "אזהרות"}`)}</span>` : UI.pill("", "לא נבדק"))
    : (o && o.session ? UI.pill(o.session.state === "failed" ? "err" : "info", sessionStateText(o.session)) : UI.pill("", "אין סבב"));
  // ‏#1300: כמו המוקאפ — "סבב חדש" ורענון. הקליטה — בדף האימג'ים ("קליטה ממחשב בנייה").
  const actions = `<button class="btn primary" onclick="selectPageById('deploy')">${uiIcon("plus")} סבב חדש</button>`
    + `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`;
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים" }, { label: "סקירה כללית" }], icon: "t-home",
    name: "סקירה כללית", sub: homeSummary(), pill, actions, tabs, tab, compact: true });
  const stale = overviewError ? `<div class="c12">${UI.note("warn", esc(overviewError))}</div>` : "";
  let body;
  if (tab === 1) body = homeNowCard(true);
  else if (tab === 2 && isAdmin()) body = homeEvents(50);
  else if (!o && !overviewError) body = `<div class="c12">${pagePlaceholder()}</div>`;
  else body = backupOffBarHtml(backupOffFromHealth()) + (isAdmin() ? homeAttention() : "") + homeKpis() + homeRoundCard() + (isAdmin() ? homeServerCard() : "");   // #2865: the bar first
  homeDockAuto();
  return `<div class="page aligned">${header}<div class="body">${stale}${body}</div></div>`;
}

/* ---------- #954 גל 4: סבב הפצה — חדר המשכפלים (#695) ----------
   נבנה לפי docs/design/console-redesign/deploy.md (§"המבנה — חדר המשכפלים", מוקאפ
   deploy-room.png שנדב אישר 17/09). v1 = משכפלים בלבד (הכרעת נדב 17/09 10:20): הלשונית
   הראשונה היא החדר; "כיתה" = קוד ה-session הקיים כמו שהוא, עטוף בכרטיס; "היסטוריה" =
   דורש API. ‏18/10 (נדב: "לא לפי המוקאפ"): הלשונית הראשונה בנויה אחד-לאחד לפי
   docs/design/apple-mockups/console-full.html (P.deploy) — שלושה אריחים, כרטיס "חדר המשכפלים"
   וכרטיס לכל משכפל (roomMachHtml); בלי סבב — מצב ריק עם "התחל סבב". מקורות: /room (round, machines[].drawer_list,
   stream_stalled, disk_floor #953), /images (min_target_bytes #953), /machines (prompt —
   השאלה למפעיל #906), /disk-failures (אדום), /net (IP). כתיבה — רק ה-endpoints הקיימים:
   POST /room, /room/start, /room/wake, /room/close (חלון אישור, #1270); בלי שינוי שרת.
   ההכרעה על SMART (נדב 16/09): כתום = בלי תשובה ממשיך לכתוב, אדום = בלי תשובה מדלג —
   לעולם לא דילוג בשני המקרים. ‏#1732/#2042: אדום אינו נשאל, כתום נכתב בלי שאלה — ושאלת ה-SMART עם
   התשובה מהקונסולה (#989 ס׳ 2, POST /room/answer) הוסרה ב-#2044;
   קצב הזרם ובלוקים ששודרו שוב — מ-/room.round (#989). מה שאין לו API — מספר הגלים הכולל, היסטוריה, דילוג מרחוק — טקסט,
   לא נתון מומצא (README §8, עיקרון 5). */
const DEPLOY = { err: "", roomErr: "", busy: false, form: { image: "", folder: null, src: "library", builder: "", disk: "", target: "", drv: false, drvMap: {}, sel: {} } };
/* ‏#1269: ‏GET /room/driver-models — ‏null = לא נקרא (≠ [] אין בספרייה דגם עם חבילה) */
let DRIVER_MODELS = null;
const WAVE_HE = { open: "ממתין להצטרפות", running: "משדר", failed: "הגל נכשל", closed: "הגל נסגר" };

function deployTabs() {
  return classroomsOn() ? ["חדר המשכפלים", "כיתה", "היסטוריה"] : ["חדר המשכפלים", "היסטוריה"];
}
function roomOperator() { return !!ME && ["admin", "deploy"].includes(ME.role); }   // ‏room.ROOM_OPERATOR_ROLES
/* רשומות המחשבים לגריד: המגירות תמיד מ-/room (‏drawer_list נושא port/serial/model/size/smart
   גם בלי סבב) — כך גם deploy, שאינו מגיע לדף המחשבים, רואה את החדר במלואו; prompt
   ו-drawer_count המוגדר מ-/machines כשנקרא. */
function roomMachines() {
  return sortMachinesBySuffix((ROOM && ROOM.machines || []).map((rm) => {
    const m = findMachine(rm.mac) || {};
    /* ‏#3123: `suffix` נשאר השם הטכני (ה-confirm_name שהשרת משווה אליו); מה שרואים הוא display_name. */
    return { ...m, mac: rm.mac, suffix: m.suffix || m.name || rm.name || rm.mac, display_name: m.display_name || rm.display_name || null,
      group_id: m.group_id || "grp_CLONERS",
      drawer_count: rm.drawer_count != null ? rm.drawer_count : (m.drawer_count ?? null),
      drawer_slots: Array.isArray(rm.drawer_slots) ? rm.drawer_slots : (m.drawer_slots ?? null),   // #1485
      disks: Array.isArray(rm.drawer_list) ? rm.drawer_list : (m.disks ?? null), prompt: m.prompt || null,
      disk_probe: rm.disk_probe ?? m.disk_probe ?? null };
  }));
}
/* נדב 17/10: במסך הסבב — רק המשכפלים שהסבב כותב אליהם (‏round.target_slots); בלי סבב, או סבב
   ישן בלי בחירה (null), — כולם, כמו במסך הבחירה. אותו כלל בגואי (guistate.sh). */
function roundMachines(kids, r) {
  if (!r || !Array.isArray(r.target_slots)) return kids;
  const macs = new Set(r.target_slots.map((t) => t.mac));
  return kids.filter((m) => macs.has(m.mac));
}
/* אחוז הגל: ממוצע המגירות שהצטרפו ומדווחות (‏done = 100). ‏null = אין דיווח, לא 0 (עיקרון 5). */
function wavePct() {
  const ds = (ROOM && ROOM.machines || []).filter((rm) => rm.joined).flatMap((rm) => rm.drawer_list || [])
    .filter((d) => d.state === "done" || (d.state && d.bytes_total > 0));
  if (!ds.length) return null;
  return Math.round(ds.reduce((s, d) => s + (d.state === "done" ? 100 : 100 * (d.bytes_written || 0) / d.bytes_total), 0) / ds.length);
}
function roomStats(kids) {
  const all = kids.map((m) => ({ m, slots: machineSlots(m).slots }));
  const pick = (fn) => all.flatMap(({ m, slots }) => slots.filter((s) => fn(s, m)).map((s) => ({ m, s })));
  return {
    slots: all.reduce((n, x) => n + x.slots.length, 0), filled: pick((s) => s.disk).length,
    writing: pick((s) => s.live && (s.live.state === "writing" || s.live.state === "verifying")),
    red: pick((s) => s.disk && slotClass(s) === "err"), warn: pick((s) => s.disk && ["warn", "yel"].includes(slotClass(s))),
    empty: pick((s, m) => !s.disk && !!(roomMachine(m.mac) || {}).awake),   // חריץ פנוי = במכונה מחוברת; מכונה כבויה נספרת פעם אחת
    off: kids.filter((m) => { const rm = roomMachine(m.mac); return rm && !rm.awake; }),
    awake: kids.filter((m) => { const rm = roomMachine(m.mac); return rm && rm.awake; }).length,
    prompts: kids.filter((m) => m.prompt),
  };
}
/* "מחשב 1 · דיסק 1,2 — מחשב 2 · דיסק 1" */
function whereList(items) {
  const by = new Map();
  items.forEach(({ m, s }) => { const k = machineName(m); if (!by.has(k)) by.set(k, []); by.get(k).push(s.n != null && slotName(m, s.n, s.disk) ? slotName(m, s.n, s.disk) : s.n); });
  /* ‏#2001: שם החיבור במקום המספר; בלי שם — "דיסק 1,2" כמו קודם. */
  return [...by].map(([k, ns]) => `${k} · ${ns.every((x) => typeof x === "number" || x == null) ? `דיסק ${ns.join(",")}` : ns.map((x) => typeof x === "number" ? `דיסק ${x}` : x).join(", ")}`).join(" — ");
}
/* מצב כרטיס בחדר: ‏awake מ-/room (דיברה עם השרת ב-30 השניות האחרונות — ראיה חיובית),
   "בסבב · N%" כשהצטרפה, השאלה למפעיל כשיש. */
function roomCardState(m) {
  const rm = roomMachine(m.mac);
  if (!rm) return { cls: "", text: "לא בחדר" };
  if (roomRound() && rm.joined) {
    const state = clonerState(m);
    return state.cls === "err" ? state : { cls: "ok", text: "מחובר", round: state.text.replace(/^בסבב · /, "") };
  }
  if (rm.held) return { cls: "warn", text: "דלוק — מחכה ללחיצה", held: true };   // #2031: לא "לא מחובר"
  if (!rm.awake) return { cls: "", text: "לא מחובר", off: true };
  if (m.prompt) return { cls: "warn", text: waitingText(m) };
  return { cls: "ok", text: "מחובר" };
}
/* ‏#2031: משכפל שמחזיק את התוצאות עד "כבה" (#2024) — דלוק, אינו שולח hello ואינו פנוי לסבב.
   ‏held = ‏{at, problems:[{disk, level, reason}]} מ-/machines ומ-/room; ‏disk = שם ההתקן של הסוכן, מתורגם לדיסק N. */
const HELD_HE = "דלוק — מחכה ללחיצה: יש דיסק עם בעיה";
function heldLine(m, h) {
  const ps = (h && Array.isArray(h.problems) ? h.problems : []).map((p) => {
    const d = Array.isArray(m.disks) ? m.disks.find((x) => x.dev === p.disk) : null;
    return `${d ? diskLabel(m, d) : p.disk || "דיסק"} — ${p.reason}`;
  });
  return ps.length ? ps.join("; ") : "המגירות הבעייתיות לא נמסרו";
}
function heldButton(m) {
  return roomOperator() ? `<button class="btn sm danger" type="button" onclick="event.stopPropagation();poweroffHeld('${encodeId(m.mac)}')" title="${esc(HELD_HE)}">כבה</button>` : "";
}
/* "כבה" — בקשה שנוסעת בתשובת הדיווח held הבא (עד כ-15 ש'), והסוכן מכבה דרך safe_poweroff (WoL נדרך קודם). */
function poweroffHeld(macEnc) {
  const mac = decodeURIComponent(macEnc), m = findMachine(mac) || { mac };
  if (!roomOperator()) return;
  const name = machineName(m) || mac;
  sheet({ title: `לכבות את ${name}?`, sub: HELD_HE, danger: true, submitLabel: "כבה",
    note: impactList([["b", "כמו לחיצה על 'כבה' במסך של המחשב — התוצאות שעל המסך נסגרות"],
      ["ok", "Wake-on-LAN נדרך לפני הכיבוי: הסבב הבא יעיר אותו"]]),
    onSubmit: async () => { await post("/machines/" + encodeId(mac) + "/poweroff", { confirm_name: m.suffix }); toast(`בקשת כיבוי נשלחה ל-${name} — תגיע בדיווח הבא שלו (עד כ-15 שניות)`, 6000); } });
}
/* ‏#953: הסיבה שאימג' אינו נכנס למגירה הקטנה ביותר (‏disk_floor מ-GET /room) — **אותה
   מחרוזת בדיוק** ש-`room.fit_refusal` בשרת מחזיר ב-409, כדי שהמפעיל יראה סיבה אחת שרת משנה
   הצדדים. null = נכנס, או אין רצפה/דרישה ידועה. GB עשרוני כמו על מדבקת הכונן. */
function imageFitReason(img, floor) {
  const need = Number(img.min_target_bytes);
  if (!floor || img.min_target_bytes == null || !Number.isFinite(need) || need < 0 || need <= floor.size_bytes) return null;
  const slot = floor.label || (floor.port != null ? portLabel(findMachine(floor.mac), floor.port) : `דיסק ${floor.dev || "?"}`);
  /* ‏#1354: "צריך" כולל את המינימום הפנוי במחיצת המערכת — וכשהוא שהוסיף, המשפט אומר זאת (room.fit_refusal). */
  const layout = Number(img.layout_bytes);
  const extra = img.layout_bytes != null && Number.isFinite(layout) && need > layout ? ` (כולל ${img.min_free_gb}GB פנויים במחיצת המערכת)` : "";
  return `${slot} במחשב ${floor.name} הוא ${Math.round(floor.size_bytes / 1e9)}GB, האימג' צריך ${Math.ceil(need / 1e9)}GB${extra}`;
}
/* ‏#1494: אימג' שכלל המקום הפנוי אינו ניתן לבדיקה עליו (`used_bytes` של מחיצת המערכת לא נמדד) —
   הסוכן מסרב לו בכל מגירה, ולכן הוא מושבת עם הסיבה (מחרוזת הסוכן, `min_free_unchecked` מהשרת)
   ולא מוצע כ"גודל נדרש לא ידוע". null = אין חסימה כזו. השרת מסרב לו גם ב-POST /room (409). */
function imageDeployBlock(img) {
  return imageFormatReason(img)   // ‏#2533: פורמט ישן / אינדקס לא תואם — השרת מסרב קודם כול בגללם
    || (img && typeof img.min_free_unchecked === "string" && img.min_free_unchecked ? img.min_free_unchecked : null);
}
function roomImageLabel(r) {
  const direct = r.source && r.source.kind === "build_disk";
  if (direct) return esc(`מקור: מחשב הבנייה (${r.source.name || r.source.mac}:${r.source.disk})`);
  const img = (IMAGES || []).find((x) => x.id === r.image_id);
  return esc(r.image_name || r.image_id || "—") + (img && img.total_compressed_bytes ? ` · ${ltr(fmtBytes(img.total_compressed_bytes))} בשרת` : "");
}

function deploy(tab = 0) {
  const tabs = deployTabs(), r = roomRound(), kids = roundMachines(roomMachines(), r), st = roomStats(kids), pct = wavePct();
  const stalled = !!(ROOM && ROOM.stream_stalled), op = roomOperator();
  const classTab = classroomsOn() ? 1 : -1, histTab = classroomsOn() ? 2 : 1;
  /* מוקאפ console-full.html (P.deploy): "סבב הפצה" + תגית; שורת משנה "גל N · אימג' · N מחשבים". אין לסבב מספר
     סידורי ב-API (‏room_rounds.id הוא room_xxxx) — לכן הגל, לא "סבב 12". בורר מצב-הדוגמה ומתג השינויים שבראש המוקאפ
     הם כלי המוקאפ בלבד, לא המוצר. */
  let sub, pill;
  const waiting = roomWaiting(r, kids);
  const R2 = r2Rounds(ROOM);   // #5029: שני סבבים פעילים (console-rounds2.js) -- הכותרת מונה אותם במקום "אין סבב פעיל"
  if (R2) {
    sub = R2.map((x, i) => `${r2Label(x, i)} · ${x.os_he || x.image_name || "—"} · ${(x.machines || []).length} משכפלים`).join("  ·  ");
    pill = UI.pill("info", `${R2.length} סבבים פעילים`);
  } else if (r) {
    const what = r.source && r.source.kind === "build_disk" ? roomImageLabel(r) : esc(r.image_name || r.image_id || "—");
    // ‏#1331 (מוקאפ 2): סבב עם דרייברים אומר זאת בשורת המשנה, אחרי האימג'
    sub = [`גל ${r.wave_number || 1}`, what, roomAnyDrivers(kids, r) ? "חבילת דרייברים לפי דגם המגירה" : "", `${kids.length} ${kids.length === 1 ? "מחשב" : "מחשבים"}`].filter(Boolean).join(" · ");
    pill = r.state === "failed" ? UI.pill("err", `נכשל: ${r.failed_reason || "סיבה לא ידועה"}`) : stalled ? UI.pill("warn", "הזרם עצר")
      : r.interrupt && !r.interrupt.answer ? UI.pill("warn", "ממתין להכרעה")   /* #2528 */
      : r.wave_state === "running" ? UI.pill("info", "פעיל")
      : roomPreparing(r) ? UI.pill("info", esc(r.preparing.he))   /* #3137 */
      : r.wave_state === "open" ? (waiting && (waiting.missing.length || waiting.held.length) ? UI.pill("info", `ממתין למשכפלים · ${waiting.up} מתוך ${waiting.total} מחוברים`)   /* #3569 */
        : UI.pill("info", `ממתין להצטרפות · ${r.ready_drives || 0} מוכנים`)) : UI.pill("", WAVE_HE[r.wave_state] || r.wave_state || "—");
  } else {
    sub = ROOM == null ? "החדר לא נקרא" : "אין סבב פעיל";
    pill = UI.pill("", ROOM == null ? "החדר לא נקרא" : "פנוי");
  }
  const actions = tab === 0 && ROOM ? (op && !r ? `<button class="btn primary" onclick="openRoomRound()">${uiIcon("plus")} התחל סבב</button>` : "")
    + (op && r && r.state === "failed" ? `<button class="btn primary" onclick="reopenRoom()">פתח מחדש</button>` : "")
    + (op && r && r.state !== "failed" && r.wave_state === "open" && !roomPreparing(r) ? `<button class="btn primary" onclick="startWave()">התחל עכשיו</button>` : "")   /* #3569: זמין תמיד בגל פתוח; ללא ספירה, המוח אינו קובע מי "מוכן" */
    + (op && r ? `<button class="btn danger" onclick="stopRoom()">עצור סבב…</button>` : "") : "";
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "סבב הפצה" }], icon: "t-deploy",
    name: tab === 0 ? "סבב הפצה" : tab === classTab ? "סבב כיתה" : "היסטוריית סבבים", sub: tab === 0 ? sub : tab === classTab ? "מחשבי כיתה — v2 (הכרעת נדב 17/09); מוצג כפי שקיים היום" : "סבבים קודמים", pill: tab === 0 ? pill : "", actions, tabs, tab, compact: true });
  const stale = overviewError ? `<div class="c12">${UI.note("warn", esc(overviewError))}</div>` : "";
  let body;
  if (tab === classTab) body = deployClassView();
  else if (tab === histTab) body = UI.card({ title: "היסטוריית סבבים", small: "סבבי החדר שהסתיימו", cls: "c12", body: roomHistoryHtml()
    + (classroomsOn() ? UI.note("info", `סבבים קודמים בכיתות — <b title="השרת עדיין לא מספק סבבי כיתה סגורים">עדיין לא זמין</b>. היום רק ${isAdmin() ? UI.link("ביומן", "selectPageById('logs')") : "ביומן (מנהל)"}.`) : "") });
  else if (ROOM == null) body = `<div class="c12">${UI.note("warn", `החדר לא נקרא${DEPLOY.roomErr ? ": " + esc(DEPLOY.roomErr) : ""} — הגריד והסבב לא ידועים.`)}</div>`;
  else if (r2Rounds(ROOM)) body = rounds2Html(r2Rounds(ROOM), (ROOM.machines || []).length);   // #5029: שני סבבים פעילים (console-rounds2.js)
  else if (r) {
    /* מה שאינו במוקאפ ונשען על נתון: הגל, היעד, הזמן והקצב — שורות שקטות בתחתית כרטיס החדר (roomFootHtml);
       מה שדורש פעולה — שאלות, אדום/כתום, גל שהסתיים — בהערות מתחת לכרטיס, רק כשיש מה לומר */
    body = (r.state === "failed" ? `<div class="c12">${UI.note("err", `נכשל: ${esc(r.failed_reason || "סיבה לא ידועה")}`)}</div>` : "")
      /* ‏#3181: פס ייצור — עיצוב r1 (console-prodline.js) במקום המדדים והגריד; ההערות, הדרייברים וההערה על WoL נשארים */
      + (r.production_line ? plBody(kids, r) : `<div class="c12 kpis">${roomKpis(r, pct)}</div>` + roomNetCard(r) + roomWaveSplitCard(r) + roomGridCard(kids))
      + roomNotes(kids, st, roomWaveHint(r)) + roomDriversResults(kids) + roomWakeSkipped(kids, r) + roomBrainNotes();
  } else body = roomGridCard(kids) + roomNotes(kids, st) + roomBrainNotes();
  return `<div class="page">${header}<div class="body">${stale}${body}</div></div>`;
}


/* ‏#447 + קצב אוטומטי (11/10): באיזה קצב הגל יוצא, ולמה (/room.round.wave_rate). השרת
   מחליט לבד, לעולם לא מעל IMAGESRV_MAX_BITRATE (בלעדיו 900m). ‏null = לא ידוע (מחשב בנייה,
   גל בלי בחירה) — לא מוצג. ‏no_ceiling — רק בגלים שנבחרו לפני הקצב האוטומטי. */
/* #1758: climb/peak/back — הקצב נבחר לפי goodput (בייטים שנכתבו לשנייה), לא לפי האבדן */
const WAVE_RATE_WHY = { start: "קצב פתיחה — מחשב שיכפול בלי גל קודם",
  climb: "עלה — בקצב הגבוה ביותר שנוסה הגל היה הכי מהיר", peak: "נשאר — הקצב שבו הגל היה הכי מהיר",
  back: "ירד — הזרם לא רץ בקצב שלו", up: "עלה — הגל הקודם נקי",
  drawers: "נגזר מגל עם פחות מגירות — הקצב הוקטן לפי מספר המגירות",
  down: "ירד — שידורים חוזרים", held: "נשאר — הגל הקודם לא הוכיח שאפשר לעלות",
  unmeasured: "נשאר — הגל הקודם לא נמדד", ceiling: "בתקרה — לא עולים מעליה",
  disabled: "הקצב האוטומטי כבוי — קצב קבוע", no_ceiling: "לא הוגדרה תקרה",
  bad_ceiling: "התקרה אינה מספר — לא נלמד" };
function roomWaveRate(r) {
  const w = r.wave_rate;
  if (!w) return "";
  const value = w.max_bitrate ? ltr(w.max_bitrate) : "ללא תקרה";
  let why;
  if (w.basis === "learned" && w.by) {
    const m = (ROOM.machines || []).find((x) => x.mac === w.by.mac);
    const where = m ? ` · ${esc(machineName(m))}${w.by.port != null ? ` ${esc(portLabel(findMachine(m.mac), w.by.port))}` : ""}` : "";
    why = `נקבע לפי ${esc(w.by.model || "כונן")} <span class="mono">${esc(w.by.serial)}</span>${where}`;
  } else why = WAVE_RATE_WHY[w.basis] || esc(w.basis || "");
  const unknown = w.unknown_drives ? ` · ${w.unknown_drives} כוננים בלי היסטוריה` : "";
  return ` · ${w.projected ? "צפוי " : ""}קצב לגל: ${value} (${why})${unknown}${roomWaveLink(w)}`;
}
/* הכרעת נדב 15/10: הגג לפי כרטיס ההפצה של השרת (wave_rate.link). מהירות שלא נקראה — נאמר
   שלא נקראה ולמה, והתקרה הקבועה; לעולם לא "1Gb/s" מנוחש (עיקרון 5). בלי link — כלום. */
const LINK_WHY = { no_interface: "לא ידוע איזה כרטיס", absent: "הכרטיס לא נמצא", unreadable: "הקישור לא נקרא",
  unknown: "הכרטיס לא מדווח מהירות", virtual: "כרטיס וירטואלי — המהירות אינה של הקו", not_wired: "לא נבדק" };
function linkSpeedText(mbps) { return mbps >= 1000 ? `${mbps / 1000}Gb/s` : `${mbps}Mb/s`; }
function bitrateBytesText(raw) {
  const m = /^(\d+(?:\.\d+)?)([kmg]?)$/.exec(String(raw || "").toLowerCase());
  if (!m) return String(raw || "");
  const bytes = Number(m[1]) * ({ "": 1, k: 1e3, m: 1e6, g: 1e9 })[m[2]] / 8;
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)}GB/s` : `${Math.round(bytes / 1e6)}MB/s`;
}
function roomWaveLink(w) {
  const l = w.link, c = w.cloner;
  let out = "";
  if (l) {
    const card = l.applied ? ltr(linkSpeedText(l.speed_mbps)) : `<span title="${esc(l.why || "")}">${esc(LINK_WHY[l.why] || "מהירות לא נקראה")}</span>`;
    out += ` · כרטיס ההפצה: ${card}`;
  }
  /* 15/10 (ב): מחשב השיכפול האיטי קבע את התקרה — בשמו; מהירות שהונחה נאמרת כהנחה */
  if (c && w.cap_by === "cloner") {
    const m = (ROOM.machines || []).find((x) => x.mac === c.mac);
    const who = m ? machineName(m) : c.mac;
    out += ` · תקרה לפי ${esc(who)}: ${ltr(linkSpeedText(c.speed_mbps))}${c.source === "assumed" ? " (הנחה — המהירות לא ידועה)" : ""}`;
  }
  return l || (c && w.cap_by === "cloner") ? `${out} · תקרת שידור: ${ltr(bitrateBytesText(w.ceiling))}` : "";
}
/* שני אריחי המוקאפ (P.deploy ‏.kpis): התקדמות כוללת (ממוצע המגירות שהצטרפו — wavePct) וקצב זרם (/room.round, #989;
   #3173: ממנוע החתיכות). ‏#3978 (אפשרות א, נדב 21/11): האריח "בלוקים שודרו שוב" ירד — מונה של המשדר שהוסר — ובמקומו
   כרטיס "מצב הרשת" (roomNetCard). ‏null = "—" + "לא נמדד" עם הסיבה, לא 0 (עיקרון 5); 0 הוא מדידה. הזרם שעצר — כתום. */
function roomKpis(r, pct) {
  const stalled = !!ROOM.stream_stalled;
  const tile = (cls, label, value, why, extra = "") => UI.kpi({ cls, label, value: value == null ? "—" : value,
    sub: [value == null ? `<b title="${esc(why)}">לא נמדד</b>` : "", extra].filter(Boolean).join(" · ") });
  return tile("info", "התקדמות כוללת", pct == null ? null : `${pct}%`, r.wave_state === "open" ? "הגל טרם התחיל" : "עוד אין דיווח כתיבה מהמגירות שהצטרפו")
    + tile(stalled ? "warn" : "info", "קצב זרם", r.throughput_bps != null ? `${fmtBytes(r.throughput_bps)}/s` : null,
      "‏/room.round.throughput_bps הוא null: עוד לא הסתיים מעבר ראשון של מחיצה בגל הזה ואין גל קודם בסבב שמנוע החתיכות רשם, או שהשרת אינו המשדר", stalled ? "<b>הזרם עצר</b>" : "");
}
/* ‏#3978 (אפשרות א, נדב 21/11): כרטיס "מצב הרשת" — pill, משפט אחד, ארבעה אריחים והרחבה "פרטים נוספים". הנתונים
   מ-/room.round.network (server/rounds/room_stream.py): הגל שהמנוע מחזיק, ואחרת הגל האחרון של הסבב שנרשם. ‏state הוא
   ההכרעה של השרת (ספי הקטלוג T-NET-OK/T-NET-BAD, T-NET-REPAIRS) — הקונסולה אינה מחשבת סף. ‏null = "לא נמדד", לא 0. */
const NET_HE = { ok: ["ok", "תקינה", "הרשת עובדת טוב"], loss: ["warn", "יש אבדן", "יש אבדן ברשת"], bad: ["err", "בעייתית", "הרשת בעייתית"] };
function netNum(n) { return `<bdi dir="ltr">${esc(Number(n).toLocaleString("en-US"))}</bdi>`; }
function netPermille(p) { return p === 0 ? "0" : p < 1 ? p.toFixed(1) : String(Math.round(p)); }
function netClock(s) { const t = Math.round(s); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`; }
function netWaited(ms) { return ms < 60000 ? `<bdi dir="ltr">${(ms / 1000).toFixed(1)}</bdi> שנ'` : `<bdi dir="ltr">${netClock(ms / 1000)}</bdi> דק'`; }
function netNone() { return `<span class="muted">לא נמדד</span>`; }
function netSentence(n) {
  const lost = n.lost_chunks * 100 / n.chunks, rounds = n.repair_rounds, away = n.away;
  const head = n.state === "ok" ? (n.lost_chunks === 0 ? "כל החתיכות הגיעו בשידור הראשון." : "כמעט כל החתיכות הגיעו בשידור הראשון.")
    : `כ-${lost < 1 ? lost.toFixed(1) : Math.round(lost)}% מהחתיכות לא הגיעו בשידור הראשון.`;
  const fix = rounds == null || rounds === 0 ? "" : rounds === 1 ? " נדרש סבב תיקון אחד." : ` נדרשו ${rounds} סבבי תיקון.`;
  const fell = !away ? "" : away === 1 ? " מכונה אחת נפלה מהגל." : ` ${away} מכונות נפלו מהגל.`;
  return head + fix + fell;
}
function netLimit(p) {
  if (!p) return netNone();
  const who = p.disk > p.wire ? "דיסקי המשכפלים" : p.wire > p.disk ? "הרשת" : "לא הוכרע";
  return `${who} <small>(זמן שהשולח המתין: המשכפלים: ${netWaited(p.disk)} · הרשת: ${netWaited(p.wire)})</small>`;
}
function netDetails(n) {
  const v = (x, html) => (x == null ? netNone() : html);
  const got = n.chunks != null && n.lost_chunks != null;
  return UI.kv([
    ["הגיעו בשידור הראשון", got ? `<bdi dir="ltr">${(100 - n.lost_chunks * 100 / n.chunks).toFixed(1)}%</bdi> <small>(${netNum(n.chunks - n.lost_chunks)} מתוך ${netNum(n.chunks)} חתיכות)</small>` : netNone()],
    ["תוקנו בשידור חוזר (multicast)", v(n.multicast_chunks, `${netNum(n.multicast_chunks)} חתיכות`)],
    ["נמשכו ב-HTTP", v(n.fetched_chunks, `${netNum(n.fetched_chunks)} חתיכות`)],
    ["סבבי תיקון", v(n.repair_rounds, esc(String(n.repair_rounds)))],
    ["המעבר הראשון", v(n.first_pass_s, `<bdi dir="ltr">${netClock(n.first_pass_s)}</bdi> דק' <small>(בלי סבבי התיקון)</small>`)],
    ["עבר ברשת, אחרי דחיסה", v(n.stream_zbytes, `<bdi dir="ltr">${esc(fmtBytes(n.stream_zbytes))}</bdi>`)],
    ["מכונות שנפלו מהגל", v(n.away, n.away ? `<b>${esc(String(n.away))}</b> <small>ניתוק — לא אשמת הקצב</small>` : "אין")],
    ["מה הגביל את הזרם", netLimit(n.paced_ms)],
    ["קצב כתיבה שנדרש מהדיסקים", v(n.write_kbps, `<bdi dir="ltr">${esc(fmtBytes(n.write_kbps * 125))}/s</bdi>`)]]);
}
/* ‏#1445 (B48, צל; חבילת 01/12 פריט 10): "גלים לפי יכולת" -- מה שהמוח היה עושה כשיש בחדר יותר מיכולת אחת. **הסבב לא משתנה:** המנוע משדר
   זרם אחד בכל פעם, ולכן הגלים רצים בזה אחר זה (המהירים קודם), והכרטיס אומר זאת. אין `r.wave_split` (יכולת אחת, או המוח לא החליט) = אין כרטיס. */
const WAVE_SPLIT_KIND_HE = { fast: ["ok", "מהיר"], slow: ["info", "איטי"] };
function waveSplitDur(sec) {   // זמן חזוי במילים; מספר שלא נרשם (null) = null, לא "0 דקות"
  if (typeof sec !== "number" || !Number.isFinite(sec) || sec < 0) return null;
  const m = Math.max(1, Math.round(sec / 60)), h = Math.floor(m / 60), r = m % 60;
  return sec < 90 ? `${Math.max(1, Math.round(sec))} שניות` : m < 60 ? `${m} דקות` : `${h === 1 ? "שעה" : h + " שעות"}${r ? ` ו-${r} דקות` : ""}`;
}
function waveSplitEta(sec) { const t = waveSplitDur(sec); return t == null ? `<span class="muted">לא נמדד</span>` : `כ-${esc(t)}`; }
function roomWaveSplitCard(r) {
  const w = r && r.wave_split;
  if (!w || !Array.isArray(w.waves) || w.waves.length < 2) return "";
  const rows = w.waves.map((g, i) => {
    const [tone, label] = WAVE_SPLIT_KIND_HE[g.kind] || ["", "—"];
    const drawers = (m) => (m.drawers == null ? "" : ` · ${m.drawers} ${m.drawers === 1 ? "מגירה" : "מגירות"}`);
    return { cells: [`<b>גל ${i + 1}</b> ${UI.pill(tone, label)}`, g.machines.map((m) => esc(m.name) + drawers(m)).join("<br>"),
      g.machines.map((m) => (m.mbps == null ? `<span class="muted">לא נמדד</span>` : `קצב עד ${ltr(m.mbps + "Mb/s")}${m.source === "assumed" ? " (הונח)" : ""}`)).join("<br>"), waveSplitEta(g.eta_s)] };
  });
  const sum = `<p class="rn-ws-sum"><b>חזוי עם פיצול: ${esc(waveSplitDur(w.split_s) || "לא נמדד")}. גל אחד בקצב האיטי: ${esc(waveSplitDur(w.one_s) || "לא נמדד")}.</b> `
    + `בפועל רץ רק גל אחד. המנוע משדר זרם אחד בכל פעם, ולכן הגלים רצים בזה אחר זה, המהירים קודם. כשכל המשכפלים באותה יכולת הכרטיס הזה לא מופיע.</p>`;
  return UI.card({ title: "גלים לפי יכולת", small: "המוח, מצב צל: מציג מה היה קורה, לא משנה את הסבב", cls: "c12",
    body: UI.datagrid({ columns: ["גל", "משכפלים", "קצב", "זמן חזוי"], rows, empty: "" }) + sum });
}
function roomNetCard(r) {
  const n = r.network;
  const card = (body) => UI.card({ title: "מצב הרשת", small: "מנוע החתיכות", cls: "c12 netc", body: body + netSensesHtml() });   // #4546: חושי N4/N6/N8 מתחת לכל מצב של הכרטיס
  if (!n) return card(`<p class="wait">נתוני הרשת לא נמדדו: עוד לא הסתיים גל בסבב הזה.</p>`);
  if (n.measuring) return card(`<p class="wait">${uiIcon("refresh")} המעבר הראשון עוד רץ. נתוני הרשת יופיעו כשיסתיים, ועד אז הם "לא נמדדו", לא אפס.</p>`);
  const he = NET_HE[n.state];
  const tile = (cls, label, value, sub) => UI.kpi({ cls, label, value: value == null ? "—" : value, sub: value == null ? `<b>לא נמדד</b>` : sub });
  const head = he ? `<div class="nv">${UI.pill(he[0], he[1])}<b>${esc(he[2])}</b><span class="tx">${esc(netSentence(n))}</span></div>`
    : `<div class="nv">${UI.pill("", "לא נמדד")}<b>האבדן ברשת לא נמדד</b><span class="tx">מכונה אחת לפחות לא דיווחה מה הדיסק שלה לא הספיק לכתוב, ולכן אי אפשר לדעת מה אבד ברשת.</span></div>`;
  const tiles = tile(he ? he[0] : "", "אבדן בשידור הראשון", n.loss_permille == null ? null : `${netPermille(n.loss_permille)}‰`, n.lost_chunks == null ? "" : `${netNum(n.lost_chunks)} חתיכות`)
    + tile(n.repair_warn ? "warn" : "info", "סבבי תיקון", n.repair_rounds == null ? null : String(n.repair_rounds),
      n.multicast_chunks == null || n.fetched_chunks == null ? "" : `${netNum(n.multicast_chunks)} בשידור · ${netNum(n.fetched_chunks)} ב-HTTP`)
    + tile("info", "מעבר ראשון", n.first_pass_s == null ? null : netClock(n.first_pass_s), "דקות")
    + tile("info", "עבר ברשת", n.stream_zbytes == null ? null : fmtBytes(n.stream_zbytes), "אחרי דחיסה");
  return card(`${head}<div class="kpis">${tiles}</div><details><summary>פרטים נוספים</summary>${netDetails(n)}</details>`);
}
/* ‏#3978: עמודת "הרשת" בהיסטוריה — pill, ‰ וסבבי תיקון של הגל האחרון שנרשם (‏/room/history[].network). הסבב הפעיל: "נמדד…". */
function roomNetCell(h, live) {
  if (live) return `<span class="muted">נמדד…</span>`;
  const n = h.network, he = n && NET_HE[n.state];
  if (!he) return netNone();
  const rounds = n.repair_rounds == null ? "" : ` · ${n.repair_rounds} ${n.repair_rounds === 1 ? "סבב תיקון" : "סבבי תיקון"}`;
  return `${UI.pill(he[0], he[1])} <small class="muted"><bdi dir="ltr">${netPermille(n.loss_permille)}‰</bdi>${rounds}</small>`;
}
/* שורת ההסבר של הגל — אותה שורה שבגואי (screens_room.c, renderLive): גל פתוח = כמה מוכנות וכמה חסרות;
   גל רץ = עבר / קצב / נותרו, **רק מה שנמדד** (קצב null ≠ 0, עיקרון 5). */
/* ‏#1843: "צפוי להסתיים ב-HH:MM" — בשעון המקומי של הדפדפן (חותמות השרת ב-UTC). */
function fmtEndsAt(ms) { return Number.isFinite(ms) ? fmtClock(new Date(ms).toISOString()) : null; }   // #1933: שעון השרת
/* ‏#1843: ההערכה מההיסטוריה (‏/room.round.forecast, ‏/overview.pulls[].forecast, ‏/tasks[].forecast). ‏seconds null =
   "אין עדיין הערכה" — לעולם לא מספר מומצא (עיקרון 5ב). ‏liveEta (‏eta_s שנמדד עכשיו) גובר: ההערכה מתעדכנת לפי הקצב בפועל. */
function forecastText(f, liveEta) {
  /* ‏#2684: שעה על המסך נשענת על שעון השרת. ‏`f.clock === true` (chrony מסונכרן, ראיה חיובית --
     אותו שדה כמו `session.forecast.clock` ב-hello) מתיר אותה; חסר, false או לא-בוליאני = "לא הוכח",
     ואז רק משך ("כ-N דק'"). עיקרון 5: שעה שגויה גרועה מהיעדר שעה. */
  const clock = !!f && f.clock === true;
  if (liveEta != null && liveEta >= 0) {
    return clock ? `צפוי להסתיים ב-${ltr(fmtEndsAt(Date.now() + liveEta * 1000))}` : `כ-${fmtSpan(liveEta)} נותרו`;
  }
  if (!f) return "";
  if (f.seconds == null) return "אין עדיין הערכת סיום (אין היסטוריה)";
  const at = clock && f.ends_at ? fmtEndsAt(Date.parse(f.ends_at)) : null;
  return at ? `צפוי להסתיים ב-${ltr(at)} (לפי היסטוריה)` : `לפי היסטוריה: כ-${fmtSpan(f.seconds)}`;
}
function hmsClock(s) { return s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor(s % 3600 / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; }
/* ‏#989 ס׳ 3: איפה הסבב עומד על פני גלים — רק שדות ש-/room כבר מחזיר (wave_number/written/target/remaining/ready).
   K = ‏ceil(נשארו / מגירות מוכנות עכשיו); אין מוכנות = "ממתין לדיסקים חדשים", לא הערכה. אותה לוגיקה בגואי (screens_room.c). */
function roomWaveProgress(r) {
  const left = r.remaining_drives, ready = r.ready_drives || 0;
  if (left == null || left <= 0) return "";
  const est = ready > 0 ? `משוער: עוד ${Math.ceil(left / ready)} גלים` : "ממתין לדיסקים חדשים";
  return `גל ${r.wave_number || 1} · נכתבו ${r.written_drives || 0} מתוך ${r.target_drives || 0} · נשארו ${left} · ${est}`;
}
/* גל קודם נגמר ויש עוד מה לכתוב — דורש פעולה, ולכן הערה ולא שורה בתחתית הכרטיס */
function roomWaveEnded(r) {
  const left = r.remaining_drives;
  if (left == null || left <= 0 || r.wave_state !== "open" || (r.wave_number || 1) <= 1) return "";
  return UI.note("warn", `הגל הסתיים — החליפו דיסקים והעירו את מחשבי השיכפול כדי להמשיך` + (roomOperator() ? ` <button class="btn" onclick="wakeRoom()">הער את מחשבי השיכפול</button>` : ""));
}
function roomWaveHint(r) {
  if (!r || r.state === "failed") return "";
  return roomInterruptHtml(r) + roomWaveEnded(r) + roomWaveHint1(r) + roomPrecheckHtml(r) + roomMissingHtml(r);
}
/* 18/10 (מוקאפ P.deploy): כרטיס "חדר המשכפלים" במוקאפ הוא רק הגריד. מה שאינו בו ואינו דורש פעולה — הגל
   והיעד, הזמן והקצב, הקצב שנבחר לגל — שורות קטנות ומושתקות בתחתית הכרטיס, לא באנרים כחולים ברוחב הדף. */
function roomFootHtml(r) {
  if (!r || r.state === "failed") return "";
  const lines = [roomWaveProgress(r), roomWaveRunning(r), roomWaveRate(r).replace(/^ · /, "")].filter(Boolean);
  return lines.length ? `<div class="room-foot">${lines.map((x) => `<p>${x}</p>`).join("")}</div>` : "";
}
/* ‏#432: לפני "התחל" — מגירה שהגל יכתוב שהתחברה מתחת למהירות הפורט, או שה-CRC שלה עלה מאז
   הסבב הקודם שלה (/room.round.precheck, טקסט מהשרת — אותו טקסט בגואי). כתום: הגל יוצא, אבל מגירה שתימדד
   איטית בבדיקת הכתיבה נכשלת בשמה (#2871, writecheck.sh) — המשפט בסוף זהה לזה של הגואי (screens_room.c). */
/* ‏#2670: הכותרת לפי סוג האזהרות — ‏`round.precheck` נושא גם כתיבה איטית (`write_slow`, ‏#447), והמפעיל שקרא
   "קישור" חיפש כבל כשהבעיה בדיסק. אזהרה שהיא כתיבה איטית בלבד — כתיבה איטית; כל אחת שנושאת סימן קישור
   (קישור איטי, CRC) או שאינה כתיבה איטית כלל (כמו קודם) — קישור חשוד; יש מכל סוג — שניהם. */
/* ‏#2707: כל סימן לסוג שלו — "הדיסק עצמו" (`disk_suspect`, ‏#1844) ו"איטי מהרגיל לדגם" (`model_slow`, ‏#1845)
   אינם קישור. אותה טבלה כמו `journal_he.precheck_he` (tests/test_precheck_kind_2707.py). בלי סימן מוכר -- "עם אזהרה". */
const PRECHECK_NOUN_HE = { link: "קישור חשוד", slow: "כתיבה איטית", disk: "דיסק חשוד" };
const PRECHECK_LINK_ROSE = ["downshift_rose", "timeout_rose"];   // #1859 smart_learned: 183/188 -- likely the cable
const PRECHECK_DISK_ROSE = ["critical_rose", "hot"];             // a critical attribute, hot while writing -- the disk
function precheckSigns(x) {
  const out = [];
  if ((x.crc_rise || 0) > 0 || x.port_drop === true || x.port_suspect === true || PRECHECK_LINK_ROSE.includes(x.smart_learned)
    ) out.push("link");   // #3591: the link SPEED is not a sign
  if (x.model_slow === true) out.push("slow");   // #2848: a past round's slow write (#447's write_slow) is not warned
  if (x.disk_suspect === true || PRECHECK_DISK_ROSE.includes(x.smart_learned)) out.push("disk");
  return out;
}
