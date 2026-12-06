/* ImageSrv — ליבת לקוח ה-RFB המשותפת (#4619), vanilla JS, בלי ספרייה חיצונית.

   שני דפים מדברים RFB 3.8 מול הגשר בשרת: `monitor.js` (מוניטור הקונסולה, #690) ו-`remote-monitor.js` (מצב שלט,
   #3066). עד כאן לכל אחד היה העתק משלו של אותו פרוטוקול, והעתקים כאלה נסחפים. הקובץ הזה הוא מה שהם **חולקים**:
   הקורא הסדרתי (ByteStream), לחיצת היד, ההודעות שהלקוח שולח כשהוא מוכן, פענוח עדכון המסך, והתקרות (#1129).
   כל דף נשאר עם מה שמיוחד לו: מקלדת, כוח וניסיון חוזר ב-`monitor.js`; מצב וחיבור קומפקטי בשלט.

   החוזה מול השרת לא השתנה (RFB 3.8, סוג אבטחה None, קידודי Raw + CopyRect + DesktopSize בלבד), והתקרות אותן תקרות.
   נטען לפני הדף שמשתמש בו, באותו `?v=`. מפרסם `RfbCore` גלובלי אחד. */
"use strict";
(function () {
  /* ‏#1129 (R48): תקרות לפרסור RFB — תחנה עוינת (או מוניטור שהשתבש) לא מפילה את הטאב.
     חריגה = שגיאה בשם, הלולאה נעצרת וה-WS נסגר. */
  const MAX_RECT_BYTES = 32 * 1024 * 1024;        // w*h*4 של מלבן/מסך
  const MAX_CUT_TEXT = 64 * 1024;                 // ServerCutText, ותיאור/שם
  const MAX_STREAM_BYTES = 64 * 1024 * 1024;      // חוצץ הקלט של ByteStream

  const be16 = (a, i) => (a[i] << 8) | a[i + 1];
  const be32 = (a, i) => (a[i] * 0x1000000) + (a[i + 1] << 16) + (a[i + 2] << 8) + a[i + 3];

  /* --- קורא בייטים סדרתי מעל ה-WebSocket -----------------------------------
     הפרוטוקול נכתב כקוד רציף עם await; onmessage מצרף לחוצץ ומעיר קריאה
     שממתינה. מסגרות WebSocket מתפצלות, ולכן חייבים צבירה ולא message=הודעה. */
  class ByteStream {
    constructor() {
      this.chunks = [];
      this.length = 0;
      this._want = 0;
      this._resolve = null;
      this._reject = null;
      this.closed = false;
      this.error = null;
    }
    push(buf) {
      if (this.closed) return;
      if (this.length + buf.byteLength > MAX_STREAM_BYTES) {
        this.fail(new Error("חוצץ הקלט עבר " + (MAX_STREAM_BYTES >> 20) + "MB — המוניטור שולח מהר ממה שהדפדפן מצייר"));
        return;
      }
      this.chunks.push(new Uint8Array(buf));
      this.length += buf.byteLength;
      if (this._resolve && this.length >= this._want) {
        const r = this._resolve; this._resolve = null; this._reject = null; r(this._take(this._want));
      }
    }
    /* סגירה. עם error — הקורא הממתין (וכל קריאה הבאה) נכשל בשם; בלעדיו — null. */
    fail(error) {
      this.closed = true;
      if (error) this.error = error;
      const resolve = this._resolve, reject = this._reject;
      this._resolve = null; this._reject = null;
      if (error && reject) reject(error);
      else if (resolve) resolve(null);
    }
    _take(n) {
      const out = new Uint8Array(n);
      let off = 0;
      while (off < n) {
        const head = this.chunks[0];
        const need = n - off;
        if (head.length <= need) {
          out.set(head, off); off += head.length;
          this.chunks.shift();
        } else {
          out.set(head.subarray(0, need), off);
          this.chunks[0] = head.subarray(need); off += need;
        }
      }
      this.length -= n;
      return out;
    }
    read(n) {
      if (this.error) return Promise.reject(this.error);
      if (this.closed) return Promise.resolve(null);
      if (this.length >= n) return Promise.resolve(this._take(n));
      this._want = n;
      return new Promise((resolve, reject) => { this._resolve = resolve; this._reject = reject; });
    }
  }

  /* --- לחיצת יד RFB 3.8 (None auth). מחזירה את גודל המסך מ-ServerInit; הלקוח מצייר אותו. ---- */
  async function handshake(stream, send) {
    const version = await stream.read(12);
    if (!version) throw new Error("החיבור נסגר לפני לחיצת היד");
    send(new TextEncoder().encode("RFB 003.008\n"));

    const nTypes = (await stream.read(1))[0];
    if (nTypes === 0) {
      const len = be32(await stream.read(4), 0);
      if (len > MAX_CUT_TEXT) throw new Error("השרת דחה (סיבה ארוכה מדי: " + len + " בייט)");
      const reason = new TextDecoder().decode(await stream.read(len));
      throw new Error("השרת דחה: " + reason);
    }
    const types = await stream.read(nTypes);
    if (!Array.from(types).includes(1))
      throw new Error("השרת דורש אימות שאינו נתמך");
    send([1]);                                   // None
    const result = be32(await stream.read(4), 0);
    if (result !== 0) throw new Error("אימות ה-RFB נכשל");

    send([1]);                                   // ClientInit: shared
    const init = await stream.read(24);
    const nameLen = be32(init, 20);
    if (nameLen > MAX_CUT_TEXT) throw new Error("שם המסך ארוך מדי: " + nameLen + " בייט");
    if (nameLen) await stream.read(nameLen);
    return { w: be16(init, 0), h: be16(init, 2) };
  }

  /* מה שהלקוח שולח אחרי לחיצת היד: פורמט פיקסל שאנחנו קובעים (32bpp, little-endian, true-colour, B,G,R,X),
     הקידודים (CopyRect, Raw, DesktopSize), ובקשת עדכון. */
  function setupMessages() {
    const encs = [1, 0, -223];
    const encodings = [2, 0, (encs.length >> 8) & 255, encs.length & 255];
    for (const e of encs) encodings.push((e >>> 24) & 255, (e >>> 16) & 255, (e >>> 8) & 255, e & 255);
    return {
      pixelFormat: [0, 0, 0, 0, 32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0],
      encodings,
    };
  }

  function updateRequest(incremental, w, h) {
    return [3, incremental ? 1 : 0, 0, 0, 0, 0, (w >> 8) & 255, w & 255, (h >> 8) & 255, h & 255];
  }

  /* גודל מסך סביר — אחרת שגיאה בשם (לא הקצאה של GB). */
  function checkScreen(w, h) {
    if (w * h * 4 > MAX_RECT_BYTES) throw new Error(`גודל מסך לא סביר: ${w}×${h}`);
  }

  /* מלבן בתוך המסך ובגודל סביר — אחרת שגיאה בשם (לא הקצאה של GB). */
  function checkRect(x, y, w, h, what, fbW, fbH) {
    if (w * h * 4 > MAX_RECT_BYTES) throw new Error(`${what} גדול מדי: ${w}×${h}`);
    if (x + w > fbW || y + h > fbH) throw new Error(`${what} מחוץ למסך: ${x},${y} ${w}×${h} במסך ${fbW}×${fbH}`);
  }

  /* עדכון מסך אחד (אחרי הבייט 0). io = {canvas, g, size() -> [w, h], resize(w, h)}: הגודל והשינוי שלו נשארים אצל
     הדף, כי הוא מציג אותם ובודק אותם. בקשת העדכון הבא אינה כאן — היא אחרי העדכון, והדף שולח אותה. */
  async function readUpdate(stream, io) {
    const h = await stream.read(3);              // padding(1) + n-rects(2)
    const rects = be16(h, 1);
    for (let i = 0; i < rects; i++) {
      const r = await stream.read(12);
      const x = be16(r, 0), y = be16(r, 2), w = be16(r, 4), hgt = be16(r, 6);
      const enc = be32(r, 8) | 0;
      const [fbW, fbH] = io.size();
      if (enc === 0) {
        checkRect(x, y, w, hgt, "מלבן Raw", fbW, fbH);
        const data = await stream.read(w * hgt * 4);   // B,G,R,X
        const img = io.g.createImageData(w, hgt);
        const px = img.data;
        for (let p = 0, q = 0; p < data.length; p += 4, q += 4) {
          px[q] = data[p + 2]; px[q + 1] = data[p + 1]; px[q + 2] = data[p]; px[q + 3] = 255;
        }
        io.g.putImageData(img, x, y);
      } else if (enc === 1) {
        checkRect(x, y, w, hgt, "מלבן CopyRect", fbW, fbH);
        const s = await stream.read(4);
        const sx = be16(s, 0), sy = be16(s, 2);
        checkRect(sx, sy, w, hgt, "מקור CopyRect", fbW, fbH);
        io.g.drawImage(io.canvas, sx, sy, w, hgt, x, y, w, hgt);
      } else if (enc === -223) {
        io.resize(w, hgt);
      } else {
        throw new Error("קידוד לא נתמך: " + enc);
      }
    }
  }

  /* ServerCutText: הלקוח לא משתמש בו, רק מדלג — בתקרה. */
  async function skipCutText(stream) {
    const h = await stream.read(7);              // padding(3) + length(4)
    const len = be32(h, 3);
    if (len > MAX_CUT_TEXT) throw new Error("ServerCutText ארוך מדי: " + len + " בייט");
    if (len) await stream.read(len);
  }

  globalThis.RfbCore = {
    MAX_RECT_BYTES, MAX_CUT_TEXT, MAX_STREAM_BYTES, be16, be32, ByteStream,
    handshake, setupMessages, updateRequest, checkScreen, checkRect, readUpdate, skipCutText,
  };
})();
