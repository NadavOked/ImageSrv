# ImageSrv — ממשקי הנתונים: אימג'ים, הזרם ואחסון

> חלק מ-[`interfaces.md`](interfaces.md) (התוכן והמספור הם של המסמך המפוצל, #2579). מספרי הסעיפים לא השתנו, וכל הפניה ל-"סעיף N" ול-"§N" נשארת נכונה.


## 1. מניפסט אימג'

נוצר בקליטה, נקרא בשחזור. נשמר לצד קובץ האימג' באותה תיקייה.

```json
{
  "schema": 1,
  "image_format": 2,
  "id": "img_7f3a91",
  "name": "Office 2024 — סטנדרט",
  "description": "האימג' הנפוץ ביותר. 14 כיתות.",
  "folder": "אופיס",
  "created": "2026-08-22T09:14:00+03:00",
  "created_by": "nadav",
  "machine_mac": null,

  "family": 256,
  "os": "windows",
  "boot_ca": ["Microsoft Corporation UEFI CA 2011", "Microsoft UEFI CA 2023"],
  "boot_ca_error": null,
  "source_disk_bytes": 256060514304,
  "min_target_bytes": 256060514304,
  "target_floor_bytes": null,

  "scheme": "gpt",
  "sector_size": 512,
  "disk_guid": "0E239172-A515-D8B4-92A1-AD790E239172",
  "partitions": [
    {
      "index": 1,
      "type_guid": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B",
      "unique_guid": "6C2E9F71-1A3B-4F0A-9C1D-2E7B85A0C3D4",
      "attrs": "0000000000000000",
      "role": "esp",
      "fs": "vfat",
      "start_sector": 2048,
      "size_bytes": 104857600,
      "used_bytes": 31457280,
      "file": "p1.esp.pcl.zst",
      "sha256": "...",
      "index_xxh64": "5b1d0e9c3a7f2468",
      "expandable": false
    },
    {
      "index": 3,
      "type_guid": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7",
      "role": "windows",
      "fs": "ntfs",
      "start_sector": 1085440,
      "size_bytes": 254803968000,
      "used_bytes": 84509376512,
      "file": "p3.win.pcl.zst",
      "sha256": "...",
      "index_xxh64": "0d4c3b2a19e8f7a6",
      "expandable": true
    }
  ],

  "total_compressed_bytes": 57982058496,
  "partclone_version": "0.3.x",
  "compression": "zstd-3"
}
```

### כללים

- **`image_format`** (‏#2533, ‏#2528 — הכרעות נדב 12/11) — `2` = **אימג' חתיכות**: כל קובץ מחיצה הוא שרשור של פריימי zstd עצמאיים (סעיף 7, "אימג' חתיכות"). **מניפסט בלי השדה, או עם ערך שאינו המספר `2`, הוא "פורמט ישן"** (זרם zstd אחד למחיצה): אין תאימות לאחור ואין המרה. אימג' כזה נשאר בספרייה עם התווית **"פורמט ישן — יש לקלוט מחדש"**, אינו מוצע למכונות (`allowed_images`), וכל פתיחת הפצה שלו **מסורבת בשמה** — "האימג' בפורמט ישן — יש לקלוט אותו מחדש" — בשער האחד של פתיחת שחזור (`restore_refusal`, ‏`server/library/images.py`): סבב חדר שיכפול, סבב כיתה, סבב מהתחנה, משיכת יוניקאסט והפצה ישירה. לעולם לא סבב שנפתח ונכשל אחר כך. `schema` נשאר `1`.
- **`index_xxh64`** (‏#2533, בכל מחיצה שיש לה קובץ) — ה-XXH64 (זרע 0, 16 ספרות hex קטנות) של **קובץ האינדקס** של המחיצה כפי שהסוכן שקלט בנה אותו (`chunkcut`, סעיף 7). האינדקס עצמו **אינו עולה לשרת**: השרת גוזר אותו מקובץ המחיצה שבספרייה (`server/library/chunkformat.py`), ורק אם ה-XXH64 של מה שנגזר שווה לערך הזה הוא נכתב ליד הקובץ (`<file>.idx`) ושדות ה-`readback_*` נרשמים. שתי גזירות שנכתבו בנפרד — של הסוכן מהבייטים שקרא, של השרת מהפריימים ומהפריסה שלהם — ונפגשות רק אם כל היסט, כל אורך וכל hash זהים.
- **`index_chain`** (#4282, #5006; **רק** באימג' חי `live_…`, ורק כשהשרת במצב הקטעים) — ה-`chain_k` האחרון (64 ספרות hex קטנות) של אינדקס
  שגדל בקטעים (`PUT /api/v1/direct/<task_id>/segments/<n>/<seq>`, סעיף "הפצה ישירה"), **במקום** `index_xxh64` באותה מחיצה: עוגן אחד,
  שניהם = מניפסט מסורב. אימג' מהספרייה חייב `index_xxh64`. השרת מחשב את השרשרת בעצמו מהקטעים שקיבל ומסרב כשחסר או שונה (אין downgrade);
  אחרי הסגירה הוא רושם במניפסט שהוא מגיש גם `index_xxh64` שגזר, לשכנים, ל-`apply` ולמגירה שחזרה. מקלט שקלט את הזרם משווה את השרשרת שחישב
  בעצמו; אי-התאמה = כל המגירות נכשלות בשמן (גילוי בדיעבד, לא מניעה: מה שמונע בזמן הכתיבה הוא ה-TLS וזהות הערוץ, תנאי 1).
- **`chunk_b3`** (#3332, **חובה** לכל מחיצה שמשודרת במנוע החתיכות, הכרעת נדב 15/11) — ה-BLAKE3 (64 ספרות hex קטנות) של **רשימת ה-BLAKE3** של המחיצה: 32 בתים לכל חתיכה של האינדקס, לפי הסדר — ה-BLAKE3 של התוכן הפרוס של החתיכה (אותם בייטים שה-XXH64 שבאינדקס מגבב). XXH64 אינו קריפטוגרפי, ואפשר לבנות חתיכה עם תוכן אחר ואותו XXH64; BLAKE3 לא. **אימג' בספרייה:** השרת גוזר את הרשימה באותה פריסה שבה הוא גוזר את האינדקס (`readbackhash.B3Lister` → `chunkcast b3list`, הכלי שהשרת משדר בו), קודם הקובץ `<file>.b3` (אטומית) ואחר כך השדה (`ImageLibrary.record_index`); **קליטה (#3502):** האינדקס והרשימה נגזרים באימות הקליטה, אחרי הקריאה החוזרת של ה-sha256 ו**לפני** שהתיקייה עוברת לספרייה (`capture._index_at_ingest`, `ImageLibrary.record_index_staged`; יומן `capture_index_derived`); גזירה שלא הצליחה אינה נכתבת, האימג' נכנס כמו קודם, והמעבר ברקע קובע את `index_error`. אימג' בלי רשימה (שנקלט קודם) נגזר שוב ברקע, מיד בעליית השרת; שורת הבריאות `image_index` ו-`python3 -m server.library.indexwait` (סוף `tools/server-upgrade.sh`) אומרים כמה מחכים ובערך כמה זמן. **גל אינו יוצא בלי רשימה:** `indexprep.missing` מונה מחיצה בלי `<file>.b3` שלם כמחיצה שעוד לא מוכנה, והגל ממתין לגזירה כמו לאינדקס (#3137); אין בשרת `chunkcast` עם `b3list`, או שהרשימה לא נוצרה — הגל נכשל בשמו ("אין בשרת chunkcast שמייצר רשימות BLAKE3", "pN: רשימת ה-BLAKE3 לא נוצרה — …"). **הפצה ישירה (`live_…`):** `chunkcut` כותב את הרשימה ליד האינדקס (`<index>.b3`), המקור מעלה אותה (`PUT /api/v1/direct/<task_id>/b3/<n>`, אחרי האינדקס) ונוקב בה במניפסט החי (`capture_index_json`), ו-`seal` מסרב למניפסט שאין לו רשימה שהועלתה, או שה-`chunk_b3` שלו אינו ה-BLAKE3 שלה. `GET /api/v1/images/<id>/b3/<n>` מגיש את הרשימה (404 = אין). **הסוכן** (`agent/lib/restore/chunkb3.sh`) מוריד אותה ומעביר `--b3-file <p<N>.b3> --b3-file-hash <chunk_b3>` לכל `chunkcast` שכותב (recv, apply, מילוי משכנים, מגירה שחזרה, P2P). chunkcast מאמין לרשימה רק אם ה-BLAKE3 שלה הוא `chunk_b3` והאורך שלה 32×n, וכותב חתיכה רק אם ה-BLAKE3 שלה הוא של הרשימה; אחרת היא אינה נכתבת ונשארת חסרה (כמו XXH64 שגוי). **מניפסט בלי השדה, שדה שאינו BLAKE3, או רשימה שלא הגיעה שלמה — המגירות נכשלות בשמן**, לעולם לא XXH64 לבדו במקומה. `schema` נשאר 1.
- **`index_error`** (‏#2533, השרת כותב; במחיצה) — הגזירה של האינדקס **רצה**, ומצאה אחד משניים: הקובץ אינו אימג' חתיכות שלם (‏`zstd` סירב לו, כותרת partclone או ה-CRC של המפה אינם תקינים, הזרם נגמר לא במקום, פריים שאינו חתיכה אחת, בייט שאינו שייך לפריים), או שהאינדקס שנגזר **אינו** זה שהקליטה חתמה עליו. ראיה חיובית שהקובץ אינו מה שנחתך: האימג' אינו מופץ ("מחיצה N: קובץ המחיצה פגום או אינו תואם למניפסט — יש לקלוט את האימג' מחדש"), ואינו נגזר שוב בכל מעבר. **גזירה שלא רצה אינה `index_error`** — `zstd` אינו מותקן, נהרג על קריאה תקועה, או שהשרת פינה את הדרך לסבב: "לא הצלחנו לבדוק" אינו "בדקנו והקובץ פגום" (עיקרון 5). אז אין אינדקס, האימג' מופץ בצינור של היום (שנשען על ה-`sha256`), הקריאה החוזרת אומרת "לא אומת", והמעבר הבא מנסה שוב.
- **`lvm` — דיסק לינוקס ש-xfs/ext4/btrfs שלו יושבים ב-LVM** (‏#3627; Rocky/Alma/RHEL). מחיצת ה-PV היא שורה רגילה ב-`partitions` (‏`fs: "LVM2_member"`, ‏`role: "data"`), אבל **הזרם שלה הוא ראש ה-PV בלבד** — הבייטים `[0, pe_start)` (תווית LVM ומטא-דאטה), גולמי (`partclone.dd`), ונכתבים בשחזור בייט-בייט, כך ששם ה-VG, ה-UUID של ה-VG וה-PV והמטא-דאטה חוזרים בדיוק. **כל LV הוא זרם נוסף**, שורה ב-`partitions` עם **אינדקס וירטואלי 129..255** (‏GPT נגמר ב-128), עם `file`, ‏`sha256`, ‏`index_xxh64`, ‏`used_bytes` ו-`fs` משלו (מערכת הקבצים של ה-LV; ‏`swap` נרשם ולא נקרא, כמו כל swap) — ולכן כל צרכן של זרם (חתיכות, קריאה חוזרת, אימות) רואה אותו בלי שינוי. `start_sector` של שורה וירטואלית הוא **יחסי למחיצת ה-PV** ואינו מקום על הדיסק, ו-`size_bytes` הוא גודל ה-LV; היא אינה נספרת בגיאומטריה של הדיסק (התאמה, חפיפה, הרחבה). מה שהופך שורה כזו לכרך הוא `lvm`:

  ```json
  "lvm": {"version": 1,
    "pvs": [{"pv_index": 3, "vg": "rl", "vg_uuid": "…", "pv_uuid": "…", "pe_start_sectors": 2048, "extent_sectors": 8192}],
    "volumes": [{"index": 129, "pv_index": 3, "vg": "rl", "lv": "root", "lv_uuid": "…", "size_sectors": 34414592,
                 "segments": [[0, 34414592, 4196352]]}]}
  ```

  ‏`segments` = `[lv_off, len, pv_off]` בסקטורים, **יחסית לתחילת מחיצת ה-PV** (ולכן אינן תלויות במקום שבו המחיצה נוחתת ביעד); רציפות מ-0, וסכומן הוא `size_sectors`. בשחזור הצומת נבנה מהן כ-`dm linear` בשם ייחודי לכל מגירה (`isv-t-<disk>-<index>`), **בלי להפעיל VG בשמו האמיתי** — מחשב שיכפול כותב כמה דיסקים עם VG באותו שם ובאותו UUID. השרת פוסל מניפסט שבו אינדקס מעל 128 בלי `lvm`, כרך בלי שורה (או להפך), `pv_index` שאינו `LVM2_member`, מקטע שיוצא מהמחיצה, חור בין מקטעים או גודל שאינו מסכים עם השורה (‏`server/library/lvm_manifest.py`). הסוכן מסרב בשמו, לפני הבייט הראשון, ל-thin, raid, mirror, snapshot, cache, VG על יותר מדיסק אחד ו-`pv_mda_count` שאינו 1 (‏`agent/lib/lvm/lvmgate.sh`). **שום מחיצה אינה מסומנת `expandable` בדיסק LVM בקליטה**, אבל בשחזור לדיסק גדול (#5127) המחיצה שנמתחת היא מחיצת ה-PV (האחרונה על הדיסק; לא `/boot`), ואחרי הזרם `pvresize` ו-`lvextend -l +100%FREE` מגדילים את הכרך בשם `root` (בלעדיו: הכרך היחיד שאינו swap; אחרת אין ניחוש והגדלה נדחית באזהרה) ומערכת הקבצים שבו. כלל המינימום הפנוי שופט את הכרך הזה (`minfree._lvm_system`, התאום `lvm_root` ב-`diskfit.sh`), ורצפת הדיסק נגזרת ממחיצות ה-GPT בלבד.
- **`fs: "BitLocker"`** (‏#1840, הכרעת נדב 07/11, אחרי FOG, ‏Clonezilla, ‏Ghost ו-MDT) — כרך BitLocker (‏`-FVE-FS-` בסקטור הראשון, או `TYPE="BitLocker"` מ-blkid) **נקלט סקטור-אחר-סקטור**: ‏`partclone.dd`, אותו מסלול כמו כל מחיצה בלי מערכת קבצים מוכרת (`unknown`), ואותו `sha256` שנבדק בשחזור. לפני #1840 הוא סורב (#671, ‏#1806). ‏`fs` נרשם `"BitLocker"` גם כש-blkid של busybox אומר `unknown` — זה מה שהשחזור, ה-postdeploy והקונסולה קוראים. הכרך **לעולם אינו מכווץ** (הכיווץ פועל על NTFS בלבד), **לעולם אינו `expandable`** (`_mark_expandable` מדלג עליו), **לעולם אינו מעוגן** (`used_bytes: null` — לא נמדד) ותפקידו `data` (`_system_role`: לא NTFS). לכן יעד קטן מהפריסה נדחה בבדיקה 2.7 לפני הכתיבה, וההודעה מוסיפה "מחיצה N מוצפנת ב-BitLocker ומועתקת כמו שהיא, בלי כיווץ: נדרש דיסק בגודל המקור או גדול ממנו" (‏`fit_bitlocker_hint`, ‏diskfit.sh). המפתח נשאר ב-TPM של המקור, ובמחשב אחר העותק יבקש מפתח שחזור — **וזה גלוי למפעיל**: בקליטה, לפני הבייט הראשון, שדה `error` של היעד נושא "מחיצה N: מוצפן ב-BitLocker: יועתק כמו שהוא, בלי כיווץ; במחשב אחר יידרש מפתח שחזור" (כתום עד ה"הושלם", כמו `src_unhib`; גם במעבר השני של הפצה ישירה); בקונסולה — תג "BitLocker" ושורה כתומה בבחירת האימג' לסבב (‏`bitlocker` ב-`GET /api/console/images`, להלן); ובשחזור — ה"הושלם" כתום עם "מחיצה N — מוצפן ב-BitLocker: הועתק כמו שהוא, בלי כיווץ; במחשב אחר יידרש מפתח שחזור". שם המחשב והדרייברים **אינם נוגעים בכרך**: ‏`write_hostname` מחזיר `code: "bitlocker"` ("דולג בגלל ההצפנה"), ו-`drivers` הוא `{"state":"skipped","reason":"bitlocker"}`. רשומת `Boot####` (‏#433) כן נכתבת — היא על ה-ESP. ‏`schema` נשאר 1.
- **`src_unhib`** (#2213, optional, image-level) — `"unhibernated"` or
  `"unhibernated_logfile"`: capture dropped Windows Fast Startup on a RAM
  copy-on-write view and verified it clean before reading that view. The
  latter records that clearing `$LogFile` was needed. The source was never
  written. Applies to agent capture and direct-send manifests;
  absence means no drop was recorded, not a claim about older images.
  The capture/direct-send task also carries the existing local-clone Hebrew
  warning in its target `error` field even on success (orange completion).
  Capture reports this warning before uploading the manifest, since accepting
  the manifest can close the task before its next periodic report.
  **Security / monitoring agents in the image (#2558, mockup 20 of 01/12).** The same field carries, once, one sentence
  from `agent/lib/capture/secagents.sh` (read-only `ntfsls`; never blocks, never changes the disk):
  `<head>: <name> (<path>); <name> (<path>). אחרי שיכפול, כל המחשבים יציגו אותה זהות מול שרת הניהול של הסוכן. לא שונה דבר בדיסק.`
  with `<head>` = `נמצאו N סוכנים שנרשמו באימג' עם זהות מכונה` or `נמצא סוכן אחד שנרשם באימג' עם זהות מכונה`; each `<path>` starts with
  `/` (it may hold parentheses, e.g. `/Program Files (x86)/Tanium`), and no entry holds `; `. **No new field:** the console
  (`server/static/capture_detail.js`, `capAgentsParse`) and the native done card (`native-gui/src/agentsnote.c`,
  `agents_note_parse`) read this one grammar and draw the table (סוכן / נמצא ב) inside the orange box, with the fixed "מה עושים"
  paragraph; the rest of the error stays its own note. `test_capture_agents_2558.py` runs the real script against the sentence
  the two readers' tests use. A partition that could not be checked is a different sentence ("לא הצלחנו לבדוק סוכנים במחיצה N.")
  and is never a table, never "clean".
- **`ntfs_inconsistent`** (#2972, optional, **per partition**, `true` only) —
  `ntfsresize --info` found this NTFS inconsistent ("NTFS is inconsistent",
  typically a Windows that was not shut down cleanly), so the partition was
  **not shrunk** and was read at its full size (`partclone.ntfs -I`, #643)
  instead of refusing the capture (Nadav 12/11: "like Clonezilla"). Windows
  runs chkdsk on the first boot of a restored copy. Not a refusal anywhere:
  restore, rounds and direct send treat the image as any other. Absent = not
  observed (older images, or a consistent volume) — never a claim that the
  source was clean. Any other `--info` failure (dirty flag, bad sectors, a
  check that did not run) still refuses by name (principle 5). The target's
  `error` field carries "מחיצה N: NTFS לא נסגר כראוי (לא עקבי) — לא כווץ;
  Windows יריץ chkdsk באתחול הראשון" on success (orange completion, delivered
  before the manifest like `src_unhib`), and the server journals
  `ntfs_not_shrunk` (warn) when the image enters the library or a direct
  send's manifest is stored. `schema` stays 1.
- **`unread_ranges`** (#2527, optional, **per partition**) — the **map of what was not read**: an image captured from a dying disk may enter
  the library with holes (Nadav 02/12: "like Clonezilla, FOG"). `[[start, length, errno], ...]`, all whole numbers, bytes from the start of the
  partition (the same three columns as a line of rescuecat's `rescue.map`, `agent/rescuecat.c`). Those bytes are **zeros in the stream**. Rules
  (`server/library/images.py:unread_ranges_problem`, enforced at the capture PUT **and** by every library scan): non-empty (**absent = nothing
  unread or not observed, never `[]`** -- two spellings of "whole" would be two spellings of "unknown"), `start` and `length` multiples of 512,
  `length` > 0, `errno` 1-4095, sorted, **separate** (touching ranges are merged by the writer), inside `size_bytes`, only on a partition that
  carries a stream file, at most `MAX_UNREAD_RANGES` = 20000 per partition. **Over the cap the capture is refused by name -- a truncated map would
  be a partial image whose holes are not all visible** (principle 4). A malformed map makes the manifest invalid; it does not make the image whole.
- **`partial`** (#2527, optional, top level, `true` only) — **derived, never believed**: the server writes `true` when any partition has
  `unread_ranges` (`server/library/capture.py`, like `min_target_bytes`), so manifest.json says it to whoever opens the file. A `partial` that
  disagrees with the maps (`true` with no map, `false` with a map, not a boolean) refuses the manifest. Absent = whole, or an image from before
  #2527 -- not a claim that the disk was read in full. **Principle 6 is unchanged:** every `sha256` is still checked on receipt and read back
  from the server's disk before the image enters; it vouches for the stream that was written, **not** that the stream is the whole disk -- the
  map says what it is not. The server journals `capture_partial` (warn, "אימג' חלקי: טווחים שלא נקראו מהדיסק נכתבו כאפסים (מחיצה N: X טווחים,
  Y בייט)") when the image enters the library. **Who writes it (#2527, decision of 16/12):** the build machine's capture, after a failure to
  read. When `partclone -c` fails on a partition (stage `pcl`), the operator is asked on the existing `badsect` dialog ("continue" / "stop"; a
  minute, then it goes on by itself, as the local clone does) and "continue" reads that partition again with `rescuecat read` and uploads it again
  over the same file. The stream is the whole partition, **raw** (`chunkcut --raw`, as `partclone.dd`), so the row says so: `fs` is `"unknown"`
  (every consumer that chooses a tool by `fs` then picks `partclone.dd`), `raw_why` is `"rescue"`, `rescued_fs` is the filesystem it had,
  `used_bytes` is the partition's size, `expandable` is `false`, and `unread_ranges` is rescuecat's map (absent when the second read found
  nothing unread). The retry after the stream (`rescuecat retry`) is not done: it writes into targets, and a capture has none. The restore
  says "האימג' חלקי" in orange on the done, once (`restore_partial_note`). **Not wired:** a direct send (`CAPTURE_SINK=discard`), a shrunk
  partition (read from a RAM view) and an LVM volume are never offered the rescue; the dialog's own words are the local clone's; the drawer and
  the round window do not mention it; and a raw-restored NTFS has not been proved on a machine (no hostname/BCD/grow step is known to treat it
  as NTFS: `fs` is `unknown`).

- **`compression`** — הרמה ש-`zstd` באמת קיבלה בקליטה, נגזרת מ-`CAPTURE_LEVEL` של הסוכן ולא נכתבת בנפרד. **תיאור, לא הבטחה:** אימג'ים שנקלטו לפני #72 אומרים `zstd-9` ונקראים כרגיל — הפירוק אינו תלוי ברמה. ברירת המחדל היא `3` מאז #72, אחרי מדידה: רמה 9 עלתה פי 3.1 בזמן והחזירה 1.1% בגודל (‏~80MB על אימג' 7.3GB, כארבע שניות בשידור שאורך 5:54). מספר התהליכונים (`CAPTURE_THREADS`, ברירת מחדל `0` = כל הליבות מאז 16/10; עד אז `2`) **אינו** בשדה — הוא אינו משנה את הפורמט ולא את הפירוק — ולכן הוא נרשם ביומן הסוכן ליד ה-`stderr` של `zstd` עצמו.
- **`family`** — `256` או `500` בלבד. נגזר אוטומטית מגודל כונן המקור (מתחת ל-300GiB — `256`). **תווית תצוגה בלבד, לא מסנן** (‏#1863, הכרעת נדב 20/10): אף מסלול אינו מכריע לפיה אם אימג' מתאים לדיסק. ההכרעה היא הגודל האמיתי בלבד — `min_target_bytes` (הנגזר, ראו למטה) ועוד `min_free_gb` (‏#1354) מול הדיסק שנבחר — בקונסולה, במסך המשכפל, במחשב הבנייה וב-`allowed_images`. עד #1863 היא הייתה תקרה נוספת ב-`allowed_for_disks`, ומאז הכיווץ (#1171) היא הסתירה אימג' "500" שנכנס לדיסק 256 ממסך המשכפל בזמן שהקונסולה אישרה אותו.
- **`fix_linux_boot`** (‏#1682, הכרעת נדב 14/11 אפשרות ב', מוקאפ 01/12) — `true` רק כשהמפעיל הדליק את המתג "תקן אתחול לינוקס לכל סוגי הדיסקים" בכרטיס האימג' (‏`PUT /api/console/images/{id}`, גוף `{"fix_linux_boot": true|false}`; כל ערך שאינו בוליאני נדחה ב-400, והשדה החסר או כל ערך שמור שאינו `true` נקרא כבוי). **כבוי (ברירת מחדל):** ההתנהגות של היום — `drivers.linux.state = hostonly` נשאר אזהרה כתומה והדיסק לא משתנה. **דלוק:** הסוכן אמור לבנות מחדש את ה-initramfs ב-chroot של האימג' ולקבוע `rebuilt` רק אחרי קריאה חוזרת של ה-initrd. **צד הסוכן עוד לא נבנה** (`needs:metal`): המתג נשמר ומוצג, ואין עדיין קורא לו בסוכן. ‏`GET /images` מחזיר אותו כ-`fix_linux_boot` (בוליאני).
- **`min_target_bytes`** — כונן יעד קטן מזה נחסם. **הערך הוא סוף הפריסה, לא גודל דיסק המקור** (‏#82): המחיצה האחרונה שהמניפסט מצהיר עליה (`start_sector × sector_size + size_bytes`, המקסימום על פני כל המחיצות), ועוד **256KiB** לעותק הגיבוי של ה-GPT (33 סקטורים: 16,896 בייט בכונן 512, ‏135,168 ב-4Kn) — ולכל היותר `source_disk_bytes`, שהרי דיסק המקור החזיק את הפריסה הזו בפועל.
  - **למה זה חשוב:** דיסק של מכונה וירטואלית "‏256GB" הוא 256 **GiB**, שבעה אחוזים יותר מכונן פיזי "‏256GB" (256 מיליארד בייט). כשהדרישה הייתה גודל המקור, כל אימג' זהב שנבנה ב-VM נחסם על כל ברזל מאותה מחלקה, והשטח הלא מוקצה בזנב דיסק הבנייה נספר כאילו צריך להעתיק אותו.
  - **הרצפה של כל מחיצה היא הגודל שבו נקלטה, ולא כמה תפוס בה.** ‏`partclone` מסרב לשחזר מערכת קבצים לתוך מחיצה קטנה ממנה (`Target partition size is smaller than source`), ועם `-C` הוא כותב עד `No space left on device` ומשאיר superblock פגום. לכן החישוב **אינו נוגע ב-`used_bytes`** — וממילא אינו נשען על שדה שבכל מניפסט שנקלט לפני #84 הוא `0`. אימג' שהמחיצה שלו גדולה מכונן היעד נחסם, וזה נכון: אין לאן לכתוב אותו.
  - **הקורא גוזר, לא מאמין.** גם השרת (`server/library/images.py:required_bytes`) וגם בדיקה 2.7 בסוכן (`agent/lib/restore/diskfit.sh:required_bytes`) מחשבים את הערך מהגיאומטריה בכל קריאה, ולא קוראים את השדה. כך **מניפסט ישן מקבל את הדרישה הנכונה בלי migration ובלי שינוי בקובץ** — ‏`start_sector` ו-`size_bytes` קיימים ונכונים בכל מניפסט שנכתב אי פעם. מניפסט שחסרה בו הגיאומטריה ולו במחיצה אחת נופל אחורה ל-`min_target_bytes` המוצהר, שהוא השמרני מבין השניים; מניפסט שאין בו גם אותו **נחסם**, ולא מוצע (עיקרון 5). ‏`schema` נשאר `1`: סוכן ישן שממשיך לשלוח את גודל המקור תקף, והשרת מנרמל את הערך בקליטה לפני שהוא כותב את המניפסט לספרייה.
- **`target_floor_bytes`** — הכונן ה**קטן ביותר** שהאימג' הזה נבדק ונמצא נכנס אליו בזמן הקליטה, או `null` (‏#87). **תיעוד של בדיקה שנעשתה, לא דרישה נוספת:** ההחלטה בשחזור נשארת `min_target_bytes` הנגזר מהגיאומטריה (בדיקה 2.7), והשדה הזה אינו נקרא באף מסלול שחזור. הערך מגיע מ-`CAPTURE_TARGET_BYTES` בסוכן — המספר שנמדד על כונן יעד אמיתי ב-`blockdev --getsize64 /dev/<disk>` — ואינו נגזר מ-`family`, שהיא תווית בת שתי מחלקות ולא מידה. **‏`blockdev` ולא `lsblk`:** זו הפקודה ש-`disk_fits` עצמו מריץ, והיחידה מבין השתיים שנארזת ב-`BINARIES` של `tools/build_initramfs.sh` — מדידה בפקודה שהקוד עצמו משתמש בה מסלקת מראש את "המספר שמדדתי אינו המספר שהקוד רואה". הערך נכתב למניפסט כמספר JSON, ולכן הוא נדחה בקליטה אם אינו ספרות בלבד **בלי אפסים מובילים**.
  - **כשהוא מוגדר, פריסה שאינה נכנסת לו מסרבת בקליטה** — לפני שנשלח בייט אחד, עם שלושת המספרים בשדה `error` של היעד: מה האימג' צריך, מה הכונן מחזיק, וכמה בייט יש לכווץ. עד כאן אימג' כזה נקלט בשלמותו, נכנס לספרייה, ונחסם רק בבדיקה 2.7 — על כל תחנה בנפרד, מול כיתה. הסירוב עצמו אינו חדש; מה שהשתנה הוא **מתי** ו**עם איזה מספר**.
  - **`null` פירושו "לא נבדק", ולא "נבדק ונכנס"** (עיקרון 5). ‏`CAPTURE_TARGET_BYTES` ריק = אין רצפה למדוד מולה, וזה נרשם במפורש; ערך שאינו מספר בייטים **מסרב את הקליטה** ואינו מדלג על הבדיקה בשקט. מניפסט ישן בלי השדה נקרא כרגיל — שדה לא ידוע נזנח, ו-`schema` נשאר `1`.
  - **הכיווץ רץ לפני הבדיקה הזו** (‏#87, ‏`agent/lib/shrink/shrink.sh`): הרצפה נמדדת מול הפריסה **המצומצמת**, ולכן מה שנשאר גדול מדי אחרי הכיווץ הוא מה שנחסם. הכלי שמכריע על אימג'ים שכבר בספרייה הוא `tools/imagefit.py`. **וכשהכיווץ לא יכול היה לעזור, הסירוב אומר זאת** (‏#929): **כל** מחיצות ה-`windows`/`linux` שהן NTFS מכווצות (להלן), ולכן מה שנשאר גדול מדי הוא מחיצת `windows`/`linux` **שאינה NTFS** (‏ext4 — מסלול נפרד עם `e2fsck`, לא כאן): לשדה `error` (ולמסך) מצטרף "מחיצה N (X GB, ext4) אינה NTFS והכיווץ בקליטה פועל על NTFS בלבד: כווצו אותה בעצמכם (resize2fs) או מחקו אותה, וקלטו מחדש" — הגודל של המקור, כפי שהוא נראה ב-Windows. בלי מחיצה כזו ההודעה נשארת שלושת המספרים בלבד. ההודעה הישנה ("‏C: אינה האחרונה — מחקו את D:") אינה קיימת עוד: דיסק עם D: אחרי C: מכווץ את שתיהן.
- **`shrunk_from_bytes` ו-`source_start_sector`** — כיווץ מחיצת ה-NTFS של המקור בקליטה (‏#87, "resizable image" של FOG; הכרעת נדב 16/09 ל-v1). דיסק בנייה של 512GB עם 100GB בשימוש ייצר אימג' של 512GB שאין לו לאן להיכתב, כי הרצפה של מחיצה היא הגודל שבו נקלטה. לכן הסוכן, **אחרי** שער המהובר (‏#651) ו**לפני** הזרם, מריץ `ntfsresize --info` (קריאה בלבד) על **כל** מחיצת `windows`/`linux` שהיא NTFS על הדיסק, לפי `start_sector` (‏#929, הכרעת נדב 17/09 — לא רק על האחרונה: דיסק בנייה עם D: אחרי C: מכווץ את **שתיהן**, כל אחת **במקומה**, בלי להזיז נתונים על דיסק הבנייה; ‏`agent/lib/shrink/shrinkplan.sh` מודד ושואל, ‏`shrink.sh` כותב). מחיצה שלא ניתן למדוד (מלוכלכת, מהוברת) מסרבת את **כל** הקליטה בשם — לא "מכווצים חלקית"; מחיצת NTFS שאין מה לכווץ בה אינה בתוכנית. מסלול לינוקס מתואר להלן. אם יש מה לכווץ: מציג לאדם ליד המכונה שאלה **אחת** עם הטבלה של כולן — "partition 3: 494→224 GB, partition 4: 100→31 GB; [1] Shrink and capture [2] Capture without shrinking [3] Cancel" (ובינתיים ‏hello נושא את השאלה ב-`prompt`, סעיף 2), ורק אחרי **כן** מכווץ — **על עותק בזיכרון, לעולם לא על דיסק המקור** (‏#1466, הכרעת נדב 16/10; ‏`agent/lib/localclone/lcsnap.sh`): ‏dm-snapshot מעל כל מחיצה בתוכנית, מאגר ה-copy-on-write ב-RAM disk (‏brd, בגודל (MemAvailable − ‏1GB) / מספר המחיצות), תקציב לפי `ntfsresize -n -s` ("Needed relocations": ‏M + M/10 + ‏256MB למחיצה), ואז `ntfsresize -s <bytes>` (**בלי `-f`**, ‏"y" מפורש ל-stdin) ו-`ntfsfix -d` **על העותק**; ‏partclone קורא את העותק — דרך **חיתוך** של העותק באורך המחיצה החדש (dm `linear` על הסקטורים הראשונים, `lc-cut-N`, נקרא בחזרה בטבלה וב-`blockdev --getsize64`): ‏ntfsresize מקטין את מערכת הקבצים אבל ההתקן נשאר באורך הישן, ו-partclone -c רושם את גודל **ההתקן** — מחיצת יעד בגודל החדש הייתה מסרבת ("smaller than source", ‏Testrunner 16/10), והעותק משוחרר אחרי הזרם (`dmsetup remove` + `rmmod brd`, ונקרא בחזרה). **אין** `sgdisk`, ‏`rereadpt`, ‏`ntfsfix` או `ntfsresize -s` על המקור, ו**אין** רשומה בשרת (‏#926) — אין מה להחזיר. **אין עותק** (אין device-mapper, אין מקום, טבלה שלא נקראה בחזרה, עותק לא תקין אחרי הכיווץ, סקטור שאינו 512): הקליטה **נעצרת** בשם ועם המספרים ("להזזת X MB נדרשים Y MB זיכרון, ויש Z MB"), ואומרת שלאימג' בגודל מלא קולטים שוב ובוחרים "בלי כיווץ" — שאינו כותב דבר. **‏`ntfsfix -b`** (מחיקת רשימת הקלאסטרים הפגומים) לעולם אינו רץ. היעד הוא המינימום של `ntfsresize` ועוד 10% (ולפחות 2GiB), מעוגל ל-MiB, וההפרש מהנוכחי כפולה של MiB. **הזנב (‏#1202, "כמו FOG", הכרעת נדב 22/09):** הפריסה הנקלטת חייבת להיגמר לפחות `SHRINK_TAIL_BYTES` (‏64MiB) לפני סוף דיסק המקור, כי "256GB" של יצרן אחד קטן במגה-בייטים מזה של אחר (‏1,744,896 בייט, נמדד על ברזל 20/09). כש-C: כמעט מלאה הכיווץ הרגיל אינו מזיז דבר, ולכן מה שחסר (מעוגל למעלה ל-MiB, אחרי מה שכבר פנוי בסוף הדיסק ומה שהכיווץ הרגיל כבר נתן) נלקח מהמחיצה המועמדת **האחרונה** לפי `start_sector` שנשארים בה אחריו לפחות 64MiB מעל המינימום של `ntfsresize`; כל מה שאחריה (‏`recovery`, ‏MSR) זז אחורה **במניפסט בלבד**, עם `source_start_sector` — על המקור הוא לא נמדד, לא נכתב ולא זז. אין מחיצה עם מקום — אין זנב, והשחזור נפסל בשם ובכמה (בדיקה 2.7). זו אותה תוכנית, אותה שאלה ואותה החזרה, ולכן גם השיכפול המקומי (‏#1322) מקבל אותה. **שמירה מ-VM על השרת (`server/vm/vmdisk.py`) עדיין בלי הזנב.**
  - #2547: מחיצת Linux מסוג ext4 נמדדת בכותרת מערכת הקבצים. לאחר אישור, `e2fsck -f -y` ו־`resize2fs -M` פועלים על עותק dm-snapshot. רק קוד 0 או 1 של e2fsck מתיר כיווץ. ב־btrfs נדרש התקן יחיד ויומן ללא replay ממתין. זהות ההתקן המעוגן נבדקת לפני עיגון מחדש לכתיבה וכיווץ. בשני המסלולים הגודל נקרא בחזרה לפני יצירת החיתוך ל־partclone. הרצפה בשרת נגזרת מהפריסה שנקלטה ומכלל המקום הפנוי בשורש המסומן.
  - **המניפסט מתאר פריסה מצומצמת, לא את דיסק המקור.** כל מחיצה מכווצת נרשמת ב-`size_bytes` **החדש**, ו-`shrunk_from_bytes` שומר את גודלה על המקור. כל מחיצה שיושבת **אחרי** מחיצה מכווצת על הדיסק (‏D: אחרי C:, ‏`recovery` של Windows 11) אינה מוזזת על המקור — היא נרשמת ב-`start_sector` שזז אחורה בדיוק בסכום הפרשי הכיווץ שלפניה (כפולות של MiB, ולכן נשאר מיושר ל-2048), ו-`source_start_sector` שומר את מקומה האמיתי. **‏#1171:** עד v0.53.4 הייתה כאן דרישה של מגה-בייט **ועיגול כלפי מעלה למגה** — עד 2MiB בפועל, ומכאן 1.32MB של פסילות שווא בין כוננים שהם "256GB" משני יצרנים (נמדד על ברזל). היישור של `sgdisk` הוא של המחיצות ואינו דרישה על גודל הכונן. ‏`min_target_bytes` ו-`required_bytes` (השרת ובדיקה 2.7) נגזרים מהפריסה הזו **בלי שינוי בקוד שלהם** — סוף הפריסה הצפופה הוא סכום המינימומים ומחיצות המערכת — ו-`apply_gpt` בשחזור בונה בדיוק אותה על היעד; ‏`expand_last`/`grow_expanded` (‏#648) מותחים את המועמד (‏C: מאז #1369, כש-D: היא `data`) ודוחפים את הזנב לסוף הכונן. **‏#1897 (הכרעת נדב 04/11, מחליפה את זו של 22/10): כל מחיצה שהקליטה כיווצה חוזרת לגודלה במקור, ורק המועמד מתפשר.** בקליטה מכווצים את כל הכוננים (‏C:, ‏D:, ‏E:, ‏#929); בשחזור כל מחיצה אחרי המועמד שיש לה `shrunk_from_bytes` (גדול מ-`size_bytes`) נכתבת בגודל הזה **בדיוק** (‏`share_tail`, ‏`agent/lib/restore/expandshare.sh`), עוברת לזנב בסדרה הפיזי כמו כל הזנב, והמועמד (‏C:) לוקח את כל מה שנשאר — **גם מתחת לסף של 1GiB**, שחל רק על אימג' שאין בו מחיצה שחוזרת. דיסק גדול מהמקור: ‏D: ו-E: בגודלן המקורי וכל המקום הנוסף ל-C: (מקור 256GB, יעד 500GB). דיסק קטן מהמקור: רק C: קטנה, עד גודלה באימג' ועד המקום הפנוי המינימלי שלה. **לא מספיק — השיכפול לא מתחיל, לפני הבייט הראשון:** ‏`volumes_fit` (‏`agent/lib/restore/diskfit.sh`, נקרא מ-`disk_fits` אחרי בדיקה 2.7 ולפני min-free) מחשב את הפריסה ש-`expand_last` יכתוב (‏`cand_room` ב-`RETURN_JQ`) ומסרב בשם: "הדיסק קטן מדי ב-N MiB: מחיצה 4 חוזרת לגודלה במקור, 107.3 GB; … — ולמחיצה 2 נשארים X GB, והיא צריכה Y GB"; ‏jq שנכשל = סירוב "לא הצלחנו לבדוק" (עיקרון 5). ‏`expand_last` עצמו קורא מהטבלה שהוא עומד לכתוב היכן הזנב מתחיל (‏`_cand_end`) ואינו כותב טבלה שבה המועמד קטן מגודלו באימג'. מחיצה שלא כווצה (‏`recovery`, ‏swap) עוברת לזנב בגודלה, כמו קודם. ‏D: ו-E: נרשמות ב-`targets/<disk>/expanded.more` (‏`idx|fs`), ו-`grow_expanded` מותח גם את מערכות הקבצים שלהן אחרי הזרם; כשל שם — אזהרה בשמה ("מחיצה 4 (ntfs): …"), כמו כשל בהרחבת המועמד. **min-free (‏#1354) רואה את C: בגודל שהיא באמת מקבלת** — ‏`system_free_after` בסוכן ו-`minfree.free_after`/`min_disk_bytes` בשרת (‏`cand_room`, אותו חישוב בסקטורים בשלושת המקומות, וטסט משווה אותו לקריאת ה-sgdisk), ולכן "נכנס לדיסק מ-X" כולל את D: ו-E: בגודלן במקור. min-free חל על מחיצת המערכת בלבד: ‏D: ו-E: מקבלות בחזרה את מה שהיה בהן במקור, ולא נדרש בהן מינימום. **שדה חסר = לא כווצה** — אין צורך בשדה חדש: `shrunk_from_bytes` נרשם בכל מחיצה שכווצה מאז #87, ומחיצה בלעדיו היא בגודלה במקור. ‏`EXPAND_OVERRIDE=none` (‏#59) אינו נוגע בטבלה כלל, ולכן גם D: ו-E: נשארות בגודלן המכווץ — בחירה מפורשת של המפעיל. עד 22/10 ‏D: הגיעה לכל יעד מכווצת, עם כ-2GB פנויים; מ-22/10 עד 04/11 המקום הנוסף התחלק לפי היחס במקור. **‏#1898 (הכרעת נדב 22/10): אותו כלל גם כשמחיצה מכווצת יושבת *לפני* המועמד** (‏dual-boot: ‏C: ואחריה שורש הלינוקס, שהוא המועמד): היא חוזרת **במקומה** לגודלה במקור (‏#1897, 04/11), וכל מה שאחריה עד המועמד (כולל המועמד) זז קדימה בכפולות של 2048 סקטורים — בטוח, כי הטבלה נכתבת לפני הבייט הראשון והזרם כותב לפי אינדקס (‏`share_head`/`_head_args`, ‏`agent/lib/restore/expandshare.sh`). **המשכפל שואל לפני**: ‏`drawer_share_gate` (‏`drawergate.sh`) מחשב ב-`share_plan` את מה ש-`expand_last` ייתן לכל מחיצה על כל מגירה, ומציג את החלוקה בשאלה אחת (‏`ask_prompt` kind ‏`share`); ‏`split` רושם `targets/<dev>/share.ok`, ורק איתו `expand_last` מחלק גם לפני המועמד ו-`volumes_fit`/`system_free_after` (‏`SHARE_HEAD=1` מ-`disk_fits`) סופרים את C: בגודלה במקור. בלי תשובה או `skip` — המגירות **לא נכתבות**. גם השחזור היחיד של מחשב הבנייה שואל, באותה צורה (ראו `ask_prompt`, kind ‏`share`). מסלול שאינו שואל (תחנה, שיכפול מקומי) נשאר כמו קודם — הראש אינו גדל, ו-min-free של הסוכן אינו סופר אותו. השרת (‏`returning`/`cand_room`/`free_after`/`min_disk_bytes`) מחשב כמו הסבב המאושר, ולכן dual-boot כזה מוצע מהדיסק שבו C: חוזרת לגודלה במקור והשורש עדיין נכנס (עד #1898: `min_disk_bytes` = `null`, לא הוצע בשום מקום). **טבלת המקור אינה נכתבת** (‏#1466): הפריסה המצומצמת קיימת רק במניפסט. **שדה חסר = כמו על המקור** (מניפסט שנקלט לפני #87, או מחיצה שלא כווצה ולא זזה). ‏`schema` נשאר `1`.
  - **כל צעד = ראיה, וכל כשל = הקליטה נכשלת בגלוי** (עיקרון 5): "לא הצלחנו לבדוק כמה אפשר לכווץ", "אין עותק לקריאה בלבד לכיווץ: <הסיבה והמספרים>", "הכיווץ של העותק של מחיצה N נכשל (rc)", "דגל ה-dirty לא נוקה בעותק", "לא הצלחנו לקרוא את כניסת המחיצה" — כולן עם "המקור לא נכתב", בשדה `error` של היעד. **בלי תשובה (מסך שנעלם, EOF) — ביטול, לא כיווץ.** למפעיל מוצע גם "לקלוט בלי לכווץ" (ההתנהגות של עד #87).
  - **כשהתוכנית לא נכנסת בזיכרון** (‏#2354, הכרעת נדב 04/11, אפשרות א): לקליטה אין יעד, ולכן הכיווץ אינו נכשל אלא נעצר במה שנכנס, והאימג' יוצא קצת גדול יותר, בלי אזהרה בחלון האישור. ‏`_snap_partial` (‏`lcsnap.sh`) חוצה את מה שהתוכנית מוותרת עליו, בכפולות MiB, עד מרחק `LC_SNAP_FIT_MB` (‏1GiB) מהמאגר, ובכל צעד מודד ב-`ntfsresize -n` על העותק. כל עוד שום גודל לא נכנס, החיפוש ממשיך לרדת מתחת ל-1GiB עד 1MiB, ולכן מחשב עם זיכרון קטן מכווץ מעט ולא מסורב. נשמר רק גודל שנמדד ונכנס, והמניפסט מתאר אותו (‏`size_bytes` גדול מזה שבשאלה). לכל מחיצה בתוכנית מאגר משלה. **הגבול דינמי לפי ה-RAM של המכונה** (הבהרת נדב 07/11): המאגר של כל עותק הוא (‏`MemAvailable` מ-`/proc/meminfo` פחות `LC_SNAP_RESERVE_MB`, ‏1GiB להעתקה עצמה) חלקי מספר המחיצות, וגודל נכנס כשההזזה M שלו מקיימת M + M/10 + ‏256MB (ועוד 128MB למחיצה מהוברת) ≤ המאגר. אין גודל מקודד: אותו דיסק מכווץ חלקית ב-4, ‏8 ו-16GB ומלא ב-32 וב-64GB (טסטים). ‏`MemAvailable` שלא נקרא (אין שורה, לא מספר, אין קובץ) עוצר את הקליטה בשם ("לא הצלחנו לקרוא כמה זיכרון פנוי") — לא מניחים ערך. מדידה שנכשלה בחיפוש, או זיכרון שלא מספיק אפילו לעותק עצמו ("גם כיווץ חלקי לא נכנס בזיכרון"), עוצרים את הקליטה בשם ועם המספרים. על ברזל (03/11, ‏HP-BUILD-2): להזזת 27,706MB נדרשו 30,860MB, והיו 15,156MB. השיכפול המקומי אינו עובר כאן: הגודל שלו הוא מה שהיעד מחזיק, ולכן הוא נשאר מסורב.
  - **אחרי הקליטה העותק בזיכרון משוחרר** (‏#1466) — אחרי הזרם וגם מכל כשל (‏`_capture_failed`); שחרור שנכשל הוא **אזהרה** בשדה `error` ("המקור לא נכתב, אבל העותק בזיכרון לא שוחרר — אתחלו את מחשב הבנייה"), לא כשל קליטה. **לפני #1466** המקור כווץ במקום והוחזר לגודלו, והפריסה המקורית נרשמה בשרת (‏#926, סעיף 20); דיסקים שנשארו מכווצים מאז עדיין מוצעים להחזרה באתחול (‏`shrinkoffer.sh`, ‏`shrink_restore_source`, ‏`CAPTURE_SHRINK_RESTORE`) — הקוד הזה מחזיר ואינו מכווץ.
  - **מתי אין כיווץ:** ‏NTFS מהובר/מלוכלך (השער של #651 רץ קודם ומסרב); ‏**הפצה ישירה** (‏`CAPTURE_SINK=discard`, ‏#715) מכווצת **רק את הזנב** של #1202 — בלי המרווח הרגיל, ורק אחרי "כווץ ושלח" באותו דיאלוג (‏`shrink_prompt=<nonce>|<count>|direct`; "שלח בלי כיווץ", ביטול או בלי תשובה = גודל מלא, והשידור ממשיך) — על עותק **אחד** בזיכרון ששתי הקריאות קוראות (הקריאה השנייה משווה sha256 לראשונה), והוא משוחרר אחרי השנייה (‏`direct_send_task`, ‏#1171); הזנב נמדד מסוף המגירה הקטנה שנבחרה כשהיא קטנה מהמקור (‏`direct.target_bytes`, ‏#3942); אין זנב או אין עותק — הפריסה בגודלה המלא, וביומן `direct send: no tail`; ‏ext4/btrfs/xfs (לא ממומש — NTFS בלבד); ומינימום שקרוב לגודל הנוכחי (הפרש קטן ממגה). השאלה היא דיאלוג במסך הגרפי (#928, ‏`shrinkgui.sh`) **ורק שם** — מסך הטקסט הוסר ב-11/10 (GUI בלבד); בלי גואי הקליטה מבוטלת (`cancel`). קליטה שהוזמנה מהקונסולה מפעילה את הגואי לפני הקריאה (‏`do_task`).
- **`expandable: true`** — לכל היותר מחיצה אחת, וזו שתורחב בשחזור לכונן גדול יותר. המועמד הוא מחיצת ה-`windows`/`linux` **האחרונה על הדיסק — לפי `start_sector`, לא לפי סדר הרשימה** (‏#58): הרשימה נבנית בסדר אינדקסים, ובאימג' ענן של דביאן השורש הוא מחיצה `1` — ראשון ברשימה ואחרון על הפלטה. **אחריו מותרת כל מחיצה שאינה `windows`/`linux`** (‏#46 ואז #58): השחזור מעביר את כל הזנב שאחרי המועמד לסוף הכונן, בסדר הפיזי המקורי ובגודל שהמניפסט מצהיר, ומותח את המועמד עד תחילתו. `swap` נבראת שם מחדש ב-`mkswap` (אפיון סעיף 14), וכל השאר — `recovery` של Windows 11, למשל — **נכתבת שם מקובץ הזרם שלה**: הזרם כותב לפי אינדקס, והמחיצה כבר נבראה מחדש באותו אינדקס במקום החדש, ולכן אין מה להעתיק. הכלל חל משני צדי הקו: הסוכן מסמן כך בקליטה, והשרת דוחה מניפסט שבו יושבת מחיצת `windows`/`linux` אחרי המורחבת — `no system partition may follow the expandable partition`. **‏#2016:** המועמד נבנה מחדש ב-`start_sector` שלו מהמניפסט, ואם הוא אינו כפולה של 2048 הוא מעוגל **מעלה** ל-MiB (מקור עם התחלה אי-זוגית, כמו 58653315 בשטח, 22/10). התחלה מיושרת נשארת בדיוק במקומה. גם מחיצה שזזה קדימה ב-#1898 מתחילה על MiB, וכל מה שאחריה זז בהתאם. ‏`lc_table_check` מצפה להתחלה המעוגלת. מקום לא מוקצה **לפני** המועמד במקור נשאר גם ביעד: הוא חלק מהפריסה של המקור, וההרחבה אינה מזיזה את המועמד אחורה.
- **`os`** — `windows` / `linux`. נגזר בקליטה מתפקידי המחיצות (יש `windows` → windows, אחרת יש `linux` → linux). קובע את כלי השחזור, ההרחבה וכתיבת השם (אפיון סעיף 14). מניפסט ישן בלי השדה — נגזר מחדש מהתפקידים בקריאה.
- **`used_bytes`** — (‏#1354: של מחיצת המערכת — **כן** מחליט: כלל המקום הפנוי אחרי שחזור, סעיף 2 `min_free_gb`; ‏`null` שם = "לא נבדק" והיעד אינו נכתב) כמה תפוס במערכת הקבצים של המחיצה, כפי שנמדד בקליטה (‏`agent/lib/capture/manifest.sh:_used_bytes` מעגן לקריאה בלבד ומריץ `df`; ‏NTFS דרך `ntfs-3g -o ro` ולא `mount -t ntfs` — בקרנל דביאן 13 אין סוג `ntfs`, ועד #1368 כל מחיצת NTFS יצאה `null`. ‏FUSE, שעליו ntfs-3g רץ, חייב להיות built-in בקרנל, אחרת `build_initramfs.sh` עוצר). **מספר ו-`null` הם שני מצבים, לא אחד** (עיקרון 5, #298): מספר = נמדד, כולל `0` שפירושו **נמדד וריק**; `null` = **לא ניתן היה למדוד** — המחיצה לא נעגנה (מודול מערכת קבצים חסר ב-initramfs, ‏NTFS מהובר של Windows שלא כובה, וכו'). קיפול שני המצבים ל-`0` הסתיר חודשים מחיצות שלא נמדדו כלל (‏#84). זה **תיאור, לא החלטה:** אף מסלול שחזור אינו נשען על השדה — `min_target_bytes` נגזר מהגיאומטריה ולא מ-`used_bytes`. ‏`schema` נשאר `1`: ‏`null` הוא ערך JSON חוקי בשדה קיים, וקורא ישן שמצפה למספר צריך לטפל בו כ"לא נמדד" ולא כ-`0`. `swap` נכתב `0` (נרשם, לא נקרא).
- **`used_bytes_source`** (‏#1494, אופציונלי) — קיים רק כש-`used_bytes` **לא** נמדד בקליטה אלא נגזר אחריה; הערך היחיד היום: `"partclone_header"`. השרת (`server/library/usedbackfill.py`, בעלייה, ברקע) קורא את כותרת ה-v2 של partclone בראש הזרם הפרוס של המחיצה (`image_desc_v2`, ‏110 בייט, ‏`src/partclone.h`: ‏`usedblocks` ב-offset 76, ‏`block_size` ב-84, ‏CRC-32 ב-106 — זרע `0xFFFFFFFF`, בלי XOR סופי) ורושם `used_bytes = usedblocks × block_size` — הבלוקים שבמפת הסיביות, כלומר מה ש-partclone העתיק. נכתב ל-`manifest.json` עצמו, אטומית (עיקרון 3: הסוכן קורא את המניפסט שהשרת מגיש), ורק למחיצה ש-`used_bytes` שלה `null`; כותרת שלא עברה magic/גרסה `0002`/endianess/CRC, או ערך גדול מ-`size_bytes` — נשאר `null` (יומן: `image_used_bytes_underived`). ‏`partclone.dd` אינו כותב כותרת, ולכן מחיצה כזו נשארת `null`. בלי השדה = נמדד בקליטה.
- **מה `GET /api/console/images` חושף מהמניפסט** (‏#953): ‏`min_target_bytes` הוא **הערך הנגזר** (`required_bytes`, הכלל למעלה — "הקורא גוזר, לא מאמין"), לא השדה הגולמי, ו-`null` כשלא ניתן לקבוע; ‏**#1354:** הוא כולל את המינימום הפנוי במחיצת המערכת (‏`minfree.min_disk_bytes` — הדיסק הקטן ביותר שבו הסוכן לא יסרב), ו-`null` גם כשה-`used_bytes` שלה לא נמדד (או כשהיא אינה המחיצה שגדלה ולכן אין דיסק שבו יישאר מספיק); ‏`layout_bytes` = הפריסה לבדה (‏`required_bytes`), ‏`min_free_gb` = ההגדרה. חדר השיכפולים מסרב לפיו (‏`room.fit_refusal`), וכשהמינימום הוא שהוסיף — המשפט מסתיים ב-" (כולל 20GB פנויים במחיצת המערכת)"; ‏**#1494:** ‏`min_free_unchecked` = מחרוזת הסירוב של הסוכן ("לא נבדק אם יישארו …") כש-`used_bytes` של מחיצת המערכת לא נמדד והכלל דלוק, אחרת `null` (‏`minfree.unchecked`) — הסוכן מסרב לאימג' כזה **בכל** מגירה, ולכן `room.fit_refusal` מחזיר אותה לפני הרצפה (409 גם כשגודל המגירות אינו ידוע), והקונסולה מציגה את האימג' מושבת עם "לא ניתן לפרוס: <הסיבה>"; ‏`used_bytes` הוא סכום `used_bytes` של כל המחיצות, ו-**`null` אם ולו מחיצה אחת לא נמדדה** — סכום חלקי היה מספר שנראה אמיתי ואינו (ה-ESP לבדו על אימג' שמחיצת ה-Windows שלו לא נעגנה). הקונסולה מציגה "נכנס לדיסק מ-X GB" (‏GB עשרוני, כלפי מעלה, הבייטים ב-tooltip), "בשימוש" ("לא ידוע" על `null`, לעולם לא 0) ו"בשרת" (`total_compressed_bytes`). ‏**#1896:** ‏`system_candidates` = המחיצות שאפשר לסמן ביניהן את C: (‏`[{index, role, fs, size_bytes, used_bytes, system}]`; ‏`[]` = אין בין מה לבחור, או שהקליטה סימנה) ו-`system_unmarked` = עוד לא סומנה — הקונסולה מציגה "לא נבדק" עם קישור "סמנו איזו מחיצה היא C:" במקום "נכנס לדיסק מ-X", ו"סימון מחיצת המערכת (C:)…" בתפריט השורה. ‏**#2053:** ‏`src_unhib` = השדה שבמניפסט (‏#2213, למעלה) כמו שהוא, ו-`null` כשהוא חסר. הקונסולה מציגה תג כתום "מצב שינה" רק על `unhibernated`/`unhibernated_logfile` — ברשימה, במגירה ובבחירת האימג' לסבב, בלי לחסום ובלי לשאול — ושדה חסר אינו מקבל תג ואינו טענה שהמקור לא היה מושהה. ‏**#1840:** ‏`bitlocker` = האינדקסים של המחיצות שה-`fs` שלהן `"BitLocker"` (‏`[]` = אין). הקונסולה מציגה תג כתום "BitLocker" ברשימה ובמגירה, שורת "הצפנה" בסקירה, ואת "מוצפן ב-BitLocker: יועתק כמו שהוא, בלי כיווץ; במחשב אחר יידרש מפתח שחזור" באותה שורה כתומה של בחירת האימג' לסבב — בלי לחסום ובלי לשאול. ‏**#2527:** ‏`partial` = `[{index, ranges, unread_bytes}]` — לכל מחיצה עם `unread_ranges` במניפסט (‏`[]` = שלם, או מניפסט שלא רשם; לעולם לא טענה שהדיסק נקרא כולו). הקונסולה מציגה תג כתום "חלקי" בשורת האימג' בלבד, עם הסיכום בטקסט הריחוף — בלי לחסום ובלי לשאול; המגירה ובחירת האימג' לסבב ממתינות למוקאפ. ‏**#2972:** ‏`ntfs_inconsistent` = האינדקסים של המחיצות שה-`ntfs_inconsistent` שלהן `true` (‏`[]` = אין, או מניפסט ישן). הקונסולה מציגה תג כתום "NTFS לא נסגר" ברשימה ובמגירה, שורת "NTFS" בסקירה, ואת "NTFS לא נסגר כראוי (לא עקבי) — לא כווץ; Windows יריץ chkdsk באתחול הראשון" באותה שורה כתומה של בחירת האימג' לסבב — בלי לחסום ובלי לשאול.
- **`boot_ca` ו-`boot_ca_error`** — רשויות האישורים שחתומות על מטעני האתחול שעל ה-ESP של האימג', כפי שנגזרו **בקליטה** (‏#85). זו תכונה של האימג', לא של רגע השחזור, ולכן היא נמדדת פעם אחת ונכתבת למניפסט — בדיוק כמו `min_target_bytes` ו-`os`. הגוזר הוא `agent/lib/postdeploy/bootca.sh`: הוא מעגן את ה-ESP לקריאה, עובר על אותם נתיבים שהתפריט משרשר אליהם (`LOCAL_BOOT_PATHS` ב-`boot/grub_menu.py` — ‏Windows וגם shim של חמש הפצות), קורא מכל קובץ את טבלת התעודות של Authenticode, ומוציא מכל חתימה את **המנפיק של תעודת העלה** — כי זו התעודה שיושבת ב-`db` של הקושחה, ולא השורש ולא הראשונה בשקית.
  - **‏`boot_ca` הוא רשימה, ובכוונה — קובץ PE נושא יותר מחתימה אחת, והקושחה מריצה אותו אם *אחת* מהן מתחברת ל-`db`.** נמדד על `shimx64.efi` של דביאן 13 (‏2026-09-04): טבלת תעודות של 19360 בייט ובתוכה שתי רשומות `WIN_CERTIFICATE`, בנות 9792 ו-9568 בייט — האחת מתחברת ל-`Microsoft Corporation UEFI CA 2011` והשנייה ל-`Microsoft UEFI CA 2023`. מחרוזת יחידה הייתה נוקבת באחת מהשתיים, וכל סינון עתידי לפיה היה **מסתיר מהמכונה אימג' שהיא עולה ממנו מצוין** — כלומר עושה, בכיוון ההפוך, בדיוק את הנזק ש-#85 בא למנוע. אותו היגיון חל על ESP שיש עליו כמה מטענים: כולם נספרים, ו-CA שחוזר נרשם פעם אחת.
  - **שלושה מצבים, לא שניים** (עיקרון 5, והדפוס של `used_bytes=0` ב-#298): רשימה = נגזר; `[]` = המטענים נקראו ואין עליהם חתימה כלל; `null` **ולצדו `boot_ca_error` שאומר למה** = לא ניתן היה לגזור — אין ESP, ה-ESP לא נעגן, לא נמצא מטען אתחול, `openssl` אינו בסוכן, או הקובץ אינו PE שאנחנו יודעים לקרוא. **שדה חסר ושדה שנכשל הם שני מצבים שונים, ולכן שני השדות נכתבים תמיד.**
  - **רשימה חלקית אינה תשובה.** ‏ESP שנמצאו עליו שני מטענים ואחד מהם לא נקרא מסתיים ב-`null` וסיבה שנוקבת בנתיב — ולא ברשימה בת שם אחד שנראית שלמה. ה-CA שלא נקרא הוא בדיוק זה שהמכונה אולי כן מכירה.
  - **‏`openssl` נארז ב-`BINARIES` של `tools/build_initramfs.sh`** לשם כך. הוא בבסיס של דביאן 13 ואינו חבילה שקיימת רק בשבילנו, והוא גם אחד מארבעת הכלים החסרים שרשומים ב-#86.
  - **בקליטה מידע; בשחזור שער מקומי** (#672). כישלון הגזירה עדיין אינו מפיל קליטה. לפני `apply_gpt`, הסוכן קורא את `SecureBoot-*` ואת `db-*` מ־efivars ומשווה את שמות נושאי תעודות ה־X.509 ל־`boot_ca`. ‏Secure Boot כבוי או CA שנמצא הם `ok`; ‏`db` קריא בלי אף CA נדרש הוא `failed` וחוסם לפני כתיבה; BIOS ישן, efivars/db לא קריאים או נתון אימג' חסר/פגום הם `unchecked`, מדווחים וממשיכים כמו שער SMART — לעולם אינם מקופלים ל־`ok`.
  - **`targets[].boot_ca_preflight` בדוח progress** — `{"state":"ok|failed|unchecked","reason":"…"}`. התוצאה נשמרת לכל יעד גם בדוח הסיום; ב־`failed` גם `targets[].state="failed"` ו־`error` נושא את ההודעה הגלויה "המחשב לא יאמין לאימג' — Secure Boot יחסום אתחול". השדה אופציונלי כדי שדוחות מסוכן ישן יישארו תקפים; `schema` נשאר `1`.
- **`db_update`** (‏#86, אופציונלי; הכרעות נדב 04/11 ו-12/11: ב-v1, עם מתג לכבות) — **העדכון החתום הרשמי של מיקרוסופט ל-UEFI db**, כארטיפקט שמגיע **לצד** האימג' (לא בתוך המחיצות): `{"file": "<שם בתיקיית האימג'>", "sha256": "<64 hex>"}`. השרת מגיש את הקובץ ב-`GET /api/v1/images/<id>/files/<file>` **רק** כשהמניפסט מצהיר עליו בשמו המדויק (אותו כלל של קובצי המחיצות, `ImageLibrary.file_path`); שם שאינו רכיב אחד, או `db_update` שאינו אובייקט — לא מוגש. **הקליטה אינה כותבת את השדה** — המפעיל מצרף אותו לאימג' (היום ידנית, ראו "נשאר" ב-PR של #86).
  - **מתי הוא בשימוש:** רק כש-`boot_ca_preflight` החזיר `failed` (ה-CA של האימג' ידוע כחסר ב-db), ורק בשחזור **לדיסק של המכונה עצמה** (`run_restore`; לא מגירות של משכפל — ה-db של המשכפל אינו של הדיסק שנכתב). `agent/lib/postdeploy/dbupdate.sh` (`db_update_apply`) רץ **לפני** `apply_gpt`: אם לא הוחל — היעד נכשל בדיוק כמו קודם, והדיסק לא נגעו בו.
  - **כל מצב לא ברור = לא נכתב דבר** (עיקרון 1). הסירובים, כל אחד בשמו: המתג `secure_boot_db_update` אינו `true` מפורש בתשובת ה-hello (`$RUN_DIR/response.json`; חסר/לא בוליאני/אין תשובה = כבוי) · אין `db_update` במניפסט, או שם/sha256 לא תקינים · `SetupMode` אינו `0` (או לא נקרא) · מאפייני `db` אינם בדיוק `0x27` (`NV|BS|RT|TIME_BASED_AUTHENTICATED_WRITE`) · ב-`KEK` אין `Microsoft Corporation KEK CA 2011` · הקובץ לא הורד, או ה-sha256 שלו שונה מהמניפסט · הוא אינו `EFI_VARIABLE_AUTHENTICATION_2` (`wRevision 0x0200`, `WIN_CERT_TYPE_EFI_GUID`, `EFI_CERT_TYPE_PKCS7_GUID`) · ה-ESL שבו אינו מוסיף אף CA מ-`boot_ca` של האימג' · **החתימה לא אומתה** (`openssl cms -verify` על `"db"(UTF-16) ‖ GUID ‖ 0x67 ‖ TimeStamp ‖ ESL`, מול תעודת ה-KEK CA **שנקראה מה-KEK של המכונה עצמה** כעוגן, `-partial_chain -no_check_time -purpose any`; ‏SignedData בלי ContentInfo נעטף, כמו שה-UEFI מרשה) · `chattr -i` נכשל.
  - **מה נכתב:** רק `db`, כ-APPEND (מאפיינים `0x67`), בקריאת `write()` אחת, והמטען **בייט-בייט** כפי שמיקרוסופט חתמה. לעולם לא `dbx`, `KEK` או `PK`; לעולם לא Setup Mode; לעולם לא חתימה שלנו. `chattr +i` מוחזר אחרי הכתיבה (כשל — שורת WARNING ביומן).
  - **ההצלחה היא הקריאה החוזרת** (עיקרון 5): מאפייני `db` עדיין `0x27`, ה-CA של האימג' נמצא בו, **וכל תעודה שהייתה בו לפני** עדיין שם. קוד היציאה של הכתיבה נרשם ביומן הסוכן ("not evidence") ואינו מכריע. אחרי `applied`, ‏`boot_ca_preflight` נכתב מחדש ל-`ok` עם הסיבה "ה-CA של האימג' נוסף ל-UEFI db ונקרא בחזרה".
  - **`targets[].db_update` בדוח progress** — `{"state":"applied|refused|failed","reason":"…","before":["CN",…],"after":["CN",…]}` (שמות נושאי ה-X.509 ב-db; `[]` = לא נקרא עדיין בשלב שבו סורב). ‏`refused` = לא נכתב דבר · `applied` = נכתב ונקרא בחזרה · `failed` = נכתב, והקריאה החוזרת לא הראתה את ה-CA (או הראתה db שחסרה בו תעודה שהייתה). השדה אופציונלי; סוכן ישן אינו שולח אותו; `schema` נשאר `1`.
  - **ביומן השרת** (`server/agent/db_update_log.py`, נקרא מ-`reports.ingest` של סבב): שורה **אחת** לכל יעד ולכל מצב — `db_update_applied` (ok), `db_update_refused` (warn), `db_update_failed` (err) — `<mac> <dev> in <session> — <reason> | db before: … | db after: …`. רשימה שאינה רשימה נכתבת `?` (לא נקרא), לא "ריק".
  - **בתשובת ה-hello:** `secure_boot_db_update: true|false` — ההגדרה `secure_boot_db_update` (בוליאנית, **דלוקה כברירת מחדל**, `POST /api/console/settings`, מנהל בלבד), "הכשרת המחשב לאימג' בשחזור (עדכון UEFI db)" בכרטיס ההפצה בהגדרות. כבוי = הסוכן אינו כותב ל-db לעולם.
  - **‏initramfs:** ‏`chattr` (e2fsprogs) נוסף ל-`BINARIES` של `tools/build_initramfs.sh` (efivarfs מסמן את `db` כ-immutable); `openssl` ו-`kernel/fs/efivarfs` כבר שם (#85, #84).
- **`machine_mac`** — ה-MAC של המכונה שהאימג' נקלט ממנה, או `null` לאימג' חופשי (‏#381, הצד הכותב של #69). **אימג' שיש בו ערך משוחזר רק למכונה הזו** — "אני רוצה שאותו מחשב יקבל בשיעור הבא את הדיסק שלו". כל הספרייה שנקלטה עד #381 היא בלי השדה, ולכן חופשית; ‏`schema` נשאר `1`.
  - **השרת כותב אותו, לא הסוכן.** ‏`machine_mac` שהגיע במניפסט שהמכונה העלתה **נמחק** בקליטה, בדיוק כמו `id` ו-`name` — זה שער בטיחות, ומכונה ברשת הלימודית אינה מי שקובעת אותו. הערך הנכתב הוא ה-MAC שעל המשימה (`tasks.mac`), כלומר המכונה שהשרת שלח אליה את הקליטה.
  - **הכיוון הבטוח הוא לקשור, ואימג' חופשי דורש ראיה חיובית.** רק קליטה ממכונה שרשומה במרשם ותפקידה `build` מייצרת אימג' בלי השדה. מכונת כיתה — קשורה; מכונה שנמחקה מהמרשם בין יצירת המשימה לסיומה, או תפקיד שאיננו מכירים — קשורה גם היא. "לא ידענו" אינו "מותר לכולם" (עיקרון 5).
  - **הוא במניפסט ולא רק ב-DB** (עיקרון 3): תיקייה שהועתקה לשרת אחר, לגיבוי או לארכיון נושאת את הקשירה איתה. אין טבלת אימג'ים שאפשר להשאיר מאחור.
  - **הסירוב בשחזור גלוי ונוקב בשמות** (עיקרון 5): `server/library/images.py:restore_refusal` מחזירה "האימג' הזה שייך למכונה `<בעלים>` ומשוחזר רק אליה — היעד שנבחר הוא `<מה שביקשו>`", וארבעת מסלולי השחזור מחזירים אותה למי שביקש — משיכת יוניקאסט (`403`), סבב כיתה מהקונסולה וממסך התחנה (`400`), וסבב חדר השיכפולים. **זו אינה נפילה שקטה לדיסק מקומי.**
  - **יעד שאינו רשימה ידועה הוא סירוב, לא היתר.** כיתה שלמה בלי בחירת מחשבים, ומגירות בחדר השיכפולים שיותקנו במכונות שאיש עוד אינו יודע מי הן — שתיהן `macs=None`, ואימג' קשור נדחה בהן. ההיתר דורש רשימת יעדים שאין בה איש מלבד הבעלים.
  - **הקליטה עצמה מותרת מ-`build` ומ-`classroom` בלבד** (`server/library/capture.py:CAPTURE_ROLES`) — רשימת היתר מפורשת, לא "כל מי שאינו build". ‏`cloner` נשאר בחוץ: אין לו מערכת מקומית שיש מה לקלוט ממנה (#17).
  - **תיקיית יעד חובה בקליטה חדשה** (‏#1251, נדב 10/10): `POST /api/console/tasks/capture` בלי `folder` (חסר, ריק) → **400** "צריך תיקיית יעד — אימג' חדש נשמר תמיד בתיקייה…". האכיפה בשרת, ולכן אף מסך — קונסולה, קיוסק, גואי נייטיב — אינו מציע "ללא תיקייה"; כשאין אף תיקייה, הקונסולה אומרת איפה ליצור אחת, והקיוסק/הגואי יוצרים אחת באותו מסך ("+ חדשה"). (תפריט הטקסט של הסוכן הוסר ב-11/10.) **אימג'ים ישנים בלי תיקייה ממשיכים להופיע ולשחזר** (`folder: ""` = שורש הספרייה), וגם העברת אימג' קיים לשורש (`PUT /images/{id}`) לא השתנתה — ההכרעה היא על קליטה חדשה.
  - **`tasks.origin` — מאיפה הוזמנה המשימה** (‏#1576, נדב 17/10; גם ל-`POST /api/console/room` עם `source.kind = build_disk`): **השרת קובע לפי הערוץ, לא הלקוח** — הזמנה שנכנסה בראוטר הקיוסק על פורט הסוכן (‎:7712, ‏`kiosk.mark_build_gui`) = `"build_gui"`; מהקונסולה (‎:443) = `"console"` (גם ברירת המחדל לשורה קיימת). אין שדה בגוף. **משימת `build_gui` שעדיין `pending` מבוטלת כשהמכונה מבקשת את תפריט האתחול** (‏`server/agent/boot_cancel.py`, מתוך `hello.make_resolver` — אותו תנאי "אתחול שנספר" כמו #75): ‏`state=cancelled`, ‏`error` = "בוטלה: המכונה אותחלה לפני תחילת המשימה", יומן `task_boot_cancel`; בהפצה ישירה הסבב והגל **נכשלים** (‏#2907: `failed_reason` "מחשב הבנייה אותחל לפני שההפצה הישירה התחילה — הסבב בוטל"; גם חבר שהצטרף לגל נכשל, לא נשאר `waiting`). משימה מהקונסולה, ומשימה `running`, אינן נוגעות. (האפליקציה המשולבת `create_app`, לבדיקות בלבד, אינה מסמנת: שם נתיבי הקיוסק מאפילים על נתיבי הקונסולה.)
- **`machine_group`** (‏#397) — **הכיתה** (`groups.id`) של המכונה ברגע הקליטה, צמד ל-`machine_suffix`: מקום `05` קיים בכל כיתה, ולכן **הקשירה היא הזוג**, והשרת כותב את שניהם יחד. סיומת בלי כיתה אינה קשירה למקום (האכיפה לפי `machine_mac`). העברת קורס לכיתה אחרת היא פעולה מפורשת של המפעיל, `POST /api/console/folders/{name}/class` (`{"group_id", "confirm_growth"}`, מנהל בלבד, יומן `course_move`), שמעדכנת את `machine_group` בכל אימג' קשור-למקום בתיקייה. כיתה קטנה מהקורס (יש בקורס מקום שאין לו מכונה בכיתה) מסורבת ב-409 ונוקבת בשני המספרים; כיתה גדולה ממנו מגדילה אותו, ודורשת `confirm_growth: true` ("הקורס יגדל ל-N מקומות ולא יוכל לחזור לכיתות של פחות מ-N"). מקומות הקורס שגדל נשמרים בהגדרה `course_classes` ({תיקייה: {group, places}}), כי למקומות החדשים אין עדיין אימג'.
- **`machine_suffix`** (‏#397, הכרעת נדב 06/09, אפשרות 2) — **המקום בכיתה** (`01`-`99`, `INS`) של המכונה שממנה נקלט האימג', כפי שהוא ב-`machines.suffix` ברגע הקליטה. **זו הקשירה האוכפת**: `restore_refusal` מתיר שחזור רק כשלכל יעד מקום שנקרא ושווה לזה, ולכן מכונה שהוחלפה (MAC חדש, אותו מקום באותה כיתה) משחזרת, ומכונה במקום אחר או בכיתה אחרת מסורבת בגלוי ובשם המקום. `machine_mac` נשאר **מוצא** לביקורת בלבד כשיש `machine_suffix`; מניפסט בלי `machine_suffix` (נקלט לפני #397) נאכף לפי ה-MAC כמו קודם. כמו `machine_mac`, **השרת כותב אותו** וערך שהמכונה העלתה נמחק; מחשב בנייה אינו קושר. הקורס הוא תיקיית האימג' (`folder`); הצמדת תיקייה לכיתה והעברת קורס בין כיתות: ראו `machine_group`. `schema` נשאר `1`.
- **Linux GPT types** (#2586): capture maps `0FC63DAF-8483-4772-8E79-3D69D8477DE4` (8300) and `4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709` (8304, Linux root x86-64) to `role: "linux"`, in both the agent and `server/vm/vmdisk.py`. Filesystem type alone never grants this role: 8302 (/home) stays `data`, and 0700 (Basic Data) without Windows evidence stays `data`. `system: true` still requires `_linux_system` to find `etc/os-release` or `etc/fstab` read-only, including one level down for btrfs. A Linux partition without that evidence has no system mark; without `/etc`, hostname returns `no_etc` and identity reset skips it. Existing captured manifests are not reclassified or rewritten; recapture is required to obtain the corrected role and derived fields.
- **`role`** — `esp` / `msr` / `windows` / `recovery` / `linux` / `swap` / `data`. מי שכותב שם מחשב מחפש את `windows`, ובהיעדרו את `linux`. **`windows` ניתן על ראיה ולא על ה-GUID** (‏#1369): ה-GUID של Basic Data (`EBD0A0A2-…`) משותף למחיצת המערכת ולכל מחיצת נתונים/OEM, ולכן הסוכן מעגן כל מחיצה כזו **לקריאה בלבד** (‏`ntfs-3g -o ro`) ונותן `windows` רק למחיצה ש-`Windows\System32` יושבת בה; כל השאר `data` (ומערכת קבצים שאינה NTFS — `data` בלי עיגון, כי Windows עולה רק מ-NTFS). עיגון שנכשל אינו `data` ואינו `windows`: הקליטה נעצרת עם הסיבה (`agent/lib/capture/manifest.sh:_system_role`). **מניפסט ישן** עם כמה מחיצות `windows` ממשיך לעבוד: כתיבת השם והתקנת הדרייברים (`hostname.sh:_mount_windows`) בוחרות את הראשונה שיש בה `Windows\System32`, ובהיעדר כזו — את הראשונה, כמו קודם (`no_hive`). **ההשלכה על `expandable`:** בדיסק C:+D: (שתיהן NTFS עם אותו GUID) ‏D: היא עכשיו `data`, ולכן C: היא המורחבת בשחזור ו-D: עוברת לזנב הכונן בגודל שהמניפסט מצהיר — עד #1369 D: הייתה ה-`windows` האחרונה ונמתחה, ו-C: נשארה בגודלה.
- **`system`** (‏#1875, אופציונלי) — `true` על המחיצה שכוורת `Windows/System32/config/SYSTEM` יושבת בה, נבדק באותו עיגון לקריאה בלבד של `_system_role` (‏`agent/lib/capture/manifest.sh:_system_json`). השדה **מושמט** בכל מחיצה אחרת, ובכל מניפסט שנקלט לפני #1875; ערך שאינו בוליאני נדחה בקליטה (‏`server/library/images.py`). **מחיצת המערכת** — מה שכלל המקום הפנוי (‏`min_free_gb`, סעיף 2), כתיבת השם והתקנת הדרייברים שואלים עליו — נקבעת בכלל **אחד**, בסוכן (‏`system_part` / `system_partition` ב-`agent/lib/restore/diskfit.sh`) ובשרת (‏`server/library/minfree.py:system_partition`): (1) המסומנת `system: true`; (2) בלי סימון — מחיצת ה-`windows` **הגדולה ביותר** (מחיצת OEM/כלים קטנה, ‏C: מחזיקה את המערכת; ‏Vm: ‏3GB לפני 223GB); שתיים בגודל העליון, או אחת בלי `size_bytes`, הן **ספק**: הכלל מדווח "לא נבדק" ולא "לא נכנס" שגוי (עיקרון 5); (3) אין `windows` — ה-`linux` הראשונה על הפלטה. עד #1875 min-free בחר את ה-`windows` **הראשונה** על הפלטה, וה-`expand` את האחרונה — ו-Vm נדחה בכל דיסק ("יישארו רק 2.0 GB"). ‏`_mount_windows` מעגן את מחיצת המערכת ראשונה, ועדיין בודק `Windows\System32` לפני שהוא כותב (הראיה בשחזור); עד #1875 הוא עיגן לכתיבה (‏`remove_hiberfile`) את מחיצת ה-OEM לפני C:. **הכלל אינו משנה את `expandable`/`_expand_candidate`:** מה שנמתח נשאר כפי שהיה, ו-min-free מגדיל את מחיצת המערכת רק כשהיא זו שנמתחת (או, מאז #1898, מחיצה מכווצת שחולקת במקום — סעיף `shrunk_from_bytes`).
- **`system_source`** (‏#1896, הכרעת נדב 22/10, אופציונלי) — `"operator"` כשה-`system: true` **סומן ביד** באימג' ישן ולא בקליטה: שתי מחיצות `windows` בגודל העליון (או `linux` יותר מאחת, ‏#1899) ובלי סימון — ספק שהשרת והסוכן אינם מנחשים. המפעיל מסמן בקונסולה (‏`POST /api/console/images/<id>/system-partition`, ‏`{"index": N}`; ‏admin; ‏deploy — ממחשב הבנייה בלבד, דרך רשימת ההיתר של פורט הסוכן (‏`kiosk.KIOSK_CONSOLE_ROUTES`), **ורק אימג' שעוד לא סומן**; ‏400 בשם על מחיצה שאינה אחת המועמדות, על אימג' שאין בו בין מה לבחור, ועל סימון של הקליטה — **ראיה אינה נדרסת**; ‏409 באמצע סבב של האימג'), במסך מחשב הבנייה (אותו נתיב, בכניסה שלו) ובמסך המשכפל (‏`POST /api/v1/agent/cloner-round/system-partition`, סעיף 3 — **רק אימג' שעוד לא סומן**). ‏`ImageLibrary.record_system_partition` כותב ל-manifest.json עצמו **אטומית ועמיד** (‏`write_atomic`, ‏#1908): `system: true` ו-`system_source` על הנבחרת, ומוחק אותם מהשאר. המועמדות: ‏`minfree.system_candidates`; סימון של מפעיל אפשר לשנות מהקונסולה. ההכרעה עצמה (‏`system_partition` בשני התאומים) לא השתנתה — היא קוראת את `system: true`, מכל מקור.
- **`swap`** — מתועד במניפסט (אינדקס, GUID, `uuid`, מיקום וגודל) אבל **לא נשמר ולא משודר**: `file` ו-`sha256` הם `null`. הסוכן יוצר אותו מחדש ב-`mkswap` בשחזור. השרת מדלג עליו בשידור, בייצוא ובאימות. ה-`start_sector` שלו הוא תיעוד של המקור בלבד: מחיצת swap שנגררת אחרי המחיצה המורחבת **חוזרת בשחזור בזנב הכונן, בהיסט שונה מזה שבמניפסט** — אותו אינדקס, אותו `type_guid` ואותו `unique_guid`, ובגודל שהמניפסט מצהיר (עד יישור של עד 2048 סקטורים). ‏`/etc/fstab` שמפנה ל-`PARTUUID` ממשיך למצוא אותה. שני מסלולי השחזור — תחנה בודדת וחדר השיכפולים — מריצים את אותו `mkswap` בדיוק פעם אחת לכל כונן, אחרי שהטבלה נסגרה סופית (‏#49).
- **`uuid`** — ה-UUID של **מערכת הקבצים** (‏`blkid -s UUID`), להבדיל מ-`unique_guid` שהוא של רשומת ה-GPT. נרשם בקליטה לרשומת ה-swap, ומוחזר בשחזור ב-`mkswap -U`. בלעדיו `mkswap` ממציא UUID חדש בכל שחזור, ושורת ה-swap ב-`/etc/fstab` של מתקין דביאן — שמפנה ל-`UUID=` ולא ל-`PARTUUID=` — לא נפתרת, כלומר **ה-swap לא עולה** (‏#48). מניפסט ישן בלי השדה, או מחיצה שלא היה לה UUID, מקבלים `mkswap` רגיל עם UUID אקראי — בדיוק כמו קודם, בלי שגיאה.
- **`fs`** — `ntfs` / `vfat` / `ext4` / `btrfs` / `swap`. בוחר את `partclone.<fs>` בשחזור ואת כלי ההרחבה: `ntfsresize` / `resize2fs` / `btrfs filesystem resize`. **`fs` הוא גם השדה היחיד שקובע שמחיצה היא swap** — לא `role`, ולא היעדר `file` (‏#424). מכאן הכלל בשני הכיוונים: מחיצה עם `fs: "swap"` היא היחידה שמותר לה להגיע בלי `file`, וכל מחיצה אחרת שה-`file` שלה `null` או ריק היא **מניפסט פגום** — הקליטה פוסלת אותה בשמה, והשחזור נעצר עליה לפני שנגע בדיסק. הצירוף ההפוך — להסיק swap מהיעדר קובץ — שלח `mkswap` על מחיצת NTFS ומחק אותה.
- **`sha256`** — לכל קובץ מחיצה. נבדק בשחזור.
- **‏#2533 — מאיפה שדות ה-`readback_*` באים באימג' בפורמט 2:** מהאינדקס שהשרת גזר ואימת (`index_xxh64`, למעלה), ולא מקובץ `<file>.readback`, שאינו קיים עוד. `readback_chunks` = מספר החתיכות, ‏`readback_bytes` = אורך זרם הנתונים, ‏`readback_xxh64` = ה-XXH64 של העמודה השלישית של האינדקס — הרשימה ש-`GET …/readback/<n>` מגיש. המשמעות לסוכן לא השתנתה.
- **`readback_xxh64`, `readback_chunks`, `readback_bytes`, `readback_chunk_bytes`** (‏#1805, ‏#1864 — הכרעת נדב 20/10, אופציונליים) — הראיה **מהדיסק** אחרי הכתיבה, לעומת `sha256` שהוא ראיה מהזרם. **זרם הנתונים** = תוכן הבלוקים שבשימוש לפי סדר הבלוקים, בדיוק כפי ש-`partclone -r` כותב אותם: הזרם הפרוס של המחיצה (‏`zstd -dc`) בלי כותרת ה-`image_desc_v2` (‏110 בייט), בלי מפת הסיביות ו-ה-CRC-32 שלה (`(totalblock+7)/8` + 4 בייט) ובלי סכומי הבדיקה שבין הבלוקים (‏`checksum_size` בייט אחרי כל `blocks_per_checksum` בלוקים, ועוד אחד לשארית; ‏`checksum_mode` 0 = אין); מחיצה שנקלטה ב-`partclone.dd` — הזרם הפרוס כולו. הזרם נחתך לחתיכות של `readback_chunk_bytes` (‏4194304, ‏`RB_CHUNK` של fanout.c), ולכל חתיכה XXH64 (זרע 0) — **קובץ הרשימה** `<file>.readback` ליד קובץ המחיצה: שורה לחתיכה, 16 ספרות hex קטנות ו-`\n`. ‏`readback_chunks` = מספר השורות, ‏`readback_bytes` = אורך זרם הנתונים (‏`usedblocks × block_size`), ‏`readback_xxh64` = ה-XXH64 של **קובץ הרשימה עצמו** (מה ש-`fanout --xxh64 < רשימה` מדפיס). **מי כותב:** השרת (`server/agent/readbackhash.py`), מהאימג' שבספרייה — תהליכון רקע (ראו #1864 למטה); קודם הקובץ (אטומית), אחר כך המניפסט (‏`ImageLibrary.record_readback`); רשימה שאינה עקבית (שורה שאינה 16 hex, מספר שורות שאינו `ceil(bytes/chunk)`, בייטים מעל `size_bytes`) — לא נכתבת. מניפסט שהשדות בו והקובץ חסר או באורך שגוי (העברה, ייבוא) — הרשימה מחושבת שוב. ‏XXH64 בשרת: הקרנל (‏AF_ALG ‏`xxhash64`), ובלעדיו מימוש Python מבוקר (איטי, ביומן) — בלי תלות pip. **ראיה חיובית בכל שלב, אחרת אין ערך** (עיקרון 5): magic/גרסה `0002`/endianess/CRC של הכותרת, ‏`bitmap_mode` = ‏`BM_BIT`, ‏CRC-32 של המפה, ספירת הסיביות = `usedblocks`, אורך קטע הנתונים בדיוק (‏EOF במקום הצפוי), ו-`zstd` שיצא 0. **הכותרת היא קלט:** מפה מעל 2^31 בייט, בלוק מעל 64MiB, או בלוקים שאינם נכנסים ב-`size_bytes` — נדחים לפני שנקרא בייט אחרי הכותרת, והמפה נקראת במנות. יומן: `image_readback_derived` / `image_readback_underived`. **‏#1864 (ברזל 20/10):** ה-`zstd` ב-`nice -n 19 ionice -c 3`; התהליכון **מפנה את הדרך** (`server_busy`) — שידור שזורם, קליטה או שליחה ישירה שרצות/מאומתות, העברה בין אתרים, סבב פתוח של **אימג' אחר**: לא מתחיל ועוצר באמצע (כל 2ש'; מה שגובב נרשם; אינו כישלון; חוזר כל 30ש'). **הסדר:** אימג' שנפתח לו סבב/הפצה (`kick(image_id)`) ראשון — וסבב של **אותו** אימג' אינו עוצר אותו עד שהשידור מתחיל; אחריו לפי השימוש האחרון, מה שלא שומש בסוף, הקטן קודם. **בהפצה ישירה** (‏#715) מחשב הבנייה גוזר במעבר 1 את הרשימה מהאינדקס שחתך (`rb_capture_json`: העמודה השלישית של שורות האינדקס, והכותרת נושאת `chunks` ו-`data_bytes`; בלי קריאה נוספת של המחיצה, #4756) והמניפסט שהוא שולח נושא את ארבעת השדות — **בלי** הקובץ: מספיק לאימות מלא, ובמדגם המשכפלים אומרים "לא אומת". **`readback_sha256`** (צורה של לפני #1864 — SHA-256 של זרם הנתונים כולו) אינו מחושב עוד; הסוכן עדיין מכיר אותו (מלא בלבד). שדה חסר = **לא אומת** (לא "תקין"); ‏`schema` נשאר 1.
- **`scheme`** — תמיד `gpt`. אין MBR במערכת.
- **`sector_size`** — גודל הסקטור **הלוגי** של דיסק המקור בבייטים, כפי שנמדד בקליטה (‏`queue/logical_block_size`, ‏#670). כל `start_sector` ו-`size_bytes / sector_size` בטבלה הם סקטורים **ביחידה הזו**, ולכן הוא תנאי לשחזור ולא תיאור: **לפני `--zap-all` הסוכן מודד את היעד ב-`blockdev --getss` ומשווה** (‏#958). שוני — אימג' 512n על NVMe 4Kn, או להפך — הוא **סירוב בקול לפני בייט**, עם שני המספרים בשדה `error` של היעד: "האימג' נקלט מדיסק 512 בייט/סקטור; הדיסק הזה 4096 — לא ניתן לשחזר בלי המרה" (המרה — v2). יעד שגודל הסקטור שלו לא נקרא **נחסם גם הוא**, ואינו מונח כ-512 (עיקרון 5). מניפסט בלי השדה נקרא כ-`512` — לא הנחה אלא מה שכל קליטה לפני #670 כתבה קשיח; `schema` נשאר `1`. ובלי קשר ליעד, השחזור עצמו עדיין סופר ב-512 ולכן אימג' `4096` על יעד `4096` נדחה כ-`unsupported sector size` — 4Kn מקצה לקצה הוא v2.
- **`gpt_boot_code_base64`** (#2585, optional disk-level member, schema remains 1) — canonical RFC 4648 base64 of exactly bytes 0–439 of LBA0 on the source GPT disk (588 characters, no whitespace, one trailing `=`). Capture and local clone omit it when all 440 bytes are zero; direct send uses the capture manifest. After `apply_gpt` writes and verifies the new table, restore writes exactly those 440 bytes, flushes them and reads them back for byte-for-byte comparison. Bytes 440–445 and the protective MBR at 446–511 remain as written for the target disk. An absent field performs no boot-code read/write and retains the old restore behavior; an explicitly all-zero payload also writes nothing. Invalid encoding/length, failed or short reads, write failure or read-back mismatch fail the named drive. This preserves existing BIOS boot code; it neither runs `grub-install` nor repairs references to a BIOS boot partition moved elsewhere.
- **`disk_guid` ו-`unique_guid`** — ה-GUID של הדיסק ושל כל מחיצה **מהמקור**,
  ומשוחזרים כמו שהם (כולל אחרי הרחבה). ה-BCD של Windows מאתר את מחיצת
  המערכת לפי הזוג הזה — טבלה עם GUIDים חדשים היא `winload.efi 0xc000000e`
  על כל מחשב משוחזר. מניפסט ישן בלי השדות משוחזר עם GUIDים אקראיים,
  כבעבר — לינוקס לא מושפע (GRUB מאתר לפי UUID של מערכת הקבצים).
  - **אימג' Windows חייב `disk_guid`, והקליטה מסרבת בלעדיו** (‏#571).
    ‏disk_guid ריק אינו "אין צורך ב-GUID" אלא "הסוכן לא הצליח לקרוא אותו
    מ-`sgdisk -p`" — ושחזור עם GUID אקראי הוא #26 על כל כיתה. נתפס
    בקליטה ולא בשחזור (עיקרון 6): אימג' Windows בלי `disk_guid` אינו
    נכנס לספרייה מלכתחילה, במקום להידלג עליו בשקט ולהגיע ל-`done`.
    **לינוקס פטור** — הוא אינו קשור ל-`disk_guid`, ולכן נקלט בלעדיו
    כרגיל. ההבחנה היא לפי `os`: ‏Windows דורש, לינוקס לא.
    הפטור הוא על מניפסט **בלי** השדה (`null`/חסר); ‏`""` נדחה בבדיקת
    הפורמט של השרת בכל אימג'. ולכן מאז #1212 **הסוכן** אינו כותב `""`:
    ‏`sgdisk -p` שנכשל (לפי קוד היציאה שלו) או ערך שאינו GUID מכשילים את
    הקליטה בכל אימג', לפני הבייט הראשון ולא אחרי שכל הדיסק עבר ברשת.
    כך גם `type_guid` של כל מחיצה: ‏`sgdisk -i` שנכשל או סוג שאינו GUID
    מכשילים את הקליטה. בשחזור, ‏`sgdisk -p` שנכשל בקריאה החוזרת של
    `disk_guid` או ערך שונה הם כשל של היעד עם הסיבה בשדה `error`.
  - **`unique_guid` נבדק בסוכן, משני הצדדים** (‏#1212). בקליטה: ‏`sgdisk -i`
    שנכשל, או ערך שאינו GUID, מכשילים את הקליטה בכל אימג' (כשהקריאה
    נכשלת גם סוג המחיצה לא נקרא, ואין ממה לגזור "אינו Windows"). מחיצה
    ש-sgdisk לא הדפיס לה GUID מכשילה אימג' Windows, ובאימג' שאינו
    Windows נרשמת `""` כבעבר, עם שורה ביומן — אותו פטור כמו `disk_guid`,
    ואותה הבחנה מתפקידי המחיצות. בשחזור: אחרי כתיבת הטבלה, וגם אחרי
    הרחבה, ‏`verify_table` קורא בחזרה את ה-GUID של כל מחיצה שיש לה ערך
    במניפסט ומשווה (בלי תלות ברישיות). אי-התאמה או קריאה שנכשלה הן כשל
    של היעד, עם הסיבה בשדה `error`. מחיצה בלי ערך במניפסט אינה נכשלת,
    ונרשמת ביומן "not checked".
- **`attrs`** — 16 ספרות ההקסה של דגלי רשומת ה-GPT מהמקור. הן נכתבות
  מחדש בכל יצירת מחיצה ובהזזת הזנב; שדה חסר במניפסט ישן משאיר את ברירת
  המחדל של `sgdisk`. כך מחיצת Windows Recovery נשארת מוסתרת ואינה מקבלת אות כונן.
- שדה לא ידוע — **מתעלמים ממנו**, לא נכשלים. `schema` עולה רק בשינוי שובר.

### הספרייה על הדיסק

**ליד כל קובץ מחיצה של אימג' בפורמט 2 יושב האינדקס שלו, `<file>.idx`** (סעיף 7) — אחרי שהשרת גזר אותו ואימת אותו מול `index_xxh64`. הוא **אינו** חלק ממה שמעתיקים: העברה בין אתרים, ייבוא וגיבוי מעתיקים את `manifest.json` ואת קובצי המחיצות, והיעד גוזר את האינדקס מחדש ומאמת אותו מול המניפסט. קובץ `<file>.readback` (‏#1864) **אינו קיים עוד** באימג' בפורמט 2: רשימת ה-readback היא העמודה השלישית של האינדקס.

הדיסק הוא מקור האמת (עיקרון 3): **אימג' הוא תיקייה תחת שורש ספרייה שיש בה `manifest.json`**, וה-`id` שבתוכו הוא המזהה — לא שם התיקייה. השורש הוא `--images` (המיקום `loc_local`) וגם תת-תיקיית `images/` בכל מיקום מחובר אחר (#1066, סעיף 24). מכאן ארבעה כללים שהשרת נשען עליהם (‏#71):

- **שם שמתחיל בנקודה הוא אזור עבודה של השרת, לא אימג'** — קליטה ל-`.capture-<task_id>`, ייבוא ל-`.import-<token>` (אסימון לכל ייבוא, כדי ששני ייבואים במקביל לא ימחקו זה את אזור הביניים של זה), העלאה מהקונסולה לקובץ `.upload-<token>.upload` (‏#1737; עד אז `tmp*.upload` בלי נקודה), ומשיכה מהמשני ל-`.incoming/<image_id>`. ‏**סחיפה** (‏`work_areas.sweep`, בעלייה ופעם ביום — ‏#88, ‏#1737): ‏`.capture-*` של משימה במצב סופי — מיד; ‏`.capture-*` בלי שורת משימה, ‏`.import-*`, ‏`.upload-*.upload` ו-`.incoming/<id>` בלי משיכה פעילה — רק אחרי 24 שעות שבהן **אף קובץ בעץ** לא נכתב; משימה פתוחה או ממתינה לאימות, ומשיכה פעילה — לעולם לא. שם בלי נקודה בהתחלה לא נבדק כלל. מה שמונח שם עדיין לא אומת, והספרייה מדלגת עליו בכל קריאה: לא ברשימת הקונסולה, לא נמשך ב-API ולא מועמד ב-`allowed_images`. אזור העבודה יושב **בתוך** השורש כדי שהכניסה לספרייה תהיה `rename` באותה מערכת קבצים ולא העתקה של עשרות ג'יגה.
- **תיקייה שלא אומתה לעולם אינה נושאת `manifest.json`.** בייבוא המניפסט שוכב תחת `manifest.unverified` עד שכל ה-`sha256` נבדקו, ורק אז נכנס לשמו והתיקייה עוברת בשלמותה לשורש. ייבוא שנקטע — נפילת שרת, הפסקת חשמל — אינו משאיר על הדיסק תיקייה חלקית שמצהירה "כאן מונח אימג' תקין" (עיקרון 5).
- **התנגשות מזהים נדחית; היא לא מתמזגת ולא דורסת.** ייבוא של מזהה שכבר קיים בספרייה מוחזר כשגיאה (`400`, "אימג' עם המזהה … כבר קיים בספרייה"), הקיים נשאר כפי שהוא, והעותק שבאזור העבודה נמחק. הבדיקה נעשית פעמיים — לפני האימות ושוב **ברגע הכניסה**, כי האימות אורך דקות ותיקיית אימג' אינה חייבת להיקרא בשם המזהה. השרת אינו ממציא מזהה חדש לנכנס: המזהה הוא מה שסבב ומשימה מצביעים עליו. להחליף אימג' קיים — למחוק אותו קודם (חלון אישור עם כפתור אדום, סעיף 15) ואז לייבא.
- **מזהה ששתי תיקיות מצהירות עליו אינו מוגש כלל**, ושתיהן נרשמות ביומן השרת. אי אפשר לדעת מי מהן האימג', ו"הראשונה לפי מיון הנתיבים" היא הכרעה שקטה בין שני אימג'ים שונים — הכרעה שנפרסת על כיתה שלמה. התיקון הוא להסיר אחת מהן מהדיסק.
- **אימג' יודע `location_id`.** ברשימת הקונסולה (`GET /api/console/images`) נוספים `location_id` ו-`available`. מיקום `unreachable`/`disconnected` משאיר את האימג' ברשימה עם `available: false` ("לא זמין", לא "חסר"); סבב או קליטה על מיקום כזה → 409 בקול.

### מה הקונסולה מקבלת על אימג' — מגירת האימג' (‏#972)

- **`format_problem`, `format_reason`** ב-`GET /api/console/images` (‏#2533) — למה האימג' **אינו מופץ** בגלל הפורמט שלו: `format_problem` הוא `null` (מופץ), ‏`"legacy_format"` (אין `image_format: 2`) או `"index_mismatch"` (`index_error` במחיצה). `format_reason` הוא הנוסח להצגה — לאימג' ישן בדיוק **"פורמט ישן — יש לקלוט מחדש"**, ל-`index_mismatch` הסיבה עם מספר המחיצה, ואחרת `null`. הקונסולה מציגה את התווית ומכבה את כפתורי ההפצה; **השער הוא בשרת** (כל פתיחת הפצה מסורבת באותו נוסח), והקונסולה אינה גוזרת את ההכרעה בעצמה.

- **`GET /api/console/images/{id}`** (כל משתמש מחובר; על ‎:443 זה admin, כי `deploy` מקבל 403 על כל נתיב קונסולה, ‏#1073) — **המניפסט הציבורי**: המניפסט כפי שהוא על הדיסק, בלי אף מפתח שמתחיל ב-`_` (‏`_dir` ושאר השדות הפנימיים של הספרייה — נתיבי דיסק לא יוצאים לדפדפן). שדות לא ידועים עוברים כמו שהם, ו-`null` נשאר `null` (‏`used_bytes`, ‏`boot_ca`) — התרגום ל"לא נמדד"/"לא נגזר" הוא של הקונסולה. מזהה שאינו בספרייה → ‏404. **אינו** ב-allowlist של הקיוסק (‏`KIOSK_CONSOLE_ROUTES`), ו-`/api/v1/images/{id}/manifest` נשאר של הסוכן בלבד (#738) — שני נתיבים לשני צרכנים, ולא פתיחת `/api/v1` לקונסולה.
- **`last_scrub`** ב-`GET /api/console/images` — `{"ts", "state"}` של האימות החוזר האחרון (`POST /images/scrub` או `/images/{id}/scrub`), או `null` = **לא אומת מחדש מאז שנכנס לספרייה** (הכניסה עצמה אימתה כל sha256 — עיקרון 6). `state` הוא `intact` או `drift` (כמו בתשובת ה-scrub). נשמר בטבלת `image_scrubs` (שורה לאימג', האחרון דורס) — ב-DB ולא בקובץ, כי אין לו ייצוג טבעי כקובץ (עיקרון 3). **מחיקת אימג' מוחקת את השורה**: מזהה שחוזר (העלאה של אותו tar) הוא קבצים אחרים, ו"אומת" של הקודם אינו ראיה עליהם. התוצאה לפי קובץ (`files`) אינה נשמרת — היא בתשובת ה-scrub בלבד. **‏#1215:** האימות עובר על כל מיקומי האחסון שהספרייה מכירה, וכל אימג' נבדק בתיקייה שבה הוא נמצא בפועל. אימג' במיקום לא זמין מקבל בתשובת ה-scrub `state: "unavailable"` (בלי `files`), ו-`intact` של התשובה כולה הוא `false` — "לא הצלחנו לבדוק" אינו "תקין" (עיקרון 5). הוא **אינו נשמר** ב-`last_scrub`: זו אינה תוצאת אימות, והיא לא דורסת את התוצאה האמיתית האחרונה.
- **`GET /api/console/images/deleted`** (#3185, כל משתמש מחובר) — סיכום האימג'ים שנמחקו, מהחדש לישן, לשונית "נמחקו" בדף הספרייה. שורה לכל אימג' שנשמר לו סיכום (`brain_memory`, `image/<id>`, מקור `image_manifest`) ואינו בספרייה כרגע (מזהה שהועלה שוב אינו "נמחק"): `id`, `name`, `os`, `size_bytes` (הגודל הדחוס), `compression_ratio`, `min_target_bytes` (הדיסק הקטן ביותר שנכנס בו), `deleted_at`, `deleted_by`, `unreadable`. ערך שלא נמדד הוא `null` ולעולם לא 0 (כרך BitLocker אין לו יחס דחיסה); סיכום שאינו נקרא מוחזר כ-`{id, deleted_at, unreadable: true}` — "לא נקרא" אינו "לא נשמר דבר". אין בו זמן הכנה לשידור ולא תוצאת בדיקת אתחול (אין להם מקור בתצוגה שנדב אישר). 
- **`rounds_30d`** ב-`GET /api/console/images` — כמה סבבים השתמשו באימג' ב-30 הימים האחרונים, לפי `created_at`: כל שורה ב-`sessions` (סבב כיתה, סבב מהתחנה, משיכת יוניקאסט; כל מצב, כולל `failed`) **ועוד** כל סבב חדר ב-`room_rounds`. **גלי סבב החדר** — שורות `sessions` בקבוצת המשכפלים (`grp_CLONERS`) עם הקידומת `ROOM` — **אינם נספרים שוב**: סבב חדר של שלושה גלים הוא סבב אחד. `0` = נמדד ואין (הטבלאות אינן נמחקות); `null` = לפחות שורה אחת שחותמת הזמן שלה אינה נקראת כ-ISO עם אזור זמן, ואי אפשר לדעת אם היא בחלון — לא ספירה חלקית (עיקרון 5).

---

## 7. פורמט הזרם

מה עובר בפועל במולטיקאסט (מנוע החתיכות) וביוניקאסט. סעיף 1 מגדיר איך אימג' שמור בשרת; הסעיף הזה מגדיר איך הוא מגיע ליעד. זה הצינור שמחבר בין הקליטה, מנוע השיכפול והסוכן.

### הכלל המרכזי

**שידור אחד = קובץ מחיצה אחד, בייט-בייט כפי שהוא שמור בשרת.**

הזרם הוא בדיוק תוכן `pN.<role>.pcl.zst` מהמניפסט — פלט `partclone | chunkcut` שנוצר בקליטה (עד #2533: ‏`partclone | zstd`). השרת לא מפרק, לא עוטף ולא מוסיף כותרות. מה שמונח בדיסק של השרת הוא מה שעובר ברשת, והוא מה שה-`sha256` במניפסט חתום עליו.

### אימג' חתיכות — `image_format` 2 (‏#2533, ‏#2528)

עד #2533 קובץ מחיצה היה זרם zstd **אחד**: כדי להגיע לבייט ה-100GB היה צריך לפרוס 100GB, ולכן אי אפשר היה לבקש "את מה שפספסתי", להמשיך מאמצע כתיבה שנקטעה או לבדוק חתיכה אחת לבדה. בפורמט 2 **אותו קובץ, באותו שם**, בנוי מפריימים עצמאיים — ו-`zstd -dc` עדיין נותן את אותם בייטים בדיוק, ולכן הכותב הישן (`curl | zstd -d | partclone`, למטה) קורא אותו בלי שינוי.

```
מחיצת partclone:   [ פריים הראש ][ פריים חתיכה 0 ][ פריים חתיכה 1 ] … [ פריים חתיכה N-1 ]
מחיצה גולמית (dd):                [ פריים חתיכה 0 ][ פריים חתיכה 1 ] … [ פריים חתיכה N-1 ]
```

- **הראש** — הבייטים הראשונים של זרם partclone: כותרת `image_desc_v2` (110), מפת הסיביות (`ceil(total_blocks/8)`) וה-CRC-32 שלה (4). תמיד פריים אחד. הכותרת חייבת להצהיר `checksum_mode = 0` — הקליטה קוראת ב-`-a0` — כי גבול חתיכה הוא בייט של זרם הנתונים, בלי סכומי בדיקה ביניהם. מחיצה שנקלטה ב-`partclone.dd` (‏MSR, מערכת קבצים לא מוכרת, ‏BitLocker) — אין ראש.
- **זרם הנתונים** — כל מה שאחרי הראש: תוכן הבלוקים שבשימוש, לפי הסדר (בדיוק ההגדרה של הקריאה החוזרת, ‏#1805). **חתיכה k** היא הבייטים `[k × 4MiB, min((k+1) × 4MiB, data_bytes))` שלו; רק האחרונה יכולה להיות קצרה. גודל החתיכה — 4,194,304 — קבוע בפורמט 2. **אין הנחה ש-`block_size` מחלק את 4MiB**: גבול חתיכה יכול ליפול באמצע בלוק.
- **כל פריים** הוא פריים zstd תקני ועצמאי (בלי מילון), מצהיר `Frame_Content_Size` ונושא `Content_Checksum`. פריים אחד = חתיכה אחת. חלון של 4MiB לכל היותר בפריים חתיכה ו-8MiB בראש (רמות 1–19). אין בייט בקובץ שאינו שייך לפריים. רמת הדחיסה אינה חלק מהחוזה.
- **הפלט אינו תלוי במספר התהליכונים**: כל חתיכה נדחסת לבדה, בקריאה אחת. ההפצה הישירה נשענת על זה — הקריאה השנייה חייבת לתת את ה-`sha256` של הראשונה.

**האינדקס — `<file>.idx`**, טקסט ASCII, שורות `\n`, שדות מופרדים ברווח אחד, מספרים עשרוניים בלי אפסים מובילים:

```
IMAGESRV-IDX 2 <kind> <chunk_bytes> <head_bytes> <head_zbytes> <head_xxh64> <data_bytes> <chunks> <file_zbytes>
<offset> <zbytes> <xxh64>          ← שורה לכל חתיכה, לפי הסדר
```

`kind` — `partclone` או `raw` (ואז `head_bytes = head_zbytes = 0` ו-`head_xxh64` הוא `-`). `offset` / `zbytes` — מיקום הפריים בקובץ המחיצה ואורכו. `xxh64` — XXH64 (זרע 0, 16 ספרות hex קטנות) של תוכן החתיכה **הפרוס**; ‏`head_xxh64` — של הראש הפרוס. הפריימים רצופים: `offset` של חתיכה 0 הוא `head_zbytes`, כל `offset` הוא הקודם ועוד ה-`zbytes` שלו, והאחרון נגמר ב-`file_zbytes` = גודל הקובץ. `chunks = ceil(data_bytes / chunk_bytes)`. אינדקס שאחד מאלה אינו מתקיים בו — מסורב (`chunkformat.parse_index`).

- **מי בונה:** `chunkcut` בסוכן (`agent/chunkcut.c`; עומד במקום `zstd` בצינור הקליטה ובשתי הקריאות של הפצה ישירה — `capture_cut`, ‏`capturesink.sh`). הוא כותב את האינדקס ואת `<index>.xxh64` רק בסוף נקי; המניפסט נושא את ה-XXH64 (`index_xxh64`, סעיף 1), והאינדקס עצמו נשאר במכונה. בשמירת גרסה מ-VM (‏#1334) השרת חותך בעצמו (`chunkformat.cut`), באותו פורמט.
- **מי מאמת:** השרת, ברקע, מיד כשהאימג' נכנס לספרייה (`readbackhash.py` — אותו תהליכון שייצר עד #2533 את רשימת ה-readback, באותה עדיפות ובאותן השהיות): גבולות הפריימים מכותרות ה-zstd, ה-hash מפריסה של הקובץ כולו (כותרת partclone, ‏CRC של המפה, מניין הסיביות, סוף במקום, ‏zstd יצא 0), והצלבה — פריים אחד לחתיכה אחת. תואם ל-`index_xxh64` → ‏`<file>.idx` נכתב ו-`readback_*` נרשמים; רץ ומצא קובץ פגום, או אינדקס שאינו תואם → ‏`index_error`, והאימג' אינו מופץ; **לא רץ** (אין `zstd`, נהרג, השרת עסוק) → אין אינדקס ואין הכרעה.
- **`GET /api/v1/images/<image_id>/index/<partition index>`** — האינדקס המאומת, `text/plain`. אותו שער זהות כמו `…/readback/<n>` (סעיף 21). אין אינדקס מאומת (עוד לא נגזר, אימג' ישן, הפצה ישירה) — `404` `no_index`. מי שמוריד משווה את ה-XXH64 של מה שקיבל ל-`index_xxh64` שבמניפסט.
- **חתיכה בודדת:** `GET /api/v1/images/<image_id>/files/<file>` עם `Range: bytes=<offset>-<offset+zbytes−1>` — `206`, והגוף הוא פריים אחד שלם. נפרס לבדו; חייבים לצאת `min(4MiB, data_bytes − k×4MiB)` בייטים שה-XXH64 שלהם הוא זה שבשורת האינדקס (`chunkformat.chunk_problem`). **חתיכה שה-hash שלה אינו תואם אינה נכתבת** (עיקרון 4). הראש: `Range: bytes=0-<head_zbytes−1>`.
- **`GET …/readback/<n>`** (‏#1864) נשאר כמו שהוא לסוכן: העמודה השלישית של האינדקס, שורה לחתיכה, ו-`readback_xxh64` שבמניפסט הוא ה-XXH64 של הרשימה הזו.
- **קליטה שאינה בפורמט 2 אינה נכנסת לספרייה:** `PUT /api/v1/capture/<task_id>/manifest` מסרב (`400`, והמשימה `failed`) למניפסט בלי `image_format: 2` — סוכן מלפני #2533 — או שמחיצה עם קובץ בו אינה נושאת `index_xxh64` תקין.

### סדר סבב

1. הסוכן מושך את המניפסט המלא ב-HTTP (יוניקאסט, כל לקוח לעצמו) לפני תחילת השידור: `GET /api/v1/images/<image_id>/manifest`. קובץ מחיצה בודד (ליוניקאסט) נמשך מ-`GET /api/v1/images/<image_id>/files/<file>`.

**בכיוון ההפוך — קליטה:** מחשב הבנייה מעלה כל קובץ מחיצה ב-`PUT /api/v1/capture/<task_id>/files/<file>` (הגוף הוא הקובץ עצמו, בזרימה), ובסיום את המניפסט ב-`PUT /api/v1/capture/<task_id>/manifest`. השרת מאמת `sha256` של כל קובץ מול המניפסט לפני שהאימג' נכנס לספרייה — אימג' פגום נתפס בקליטה, לא מול כיתה.

**האימות ברקע (‏#1470, הכרעת נדב 16/10; ‏#1461):**

- **בהעלאה** השרת מגבב כל קובץ תוך כדי קבלה (כמו קודם, `{"ok": true, "sha256": …}` בתשובה) ו**רושם** את התוצאה ליד הקובץ באזור הביניים: `<file>.upload-sha256` (הקסה, ASCII). רשומה ישנה לאותו שם נמחקת לפני הבייט הראשון. **‏#1951 (הכרעת נדב 22/10):** לפני התשובה הקובץ עובר `fsync` (אחד לקובץ, בסוף ההעלאה שלו — לא לכל אצווה), וכך גם הרשומה ותיקיית הביניים. עד כאן `fsync` רץ רק בפרסום (#1813), וכיבוי קשיח באמצע האימות השאיר קובץ חלקי שהאימות שהתחיל מחדש דחה (‏QA-G49).
- **‏#1830 — קובץ ריק אינו ראיה:** ‏`manifest_problem` דוחה קובץ זרם בגודל 0 ("‏partition file is empty: <file> -- no bytes arrived"). זרם של partclone אינו ריק לעולם (כותרת ומפת סיביות גם למערכת קבצים ריקה; ‏partclone.dd נושא את המחיצה כולה), ו-sha256 של מחרוזת ריקה "תואם" כשלא הגיע דבר.
- **‏`PUT …/manifest` עונה `202`** ‏`{"ok": true, "image_id": "…", "state": "verifying"}` אחרי הבדיקות הזולות בלבד: מבנה המניפסט, שכל קובץ הגיע, ו**שה-sha256 שנרשם בקבלה שווה למניפסט** (בדיקה נוספת — היא תופסת שגיאת העברה, לא כתיבה פגומה לדיסק). אי-התאמה → ‏`400` ‏`"sha256 mismatch on <file> (the bytes the server received)"`; רשומה חסרה → ‏`400` ‏`"the sha256 computed while receiving <file> was not recorded -- the upload cannot be checked"` (עיקרון 5). המשימה עוברת ל-**`verifying`**, ‏`stage: verify`, ‏`verify_bytes: 0`, ‏`verify_total` = סכום הגדלים; יומן `capture_verifying`. הסוכן (‏`curl -f`) רואה הצלחה ומשתחרר.
- **הקריאה החוזרת** (עיקרון 6 — כל קובץ נקרא שוב מדיסק השרת ומגובב מול המניפסט) רצה בתהליכון רקע, **לא** על לולאת האירועים: עד #1461 היא רצה בתוך ה-PUT ושום בקשה — hello, דיווח, קונסולה — לא נענתה עד סופה. ‏`verify_bytes` מתעדכן בכל שנייה. עד שהיא עוברת האימג' יושב ב-`.capture-<task_id>`: לא ברשימה, לא נמשך, לא מועמד לשחזור.
- **עבר:** רשומות ה-`.upload-sha256` נמחקות, התיקייה עוברת לספרייה ב-`rename`, המשימה `done` (‏`verify_bytes = verify_total`), ויומן `capture_done` עם הבייטים והשניות של האימות. **נכשל** (אי-התאמה בקריאה החוזרת, מניפסט שלא נקרא, קריסה): ‏`failed` עם הסיבה (`"sha256 mismatch on <file> -- the file read back from the server disk differs from the manifest; the image did not enter the library"`), אזור הביניים נמחק, יומן `capture_failed`.
- **אין ביטול** למשימה `verifying` (‏`POST /tasks/<id>/cancel` → ‏409, כמו כל משימה שאינה פתוחה). אתחול באמצע — סעיף 3, הפיוס בעליית השרת.

**בדיקת מקום לפני הקליטה (‏#1248):** לפני שאלת הכיווץ ולפני כל כתיבה לדיסק,
הסוכן קורא ל-`POST /api/v1/capture/<task_id>/preflight` עם אותו
`X-Imagesrv-Task-Token` של ההעלאה ומאחורי אותו שער זהות. הגוף:
`{"partitions":[{"index":1,"used_bytes":123456789}]}` — **כל** המחיצות:
מערכת קבצים נמדדת בעיגון קריאה-בלבד (‏`ro,noload` ל-ext, ‏`ro,nologreplay`
ל-btrfs — עיגון `ro` לבדו עדיין משחזר יומן), מחיצה גולמית (‏`partclone.dd`)
נספרת בגודלה המלא, ו-swap נספרת אפס כי היא אינה מועלית. מדידה שלא נקראה
היא `null`, לעולם לא אפס מנוחש. **הסוכן מדווח עובדות; השרת מחליט.**

השרת מודד מקום פנוי **חי** ב-`ctx.library.root` — היעד שבו הקליטה באמת
נכתבת (‏`loc_local`, גם תיקיית ה-staging וגם האימג' הסופי) — ולא את דיסק
המקור ולא דגימת בריאות שמורה. התשובה:
`{"status":"ok|warning|refused|unchecked","reason":"…","used_bytes":…,"free_bytes":…,"location_id":"loc_local"}`
(הסכומים מספרים שלמים, או `null` כשלא נקראו). ‏**‏#1737: הרזרבה למערכת
(‏`disk_reserve.SYSTEM_RESERVE_BYTES`, ‏10GiB — ראו "רזרבה למערכת ותקרה לכל
מה שאינו אימג'") אינה מקום לקליטה.** תפוס + רזרבה > פנוי — **סירוב**;
תפוס×2 + רזרבה > פנוי — **אזהרה**, והקליטה ממשיכה (יחס הדחיסה אינו ידוע
מראש); שוויון לגבול האזהרה — תקין, שוויון לגבול הסירוב — אזהרה. המספרים
ב-GB עשרוני בנוסח `תפוס X GB · פנוי בשרת Y GB · נשמרים למערכת 10.7 GB`. ‏`unchecked` ("לא נבדק") נוקב בשם
המחיצות שלא נמדדו ו/או באחסון השרת, עוצר לפני הכיווץ, ואינו אותו מצב
כמו "נמדד ואין מקום" (עיקרון 5). ארבע ההכרעות חוזרות ב-HTTP 200; גוף לא
תקין — 400, אסימון חסר/שגוי — 401/403, משימה סגורה/לא קיימת — 404. כשל
תעבורה, 404 של שרת ישן או תשובה לא תקינה — סירוב `לא נבדק` בשמו, בסוכן.

סירוב נרשם כ-`failed` על המשימה בשרת ועובר במסלול שגיאת-היעד הקיים
לקונסולה ולגואי. אזהרה נרשמת ב-`error` של המשימה ושל היעד
והקליטה ממשיכה — ומשימה שהסתיימה מוצגת "הושלם עם אזהרה"; הגואי מציג
אותה בדיאלוג הכיווץ ובשורת המשנה של ההתקדמות.
הפצה ישירה (‏`CAPTURE_SINK=discard`) מדלגת על הבדיקה — היא אינה שומרת
אימג' בשרת. זו בדיקה נקודתית ולא שריון מקום: הטיפול ב-ENOSPC בזמן ההעלאה
נשאר הכרחי.
2. הסוכן כותב את טבלת המחיצות מהמניפסט: `sgdisk` לפי `partitions[]`, ואז `sgdisk -e` להזזת גיבוי ה-GPT לסוף הכונן. **טבלת המחיצות לעולם לא עוברת בזרם** — היא נגזרת מהמניפסט בלבד. אם יש מחיצה `expandable` והכונן גדול בלמעלה מ-1GiB ממה שהיא **וכל מה שאחריה** תופסות, הטבלה נסגרת כאן **במלואה**: כל מחיצה שיושבת אחרי המורחבת נמחקת ונבראת מחדש בזנב הכונן — באותו אינדקס, באותו גודל ובאותו סדר פיזי — והמחיצה המורחבת נמתחת עד תחילתן. הכול לפני שנכתב בייט, כדי ש-`mkswap` של שלב השידור ינחת על המקום הסופי בדיוק פעם אחת, וכדי שהזרם של מחיצה נגררת שאינה swap (‏`recovery`) ייכתב ישירות למקומה החדש. הרחבה שנכשלת באמצע חוזרת לטבלת המניפסט ומשחזרת בגודל המקורי.

   **הטבלה נקראת בחזרה מהדיסק לפני שנכתב בייט** (‏#51). כל פקודה שכותבת טבלה — ‏`sgdisk`, ‏`sgdisk -e`, ‏`blockdev --rereadpt` — נבדקת בקוד היציאה שלה, ואחריה כל אינדקס שבמניפסט חייב לחזור כ**התקן בלוקים** (`/dev/sdaN`). מספר המחיצות שחזרו חייב להשתוות למספר שבמניפסט; חסרה אחת — היעד `failed` בשמה, ואין שידור. הסיבה אינה תיאורטית: בלי הצמתים האלה `partclone -O /dev/sda3` יוצר **קובץ רגיל** ב-devtmpfs, כותב את המחיצה ל-RAM, יוצא 0 — וגם ה-`sha256` עובר, כי הוא נלקח על הבייטים שהתקבלו ולא על מה שיושב על הדיסק. ההרחבה בונה טבלה שונה, ולכן היא נקראת בחזרה שוב אחריה.
3. המחיצות נכתבות לפי סדר `partitions[]` במניפסט, אחת אחרי השנייה, במנוע החתיכות (למטה, "מנוע
   החתיכות"): המשכפל עובר למחיצה הבאה רק כשהקודמת שלמה בכל מגירה חיה שלו (`chunkrecv.sh`). ‏swap
   אינה משודרת — היא נבראת.

   **עד #3173** תיאר הצעד הזה את ההמתנה של udpcast בין מחיצה למחיצה (‏#957: ‏`--max-wait` /
   ‏`--start-timeout` של `udp-sender`, ‏`--start-timeout` / ‏`--receive-timeout` של `udp-receiver`, והטבלה
   שביניהם). הנתיב הוסר, ואיתו הדגלים והטבלה; התקרות של מנוע החתיכות בסעיף שלו ("הורדה שמתקדמת אינה
   שתיקה", "ה-watchdog של הסוכן").

   **שאלה פתוחה למפעיל עוצרת את השעון** (ברזל 17/10).
   עד #2044 זו הייתה שאלת ה-SMART (‏`send_held_smart` /
   ‏`send_hold_released`, ‏`smart_ask_expired`); השאלה הוסרה (סעיף 2, `ask`), והעצירה והתקרות נשארו, לכל שאלה למפעיל. במנוע
   החתיכות העצירה היא בהמתנה שהמקלטים יקשיבו (`listening`) לפני מעבר: שני השעונים שלה — עד הדיווח
   הראשון, ומהראשון — עומדים כל עוד חבר בגל ממתין לאדם (`ChunkEngine._wait_marks`).

   **כל שאלה למפעיל — אותה עצירה** (#2202, הכרעה 03/11; ברזל 25/10:
   שאלת חלוקת המקום עלתה 2 שניות אחרי `send_start`, והשולח של אז (udp-sender, עד #3173) יצא אחרי 180 —
   "אף מחשב לא הצטרף" — וכל המגירות "לא נכתב"). שאלות חלוקת המקום (#1898)
   ו-RAID (#1808) נשאלות על המסך בלבד; **אין שדה חדש**: השולח ממתין כל עוד
   לחבר בגל, שאינו במצב סופי ושנשמע ב-60 השניות האחרונות, יש `net_devices.prompt` (סעיף 2, `waiting_for`; ‏`server/rounds/
   prompt_hold.py`). זה חל על **כל** שאלה למפעיל, במכוון.
   היומן: ‏**`send_held_prompt`** (מי ממתין) ו-**`send_prompt_released`** (כמה
   זמן); ‏`send_held_smart`/`send_hold_released` אינם נכתבים עוד (#2044). המנוע כותב אותם כשהוא מחזיק מעבר על שאלה (#3470).
   התקרה נספרת מתחילת הגל (`ASK_HOLD_MAX_SECONDS` = ‏`WAIT_SMART_GUI_S` (1800) + 300,
   ‏`server/rounds/prompt_hold.py`; הסוכן מוותר ראשון); מעליה רק המכונה הזו
   נהיית `failed` ("המכונה עמדה על שאלה למפעיל 35 דקות מתחילת הגל — המכונה
   שוחררה מהגל"), ‏`prompt_hold_expired` ביומן. ‏`prompt` מתנקה ב-hello שהסוכן
   שולח כשהשאלה נגמרת; hello של פעימה שכבר היה בדרך יכול להגיע אחריו ולהשאיר
   אותו — אז ההחזקה נגמרת כשהמכונה שותקת 60 שניות.
4. אחרי המחיצה האחרונה: הגדלת מערכת הקבצים במחיצה שהורחבה (`ntfsresize` / `resize2fs` / `btrfs filesystem resize`) — החלק היחיד של ההרחבה שממתין לנתונים — ואז כתיבת שם ואתחול.

### מי מפרק את הדחיסה

**המקבל.** בגל של חדר השיכפול `chunkcast recv` פורס כל חתיכה (פריים zstd עצמאי), בודק אותה מול האינדקס
וכותב אותה בכל מגירה ("מנוע החתיכות", למטה). בשחזור ב-HTTP שאינו בחתיכות — הכותב הישן (`restore.sh`):

```
curl … | fanout (sha256, מונה) > fifo;  zstd -d < fifo | partclone.<fs> --restore --output /dev/<מחיצת היעד>
```

- הרשת (1G בכיתות) היא צוואר הבקבוק — זרם דחוס מכפיל את הקצב האפקטיבי פי ~2.5.
- עלות הפירוק מתחלקת על 30 לקוחות במקום להצטבר בשרת.
- הקובץ הוא פורמט partclone (מפת בלוקים תפוסים) — צריך partclone בצד הכותב בכל מקרה, אז אין רווח בפירוק מוקדם.

### חדר השיכפולים — כמה יעדים

המכונה מקבלת את הזרם **פעם אחת**: `chunkcast recv` אחד לכל המגירות שלה (`chunkrecv.sh`), ולכל יעד תור משלו (עד #3173: `fanout`, תור דחוס לכל יעד ו-`zstd -d | partclone` משלו). יעד שנכשל (כתיבה, flush, דיסק תקוע) → `failed` עם `error`, והשאר ממשיכים; יעד שפיגר מקבל את מה שחסר לו בהשלמה. **אסור לזרוק בלוק בשקט** — יעד שאיבד בייט אחד הוא יעד שנכשל, לא יעד שהצליח לאט.

### הפצה ישירה — המקור הוא מחשב הבנייה (‏#715)

אותו קובץ מחיצה, ממקור אחר: במקום השרת על קובץ מהספרייה, מחשב הבנייה משדר ב-`chunkcast send --stdin`
את `partclone | chunkcut` מהדיסק שלו (קריאה בלבד; ‏#2533 — אותו חיתוך של הקריאה הראשונה, בית-בית),
והשרת מתזמר (סעיף 3, `task.direct`; "הפצה ישירה במנוע החתיכות", למטה). המניפסט קיים
בשרת לפני הזרם (‏`PUT /api/v1/direct/<task_id>/manifest`) ומוגש למקבלים
כ-`GET /api/v1/images/live_…/manifest`; הבייטים עצמם **אינם עוברים בשרת**
ואינם נשמרים בו. סעיף "אימות" חל כמות שהוא — ה-`sha256` שבמניפסט הוא
של הקריאה הראשונה, וכל מקבל משווה אליו את מה שקיבל.

### מנוע החתיכות — המנוע היחיד (#2533, שלב 3; #3173)

**מנוע החתיכות הוא מנוע השידור היחיד** (#3173, נדב 21/11, לגרסת המכללה). udpcast (`udp-sender` /
`udp-receiver`) הוסר. אין מתג: ההגדרה `stream_engine` יצאה מההגדרות — `POST /api/console/settings` עם השדה
עונה 422 (`chunksend.RETIRED_HE`), ו-`GET /api/console/settings` אינו מחזיר אותו. ערך שנשמר בה בגרסה קודמת
אינו נקרא ואינו נמחק: שורת יומן אחת בעלייה (`stream_engine_retired`, `chunksend.note_retired`), ו-`engine_of`
מחזיר תמיד `chunk`. המנוע פועל בגל של חדר השיכפול (מהספרייה, ובהפצה ישירה #3161), ורק על אימג' בפורמט 2 (סעיף 1; `handoffs/format-spec-2533.md`).

**גל שהאימג' שלו עוד בלי אינדקס (#3137).** אימג' שנקלט זה עתה (או הועתק, יובא, סונכרן או שוחזר
מגיבוי בלי ה-`.idx`) עוד אין לו אינדקס ליד הקובץ. הגל של מנוע החתיכות **נשאר `open`** (המשכפלים
ממתינים כמו למגירות), והשרת גוזר את האינדקס **מיד**, בלי לפנות את הדרך לעבודה אחרת
(`server/rounds/indexprep.py`). מעבר הרקע (`readbackhash.fill`) שכבר גוזר את אותו אימג' ממשיך, והגל
ממתין לו: אימג' אחד אינו נפרס פעמיים במקביל (`readbackhash.claim`). הגל יוצא רק כשכל מחיצה עוברת את
התנאי שהמנוע בודק לפני הבייט הראשון.
- **‏`GET /api/console/room`**, ב-`round`: ‏**`preparing`** — לגל `open` שממתין: `{"state": "preparing",
  "percent": 0..99, "he": "מכין את האימג' לשידור, 42%"}`. האחוז משוקלל בבייטים הדחוסים של הקבצים שנגזרים.
  ‏`null` = הגל אינו ממתין לאינדקס. ‏`POST /api/console/room/start` מסורב ב-409
  באותו נוסח, והגל יוצא מעצמו כשההכנה מסתיימת.
- **גזירה שנכשלה** (קובץ שאינו מה שנקלט, קובץ חסר, פורס שנכשל): הסבב נכשל **לפני** שהגל יוצא,
  ‏`failed_reason` = "הכנת האימג' לשידור נכשלה — <הסיבה>. הגל לא יצא, ודבר לא שודר", ויומן `room_failed`.
- **התקרה:** ‏300 שניות ועוד שנייה לכל 10MB דחוסים של הקבצים שנגזרים (‏1.7GB נגזר ב-43 ש' במעבדת ה-VM,
  ‏14/11). אחריה הסבב נכשל: "הכנת האימג' לשידור לא הסתיימה תוך N שניות…".
- יומן: ‏`room_index_wait` (`<גל> <אימג'> parts=… bytes=… ceiling=…s`) כשההכנה מתחילה, ו-`room_index_ready`
  (`<גל> <אימג'> in Ns`) כשהיא מסתיימת.

**מה שונה.** עד #3173 `udp-sender` שלח פרוסה וחיכה שכל המקלטים יאשרו; מקלט איטי האט את החדר, ומקלט שותק
נזרק. `chunkcast send` (`agent/chunkcast.c`) אינו מחכה לאף אחד: מעבר אחד על כל החתיכות של המחיצה,
ואחריו **שלב השלמה** — רק מה שחסר, למי שחסר לו.

**שני קצבים בשולח, והאיטי מביניהם קובע בכל רגע:**

| דגל | מה הוא מגביל | מאיפה המספר |
|---|---|---|
| `--kbps` | הבתים בקו (דחוסים) | קצב הגל (`drive_rates.decide`; עד #3173 אותו מספר היה `--max-bitrate` של `udp-sender`) |
| `--write-kbps` | הבתים שהדיסקים נדרשים **לכתוב** (אחרי פריסה) | הדיסק האיטי ביותר שנמדד בבדיקת הכתיבה שלפני הזרם (`write_preflight.mbps`, ‏#1366) × 0.9. דיסק אחד שלא נמדד → הסף `writecheck_min_mbps`, שכל דיסק בגל עבר. ‏#3295: דיסק (לפי serial) שפיגר במעבר ראשון של גל חתיכות קודם (מתוך 50 האחרונים, ‏`wave_rates.stream.chunk.behind`, לפחות 60ש' ו-10^9 בייטים) **אינו נספר** (הכרעת נדב 15/11: "ההפצה בקצב של הדיסקים המהירים. האיטי מפספס חתיכות ומשלים אותן אחר כך"; `chunk_rate.write_history`; יומן `chunk_write_behind` עם `in=<הגל>`, פעם אחת לכונן בגל; **#3574:** הפורמט `<גל> "<serial>" check=<N>MB/s wrote=<N>MB/s in=<גל> <left_out|counted:all_behind>`, וה-serial הוא **מחרוזת JSON במירכאות** (`json.dumps`, בלי escape של עברית) ולא מילה: serial כמו `t10.ATA     APS-SL3N-512 ... SICSD40302WL` מכיל רווחים, ו-K3 (`waveeta._BEHIND`) קורא את השורה בחזרה; שורה ש-K3 אינו קורא נרשמת ב-`WARNING` עם שם האירוע, ואינה נבלעת). כונן בלי היסטוריה, או כש-`learned_rate_enabled` כבוי — נספר כמו קודם. כל הכוננים פיגרו — האיטי מכולם, כמו קודם, **אבל כונן שהיסטוריית הכתיבה שלו (`wrote` x 0.9) לא נמוכה מהקצב של הבדיקה האיטית ביותר בגל עמד בקצב, ונספר כמהיר, ורק הכוננים שמתחתיו אינם נספרים** (`ChunkEngine._slow_by_history`; ברזל 18/11, R1: APS שכתב 48MB/s ו-Samsung ששמר 248MB/s מגל ישן, שניהם "פיגרו" ושניהם נספרו, ו-K8 חתך את כל הגל לרצפה, 74MB/s, ל-1255 ש' במקום ~319; **מהירות ההתחלה** `--kbps` נגזרת מאותה קבוצה). רק כשאף כונן אינו בקצב — כולם נספרים והחתך נשאר (#3526). מה שהכונן כתב אינו תקרה לשידור; הוא נשמר לחיזוי **#3506 (K8, `chunk_rate.write_rate`, `ChunkEngine.write_rate`): בדיקת הכתיבה היא ההתחלה, לא התשובה.** כשבגל הקודם (`wave_rates.stream.chunk`: `write_kbps` = ה-`--write-kbps` של המעבר הראשון, `write_serials` = הדיסקים שבדיקתם קבעה אותו) הדיסקים הם אותם דיסקים בדיוק, הגל הסתיים ב-`send_done`, ובדיקת היום לא רחוקה ממנו (`probe_diff_percent`): **`CUT`** כשדיסק מהם פיגר (`behind`) -- **#3526: מדורג לפי החלק מהחתיכות של המעברים שפיגר בהם שהמקלט דילג עליהן** (`chunk_pass_counters.skipped_json`, מעבר 1, בראיה `previous.skipped`; החלק = דולגו / (דולגו + עמידות), ‏`chunk_rate._lag`): קצב הגל x (1 - החלק) x 0.9; **מתחת ל-`BEHIND_PERMILLE` (1‰ = `LOSS_PERMILLE`, ‏3 חתיכות מתוך ~18,250 בברזל 16/11) -- `HOLD` עם `behind_negligible`, לא `CUT`**; בלי ספירה -- מה שכתב x 0.9 אם הוא מתחת לקצב, ואחרת **צעד אחד למטה** (`write_step_percent`) עם `drive_behind_unmeasured`, לא 25% שלא נמדדו; **`RAISE`** (בצעד של 10%, עד מה שדיסק מהם הוכח שכותב כשפיגר) כשכולם עמדו בקצב (`lost_chunks` נמדד) **וגם** השולח ישן ל-`--write-kbps` (`paced_ms.disk`) לפחות 25% מהמעבר הראשון, **`HOLD`** בכל מקרה אחר (לא נמדד, או שהתקרה לא החזיקה את השולח), ו-**`PROBE`** (= הקצב שבשורה הזו) כשאין גל קודם, הוא ישן (12 שעות), או שהדיסקים אחרים. **#3520: מה שהכונן כתב כשפיגר הוא הוכחה לתקרה רק מגל שהאבדן שלו נמדד ואינו מעל `LOSS_PERMILLE` (1‰, האבדן שמוריד את קצב הגל; בגל עם אבדן הבתים החסרים הם חתיכות שלא הגיעו ולא דיסק איטי), וההוכחה נגמרת אחרי `REPROBE_WAVES` (3) גלים נקיים שאחריה שבהם הכונן היה והחזיק את התקרה ומעלה: הלולאה עולה שוב (`RAISE`), וכונן שמפגר שם הוא ההוכחה החדשה (`chunk_rate.sustained`).** **#3530: גם "פיגר" אינו מספיק להוכחה.** גל שהחתיכות שדולגו בו עבור הכונן הן מתחת ל-`BEHIND_PERMILLE` מהחתיכות של המעברים שפיגר בהם (אותו סף ואותו חישוב כמו בחיתוך, `_behind_share`; בברזל 16/11: 3 מתוך ~18,250) הוא גל שהכונן **עמד בו** -- הוא אינו הוכחה, ונספר כגל שעמד בקצב לספירת `REPROBE_WAVES`; וגל שמעל הסף אבל השולח ישן ל-`--kbps` (`paced_ms.wire`) יותר מ-`server_io.SENDER_ASLEEP_MAX` (25%) מהמעבר הראשון אינו הוכחה ואינו נספר בכלל (`_lag_proof`, `_sender_limited`): הבתים שהכונן עשה עמידים בו הם הקצב של השולח. שינה ל-`--write-kbps` עצמו (`paced_ms.disk`) אינו הגבלה: זו התקרה שהתקרה הנלמדת שייכת לה. גל שלא נמדד -- אין שורת `chunk_pass_counters` שספרה את החתיכות שדולגו (או שקריאתה נכשלה, או שהספירה 0 למרות ה-`behind`), או שאין `paced_ms` -- **אינו הוכחה ואינו נספר** גם כגל שהכונן עמד בו (עיקרון 5: "לא הצלחנו לבדוק" אינו תקרה): ההחלטה שקראה אותו רושמת אותו בראיה, ב-`ceiling_unmeasured` (`session_id`, `serial`, `why` = `skipped_not_counted` / `sender_not_measured`). בלי זה, שולח שהוציא פחות מה-`--write-kbps` קבע את הקצב שלו כתקרת הכונן והוריד את הגל הבא אליה (נעילת איטיות, כמו #3520 ו-#3525). כל החלטה היא שורה ב-`brain_decisions` (K8, `WAVE_WRITE_RATE`, `enforce`) עם הראיה, ואם הלולאה שינתה את הקצב -- שורת היומן `chunk_write_rate` אומרת זאת. הצעד (10%) והסף (25%) הם קבועי פתיחה, לא נמדדו על ברזל. |

בשולח הישן (udpcast, עד #3173) לא היה צורך במספר השני: מקלט שלא הספיק לכתוב עיכב את השולח. כאן אין מי שמעכב, ורצף
אפסים הוא חבילה אחת לחתיכה של 4MiB.

**החבילות (UDP, מולטיקאסט, כל המספרים big-endian).** כותרת של 16 בתים בכל חבילה: קסם `ISC1` (4),
סוג (1), **גרסת הפרוטוקול** (1; היום `1`, ‏`CC_VERSION`), אינדקס המחיצה (2), מספר הסשן (8). חבילה של הסשן
שלנו בגרסה אחרת — שרת ואימג' סוכן משתי גרסאות — אינה נלקחת ואינה נספרת כזרם; המקלט אומר זאת בשמו ביומן
הסוכן. (עד 13/11 הבית הזה היה "דגלים", תמיד 0.)

| סוג | גוף | מתי |
|---|---|---|
| 1 הכרזה | מספר המעבר (4), מספר החתיכות (8), ה-XXH64 של האינדקס (8) | לפני הנתונים, ופעם בשנייה |
| 2 נתונים | מספר החתיכה (8), אורך הפריים הדחוס (4), מספר החבילה בחתיכה (4), ואחריהם עד 1,440 בתים של הפריים | כל חתיכה, חבילה אחרי חבילה |
| 3 סוף מעבר | מספר המעבר (4), כמה חתיכות נשלחו (8), ה-XXH64 של האינדקס (8) | בסוף המעבר, חוזר במשך 2 שניות |

רשימת החתיכות של מעבר השלמה עוברת לשולח **בקובץ** (`--chunks-file`), לא כארגומנט: 20% חוסר מפוזר
במחיצה גדולה הם אלפי טווחים, מעל מה שארגומנט אחד מחזיק (E2BIG).

**אין חבילת בקשה ב-UDP.** מקלט מתעלם מחבילה שמספר הסשן או המחיצה שלה אינם שלו, ומחבילת נתונים
שאורך הפריים שבה אינו האורך שבאינדקס. הכרזה שסותרת את האינדקס שבידו נרשמת ונזרקת (חבילה מזויפת
אחת אינה עוצרת מקלט); אם אף חתיכה של אותו זרם לא תאמה, המקלט יוצא 7 ואומר זאת.

**מה המקלט מאמין לו.** רק לאינדקס, ורק אחרי שה-XXH64 שלו שווה ל-`index_xxh64` שבמניפסט. הסוכן
מוריד אותו ב-`GET /api/v1/images/<id>/index/<n>`, ואת פריים הראש (מפת הסיביות) ב-`Range` על קובץ
המחיצה. ה-hash של חתיכה אינו עובר במולטיקאסט.

**מתי חתיכה נכתבת, ומתי היא "עמידה"** (`chunkcast recv` וגם `chunkcast apply`):
1. הפריים שלם, נפרס בדיוק לאורך החתיכה, וה-XXH64 של התוכן הפרוס שווה לשורה שלה באינדקס —
   **לפני** שבית אחד נכתב. חתיכה שלא תאמה אינה נכתבת ונשארת חסרה (עיקרון 4).
2. היא נכתבת למקומה: דרך מפת הסיביות של partclone, או בהיסט `k × 4MiB` במחיצה גולמית.
3. `fdatasync` על היעד הצליח, והחתיכה נכתבה לפני שהוא **התחיל**. flush שנכשל מכשיל את היעד, בשמו.

**מגירה שהפסיקה לקבל כתיבות נכשלת לבדה**, כמו ב-`fanout` (#674, #1796): יעד שכתיבה או flush שלו לא
חזרו בתוך זמן ההמתנה לדיסק (120 שניות כברירת מחדל, ניתן לשינוי בהגדרה `drawer_disk_wait_seconds`)
נכשל בשמו ואינו מעכב את שכניו. `agent/chunkcast.c:cc_recv` ו-`agent/chunkcast.c:cc_apply` קוראים את
`CHUNKCAST_WRITE_STALL_MS` ומשתמשים ב-`cc_watch` וב-`cc_drain` כדי לוותר על יעד שכתיבתו או ה-flush שלו נתקעו.
המקלט כותב את הפסק ויוצא בלי להמתין לתהליכונים של יעד שסומן כתקוע. **זהות הדיסק** (`assert_target`:
serial, ‏WWN, גודל — #2434) נבדקת בסוכן לפני **כל** מעבר וכל הורדה, לא פעם אחת למחיצה, ו"בטל דיסק זה"
(#1386) מבוצע באותן נקודות.

רק אז היא נכנסת לקובץ המצב של המקלט (`$RUN_DIR/chunk/pN.state`, ב-RAM בלבד) ומשם לדיווח. **הקריאה
החוזרת מהדיסק אחרי הכתיבה** (#1805) אינה חלק מהמקלט: היא נשארת השלב של `readback.sh`, ורצה גם
במסלול הזה (מדגם או מלא, לפי `readback_mode`).

**`POST /api/v1/agent/chunk-pass` — ההתייצבות וההשלמה.** אותו שער זהות כמו `progress`, ורק לחבר
בסבב שבגוף (אחרת 403 `not_member`).

```json
{ "mac": "aa:bb:cc:00:00:21", "session_id": "ses_…", "part": 3, "pass": 1,
  "state": "ended", "durable_seq": 4,
  "targets": [ { "serial": "S1", "write_mbps": 142, "failed": false,
                 "durable": [ { "part": 3, "ranges": [[0, 8811], [8815, 9000]] } ] } ] }
```

| שדה | משמעות |
|---|---|
| `state` | `listening` — המקלט מאזין למעבר `pass`; `ended` — המעבר (או ההורדה) נגמר אצלו; `fetching` — ההורדה שלו (`fetch`) עוד רצה, ואלה הטווחים שנעשו עמידים מאז. `fetching` אינו שאלה: התשובה היא `wait`, והסוכן אינו פועל לפיה -- **חוץ מ-`hold` ו-`fail` (#2023, רק כש-`brain_drawer_hold` = `on`, ראו למטה)** |
| `targets[].durable` | הצורה של חוזה הפורמט 9.1: טווחים סגורים, ממוינים, בלי חפיפה ובלי צמודים. **דלתא**: רק מה שנעשה עמיד מאז ההודעה האחרונה שהשרת אישר בערוץ הזה (סעיף 4, "דלתא ממוספרת"), ולכל היותר 30,000 טווחים בהודעה לכל המגירות יחד. יעד שאין לו חדש אינו נושא את השדה. דיווח שאינו בצורה הזו נדחה כולו (400 `bad_durable`) ואינו "מתוקן". השרת מאחד בלבד: היומן אינו מתכווץ |
| `durable_seq` | המספר האחרון שהשרת ענה למכונה הזו בערוץ `pass` של הסבב (0 בהתחלה). נשלח בכל הודעה, גם בלי טווחים |
| `durable_more` | `true` = זו **חתיכה** של דיווח ארוך, ועוד חתיכות אחריה. השרת רושם את הטווחים ועונה `wait`; המצב של המכונה (`listening` / `ended`) וההכרעה מחכים לחתיכה האחרונה, שאינה נושאת את השדה. הסוכן שולח את החתיכה הבאה מיד |
| `targets[].write_mbps` | מה שנמדד בבדיקת הכתיבה שלפני הזרם, או חסר |
| `bad_chunks` | Optional on an ended receive pass. Zero-based chunk IDs the receiver rejected against the partition index and never verified during that pass. Omission supplies no evidence of rejection. An ID shared by the receivers that ended the current pass aborts the wave with the image, partition and chunk in its failure reason when those receivers have at least two distinct disk serials, none of their disks reports the chunk durable, and no other live receiver of the wave is still missing its `ended` report (#4154: it may hold the chunk; the repair plan decides). The agent sends at most `CHUNK_BAD_MAX` (default 4096) IDs, ascending (#4155). |
| `bad_chunks_total` | Optional, only with `bad_chunks`, only when the list was cut: the number of distinct rejected IDs. Larger than `len(bad_chunks)` means the server saw a subset of the rejections (it logs a warning). A cut list can delay a source verdict, never invent one. |
| `fetched` | (‏#3112, רק ב-`fetching`) כמה חתיכות עמידות עכשיו על הדיסקים של ההורדה, לפי קובץ המצב של `chunkcast apply` עצמו (סכום על המגירות). חסר = לא נקרא — לעולם לא 0 שממציא "לא זז". השרת סופר גידול שלו כהתקדמות (למטה) |
| `received` | (‏#3149, רק ב-`fetching`) כמה חתיכות `chunkcast apply` **לקח מהזרם** — נבדקו מול האינדקס ונמסרו לכותבים — עמידות או לא: המספר שהוא עצמו כותב ל-`<state>.taken` (פעם ב-100 מילישניות כשהוא משתנה). **ראיית חיים בלבד**: אינו נכנס ליומן, אינו נספר כעמיד, ואינו נוגע בקצב של "הורדה שמטפטפת". נחוץ כי flush על דיסק איטי מעכב את `fetched` דקות, ובזמן הזה הורדה חיה נראתה תקועה. חסר = לא נקרא (סוכן ישן, או קובץ שלא נכתב) — לעולם לא 0 שממציא "לא זז". הדיווח הראשון יוצא ברגע שיש מה להגיד, לא אחרי ההפסקה בין שני דיווחים |
| `targets[].failed` | הסוכן עצמו הכשיל את היעד |
| `targets[].skipped` | (‏#3141/#3170, רק ב-`ended` של מעבר `receive`) כמה חתיכות **הגיעו** למחשב במעבר הזה והמקלט ויתר עליהן **לדיסק הזה**, כי התור שלו היה מלא ("the drive was behind"). ‏`chunkcast` כותב אותו בשורה `skipped <node> <n>` לכל יעד, לפני `pass <word>`; הסוכן מעביר אותו מ-`recv.out` של המעבר שזה עתה נגמר. ‏`0` הוא ראיה ("הדיסק לא פיגר"); **חסר = לא נאמר** (סוכן ישן, פלט שלא נקרא, `listening`, ‏`fetching`, או `ended` של הורדה) — לעולם לא 0. השרת מבחין בעזרתו בין דיסק איטי לבין חבילות שלא הגיעו (למטה) |
| `stray` | (‏#1079/#2485, ברמה העליונה, רק ב-`ended`, ורק כש-`session.chunk.source` נאמר) כמה חבילות **הגיעו למקלט מכתובת מקור שאינה של השרת** במעבר הזה ונזרקו לפני שנקרא מהן דבר (‏`chunkcast recv --from`). ‏`chunkcast` אומר אותו בשורה `stray <N>` אחרי `abandoned <N>`, והסוכן מעביר אותו מאותו קובץ ש-`skipped` עובר בו (`chunk_stray_json`, ‏`chunkgate.sh`), ולכן גם `ended` של הורדה אינו נושא אותו. ‏`0` הוא ראיה; **חסר = לא נאמר** (אין `source`, סוכן ישן, `listening`, ‏`fetching`) — לעולם לא 0. השרת רושם אירוע `chunk_stray_source` ביומן כשהמספר של (מחיצה, מחשב, מעבר) גדל מעל 0, וכותב אותו פעם אחת גם כשההודעה חוזרת. חבילה זרה אינה נכתבת בשום מקרה: גם מקור מזויף נתקל ב-XXH64 מול האינדקס |

התשובה: `{"ok": true, "action": …, "durable_seq": N}` — המספר הבא: מה שנשלח הוא של השרת. כשהשרת
אינו יכול למקם את ההודעה (המספר שבה אינו המספר שבידיו) התשובה היא `{"ok": true, "action": "wait",
"durable_seq": N, "durable_full": true}`: **דבר ממנה לא נרשם ודבר לא הוכרע** — אין הכרעה על יומן שאולי
חסר בו משהו — והסוכן שולח הכול מחדש, מיד, ואז שואל שוב.

| `action` | מה הסוכן עושה |
|---|---|
| `receive` + `pass` | מפעיל מקלט למעבר הזה (גם התשובה ל-`listening`). בתשובה ל-`listening` יכול להופיע `"held": true` (#2388): השולח מחזיק עכשיו את המעבר הזה לשאלה פתוחה למפעיל במחשב **אחר** (#2202). מקלט שהמעבר הראשון שלו לא הגיע (`pass no-stream`) מאזין שוב, ונכשל ב"הזרם לא הגיע" אם התשובה ל-`listening` החוזר אינה `held` — או שאין תשובה. ההחזקה עצמה תחומה בשרת (`ASK_HOLD_MAX_SECONDS`, ‏`prompt_hold.py`) |
| `wait` + `poll` | עוד לא כל מי שחי דיווח. שואל שוב. להמתנה יש תקרה בסוכן. עם `"whole": true` — כל המגירות של המחשב הזה שלמות; עם `"others": true` — המחשב דיווח `ended` על הסבב הנוכחי, והשרת מחכה לאחרים לפני שיתכנן (למשל להורדה ארוכה של מחשב אחר). בשני המקרים ההמתנה היא למחשבים **אחרים**: הסוכן אינו סופר אותה מול התקרה, ואינו מכשיל מגירות בגלל מחשב אחר |
| `fetch` + `pass` + `ranges` | מוריד את החתיכות האלה בעצמו (`chunkfetch.sh`): **`curl` אחד** שמקבל את כל הטווחים כקובץ הגדרות — בקשת `Range` לכל טווח על קובץ המחיצה, לפי ההיסטים שבאינדקס, על **חיבור אחד** — ו-**`chunkcast apply --chunks-file` אחד** שקורא את הפריימים בסדר (אותו שער: hash לפני כתיבה, flush לפני "עמיד"). ה-flush וקובץ המצב הם לפי זמן (`--sync-ms`), לא לפי חתיכה; מגירה שהכתיבה אליה אינה חוזרת נכשלת לבדה אחרי אותה תקרה של המקלט. תוך כדי ההורדה הסוכן מדווח `fetching` (למעלה) לכל היותר כל 20 שניות, ורק כשמשהו חדש עמיד |
| `done` | המחיצה שלמה אצל כל מי שחי. **הסוכן בודק גם בעצמו** שלכל מגירה חיה יש את כל החתיכות; מגירה שלא — נכשלת בשמה, ואינה נחתמת על סמך המילה של השרת |
| `closed` | הגל נסגר או נכשל |

**HTTP במקביל לזרם (B5, #3064) -- `fetch_parallel`, כבוי כברירת מחדל.** התשובה ל-`listening` יכולה לשאת
`"fetch_parallel": {"ranges": [[a, b], ...]}`: B5 (`server/brain/parallelhttp.py`) החליט OPEN -- הדיסק אינו מה שמעכב את הזרם -- והחתיכות
האלה יורדות מהשרת ב-HTTP **בזמן** שהזרם רץ, לאותה מגירה. הטווחים סגורים, בסדר עולה ובלי חפיפה. **בלי המילה הזאת הסוכן לא מוריד דבר
במקביל, והוא לא מחפש אותה בשום מקום אחר.** והסוכן מבצע אותה רק עם `CHUNK_PARALLEL=1` (ברירת המחדל 0; כל ערך אחר = כבוי):

- `chunkfeed.sh` (`chunk_feed_prepare`, לפני `chunkcast recv`): FIFO אחד למעבר (`$CHUNK_DIR/feed.fifo`) ו-`--feed <fifo> --feed-chunks
  <list>` ל-`recv`. אחרי התשובה (`chunk_feed_start`): הרשימה נכתבת שלמה ב-rename, **ואז** `curl` אחד (אותו קובץ הגדרות של `chunkfetch.sh`:
  בקשת `Range` לכל טווח על חיבור אחד) כותב ל-FIFO בסדר עולה.
- `chunkcast recv --feed FIFO --feed-chunks FILE`: ה-FIFO נפתח בקריאה-וכתיבה **בהתחלה**; הרשימה נקראת **כשהבית הראשון מגיע** (ההחלטה באה
  אחרי `listening`). תהליכון אחד (`cc_feeder`) קורא את כל הבתים של כל פריים בסדר האינדקס (גם של חתיכה שלא נחוצה), בודק אותו כמו כל חתיכה
  (אורך, XXH64, ו-BLAKE3 כשיש רשימה), ומכניס לתור של הכותב של כל מגירה שחסרה לה החתיכה -- **רק כשהתור ריק מחציו** (`CC_QCAP/2`), כדי
  שלזרם יהיה תמיד מקום. התהליכון **אינו כותב לדיסק**: כותב יחיד לכל מגירה. חתיכה נתפסת (`inflight`) לפני שהיא נקראת לחוצץ, ולכן הזרם וה-HTTP
  אינם כותבים אותה פעמיים (העותק של הזרם נזרק בסופו, ונספר ב-`skipped`).
- שורת stdout אחת בסוף המעבר, אחרי `rxstats`: `feed <word> <taken> <skipped> <bad>`. `word` = `ended` (הרשימה נגמרה) · `idle` (אף בית לא הגיע)
  · `bad-chunk` (חתיכה לא עברה אימות: ההזנה נגמרת, מה שאחריה אינו נאמן, והזרם ממשיך) · `bad-list` (הקובץ אינו רשימת טווחים) · `stalled` (אחרי
  שהתחיל, אף בית `--stall-s` שניות) · `stopped` (המעבר נגמר קודם). `taken` = חתיכות שעברו אימות והוזנו, `skipped` = נקראו ולא נחוצו, `bad` = נדחו.
  **אין שורה = לא הייתה הזנה** (לא `0`). מה שלא הגיע נשאר חסר, ושלב ההשלמה מביא אותו כמו תמיד.
- **ה-verifiers של המקלט (#3518).** אימות החתיכות (פריסת zstd, XXH64, ו-BLAKE3 כשיש רשימה) נעשה ב-**N threads** מתור אחד:
  `CHUNKCAST_VERIFIERS` (1..8; ערך אחר = ברירת המחדל) או מחצית הליבות שהתהליך רשאי לרוץ עליהן (`sched_getaffinity`), בין 1 ל-4. התור מחזיק
  4 פריימים לכל thread ועוד 4 (עד 32), ולא יותר משש-עשרית מ-`MemAvailable`; אם `MemAvailable` לא נקרא, התור הקטן (4) והדבר נאמר ביומן. **חתיכה
  שלמה שמצאה את התור מלא אינה נזרקת**: היא ממתינה במשבצת ההרכבה שלה (עד 4), נספרת (`deferred`), ונכללת ב-`backlog` של המשוב (Trident), כך שהקצב
  יורד לפני שנזרק משהו. רק כשכל המשבצות מלאות, הפקטה הראשונה של חתיכה חדשה תופסת את מקום הוותיקה ביותר: זה ה-`busy` שנספר כמו תמיד ומושלם ב-HTTP.
  בסוף המעבר חתיכה שעדיין בלי מקום נזרקת ונספרת (`busy`), לא נשכחת.
- שורת stdout אחת בסוף המעבר, **אחרי `rxstats`** (שנשארת בשנים-עשר המפתחות שלה, חוזה `rxsense.sh`): `verifier threads=<N> queue=<Q> deferred=<D> work_ms=<W> wait_ms=<B>`.
- **#3533:** שורה נוספת **אחרי `verifier`**: `wio runs=<R> bytes=<B> flushes=<F> sync_ms=<S>` (מקלט בלבד). ‏`runs` הוא מספר הקריאות ל-`cc_io_write`, כלומר run אחד של ההתקן לכל `pwrite` (חתיכה שלמה בפרטישן raw, כמה runs לחתיכה כשיש בלוקים חופשיים); ‏`bytes / runs` הוא הגודל שהאפליקציה ביקשה מהדיסק (לא מה שהדיסק קיבל: `iostat` שונה ממנו בגלל ה-page cache וה-flush). ‏`flushes` הם ה-`fdatasync` שהצליחו, ו-`sync_ms` הוא `--sync-ms` של המעבר. **משתנה הסוכן `CHUNK_SYNC_MS`** (אם הוגדר) מועבר כ-`--sync-ms`, ו-`CHUNK_STALL_SHOW_S` מחושב ממנו כשלושה פלאשים (ברירת המחדל 2000 -> 6, כמו היום); אין שינוי ברירת מחדל.
  `work_ms` = זמן `cc_verify` מצטבר על פני ה-threads, `wait_ms` = המתנה לחוצץ שהכותבים טרם החזירו; `work_ms` קרוב ל-`threads` כפול שניות המעבר = ה-verifiers היו הגבול.
- **כפתורי ניסוי ומונים (#3522).** כדי למדוד על הברזל **משתנה אחד בכל ריצה ובלי בינארי חדש**, שמונה ערכים נקראים מהסביבה (ארבעה מ-#3522, וארבעה מ-#3535) ודגל אחד
  בשולח. **ברירת המחדל של כל אחד היא ההתנהגות של לפני #3522, בית-בבית** (אותם datagrams, אותו סדר, אותם קצבים); מה שנוסף הוא רק השורות
  הנקובות למטה. ערך שאינו מספר שלם עשרוני (ספרות בלבד, בלי סימן ובלי אפס מוביל) בטווח, **גם ערך ריק, נכשל**: הודעה בשם המשתנה והערך ביציאה 2
  (`chunkcast: CHUNKCAST_AHEAD=0 is not a whole number from 1 to 64 -- nothing is started`), והשולח אינו פותח שקע ולא שולח דבר. אין נפילה שקטה
  לברירת מחדל.

  | משתנה | ברירת מחדל | טווח | מי קורא | מה |
  |---|---|---|---|---|
  | `CHUNKCAST_AHEAD` | 4 | 1..64 | שולח | עומק ה-read-ahead (`posix_fadvise WILLNEED`), בחתיכות. **משתנה שהוגדר במפורש מפעיל read-ahead תקין גם במעבר הראשון**; בלעדיו נשמרת ההתנהגות של היום, שבה הוא אינו מבקש חתיכות עתידיות במעבר ראשון (#3523) |
  | `CHUNKCAST_QCAP` | 8 | 8..256 | מקלט (`recv`, `apply`); שולח | קיבולת התור של כל יעד לחתיכות מאומתות, בחתיכות של 4MiB. זיכרון: `יעדים x QCAP x 4MiB` אינו עובר 2GiB ולא מחצית מ-`MemAvailable` (אחרת יציאה 2, רק כשהמשתנה הוגדר). בשולח הוא אומר **לאיזה תור המקלטים כוונו**: גבול הסבירות של המשוב וה-`FB_HIGH < QCAP` נבדקים מולו, ולכן בניסוי מציבים אותו ערך בשני הצדדים |
  | `CHUNKCAST_FB_LOW` | 2 | 1..254 | שולח | ה-backlog (בחתיכות) שמתחתיו מקלט "בריא" ומותר להעלות את הקצב |
  | `CHUNKCAST_FB_HIGH` | 6 | 2..255 | שולח | ה-backlog (בחתיכות) שמעליו המקלט "מאט" והקצב יורד. `FB_LOW < FB_HIGH < QCAP` (של השולח), אחרת יציאה 2 |
  | `CHUNKCAST_VQ_MIB` | 0 (כבוי) | 1..1024 | מקלט (`recv`); שולח | #3531: תור הפריימים הדחוסים שמחכים לוורייפיירים מוגבל ב-**בייטים דחוסים** במקום ב-4 פריימים לוורייפייר ועוד 4 (עד 32). עד 256 פריימים; לא יותר משישית מ-`MemAvailable`; הפריים נשמר כעותק בגודלו המדויק, ותור ריק מקבל תמיד פריים אחד. **כבוי = הבית-בבית של היום.** מופיע `queue_mib=N` בשורת `verifier`. בשולח הוא מרחיב את גבול הסבירות של ה-`backlog` (בדיקת `malformed`) ל-256 פריימים, ולכן בניסוי מציבים אותו ערך **בשני הצדדים** |
  | `CHUNKCAST_FB_LOW_MS` / `CHUNKCAST_FB_HIGH_MS` | 0 (כבוי) | 1..60000 | שולח | #3531: ספי המשוב כזמן כתיבה צפוי: `ms x --write-kbps / 8` בייטים, במקום `FB_LOW`/`FB_HIGH` בחתיכות. **חייבים לבוא יחד, `LOW_MS < HIGH_MS`, דורשים `--write-kbps`, ואסורים יחד עם `FB_LOW`/`FB_HIGH`** (אחרת יציאה 2). הקצב הוא ההערכה שהשרת נתן, לא קצב שנמדד במקלט. המספרים לא מכוילים: הכיול במוח. השורה `knobs` מוסיפה `fb_low_ms= fb_high_ms= vq_mib=` רק כשאחד מהם הוגדר |
  | `CHUNKCAST_FB_DEC_GAP_MS` | 0 (כבוי) | 1..10000 | שולח | #3534: הזמן המינימלי בין שתי הורדות קצב של המשוב. כבוי = היום: הורדה של x0.8 בכל החלטה (כל 100ms) שרואה מקלט רע, בלי זיכרון. מופעל: בתוך החלון אחרי הורדה החלטה כזו היא `damped` (לא מורידה ולא מעלה, אין `increase`), ובתחילתו נוספת שורת stdout `fb_damp gap_ms=N`. **לא משנה** את הסף, את הגבולות, את `TRF1` ואת `FEEDBACK_MAX_FACTOR`. המספר לא מכויל: ההחלטה אם לשנות את ברירת המחדל תלויה בנתוני ברזל |
  | `CHUNKCAST_BATCH` | 64 | 1..64 | שולח | #3535: כמה חבילות נושאת אצווה אחת של `sendmmsg`, בשני מצבי הקצב. ב-`legacy` ההמתנה היא אחרי כל אצווה, ולכן אצווה קטנה = גוש קטן יותר, באותו קצב ממוצע |
  | `CHUNKCAST_PACE` | `legacy` בבינארי; **`smooth` בשליחה של `--file` מהשרת** (#3552, נדב 01/12) | `legacy` \| `smooth` | שולח | #3535: איך השולח מחלק את הקצב. `legacy` = בית-בבית. `smooth` = מגביל אחד (ראו מטה). **השרת קובע `smooth` בכל `chunkcast send --file` שהוא מתחיל, אלא אם המפעיל קבע את המשתנה (גם `legacy` = הדרך חזרה).** כל ערך אחר, כולל ריק, נכשל באותו אופן: `chunkcast: CHUNKCAST_PACE=x is not legacy or smooth -- nothing is started`, יציאה 2 |
  | `CHUNKCAST_READER` | `inline` (בבינארי); **`thread` בשליחה של `--file` מהשרת** | `inline` \| `thread` | שולח | #3535: מי קורא את חתיכות המקור. `inline` = היום, בית-בבית (`pread` בתוך לולאת השליחה). `thread` = תהליכון נפרד (ראו מטה). **השרת קובע `thread` בכל `chunkcast send --file` שהוא מתחיל, אלא אם המפעיל קבע את `CHUNKCAST_READER` או את `CHUNKCAST_AHEAD` בסביבת השרת** (ראו מטה). כל ערך אחר, כולל ריק, נכשל: `chunkcast: CHUNKCAST_READER=x is not inline or thread -- nothing is started`, יציאה 2 |
  | `CHUNKCAST_READQ` | 8 | 2..64 | שולח | #3535: כמה חתיכות (של עד 4MiB דחוסות, `CC_ZMAX` לכל משבצת) בתור שבין התהליכון ללולאה; **המשבצת שהלולאה שולחת עכשיו נספרת בתוכן**, כך ש-2 = קריאה אחת קדימה (חוצץ כפול). נבדק תמיד, גם ב-`inline`, שם הוא רק נאמר בשורת `knobs` |

  - **`CHUNKCAST_PACE=smooth` (#3535).** נולד ממדידת הברזל ב-16/11 (r12x): המרווח בין חבילות ב-p99 הוא 550-634us (בישן 63-77us), עד 154 חבילות
    במילישנייה אחת, ו-22-48% מהמילישניות ריקות. הסיבות בקוד: אצווה של 64 חבילות (כ-94KB) ואז המתנה אחת, והמגביל של הכתיבה שממתין **אחרי חתיכה של 4MiB שלמה**.
    ב-`smooth` יש **שעון אחד**, והוא נמדד על כל אצווה ולא על כל חתיכה. **היחידות:** מגביל החוט סופר בייטים על החוט (`--kbps`), מגביל הכתיבה סופר בייטים
    **לא דחוסים** (`--write-kbps`), וחתיכה של אפסים היא חבילה אחת על החוט ו-4MiB לכתיבה. לכן משווים בזמן, לא בבייטים:
    `ns = max(wire_bytes x 8e6 / kbps, data_bytes x 8e6 / write_kbps)`, כש-`data_bytes` של אצווה הוא חלקה של `cc_len(k)` לפי חלקה בבייטי ה-payload של החתיכה
    (`cc_len x p_after / zlen - cc_len x p_before / zlen`, הסכום על חתיכה הוא בדיוק `cc_len`, בלי סחף עיגול). זה הקצב **הנמוך** מבין השניים, נמדד בנפרד לכל
    חתיכה לפי יחס הדחיסה שלה, והוא שומר על הממוצע של שני המגבילים של היום (ב-`legacy`, פיגור מעל `CC_LAG_FORGIVEN_NS` נמחק, ולכן גם שם חתיכה לוקחת קרוב לארוך
    משני הזמנים; `tests/test_chunkcast_pace_3535.py` מודד את שניהם על loopback). **גודל האצווה:** נגזר מהקצב **הנוכחי** (המשוב יכול לשנות אותו) כך שאצווה נמשכת כ-250us לכל היותר (`CC_SMOOTH_SLICE_NS`), לפחות חבילה אחת ולא יותר
    מ-`CHUNKCAST_BATCH`; ב-622Mbps זה כ-13 חבילות, ובקצבים נמוכים חבילה אחת. ההמתנה היא אחרי כל אצווה, ולכן החוט לא עובר את הקצב גם ברזולוציה של מילישנייה.
    **נשמרים כמו שהם:** אותן חבילות באותו סדר (רק התזמון משתנה), סף הסליחה לפיגור, והשלמת זמן הקריאה (#3034) עד `CC_CATCHUP_PCT` (150%) של הקצב.
    `paced <wire_ms> <disk_ms>` ממשיך להגיד מי עצר את השולח: כל המתנה נרשמת למגביל שזמנו היה גדול יותר באותה אצווה; מוני הסליחה נשארים על השעון האחד (`wire`).
    **ברירת המחדל של השרת היא `smooth` עם נעילת כתיבה (#3552, נדב 01/12: "smooth עם נעילת כתיבה היא ברירת המחדל").** `--write-kbps` נעול על `DEFAULT_WRITE_LOCK_KBPS` = 1,836,000 (`server/rounds/chunksend.py`), ואין בדיקת כתיבה ולא K8 שמשנים אותו. ברזל 01/12, משכפל 1, `img_3fa17f`: smooth + נעילה 368/389 ש', smooth בלי נעילה 437, legacy 645/650 (n=1-2, משכפל אחד). **הדרך חזרה:** `Environment=CHUNKCAST_PACE=legacy`; לנעילה: `Environment=IMAGESRV_MEASURE_WRITE_KBPS=off` (החישוב של בדיקת הכתיבה ו-K8) או מספר חיובי (ערך אחר).
    **איך מפעילים על LabRoot:** `systemctl edit imagesrv-server` -> `[Service]` / `Environment=CHUNKCAST_PACE=smooth` (ואפשר `Environment=CHUNKCAST_BATCH=16`), ואז
    `systemctl restart imagesrv-server`; השורה `knobs ... pace=smooth batch=<n>` ביומן השולח מוכיחה מה רץ. **משתנה אחד בכל ריצה:** `PACE=smooth` לבדו, או `BATCH=<n>` לבדו
    (ב-`legacy`), ואז שניהם.
  - **`CHUNKCAST_READER=thread` (#3535, השולח בלבד).** נולד ממדידת הברזל ב-16/11 (r14, מחיצה 3, 17.8GB): `read_ms` של בסיס 88 שניות מתוך 393 (`pread` סינכרוני של דיסק
    הספרייה בתוך הלולאה), `CHUNKCAST_AHEAD=4` (`fadvise`) 113 שניות ו-393 -> 425, `AHEAD=16` 148 ו-451, סדר מעורב 67 ו-328: הקריאה בנתיב הקריטי של השולח, וה-`fadvise` מזיק.
    **מה זה עושה:** תהליכון אחד קורא את חתיכות הקובץ לפי **סדר השליחה של המעבר** (אותו `ord` של `--order mixed` ואותה רשימה של `--chunks-file`; חתיכה שאינה ברשימה אינה נקראת)
    לתוך טבעת של `READQ` משבצות; הלולאה לוקחת חתיכה כשהיא שלמה, שולחת אותה, ומחזירה את המשבצת. משבצת היא שלמה או לא נלקחת: חתיכה חלקית אינה נראית ללולאה.
    הלולאה, הקצב (`legacy` ו-`smooth`, `CHUNKCAST_BATCH`), המשוב וה-keepalive נשארים כמו שהם; **אין `posix_fadvise` בו**, ולכן `CHUNKCAST_AHEAD` יחד אתו אסור.
    **זמן ההמתנה של הלולאה לחתיכה** נרשם ל-`owed_ns` של שני השעונים כמו זמן קריאה היום (#3034), כך שהשלמת הקצב נשמרת. בזמן ההמתנה הלולאה ממשיכה לקרוא משוב ולשלוח keepalive.
    **שגיאת קריאה** (`pread` שנכשל, או קובץ שנגמר באמצע חתיכה): התהליכון עוצר ורושם איזו חתיכה; הלולאה שולחת את החתיכות **השלמות שלפניה** (כמו היום) ואז נכשלת באותו משפט
    של היום, `chunkcast: send: <file> ended inside chunk <k>`, יציאה 1. לא נשלחת חבילה של החתיכה הכושלת ולא מדלגים עליה.
    **כיבוי:** בכל דרך יציאה מהמעבר (סוף תקין, שגיאה, SIGTERM/SIGINT, שקע שנכשל) התהליכון מקבל `stop`, מתעורר, ו-`pthread_join` מחכה לו (`cc_send` עוטף את הריצה): בלי תהליכון יתום.
    האותות נחסמים בתהליכון ומגיעים ללולאה.
    **מה שאסור:** `--stdin` ו-`--device` (המקור אינו קובץ שהתהליכון יכול לקרוא במקום אחר) ו-`CHUNKCAST_AHEAD`: יציאה 2 עם `chunkcast: send: CHUNKCAST_READER=thread reads a --file, ... -- nothing is started`.
    **זיכרון:** `READQ x 4MiB` (עד כ-260MB ב-64), מוקצה בהתחלה; לא נבדק מול `MemAvailable`.
    **מונים** (שורת `sendstats`, תמיד, 0 ב-`inline`): `read_ms` הוא **זמן ה-`pread` של התהליכון** (לא של הלולאה), `readq_empty_ms` כמה זמן **הלולאה** חיכתה לתור ריק
    (**המדד החשוב**: זמן שבו הדיסק, ולא הקצב, החזיק את השליחה), `readq_full_ms` כמה זמן התהליכון חיכה למשבצת פנויה (גבוה = הקריאה מהירה מהשליחה והתור מיותר).
    `readq_empty_ms` קטן מ-`read_ms` של `inline` על אותו קובץ = הקריאה הוסתרה.
    **ברירת המחדל של השרת היא `thread` (#3535, 17/11).** ברזל, 16/11 (LabRoot, משכפל 2, `img_3fa17f`, מחיצה 3 בגודל 17.8GB; `lab/metal-1116-r16/results.md` ו-`lab/metal-1116-r18/results.md`): `thread` p3 317, 318, 318, 321 ש'; `inline` 326, 328, 328, 330 ש'. n=4 בכל צד, -9.5 ש' (2.9%), הטווחים אינם חופפים; משכפל אחד, Samsung אחד, אימג' אחד. **הבינארי עצמו נשאר `inline`** (מחשב הבנייה שולח עם `--stdin` ותיקון עם `--device`, ושם `thread` יוצא עם 2): השרת הוא שמבקש, ב-`chunklog.run_process` (`chunklog.sender_env`), וכך נוצרת הסביבה של התהליך-הבן: `CHUNKCAST_READER=thread` בתוספת הסביבה של השרת. **רק** כשהפקודה היא `--file` (בלי `--stdin` ו-`--device`) **ורק** כש-`CHUNKCAST_READER` ו-`CHUNKCAST_AHEAD` **אינם** בסביבת השרת (קיום משתנה, גם ריק, נחשב "קבוע"). הערך של המפעיל גובר ועובר כמו שהוא; **שילוב אסור שהמפעיל יצר בעצמו (`READER=thread` עם `AHEAD`) אינו מתוקן ואינו נופל בשקט ל-`inline`:** השולח יוצא עם 2 והגל נכשל בשם הכישלון (עיקרון 5). אין הגדרה בטבלת `settings` (בניגוד ל-`chunk_order`): החזרה היא משתנה סביבה. **הפצה ישירה (מחשב בנייה) אינה מושפעת**: הפקודה שלה הופכת להזמנה למקור והסוכן בונה את `chunkcast send` בעצמו, בלי המשתנה.
    **איך מחזירים ל-`inline`:** `systemctl edit imagesrv-server` -> `[Service]` / `Environment=CHUNKCAST_READER=inline`, ואז `systemctl restart imagesrv-server`; `knobs ... reader=inline` ביומן השולח מוכיח מה רץ.
    **איך משנים את התור או מודדים תצורה אחרת:** `systemctl edit imagesrv-server` -> `[Service]` / `Environment=CHUNKCAST_READQ=16` (או `CHUNKCAST_READER=thread` במפורש), ואז
    `systemctl restart imagesrv-server`; השורה `knobs ... reader=thread readq=<n>` ביומן השולח מוכיחה מה רץ. **משתנה אחד בכל ריצה:** `READER=thread` לבדו, ואז `READQ`, ואז עם
    `CHUNKCAST_PACE=smooth`. לא בונים בינארי חדש: המשתנה נקרא בכל מעבר, והשולח רץ מהשרת (התהליך-הבן יורש). מחיקת השורה = ברירת המחדל של השרת (`thread` ל-`--file`).
  - **איפה מגדירים.** השולח רץ בשרת: `systemctl edit imagesrv-server` -> `[Service]` / `Environment=CHUNKCAST_AHEAD=16` (`systemctl restart imagesrv-server`);
    התהליך-הבן יורש. המקלט רץ במשכפל: משתנה בסביבת הסוכן בלבד (שורת הקרנל נקייה מפרטי משימה), ובמעבדה דרך hook של overlay
    (`/etc/imagesrv/hooks.d/*.sh`, ‏`IMAGESRV_EXTRA_OVERLAY`) שמחליף את `/usr/bin/chunkcast` ב-wrapper שמייצא את המשתנה ועושה `exec chunkcast.real "$@"`
    (ה-hook עצמו רץ ב-subshell, ולכן `export` בו אינו מגיע לסוכן).
  - **`chunkcast send --order seq|mixed`** (ברירת מחדל **של הבינארי** `seq`: סדר הקובץ). `mixed`: החתיכות שהמעבר שולח ממוינות לפי (`zlen`, אינדקס); המחצית הקלה והכבדה
    כל אחת בסדר האינדקס (קריאה רציפה בתוך כל מחצית), ומשודרות לסירוגין, **כבדה ראשונה**. אסור עם `--stdin` (הזרם נקרא לפי הסדר: יציאה 2).
    **ברירת המחדל של השרת היא `mixed` (#3522, 16/11):** הוא מעביר `--order` **בכל מעבר שהמנוע שלו שולח**, גם בהשלמה (`--chunks-file`), ובכל גל חתיכות עם קובץ בשרת. הברזל (r14, 16/11,
    `lab/metal-1116-r14/runs/MX-*`): סדר הקובץ 464/469 שניות, `mixed` (עם `CHUNKCAST_AHEAD=4`) 388/390, udpcast (שהוסר ב-#3173) 429. הסדר נקבע לפי: משתנה הסביבה `IMAGESRV_CHUNK_ORDER`
    (`chunksend.CHUNK_ORDER_ENV`) **כמו שהוא**, ערך שגוי נדחה בשולח (יציאה 2) והגל נכשל בשם הערך; ובלעדיו ההגדרה `chunk_order` בטבלת `settings` (`mixed` או `seq`,
    **אינה במסך ההגדרות**: ספים טכניים לא נכנסים למסך, הכרעת נדב 14/11; ערך אחר = ברירת המחדל ושורת יומן), נקראת בכל מעבר; ובלעדיה `mixed`
    (`chunksend.chunk_order`, `chunksend.DEFAULT_CHUNK_ORDER`). לחזור לסדר הקובץ: `chunk_order=seq`. **הפצה ישירה (מחשב בנייה) אינה מושפעת:** `ChunkEngine`
    מעביר גם לה `--order mixed`, אבל השרת הופך את הפקודה להזמנה למקור (`directchunk._issue`) שקוראת רק את `--part`/`--pass`/`--kbps`/`--write-kbps`/`--to`/`--session`/`--chunks-file`;
    הסוכן בונה את `chunkcast send` בעצמו (`directchunk.sh`: `--stdin`, שבו `mixed` אסור; `directserve.sh`: `--device`, בלי `--order`), ולכן שניהם בסדר הקובץ.
    **לא תלוי בסדר (נבדק ב-#3522):** `sender_senses` (`pct` = מונה `sent` מתוך מספר החתיכות של המעבר, לא מיקום), `waveeta` (חיזוי מסך החתיכות), `chunkledger.well_formed`
    (תקרה מבנית של `(chunks+1)//2` טווחים, בדיוק מה שחוסר מפוזר ביותר מייצר), `peerfill`/`neighborfill`/HTTP (רשימה של טווחים).
    המקלט, ה-bitmap, BLAKE3, ההשלמה ב-HTTP ו-P2P אינם תלויים בסדר: כל חתיכה פריים עצמאי שנכתב במקומו שלו (`cc_walk`/`mp.start[k]`), המצב הוא bitmap
    (`cc_ranges`), `END` נושא ספירה ולא חתיכה אחרונה, והסדר היחיד שנשמר הוא של הזנת ה-HTTP (עולה, לפי האינדקס) שהיא תהליכון נפרד.
  - **`chunkcast send --lead-ms N --tail-ms N` (#3532).** `N` שלם 0..600000 (הבינארי; השרת מקבל 0..10000 מההגדרה). השולח שולח את ה-ANNOUNCE
    `lead/200 + 1` פעמים ברווח 200ms לפני הנתונים, ואת ה-END `tail/100 + 1` פעמים ברווח 100ms אחריהם, וישן את הרווח **אחרי כל שליחה, גם האחרונה**:
    מחיר המעבר הוא `(lead/200 + 1) x 200 + (tail/100 + 1) x 100` ms. ברירות המחדל של הבינארי (1000/2000) = 1.2 + 2.1 = **3.3 שניות לכל מעבר**
    (הראשון וההשלמה). **השרת מעביר את שני הדגלים בכל מעבר**, **400/300**: שלוש שליחות ANNOUNCE (0, 200, 400ms) וארבע שליחות END (0, 100, 200, 300ms),
    0.6 + 0.4 = **1.0 שנייה, חיסכון 2.3 שניות למעבר** (חישוב מהקבועים, לא מדידה על ברזל).
    - **למה ANNOUNCE שלוש.** הוא מלמד את המקלט את כתובת השולח **למשוב** (`feedback_to`), לא עוד. השרת משדר רק אחרי שכל המקלטים אמרו `listening`,
      ומקלט שפספס את כולן לומד מה-ANNOUNCE של ה-keepalive (פעם בשנייה, `cc_keepalive`), כלומר חסר משוב שנייה אחת לכל היותר, לא יותר.
    - **למה END ארבע.** מקלט שחסרה לו חתיכה מסיים רק ב-END, או אחרי `--stall-s` (`lost + 120` שניות ויותר, ומחזיק גם את סגירת המחיצה: `ENDED_GRACE_S`).
      חלון של 300ms הוא פי 2.2 מ-134ms, הזמן שחוצץ של 16MiB (`CC_RCVBUF`) מתרוקן בקצב הכבל (1Gbit/s), הזמן הארוך ביותר ש-END יכול למצוא אותו מלא.
    - **איפה משנים.** משתנה הסביבה של השרת `IMAGESRV_CHUNK_LEAD_MS` / `IMAGESRV_CHUNK_TAIL_MS` (`systemctl edit imagesrv-server`, כמו `IMAGESRV_CHUNK_ORDER`)
      עובר **כמו שהוא**, גם ערך שגוי: השולח מסרב (יציאה 2) והגל נכשל בשם הערך. בלעדיו, ההגדרה `chunk_lead_ms` / `chunk_tail_ms` בטבלת `settings`
      (שלם 0..10000, **אינה במסך ההגדרות**; פגומה = ברירת המחדל ושורת יומן), נקראת בכל מעבר. בלעדיה, `chunksend.DEFAULT_LEAD_MS` / `DEFAULT_TAIL_MS`.
    - **מה אינו מכוסה.** מעבר של מחשב בנייה (הפצה ישירה, `directchunk`, `agent/lib/capture/directchunk.sh`, `directserve.sh`) נבנה בסוכן ולא מהפקודה של השרת: הוא נשאר ב-1000/2000.
  - **שורות חדשות** (כולן התקדמות ב-`chunklog._PROGRESS`, לא סיבת כישלון). שולח, stdout: בתחילת המעבר, לפני ה-ANNOUNCE הראשון,
    `knobs ahead=<n> readahead=<legacy|on> order=<seq|mixed> fb_low=<n> fb_high=<n> qcap=<n> pace=<legacy|smooth> batch=<n> reader=<inline|thread> readq=<n>` (`readahead=on` = `CHUNKCAST_AHEAD` הוגדר או `--order mixed`; `pace` ו-`batch` נוספו ב-#3535, ו-`reader` ו-`readq` בו, תמיד);
    ובסוף המעבר התקין, לפני `paced` האחרון ו-`done`:
    `sendstats read_ms=<n> lag_forgiven_wire=<n> lag_forgiven_disk=<n> forgiven_ms_wire=<n> forgiven_ms_disk=<n> enobufs=<n> eagain=<n> eintr=<n> refused=<n> over_ms=<n> readq_empty_ms=<n> readq_full_ms=<n>`
    -- `read_ms` סכום הזמן שנקראו המקורות של החתיכות (`pread`/`cs_frame`/stdin, וה-`fadvise`; עם `CHUNKCAST_READER=thread`: ה-`pread` של התהליכון, ושני המונים האחרונים נספרים), `lag_forgiven_*` כמה פעמים `cc_pace` מחק פיגור שעבר
    `CC_LAG_FORGIVEN_NS` (ו-`forgiven_ms_*` כמה מילישניות נמחקו) לכל אחד משני המגבילים, ושאר המונים: ניסיונות חוזרים של `sendmmsg` לפי `errno`. **`over_ms` (#3535):** כמה חלונות של מילישנייה אחת (`CLOCK_MONOTONIC`) שלחו מעל **150% מקצב החוט** (`--kbps`, או
    קצב המשוב כשהוא המגביל של החוט): 150% הוא `CC_CATCHUP_PCT`, המקסימום שצעד השלמה רשאי. קצב שמוחזק בדיוק על התקרה נוחת במחצית מהחלונות מעל התקרה עצמה (4 או 5 אצוות
    בחלון), ולכן התקרה הגולמית אינה מדד; מספר החלונות נספר לפי חזרת ה-`sendmmsg` המוצלח, בשני המצבים, ואינו משפיע על הקצב. ב-`legacy` כל אצווה של 64 חבילות נוחתת בחלון אחד, ולכן כמעט כל אצווה נספרת.
    מקלט, stdout (אחרי `rcvbuf`) ו-stderr: `knobs qcap=<n> feed_q=<n>`; `apply`: stderr בלבד.

`fail: {"<serial>": "<סיבה>"}` יכול להופיע בכל תשובה: הדיסק הזה נכשל בתקרה, והסוכן מכשיל אותו
בסיבה הזו.

**`hold: ["<serial>", ...]` (#2023, רק בתשובה ל-`fetching`, רק כש-`brain_drawer_hold` = `on`).** המוח החליט שההשלמה של המגירות האלה
ממשיכה, ויש מי שממתין להן: השרת הוציא אותן מהמחיצה הזו (`held_disks`: לא `_lacks`, לא התוכנית, לא `left`, לא `_unreported`), והסוכן
(`agent/lib/restore/chunkhold.sh`) עוצר את ההורדה (SIGTERM, וממתין לקובץ המצב), שומר את שורת המגירה ב-`p<n>.kept`, מסמן
`targets/<d>/catchup` ומפעיל את `_db_start` -- אותו מנגנון של מגירה שנשלפה וחזרה (`drawerback.sh`): ההשלמה, ב-HTTP ומהטווחים של
הסוכן עצמו, של המחיצה הזו ושל כל אחת שאחריה עד שהיא שווה לסבב. הסוכן ממשיך ל-`ended` בלעדיה (היא אינה ב-`targets`), והשרת סוגר את
המחיצה ומתקדם. `fail` בתשובה ל-`fetching` (רק אחרי `DROP` שהמוח אישר פעמיים): הסוכן עוצר את ההורדה ומכשיל את הדיסק בשמו. **תשובה
בלי `hold` ובלי `fail` -- כל תשובה כשההגדרה כבויה -- אינה משנה דבר בסוכן.** סוכן שלא יודע `hold` (אימג' ישן) ממשיך להוריד את המגירה בעצמו
ומדווח `ended` כשסיים, והשרת ממתין לו כמו היום: ההחזקה לא מכשילה דבר, ופשוט אינה משחררת איש.
אירוע ביומן: `chunk_disk_held`.

**שלב ההשלמה (`server/rounds/repair.py`).** "מה חסר" הוא מה שאינו ביומן. "מקלט" הוא **מחשב**, לא
דיסק.

| מה חסר | מי ממלא |
|---|---|
| חתיכה שחסרה ל-2 מחשבים או יותר | מעבר השלמה במולטיקאסט (`chunkcast send --chunks …`); המחשבים שחסרה להם מקבלים `receive` |
| חתיכה שחסרה למחשב אחד | הוא מקבל `fetch`. מחשב מקבל פעולה אחת בכל סבב: מה שחסר רק לו ממתין לסבב שאחרי מעבר ההשלמה |

התקרות, ושתיהן כישלון **בשם הדיסק** ולעולם לא דילוג: דיסק **איטי מהמהירות המינימלית לכונן** במעבר הראשון
(למטה); ודיסק שעדיין חסר אחרי 5 סבבי השלמה. מחשב שלא דיווח `ended` בתוך "המתנה למחשב שהתנתק" (+30 ש')
אינו מעכב את האחרים. **שני המספרים (2, ‏5) הם הצעה של התכנון ולא מדידה.**

**דיסק איטי מול רשת שאבדה, אחרי המעבר הראשון** (הכרעות נדב 14/11: #3141 (א), ‏#3170 "מקובל", ‏#2537). החדר אינו
מאט בשביל דיסק איטי, והסף היחיד הוא **המהירות המינימלית לכונן** — `writecheck_min_mbps` (הלמידה קובעת אותו, אינו בהגדרות; ברירת מחדל 50, ‏10–500), אותו סף שבדיקת הכתיבה שלפני הזרם פוסלת בו. לכל דיסק
שחסר לו משהו (`repair.slow_reason`):
- **מה שהדיסק עצמו לא הספיק** = `skipped`. הדיסק לקח `taken / (taken + skipped)` ממה שהגיע, ולכן כתב בערך בחלק הזה
  מהקצב שהמעבר ביקש לכתוב (`--write-kbps`). **מתחת למהירות המינימלית → נרשם כאיטי ומשלים, ואינו נכשל** (#3170 מול
  #3295, הכרעת נדב 15/11, אפשרות ב': "ההפצה בקצב של המהירים. האיטי מפספס חתיכות ומשלים אותן אחר כך"). ביומן
  `chunk_disk_slow`: "הדיסק פיגר בשידור הראשון: כתב בכ-N MB/s … מתחת למהירות המינימלית לכונן (M MB/s). הוא אינו נכשל: …
  משלימים לו מהמגירה השכנה או מהשרת". מעליה → משלים גם כן, בלי שורה. כשהרשת עצמה הייתה איטית מהמבוקש המספר גבוה
  מהאמת — וזה כבר לא משנה, כי אין עוד כישלון שנשען עליו. **כשל נשאר רק בראיה של כשל אמיתי** (כתיבה שנכשלה, `write_error`),
  ובדיסק מכני כשמתג ה-HDD כבוי (#3360, לא כאן). אם ההשלמה תארך הרבה יותר מהגל, המוח רושם תחזית בצל (K3, WAVE_ETA, #3353):
  הוא אינו מכשיל. מה שנשבר אצל הפייסטוס (15/11): גל של 700m, ה-APS כתב ‏66MB/s מול סף 74 ונכשל, והחדר פתח גל 2 והעיר את המשכפל
  עד 6 פעמים — אין עוד כישלון, ולכן אין גל 2.
- **מה ש-`skipped` אינו מסביר** = חבילות שלא הגיעו למחשב: ניתוק רשת או אובדן. **לעולם אינו כישלון** — הוא מושלם
  מהשרת (מולטיקאסט או HTTP), כמו מגירה שנשלפה וחזרה. ביומן: `chunk_net_gap`, "N חלקים לא הגיעו למחשב בשידור
  הראשון (…) — הם מושלמים מהשרת", עם "ניתוק רשת" כשהשרת עצמו לא ספר את המחשב בין החיים בזמן שחיכה לסוף המעבר.
- **בלי `skipped`** אין ראיה לאיטיות (עיקרון 5ב): החוסר מושלם, ולא נכתבת סיבה.

עד 14/11 הכלל היה "חסרים יותר מ-50% אחרי המעבר הראשון = לא עמד בקצב", בלי קשר לסיבה; ניתוק של 4 דקות במעבדת ה-VM
(‏room_d3ade77c, ‏211 מתוך 525, ‏`0 skipped`) הכשיל כך דיסק תקין ומחק לו את ה-GPT (#3141). ההמתנה ל-`ended`
היא "המתנה למחשב שהתנתק" + 150 שניות: הסוכן מחזיק מקלט שהזרם שלו השתתק `lost + 120` לפני שהוא מדווח.
**מחשב שדיווח אחרי שהמחיצה נסגרה** (איבד את חבילת הסוף) אינו נדחה ואינו נכשל: הוא מקבל `fetch` על מה
שחסר לו — בלי שולח — ורק אחרי 5 ניסיונות כאלה הדיסק נכשל, בשמו. **לפני הבייט הראשון** המנוע בודק שלכל
המחיצות של האימג' יש קובץ ואינדקס בפורמט 2; אחרת הגל מסורב כולו, ולא באמצע.

**`POST /api/v1/agent/resume` — המשך אחרי כיבוי (#2528 שלב 4, ‏K11).** משכפל שכבה באמצע סבב, חזר, והמפעיל ענה
"כתוב מחדש": בתחילת הגל החדש, **לפני כל כתיבה**, הסוכן שולח את המגירות שנושאות את סימן הכתיבה שלא הושלמה (#1798).
אותו שער זהות כמו `chunk-pass`, ורק לחבר בסבב שבגוף (403 `not_member`); אימג' שאינו בספרייה = 409 `no_image`.

```json
{ "mac": "aa:bb:cc:00:00:21", "session_id": "ses_…",
  "targets": [ { "dev": "sda", "serial": "S1", "size_bytes": 256060514304, "read_mbps": 220,
                 "read_bytes": 76562087936 } ] }
```

‏`read_mbps` נמדד בסוכן: קריאה ישירה (`iflag=direct`) של 64MiB דרך XXH64, כמו הקריאה החוזרת עצמה. לא נמדד = `null`
— לעולם לא 0 — וההחלטה עליו היא של המוח: להתחיל מחדש. **#3670:** כמה זמן תיקח הקריאה החוזרת (`readback_s`) מחושב בשרת
מ-`read_bytes` ו-`read_mbps` (`brain/resume.readback_seconds`: `read_bytes / (read_mbps × 10⁶) + 1`, חילוק שלם); הסוכן
כבר אינו שולח אותו. התשובה, לכל דיסק:
`{"ok": true, "targets": [{"serial": "S1", "verdict": "resume" | "restart", "enforced": false, "reason": "…", "ledger": {"3": 9172}, "readback": {"min_mbps": 10, "slack_s": 60}}]}`.
‏`readback` = התקרה של הקריאה החוזרת של מחיצה, **מספרי המוח** (`READBACK_MIN_MBPS`, ‏`READBACK_SLACK_S`): `bytes / (min_mbps × 10⁶) + slack_s`
שניות. היא ישבה בסוכן (`RESUME_MIN_MBPS`); תשובה בלי מספרים שלמים וחיוביים בשני השדות = אין החלטה = המגירה נכתבת מההתחלה.
‏`ledger` = כמה חתיכות ה-ledger של השרת אמר שעמידות בכל מחיצה, כפי שנשמר ברגע "כתוב מחדש" (`brain/resume.snapshot`):
הדיווח הראשון של הגל החדש מוחק אותו. **הסוכן ממשיך רק על `resume` עם `enforced: true`** (המתג `brain_resume_mode`,
ברירת מחדל `shadow`); כל תשובה אחרת, או אין תשובה, = כותב מההתחלה כמו היום. ההחלטה נרשמת ב-`brain_decisions`
(כלל `K11`, ישות `disk`).

מגירה שממשיכה: **בלי TRIM ובלי בדיקת הכתיבה** (שתיהן מוחקות מה שעליה); הטבלה נכתבת שוב כרגיל — אותו מניפסט ואותו דיסק
נותנים אותה טבלה, ו-sgdisk כותב רק את הטבלה. לכל מחיצה, אחרי שהאינדקס הגיע, `fanout --readback -x` קורא אותה בחזרה
(במפה של האימג', לא של הדיסק), וכל חתיכה שה-XXH64 שלה הוא של האינדקס נכנסת לקובץ המצב של `chunkcast` לפני המעבר
הראשון. **ה-ledger אינו ראיה, הקריאה החוזרת היא.** קריאה שנכשלה, שנגמרה מוקדם או שלא הסתיימה בתקרה שלה = המחיצה
נכתבת מההתחלה (עיקרון 5). מה שאומת יוצא ב-`listening` (`durable`), ו**המעבר הראשון משדר רק את מה שחסר** כשלכל דיסק
של כל מי שהתייצב יש ב-ledger של הגל חתיכות (`chunksend._first_pass`); לאף אחד לא חסר דבר = אין שידור למחיצה.
דיסק אחד בלי אף חתיכה = הכול משודר, כמו היום.

**היומן (`chunk_ledger`) הוא מה שההשלמה קוראת.** מה שעמיד על כל דיסק נרשם ב-`chunk_ledger` ונקרא ממנו
(`chunksend.DbLedger`): ההכרעה של שלב ההשלמה אינה נשענת על זיכרון התהליך. הוא מתמלא משני מקורות, ושניהם
מתאחדים בלבד: הודעת הבקרה `chunk-pass` (ברגע שמעבר נגמר), ודיווח ההתקדמות (`durable`, סעיף 4), שאליו הסוכן
כותב את `$RUN_DIR/targets/<dev>/ledger/durable.<part>` — שורה `<ראשונה>-<אחרונה>` לכל רצף, בהחלפה אטומית.
הזהות של דיסק ביומן היא המספר הסידורי **והגודל** מה-hello האחרון של המכונה. **דיסק שהיומן אינו מכיר** (בלי
מספר סידורי או גודל ב-hello, או שיש לו תאום) אינו מושלם בניחוש: הוא נכשל בשמו ("לדיסק אין יומן כתיבה
בשרת"), ושכניו מסיימים. **מגירה שאין לה מספר סידורי** אינה נכנסת להודעת הבקרה, והמקלט אינו כותב לה קובץ יומן
כלל: השרת מסרב לדיסק כזה סירוב קבוע בשמו (`chunkledger`: "no serial or no size"), ולכן אין טעם לשלוח את הטווחים שלו.

**כמה טווחים נכנסים בהודעת `chunk-pass` אחת.** לכל היותר 30,000, לכל המגירות של המכונה יחד — כ-480KB,
מתחת לתקרת הגוף של נתיבי הסוכן (‏1MiB, ‏`server/agent/body.py`, #2410), שלא שונתה. היומן המלא של מחיצה אינו
חסום (התקרה היא המבנה, `(chunks + 1) // 2` טווחים לדיסק): אימג' של 200GB שחסרה בו כל חתיכה שנייה על שני
דיסקים הוא 47,500 טווחים, והם יוצאים בשתי הודעות. לפני הדלתא (עד 13/11) ההודעה הזו עברה את התקרה ונדחתה
כולה ב-413. הודעה שבכל זאת עוברת 1MiB נדחית כולה, כמו כל גוף אחר.

**האינדקס נקרא בקורא אחד.** לפני הבייט הראשון המנוע קורא את האינדקס של כל מחיצה ב-`chunkformat.read_index`
(סעיף 1) ודורש שהמניפסט יישא את מה שהשרת רושם כשהוא מאמת אותו (`index_xxh64`, ‏`readback_chunks`) — אותו
תנאי שבו `GET …/index/<n>` מגיש אותו למקלטים. אינדקס שעוד נבנה אחרי הקליטה, חסר, פגום או שאינו מאומת:
הגל מסורב כולו, בשמו. אין מנוע אחר שמשדר את אותו אימג' (#3173).

**הורדה שמתקדמת אינה שתיקה.** השרת מחכה ל-`ended` של מי שבסבב עד "המתנה למחשב שהתנתק" + 150 שניות. הורדה של
חוסר מפוזר ארוכה מזה, ובזמן שהיא רצה הסוכן אינו שואל דבר. לכן כל דיווח `fetching` **שהוסיף חתיכות ליומן, שה-`fetched` שלו גדל, או שה-`received` שלו גדל** מאז הדיווח הקודם (או מאז
שההורדה התחילה) מזיז את שני השעונים של ההמתנה; דיווח שלא הוסיף דבר
ושהמספר שלו עומד אינו ראיה, ואינו מזיז אותם. ‏(‏#3112, מעבדת ה-VM 13/11: הורדה של 2,751 טווחים, והגל נסגר כ"שתק"
אחרי 6.7 דקות — היומן לבדו לא הספיק כראיה. המספר נקרא בקובץ המצב של `apply`, ונרשם גם ביומן הסוכן בכל דיווח.) בלי זה הורדה ארוכה של מחשב יחיד הפילה
את הגל (וגם המכונות השלמות קיבלו `closed`), והורדה לצד מאזינים שרפה סבבי השלמה עד התקרה. הטווחים שבדיווחים
נרשמים ביומן, כך שתכנון שנעשה בינתיים אינו מבקש שוב את מה שכבר שם.

**הדיווח הראשון של הורדה מגיע לפני התקרה, והתקרה אינה מספר קבוע** (#3149, מעבדת ה-VM 14/11, ‏room_a6cf9813: ‏p3 של Windows
על שתי מגירות, ‏7,935 חתיכות להשלמה ב-HTTP על דיסק thin שעל HDD). `apply` לקח **2,569** חתיכות מהזרם בתוך 342 שניות, אבל
קובץ המצב שלו נכתב **ארבע** פעמים בלבד — ה-flush מחזיר את מה שעמיד רק אחרי שהדיסק התרוקן — ולכן הדיווח הראשון (`fetched`) יצא
אחרי 340 שניות. התקרה בשרת (330) נגמרה 9 שניות לפני, שתי המגירות נכשלו וה-GPT נמחק. התיקון, בשני הצדדים:
(1) **הסוכן** מדווח `fetching` ברגע שיש לו מה להגיד — ‏`received`, מהקובץ ש-`apply` כותב, שאינו תלוי ב-flush — ואז לכל היותר
פעם ב-`CHUNK_FETCH_TELL_S` (‏20 שניות), ו**כל** שינוי מאז הדיווח האחרון נחשב, לא רק מה שנקרה להיות בשנייה הנכונה. גם התקרה של
הסוכן עצמו (`_chunk_run`, ‏"לא הסתיימה ולא התקדמה") נספרת רק כשלא זז לא קובץ המצב ולא `taken`.
(2) **השרת**: התקרה נספרת מההתקדמות האחרונה (כמו קודם), אבל היא **הגדול מבין** התקרה הקבועה ו**פי שלושה מהפער הארוך ביותר
שנמדד בהורדה הזו** בין שתי התקדמויות, ולא יותר מ-`FETCH_SLOW_S` (‏600). הורדה שמתקדמת בקפיצות אינה תקועה רק כי הקפיצה הבאה ארוכה
מהתקרה; הורדה שבאמת תקועה — לא `received` ולא `fetched` ולא היומן — נכשלת בתקרה הקבועה, בשמה ולבדה, כמו תמיד. מה שנשאר אחרי
זה ל"הורדה שמטפטפת" למטה: הקצב שלה נמדד מ**עמיד** בלבד, ולכן דיסק שבאמת איטי עדיין נכשל בשמו אחרי עשר דקות.

**מחשב אחד נכשל; הגל ממשיך** (סקירה שנייה על #3063, 13/11). בסבב השלמה, מי שהתבקש להאזין או להוריד ולא דיווח
`ended` — שתק עד התקרה, או שכבר אינו חי בסבב — **נכשל בשמו, ורק הוא**: הדיסקים שעוד חסר להם מקבלים סיבה
("ההורדה של החלקים החסרים לא הסתיימה ולא התקדמה במשך N שניות" / "המחשב לא דיווח על סיום מעבר ההשלמה…"), והשרת
מתכנן בלעדיו וממשיך למחיצה הבאה. כשכל מי שבסבב כבר אינו חי, השרת אינו יושב עד התקרה, ומעבר השלמה שאיש לא נשאר להאזין לו אינו משודר. מי שחוזר ומדווח מקבל את
הסיבה ב-`fail`, לא סבב נוסף. **הגל נכשל רק כשלא נשאר אף מחשב חי עם דיסק שלא נכשל** ("לא נשאר אף מחשב חי…"), או
כשאיש לא דיווח על המעבר **הראשון** (אין ראיה למה שנכתב). מעבר ראשון נשאר כמו שהיה: מקלט שלא דיווח אינו מעכב
ואינו נכשל; אם יחזור, יקבל `fetch`.

**הורדה שמטפטפת** (הכרעת המתאם, 13/11). חתיכה מדי פעם היא התקדמות, ולכן אינה שתיקה — ובלי תקרה היא מחזיקה את הגל
בלי גבול. הורדה שהקצב **המצטבר** שלה (חתיכות מאז שהתחילה × 4MiB, חלקי הזמן) נמוך מהמהירות המינימלית לכונן
(`writecheck_min_mbps`) במשך 10 דקות רצופות (`FETCH_SLOW_S`) **נרשמת פעם אחת כאיטית (`chunk_disk_slow`) ואינה נכשלת**
(#3170 מול #3295, נדב 15/11): הגל ממתין לה כל עוד היא מתקדמת, ושתיקה — בלי התקדמות — נכשלת כמו תמיד (`_fail_silent`).
**זה אינו ניתוק לפי זמן** (#2537): הסף הוא ההגדרה, ו-10 הדקות הן חלון המדידה שלה — הורדה בקצב שמעל הסף אינה
נכשלת לעולם, כמה שלא תימשך.
**הקצב הוא מה שהדיסק כותב** (#3189, ברזל 14/11): הגדול מבין מה שדיווחי `fetching` מוסיפים ליומן (או ה-`fetched`
שלהם) לבין `received` של אותה הורדה — מה ש-`apply` לקח מהזרם ומסר לכותבים. כותב שחוסם על דיסק מלא אינו לוקח עוד,
ולכן הקצב של `received` הוא קצב הדיסק. עד כאן נמדד רק העמיד: על ‏APS-SL3N-512 היו 17 flushes ל-8,155 חתיכות,
השרת מדד 3.9MB/s, ו-`/sys/block/sda/stat` מדד 40MiB/s. `received` עדיין אינו נכנס ליומן ואינו נספר כעמיד.
**אין עוד כישלון של הורדה איטית, ולכן אין מה לשאול שוב לפני שהוא נמסר** (#3189 הוסר ב-#3170/#3295: `chunk_disk_whole`, ה-`slow_fetch` והבדיקה בתשובה ל-`ended` נמחקו). #3189 נבע מכך שהסוכן אינו שומע כישלון באמצע ההורדה ומוחק GPT של דיסק שהסתיים שלם; עכשיו הדיסק האיטי אינו נכשל כלל.

**ה-watchdog של הסוכן (600 שניות) והמנוע הזה.** כל המתנה במסלול היא אחת משתיים: לולאה שמזינה אותו — המעקב אחרי
המקלט ואחרי ההורדה (`_chunk_run`), וכל שאלה **שנענתה** (`_chunk_tell`) — או המתנה שנגמרת בעצמה, בשם, לפני ה-lease.
שרת שאינו עונה אינו מזין: אחרי `WAIT_STREAM_STALL_S` (120 שניות כברירת מחדל, עד 18/11: 300) בלי תשובה המגירות נכשלות ("השרת לא ענה במשך…"),
ולא `reboot -f` בלי הסבר. `tests/test_timeouts.py` מחזיק כל אחת מהתקרות מול ה-lease.

**שולח אחד.** המנוע מסרב לגל שני בזמן שהוא משדר או משלים גל (`ChunkEngine.start`), והסבב השני נכשל בשמו
(`server/app.py`, ‏`on_running`). עד #3173 `on_running` סירב גם לגל בזמן ש-`udp-sender` של סבב אחר שידר.

**נתיב קובץ המחיצה.** `GET /api/v1/images/<id>/files/<file>` שומר את הנתיב של קובץ שהוגש ל-10 שניות
(`FILE_PATH_TTL_S`), במקום לסרוק את הספרייה לכל בקשת `Range`. רק תשובה חיובית נשמרת; שער הזהות נשאל בכל בקשה,
וקובץ שנמחק בינתיים הוא 404.

**`chunkcast` על השרת.** השולח רץ בשרת (`chunkcast send`, לפי PATH). אין לו חבילה, ולכן
`tools/server-tools-build.sh` מקמפל אותו מהעץ שהשרת כבר נושא אל `/usr/local/bin/chunkcast` — בהתקנה
(`tools/iso/firstboot.sh`) ובכל עדכון (`tools/server-upgrade.sh`), **אחרי** מטען האתחול וגם כשהמטען נלקח מוכן.
הבינארי החדש מחליף את הקודם רק אחרי שרץ, אמר את שורת ה-usage שלו וענה ל-`--version`. מאז #3173 אין מנוע
אחר, ולכן (נדב 21/11) בנייה שנכשלה **מכשילה** את שניהם: ההתקנה נעצרת במסך `chunkcast-failed`
(`installer/lib/failgui.sh`, "מנוע השידור לא נבנה"), והעדכון חוזר לתג הקודם. **הסיבה** היא השורה האחרונה של
הסקריפט, והפלט כולו ביומן שלהם.
"השולח מותקן ורץ" נבדק בהרצה — `chunkcast --version` עונה `chunkcast <גרסת הפרוטוקול>` — בשני מקומות:
**גל מסורב בשמו לפני שמשכפל אחד מתייצב** (`ChunkEngine._send`, `binary_problem`; עד #3173 גם המתג בקונסולה לא
נדלק בלעדיו). קוד יציאה 126/127
של המעטפת (`nice`) נאמר כ"השולח אינו מותקן", לא כ"השידור נכשל". בעדכון שהוחזר לאחור הבינארי חוזר עם העץ:
הקודם, או אף אחד אם לא היה (`save_chunkcast` / `restore_chunkcast` ב-`server-upgrade.sh`).

**מגירה שמתה באמצע מעבר או הורדה יוצאת תוך שניות, בשמה** (`chunkwatch.sh`; ברזל 13/11: מגירה שנשלפה אמרה
"writing" שש דקות, עד סוף המעבר, בלי צפצוף). בזמן שהמקלט או ההורדה רצים הסוכן שואל בכל שנייה שני מקורות,
בסדר הזה: **הקרנל** — אותן ראיות, אותם משפטים ואותו צפצוף של `drawer_watch` (‏`verdict.sh`; הדיסק יצא
מ-sysfs, ‏sysfs אומר offline, הקרנל דחה WRITE; שליפה היא `pulled` ו"הכונן נעלם מהמערכת (נשלף או נותק)") —
ואז **קובץ המצב של `chunkcast`**, כפי שהיה לפני שהקרנל נשאל: יעד שהוא עצמו הכשיל (שגיאת כתיבה, flush שנכשל,
דיסק שנתקע מעבר לתקרה) נכשל מיד בסיבה הזו, עם צפצוף הכשל. דיסק **תקוע** נקרא בשמו ("הפסיק לקבל כתיבה ולא
חזר") ולא `write_error`. המקלט **אינו** נעצר והזרם אינו מעוכב: לכל יעד תור משלו, ו-`chunkcast` מוותר על
היעד בעצמו. המעקב גם אינו מחכה למה שהכשלת מגירה עושה לדיסק (ראיית ה-ATA ומחיקת ה-GPT שואלות את הדיסק הגוסס
עצמו, בלי תקרה): מחיקה שנתקעה על מגירה אחת אינה משאירה את הבאה בלי מעקב. מגירה שנכשלה כך נשארת כזו: הוחזרה למקומה — אינה נמסרת למעבר הבא או להורדה. בהודעת
`chunk-pass` מגירה שיצאה מ-sysfs מדווחת ב-serial שבו נבחרה (`bound`), עם `failed: true`; בלי זה השרת
המשיך לספור אותה כחיה וקרא לה "לא עמד בקצב השידור".

שני דברים שהמסלול הזה לא עשה כמו השולח הישן (udpcast, עד #3173), ועושה עכשיו. **מגירה שנכשלה באמצע כתיבה מאבדת את ה-GPT שלה**
(#1388), כשהיא עדיין במקומה: `write_started` מחזיק את ה-serial שנקבע לפני הכתיבה (`target_write_started`),
ומסלול החתיכות אינו מרוקן אותו עוד. מגירה שנשלפה אינה שם להימחק, וגם כשהוחזרה איש אינו נוגע בה. **וצפצוף
ניתוק הרשת** (#2067) נשמע גם כאן: מעבר של המקלט הוא "מחיצה באמצע קליטה" מהחתיכה העמידה הראשונה **שלו**
(`$RUN_DIR/bytes.raw`) ועד שהמקלט נגמר (`$RUN_DIR/source.rc`), אותם שני קבצים ש-`drawers.sh` מחזיק.
"הראשונה שלו" = ליעד ש-`chunkcast` עוד כותב יש יותר חתיכות מבקובץ המצב שהמעבר הקודם של המחיצה השאיר
(`chunk/p<n>.base`; במעבר הראשון: כלום). לא סכום על כל היעדים, ולא ספירה מרגע שהמעקב התחיל. ההמתנה
לתשובת השרת בין מעברים וההורדה ב-HTTP אינן נשפטות. הסימן הוא חתיכות **שנעשו עמידות**, לא חבילות שהגיעו:
`chunkcast recv` אינו מדווח חבילות תוך כדי מעבר (רק `abandoned <N>` ב-stdout — מספר החתיכות שננטשו באמצע עד עכשיו: פעם אחת אחרי `listening`, בכל עלייה ולכל היותר פעם בשנייה, ופעם אחרונה לפני שורות היעדים ו-`pass <word>`, #3064 G7); וגם `rcvbuf <N>` פעם אחת אחרי `listening` ו-`abandoned` הראשון -- ה-`SO_RCVBUF` שהקרנל נתן. קובץ מצב שקיים ואינו נקרא (ההעתקה או הספירה נכשלו) אינו
"הזרם לא הגיע": זה נכתב ביומן הסוכן פעם אחת במעבר, ובזמן הזה המעבר אינו נחשב "באמצע קליטה".

**מה עוד לא נכון במנוע הזה, ונאמר כאן כדי שלא יונח:** הלמידה של הקצב (`drive_rates`) אינה ניזונה מגלים שלו.
"בטל דיסק זה" ממתין לסוף המעבר. `sender` של `GET /api/console/overview` הוא `ctx.chunk.status()` (#3173; שם השדה נשאר). ‏#3978: בזמן הגל, לא רק בסופו, יש בו גם `first_pass_s`, ‏`stream_zbytes`, ‏`lost_chunks`, ‏`away`, ‏`paced_ms` ו-`write_kbps` של המעברים הראשונים שהסתיימו (`ChunkEngine._live`); עד שמעבר ראשון הסתיים הם `null`, לא 0. גל שרץ כשהשרת אותחל נכשל; היומן שלו נשאר,
והמשך ממנו הוא שלב 4.

### הפצה ישירה במנוע החתיכות — מחשב הבנייה משדר, השרת מתזמר (#3161)

גל שהמקור שלו הוא מחשב בנייה (#715) יוצא במנוע החתיכות — זה הנתיב היחיד של הפצה ישירה (#3173). **האימג' עדיין אינו
נכתב בשרת** (הכרעה 12/09): השרת מחזיק את האינדקס ואת פריים הראש בלבד, והשולח הוא מחשב הבנייה. המקלט (`chunkrecv.sh`,
`chunkcast recv`) אינו משתנה ואינו יודע מי משדר.

**לפני המניפסט** — מחשב הבנייה מעלה, לכל מחיצה שיש לה קובץ בזרם, את מה שהקריאה הראשונה שלו חתכה (`chunkcut`):

| נתיב (`X-Imagesrv-Task-Token`, ושער הזהות של המניפסט) | גוף | תשובה |
|---|---|---|
| `PUT /api/v1/direct/<task_id>/index/<n>` | קובץ האינדקס של מחיצה `n` כמו שהוא (סעיף "אימג' חתיכות"), עד 64MiB | `{"ok": true}`. ‏400 (והמשימה נכשלת): אינו אינדקס בפורמט 2. ‏409 `sealed`: המניפסט כבר התקבל. ‏409 `task_closed`: המשימה או הסבב שלה נסגרו בזמן שהגוף הגיע, ודבר לא נשמר. ‏413: ארוך מהתקרה. ‏429 `busy`: כבר נקראות שתי העלאות (`MAX_UPLOADS`); הגוף אינו נקרא, והסוכן מנסה שוב (`curl --retry`) |
| `PUT /api/v1/direct/<task_id>/head/<n>` | פריים הראש של מחיצת partclone: הבתים `[0, head_zbytes)` של הזרם, עד 64MiB | כנ"ל. ‏400: הגיע לפני האינדקס, מחיצה גולמית, או שאורכו אינו `head_zbytes` |
| `PUT /api/v1/direct/<task_id>/b3/<n>` | #3332: רשימת ה-BLAKE3 של מחיצה `n` (`<index>.b3` של chunkcut), 32 בתים לחתיכה, אחרי האינדקס, עד 64MiB | כנ"ל. 400: הגיעה לפני האינדקס, או שאורכה אינו 32 × מספר החתיכות. המניפסט מסורב בלעדיה, או כשה-`chunk_b3` שלו אינו ה-BLAKE3 שלה |

**אינדקס שגדל בקטעים (#4282, #5006; מצב שאינו ברירת מחדל).** מצב שמופעל רק ב-`direct_stream_index = true` בהגדרות השרת; כבוי,
כל הנתיבים שלמטה עונים 404 `no_stream_index` והמניפסט עם `index_chain` מסורב ("the mode is off"). בו מחשב הבנייה **אינו מעלה
אינדקס שלם לפני המניפסט**: הוא פותח זרם לכל מחיצה, ומעלה קטעים כשהוא חותך (תנאי מנהל האבטחה שבהם נבחן העיצוב: #4280). אותו אסימון משימה ואותו שער זהות כמו האינדקס השלם (תנאי 9):

| נתיב (`X-Imagesrv-Task-Token`, שער הזהות) | גוף | תשובה |
|---|---|---|
| `PUT /api/v1/direct/<task_id>/manifest-early` | **המניפסט המוקדם (#5519, תנאי 4 של #4280): הפריסה בלבד** — אותו `schema 1` ואותן מחיצות כמו המניפסט הסופי, **בלי** מה שהנתונים קובעים: `total_compressed_bytes`, ובכל מחיצה `sha256`, `chunk_b3`, `index_chain`, `index_xxh64`, ו-`readback_xxh64`, `readback_chunks`, `readback_bytes`, `readback_chunk_bytes` (#5521: מה שמקור ישיר כותב אחרי החיתוך, מהאינדקס שחתך; אחד מהם = מסורב בשם). עד 1MiB. שער השחזור (`restore_refusal`) רץ עליו כבר עכשיו | `{"ok": true, "status": "stored"\|"same"}`. **סופי**: אותו גוף = אותו דבר, גוף אחר = `409 early_changed` והמשימה נכשלת. **הוא מקדים את הזרמים**: `PUT …/segments/<n>` בלי מניפסט מוקדם = `409 no_early`, ומניפסט מוקדם אחרי שזרם נפתח = `409 early_late`. המניפסט הסופי חייב להיות שווה לו, שדה אחר שדה (בלי השדות שלמעלה): שדה ששונה, שנוסף או שחסר, ומחיצה שנוספה או חסרה, נוקבים בשם; בלי מוקדם — מסורב. נשמר בזיכרון בלבד |
| `PUT /api/v1/direct/<task_id>/segments/<n>` | כותרת האינדקס של מחיצה `n`, JSON עם בדיוק: `kind` (`partclone`\|`raw`), `chunk_bytes` (4194304), `head_bytes`, `head_zbytes`, `head_xxh64` (16 ספרות hex, ו-`-` במחיצה גולמית), `data_bytes`, `chunks`, `file_zbytes`. **`file_zbytes` הוא `0` בכותרת הפתיחה** (#5130): השולח הזורם אינו יודע אותו לפני שהדיסק נדחס, ערך אחר מסורב ב-400 `bad_header`, ו-`chain_0` מחויב ל-`0`. הערך האמיתי הוא `head_zbytes` + סכום ה-`zbytes` של השורות, והשרת כותב אותו לקובץ האינדקס ב-`seal` (קורא אחר מחשב אותו מהשורות, לא מהקובץ). `chain_0` מחויב אליה, ל-`image_id` ולמספר המחיצה | `{"ok": true, "segments_ready": 0}`. ‏400 `bad_header`/`bad_part` (והמשימה נכשלת). ‏409 `header_changed`: נפתח שוב בכותרת אחרת, הכותרת סופית. ‏409: המחיצה ה-11, או שהאינדקס השלם שלה כבר הועלה. ‏404 `no_stream_index`: המצב כבוי |
| `PUT /api/v1/direct/<task_id>/segments/<n>/<seq>` | קטע: ASCII, **שורה לחתיכה** — `<offset> <zbytes> <xxh64> <blake3 hex>` — כלומר XXH64 ו-BLAKE3 של חתיכה מגיעים תמיד יחד (תנאי 5), עד `SEGMENT_MAX` (256KiB) | `{"ok": true, "status": "stored"\|"same", "segments_ready": N}`. **זה ה-`ack`**: השולח שולח חתיכה רק אחרי שהקטע שלה התקבל (סעיף 4.4 בעיצוב). אותו `seq` בבייטים אחרים — 409 `conflict` והמשימה נכשלת; חור — 409 `hole` והקטע אינו נשמר; מעל התקרה — 413. אחרי `sealed` — 409 כמו היום |

ראש partclone של מחיצה שהאינדקס שלה גדל (`PUT …/head/<n>`) נבדק מול הכותרת שהזרם נפתח בה (אורך, magic של zstd, ‏`head_xxh64`),
כי עוד אין קובץ אינדקס להשוות אליו; אינדקס שלם (`…/index/<n>`, `…/b3/<n>`) למחיצה כזו מסורב בשמו (400, והמשימה נכשלת).
**המניפסט** של מקור כזה נושא לכל מחיצה בזרם `index_chain` — `chain_k = BLAKE3(domain ‖ chain_(k-1) ‖ seq ‖ len ‖ bytes)`,
`chain_0` מחויב ל-`image_id`, למחיצה ולכותרת (`server/rounds/indexchain.py`) — **במקום** `index_xxh64` (עוגן אחד; שניהם = מסורב),
ועם `chunk_b3` כרגיל. `PUT …/manifest` סוגר את **כל** המחיצות: השרת מחשב את השרשרת בעצמו מהקטעים ששמר (לא מערך ש"המקור שלח"),
ומסרב (400, והמשימה נכשלת) כש: חסר `index_chain` למחיצה בזרם (אין downgrade — גם כשנפתח זרם והמניפסט נושא `index_xxh64`), השרשרת שונה,
לא נפתח זרם למחיצה, הקטעים אינם אינדקס עקבי (`chunkformat.parse_index`), או ש-`chunk_b3` אינו ה-BLAKE3 של הרשימה שהצטברה.
אחרי הסגירה השרת כותב את קובץ האינדקס ואת רשימת ה-BLAKE3 **כמו היום**, ורושם במניפסט שהוא מגיש `index_xxh64` שהוא **גזר** מהבייטים
שהשרשרת אומתה עליהם: כך מגירה שחזרה, שכן ו-`apply` קוראים את הקובץ הסגור מול העוגן הקשיח, ללא שינוי. מקלט שקלט את הזרם בעצמו משווה
את `index_chain` שחישב.

`PUT …/manifest` **מסרב** (400, והמשימה והסבב נכשלים) למניפסט של מקור שהעלה אינדקסים, אם למחיצה אחת בזרם חסר אינדקס,
חסר ראש (ב-partclone), ה-XXH64 של האינדקס שהועלה אינו ה-`index_xxh64` שלה, או ש-`readback_chunks` שלה שונה ממספר החתיכות
שבאינדקס. העלאה חלקית אינה "אין העלאה". מקור שלא העלה דבר (סוכן שלפני #3161) אינו מסורב כאן; הגל שלו נכשל בשמו
כשהוא יוצא (`DirectChunks.refusal`: "מחשב הבנייה לא העלה אינדקס חתיכות…"). **אין מנוע אחר ליפול אליו.**

**ההעלאה היא גוף איטי, והשרת אינו סומך על מה שהיה נכון כשהתחילה** (סקירת Codex על #3216). הגוף נכתב לקובץ זמני בתיקיית
האחסון ולא לזיכרון, ורק שתי העלאות נקראות בו בזמן. כשהגוף הסתיים, המשימה והסבב נבדקים **שוב**, תחת אותה נעילה של הכתיבה.
תיקייה של אימג' חי נמחקת רק כשהסבב שלו **אינו `active`** (או בעליית השרת, לפי אותו כלל), ולעולם לא "כי מישהו אחר מעלה עכשיו".

**מה שהמקלטים מורידים מאימג' חי** (אותם נתיבים ואותו שער כמו אימג' מהספרייה):

- `GET /api/v1/images/live_…/index/<n>` — האינדקס שהמקור העלה, בית-בית. המקלט בודק אותו מול `index_xxh64` שבמניפסט.
- `GET /api/v1/images/live_…/manifest-early` — **רק במצב הקטעים (#5521).** המניפסט המוקדם (הפריסה) כמו שהמקור שלח ב-`PUT …/manifest-early`, עם `id` של האימג' (כמו המניפסט הסופי), לפני שהמניפסט הסופי קיים: ה-`manifest` של אימג' חי נשאר 404 עד הסגירה (תנאי 7), ובלי הראוט הזה אין למקלט מה לקרוא לפני שהמגירה כותבת GPT. אותו שער ואותה תקרה כמו הקטעים (`source_gate`, `SEGMENT_GETS_PER_S`). ‏404 `no_early`: לא נשלח מניפסט מוקדם, המצב כבוי, או שהאימג' אינו חי. **המקלט** (`agent/lib/restore/earlyread.sh`) מושך קודם את `manifest`, ורק כשאין — את הראוט הזה, ואז: (א) מסרב למניפסט מוקדם שאינו פריסה (אימג' אחר, `schema` שאינו 1, או שדה שהנתונים קובעים), (ב) עובר ל-`CHUNK_OPEN` (האינדקס של כל מחיצה מגיע בקטעים), (ג) **לפני כתיבת טבלת המחיצות** מוודא שנפתח זרם לכל מחיצה שהפריסה משדרת, אחרת המגירות נכשלות בשם והדיסק לא נכתב, (ד) אחרי המחיצה האחרונה מחליף את הקובץ במניפסט הסופי (הקריאה החוזרת צריכה את מה שהנתונים קבעו), ורק אם הפריסה שנכתבה לדיסק היא הפריסה שלו; אחרת המגירות נכשלות בשם. אין מניפסט כלל: הכישלון הישן, והמכונה חוזרת לדיסק שלה.
- `GET /api/v1/images/live_…/segments/<n>` — **רק במצב הקטעים (#5006).** `{"ok": true, "segments_ready": N, "header": {…}, "sealed": bool,
  "failed": null|"סיבה"}`: כמה קטעים התקבלו ברצף בלי חור, והכותרת שממנה המקלט מחשב `chain_0` בעצמו. **`segments_ready` מגיע רק
  בתשובת ה-HTTPS הזו (תנאי 10)** — לעולם לא בחבילת ANNOUNCE במולטיקאסט, שאינה חתומה; ערך כזה ב-ANNOUNCE מתעלמים ממנו.
- `GET /api/v1/images/live_…/segments/<n>/<seq>` — הקטע כמו ששמור, `application/octet-stream`. המקלט מושך אותו פעם אחת, שומר מקומית,
  ומאותו עותק מחשב את השרשרת ונקראות השורות (תנאי 2); השרת אינו מוסר `chain_k` להאמין לו (תנאי 1). ‏404 `not_ready`: עוד לא הגיע.
  ‏409 `stream_failed`. שני הנתיבים עוברים `source_gate` (חכירה, מכונה רשומה, חבר בסבב פתוח של **האימג' הזה**; אין "פתוח עד שנחתם",
  תנאי 9) ותקרת קצב לכל כתובת מקור (`SEGMENT_GETS_PER_S`, ‏429 `rate`; תנאי 12: משיכה לפי `segments_ready`, לא polling).
- `GET /api/v1/images/live_…/files/<file>` — לאימג' חי אין קובץ בשרת. שני סוגי `Range` נענים (206):
  - **בתוך פריים הראש** (`b < head_zbytes`): מהעותק שהמקור העלה.
  - **חתיכות שלמות** (מתחיל בהיסט של חתיכה ונגמר בסוף של חתיכה, לפי האינדקס): השרת **מעביר את הבקשה למחשב הבנייה**
    (`chunkcast serve`, למטה) ומזרים את התשובה בחזרה, בלי להחזיק אותה (#3209). כך `fetch` עובד גם בהפצה ישירה: מגירה
    שנשלפה וחזרה, ומחשב שדיווח אחרי שהמחיצה נסגרה. המקלט בודק כל חתיכה מול האינדקס בעצמו, כמו תמיד.
    ‏502 `source_unreachable`: אין סבב פעיל, אין כתובת למקור, או שהוא אינו עונה. ‏502 `source_refused`: ענה במשהו שאינו
    הטווח שהתבקש. המקלט רואה הורדה שנכשלה, והחתיכות נשארות חסרות.
  - כל בקשה אחרת — בלי `Range`, או טווח שאינו אחד מהשניים — היא 404 `no_file`. לעולם לא אפסים.

**תשובת ה-hello למקור** (`task.direct`, סעיף 3) — שני שדות נוספים (`DirectChunks.task_fields`):

| שדה | משמעות |
|---|---|
| `engine` | `"chunk"`. לפני שהמניפסט התקבל: "העלה אינדקסים". אחריו: הגל הזה יוצא במנוע החתיכות. **במצב הקטעים (#5601), אחרי `PUT …/manifest-early`**: ההזמנה מגיעה כבר לפני המניפסט הסופי, עם `chunk` (`serve_ports` לפי סדר המחיצות בפריסה, `serve_token`, `order: null`); `order` נשאר ריק עד שהמנוע מתחיל גל, וזה עדיין רק עם המניפסט הסופי (`source_ready`). בלי פריסה, או כשהמצב כבוי, או כשהסבב הסתיים: כמו תמיד. חסר = השרת לא הציע את המנוע, והמקור אינו שולח דבר (`directsend.sh`) |
| `chunk` | רק לגל של המנוע: `{"order": {…} \| null, "done": bool, "error": str \| null}` |
| `chunk.order` | המעבר שהמנוע מבקש עכשיו: `{"seq", "part", "pass", "kbps", "write_kbps", "group", "port", "key", "chunks"}`. ‏`seq` עולה בכל הזמנה, וכל הזמנה מבוצעת פעם אחת. ‏`chunks: true` = מעבר השלמה, והרשימה ב-`GET …/chunks/<seq>`. ‏`null` = השרת מחכה למקלטים |
| `chunk.done` | המנוע סיים את כל המחיצות: כל דיסק חי שלם או נכשל בשמו. המקור **נשאר** עד שהסבב נסגר (`session_state` אינו `running`), ורק אז "ההפצה הושלמה": עד אז הוא עונה לבקשות של חתיכות בודדות (#3209) |
| `chunk.serve_ports` | הפורט של שרת הפריימים של כל מחיצה במקור (TCP): `{"<index>": <port>}`, **לפי הסדר שבו המחיצות נשלחות** (סדר המחיצות בזרם במניפסט החי) — הראשונה ב-7720, השנייה ב-7721, וכן הלאה עד 7729 (`server/core/ports.py`, ‏`directchunk.serve_ports`, ‏#3871, נדב 20/11). מחשב הבנייה מאזין בדיוק בפורט שנקבע למחיצה, ואינו מחשב לפי ה-index; מחיצה בלי פורט במפה אינה מוגשת, ונאמר. `{}` = המניפסט החי עוד לא הגיע. מניפסט חי עם יותר מ-10 מחיצות לשלוח מסורב בשמו (`directchunk.partition_refusal`), ולא גולש לטווח של הכיתות (7730–7739). (עד #3871: `chunk.serve_port`, בסיס שהסוכן הוסיף לו את ה-index.) |
| `chunk.serve_token` | האסימון של הסבב, `secrets.token_hex(16)` (32 ספרות hex): נוצר בשרת בפעם הראשונה שהסבב נשאל עליו, ואותו ערך בכל hello של הסבב. שרתי הפריימים עונים **רק** לבקשה שנושאת אותו. הוא אינו נכתב ליומן (לא של השרת ולא של הסוכן) ואינו עובר בשורת פקודה. חסר = אין שרתי פריימים (ראה למטה) |
| `chunk.error` | הסיבה של גל שנכשל |

**ההזמנה והדיווח:**

- `GET /api/v1/direct/<task_id>/chunks/<seq>` — רשימת החתיכות של מעבר השלמה, `A-B,C-D` בשורה אחת (`text/plain`). ‏404 `no_order`
  כשזו אינה ההזמנה הפתוחה. הרשימה אינה בתוך ה-hello: חוסר מפוזר במחיצה גדולה הוא מאות KB.
- `POST /api/v1/direct/<task_id>/chunk-sent` — `{"seq": N, "state": "sending" | "done" | "failed", "rc": int, "error": str}`.
  ‏`sending` הוא דופק בזמן שהמעבר רץ (הסוכן שולח אותו כל 15 שניות). ‏`done` עם `rc: 0` — המעבר יצא; כל דבר אחר — המעבר נכשל,
  והגל נכשל בסיבה של המקור. התשובה `{"ok": true}`, ועם `"stale": true` כשההזמנה כבר אינה הפתוחה (הגל נסגר). על `stale`, וכך גם על
  תשובת 4xx לדופק (המשימה נסגרה או אינה שלו), המקור **עוצר את `chunkcast` לפי ה-PID שהפעיל** ומפסיק לקרוא: שום דבר אינו ממשיך
  להישלח במולטיקאסט לסבב שנגמר. שרת שלא ענה כלל אינו סיבה לעצור: המעבר ממשיך, ושעון השתיקה של השרת מכריע.
- **מקור ששתק** `lost_wait_seconds` ועוד 150 שניות באמצע מעבר: המעבר נכשל ("מחשב הבנייה הפסיק לדווח…"), והגל איתו.

**המעבר במחשב הבנייה** (`agent/lib/capture/directchunk.sh`): קריאה נוספת של המחיצה, באותם דגלים ובאותו חיתוך של הראשונה —
`partclone | chunkcut | fanout -S -P | chunkcast send --stdin --index <האינדקס של הקריאה הראשונה>`. ‏`chunkcast send --stdin`
לוקח את הפריימים מהזרם לפי הסדר, ומסרב (קוד 9) לזרם שהפריימים שלו אינם מתחילים ונגמרים היכן שהאינדקס אומר, או שנגמר
מוקדם או מאוחר. בזמן שהוא קורא ואינו משדר (חתיכות שאינן ברשימה של מעבר השלמה, או קריאה שמחכה לדיסק) הוא ממשיך
לשדר ANNOUNCE פעם בשנייה: שעון השתיקה של המקלט מתאפס רק מחבילות של השולח, ובלי זה מקלט יצא כ-`stalled` לפני החתיכה שחסרה לו. מעבר נחשב "נשלח" רק כשכל שלב יצא 0, ‏`chunkcast` הדפיס `done`, **וה-sha256 של מה שנקרא הוא ה-`sha256`
שבמניפסט**. אחרת: "הדיסק השתנה בין הקריאות", והמשימה נכשלת.

**ההשלמה.** בגל ישיר `repair.plan` רץ עם `threshold=1`: כל חתיכה חסרה בזמן המעבר, גם למחשב אחד, משודרת שוב מהמקור
במולטיקאסט (ישר מהמקור למשכפלים, בלי השרת באמצע). התקרות (`MAX_REPAIRS`, ‏50% במעבר הראשון) לא משתנות.

**מעבר השלמה אינו קורא את המחיצה שוב (#3209).** `chunkcast send --device <המחיצה> [--head <פריים הראש>] --level <רמת chunkcut>
--chunks-file …` קורא כל חתיכה שברשימה **ממקומה** בדיסק (דרך מפת הסיביות, כמו שהכותב כותב), משווה את ה-XXH64 שלה לאינדקס
של הקריאה הראשונה (דיסק שהשתנה מאז נעצר שם, קוד 9), ודוחס אותה כמו ש-`chunkcut` דחס. הפריים חייב לצאת באורך שבאינדקס, אחרת
גם הוא מסורב. מעבר ממוקד שלא יצא **נאמר ביומן**, והסוכן קורא את המחיצה כולה במקומו (`--stdin`, כמו המעבר הראשון).

**חתיכות בודדות אחרי שהמעבר נגמר (#3209).** מחשב הבנייה מריץ לכל מחיצה `chunkcast serve --listen 0.0.0.0:<serve_ports[n]>
--token-file <קובץ> [--allow <כתובת השרת>] …`: שרת HTTP מינימלי שעונה ל-`Range` של חתיכות שלמות באותם בתים של קובץ
המחיצה, קרואים ונבדקים כמו במעבר הממוקד. השרת מעביר אליו את ה-`fetch` של המקלטים. חתיכה שהשתנתה בדיסק אינה מוגשת:
התשובה נקטעת. השרתים רצים עד שהסבב נסגר, ונעצרים לפי ה-PID שהופעלו בו. מחשב שדיווח `ended` אחרי שהמחיצה נסגרה מקבל
`fetch`, כמו בגל ספרייה, ואינו נכשל עוד בשמו.

**מי רשאי לשאול (סקירת האבטחה של #3216).** לא "מי שבא מהכתובת הנכונה" אלא **מי שמחזיק את האסימון של הסבב**:
- **האסימון** (`chunk.serve_token`, למעלה) מגיע למקור בתשובה ל-hello. הסוכן כותב אותו לקובץ `$RUN_DIR/dserve.token`
  (הרשאות 600) ומעביר ל-`chunkcast serve --token-file`: לא כארגומנט, ש-`ps` מראה, ולא ליומן. הקובץ נמחק כשהשרתים נעצרים.
- **השרת** שולח אותו בכותרת `X-Imagesrv-Serve-Token` של כל בקשה שהוא מעביר. `chunkcast serve` משווה אותו בזמן קבוע
  (כל הבתים נבדקים, בלי קשר למקום ההבדל הראשון), ו**בלעדיו או עם אסימון שגוי עונה 403 וסוגר**, בלי לקרוא דבר מהדיסק.
- **אין אסימון = אין שרת.** `chunkcast serve` בלי `--token-file`, עם קובץ חסר, ריק, קצר מ-16 תווים או עם רווחים:
  יוצא עם קוד 2 ולא מאזין. וכשה-hello אינו נושא אסימון (שרת ישן) הסוכן לא מפעיל שרתי פריימים כלל, ואומר זאת ביומן:
  ההשלמה ב-HTTP נכשלת אז בשמה (502 `source_unreachable`/`source_refused`), כמו בשרת שלא נתן פורט. זה fail-closed (עיקרון 5):
  "לא יכולתי לקבוע מי מורשה" אינו "כולם מורשים".
- **`--allow <כתובת>`** נשאר כשכבה נוספת, והסוכן שולח אותו כשכתובת השרת היא מספר. הוא **אינו תנאי יחיד**: כשכתובת השרת
  היא שם, או שהשרת יוצא מכרטיס אחר, האסימון הוא שמגן.
- **האסימון חי בזיכרון השרת, לסבב אחד.** אתחול של השרת מכשיל את הסבב ממילא (#3094), ואסימון של סבב שהסתיים נזרק.

**תקרת זמן לבקשה.** `chunkcast serve` קורא את הבקשה תוך **10 שניות מתחילת החיבור** (`SV_READ_MS`), לא 30 שניות לכל `recv`:
חיבור שמטפטף בייט כל כמה שניות נסגר בתקרה, והבא בתור נענה. **תשובה אחת לחיבור**: אחרי התשובה (גם 403 ו-416) החיבור נסגר
(`Connection: close`), בלי keep-alive. השרת עונה לחיבור אחד בכל פעם, ולכן זו התקרה שמונעת מחיבור אחד לתפוס אותו.

**הקצב והכרטיס.** הקצב נבחר בשרת (`drive_rates.decide(direct=True)`, הגג `chunk.max_bitrate`;
`app.wave_bitrate`) ומגיע למקור כ-`order.kbps`. הזרם יוצא מהכרטיס של מחשב הבנייה,
ולכן בחירת הכרטיס של השרת והשער "שידור כבוי בכרטיס" אינם נשאלים.

**מה שעדיין לא נבנה:** קריאה אחת של הדיסק (#1706) — דורשת מקלט שמקבל אינדקס שגדל תוך כדי הזרם. **מה שנבנה ולא נבדק על ברזל
ולא במעבדת ה-VM** (14/11): הכול, ובמיוחד מגירה שנשלפה וחזרה בגל ישיר (ה-`fetch` שלה עובר עכשיו דרך השרת למקור, אבל
`drawerback.sh` עצמו לא הורץ מולו), והזהות בית-בית בין הפריים ש-`chunkcut` חתך לפריים ש-`chunkcast` דוחס מאותה חתיכה על
המעבד והספרייה של מחשב בנייה אמיתי.

### תחנה בודדת — יוניקאסט

אותו קובץ. מקור הזרם הוא `GET` של קובץ המחיצה ב-HTTP: בחתיכות לאימג' בפורמט 2 (`chunksingle.sh`, #3171), ובכותב הישן לכל השאר. פורמט אחד לכל המסלולים — אין מסלול "מיוחד" לשחזור בודד.

### אימות

ה-`sha256` מחושב על **הבייטים הדחוסים כפי שהתקבלו**, לפני `zstd -d`, ומושווה לשדה של אותה מחיצה במניפסט. אי-התאמה → היעד `failed`. במולטיקאסט אין בקשה חוזרת — כשל אימות מדווח, לא מתוקן בשקט.

**‏`sha256` שלא חושב אינו `sha256` שלא תאם** (‏#73). ההשוואה נעשית רק על ערך שנקרא בחזרה — ‏64 ספרות hex — ולא על מה ש-`sha256sum` הספיק לכתוב לקובץ. עד כאן היה ענף כשל אחד, והוא בלע גם את המקרים שבהם הבדיקה **כלל לא נעשתה**: ‏`fanout` שנהרג באמצע הזרם מותיר בייטים חלקיים, ה-`sha256` בהכרח אינו תואם, וההודעה שיצאה — "אי-התאמת sha256" — שלחה את הטכנאי לחפש בספרייה אימג' פגום שאינו קיים. זו הצורה המסוכנת של עיקרון 5: לא היעדר בדיקה שנראה כהצלחה, אלא היעדר בדיקה שמתחזה לראיה חיובית. ארבע סיבות, ארבע הודעות, כי הן שולחות לארבעה מקומות שונים:

- **פג הזמן — הזרם לא הגיע** — מונה הזרם (‏`fanout -P`, עד #1438 ‏`pv`) עמד עד שפגה התקרה. אין מה להשוות.
- **הפצת הזרם למגירות נכשלה (`fanout rc=…`)** — הכותב המקבילי יצא בקוד שאינו `0`/`1` (‏`137` של ה-OOM killer, ‏#21; ‏`2` שלו עצמו). הבעיה במכונה, לא באימג'. ‏`1` הוא **לא** כזה, וגם **אינו** אומר שהזרם הגיע עד סופו: כשהמגירה האחרונה מתה fanout מפסיק לקרוא stdin ויוצא 1 (#440). אין הודעה גלובלית במקרה הזה — כל מגירה מדווחת מ-`fanout.out`, ‏`pipeline.rc` ו-`partclone.log`. חסר דיווח הוא מצב שלישי ("אין דיווח"), לא "הדיסק תקין" ולא "הרשת נקטעה".
- **הזרם נקטע לפני סופו (`מקור rc=…`)** — ‏`source.rc` הוא `$?` של `curl`, שנלכד לקובץ כי `$?` של צינור ב-POSIX sh הוא של האחרון בלבד. **הוא אמין כסיבת רשת/שרת רק כששלושת אלה יחד:** fanout דיווח `ok` על המגירות (ראה EOF, ‏`fanout.rc=0`), ‏`source.rc` שונה מ-0, וה-sha אינו תואם. ‏`141` (SIGPIPE על stdout) **אינו** כזה: פירושו שאנחנו סגרנו את הצינור — בדרך כלל כי fanout הפסיק לקרוא אחרי שמגירה מתה — לא שהרשת קטעה. שרת שנעצר מייצר EOF או פקיעת `--speed-time` של curl, לא SIGPIPE.
- **אי-התאמת sha256** — יש ערך, הוא נקרא בחזרה, והוא שונה. **רק כאן** מותר להאשים את האימג'.

ה-`sha256` התואם הוא הראיה החיובית שהזרם הגיע שלם, ולכן הוא נשאל **ראשון**: קוד יציאה חריג במקור, על זרם שאומת בייט-בייט, אינו כשל.

ה-`sha256` מעיד על מה ש**התקבל**, לא על מה שנכתב, ולכן הוא לבדו אינו מספיק ל-`done`. ‏**#1805:** ועל מה שנכתב מעידה רק הקריאה החוזרת מהדיסק (`targets[].readback`, סעיף 4) — אחרי שלושת אלה, ולפני ההרחבה. יעד עובר ל-`done` רק כששלושת אלה יחד: הטבלה נקראה בחזרה מהדיסק (שלב 2), כל מחיצה שבמניפסט אכן נכתבה — **ספירה מול מספר המחיצות שבמניפסט**, ולא "אף אחד לא סימן `failed`" — וכל `sha256` תואם. תוכנית מחיצות שלא הצליחה להיקרא במלואה מהמניפסט אינה תוכנית: היעד `failed` לפני השידור הראשון.

### יחידות ההתקדמות

`bytes_written` ו-`bytes_total` בסעיף 4 סופרים **בייטים דחוסים שנמסרו לצינור** לכל יעד — לא בייטים שאומתו על הדיסק. המונה זז כשה-fd קיבל אותם; `state=done` הוא האישור שהצד השני (partclone) יצא 0 (‏#427). שם השדה נשאר כי `schema` 1, והכזב היה במשמעות לא בשם. `bytes_total` מצטבר לסבב שלם = `total_compressed_bytes` מהמניפסט.

**מי סופר, בכל מסלול** (‏#25). "לכל יעד" הוא הדגש: כשהיעדים בריאים המספרים אכן זהים, אבל יעד שנכשל באמצע קופא על מה שקיבל — ומספר שאינו יכול להיות שונה בין היעדים אינו מדידה שלהם.

- **תחנה בודדת** — יעד אחד, `fanout -P` אחד בצינור שלו (‏#1444; עד אז `pv`), שגם מגבב (‏`-S`) ומזין fifo שממנו `zstd -d | partclone` קוראים. המונה הוא היעד.
- **חדר השיכפולים** — הזרם מגיע פעם אחת, ומונה הזרם (‏`fanout -P`, עד #1438 ‏`pv` שלפניו) מודד את **הזרם של המכונה**, לא מגירה. לכן **הכותב המקבילי (‏`fanout`) הוא שסופר**: הוא היחיד שיודע כמה מהזרם נכנס בפועל לכל מגירה, והוא כותב לכל יעד מונה משלו — קובץ `<fifo>.bytes` לצד ה-fifo, מספר עשרוני בשורה, מתווסף כל שנייה (בדיוק הפורמט של `pv -n`, כדי שהדווח יקרא את שני המסלולים באותה שורת קוד). ‏`agent/lib/core/progress.sh` מחזיק לכל יעד **מצביע** לקובץ המונה שלו (‏`targets/<dev>/counter`) — מי שמריץ את הכתיבה מצהיר איפה האמת, והדווח אינו מנחש בין שני קבצים.
- מונה שלא ניתן לפתוח או לכתוב אליו נאמר ל-`stderr` (ומשם ליומן הסוכן) ונסגר. מגירה **אינה** נכשלת בגלל פס התקדמות — אבל השתיקה גם לא נשארת בלי הסבר.

---

## 20. זיכרון הכיווץ של דיסק המקור (‏#926)

‏#87 מכווץ את מחיצות ה-NTFS של דיסק הבנייה לפני הקליטה ומחזיר אותן
אחריה (סעיף 1, `shrunk_from_bytes`; ‏#929 — כולן, לא רק האחרונה). הפריסה
המקורית ישבה ב-`targets/<disk>/shrunk` — ‏tmpfs — ואובדן חשמל או אתחול בין
`ntfsresize -s` לבין ההחזרה השאיר את הדיסק מכווץ בלי שאיש יודע. אותה
משפחה כמו #856 ו-#874, ואותו פתרון: **השרת זוכר, לפי סידורי.** מה שאינו
בהיקף: אובדן חשמל **תוך כדי** `ntfsresize` — הרס מערכת קבצים, אין הגנה
בשום כלי (מחשב נייד — על מטען).

### `POST /api/v1/agent/shrink-open` — לפני הכתיבה הראשונה למקור

> **‏#1466 (16/10): הסוכן כבר אינו שולח `shrink-open`.** הקליטה מכווצת עותק
> בזיכרון והמקור אינו נכתב, ולכן אין מה לזכור. הנתיב נשאר בשרת לסוכנים
> ישנים, ו-close/note וההצעה באתחול נשארים לרשומות שנפתחו לפני כן.

נשלח מ-`shrink_before_capture` **אחרי** שהאדם ליד המכונה אישר ו**לפני**
‏`ntfsresize -s` הראשון. **רשומה אחת לדיסק**, עם `partitions` — הכניסה
המלאה של **כל** מחיצה שתכווץ, בסדר הכיווץ (‏#929). **לא best-effort**: בלי
200 עם `ok: true` ו-`id` — **הכיווץ לא מתחיל**, והקליטה נכשלת בשם (עיקרון
5: בלי רשומה אין כתיבה). שרת שקדם ל-#929 אינו מכיר `partitions` ועונה
`400 bad_layout` — ולכן סוכן חדש מול שרת ישן **אינו מכווץ**: זיכרון של
חצי מהמחיצות גרוע מאין זיכרון.

```json
{
  "mac": "b4:2e:99:07:1a:c4", "dev": "sda", "serial": "S3TWNE0JB04745", "port": 1,
  "model": "Samsung SSD 870", "image_name": "win11-office", "task_id": "tsk_1a2b",
  "partitions": [
    { "idx": 3, "start_sector": 1085440, "size_sectors": 998244352,
      "type_guid": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7",
      "unique_guid": "4C7B1E00-0000-4000-8000-000000000003",
      "attrs": "0000000000000000", "name": "Basic data partition",
      "ntfs_bytes": 511101108224 },
    { "idx": 4, "start_sector": 999329792, "size_sectors": 104857600,
      "type_guid": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7",
      "unique_guid": "4C7B1E00-0000-4000-8000-000000000005",
      "attrs": "0000000000000000", "name": "Data", "ntfs_bytes": 53687091200 }
  ]
}
```

- תשובה: `{"ok": true, "id": 5}`. ‏`400` עם `code` — `bad_mac` / `no_serial`
  (דיסק בלי סידורי: אין למה להצמיד זיכרון, ולכן **אינו מכווץ** — "קלטו
  בלי לכווץ") / `bad_layout` (‏`partitions` רשימה לא ריקה, ובכל מחיצה `idx`,
  `start_sector`, `size_sectors`, ‏`type_guid` חובה, ‏`idx` ייחודי — בלעדיהם
  אין מה להחזיר; גוף שקדם ל-#929, עם מחיצה אחת בשדות העליונים, עדיין
  מתקבל כרשימה של אחת). ‏`403` `unknown_mac` (‏#2487) — ‏MAC שאינו רשום; ‏`403`
  `serial_not_reported` (‏#2492) — ‏`serial` אינו מה שה-MAC הזה דיווח ל-`dev` הזה ב-hello
  האחרון. ‏`409` `already_open` (עם `id` ו-`opened_at`): כבר יש רשומה פתוחה **של המכונה
  הזאת** על הסידורי (‏#2492: רשומה של מכונה אחרת אינה חוסמת — ה-hello מציע לכל מכונה רק
  את שלה, ושתיהן גלויות בקונסולה; ‏close/note ממילא רק של הבעלים) — לפי
  הזיכרון הדיסק מכווץ, ולא מכווצים פעמיים. הסוכן בודק זאת גם **לפני** השאלה, מתוך `shrink_open` של ה-hello
  שהביא את המשימה, כדי לא לשאול אדם על כיווץ שיסורב.
- הסוכן קורא את הקוד עם `-w '%{http_code}'` ובלי `-f`: ‏409 ו-000 הן שתי
  תשובות שונות, ו-`-f` היה מקפל את שתיהן ל-22.
- ‏`size_sectors` הוא הגודל **המקורי**; `ntfs_bytes` — גודל המחיצה לפני
  הכיווץ (מידע). יומן: `shrink_open`.

### `POST /api/v1/agent/shrink-close` — אחרי החזרה מוצלחת

```json
{ "mac": "b4:2e:99:07:1a:c4", "serial": "S3TWNE0JB04745", "id": 5 }
```

- נשלח מ-`shrink_restore_source` רק אחרי שהטבלה, `ntfsresize -f -f`
  ו-`ntfsfix -d` הצליחו **בכל המחיצות** של הרשומה — גם בסוף קליטה וגם
  מההצעה באתחול. החזרה שנכשלה, ולו במחיצה אחת, **אינה** סוגרת: הדיסק עדיין
  מכווץ. ‏`404` `not_open` כשאין רשומה פתוחה (סגירה של מה שאינו פתוח אינה
  "ok", עיקרון 5). `id`, אם נשלח, חייב להיות אותה רשומה.
- **רק המכונה שפתחה את הרשומה סוגרת אותה** (‏#2413): ‏`mac` שעבר את שער
  הזהות אבל אינו ה-`mac` של הרשומה — ‏`403` `not_owner`, ויומן `shrink_refused`
  (‏"shrink-close: ‹mac› is not ‹owner›…"). עד #2413 תחנה אחרת עם חכירה תקפה
  סגרה רשומה של דיסק שאינו שלה לפי הסידורי, והתזכורת להחזיר אותו לגודלו
  נעלמה. ‏מאז #2492 גם ה-hello מציע את הרשומה רק למכונה שפתחה אותה (`shrink_open`,
  סעיף 3); דיסק שעבר מכונה — את הרשומה סוגרים ב"נקה" בקונסולה, בגלוי ובשם המשתמש.
- סגירה שנכשלה (רשת) היא **אזהרה** ביומן הסוכן, לא כשל קליטה: הדיסק כבר
  בגודלו; הרשומה נשארת כתומה בקונסולה, וה-hello של האתחול הבא מביא אותה —
  הסוכן רואה שכל המחיצות כבר בגודלן המקורי ומלאות, וסוגר בלי לשאול.

### `POST /api/v1/agent/shrink-note` — למה הרשומה עדיין פתוחה

```json
{ "mac": "b4:2e:99:07:1a:c4", "serial": "S3TWNE0JB04745", "id": 5,
  "note": "המקור לא הוחזר לגודלו אחרי הקליטה: ntfsresize could not grow the filesystem back …" }
```

- נשלח כשההחזרה **נכשלה אחרי שהטבלה כבר נכתבה** (סקירת Fable על #946):
  המחיצה בגודלה המקורי, מערכת הקבצים בפנים עדיין מכווצת, וווינדוס אינו
  יכול להרחיב (אין שטח לא-מוקצה). הרשומה נשארת פתוחה, והקונסולה מציגה
  את הסיבה לצידה (`note`, עד 400 תווים). best-effort: כשל בשליחה נרשם
  ביומן הסוכן. `400` `bad_note` (ריק), `404` `not_open`, ‏`403` `not_owner` (‏#2413,
  כמו shrink-close). יומן: `shrink_note`.
- **הסוכן באתחול אינו סוגר רשומה רק כי המחיצה בגודלה:** `shrink_offer_disk`
  קורא `ntfsresize --info` (קריאה בלבד) ומשווה את גודל הווליום למחיצה.
  קטן ביותר מקלאסטר אחד — שאלה ליד המכונה: "[1] Grow the filesystem to fill
  the partition / [2] Leave" (‏`ntfsresize -f -f` → ‏`ntfsfix -d`, **בלי לגעת
  בטבלה**), וסגירה רק אחרי מתיחה מוצלחת; מתיחה שנפלה — `shrink-note`.
  גודל ווליום שלא נקרא — לא נסגר ולא נשאל ("לא הצלחנו לבדוק" אינו
  "מתאים"), אזהרה ביומן.

### מה נשמר (טבלת `shrink_records`)

שורה לכל פתיחה: הזהות (`serial`), המקום (`mac`, `dev`, `port`, `model`),
ההקשר (`image_name`, `task_id`), **כל** הכניסות ב-`partitions` (JSON,
‏#929) והכניסה **הראשונה** גם בעמודות (`idx`, `start_sector`,
`size_sectors`, `type_guid`, `unique_guid`, `attrs`, `name`, `ntfs_bytes` —
לקורא שקדם ל-#929; שורה שנפתחה לפניו היא `partitions` ריק והעמודות הן
הרשומה), ‏`opened_at`, ‏`note` (הסיבה מ-`shrink-note`),
ו-`closed_at`/`closed_by` (‏`agent` = הוחזר; שם משתמש = "נקה" מהקונסולה).
פתוחה = `closed_at IS NULL`. אינדקס על `(serial, closed_at)`. ‏`idx`
ו-`size_sectors` חייבים להיות ≥ 1 (‏`bad_layout`): ‏GPT מתחיל מכניסה 1,
ומחיצה בת 0 סקטורים אינה מחיצה. הקונסולה (הכרטיס "דיסקים מכווצים") מציגה
"מחיצה 3 כווצה … (511.1 GB); מחיצה 4 כווצה … (53.7 GB)".

### הקונסולה — `GET /api/console/shrink-records` · `POST …/{id}/clear`

- ‏`GET` (מחובר, גם deploy): הרשומות הפתוחות, החדשה ראשונה — הכרטיס
  "דיסקים מכווצים" בדף המחשבים, **כתום** (`disk-smart` בלי `failed_last`:
  ווינדוס עולה מהדיסק הזה), עם הסידורי, המכונה·חריץ, מתי, "מחיצה N כווצה
  לקליטה ולא הוחזרה לגודלה המקורי (X GB)" והאימג'. לצד "דיסקים אדומים"
  (‏#874) ומאותו `loadMachines`.
- ‏`POST …/{id}/clear` (admin): "נקה" — המפעיל הרחיב את המחיצה בעצמו
  (Disk Management) או החליף את הדיסק. רשומה שכבר נסגרה או שאינה קיימת —
  `404`. יומן: `shrink_cleared`. ההחזרה עצמה **אינה** נעשית מהקונסולה —
  רק ליד המחשב, אחרי בחירה (עיקרון 1: הסוכן אינו נוגע בדיסק בלי משימה או
  שאלה מפורשת).

### מה שאסור

- לכווץ בלי רשומה, או להסיק "אין רשומה = לא כווץ" מתשובה שלא נקראה
  (‏`shrink_records_refresh` משאיר את הקריאה הקודמת, כמו `disk_failures_refresh`).
- להחזיר לפי הרשומה בלי לקרוא את הכניסה מהדיסק קודם: תחילה או GUID ייחודי
  שאינם תואמים = לא אותה מחיצה, שום דבר לא נכתב.
- להחזיר בלי אדם: בלי תשובה — "השאר".
- לסגור רשומה כי **המחיצה** בגודלה בלי לבדוק ש**מערכת הקבצים** ממלאת אותה
  (טבלה שנכתבה ומתיחה שנפלה נראית בדיוק כך).
- להציע, להחזיר או **לסגור** כששני דיסקים במכונה מדווחים את אותו סידורי
  (‏"0000000000000000" של גשר USB, ‏VM בלי סידורי): הרשומה יכולה להיות של
  כל אחד, ושחזור מאותו אימג' שומר תחילה ו-GUID ייחודי (#26) — השער השני
  אינו מבחין. אזהרה ביומן, שום דבר לא נכתב ולא נסגר.

---

## 25. מיקומי אחסון — תיקייה / NFS / SMB / iSCSI (‏#1066 שלב א')

הספרייה מאחדת כמה מיקומים. `--images` הוא המיקום המובנה `loc_local`
("מקומי") — נוצר בעלייה, לא ניתן להסרה. שאר המיקומים הם NFS / SMB /
iSCSI שהמפעיל חיבר. **לא** לערבב עם `storage_nodes` (היררכיית שרתים,
סעיף 18).

הקונסולה (שלב ב') אינה כאן. החוזה של המסך הוא המוקאפ המאושר של 18/09 (מוקאפ עיצוב פנימי, אינו מתפרסם).

### מה נשמר (טבלת `storage_locations`)

| עמודה | |
|---|---|
| `id` | `loc_local` או `loc_` + 8 הקסה |
| `name` | שם תצוגה |
| `type` | `local` / `nfs` / `smb` / `iscsi` |
| `params_json` | לפי סוג (להלן). סודות **לא** חוזרים ב-GET |
| `mount_point` | נתיב העיגון. ל-`loc_local` זה `--images` |
| `state` | `connected` / `unreachable` / `disconnected` / `unchecked` |
| `state_since` | מתי המצב הנוכחי התחיל |
| `state_detail` | סיבה (למשל `no route to 10.44.3.75:3260`) |
| `last_images_json` | מטמון האימג'ים כשהדיסק לא נגיש (עיקרון 3) |
| `last_df_json` | `free_bytes` / `total_bytes` / `checked_at` |

`params` לפי סוג:

* **local** — `{path}` (‏`mount_point` כשם חלופי)
* **nfs** — `{server, export, version, readonly}`
* **smb** — `{server, share, username, secret, domain, readonly}` (`secret` לא נחשף ב-GET)
* **iscsi** — `{portal, iqn, chap_user, chap_secret, auto}` ואחרי login
  `{device_by_path, fs_type, fs_label, fs_size}`

‏**סודות אינם בגיבוי (#2460, הכרעת נדב 06/11).** ‏`secret` ו-`chap_secret` (‏`SECRET_KEYS`) יוצאים מ-`params_json` בכל עותק גיבוי של ה-DB (האוטומטי, ההורדה מהקונסולה, `backup-server.sh`) — באותה פונקציה שמוציאה את `console_secret` (#2424), עם `VACUUM`. ה-DB החי אינו משתנה. בשורה שה-GET מחזיר, ‏`secret_missing: true` = יש `username` (SMB) או `chap_user` (iSCSI) ואין סוד — שרת ששוחזר מגיבוי; הקונסולה מציגה במגירת המיקום שדה להקלדה מחדש ו"התחבר" (‏`POST /{id}/connect` עם `{secret}`).

‏**מה הלקוח קובע ומה השרת קובע (#2468).** ‏`/test` והיצירה שומרים רק את
המפתחות שלמעלה לכל סוג (‏`storage_locations.CLIENT_PARAMS`); כל השאר נזרק.
‏`device_by_path`, ‏`fs_type`, ‏`fs_label`, ‏`fs_size` ו-`uuid` נקבעים **בשרת
בלבד** — הם מגיעים לפירמוט ול-`/etc/fstab` כ-root:

* ‏`device_by_path` — רק מתשובת `iscsi_login`: הקישור
  `/dev/disk/by-path/ip-<portal>-iscsi-<iqn>-lun-<n>` של LUN שלם (לא `/dev/sdX`
  ולא `-partN`). ערך שמור שאינו בצורה הזו (שורה מלפני התיקון) נחשב "אין
  התקן" — אין פירמוט, אין עיגון ואין שורת fstab עד login.
* ‏`fs_type` — מ-`blkid` של הדיסק, ורק `ext4` / `xfs` / `btrfs`; אחרת `409`.
* ‏`fstab_write` מסרב לבלוק כולו כששדה ריק או מכיל רווח או תו בקרה.

### validation לשמות רשת (‏#1123) — ‏`400` בשם השדה, לפני שכלי כלשהו רץ

מה שמגיע מהקונסולה נכנס ל-argv של `mount`/`showmount`/`iscsiadm` ול-opts
של fstab; רווח או פסיק בתוכו הם הזרקת אפשרות (`,rw`) או שדה fstab חדש.
לכן whitelist (`storage_locations.validate_params`), ב-`/scan`, ‏`/test`
וביצירה:

| שדה | מותר |
|---|---|
| `server` / host של `portal` | ‏IP (v4/v6) או hostname לפי RFC 1123 (תוויות `[A-Za-z0-9-]`, ≤63 כל אחת, ≤253 סה"כ) |
| `export` (NFS) | מתחיל ב-`/`, בלי רווח, פסיק או תווי בקרה |
| `version` (NFS) | `[0-9]+(.[0-9]+)?` |
| `share` (SMB) | `[A-Za-z0-9_.$-]+` |
| `username` / `domain` (SMB) | בלי תווי בקרה ובלי `=` (שורה בקובץ ה-credentials) |
| `secret` / `chap_*` | בלי תווי בקרה |
| `portal` (iSCSI) | `host[:port]`, ‏IPv6 בסוגריים `[fd00::75]:3260`, פורט 1–65535 |
| `iqn` | ‏RFC 3720: `iqn.YYYY-MM.reverse.domain[:id]` · `eui.<16 hex>` · `naa.<16|32 hex>` |

**מיקום `local` — `path` מוגבל (#2444).** השרת רץ כ-root, יוצר ב-`path` תיקיית `images/`
וכותב קובץ בדיקה; בלי הגבלה מנהל יכול היה להצביע על `/etc`. ‏`storage_locations.local_path_problem`,
ב-`POST /test` וביצירה (`400` "נתיב לא מורשה למיקום מקומי…") **בלבד** — אין נתיב עריכה
אחר, ושורה שכבר שמורה ב-DB אינה נבדקת מחדש (`check`/`connect`/רשימה ממשיכים לעבוד,
גם אם הנתיב שלה כבר אינו עומד בכלל). הנתיב מותר רק אם, **אחרי `realpath`** (כלומר `..`
וקישורים סימבוליים נפתרו), הוא: (א) בתוך `data_dir` של השרת, או (ב) תחת `/srv`, או
(ג) על/מתחת לנקודת עיגון קיימת **שאינה `/`** (ההוק `is_mount` — מעוגן אצל PID 1 וגם
אצל השירות; עיגון שאי אפשר היה לבדוק נחשב לא-עיגון, עיקרון 5). ענפי מערכת —
‏`/proc /sys /dev /run /boot /etc /usr /bin /sbin /lib* /root` — אסורים **גם כשהם מעוגנים**.
**‏Fable על #2444:** גם `/var`, ‏`/tmp`, ‏`/opt`, ‏`/srv/imagesrv/boot` ו-`/srv/tftp` — והסדר
הוא: (1) בתוך `data_dir` → מותר (ברירת המחדל `/var/lib/imagesrv` יושבת תחת `/var`);
(2) תחת ענף אסור, **לפי prefix אחרי `realpath`** → ‏`400`, גם כש-`/var` מעוגן בנפרד וגם
תחת `/srv` המותר; (3) רק אז `/srv` ונקודת עיגון. בלי זה `/var` מעוגן בנפרד פתח את
`/var/lib/dpkg` ו-`/var/spool/cron`, ו-`/srv` פתח את עצי האתחול של השרת עצמו.
**‏#2462 — לפני שלב (1):** עצי האתחול נדחים לפי הערכים **בפועל** של `--boot-dir`
ו-`--tftp-root` (ה-router מקבל אותם מ-`create_app`), בנוסף לברירות המחדל, וגם כשהם
בתוך `data_dir`; וכך גם מה שהשרת מחזיק בתוך `data_dir` (‏`DATA_DIR_RESERVED`: ה-DB
וקובצי ה-WAL שלו, ‏`console-tls/`, ‏`interserver/`, ‏`email-accounts/`, ‏`secondaries/`,
‏`netcfg/`, ‏`storage/` ועוד). ‏`data_dir` עצמו ותיקייה חדשה בתוכו נשארים מותרים.
נתיב יחסי, ריק, או עם תווי בקרה — `400`. **אינו משפיע על `backup-target`** (שמשתמש
ב-`validate_params` בלבד ומקבל נתיבי גיבוי כמו `/mnt/backup`), ולא על "הוסף כונן" (#1988).

### סודות — איפה הם חיים (‏#1123)

* **SMB.** הסיסמה **לעולם לא** ב-argv של `mount`/`smbclient` ולא ב-`/etc/fstab`
  (שניהם נראים ב-`ps`, ב-journald ולכל מי שקורא fstab). היא נכתבת
  לקובץ credentials בפורמט של `mount.cifs` (`username=`/`password=`/`domain=`),
  ‏**0600**, ב-`/etc/imagesrv/creds/<location_id>`, ו-`mount` ו-fstab מקבלים
  `credentials=<path>`. הכתיבה דרך ה-hook ‏`creds_write(path, creds)`
  (אטומית, tmp + `os.replace`), המחיקה דרך `creds_remove(path)` — בהסרת
  המיקום. בדיקת חיבור (`/test`) וסריקה (`smbclient -A`) כותבות קובץ זמני
  (`test-…` / `scan-…`) ומוחקות אותו ב-`finally`. ה-`secret` נשאר גם
  ב-`params_json` (ה-DB ב-`/var/lib/imagesrv`, root) — הוא המקור לכתיבת
  הקובץ מחדש ב-`connect`; ‏`public_params` מסתיר אותו ב-GET.
* **CHAP (iSCSI).** ‏`chap_secret` **נשאר** ב-`params_json` במודע: ‏`connect`
  אחרי ניתוק מריץ `iscsi_login` מחדש ומחיל את הסוד על רשומת ה-node. **הסוד לא
  עובר ב-argv** (‏#1983): ל-iscsiadm אין קובץ credentials, ולכן הוא כותב לרשומה
  אסימון אקראי ב-`-o update`, והשרת מחליף את האסימון בסוד בקובץ הרשומה תחת
  `/var/lib/iscsi/nodes/<iqn>/` (‏root, ‏0600). רשומה שלא סומנה = כישלון, בלי login.
* **discovery אינו כותב רשומות** (‏#1983, ‏CVE-2026-44943): ‏`iscsiadm -m discovery
  -o nonpersistent`. רשומת node נוצרת רק ב-`iscsi_login` (‏`-o new`, ורק כשאין
  רשומה: על קיימת הוא היה מוחק אותה ואת הסוד שבה), אחרי ש-IQN והפורטל עברו את
  הטבלה למעלה. שם שה-SendTargets החזיר ואינו IQN — נדחה ונספר: ‏`rejected` ב-`/scan`,
  אזהרה ב-`/test`; כולם נדחו = ‏`409`, לא רשימה ריקה.
* **הגילוי בלי CHAP** (‏#2606, ממתין לאישור נדב): ה-CHAP של המיקום (`chap_user`/`chap_secret`)
  הוא `node.session.auth.*` — של ה-session ב-`iscsi_login` בלבד. ‏`iscsi_discover(portal)` אינו
  מקבל פרטי אימות, ‏`/scan` ו-`/test` אינם מעבירים אותם אליו, והאשף אינו שולח אותם ב-"גלה יעדים"
  ואומר ליד התיבה שה-CHAP חל על ההתחברות ולא על הגילוי. **יעד שדורש CHAP כבר בגילוי
  (‏`discovery.sendtargets.auth.*`) אינו נתמך** — הגילוי נכשל מולו בגלוי (‏`409` עם השגיאה של
  iscsiadm). הסיבה: ‏`-m discovery` אינו מקבל פרמטרי אימות; ‏`-m discoverydb` כותב רשומת discovery
  לדיסק, הסוד שלו עובר ב-`-v` (‏argv), ושילובו עם `-o nonpersistent` לא נמדד מול יעד.

ארבעה מצבים, כמו APD/PDL ב-vCenter — לא אחד אפור:

| מצב | משמעות | המנטר (כל 60ש') |
|---|---|---|
| `connected` | מעוגן ונקרא | נבדק; כשל → `unreachable` |
| `unreachable` | מעוגן, הבדיקה נכשלה | נבדק; הצלחה → `connected` |
| `disconnected` | המפעיל ניתק | **לא** נבדק עד `connect` |
| `unchecked` | נשמר ועדיין לא הורצה בדיקה | |

### דיסק iSCSI — שלושה מצבים (לא שניים)

`GET /{id}/disk` אחרי login. `disk_status`:

* `fs` — blkid זיהה מערכת קבצים. ברירת המחדל: עיגון בלי פירמוט.
* `empty` — ראיה חיובית לריק (blkid בלי חתימה **וגם** 1MB אפסים).
* `unknown` — לא הצלחנו לקרוא. **אין פירמוט** (409).

פירמוט (`POST /{id}/format`) מאחורי חלון אישור עם כפתור אדום, בלי הקלדת ה-IQN (#1270;
הקונסולה שולחת את ה-IQN לבד כהגנת API). דיסק עם FS
דורש גם `wipe: true`.

### "הוסף כונן" — כונן ריק בשרת (‏#1988, הכרעת נדב 22/10)

כונן ריק שהותקן בשרת הופך למיקום `local`. אותה זרימה
(`server/storage/disks.add_disk`) מהקונסולה ומהמסך של השרת (DCUI, הגדרות ←
"הוספת כונן"); נעילה אחת לשניהם (`<data_dir>/add-disk.lock`).

* **`GET /api/console/storage-locations/disks`** (admin) →
  `{"items": [...], "hidden": [...]}`. כל פריט:
  `{device, name, size_bytes, model, serial, bus}`; ב-`hidden` גם `reason`.
  ‏`items` = **ריק לפי ראיה**: דיסק שלם, כתיב, לא נשלף/USB, בלי ילדים,
  בלי `PTTYPE`/`FSTYPE` ב-`lsblk -J -b`, **וגם** `blkid -p` יצא 2 (אין שום
  חתימה — FS, טבלת מחיצות, RAID) **וגם** 1MB בראש הכונן ובסופו אפסים.
  כשל בקריאה = לא ריק, עם הסיבה (עיקרון 5). רשימה שלא נקראה = `503`/`409`,
  לא `items: []`.
* **`POST /api/console/storage-locations/add-disk`** (admin) —
  `{device, serial, size_bytes, name, confirm_erase: true}`. בלי
  `confirm_erase: true` → `422` (האישור הוא הכפתור האדום "כל המידע בכונן
  יימחק"; בלי הקלדה, #1270). הכונן נבדק **שוב** מול רשימה טרייה, עם אותו
  `serial` ואותו `size_bytes` (שם התקן זז בחיבור חם) — אחרת `409` ושום דבר
  לא נמחק. אז: ‏`prepare_disk` (‏GPT, מחיצה אחת `1MiB..סוף`, ‏`mkfs.ext4 -L
  <loc_id>`, ‏`blkid -p` מחזיר `TYPE=ext4` ו-UUID) → `mount UUID=…` ב-
  `<data_dir>/storage/<name|loc_id>` → קובץ בדיקה נכתב, ‏fsync, נקרא בחזרה
  ונמחק → `images/` → `df` → השורה (`connected`) → fstab. כל כשל: `umount`,
  בלי שורה, ושורת fstab שנכתבה מוסרת; התשובה אומרת באיזה שלב. כשל **אחרי**
  החלוקה משאיר כונן מחולק — לכן הוא לא יופיע שוב כריק, וההודעה אומרת זאת.
* **השורה:** `type: "local"`, ‏`params = {uuid, fs_type, device, partition,
  serial, model, size_bytes}`; ‏`type_label` = "כונן". האימג'ים ב-`images/`
  תחת ה-mount (לא בשורש, שם `lost+found`).
* **fstab:** `UUID=<uuid> <mount> ext4 defaults,nofail,x-systemd.device-timeout=10s 0 0`
  — **בלי** `_netdev` (כונן מקומי; `fstab_write` מוסיף `_netdev` רק לשורות
  שאינן `local: true`). כונן שנפל אינו עוצר את עליית השרת; המנטר מסמן
  "לא נגיש" — ‏`storage_locations.measure`: כונן שאינו מעוגן (‏`is_mount`) הוא
  "הכונן אינו מעוגן", כי `df` על נקודת עיגון ריקה מודד את דיסק המערכת
  (לשאר הסוגים — #1994). ניתוק/חיבור/הסרה — כמו כל מיקום (`apply_mount`
  מעגן לפי UUID; ‏"חבר" אחרי "נתק" לא מחזיר עדיין את שורת ה-fstab — #1993).
* **hooks:** ‏`blank_disks()` ו-`prepare_disk(device, label)` ב-`storage_locations.default_hooks`;
  הבדיקות מזייפות את שניהם — אף טסט אינו נוגע בדיסק.
* **איפה העיגון חי (#2122):** השרת והמסך המקומי רצים עם `ProtectSystem=strict`, כלומר
  במרחב עיגון משלהם. לכן `mount`/`umount` של ברירת המחדל רצים ב-`nsenter
  --mount=/proc/1/ns/mnt` (המרחב של PID 1) ומתפשטים משם לשירות; הצלחה = הנקודה
  מופיעה ב-`/proc/1/mountinfo` **וגם** ב-`/proc/self/mountinfo` (ו-`is_mount` של ברירת
  המחדל בודק את שניהם; קובץ שלא נקרא = `unchecked`). ‏`fstab_write` מריץ אחרי הכתיבה
  `systemctl daemon-reload`. היחידות חייבות להשאיר root, setns, ‏/proc/1 ו-AF_UNIX —
  ‏`tests/test_mount_via_pid1_2122.py` קורא אותן.
* **אחרי עליית השרת (#2123):** כל מיקום-עיגון (כונן / nfs / smb / iscsi) שהיה
  `connected` או `unreachable` נרשם `unchecked` ("לא נבדק מאז הפעלת השרת") עד הבדיקה
  הראשונה של התהליך, שרצה בפעימה הראשונה של שעון החדר. בינתיים הספרייה לא כותבת אליו.

### `GET /api/console/storage-locations` (admin; deploy → 403)

```json
{
  "locations": [
    {
      "id": "loc_local",
      "name": "מקומי",
      "type": "local",
      "type_label": "תיקייה",
      "target": "/srv/imagesrv/images",
      "mount_point": "/srv/imagesrv/images",
      "state": "connected",
      "state_label": "מחובר",
      "state_since": "2026-09-18T09:00:00+00:00",
      "state_detail": "",
      "free_bytes": 334900000000,
      "total_bytes": 994000000000,
      "images": 6,
      "unavailable_images": 0,
      "subtitle": "דיסק השרת · ברירת המחדל לקליטה",
      "params": {},
      "secret_missing": false,
      "removable": false
    }
  ],
  "summary": {
    "locations": 3,
    "unreachable": 1,
    "images": 22,
    "unavailable_images": 2,
    "free_bytes": 2100000000000,
    "total_bytes": 5000000000000,
    "checked_at": "2026-09-18T09:40:00+00:00"
  }
}
```

### שאר הנתיבים (כולם admin; מחוץ ל-allowlist הקיוסק)

| | |
|---|---|
| `POST /scan` | `{type, server, creds?}` → `{ok, items, rejected}` (ייצואים / שיתופים / IQN; ‏`rejected` = שמות SendTargets שנדחו, ‏#1983, ‏0 בשאר הסוגים). ‏`creds` — ל-SMB בלבד; ל-iSCSI (‏`{type, portal}`) הוא **אינו נקרא** (‏#2606, להלן) |
| `POST /test` | `{type, params}` → `{ok, free_bytes, total_bytes, warnings}`. אזהרת NIC משותף עם כרטיס ההפצה כשה-server/portal ב-subnet שלו (R10) |
| `POST /` | יצירה. **מסרב** בלי `tested: true` באותה בקשה (422); test שנכשל דוחה (409); שם רשת פסול → 400; `mount_point` תפוס → 409 בשם המיקום (אינדקס ייחודי ב-DB). NFS/SMB: **fstab → mount → `connected`** (‏#1123) — השורה נולדת `unchecked`; fstab שנכשל = אין שורה; mount שנכשל = השורה ושורת ה-fstab מוסרות. `connected` רק עם שניהם, וכך גם ב-`/connect`, ‏`/mount`, ‏`/format` (fstab שנכשל אחרי mount → umount + 409) |
| `POST /{id}/iscsi-login` | התחברות ליעד אחרי גילוי |
| `GET /{id}/disk` | מה על הדיסק — שלושת המצבים למעלה |
| `POST /{id}/mount` | `{format: false}` — עיגון בלי פירמוט, רק כשיש FS |
| `POST /{id}/format` | `{confirm: "<IQN>", wipe?}` — `confirm` = IQN בדיוק (הקונסולה ממלאת, אין הקלדה) |
| `POST /{id}/check` | בדיקה חוזרת עכשיו |
| `POST /{id}/disconnect` | המפעיל עצר → `disconnected` |
| `POST /{id}/connect` | ניסיון לחזור ל-`connected`. גוף אופציונלי `{secret}` (‏#2460): הסיסמה (SMB) או סוד ה-CHAP (iSCSI) מוקלדים מחדש — רק למיקום עם משתמש (אחרת 400), נשמרים ב-DB **רק אחרי** עיגון מוצלח. בלי `secret` ועם `secret_missing`: ‏SMB משתמש בקובץ ה-credentials הקיים אם יש בו סיסמה (שחזור על אותה מכונה) ואינו דורס אותו; בלעדיו — 409 "הסיסמה של המיקום אינה בגיבוי — הקלד אותה מחדש". ‏iSCSI — 409 שה-login נכשל, עם אותה סיבה בראשה |
| `DELETE /{id}` | רק `disconnected` ו-0 אימג'ים; `confirm` = שם המיקום |

כלי המערכת (`showmount`, `smbclient`, `iscsiadm`, `blkid`, `mount`, `mkfs.ext4`, `fstab`, וקובצי ה-credentials) רצים **רק** דרך `storage_hooks` שמוזרקים ל-`create_app`. הבדיקות מזייפות אותם. ‏`/etc/fstab` נכתב **אטומית** (קובץ זמני לצידו + `os.replace`, ‏#1123): קריסה באמצע אינה משאירה fstab חצי-כתוב.

### אימג' ברשימה

`GET /api/console/images` מוסיף לכל אימג':

```json
{ "location_id": "loc_local", "available": true }
```

`available: false` = המיקום לא נגיש. סבב (`POST /sessions`, חדר, תחנה)
וקליטה (`POST /tasks/capture`) על מיקום כזה → **409**.

### בריאות

`GET /api/console/health` — שורה לכל מיקום (`storage_<id>`). `connected` =
`ok`, `unreachable` = `bad`, `disconnected` = `off`, `unchecked` = `unknown`.

### מתקין

`open-iscsi nfs-common cifs-utils` ב-apt. `/etc/iscsi/initiatorname.iscsi`
ייחודי: `iqn.2026-09.imagesrv.<hostname>:<machine-id>`.

### גיבוי המסד (‏#1895, ‏#1956, נדב 06/11; admin, deploy → 403)

**מתי.** `imagesrv-backup.timer` מקיש **כל דקה** ומריץ את `backup_job`, וזה קובע בעצמו אם צריך
גיבוי (`due`) ויוצא מיד אם לא:

- יעד שעוד לא גובה אליו (כולל הריצה הראשונה, ויעד שהשתנה);
- עברה שעת הגיבוי היומית (`backup_time`, שעון השרת, ברירת מחדל `02:00`) מאז הניסיון האחרון — גם
  שרת שהיה כבוי באותה שעה מגבה כשהוא עולה;
- שורת יומן `image_upload`, ‏`image_delete`, ‏`capture_done`, ‏`storage_image_received` או
  `vmupdate_saved` חדשה מהניסיון האחרון (`IMAGE_EVENTS`) — תוך דקה מהאירוע, אם הניסיון האחרון היה לפני
  15 דקות לפחות (`COALESCE_SECONDS`); אחרת גיבוי אחד בסוף החלון, לכל האירועים שבתוכו;
- ניסיון שנכשל לפני יותר משעה (`RETRY_SECONDS`).

**סבב פעיל** (`busy_db.reason`: סבב הפצה, סבב חדר, קליטה, העברה בין אתרים): הגיבוי מחכה. הקובץ מקבל
`waiting` ו-`waiting_since`, ה-`at` לא משתנה, ולכן הדקה הבאה שואלת שוב ואין דילוג על יום.
‏`--now` מדלג על שתי הבדיקות (הפעלה ידנית).

**כמה.** `backup_reserve_gb` (ברירת מחדל 5, מינימום 1, תקרה 20% מהכונן של היעד — גם בגיבוי עצמו,
לא רק בשמירה). אחרי שהגיבוי החדש אומת נמחקים ה-`imagesrv-<ts>.db` הישנים ב-`<dest>/db` עד שהכול
נכנס; קובץ אחר, קישור סמלי ואימג' לעולם לא. **מוגנים תמיד:** החדש, הגיבוי התקין האחרון (`last_good`),
והראשון של כל אחד משלושת הימים האחרונים (`KEEP_DAILY`, לפי החותמת בשם). אם החדש והמוגנים לא נכנסים
— נבדק לפני הכתיבה — הגיבוי **לא נכתב ושום דבר לא נמחק**: `too_small: true`, יציאה 1, והשורה בבריאות
כתומה עם הסיבה. כך המקום השמור אינו נפרץ, והמחיר גלוי: עד שמגדילים אותו אין גיבוי חדש.

**‏`<data_dir>/last-backup.json`:** `{at, dest, ok, too_small, file, bytes, reserve_bytes, error, pruned, pruned_bytes, prune_ms,
last_ok, last_good, waiting?, waiting_since?}`, ‏0600. ‏`error` הוא משפט שלנו בלבד (‏#2543): הסירוב
שנוסח בשמו (‏`BackupError`, ‏`ReserveTooSmall`), או `"הגיבוי נכשל — הפרטים ביומן השרת"` — הטקסט של
‏`OSError`/‏`sqlite3` עצמו נכתב ל-journald של היחידה, לא לקובץ שהבריאות והקונסולה מציגות.

### `POST /api/console/backup-target` — יעד גיבוי המסד

**שני סוגים.** אחסון רשת (SMB, ‏iSCSI) משמש רק לאימג'ים:

```json
{"type": "default"}
{"type": "local", "params": {"path": "/mnt/backup"}}
```

- **`default`** — התיקייה הקבועה `<data_dir>/backups` על כונן השרת (`backup_dest` ריק). אין "לא נבחר":
  הגיבוי תמיד קיים. אזהרה כתומה קבועה **"אותו כונן, לא מגן מתקלת כונן"** ב-`warnings`, בשורת ההגדרות
  ובבריאות. התיקייה מחוץ לארכיון ההגדרות (`backup.SKIP_DIRS`), ל-`backup-server.sh` ולמיקומי האחסון
  (`DATA_DIR_RESERVED`).
- **`local`:** `backup_job.check_dest` (נתיב מוחלט לתיקייה קיימת; אחרת **400**). ‏`same_disk` —
  ‏`st_dev` של התיקייה מול `data_dir`, ואם שונה: הדיסקים השלמים מ-`/sys/dev/block/<maj>:<min>`
  (מחיצה → ההורה, ‏dm/LVM → `slaves/`). ‏`true` = אותה אזהרה; ‏`null` = לא נקרא — "לא נבדק אם
  התיקייה על כונן אחר מהמסד" (לא "כונן אחר").
- **`smb`/`nfs`** — **400** "SMB ו-NFS משמשים רק לאחסון האימג'ים…", ואף כלי לא רץ. סוג אחר — **400**.
- **קובץ בדיקה בכל יעד:** `.imagesrv-backup-test-<hex>` נכתב (‏0600, ‏fsync), **נקרא בחזרה
  ומושווה**, ונמחק — ונבדק שנמחק. כל כשל = **409** בשם, ו**שום דבר לא נשמר**.
- **יעד SMB/NFS שנשמר לפני ההכרעה:** השרת ממשיך בבטחה ושום דבר לא נמחק. הגיבוי עובר מיד לתיקייה
  הקבועה (`effective_dest`); ‏`backup_dest`, ‏`backup_target`, שורת ה-fstab (`fstab_entry`, דרך
  `storage_locations.fstab_entries`), קובץ ה-credentials `/etc/imagesrv/creds/backup` והשיתוף נשארים
  כמו שהם. ‏`GET` מחזיר את `legacy`, והבריאות כתומה עד שהמפעיל בוחר יעד. **רק** הבחירה הזו מפרקת: umount,
  השורה יורדת מ-fstab, ה-credentials נמחק, ושלב שנכשל חוזר ב-`warnings`. הגיבויים שעל השיתוף נשארים.
- **נקודת העיגון הישנה שמורה:** מיקום אחסון ששמו מתחיל בנקודה מעוגן לפי ה-id שלו (`storage/loc_…`) ולא
  לפי השם (`mount_point_for`) — אחרת מיקום בשם `.db-backup` היה מעגן את ה-NAS שלו על הנקודה הזו.
- **ההגדרות** (בלי שינוי סכמה): `backup_dest` — התיקייה שנבחרה (ריק = כונן השרת), ו-`backup_target` —
  JSON בלי סוד: `{type, path, same_disk}`. ‏**`backup_dest` אינו ב-`WRITE_SETTINGS`** — ‏`POST /settings`
  עם המפתח = 400 "הגדרה לא מוכרת", כך שאין דרך לעקוף את קובץ הבדיקה.
- **תשובה 200:** `{"target": {...כמו ב-GET}, "warnings": ["אותו כונן, לא מגן מתקלת כונן"]}`.
- **`GET /api/console/settings` → `backup_target`:** `{type, label, dest, display, same_disk, legacy?}`;
  ‏`legacy` — `{type, label, display}`, ‏`display` הוא `//server/share` או `server:/export`. בלי סוד.
- **יומן:** `setting_change` ‏`backup_target=<type> — <יעד>`.
- **בקונסולה:** הגדרות ← עדכונים ותחזוקה ← "יעד גיבוי המסד": כונן השרת או תיקייה מעוגנת.

### `POST /api/console/backup-policy` — שעת הגיבוי והמקום השמור

```json
{"time": "02:00", "reserve_gb": 5}
```

- `time` — ‏`HH:MM`; ‏`reserve_gb` — מספר שלם, לפחות 1, ולא יותר מ-20% מהכונן של היעד. סירוב — **400** בשם
  ועם המספר; גודל כונן שלא נקרא — **409** "לא נשמר". שום דבר לא נשמר בכישלון.
- **ההגדרות:** `backup_time`, ‏`backup_reserve_gb`. הן אינן ב-`WRITE_SETTINGS`: התקרה תלויה בכונן.
- **תשובה 200:** `{"policy": {...כמו ב-GET}}`.
- **`GET /api/console/settings` → `backup_policy`:** `{time, reserve_gb, min_gb, cap_gb, cap_percent}` — הערכים
  שבתוקף; ‏`cap_gb` ‏`null` = גודל הכונן לא נקרא.
- **יומן:** `setting_change` ‏`backup_policy=<שעה>, <n> GB`.
- **בקונסולה:** הגדרות ← עדכונים ותחזוקה ← "מדיניות גיבוי המסד".
- **‏#2865 — `enabled` (בוליאני), המתג "גיבוי אוטומטי":** `{"enabled": false}` לבדו משנה רק את המתג (בלי
  `time`/`reserve_gb`); עם `time`/`reserve_gb` — כולם נבדקים ונשמרים יחד. ערך שאינו `true`/`false` — **400**.
  ההגדרה `backup:enabled`: רק `"false"` מכבה; חסרה או כל ערך אחר = דלוק (גיבוי הוא ברירת המחדל, וערך משובש
  אינו מכבה בשקט). ‏`GET /settings` → `backup_policy.enabled`. כבוי: `backup_job` אינו מגבה — לא יומי ולא
  בשינוי אימג' (‏`--now` הידני כן) — וכותב פעם אחת `disabled: true`, ‏`disabled_since` ל-`last-backup.json`
  ושורה ליומן המערכת; בהדלקה הסימון יורד ו-`due` מחליט כרגיל. שורת הבריאות `backup` — **`off`**. בקונסולה: פס
  כתום "הגיבוי כבוי" עם "הדלקה בהגדרות" בדף הבית (מ-`/health`) ובהגדרות (מ-`/settings`); ב-DCUI — רשומת
  `banner` מעל ה-hero, וה-hero נשאר "השרת תקין". יומן: `setting_change` ‏`backup:enabled=<true|false>`.


## 33. עדכון אימג' בתוך VM על השרת (‏#1334)

העיצוב והסיבות: `docs/guides/vm-update.md`. המנוע: `server/vm/vmupdate.py` (מחזור
החיים), `server/vm/vmdisk.py` (אימג' ↔ דיסק), `server/vm/vmnet.py` (הרשת של ה-VM — macvtap, MAC, בידוד),
`server/library/image_versions.py` (גרסאות וברירת מחדל), `server/vm/vmupdate_api.py`.
**כל הנתיבים admin בלבד**: לא מחובר → ‏401, ‏`deploy` → ‏403.

### שדות חדשים במניפסט (‏`schema` נשאר `1`)

| שדה | מה |
|---|---|
| `version` | מספר שלם מ-1. חסר (או `null`) = 1 (כל מה שנקלט לפני #1334). כל ערך אחר — המניפסט נדחה (`_validate`, ‏#2420) |
| `lineage` | מזהה הגרסה הראשונה בשושלת. חסר = מזהה האימג' עצמו |
| `previous_id` | הגרסה שממנה נפתח ה-VM (כל גרסה יכולה להיות מקור — הכרעה 7) |
| `origin` | `"vm"` לגרסה שנשמרה מ-VM; חסר = נקלט ממחשב בנייה |

בגרסה מ-VM: ‏`folder` ו-**`machine_mac`** עוברים מהמקור (קשירה נשמרת,
‏#381); ‏`target_floor_bytes: null` ("לא נבדק"); ‏`boot_ca` נגזר מחדש מה-ESP
**אחרי** העדכון; ‏`min_target_bytes` נגזר מהפריסה (‏#82).

### גרסאות וברירת מחדל (הכרעה 2)

- **ברירת המחדל של שושלת** = מה ש-`allowed_for_disks` מציע למחשב בנייה
  (‏`hello.allowed_images`, מסך התחנה) — **רק היא** מכל שושלת. בלי הכרעה —
  הגרסה הגבוהה ביותר, ולכן שמירה מ-VM הופכת את החדשה לברירת המחדל מעצמה.
  סבב פתוח ממשיך עם המזהה שנשמר בו.
- `GET /api/console/images` מוסיף `lineage`, `version`, `is_default` לכל
  אימג' (כל הגרסאות ברשימה; הקונסולה מקבצת).
- `GET /api/console/images` מוסיף גם (‏#2551) `updated` — `created` של **הגרסה האחרונה
  בשושלת** (הגבוהה ביותר, ובשוויון החדשה לפי `created`), ו-`updated_origin` — `"vm"` כשהגרסה
  הזו נשמרה מעדכון ב-VM (`origin: "vm"` במניפסט), אחרת `"capture"`. אותם ערכים לכל גרסה של
  אותה שושלת. `created` נשאר תאריך הקליטה של הגרסה עצמה. הקונסולה מציגה אותם כעמודת "עודכן"
  (ו"ב-VM" מתחתיו) ובכותרת המגירה; אין סימון "התיישן" ואין סף (הכרעת נדב 06/11).
- `GET /api/console/images/{id}/versions` →
  `{lineage, default_id, latest_id, versions: [{id, name, description, version,
  previous_id, origin, created, created_by, total_compressed_bytes, is_default,
  open_rounds, available}]}` (מהחדשה לישנה). ‏404 על מזהה שאינו בספרייה.
- `PUT /api/console/images/{id}/default` — "קבע כברירת מחדל": הצבעה
  (`settings`, מפתח `image_default:<lineage>`) + יומן `image_default_set`
  ("before → after"). **אינו מוחק גרסה.** הצבעה לגרסה שנמחקה נופלת לגבוהה.

### `GET /api/console/vmupdate/status`

גם ה"דופק" של המנהל השואל (הכרעה 6). המבנה:

```json
{
  "state": "idle|preparing|running|stopping|stopped|saving|saved|failed",
  "image_id": "img_7f3a91", "image_name": "…", "image_version": 3,
  "lineage": "img_7f3a91", "started_by": "noc",
  "controller": "noc", "controller_since": "…", "controller_present": true,
  "you_control": true,
  "control_request": {"by": "dana", "seconds_left": 42} ,
  "control_last": {"by": "dana", "outcome": "approved|denied|timeout|auto"},
  "accel": "kvm", "secure_boot": true, "egress_interface": "eno2",
  "vm_mac": "0a:1b:2c:3d:4e:5f",
  "network": {"interface": "eno2", "mac": "0a:1b:2c:3d:4e:5f",
              "state": "waiting|leased|no_lease", "address": "10.20.30.40",
              "server": "10.20.30.1", "at": "…", "seconds_left": null},
  "memory_mib": 16384, "cpus": 4, "disk_bytes": 256060514304,
  "runtime_seconds": 1380, "booted_at": "…", "stopped_at": null,
  "forced": false, "force_offered": false, "shutdown_waited_seconds": null,
  "expires_in_seconds": null, "disk_ready": true,
  "progress": {"stage": "disk|capture|stream|verify", "done_bytes": 0,
               "total_bytes": null, "partition": 0, "partitions": 0},
  "resources": {"memory_mib": 16384, "cpus": 4, "accel": "kvm",
                "disk_bytes": 256060514304, "disk_allocated_bytes": 41234567168},
  "viewers": [{"id": "3f9a0c1b2d4e", "user": "noc", "address": "10.0.0.5",
               "since": "…", "controller": true, "you": true}],
  "warnings": [],
  "error": {"reason": "hibernated", "message": "…"},
  "result": {"image_id": "img_00a002", "name": "…", "version": 4,
             "previous_id": "img_7f3a91", "lineage": "img_7f3a91", "os": "windows"}
}
```

- `progress` רק ב-`preparing`/`saving`; `resources` בכל מצב שאינו `idle`.
- `force_offered` — ‏`true` אחרי 15 דק' ב-`stopping` (הכרעה 4). כיבוי בכוח
  מותר גם קודם; זה רק מה שהממשק מציע.
- `expires_in_seconds` — ב-`stopped`/`failed`: כמה נשאר עד שדיסק העבודה
  שלא הוכרע נמחק (7 ימים, הכרעה 5; נמחק עם יומן `vmupdate_expired`).
- `viewers` — מי צופה עכשיו במסך (חיבורי WebSocket פתוחים), רק ב-`running`/
  `stopping`: ‏`id` אטום (גיבוב — לא האסימון), ‏`you` לשואל, ‏`controller` לשולט;
  השולט ראשון. זה המקור של הפס "גם X צופה ב-VM · מ-<כתובת> · מאז HH:MM".
- `disk_ready` — ב-`failed`: האם הדיסק שלם (אפשר `boot`/`save`), או שרק
  `discard` נשאר (הכנה/שמירה שנקטעו באמצע שינוי).
- `egress_interface` — מאז #1468 זה **"כרטיס לעדכוני VM"** (ה-macvtap יושב
  עליו), לא הכרטיס שהשרת יוצא דרכו לאינטרנט. השם נשמר כדי לא לשבור קוראים.
- `vm_mac` / `network` (‏#1468) — ה-MAC של ה-VM והמצב של הכתובת שלו בהדלקה
  הנוכחית/האחרונה: ‏`waiting` (ממתין ל-DHCPACK; ‏`seconds_left` עד הסירוב, רק
  כשרץ), ‏`leased` (‏`address` — מה שה-DHCP נתן, ‏`server` — שרת ה-DHCP),
  ‏`no_lease` (ה-VM נכבה — ראו `error`). ‏`null` לפני ההדלקה הראשונה.

### הפעולות

| | גוף | מצבים מותרים | הערות |
|---|---|---|---|
| `POST /start` | `{image_id}` | `idle`, `saved` | ‏202. כל גרסה (הכרעה 7). המפעיל = השולט |
| `POST /shutdown` | — | `running` | ‏ACPI (QMP `system_powerdown`) → `stopping` |
| `POST /force-off` | — | `running`, `stopping` | ‏QMP `quit`, ואם QMP לא עונה — kill. ‏`forced: true` |
| `POST /boot` | — | `stopped`; `failed` עם `disk_ready` | הדלקה חוזרת על אותו דיסק (הכרעות 3, 5) |
| `POST /save` | `{name, description}` | `stopped`; `failed` עם `disk_ready` | ‏202. ‏`name` לפי `validate_display_name` (נדחה בשמו, לא מנוקה); תיאור עד 500 |
| `POST /discard` | — | כל מה שאינו `running`/`stopping`/`saving` | מוחק את `.vmupdate`. ב-`preparing` — **ביטול**: ההכנה נעצרת בחתיכה הבאה, הדיסק החלקי נמחק, ‏`idle` |
| `GET /precheck?image_id=` | — | — | מה ש-`start` היה מסרב לו, **בלי** להתחיל (חלון ההתחלה): `{"ok": true, accel, egress_interface, secure_boot, disk_bytes, memory_mib, cpus}` או `{"ok": false, code, error, details, resources?}`; ‏`busy` נושא `image_id`, `image_name`, `controller`, `state`. **`resources`** (#2986) — `{memory_mib, cpus, disk_bytes}` שה-VM היה מקבל, גם בסירוב (אריחי המשאבים אינם "—"); חסר רק בסירוב שקודם לקריאת האימג' (`busy`, אימג' לא קיים). **`memory_mib`/`cpus`** — מה שנקבע ב-`vmupdate:memory_mib`/`vmupdate:cpus` כמו שהוא; בלי ערך — נגזר מהשרת: ליבות = min(4, ליבות−1), זיכרון = min(16GB, MemAvailable − 4GB) ב-GB שלמים, לא פחות מ-4GB (`vmupdate.vm_settings`). ‏`GET /settings` מחזיר עדיין את הקבועים (4, 16GB) למה שלא נקבע |
| `POST /control/request` | — | כל מצב שאינו `idle` | ראו "שליטה" |
| `POST /control/answer` | `{approve: bool}` | — | השולט בלבד |
| `GET/PUT /settings` | `{memory_mib, cpus}` | — | ‏1024–1048576 / ‏1–256; ברירת מחדל 16384 / 4 |
| `GET/PUT /network` | `{interface: "eno2" \| null}` | — | ‏#1468 — "כרטיס לעדכוני VM". ראו "הרשת של ה-VM" למטה |

כל הפעולות מלבד `start`/`control/*`/`settings` — **לשולט בלבד**; אחר מקבל
‏403 `view_only` ("X עובד ב-VM — אתם בצפייה בלבד").

### סירובים

תבנית השגיאות הרוחבית: `{"ok": false, "error": "<עברית>", "code": "<reason>",
"details": {…מספרים}}`.

| `code` | HTTP | `details` |
|---|---|---|
| `no_kvm` | 503 | — (‏TCG רק בדגל בדיקה שאינו נגיש מה-API) |
| `missing_tool` | 503 | `missing` (רשימה) |
| `vm_user` | 503 | — (משתמש המערכת `imagesrv-vm` חסר) |
| `memory` | 503 | `vm_mib`, `reserve_mib`, `available_mib` |
| `cpus` | 503 | `vm_cpus`, `server_cpus` |
| `disk_space` | 507 | `need_bytes`, `free_bytes`; ‏`unmeasured_partitions` (‏`["p3", …]`) רק כשלמחיצה אין `used_bytes` ונספר גודלה המלא (‏#1390). ‏`need` = ‏`used_bytes` של המחיצות (‏`disk.raw` דליל — תופס רק מה שנכתב) + מרווח 30GiB + ‏`total_compressed_bytes` (הגרסה החדשה, דחוסה) + הרזרבה למערכת 10GiB (‏#1737). השמירה (‏`save`) בודקת שוב: ‏`total_compressed_bytes` + רזרבה — כשל `disk_space` בשמו, ‏`disk_ready` נשאר |
| `vm_nic_unset` | 409 | — (לא נבחר "כרטיס לעדכוני VM", ‏#1468) |
| `vm_nic_is_deploy` | 409 | `interface` — כרטיס ההפצה, או כרטיס שמעליו/מתחתיו (bond/VLAN) |
| `vm_nic_missing` / `vm_nic_unchecked` / `vm_nic_invalid` | 404 / 503 / 400 | `interface` — אינו קיים / הקשר ל-bond/VLAN לא נקרא / שם פסול |
| `macvtap` | 503 | `interface` — ה-macvtap לא נוצר או לא נקרא בחזרה; ההודעה נושאת את הרמז לפלטפורמה |
| `firewall` | 503 | — (טבלת הבידוד לא נטענה/לא חזרה) |
| `vm_mac` | 503 | — (ה-MAC שנוצר לא נקרא בחזרה מה-DB) |
| `busy` | 409 | `image_id`, `controller` (של ה-VM הפתוח) |
| `image` | 404/409/400 | — |
| `state`, `control_pending` | 409 | — |
| `view_only` | 403 | — |
| `qmp` | 502 | — |

`error.reason` בסטטוס (כשל אחרי שה-202 כבר חזר): ‏`sha256`, `restore`,
`table`, `loop`, `stream`, `firewall`, `macvtap`, `no_lease`, `qemu_exit`, `interrupted`,
`hibernated`, `unchecked`, `layout`, `fs_changed`, `shrink`,
`capture`, `appliance`, `verify`, `internal`, `state_unreadable`.

### שליטה (הכרעה 6, עדכון 13/10)

- מי שהפעיל הוא השולט. מנהל אחר רואה "X עובד ב-VM מאז HH:MM" (`controller`,
  `controller_since`) ו**צופה בלבד**: הפעולות מסורבות `view_only`, ובמסך
  המקלדת והעכבר שלו **נזרקים בשרת** (‏RFB 4/5, `monitor.bridge_browser`
  עם `allow_input`). בקשות עדכון מסך עוברות.
- "קח שליטה" = `POST /control/request`. **השולט לא נראה 2 דק'** (אין
  `status` ממנו) → אישור מיידי, יומן `vmupdate_control_auto`. אחרת — בקשה
  ממתינה (`control_request` אצל כולם, עם `seconds_left`), והשולט עונה
  ב-`POST /control/answer` (`vmupdate_control_granted` / `_denied`). **60 ש'
  בלי תשובה** → סירוב (`vmupdate_control_timeout`). בקשה אחת בכל פעם
  (‏409 `control_pending`). התוצאה — ‏`control_last`.

### `WebSocket /api/console/vmupdate/viewer`

השער והגשר של המוניטור (סעיף 14): ‏Origin זר → נסגר לפני accept; אין
cookie → ‏4401; לא admin → ‏4403 — **לפני** שנפתח ה-socket. אין VM רץ, או
מסך שכבר פתוח אצל אותו מנהל → ‏4409; ה-VNC לא ענה → ‏4502. אחר כך RFB 3.8
מול הדפדפן (סוג None יחיד), בייטים גולמיים, תקרת חוסר-פעילות 600 ש',
‏ClientCutText נדחה (‏4403); המורחב — תשובת ה-caps ש-noVNC שולח מעצמו מול
QEMU 10 — נזרק בלי לסגור (‏#1392), ולכן הלוח (clipboard) אינו עובר בשום
כיוון שהדפדפן יוזם. מקש של noVNC הוא הודעה 255 (‏QEMU מאשר -258), והיא
קלט כמו 4/5. **לקוח הדפדפן: noVNC** (‏`RFB` מ-`core/rfb.js`,
‏MPL-2.0) — מתחבר לנתיב הזה כמו ל-websockify; "הדבקה כטקסט" = `sendKey`
לכל תו (פריסת US), ‏Ctrl+Alt+Del = `sendCtrlAltDel`. כמה מנהלים צופים יחד
(‏`share=force-shared`); רק לשולט יש קלט.

### הרשת של ה-VM (‏`server/vm/vmnet.py`, ‏#1468)

**הכרעת נדב 16/10:** ל-VM **זהות רשת משלו** על כרטיס שהמפעיל בוחר, כדי
שחומת האש של המכללה תנטר ותשלוט בו לפי כתובת. האורח רשאי להגיע למארחים
אחרים בוילן (שיתוף קבצים וכו') — חומת האש של המכללה שולטת בזה.

**הבחירה — `GET/PUT /api/console/vmupdate/network`** (admin; בקונסולה:
רשת › כרטיסי רשת › "כרטיס לעדכוני VM"):

```jsonc
// GET (וגם התשובה ל-PUT)
{ "ok": true,
  "interface": "eno2" | null,          // null = לא נבחר → start/boot מסורבים vm_nic_unset
  "mac": "0a:1b:2c:3d:4e:5f",          // נוצר פעם אחת ונשמר; unicast, locally-administered
  "deploy_interface": "eno3" | null,   // מה שמסורב
  "lease": null | { "address": "10.20.30.40", "server": "10.20.30.1",
                    "mac": "…", "interface": "eno2", "at": "ISO" },  // ה-ACK האחרון שנראה
  "platform": "vmware" | "microsoft" | "none" | "kvm" | … | null,     // systemd-detect-virt; null = לא ידוע
  "hint": "…",                          // מה צריך בפלטפורמה כדי שה-VM יקבל כתובת
  "problem": null | { "code": "vm_nic_is_deploy", "error": "…" },     // הבחירה השמורה אינה תקפה עכשיו
  "lease_timeout_seconds": 300 }
// PUT — גוף: { "interface": "eno2" } או { "interface": null }
```

‏400 `vm_nic_invalid` (גוף אחר / שם פסול / `lo` / ‏`imagesrv-vm0`) · ‏404
`vm_nic_missing` · ‏409 `vm_nic_is_deploy` — כרטיס ההפצה, **או כל כרטיס שמעליו
או מתחתיו** (חבר ב-bond, הורה/ילד VLAN — ‏`upper_*`/`lower_*` ב-sysfs, טרנזיטיבית)
· ‏503 `vm_nic_unchecked` — הקשרים של הכרטיס לא נקראו (לא נבדק ≠ אין קשר).
**כרטיס הניהול מותר** (תוספת נדב 16/10: רשת הניהול יכולה להיות גם רשת הכיתות).
הבחירה נבדקת שוב בכל `start`/`boot` — כרטיס שהפך מאז לכרטיס ההפצה מסורב.

**שמירה** (`settings`): ‏`vmupdate:nic`, ‏`vmupdate:mac`, ‏`vmupdate:lease` (JSON).
יומן: ‏`vmupdate_network_set` ("לפני → אחרי"), ‏`vmupdate_mac_created` (פעם אחת —
או כשהשמור אינו תקין, עם הערך הקודם).

**החיבור.** לפני **כל** הדלקה: ‏`ip link add link <כרטיס> name imagesrv-vm0
address <MAC> type macvtap mode bridge` + ‏`up`, נקרא בחזרה מ-`ip -d -o link`
(הסוג, ‏`mode bridge`, ה-MAC, ‏`@<כרטיס>`); השרת פותח את ‏`/dev/tap<ifindex>` ומעביר
את ה-fd ל-QEMU (‏`pass_fds`): ‏`-netdev tap,id=net0,fd=N` +
‏`-device e1000e,netdev=net0,mac=<MAC>,romfile=`. **אין** `-netdev user`, ‏`bridge`,
‏`ifname=`/`script=`, ‏`hostfwd`/`guestfwd`/`smb`, ‏`ip_forward`, ‏DHCP או NAT על
המארח. ‏QEMU רץ כ-`imagesrv-vm` (‏`-run-with user=`), ‏VNC/QMP על sockets מקומיים.
כש-QEMU יוצא: ‏`ip link del imagesrv-vm0` והטבלה נמחקת; כשל — יומן
`vmupdate_net_teardown_failed` ושורה ב-`warnings`.

**הבידוד במארח** — `table inet imagesrv_vm`, נטענת לפני כל הדלקה ושוב כל 30 ש' בזמן
ריצה, ונקראת בחזרה. טעינה ופירוק תחת מנעול אחד (`_net_lock` + ‏`_net_live`): טעינה
של סבב התחזוקה אינה יכולה להחזיר את הטבלה אחרי שהפירוק התחיל:

```
chain out { type filter hook output priority 0; policy accept;
  meta skuid <uid של imagesrv-vm> drop     # QEMU עם macvtap אינו צריך socket רשת
}
chain in  { type filter hook input priority 0; policy accept;
  ether saddr <MAC של ה-VM> drop            # IPv4 ו-IPv6 (inet): מסגרת של האורח שחזרה
}
```

‏**מארח↔אורח בשכבה 2 סגור מעצם macvtap** (bridge): בין הכרטיס לילד ה-macvlan אין
מיתוג פנימי, והסוויץ' אינו מחזיר מסגרת לפורט שממנו באה — כך במכוון. **אין כלל לפי
כתובת** (סקירת אבטחה 16/10): `ip saddr` מתוך ה-DHCP היה נשען על תשובה שכל אחד בוילן
יכול לזייף (ואז השרת זורק כתובת שהתוקף בחר — השער, מנהל), מכסה IPv4 בלבד, ונשאר על
הכתובת הישנה אחרי חידוש. **מה שאינו מכוסה במארח:** הדרך המנותבת — מהאורח לשער של
הוילן ומשם לכתובת של השרת (המסגרת מגיעה מה-MAC של השער). שם עומדת חומת האש של
המכללה — והסיבה שה-VM קיבל זהות משלו.

**הראיה לכתובת.** ‏socket ‏`AF_PACKET` על `imagesrv-vm0` (רק מה שהאורח שולח ומה
שנמסר לו) מחכה ל-**DHCPACK** שה-`chaddr` שלו הוא ה-MAC של ה-VM — תשובה **מהרשת**,
לא מהאורח (‏ARP היה "מוכיח" גם APIPA; אין guest agent באימג'ים). ‏ACK נספר רק
כש**נכנס** מהחוט (לא `PACKET_OUTGOING`, ‏MAC המקור אינו של ה-VM), כשה-`xid` שלו הוא
של DISCOVER/REQUEST שהאורח שלח, וכשהכתובת שימושית (לא loopback/link-local/multicast/
broadcast/0.0.0.0/שמורה); תשובה אחרת נספרת כ"נדחתה" ומופיעה בהודעת הסירוב. ההאזנה
נמשכת כל זמן שה-VM רץ — חידוש עם כתובת אחרת מעדכן את `network.address`. בלי ACK תוך
`LEASE_TIMEOUT_S` (‏300 ש') מהדלקת QEMU — ה-VM נכבה בכוח, ‏`failed` עם
`error.reason = "no_lease"` (‏`disk_ready: true`), יומן `vmupdate_no_lease`. ההודעה
מבחינה בין "ביקש ולא נענה (N בקשות)", "לא ביקש בכלל (Windows לא עלה / כתובת
קבועה)" ו"לא ניתן להאזין" — ומסתיימת ברמז לפלטפורמה:

| ‏`systemd-detect-virt` | הרמז |
|---|---|
| `vmware` (ESXi) | ב-port group של הכרטיס: ‏Promiscuous mode, ‏MAC address changes ו-Forged transmits = Accept (או MAC learning ב-vDS) |
| `microsoft` (Hyper-V) | בכרטיס הרשת של ה-VM של השרת: ‏Advanced Features › Enable MAC address spoofing |
| `none` (ברזל) | אין מה לשנות בשרת — DHCP בוילן, כתובת שמורה ל-MAC, ‏port security בסוויץ' |
| אחר / לא ידוע | שלושתם |

עם ACK: הכתובת **מוצגת** בלבד (שום כלל במארח אינו נבנה ממנה), נרשמת ב-`vmupdate:lease`
וביומן `vmupdate_lease` (שורה לכל כתובת חדשה, לא לכל חידוש). טבלה שנמחקה בזמן ריצה
(‏`flush ruleset` של חומת האש הראשית) ולא נטענה מחדש → ה-VM נכבה בכוח, יומן
`vmupdate_firewall_lost`.

### הדיסק שהאורח שינה

בשמירה **שום מערכת קבצים של האורח אינה נעגנת בקרנל של השרת, ושום מפרסר
שלה אינו רץ כ-root**: הטבלה, הסוגים, BitLocker, הברנציה, המינימום, הכיווץ,
הנפח וקובצי האתחול — ב-appliance של libguestfs; ‏`partclone -c` ו-`ntfsfix -d`
— כ-`imagesrv-vm` (‏setpriv, ‏no-new-privs) על loop של מחיצה אחת בהיסט
מאומת, בלי partscan, וההתקן חוזר ל-`root:disk 0660` בסוף. ערך שאינו בפורמט
(‏GUID, מספר, דגלים) → ‏`table`. מחיצה שנוספה/חסרה, ‏GUID דיסק אחר, סוג מחיצה
אחר → ‏`layout`. מערכת קבצים אחרת מזו שבמניפסט המקור → ‏`fs_changed`.

VM save copies a matching BitLocker volume sector by sector with `partclone.dd`
(no `-c`), never mounts, shrinks or grows it (#2690, refs #1840). Its manifest
keeps `fs: "BitLocker"`, `role: "data"`, `used_bytes: null` and `expandable: false`.
Signature detection precedes comparison with the source manifest: a changed
filesystem still fails with `fs_changed`, and an unreadable check with `unchecked`.
The saved state's `warnings` appends one partition-numbered recovery-key warning
per BitLocker volume, using the same sentence as `CAPTURE_BITLOCKER_NOTE`.

### היומן

‏`vmupdate_start`, `_running`, `_shutdown`, `_force_off`, `_stopped`, `_boot`,
`_save`, `_saved`, `_failed`, `_discard`, `_expired`, `_settings`,
`_viewer_open`, `_viewer_closed`, `_firewall_lost`, `_network_set`, `_mac_created`,
`_lease`, `_no_lease`, `_net_teardown_failed`, `_control_request`,
`_control_granted`, `_control_denied`, `_control_timeout`, `_control_auto`;
‏`image_default_set`.

---

## 35. רזרבה למערכת ותקרה לכל מה שאינו אימג' (‏#1737)

האימג'ים, ה-DB, היומנים ומערכת ההפעלה יושבים על **אותה מחיצה** (נמדד על TA,
‏18/10: ‏`/dev/sda2`, ‏786G). המבנים שנוספו:

**רזרבה — `server/storage/disk_reserve.py`.** ‏`SYSTEM_RESERVE_BYTES` = ‏10GiB (הפירוט
בראש הקובץ: journald ‏4G keep-free + ‏1G תקרה, עדכוני מערכת 2G, עדכון גרסה 1G,
‏DB ו-/var/tmp ‏1G — יחד 9G, מעוגל). אף כתיבה של אימג' אינה משאירה פחות ממנו:

| מסלול | בדיקה לפני | תוך כדי |
|---|---|---|
| קליטה — `preflight` | תפוס + רזרבה ≤ פנוי (סעיף 7) | — |
| קליטה — `PUT /files/<f>` | ‏`Content-Length` (או מגה אחד) + רזרבה | ‏`StreamGuard` כל 64MB: פנוי < רזרבה → ‏507 "נעצרה", הקובץ החלקי נמחק, המשימה `failed` |
| העלאה מהקונסולה | פעמיים ‏`Content-Length` (הקובץ הזמני + החילוץ) + רזרבה; ושוב לפני החילוץ, מול הגודל שהגיע | ‏`StreamGuard` |
| קליטה במשני (`receive_image_precheck`) | ‏`length + 256MB + רזרבה` — ההודעה נוקבת "מתוכם X נשמרים למערכת" | — (הגוף תחום ב-`Content-Length`) |
| משיכה מהמשני (pull) | ‏`נותר + 256MB + רזרבה` | ‏`StreamGuard` ב-`on_progress` |
| עדכון ב-VM | ‏`start`: ‏+ רזרבה; ‏`save`: דחוס + רזרבה | — |

הסירוב בעברית ובמספרים (GB עשרוני, והבייטים המדויקים בסוגריים), ו"לא נמדד"
הוא כשל בשמו. ‏`GET /api/console/overview` מחזיר `storage.reserve_bytes`
(סעיף 4).

**תקרה לטבלאות — `server/system/housekeeping.py`,** פעם ביום מתוך שעון החדר הקיים
(‏`app._room_clock`; הראשונה 10 דקות אחרי העלייה). כלל לכל טבלה, נגזר
מהקורא שלה — השורה ש"מצב נוכחי" נקרא ממנה לעולם אינה נמחקת:

| טבלה | נמחק |
|---|---|
| `journal` | ‏`ts` לפני 365 יום, **חוץ** משורה בחומרה `err` (‏`journal_he.events_of("err")`) — לא נמחקת לעולם (‏#3157) |
| `machine_probe`, ‏`machine_inventory` | גרסה שהגרסה שאחריה נראתה לפני 90 יום (האחרונה לכל MAC — לעולם לא) |
| `boot_steps`, ‏`boot_attempts`, ‏`agent_loops`, ‏`off_vlan_contacts` | ‏`at`/‏`last_at` לפני 90 יום |
| `disk_events` | ‏`updated_at` לפני 90 יום, חוץ מהשורה ש-`crc_baseline` קורא לכל סידורי |
| `disk_failures` | רק `cleared_at` לפני 90 יום (פתוחה — לעולם לא) |
| `drive_rates` | ‏`at` לפני 90 יום, חוץ מ-`WINDOW` האחרונות לכל כונן ומכל גל ב-`MEMORY_SCAN` |
| `wave_rates` | ‏`at` לפני 90 יום, חוץ מ-`MEMORY_SCAN` האחרונים |
| `login_attempts` | שקט 90 יום **וגם** בלי נעילה/השהיה בתוקף |
| `mfa_challenges` | ‏`expires_at` שעבר |
| `shrink_records` | רק `closed_at` לפני 90 יום (פתוחה — לעולם לא, #926) — ‏#2487 |

חותמת שאינה ISO נקראת `NULL` ב-`julianday` — ונשמרת. טבלאות הפעולות
(‏`tasks`, ‏`sessions`, ‏`room_rounds`, ‏`storage_transfers`…)
אינן כאן: הן גדלות בשורה לפעולה של אדם, ו-`work_areas`/‏#926 נשענים עליהן.

יומן: ‏`retention_purged` — ‏`<טבלה>=<שורות> …` ‏(info); ‏`retention_failed` —
‏`<טבלה>: <סיבה>; …` ‏(err), וכשל בטבלה אחת אינו עוצר את השאר. הסחיפה של אזורי
העבודה (סעיף 1) רצה באותו סיבוב על כל שורש ספרייה מחובר, ונרשמת כמו קודם
(‏`work_area_swept` ‏`swept=N freed=X ids=…`, עם תוויות `import:`/`upload:`/
`incoming:` לסוגים החדשים).

**‏journald — `deploy/journald-imagesrv.conf`** →
‏`/etc/systemd/journald.conf.d/90-imagesrv.conf`: ‏`SystemMaxUse=1G`,
‏`SystemKeepFree=4G`, ‏`MaxRetentionSec=90day`. מותקן ב-`setup-boot-server.sh`
(שרת חדש) וב-`tools/server-upgrade.sh` (שלב 3ג — שרת בשטח; ‏`IMAGESRV_JOURNALD_DIR`
לבדיקות). כשל בהתקנה או ב-`restart systemd-journald` בעדכון — `warning` בסטטוס,
לא חזרה לגרסה הקודמת.

**‏תקרת ה-socket של שולח החתיכות — `deploy/91-imagesrv-net-buffers.conf`** (#3124, B-NET-18) →
‏`/etc/sysctl.d/91-imagesrv-net-buffers.conf`: ‏`net.core.wmem_max = 4194304`, כלומר מה ש-`chunkcast send`
מבקש ב-`SO_SNDBUF` (‏`snd = 4 << 20`); הקרנל נותן `min(בקשה, wmem_max) × 2`, ובברירת המחדל (212992) כל שידור יצא עם
`sndbuf 4194304 425984` (ברזל 21/11). בצד המקלט `rmem_max` מועלה בזמן ריצה על ידי הסוכן (root ב-initramfs,
`rcvbuf.sh`); השולח רץ בשרת ולא כ-root, ולכן התקרה שלו מותקנת ב-`setup-boot-server.sh` וב-`tools/server-upgrade.sh`
(שלב 3ד; ‏`IMAGESRV_SYSCTL_DIR` לבדיקות). הוכחה היא ערך שנקרא חזרה (`sysctl -n net.core.wmem_max`), לא קוד היציאה של
`sysctl -p`; ערך נמוך מהנדרש בעדכון — `warning` בסטטוס, לא חזרה לגרסה הקודמת.

**‏dnsmasq — `deploy/dnsmasq-imagesrv-restart.conf`** (‏#1816) →
‏`/etc/systemd/system/dnsmasq.service.d/imagesrv-restart.conf`: ‏`Restart=on-failure`,
‏`RestartSec=5s`, ‏`StartLimitIntervalSec=0` — כרטיס הפצה שעולה אחרי `network.target`
(‏USB, ‏VLAN) מחזיר את dnsmasq בלי לוותר על `bind-interfaces` (‏#1078). מקור אחד לשניים:
‏`setup-boot-server.sh` (שרת חדש) ו-`tools/server-upgrade.sh` (שרת שהותקן לפני #1816,
לפני ה-`daemon-reload` של שלב 3). כשל בהתקנה בעדכון — `warning` בסטטוס, לא חזרה.
‏**‏#2174: וגם בכל עליית `imagesrv-server`** (‏`server/system/dnsmasq_dropin.py`, לינוקס
בלבד): עדכון מהכפתור מריץ את הסקריפט של התג הישן (‏#2350), והקוד הוא מה שמתחלף תמיד.
זהה **ו**-`systemctl show dnsmasq -p DropInPaths` מכיל אותו = כלום; חסר/שונה/לא נטען =
כתיבה אטומית + `daemon-reload` (לא restart ל-dnsmasq) + בדיקה חוזרת של `DropInPaths`.
יומן: `dnsmasq_dropin_applied` (נוסף/עודכן/נטען) או `dnsmasq_dropin_failed` עם הסיבה
(השרת עולה בכל זאת). ‏`IMAGESRV_UNIT_DIR` לבדיקות, כמו בעדכון.

**‏apt — אין שינוי, ונמדד למה:** ‏`apt-repo` הוא מאגר ה-ISO שהועתק פעם אחת
בהתקנה (‏`bootstrap.sh`) ואינו גדל עם עדכונים; עדכוני האבטחה (‏#1411) נפרסים
ב-`$DATA_DIR/security-pool` עם `Dir::Cache` משלהם, ו-`trap cleanup EXIT` מוחק
אותם בכל יציאה; מקור `file:` אינו מעתיק חבילות ל-`/var/cache/apt/archives`.
‏rollback של הקוד הוא git (התגים), לא חבילות — ו-apt אינו מוריד גרסה בבטחה
ממילא (‏security-upgrade.sh).

**אימג'ים לעולם לא נמחקים אוטומטית** (עיקרון 3): הסחיפה נוגעת רק בשמות
שמתחילים בנקודה, ושום מסלול כאן אינו קורא ל-`library.delete`.

## 46. לשונית ISO — העלאה, רשימה ומחיקה (‏#404, מוקאפ 07/11)

קובץ ISO הוא קובץ אחד (מערכת קבצים ISO 9660), לא אימג' דיסק: אין מחיצות ואין `manifest.json`. לכן יש לו ספרייה
משלו, בלשונית רביעית "ISO" בדף "ספריית אימג'ים". **אתחול מחשב מ-ISO ברשת אינו חלק מהסעיף הזה** — איך מגישים
ISO (memdisk, iPXE או HTTP) ואיך זה חי עם Secure Boot דלוק ממתין להכרעה (#404). אף נתיב כאן אינו נוגע ב-GRUB,
‏TFTP או dnsmasq.

**על הדיסק** (הדיסק הוא מקור האמת, עיקרון 3): `<שורש האימג'ים>/isos/iso_<6 הקס>/image.iso` ו-`iso.json` שלצדו
(`schema`, `id`, `name`, `folder`, `filename`, `size`, `sha256`, `uploaded_by`, `uploaded_at`). הקובץ בדיסק הוא תמיד
`image.iso`; שם הקובץ המקורי נשמר להצגה בלבד. תיקיות הלשונית נשמרות בהגדרה `iso_folders` (רשימת שמות), ותיקייה
שרק רשומה מצביעה עליה נראית ברשימה גם בלי ההגדרה. סריקת האימג'ים מחפשת רק `manifest.json`, ולכן ה-ISO אינו אימג'.

הכול למנהל (`admin`); משתמש הפצה מקבל 403 כמו בכל נתיב קונסולה (#1073), אורח 401.

| נתיב | מה |
|---|---|
| `GET /api/console/isos` | `{isos: [{id, name, folder, filename, size, sha256, uploaded_at, uploaded_by, present}], folders: [{name, isos}]}`. ‏`present` נקבע מהדיסק בכל קריאה: הקובץ קיים בגודל שנרשם. |
| `POST /api/console/isos/upload?name=&folder=&filename=` | הגוף הוא הקובץ עצמו (לא multipart). כותרת `X-Expected-Sha256` (לא חובה): ה-sha256 שהאתר המפיץ נותן; שונה — הקובץ נדחה. מחזיר את הרשומה. |
| `POST /api/console/isos/{id}/delete` | מוחק. בלי הקלדת שם (#1270) — הכפתור האדום בקונסולה הוא האישור. ‏404 אם לא קיים. |
| `POST /api/console/iso-folders` `{name}` | יוצר תיקייה (409 אם קיימת). |
| `POST /api/console/iso-folders/{name}/delete` | מוחק תיקייה ריקה (409 אם יש בה ISO, 404 אם אינה קיימת). |

**מה מוכיח השרת לפני שה-ISO נכנס לספרייה** (עיקרון 6, ועיקרון 5 — "לא נבדק" אינו "תקין"):

1. מבנה ISO 9660: ב-offset 32768 הבייטים `01 "CD001" 01`. אחרת `400` עם "הקובץ אינו ISO תקין, ולא נשמר", ואם הראש מזוהה
   (ZIP, 7z, RAR, gzip, xz, bzip2, tar, קובץ הפעלה) גם "הוא נראה כמו ZIP". מרגע שהראש הוכיח שזה לא ISO דבר אינו נכתב,
   והזרם נקרא עד סופו כדי שהדפדפן יקבל תשובה ולא ניתוק. ISO שהוא UDF בלבד (בלי מתאר ISO 9660) נדחה.
2. sha256 שחושב על הזרם בזמן הקבלה שווה ל-sha256 שנקרא **בחזרה מהדיסק**, והגודל זהה. אחרת `500` והקובץ לא נשמר.
3. שם תקין (`validate_display_name`, נדחה ולא מנוקה) ולא קיים כבר ISO באותו שם (409, בלי רגישות לרישיות).
4. מקום: הרזרבה למערכת (`disk_reserve`), לפני הכתיבה לפי `Content-Length` ותוך כדי הזרם; `507`. מקום שלא נמדד הוא סירוב.

כל דחייה משאירה את הדיסק כפי שהיה, גם בלי קובץ זמני. הקובץ הזמני הוא `.upload-*.upload` בשורש הספרייה — התבנית שהסחיפה
היומית (`work_areas`, #1737) מכירה, ולכן שרת שמת באמצע לא משאיר ג'יגות לנצח. ההעלאה היא "עסוק" ל"החל עדכון" (`inflight`).
מחיקה נקבעת מהדיסק: אם הקבצים נשארו — `500`, ושורת היומן נכתבת רק אחרי מחיקה שקרתה באמת.

**יומן:** `iso_upload` (`<id> "<שם>" <גודל> <sha256>`), `iso_delete`, `iso_folder_create`, `iso_folder_delete`.

### בקונסולה (`iso.js`)

לשונית רביעית "ISO" עם מונה (מנהל בלבד, ולא בהקשר שרת משנה); עץ תיקיות, חיפוש וטבלה (ISO + שם הקובץ, גודל, sha256 מקוצר —
המלא ב-tooltip — "אומת", הועלה, ⋯ עם "מחיקה…" אדומה). חלון "העלאת ISO": קובץ, שם (מוצע משם הקובץ), תיקייה, התקדמות, ואחריה
"השרת מאמת sha256…". דחייה מוצגת בחלון עם הסיבה מהשרת; "ביטול העלאה" קוטע גם את הבקשה. רשימה שלא נקראה היא "לא נקראה", לא "אין ISO".
אין "אתחל מחשב מה-ISO…" ואין עמודת "אתחול ברשת" עד ההכרעה.
