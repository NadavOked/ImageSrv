/* #3066: מצב שלט -- מסך הטלפון (מוקאף 01/12, מאושר). ‏vanilla JS, בלי תלויות.
   כל הנתונים מ-/api/console/remote/ (אימג'ים וסבבים בלבד); הכניסה היא /api/console/login עם remote:true.
   הקוד לא מחליט דבר: הוא מציג את מה שהשרת מחזיר ושולח את אותן בקשות שהקונסולה שולחת. */
(function () {
  "use strict";
  var API = "/api/console/remote", APP = document.getElementById("app");
  var ME = null, ROOM = null, IMAGES = null, SUG = null, route = "rounds", sheet = null, toastText = "", timer = 0;
  var NEW = { image: "", off: {}, open: {}, q: "", err: "", busy: false };
  var REMOTE_ON = (document.querySelector('meta[name="remote-mode"]') || {}).content === "1";

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function ltr(s) { return '<span class="ltr">' + esc(s) + "</span>"; }
  function num(s) { return '<span class="num">' + esc(s) + "</span>"; }
  var P = {
    back: "m9 6 6 6-6 6", user: "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM4 21v-1a8 8 0 0 1 16 0v1", round: "M12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4ZM7.8 7.8a6 6 0 0 0 0 8.4M16.2 7.8a6 6 0 0 1 0 8.4M4.9 4.9a10 10 0 0 0 0 14.2M19.1 4.9a10 10 0 0 1 0 14.2",
    img: "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM9 8a1 1 0 1 0 0 2 1 1 0 0 0 0-2ZM21 16l-5-5-9 9", plus: "M12 5v14M5 12h14", lock: "M7 11h10a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2ZM8 11V8a4 4 0 0 1 8 0v3",
    search: "M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM15 15l6 6", folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z", down: "m6 9 6 6 6-6", chevS: "m15 6-6 6 6 6",
    check: "M5 13l4 4L19 7", full: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5", out: "m9 6 6 6-6 6", power: "M12 3v8M7 6.5a7.5 7.5 0 1 0 10 0", info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 11v6M12 7.5h.01",
    mon: "M4 4h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM8 20h8M12 16v4", zin: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM21 21l-5-5M11 8v6M8 11h6", zout: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM21 21l-5-5M8 11h6",
    touch: "M9 11V5.5a1.5 1.5 0 0 1 3 0V10M12 9.5a1.5 1.5 0 0 1 3 0V11M15 10.5a1.5 1.5 0 0 1 3 0V15a6 6 0 0 1-6 6h-1.2a6 6 0 0 1-4.8-2.4L4 14.8a1.4 1.4 0 0 1 2.2-1.7L9 15.5"
  };
  function I(k, c) { return '<svg class="ic ' + (c || "") + '" viewBox="0 0 24 24" aria-hidden="true"><path d="' + P[k] + '"/></svg>'; }
  function chip(c, t) { return '<span class="chip ' + c + '"><i></i>' + esc(t) + "</span>"; }
  function gb(b) { return Number.isFinite(b) && b > 0 ? (b >= 1e12 ? (b / 1e12).toFixed(1).replace(/\.0$/, "") + " TB" : (b / 1e9).toFixed(1) + " GB") : "—"; }
  function dmy(s) { var d = new Date(s); return isNaN(d.getTime()) ? "" : ("0" + d.getDate()).slice(-2) + "/" + ("0" + (d.getMonth() + 1)).slice(-2); }
  function hm(ms) { var d = new Date(ms); return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2); }
  function mins(s) { return Math.max(1, Math.round(s / 60)); }

  /* ---------- קריאות ---------- */
  function call(method, path, body) {
    /** @type {Record<string, string>} */
    var hdr = {};
    /** @type {RequestInit} */
    var o = { method: method, credentials: "same-origin", headers: hdr };
    if (body !== undefined) { o.body = JSON.stringify(body); hdr["Content-Type"] = "application/json"; }
    return fetch(path, o).then(function (r) {
      return r.text().then(function (t) {
        var j = null; try { j = t ? JSON.parse(t) : null; } catch (e) { j = null; }
        if (r.status === 401 || (r.status === 403 && method === "GET")) { ME = null; stop(); }   /* 403 על קריאה = המתג כבה או התפקיד השתנה; 403 על פעולה = סירוב של הפעולה בלבד */
        if (!r.ok) { var e = /** @type {any} */ (new Error((j && (j.detail || j.message_he)) || ("שגיאה " + r.status))); e.status = r.status; throw e; }
        return j;
      });
    });
  }
  function stop() { clearInterval(timer); timer = 0; }
  function toast(t) { toastText = t; draw(); setTimeout(function () { toastText = ""; draw(); }, 3500); }

  /* ---------- נתונים נגזרים ---------- */
  function round() { return ROOM && ROOM.round && ROOM.round.state !== "failed" ? ROOM.round : null; }
  function machineOf(mac) { return ((ROOM && ROOM.machines) || []).filter(function (m) { return m.mac === mac; })[0]; }
  function targets(r) {   /* המגירות שהסבב כותב אליהן: [{m, d}] */
    var out = [];
    (r.target_slots || []).forEach(function (t) {
      var m = machineOf(t.mac); if (!m) return;
      (m.drawer_list || []).forEach(function (d) { if (d.selected || (t.ports || []).indexOf(d.port) >= 0) out.push({ m: m, d: d }); });
    });
    return out;
  }
  function percent(r) {
    var w = 0, t = 0; targets(r).forEach(function (x) { w += x.d.bytes_written || 0; t += x.d.bytes_total || 0; });
    return t > 0 ? Math.min(100, Math.floor(100 * w / t)) : null;
  }
  /* טווח זמן: שתי ראיות אמיתיות בלבד -- הקצב שנמדד עכשיו וההיסטוריה (עיקרון 5ב). אחת = "כ-N", אפס = "לא נמדד". */
  function etaHtml(r) {
    var vals = [], fc = r.forecast || null;
    if (r.eta_s != null && r.eta_s >= 0) vals.push(r.eta_s);
    if (fc && fc.seconds != null && r.elapsed_s != null && fc.seconds - r.elapsed_s >= 0) vals.push(fc.seconds - r.elapsed_s);
    if (!vals.length) return r.wave_state === "running" ? "<b>הזמן עוד לא נמדד</b>, מתעדכן כשהקצב יימדד" : "<b>הסבב עוד לא התחיל</b>";
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), clock = !!fc && fc.clock === true, at = "";
    if (clock) at = " · " + num(hm(Date.now() + lo * 1000)) + (mins(hi) > mins(lo) ? " עד " + num(hm(Date.now() + hi * 1000)) : "");
    return "עוד <b>" + (mins(hi) > mins(lo) ? mins(lo) + " עד " + mins(hi) + " דקות" : "כ-" + mins(lo) + " דקות") + "</b>" + at;
  }
  function mname(m) { return m.display_name || m.name || m.mac; }
  function roundMachines(r) {
    var ts = r.target_slots || [], n = 0;
    ts.forEach(function (t) { n += (t.ports || []).length; });
    var names = ts.map(function (t) { var m = machineOf(t.mac); return m ? mname(m) : t.mac; });
    return esc(names.join(", ")) + " · " + n + " דיסקים";
  }
  function isAdmin() { return ME && ME.role === "admin"; }

  /* ---------- מבנה ---------- */
  function hdr(back) {
    var start = back ? '<button class="hbtn" data-act="back" aria-label="חזרה">' + I("back") + '</button><span class="title">' + esc(back) + "</span>"
      : '<span class="logo"><img src="logo-lockup-compact-dark.svg" alt="ImageSrv"></span>';
    return '<header class="hdr">' + start + '<button class="hbtn" data-act="menu" aria-label="החשבון שלי: ' + esc(ME ? ME.username : "") + '">' + I("user") + "</button></header>";
  }
  function tabs(on) {
    function t(id, label, ic) { return '<button class="tab' + (on === id ? " on" : "") + '" data-go="' + id + '"' + (on === id ? ' aria-current="page"' : "") + ">" + I(ic) + "<span>" + label + "</span></button>"; }
    return '<nav class="tabs" aria-label="ניווט">' + t("rounds", "סבבים", "round") + t("images", "אימג'ים", "img") + t("mon", "מוניטור", "mon") + "</nav>";
  }
  function brand() { return '<div class="brandrow"><img class="brand-light" src="logo-lockup.svg" alt="ImageSrv"><img class="brand-dark" src="logo-lockup-dark.svg" alt="ImageSrv"></div>'; }

  /* ---------- מסכים ---------- */
  var loginErr = "";
  function loginScreen() {
    return '<div class="login" style="display:flex;flex-direction:column;flex:1;min-height:0"><main class="body">' + brand() + '<h1 class="t">כניסה</h1><p class="lead">שיכפול במשכפלים מהטלפון.</p>' +
      '<form id="lf" novalidate><div class="field"><label for="u">שם משתמש</label><input id="u" type="text" autocomplete="username" autocapitalize="none" autocorrect="off"></div>' +
      '<div class="field pw"><label for="p">סיסמה</label><input id="p" type="password" autocomplete="current-password"><button class="eye" type="button" data-act="eye">הצג</button></div>' +
      (loginErr ? '<p class="err" role="alert">' + esc(loginErr) + "</p>" : "") +
      '<button class="btn" type="submit" style="margin-top:8px">היכנס</button></form>' +
      '<div class="where"><span>שרת ' + num(location.host) + "</span></div></main></div>";
  }
  function offScreen() {
    return '<main class="body" style="background:var(--clr-surface)"><div class="brandrow" style="margin:20px 0 40px">' + brand() + "</div>" +
      '<div class="offbox">' + I("lock") + "<h1>מצב שלט כבוי</h1><p>הכניסה מהטלפון אינה פעילה. מנהל יכול להפעיל אותה בהגדרות, באבטחה.</p>" +
      '<button class="btn sec" data-act="retry">נסה שוב</button></div><div class="where"><span>שרת ' + num(location.host) + "</span></div></main>";
  }
  function question(r, q) {
    var b = q.buttons_he || {};
    if (q.answer) return '<div class="card qask"><div class="ttl">' + esc(q.text_he) + '</div><div class="txt">התשובה התקבלה (' + esc(b[q.answer] || q.answer) + "). תיושם כשהגל הנוכחי יסתיים.</div></div>";
    var body = isAdmin()
      ? '<div class="qbtns"><button class="btn" data-ans="rewrite">' + esc(b.rewrite || "כתוב מחדש") + '</button><button class="btn sec" data-ans="close">' + esc(b.close || "סגור את הסבב") + "</button></div>"
      : '<div class="wait">' + I("lock", "sm") + "<span>ממתין לתשובת מנהל. רק מנהל עונה על השאלה הזו.</span></div>";
    return '<div class="card qask"><div class="ttl">' + esc(q.text_he) + "</div>" + body + "</div>";
  }
  function roundsScreen() {
    var r = round(), body = '<div class="who"><span>' + esc(ME.username) + ", " + (isAdmin() ? "מנהל" : "הרשאת הפצה") + "</span><span>שרת " + num(location.hostname) + "</span></div>";
    body += '<h2 class="sec">סבבים פעילים <span class="aside">' + (r ? 1 : 0) + "</span></h2>";
    if (r) {
      var p = percent(r);
      body += '<button class="card tap" data-go="round"><div class="round"><div class="top"><div><div class="img">' + ltr(r.image_name || r.image_id) + '</div><div class="meta">' + roundMachines(r) + '</div></div><div class="pct num">' + (p == null ? "—" : p + "%") + '</div></div><div class="bar"><i style="width:' + (p || 0) + '%"></i></div><div class="eta2">' + etaHtml(r) + "</div></div></button>";
      if (r.interrupt) body += '<h2 class="sec">דורש תשובה</h2>' + question(r, r.interrupt);
    } else body += '<div class="card"><div class="row-i"><div class="main"><div class="sub">אין סבב פעיל.</div></div></div></div>';
    return hdr() + '<main class="body">' + body + '</main><div class="foot"><button class="btn" data-go="new">' + I("plus") + "שיכפול חדש</button></div>" + tabs("rounds");
  }
  /* צבע המגירה הוא של המוח (rule.color), לעולם לא של הדפדפן; בלי פסק דין = "לא נבדק", לא ירוק */
  function health(d) {
    var c = d && d.rule && d.rule.color;
    return c === "green" ? ["ok", "תקין"] : c === "orange" ? ["or", "חצי תקין"] : c === "yellow" ? ["ye", "נכשל בפעם הקודמת"] : c === "red" ? ["red", "לא תקין"] : ["off", "לא נבדק"];
  }
  function bay(x, canCancel) {
    var d = x.d, p = d.bytes_total > 0 ? Math.min(100, Math.floor(100 * (d.bytes_written || 0) / d.bytes_total)) : 0, h = health(d);
    var names = { writing: "כותב", verifying: "מאמת", done: "הושלם", failed: d.error_short || "נכשל", cancelled: "בוטל", waiting: "ממתין" }, st = names[d.state] || "ממתין";
    var bar = d.state === "done" ? "ok" : d.state === "failed" ? "red" : d.state === "cancelled" ? "stop" : "", n = esc(d.drawer != null ? d.drawer : d.port);
    var cancel = canCancel && d.state === "writing" && d.dev ? '<button class="sbtn danger" data-cancel="' + esc(x.m.mac) + "|" + esc(d.dev) + '" aria-label="בטל את דיסק ' + n + " ב" + esc(mname(x.m)) + '">בטל…</button>' : '<span style="width:44px"></span>';
    return '<div class="bay"><div class="dn"><b>' + n + "</b><small>מגירה</small></div><div><div class=\"l1\"><span class=\"nm\">דיסק " + n + '</span><span class="pc">' + num(p + "%") + '</span></div><div class="sz">' + num(gb(d.size_bytes)) + '</div><div class="bar ' + bar + '"><i style="width:' + p + '%"></i></div><div class="st">' + chip(h[0], h[1]) + "<span>" + esc(st) + "</span></div></div>" + cancel + "</div>";
  }
  function rate(list) {   /* האיטית מבין הכותבות שנמדדו (כמו ה-ETA של השרת); בלי מדידה = כלום, לא 0 */
    var v = list.filter(function (x) { return x.d.state === "writing" && typeof x.d.write_mbps === "number"; }).map(function (x) { return x.d.write_mbps; });
    return v.length ? Math.round(Math.min.apply(null, v)) : null;
  }
  function roundScreen() {
    var r = round(); if (!r) return roundsScreen();
    var p = percent(r), xs = targets(r), w = 0, t = 0, by = {}, order = [];
    xs.forEach(function (x) { w += x.d.bytes_written || 0; t += x.d.bytes_total || 0; if (!by[x.m.mac]) { by[x.m.mac] = []; order.push(x.m); } by[x.m.mac].push(x); });
    var open = r.wave_state === "open", warns = (r.precheck || []).map(function (x) { return '<div class="note warn">' + I("info") + "<div>" + esc(x.text_he) + "</div></div>"; }).join("");
    var cards = order.map(function (m) {
      var list = by[m.mac], writing = list.filter(function (x) { return x.d.state === "writing"; }).length;
      return '<div class="card"><div class="chead"><span class="led ' + (m.awake ? "act" : "off") + '"></span><div class="main"><div class="name">' + esc(mname(m)) + '</div><div class="sub">' + (writing ? "כותב" + (rate(list) ? ", " + num(rate(list) + " MB/s") : "") : m.awake ? "מחובר" : "כבוי") + '</div></div>' + chip("act", writing + " מתוך " + list.length + " כותבים") + "</div>" + list.map(function (x) { return bay(x, !open); }).join("") + "</div>";
    }).join("");
    var action = open ? '<button class="btn' + (warns ? " ghostred" : "") + '" data-act="startwave" style="margin-top:16px">' + (warns ? "התחל בכל זאת…" : "התחל את הגל") + "</button>" : "";
    return hdr("הסבב") + '<main class="body"><div class="hero"><div><div class="muted" style="font-size:var(--t-base)">' + ltr(r.image_name || r.image_id) + '</div><div class="big num">' + (p == null ? "—" : p + "%") + '</div></div><div class="eta">' + etaHtml(r) + "<br>" + num(gb(w) + " / " + gb(t)) + "</div></div>" +
      (r.interrupt ? question(r, r.interrupt) : "") + warns + cards + action + '<button class="btn ghostred" data-act="stop" style="margin-top:16px">עצור סבב…</button></main>' + tabs("rounds");
  }
  function imagesScreen() {
    var q = NEW.q.trim().toLowerCase(), list = (IMAGES || []).filter(function (i) { return !q || String(i.name).toLowerCase().indexOf(q) >= 0; });
    return hdr() + '<main class="body"><div class="search">' + I("search") + '<input type="search" id="q" placeholder="חיפוש אימג\'" aria-label="חיפוש אימג\'" value="' + esc(NEW.q) + '"></div><div class="ro">' + I("lock", "sm") + "<span>לקריאה בלבד. את האימג' בוחרים בשיכפול חדש.</span></div>" + folders(list, false) + "</main>" + tabs("images");
  }
  function folders(list, pick) {
    var by = {}, names = [];
    list.forEach(function (i) { var f = i.folder || "ללא תיקייה"; if (!by[f]) { by[f] = []; names.push(f); } by[f].push(i); });
    names.sort();
    var html = names.map(function (f) {
      var open = NEW.open[f] !== undefined ? NEW.open[f] : (f === names[0] || !!NEW.q || list.some(function (i) { return pick && i.id === NEW.image && (i.folder || "ללא תיקייה") === f; }));
      return '<button class="fold" data-fold="' + esc(f) + '" aria-expanded="' + open + '">' + I(open ? "down" : "chevS") + I("folder") + "<span>" + esc(f) + '</span><span class="cnt">' + by[f].length + "</span></button>" +
        (open ? by[f].map(function (i) {
          var sub = num(gb(i.used_bytes)) + (i.created ? " · נקלט " + dmy(i.created) : "");
          return pick ? '<button class="pick' + (NEW.image === i.id ? " on" : "") + '" role="radio" aria-checked="' + (NEW.image === i.id) + '" data-img="' + esc(i.id) + '"><span class="radio"></span><span class="main"><span class="name">' + ltr(i.name) + '</span><span class="sub">' + sub + "</span></span></button>"
            : '<div class="row-i"><div class="main"><div class="name">' + ltr(i.name) + '</div><div class="sub">' + sub + "</div></div></div>";
        }).join("") : "");
    }).join("");
    return '<div class="card"' + (pick ? ' role="radiogroup" aria-label="אימג\'"' : "") + ">" + (html || '<div class="row-i"><div class="main"><div class="sub">לא נמצאו אימג\'ים.</div></div></div>') + "</div>";
  }
  /* מועמדים: הצעת השרת (מי כשר, מי אדום, מי תפוס) -- כותבים כל מגירה כשרה (selected/spare/avoid), לא אדומה */
  function writable(d) { return d.state === "selected" || d.state === "spare" || d.state === "avoid"; }
  function nImages() {
    var f = {}; (IMAGES || []).forEach(function (i) { f[i.folder || ""] = 1; });
    var k = Object.keys(f).length;
    return (IMAGES || []).length + " ב" + (k === 1 ? "תיקייה אחת" : k + " תיקיות");
  }
  function plan() {
    var out = [], total = 0;
    ((SUG && SUG.machines) || []).forEach(function (m) {
      if (m.state === "busy" || !m.awake || NEW.off[m.mac]) return;
      var ports = (m.drawers || []).filter(writable);
      if (ports.length) { out.push({ m: m, ports: ports }); total += ports.length; }
    });
    return { items: out, total: total };
  }
  function drawerOf(mac, port) { var m = machineOf(mac); return m ? (m.drawer_list || []).filter(function (x) { return x.port === port; })[0] : null; }
  function sizeOf(mac, port) { var d = drawerOf(mac, port); return d ? d.size_bytes : null; }
  function newScreen() {
    var pl = plan(), mach = ((SUG && SUG.machines) || []).map(function (m) {
      var asleep = !m.awake, busy = m.state === "busy", on = !asleep && !busy && !NEW.off[m.mac], ws = (m.drawers || []).filter(writable).length;
      var lines = (m.drawers || []).map(function (d) {
        var dd = drawerOf(m.mac, d.port), hh = d.state === "red" ? ["red", "לא תקין"] : d.state === "avoid" ? ["ye", "נכשל בפעם הקודמת"] : d.state === "absent" ? ["off", "אין דיסק"] : health(dd), c = hh[0], t = hh[1];
        return '<div class="bayline"><span class="n">דיסק ' + esc(d.drawer != null ? d.drawer : d.port) + '</span><span class="s">' + num(gb(sizeOf(m.mac, d.port))) + "</span>" + chip(c, t) + "</div>" + (d.state === "red" ? '<div class="why">' + esc(d.reason_he) + "</div>" : "");
      }).join("");
      var all = (m.drawers || []).filter(function (d) { return d.state !== "absent"; }).length;
      var sub = busy ? esc(m.reason_he || "תפוס") : asleep ? "כבוי. הער אותו כדי לבחור" : all + " דיסקים, " + (ws === all ? "כולם" : ws) + " יכתבו";
      return '<button class="pick' + (on ? " on" : "") + '" role="checkbox" aria-checked="' + on + '"' + (asleep || busy ? ' aria-disabled="true"' : "") + ' data-mach="' + esc(m.mac) + '"><span class="check"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 5 5 9-10"/></svg></span><span class="main"><span class="name">' + esc(mname(m)) + '</span><span class="sub">' + sub + "</span></span>" + (asleep && !busy ? '<span class="sbtn" data-wake="' + esc(m.mac) + '" role="button">' + I("power", "sm") + "הער</span>" : "") + "</button>" + (on ? '<div class="bays">' + lines + "</div>" : "");
    }).join("");
    var img = (IMAGES || []).filter(function (i) { return i.id === NEW.image; })[0];
    var q = NEW.q.trim().toLowerCase(), list = (IMAGES || []).filter(function (i) { return !q || String(i.name).toLowerCase().indexOf(q) >= 0; });
    return hdr("שיכפול חדש") + '<main class="body"><h2 class="sec">1. אימג\' <span class="aside">' + nImages() + '</span></h2><div class="search">' + I("search") + '<input type="search" id="q" placeholder="חיפוש אימג\'" aria-label="חיפוש אימג\'" value="' + esc(NEW.q) + '"></div>' + folders(list, true) +
      '<h2 class="sec">2. משכפלים <span class="aside">' + pl.items.length + " נבחרו</span></h2>" + (NEW.err ? '<p class="err" role="alert">' + esc(NEW.err) + "</p>" : "") + '<div class="card" role="group" aria-label="משכפלים">' + (mach || '<div class="row-i"><div class="main"><div class="sub">אין משכפלים בחדר.</div></div></div>') + "</div></main>" +
      '<div class="foot"><p class="sum"><span>' + pl.total + " דיסקים יכתבו</span><b>" + (img ? num(gb(img.used_bytes)) + " לכל דיסק" : "") + '</b></p><button class="btn ghostred" data-act="startsheet"' + (img && pl.total ? "" : " disabled") + ">התחל שיכפול…</button></div>";
  }

  /* ---------- חלונות ---------- */
  function sheetHtml() {
    if (!sheet) return "";
    var s = sheet, rows = (s.rows || []).map(function (x) { return "<div><span>" + x[0] + "</span><span>" + x[1] + "</span></div>"; }).join("");
    var ul = s.bullets ? "<ul>" + s.bullets.map(function (b) { return "<li>" + b + "</li>"; }).join("") + "</ul>" : "";
    var inner;
    if (s.kind === "menu") {
      inner = '<div class="who" style="margin:0 0 8px"><span><b>' + esc(ME.username) + "</b>, " + (isAdmin() ? "מנהל" : "הרשאת הפצה") + '</span></div><div class="card">' +
        (isAdmin() ? '<a class="row-i" href="/console/?ui=full" style="text-decoration:none">' + I("full") + '<div class="main"><div class="name">לתצוגה המלאה</div><div class="sub">הקונסולה של המחשב</div></div>' + I("chevS", "sm chev") + "</a>" : "") +
        '<button class="row-i" data-act="pw">' + I("lock") + '<div class="main"><div class="name">שנה סיסמה</div></div></button>' +
        '<button class="row-i" data-act="logout">' + I("out", "flip") + '<div class="main"><div class="name">התנתק</div></div></button></div>';
    } else if (s.kind === "pw") {
      inner = pwSheetHtml(s);
    } else {
      inner = "<h3>" + esc(s.title) + "</h3>" + (rows ? '<div class="tgt">' + rows + "</div>" : "") + ul + '<div class="two"><button class="btn sec" data-act="close">ביטול</button><button class="btn red" data-act="confirm"' + (NEW.busy ? " disabled" : "") + ">" + esc(s.submit) + "</button></div>";
    }
    return '<div class="scrim" data-act="close"></div><div class="sheet" role="dialog" aria-modal="true"><div class="grab"></div>' + inner + "</div>";
  }
  /* "שנה סיסמה" (מוקאף 01/12, תפריט החשבון): רק הסיסמה שלך, כמו "שינוי סיסמה" בקונסולה -- אותם שדות, אותה מדיניות
     ואותו POST עם הנוכחית. סיסמה של אחר: איפוס בלבד, בקונסולה המלאה (נדב 10/10). ‏ok שלא חזר אינו "הוחלפה" (עיקרון 5). */
  /** @type {[string, RegExp][]} */
  var PW_RULES = [["לפחות 8 תווים", /.{8,}/], ["אותיות", /[A-Za-z]/], ["ספרות", /[0-9]/], ["תו מיוחד", /[!@#$%^&*(),.?":{}|<>]/]];
  function pwOk(v) { return !!v.current && v.next === v.confirm && PW_RULES.every(function (r) { return r[1].test(v.next); }); }
  function pwField(id, label, ac, rules) {
    return '<div class="field pw"><label for="' + id + '">' + label + '</label><input id="' + id + '" type="password" autocomplete="' + ac + '"><button class="eye" type="button" data-act="pweye" data-for="' + id + '">הצג</button>' +
      (rules ? '<ul class="pw-pol" aria-live="polite">' + PW_RULES.map(function (r, i) { return '<li data-rule="' + i + '"><i>' + I("check") + "</i>" + esc(r[0]) + "</li>"; }).join("") + "</ul>" : "") + "</div>";
  }
  function pwSheetHtml(s) {
    return '<h3>שינוי סיסמה</h3><p class="lead">' + esc(ME.username) + '</p><form id="pwf" novalidate>' +
      pwField("pwc", "סיסמה נוכחית", "current-password", false) + pwField("pwn", "סיסמה חדשה", "new-password", true) + pwField("pwk", "אימות הסיסמה החדשה", "new-password", false) +
      (s.err ? '<p class="err" role="alert">' + esc(s.err) + "</p>" : "") +
      '<div class="two"><button class="btn sec" type="button" data-act="close">ביטול</button><button class="btn" type="submit" id="pws">שמור</button></div></form>';
  }
  function pwSync() {   /* בלי ציור מחדש: המקלדת והמיקום בשדה נשארים */
    var v = sheet.v, ok = PW_RULES.map(function (r) { return r[1].test(v.next); });
    ["pwc", "pwn", "pwk"].forEach(function (id) { var el = document.getElementById(id); var val = v[{ pwc: "current", pwn: "next", pwk: "confirm" }[id]]; if (el && el.value !== val) el.value = val; });
    var lis = APP.querySelectorAll ? APP.querySelectorAll(".pw-pol li") : [];
    for (var i = 0; i < lis.length; i++) lis[i].classList.toggle("ok", ok[i]);
    var b = document.getElementById("pws"); if (b) b.disabled = sheet.busy || !pwOk(v);
  }
  function pwSubmit() {
    var v = sheet.v; if (!pwOk(v) || sheet.busy) return;
    sheet.busy = true; sheet.err = ""; draw();
    call("POST", API + "/me/password", { current_password: v.current, new_password: v.next }).then(function (j) {
      if (!j || j.ok !== true) throw new Error("השרת לא אישר את החלפת הסיסמה");
      sheet = null; toast("הסיסמה הוחלפה — שאר ההפעלות שלך נותקו");
    }).catch(function (e) { if (sheet && sheet.kind === "pw") { sheet.busy = false; sheet.err = e.message; draw(); } });
  }
  function stopSheet() {
    var r = round(); if (!r) return;
    var done = targets(r).filter(function (x) { return x.d.state === "done"; }).length;
    var rows = [["אימג'", ltr(r.image_name || r.image_id)]].concat((r.target_slots || []).map(function (t) { var m = machineOf(t.mac); return [esc(m ? mname(m) : t.mac), (t.ports || []).length + " דיסקים"]; })), p = percent(r);
    sheet = { title: "לעצור את הסבב?", rows: rows, submit: "עצור סבב", run: function () { return call("POST", API + "/room/close", { confirm_name: r.image_name || r.image_id || "" }).then(function () { toast("הסבב נעצר"); route = "rounds"; }); },
      bullets: ["הכתיבה נעצרת עכשיו" + (p == null ? "." : ", ב-" + num(p + "%") + "."), "דיסק שנקטע באמצע לא יהיה שמיש עד שיכפול חוזר."].concat(done ? [done + " דיסקים הושלמו ויישארו תקינים."] : []) };
    draw();
  }
  function cancelSheet(key) {
    var parts = key.split("|"), m = machineOf(parts[0]), d = m && (m.drawer_list || []).filter(function (x) { return x.dev === parts[1]; })[0]; if (!d) return;
    var label = "דיסק " + (d.drawer != null ? d.drawer : d.port) + " ב" + mname(m);
    sheet = { title: "לבטל את הכתיבה ל" + label + "?", rows: [[esc(mname(m)), "מגירה " + esc(d.drawer != null ? d.drawer : d.port)]], submit: "בטל את הדיסק",
      bullets: ["הכתיבה לדיסק הזה נעצרת מיד, ומה שכבר נכתב נזרק.", "טבלת המחיצות שלו נמחקת והוא יוצג ריק. הפעולה אינה הפיכה.", "שאר המגירות ממשיכות באותו זרם."],
      run: function () { return call("POST", API + "/room/drawer/cancel", { mac: parts[0], dev: parts[1] }).then(function () { toast(label + " מבוטל"); }); } };
    draw();
  }
  function startSheet() {
    var pl = plan(), img = (IMAGES || []).filter(function (i) { return i.id === NEW.image; })[0]; if (!img || !pl.total) return;
    var rows = [["אימג'", ltr(img.name)]], bullets = ["כל מה שיש היום על " + pl.total + " הדיסקים יימחק."];
    pl.items.forEach(function (it) {
      rows.push([esc(mname(it.m)), it.ports.map(function (d) { return "דיסק " + esc(d.drawer != null ? d.drawer : d.port); }).join(", ")]);
      it.ports.forEach(function (d) { if (d.state === "avoid") bullets.push("דיסק " + esc(d.drawer != null ? d.drawer : d.port) + " ב" + esc(mname(it.m)) + " נפסל כאיטי בעבר. הוא ייכתב."); });
    });
    ((SUG && SUG.machines) || []).forEach(function (m) { (m.drawers || []).forEach(function (d) { if (d.state === "red" && m.state !== "busy" && m.awake && !NEW.off[m.mac]) bullets.push("דיסק " + esc(d.drawer != null ? d.drawer : d.port) + " ב" + esc(mname(m)) + " אדום, ולא ייכתב."); }); });
    sheet = { title: "לכתוב על " + pl.total + " דיסקים?", rows: rows, bullets: bullets, submit: "כתוב " + pl.total + " דיסקים", run: function () {
      var slots = pl.items.map(function (it) { return { mac: it.m.mac, ports: it.ports.map(function (d) { return d.port; }), displayed: it.ports.map(function (d) { return { port: d.port, serial: d.serial, size_bytes: Number.isInteger(sizeOf(it.m.mac, d.port)) && sizeOf(it.m.mac, d.port) > 0 ? sizeOf(it.m.mac, d.port) : null }; }) }; });
      return call("POST", API + "/room", { image_id: NEW.image, target_drives: pl.total, target_slots: slots }).then(function () { toast("הסבב נפתח"); route = "round"; });
    } };
    draw();
  }

  /* ---------- מוניטור (#3066, מוקאף 01/12) ---------- */
  /* הלקוח (remote-monitor.js) רק מצייר ושולח עכבר. צפייה בלבד נאכפת בשרת: העכבר נזרק עד ש-`…/input` מדליק מגע. */
  var ZSTEPS = [1, 1.5, 2, 3, 4], MON_NO_RETRY = [4401, 4403, 4404, 4408, 4410, 4411], MON_DELAYS = [2, 4, 8, 15, 30], MON_RETRY_MAX = 12;
  var MON = null;
  function monUrl(mac, tail) { return API + "/monitor/" + encodeURIComponent(mac) + (tail || ""); }
  function wsUrl(mac) { return (location.protocol === "https:" ? "wss:" : "ws:") + "//" + location.host + monUrl(mac); }
  function monList() { return ((ROOM && ROOM.machines) || []).filter(function (m) { return m.awake; }); }
  /* #4618: "כבוי מאז 08:10" (מוקאף 01/12). החותמת היא `last_seen` של השרת; חסרה או לא נקראת = "כבוי" בלבד, בלי שעה מומצאת.
     יום אחר: התאריך לפני השעה, כדי שלא יקרא "מאז 08:10" על משכפל שכבה בשבוע שעבר. */
  function offSince(m) {
    var d = m.last_seen ? new Date(m.last_seen) : null;
    if (!d || isNaN(d.getTime())) return "כבוי";
    var t = hm(d.getTime());
    return "כבוי מאז " + num(d.toDateString() === new Date().toDateString() ? t : dmy(m.last_seen) + " " + t);
  }
  /* #4618 (נדב 03/12): תמונה ממוזערת שמתעדכנת כל 5 ש' ואינה תופסת את מקום הצופה; צפייה חיה רק ב"צפה".
     ‏`t` הוא חלון של 5 ש', כך שהציור מחדש כל 3 ש' לא מבקש שוב, והשרת מגיש לכולם אותה תמונה בחלון.
     תמונה שלא נטענה (מכונה שכבתה, סוכן ישן) נשארת שקופה מעל סמל המסך -- לא מסך שחור שנראה כמו "כבוי". */
  function thumbImg(mac) { return '<img src="' + monUrl(mac, "/thumb?t=" + Math.floor(Date.now() / 5000)) + '" alt="">'; }
  function monListScreen() {
    var ms = (ROOM && ROOM.machines) || [], r = round(), on = monList().length;
    var rows = ms.map(function (m) {
      var inRound = !!r && (r.target_slots || []).some(function (t) { return t.mac === m.mac; });
      var act = m.awake ? '<button class="btn sm" data-mon="' + esc(m.mac) + '" aria-label="צפה ב' + esc(mname(m)) + '">צפה</button>'
        : '<button class="sbtn" data-wake="' + esc(m.mac) + '" aria-label="הער את ' + esc(mname(m)) + '">' + I("power", "sm") + "הער</button>";
      return '<div class="row-i"><span class="thumb' + (m.awake ? "" : " off") + '" aria-hidden="true">' + (m.awake ? I("mon") + thumbImg(m.mac) : "") + '</span><div class="main"><div class="name">' + esc(mname(m)) + '</div><div class="sub">' + (m.awake ? (inRound ? "מחובר, בסבב" : "מחובר") : offSince(m)) + "</div></div>" + act + "</div>";
    }).join("");
    return hdr() + '<main class="body"><h2 class="sec">מוניטור <span class="aside">' + on + " מחוברים</span></h2><div class=\"card\">" + (rows || '<div class="row-i"><div class="main"><div class="sub">אין משכפלים בחדר.</div></div></div>') + "</div></main>" + tabs("mon");
  }
  function monChip() {
    var s = MON.st;
    return s === "control" ? chip("ok", "שליטה פעילה") : s === "view" ? chip("off", "צפייה בלבד") : s === "connecting" ? chip("off", "מתחבר…") : s === "held" || s === "asking" ? chip("ye", "בצפייה של " + MON.holder) : chip("red", "מנותק");
  }
  function monViewScreen() {
    var m = MON, live = m.st === "view" || m.st === "control", body = "";
    if (m.req) body += '<div class="card qask"><div class="ttl">' + esc(m.req.by) + ' מבקש לצפות במכונה</div><div class="txt">אישור יעביר אליו את הצפייה, והמסך הזה ייסגר. עוד ' + num(m.req.seconds_left + " ש'") + '.</div><div class="qbtns"><button class="btn" data-act="mok">אשר</button><button class="btn sec" data-act="mno">סרב</button></div></div>';
    if (live) body += '<div class="note info">' + I(m.st === "control" ? "touch" : "lock") + "<div>" + (m.st === "control" ? "הקשה על התמונה נשלחת למכונה כלחיצת עכבר. מי שליד המכונה רואה את הסמן זז. שתי אצבעות מזיזות את התמונה." : "צפייה בלבד. כדי ללחוץ על המסך, לוחצים על \"שלוט במסך\".") + "</div></div>";
    else if (m.st === "held" || m.st === "asking") body += '<div class="note warn">' + I("info") + "<div>" + esc(m.reason) + '</div></div><button class="btn" data-act="mreq"' + (m.st === "asking" ? " disabled" : "") + ">" + (m.st === "asking" ? "הבקשה נשלחה" : "בקש שליטה") + "</button>";
    else if (m.st === "closed" || m.st === "retry") body += '<div class="note warn">' + I("info") + "<div>" + esc(m.reason) + '</div></div><button class="btn sec" data-act="mre">התחבר מחדש</button>';
    var foot = live ? '<div class="foot">' + (m.st === "control" ? '<button class="btn sec" data-act="noctl">הפסק שליטה</button>' : '<button class="btn" data-act="ctl">' + I("touch") + "שלוט במסך</button>") + "</div>" : "";
    return hdr(m.name) + '<main class="body"><div class="mhead"><span>' + monChip() + '<span class="muted" id="mpct"></span></span><span class="num muted">' + m.fbw + "×" + m.fbh + '</span></div><div id="vpslot"' + (live || m.st === "connecting" ? "" : " hidden") + '></div>' + (live ? '<div class="mctl"><button class="sbtn" data-act="zout">' + I("zout", "sm") + "הקטן</button><button class=\"sbtn\" data-act=\"zin\">" + I("zin", "sm") + "הגדל</button><button class=\"sbtn\" data-act=\"zfit\">" + I("full", "sm") + "התאם</button></div>" : "") + body + "</main>" + foot;
  }
  function monOpen(mac) {
    monClose();
    var m = machineOf(mac), vp = document.createElement("div"), cv = document.createElement("canvas"), box = document.createElement("div"), mm = document.createElement("canvas"), view = document.createElement("div"), ring = document.createElement("div");
    vp.className = "vp"; cv.className = "fb"; cv.width = 1280; cv.height = 800; box.className = "mmwrap"; mm.className = "mm"; view.className = "mmv"; ring.className = "ring";
    box.appendChild(mm); box.appendChild(view); vp.appendChild(cv); vp.appendChild(box); vp.appendChild(ring);
    MON = { mac: mac, name: m ? mname(m) : mac, vp: vp, cv: cv, box: box, mm: mm, view: view, ring: ring, h: null, gen: 0, st: "connecting", reason: "", holder: "", req: null,
      fbw: 1280, fbh: 800, fit: true, s: 1, tx: 0, ty: 0, retries: 0, tRetry: 0, tCtl: 0, tMini: 0, tRing: 0, pinged: 0, moveAt: 0 };
    monPointers(MON);
    route = "monv"; sheet = null; stop(); draw(); monConnect();
  }
  function monClose() {
    if (!MON) return;
    var m = MON; MON = null; m.gen++; clearTimeout(m.tRetry); clearTimeout(m.tCtl); clearTimeout(m.tMini); clearTimeout(m.tRing);
    if (m.h) m.h.close();
  }
  function monConnect() {
    var me = MON; if (!me) return;
    clearTimeout(me.tRetry); me.st = "connecting"; me.reason = ""; me.req = null;
    if (me.h) me.h.close();
    var gen = ++me.gen;
    me.h = window.RemoteMonitor.open({ url: wsUrl(me.mac), canvas: me.cv, onstate: function (st) {
      if (MON !== me || me.gen !== gen) return;
      if (st.s === "ready") { me.st = "view"; me.fbw = st.w; me.fbh = st.h; me.retries = 0; draw(); monWatch(); }
      else if (st.s === "resize") { me.fbw = st.w; me.fbh = st.h; monLayout(); }
      else if (st.s === "frame") monMini();
      else if (st.s === "closed") monClosed(me, gen, st.code, st.reason);
    } });
    draw();
  }
  function monClosed(me, gen, code, reason) {
    clearTimeout(me.tCtl); me.req = null;
    var text = reason || ({ 4401: "הכניסה פגה", 4403: "מצב שלט כבוי, או שאין הרשאה", 4404: "מכונה לא מוכרת", 4408: "המוניטור נסגר: 10 דקות בלי תעבורה", 4410: "המוניטור נפתח בחלון אחר", 4411: "השליטה הועברה למשתמש אחר", 4502: "שירות המוניטור במכונה אינו זמין", 4513: "החיבור למחשב נותק. ייתכן שהמחשב כבה" }[code] || "החיבור נסגר");
    if (code === 4409) { monHeld(me, gen, text); return; }
    if (MON_NO_RETRY.indexOf(code) >= 0) { me.st = "closed"; me.reason = text; draw(); return; }
    monRetry(me, gen, text);
  }
  function monRetry(me, gen, text) {
    if (me.retries >= MON_RETRY_MAX) { me.st = "closed"; me.reason = text + ". לחצו \"התחבר מחדש\""; draw(); return; }
    var left = MON_DELAYS[Math.min(me.retries, MON_DELAYS.length - 1)]; me.retries++;
    (function tick() {
      if (MON !== me || me.gen !== gen) return;
      if (left <= 0) { monConnect(); return; }
      me.st = "retry"; me.reason = text + ", ניסיון חוזר בעוד " + left + " שנ'"; left--; draw();
      me.tRetry = setTimeout(tick, 1000);
    })();
  }
  /* 4409: מישהו אחר מחזיק את המכונה. אומרים מי, ומציעים לבקש; לא מנסים שוב ושוב ולא חוטפים. */
  function monHeld(me, gen, text) {
    call("GET", monUrl(me.mac, "/control")).then(function (s) {
      if (MON !== me || me.gen !== gen) return;
      if (s.granted_to_you || !s.holder || s.you_hold) { monRetry(me, gen, text); return; }
      me.st = "held"; me.holder = s.holder; me.reason = "המכונה בצפייה של " + s.holder + ". אפשר לבקש ממנו שליטה."; draw();
    }, function () { if (MON === me && me.gen === gen) { me.st = "closed"; me.reason = text; draw(); } });
  }
  function monAsk() {
    var me = MON; if (!me || me.st !== "held") return; var gen = me.gen;
    call("POST", monUrl(me.mac, "/control/request"), {}).then(function (a) {
      if (MON !== me || me.gen !== gen) return;
      if (a.outcome !== "pending") { me.retries = 0; monConnect(); return; }
      me.st = "asking"; me.reason = "הבקשה נשלחה ל-" + me.holder + ". ממתין לאישור."; draw();
      (function wait() {
        me.tCtl = setTimeout(function () {
          call("GET", monUrl(me.mac, "/control")).then(function (s) {
            if (MON !== me || me.gen !== gen) return;
            if (s.granted_to_you || !s.holder) { me.retries = 0; monConnect(); return; }
            if (s.request) { me.reason = "הבקשה נשלחה ל-" + me.holder + ". ממתין לאישור, עוד " + s.request.seconds_left + " שנ'."; draw(); wait(); return; }
            me.st = "held"; me.reason = me.holder + (s.last && s.last.outcome === "denied" ? " סירב לבקשה." : " לא ענה תוך 60 שניות.") + " אפשר לבקש שוב."; draw();
          }, function () { if (MON === me && me.gen === gen) wait(); });
        }, 2000);
      })();
    }, function (e) { toast(e.message); });
  }
  /* המחזיק שואל כל 5 שניות: זו גם הנוכחות שלו בשרת, ושם מגיעה בקשת שליטה ממשתמש אחר. */
  function monWatch() {
    var me = MON, gen = me.gen;
    clearTimeout(me.tCtl);
    (function tick() {
      me.tCtl = setTimeout(function () {
        call("GET", monUrl(me.mac, "/control")).then(function (s) {
          if (MON !== me || me.gen !== gen) return;
          var had = !!me.req; me.req = s.you_hold && s.request ? s.request : null;
          if (had || me.req) draw();
          tick();
        }, function () { if (MON === me && me.gen === gen) tick(); });
      }, 5000);
    })();
  }
  function monAnswer(yes) {
    var me = MON; if (!me || !me.req) return;
    call("POST", monUrl(me.mac, "/control/answer"), { approve: yes }).then(function () { me.req = null; draw(); }, function (e) { toast(e.message); });
  }
  function monInput(on) {
    var me = MON; if (!me || (me.st !== "view" && me.st !== "control")) return;
    call("POST", monUrl(me.mac, "/input"), { on: on }).then(function (j) { if (MON === me) { me.st = j && j.input ? "control" : "view"; draw(); } }, function (e) { toast("השליטה לא הופעלה: " + e.message); });
  }
  function monPing() {   /* מגע הוא פעילות של אדם (#1854): בלעדיו הכניסה פגה אחרי console_idle_seconds גם תוך כדי עבודה */
    var me = MON, now = Date.now(); if (!me || now - me.pinged < 30000) return; me.pinged = now;
    call("POST", monUrl(me.mac, "/input"), { on: true }).catch(function () { /* הבקשה הבאה תנסה שוב */ });
  }
  /* ---- תצוגה: התאמה, הגדלה, גרירה, מפה קטנה ---- */
  function monLayout() {
    var me = MON; if (!me) return;
    var vw = me.vp.clientWidth; if (!vw) return;
    var fitS = vw / me.fbw, vh = Math.round(me.fit ? vw * me.fbh / me.fbw : vw * 0.72);
    if (me.fit) me.s = fitS;
    me.vp.style.height = vh + "px"; me.cv.style.width = me.fbw + "px"; me.cv.style.height = me.fbh + "px";
    var cw = me.fbw * me.s, ch = me.fbh * me.s;
    me.tx = cw <= vw ? (vw - cw) / 2 : Math.max(vw - cw, Math.min(0, me.tx));
    me.ty = ch <= vh ? (vh - ch) / 2 : Math.max(vh - ch, Math.min(0, me.ty));
    me.cv.style.transform = "translate(" + me.tx + "px," + me.ty + "px) scale(" + me.s + ")";
    var pct = document.getElementById("mpct"); if (pct) pct.textContent = me.fit ? "" : " · " + Math.round(me.s / fitS * 100) + "%";
    me.box.style.display = me.fit ? "none" : "block";
    if (!me.fit) { me.mm.width = 100; me.mm.height = Math.max(1, Math.round(100 * me.fbh / me.fbw)); monMini(true); }
  }
  function monMini(now) {
    var me = MON; if (!me || me.fit) return;
    var vw = me.vp.clientWidth, vh = me.vp.clientHeight, k = me.mm.width / me.fbw;
    me.view.style.left = Math.max(0, -me.tx / me.s * k) + "px"; me.view.style.top = Math.max(0, -me.ty / me.s * k) + "px";
    me.view.style.width = Math.min(me.mm.width, vw / me.s * k) + "px"; me.view.style.height = Math.min(me.mm.height, vh / me.s * k) + "px";
    if (now) { me.mm.getContext("2d").drawImage(me.cv, 0, 0, me.mm.width, me.mm.height); return; }
    if (me.tMini) return;
    me.tMini = setTimeout(function () { me.tMini = 0; if (MON === me && !me.fit) me.mm.getContext("2d").drawImage(me.cv, 0, 0, me.mm.width, me.mm.height); }, 400);
  }
  function monZoom(dir) {
    var me = MON; if (!me) return;
    var vw = me.vp.clientWidth, fitS = vw / me.fbw, oldH = me.vp.clientHeight;
    var cx = (vw / 2 - me.tx) / me.s, cy = (oldH / 2 - me.ty) / me.s, levels = ZSTEPS.map(function (z) { return z * fitS; }), at = 0;   /* 100% = התאמה למסך; כל מדרגה היא כפולה שלה */
    levels.forEach(function (z, i) { if (z <= me.s * 1.001) at = i; });
    var to = levels[Math.max(0, Math.min(levels.length - 1, at + dir))];
    me.fit = to === levels[0]; me.s = to;
    var vh = me.fit ? vw * me.fbh / me.fbw : vw * 0.72; me.tx = vw / 2 - cx * me.s; me.ty = vh / 2 - cy * me.s;
    monLayout(); draw();
  }
  function monFit() { var me = MON; if (!me) return; me.fit = true; monLayout(); draw(); }
  function monPan(dx, dy) { var me = MON; if (!me || me.fit) return; me.tx += dx; me.ty += dy; monLayout(); monMini(); }
  function monCoords(me, e) {
    var r = me.cv.getBoundingClientRect();
    return [Math.max(0, Math.min(me.fbw - 1, Math.floor((e.clientX - r.left) * me.fbw / r.width))), Math.max(0, Math.min(me.fbh - 1, Math.floor((e.clientY - r.top) * me.fbh / r.height)))];
  }
  function monRing(me, e) {
    var r = me.vp.getBoundingClientRect(); me.ring.style.left = (e.clientX - r.left) + "px"; me.ring.style.top = (e.clientY - r.top) + "px"; me.ring.className = "ring on";
    clearTimeout(me.tRing); me.tRing = setTimeout(function () { me.ring.className = "ring"; }, 700);
  }
  function monPointers(me) {
    var ps = {}, one = null, pan = null, vp = me.vp;
    function centroid() { var k = Object.keys(ps), x = 0, y = 0; k.forEach(function (i) { x += ps[i].x; y += ps[i].y; }); return { x: x / k.length, y: y / k.length }; }
    vp.addEventListener("pointerdown", function (e) {
      e.preventDefault(); try { vp.setPointerCapture(e.pointerId); } catch (x) { /* ללא לכידה: עובד גם כך */ }
      ps[e.pointerId] = { x: e.clientX, y: e.clientY };
      if (Object.keys(ps).length === 1) one = { id: e.pointerId, x0: e.clientX, y0: e.clientY, t0: Date.now(), moved: false }; else { one = null; pan = centroid(); }
    });
    vp.addEventListener("pointermove", function (e) {
      var p = ps[e.pointerId]; if (!p) return;
      var dx = e.clientX - p.x, dy = e.clientY - p.y; p.x = e.clientX; p.y = e.clientY;
      if (Object.keys(ps).length >= 2) { var c = centroid(); if (pan) monPan(c.x - pan.x, c.y - pan.y); pan = c; return; }
      if (!one || one.id !== e.pointerId) return;
      if (!one.moved && Math.hypot(e.clientX - one.x0, e.clientY - one.y0) > 8) one.moved = true;
      if (!one.moved) return;
      if (me.st !== "control") { monPan(dx, dy); return; }      /* צפייה בלבד: גרירה מזיזה את התמונה */
      var now = Date.now(); if (now - me.moveAt < 33) return; me.moveAt = now;   /* שליטה: גרירה היא תנועת עכבר, בלי לחיצה */
      var c2 = monCoords(me, e); me.h.pointer(c2[0], c2[1], 0); monRing(me, e); monPing();
    });
    function end(e) {
      var mine = one && one.id === e.pointerId;
      if (mine && !one.moved && Date.now() - one.t0 < 600 && me.st === "control") {   /* הקשה = לחיצת עכבר */
        var c = monCoords(me, e); me.h.pointer(c[0], c[1], 0); me.h.pointer(c[0], c[1], 1);
        setTimeout(function () { if (MON === me && me.h) me.h.pointer(c[0], c[1], 0); }, 60);
        monRing(me, e); monPing();
      }
      delete ps[e.pointerId]; one = null; if (Object.keys(ps).length < 2) pan = null;
    }
    vp.addEventListener("pointerup", end);
    vp.addEventListener("pointercancel", function (e) { delete ps[e.pointerId]; one = null; pan = null; });
    me.box.addEventListener("pointerdown", function (e) {   /* המפה הקטנה: הקשה מעבירה את התצוגה למקום */
      e.preventDefault(); e.stopPropagation();
      var r = me.mm.getBoundingClientRect(), fx = (e.clientX - r.left) / r.width * me.fbw, fy = (e.clientY - r.top) / r.height * me.fbh;
      me.tx = me.vp.clientWidth / 2 - fx * me.s; me.ty = me.vp.clientHeight / 2 - fy * me.s; monLayout(); monMini();
    });
  }
  function monAttach() {
    var slot = document.getElementById("vpslot"); if (!slot || !MON) return;
    slot.appendChild(MON.vp); monLayout();
  }
  document.addEventListener("visibilitychange", function () {   /* טלפון שננעל מנתק את ה-WebSocket: חוזרים לדף = מתחברים מחדש */
    if (document.visibilityState === "visible" && MON && (MON.st === "closed" || MON.st === "retry")) { MON.retries = 0; monConnect(); }
  });

  /* ---------- ציור ---------- */
  function screen() {
    if (!REMOTE_ON && !ME) return offScreen();
    if (!ME) return loginScreen();
    return route === "round" ? roundScreen() : route === "images" ? imagesScreen() : route === "new" ? newScreen() : route === "mon" ? monListScreen() : route === "monv" && MON ? monViewScreen() : roundsScreen();
  }
  function draw() {
    var act = /** @type {HTMLInputElement | null} */ (document.activeElement);
    var keep = act && act.id === "q" ? act.selectionStart : null;
    if (!ME) monClose();
    APP.innerHTML = '<div class="sb"></div>' + screen() + sheetHtml() + (toastText ? '<div class="toast" role="status">' + esc(toastText) + "</div>" : "");
    if (route === "monv" && MON) monAttach();
    if (sheet && sheet.kind === "pw") pwSync();
    if (keep != null) { var q = document.getElementById("q"); if (q) { q.focus(); try { q.setSelectionRange(keep, keep); } catch (e) { /* type=search */ } } }
  }
  function load() {
    if (!ME) { draw(); return Promise.resolve(); }
    var jobs = [call("GET", API + "/room").then(function (j) { ROOM = j; })];
    if ((route === "images" || route === "new") && !IMAGES) jobs.push(call("GET", API + "/images").then(function (j) { IMAGES = j; }));
    if (route === "new") {
      var n = 0; ((ROOM && ROOM.machines) || []).forEach(function (m) { (m.drawer_list || []).forEach(function (d) { if (d.serial) n++; }); });
      jobs.push(call("GET", API + "/room/suggest?target_drives=" + Math.max(1, n)).then(function (j) { SUG = j; }));
    }
    return Promise.all(jobs).then(draw, function (e) { if (!ME) draw(); else toast("הנתונים לא נטענו: " + e.message); });
  }
  function go(r) {
    route = r; NEW.err = ""; stop(); sheet = null; monClose();
    if (r === "new") { SUG = null; NEW.off = {}; }
    load();
    if (r === "rounds" || r === "round" || r === "mon") timer = setInterval(function () { if (!sheet && ME) load(); }, 3000);
  }
  function enter() { go("rounds"); }

  /* ---------- אירועים ---------- */
  APP.addEventListener("click", function (ev) {
    var t = ev.target.closest("[data-go],[data-act],[data-ans],[data-cancel],[data-img],[data-mach],[data-wake],[data-fold],[data-mon]"); if (!t) return;
    var d = t.dataset;
    if (d.wake) { ev.stopPropagation(); call("POST", API + "/room/wake", { macs: [d.wake] }).then(function () { toast("המשכפל מוער"); return load(); }, function (e) { toast("ההערה נכשלה: " + e.message); }); return; }
    if (d.go) return go(d.go);
    if (d.mon) return monOpen(d.mon);
    if (d.img) { NEW.image = d.img; return draw(); }
    if (d.fold) { var cur = t.getAttribute("aria-expanded") === "true"; NEW.open[d.fold] = !cur; return draw(); }
    if (d.mach) { var m = ((SUG && SUG.machines) || []).filter(function (x) { return x.mac === d.mach; })[0]; if (m && m.awake && m.state !== "busy") { NEW.off[d.mach] = !NEW.off[d.mach]; draw(); } return; }
    if (d.cancel) return cancelSheet(d.cancel);
    if (d.ans) { call("POST", API + "/room/interrupt", { answer: d.ans, machines: (((round() || {}).interrupt || {}).machines || []).map(function (x) { return x.mac; }) }).then(function () { toast(d.ans === "close" ? "הסבב נסגר" : "הדיסקים שלא הושלמו ייכתבו מחדש"); return load(); }, function (e) { toast("התשובה לא נרשמה: " + e.message); }); return; }
    var a = d.act;
    if (a === "back") return go(route === "monv" ? "mon" : "rounds");
    if (a === "ctl") return monInput(true);
    if (a === "noctl") return monInput(false);
    if (a === "zin") return monZoom(1);
    if (a === "zout") return monZoom(-1);
    if (a === "zfit") return monFit();
    if (a === "mre") { if (MON) { MON.retries = 0; monConnect(); } return; }
    if (a === "mreq") return monAsk();
    if (a === "mok") return monAnswer(true);
    if (a === "mno") return monAnswer(false);
    if (a === "menu") { sheet = { kind: "menu" }; return draw(); }
    if (a === "close") { sheet = null; return draw(); }
    if (a === "pw") { sheet = { kind: "pw", v: { current: "", next: "", confirm: "" }, err: "", busy: false }; return draw(); }
    if (a === "pweye") { var f = document.getElementById(d.for); f.type = f.type === "password" ? "text" : "password"; t.textContent = f.type === "password" ? "הצג" : "הסתר"; return; }
    if (a === "eye") { var p = document.getElementById("p"); p.type = p.type === "password" ? "text" : "password"; t.textContent = p.type === "password" ? "הצג" : "הסתר"; return; }
    if (a === "retry") return location.reload();
    if (a === "stop") return stopSheet();
    if (a === "startsheet") return startSheet();
    if (a === "startwave") { call("POST", API + "/room/start").then(function () { toast("הגל התחיל"); return load(); }, function (e) { toast("הגל לא התחיל: " + e.message); }); return; }
    if (a === "logout") { call("POST", "/api/console/logout").catch(function () { /* גם בכשל: חוזרים למסך הכניסה */ }).then(function () { ME = null; ROOM = null; IMAGES = null; sheet = null; stop(); monClose(); draw(); }); return; }
    if (a === "confirm" && sheet && sheet.run) {
      NEW.busy = true; draw();
      sheet.run().then(function () { sheet = null; NEW.busy = false; if (route === "new") { NEW.image = ""; go("round"); } else go(route === "round" && !round() ? "rounds" : route); }, function (e) { NEW.busy = false; NEW.err = e.message; sheet = null; draw(); toast(e.message); });
    }
  });
  APP.addEventListener("input", function (ev) {
    if (ev.target.id === "q") { NEW.q = ev.target.value; draw(); return; }
    var k = { pwc: "current", pwn: "next", pwk: "confirm" }[ev.target.id];
    if (k && sheet && sheet.kind === "pw") { sheet.v[k] = ev.target.value; pwSync(); }
  });
  APP.addEventListener("submit", function (ev) {
    ev.preventDefault();
    if (ev.target.id === "pwf") return pwSubmit();
    var u = document.getElementById("u").value.trim(), p = document.getElementById("p").value;
    loginErr = "";
    call("POST", "/api/console/login", { username: u, password: p, remote: true }).then(function (j) {
      if (j && j.remote === true) { ME = { username: j.username, role: j.role }; enter(); return; }
      /* מתג כבוי: מנהל מקבל את הכניסה הרגילה של הקונסולה (MFA או עוגייה מלאה), לא מצב שלט -- לא ממשיכים עם זה */
      call("POST", "/api/console/logout").catch(function () { /* אין מה לנקות */ }).then(function () { REMOTE_ON = false; draw(); });
    }, function (e) { if (e.status === 403) { REMOTE_ON = false; } else { loginErr = e.status === 401 ? "שם משתמש או סיסמה שגויים" : e.message; } draw(); });
  });

  /* פתיחה: יש כבר עוגייה? אם כן נכנסים ישר. */
  if (REMOTE_ON) call("GET", API + "/me").then(function (j) { ME = j; enter(); }, function () { ME = null; draw(); });
  else draw();
})();
