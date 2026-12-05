/* #3066: מצב שלט -- לקוח RFB קומפקטי למוניטור בטלפון (מוקאף 01/12, מאושר).

   אותו פרוטוקול ואותן תקרות של `monitor.js` (הלקוח של הקונסולה, #690, #1129): RFB 3.8, סוג אבטחה None מול
   הגשר בשרת, קידודי Raw + CopyRect + DesktopSize בלבד. כאן הוא קובץ נפרד כי `monitor.js` הוא סקריפט של דף שלם
   (משתנים גלובליים ו-DOM קבוע), ולא ספרייה. הקובץ עושה דבר אחד: חיבור, ציור ל-canvas, ושליחת עכבר.
   הוא אינו מחליט מי רשאי: צפייה בלבד נאכפת בגשר בשרת (`POST …/input`), והעכבר שנשלח לפני ההדלקה נזרק שם. */
(function () {
  "use strict";
  var MAX_RECT_BYTES = 32 * 1024 * 1024, MAX_CUT_TEXT = 64 * 1024, MAX_STREAM_BYTES = 64 * 1024 * 1024;
  var be16 = function (a, i) { return (a[i] << 8) | a[i + 1]; };
  var be32 = function (a, i) { return a[i] * 0x1000000 + (a[i + 1] << 16) + (a[i + 2] << 8) + a[i + 3]; };

  /* קורא בייטים סדרתי מעל ה-WebSocket: מסגרות מתפצלות, ולכן צבירה ולא הודעה=יחידה. */
  function ByteStream() { this.chunks = []; this.length = 0; this.want = 0; this.resolve = null; this.reject = null; this.closed = false; this.error = null; }
  ByteStream.prototype.push = function (buf) {
    if (this.closed) return;
    if (this.length + buf.byteLength > MAX_STREAM_BYTES) { this.fail(new Error("חוצץ הקלט עבר " + (MAX_STREAM_BYTES >> 20) + "MB")); return; }
    this.chunks.push(new Uint8Array(buf)); this.length += buf.byteLength;
    if (this.resolve && this.length >= this.want) { var r = this.resolve; this.resolve = this.reject = null; r(this.take(this.want)); }
  };
  ByteStream.prototype.fail = function (error) {
    this.closed = true; if (error) this.error = error;
    var resolve = this.resolve, reject = this.reject; this.resolve = this.reject = null;
    if (error && reject) reject(error); else if (resolve) resolve(null);
  };
  ByteStream.prototype.take = function (n) {
    var out = new Uint8Array(n), off = 0;
    while (off < n) {
      var head = this.chunks[0], need = n - off;
      if (head.length <= need) { out.set(head, off); off += head.length; this.chunks.shift(); }
      else { out.set(head.subarray(0, need), off); this.chunks[0] = head.subarray(need); off += need; }
    }
    this.length -= n; return out;
  };
  ByteStream.prototype.read = function (n) {
    var self = this;
    if (self.error) return Promise.reject(self.error);
    if (self.closed) return Promise.resolve(null);
    if (self.length >= n) return Promise.resolve(self.take(n));
    self.want = n;
    return new Promise(function (resolve, reject) { self.resolve = resolve; self.reject = reject; });
  };

  /* o = {url, canvas, onstate(state)}; state: {s:"connecting"} | {s:"ready", w, h} | {s:"resize", w, h} | {s:"frame"} | {s:"closed", code, reason} */
  function open(o) {
    var canvas = o.canvas, g = canvas.getContext("2d", { alpha: false });
    var stream = new ByteStream(), fbW = 0, fbH = 0, ready = false, done = false, failure = "";
    var sock = new WebSocket(o.url);
    sock.binaryType = "arraybuffer";
    function send(bytes) { if (sock.readyState === 1) sock.send(new Uint8Array(bytes)); }
    function say(st) { try { o.onstate(st); } catch (e) { /* הדף לא מפיל את הזרם */ } }

    function resizeTo(w, h) {
      if (w * h * 4 > MAX_RECT_BYTES) throw new Error("גודל מסך לא סביר: " + w + "×" + h);
      fbW = w; fbH = h; canvas.width = w; canvas.height = h; g.fillStyle = "#000"; g.fillRect(0, 0, w, h);
    }
    function checkRect(x, y, w, h, what) {
      if (w * h * 4 > MAX_RECT_BYTES) throw new Error(what + " גדול מדי: " + w + "×" + h);
      if (x + w > fbW || y + h > fbH) throw new Error(what + " מחוץ למסך");
    }
    async function handshake() {
      var version = await stream.read(12);
      if (!version) throw new Error("החיבור נסגר לפני לחיצת היד");
      send(new TextEncoder().encode("RFB 003.008\n"));
      var nTypes = (await stream.read(1))[0];
      if (nTypes === 0) {
        var len = be32(await stream.read(4), 0);
        if (len > MAX_CUT_TEXT) throw new Error("השרת דחה (סיבה ארוכה מדי)");
        throw new Error("השרת דחה: " + new TextDecoder().decode(await stream.read(len)));
      }
      var types = await stream.read(nTypes);
      if (!Array.prototype.slice.call(types).includes(1)) throw new Error("השרת דורש אימות שאינו נתמך");
      send([1]);
      if (be32(await stream.read(4), 0) !== 0) throw new Error("אימות ה-RFB נכשל");
      send([1]);                                         /* ClientInit: shared */
      var init = await stream.read(24), nameLen = be32(init, 20);
      if (nameLen > MAX_CUT_TEXT) throw new Error("שם המסך ארוך מדי");
      if (nameLen) await stream.read(nameLen);
      resizeTo(be16(init, 0), be16(init, 2));
    }
    function request(incremental) {
      send([3, incremental ? 1 : 0, 0, 0, 0, 0, (fbW >> 8) & 255, fbW & 255, (fbH >> 8) & 255, fbH & 255]);
    }
    async function rawRect(x, y, w, h) {
      checkRect(x, y, w, h, "מלבן Raw");
      var data = await stream.read(w * h * 4), img = g.createImageData(w, h), px = img.data;   /* B,G,R,X */
      for (var i = 0, j = 0; i < data.length; i += 4, j += 4) { px[j] = data[i + 2]; px[j + 1] = data[i + 1]; px[j + 2] = data[i]; px[j + 3] = 255; }
      g.putImageData(img, x, y);
    }
    async function copyRect(x, y, w, h) {
      checkRect(x, y, w, h, "מלבן CopyRect");
      var s = await stream.read(4), sx = be16(s, 0), sy = be16(s, 2);
      checkRect(sx, sy, w, h, "מקור CopyRect");
      g.drawImage(canvas, sx, sy, w, h, x, y, w, h);
    }
    async function update() {
      var rects = be16(await stream.read(3), 1);
      for (var i = 0; i < rects; i++) {
        var r = await stream.read(12), x = be16(r, 0), y = be16(r, 2), w = be16(r, 4), h = be16(r, 6), enc = be32(r, 8) | 0;
        if (enc === 0) await rawRect(x, y, w, h);
        else if (enc === 1) await copyRect(x, y, w, h);
        else if (enc === -223) { resizeTo(w, h); say({ s: "resize", w: w, h: h }); }
        else throw new Error("קידוד לא נתמך: " + enc);
      }
      say({ s: "frame" });
      request(true);
    }
    async function pump() {
      await handshake();
      ready = true;
      send([0, 0, 0, 0, 32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0]);   /* 32bpp little-endian B,G,R,X */
      var encs = [1, 0, -223], msg = [2, 0, 0, encs.length];
      encs.forEach(function (e) { msg.push((e >>> 24) & 255, (e >>> 16) & 255, (e >>> 8) & 255, e & 255); });
      send(msg);
      say({ s: "ready", w: fbW, h: fbH });
      request(false);
      while (!stream.closed) {
        var head = await stream.read(1);
        if (!head) break;
        if (head[0] === 0) await update();
        else if (head[0] === 2) { /* Bell */ }
        else if (head[0] === 3) { var h = await stream.read(7), len = be32(h, 3); if (len > MAX_CUT_TEXT) throw new Error("ServerCutText ארוך מדי"); if (len) await stream.read(len); }
        else break;
      }
    }
    sock.onmessage = function (ev) { stream.push(ev.data); };
    sock.onopen = function () {
      pump().catch(function (error) {
        if (done) return;
        failure = "שגיאה: " + error.message; sock.close();
      });
    };
    sock.onclose = function (ev) {
      done = true; ready = false; stream.fail(null);
      say({ s: "closed", code: ev.code, reason: failure || ev.reason || "" });
    };
    sock.onerror = function () { /* ה-onclose שאחריו נושא את הקוד והסיבה */ };
    say({ s: "connecting" });

    return {
      /* x, y בפיקסלים של המסך המרוחק; mask: 1 = כפתור שמאלי. לפני ServerInit נזרק, כמו ב-monitor.js. */
      pointer: function (x, y, mask) {
        if (!ready) return;
        x = Math.max(0, Math.min(fbW - 1, Math.round(x))); y = Math.max(0, Math.min(fbH - 1, Math.round(y)));
        send([5, mask & 255, (x >> 8) & 255, x & 255, (y >> 8) & 255, y & 255]);
      },
      size: function () { return { w: fbW, h: fbH }; },
      close: function () { done = true; try { sock.close(); } catch (e) { /* כבר סגור */ } }
    };
  }
  window.RemoteMonitor = { open: open };
})();
