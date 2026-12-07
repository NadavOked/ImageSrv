/* #3066: מצב שלט -- לקוח RFB קומפקטי למוניטור בטלפון (מוקאף 01/12, מאושר).

   אותו פרוטוקול ואותן תקרות של `monitor.js` (הלקוח של הקונסולה, #690, #1129): הליבה שלהם משותפת, `rfb-core.js` (#4619,
   נטענת לפני הקובץ הזה): הקורא הסדרתי, לחיצת היד, פענוח העדכון והתקרות. כאן נשאר מה שמיוחד לשלט: חיבור, ציור ל-canvas,
   ושליחת עכבר, בלי מקלדת ובלי כוח.
   הוא אינו מחליט מי רשאי: צפייה בלבד נאכפת בגשר בשרת (`POST …/input`), והעכבר שנשלח לפני ההדלקה נזרק שם. */
(function () {
  "use strict";
  const { ByteStream, handshake, setupMessages, updateRequest, checkScreen, readUpdate, skipCutText } = RfbCore;

  /* o = {url, canvas, onstate(state)}; state: {s:"connecting"} | {s:"ready", w, h} | {s:"resize", w, h} | {s:"frame"} | {s:"closed", code, reason} */
  function open(o) {
    var canvas = o.canvas, g = canvas.getContext("2d", { alpha: false });
    var stream = new ByteStream(), fbW = 0, fbH = 0, ready = false, done = false, failure = "";
    var sock = new WebSocket(o.url);
    sock.binaryType = "arraybuffer";
    function send(bytes) { if (sock.readyState === 1) sock.send(new Uint8Array(bytes)); }
    function say(st) { try { o.onstate(st); } catch (e) { /* הדף לא מפיל את הזרם */ } }

    function resizeTo(w, h) {
      checkScreen(w, h);
      fbW = w; fbH = h; canvas.width = w; canvas.height = h; g.fillStyle = "#000"; g.fillRect(0, 0, w, h);
    }
    function request(incremental) { send(updateRequest(incremental, fbW, fbH)); }
    var io = { canvas: canvas, g: g, size: function () { return [fbW, fbH]; },
               resize: function (w, h) { resizeTo(w, h); say({ s: "resize", w: w, h: h }); } };
    async function update() {
      await readUpdate(stream, io);
      say({ s: "frame" });
      request(true);
    }
    async function pump() {
      var size = await handshake(stream, send);
      resizeTo(size.w, size.h);
      ready = true;
      var setup = setupMessages();
      send(setup.pixelFormat);
      send(setup.encodings);
      say({ s: "ready", w: fbW, h: fbH });
      request(false);
      while (!stream.closed) {
        var head = await stream.read(1);
        if (!head) break;
        if (head[0] === 0) await update();
        else if (head[0] === 2) { /* Bell */ }
        else if (head[0] === 3) await skipCutText(stream);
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
