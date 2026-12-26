# ImageSrv — ממשקי הנתונים: הסוכן והשרת: דיווחים, תשובות והתקדמות

> חלק מ-[`interfaces.md`](interfaces.md) (התוכן והמספור הם של המסמך המפוצל, #2579). מספרי הסעיפים לא השתנו, וכל הפניה ל-"סעיף N" ול-"§N" נשארת נכונה.


## 2. דיווח הסוכן לשרת

נשלח מיד כשה-initramfs עולה, לפני שמוצג משהו.

**`POST /api/v1/agent/hello`**

‏`agent_version` (‏#1257) היא גרסת המקור שהוטבעה ב-initrd בקובץ
`/etc/imagesrv/agent-version` (‏`tools/initramfs-version.sh`). הבונה לוקח
את `--version` כשניתן במפורש; אחרת `git describe --tags --always` כשבעץ
המקור יש `.git` (קובץ או תיקייה); אחרת `imagesrv_tag` מתוך
`/etc/imagesrv/iso-release.json` (‏`IMAGESRV_ISO_MANIFEST` דורס את הנתיב).
אין מקור קריא — `unknown`, ולעולם לא גרסה מומצאת (עד #1257 הסוכן שלח
`0.1.0` קבוע). השרת שומר את הגרסה מה-hello האחרון לכל MAC
ב-`net_devices.agent_version`; ערך חסר או לא תקין ב-hello נשמר כ-`unknown`.
בקשות תפריט האתחול אינן דורסות אותו. הגרסה חוזרת ב-`/api/v1/agent/state`,
ב-`/api/console/machines` וב-`/api/console/net` (‏`null` = המכונה לא דיווחה).

```json
{
  "schema": 2,
  "mac": "b4:2e:99:07:1a:c4",
  "all_macs": ["b4:2e:99:07:1a:c4"],
  "ip": "10.44.12.187",
  "uuid": "4C4C4544-0037-...",
  "firmware": "uefi",
  "secure_boot": true,
  "agent_version": "v0.59.0",
  "memory_bytes": 8589934592,
  "joining": true,
  "disks": [
    {
      "dev": "sda",
      "size_bytes": 256060514304,
      "model": "Samsung SSD 870 EVO 250GB",
      "serial": "S6PENL0T...",
      "removable": false,
      "port": 1,
      "pci": null,
      "scsi": null,
      "smart": "ok",
      "link_gbps": 3.0,
      "link_max_gbps": 6.0,
      "crc": 137
    }
  ],
  "optical": [
    { "dev": "sr0", "model": "HL-DT-ST DVDRAM", "port": 3 }
  ],
  "disk_probe": "drives",
  "monitor_secret": "00112233445566778899aabbccddeeff",
  "monitor_auth": "hmac",
  "monitor_on": true,
  "boot_id": "5b1f6f0e-3c0a-4b52-9d4e-0d6a2f1c7e88",
  "nic_link": { "iface": "eth0", "speed_mbps": 1000, "max_mbps": 1000 },
  "nic_bus": { "bus": "pcie", "current_link_speed": 2.5, "current_link_width": 1, "max_link_speed": 5, "max_link_width": 1 },
  "inventory": {
    "dmi": { "sys_vendor": "LENOVO", "product_name": "10SQS0AK00",
             "product_version": "ThinkCentre M720q", "board_name": "3132" },
    "pci": ["8086:15bc:020000", "8086:a352:010601"],
    "tpm": { "present": true, "version": "2.0" }
  },
  "probe": {
    "power": { "on_battery": false, "supply": "AC" },
    "rtc": { "hwclock_epoch": 1758124800, "system_epoch": 1758124812, "skew_seconds": -12 },
    "cpu": { "model": "Intel Core i5-8500", "cores": 6, "microcode": "0xf4", "aes": true,
             "vulnerabilities": { "meltdown": "Mitigation: PTI" } },
    "memory": { "total_bytes": 8589934592, "dimms": null, "ecc": null },
    "thermal": [ { "type": "x86_pkg_temp", "temp_c": 42 } ],
    "nic": [ { "name": "eth0", "speed_mbps": 1000, "duplex": "full",
               "stats": { "rx_crc_errors": 0, "rx_dropped": 0, "tx_errors": 0, "collisions": 0 },
               "ip_conflict": { "checked": true, "duplicate": false } } ],
    "pci_without_driver": [],
    "kernel": { "lockdown": "[none] integrity confidentiality", "taint": 0 },
    "pstore": { "crashed": false, "files": [], "excerpt": null },
    "oem_key": "XXXXX-XXXXX-XXXXX-XXXXX-XXXXX",
    "disks": [ { "name": "sda", "nvme_smart": null, "smart_errors": { "count": 0 } } ],
    "encryption": [],
    "ntfs": [ { "node": "/dev/sda3", "state": "clean" } ],
    "display": { "fb": "i915drmfb", "size": "800x600",
                 "connectors": [ { "name": "card0-VGA-1", "status": "connected", "edid_bytes": 0, "mode": "1024x768" } ] },
    "probe_seconds": 0
  },
  "netprobe": {
    "cable": {"skipped": "link up"},
    "lldp": {"switch": "sw-lab-1", "chassis": "aa:bb:cc:dd:ee:ff",
             "port": "Gi1/0/12", "port_desc": "lab port", "ttl": 120},
    "report": {"dhcp": {"server_id": "10.44.0.1"},
               "gateway": {"addr": "10.44.0.254", "reachable": true},
               "dns": {"servers": ["10.44.0.2"], "resolves": null},
               "tcp": [{"host": "10.44.0.1", "port": 7712, "ok": true, "curl_rc": 0}]}
  }
}
```

### כללים

- **`schema`** — ‏`2` מאז #720: ה-hello נושא את `inventory` (ומאז #1049
  גם את `probe`, ומאז #1048 גם את `netprobe`). השרת אינו מסרב ל-`1`
  (סוכן ישן, בלי השדות) — הוא פשוט אינו כותב מלאי/בדיקה, והגרסה השמורה
  (אם יש) נשארת. ‏`ssh_hostkey` (‏#1080) הוסר ב-#1266 יחד עם SSH; שדה כזה
  מסוכן ישן הוא שדה לא מוכר, והשרת מתעלם ממנו.
  **תקרה** (#1127): כל אחד מ-`inventory`/`probe`/`netprobe`/`netwatch`
  עד 64KB של JSON ועומק 8; חריגה = ‏`413 payload_too_large` עם שם השדה,
  ושום דבר מה-hello לא נשמר. הסוכן שלנו שולח קילובייטים בודדים ועומק 3.
- **`mac`** בתבנית lowercase עם נקודתיים — זו התבנית הקנונית בכל המערכת.
- **`ip`** — מידע בלבד, והשרת **אינו** שומר אותו (‏#2432). הכתובת שנרשמת
  למכונה ב-`net_devices.ip` — זו שהקונסולה מציגה, שהמוניטור מתחבר אליה
  (סעיף 14) ושהשולח מצליב מול מקבלי המולטיקאסט (‏`lost_ips`/`quiet_ips`) — היא
  ה-peer של החיבור, זו שעברה את שער הזהות מול החכירה. עד #2432 ה-`ip` שבגוף
  גבר, ו-hello עם כתובת אחרת הפנה את חיבור המוניטור של המנהל אליה.
- **`inventory`** (‏#720, schema 2) — המלאי החומרתי שלפיו מותאמות
  חבילות דרייברים (סעיף 16). ‏`agent/lib/hw/inventory.sh` קורא אותו
  מ-sysfs בלבד:
  - **`dmi`** — ארבעה שדות מ-`/sys/class/dmi/id`: ‏`sys_vendor`,
    ‏`product_name`, ‏`product_version`, ‏`board_name`. ריק בקושחה →
    **`null`**, לא `""`. ארבעתם נשלחים כי כל יצרן שם את שם הדגם בשדה
    אחר (Lenovo ב-`product_version`, Dell ב-`product_name`) — זו נקודת
    השבירות של FOG, ולכן המפתח העיקרי כאן הוא PCI ולא השם.
  - **`pci`** — ‏`vendor:device:class` (‏hex קטן, בלי `0x`) של כל פונקציית
    PCI ממחלקה **`01`** (אחסון) או **`02`** (רשת) בלבד, מ-
    `/sys/bus/pci/devices/*/{vendor,device,class}`, בסדר sysfs. התקן
    שאחד משלושת הקבצים שלו אינו hex **מושמט** — לא מומצא.
  - **`tpm`** — שלושה מצבים (עיקרון 5): **`null`** = אין `/sys/class/tpm`
    כלל (המודול אינו ב-initramfs — לא בדקנו); ‏`{"present": false}` =
    בדקנו ואין; ‏`{"present": true, "version": "2.0"|"1.2"|null}` לפי
    `tpm_version_major`.
  - **מה השרת שומר** (`server/agent/inventory.py`, טבלת `machine_inventory`):
    הצורה **הקנונית** — ‏PCI ממוין וללא כפילויות, שדות DMI מקוצצים ל-200
    תווים, עד 64 התקנים — **מגורסת**: שורה חדשה `(mac, seen_at,
    inventory_json)` נכתבת **רק כשהמלאי השתנה**; ‏`seen_at` הוא מתי
    הגרסה הזו נראתה לראשונה, והשורה האחרונה לכל MAC היא המלאי הנוכחי.
    ‏hello חוזר עם אותו מלאי אינו כותב (‏`SELECT` בלבד, כמו #136).
    ‏**מכונה לא רשומה (‏#2487): שורה אחת ל-MAC** — מלאי שהשתנה דורס אותה במקום
    לפתוח גרסה (וכך גם `machine_probe`), כי hello לא מאומת שמשנה את התוכן בכל
    פעם היה מגדל את הטבלה בלי גבול.
    ‏`inventory` **חסר או פגום** (לא אובייקט, PCI לא בצורה, DMI לא
    מחרוזת, TPM לא אובייקט) נזנח כשדה לא ידוע ו**אינו דורס** גרסה
    תקינה קודמת. **נחשף** ב-`GET /api/console/machines` כ-`inventory`
    (‏`null` = מעולם לא דיווחה — סוכן ישן) ו-`inventory_seen_at`, ומוצג
    בכרטיס המכונה.
- **`probe`** (‏#1049 שלב א', schema נשאר 2) — בדיקת מכונה קריאה-בלבד
  שהסוכן אוסף ב-hello. שדה חדש נזנח על ידי שרת ישן. ‏`agent/lib/hw/probe.sh`
  (‏`agent/lib/hw/probe_bg.sh`) מתחיל אותה ברקע תחת תקרה של 35 שניות: ה-hello הראשון שולח מיד את `mac`
  ואת רשימת `disks` הסינכרונית בלי השדה; hello מאוחר יותר נושא `probe` אחרי
  שהאיסוף הסתיים. תהליך רקע מסומן ב-`probe.json.running`; תקרה שפגה הורגת
  לפי PID, נרשמת בלוג, ומשאירה את השדה חסר (לא "תקין").
  קורא sysfs/proc (וכלים ארוזים כשהם שם); כל שדה הוא אחד משלושה מצבים
  (עיקרון 5): **ערך נמדד** · **`null`** = לא בדקנו (הכלי/הקובץ אינו
  ב-initramfs) · **`{"error": "<למה>"}`** = ניסינו ונכשל. **אסור** לקפל
  "לא בדקנו" ל"תקין". הכל ro ומהיר (≤3 שניות; בלי cable-test, badblocks,
  memtester, ethtool). פירוט:
  - **`power`** — `{"on_battery": bool, "supply": "<name>"}` מ-
    `/sys/class/power_supply/*/type` + `online`/`status`. אין המחלקה →
    `null`.
  - **`rtc`** — `{"hwclock_epoch","system_epoch","skew_seconds"}` מ-
    `/sys/class/rtc/rtc0/since_epoch` או `hwclock -r`. אין אף אחד → `null`.
  - **`cpu`** — `model`/`cores`/`microcode` מ-`/proc/cpuinfo`;
    `vulnerabilities` אובייקט `{name: "<תוכן>"}` מ-
    `/sys/devices/system/cpu/vulnerabilities/*` או `null` אם אין את
    התיקייה.
  - **`memory`** — `total_bytes` מ-`MemTotal`; `dimms` מ-`dmidecode -t 17`
    **רק אם ארוז** (אחרת `null` — אינו ב-`BINARIES` בשלב א'); `ecc` מ-
    `/sys/devices/system/edac/mc/mc*/{ce_count,ue_count}` או `null`.
  - **`thermal`** — `[{"type","temp_c"}]` מ-`/sys/class/thermal/thermal_zone*`
    (`temp` במילי-מעלות / 1000). אין המחלקה → `null`.
  - **`nic`** — לכל כרטיס עם `carrier=1` (לא lo): `name`, `speed_mbps`,
    `duplex`, `stats` מ-sysfs `statistics/{rx_crc_errors,rx_dropped,tx_errors,collisions}`
    (בלי ethtool — #1048 נפרד). `ip_conflict`: `arping -D -c 2 -I <nic> <ip>`
    אם busybox arping ארוז ו-$IP ידוע → `{"checked": true, "duplicate": bool}`
    או `{"error"}`; אחרת `null`.
  - **`pci_without_driver`** — רשימת `vendor:device:class` (hex קטן, אותו
    פורמט כמו `inventory.pci`) של התקני PCI ש-`/sys/bus/pci/devices/*/driver`
    אינו קיים אצלם. אין `/sys/bus/pci/devices` → `null`.
  - **`kernel`** — `lockdown` מ-`/sys/kernel/security/lockdown`, `taint` מ-
    `/proc/sys/kernel/tainted`. שניהם חסרים → `null`.
  - **`pstore`** — `{"crashed": bool, "files": [names], "excerpt": "<עד 400
    תווים מהקובץ הראשון>"}` מ-`/sys/fs/pstore`. אין התיקייה → `null`.
  - **`oem_key`** — מפתח Windows מטבלת ACPI MSDM
    (`/sys/firmware/acpi/tables/MSDM`: header 36 + version/reserved/data_type/
    data_reserved/data_length (4×5) ואז 29 בתים ASCII). אין טבלה → `null`.
  - **`disks`** — לכל `/sys/block/{sd*,nvme*n*,mmcblk*}`: `name`;
    `nvme_smart` מ-`nvme smart-log -o json` **רק אם nvme ארוז** (critical_warning,
    percentage_used, media_errors, unsafe_shutdowns) אחרת `null`; `smart_errors`
    מ-`smartctl -l error -j` **רק אם ארוז** → `{"count": N}` או `null`. לא
    f3probe, לא badblocks.
  - **`encryption`** — לכל מחיצה ש-`blkid` מדווח `TYPE` ב-`crypto_LUKS` או
    `BitLocker`: `[{"node","type"}]`. אין blkid → `null`.
  - **`ntfs`** (‏#980 §6) — מצב כל מחיצת NTFS ש-`blkid` רואה, מאותו
    `ntfs-3g.probe --readwrite` של שער המהובר בקליטה (‏`agent/lib/capture/hibernation.sh`,
    קריאה בלבד): `[{"node", "state"}]` עם `clean` (rc 0) · `hibernated` (14) ·
    `dirty` (15), או `{"node", "error": "ntfs-3g.probe rc N"}` לכל rc אחר.
    ‏`[]` = אין מחיצת NTFS; ‏blkid או ntfs-3g.probe לא ארוזים → `null`; ‏blkid
    שנכשל (rc שאינו 0/2) → `{"error"}`. בקונסולה: שורת "לפני קליטה" בכרטיס
    מחשב הבנייה (מהובר/dirty = כתום — הקליטה תסרב). **לא שער**: ההכרעה נשארת
    בשער הקליטה עצמו. ⚠️ ‏`ntfs-3g.probe` על דיסק אמיתי לא נמדד כאן (‏needs:metal).
  - **`display`** (‏#2849) — המסך שהגואי מצייר עליו (`agent/lib/hw/probedisplay.sh`):
    ‏`fb` = ‏`/sys/class/graphics/fb0/name`, ‏`size` = ‏`virtual_size` שלו כ-`"WxH"`, ו-`connectors`
    = כל `/sys/class/drm/card*-*` עם `status`, ‏`edid_bytes` (‏`0` = המסך לא שלח EDID, למשל מאחורי
    מתג KVM; ‏`null` = לא נקרא) ו-`mode` (השורה הראשונה של `modes`, או `null`). אין fb0 ואין
    מחבר DRM → `null`. הגואי עצמו כותב גם `native-gui: display WxH` ליומן הסוכן בכל עלייה.
  - **`probe_seconds`** — כמה לקח האיסוף (שניות שלמות).
  - **מה השרת שומר** (‏#1049 שלב ב', `server/agent/probe.py`, טבלת `machine_probe`):
    הצורה **הקנונית** — מפתחות הממשק בלבד (מפתח זר נזנח, חסר → `null`),
    מחרוזות ≤200 תווים, רשימות ≤64, מפתחות ממוינים — **מגורסת** כמו
    `machine_inventory`: שורה חדשה `(mac, seen_at, sampled_at, probe_json)`
    נכתבת **רק כשהתוכן היציב השתנה**. השדות **הנדיפים** — `probe_seconds`,
    שלושת מספרי `rtc`, ‏`temp_c` של כל אזור תרמי ו-`stats` של כל כרטיס —
    משתנים בכל דגימה ולכן **אינם** בהשוואה, אבל **נשמרים**: כשרק הם השתנו,
    השורה האחרונה מתעדכנת במקום (‏`sampled_at` זז, ‏`seen_at` = מתי הגרסה
    נראתה לראשונה — נשאר), כי השערים נגזרים מהדגימה **האחרונה**. ‏hello
    עם אותו JSON (בתוך `PROBE_TTL`) אינו כותב — `SELECT` בלבד. ‏`probe`
    **חסר או פגום** (לא אובייקט) נזנח ואינו דורס גרסה קודמת. שלושת המצבים
    של כל שדה נשמרים כפי שהם — השרת אינו מקפל `null`/`error` ל"תקין".
  - **השערים** (`probe.verdicts(probe) -> [{"key", "level": "warn"|"err",
    "text_he"}]`) — נגזרים מהדגימה האחרונה, **מוצגים** (כרטיס המכונה +
    "דורש טיפול" בעמוד הבית) ו**אינם עוצרים סבב** (עצירה — הכרעה נפרדת).
    שדה שלא נמדד (`null`/`error`) **אינו** שער: רשימה ריקה = "לא נמצאה
    בעיה במה שנמדד", לא "הכול תקין".

    | key | level | תנאי |
    |---|---|---|
    | `battery` | err | `power.on_battery == true` |
    | `rtc` | warn | `abs(rtc.skew_seconds) > 300` — "סוללת BIOS חשודה" (מחשב 1, 15/09) |
    | `nvme:<name>` | err | `disks[].nvme_smart.critical_warning != 0` או `media_errors > 0` |
    | `nvme:<name>` | warn | `percentage_used >= 90` (ולא err) |
    | `pstore` | warn | `pstore.crashed == true` |
    | `ip_conflict:<nic>` | err | `nic[].ip_conflict.duplicate == true` |
    | `crc:<nic>` | warn | `nic[].stats.rx_crc_errors > 0` |
    | `cable` | err | `netprobe.cable.status` הוא `open` או `short` — "כבל פגום: זוג X פתוח/קצר ב-N מטר". ‏`lldp.unheard` **אינו** שער (מתג שלא משדר אינו תקלה). |
  - **נחשף** ב-`GET /api/console/machines` (‏admin ו-deploy — מידע, לא
    פעולה) כ-`probe` (‏`null` = מעולם לא דיווחה — סוכן ישן),
    ‏`probe_seen_at` (= `sampled_at`, הדגימה האחרונה), ‏`probe_verdicts`
    (‏`[]` גם כשאין probe) ו-`memory_bytes` (#977 §7: ‏`probe.memory.total_bytes`,
    ‏`null` = לא ידוע — לא 0). מוצג בכרטיס המכונה בקבוצה "בריאות המכונה":
    ‏`null` = "לא נבדק" (אפור, לא "תקין"), ‏`{"error"}` = "לא הצלחנו
    לבדוק: …" (כתום), ערך = מוצג.
- **`netprobe`** (‏#1048, schema נשאר 2) — בדיקת כבל ומתג+פורט שהסוכן
  אוסף ב-hello **בשדה אח** של `probe` (שרת ישן זונח אותו). נשמר **בתוך**
  אותה שורת `machine_probe` כמפתח `netprobe` ב-JSON, עם אותם כללי גרסה.
  ‏`agent/lib/hw/netprobe.sh` רץ רק על ממשק ההפצה (`$IFACE`). שלושת המצבים
  (עיקרון 5) חלים על כל שדה. **אסור** `ethtool --cable-test` על קישור חי
  **מתוך ה-hello** (הבדיקה מנתקת לרגע). החריג היחיד (‏#1968, נדב 22/10):
  ‏`cable_live_check` (‏`agent/lib/hw/cablelive.sh`) בודק קישור חי שהוא **איטי**
  (‏`speed` מתחת ל-1000) או **שנפל** מאז עליית הסוכן (‏`carrier_changes` עלה מעל
  הערך הראשון שנקרא) — רק במשכפל, רק בענף ההמתנה (`wait_poll`), בלי סבב פתוח
  ובלי משימה, ופעם אחת לעלייה. **#3663: ההחלטה היא של המוח** (‏`K-CABLE`,
  ‏`link_verdict.cable_test` בתשובת ה-hello, ראו `link_verdict`); הסוכן מריץ רק על `RUN`.
  **#3105 — קישור למעלה ואין קליטה:** ‏`rx_stall_check` (‏`agent/lib/hw/rxstall.sh`) רץ אחרי כל hello שנכשל (לא בסבב ולא במשימה) וקורא ‏`rx_packets`/`tx_packets` של הממשק שיש לו carrier. ‏**המשכפל שלח (tx עלה) ו-rx לא זז במשך `RXSTALL_S` (30 ש')** = שורת יומן, ‏`ethtool -r` אחד לאתחול (לא `ip link down/up`: הוא מאבד את נתיב ברירת המחדל), וסיבת ה-`die_local` היא ‏`server unreachable -- NIC not receiving` (מסך הכשל אומר זאת בעברית). זה מקומי ולא של המוח: כרטיס שלא קולט לא יכול לשאול את השרת. ‏rx שזז, רשת שקטה שלא נשלח אליה דבר, וקישור בלי carrier — אין פסק ואין איפוס.
  התוצאה ב-`$RUN_DIR/cable-live.json`, וה-hello הבא נושא אותה במקום
  `{"skipped":"link up"}`. LLDP ממתין עד 35 שניות לפריים אחד, ולכן ההרצה
  הראשונה היא ברקע: בלי מטמון ה-hello נושא `{"pending":true}` והפעם
  הבאה מגישה מ-`$RUN_DIR/netprobe.json` (‏`NETPROBE_TTL`, ברירת מחדל
  900 שניות). פירוט:
  - **`cable`** — `{"status":"ok"|"open"|"short"|"unknown","pairs":[{"pair":"A","code":"Open","length_m":12}]}`
    מ-`ethtool --cable-test` **רק כש-`carrier` אינו 1**. יש קישור →
    `{"skipped":"link up"}` (מצב משלו, לא "תקין") — או תוצאת `cable_live_check`
    כשהייתה. ‏ethtool אינו ארוז → `null`. כרטיס שאינו תומך בבדיקה ("not
    supported") → `{"status":"unchecked","reason":"unsupported"}` — "לא נבדק",
    לעולם לא `ok` (‏#1968). נכשל אחרת → `{"error":"…"}`.
  - **`lldp`** — פלט `imagesrv-lldpsniff` כפי שהוא: נקלט →
    `{"switch","chassis","port","port_desc","ttl"}` (`switch` הוא System
    Name, ואם חסר — Chassis ID); timeout בלי פריים →
    `{"unheard":true,"waited_s":N}`; socket/bind נכשל → `{"error":"…"}`;
    הבינארי אינו ארוז → `null`. ‏TLV חורג מהאורך אינו קורס — שדה חסר =
    `null`.
  - **`report`** (‏#2234) — "מצב רשת": השכבות שבין המכונה לשרת, בסדר שבו
    הקשר נשבר. ‏`agent/lib/hw/netreport.sh`, רץ באותה עבודת רקע ובאותו מטמון
    (‏`NETPROBE_TTL`) של `cable` ו-`lldp` — כלומר דגימה בת עד 15 דקות, לא בזמן
    אמת. כל שכבה היא אחד משלושה (עיקרון 5): ערך נמדד · `null` = לא נבדק (כלי חסר
    או אין ממה לבדוק; לעולם לא "תקין") · `{"error":"…"}` = ניסינו ולא הצלחנו
    לבדוק. הפונקציה `netreport_json` חסרה (סוכן ישן) = `"report": null`.
    - **`dhcp`** — `{"server_id": "<כתובת>"}` מהקובץ ש-`agent/init` כתב כשחיפש
      DHCP על הכרטיס (`$RUN_DIR/dhcp-probe.<כרטיס>`); אין קובץ = `null`.
    - **`gateway`** — `{"addr": "<ip>"|null, "reachable": true|false|null}`. אין
      נתיב ברירת מחדל = `addr: null` (עובדה, לא תקלה ולא "תקין"). ‏`reachable:false`
      = ‏ICMP לא נענה (ייתכן שמסונן); ‏`ip route` שנכשל = `{"error":"ip route rc N"}`.
    - **`dns`** — `{"servers": ["<ip>"…], "resolves": true|false|null}` מ-`resolv.conf`.
      ‏`resolves` נבדק **רק** כשהשרת ניתן בשם; בכתובת אין מה לפתור, ולכן `null`.
    - **`tcp`** — `[{"host","port","ok","curl_rc"}]` לפורט של השרת. ‏`ok:true` רק
      כשחזר קוד HTTP (1xx-5xx): חיבור שנפתח, בלי קשר לסטטוס. ‏`000` או curl שנכשל =
      `ok:false` — היעדר סימן כשל אינו ראיה. ‏**UDP לא נבדק**: אין צד שרת שמקשיב
      וענה, ולכן אין שדה — לא `ok`. הדוח מוצג בכרטיס המכונה (משכפל ומחשב בנייה) בקבוצה "מצב רשת" (מוקאפ 02, אושר 01/12): שבע שורות לפי הסדר שבו הקשר נשבר — קישור (מ-`probe.nic`: מהירות ו-CRC), כבל וסוויץ' (`netprobe.cable` ו-`lldp`), כתובת (`report.dhcp` ו-`nic.ip_conflict`), שער, DNS, TCP לשרת, ו-UDP — ושורה אחת שאומרת איפה נשבר (השלב הראשון שנמדד ונכשל). **UDP תמיד "לא נבדק — נבדק רק בזמן סבב"**, גם כשכל השאר ירוק; שלב ש-`null` או `{"error"}` הוא "לא נבדק" או "לא הצלחנו לבדוק", לא "תקין" ולא "שבור". הכותרת "נדגם לפני X" היא גיל דיווח ה-probe, והדגימה עצמה בת עד `NETPROBE_TTL`. לא נבנה: הכפתור "בדוק עכשיו" של המוקאפ (אין בקשת בדיקה לפי דרישה לסוכן), וזמן התגובה של השער (הסוכן אינו מודד אותו).
  - **מה השרת שומר**: המפתח `netprobe` בתוך `probe_json` (קנוני, מגורסת).
    שדה נדיף אינו — שינוי בכבל או במתג פותח גרסה. ‏hello בלי השדה
    (סוכן ישן) שומר `null` ואינו דורס דגימה קודמת כשה-probe כולו פגום.
  - **בכרטיס המכונה** (קבוצת "בריאות המכונה"): שורה "מתג ופורט" —
    `sw-lab-1 · Gi1/0/12` (mono, ltr; tooltip = port_desc/chassis) ·
    "לא נקלט (35ש')" אפור · "ממתין" · "לא הצלחנו להאזין" כתום. שורה
    "כבל": "תקין" / "זוג B פתוח ב-12 מ'" אדום / "לא נבדק — יש קישור"
    אפור.
- **`netwatch`** (‏#3064: N4, ‏N6, ‏N8; schema נשאר 2) — מה שהפורט של המשכפל **שומע** ברשת ההפצה,
  בהאזנה פסיבית (‏AF_PACKET + מסנן BPF בקרנל), **בלי שום חיבור למתג**. שדה אח של `probe`
  (שרת ישן זונח אותו), נשמר **בתוך** שורת `machine_probe` כמפתח `netwatch`, **ואינו נחשב גרסה**
  (`probe.stable` מוציא אותו מההשוואה: הוא מונים של חלון אחד). מצב צל: נרשם ב-`brain_decisions`
  (`rule` ‏N4/N6/N8, ‏`action=SENSE`) ואיש אינו נשען עליו. שלושת המצבים של עיקרון 5:
  - **נמדד:** פלט `imagesrv-netwatch` (`agent/netwatch.c`) כפי שהוא, ובנוסף **`age_s`** = שניות
    מאז שהדגימה הסתיימה (שעון המשכפל אינו ראיה, ולכן לא חותמת זמן). שדות: `v` (‏1), ‏`iface`,
    ‏`window_s` (ברירת מחדל 140, **ארוך מ-125 שניות** שבהן querier שואל), ‏`promisc`,
    ‏`igmp` = `{queries, general, group, reports, leaves, versions, sources, last_query_age_s}`,
    ‏`passed` (כמה מסגרות עברו את המסנן, מהקרנל) ו-`kernel_drops`, ‏`sampled` (כמה נקראו, עד 4000),
    ‏`classes` = `{arp, dhcp, wol, igmp, lldp, l2ctl, bcast_ip, mcast_ip, ipv6, unicast_other, other}`,
    ‏`groups` = `[{group, n}]` (8 המובילות) ו-`groups_more`, ‏`macs` = `[{mac, n}]` (4 המקורות הפעילים ביותר),
    ‏`joined` = הקבוצות שהמשכפל עצמו הצטרף אליהן (`/proc/net/igmp`), או `null` כשלא נקרא.
  - **`{"pending": true}`** — הדגימה הראשונה עוד רצה. החוש נרשם `pending` ("עוד לא נמדד"; ‏#3879), לא `not_checked`, עם הסיבה "חלון ההאזנה הראשון עוד לא הסתיים. התוצאה תופיע בעוד כדקה."
    ‏hello ראשון **בלי** `netwatch` כלל (הסוכן עוד לא התחיל להאזין) נחשב אותו דבר ב-`l2sense.ABSENT_GRACE_S` (180 ש') הראשונות מההיעדר הראשון; מעבר לזה הוא `not_checked` עם "הסוכן במשכפל לא שולח האזנה. לעדכן סוכן, או לבדוק שהשירות imagesrv-netwatch רץ."
  - **`{"error": "..."}`** — הכלי ניסה ולא הצליח להאזין (הרשאה, הכרטיס חסר), או מת. **פלט ריק וקוד יציאה לא
    צפוי הם שגיאה, לעולם לא "נמדד".**
  - **אין שדה** — סוכן ישן, או מחשב שאינו משכפל. השרת שומר `null` = "לא דווח".
  - **מתי רצה דגימה:** ברקע, **רק כשהמשכפל ממתין** (אותו שער של `cable_live_check`: בלי סבב פתוח ובלי
    משימה), ונהרגת ונזרקת ברגע שהמשכפל יוצא מההמתנה (`netwatch_stop`): חלון שחפף גל שהמשכפל הצטרף
    אליו היה נקרא כהצפה. הדגימה הקודמת נשארת.
  - **מה כל חוש אומר** (`server/brain/l2sense.py`): ‏**N4** `found` / `none_found` / `not_checked` —
    "לא נמצא querier" רק אחרי חלון של 130 שניות לפחות. ‏**N6** `flooded` / `not_flooded` / `unmeasured` /
    `not_checked` — "לא מוצף" רק כשגל רץ בכל חלון הדגימה, ההאזנה הייתה ב-promisc, והמשכפל לא חבר בו ולא
    הצטרף; קבוצה שלא נקראה = `unmeasured` (עד #3173 כך נמדד כל גל udpcast, שהקבוצה שלו לא הייתה ידועה). ‏**N8** `foreign_seen` / `quiet` / `not_checked` —
    `quiet` רק כשכל מה שעבר את המסנן נקרא. אין סף.
  - **הצד של השרת** (`server/net/netwatch.py`): אותו סיווג (`server/brain/l2frames.py`), על הכרטיס שלו, עם מסנן
    שזורק כל מסגרת **אליו או ממנו**. ‏N4 של השרת נלקח מה-`Querier` (`igmp_querier.Querier.sense`).
  - **מה לא נראה מכאן:** מוני הפורט והגדרת ה-snooping בסוויץ' (N5): אין לנו גישה לניהול שלו, ולא מוסיפים קוד שמתחבר אליו.
- **`monitor_secret`** (‏#839, ‏#1077) — סוד המוניטור של **החיבור הזה**:
  16 בייטים שהסוכן הגריל מ-`/dev/urandom` ל-`$RUN_DIR/monitor.secret`
  (`agent/lib/core/monitor.sh`), כ-32 ספרות hex קטנות. מוגרל באתחול, ובכל אימות
  RFB שהצליח עובר לסוד **נגזר** (‏#1837, סעיף 14 שער 3) — בקובץ, ובשרת באותו
  רגע; ה-hello הבא נושא את מה שבקובץ. השרת שומר אותו ב-`net_devices.monitor_secret`
  ומשתמש בו **רק** כדי לחשב HMAC מול `imagesrv-monitor` על 7710 של אותה
  מכונה (סעיף 14). שדה חסר משאיר את הסוד הקודם; ערך שאינו 32 hex קטנות
  נזנח כמו שדה לא ידוע. **הכיוון מכוון**: ‏hello אינו מאומת, ולכן סוד
  שהשרת היה מחזיר בתשובה היה נמסר לכל מי ששולח hello עם ה-MAC של המכונה.
  בכיוון הזה מתחזה יכול לכל היותר לדרוס את השורה (המוניטור נכשל עד
  ה-hello הבא של המכונה האמיתית) — לא ללמוד את הסוד. ‏hello שנושא את
  הסוד ש**השרת עזב באימות האחרון** (`net_devices.monitor_secret_prev`) —
  כלומר נבנה לפני האימות והגיע אחריו — נזנח **פעם אחת** ואינו דורס את
  הסוד הבא; ‏hello שני עם אותו ערך נשמר (המכונה לא הצליחה לכתוב את הקובץ
  ונשארה עליו).
- **`monitor_auth`** (‏#1077) — שיטת האימות על 7710. הערך היחיד שמתקבל
  הוא `"hmac"`. שדה חסר או ערך אחר = סוכן ישן: הפרוקסי **מסרב** לפתוח
  מוניטור (4512) ואינו נופל לשליחת הסוד הגולמי. נרשם ב-`net_devices.monitor_auth`
  יחד עם הסוד; hello עם סוד בלי השדה מנקה את `hmac` הקודם.
- **`monitor_on`** (‏#2844, אופציונלי) — `true` אם **האתחול הזה** הפעיל את שירות
  המוניטור (שער `imagesrv.monitor=1` בשורת הקרנל, שנקבע באתחול בלבד), `false`
  אם לא. רק bool נקרא; חסר/אחר = סוכן ישן (`NULL`, "לא ידוע"). נרשם ב-
  `net_devices.monitor_on`. כשהפרוקסי מקבל סירוב חיבור (4502) ו-`monitor_on` הוא
  `0`, הסיבה היא "המכונה עלתה לפני שהמוניטור הופעל — הפעילו אותה מחדש"; בכל
  מקרה אחר (`1`/`NULL`/כשל שאינו סירוב) הסיבה כמו קודם.
- **`boot_entries`** (‏#2231, אופציונלי) — **כל** רשומות ה-UEFI Boot#### של המכונה, לא רק אחרי שחזור
  (‏`agent/lib/postdeploy/bootlist.sh`, קריאה בלבד; נשמרת 10 דק' ב-`$RUN_DIR/bootlist.cache` ו-`bootorphans_scan`/`_clean`
  מוחקות אותה). `{"state": "ok", "order": ["0001", "0000"], "entries": [{"num": "0003", "label": "ubuntu",
  "active": true, "kind": "disk", "partuuid": "<uuid>" | null, "dead": true}]}` · `{"state": "unchecked",
  "reason": "efibootmgr -v rc=2"}` (הטבלה לא נקראה — אין רשימה) · `{"state": "skipped", "reason": "no_efivars"}`.
  ‏`kind`: ‏`disk` (‏`HD(..GPT..)`) · `disk_mbr` · `network` · `usb` · `other`. ‏**`dead`** = ראיה חיובית בלבד (כמו
  `bootorphans_scan`, סעיף 5): ‏`true` — ה-PARTUUID שלה אינו על אף מחיצה **ואחרי שכל מחיצה נקראה**; ‏`false` — הוא
  על מחיצה; ‏**`null`** — לא כל המחיצות נקראו (`reason` ברמת האובייקט): לא יודעים, ואינו "חיה" ואינו "מתה".
  עד 40 רשומות. השרת שומר רק של מכונה **רשומה**, ורק כשהתוכן השתנה (‏`settings`: `boot_entries:<mac>`, בלי
  שינוי סכמה); חסר/פגום — הדיווח הקודם נשאר.
- **`boot_clean_done`** (‏#2231, אופציונלי) — תוצאת הבקשה האחרונה למחוק רשומות מתות (סעיף 3, `boot_clean`), נשלחת
  בכל hello עד הבקשה הבאה (השרת מקבל כל `id` פעם אחת): `{"id": "bc_ab12cd34", "state": "cleaned" | "partial" |
  "none" | "refused" | "failed", "deleted": ["0003"], "revived": ["0004"], "reason": ""}`. ‏`cleaned` — כל מה
  שנתבקש נמחק ונקרא בחזרה; `partial` — חלק נמחק, וחלק **אינו מת עכשיו** (`revived`) ולכן נשאר; `none` — אף אחת אינה
  מתה עכשיו, לא נמחק דבר; `refused` — הסריקה לא יכלה לבדוק (`not checked: …`), מספר פגום, או `bootorphans_clean`
  סירבה — לא נמחק דבר; `failed` — `efibootmgr -B` או הקריאה בחזרה נכשלו (`reason`).
- **`nic_bus`** (#3776, optional). `nic_bus_record` emits the active interface's JSON object in every hello.
  For `pcie`, current/max link speed is in GT/s and width is a lane count. For `pci`, the boolean fields
  `capable_66mhz` and `bridge_capable_66mhz` describe the endpoint and bridge secondary status.
  Conventional PCI bus width and operating frequency are undetermined. Unreadable attributes are null.
  `pci` needs positive evidence (#3982): no link attributes and a parent with PCI header type 1 (a
  PCI-to-PCI bridge, e.g. Intel 00:1e.0). A device without link attributes straight on a root bus (the PCH's
  integrated NIC, e.g. 82578DM at 00:19.0) or under an unreadable parent is `unknown`, not `pci`.
  An unidentified device reports `{"bus":"unknown"}`. GET /api/console/machines includes the same object,
  or null for a missing or expired hello fact.
  For cloners reporting the bus, `link_verdict.bus_banner` is a shadow recommendation.
  PCI with a measured link and prior abandoned chunks yields SHOW. Measured zero loss or PCIe yields NONE.
  Missing evidence yields NOT_MEASURED. `link_verdict.ceiling_mbps` is null unless a lower measured send
  rate had fewer abandoned chunks per transmitted chunk than a faster one for this MAC. Both fields are advisory.
- **`nic_link`** (‏#3277, אופציונלי) — מהירות כרטיס ההפצה **כרגע**: `{"iface": "eth0", "speed_mbps": 1000, "max_mbps": 1000}`.
  קריאת sysfs אחת (`/sys/class/net/$IFACE/speed`) בכל hello, **מחוץ** למטמון של ה-`probe` (`PROBE_TTL` = 600 ש'):
  קישור שירד ל-100Mb/s אחרי ה-hello הראשון (כבל שהתנתק והתחבר) נראה ב-hello הבא, לא עשר דקות אחריו.
  `speed_mbps` הוא `null` כשאי אפשר לקרוא (קישור למטה: sysfs מחזיר `-1` או שגיאה; דרייבר בלי מהירות) -- לעולם לא `0`
  ולעולם לא הערך הטוב האחרון. **אינו נשמר בטבלה**: השרת מחזיק אותו בזיכרון (`server/rounds/nic_live.py`) עם זמן הקליטה
  ומזהה האתחול. **שדה חסר (סוכן ישן) או `null` = "לא ידוע", לא 1000**: `nic_speed` נופל אז לדגימת ה-`probe`, **ורק אם היא
  ראויה** -- נלקחה בתוך `PROBE_MAX_AGE_S` (900 ש') ולא לפני האתחול הנוכחי (`boot_id` שהשתנה בין hello-ים). דגימה שאינה ראויה
  נותנת `why` = `stale` / `older_boot`, והמהירות **מונחת** (`source: "assumed"`, 1Gb/s, כמו כשאין probe) ואינה מזהירה
  ואינה "תקינה". ערך חי ישן מ-120 ש' (`LIVE_MAX_AGE_S`) אינו נחשב.
  - **#3663 (A10, G2), עובדות לשני כללי המוח** (ראו `link_verdict`): ‏`carrier_changes` (המונה `/sys/class/net/$IFACE/carrier_changes`
    עכשיו), ‏`carrier_first` (הערך הראשון שנקרא באתחול הזה, `$RUN_DIR/carrier0.$IFACE`; עלייה מעליו היא נפילה, והספירה עצמה היא האתחול)
    ו-`cable_tested` (`true` כש-`$RUN_DIR/cable-live.json` קיים: בדיקת הכבל כבר רצה). מספר שלא נקרא = `null`, לעולם לא 0.
    **הסוכן אינו שופט אותם**, וסוכן ישן שאינו שולח אותם מקבל `NOT_MEASURED` על הבדיקה (לא "תקין"), אלא אם הקישור איטי: אז `RUN`.
  - **`max_mbps`** — המהירות הגבוהה שהכרטיס תומך בה (`ethtool`, "Supported link modes"; נקרא פעם לאתחול ל-`$RUN_DIR/nic.max`);
    `null` = לא נקרא (אין `ethtool`). **הקישור "נמוך"** (`linkwarn.link_low`, ו-`nic_live.is_low` רק קורא לה) = `speed_mbps` ‏**100 ומטה** (צוואר בקבוק בכל רשת,
    גם בלי `max_mbps`) **או מתחת ל-`max_mbps`**. כשהוא נמוך: ‏(1) **המשכפל** מציג באנר כתום על מסך ההמתנה (אותו עיצוב כמו
    באנר ה-IDE של השיכפול המקומי: `warning_soft`, קו `warn`, נורה, טקסט `ink`) -- המספרים בטקסט הם מה שהוא קורא בעצמו, ב-`nic_link=<iface>|<Mb/s>|<max>|<flag>`
    של קובץ המצב של הגואי (`nic_link_record`, כל טיק); **#3663 (G2): האם לצייר הוא `<flag>`, פסק המוח** (`link_verdict.banner`, ‏`K-NICBANNER`):
    ‏`1` = `SHOW`, ‏`0` = `NONE`/`NOT_MEASURED`, ריק או חסר (סוכן או שרת ישנים, כלל שנפל) = אין באנר. לגואי אין סף משלו; ‏(2) **השרת** רושם ביומן `nic_link_low` (ו-`nic_link_back`
    כשחזר), **שורה אחת לשינוי** ולא לכל hello; ‏(3) **הקונסולה** מציגה בכרטיס המשכפל את ההערה הכתומה הקיימת (#2847), עכשיו מהמהירות
    החיה. מידע בלבד: לא חוסם ולא שואל.

- **`write_check`** (‏#3268, B62, נדב 18/11, אופציונלי, **למשכפל בלבד**) — תוצאת בדיקת הכתיבה של מסך ההמתנה (`agent/lib/restore/idlebrain.sh`,
  `idle_wc_report_json`), לכל מגירה שהבדיקה שלה **הסתיימה** ויש בה מספר: `[{"serial", "state", "mbps", "first_mbps", "floor_mbps", "reason"}]`.
  `serial` = המחרוזת שהסוכן שולח ב-`disks[].serial`, עם הרווחים (‏#3574). `state` = ‏`ok` או `slow` -- **המילה של הבדיקה המקומית**
  (היא יודעת סוג דיסק, מדיניות HDD ושאר המגירות, והשרת אינו מחשב את הסף מחדש). `mbps` = **החצי האחרון** של הכתיבה המתמשכת
  (זה הקצב שהסף נמדד עליו; בבדיקה קצרה בלבד -- הקצב שלה), ‏`first_mbps` = החצי הראשון (`null` = לא נמדד: בדיקה קצרה בלבד, או שהשעון לא נקרא).
  `reason` = הסיבה של הסוכן כש-`state` הוא `slow` ("איטי — 59 MB/s, מתחת לסף 74 MB/s"), אחרת `""`. `floor_mbps` (נדב 18/11, אחרי #3718) = **הסף
  שהבדיקה המקומית השתמשה בו למגירה הזו** (`_ic_floor`: `writecheck_min_mbps` מתשובת ה-hello, ואם אין -- 50 של הסוכן), `null` = אין סף כזה למגירה
  (דיסק מכני כשמתג ה-HDD קבוע, `hdd_support` `true`/`false`: המדיניות שלו אינה סף ה-SSD). **המוח משווה אליו את הקצב המתמשך של הגל הקודם, ואינו מחשב
  סף משלו.** חסר, `null` או לא מספר שלם חיובי = סף לא ידוע (סוכן ישן): ההיסטוריה לבדה אינה צובעת. **מגירה שעוד נבדקת, נכשלה או לא נבדקה
  אינה ברשימה** (אין על מה להחליט); רשימה ריקה = השדה חסר. השרת מקבל עד 16 פריטים, ומזנח (בלי לפגוע ב-hello) פריט שה-`serial` שלו אינו בין
  דיסקי אותו hello, כפול, `state` אחר או מספר שאינו מספר שלם חיובי. **אינו נשמר בטבלה**: הוא נקרא על ידי כלל B62 (`server/brain/slowdisk.py`)
  שמחזיר החלטה ב-`write_decisions` (סעיף 3) ורושם אותה ב-`brain_decisions`. **הקטע נבנה בכל hello מקבצים קטנים** (`$RUN_DIR/idlecheck/res.<dev>/`),
  ומספר שאינו ספרות בלבד (או מתחיל באפס) אינו מדווח -- hello שאינו JSON תקין הוא מכונה שאיש אינו שומע (#3632).

- **`all_macs`** — כל ממשקי הרשת. חשוב למחשבים עם יותר מכרטיס אחד: מכונה
  שרשומה לפי כרטיס שאינו כרטיס האתחול מזוהה לפיו (‏#524). **אבל רק כשהכרטיס
  הרשום אינו נמצא עכשיו במקום אחר** (‏#2439, ‏`identity.verify_extra`): כשיש לו
  חכירת DHCP על כתובת אחרת מזו שה-hello הגיע ממנה, או שהוא נראה
  (‏`net_devices`) מכתובת אחרת ב-10 הדקות האחרונות (`EXTRA_SEEN_SECONDS`) — הוא
  נשמט מהרשימה, נרשם `identity_refused` (‏`(hello all_macs)`), וה-hello נענה לפי
  מה שנשאר (בדרך כלל `known: false`). עד #2439 שער הזהות בדק רק את `mac`, ותחנה
  עם חכירה משלה הוסיפה לרשימה MAC של מכונה רשומה וקיבלה את ה-role, השם
  וה-`allowed_images` שלה. מכונה כבויה שהכרטיס הרשום שלה לא נראה בחלון ואין לו
  חכירה — ניתנת עדיין להתחזות כך; הסגירה המלאה היא #1076. ‏**‏#2489:** רק 16
  הפריטים הראשונים נבדקים (`api.HELLO_MAX_ALL_MACS`), בדה-דופליקציה; השאר נשמטים.
- **`disks`** — כל הדיסקים שנמצאו, בסדר `/dev`. מחשב שיכפול ידווח כאן 2-3.
- **`serial`** — מזהה יציב למגירה. מאפשר לזהות שהוחלפה בין סבבים.
- **`disks[].pci`** (‏#1485) — כתובת ה-PCI הקנונית, באותיות קטנות, של בקר
  NVMe (`0000:03:00.0`); ‏`null` לדיסק שאינו NVMe או כשאי אפשר לגזור כתובת
  תקינה מ-sysfs. יחד עם `port` היא מזהה **חיבור** יציב בין אתחולים; שם
  `nvme0n1` אינו כזה.
- **`disks[].scsi`** (‏#3561, הכרעת נדב 01/12: "NVMe ו-SAS/SCSI הם מגירה, בדיוק כמו SATA") — החיבור של
  דיסק SAS/SCSI: `<PCI של ה-HBA>:<channel>:<target>` (‏`0000:03:00.0:0:5`) — כתובת ה-PCI האחרונה בנתיב ה-sysfs
  לפני `host<N>`, ואחריה `C:T` מ-`target<H>:<C>:<T>`. מספר ה-host אינו בו (סדר הגילוי של הקרנל). `null` ל-ATA (שם
  `port` הוא החיבור), ל-NVMe, ל-USB/SD, ולנתיב שאי אפשר לקרוא ממנו בקר PCI (למשל Hyper-V: אין כתובת PCI).
  המפתח במיפוי: `scsi:<הערך>`, והוא גם מפתח בחירת היעד של הדיסק בסבב (`target_slots[].keys` להלן, #3561 גל 2).
- **`optical`** (‏#1485) — רשימת כונני `/sys/block/sr*`, מחוץ ל-`disks` ולכן
  לעולם אינם מקור קליטה או יעד שיכפול. כל פריט הוא `{"dev":"sr0","model":"…",
  "port":3|null}`; רשימה ריקה אומרת שנבדק ולא נמצא כונן, ו-`null` אומר שלא
  ניתן היה לבדוק (אין `sr_mod` טעון, ולכן אין `/sys/block/sr*`). השרת מקבל עד 8
  פריטים, `dev` בצורה `srN` (ספרה אחת או שתיים), דגם טקסט עד 80 תווים ופורט
  ATA ‏1–32 או `null`. שדה חסר או פגום נשמר כ-`NULL` — "לא דווח", לא `[]`.
- **`joining`** — האם ה-hello הזה מבקש גם **להצטרף** לסבב פתוח.
  ברירת המחדל, וגם מה שסוכן ישן שאינו שולח את השדה מקבל, היא `true`.
  ‏`false` הוא **hello של דופק**: המכונה מודיעה שהיא חיה — ‏`last_seen`
  מתעדכן והקונסולה מציגה אותה כערה — אבל היא **אינה** נרשמת כמצטרפת
  ואינה נספרת ב-`ready_drives`. זה מה שמכונה שנעצרה על מסך שגיאה
  שולחת: היא חייבת להיראות, ואסור שהגל הבא יצא לדרך בהסתמך עליה (#64).
- **`gui_failed`** (11/10, "הכול גואי") — מסך שצריך אדם (`build` / `recovery`)
  לא קיבל גואי. הסוכן מכוון BootNext לדיסק המקומי (‏`localboot.sh`) ושולח
  hello **אחד**, לא-מצטרף, לפני האתחול: `{"screen": "build"|"recovery",
  "boot_next": "set"|"failed"|"skipped", "detail": "<Boot#### או הסיבה>"}`.
  השרת (‏`server/agent/gui_failure.py`) רושם ביומן `gui_failed` — "הגואי לא עלה" —
  עם "במחשב <MAC>" (מתורגם לשם המכונה בקריאה), ועם הסיבה כש-BootNext לא
  כוון. התראה, לא שער: התשובה אינה משתנה; שדה פגום או מכונה לא רשומה —
  כלום. ‏`schema` לא משתנה — שדה אופציונלי.
- **`waiting_for`** + **`prompt`** (‏#906) — המכונה עומדת על שאלה
  **לאדם** ואומרת מהי: `"waiting_for": "operator"` ו-`"prompt": "Disk 1:
  failed the previous clone"` (השורה שעל המסך, ASCII). נשלח ב-hello של
  דופק (`joining: false`) בקצב `ATTENDED_BEAT_S` (10ש', כמו `HOLD_BEAT_S`)
  כל זמן ששאלה על המסך ממתינה לתשובת המפעיל (‏`attended`, ‏`agent/lib/core/attended.sh` —
  שאלות המגירה של ‏`drawergate.sh`, סוף הקליטה; עד #2044 גם שאלת ה-SMART),
  ובכל פעימת hold עם שורת ה-`FAILED`. עד 11/10 שלחו אותו גם תפריט הטקסט
  של מחשב הבנייה (#908, `"prompt": "menu"`) ומסך הכניסה בטקסט (#912,
  `"prompt": "signin"`); שניהם הוסרו (GUI בלבד), והסוכן אינו שולח עוד את
  שתי המילים. הן קבועות ו-ASCII, והקונסולה עדיין מתרגמת **רק אותן**
  (‏`console.js:PROMPT_HE`: "תפריט", "כניסה"); כל `prompt` אחר הוא השורה
  שעל המסך ומוצג כמו שהוא, LTR. פעימה בתוך פעימה (שאלה שנשאלת בזמן
  שמסך אחר כבר ממתין) אינה כפולה: הפנימית מחליפה את החיצונית, והחיצונית
  חוזרת כשהפנימית נענתה (‏`attended.sh`, ‏#912). בלי זה `last_seen` קפא בזמן
  השאלה, הקונסולה הציגה "לא נראתה" והמוניטור נחסם (403) — בדיוק כשהמפעיל
  צריך לראות את השאלה (נמדד 16/09). השרת שומר את השאלה
  ב-`net_devices.prompt` (קצוצה ל-200 תווים) **ומנקה אותה בכל hello
  שאינו נושא את השדה** — כולל תפריט האתחול — כי COALESCE היה משאיר על
  המסך שאלה שכבר נענתה. ‏**#2202:** כשהשאלה החיצונית ביותר נגמרת, ‏`attended`
  שולח **hello אחד בלי השדות** (לא-מצטרף) — עד אז שום hello לא בא לפני הזרם,
  ו-`prompt` נשאר על שאלה שנענתה (חלוקת המקום, RAID). ‏`prompt` של חבר בגל
  הוא גם מה ש**מחזיק את השולח לפני מעבר** (סעיף 7, "שאלה פתוחה למפעיל
  עוצרת את השעון"). רק `waiting_for: "operator"` עם `prompt` מחרוזת
  לא-ריקה נשמר; כל צורה אחרת נזנחת כשדה לא ידוע (= ניקוי). **נחשף**
  כ-`prompt` (‏`null` = לא ממתינה) ב-`GET /api/console/machines`
  וב-`GET /api/console/monitor/machines`, ומוצג "ממתין למפעיל: <השאלה>"
  בעמודת הסטטוס ובכרטיס המוניטור.
- **`local_clone`** (‏#1367, הכרעת נדב 14/10) — `"copying"` כששיכפול מקומי (סעיף 34)
  **כותב** במכונה עכשיו (שלב `copying`/`shrinking`/`verifying`/`restoring`); נשלח
  ב-beat של `attended.sh`. רק `"copying"` נשמר (‏`net_devices.local_clone`), וכל hello
  בלי השדה מנקה — כמו `prompt`. **נחשף** כ-`local_copy` (בוליאני, ורק כשה-hello
  טרי — ‏`AWAKE_SECONDS`) ב-`GET /api/console/machines`, במכונות של `GET /room`
  וב-`round.missing`. ממנו הקונסולה יודעת להזהיר לפני "כבה אותו" / "אתחל".
- **`boot_orphans`** (‏#3673 A40, הכרעה 01/12) — `"<שניות>|<NUM>:<uuid8>:<שם>,..."`: רשומות `Boot####` מתות שהסריקה מצאה והמכונה שואלת עליהן **בלי לחכות**
  (עד 8; שם בתווים פשוטים, עד 24). **אינו `prompt`**: לא נשמר על המכונה ולא נועל גל. השרת פותח שאלה בערוץ (`BOOT-ORPHANS`), וה-hello בלי השדה סוגר אותה.
  ‏`server/brain/bootorphask.py` מאמת; צורה לא מוכרת = אין שאלה. ראו סעיף 5 ב"רשומות Boot יתומות".
- **`applied_timing`** (‏#2056, ‏#2059; מוקאפ 05) — מה שהסוכן **באמת מחיל** מזמני ההמתנה והכיבוי
  של השרת: `{"lost_wait_seconds": N, "idle_poweroff_seconds": N, "end_poweroff_seconds": N,
  "drawer_disk_wait_seconds": N, "drawer_net_wait_seconds": N}` (שניות; אותם שמות כמו בתשובה). הסוכן ממלא רק מה שהוא קרא ויישם — ערך שלא קיבל או שלא יישם
  **חסר** מהאובייקט (עיקרון 5). השרת שומר את הערכים התקינים (בטווח) לכל מכונה **רשומה**
  (`net_devices.applied_timing`, JSON): hello בלי השדה (סוכן ישן) משאיר את הרישום הקודם, hello
  עם השדה דורס אותו, ושדה פגום/מחוץ לטווח נזנח. ממנו נגזר `agent_timing_applied` ב-`GET
  /api/console/settings` ("הוחל ב-N מתוך M").
- **`applied_wait`** (‏#5103; אובייקט, **רשות**) — הקבועים שהסוכן מחזיק לכל אחת מתקרות ההמתנה של הכלל `K-WAIT` (אותם 16 שמות כמו ב-`wait_ceilings` שבתשובה): `{"<תקרה>": [own, applied, "b"|"o"], ...}`.
  ‏`own` — הקבוע של הסוכן עצמו (`WAITCEIL_OWN_*` ב-`timing.sh`: מה שהחזיק לפני שהמוח דיבר; הקוד הישן); ‏`applied` — מה שהוא מחיל עכשיו; ‏`b` = הערך הגיע מהמוח (תשובת ה-hello האחרונה), ‏`o` = הקבוע שלו
  (אין החלטה, או ערך מחוץ לטווח). כל מספר: שלם חיובי. **תקרה שהסביבה קבעה** (בדיקות) **חסרה** מהאובייקט, והשדה כולו חסר לפני התשובה הראשונה (עיקרון 5: מה שלא נאמר אינו "הוחל"). השרת
  (‏`server/brain/waitceil.py`, `note_applied`) משווה את הפסק ל-`own` של הסוכן וכותב `matched` לשורת `K-WAIT` האחרונה של המכונה: כל התקרות דווחו ושוות = 1, אחת שונה = 0, תקרה שלא דווחה או
  דווחה פגומה (ואף אחת לא שונה) = `NULL` (לא נמדד). `applied` ו-`b`/`o` נרשמים בראיה של השורה ואינם משפיעים על ההשוואה. אינו משנה דבר בערכים שהסוכן מחיל. סוכן ישן: השדה חסר, והשורה נשארת `NULL`.
- **`applied_direct`** (‏#5103; אובייקט, **רשות**) — **רק בזמן שמחשב הבנייה מפיץ ישירות** (`DIRECT_ON`, `directsend.sh`): `{"miss_limit": N, "poll_s": N}` — כמה שאלות hello שנכשלו ברצף
  הלולאות של ההפצה הישירה סופרות לפני שהמקור נכשל (`_dw_miss`, `_cr_miss`), ובכמה שניות בין שאלה לשאלה. השרת (‏`server/brain/ingest.py`, `silence_applied`) משווה אותם ל-`MISS_LIMIT` ו-`POLL_S` של
  הכלל `B3669c` וכותב `matched` לשורת `DIRECT_SILENCE` של **המשימה** שבתשובה: שני הערכים דווחו ושווים = 1, אחד שונה = 0, ערך חסר או לא שלם חיובי = `NULL`. הערך נשלח ב-hello הבא שמצליח, ולכן שרת ששותק אינו
  מחסיר אותו (הוא פשוט מגיע מאוחר). `EVICT_MARGIN_S` אינו מדווח ואינו בהשוואה.
- **`direct_finished`** (‏#1952) — **הוסר ב-#3173.** מחשב בנייה שהיה המקור של הפצה ישירה שלח בו,
  לפני כל מחיצה מהשנייה, את הכתובות שקיבלו את הקודמת עד סופה — מהלוג של ה-`udp-sender` שלו. השולח הזה
  הוסר: הסוכן אינו שולח את השדה (`sysinfo.sh`), והשרת אינו קורא אותו.
- **`held`** (‏#2031) — **אינו שדה של hello**: נגזר מדיווח ה-held (סעיף 4) ונחשף ב-`GET
  /api/console/machines` ובמכונות של `GET /room` כ-`{"at": "<iso>", "problems": [{"disk",
  "level": "r"|"o", "reason"}]}`, או `null`. ‏`null` = אין דיווח held טרי (‏`held.FRESH_SECONDS`,
  ‏60ש'; חותמת מהעתיד אינה טרייה) — לא ראיה שהמכונה דלוקה. hello **מצטרף** (המכונה חזרה
  לתור) וכיבוי שנמסר מנקים; hello דופק (‏`joining: false`) — לא. הקונסולה מציגה "דלוק —
  מחכה ללחיצה: יש דיסק עם בעיה", כל בעיה כ"דיסק N — הסיבה" (‏`disk` הוא שם ההתקן, מתורגם
  לפי `disks[].dev`), וכפתור "כבה" (‏`POST /machines/{mac}/poweroff`, סעיף 3, ליד `reboot`).
- **`ask`** + **`ask_answered`** (בבקשה) ו-**`ask_answer`** (בתשובה) — **הוסרו ב-#2044** (הכרעה 03/11).
  היו התשובה לשאלת ה-SMART של משכפל גם מהקונסולה (‏#989 ס׳ 2). אחרי #1732 (אדום אינו נשאל) ו-#2042
  (כתום נכתב בלי שאלה) לשאלה לא היה קורא, והשרשרת כולה יצאה: הסוכן אינו שולח `ask`/`ask_answered`,
  השרת אינו קורא אותם ואינו מחזיר `ask_answer`, ו-`GET /api/console/room` אינו נושא `ask`. **סוכן ישן** ששולח אותם — ה-hello מתקבל כרגיל והשדות נזנחים;
  ההחלטה המקומית שלו נשארת (‏"the server did not confirm the answer -- keeping the local choice"),
  וה-`prompt` שבאותו hello עדיין עוצר את השולח (סעיף 6, #2202).
- **פרטיות היעד (‏#1924, נדב 20/10)** — דיסק אינו מספר לשרת מה יש עליו.
  ‏`scheme` ו-`has_data` נשלחים **רק ממחשב בנייה** (`D_ROLE=build`): מסך הקליטה
  שלו מצייר "יש מערכת על הכונן" מ-`/api/v1/agent/state`, שמעביר את `disks` כפי
  שהם. מגירה, תחנה, ו-hello ראשון לפני שהתפקיד ידוע — בלעדיהם. השרת אינו קורא
  אותם בשום מקום אחר. ‏`hostname_current` (תמיד היה `null`, איש לא קרא) הוסר.
  מה שנשאר על כל דיסק: ‏`dev`, ‏`size_bytes`, ‏`model`, ‏`serial`, ‏`removable`,
  ‏`port`, ‏`pci`, ‏`smart` (+`smart_reason`, `smart_attrs`), ‏`link_*`, ‏`crc`,
  ‏`write_mark`, ‏`wwid` (‏#2528, סעיף 48). בשגיאת יעד (`error`, שמגיעה ליומן דרך progress/done ודוח
  השיכפול המקומי) אין GUID ואין שם מחיצה שנקראו מהדיסק — הערכים ביומן הסוכן.
- **`in_use`** (‏#2233, מוקאפ 12) — על **כל** דיסק ב-hello (`disk_use_json`, `diskinfo.sh`): ‏`true` = מחיצה
  מעוגנת, swap פעיל או holder (md/dm/LVM), ו-`in_use_why` אומר איפה ("/dev/sda1 מעוגן ב-/boot/efi");
  ‏`false` = שלושת המקורות נקראו ואף אחד לא מזכיר אותו; ‏`null` = **מקור לא נקרא** (+ `in_use_why` אומר איזה)
  — לא "פנוי" (עיקרון 5). אותה קריאה (`_tools_disk_in_use`) שערי הכתיבה וכלי המחיקה משתמשים בה. השדה חסר = סוכן
  שלא בדק. השרת שומר את `disks` כפי שהם; הקונסולה מציירת תג "בשימוש" / "שימוש לא נבדק" בלשונית "דיסקים".
- **`raid_member`** (‏#1808, **רק ממחשב בנייה**, כמו `scheme`) — הדיסק חבר במערך
  RAID: ה-`TYPE` (‏`isw_raid_member` = ‏Intel RST, ‏`ddf_raid_member`,
  ‏`linux_raid_member`); ‏`false` = נבדק ואינו; ‏`null` = **הבדיקה לא רצה**.
  ‏`raid_member_probe` (‏`agent/lib/restore/diskfit.sh`) קורא קודם את 16 הסקטורים
  האחרונים — שם העוגן של IMSM (בתחילת הסקטור הלפני-אחרון) ושל DDF — וזו
  הראיה החיובית שהדיסק נקרא: ‏`blkid` עונה rc 2 גם על "לא נפתח" (נמדד,
  ‏util-linux 2.41.5). אחר כך `blkid -p -u raid`. אותה בדיקה עוצרת קליטה
  (`capture_source_reason`) **ושחזור** (`disk_fits`, לפני כל כתיבה): "‏/dev/sda
  חבר במערך RAID של Intel — העבירו את ה-BIOS ל-AHCI". אנחנו לא מרכיבים את
  המערך ולא כותבים דרכו.
  **‏מגירה של משכפל — לא סירוב קשיח (הכרעת נדב 22/10).** בסבב חדר
  (‏`do_restore_drawers`), אחרי שער ה-SMART, ‏`drawer_raid_gate`
  (‏`agent/lib/restore/drawergate.sh`) שואל על כל מגירה שנמצא עליה `TYPE`: המגירה
  **כתומה** (מצב `asking`, ה-`error` אומר מה נמצא: "מידע RAID ישן על הדיסק
  (isw_raid_member)"), והשאלה בדיאלוג השאלות של הגואי (‏`ask_prompt` kind
  ‏`raid`, למטה). ‏`wipe` = אישור מפורש: ‏`targets/<dev>/raid_wipe` = ה-`TYPE`,
  ‏`disk_fits` מעביר את המגירה, ו-`raid_wipe` (לפני בדיקת הכתיבה) מאפס את
  ה-MiB הראשון והאחרון (‏md 1.1/1.2 בתחילה; ‏IMSM, ‏DDF, ‏md 0.90/1.0 בסוף) וקורא
  שוב — **רק `none` אחרי המחיקה** הוא דיסק נקי; אחרת, או אם ה-`TYPE` השתנה מאז
  האישור — המגירה נכשלת בשמה. ‏`skip`, בלי תשובה עד `WAIT_SMART_GUI_S`, גואי
  מת או סבב שנסגר — **לא נכתב** (‏`skipped` עם מה שנמצא). בדיקה שלא רצה (‏`?…`)
  אינה שאלה — ‏`disk_fits` מסרב לה כמו קודם. **בקליטה, ממקור שהוא חבר במערך,
  הסירוב נשאר כמו שהוא**, וגם במסלולים שאינם שואלים (שחזור לתחנה, שיכפול מקומי).
- **`removable`** — ‏`false` = **דיסק פנימי** בלבד (‏`disk_internal`,
  ‏sysinfo.sh): ‏`/sys/block/<d>/removable` הוא `0` **וגם** נתיב ה-`device`
  שלו נקרא ואינו על אפיק USB או MMC. ‏`removable` של sysfs הוא ביט של
  **מדיה**, לא של אפיק — מארז USB-SATA וכרטיס SD של sdhci מדווחים `0`,
  ועד #1807/#1832 הם נספרו כפנימיים (יעד שחזור, מגירה, מקור הפצה
  ישירה). ‏`true` = כל השאר, כולל נתיב שלא נקרא (עיקרון 5). כל הקוראים
  של השדה (‏guibridge, ‏guistate, הגואי, השרת) מתכוונים ל"פנימי".
- **`scheme`** (מחשב בנייה בלבד) — ‏`gpt` / `mbr` / `none` / **`unknown`**. ה-offset של כותרת
  ה-GPT נגזר מ-`logical_block_size` של הכונן ולא מקובע ל-512: על כונן
  **4Kn** הכותרת יושבת ב-LBA1 = בייט 4096, וקריאה ב-512 נופלת בתוך
  ה-MBR המגונן — שיש לו `55aa` כמו לכל דיסק GPT, ולכן כונן GPT תקין
  דווח `mbr` (#126). ‏**`unknown`** הוא "לא הצלחנו לקרוא את גודל הסקטור
  ולכן לא ידענו איפה לחפש" — או `dd` שנכשל בקריאת LBA1 או ה-MBR (#1904) —
  ולא "אין טבלת מחיצות": ‏`none` הוא טענה
  חיובית שהייתה מסמנת כונן מלא נתונים כריק, ולכן `unknown` נספר
  כ-`has_data: true` ונדחה בשער ה-GPT של הקליטה. אותו כלל כמו
  `secure_boot` ו-`port` — ערך שגוי גרוע מערך חסר. שים לב ש-`scheme`
  של **המניפסט** (סעיף 1) הוא שדה אחר, והוא תמיד `gpt`.
- **`secure_boot`** — ‏`true` / `false` / **`null`**. מכונת BIOS מדווחת
  `false` כי באמת אין לה Secure Boot. מכונת UEFI שלא ניתן לקרוא בה את
  משתנה ה-EFI מדווחת **`null`** — "לא הצלחנו לבדוק", לא "בדקנו והוא
  כבוי". קודם לכן שני המצבים קופלו ל-`false`, ומכונה שה-Secure Boot
  דלוק בה דיווחה "כבוי" חודשים, כי `efivarfs` הוא מודול שלא נארז
  ב-initramfs והמאונט נכשל בשקט (#84). אותו כלל כמו `port`: ערך שגוי
  גרוע מערך חסר. **השרת אינו שומר את השדה** — הוא לדיווח בלבד, ולכן
  `schema` נשאר 1 וסוכן ישן שממשיך לשלוח `false` תקף.
- **`port`** — מספר החריץ הפיזי שאליו הכונן מחובר, מספר שלם. נגזר
  מ-sysfs: הקישור `/sys/block/<dev>/device` עובר דרך `ataN`, ו-`N` הוא
  הערך. ‏`ata1` הוא החריץ הראשון בבקר. **במחשבי השיכפול זה מיפוי המגירות**:
  ‏`ata1` = מגירה 1 (העליונה), `ata2` = מגירה 2 (האמצעית), `ata3` = מגירה 3
  (התחתונה) — שלוש מגירות זו מעל זו, בסדר קבוע (#27). שם ההתקן (`sda`)
  הוא סדר הגילוי של הקרנל ואינו מעיד על החריץ; הטכנאי שולף חריץ.
  - כשאין `ataN` בנתיב יש נפילה אחורה ל-`hostN` — ה-scsi host הראשון של
    בקר ATA הוא `ata1`, ולכן `hostN` הוא חריץ `N+1` — **רק** כשהבקר עצמו
    הוא ATA (`ahci` / `ata_*` / `sata_*` / `pata_*` ב-`proc_name`).
  - **לא ניתן לגזור → `null`**, והדיווח יוצא כרגיל: `NVMe`, דיסק וירטואלי
    או בקר SCSI (VM) פשוט לא מדווחים חריץ. מספר שגוי גרוע ממספר חסר.
  - **סוכן ישן לא שולח את השדה כלל.** השרת שומר את מה שקיבל, והקונסולה
    נופלת חזרה לתצוגה לפי שם ההתקן — אין כאן שינוי שובר, `schema` נשאר 1.
- **`smart`** — בריאות ה-SMART של הכונן: **`ok` / `fail` / `unchecked`**
  (‏#652; ‏`warn` נשלח מסוכן ישן בלבד, ‏#872). ‏`fail` = **מה שעוצר BIOS על
  "SMART error, press F1"** (‏#1366, נדב 13/10): שורת הבריאות (‏`-H`) אמרה FAILED,
  או 198/197 מעל 0 בדיסק ATA. **כתום, לא אדום** — משוכפל (סעיף 13). ‏**`smart_reason`**
  (‏#1366) — למה `fail`: ‏`health_failed` / `uncorrectable` (198) / `pending_sectors`
  (197); ריק בכל verdict אחר. המסכים: "ה-BIOS יעצור ב-F1 — SMART: <הסיבה>".
  ‏**`smart_wear_pct`** (‏#2948, אופציונלי) — כמה הדיסק שחוק, מספר שלם 0-100, **רק** כש-`smart_reason` הוא `ssd_worn` והאחוז נמדד (`smart_wear_pct` ב-`smartjudge.sh`: חיים שנוצלו כמו שהם, חיים שנותרו כ-100 פחות הערך). **חסר = לא נמדד או סוכן ישן, לעולם לא 0.** השרת מעביר אותו ב-`room_drawers[].smart_wear_pct` (מספר או `null`). הסף נשאר 90%. המשפט שהמפעיל רואה (#2948, מוקאפ ב' פריט 6, נדב 01/12): ‏**"שחיקה N% — עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר."** — אותו משפט בקונסולה (לשונית הדיסקים של המחשב, מתחת לתג SMART, מ-`disks[].smart_wear_pct`), בחלון האזהרה של הגואי (שיכפול מקומי; `lc_disk` שדה 20) ובסוכן (`smart_reason_he ssd_worn N`); בלי אחוז נמדד — "הדיסק שחוק — 90% או יותר".
  ‏**`readonly`** (‏#1742, נדב 18/10) — `fail` כי **הדיסק במצב קריאה בלבד**: ‏`/sys/block/<d>/ro`
  = 1, או רשומה פתוחה ב-`disk_failures` שה-`cause` שלה `readonly` (סעיף 3). אותו אדום
  של SMART שנכשל — מותר כמקור, לא כיעד (‏#1732) — אבל המסכים אומרים "הדיסק במצב
  קריאה בלבד", בלי F1 ובלי SMART. ‏`ro` נקרא **בכל** hello (קובץ sysfs, לא `smartctl`),
  מחוץ למטמון: ‏`blockdev --setro` אחרי ה-probe של ההמתנה מגיע למסך לפני הסבב.
  ‏`ro` שלא נקרא (אין קובץ, ערך שאינו 0/1) הופך `ok` ל-**`unchecked`** עם
  `ro_unread` במטמון — "לא נבדק", לעולם לא "תקין" (עיקרון 5).
  מאפשר לקונסולה להציג "דיסק N: תקין · דיסק M: תקלה" **לפני** שהמפעיל
  משגר סבב. הערך **ממטמון בלבד**: ה-`smartctl`
  רץ רק בצד השחזור (לפני כתיבה) ובהמתנת מחשב השיכפול — לא בכל hello,
  אחרת כל אתחול של תחנה שעולה לדיסק מקומי היה משלם שנייה על probe
  מיותר. לכן תחנת כיתה מדווחת `unchecked` עד שהיא בצד השחזור.
  ‏**`unchecked` איננו כשל** (עיקרון 5): אין SMART / USB / RAID /
  ‏probe שנכשל לפתוח — הדיסק נכתב בלי שאלה. **השרת אינו נשען על השדה
  להחלטה** — הוא לתצוגה; ההכרעה על דיסק פגום נעשית בסוכן, ליד המכונה.
  סוכן ישן שאינו שולח אותו תקף, `schema` נשאר 1.
- **`smart_attrs`** (‏#1859, נדב 20/10: "כן לכולם") — **כל** מאפייני ה-SMART שהכונן מדווח, ממטמון
  ה-probe (‏`agent/lib/smart/smartattrs.sh`; לעולם לא probe ב-hello): ‏`{"ata": [[id, value, worst, thresh, raw], …],
  "nvme": {"critical_warning", "temperature", "available_spare", "available_spare_threshold",
  "percentage_used", "media_errors", "unsafe_shutdowns", "power_on_hours", "power_cycles",
  "error_log_entries"} | null}`. מזהים ומספרים בלבד — השמות בעברית בשרת (‏`server/disks/smart_names.py`, מהטבלה
  של נדב). ‏`thresh` "---" ו-RAW בלי מספר מוביל הם `null`, לא 0. ‏**`smart_attrs: null`** = ‏smartctl לא קרא את
  הדיסק (אין SMART, פתיחה נכשלה, לא נבדק) — לא רשימה ריקה (עיקרון 5). סוכן ישן אינו שולח; `schema` נשאר.
- **‏#1921 (נדב 20/10, סופי) — טבלאות הידע גוברות על הכתוב בסעיף הזה למעלה ולמטה:**
  - **שני קובצי נתונים** — ‏`agent/lib/data/smart-knowledge.tsv` (הדיסק עצמו: הצבע) ו-‏`agent/lib/data/hw-issues.tsv`
    (כבל, מגירה, בקר: הערה, **לעולם לא צבע הדיסק**). נארזים ב-initramfs (‏`/usr/lib/imagesrv/data/`, ‏`build_initramfs.sh`
    עוצר בלעדיהם), והשרת קורא את אותם קבצים מהריפו (‏`server/disks/smart_names.py`). מאפיין מזוהה לפי **(מזהה, השם ש-smartctl
    הדפיס)**; מזהה או שם שאינו באף טבלה = "לא מוכר" — לא תקין ולא צבע.
  - **הסוכן מריץ `smartctl -x -f old`** (‏`smart_probe`; ‏`-d sat` באותה צורה) — היומנים, devstat וה-WCTEMP.
  - **אדום (`fail`)** — רק כשהדיסק עצמו מדווח FAILED (‏SMART RETURN STATUS, ה-F1): ‏`health_failed`; וב-NVMe ‏ביט 3
    (קריאה בלבד) — ‏**`media_readonly`**; ביטים 4/5 ‏`health_failed`; **ביט דלוק שאינו בטבלה משאיר FAILED** (אדום).
    ‏FAILED שחושב מהמאפיינים (‏"Warning: This result is based on an Attribute check") **אינו** אדום: ‏`unchecked no_health`.
    **‏#2078:** ‏`smartctl` שהדפיס `overall-health … UNKNOWN!` (פקודת הסטטוס **וגם** הטבלה לא נקראו — "aborted command") =
    ‏**`fail health_unread`** — אדום, לעולם לא יעד, מותר כמקור (ה-BIOS עצר על דיסק כזה ב-F1). דיסק שלא נפתח / בלי SMART
    נשאר `unchecked` (נכתב).
  - **197/198 מעל 0 הם כתום** (`warn pending_sectors` / `warn uncorrectable`), לא אדום.
  - **מילות הכתום החדשות** (‏`SMART_WARN_REASONS`): ‏`hot_now` (טמפרטורה עכשיו מעל 60, ב-NVMe מעל ה-WCTEMP של הדיסק) ·
    ‏`bad_blocks` (‏183 ‏Runtime_Bad_Block ב-SSD) · ‏`unc_logged` (‏UNC ביומן) · ‏`media_errors` (‏NVMe) · ‏`program_fail` ·
    ‏`data_path` · ‏`selftest_failed` (הבדיקה העצמית האחרונה) · ‏`nvme_reliability` (ביט 2). מאפיין בודד בסף היצרן על
    דיסק PASSED = מידע. **‏`no_table`** (‏`unchecked`) = הטבלאות לא נקראו — לא נבדק.
  - **טבלת החומרה** — מילים: ~~‏`crc`~~ (‏#2846, נדב 11/11: מוני ה-CRC 199/218/210/devstat הם שורות `info` — מונה מוחלט הוא היסטוריה, לא הערה; רק **עלייה** בכתיבה, ‏`crc_delta`) · ‏`icrc_logged` (‏`ICRC` ביומן השגיאות של ATA, ‏`smartctl -x`; נדב 21/10 — הערה על המגירה ולא מידע; הסוכן בלבד, השרת אינו מקבל את היומן) · ‏`link_slow` (מתחת
    לתקרת הפורט **וגם** של הדיסק) · ‏`link_reset` · ‏`drawer_gone` (‏dmesg) · ‏`usb2` · ‏`ide` (המחשב). נשמרות ב-
    ‏`$RUN_DIR/smart/<dev>.hw`, מוצגות כהערה על המגירה (‏`cdisk=` שדה 13, ‏`lc_disk=` שדה 17), ובסעיף משלהן בדוח
    האבחון של ה-USB. ‏**#2848 (נדב 11/11):** ‏`link_reset` / ‏`drawer_gone` הן **בעיית SATA — אדום** (לא יעד, כן
    מקור) בקונסולה ובמשכפל; ‏`icrc_logged` / ‏`usb2` נשארות הערה בלי צבע. ב-hello נשלחות **רק** `link_reset`/`drawer_gone`, כ-
    ‏**`disks[].sata_issues`** (‏`hw_sata_json`): רשימה (‏`[]` = נקרא, אין), או ‏`null` = לא נקרא (אין עדיין `.hw`) — לעולם לא `[]`
    על "לא בדקנו". (‏`link_slow` בוטל ב-#3591: מהירות הקישור אינה מילה ואינה צבע.) השרת מעביר אותן ב-`drawer_list[].sata_issues`
    (רק המילים המוכרות; לא רשימה = ‏`null`), והגואי מקבל את הכרעת השרת ב-`room_drawer_rule=` ואת המילים ב-`cdisk=` שדה 17
    (‏`native-gui/README.md`).
  - ‏**`link_max_gbps`** הוא מעתה **הנמוך** מבין תקרת הפורט ותקרת הדיסק (‏"SATA Version is: …, 3.0 Gb/s") כשהשתיים נקראו.
- **`smart: "warn"`** חזר (‏#1859) — **כתום** (שואל ליד המכונה; בלי תשובה כותב) על דיסק ש-`smart_classify`
  קרא לו `ok`, ו-`smart_reason` אחת ממילות `SMART_WARN_REASONS` (‏`agent/lib/smart/smart.sh`):
  ‏`reported_uncorrectable` (187>0) · `reallocated` (5>0) · `realloc_event` (196>0) · `spin_retry` (10>0) ·
  ‏`ssd_worn` (הערך המנורמל של 177/173/231/233 ≤ 10, או NVMe Percentage Used ≥ 90) · `spare_exhausted` (170
  בסף או מתחתיו, או NVMe Available Spare ≤ הסף שלו). **האדום לא השתנה** (FAILED, ‏197/198, קריאה בלבד).
  המילים שהשרת **לומד** (‏`smart_learned` בסעיף 3) — `critical_rose`, ‏`downshift_rose`, ‏`timeout_rose`, ‏`hot` —
  אינן נשלחות ב-hello: הסוכן הופך אותן לשאלה בשער (‏`smart_preflight`).
- **`write_mark`** (‏#1798, נדב 19/10) — **"כתיבה לא הושלמה"**, כפי שהוא כתוב **על הדיסק
  עצמו**: ‏`incomplete` / `clean` / `unchecked`. הסימן (‏`agent/lib/restore/writemark.sh`): כל מחיצה
  בטבלה שהסוכן כותב נקראת `imagesrv-incomplete` — **באותה קריאת sgdisk** שכותבת את הטבלה
  (‏`apply_gpt`, ו-`expand_last` כשהוא בונה אותה מחדש) — והשמות המקוריים חוזרים רק אחרי שהאימג'
  כולו על הדיסק **ואחרי ההרחבה** (‏`finish_grow` — בסבב, בשחזור ובשיכפול מקומי; בדיקת הטבלה של
  השיכפול המקומי רצה לפניה ומוצאת את הסימן), כל שם נקרא בחזרה ב-`sgdisk -i`, ורק אז היעד
  `done`. השמות המקוריים: בשיכפול מקומי — של המקור (‏`sgdisk -i`, למשל "Basic data partition");
  באימג' מהספרייה — ריקים, כי המניפסט אינו נושא שמות ו-`apply_gpt` מעולם לא כתב אותם. כך
  דיסק שהכתיבה אליו נקטעה (‏`reboot -f`, נפילת חשמל — ‏`/run` נמחק, וניקוי #1388 אינו רץ) נושא
  את הסימן גם אחרי אתחול. ‏**כתום, "כתיבה לא הושלמה — לא שמיש"**: **אסור כמקור** (שיכפול מקומי,
  קליטה, הפצה ישירה — הסוכן מסרב בשם), **מותר כיעד**. ‏`unchecked` = ‏`sgdisk -p` לא קרא את
  הטבלה, או סכימה שלא נקראה — "לא נבדק", לעולם לא "תקין" (עיקרון 5). דיסק `none` הוא
  `clean` בלי לשאול את sgdisk. ‏**MBR** (‏#2017) נושא את הסימן בחתימת הדיסק (4 בייטים ב-offset 440,
  ‏`49535349` בזמן הכתיבה), ונקרא ב-`dd`. נקרא בכל hello (‏`sgdisk -p`, קריאה
  בלבד). סוכן ישן אינו שולח את השדה — השרת שומר `null`, לא "תקין"; `schema` נשאר 1.
- **`link_gbps`** / **`link_max_gbps`** / **`crc`** (‏#432) — קישור ה-SATA של
  הכונן והמונה שמפריד כבל ממתח, **לפני** שסבב מתחיל (05/09: כל מגירה שנכשלה
  התחברה ב-1.5/3.0 Gbps, והראיה ישבה ב-dmesg). ‏`agent/lib/hw/disklink.sh`:
  - **`link_gbps`** — `1.5` / `3.0` / `6.0` מ-`/sys/class/ata_link/link<N>/sata_spd`,
    כש-`N` הוא ה-`ataN` שבנתיב ה-`device` של הדיסק (אותו נתיב כמו `port`).
  - **`link_max_gbps`** — התקרה של **הפורט**: ‏CAP.ISS (סיביות 23:20) של בקר
    ה-AHCI מ-`/sys/class/scsi_host/host<M>/ahci_host_caps` (1/2/3 = 1.5/3.0/6.0),
    ומגבלת הקושחה `hw_sata_spd_limit` כשהיא נקראת ונמוכה ממנו. ‏libata מציג
    `<unknown>` ב-`hw_sata_spd_limit` כשהקושחה לא כתבה SControl.SPD ("SControl 300"),
    ולכן הבקר הוא המקור הראשי.
  - **`crc`** — מאפיין 199 (‏`UDMA_CRC_Error_Count`) **ממטמון SMART** (כמו
    `smart`; לעולם לא probe ב-hello), ורק כש-smartctl באמת קרא את הדיסק
    (‏reason `ok`/`health_failed`/`no_health` — אותו כלל כמו `crc_delta`, סעיף 4).
  - **כל אחד מהם `null` = לא נקרא** (עיקרון 5): קישור למטה / `<unknown>` /
    קובץ חסר / דיסק שאינו מאחורי libata (‏NVMe, ‏SCSI של VM, ‏USB). ‏`null`
    **אינו** 6.0 ואינו 0; המטמון שומר 0 ל-CRC שלא נקרא, וה-hello שולח `null`.
  - ‏`ioerr_cnt` (‏`/sys/block/*/device/ioerr_cnt`) **אינו** נשלח: נמדד 06/09
    `0x4` זהה בששת הכוננים, כולל כונן שלא כתב בייט — עד שנקבע מה הוא סופר
    הוא מספר קבוע שנראה כמו מדידה (#432).
  - **השרת אינו מכריע מהם** — הם לתצוגה ולאזהרה כתומה לפני "התחל" (`GET /room`,
    ‏`precheck`); סוכן ישן שאינו שולח אותם = "לא ידוע". ‏`schema` נשאר 2.
  - **מהירות הקישור היא מידע, לא צבע ולא חסימה** (#3591, נדב 17/11) — **לא 1.5, לא 3.0 ולא 6.0.** ‏3.0 מתוך 6.0 הוא יציאה
    ישנה של המחשב (‏Q77: רק שתי יציאות הן 6.0), לא כבל גרוע. ‏`link_state` הוא `ok` (שני המספרים נקראו) או `unknown` — **אין `slow`**;
    אין `link_slow` ב-hello ובמילות החומרה; אין "קישור SATA איטי" ולא "לבדוק כבל" על מהירות. הקישור מוצג ("קישור 3.0 מתוך 6.0
    Gb/s") ונרשם על ידי המוח כ"סיבה לאיטיות" רק כשהוא צוואר הבקבוק מול קיבולת הרשת שנמדדה (#3591 חלק ב'). ראיה לכבל נשארה:
    `sata_issues` (איפוס קישור / ניתוק מגירה) ו-CRC שעולה **בזמן כתיבה**.
- **`firmware`** / **`secure_boot`** — ‏`uefi`|`bios` ו-`true`|`false` כפי
  שהסוכן קרא מ-`/sys/firmware/efi` ומהמשתנה `SecureBoot-…` (‏#500). **נשמרים**
  ב-`net_devices` (‏`firmware`, ‏`secure_boot` 0/1) וחוזרים מ-`/api/console/machines`
  ו-`/api/console/net`; ‏NULL = לא דווח (סוכן ישן / ערך לא בצורה המדויקת),
  ו"לא דווח" אינו "כבוי". זו העובדה שחסרה ל-#61: PXE עם SB כבוי אינו מוכיח דבר.
- **`disk_probe`** — ‏`drives` / `no_disks` / `no_ports` / **`unchecked`** /
  `no_driver` (‏#402, ‏#2334). כש-`disks` ריק, המספר `0` לבדו אומר שני דברים שהפעולה עליהם
  **הפוכה**, ו-`disk_probe` הוא ההבחנה: ‏`no_disks` = יש פורטי SATA
  מופעלים אבל לא חובר כונן (**חברו כונן**); `no_ports` = בקר ה-SATA
  מדווח `0/M ports implemented` — אף פורט אינו מופעל בקושחה
  (**געו בביוס — כבל לא יעזור**). מחשב שיכפול הוא חסר-ראש (#17),
  והמפעיל רואה רק את המספר הזה; מכונה עם בקר מנוטרל דיווחה `מגירות=0`
  כמו מכונה שפשוט מחכה לכונן (#402). הראיה נקראת מ-`dmesg` — היחיד
  שמכיר את מסכת הפורטים — ורק כשאין דיסקים (הנתיב החם של תחנה רגילה
  אינו נוגע בו). ‏**`unchecked` איננו `no_disks`** (עיקרון 5): אין שורת
  `ahci` ב-`dmesg` = "לא הצלחנו לספור", לא "אפס פורטים". ‏**`no_driver`**
  (‏#2334) = אין דיסקים, ובעץ ה-PCI (‏`/sys/bus/pci/devices/*`) יש התקן
  במחלקה `0x01*` בלי קישור `driver` — בקר אחסון שאף מנהל התקן לא נקשר
  אליו (כרטיס SATA שלא נארז, ‏RAID של יצרן): **מנהל התקן או BIOS, לא
  כבל**. הוא **גובר על** `no_ports`/`no_disks`/`unchecked` — על בקר שאיננו
  רואים דרכו אי-אפשר לומר "אין פורטים" או "לא חובר כונן". נקרא מ-sysfs
  בלבד ורק כשאין דיסקים; עץ PCI שלא נקרא **אינו** `no_driver` (עיקרון 5),
  והתשובה נופלת להבחנת ה-`dmesg`. השדה **לדיווח**;
  ‏`drives` (יש כונן) הוא הזרימה הרגילה. סוכן ישן שאינו שולח אותו תקף,
  `schema` נשאר 1.
  **מה השרת עושה איתו:** נשמר ב-`net_devices.disk_probe` (‏`db.net_seen`,
  אותו מסלול כמו `disks_json`): רק חמשת הערכים נשמרים, כל צורה אחרת —
  וגם היעדר השדה — משאירה את הערך הקודם (`COALESCE`); ‏`NULL` = סוכן ישן
  שמעולם לא שלח. נחשף כ-`disk_probe` (מחרוזת או `null`) בשלושת המסכים
  שמציגים מגירות: `GET /api/console/net` (לכל התקן),
  `GET /api/console/machines` (לצד `disks`) ו-`GET /api/console/room`
  (לכל מכונה, לצד `drawers`). הקונסולה מציגה על `disks: []` שלושה
  טקסטים שונים — "לא חוברו דיסקים" / "אין פורטי SATA בקושחה" /
  "לא נבדק" — ועל `null` את הטקסט הישן ("דיווח 0 דיסקים"), לא ניחוש.
  ‏`no_driver` אין לו עדיין טקסט משלו (מחרוזת מסך חדשה דורשת מוקאפ ואישור,
  ‏#2213), ולכן הקונסולה מציגה עליו את הטקסט הניטרלי "דיווח 0 דיסקים" —
  לא "לא חוברו דיסקים".
- **`sata_lpm`** (‏#1827, אופציונלי) — מדיניות חיסכון החשמל של קישורי SATA
  במחשב שיכפול. אחרי תשובת hello שאמרה `role: cloner`, ‏`agent/lib/core/satalpm.sh`
  כותב `max_performance` לכל `/sys/class/scsi_host/host*/link_power_management_policy`
  **פעם אחת לכל אתחול**, וקורא בחזרה — הקריאה היא הראיה, לא קוד היציאה של הכתיבה
  (עיקרון 5). שלושה ערכים: ‏`max_performance` = כל host עם הכפתור קרא אותו בחזרה;
  ‏`none` = אין אף host עם הכפתור; אחרת רשימת ה-hosts שלא, ‏`host<N>=<ערך>`
  מופרדים ברווח (‏`unreadable` = לא נקרא). **היעדר השדה** = לא נקבע (תפקיד אחר,
  ה-hello הראשון לפני שהתפקיד ידוע) — לא טענת הצלחה. תחנה ושרת אינם נוגעים במדיניות.
  מגירה שנעלמה באמצע כתיבה (‏`drawer_watch`, ‏verdict.sh) שה-**host שלה** (ata → ה-scsi host
  שלידו ב-sysfs) קרא מדיניות שחוסכת חשמל (`med*`/`min*`) — המשפט שלה מקבל רמז בעברית
  ("חיסכון בחשמל פעיל בחריץ הזה -- ייתכן שהכונן נרדם", #3107), בלי שם host ובלי שם מדיניות.
  ‏`keep_firmware_settings` ו-`unreadable` אינם חשד (לא ידוע), host אחר אינו נוגע למגירה,
  וסימן שליפה על ה-ata שלה (‏`DevExch`, או `link down` בלי `link up` אחריו) מבטל את הרמז:
  שליפה גוברת על נרדם. המשפט עדיין מתחיל ב-"הכונן נעלם מהמערכת", והשרת מסווג אותו
  `removed` כמקודם.
  **השרת אינו קורא את השדה היום** — הוא ביומן הסוכן וב-hello.

### מה השרת שומר מ-`disks` (‏#417)

כל `hello` — **גם בלי משימה וגם בלי סבב פתוח** — כותב את `disks` ל-
`net_devices.disks_json` (`server/agent/hello.py`, דרך `db.net_seen`), ודורס
את הדיווח הקודם לאותו MAC. זה חלק מהרישום הרגיל של `net_seen`
(סעיף 10), לא טבלה נפרדת.

- **`disks` הוא רשימה תקנית → נשמר כפי שהוא**, כולל רשימה ריקה: `[]`
  נשמר כ-`"[]"` ולא כ-`NULL`.
- **`disks` חסר או פגום (לא רשימה) → לא נכתב דבר.** ‏`net_seen` מקבל
  `disks_json=None`, וה-`UPDATE` שומר את הערך ה**קודם**
  (`COALESCE(excluded.disks_json, disks_json)`) — כדי שדיווח פגום לא
  ימחק דיווח תקין קודם, ולא יירשם בשקט כ"אפס כוננים".
- **שלושה מצבים שונים, ואסור לקפל אותם (עיקרון 5):** מעולם לא דיווחה
  (אין שורה, או `disks_json IS NULL`) ≠ דיווחה בפועל אפס כוננים
  (`disks_json = "[]"`) ≠ יש לה כוננים. שני הראשונים נראים זהים
  ב-UI-ישן שבדק רק "יש ערך" — וזה בדיוק מה שהוסתר עד #417.

**נחשף בקונסולה** ב-`GET /api/console/machines` (משתמש מחובר), כשדה
נוסף לכל מכונה:

```json
{
  "mac": "b4:2e:99:07:1a:c4", "suffix": "05", "group_id": "grp_LAB1",
  "disks": [{"dev": "sda", "size_bytes": 256060514304, "model": "…"}],
  "drawer_slots": ["sata:1", "sata:2", "sata:3"],
  "drawer_slots_custom": false,
  "optical": [{"dev":"sr0","model":"HL-DT-ST DVDRAM","port":3}],
  "disks_reported_at": "2026-09-14T08:09:45+00:00"
}
```

- **`disks`** — `null` (מעולם לא דיווחה, או שהדיווח האחרון פגום) /
  `[]` (דיווחה אפס כוננים — ממצא, לא "אין נתון") / רשימת הדיסקים
  כפי שדווחו ב-hello האחרון. מסך המכונה בקונסולה (`openMachineDetail`
  ב-`console.js`) מציג את שלושת המצבים בנפרד, ולא רק לצורך אבחון —
  זה המסך שחיפשו ב-16:25 ב-05/09 ולא מצאו (#417).
- **`drawer_slots`** — המיפוי האפקטיבי ממספר מגירה (האינדקס, 1-based)
  לחיבור: `sata:<ataN>`, `nvme:<PCI>`, `scsi:<PCI של ה-HBA>:<ערוץ>:<יעד>` (‏#3561), או `nvme#<n>` שעוד לא נראה (‏#2001).
  עדיפות: מיפוי המכונה ← מיפוי הדגם (‏#2001, "מיפוי חיבורים" להלן) ←
  `sata:1` עד `sata:<drawer_count>`. ‏**`drawer_slots_custom`** אומר אם הרשימה
  נשמרה במפורש (`true`) או נגזרה מהברירה (`false`).
- **`optical`** — הדיווח התקין האחרון מה-hello: רשימה (גם `[]`) או `null`
  כשהסוכן לא דיווח/דיווח צורה פגומה. העמודה הגולמית `optical_json` אינה נחשפת.
- **`disks_reported_at`** — `net_devices.last_seen`: מתי המכונה נגעה
  בשרת לאחרונה (לאו דווקא הרגע שבו הדיסקים עצמם השתנו — `net_seen`
  חוסך כתיבה חוזרת שלא הוסיפה מידע, סעיף 10). `null` כשהמכונה מעולם
  לא נגעה בשרת.
- גם `GET /api/v1/agent/state?mac=…` (מסך מחשב הבנייה, `server/rounds/station.py`)
  קורא מאותה עמודה — אך שם `disks` תמיד רשימה (`[]` גם ל"מעולם לא
  דיווחה"), כי המסך ההוא מציג "מה מותקן עכשיו" ולא מאבחן דיווח חסר.
  ‏#1081: התשובה נושאת גם `classrooms` (bool, קבוע בקוד; v1 = `false`).
  חסר = כבוי. ומאותו מקור `tools` (bool; v1 = `false`, v1.1 מדליק) —
  כפתור "כלים" בגואי הקטן (סעיף 23).
  ‏#2974: ל-`task` של קליטה רצה יש גם `estimate` — `{pct, eta_s, phase, partition_seq, partitions_total, partitions}` מ-`capture_detail.estimate` (‏#4645: ‏`partitions` = הטבלה שהקונסולה מציגה, ‏`[{index, role, fs, size_bytes, used_bytes, state, done_bytes}]`, כפי שהסוכן דיווח; `done_bytes` ביחידות של `used_bytes`, לא דחוסות) (אותה הערכה כמו בקונסולה; `pct: null` כל עוד אין בייט שנקרא; `null` כשאין טבלה או שהקליטה לא רצה). הסוכן מעביר אותו לגואי כרשומות `pct`/`pct_est=1`/`cap_eta_s`/`cap_map=1`/`cap_seq`/`cap_parts` (`guistate.sh`), וחסר = השרת לא אמד — הגואי חוזר ל-`pct` מהבלוקים. ‏**#3667 (G3):** גם ל-`task` של `direct_send` רץ יש `estimate`, אבל רק `{eta_s}` (‏`capture_detail.direct_estimate`: הקצב הממוצע מ-`started_at` על אחוז הבלוקים של `source_progress`; `null` עד `DIRECT_ETA_MIN_S` (10) שניות או בלי ספירת בלוקים) — הגואי של מחשב הבנייה מציג אותו בשלב שאין בו עוד מגירה של משכפל, ואינו מחשב זמן בעצמו.
  ‏#1252: וגם `server_name` (מחרוזת — ההגדרה `server_name`, אחרת שם המארח;
  אותו מקור כמו `/me.server_name`, ‏#936) ו-`server_version` (תג ה-git של
  השרת, אותו מקור כמו `/me.version`, ‏#915; ‏`null` = לא נקרא). לכותרת
  הגואי הנייטיב: ‏`guistate.sh` כותב `server_name=`/`server_version=`
  לקובץ המצב, ו-`server_addr=` מ-`imagesrv.server`; ערך ריק מצויר "לא ידוע",
  לא מספר. הכותרת הציגה עד אז מחרוזות מוקאפ מקודדות.
  ‏#1447: וגם `tz` — אותו שדה ואותו מקור כמו בתשובת ה-hello (סעיף 3).
  ‏#1257: ‏`agent_version` — גרסת ה-initrd שהמכונה דיווחה ב-hello האחרון
  (‏`null` לפני דיווח). ‏`server_version` — גרסת ה-git של השרת שרץ (‏`null`
  כשלא נקראה), נקראת **פעם אחת לתהליך**, כולל כישלון. רק restart מרענן
  אותה; ה-polling של המסך (כל 2 שניות) לעולם אינו מריץ git.

**עריכת MAC** (‏#977 §5) — `PUT /api/console/machines/<mac>` עם `{"mac": "<חדש>"}`
(admin), **לבד**: שילוב עם `name`/`group_id`/`drawer_count` → ‏`400` (בלי
חצי-עריכה). כרטיס רשת שהוחלף: השורה עוברת לכתובת החדשה — שם, קבוצה,
חריצים והערה נשארים — ו-known-macs נכתב מחדש מיד (‏#141). **ההיסטוריה
נשארת על הכתובת הישנה** (‏`net_devices`, מלאי, בדיקת מכונה, יומן): היא של
הכרטיס הישן, והחדש עוד לא נראה. MAC לא תקין → ‏`400`; המכונה לא רשומה →
‏`404`; הכתובת רשומה למכונה אחרת → ‏`409`; למכונה משימה `pending`/`running`,
או חברות ב-session ‏`open`/`running` (כולל גל של חדר המשכפלים) → ‏`409` —
שניהם כתובים ל-MAC, והסוכן שעובד היה מאבד את העבודה. התשובה
`{"ok": true, "mac": "<קנוני>", "network": …}` (‏`network` כמו למטה; ‏`null`
כשה-MAC זהה לקיים — אין שינוי). יומן `machine_mac_edit` (‏`<ישן> -> <חדש>`).

**מהירות כרטיס רשת ידנית** (הכרעת נדב 15/10) — `PUT /api/console/machines/<mac>`
עם `{"nic_speed_mbps": 1000 | 2500 | 10000 | null}` (admin; ‏deploy → ‏`403`).
‏`null` = אוטומטי (המפתח `nicspeed:<mac>` נמחק מטבלת `settings`); כל ערך אחר
(כולל `"1000"` כמחרוזת ו-`true`) → ‏`400` **לפני** כל כתיבה. יומן
`machine_nic_speed` (‏`<mac> <N>Mb/s` או `<mac> auto`). ‏`GET /api/console/machines`
מחזיר לכל מכונה `nic_speed`: ‏`{"speed_mbps", "source", "why"}` — ‏`source`:
‏`manual` (הוגדר ידנית, גובר) · ‏`reported` (‏`probe.nic[].speed_mbps` של כרטיס
ההפצה: הכרטיס היחיד שדווח, ואם יש כמה — היחיד עם `ip_conflict` שאינו `null`,
כי הסוכן בודק התנגשות רק על הכרטיס שלו) · ‏`assumed` (‏`speed_mbps: 1000`,
**הנחה** — ‏`why`: ‏`no_probe` · ‏`no_nic` · ‏`ambiguous` · ‏`unknown`
(‏`null`/‏`-1`)). הקונסולה מציגה "כרטיס רשת: 1Gb/s (מדווח)" / "(הוגדר ידנית)" /
"לא ידוע — הונח 1Gb/s". ⚠️ המפתח הוא לפי MAC: עריכת MAC (למעלה) אינה מעבירה
אותו — המכונה חוזרת לאוטומטי.
‏**`nic_link_mbps`** (‏#2847, שדה של `GET /api/console/machines`) — מהירות הקישור **שנמדדה**
בלבד, ב-Mb/s: אותו כלל בחירת כרטיס כמו `reported` (`nic_speed.reported`), אבל **בלי** הגדרה
ידנית ובלי הנחה — כדי שהגדרה ידנית 1000 לא תסתיר קישור 100 שנמדד. ‏`null` = לא נמדד / כמה כרטיסים
ואין דרך לדעת איזה (‏`null`, `-1`, אפס, בלי probe) — **לא** 1000. הקונסולה מציגה אותו בכרטיס המכונה
(משכפל/בנייה) ובמסך המכונה, ובצבע כתום כשהוא מתחת ל-1000 ("קישור 100Mb/s — כבל או פורט בסוויץ'");
ב"התחל סבב" מוצגת שורת אזהרה למכונות מסומנות מתחת ל-1000, עם זמן משוער =
`total_compressed_bytes` של האימג' / קצב המכונה האיטית. הכרטיס אינו מדווח מהי המהירות המרבית שלו,
ולכן הסף הוא 1Gb/s ולא "פחות ממה שהכרטיס תומך".

**מיפוי מגירות לחיבורים** (‏#1485) — `PUT /api/console/machines/<mac>` עם
`{"drawer_slots":["sata:5","nvme:0000:03:00.0"]}` (admin בלבד). הרשימה
חייבת להכיל 1–8 מפתחות ייחודיים: `sata:<port>` עם port ‏1–32 ללא אפס מוביל,
או `nvme:<PCI>` קטן בצורה `dddd:dd:dd.f`, או (‏#3561, הכרעת נדב 01/12: "NVMe ו-SAS/SCSI הם מגירה, בדיוק כמו SATA")
`scsi:<PCI של ה-HBA>:<ערוץ>:<יעד>` — למשל `scsi:0000:03:00.0:0:5`: כתובת ה-PCI של הבקר, ואחריה `channel:target` מתוך
`target<H>:<C>:<T>` בנתיב ה-sysfs של הדיסק; מספר ה-host אינו בחיבור, כי הוא סדר הגילוי של הקרנל. מסודר אחרון
(אחרי NVMe). רשימה קובעת גם
`drawer_count=len(drawer_slots)`; אם נשלח גם `drawer_count` אחר — ‏400 לפני
כל כתיבה. שינוי `drawer_count` לבדו אסור כשכבר יש מיפוי מותאם — יש לשלוח גם
את הרשימה, כדי שמיפוי לא ייעלם בשקט. ‏`drawer_slots:null` מחזיר למוסכמה
"מגירה k = ‏sata:k" ושומר את `drawer_count` הקיים (או את זה שנשלח לצדו).
יומן `machine_drawer_slots`: ‏`<mac> <keys>` או `<mac> default`.

**שמות לחיבורי כוננים** (‏#704, נדב 11/10: "שיראה לי לאיזה חריצים מחוברים
כוננים ... ואז אני אתן שם לכל התקן") — `PUT /api/console/machines/<mac>/slot-names`
עם `{"slot": "<slot>", "name": "<שם>" | null}` (admin; ‏deploy → ‏`403`).

- **`slot` הוא החיבור, לא הדיסק.** כונן עם `port` (סעיף 2, ‏`ataN`) →
  ‏`sata:<port>` (‏1–32): דיסק שהוחלף באותה מגירה **שומר את השם**, ודיסק
  שעבר למגירה אחרת מקבל את שם המגירה ההיא. כונן **בלי** `port` (‏NVMe, ‏USB,
  בקר SCSI) → ‏`serial:<serial>` (‏ASCII מודפס בלי רווח ובלי `|`, עד 80):
  שמות החיבורים הוותיקים עדיין משתמשים ב-`serial:<serial>` ל-NVMe; כתובת
  ה-PCI החדשה משמשת את `drawer_slots`, ולא משנה את פורמט `slot_names`.
  לכן כאן השם צמוד **לכונן**, והקונסולה אומרת זאת ליד השדה. בלי `port`
  ובלי `serial` — אין מפתח ואין שם (‏`dev` מתחלף בין אתחולים). לכל כונן
  מפתח **אחד**: כונן עם `port` אינו נקרא לפי הסידורי שלו
  (‏`server/disks/slot_names.py:key_for`).
- **`name`** — נחתך מרווחים, ‏1–24 תווים, אותיות וספרות (כל שפה), רווח
  ו-`- . # ( ) /` בלבד; ריק, ארוך, או תו אחר (מירכאות, `< > & ; \ |`, תווי
  בקרה) → ‏`400`. ‏**`null` מוחק** — חזרה ל"דיסק N". ‏`slot` לא תקין, שדה
  נוסף או גוף שאינו `{slot, name}` → ‏`400`; מכונה לא רשומה → ‏`404`.
- התשובה `{"ok": true, "slot": "<slot>", "name": "<שם>" | null}`; יומן
  ‏`machine_slot_name` (‏`<mac> <slot> name="<שם>"` / ‏`<mac> <slot> cleared`).
- נשמר בטבלת `machine_slot_names` (‏`mac`, ‏`slot`, ‏`name`, ‏`set_at`,
  ‏`set_by`; ‏`CREATE TABLE IF NOT EXISTS` — התקנה קיימת מקבלת טבלה ריקה).
  ‏FK עם `ON UPDATE/DELETE CASCADE`: עריכת MAC מעבירה את השמות, הסרת המכונה
  מוחקת אותם.
- **נחשף** כ-`slot_names` (‏`{}` כשאין) לכל מכונה ב-`GET /api/console/machines`
  וב-`GET /api/console/room`, ב-`drawer_list[].slot_name` של `/room`, בתשובת
  ה-hello (סעיף 3) וב-`slot_name` של אירועי הדיסקים בסבב
  (‏`disk_events.for_session`). שורות היומן `disk_failure`, ‏`disk_decision`
  ו-`drivers_staged`/`drivers_failed` של מגירה מקבלות בסופן ` name="<שם>"`
  כשיש לחריץ שם; בלי שם — השורה כמו קודם.
- **תווית בלבד.** הבחירה, ‏`target_slots`, ‏`selected` והמספור נשארים לפי
  `port` (הכרעת נדב 09/09: ‏SATA 0 → דיסק 1). בלי שם כל המסכים מציגים
  "דיסק N" כמו קודם. הקונסולה: כרטיס "חריצים וכוננים" במגירת מחשב השיכפול
  (כל כונן שדווח — SATA לפי port, ‏NVMe/USB לפי סוג החיבור — וחריצי SATA
  ריקים עד `drawer_count`: **הסוכן מדווח רק כוננים מחוברים**, ו"ריק" נגזר
  מהמספר שהוגדר), והשם בתגיות הגריד.

**מיפוי חיבורים — חלון אחד, למחשב או לדגם** (‏#2001, נדב 22/10) —
`PUT /api/console/machines/<mac>/slot-map` עם
`{"scope": "machine" | "model", "slots": ["sata:1", "nvme:0000:02:00.0", "nvme#2"] | null, "names": {"<key>": "<שם>"}, "replace_machine_maps": true}`
(admin; ‏deploy → ‏`403`). זו השמירה של חלון "מיפוי חיבורים" בקונסולה, והיא
מחליפה בממשק את עריכת `drawer_slots` ואת חלון השם של #704 (שני ה-endpoints
נשארים).

- **`slots`** — החיבורים **הפעילים**, 1–8, אותם מפתחות כמו `drawer_slots` ועוד
  **`nvme#<n>`** (‏1–8): "NVMe n" שנוסף ידנית בלי כתובת PCI (הכרעה 4). השרת
  שומר אותם **בסדר החיבורים** (‏SATA לפי הפורט, NVMe לפי כתובת, ואחריהם
  `nvme#n`) — אין גרירה, והסדר קובע את "דיסק N" (הכרעה 1). ‏`null` = "החזר
  לברירת המחדל" **באותו היקף** (‏`names` ריק או חסר).
- **`names`** — רק לחיבורים ב-`slots`; כל שם לפי כללי `slot-names` (‏1–24 תווים).
  שתי שורות שהתווית שלהן זהה — שם מול שם, או שם מול "דיסק N" של שורה בלי שם —
  ‏→ ‏`400` "שתי שורות עם אותו שם", **לפני כל כתיבה**.
- **`scope: "model"`** — הדגם הוא `inventory.dmi.product_name` מה-hello האחרון
  של המכונה. **כשאין `product_name` שימושי** — ריק, או ערך גנרי של יצרן הלוח ("To Be
  Filled By O.E.M.", "Default string", "System Product Name" ועוד; ‏HP i5-4590, ‏22/10) —
  הדגם הוא `"<sys_vendor> (board <board_name>)"`, ורק כששני השדות שימושיים (מספר לוח לבדו
  חוזר אצל יצרנים שונים). זה לא שדה חדש: ‏`sys_vendor` ו-`board_name` כבר ב-`dmi`
  (סעיף ה-hello). ‏`product_family` וה-PCI subsystem **אינם נאספים**, ולכן אינם מקור.
  אין מקור שימושי → אין דגם: ‏`409` "המחשב לא דיווח דגם" ושמירה למחשב הזה בלבד. ערך גנרי
  אינו מפתח גם אם הוא ב-`product_name` (היה מאחד מכונות שונות לדגם אחד), ומיפוי שנשמר
  תחתיו בעבר אינו חל על אף מכונה. נשמר בטבלת `model_slot_maps` (‏`model`, ‏`slots_json`,
  ‏`names_json`, ‏`set_at`, ‏`set_by`; סכמה 4). השמירה **מחליפה** את המיפוי
  האישי (‏`drawer_slots` + השמות) של **כל** מחשב רשום מאותו דגם, וקובעת לו
  `drawer_count=len(slots)` — החלון אומר "חל על N מחשבים". **שום דבר לא נמחק
  בשקט** (נדב 22/10): כשלמחשב אחד או יותר מהדגם יש מיפוי משלו והגוף אינו נושא
  `"replace_machine_maps": true` → ‏`409` ‏`{"code": "machine_maps", "message_he":
  "ל-N מחשבים מהדגם יש מיפוי משלהם — הוא יוחלף", "machines": [<mac>…]}`, ושום דבר
  לא נכתב; הקונסולה שואלת (sheet, "החלף ושמור" / "חזרה למיפוי") ושולחת שוב עם
  הדגל. ערך שאינו בוליאני → ‏`400`. מכונה בלי דגם → ‏`409` ("המחשב לא דיווח דגם").
- **`scope: "machine"`** — `drawer_slots` + `drawer_count` של המכונה, והשמות
  שלה **מוחלפים** (גם שמות `serial:` ישנים).
- **העדיפות: מכונה ← דגם ← ברירת מחדל.** למכונה בלי `drawer_slots` משלה חל
  מיפוי הדגם: `drawer_slots` האפקטיבי ב-`GET /machines`, ב-`GET /room`, בבדיקת
  `target_slots` ובתשובת ה-hello; `slot_names` הם שמות הדגם ומעליהם שמות
  המכונה. בלי שניהם — "מגירה k = ‏sata:k" כמו קודם.
- **`nvme#n` נשלם ב-hello**: כשמכונה (שהמיפוי שלה, או של הדגם שלה, מכיל
  `nvme#n`) מדווחת NVMe n-י לפי סדר כתובות ה-PCI, השרת מחליף אותו
  ב-`nvme:<PCI>` (גם את מפתח השם) לפני התשובה. עד אז הוא נשלח כמו שהוא,
  והסוכן זורק מפתח שאינו מכיר בלי לשנות את מספרי השאר (שדה המגירה מפורש).
- **שם ל-NVMe לפי חיבור**: `nvme:<PCI>` נבדק לפני `serial:<serial>` הישן.
- התשובה: `{"ok": true, "scope", "model": "<דגם>" | null, "machines": [<mac>…]}`.
  יומן `machine_slot_map`: ‏`<mac>` או `model=<דגם> machines=<N>`, ואחריו
  `sata:1="<שם>",sata:2,…` או `default`.
- **`GET /api/console/machines`** מחזיר לכל מכונה גם **`slot_model`** (הדגם, או
  `null`), **`slot_map_source`** (‏`machine` / ‏`model` / ‏`default` — מה חל עליה)
  ו-**`model_slot_map`** (‏`{"slots", "names"}` של הדגם שלה, או `null` — גם כשהמיפוי
  שלה גובר, כדי שהחלון יראה את שניהם).
- **ברירת המחדל** (אין מיפוי שמור, נדב 22/10): ‏SATA 0 = דיסק 1, ‏SATA 1 = דיסק 2,
  וכן הלאה — ‏`sata:k` (‏`port` = ‏`ataK` מ-sysfs, סעיף 2; ‏`ata1` = ‏SATA 0) הוא
  דיסק k, בלי הזזה באחד. **החלון, בלי מיפוי שמור** (הכרעה 3), מציע: חיבור שיש
  בו דיסק עכשיו — פעיל, ריק — כבוי, עם אותו מספור (‏SATA n = "דיסק n+1", גם
  כשיש חיבור ריק באמצע; NVMe אחרי ה-SATA הגבוה בטבלה). מרגע שהמפעיל משנה משהו,
  ובמיפוי שנשמר, שורה בלי שם היא "דיסק N" לפי הסדר (הכרעה 1). ה-`drawer_slots`
  האפקטיבי עד השמירה נשאר המוסכמה. שורות החלון: SATA 0 עד הפורט הגבוה ביותר שנראה (כונן, CD/DVD,
  מיפוי), NVMe שדווח או במיפוי — **ה-hello אינו מדווח כמה פורטי SATA יש**,
  ולכן חיבור מעבר לזה נוסף ב"+ הוסף חיבור".

**שם מחשב שיכפול ובנייה לפי מספר** (‏#3123, נדב 14/11: "נתתי למחשב שם 1, הוא יוסיף לו אוטומטית משכפל-1,
ובבנייה זה יהיה בנייה-1") — בקבוצה שתפקידה `cloner` או `build`, `name` שכולו ספרות הוא **מספר** (1-99,
עם אפסים מובילים מותרים), והשרת קובע את השם לפי התפקיד: `POST /api/console/machines`
(`name`), `PUT /machines/<mac>` (`name`) ושורה בהדבקה (`<mac> <מספר>`, `POST /machines/import`):

| תפקיד | מספר שהוקלד | `machines.suffix` (טכני, נכתב) | מוצג למפעיל |
|---|---|---|---|
| `cloner` | `3` | `cloner-3` | `משכפל-3` |
| `build` | `3` | `build-3` | `בנייה-3` |
| `classroom` | `5` | `05` (כמו קודם: 01-99 או INS) | `05` |

- **שני שמות בכוונה.** ה-`suffix` הוא ה-hostname, ולכן באנגלית (‏`hostname_rule`, #1997; פלט GRUB ASCII),
  והוא מה שהסוכן מקבל ב-hello כ-`name` ומה ש-`confirm_name` משווה אליו. שם התצוגה נגזר ממנו בקריאה
  (`server/core/machine_names.py`) ואינו נשמר — שינוי תפקיד משנה את הקידומת ולא את המספר, ואין עותק שיכול לסטות.
- **מספר כפול נדחה** (‏`400`, "המספר 3 כבר תפוס — משכפל-3 רשום למחשב `<mac>`") בכל מסלולי הרישום והעריכה.
  הבדיקה לפי ה-`suffix` בכל הטבלה: קבוצות משכפלים נוספות חולקות סדרת מספרים אחת. משכפל ובנייה רשאים לשאת
  את אותו מספר (`cloner-1`, ‏`build-1`). מספר מחוץ ל-1-99 נדחה עם הכלל, ולא נקרא כשם חופשי.
- **שינוי תפקיד** (‏`PUT /machines/<mac>` עם `group_id` בלבד, בלי `name`, מקבוצה בתפקיד אחד לאחר):
  `cloner-3` ← `build-3`; אם `build-3` תפוס — `400` והמכונה לא זזה.
- **מכונות קיימות** (שם בצורה אחרת, כמו `shich-1`) נשארות כמו שהן ומוצגות כמו היום; **אין מיגרציה**. אפשר להחליף
  שם ישן במספר בעריכה. שם חופשי באנגלית (`hostname_rule`) עדיין מתקבל ב-API.
- **שדות חדשים** ב-`GET /api/console/machines`: ‏**`number`** (‏`int` או `null` לשם ישן/כיתה — מה שהמוח קורא,
  #3064) ו-**`display_name`** (‏`"משכפל-3"`, או ה-`suffix` כמו שהוא). במכונות של `GET /room` — אותם שני שדות,
  ו-`name` נשאר ה-`suffix` הטכני. ב-`round.missing[]` נוסף `display_name`, ו-`text_he` נוקב בו.
  היומן (`journal_he`) מתרגם MAC ל-`display_name · קבוצה`.
- **טקסט למפעיל = שם התצוגה; מזהה = יציב** (‏#3241). משפט הסירוב "דיסק 2 במחשב משכפל-2 הוא 256GB, ..." ו-`disk_floor().name`
  (שמוצג בקונסולה, ולכן זהה בשני הצדדים) מציגים `display_name`; המזהה הוא `mac`. היוזם של סבב ממשכפל (`opened_by`, יומן
  `room_open_cloner`) הוא `משכפל-3` ("נפתח על ידי משכפל-3"), ושם ישן נשאר "מחשב שיכפול <שם>". `confirm_name`, `name` ב-`GET /room`
  וה-`name` שב-hello נשארים ה-`suffix` הטכני.

**"השאר דלוקים"** (‏#3123, #3064 G13) — `POST /api/console/room/keep-on` (**admin**, קונסולה בלבד, כמו
`/room/poweroff`) עם `{"keep": [3, "משכפל-5", "cloner-6", "<mac>"]}`: המפעיל בוחר **לפי מספר או לפי שם**
אילו משכפלים נשארים דלוקים, והשרת מבקש כיבוי מכל השאר — **דרך הסוכן**, באותו ערוץ של `/room/poweroff`
(בקשה ב-`power_requests`, ‏`power_action: "poweroff"` ב-hello הבא, `arm_wol` ואז כיבוי, פקיעה אחרי 120 ש').
- **מכונה באמצע סבב אינה נכבית:** חברה בגל `open`/`running` שלא הגיעה למצב סופי (`reports.FINAL`), או
  `local_copy` (שיכפול מקומי כותב). גל שנסגר אינו חוסם — זה בדיוק המקרה: אחרי הגל הראשון נשארו מעט דיסקים.
- **בקשה שלא הובנה אינה "כבה את כולם":** רשימה ריקה, שאינה רשימה, או איבר שאינו משכפל רשום (או מתאים ליותר
  ממכונה אחת) → `400` בשלמותה, ושום בקשת כיבוי לא נרשמת. כיבוי כל החדר הוא `/room/poweroff`, בהקלדה משלו.
- **תשובה:** `{"kept": [{mac, name}], "off": [{mac, name}], "busy": [{mac, name, reason}], "requested": N, "ttl_s": 120}`
  (`reason`: `in_round` / `local_copy`; `name` = שם התצוגה).
- **יומן:** `room_keep_on_off` לכל מכונה שהתבקשה להיכבות (`<mac> — <מאיפה>; נשארים דלוקים: <שמות>`, ‏`machine=<mac>`),
  `room_keep_on_busy` לכל מכונה שדולגה (‏"לא נכבה, באמצע סבב"), ו-`room_keep_on` אחד לסיכום.
- **בפתיחת סבב** — `POST /api/console/room` מקבל גם **`keep_on`** (אותה רשימה; admin בלבד — משתמש הפצה מקבל
  `403` לפני שהסבב נפתח). הרשימה נבדקת **לפני** שהסבב נפתח (איבר לא מוכר = `400`, בלי סבב ובלי כיבוי), והכיבוי
  אחרי. המשכפלים של הסבב עצמו (`target_slots`) נשארים דלוקים גם אם לא נבחרו. התשובה נושאת `keep_on` באותה צורה.

**כתיבה לטבלת המכונות** — `POST /api/console/machines`,
`DELETE /api/console/machines/<mac>` ו-`POST /api/console/machines/import`
— מחזירה גם שדה **`network`** (#857): האם `/etc/imagesrv/known-macs`
נכתב מחדש ו-dnsmasq נטען מחדש (#141) אחרי שהשורה נשמרה.

```json
{ "mac": "b4:2e:99:07:1a:c4", "network": { "applied": false, "error": "dnsmasq לא הגיב ל-reload" } }
```

- **`null`** — לא הופעל: אין hooks (בדיקות, הרצה בלי dnsmasq), או ייבוא
  שלא שמר אף שורה.
- **`{"applied": true, "error": null}`** — הרשת עודכנה.
- **`{"applied": false, "error": "<סיבה>"}`** — **המכונה נשמרה ב-DB,
  הרשת לא.** הסטטוס נשאר 200 כי מה שהמפעיל ביקש — השורה — כן קרה, ואין
  גלגול אחורה. אבל עד #857 זה היה 200 **נקי** עם רישום ביומן בלבד:
  מכונה חדשה לא קיבלה GRUB (fail-closed של #141 פועל "נגדנו"), מכונה
  שנמחקה המשיכה לקבל, והמפעיל ראה הצלחה. הקונסולה (`dhcpNotice` ב-
  `console.js`, גם ללשונית המכונות ב-`machines.js`) מציגה: "המכונה
  נשמרה, אבל ה-DHCP לא עודכן — לא תקבל GRUB עד תיקון".

---

## 3. תשובת השרת

מה שהסוכן מקבל בחזרה — קובע מה יקרה.

```json
{
  "schema": 1,
  "known": true,
  "role": "classroom",
  "group": { "id": "grp_LAB1", "label": "כיתה LAB1 חומרה", "suffix": "05" },
  "task": null,
  "session": {
    "id": "ses_a91f",
    "state": "open",
    "image_id": "img_7f3a91",
    "prefix": "LAB1",
    "expected_clients": 30,
    "joined": 11,
    "starts_in_seconds": 134,
    "expand_partition": "auto"
  },
  "allowed_images": ["img_7f3a91", "img_2c8e04"],
  "ui": { "language": "he", "require_login": false },
  "disk_failures": [
    { "serial": "S3TWNE0JB04745", "port": 1, "cause": "cable", "at": "2026-09-16T04:03:11+00:00" }
  ],
  "shrink_open": [
    { "id": 5, "serial": "S3TWNE0JB04745", "mac": "b4:2e:99:07:1a:c4", "port": 1, "dev": "sda",
      "idx": 3, "start_sector": 1085440, "size_sectors": 998244352,
      "type_guid": "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7", "unique_guid": "4C7B1E00-0000-4000-8000-000000000003",
      "attrs": "0000000000000000", "name": "Basic data partition", "ntfs_bytes": 511101108224,
      "image_name": "win11-office", "opened_at": "2026-09-16T20:00:00+00:00" }
  ],
  "slot_names": { "sata:1": "דיסק 1", "sata:2": "דיסק 2" },
  "drawer_slots": ["sata:1", "sata:2", "sata:3"],
  "min_free_gb": 20,
  "lost_wait_seconds": 180,
  "idle_poweroff_seconds": 300,
  "end_poweroff_seconds": 20,
  "drawer_disk_wait_seconds": 120,
  "drawer_net_wait_seconds": 120,
  "tz": "IST-2IDT,M3.4.4/26,M10.5.0",
  "now": 1760600000
}
```

### כללים

- **Linux GPT types** (#2586): capture maps `0FC63DAF-8483-4772-8E79-3D69D8477DE4` (8300) and `4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709` (8304, Linux root x86-64) to `role: "linux"`, in both the agent and `server/vm/vmdisk.py`. Filesystem type alone never grants this role: 8302 (/home) stays `data`, and 0700 (Basic Data) without Windows evidence stays `data`. `system: true` still requires `_linux_system` to find `etc/os-release` or `etc/fstab` read-only, including one level down for btrfs. A Linux partition without that evidence has no system mark; without `/etc`, hostname returns `no_etc` and identity reset skips it. Existing captured manifests are not reclassified or rewritten; recapture is required to obtain the corrected role and derived fields.
- **`role`** — `build` / `cloner` / `classroom` / `unknown`. נגזר מהחברות בקבוצה, לא משדה ידני.
- **`name`** — השם הרשום של המכונה; `null` למכונה שאינה רשומה. משכפל משתמש
  בו לכותרת הגואי מהעותק האחרון של תשובת hello.
- **`server_name` / `server_version`** — זהות השרת ותג ה-git שלו, מאותם
  מקורות של `/me` ושל `/api/v1/agent/state`; גרסה שלא נקראה היא `null`.
  המשכפל כותב אותם לקובץ מצב הגואי; חסר/`null` מוצג "לא ידוע".
- **`tz`** (‏#1447) — אזור הזמן של השרת כ**מחרוזת POSIX TZ** (למשל
  ‏`"IST-2IDT,M3.4.4/26,M10.5.0"` ל-`Asia/Jerusalem`), כי ב-initramfs אין
  ‏zoneinfo ואין `/etc/localtime`, ובלעדיה glibc מציג UTC (נמדד על ברזל
  16/10: שעון הגואי של המשכפל פיגר 3 שעות). השם נקרא מההגדרה `timezone`
  בטבלת `settings`, ובלעדיה `Asia/Jerusalem`; המחרוזת נקראת משורת הסיום
  של קובץ ה-TZif ‏(`/usr/share/zoneinfo/<שם>`, ‏`server/system/timezone.py`) — לא
  טבלה בקוד. שם שאינו תקין, קובץ שלא נקרא, או שורת סיום חסרה/חשודה →
  ‏`null` ולא ניחוש (עיקרון 5). מופיע בכל תשובת hello (גם ל-MAC לא רשום)
  וב-`GET /api/v1/agent/state`. הסוכן מעביר אותו כמות שהוא כרשומה `tz=`
  (‏`gui_header_state`), והגואי מציב אותו ב-`TZ` ומריץ `tzset()`; ‏`null` או
  שדה חסר (שרת ישן) → השעון מוצג ב-UTC **עם המילה `UTC` לידו**. ‏`schema`
  נשאר 1. זה **אזור הזמן** בלבד; את השעה עצמה מכוון `now` (להלן).
- **`now`** (‏#1447, ‏int) — שעון השרת ב-epoch שניות, נקרא **אחרון**, רגע לפני
  שהתשובה נשלחת (‏`server/agent/api.py`). רק ב-`POST /api/v1/agent/hello` — **לא**
  בתשובה שמגיעה לתפריט ה-GRUB. לסוכן אין NTP, וה-RTC של מכונה ישנה זוחל או
  שהסוללה שלו מתה (משכפל 2 רץ 13 דקות קדימה על ברזל 16/10; משכפל 1 — סוללה
  מתה). ‏`hello_post` (‏`agent/lib/core/hello.sh`) מכוון את שעון המערכת ב-`date -s
  @<now>` כשהפער גדול מ-`CLOCK_SLACK_S` (‏2 ש'), רושם ביומן הסוכן את הפער שתוקן,
  ורק אחר כך מחתים את `hello.state`. ה-RTC **לעולם אינו נכתב** (במחשב בנייה עם
  ווינדוס הוא שומר שעה מקומית). שדה חסר (שרת ישן) — השעון לא נבדק; ערך שאינו
  מספר שלם חיובי, או `date -s` שנכשל — נרשם ביומן, והשעון נשאר כשהיה. ה-hello
  עצמו אינו נכשל בגללם.
- **`drawer_count`** — מספר מגירות ה-SATA שהוגדר בקונסולה למכונת **שיכפול**.
  ברישום משכפל בלי ערך מפורש, השרת משתמש במספר הפורטים הייחודיים בדיווח
  `disks` של ה-hello האחרון (או במספר הדיסקים כשאין `port`); אם אין דיווח
  שימושי נשארת ברירת המחדל 3. ערך מפורש של המפעיל תמיד גובר.
  מופיע רק בתשובת hello של משכפל ורק כשהערך מוגדר; שדה חסר אינו מספר משוער.
- **`drawer_slots`** (‏#1485) — מיפוי המגירות האפקטיבי, לפי הסדר, כמפתחות
  חיבור `sata:<ataN>` / `nvme:<PCI>` (‏#2001: מכונה ← דגם ← ברירת מחדל; `nvme#n`
  שהושלם ב-hello הזה כבר מגיע ככתובת). מוחזר למכונות בתפקיד `cloner` או
  `build`; מכונת `classroom` אינה מקבלת את השדה. הסוכן שומר תשובה תקינה
  ב-`$RUN_DIR/drawer_slots`: שורת `ok` ואחריה `<drawer>|<key>`; תשובה בלי
  המערך או JSON שלא נקרא משאירים את הקובץ הקודם, ומפתח פגום נזרק.
  ‏**כל מסך על המכונה ממספר לפיו** (‏#1495, ‏`slotnames.sh: disk_drawer`): לכל
  דיסק "<drawer>|<חיבור>" — ‏`0` = החיבור אינו במיפוי, והמסך אומר
  "SATA n (לא ממופה)", לעולם לא מספר מנוחש; החיבור כתוב כמו בקונסולה
  (‏`SATA <ataN-1>`, ‏`NVMe <PCI בלי 0000:>`). בלי הקובץ (שרת ישן, עוד אין
  תשובה) — המוסכמה המוצהרת "דיסק k = ‏sata:k", כמו הקונסולה. ‏`port` נשאר
  הזהות על החוט (‏`target_ports`, ‏SMART). הרשומות: שדות חדשים ב-`drawer=`,
  ‏`cdisk=`, ‏`lc_disk=`, ‏`room_drawer=`, והרשומות `cdrawer_slot=`, ‏`coptical=`,
  ‏`disk_slot=`, ‏`room_slot=` — ‏`native-gui/README.md`.
- **`cused=<dev>|<size>|<used>`** (‏#2030, נדב 22/10: "במקום דיסק N — שם החיבור, גודל, וכמה תפוס") — רשומה
  לכל דיסק של מחשב השיכפול שגודלו נקרא (‏`agent/lib/hw/diskused.sh`, נכתבת ב-`cloner_gui_state` אחרי
  הרשומות של הסבב והמלאי, גם בסבב וגם בהמתנה — לפני כן ב-`drawer=` לא היה גודל, והמסך כתב "sda" במקומו).
  ‏`<size>` בבייטים מ-sysfs. ‏`<used>` = כמה תפוס עכשיו על הדיסק — **`-1` = לא נמדד, לעולם לא `0`** (עיקרון 5;
  דיסק בלי מחיצות וטבלה שאומרת "אין" הוא `0` שנמדד). הכלל של `lcinv.sh`: swap הוא 0, מערכת קבצים ש-partclone
  אינו מכיר נספרת כמחיצה שלמה, והשאר מה ש-`df` אומר אחרי עיגון לקריאה בלבד. המדידה היא **פעם אחת לדיסק,
  ברקע, כשאין סבב פתוח** (מטמון ב-`$GUI_DIR/used/<dev>`, מפתח = הגודל); לולאת המצב רק קוראת. אף עיגון לא
  נעשה כשיש `targets/<dev>`; מדידה שהסבב הגיע באמצע — נזרקת; דיסק שהסבב כתב עליו (`writing`/`verifying`/
  `done`/`failed`/`cancelled`) מסומן ישן ונקרא `-1` עד המדידה הבאה בהמתנה. ‏`waiting`/`skipped`/`asking`
  שומרים את המספר — לא נכתב עליהם. הגואי: ‏"תפוס עכשיו: X" לפני כתיבה (מה שיימחק), ‏"נכתב: X" אחריה
  (‏`drawer=` שדה 4, **לא** `cused`), ‏"נכתב עד כה: X" באמצעה, ו"לא נמדד" כש-`used` הוא `-1` או כשאין רשומה.
  שם הכרטיס הוא החיבור (`conn` של הרשומה, ובלעדיו `cdrawer_slot=`, ובלעדיו "SATA port-1"), או שם המגירה
  שהמפעיל נתן (‏#704); דיסק מחוץ למיפוי — "<חיבור> (לא ממופה)". ‏**שם התקן (`sda`) אינו על הכרטיס.**
  בשיכפול המקומי וב-USB ה"תפוס" הוא שדה 10 של `lc_disk=` שכבר קיים.
- **`wait_ceilings`** (‏#3658, A16/A20/A14, אפיק #3653, נדב 18/11: "המוח הוא ב-v1", **לכל מכונה רשומה**) — `{"stream_start_s": 600, "stream_start_later_s": 900, "drawer_drain_s": 300, "helper_s": 30, "shrink_gui_s": 1800, "smart_gui_s": 1800, "writecheck_s": 30, "readback_s": 7200, "smartctl_s": 30, "nvme_s": 30, "discard_s": 180, "http_stall_s": 120, "drawer_plug_settle_s": 15, "drawer_out_gone_s": 5, "line_word_s": 60, "line_ask_s": 60, "direct_silent_s": 60, "recv_quiet_grace_s": 420, "recv_ask_s": 540, "recv_server_silent_s": 120}`:
  תקרות ההמתנה של הסוכן, בשניות — כמה זמן בלי התקדמות (או משך מוחלט, כשצוין) לפני ש"פג הזמן" מכשיל, בשמו. פסק של כלל המוח `K-WAIT` (`server/brain/waitceil.py`, בצל, נרשם ב-`brain_decisions` פעם אחת למכונה ושוב כשהתקרות
  או שתי הגדרות המגירה או שתי הגדרות הכיבוי משתנות; #3664: הכיבוי בבטלה והספירה לכיבוי בסוף משימה, `gui_idle_poweroff_seconds` ו-`gui_end_poweroff_seconds`, נרשמים בראיה כ-`input:` -- הם מדיניות של המפעיל, ולא עברו למוח). **שני זמני המגירה (`drawer_net_wait_seconds`, `drawer_disk_wait_seconds`) הם הגדרות של המשתמש בשדות משלהם ואינם כאן.** הסוכן מחיל כל שדה ש-(א) הוא **מספר** שלם
  (לא מחרוזת) ו-(ב) בטווח שלו (`WAITCEIL_TABLE` ב-`agent/lib/core/timing.sh`, תאום של `CEILINGS` בשרת; טסט משווה), דרך `wait_ceilings_take` מ-`timing_take`. **שדה חסר (שרת ישן, הכלל נפל), ערך מחוץ לטווח או מסוג אחר
  = הקבוע שהסוכן טען (`waits.sh`, `discard.sh`, `common.sh`)**, וכשההחלטה נעלמת הסוכן חוזר אליו. משתנה שהסביבה קבעה גובר. הערכים לא השתנו. `schema` נשאר 1. #3656 PR 2: שלוש התקרות של המקלט (`recv_quiet_grace_s` מעבר לתקרת תחילת הזרם לפני `kill -9`; `recv_ask_s` ו-`recv_server_silent_s` לסגירת מעבר) **נגזרות** מ-`drawer_net_wait_seconds` של המשתמש בדיוק כנוסחה שישבה ב-`chunkrecv.sh`; שדה חסר = הנוסחה הישנה בסוכן (לא ערך קבוע בטבלת הסוכן).
- **`idle_ceilings`** (‏#3672, A15, אפיק #3653, נדב 18/11: "לא נוגעים בדיסק עסוק; סבב בבדיקה לא נקטע", **למשכפל בלבד**) — `{"busy_wait_s": 300, "upload_s": 60, "kill_wait_s": 10}`: תקרות
  הזמן של **בדיקת הכתיבה במסך ההמתנה** (`agent/lib/restore/idlecheck.sh`, ראו `write_check`), פסק של כלל המוח `K-IDLE` (`server/brain/idleceil.py`, בצל, נרשם ב-`brain_decisions`
  פעם אחת למכונה ושוב כשהערכים משתנים). ‏**`busy_wait_s`** — כמה ממתינים סבב או משימה לבדיקה שרצה כרגע על הדיסק שלהם לפני שהדיסק נדחה בשמו ("לא נגענו בו"); ‏**`upload_s`** —
  `curl --max-time` של שליחת העותק לשרת ושל קריאתו חזרה; ‏**`kill_wait_s`** — כמה ממתינים אחרי `kill -9` ש-dd שעוד כותב על הדיסק ייעלם מ-`/proc`. הן קובעות **כמה מחכים לפני שמוותרים
  בשם**, לא **מתי נוגעים בדיסק**: דיסק עסוק לא נכתב, וסבב בבדיקה לא נקטע. הסוכן קורא אותן מהתשובה האחרונה (`idle_ceilings_refresh`): ‏מספר שלם בין 1 ל-3600 בלבד; **שדה חסר
  (שרת ישן, הכלל נפל), ערך שאינו מספר שלם בטווח, או תשובה שלא נקראה = הערכים שהסוכן טען (300 / 60 / 10)**. הערכים לא השתנו. `schema` נשאר 1.
- **`lc_snap`** (‏#3672, L2, אפיק #3653, נדב 18/11, **למשכפל ולמחשב בנייה**) — `{"fit_mb": 1024, "reserve_mb": 1024}`: מגבלות הזיכרון של **כיווץ המקור בשיכפול המקומי** (`agent/lib/localclone/lcsnap.sh`), פסק של כלל המוח `K-SNAP` (`server/brain/snapceil.py`, בצל, נרשם ב-`brain_decisions` פעם אחת למכונה ושוב כשהערכים משתנים). ‏**`reserve_mb`** — כמה מ-`MemAvailable` נשמר להעתקה עצמה (חוצצי `fanout` ו-`partclone`); ‏**`fit_mb`** — כמה קרוב למאגר עוצר הכיווץ החלקי. הסוכן קורא אותם מהתשובה האחרונה (`lc_snap_refresh`): מספר שלם בין 1 ל-65536 בלבד; **שדה חסר (שרת ישן, הכלל נפל), ערך שאינו מספר שלם בטווח, או תשובה שלא נקראה = הערכים שהסוכן טען (1024 / 1024)**. הערכים לא השתנו, ומסך הסירוב לא השתנה. `schema` נשאר 1.
- **`write_decisions`** (‏#3268, B62, נדב 18/11: "זה המוח צריך להכריע אם פיגר פעם קודמת ואם הבדיקה הראתה שהוא מפגר עכשיו") — `[{"serial", "verdict", "state", "mbps", "first_mbps", "reason"}]`, **למשכפל בלבד, ורק כשהוא דיווח `write_check`** (סעיף 2). **ההחלטה היחידה על דיסק איטי לפני הסבב**, ו**המסך מציג אותה כמו שהיא**: הסוכן אינו מחבר היסטוריה בעצמו. המוח (`server/brain/slowdisk.py`) קורא שני נתונים יחד: מה שהדיסק עשה בגל חתיכות קודם שפיגר בו (`server/disks/slow_memory.py`, מעל `chunk_rate.sustained`, #3295: ה-MB/s ומתי נרשם הגל) ומה שהבדיקה המתמשכת אומרת **עכשיו** (`write_check`). הפסקים: `RED` = אחד משניים. **(א)** ה-`state` של הבדיקה עכשיו הוא `slow` (עם היסטוריה או בלעדיה; ההיסטוריה מצורפת ל-`reason`: "איטי — 59 MB/s, מתחת לסף 74 MB/s; וגם בגל הקודם פיגר (55MB/s, 17/11)"). **(ב)** (נדב 18/11, אחרי #3718: בדיקה של 30 ש' אינה עוברת את המטמון של ה-APS, והבדיקה נשארת קצרה) **הבדיקה עכשיו עברה, אבל בגל שהדיסק פיגר בו הוא כתב בקצב מתמשך מתחת לסף**: `slow_memory.Memory.mbps` (‏`chunk_rate.sustained`, ה-MB/s שהדיסק הפך עמידים בגל שפיגר בו, ‏`wave_rates.stream.chunk.behind`) קטן ממש מ-`floor_mbps` של אותה מגירה -- כמו הבדיקה, שאיטית רק **מתחת** לסף. הסיבה היא ההיסטוריה: "בגל הקודם כתב 43MB/s לאורך כל הגל (17/11), מתחת לסף 74 MB/s — הבדיקה הקצרה לא מספיק ארוכה כדי לראות את זה", וה-`state` שבהחלטה נשאר `ok` (הראיה שעליה הוחלט); `INFO` = פיגר בגל קודם **והבדיקה עכשיו תקינה, והקצב המתמשך שלו מעל הסף** (פיגור חד-פעמי; או שאין סף ידוע) ("פיגר בגל הקודם (55MB/s, 17/11); הבדיקה עכשיו תקינה"); `NONE` = אין היסטוריה והבדיקה תקינה; `UNDECIDED` = ההיסטוריה לא נקראה, או שהלמידה האוטומטית כבויה (`learned_rate_enabled`) ולכן לא ידוע אם פיגר ("לא ידוע" אינו "אין", עיקרון 5). **רק `RED` ו-`INFO` נשלחים** (`NONE` ו-`UNDECIDED` נרשמים ואינם משנים את המסך). כל ארבעת הפסקים נרשמים ב-`brain_decisions` (כלל `B62`, פעולה `SLOW_DISK`, ישות `disk` לפי הסידורי) עם שתי הראיות (`now_*`, `history_*`), שורה אחת לכל ראיה שונה. **`state`, `mbps` ו-`first_mbps` הם הראיה שעליה הוחלט** (הד של `write_check`): הסוכן מציג את ההחלטה רק כשהתוצאה המקומית של אותה מגירה זהה להן, אחרת (נבדקה שוב, או ש"איטי" השתנה כי מגירה אחרת סיימה) -- הבדיקה המקומית. **אדום במסך:** `RED` בלבד (גם כשהבדיקה המקומית אומרת `ok`: הסוכן מצייר אז `slow` עם הסיבה של השרת); `INFO` מוצג באפור (`history`, שדה 18 של `cdisk`) ובלי צבע. **אין החלטה = הבדיקה המקומית, כמו לפני הכלל** (שרת שקט, שדה חסר, סוכן שלא דיווח, `brain_veto_mode=off`, החלטה על תוצאה אחרת): דיסק שהבדיקה המקומית אומרת עליו `slow` נשאר אדום, בלי היסטוריה בסיבה, ו**"לא קיבלנו החלטה" אינו "תקין"** -- אדום מגיע מהבדיקה של עכשיו, או מההיסטוריה כשהמוח הכריע כך; בלי החלטה, היסטוריה לבדה אינה צובעת. **המוח מציע, הוא לא פוסל (נדב 16/11):** הסבב (`write_check_round`, ‏`write_speed_verdict`, ‏`--write-kbps`) **אינו קורא** את `write_decisions`, ולכן שום דיסק אינו נחסם בגללו -- ההחלטה אצל המפעיל. **מצב:** צל, כמו אזהרת K3: מוצג למפעיל גם בצל ואינו חוסם בשום מצב. **הסוכן** (`idlebrain.sh`): `idle_wc_decisions_refresh` כותב את התשובה ל-`$RUN_DIR/write_decisions` (השורה הראשונה `ok` היא הראיה שהתשובה נקראה בשלמותה, אחרת הקובץ הקודם נשאר), ו-`idle_wc_decision` מחזיר את המילה למסך; הגואי מצייר `history` באפור (`muted`) באותה שורה, ו-`slow` כמו קודם ("— לא כותבים על הדיסק הזה" נשאר רק ל-`slow`). סוכן ישן מתעלם מהשדה; גואי ישן מקפל מילה שאינו מכיר ל"לא נאמר". **השדה `write_history` (#3650) הוסר**: ההיסטוריה נשארת בשרת, והמוח הוא היחיד שקורא אותה.
- **`link_verdict`** (‏#3663, A10 + G2, אפיק #3653, נדב 18/11: "הסוכן, השרת והגואי רק מבצעים ומציגים", אופציונלי, **למשכפל בלבד, ורק כשהוא שלח `nic_link`**) —
  `{"banner": "SHOW"|"NONE"|"NOT_MEASURED", "cable_test": "RUN"|"NOT_NOW"|"TESTED"|"HEALTHY"|"NOT_MEASURED", "cable_why": "..."}` (`cable_why` רק ליד `RUN`).
  שני כללי מוח (`server/brain/linkverdict.py`, בצל, נרשמים ב-`brain_decisions` כשהפסק של מכונה **משתנה**): ‏**`K-NICBANNER`** (נקודה G2) = `SHOW` כשהקישור
  נמוך (`linkwarn.link_low`: `speed_mbps` ‏100 ומטה, או מתחת ל-`max_mbps`); ‏`NOT_MEASURED` כשהמהירות לא נקראה. ‏**`K-CABLE`** (נקודה A10) = `RUN` כשהקישור
  איטי (`speed_mbps` בין 1 ל-999) או נפל (`carrier_changes` מעל `carrier_first`) **ובלי סבב או משימה**; ‏`NOT_NOW` כשיש משימה או סבב בתשובה, או סבב חדר
  פעיל בשרת; ‏`TESTED` כש-`cable_tested`; ‏`HEALTHY` כשהכול נקרא ותקין; ‏`NOT_MEASURED` כשהמהירות או המונה לא נקראו (נפילה שלא נבדקה אינה "אין נפילה").
  **הסוכן מריץ `ethtool --cable-test` רק על `RUN`** (ובנוסף רק במשכפל הממתין, בלי סבב ובלי משימה, ופעם אחת לאתחול: שמירה על בטיחות הביצוע, לא החלטה);
  **הגואי מצייר את הבאנר רק על `SHOW`** (`nic_link=` שדה 4). **המפתח חסר = אין החלטה** (סוכן בלי `nic_link`, או כלל שנפל): אין בדיקת כבל ואין באנר. `schema` נשאר 1.
- **`smart_learned`** (‏#1859, נדב 20/10: "אם השרת יהיה חכם וילמד") — `[{"serial", "reason"}]`: לכל דיסק
  של ה-hello הזה שה-`smart_attrs` שלו נקראו, מה **עלה מאז הסבב הקודם** של אותו סידורי (‏`smart_history`,
  שנכתב מה-`disk_event` של כל סבב — סעיף 13). ‏`critical_rose` — 5/10/187/196/197/198 עלו ("להחליף את
  הדיסק"); ‏`downshift_rose` — 183; ‏`timeout_rose` — 188 (כנראה כבל, ‏#1844); ‏`hot` — בסבב הקודם הדיסק היה
  מעל `TEMP_WARN_C` (60°C, הנחה עד הכרעת נדב) מיד אחרי הכתיבה (`temp_c`, סעיף 4). **199 שעלה אינו כאן** — זה
  הכבל ("CRC +N", ‏#872). מונה מצטבר שלא עלה הוא מידע בלבד. **השרת משווה; הסוכן מכריע** — הוא הופך מילה
  מוכרת לשאלה כתומה (‏`warn`), ומתעלם ממילה שאינו מכיר. דיסק בלי סבב קודם — אין רשומה (בקונסולה: "אין עדיין
  השוואה", לעולם לא "יציב"). סוכן ישן מתעלם מהשדה.
  ‏**#2711 — מתי הסוכן קורא אותו:** השער (`smart_preflight`, ‏`agent/lib/smart/smartgate.sh`) מריץ קודם probe
  לדיסקי הסבב, ואז שולח hello **שאינו מצטרף** (`joining: false`, ‏`attended_hello` — אותו דופק שמשימה רצה כבר
  שולחת; hello מצטרף באמצע הגל מסמן את החבר `lost`, ‏#1728) וקורא את `smart_learned` מהתשובה שלו
  (‏`$RUN_DIR/attended.resp`; ‏`response.json` של הלולאה הראשית לא נוגעים בו). בלי זה משכפל שהוער לסבב
  השווה רק את ה-hello של האתחול, שבו `smart_attrs: null` (המטמון לכל אתחול) — והכתום לא הופעל לעולם.
  ‏hello שלא עבר — נרשם ביומן הסוכן ("not compared with the previous round"), ותשובת האתחול נשארת. בלי שדה חדש.
- **`smart_rose`** (‏#1859, נדב 07/11, מוקאפ הטבלה במסך המשכפל) — `[{"serial", "rose": {"<id>": N}}]`: לכל דיסק
  של ה-hello הזה ש-`smart_attrs` שלו נקראו **ויש לו סבב קודם**, בכמה כל מאפיין **עלה** מאז אותו סבב — ATA לפי
  המזהה (`"5": 3`), NVMe לפי המפתח (`"media_errors": 2`), רק מה שעלה (`rose: {}` = הושווה ולא עלה דבר).
  **בלי רשומה = אין סבב קודם** ("אין עדיין השוואה", לעולם לא "יציב"); שרת ישן שאינו שולח את השדה — הסוכן כותב
  `-` ("ההשוואה לא התקבלה"), לא `0`. אותו חישוב של `rose_by` בקונסולה (‏`smart_history._rose`). הסוכן שומר אותו ב-
  `$RUN_DIR/smart_rose` (`smarttable.sh`, שורה ראשונה `ok` = התשובה נקראה בשלמותה; אחריה `serial|id=n,id=n` לדיסק)
  והגואי מצייר ממנו את העמודה "עלה". סוכן ישן מתעלם מהשדה.
- **`disk_failures`** — **הזיכרון בשרת במקום סימון על הדיסק** (‏#874, הכרעת
  נדב 16/09: ‏#845 נפסל — הסוכן אינו כותב על דיסק מחוץ לשיכפול). הרשומות
  **הפתוחות** (בלי `cleared_at`) מטבלת `disk_failures` שתואמות למכונה הזאת
  בשתי דרכים: לפי **סידורי** — כל רשומה על אחד מה-`serial` שהמכונה שלחה
  ב-`disks` (סעיף 2), מכל מכונה שהיא, כי הדיסק נודד (**חוץ מ-`cause: readonly`**,
  ‏#2492: היא חוזרת רק ל-MAC שכתב אותה — הקשירה בכתיבה נשענת על ה-hello של הכותב,
  ומכונה אחרת אינה קובעת שהסוכן שלי ידלג על דיסק. בהתאם, רשומת `readonly` פתוחה
  אחת **לכל (סידורי, MAC)** — רשומה של מכונה אחרת על אותו סידורי אינה בולעת את של
  הבעלים, ושתיהן גלויות בקונסולה); ולפי **חריץ** — כל
  רשומה של אותה מכונה (‏MAC) שיש לה `port`, כי לפעמים הפורט אשם ולא הדיסק
  (שני דיסקים שונים נכשלו באותה חתימה על פורט 1 של מחשב 2, 16/09).
  ‏`port` בתשובה הוא **החריץ במכונה הזאת**: ברשומה של מכונה אחרת שתאמה לפי
  סידורי הוא `null`. ‏`cause` — `readonly` / `write_error` / `cable` / `disk` / `network` / `unclassified` (סעיף 4;
  ‏**`write_error`** (‏#1841): ה-fsync התקופתי של המחיצה בזמן הכתיבה נדחה — הדיסק דוחה את כתיבותיו;
  ‏`removed` לעולם אינו מוחזר כאן — ראו למטה). ‏**`readonly`** (‏#1742) אינו כתום:
  הסוכן מציב דיסק כזה **אדום** — `smart: "fail"` עם `smart_reason: "readonly"` (סעיף 2) —
  עד "נקה", גם אם `/sys/block/<d>/ro` כבר 0.
  ‏**מאיפה רשומת `readonly`** (‏#1760, ברזל D6b): כתיבה שנדחתה ב-EPERM/EROFS (‏`ata_cause`),
  **וגם** דילוג אדום על דיסק לקריאה בלבד — disk_event עם `verdict: "fail"`,
  ‏`reason: "readonly"`, ‏`decision: "skip"` (סעיף 12) רושם רשומה פתוחה אחת לסידורי,
  ‏**בלי `port`** (קריאה-בלבד היא של הדיסק, לא של החריץ), כדי שאחרי אתחול — כש-`setro`
  כבר נעלם — הדיסק אדום ולא ירוק או כתום. בלי סידורי — אין רשומה. ורשומה ישנה
  ש-`cause` שלה `unclassified` והראיה שבה (‏`error`/`ata_log`) היא EPERM/EROFS מוחזרת
  כאן ובקונסולה כ-`readonly` (נרשמה לפני ש-#1742 הכיר את הסיבה).
  הסוכן צובע דיסק שתאם — לפי סידורי או לפי פורט — **כתום** (`failed_last`,
  ‏#1580, נדב 17/10) במסך הממתין ובשער לפני כתיבה, עם הסיבה במילים; השער
  כותב אותו **בלי שאלה** והיעד נושא הערה כתומה (‏#2042, נדב 23/10; עד אז שאל "נסה שוב"
  ובלי תשובה כתב — סעיף 12). SMART תקול (`fail`) גובר — הדיסק אדום.
  **עצירה באמצע אינה צובעת** (‏#1580): רשומה ש-`cause` שלה אינו `cable`/`disk`
  ושה-`error` שלה הוא עצירה — "הזרם לא הגיע", "הזרם נקטע לפני סופו", "השרת
  סגר את הסבב", "כובה מהקונסולה", "השיכפול נעצר לפני מחיצה"
  (‏`disk_failures.INTERRUPTION_PHRASES`) — אינה מוחזרת כאן ואינה מוצגת
  ב-`GET /api/console/disk-failures`.
  **גם מגירה שנשלפה אינה צובעת** (נדב 17/10): רשומה ש-`cause` שלה `removed`
  (סעיף 4) — וגם רשומה ישנה שנרשמה `unclassified` והראיה שבה היא שליפה —
  אינה מוחזרת כאן ואינה מוצגת בקונסולה. הדיסק ירוק בהפצה הבאה, כמו אחרי זרם
  שנקטע.
  **וגם כשל של הזרם עצמו אינו נרשם** (‏#1728, ברזל rc5 18/10): יעד `failed` שה-`error`
  שלו נושא את פסק האורך של fanout — `fanout: empty stream` / ‏`short stream` /
  ‏`long stream` (‏`disk_failures.STREAM_PHRASES`) — ו-`cause` שלו אינו
  `cable`/`disk`, **אינו נרשם** ב-`disk_failures` (אין ראיה מהדיסק עצמו; הכשל
  גלוי ב-`targets_json`), ורשומה ישנה כזו אינה מוחזרת ואינה מוצגת. הסוכן שולח
  אותו מאז עם `stream`, בלי `ata_log` ("הזרם הגיע ריק או חלקי").
  רשימה ריקה = אין זיכרון על הדיסקים והחריצים האלה. סוכן ישן מתעלם מהשדה;
  ‏`schema` נשאר 1. הזיכרון **אינו גובר על המפעיל**: "נקה" בקונסולה
  (‏`POST /api/console/disk-failures/{id}/clear`, admin) סוגר את הרשומה —
  הדיסק הוחלף / הכבל תוקן — והיא אינה צובעת עוד.
  ‏**ניקוי אוטומטי** (‏#1792, ברזל D2/D5 19/10): כתיבה שסבב החדר **ספר** (סוף הגל,
  ‏`room._tally`: יעד `done` שהסידורי שהוטבע בו תואם לדיסק שבאותו `dev`) סוגרת את
  הרשומות הפתוחות **על אותו סידורי** — `cleared_at`, ויומן `disk_failure_cleared`:
  ‏`#<id> serial=<סידורי> נוקה אוטומטית: נכתב בהצלחה בסבב <room_id>` (בלי משתמש).
  ‏**אדום אינו מתנקה לבד** (‏#1742, ‏#1580): רשומה שהסיבה שלה כפי שהיא נקראת היום
  היא `readonly` נשארת עד "נקה"; ‏SMART נכשל אינו רשומה כאן. רשומה בלי סידורי
  (חריץ בלבד) אינה נסגרת — הצלחה של דיסק אחד אינה ראיה על חריץ.
- **`lost_wait_seconds`, `idle_poweroff_seconds`, `end_poweroff_seconds`, `drawer_disk_wait_seconds`,
  `drawer_net_wait_seconds`** (‏#2056, ‏#2059; מוקאפ 05, נדב 24/10; השניים האחרונים: ‏#3658, נדב 18/11) —
  ההגדרות `lost_wait_seconds` (ברירת מחדל 180, **מותר רק להגדיל**, 180–1800),
  `gui_idle_poweroff_seconds` (300, 60–3600), `gui_end_poweroff_seconds` (20, 10–300),
  `drawer_disk_wait_seconds` (120, 30–900) ו-`drawer_net_wait_seconds` (120, 30–900) בשניות, כפי
  שהקונסולה שומרת. בכל תשובה למכונה **רשומה**, בכל תפקיד (הגדרה אחת לכל הסוגים); לא נשלחות
  למכונה לא רשומה. *הראשון* — ההמתנה המזערית של השרת למשכפל שהפסיק לדווח.
  *ערכי הכיבוי* — הכיבוי האוטומטי של הגואי הקטן: אחרי כמה שניות בלי פעילות
  (`IDLE_POWEROFF_S`) ואחרי כמה שניות ספירה בסוף משימה (`END_POWEROFF_S`, ‏`agent/lib/core/idle.sh`).
  מחשב עם דיסק בעייתי **אינו נכבה לבד** (#2024) -- כלל קבוע בסוכן, לא הגדרה. חסר/פגום בשרת =
  ברירת המחדל (בשקט / עם שורת יומן), לעולם לא "אינסוף" ולא 0; סוכן שלא קיבל ערך משתמש בקבוע שלו.
  הסוכן מחזיר מה שהחיל ב-`applied_timing` (בבקשה). **איך הסוכן מחיל** (‏`agent/lib/core/timing.sh`,
  בכל תשובה): **`drawer_net_wait_seconds`** → תקרת השקט של הזרם `WAIT_STREAM_STALL_S` (`--stall-s` של
  `chunkcast recv`), ואיתה `STREAM_STALL_TIMEOUT` של זרם ב-HTTP (`--speed-time` של curl, `restore.sh`): כמה זמן מגירה שמחכה **לרשת** ממתינה לפני שהיא מוותרת.
  **`drawer_disk_wait_seconds`** → `DISK_STALL_S`, ויוצא לסביבה של fanout ו-chunkcast באלפיות שנייה:
  `FANOUT_STALL_EVICT_MS` (פינוי מגירה מלאה שאינה מתקדמת בכתיבה, #674) ו-`CHUNKCAST_WRITE_STALL_MS`: כמה זמן
  מגירה שמחכה **לדיסק** שלה ממתינה לפני שהיא נכשלת. **הכרעת נדב 18/11** ("גם דיסק וגם רשת אחרי 2 דקות
  מוותר", ו"זה צריך להיות משהו שאני יכול לשנות בהגדרות"): ברירת המחדל 120 לשניהם (עד אז: 150 לדיסק
  ו-300 לרשת, ובלי הגדרה). הטווח 30–900: **30** הוא זמן ניסיונות החוזרים של הקרנל על דיסק (#2988), ופחות
  ממנו ניתוק קצר של כבל מפיל סבב; **900** הוא `WAIT_STREAM_START_LATER_S`, והמתנה ארוכה ממנו אינה "ממתינה".
  **שיכפול מקומי** (`lccopy.sh`, ‏`_lc_wait_stream`; הכרעת נדב 18/11, "כן בבקשה": מ-5 דקות ל-2): מקור שלא התקדם `DISK_STALL_S` שניות — ערך ההגדרה `drawer_disk_wait_seconds` אם תשובת שרת הביאה אותו, אחרת 120 (בשיכפול מקומי ייתכן שאין שרת). נקרא בזמן השימוש, לא בטעינה.
  **תקרת הרשת היא תקרת ניתוק, לא של כל עצירה (#3731, הכרעת זאוס 18/11):** `wait_progress` אינו סופר את שניות העמידה של מונה הזרם כל עוד מגירה של **אותה מכונה** עומדת `waiting_disk` (מחזיקה את הזרם בגלל הדיסק שלה) **וגם** נקרא carrier של כרטיס כ-1 (`stream_still_tick`, ‏`stall.sh`); אז רץ הטיימר של הדיסק של אותה מגירה (`DISK_STALL_S`, פינוי fanout) והיא לבדה יוצאת. כבל שנפל, carrier שלא נקרא, אין רשומה, או רשומה שלא נקראה = הטיימר רץ כמו קודם. החזקה נעצרת אחרי `WAIT_DRAWER_S` (המתנה בלי תקרה היא באג). מכונה **אחרת** שמעכבת את הזרם: לא טופל כאן (`left-behind` של השולח, #3564; יאומת על ברזל).
  הערכים האלה גם הם **הגבול שמוצג** ב-`stall_limit_s` (סעיף 4) — מקור אחד, כך שהמסך אינו אומר מספר שאינו חל.
  **סף האובדן בשרת בניתוק רשת (#4044).** השרת משתמש בגבוה מבין `lost_wait_seconds` לבין
  `drawer_net_wait_seconds` ועוד 30 ש' לחידוש הדיווח (`server/agent/timing.py:effective_lost_seconds`).
  השתיקה נמדדת מדיווח ההתקדמות האחרון או מתחילת הגל, לפי המאוחר מביניהם. כשהשתיקה חורגת מהסף,
  השרת מסמן את המשכפל `lost` ורושם `client_lost` (`server/brain/silence.py:judge_lost`,
  `server/rounds/room.py:_mark_lost`). עם `lost_wait_seconds=180` ותקרת רשת של 300 ש' הסף הוא 330 ש'.
  עם תקרת הרשת הרגילה של 120 ש' הסף נשאר 180 ש'.
  **ללא ערך** (סוכן שלא קיבל, או ערך מחוץ לטווח) = 120 לשניהם, שורת יומן, וחסר מ-`applied_timing`;
  **#3140:** `lost_wait_seconds` (בלי מרווח) הוא `DRAWER_HOLD_S` (`agent/lib/restore/drawerhold.sh`) — כמה זמן משכפל ש**כל** מגירותיו יצאו,
  ולפחות אחת מהן **נשלפה**, נשאר בסבב ומחכה לה. מגירה שחזרה משלימה ב-HTTP (#3112);
  המשכפל אומר לשרת `ended` עם כל היעדים `failed` בתחילת ההמתנה, כך שהגל אינו ממתין לו. לא חזרה בזמן = המשכפל נכשל כמו קודם;
  `idle_poweroff_seconds` → `IDLE_POWEROFF_S`; ‏`end_poweroff_seconds` → `END_POWEROFF_S`. ערך חסר/מחוץ
  לטווח (אותם טווחים כמו בשרת) = הקבוע של הסוכן ושורת יומן (פעם אחת לכל שינוי), וחסר מ-`applied_timing`;
  תשובה בלי אף ערך = `"applied_timing": {}`, כדי שהרישום הקודם בשרת יוחלף. משתנה סביבה שנקבע לפני
  הטעינה (התקרות הקצרות של הטסטים) גובר ואינו מדווח. `POST /api/console/settings` (מנהל בלבד):
  מספר שלם בטווח, אחרת 400 "<שם>: מספר שלם של שניות, <מ>–<עד>" לפני שנכתב דבר (#1794);
  ב-`GET` — הערך שבתוקף (מחרוזת) ובנוסף `agent_timing_applied`:
  `{"<key>": {"applied": N, "connected": M}}` לכל אחד מחמשת המפתחות -- M המכונות הרשומות מהתפקידים
  הרלוונטיים (משכפל; ולארבעת האחרים גם מחשב בנייה) שנראו ב-90 השניות האחרונות, N מביניהן שהחזירו
  בדיוק את הערך שבתוקף. ‏`schema` נשאר 1; סוכן ישן מתעלם מהשדות.
- **`tail_shrink_enabled`** (‏#3262, הכרעת נדב 14/11, אפשרות א') — בוליאני, **כבוי כברירת מחדל** (הגדרה `tail_shrink_enabled`,
  `"true"`/`"false"`; ערך אחר או חסר = כבוי), בכל תשובה למכונה רשומה, ליד `end_poweroff_seconds`. דלוק: יעד שקטן מהאימג'
  עד 64MiB (‏67108864 בייט, מול סוף המחיצה האחרונה + 262144) נכנס **רק** אם המחיצה האחרונה היא NTFS קטנה שאינה C:
  (למשל recovery), `used_bytes` שלה נמדד, פנוי בה ההפרש + 32MiB, והיא נכנסת לזיכרון (‏MemAvailable פחות 512MiB, כפול
  מספר המגירות); בכל מקרה אחר הפסילה כמו היום. הדרך: המחיצה נטענת ל-RAM (‏brd) בגודלה המלא, ‏`ntfsresize -s` שם,
  נכתבת למחיצה הקצרה, ‏`ntfsfix -d`, ובדיקה (קריאה חוזרת של הבייטים, `ntfsfix -n`, `ntfsresize -c`, גודל מערכת הקבצים,
  ובמחיצת recovery sha256 של קבצי ה-wim מול המקור). כשל בבדיקה = היעד נכשל בשמו. **חיתוך הזנב + תיקון בסוף נפסל**
  (השחתה שקטה, ניסוי 14/11). **אין שורה בקונסולה**; המתג יידלק רק אחרי הוכחת אתחול (#2526). המימוש:
  `agent/lib/restore/tailshrink.sh`; תוכנית הכיווץ ב-`targets/<disk>/tail_shrink` (`idx|cut|size|role`).
- **`shrink_open`** — **זיכרון הכיווץ בשרת** (‏#926, סעיף 20): הרשומות
  **הפתוחות** מטבלת `shrink_records` שהסידורי שלהן הוא אחד מה-`serial`
  שהמכונה שלחה ב-`disks` **ושהמכונה הזאת פתחה** (‏#2492: מכונה אחרת שטענה את
  הסידורי ב-hello שלה אינה גורמת לסוכן שלי להציע להחזיר פריסה שהיא כתבה) — דיסק
  מקור שכווץ לקליטה (‏#87) ולא הוחזר לגודלו.
  **הסידורי הוא הזהות** (הדיסק נודד; דיסק אחר באותו חריץ אינו תואם);
  ‏`mac`/`port`/`dev` הם המקום שבו זה קרה, לתצוגה. הרשומה נושאת את הכניסה
  המלאה שההחזרה צריכה, **לכל מחיצה שכווצה** — `partitions: [{idx,
  start_sector, size_sectors (**המקורי**), type_guid, unique_guid, attrs,
  name, ntfs_bytes}, …]` (‏#929, רשומה אחת לדיסק); השדות העליונים `idx`,
  ‏`start_sector`, … הם של המחיצה הראשונה, לקורא שקדם ל-#929, ורשומה שנפתחה
  לפניו מגיעה בלי `partitions` — הסוכן קורא אז את השדות העליונים כרשימה של
  אחת. מחשב הבנייה (‏`shrinkoffer.sh`: ‏`shrink_offer_pending`, לפני התפריט)
  קורא את **כל** הכניסות **מהדיסק** (‏`sgdisk -i`); כניסה אחת שאינה תואמת
  (תחילה או GUID ייחודי) עוצרת את כל ההצעה — אזהרה ביומן, שום דבר לא נכתב
  ולא נסגר; כך גם כניסה ש-`attrs` שלה אינו 16 ספרות הקס או ש-`unique_guid`
  שלה אינו הקס ומקפים (‏#2436: שניהם מגיעים ל-sgdisk כמילים נפרדות, והשרת
  דוחה אותם כבר ב-`shrink-open` כ-`bad_layout`). מה שקטן מהמקורי (או בגודלו אך מערכת הקבצים בפנים קטנה) — שאלה
  **אחת** ליד המכונה "החזר / השאר" עם כל המחיצות (‏hello ממשיך בזמן השאלה,
  `prompt`); **בלי תשובה — השאר** (עיקרון 1). ההחזרה בסדר הפוך לכיווץ,
  והרשומה נסגרת רק כש**כולן** חזרו; רשומה שכל מחיצותיה כבר בגודלן ומלאות
  נסגרת בלי שאלה. ריק = אין דיסק כזה כאן. סוכן ישן מתעלם; ‏`schema` נשאר 1.
- **`slot_names`** (‏#704) — השמות שהמפעיל נתן לחיבורים של **המכונה הזו**
  (‏#2001: ושל הדגם שלה, כשאין לה מיפוי משלה)
  (‏`{"<slot>": "<name>"}`, ‏`{}` = אין שמות; ראו "שמות לחיבורי כוננים"
  בסעיף 2 של הקונסולה). מסך מחשב השיכפול (‏`agent/lib/hw/slotnames.sh` →
  ‏`cslot_name=<port>|<name>` בקובץ המצב, ‏`native-gui/README.md`) מצייר את
  השם במקום "דיסק N" בכרטיס, בשאלת ה-SMART ובמסך ההמתנה — רק מפתחות
  ‏`sata:` (המסך מסודר לפי חריץ). תשובה **בלי** השדה (‏poll, שרת ישן) או
  ‏JSON שלא נקרא משאירה את השמות הקודמים (עיקרון 5). תווית בלבד:
  ‏`target_ports` והבחירה נשארים לפי `port`. סוכן ישן מתעלם; ‏`schema` נשאר 1.
- **`min_free_gb`** (‏#1354) — כמה GB (‏GiB, כמו ש-Windows מציג) חייבים
  להישאר פנויים במחיצת המערכת אחרי שחזור, אחרת היעד **לא נכנס**. ההגדרה
  ‏`min_free_gb` בטבלת `settings` (‏מסך ההגדרות, כרטיס "כללי"), ברירת מחדל
  ‏20, מספר שלם 0–500; ‏0 = הכלל כבוי. בכל תשובה של מכונה רשומה — לא רק
  בסבב — כי השיכפול המקומי (בלי שרת) משתמש **באחרון שהגיע** באותו אתחול
  (‏`$RUN_DIR/min_free_gb`, ‏`min_free_take` ב-`agent/lib/restore/diskfit.sh`). ערך
  שלא הגיע (שרת ישן) משאיר את הקודם; ערך שאינו מספר שלם 0–500 נמחק, ובלי
  ערך הסוכן משתמש ב-**20 — לעולם לא 0** — ורושם זאת ביומן (עיקרון 5).
  ‏**מחיצת המערכת** = הכלל של סעיף 1, שדה `system` (‏#1875): המסומנת
  ‏`system: true`, אחרת ה-`windows` הגדולה ביותר, ובהיעדרה ה-`linux` הראשונה;
  ספק ביניהן = "לא נבדק" — "לא ידוע איזו מחיצת windows היא C:". הפנוי = `size_bytes − used_bytes`, ועוד מה שהיעד מוסיף אם היא
  המחיצה ש-`expand_last` מותח (כולל `expand_partition` של הסבב) ומעבר לסף
  ה-1GiB שלו. ‏`used_bytes: null` = **"לא נבדק"**, והיעד אינו נכתב. הבדיקה
  היא חלק מ-`disk_fits` (בדיקה 2.7), לפני שנגעו בטבלה — סבב חדר, שחזור
  במחשב הבנייה ושיכפול מקומי. ההודעה: ‏"לא נכנס — יישארו רק X GB פנויים
  ב-C:, המינימום 20GB". התאום בשרת: ‏`server/library/minfree.py` (‏`refusal`, ‏`min_disk_bytes`).
- **`classrooms`** (‏bool, ‏#1081) — דגל מהדורה, **קבוע בקוד** (`server/core/capabilities.py`,
  לא הגדרה למפעיל). v1 = `false`; v2 מדליק. **ההבדל בין v1 ל-v2 = כיתות
  בלבד.** מופיע בכל תשובת hello (גם ל-MAC לא רשום) וב-`GET /api/v1/agent/state`.
  הסוכן (`class_deploy_on` ב-`buildmenuitems.sh`) קורא אותו מה-hello, ואם חסר
  — מ-`/state`; **שדה חסר = כבוי** (עיקרון 1). הקונסולה קוראת
  `GET /me` → `capabilities.classrooms` ומסתירה לפי `data-cap="classrooms"`.
  **הכרעת נדב 11/10 — כבוי = השרת מסרב, לא רק מסתיר:**
  ‏`POST /api/console/groups` עם `role: "classroom"` → ‏`409` "כיתות אינן
  במהדורה זו (v1.2) — …" (build/cloner לא מושפעים; נבדק **אחרי** ההזדהות);
  ‏`POST /api/console/sessions` (פתיחת סבב כיתה) → אותו `409`, בקונסולה
  ובקיוסק (זה אותו route); ‏`GET /api/console/groups` **אינו מוגש** על פורט
  הסוכן (`kiosk.KIOSK_CLASS_ONLY_ROUTES` — נגזר בבניית האפליקציה; בקונסולה
  הוא נשאר, כי הוא משרת את המנהל גם ב-v1). ‏`…/sessions/<id>/start|close`
  **אינם** נחסמים — גל חדר השיכפולים הוא סבב רגיל ונסגר באותו endpoint.
  נתיבי הסוכן (`station.py`, ‏7712) — ‏`GET /api/v1/agent/groups`,
  ‏`GET /api/v1/agent/groups/<id>/machines` ו-`POST /api/v1/agent/sessions` →
  ‏`409` `{"code": "classrooms_off"}`, **בלי תלות** ב-`class_deploy_enabled`
  (#880) ו**לפני** כל בדיקה אחרת (MAC, זהות, סיסמה — לקח #1282).
  ‏`GET /api/v1/agent/sessions/active` אינו נחסם כאן: הוא מציג גם גל של חדר
  השיכפולים (ומ-#2489 עובר `source_gate` — מכונה רשומה על הכתובת). ‏PXE proxy (‏#36) שייך לכיתות: ‏`PUT /api/console/net/interfaces/{שם}`
  עם `proxy: true` (‏`PUT /net/config/{שם}/deploy` שולח תמיד `proxy: false`) →
  ‏`409` "PXE proxy שייך לכיתות, וכיתות אינן במהדורה זו (v2)"; ‏`proxy: false`
  ו-DHCP מלא לא מושפעים. GRUB/hello למכונה עם תפקיד `classroom` שכבר רשומה
  אינם משתנים.
- **`tools`** (‏bool) — דגל מהדורה שני באותו קובץ, **הכרעת נדב 19/09: v1
  יוצאת בלי ארגז הכלים; v1.1 = הכלים** (#649, #1104, #928). v1 = `false`.
  מופיע בכל תשובת hello (גם ל-MAC לא רשום) וב-`GET /api/v1/agent/state`;
  הסוכן (`tools_on` ב-`buildmenuitems.sh`, hello ואם חסר — `/state`;
  **חסר = כבוי**) כותב מכאן `menu_tools=0|1` לקובץ המצב של הגואי
  (`guistate.sh`, תמיד), והגואי מצייר את כפתור "כלים" רק על 1. הקונסולה
  קוראת `GET /me` → `capabilities.tools`. מה נעלם כשהוא כבוי — סעיף 23.
- **`class_deploy_enabled`** (‏bool) — **למחשב הבנייה בלבד** (‏#880): האם
  "הפצה לכיתות" מוצעת בתפריט שלו, **מעל** דגל המהדורה. ההגדרה בטבלת
  `settings`, ברירת מחדל `"false"`; נערכת מהקונסולה כש-`classrooms` דלוק
  (v2). הסוכן קורא אותו מתשובת ה-hello האחרונה (`class_deploy_on`) לתפריט
  הטקסט ולרשומה `menu_class=0|1` של ה-GUI; **שדה חסר = כבוי** (עיקרון
  1). ההסתרה אינה האכיפה — `POST /api/v1/agent/sessions` מסרב ב-`409`
  (ראו "פתיחת סבב מהתחנה"). ‏`schema` נשאר 1 — סוכן ישן מתעלם משדה שאינו מכיר.
- **`boot_clean`** (‏#2231) — **מופיע רק כשיש בקשה**: המפעיל אישר בכרטיס המכונה מחיקה של רשומות אתחול מתות
  (‏`POST /api/console/machines/{mac}/boot-entries/clean`, סעיף 5): `{"id": "bc_ab12cd34", "nums": ["0003",
  "0004"]}`. ‏**נמסרת בכל hello של המכונה עד שתוצאתה חזרה** (`boot_clean_done`, סעיף 2) **או 300 שניות** — בניגוד
  ל-`power_action`: תשובה שלא הגיעה אינה מבטלת מחיקה שאושרה, והסוכן מריץ כל `id` **פעם אחת** (`$RUN_DIR/bootclean.id`).
  ‏`agent/lib/postdeploy/bootclean.sh`, נקראת מיד אחרי קריאת התשובה: **האישור הוא הרשימה** — לא נמחקת אף רשומה שלא
  נקבה. הסוכן **אינו סומך על "מתה" של הקונסולה**: ‏`bootorphans_scan` טרייה, וכל מספר שאינו ברשימת המתות עכשיו הוא
  `revived` ונשאר (הדיסק חזר); את מה שנשאר מת מעביר ל-`bootorphans_clean` (בדיקה נוספת, מחיקה, קריאה בחזרה,
  ‏PXE נשאר ראשון). סריקה שלא יכלה לבדוק = `refused`, לא "מחק בכל זאת". רק למכונה רשומה, רק ב-hello האמיתי.
- **`power_confirmed`** (‏`true`, ‏#1367) — מופיע ליד `power_action` רק כשהמפעיל
  אישר את הבקשה מעל האזהרה "המחשב באמצע שיכפול מקומי" (‏`confirm_local_copy: true`
  בגוף של "כבה אותו" / "אתחל"; ‏`power_requests.confirmed`). **רק בקשה כזו** מכבה
  או מאתחלת מכונה שכותבת שיכפול מקומי: הסוכן מסמן את היעדים `failed`, מדווח
  ליומן (`POST /agent/local-clone`, ‏`stopped: true`) ואז `power_check`. בקשה בלי
  השדה שמגיעה בזמן העתקה נזרקת ונרשמת ביומן הסוכן (סוכן/API ישנים — כמו קודם).
  ‏`power_delivered` ביומן השרת נושא " (confirmed over a local copy)".
- **`power_action`** (‏`"poweroff"`, ‏#980) — **מופיע רק כשיש בקשה**: "כיבוי
  כולם" בקונסולה (‏`POST /api/console/room/poweroff`, סבב החדר להלן) רושם
  בקשה לכל משכפל בטבלת `power_requests`, והיא נמסרת **בתשובת ה-hello הבא
  של המכונה** — אותו hello באותו קצב (‏`poll.sh`), בלי polling חדש ובלי
  ערוץ מהשרת אל המכונה. רק ב-`POST /api/v1/agent/hello` ולמכונה רשומה —
  **לא** בתשובה שמגיעה לתפריט ה-GRUB. הבקשה **נמחקת במסירה** (פעם אחת:
  סוכן שלא הצליח לדרוך WoL נשאר דולק ואינו מקבל אותה שוב בכל פעימה)
  **ופגה אחרי 120 שניות** (‏`POWEROFF_TTL_SECONDS`, שמונה פעימות של
  `POLL_MAX`) — מכונה שהייתה כבויה בזמן הלחיצה ועולה אחר כך אינה נכבית;
  בקשה שפגה נמחקת ונרשמת ביומן `power_expired`, מסירה — `power_delivered`.
  הסוכן (‏`power_check` ב-`agent/lib/core/idle.sh`, בכל `poll_sleep` — כלומר רק
  במצבי המתנה: משכפל ממתין, מחשב בנייה בתפריט) **מכבה דרך אותו כלל של
  כיבוי ההמתנה**: ‏`arm_wol` נקרא בחזרה (‏#587), ורק אז `sync; poweroff -f`;
  בלי WoL דרוך — נשאר דולק ורושם `power: wol not armed -- staying powered on`.
  **לא `poweroff -f` מהשרת ולא דרך המוניטור** (הכרעת נדב: כיבוי שעוקף את
  `arm_wol` משאיר מכונה שאינה מתעוררת). מכונה באמצע משימה או גל אינה מגיעה
  ל-`poll_sleep` ואינה נכבית — והשרת ממילא מסרב בזמן סבב פעיל. ערך אחר או
  שדה חסר = אין בקשה (עיקרון 1); סוכן ישן מתעלם; ‏`schema` נשאר 1.
  **‏`"reboot"` (‏#977 §4)** — "אתחול מרחוק" ממגירת המחשב (‏`POST
  /api/console/machines/{mac}/reboot`, סבב החדר להלן): אותה טבלה, אותה
  מסירה-פעם-אחת ואותה פקיעה (בקשה אחת למכונה; בקשה חדשה דורסת קודמת שעוד
  ממתינה). הסוכן מאתחל ב-`sync; reboot -f` **בלי `arm_wol`** — מכונה
  שמאותחלת קמה בעצמה. ‏`POWEROFF`/`REBOOT` באותיות גדולות, או כל ערך אחר,
  = אין בקשה.
- **`known: false`** → הסוכן מציג "המחשב הזה לא רשום" (‏`ui_unknown`) ולא מציע דבר. **‏#1802 (נדב 04/11): המחשב נשאר על המסך.** הכפתור היחיד הוא `fail_btn=reboot|F2 — הפעלה מחדש`: ‏**F2 = הפעלה מחדש בלבד** (`reboot -f`), הקושחה עולה שוב מהרשת והמחשב חוזר לאותו מסך — זו הכוונה. אין אתחול מהדיסק דרך השרת ואין כתיבה לקושחה (BootNext). הדרך היחידה לדיסק היא ההגדרה שלהלן, ב-UEFI בלבד. השרת מעלה התראה בקונסולה (יומן `unknown_mac`). ‏#2487: שורת `unknown_mac` של hello — אחת ל-MAC בחלון של 300 שניות, והבאה אחריו נושאת `[+N identical hellos …]`; מכונה אמיתית שולחת hello אחד לאתחול.
  - **`unregistered_autoboot_seconds`** (‏#1802) — רק בתשובת hello של `known: false` (לא בתפריט): ההגדרה "מחשב לא רשום: עלייה אוטומטית מהדיסק" (‏`POST /api/console/settings`, מנהל בלבד; בעמוד ההגדרות, כרטיס "שיכפול והפצה", השורה נקראת "מחשב לא רשום: עלייה אוטומטית מהדיסק אחרי N שניות" / "…כבויה"). מספר שלם 0–600 (JSON number או מחרוזת עשרונית בלי אפס מוביל; ‏`bool` אינו מספר), כל ערך אחר — 400 "הערך חייב להיות בין 0 ל-600 שניות" (הנוסח שנדב אישר, 04/11; אותו נוסח בחלון של הקונסולה, `rangeText`) לפני שנכתב דבר (#1794); ‏`GET` — הערך שבתוקף (`"0"` כשלא נקבע או כשהשמור פגום, עם שורת יומן). **‏0 = כבוי, ברירת המחדל.** ‏**‏UEFI בלבד (נדב 04/11):** ב-BIOS לעולם אין עלייה אוטומטית מהדיסק — ברשת ההפצה מכונת BIOS היא משכפל, והדיסק שלה מגירת סחורה (#323, ‏#345). הסוכן (`unknown_autoboot_s`) מחיל את N רק כש-`detect_firmware` = `uefi`; ב-BIOS — 0 ושורת יומן. ‏N > 0 ב-UEFI: ספירה לאחור על המסך (`fail_at`) ואז `reboot -f`, והשרת עונה לבקשת התפריט שבאה בתוך החלון ב-`unregistered_autoboot` (להלן). חסר או פגום אצל הסוכן (שרת ישן) = 0 ושורת יומן.
- **`task: null` ו-`session: null`** → **`chain to local disk`**. זו ברירת המחדל, וכל מצב לא ברור מתנהג כך.
- **`allowed_images`** — השרת כבר סינן מול הדיסק הפנימי הגדול ביותר שדווח **ולפי הרשאות המשתמש**. מסנן גודל אחד (‏#1863): הדרישה האמיתית הנגזרת מהפריסה (`min_target_bytes`, ראו סעיף 1) ועוד `min_free_gb` פנויים במחיצת המערכת (‏#1354) — אותו מספר שהקונסולה מציגה כ"נכנס לדיסק מ-X" ו-`room.fit_refusal` אוכף. אימג' מוצע כשהוא נכנס לדיסק הגדול ביותר; במחשב שיכפול זה "נכנס לפחות למגירה אחת", והמגירה הקטנה מדי נדחית בפתיחת הסבב (‏409 `fit`, ראו `cloner-round`). דרישה שאינה ניתנת לקביעה — לא מוצע (עיקרון 5). `family` **אינה** מסננת. הסוכן רק מציג; הוא לא מסנן בעצמו — אבל הוא **כן** חוזר ובודק את הגודל מול הכונן עצמו לפני שהוא כותב (בדיקה 2.7), כי רשימה שהתקבלה אינה ראיה על הכונן שמולו.
- **מצב סבב שמור** — `open` (אפשר להצטרף) / `running` (משדר) /
  `failed` (המשדר נכשל, עם `failed_reason`) / `closed` (נסגר במפורש).
  תשובת hello מחזירה `session` **רק** ל-`open`/`running`; סבב שנכשל
  מוחזר כ-`session: null`, גם לחבר שכבר הצטרף, ולכן האתחול הבא ממשיך
  לדיסק המקומי ואינו ממתין לזרם שאיננו. חבר שלא היה כבר סופי מסומן
  `failed` עם אותה סיבה. ‏`GET /api/console/overview` רשאי להחזיר את
  הסבב שנכשל לתצוגה (`state: "failed"`, ‏`failed_reason`), אבל
  `GET /api/v1/agent/sessions/active` ו-`active_broadcast` אינם רואים בו
  סבב פעיל. הקונסולה מציגה את הסיבה ומציעה סגירה מפורשת או פתיחת סבב
  חדש עם אותם פרטים; פתיחה מחדש משאירה את השורה הכושלת כ-`failed`.
  `send_failed` לעולם אינו מתקפל מעצמו ל-`closed`.
  **מחשב הבנייה (17/10, #1568):** ‏`GET /api/console/room` מחזיר סבב חדר שנכשל
  כ-`round` עם `state: "failed"` (‏`visible_round`), והגואי הנייטיב **אינו**
  מציג אותו כסבב חי: ‏`guistate.sh` כותב `room_failed=<failed_reason>` במקום
  ‏`round=`, ומסך הבחירה נשאר פתוח עם שורה אדומה "הסבב הקודם נכשל: <סיבה>".
  פתיחת סבב חדר חדשה אינה נחסמת בסבב `failed` (רק `active`, ‏409). ‏`round=`
  של סבב חי נושא גם את `wave_state` (שדה 11), ושורות `machine=` שלו הן רק
  המשכפלים שב-`target_slots` (‏`native-gui/README.md`).
- **הצטרפות לגל היא CAS מול `state='open'`.** גם אם hello קרא קודם
  שורה פתוחה, מעבר מקביל ל-`running` מונע את הכנסת החבר; התשובה היא
  `session: null`. מאחר אינו מצטרף לגל שכבר יצא.
- **`session.expand_partition`** — בחירת המחיצה להרחבה, מהקונסולה בפתיחת
  הסבב (‏#59). `"auto"` — הבחירה האוטומטית (`imagefit.expandable_candidate`,
  סעיף 1); `"none"` — ההרחבה כבויה, שחזור בגודל המקורי; מחרוזת ספרות —
  אינדקס המחיצה שנבחרה ביד, ומאומת מול המניפסט **בפתיחה** שהיא
  windows/linux. **סוכן ישן שלא מכיר את השדה מתעלם ממנו וממשיך
  בבחירה האוטומטית** (עיקרון 1) — השדה משפיע רק על `_expand_candidate`
  ב-`agent/lib/restore/expand.sh`, ולא על שום דבר שקורה לפני שהשחזור מתחיל.
  ‏`pulls.py` ו-`station.py` (משיכת יוניקאסט ופתיחת סבב מהתפריט
  הטקסטואלי בסוכן) עדיין לא שולחים את הבחירה — הם מקבלים `"auto"`
  תמיד, בדיוק ההתנהגות מלפני ה-Issue הזה.
- **`session.engine`, `session.chunk`** (#2533, שלב 3; **#3173: המנוע היחיד**, נדב 21/11) — המנוע שמשדר את
  הגל: תמיד `"chunk"` = מנוע החתיכות (סעיף 7, "מנוע החתיכות"), ו-`session.chunk` הוא
  `{"group": "239.84.82.1", "port": 7713, "key": "<16 ספרות hex>", "source": "<IPv4>", "fec": "on|rs"}`: קבוצת
  המולטיקאסט, הפורט (`portbase + 2`; משוב הקצב ב-`portbase + 3`) ומספר הסשן שבכל חבילה. **`fec`** (אופציונלי, #4681: חסר = כבוי; `on` = XOR, `rs` = Reed-Solomon; ערך אחר = סירוב בשם; השרת אומר אותו כשהסביבה שלו מבקשת `CHUNKCAST_FEC`, והסוכן מייצא אותו ל-`chunkcast recv`). **`source`** (אופציונלי; הכרעת נדב 14/11,
  ‏#1079/#2485 — בלי מפתח לכל סבב) = כתובת המקור היחידה שהמקלט מקבל ממנה (`chunkcast recv --from`; מחשב הבנייה בהפצה ישירה,
  ‏#3161, אם השולח שם). חבילה מכתובת אחרת נזרקת לפני שנקרא ממנה דבר, ונספרת (`stray`, ב-`chunk-pass`). **השדה חסר** = ההתנהגות של
  לפני ההכרעה — כל מקור — ושורת `WARNING` ביומן הסוכן, כדי ששרת חדש מול סוכן ישן (וההפך) ימשיכו לעבוד; **שדה שאינו IPv4**
  = סירוב בשם, כמו כל פרמטר אחר. **מי שולח אותו:** השרת, ב-#3214 (`chunksend.source_of`, והשולח נקשר אליו ב-`send --from`); הענף שבו נוסף צד המקלט הזה אינו שולח אותו עדיין, ולכן עד שהשניים נפגשים כל סבב רץ כמו קודם, עם האזהרה. השדות מופיעים רק ב-`session` של גל
  **רץ** של חדר השיכפול — מהספרייה, או הפצה ישירה (#3161) — שהמנוע משדר או עומד לשדר (`ChunkEngine.session_fields`).
  **#5601, מצב הקטעים בלבד (`direct_stream_index`, כבוי כברירת מחדל):** המנוע מציע את עצמו להפצה ישירה גם לפני שיש מניפסט סופי, ברגע שהמקור שלח פריסה (`PUT …/manifest-early`) והסבב עוד פעיל, כדי שמקלט שקרא את הפריסה (`earlyread.sh`) לא ייעצר ב-`chunk_gate`. משהגיע מניפסט חי, ההחלטה היא כמו תמיד (חתום או לא). הגל עצמו עדיין מתחיל רק עם המניפסט הסופי.
  אין מתג ואין מנוע אחר: ההגדרה `stream_engine` יצאה מההגדרות (סעיף 7, "מנוע החתיכות"). עד #3173 `session` בלי
  `engine` (או `"udpcast"`) היה הצינור של `udp-receiver`, וסבב כיתה, משיכה והפצה ישירה נשארו בו. **הסוכן**
  (`chunk_gate`, ‏`agent/lib/restore/chunkgate.sh`), מיד אחרי `session_stream` ולפני כל כתיבה:
  `session.engine` חסר או שאינו `chunk` ("the server did not offer the chunk engine"), פרמטר חסר או לא חוקי,
  מניפסט שאינו `image_format: 2`, או initramfs בלי `chunkcast` → `die_local` עם הסיבה ("לא נכתב דבר").
  **אין מנוע אחר ליפול אליו** (עיקרון 5).
  `schema` נשאר 1. **מספר הסשן (`key`) נגזר ממזהה הגל** (ומערך אקראי לכל עלייה של השרת), ולכן
  hello שנכנס בין ה-commit ל-`running` לבין הפעלת המנוע (#2427) מקבל כבר את המנוע ואת אותו מספר
  שהשולח ישדר בו — לא `session` בלי `engine`, שהסוכן היה מסרב לו.
  **המפתח הוא של הגל, לא של המחיצה (הכרעה 16/12, #5196 סעיף 3):** כל מחיצות הגל משודרות באותו `key` (`--session` של כל `chunkcast send`),
  והוא אינו סוד אלא מבחין בין זרמים. זהות הזרם של מחיצה היא ה-stream id שב-ANNOUNCE, שנגזר מ-`chain_0` של האינדקס שלה; מפתח לכל מחיצה
  היה דורש לשלוח אותו שוב אחרי ה-hello, שבו המחיצות עוד לא ידועות. לכן ממשק 3 אינו משתנה. (`tests/test_chunk_key_per_wave_5196.py`)
  **בצד השני, ב-hello של הסוכן (סעיף 2): `"engines": ["chunk"]`** — מה שהאימג' שלו יודע
  לקבל (עד #3173: `["udpcast", "chunk"]`); השדה נשלח רק כש-`chunkcast` באימג'. גל חתיכות שאחד מחבריו לא
  הצהיר על המנוע (אימג' סוכן מלפני השינוי) **מסורב בשמו לפני הבייט הראשון** ("מריץ סוכן שאינו מכיר את
  מנוע החתיכות"), ואינו נכשל אחרי שלוש דקות ב"הזרם לא הגיע".
- **`session.portbase`** — **הוסר ב-#3173** (‏#1826: הפורט ש-`udp-receiver` הצטרף בו). הפורט של הגל
  הוא `session.chunk.port` (למעלה), ו-`--sender-portbase` של השרת (בלעדיו הבסיס של הייצור, `chunkctx.PRODUCTION_PORTBASE`) מזיז אותו ואת פורט המשוב
  יחד. **הסוכן** (‏`session_stream`, ‏`agent/lib/core/streamid.sh`), מיד אחרי קריאת המניפסט ולפני
  כל כתיבה, בודק ש-`id` של המניפסט הוא `session.image_id` — זה המניפסט שכל מחיצה נבדקת מולו, ומניפסט של
  אימג' אחר היה מאשר את הזרם הלא נכון; אחרת `die_local` עם הסיבה ("לא נכתב דבר"). **מה זה לא פותר
  לבד:** שני שרתים באותו וילן עם אותו `--sender-portbase` (ברירת המחדל) חולקים פורט — ההפרדה דורשת ערך
  שונה לכל שרת, וטווח ‏`--mcast-ports` תואם בחומת האש (‏`deploy/nftables-rules.sh`, ברירת המחדל
  `7713-7714`; #3487: כשהקונסולה כותבת את הכללים מחדש, `regenerate_firewall(sender_portbase=P)` גוזר
  `(P+2)-(P+3)` מ-`ctx.chunk.port - 2`, ורק כש-P אינו הבסיס של הייצור; קובץ שאין בו שורת סימן הפורטים
  (`# פורטים 77xx (#3871)`, שהמחולל כותב מאז) מסומן כישן ונכתב מחדש בעליית השרת, `deploy_net.stale_firewall`:
  זה מכסה גם את הקבצים שעוד פותחים את הטווחים שלפני #3512 ולפני #3173). המתקין אינו מקבל את הדגל הזה. **הכרעת נדב (19/10, PR
  #1835):** לא נותנים portbase נפרד לכל שרת — כל שרת משנה מטפל רק במכונות שלו, ברשת הפצה משלו; אותו
  בסיס נשאר בכל השרתים.
- **`session.driver_ports`** (‏#1269) — רק למחשב שיכפול בגל של חדר
  (`prefix` ‏`ROOM`), לצד `target_ports`: החריצים **של המכונה הזו** שהמפעיל
  בחר להם דגם דרייברים בפתיחת הסבב (`driver_models`, סעיף 3 — סבב החדר),
  ממוינים. ‏**`null` = הסבב בלי דרייברים** — הסוכן אינו שואל את השרת דבר
  וההתנהגות היא בדיוק זו שלפני ה-Issue; ‏`[]` = לסבב יש בחירה, אבל לא
  לחריץ של המכונה הזו. ‏`schema` נשאר 1 — סוכן ישן מתעלם מהשדה ואינו מניח
  דבר על המגירות (כמו לפני #1269).
- **`session.driver_keys`** (‏#3561 גל 3) — לצד `driver_ports`: מפתחות החיבור (`nvme:<PCI>`, `scsi:<PCI>:<ערוץ>:<יעד>`) של מגירות
  ה-NVMe/SAS של המכונה הזו שנבחר להן דגם, ממוינים. **נשלח רק כשיש בו מפתח**: סבב בלי מגירת NVMe/SAS נראה לסוכן בדיוק כמו
  קודם. הסוכן שואל את `GET /agent/drivers` עם `key=` במקום `port=` (סעיף 17); סוכן ישן מתעלם מהשדה.
- **`session.hostnames`** (‏#2786) — רק למחשב שיכפול בגל של חדר (`prefix` ‏`ROOM`), לצד `target_ports`:
  שם המחשב לכל חריץ **של המכונה הזו**, ‏`{"<port>": "<name>"}` (המפתח הוא הפורט כמחרוזת — אותו מספר
  כמו ב-`target_ports`; ‏`"1"` = ‏SATA 0; ‏#3561: למגירת NVMe/SAS המפתח הוא מפתח החיבור שלה, ‏`{"nvme:0000:03:00.0": "<name>"}`). ‏**`null` = הסבב בלי שמות** — הסוכן אינו מעגן דבר והשם שבאימג'
  נשאר, בדיוק ההתנהגות שלפני ה-Issue. ‏`{}` = לסבב יש שמות, אבל לא לחריץ של המכונה הזו (לא ייתכן
  כשהיא בבחירה — השרת דורש שם לכל דיסק יעד). השמות נקבעים פעם אחת לסבב (`hostnames` ב-`POST
  /room`, להלן) ולכן **אותו חריץ מקבל אותו שם בכל גל** — מגירה שנכשלה ונכתבת שוב בגל הבא שומרת את
  השם שלה. הסוכן (`name_drawers`, ‏`agent/lib/postdeploy/drawernames.sh`) כותב לכל מגירה שמצב היעד
  שלה `done`, אחרי השחזור ולפני הדרייברים, דרך `write_hostname` של סעיף 5. ‏`schema` נשאר 1 — סוכן
  ישן מתעלם מהשדה.
- **`session.hostname_os`** (‏#2786) — לצד `hostnames`: ‏`null` = כל מערכת שבאימג' (ב-dual-boot —
  שתיהן, כמו #107), או מערך של ערך אחד, ‏`["windows"]` / ‏`["linux"]` — רק הצד הזה נכתב
  (`HOSTNAME_OS` של `write_hostname`, סעיף 5). נשלח רק לאימג' שיש בו גם Windows וגם לינוקס.
- **`session.production_line`** (‏#3181) — רק למחשב שיכפול בגל של חדר: ‏`null` = סבב רגיל; בסבב פס ייצור — אותו
  אובייקט כמו `production_line` בתשובת דיווח ההתקדמות (סעיף 3, "פס ייצור"; סעיף 4): המונה, השם הבא, ‏`names` לפי
  serial, ‏`insert` לפי חריץ, ‏`removable`. ‏`schema` נשאר 1 — סוכן ישן מתעלם מהשדה.
- **`session.target_keys`** (‏#3561, הכרעת נדב 01/12: "NVMe ו-SAS/SCSI הם מגירה, בדיוק כמו SATA") — רק למחשב
  שיכפול בגל של חדר, לצד `target_ports`: מפתחות החיבור של מגירות ה**אינן-SATA** שנבחרו למכונה הזו בגל הזה,
  ממוינים — ‏`["nvme:0000:03:00.0", "scsi:0000:04:00.0:0:5"]` (‏`room.target_keys`; אותו כלל סגירה כמו
  `target_ports`: מגירה שה-serial שלה כבר נכתב/דולג/בוטל בסבב הזה אינה נשלחת שוב). **השדה נשלח רק כשיש בו
  מפתח**: סבב שנבחר ב-`ports` בלבד נראה לסוכן בדיוק כמו קודם. סבב של מגירות NVMe/SAS בלבד נושא `target_ports: []`
  (בחירה קיימת), והסוכן (‏`resolve_target_drawers`) מקבל אותו; ‏`[]` בלי `target_keys` נשאר "אין בחירה" ו-`die_local`.
  הסוכן מתאים דיסק למפתח לפי החיבור שהוא יושב בו (‏`disk_key`, ‏`slotnames.sh`), לא לפי שם ההתקן. סוכן ישן שאינו
  מכיר את השדה רואה `target_ports: []` ועוצר (‏`die_local`, אתחול מהדיסק) — נכשל סגור, לא כותב על מגירה אחרת.
  ‏`schema` נשאר 1.
- **`session.target_disks`** (‏#2448, ‏#2458) — רק למחשב שיכפול בגל של חדר, לצד `target_ports`
  ובאותו סדר: לכל חריץ שם, הדיסק שהקונסולה הציגה בו — ‏`[{"port": 2, "serial": "S2",
  "size_bytes": 256060514304}]` (‏`room.target_disks`); (‏#3561) אחרי הפורטים, פריט לכל מפתח של
  `target_keys`: ‏`{"key": "nvme:0000:03:00.0", "serial": "N1", "size_bytes": 256060514304}` — `key` במקום `port`,
  ואותו כלל ל-`null` ולהשוואה. ‏**המקור** (‏#2458): **בגל שהבחירה פתחה**
  (‏`room_rounds.wave_number = 1`) — מה שהקונסולה הציגה **ברגע הבחירה**, ‏`target_slots[].shown`
  (להלן, "בחירת דיסקי היעד"), ולא המלאי של ה-hello: מגירה שהוחלפה בין הבחירה ל-hello, במכונה
  שנשארה דלוקה, נשלחת כאן בשם הדיסק שנבחר, והסוכן מכשיל אותה. מהגל השני והלאה (מגירות מוחלפות
  בכוונה, ואין בחירה חדשה) — המלאי (`disks`) של **אותו hello**, כמו ב-#2448. פריט בגל 1 **בלי**
  `shown` (סבב שנפתח לפני #2458) — ‏`null` בשני השדות לכל חריץ, והמגירה אינה נכתבת בגל הזה
  ("לא שמרנו מה הוצג" אינו "אותו דיסק", עיקרון 5; בגל הבא — לפי המלאי).
  **מה ש"הוצג" (#3092, נדב 15/11):** הקונסולה שולחת עם כל פריט של `target_slots` בבקשת פתיחת
  הסבב גם `displayed: [{"port": 1, "serial": "S1", "size_bytes": 256060514304}]` — ה-serial והגודל
  שהכרטיס צייר בכל חריץ שנבחר (גודל לא ידוע = `null`). `_validate_target_slots` מסרב (400, "אי אפשר
  לפתוח סבב: המלאי של <mac> השתנה מאז שהוצג (חריץ N) — בחרו שוב", ושום סבב לא נפתח) כשהמלאי השמור
  של אותו רגע אומר אחרת, או כשקבוצת החריצים אינה זו שנבחרה; `displayed` שאינו בצורת החוזה נדחה, לא
  מתעלמים ממנו. הוא נבדק ואינו נשמר: `shown` נשאר הרשומה. בלי `displayed` (מסך המשכפל, הפצה ישירה,
  פתיחה מחדש של סבב שנכשל — שאין בהם דפדפן שצייר) — כמו קודם.
  חריץ שאין בו בדיוק דיסק אחד במקור (ריק, או ששניים טוענים לו), דיסק בלי serial, או גודל
  חסר/0 — ‏`null` בשדה המתאים. ‏**`null` לכל השדה** = אין מה לשלוח (‏`target_ports: null`,
  או — מהגל השני — hello בלי `disks`). הסוכן (‏`resolve_target_drawers` → ‏`$RUN_DIR/drawer_shown`,
  ‏`drawer_shown` ב-`agent/lib/restore/drawerselect.sh`) משווה את מה שנקשר ב-`target_init`
  (‏`bound`: ‏serial|סקטורים|חריץ, ‏#2434) לחריץ שלו כאן: אותו serial **ואותו** גודל
  (‏`size_bytes` = סקטורים × 512) — המגירה נכתבת; אחרת, וגם חריץ שאין לו כאן רשומה או
  שה-serial או הגודל שלו `null`, — היעד נכשל בשמו ("המגירה הוחלפה אחרי שנבחרה") ואינו
  נכתב (עיקרון 5). כך דיסק שנכנס לחריץ שנבחר **אחרי** ה-hello (בזמן המניפסט, ‏`session_stream`)
  אינו נקשר. ‏**שדה חסר או `null`** (שרת מלפני #2448) — לפי החריץ בלבד, כמו קודם; ערך
  שאינו מערך (או ‏jq שנכשל עליו) — ‏`die_local`, לא נכתב דבר. ‏`target_ports` לא השתנה,
  וסוכן ישן מתעלם מהשדה; ‏`schema` נשאר 1. **ובאותו Issue, בלי שדה:** שני דיסקים במכונה
  עם אותה זהות בלי החריץ (‏serial|סקטורים — serial זהה מהמפעל) — כל אחד מהם שהוא יעד
  נכשל בשמו ("אותו מספר סידורי ואותו גודל") ואינו נכתב, כשהתאום כאן עכשיו או היה כאן
  ב-`target_init` (‏`target_unique`, ‏`agent/lib/restore/failmark.sh`, בכל מסלול שעובר
  ב-`assert_target`). ‏serial ריק נספר כזהות; דיסק יחיד בלי serial (בנייה/תלמיד, ‏VM) אין
  לו תאום, והוא נכתב כמו קודם.
- **`session.forecast`** (‏#1843, מוקאפ 07/11, ‏`server/agent/hello_eta.py`) — רק למחשב שיכפול בגל חדר
  **רץ** (`prefix` ‏`ROOM`, `state` ‏`running`); בגל פתוח, בכל תפקיד אחר ובשרת ישן השדה **חסר**.
  ‏`{"ends_at": <epoch שניות>|null, "why": null|"no_history"|"clock"|"no_image_size"|"no_drives"|"error",
  "clock": true|false}` — אותה הערכה כמו `round.forecast` של הקונסולה (‏`learn_eta.wave`,
  ‏`started_at` של הגל + `seconds`), בתשובת ה-hello שעליה המשכפל מתחיל לכתוב, ולכן זמינה לו
  כל הכתיבה ב-`response.json` (הסוכן אינו שולח hello נוסף באמצע משימה). ‏**`ends_at` הוא epoch**
  (הסוכן הוא POSIX sh, ושעונו נקבע מ-`now` של אותו hello — #1447, כך ששניהם על אותו בסיס);
  ‏`null` = אין שעה: ‏`why` אומר למה — ‏`no_history` (אין גל קודם של המשכפל עם אותו מספר מגירות;
  **אין גזירה ממספר אחר**), ‏`clock` (יש הערכה אבל השעון אינו אמין, ראו להלן), ‏`no_image_size` /
  ‏`no_drives` / ‏`error` (ההערכה לא נעשתה; ‏`error` גם כשהחישוב כאן נפל — ה-hello אינו נופל איתו).
  ‏**`clock`** — האם **מותר לצייר שעה כלשהי** על המסך, גם זו שהמשכפל מחשב לעצמו מהקצב שנמדד
  (עכשיו + הזמן שנותר): ‏`true` רק על ראיה חיובית — ‏chrony של השרת אמר `synchronized`
  (‏`timesync.status`, אותו `timesync_status` של מסך הבריאות), בקריאה שאינה ישנה מ-5 דקות;
  מדידה שנכשלה, שלא הוזרקה או שלא נעשתה עדיין היא `false` (עיקרון 5: "לא הצלחנו לבדוק" אינו
  "מסונכרן"). הקריאה נשמרת 60 שניות ותהליכון אחד מרענן אותה, כדי שלא יתחיל `chronyc` לכל hello
  של כל משכפל. ‏**ה-`clock` נקבע גם כש-`why: "no_history"`** — שעה מהקצב אסורה על שעון שלא הוכח,
  גם בלי היסטוריה. ‏**הסוכן** (‏`gui_forecast_record`, ‏`agent/lib/gui/clonergui.sh`) כותב שורה
  אחת בקובץ המצב: ‏`forecast=<0|1>|<epoch או ריק>|<no_history או ריק>` (‏`ends_at` שאינו מספר = ריק;
  שדה חסר, אובייקט שאינו אובייקט, או hello ש-jq אינו קורא = אין שורה). ‏**הגואי** (‏`state.c`
  ← ‏`screens_cloner.c`, ‏`lc_hero_eta` ב-`lcbay.c`; שעון הקיר המקומי של המשכפל, ‏TZ מה-hello):
  שורה שאינה בדיוק בצורה הזו אינה נקראת. ‏**שלושה מצבים**, באותו נוסח כמו `forecastText` של
  הקונסולה: ‏(1) הקצב נמדד (‏`eta_s` של #410) ו-`clock` — "כ-N דק' נותרו" היא **השורה הגדולה** (‏#4643,
  הכרעת נדב 02/12), ומתחתיה השורה הקטנה "צפוי להסתיים ב-<עכשיו + eta>" ואז "לפי הקצב בפועל"; ‏(2) הקצב עוד לא נמדד, יש `ends_at`
  שטרם עבר ו-`clock` — "צפוי להסתיים ב-<ends_at>" / "לפי היסטוריה · הקצב עוד לא נמדד" (אין דקות, ולכן
  השעה נשארת **השורה הגדולה**; דקות לא נגזרות ממנה); ‏(3) הקצב לא
  נמדד ו-`why: "no_history"` — "הזמן שנותר טרם נמדד" ומתחתיה "אין עדיין הערכת סיום (אין היסטוריה)".
  ‏**בלי `clock`** — אין שעה בשום מצב, והמסך הוא "כ-N דק' נותרו" / "הזמן שנותר טרם נמדד" כפי שהיה.
  ‏**כשהזרם עומד** (#2055) **ההערכה נשארת** (‏#3270, הכרעת נדב 14/11): ‏`drawer=` נושא `rate_bps` ‏`0`
  (עומד, נמדד) ו-`eta_s` לפי **הקצב הממוצע של הגל עד עכשיו** (‏`cloner_gui_pace`/`cloner_gui_avg`
  ב-`clonergui.sh`: הבייטים מאז העוגן חלקי הזמן מאז, כולל ההמתנה). ‏`-1` רק כשאין עוגן. המסך מציג את
  השעה עם "לפי הקצב הממוצע (הזרם ממתין)", ובלי `clock` — "כ-N דק' נותרו (הזרם ממתין)". "ממתין לזרם
  מהשרת" לבדו מוצג רק כשאין `eta_s`. בזמן כתיבה צד ההערכה שומר את הגובה של מה שהוא **יכול** לומר
  (‏`LcEta.keep`): עם `clock` — השעה ושתי שורות; בלעדיו — שתי שורות, כדי שזרם שעוצר וממשיך לא יזיז את
  המסך, ומסך קטן (#2849) לא יוותר על שורת מגירה בשביל שעה שלא תצויר. ‏**אין שעה מהיסטוריה, ואין "אין היסטוריה",
  כשהזרם עומד**, בבדיקה שאחרי הכתיבה, ובסיום. ‏`schema` נשאר 1 — סוכן ישן מתעלם מהשדה. **הקונסולה אינה בודקת את שעון השרת**: היא
  מציגה `ends_at` בשעון הדפדפן, גם כשהשרת לא מסונכרן (ממצא צדדי, מחוץ ל-#1843).
- **`session.started_at`** (‏#2980, ‏`server/agent/hello_eta.py`) — באותם תנאים כמו `session.forecast`
  (משכפל, גל `ROOM` **רץ**): ‏`started_at` של הגל, **epoch שניות** — אותה התחלה שממנה `round.elapsed_s`
  של מסך החדר נספר (‏`room._wave_pace`). חסר = לא נאמר (גל פתוח, תפקיד אחר, שרת ישן, או קריאה שנכשלה —
  ה-hello אינו נופל איתה). ‏**הסוכן** (‏`gui_elapsed_record`, ‏`clonergui.sh`) כותב בקובץ המצב
  ‏`wave_elapsed=<עכשיו − started_at>` (שעונו הוא של השרת, #1447); בלי `started_at`, או התחלה שלפני
  השעון שלו — אין שורה. בהפצה ישירה מחשב הבנייה כותב את אותה שורה מ-`round.elapsed_s` של החדר
  (‏`directgui.sh`). ‏**הגואי** (‏`screens_cloner.c`) מציג אריח רביעי "זמן שעבר" ב-`mm:ss`, כמו
  ‏`screens_room.c`; בלי שורה, או אחרי שהכתיבה הסתיימה — "—", לעולם לא מספר שממשיך לרוץ אחרי הסוף.
- **`eta_range_s` בתשובת `POST /api/v1/agent/progress`** (‏#5042, נדב 01/12 "זמן הסיום המשוער מוצג כטווח"; ‏`server/agent/wave_eta.py`) — לחבר בגל חדר שרץ: ‏`{"low_s": N, "high_s": N}`, אותו `round.eta_range_s` שמסך החדר והקונסולה מציגים (‏`room._wave_pace`: `eta_s` של הגל כפול שני מקדמים). חסר = לא נאמר: גל פתוח או שלא רץ, `eta_s` שלא נמדד, תצוגת חדר שלא נבנתה, או שרת ישן — **לעולם לא `{0,0}`**, והדיווח אינו נכשל. תצוגת החדר נבנית פעם אחת ל-3 שניות לכל השרת ומשותפת לכל המשכפלים (‏`WaveEtaRange`). **הסוכן** (‏`gui_eta_range_record`, ‏`directgui.sh`; התשובה נכתבת מחדש בכל דיווח, ולכן דיווח בלי שדה לא משאיר ישן) כותב `wave_eta_range=<low_s>|<high_s>` רק כששניהם מספרים שלמים לא שליליים ו-`low <= high`; בהפצה ישירה מחשב הבנייה כותב את אותה שורה מ-`round.eta_range_s` של החדר שהוא קורא. **הגואי** (‏`screens_cloner.c`) מנסח בשורת "זמן נותר" של המגירות את אותו ניסוח של מסך החדר ("נותרו בערך 12 עד 15 דקות"; הקצה התחתון מעוגל למטה, העליון למעלה), ו**אינו מחשב**: בלי טווח, או כשהסוכן עצמו לא מדד זמן, נשאר המספר הבודד כמו שהיה ("כ-N דק' נותרו" / "הזמן שנותר טרם נמדד"); טווח לעולם לא מחיה זמן שלא נמדד.
- **פס ייצור במסך המשכפל** (‏#3181, המוקאפ המאושר `production-line-mockup-1114`, ‏c1; תבנית 1, "בזמן שיכפול") —
  **רק מה שקיים בפס ייצור**: "אפשר להוציא", "הכנס דיסק" עם השם הבא, והמונה "נכתבו X מתוך Y". המקור הוא
  `production_line` של השרת (סעיפים 3–4, "פס ייצור", ‏PR #3282): בתשובת דיווח ההתקדמות (`$RUN_DIR/progress.reply`),
  ועד התשובה הראשונה — ב-`session.production_line` של ה-hello. ‏**ה-hello מכריע:** בלי אובייקט שם (‏`null`, חסר,
  לא אובייקט) — סבב רגיל, ואין שום רשומה, גם אם תשובה ישנה עוד נושאת את השדה. ‏**הסוכן** (‏`gui_prodline_records`,
  ‏`agent/lib/gui/prodlinegui.sh`, נקרא מ-`cloner_gui_state`) כותב לקובץ המצב: ‏`pline=<written>|<target>|<remaining>|<1|0>`
  (‏1 = יש לסבב שמות: `names` לא ריק או `next_name` מחרוזת; שלושה מספרים שלמים אי-שליליים, אחרת אין שורה);
  ‏`pline_ready=<port>` לכל חריץ ב-`removable`; ‏`pline_insert=<port>|<drawer>|<name>` לכל חריץ ב-`insert` (‏`drawer` לפי
  המיפוי של `disk_drawer`, ‏0 = לא ממופה; `|` ושבירת שורה בשם — רווח). ‏**הגואי** (‏`state.c` ← ‏`screens_cloner.c`,
  ‏`lcbay.c`): בלי `pline=` תקין (‏`written` ≤ ‏`target`) **שום דבר לא משתנה**, גם כשיש `pline_ready`/`pline_insert`.
  עם `pline=`: הכותרת "הכנס דיסק, חכה, הוצא" ומתחתיה "נכתבו X מתוך Y שמות · נשארו Z" (בלי שמות — בלי "שמות"; הודעה על
  דיסק שבוטל או דולג קודמת לה). מגירה `done` שהחריץ שלה ב-`pline_ready` — השורה מקבלת " · נותק בבטחה", ושורה ירוקה
  רגילה מקבלת גם את התג "אפשר להוציא" (בגודל "SMART תקין") והשם בירוק; שורה `done` עם הערה שומרת על התג ועל הצבע שלה.
  חריץ ב-`pline_insert` — שורה בלי צבע: "הכנס דיסק" / "הדיסק הבא יקבל את השם", "ממתין לדיסק", השם הבא גדול במקום
  האחוז, ונורה אפורה. היא תופסת את השורה של הדיסק שיצא מהחריץ, או שורה משלה; ‏**חריץ שהסוכן כותב, בודק או ממתין בו —
  של הסוכן**, ואין עליו "הכנס דיסק" (התשובה של השרת ישנה בשתי שניות). ‏`schema` נשאר 1.
- **המונה של מגירה בגל חתיכות, במסך המשכפל** (‏#3070, ‏`agent/lib/restore/chunkprog.sh`) — ‏`drawer=` שדות 4–5 (`bytes`, `total`) ושדות 7–8 (קצב וזמן שנותר) של מגירה בגל של מנוע החתיכות הם **בבייטים של זרם הנתונים** (סכום `readback_bytes` של המחיצות, ו-`4MiB` לכל חתיכה עמידה, האחרונה בגודלה האמיתי) — ולא בבייטים הדחוסים, שנעמדים על קטע שנדחס לכמעט כלום בזמן שהדיסק כותב (מדוד 13/11: 4,327 חתיכות ב-0.1% מהבייטים הדחוסים, ועוד 4,701 בלי אף בייט). **הדיווח לשרת (#4658, הכרעת נדב 03/12 ו-10/12):** ‏`bytes_written` / ‏`bytes_total` ב-`progress` נשארים דחוסים (שדה לא הוסר), **ונוסף להם זוג** ‏`stream_bytes_written` / ‏`stream_bytes_total` בכל יעד שמנוע החתיכות מזין: אותם בייטי זרם שהמסך מציג, ‏`null` (לא 0) כשאין ל-drawer זוג. אין מפתח = מנוע אחר או סוכן ישן, והשרת מודד את הזוג הדחוס כמו קודם. כשהמפתח קיים, ‏`reports.rate_counters` נותן ל-`recent_bps` ול-`eta_s` את זוג הזרם בלבד, ו-`null` הוא 'לא נמדד' (בלי קצב ובלי ETA), ולא חזרה לדחוס. חלון קצב לא מערבב את שני המונים (`rate_unit` בחותמות השרת). אין `targets/<dev>/stream_total` (מנוע אחר, או מניפסט שלא אומר) — הזוג הדחוס, כמו קודם. **הקונסולה** עדיין מציגה אחוז דחוס למגירה בגל חתיכות, ולכן עומדת על אותם קטעים; היא נשענת על הדיווח הדחוס.
- **רצועת המחיצות במסך המשכפל** (‏#4645, הכרעת נדב 02/12 — כמו `lc_part=` של השיכפול המקומי) — **תצוגה בלבד** (עיקרון 5: שום פסק דין אינו נקרא ממנה). ‏`agent/lib/gui/wavepartsgui.sh` (‏`gui_wave_parts`, נקרא מ-`cloner_gui_state` אחרי רשומות פס הייצור) כותב רשומה לכל מחיצה של המניפסט, לפי הסדר: ‏`wave_part=<idx>|<label>|<fs>|<used>|<size>|<wait|copy|done>|<in>|<total>`. ‏`label` כמו `_lc_part_label` (‏EFI / MSR / Windows / Recovery / Linux / swap / נתונים); ‏`used` = ‏`used_bytes` של המניפסט, ‏`-1` = לא נמדד (#1440), ‏`0` = swap; ‏`size` = ‏`size_bytes`; ‏`in`/`total` = בייטים של **זרם הנתונים** (לא הדחוסים — #3070): ‏`total` = ‏`readback_bytes` של המחיצה (ריק = לא מוזרמת, swap בלבד), ‏`in` = ‏`targets/<dev>/stream.<idx>` של המגירה **האיטית** שעוד כותבת. **מי נספר:** מגירה ב-`writing` — רק היא מחזיקה את הרצועה; מגירה ב-`verifying`/`done` מחזיקה כל מחיצה; `waiting`, `failed`, `skipped`, מבוטלת ונשלפת אינן נספרות. מכאן `done` ("✓ הועברה") רק כשכל מגירה שעוד כותבת מחזיקה את כל הזרם של המחיצה, ואף פעם לא לפי המהירה; ‏`copy` = המחיצה הראשונה שאינה שלמה, כל עוד מגירה כותבת (אחרת `wait` לכולן); מחיצה בלי זרם (swap) היא `done` כשהזרם עבר אותה (מחיצה מאוחרת ממנה `done` או שכבר זזה), אחרת `wait`. ‏**כותבת שאינה מודדת זרם** (אין `stream_total`: מנוע אחר, או מניפסט שאינו אומר `readback_bytes`) — **אין רשומות כלל**, ולא רצועה של "ממתינה" על גל שרץ. אין מניפסט — אין רשומות. **הגואי** (‏`state.c`, ‏`screens_cloner.c`; הציור ב-`lc_parts_strip` של `lcbay.c`, הפונקציה שגם השיכפול המקומי מצייר בה): ‏`all or nothing` — רשומה אחת שאינה בצורה (מספר שאינו שלם, מצב שאינו אחד משלושה, שדות חסרים) מבטלת את כל הרצועה; ‏`in` מתורגם ליחידות של `used` כך שאותו כרטיס מצייר אחוז (`in/total` של הזרם). הרצועה מצוירת בין האריחים לכלוב, **לא** בסיום מוחזק (אין שם אריחים) **ולא** במסך קטן (‏`H < 700`, כמו השיכפול המקומי); מילת המחיצה שהסתיימה היא "✓ הועברה" (בשיכפול המקומי "✓ הועתקה"). ‏**קליטה במחשב הבנייה** (‏#4645, פרוסה 3): ‏`gui_capture_parts` (אותו קובץ, נקרא מ-`gui_state` של `guistate.sh`) כותב את אותן רשומות מ-`task.estimate.partitions` של `/api/v1/agent/state`: ‏`reading` = `copy` עם `in` = ‏`done_bytes` מתוך `total` = ‏`used_bytes`; ‏`waiting`/`shrinking` = `wait`; ‏`done` = `done`; ה-swap (נרשם ואינו נקרא) `done` רק כשכל שאר המחיצות `done`, ‏`used` שלו 0 ו-`total` ריק; ‏`used_bytes: null` = ‏`-1`. טבלה שאינה בצורה (מצב לא מוכר, מספר שלילי או שאינו שלם, שדה חסר) — אין רשומות. הגואי (‏`screen_progress`, ‏`screens_capture.c`) מצייר את הרצועה מתחת לאריחים, "✓ הועברה", ולא ב-`H < 700`. **שורת המגירה** (‏#4645, המוקאפ המאושר 17/10 מסך 2): אחרי רשומות הרצועה `gui_wave_parts` כותב `drawer_part=<dev>|<idx>` לכל מגירה שעוד כותבת ויש לה מחיצה שאינה שלמה — המחיצה הראשונה (לפי סדר המניפסט) שה-`stream.<idx>` שלה קטן מ-`readback_bytes`; מגירה שמחזיקה הכול, או שאינה כותבת, בלי רשומה. הגואי (‏`state.c` → `Drawer.part`, ‏`screens_cloner.c`) אומר בשורה שלה "כותב מחיצה 3 · Windows · 68 MB/s" (השם מרשומת הרצועה); בלי רשומה, או עם מספר שאינו מחיצה ברצועה — "כותב · 68 MB/s" כמקודם. **הפצה ישירה ממחשב הבנייה** אינה כותבת רשומות אלה (המגירות שלה מגיעות מ-`GET room`, שבו אין מחיצות — ראו #4645). ‏`schema` נשאר 1.
- **`cloner_beep`** (‏#1967, ‏#2067) — **רק במשכפל ובמחשב הבנייה** (‏`role: "cloner"` או
  `"build"`; בכל תשובה אחרת השדה חסר). ‏`false` רק כשההגדרה `cloner_beep` היא `"false"`;
  ברירת המחדל `true`. המתג האחד מכבה את כל הצלילים בשני התפקידים (‏`agent/lib/core/roundbeep.sh`:
  הצלחה, כשל, ניתוק רשת, הרשת חזרה, מגירה נשלפה — מוקאפ 08-beep-2067) דרך pcspkr.
  ‏**חסר = דלוק** (שרת ישן), ורק `false` מכבה.
  ‏**ב-USB (‏#2131) אין שרת:** ‏`usb_answer` כותב `ui.cloner_beep` ל-`response.json` מתוך
  ‏`cloner_beep` ב-`settings.json` של הדיסק-און-קי (מסך ההגדרות שלו), ואותו `roundbeep.sh` קורא
  אותו — בלי טבלת מנגינות שנייה. ‏netlost/netback אינם חלים: אין רשת.
- **`require_login: false`** בסבב פתוח — זה מה שחוסך 29 הקלדות סיסמה. הערך תלוי-רשת: ‏hello שהתקבל על כתובת מקומית שאינה כתובת וילן ההפצה מקבל `require_login: true` תמיד — גם בסבב פתוח וגם כשההגדרה `recovery_require_login` כבויה. הכתובת נלקחת מהחיבור עצמו (‏`scope["server"]`, כמו ב-#39), ולא מכותרת `Host`. אין כאן שינוי מבנה — רק סמנטיקה של הערך.

- **`iso_boot: {"id": "iso_xxxxxx"}`** (#404) — מופיע **רק בתשובה שמגיעה לתפריט ה-GRUB**, ורק כשיש למחשב הזה בקשה חד-פעמית מהקונסולה (`POST /api/console/iso-boot`, מנהל בלבד), היא עוד בתוקף (15 דקות), ה-ISO קיים ושלם ויש בו רשומת אתחול (El Torito), וקובץ ה-iPXE של המחשב נמצא בתיקיית ה-boot (`ipxe.efi`; למשכפל, שהוא Legacy BIOS, `ipxe.lkrn`). ה-iPXE כללי ונושא את פורט ה-`/boot` שנבנה לו (`boot_port=` ב-`ipxe.build-info` לצדו); כשהוא שונה מ-`--boot-port` של השרת, או שהקובץ אינו אומר, הבקשה נדחית בגלוי (סיבה בעברית ב-`GET /api/console/iso-boot`, 400 ב-POST). ארבעת קבצי ה-iPXE מוצהרים בסעיף `ipxe` של `deploy/boot-payload.json` (עוגן האמון, sha256 לכל קובץ) ושרת שמשודרג מוריד אותם מה-Release ומאמת מולו. משמעותו למחולל התפריט: ערך ה-ISO ראשון (`# decision: iso-boot`), אחרי משימה וסבב (הם קודמים תמיד) ובלי כששומר הלולאה ירה. השרת "מפעיל" את הבקשה ברגע שהוא מציב את המפתח: הבקשה לא תוצב שוב, ורק ה-MAC הזה רשאי למשוך אחר כך מ-`/boot/ipxe?mac=` (תסריט iPXE) ומ-`/boot/iso/<id>.iso?mac=` (עם `Range`), למשך שעה. כל תנאי שלא התקיים משאיר את התשובה כמו היום, והבקשה נשארת `failed` עם סיבה (`GET /api/console/iso-boot`) ושורת `iso_boot_refused` ביומן. הסוכן אינו רואה את השדה, ו-`schema` נשאר 1. הקובץ שמוטמע ב-iPXE בבנייה: `boot.iso_serve.embed_script(boot_base)`. **הקונסולה (#404, מוקאפ 21):** `GET /api/console/iso-boot` מחזיר `{"requests": [...], "now": <שעון השרת, שניות>}`; כל בקשה נושאת `mac`, `iso`, `state` (`pending` / `armed` / `failed` / `expired` / `done` / `cancelled`), `reason`, `expires`, `armed_until` ו-`at` (מתי נכשלה, או `null`). הספירה לאחור של 15 הדקות מחושבת מול `now` ולא מול שעון הדפדפן, ובקשה שנכשלה לפני יותר משש שעות אינה מוצגת. רשימה שלא נקראה אינה "אין בקשות".
- **`boot_guard: "exhausted"`** — מופיע **רק בתשובה שמגיעה לתפריט ה-GRUB**, ורק כשהשרת כבר שלח את המכונה הזו לסוכן יותר מ-`ATTEMPT_LIMIT` פעמים (שלוש, ‏`server/agent/bootguard.py`) עבור אותה עבודה (‏`session:<id>` או `task:<id>`) והיא חזרה בכל פעם. משמעותו למחולל התפריט: **התעלם מ-`task` ומ-`session` והגש דיסק מקומי** (‏`# decision: boot-loop-guard`), בלי לשנות את התצוגה שנגזרת מהתפקיד — מחשב הבנייה עדיין מקבל תפריט גלוי, וה-ESC לשחזור נשאר. השדה נולד ב-#75: `die_local` בסוכן מסתיים ב-`reboot -f`, ותפריט של סבב פתוח מחזיר `default=imagesrv` עם `timeout=0` — כלומר לולאת אתחול אינסופית. אתחול הוא לא ירידה לדיסק אלא תקווה לירידה לדיסק; הראיה החיובית היחידה שקיימת היא של השרת, שהוא זה שמגיש את התפריט. **הסוכן אינו רואה את השדה ואינו מגיב לו** — הוא מגיע רק במסלול התפריט, ושדה לא מוכר נזנח ממילא, ולכן `schema` נשאר 1. מחשבי שיכפול אינם נספרים: אין להם הקשר תחום בזמן ואין להם דיסק מקומי לרדת אליו (‏#17).

- **`unregistered_screen: true`** (‏#1802, הכרעת נדב 19/10) — מופיע **רק בתשובה שמגיעה לתפריט ה-GRUB**, רק עם `known: false`, ורק כשבקשת התפריט התקבלה **על כתובת ההפצה** (‏`hello.on_deploy_vlan`: ‏`scope["server"]` שווה למארח של `server_base` — ראיה חיובית; כל ספק = בלי הדגל). משמעותו למחולל התפריט: **ערך הסוכן הרגיל** (‏`# decision: unregistered-screen`, ‏`timeout=0`, ‏initramfs גרפי כשיש, שורת קרנל נקייה — בלי `imagesrv.mode`), והסוכן מציג את `ui_unknown` ונשאר עליו. השרת רושם את ההגשה ב-`boot_attempts` בהקשר `unregistered-screen` (‏`server/agent/unknown_screen.py`). **כשההגדרה כבויה — בכל אתחול** (‏#1802, נדב 04/11; עד אז "פעם אחת בחלון" ועלייה לבד אחרי 10 שניות). **כשהיא דלוקה (N)** — פעם אחת בחלון של N + `WINDOW_SECONDS` (600) שניות (`window_seconds`); בקשת תפריט בתוך החלון מקבלת `unregistered_autoboot` במקום הדגל. כתיבה שלא נקראה בחזרה = בלי דגל (כמו היום: ‏UEFI לדיסק, ‏BIOS לעצירה של #345). ‏hello של אותו MAC בתוך החלון אינו נספר ב-`agent_loops` (‏#112): השרת עצמו שלח אותו.
- **`unregistered_autoboot: true`** (‏#1802, נדב 04/11) — **רק בתשובה שמגיעה לתפריט ה-GRUB**, רק עם `known: false`, על כתובת ההפצה, ורק כשההגדרה `unregistered_autoboot_seconds` דלוקה והמסך כבר הוגש ל-MAC הזה בתוך החלון. משמעותו למחולל: ‏`# decision: unregistered-autoboot` — אותו קובץ של ערך הסוכן (ערך הסוכן וערך הדיסק, ‏`timeout=0`), ועוד שורה אחת: `if [ "$grub_platform" = "efi" ]; then set default=local; fi`. כלומר **‏UEFI עולה מהדיסק** (‏`try_local`), ו-**BIOS מקבל שוב את הסוכן — שוב המסך**, לעולם לא את הדיסק. השרת אינו יודע מה הפלטפורמה; ‏GRUB יודע, ולכן ההבחנה בקובץ. הפעלה מחדש ב-F2 בתוך החלון (ב-UEFI, כשההגדרה דלוקה) עולה גם היא מהדיסק. בשום קובץ אין `chainloader +1`: ‏`try_local` ב-BIOS נשאר העצירה של #323/#345.
- **`answer_failure_screen: true`** (‏#2666, הכרעת נדב 07/11) — מופיע **רק בתשובה שמגיעה לתפריט ה-GRUB**, רק כשהמחולל אינו מבין את התשובה (‏`schema` שאינו מספר שלם או גבוה מ-1 — ‏`grub_menu.ANSWER_FAILURE_CODES`), ורק כשבקשת התפריט התקבלה על **כרטיס שהשרת מפיץ בו אימג'ים** (‏`hello.serves_images` — היום כרטיס ההפצה בלבד, ראיה חיובית כמו `unregistered_screen`; כרטיס כיתות מפיץ ב-v2 ייכנס שם, לשני המסכים יחד). משמעותו למחולל: **ערך הסוכן הרגיל** (‏`# decision: answer-failure-screen`, ‏`timeout=0`, ‏initramfs גרפי כשיש, שורת קרנל נקייה — בלי `imagesrv.mode`). הסוכן מקבל ב-hello את אותה תשובה, ‏`decide` מחזירה `bad_answer`, ו-`die_local` מציג את מסך הכישלון עם הסיבה ("המחשב לא הבין את תשובת השרת") וכפתור "אתחל עכשיו"; לא נכתב דבר לדיסק. **התקציב הוא זה של #75** (‏`bootguard.ATTEMPT_LIMIT`, שלוש הגשות): השרת סופר ב-`boot_attempts` בהקשר `answer-failure` (‏`server/agent/answer_failure.py`), ובבקשה הרביעית הדגל אינו ניתן — כלומר `bad-schema`, הדיסק המקומי. המונה **תחום בזמן**: שקט ארוך מ-`WINDOW_SECONDS` (600) בין שתי בקשות מתחיל תקציב חדש, וכל בקשה (גם מעבר לתקציב) מחדשת את החלון — לולאה רצופה נשארת בדיסק. ספירה שלא נקראה בחזרה = בלי דגל (עיקרון 5). **בלי הדגל — כמו היום:** רשת שהשרת לא מפיץ בה, כל ספק, בקשה שזהותה לא אומתה (#2411) והבדיקה העצמית (#976) עולים מהדיסק בלי מסך. תשובה שאינה אובייקט (`bad-answer`) אינה יכולה לשאת דגל ונשארת בדיסק; ה-resolver של השרת תמיד מחזיר אובייקט. ‏`schema` נשאר 1: הדגל אינו חלק מממשק 3 אלא מהמעטפת של מסלול התפריט, והסוכן אינו רואה אותו.

- **`memtest: true`** (‏#2232, הכרעת נדב 01/12) — מופיע **רק בתשובה שמגיעה לתפריט ה-GRUB**, רק למכונה **רשומה** שביקשו לה בדיקת זיכרון באתחול הבא, ורק כשאין לה משימה או סבב עובר (עבודה של הסוכן קודמת, והבקשה נשארת). משמעותו למחולל: **ערך אחד** `memtest` (‏`# decision: memtest`, ‏`timeout=0`, חבוי) ובו שני מסלולים לפי `$grub_platform` — UEFI: `chainloader (http,…)/boot/memtest.efi`, ‏BIOS: `linux16 (http,…)/boot/memtest.bin`; ההבחנה היא ב-GRUB ולא בשרת. שלושה ניסיונות, ואז הדיסק המקומי (במשכפל — עצירה, אין לו דיסק). שורת קרנל אין (עיקרון 2). **פעם אחת:** השרת מוריד את הבקשה (`settings`, ‏`memtest_next:<mac>`) לפני שהוא נותן את הדגל, ונותן אותו רק אם ההורדה נקראה בחזרה; בקשה פוקעת אחרי שעה. הדגל ניתן רק כש-`memtest.efi`, ‏`memtest.bin` ו-`memtest.sha256` (פורמט `sha256sum`) בתיקיית האתחול ותואמים — אחרת בלי דגל והבקשה יורדת עם שורת יומן (‏`server/agent/memtest.py`). **הקבצים מגיעים לשרת** מהבנייה המקומית (`tools/boot-payload-build.sh`, מחבילת דביאן) או, בשרת שמותקן/משודרג מ-Release, מנכסי ה-Release של התג: ה-manifest החתום (`deploy/boot-payload.json`) מצהיר בסעיף `memtest` על ה-sha256 של שלושת הקבצים, `release-sign.sh` עוצר Release שלא מצהיר עליהם (בנייה עם `--require-memtest`), ו-`deploy/memtest-release.sh` (צעד של `server-upgrade.sh`) מוריד, מאמת מול ה-manifest, קורא את העותק בחזרה ורק אז מחליף. אינו נספר בתקציב של #75.

### `task` — הוראה ישירה למכונה אחת

סבב מופנה לקבוצה; משימה מופנית למכונה מסוימת. שני סוגים: `capture` (קליטה
לספרייה) ו-`direct_send` (‏#715, למטה). הראשון:

```json
"task": {
  "id": "tsk_4b1e",
  "type": "capture",
  "disk": "sda",
  "disk_serial": "S4EVNX0N123456",
  "image_id": "img_9d2c11",
  "name": "Office 2024 — סטנדרט",
  "description": "האימג' הנפוץ ביותר",
  "folder": "אופיס"
}
```

- **משימה גוברת על סבב.** מכונה עם `task` לא תצטרף לסבב באותו אתחול.
- **`type` לא מוכר → מתעלמים מהמשימה** ומתנהגים כאילו `task: null`, כלומר
  דיסק מקומי. סוכן ישן מול שרת חדש עולה רגיל, לא נתקע.
- **`disk`** נבחר בקונסולה מתוך הדיסקים שהמכונה דיווחה ב-`hello` (סעיף 2),
  ולכן השרת יודע מה יש שם. הסוכן מוודא שהדיסק עדיין קיים לפני שהוא קורא.
- **`disk_serial`** (‏#1901) — ה-`serial` שה-hello האחרון של המכונה דיווח על
  `disk` **בזמן ההזמנה** (‏`tasks.disk_serial`, ‏`capture._reported_serial`), כלומר
  הדיסק שהמפעיל ראה ובחר. ‏`null` = לא ידוע (הדיסק לא דווח, או דווח בלי serial).
  סדר `sda`/`sdb` מתחלף בין אתחולים, וה-sha256 מאמת את מה שנקרא ולא את מה
  שנבחר — לכן הסוכן (‏`capture_identity_reason`, ‏`agent/lib/capture/capturegate.sh`)
  **מסרב לפני שהטבלה נקראת** כשה-serial של `/dev/<disk>` שונה ("‏/dev/sda אינו
  הדיסק שנבחר: בהזמנה מספר סידורי A, עכשיו B"). ‏`null` מותר רק כשבמחשב דיסק
  אחד; עם יותר — "לא ניתן לוודא", לא ניחוש לפי השם. ‏`direct_send` נושא את
  אותו שדה מאז #1955 (‏`direct.open_direct_round` שומר אותו מאותו `_reported_serial`), והסוכן
  (‏`directsend.sh:direct_send_task`) מעביר אותו ל-`capture_disk` — הסירוב לפני
  הדאטגרם הראשון.
- **שערי המקור לפני הבייט הראשון** (‏`capture_source_reason`, ‏#1808/#1900):
  חבר במערך RAID (סעיף 2, `raid_member`) או בדיקה שלא רצה — סירוב; מקור 4Kn
  (סקטור לוגי ≠ 512) — סירוב בשמו, כי השרת מקבל רק מניפסט של 512; ומחיצה
  שמערכת הקבצים שלה אינה ב-`CAPTURE_FILESYSTEMS` — סירוב **לפני בדיקת המקום**.
  הרשימה היא התאום של `server/library/images.py:FILESYSTEMS` (טסט משווה): ‏`ntfs`,
  ‏`vfat`, ‏`ext4`, ‏`btrfs`, ‏`xfs` (‏#3415 — `partclone.xfs`; עד אז נדחה), ‏`swap`, ‏`unknown` (‏MSR/raw — ‏dd תקין), ‏`BitLocker` (‏#1840 — גולמי), ‏`LVM2_member` (‏#3627 — ראש ה-PV גולמי, וכל LV זרם נוסף; מבנה המניפסט ב-`interfaces-image.md`). ‏LUKS,
  ‏ext2/3, ‏exFAT ו-ReFS נקלטו עד כאן במלואם ונדחו רק
  ב-`finish_capture`. ‏BitLocker — עד #1840 הסירוב של #671 בשמו; מאז נקלט גולמי (`fs: "BitLocker"`, למעלה), ורק בדיקה שלא רצה (`dd`/`tr`/`grep` נכשלו) מסרבת.
- **המשך ברמת מחיצה** (‏#5001, `server/library/capture_resume.py`): משימה שנשתקה (`silent_tasks`) שומרת את המחיצות **השלמות** (קובץ + `.upload-sha256` שהשרת כתב בסוף העלאה, וקריאה חוזרת שהסכימה איתו) ב-`.resume-<mac>-<hash של tasks.disk_serial>` ל-`RESUME_TTL_S` (12 שעות); כשל אחר (אימות, מקום, ביטול) מוחק הכול, ומשימה בלי סידורי אינה שומרת. `GET /api/v1/capture/<task>/resume` מחזיר `{"have": ["<קובץ> <sha256>"]}` לפי ה-MAC והסידורי של המשימה, ו-`POST /api/v1/capture/<task>/resume/<קובץ>?sha256=<hex>` מאמץ מחיצה רק כש-sha256 של הסוכן, הרשומה וקריאה חוזרת של הקובץ שווים: `{"adopted": true, "bytes": N}` או `{"adopted": false}` (והקובץ נמחק). הסוכן (`capture_resume_load`/`capture_resume_adopt` ב-`capturesink.sh`) קורא ודוחס מחיצה כזו כרגיל ולא שולח אותה; כשל באימוץ = הקליטה נכשלת בשם. יומן: `capture_resume_kept`, `capture_resumed`.
- **`image_id`** מוקצה מראש בשרת, כדי שהעלאת הקבצים תדע לאן ללכת ושהיומן
  יוכל להצביע על האימג' עוד לפני שהוא הושלם.
- **`token`** — אסימון המשימה (‏48 תווי הקסה, ‏#530). נמסר **רק כאן**,
  ורק למכונה שה-MAC שלה תואם; הקונסולה אינה רואה אותו ביצירת המשימה.
  כל כתיבה על המשימה חייבת להחזיר אותו בכותרת `X-Imagesrv-Task-Token`:
  ההעלאות ב-`/api/v1/capture/<task_id>/…` **וגם דיווח ההתקדמות** של
  המשימה ב-`/api/v1/agent/progress` (‏#855, סעיף 4). הסוכן שומר אותו
  ב-`TASK_TOKEN` ומצרף אותו בשני המקומות.
- המשימה נמחקת בשרת ברגע שדווח `done` — אחרת המכונה תקלוט בלולאה.
  ‏**`verifying` (‏#1470) אינו מצב פתוח:** מהרגע שהמניפסט התקבל (‏202) ה-hello
  כבר אינו מוסר את המשימה, אסימון המשימה אינו פותח אותה, והדיווח הסופי של
  הסוכן מקבל `not_open` — בדיוק כמו אחרי `done`. מחשב הבנייה פנוי למשימה הבאה
  בזמן שהשרת עדיין מאמת.

#### `direct_send` — מחשב הבנייה משדר מהדיסק שלו (‏#715)

הפצה ישירה למחשבי השיכפול **בלי שהאימג' נכתב בשרת** (הכרעת נדב 12/09).
השרת נשאר המתזמר היחיד — סבב חדר עם `source.kind = build_disk` (ראו
"סבב חדר השיכפולים") — ומחשב הבנייה מקבל, במקום קליטה, משימה שאומרת
"אתה המקור":

```json
"task": {
  "id": "tsk_4b1e",
  "type": "direct_send",
  "disk": "sda",
  "image_id": "live_9d2c11a0",
  "name": "01:sda",
  "token": "…",
  "direct": {
    "session_id": "ses_a91f",
    "session_state": "open",
    "receivers": 2,
    "operator_wait": 0,
    "target_bytes": 256060514304,
    "target_name": "דיסק 5 במחשב משכפל-2"
  }
}
```

- **`image_id`** — מזהה **חי** (`live_` + 8 ספרות הקסה), לא אימג' בספרייה:
  זה מה שהמקבלים מבקשים ב-`GET /api/v1/images/<image_id>/manifest`, והשרת
  עונה עליו מהמניפסט שמחשב הבנייה דיווח (למטה). **המקבלים אינם משתנים** —
  `restore.sh` אינו יודע מי משדר.
- **`direct.session_state`** — מצב הגל (‏`open` / `running` / `closed`).
  מחשב הבנייה **אינו משדר** לפני `running`: השרת מתחיל את הגל כשהמגירות
  שנבחרו מכסות את היעד או בלחיצת "שלח עכשיו", בדיוק כמו סבב מספרייה.
  ‏`receivers` = כמה מכונות בגל עדיין **חיות** — לא במצב סופי (‏#1432,
  ‏`live_count`). גל `running` בלי אף חבר חי **ובלי** חבר שסיים
  (‏`done`/`partial`) נכשל ב-hello עצמו (‏`session_state: failed`); אפס
  חיים כי מישהו סיים הוא גל שנכתב וממתין לדופק שיסגור אותו, ונשאר
  ‏`running` (‏#1613). עד #3173 נגזר מכאן גם `min_receivers` של `udp-sender` (ועם `direct_finished`
  של ה-hello, #1952); שניהם הוסרו.
- **`direct.operator_wait`** (‏#1581) — כמה חברים בגל עומדים **עכשיו** על
  שאלה למפעיל (‏`net_devices.prompt`, סעיף 2), חיים ובתוך התקרה —
  ‏`prompt_hold.waiting_in_wave`, אותה שאילתה ואותן תקרות שבהן מנוע החתיכות מחזיק
  מעבר (‏#2202, סעיף 7); חבר שעבר את
  ‏`ASK_HOLD_MAX_SECONDS` משתחרר מהגל (‏`prompt_hold_expired`) ואינו נספר.
  ‏`0` כשהגל אינו `running`. המקור אינו מתחיל את הגל כל עוד הערך אינו 0
  (‏`direct_wait_running` → `direct_operator_wait`, ‏`agent/lib/capture/directsend.sh`). ההמתנה
  לאדם אינה נספרת כ"אף מחשב לא הצטרף". שדה חסר (שרת ישן) או ערך שאינו מספר — כמו `0`: ההתנהגות
  שלפני #1581.
- **`direct.engine`, `direct.chunk`** (‏#3161) — מה שמנוע החתיכות מוסיף
  (`directchunk.DirectChunks.task_fields`); ראו "הפצה ישירה במנוע החתיכות" בסעיף 7. הפצה ישירה היא
  חתיכות בלבד: מקור שאינו מקבל `engine: "chunk"` כשהגל רץ נכשל בשמו ואינו שולח דבר (`directsend.sh`),
  ומקור שלא העלה אינדקסים — הגל נכשל בשמו (`DirectChunks.refusal`). הקצב נבחר בשרת
  (‏`drive_rates.decide(direct=True)`, הגג `chunk.max_bitrate`) ומגיע למקור כ-`chunk.order.kbps`.
  **עד #3173** כאן היה `direct.multicast` — הדגלים של `udp-sender` (‏`portbase`, ‏`min_receivers`,
  ‏`max_wait`/`max_wait_later`, ‏`start_timeout`/`start_timeout_later`, ‏`retries_until_drop`,
  ‏`max_bitrate`); הוא הוסר.
- **`direct.target_bytes` / `direct.target_name`** (‏#3942) — המגירה **הקטנה
  ביותר** מבין אלה שנבחרו לסבב (`target_slots`), בבייטים כפי שהמשכפל דיווח
  ב-hello (‏`disks[].size_bytes`), ושמה כפי שהמפעיל קורא אותו ("דיסק 5 במחשב
  משכפל-2"); ‏`server/rounds/direct.py:target_floor`, מהמלאי של הרגע בכל
  hello. הסוכן מעביר אותם לקריאה הראשונה כ-`CAPTURE_TARGET_BYTES` /
  ‏`CAPTURE_TARGET_NAME`: הזנב של #1202 (‏`_shrink_direct_target`,
  ‏`shrinkplan.sh`) מסיים את הפריסה `SHRINK_TAIL_BYTES` לפני סוף **המגירה**
  כשהיא קטנה מדיסק המקור — החסר נלקח מהמחיצה האחרונה שיש בה מקום, על העותק
  בזיכרון ואחרי אותו "כווץ ושלח" — ופריסה שעדיין גדולה ממנה (אין מקום לכווץ,
  לא אושר, אין עותק) **מסורבת בשער החמישי** (סעיף 1, `target_floor_bytes`)
  לפני ה-partclone הראשון, עם שם המגירה ושלושת המספרים. עד #3942 איש לא הציב
  את הרצפה: מקור 500GB מול מגירת 256GB נקרא עשר דקות ונפסל רק במשכפל (ברזל
  20/11, ‏`room_13e6b4ec`). **‏`target_bytes: null` = מגירה שנבחרה לא דיווחה
  גודל** (או סבב בלי בחירה) — **לא** "אין מגבלה" ולא הקטנה מבין האחרות
  (עיקרון 5): ‏`target_name` אומר איזו, שורת היומן `room_open_direct` נושאת
  ‏`target_bytes=unknown (<שם>)`, והסוכן כותב ביומן שלו שהפריסה לא נבדקה מולה;
  הפריסה נבדקת אז מול דיסק המקור בלבד, וכל מגירה בודקת את עצמה (`disk_fits`).
  שדה חסר (שרת ישן) — כמו `null`. כשהרצפה ידועה, שורת היומן נושאת `target_bytes=<N>`.
- **סדר הפעולות בסוכן:** (1) **קריאה ראשונה** — ‏`capture_disk` עם
  ‏`CAPTURE_SINK=discard`: אותם שערים כמו קליטה (‏GPT בלבד, מהובר #651,
  ‏BitLocker #671), אותו מניפסט, ואף בייט אינו מועלה; **היא קוראת כל מחיצה פעמיים**: חיתוך ואינדקס (`partclone | chunkcut`), ואחריהם קריאה חוזרת (`fanout --readback -x`) שמחשבת את `readback_xxh64` של המניפסט החי, כי לשרת אין אימג' שממנו אפשר לגזור את הרשימה (#1805, #2218); (2) ‏`PUT
  /api/v1/direct/<task_id>/manifest` (עם `X-Imagesrv-Task-Token`) — המניפסט
  בלבד, אחרי שהאינדקס, פריים הראש ורשימת ה-BLAKE3 של כל מחיצה בזרם כבר הועלו (`direct_chunk_offer`,
  ‏`PUT …/index|head|b3/<n>`, סעיף 7); (3) המתנה ל-`session_state = running`; (4) **קריאה לכל הזמנה**
  של המנוע (`task.direct.chunk.order`: מעבר, או השלמה עם רשימת חתיכות): ‏`partclone | chunkcut | fanout
  (sha256, מונה) | chunkcast send --stdin` (‏`agent/lib/capture/directchunk.sh`). מעבר "נשלח" רק כשכל שלב
  יצא 0 **וגם** ה-sha256 של מה שנקרא הוא של המניפסט: דיסק שהשתנה בין הקריאות נכשל **במקור**, בשמו, ולא
  כסבבי השלמה בכל מגירה בחדר. **שתי קריאות לכל מחיצה בגל שאינו צריך השלמה, בכוונה** (הספירה היא של הקוד, `tests/test_direct_read_count_3843.py`; מדידה על הדיסק עוד לא הופרדה לפי שלב, #3843; עד #4756 היו שלוש: קריאה חוזרת של המחיצה רק בשביל רשימת ה-readback של המניפסט החי, שנגזרת עכשיו מהאינדקס שנחתך בקריאה הראשונה): המקבלים צריכים את המניפסט ואת האינדקס
  **לפני** הזרם, ולכן הם נבנים בקריאה הראשונה; ‏`chunkcast send` מסרב לזרם שהפריימים שלו אינם במקום
  שהאינדקס של הקריאה הראשונה קבע.
- **דיווח התקדמות** (סעיף 4): ‏`task_id` + אסימון, יעד אחד = דיסק המקור.
  ‏`state` העליון: ‏`capturing` בקריאה הראשונה, ‏`waiting` בהמתנה לגל,
  ‏`sending` בשידור, ואז `done` / `failed`. בשידור `bytes_total` הוא
  ‏`total_compressed_bytes` מהמניפסט החי — יש מכנה, בניגוד לקליטה.
- **`done` של המשימה** נקבע מהדיווח הסופי של הסוכן (‏`state: done`) — רק
  למשימת `direct_send`; בקליטה `done` נקבע מקבלת המניפסט. המשימה **נסגרת
  גם** כשהסבב נעצר מהקונסולה (‏`cancelled`), והסוכן שרואה ב-hello משימה
  שאינה שלו, או `session_state = closed`, אינו משדר.
- **דיסק המקור לעולם אינו נכתב.** אין כאן `sgdisk`, אין `mkswap`, אין
  ‏`ntfsfix`; שתי הקריאות הן `partclone -c` ו-`ntfs-3g -o ro` (שער #651).
  הכיווץ של #87 אינו רץ כאן; הזנב של #1202 נלקח על עותק בזיכרון בלבד
  (‏#1171) — ראו סעיף 1.

### פתיחת סבב מהתחנה (זרימה 13.3)

> **הכרעת נדב 11/10:** כש-`capabilities.classrooms()` כבוי (v1) שלושת
> הנתיבים למטה (`groups`, ‏`groups/<id>/machines`, ‏`POST sessions`) עונים
> ‏`409` `{"ok": false, "error": "כיתות אינן במהדורה זו (v2)", "code":
> "classrooms_off"}` — לפני כל שומר אחר, גם כש-`class_deploy_enabled` דלוק.
>
> **#3173:** גם כש-`classrooms()` דלוק, `SessionStore.open` דוחה כל סבב `multicast` שהקבוצה שלו
> אינה `grp_CLONERS` — לפני החריץ, לפני WoL ולפני כל כתיבה — ב-`SessionError` "סבב כיתה יגיע בגרסה 2"
> (`sessions.CLASS_ROUND_V2`): ‏`409` ב-`POST /api/v1/agent/sessions` (`session_conflict`) וב-`POST
> /api/console/sessions`. לסבב כיתה אין מקלט: הוא רץ בשולח הישן שהוסר. סבב כיתה `open` שנשאר מלפני
> השדרוג ומגיע ל-`running` נכשל באותה הודעה (`app.on_running`). בסוכן, תחנה שאינה משכפל שקיבלה סבב
> נכשלת בשמה לפני כל כתיבה ("a station restore over the network arrives in version 2 -- nothing
> written") ומדווחת `failed`.

- **`GET /api/v1/agent/groups`** — רשימת הכיתות לתפריט התחנה:
  `[{"id":"grp_LAB1","label":"כיתה LAB1 חומרה","machines":30}]`. כיתות בלבד.
- **`GET /api/v1/agent/groups/<id>/machines`** — מחשבי הכיתה לחלון בחירת
  המחשבים: `[{"mac":"b4:2e:99:07:1a:c4","name":"05"}]`, ממוינים לפי סיומת.
  המסך מציג שמות; ה-MAC הוא המזהה שחוזר לשרת.
- **`POST /api/v1/agent/sessions`** — פתיחה. הגוף:
  `{"username","password","mac","group_id","image_id"}`. שם וסיסמה של
  משתמש קונסולה (גם deploy) — פתיחה תמיד מזדהה, גם כשההצטרפות חופשית.
  הגוף נשלח מ-stdin ואינו נכתב לקובץ בסוכן: הוא נושא סיסמה, ו-`$RUN_DIR`
  יושב על מכונה שעומדת בכיתה (#96).
- **שני סירובים, שני קודים.** סיסמה שגויה → `401` עם `bad_login`;
  תפקיד שאינו רשאי לפתוח סבב → `403` עם `role_not_allowed`. הרשאים הם
  `admin` ו-`deploy` — רשימת-היתר מפורשת, כדי שתפקיד שיתווסף בעתיד לא
  יקבל את הזכות הזאת בשתיקה (#94).
- **ושלישי (‏#880):** ההגדרה `class_deploy_enabled` כבויה (ברירת המחדל
  של v1) → `409` עם `class_deploy_disabled` והסיבה "הפצה לכיתות כבויה
  (v1 מהדורת שיכפול)", ורישום `class_deploy_refused` ביומן. ‏#1282: נבדק
  **לפני** הסיסמה — סיסמה נכונה ושגויה מקבלות אותה תשובה, אחרת נתיב
  שאין מאחוריו פתיחה היה בודק סיסמאות. חל על ה-endpoint הזה בלבד —
  ‏`POST /api/console/sessions` (הקונסולה ומסך הכיתות שלה) אינו מושפע.
- **‏#1282: אותו שער סיסמה כמו `/agent/login`** (`api.agent_credentials`),
  כאן וב-`/agent/pulls`: ‏`login_guard` (‏`429` `login_delayed` אחרי 5
  כשלונות — או 50 מכל הכתובות לחשבון (#2443) —, ‏`403` `login_locked` אחרי 10) ומשתמש שחייב להחליף סיסמה →
  ‏`403` `password_change_required`.
- **`macs` (רשות)** — רשימת MAC לבחירת מחשבים: הסבב מיועד רק להם.
  רק הנבחרים מוערים ב-WoL ורק הם מצטרפים; מחשב שלא נבחר ועולה ב-PXE
  מקבל `session: null` — דיסק מקומי, כאילו אין סבב. בלי השדה — כל
  הכיתה, וזו ההתנהגות הקודמת בדיוק.
- **`expand_partition` (רשות)** — ראו `session.expand_partition` בסעיף 3.
  ‏`POST /api/console/sessions` (פתיחה מהקונסולה או ממסך התחנה, אותו
  cookie — `station.classes.js`) מקבל אותו; `POST /api/v1/agent/sessions`
  שלמעלה **עדיין לא** — ומקבל תמיד `"auto"`, בלי לדעת שהשדה קיים
  (עיקרון 1). ⚠️ מאז 11/10 **אין לו קורא בסוכן**: התפריט הטקסטואלי
  (`classround.sh`) הוסר עם שאר מסכי הטקסט, ו-`class-pick` בגואי נדחה עד
  שיהיה מסך סבב גרפי (כיתות הן v1.2).
- ברירות המחדל נקבעות בשרת: הקידומת ממזהה הקבוצה (`grp_LAB1` → `LAB1`),
  ומספר המחשבים ממספר הרשומות בטבלת ה-MAC של הכיתה — או ממספר הנבחרים
  כשנשלח `macs`.
- **עם הפתיחה השרת מעיר את מחשבי הסבב ב-WoL**, מלבד המכונה ששלחה
  את הבקשה (היא כבר דולקת). מי שנעור עולה ב-PXE ומצטרף דרך `hello` הרגיל.
- **`GET /api/v1/agent/sessions/active`** — תצוגת **השידור** הפעיל
  למסכי התחנה, **בלי כניסה** אבל מאחורי `source_gate` (‏#2489: הכתובת חכורה
  למכונה רשומה, אחרת 403 `identity_*`): `{"session": {...} | null}` באותו מבנה
  של `session` ב-overview של הקונסולה (כולל `members` ו-`stuck`). קיים כי מסך
  קיוסק לא יכול להישען על cookie שמתפוגג (#34) — ההתנתקות האוטומטית
  של הקונסולה הקפיאה את תצוגת הסבב באמצע. ‏`stuck` הוא מילון לפי MAC,
  `{"attempts": n, "blocked": bool}`, של מכונות שאתחלו לסבב הזה יותר
  מפעם אחת ולא הגיעו — `blocked` פירושו שהתקציב נגמר והשרת כבר מוריד
  אותן לדיסק המקומי (‏#75). מכונה כזו אינה חברה בסבב ואין לה שורה
  ב-`members`, ובלי הרשימה הזו היא נראית כמו מחשב שלא נדלק. תצוגה בלבד; פעולות עדיין
  דורשות כניסה.

#### התחלה ועצירה של סבב קיים (‏#581)

שני ה-endpoints האלה יושבים תחת הקונסולה, ומשרתים גם את מסך התחנה
וגם את מסך ההגדרות — אותו cookie, אותו חוזה. הם מקבלים **כל** מזהה
סבב: סבב כיתה, משיכת יוניקאסט, וגל של חדר השיכפולים.

- **`POST /api/console/sessions/<id>/start`** — "התחל עכשיו" לסבב פתוח.
  הגוף ריק. ‏`403` לתפקיד שאינו `admin`/`deploy` — אותה רשימת-היתר
  שבה נפתח הסבב (#94), ולא "מחובר" בלבד. ‏`409` "אין מכונות בסבב —
  המתן שיצטרפו" כשאיש עוד לא הצטרף (#843): גל שהתחיל ריק הוא גל
  שאיש אינו יכול להצטרף אליו, והסבב נשאר `open`.
- **`POST /api/console/sessions/<id>/close`** — עצירה. פעולה הרסנית
  מאחורי חלון אישור עם כפתור אדום, בלי הקלדת מילה (#1270), באותו חוזה בדיוק של `/room/close`:
  הגוף הוא `{"confirm_name": "<image_name>"}` (הקונסולה ממלאת אותו לבד), והערך הוא **בדיוק
  ה-`image_name` שהסבב מחזיר** — שם האימג' מהמניפסט, או ה-`image_id`
  כשהאימג' כבר אינו בספרייה. אישור חסר או שגוי = `400` והסבב ממשיך
  לשדר; תפקיד שאינו רשאי = `403`; מזהה שאינו קיים = `409`. ‏#2427: סבב
  שידור שה-`chunkcast send` שלו שרד את העצירה (TERM ואז KILL) = `500` עם ה-PID —
  הסבב כבר `closed`, אבל המשדר חי (כמו `/room/close`, ‏#439).

### משיכת יוניקאסט לתחנה בודדת (‏#60)

**שני זרמים, שני כללים.** שולח אחד (`chunkcast send` של מנוע החתיכות) יש בשרת, ולכן **שידור
מולטיקאסט אחד בכל המערכת** — גל חדר שיכפולים תופס את החריץ (סבב כיתה נדחה ב-v1, ראו "פתיחת סבב
מהתחנה"), והשני מקבל **409**. משיכת יוניקאסט אינה נוגעת בשולח
ואינה מתחרה על כתובת המולטיקאסט: **כמה משיכות במקביל, וגם בזמן
שסבב משדר**. אין תקרה על מספרן; אם תתווסף אחת — היא תוצהר ותדווח.

> סבב של מחשב אחד (`expected_clients == 1`) הוא **עדיין מולטיקאסט**
> ולכן עדיין תופס את החריץ. מה שמבדיל אינו מספר המחשבים אלא הזרם.

- **`POST /api/v1/agent/pulls`** — התחנה מודיעה שהיא מתחילה למשוך.
  הגוף: `{"mac", "image_id", "username", "password"}`. התשובה:
  `{"id": "ses_...", "kind": "unicast", "image_id": "...", "engine": "chunk"}`.
- **#3171 — שחזור בודד מהגואי ומשיכה לתחנה במנוע החתיכות.** `engine` הוא
  תמיד `chunk` (#3173; עד אז ההגדרה `stream_engine`). הסוכן
  (`agent/lib/restore/chunksingle.sh`) כותב בחתיכות רק כש-`engine=chunk`
  והמניפסט `image_format=2`. שרת ישן שאינו שולח `engine` נשאר בכותב הישן (HTTP, `restore.sh`) בלי
  שינוי. מחיצת swap נבראת ב-`mkswap` כמו קודם. אימג'
  שאינו בפורמט 2 תחת `engine=chunk` נכתב בכותב הישן, ונרשם ביומן
  (`restore_refusal` בשרת ממילא אינו מפיץ אימג' כזה). כשל אחרי שנבחרו החתיכות
  אינו נופל לכותב הישן.
  האינדקס (`GET …/index/<n>`) נבדק מול `index_xxh64` שבמניפסט, מפת ה-partclone
  מורדת לבדה, והנתונים מורדים ב-**בקשת Range אחת**, מהפריים הראשון עד האחרון
  (הם רצופים בקובץ, והסוכן בודק זאת מול האינדקס). `chunkcast apply` בודק כל
  פריים (פריסה, אורך, XXH64) לפני שהוא כותב. ה-URL נמצא בשורת הפקודה של curl,
  ולכן "ביטול השחזור" בגואי (`sr_stop_stream`) עוצר אותו.
  **השלמה = ראיה חיובית:** שורת המצב של `chunkcast` לצומת המחיצה מחזיקה את כל
  החתיכות (`<node> ok N 0-(N-1)`). רק אחריה באים ה-readback הקיים, ההגדלה,
  הדרייברים והסרת סימן הכתיבה. מוני ההתקדמות ו-`targets/<disk>/ledger/durable.<n>`
  (רק לדיסק עם מספר סידורי) מתעדכנים מאותו מצב. כשל נקרא בשם המחיצה והדיסק.
  כשל של הזרם (HTTP, אינדקס, חתיכה שאינה תואמת) מסומן `stream`, ואינו אוסף
  ראיית ATA נגד הכונן (#1598).
- **מ-#2657 זו גם בקשת הרשות למשוך** — ‏`GET /api/v1/images/<id>/files|readback`
  מוגשים רק לחבר בסבב או במשיכה פתוחים של האימג' הזה (`source_gate`,
  סעיף 21). ההרשמה קיימת גם כדי שהעבודה **תיראה**:
  דיווחי התקדמות (סעיף 4) עם ה-`session_id` הזה, שורת יומן, ותצוגה
  במבט-העל. עד שהיא נוספה, מפעיל ראה שרת פנוי בזמן ששתי תחנות
  מושכות ממנו.
- **הכניסה נדרשת בדיוק כמו ב-`ui.require_login`** של סעיף 3: מחוץ
  לווילן ההפצה תמיד (#42), אחרת לפי ההגדרה ולפי סבב פתוח. הצהרה
  שהסוכן מציית לה אינה אכיפה — השרת בודק שוב.
- **סשן הקונסולה של הגואי הוא הרשאה** (11/10, "הכול גואי"): עוגיית
  `imagesrv_session` חיה ורגילה (לא של החלפת סיסמה / רישום MFA) של משתמש
  קיים מאשרת את המשיכה **במקום** סיסמה, והמשיכה נפתחת בשמו (`opened_by`) —
  כך השחזור מהגואי מקושר לקונסולה. הסוכן שולח עם `username`/`password`
  ריקים ואת ה-jar שהגשר העביר (`PULL_JAR`); עוגייה שאינה נקראת כסשן אינה
  סשן, והמסלול של שם+סיסמה מחליט כמו קודם. ‏**‏#2489:** כשהכניסה אינה נדרשת
  ואין עוגייה, ‏`username` שבגוף **אינו** נקרא — ‏`opened_by` ריק. שם שלא הוכח
  בסיסמה אינו ייחוס (‏`"admin"` הוצג במבט-העל כמנהל).
- **שגיאות**: `bad_mac` (400), `unknown_mac` (403 — מכונה שאינה
  רשומה לא מקבלת עבודה, גם לא משלה), `no_image` (404), `bad_login`
  (401), ‏`login_delayed` (429) / `login_locked` (403) /
  ‏`password_change_required` (403 — ‏#1282, השער של `/agent/login`),
  ‏`pull_conflict` (409 — לאותה מכונה כבר יש משיכה פעילה; שתי
  משיכות היו כותבות לאותו דיסק). כל סירוב נרשם ביומן (`pull_refused`).
- **בקשה זהה שנשלחה שוב אינה סירוב** (#104): אותה מכונה, אותו אימג',
  ואיש עוד לא דיווח על המשיכה הקיימת — מחזיר **200 עם אותו
  `session_id`**, ולא 409. הסוכן שולח עם `curl --retry 3 --max-time 10`,
  ופקיעת `--max-time` היא שגיאה חולפת לעניין `--retry`: השרת שקיבל
  בקשה, פתח משיכה, וענה באיחור מקבל אותה שוב. ‏409 על השנייה היה
  משאיר את התחנה נעולה על משיכה שאיש לא ידווח אליה — כלומר הופך את
  ההגנה עצמה לתקלה. **החסימה לא נחלשה**: אימג' **אחר**, או משיכה
  שכבר דיווחה התקדמות, מקבלים `pull_conflict` כרגיל. משיכה קודמת
  שהסתיימה, נכשלה או שתקה מעל התקרה אינה חוסמת (‏#1573, "סיום" למטה).
- **מי פותח, ומתי**: השחזור מהגואי (`single_restore_run`, ‏#706), **לפני**
  הבייט הראשון ואחרי `target_init` — משיכה שמוכרזת בסוף היא משיכה
  שאיש לא יכול היה לצפות בה (‏#63). ה-`session_id` שחוזר הוא זה
  שנכנס ל-`progress_loop` של סעיף 4; אין מסלול דיווח נפרד למשיכה.
- **פתיחה נכשלת עוצרת את השחזור לפני הדיסק** (‏#2657, עיקרון 5). עד
  #2657 היא לא עצרה ("הבייטים מוגשים ממילא"); מאז הקבצים מוגשים רק בתוך
  משיכה פתוחה, ושחזור שהיה ממשיך היה מוחק את הטבלה ונכשל בזרם.
  ‏`single_restore_run` קורא ל-`sr_refused pull` (‏"השרת לא אישר את השחזור
  למחשב הזה", ‏`die_local`) — **לפני** בדיקת הכתיבה, ה-TRIM והטבלה. את
  המניפסט הוא מושך **לפני** המשיכה (להצגה ולשאלת החלוקה, #1898), ולכן
  הבקשה הזו נושאת את אותו jar (`http_get <url> "$PULL_JAR"`), ו-`source_gate`
  מגיש מניפסט — ורק מניפסט — לסשן קונסולה כזה. מה שאסור הוא לוותר בשקט —
  הסוכן רושם ביומן המקומי *איזה* כשל זה היה. שלושת המצבים מובחנים,
  ולכן `pull_post` אינו `curl -f` (עיקרון 5): **404 בלי `code`** =
  ‏endpoint שלא קיים, שרת ישן מ-#60; **404 עם `code`** = השרת מכיר
  וסירב; **000 / 5xx** = השרת לא ענה או נפל. ‏`curl -f` היה מקפל את
  שלושתם לאותו exit 22, ושולח טכנאי לתקן את הדבר הלא נכון.
- **הצלחה = ראיה חיובית**: ‏200 **ועוד** `id` בגוף. ‏200 בלי מזהה אינו
  זרם פתוח — דיווחים היו נשלחים ל-session שאינו קיים.
- **סיום**: המשיכה נסגרת כשהמכונה מדווחת `done` (ראיה חיובית). הסוכן
  עוצר את `progress_loop` ושולח את דיווח הסיום **סינכרונית**
  (`pull_close`) — "ישנו 6 שניות וקיווינו" אינו ראיה שהדיווח הגיע,
  וכשל בשליחה הוא שורה ביומן ולא זרם שנשאר "רץ" לנצח על המסך.
- **כישלון** (‏#1573): משיכה שכל חבריה במצב סופי ולא כולם `done`
  (‏`failed`/`partial`), או שאין ממנה **שום דיווח** מעל
  התקרה של המוח (‏`brain.silence.SILENT_S`, כלל K-SILENT, #3657: ‏600ש'; נמדד מ-`session_members.updated_at`,
  ובלי חבר — מפתיחת המשיכה), עוברת ל-`state: "failed"` עם
  `failed_reason` — שגיאות החברים, או "אין דיווח מהמכונה מאז HH:MM"
  (שעון השרת) — ושורת יומן `pull_failed` עם הסיבה, לצד `client_failed`
  של הדיווח עצמו. "נכשל", "הסתיים" ו"רץ" הם שלושה מצבים: עד #1573
  משיכה שנכשלה נשארה `running` — ‏הקונסולה הציגה אותה "מושכת", ו-409
  `pull_conflict` ("כבר מושכת") נענה לכל משיכה חדשה של אותה תחנה עד
  שמפעיל סגר אותה ידנית. הבדיקה רצה ב-`/overview`, בפתיחת משיכה,
  ובשעון-הרקע (‏`app._room_clock`) — משיכה שאיש אינו צופה בה חסמה
  אחרת גם את האתחול הלילי ואת עדכון השרת. מפעיל עדיין יכול לסגור
  משיכה רצה ב-`POST /api/console/sessions/<id>/close`. בצד הסוכן,
  `progress_loop` של מסלול הכישלון ממשיך לרוץ עד שהשרת עונה `not_open`
  על המשיכה שנסגרה, ואז עוצר (‏#557).
- **`GET /api/console/overview` · ‏`storage`** (‏#1300, ‏#1737):
  `{"total_bytes", "free_bytes", "reserve_bytes"}` של המחיצה שבה יושב שורש
  הספרייה המקומית (‏`shutil.disk_usage`), או `null` כשלא נקרא — "לא ידוע",
  לא אפס. ‏`reserve_bytes` = ‏`disk_reserve.SYSTEM_RESERVE_BYTES`: השרת מסרב
  לכל כתיבה של אימג' שתשאיר פחות ממנו. הקונסולה צובעת את כרטיס האחסון ומוסיפה
  שורה ל"דורש תשומת לב" גם לפי האחוז (כתום 90%, אדום 95%) וגם לפי הרזרבה
  (כתום מתחת לפי 5, אדום מתחת לפי 2 — וגובר החמור); שרת ישן בלי השדה — האחוז
  בלבד.
- **`GET /api/console/overview`** מחזיר `pulls: [...]` לצד `session`:
  מערך באותו מבנה בדיוק של `session` (כולל `members`), עם
  `kind: "unicast"`. השדה `kind` (`multicast` / `unicast`) נוסף לכל
  אובייקט סבב שהקונסולה מקבלת; ‏`session` הוא תמיד המולטיקאסט.
- **המשיכה אינה "הסבב"**: היא לא מוחזרת ב-`hello` לאף מכונה ולא
  ב-`GET /api/v1/agent/sessions/active`. יש לה קבוצה ו-`prefix=PULL`
  טכניים בלבד — שם המחשב אחרי שחזור בודד נקבע מתוך מערכת ההפעלה.

### סבב חדר השיכפולים (אפיון סעיף 29)

סבב חדר הוא ישות מצטברת מעל סבבים רגילים: הוא מצהיר **יעד סך-כוננים**, וכל גל שלו הוא session רגיל על `grp_CLONERS` — אותו מנוע שידור, אותו `hello`, אותם דיווחי התקדמות. ה-endpoints יושבים תחת הקונסולה (המסך על מחשב הבנייה מזדהה בחשבון קונסולה; deploy מורשה):

- **`GET /api/console/room`** — המצב: `{"round": {...} | null, "machines": [...]}`. ‏**`clone_names`** (‏#2786) ברמה העליונה, גם בלי סבב: `{"pad": 2, "instructor": "INS", "max_len": 15}` — ההגדרות שבתוקף לתבנית השמות בחלון "התחל סבב" (גם למפעיל הפצה, ש-`/settings` אינו פתוח לו). לכל מכונה: `awake` (דיברה עם השרת ב-30 השניות האחרונות), `last_seen` (#4618: מתי דיברה בפעם האחרונה, ISO; `null` = לא נראתה מעולם או חותמת שאינה נקראת. בשביל "כבוי מאז" ברשימת המוניטור בטלפון), `drawers`, `fresh_drawers`, `drawer_slots` (המיפוי האפקטיבי), `drawer_list`, ואם היא בגל — `state` ו-bytes. ב-`round`: `state` (`active` / `failed`; ‏`closing` הוא מצב מעבר קצר), `failed_reason`, ‏`target_drives`, ‏`target_slots`, ‏`expand_partition`, ‏`driver_models` (‏#1269 — ראו "דרייברים לפי דגם" להלן; ‏`null` = בלי דרייברים), ‏`hostnames` (‏#2786 — ראו "שמות מחשב" להלן; ‏`null` = השם שבאימג' נשאר), ‏`written_drives`, ‏`skipped_drives`, ‏`remaining_drives`, ‏`ready_drives`, ‏`wave_number`, ‏`wave_state`. ‏**`skipped_drives`** (‏#1760) — מגירות שהסוכן דילג עליהן **כאדומות** בסבב (‏SMART נכשל או קריאה בלבד; הראיה: ה-disk_event של הגל `verdict: fail` + `decision: skip`, או hello שאומר `smart: "fail"` על הסידורי): סגורות ולא נכתבו. הן אינן "טריות", אינן פותחות גל ואינן מעירות (‏`room_rewake`), ו-`remaining_drives` = ‏`target_drives − written_drives − skipped_drives` (פחות המבוטלות, ‏#1936, ופחות החריצים ב-`target_slots[].no_disk`, ‏#2201); כשזה מגיע ל-0 הסבב נסגר (`room_done … written=1/2 skipped_red=1`). דילוג **כתום** של המפעיל אינו נספר כאן — המגירה נשארת טרייה לגל הבא. גל **פתוח** אינו ממתין למגירה שה-hello האחרון של מכונה בסבב אומר שהיא אדומה (ברזל D6c): אחת אדומה ואחת תקינה — הגל יוצא מיד עם התקינה, והסוכן מדלג על האדומה; **כולן** אדומות — הסבב נכשל בגלוי, `failed_reason` = "אין מגירות לכתוב — כל המגירות שנבחרו אדומות…", יומן `room_failed … אין מגירות לכתוב — כל המגירות אדומות`, ולא נשאר `open` לנצח. סבב `failed` נשאר מוצג עד שהמפעיל סוגר אותו או פותח אותו מחדש; הוא אינו פעיל ואינו מתקדם מדופק.
- **`disk_floor`** (‏#953) — המגירה **הקטנה ביותר** שמחשבי החדר דיווחו ב-hello האחרון: `{"mac", "name", "port", "dev", "size_bytes"}`, או `null` כשאין דיווח (מכונות שטרם דיברו, או סוכן ישן בלי `size_bytes` — גודל 0/חסר הוא "לא נמדד" ומדולג, לא רצפה). זו הרצפה שמסך החדר משווה אליה כל אימג' **לפני** הפתיחה: אימג' ש-`min_target_bytes` שלו (מ-`GET /api/console/images`, להלן) גדול ממנה מוצג מושבת עם הסיבה — ולא מוסתר — ו-`null` מוצג כ"גודל הדיסקים לא ידוע — יסורב במכונה אם לא ייכנס". המסך מציג; **השרת אוכף** (עיקרון 5, ראו `POST`).
- **קישור ו-CRC לכל מגירה** (‏#432) — ב-`drawer_list[]`: ‏`link_gbps`, ‏`link_max_gbps`
  (מה-hello, סעיף 2; ‏`null` = לא נקרא), ‏**`link_state`** — ‏`ok` (בתקרת הפורט) /
  ‏`slow` (מתחתיה) / ‏**`unknown`** (אחד מהשניים לא נקרא — **לעולם לא `ok`**,
  עיקרון 5); ‏`crc` (המונה מה-hello) ו-**`crc_rise`** — בכמה עלה מאז שער ה-SMART
  של הסבב האחרון **של הדיסק הזה** (לפי `serial`, השורה האחרונה ב-`disk_events`
  שבה המונה נקרא באמת: ‏verdict `ok`/`warn`, ‏`fail` עם `health_failed`/`media_readonly`
  בלבד — **לא** `health_unread` (#2078) ולא `readonly` (#1742), ששומרים crc=0 שלא נקרא
  (#2083) — או `unchecked` עם `no_health`);
  ‏`null` = אין מונה עכשיו או אין סבב קודם שקרא אותו — **לא 0**. ‏**`round.precheck`** —
  רק בגל `open`, אחרת `[]`: אזהרה לכל מגירה שהגל יכתוב (טרייה, בחריץ שנבחר; בסבב עם
  בחירה — **גם במכונה שנבחרה ועוד לא הצטרפה**, מרגע הבחירה ולפי ה-hello האחרון שלה, ‏#447
  ברזל 07/11: הגל יוצא לבד באותו דופק שבו המכונה מצטרפת, ובסבב עם יעד יחיד אזהרה שחיכתה
  להצטרפות לא נראתה לעולם; בסבב ישן בלי בחירה — רק במכונה שהצטרפה, אותן ש-`ready_drives`
  סופר. היציאה האוטומטית לא השתנתה) שה-`link_state` שלה `slow` או
  ש-`crc_rise > 0`: `{"mac", "machine", "port", "serial", "slot_name", "link_gbps",
  "link_max_gbps", "crc_rise", "text_he"}` — ‏`text_he` מוכן למסך ("‏<מכונה> · דיסק 2:
  קישור 1.5 מתוך 6.0 Gb/s · CRC +12 מאז הסבב הקודם — לבדוק כבל או מגירה"), אותו טקסט
  בקונסולה ובגואי. **אזהרה כתומה, לא חסימה** (שיכפול תמיד עם אדם ליד המכונות, #872):
  ‏`POST /room/start` מתקבל גם איתה ומחזיר `{"ok": true, "warned": N}`, והגל — ביד או
  לבד — רושם ביומן `room_precheck_warned` (‏`<round> wave=<n> <mac>:<port> link=1.5/6.0
  crc+12, …`): "סבב שהתחיל בכל זאת חייב לרשום שהאזהרה הייתה שם".
  **#3277 (המוח, K3):** משכפל שכרטיס ההפצה שלו **נמדד** ב-100Mb/s ומטה (`linkwarn.SLOW_MBPS`; מהירות שהונחה אינה
  מזהירה) -- כל מגירה שלו בגל מקבלת אזהרה עם ETA חזוי, ושני שדות נוספים: `nic_mbps` ו-`eta_s` (שניות; null = גודל
  האימג' לא ידוע). שאר האזהרות: שניהם null. ביומן: האסימון `nic=<Mb/s>` (בלי סוג, כמו כותרת החדר: "עם אזהרה").
  כשהגל יוצא נרשמת החלטת `K3/LINK_SLOW` ב-`brain_decisions` (`WARN`, או `EXCLUDE` = "היה מוציא מהשידור" -- צל בלבד),
  ובסוף הגל התוצאה שלה: ETA חזוי מול בפועל. במתג `brain_veto_mode=off` -- לא מחושב ולא מוצג.
  **#3295 (ב'), ‏`server/brain/waveeta.py`:** בגל חתיכות, כשקצב ההתחלה נקבע (`ChunkEngine.wave_start`), נרשמת `K3/WAVE_ETA`
  (‏`PREDICT`, או `UNPREDICTED` עם הסיבה) -- ETA שכולל את ההשלמה של כונן שפיגר בגל קודם (`chunk_write_behind`): ‏`eta_s`,
  ‏`t1_s` (המעבר הראשון בקצב המהירים), ‏`chunks`, ‏`zbytes`, ‏`stream_mbps` (הקצב שהחיזוי השתמש בו), ‏`asked_mbps` (המבוקש), ‏`achieved_before_mbps` (מה שהגל הקודם של מנוע החתיכות השיג, `stream.chunk.achieved_bps` ב-`wave_rates`; `unmeasured` כשאין גל כזה או שלא הסתיים ב-`send_done`) ו-`achieved_before_wave` (שמו, רק כשנמדד), ‏`rate_cap_mbps` ו-`t1_cap_bound` (**#3599:** תקרת המשוב של המנוע בקו — `--rate-max` = פי 2 מ-`--write-kbps` של בדיקת הכתיבה, בבתים דחוסים לפי יחס הדחיסה של האימג'; `unmeasured` כשאי אפשר לקרוא אותה. `rate_cap_basis` (`ceiling` = `--rate-max` הוא המקסימום; `grow` = **#3616:** אין תקרה שנלמדה ל-K8, השולח מרחיב את `--rate-max` עד `--rate-cap` (קיבולת החוט), ולכן התקרה אינה חוסמת דבר ו-`t1_cap_bound=0`; `unmeasured`). `t1_cap_bound=1` = היא נמוכה מהמבוקש ומהגל הקודם, ולכן `stream_mbps` ו-`t1_s` נגזרים ממנה — ב-J1 חיזוי 229 ש' מול 378 בפועל; החיזוי בלבד: הקצב עצמו לא משתנה), ‏`drives`, ‏`behind`, ולכל כונן איטי
  `drive=<serial>:<MB/s>:<neighbor|http>:<שניות>`. **#3574 (RD2-1):** כשלכונן אחד בגל אין `write_history` ולכונן אחר יש, הראיות נושאות גם `confidence=low` ו-`no_history=<serial>` (המספר נשאר; בלי הסימון זה חיזוי רגיל). ב-`send_done` -- ‏`K3/WAVE_ETA_ACTUAL` עם `predicted_s`, ‏`actual_s`, ‏`ratio`,
  ‏`t1_predicted_s`, ‏`t1_actual_s`, ‏`prediction=<מספר השורה>` (#3321). גל שנכשל או נעצר: "לא נמדד". **#3550:** קצב הזרם בחיזוי הוא `min(המבוקש, achieved_before)`; בלי גל קודם של המנוע -- המבוקש, כמו קודם (ברזל 16/11: 222 ש' בכל גל מול 335-475 בפועל כשהמבוקש 669Mb/s והושג 327-461). חיזוי בלבד, גם ב-enforce.
  **#1445 (B48), ‏`server/brain/wavesplit.py`:** מיד אחרי ה-ETA, פעם אחת לגל של סבב חדר, נרשמת `B48/WAVE_SPLIT`: גל אחד,
  או גל של המהירים ואחריו גל של האיטיים, לפי היכולת של כל משכפל (כרטיס הרשת מה-hello × 90%, או הנלמד כשיהיה, #3041) ומה
  שהשרת נותן (`chunk_rate.cap_of`). ‏`verdict`: ‏`SAME` (יכולת אחת, אין מה לפצל) · ‏`ONE` · ‏`SPLIT` (החיזוי קצר יותר) ·
  ‏`UNDECIDED` (אימג' לא ידוע, או מהירות שהונחה). ראיות: ‏`one_s`, ‏`waves_one`, ‏`split_s`, ‏`waves_split` (`none` כשאין פיצול),
  ‏`fast=<mac>`, ‏`server_mbps`, ‏`server_from`, ‏`remaining` (דיסקים שנשארים בסבב אחרי הגל), ‏`stream_mbps`, ולכל משכפל
  `cloner=<mac>:<Mb/s>:<learned|reported|manual|assumed>:<דיסקים>:behind=<N>`. ‏`outcome` = "הקוד הקיים ביצע: גל אחד" -- צל בלבד,
  גם ב-enforce. ‏`brain_veto_mode=off`: לא מחושב ולא נרשם.
  **#3064 (B7, B12, B47), ‏`server/brain/carousel.py`:** אחרי כל מעבר של מחיצה בגל חתיכות (לא בהפצה ישירה), כשלפחות שני משכפלים חסרים, נרשמת `B7/CAROUSEL` -- ‏`CAROUSEL` (מעבר מלא נוסף מהיר מהתוכנית), ‏`KEEP`, ‏`UNDECIDED` (גודל או קצב לא ידועים), ובתוך carousel גם `LONE` (נשאר משכפל אחד: HTTP) ו-`SUSPEND` (‏`EMPTY_PASSES` מעברים מלאים ריקים). בראיות: ‏`needy`, ‏`missing`, ‏`chunks`, ‏`empty_passes`, ‏`t_pass_s`, ‏`t_plan_s`, ‏`t_http_s`, ‏`stream_mbps`, ‏`r_http`, ‏`overhead_s`, ‏`plan_multicast`, ‏`plan_fetch`, ‏`plan_later`, ‏`part`, ‏`pass`, ‏`executed=yes|no`. **הביצוע** רק כשההגדרה `brain_carousel` = `on` (ברירת מחדל: לא קיימת = כבוי; אין לה שורה בקונסולה) ו-`brain_veto_mode` אינו `off`: התשובה למשכפלים החסרים היא `receive` למעבר על כל החתיכות (`--chunks-file` עם `0-<n-1>`), ובמעבר כזה מאזין חי אחד או אף אחד במשך `LONE_DWELL_S` קוטע אותו (`B7/CAROUSEL_CUT`, ‏`LONE`/`SUSPEND`).
  **#2023 (נדב 15/11), ‏`server/brain/drawerhold.py`:** בכל דיווח `fetching` של מחשב שמוריד (HTTP) משלים, המוח שופט **כל דיסק שחסר לו
  משהו** -- ממשיך להשלים, או שהכתיבה מחדש בגל הבא קצרה ממנו. נרשמת `K3/DRAWER_HOLD` (ישות = הדיסק) **רק כשההחלטה משתנה**:
  ‏`CONTINUE`, ‏`DROP` ("ההשלמה איטית מכתיבה מחדש — הדיסק ייכתב בגל הבא"), או `UNDECIDED` (מה שלא נמדד). **צל כשההגדרה `brain_drawer_hold` כבויה (ברירת המחדל): שום דבר לא
  משתנה** -- לא התשובה לסוכן, לא הסבב, והשתיקה (`FETCH_SLOW_S`) נשארת כמו היום, גם כשהיא דולקת. הראיות: `drive`, `mac`, `part`,
  ‏`remaining_chunks` (מה שחסר לדיסק במחיצה), ‏`later_chunks` (החתיכות של המחיצות שאחריה בגל: מגירה שהשאר עברו הלאה בלעדיה
  משלימה גם אותן), ‏`done_chunks` ו-`elapsed_s` (ההשלמה מאז שהתחילה: הגדול מבין מה שגדל ביומן ל-`received` של `apply`),
  ‏`rate_chunks_s`, ‏`t_continue_s` (כל מה שנשאר בקצב שנמדד), ‏`t_continue_this_s` (המחיצה הנוכחית בלבד -- מה שנמדד מול בפועל כשההשלמה
  נגמרת), ‏`t_redo_s` (כל האימג' בקצב הגל, `waveeta.predict`, ועוד `parts × overhead_s`), ‏`chunks`, ‏`zbytes`, ‏`stream_mbps`, ‏`parts`,
  ‏`overhead_s`/`overhead_n`/`overhead_from=wave|history` או **`overhead=unmeasured`** (+ `t_redo_basis=lower_bound`), ‏`execution=off|on`.
  `CONTINUE` אם `t_continue_s <= t_redo_s`, אחרת `DROP`. **התקורה לכל מחיצה** (מסוף מחיצה עד שהשולח מתחיל את הבאה, כולל התייצבות
  המשכפלים) נמדדת במנוע (`ChunkEngine.part_gap`): חציון הגל, ואם עוד אין בו מחיצה שנייה -- חציון `K3/PART_OVERHEAD` של עד 10 הגלים
  הקודמים (נרשמת בסוף כל `send_done`: `overhead_s`, `samples`, `max_s`). **לא נמדדה: נספרת 0, ו-`DROP` אינו נגזר ממנה** --
  `CONTINUE` שנכון גם בלי תקורה נשאר, וכשההבדל תלוי בה ההחלטה `UNDECIDED`. קצב שלא נקרא (עוד לא התקדמה, אין שעון) או גודל שלא
  ידוע -- `UNDECIDED`, לא אפס. ההחלטה נסגרת (outcome) כשההשלמה נגמרת, עם מה שקרה בפועל מול `t_continue_this_s`, או בסוף הגל.
  **#3605 (נדב 17/11): `brain_drawer_hold` = `slow` היא ברירת המחדל** — `DROP` שנאמר פעמיים מבוצע כ-`CONTINUE` (הדיסק מוחזק ומשלים ברקע, לא נכשל), ושום החלטה אחרת אינה מבוצעת. **הביצוע המלא (#2023, PR 2), `brain_drawer_hold` = `on` בלבד** (`off` = רק רישום: רושם `execution=off`, `execution_wired=n/a`,
  ושום דבר אינו משתנה). `on` רושם `execution=on`, `execution_wired=yes`, והמנוע (`ChunkEngine._execute`) מבצע: **`CONTINUE` --
  המגירה מוחזקת** (`hold`: יוצאת מהמחיצה, משלימה ברקע בסוכן, ושאר המגירות עוברות למחיצה הבאה); **`DROP` -- הדיסק נכשל בשמו**
  (`chunk_disk_failed`, "ההשלמה איטית מכתיבה מחדש — הדיסק ייכתב בגל הבא") **רק אחרי שתי הערכות `DROP` רצופות** (היסטרזיס: מדידה
  רועשת אחת אינה הופכת החלטה); `UNDECIDED` אינו מבוצע לעולם. **מי נחשב ממתין** (הכרעת המתאם): כל מי שהשידור עוצר בשבילו -- מגירה
  אחרת שלמה באותו משכפל, או משכפל אחר שסיים את המחיצה; רק המגירה שמשלימה מוחזקת, וכל השאר עוברים. בלי ממתין -- שום דבר לא
  מבוצע, והמגירה ממשיכה להשלים כמו היום. **מגירה מוחזקת רק אם למשכפל שלה נשארת מגירה אחרת בזרם** (סוכן שכל מגירותיו משלימות ברקע
  אין לו מה להזין במחיצה הבאה: `chunk_partition_drawers` יוצא "no drawers left"). `DROP` אינו דורש זאת: דיסק שנכשל הוא כמו כל כשל.
  ההחלקה לפי מחיצה: `held_disks` הוא `(part, mac, serial)`, ומגירה שהשלימה והצטרפה לזרם של מחיצה מאוחרת היא מגירה כמו האחרות שם.
  `brain_veto_mode=off` -- לא מחושב ולא נרשם.
  ‏#2704: ביומן של הקונסולה התווית לפי סוג האזהרות — "…על מגירה עם קישור חשוד / עם כתיבה איטית / עם דיסק חשוד",
  כמה סוגים בסדר הזה מחוברים ב"או" — אותה טבלה ואותן מילים של כותרת ה-precheck בעמוד החדר (#2670). ‏**#2707 — הטבלה:**
  קישור = קישור איטי, ‏`crc+`, ‏`crc=`, ‏`learned=port`, ‏`smart=downshift_rose|timeout_rose`; כתיבה איטית = ‏`learned=slow_model`
  (‏`learned=slow_write` — שורות לפני #2848 בלבד); דיסק חשוד = ‏`learned=disk`, ‏`smart=critical_rose|hot`; בלי סימן מוכר — "עם אזהרה", לא סוג מנוחש.
  ‏`smart=<מילה>` (‏`smart_learned`, ‏#1859) נוסף לפירוט ב-#2707. כל אסימון (‏`link=`, ‏`crc+`,
  ‏`crc=`, ‏`learned=…`, ‏`smart=…`) נאמר גם בעברית אחרי הפירוט הגולמי, שנשאר. פירוט שאינו נקרא — התווית הכללית
  "הגל יצא לדרך למרות אזהרה על מגירה", בלי סוג מנוחש (‏`journal_he.precheck_he`).
- **CRC מוחלט, מהירות כתיבה וסיבת F1** (‏#1366) — ⚠️ **‏`crc_suspect` הוסר ב-#2846** (נדב 11/11): לא ב-`drawer_list[]`, לא ב-`/api/console/machines`
  ולא ב-`round.precheck`; ‏`room_drawer=` שדה 13 ריק תמיד. אזהרת CRC היא רק `crc_rise`/`crc_delta`. מה שהיה: ב-`drawer_list[]`: ‏**`crc_suspect`** —
  ‏`true` כשה-`crc` מעל הסף המוחלט (שהוסר ב-#2861), ‏`false` כשנקרא ואינו מעליו (או
  שהסף 0), ‏`null` כשלא נקרא — **לא "תקין"**. גם `GET /api/console/machines` נושא אותו
  לכל דיסק. ‏`round.precheck` מזהיר גם עליו, **בגל ראשון** (שבו אין `crc_rise`): ‏`text_he`
  "‏<מכונה> · דיסק 1: כבל או מגירה חשודים — 667 שגיאות", ‏`crc` ו-`crc_suspect` ברשומה,
  וביומן `crc=667`. כתום — אזהרה, לא חסימה. ‏**`write_mbps`** — ה-MB/s של בדיקת הכתיבה
  לפני הזרם (‏`targets[].write_preflight.mbps`, סעיף 4); ‏`null` = לא נמדד, לעולם לא 0.
  ‏**`smart_reason`** — מה-hello (סעיף 2). ‏**`write_mark`** (‏#1798) — מה-hello (סעיף 2):
  ‏`incomplete` מוצג כתום "כתיבה לא הושלמה — לא שמיש" בבחירת הדיסקים — **אזהרה, לא חסימה**
  (מותר כיעד); ‏`null` = סוכן ישן או ערך לא מוכר.
- **"כנראה כבל" או "הדיסק" — מה שנלמד על החיבור** (‏#1844, ‏`server/learn/ports.py`) — ב-`drawer_list[]`:
  ‏**`port_suspect`** / ‏`port_disks` (בחיבור הזה של המכונה — `(mac, port)` — היו בעייתיים `port_disks`
  דיסקים **שונים**, לפי סידורי), ‏**`disk_suspect`** / ‏`disk_ports` (הסידורי הזה היה בעייתי ב-`disk_ports`
  חיבורים שונים), ו-**`learned_he`** — הטקסט למסך ("כנראה כבל/מחבר, לא הדיסק — 2 דיסקים שונים עם
  CRC/קישור בחיבור הזה" / "הדיסק עצמו — בעייתי ב-2 חיבורים שונים"), ‏`null` כשאין מה לומר. הסף:
  **≥2** (‏`MIN_DISKS`, ההגדרה ב-Issue), על **20** התצפיות האחרונות לכל חיבור/דיסק (‏`WINDOW` — ניחוש
  מנומק: כשבועיים של חדר). ‏`*_suspect: null` = לא נשאל (אין MAC/חיבור/סידורי) או שהשאילתה נכשלה —
  **לא "תקין"**; ‏`false` = נבדק ולא עבר את הסף. **המקור** — הטבלה `port_history`, שורה לכל (גל, מכונה,
  חיבור), נכתבת בסוף כל גל של החדר (‏`room._finish_wave`): ‏`serial`, ‏`crc_delta` (דוח הסוכן, סעיף 4;
  ‏`null` = לא נמדד), ‏`link_gbps`/‏`link_max_gbps` (ה-hello של המכונה בסוף הגל; ‏`null` = לא נקרא),
  ‏`cable_fail` (‏`disk_failures` של הגל בחיבור עם `cause = 'cable'`). יעד שהסידורי שלו ב-hello אינו
  זה שדווח (הוחלף) — אינו נרשם. תצפית **בעייתית** = ‏`crc_delta > 0`, או `cable_fail` (‏#3591: **מהירות
  הקישור אינה ראיה** — לא 1.5, לא 3.0 ולא 6.0); "לא נמדד" אינו ראיה לשום כיוון. ‏`round.precheck` מזהיר גם עליהם (‏`port_suspect`,
  ‏`disk_suspect` ברשומה; היומן `room_precheck_warned` מוסיף `learned=port` / ‏`learned=disk`), הקונסולה
  צובעת כתום ומוסיפה את `learned_he` ל-tooltip. **המלצה בלבד, לא חסימה** (כמו הכתום של #652).
  **יכולת היציאה** (‏#3591 ב'1, `server/learn/portcap.py`): ‏`drawer_list[].port_cap_gbps` = הקישור הגבוה ביותר ש**נצפה** ביציאה
  הזו של המכונה, או של מחשב אחר מאותו **דגם** (`port_cap_basis`: ‏`machine` / ‏`model`); ‏`port_cap_known` = נצפה 6.0, או שהערך נקרא
  ב-3 גלים לפחות (ניחוש מנומק); ‏`port_drop` = הקישור **עכשיו** נמוך מהיכולת ומתקרת הדיסק והבקר (‏`link_max_gbps`) — **הראיה היחידה
  לכבל מהמהירות**: יציאה שתמיד 3.0 היא תכונה של הלוח, חשד עולה רק כשיציאה ש**ראתה** יותר יורדת. `null` = לא נשפט (אין נתון), לא
  "תקין". ‏`round.precheck` מזהיר על `port_drop` ("הקישור ירד ל-3.0 Gb/s (היציאה ראתה 6.0)"), והיומן מוסיף `drop=6>3`.
  תקרות הקצב: 3.0 ≈ 280MB/s, 6.0 ≈ 550MB/s (נדב 17/11), 1.5 ≈ 140 **הערכה** (`portcap.ceiling_mbps`).
  ‏`housekeeping` מוחק אחרי 90 יום, חוץ מ-20 התצפיות האחרונות לכל חיבור ולכל דיסק. **נקודת חיבור
  ל-#1921/PR #1930** (טבלת החומרה בסוכן — ‏`link_reset`, ‏`drawer_gone`): כשתשולב, המילים האלה הן עוד
  ראיה ל"תצפית בעייתית" — עמודה כאן ותנאי ב-`learn_ports._problem`, לא טבלה מקבילה.
- **"איטי מהרגיל לדגם"** (‏#1845, ‏`server/learn/models.py`) — ב-`drawer_list[]`: ‏**`model_speed`** —
  ‏`{"mbps", "median", "samples", "slow", "text_he"}`. ‏`mbps` — ה-`write_preflight.mbps` של הגל הזה
  (‏`write_mbps`), ובלעדיו המדידה האחרונה של הסידורי; ‏`median` — חציון עד **10** המדידות האחרונות של אותו
  `model` **מדיסקים אחרים** (דיסק אינו הבסיס של עצמו); ‏`slow: true` כש-`mbps < 0.7 × median` (‏`SLOW_RATIO` —
  ⚠️ ניחוש מנומק, לא מדידה: הסוכן כבר פוסל באדום מתחת לחצי מחציון שאר המגירות במכונה, #1366, והכתום מתחיל
  לפניו). **בלי בסיס** — פחות מ-3 מדידות או מפחות מ-2 דיסקים אחרים — ‏`slow: null` ו-`median: null`: רק הסף
  המוחלט (50MB/s בסוכן) חל, **ללא שינוי** (הכרעת נדב — תוספת, לא החלפה). ‏`mbps: null` = הדיסק לא נמדד מעולם —
  ‏`slow: null`, לא "תקין". ‏`text_he` — "איטי מהרגיל לדגם — 250 MB/s מול חציון 400 MB/s ל-<דגם> (3 מדידות)".
  **המקור** — הטבלה `model_speeds`, שורה לכל (גל, סידורי), נכתבת בסוף גל החדר (‏`room._finish_wave`) מ-
  ‏`targets[].write_preflight` עם `state` ‏`ok`/`slow` (‏`failed`/`unchecked` אינם קצב) ומה-`model` שב-hello;
  יעד שהסידורי שלו הוחלף — אינו נרשם. ‏`round.precheck` מזהיר גם עליו (‏`model_slow` ברשומה; ביומן
  `learned=slow_model`), הקונסולה צובעת כתום ומוסיפה את הטקסט ל-tooltip. **המלצה, לא חסימה.** ‏`housekeeping`
  — 90 יום, חוץ מ-10 האחרונות לכל דגם והאחרונה של כל דיסק.
- **"איטי בבדיקת הכתיבה הקודמת"** (‏#447, ברזל 03/11) — **בוטל ב-#2848 (הכרעת נדב 11/11).** היה ב-`drawer_list[]`
  ‏`last_write_check` (המדידה האחרונה של הסידורי ב-`model_speeds` מול `writefloor.mbps`) ואזהרה ב-`round.precheck`
  (‏`write_slow`; ביומן `learned=slow_write`). עכשיו "איטי" נקבע **רק** לפי הסבב הנוכחי (‏`drawer_list[].write_slow`, להלן):
  הסבב הבא מודד מחדש, ומדידה מסבב קודם אינה מוזהרת, אינה צובעת ואינה חוסמת. השדה, האזהרה ו-`learn_models.last_check`
  הוסרו; ‏`learned=slow_write` כבר אינו נכתב, ותרגום היומן (‏`journal_he`) עדיין קורא אותו בשורות ישנות.
  המדידה עצמה עדיין נשמרת ב-`model_speeds` ומשמשת את "איטי מהרגיל לדגם" (‏#1845).
- **הכלל האחד: צבע, מקור, יעד** (‏#2848, הכרעת נדב 11/11; ‏`server/disks/disk_rule.py`) — ב-`drawer_list[]`:
  ‏**`write_slow`** — בוליאני: בדיקת הכתיבה **של הגל הזה** (‏`targets[].write_preflight.state` ‏`slow`/`failed`) פסלה את
  היעד. רק של הסבב שבו נמדד: גל/סבב חדש מודד מחדש, ודיסק שאינו איטי עוד חוזר לצבע של ה-SMART שלו (ירוק כשתקין).
  ‏**`rule`** — ‏`{"color", "source", "target", "reason", "source_reason", "target_reason", "reason_he",
  "source_reason_he", "target_reason_he"}`, ההכרעה של השרת. ‏`color`: ‏`red` / ‏`yellow` / ‏`orange` / ‏`green` /
  ‏`grey` (‏SMART לא נבדק — לא ירוק). הטבלה:

  | מצב | ‏`color` | ‏`source` | ‏`target` | ‏`reason` |
  |---|---|---|---|---|
  | SMART תקין | ‏`green` | ✅ | ✅ | — |
  | SMART חצי תקין (‏`warn`) | ‏`orange` | ✅ | ✅ | — |
  | נכשל בשיכפול הקודם (רשומת `disk_failures` פתוחה, או `smart: failed_last`) / כתיבה לא הושלמה (‏`write_mark: incomplete`) | ‏`yellow` | ❌ | ✅ | ‏`failed_last` / ‏`write_incomplete` |
  | SMART נכשל (גם רשומת כשל `readonly`) | ‏`red` | ✅ | ❌ | ‏`smart_fail` |
  | בעיית SATA (‏`sata_issues` לא ריק) | ‏`red` | ✅ | ❌ | ‏`sata_issue` |
  | איטי **בסבב הזה** (‏`write_slow`) | ‏`red` | ✅ | ❌ | ‏`write_slow` |

  שתי ההרשאות נפרדות (אדום וגם צהוב — לא מקור ולא יעד, הצבע אדום). הסדר בכל צבע הוא סדר השורות, והראשונה
  שחלה היא `reason`. ‏`*_reason_he` — המשפט (‏`disk_rule.REASON_HE`), **אותו משפט** בסירוב של השרת, בקונסולה
  (שמציגה אותו כמו שהגיע -- #3666: אין לה עותק, ‏`tests/console_disk_rule_3666.test.cjs`) ובגואי (‏`disk_rule_he`, ‏`native-gui/src/disk_rule.c`);
  ‏`tests/test_disk_rule_parity_2848.py` מריץ את שני המימושים (שרת וגואי) על אותה רשימת דיסקים ודורש הכרעה זהה.
  **#3666 (הכרעת נדב 18/11, אפיק #3653): המוח מסווג.** הצבע, ההרשאות והסיבה נקבעים במקום אחד, ‏`diskcolor.decide` (‏`server/brain/diskcolor.py`, ‏`rule: "K3"`, ‏`action: "DISK_COLOR"`): הוא מחיל את הטבלה האחת (‏`agent/lib/data/disk-rule.tsv`, קבוצה (ג) -- מדיניות קבועה, דיסק אדום לא נכתב) ורושם ב-`brain_decisions` החלטה על הדיסק (ישות `disk`, פסק `RED`/`YELLOW`/`ORANGE`/`GREEN`/`NOT_CHECKED`, הסיבה בעברית, והראיות: פסק ה-SMART והסיבה שלו, רשומת כשל, סימן כתיבה, בעיות SATA, איטי בסבב -- עובדה שלא נקראה `null`) **רק כשהסיווג של הדיסק משתנה**. ההגשה אינה תלויה במתג `brain_veto_mode` (הוא שולט ברישום בלבד: ‏`off` -- דיסק אדום נשאר אדום). ל-`rule` נוספו ‏`by` (‏`"K3/DISK_COLOR"`), ‏`verdict`, ‏`color_he` (‏"אדום"/"צהוב"/"כתום"/"ירוק"/"לא נבדק") ו-`reason_short_he` / `source_reason_short_he` / `target_reason_short_he` (הסיבה בקצרה, לכרטיס המכונה). ‏**`GET /api/console/machines`** נושא עכשיו `rule` בכל דיסק ב-`disks[]` (אותו אובייקט, עם רשומות הכשל הפתוחות של המכונה, `write_slow` ריק -- אין סבב) -- הקונסולה אינה מחשבת אותו. דיסק בלי `rule` = לא עבר דרך המוח = לא נבדק (לעולם לא ירוק). **הגואי** (‏`room_drawer_rule=` שדה 7 = המשפט) מקבל את הפסק ואינו מחשב אותו; **מכונה בלי שרת** -- השיכפול המקומי ומסך ההמתנה של משכפל, שמחזיקים את עובדות המגירות שלהם ואין להם את מי לשאול -- מקבלת אותו מהסוכן: ‏`agent/lib/smart/diskrule.sh` מחיל את **אותה** טבלה ‏(`disk-rule.tsv`, ארוזה ב-initramfs) וכותב ‏`lc_rule=` / ‏`cdisk_rule=` (‏`dev|color|source|target|reason|sentence`) אחרי רשומות המגירות; ‏`tests/test_disk_rule_agent_3666.py` מריץ את הסוכן והשרת על כל צירוף ודורש הכרעה זהה. טבלה שלא נקראה = אין רשומה = ‏"לא נבדק".
  **האכיפה בשרת:** ‏`POST /api/console/room` (סבב מהספרייה, סבב ממסך משכפל — ‏`POST /api/v1/agent/cloner-round` —
  והפצה ישירה ממחשב בנייה) דוחה יעד ש-`target: false` (‏`_validate_target_slots`, ‏400: "אי אפשר לפתוח סבב: דיסק N
  ב־MAC — <target_reason_he>"); ההפצה הישירה וההזמנת קליטה (‏`POST /api/console/tasks/capture`) דוחות דיסק מקור
  ש-`source: false` (‏400 / ‏409, עם `source_reason_he`). ‏`write_slow` אינו נבדק בפתיחה — סבב שעוד לא נפתח לא מדד דבר.
  ‏`POST /room/start` אינו בוחר יעדים, ואינו בודק מחדש: יעד שהאדים אחרי הפתיחה מדולג בסוכן (‏#1760). שחזור
  (‏`/sessions`) אינו בוחר דיסק — אין בו מה לאכוף.
- **המחשב החסר** (‏#65) — ‏**`round.missing`**, רק בגל `open` שבו המגירות המוכנות
  (‏`ready_drives`) פחות ממה שהגל מחכה לו (‏`min(remaining_drives, מספר החריצים שנבחרו)`;
  בלי בחירה — `remaining_drives`); אחרת `[]`. רשומה למכונה: `{"mac", "name", "reason",
  "ports", "awake", "joined", "can_poweroff", "text_he"}`. ‏`reason`: ‏`off` (לא ענתה
  ב-30 השניות האחרונות — גם אם הצטרפה קודם: הדיסקים שדיווחה אינם ראיה שתכתוב) /
  ‏`not_joined` (ערה ולא הצטרפה) / ‏`drawers` (הצטרפה, ובחריצים `ports` שנבחרו אין
  דיסק טרי — נשלף, או שכבר נכתב ולא הוחלף). ‏`ports` — החריצים החסרים (ל-`off`/
  ‏`not_joined`: כל מה שנבחר בה; בלי בחירה — `[]`). בלי בחירת יעדים (סבב ישן) נרשמים
  רק משכפלים שלא הצטרפו. ‏`can_poweroff` = ‏`awake` — הכיבוי נמסר ב-hello. ‏**`held`**
  (‏#2031) — לא הצטרפה ו-`held` שלה (להלן) אינו `null`: דלוקה ומחכה ל"כבה" (#2024), ולא
  "כבויה"; ‏`can_poweroff: true` — הכיבוי נמסר בתשובת דיווח ה-held שלה. המסכים מציעים
  שלוש פעולות (הכרעת נדב 05/09: על מסך **מחשב הבנייה**, וגם בקונסולה): **כבה אותו**
  (`POST /room/missing/{mac}/poweroff`, להלן), **התחל בכל זאת** (`POST /room/start`),
  **בטל** (`POST /room/close`, חלון האישור של #1270).
- **`drawer_list`** — המגירות אחת-אחת, כדי שהמסך יוכל להגיד איזה חריץ לשלוף: `[{"dev":"sdb","port":2,"pci":null,"drawer":1,"fresh":true,"state":"writing","error":null}]`. ‏`port` הוא החריץ מסעיף 2 (‏`ataN`) ונשאר מפתח בחירת היעד של SATA (ל-NVMe ול-SAS/SCSI — ה-`pci`/`scsi` שלהם, כ-`keys`, ‏#3561); ‏`pci` (‏#1495) — כתובת בקר ה-NVMe מה-hello (‏`disks[].pci`), ‏`null` לכונן שאינו NVMe; ‏`scsi` (‏#3561) — החיבור של דיסק SAS/SCSI (‏`disks[].scsi`), ‏`null` לכל השאר; ‏`drawer` הוא האינדקס 1-based של חיבור הדיסק (‏`sata:<port>`, או `nvme:<pci>` / `scsi:<scsi>` כשאין port) בתוך `drawer_slots`, או `null` כשהחיבור אינו ממופה. הגואי הנייטיב מקבל אותו כשדה 14 של `room_drawer=` (‏`0` = ‏`null`), ואת החיבור כשדה 15. ‏(17/10) את ההתקדמות של **המגירה עצמה** — ‏`bytes_written`/`bytes_total`/`state` שלה בגל — הוא מקבל כשדות 16–17 (אחוז, ‏`-1` = אין סך; מצב, ריק = המגירה אינה יעד; ‏**#3270:** מגירה `failed` ש-`drawer_list[].pulled` שלה `true` מגיעה כמילה `pulled` ולא `failed` — אפורה "נשלף · ממתין להחזרה", כמו במסך המשכפל; `pulled` אינו `true` מפורש = `failed` כרגיל), ולא את סכום המכונה על כל מגירותיה. ‏`fresh` הוא **שלושה מצבים** (‏#105): ‏`true` = יש `serial` והמגירה עוד לא נכתבה בסבב הזה; ‏`false` = ה-`serial` שלה ב-`written_serials` — ראיה חיובית שנכתבה; ‏`null` = הכונן לא דיווח `serial` (מתאם USB-SATA, בקר RAID/HBA, ‏`hdparm` חסר), והסבב — שסופר לפי serial — **אינו יכול לדעת** אם נכתבה. ‏**`skipped_red`** (‏#1760) — המגירה דולגה **כאדומה** בסבב הזה (`skipped_serials`, ראו `skipped_drives` להלן): ‏`fresh: false` עם `skipped_red: true` = **סגורה, לא נכתבה** — אותו מקור אמת כמו החדר עצמו, ולכן היא גם אינה נספרת ב-`fresh_drawers`; ‏`fresh: false` עם `skipped_red: false` נשאר "נכתבה". ‏**`cancelled_round`** (‏#1936) — המגירה בוטלה בידי מפעיל בסבב הזה (`cancelled_serials`, סעיף 4 "בטל דיסק זה"): ‏`fresh: false` עם `cancelled_round: true` = **סגורה, בוטלה, לא נכתבה**; כרטיס המשכפל בקונסולה מציג "בוטל" ולא "נכתב". המסכים מציגים `null` כ"לא ניתן לזהות את הכונן" בחריץ שלו, ולעולם לא כ"נכתבה"; ‏`fresh_serials` אינו סופר אותה כטרייה, ולכן מכונה אינה מצטרפת לגל בגללה בלבד. אין מזהה חלופי ואין נפילה ל-`dev`. ‏`state`/`error` מגיעים מדיווח ההתקדמות האחרון של הגל (סעיף 4), ו-`null` כשהמכונה אינה בגל. ‏**`drivers`** (‏#1269) — תוצאת הנחת הדרייברים על המגירה הזו, מ-`targets[].drivers` בדיווח (סעיף 4), באותה צורה כמו `drivers` העליון של סעיף 4; ‏`null` = השלב לא רץ על המגירה (לא נבחר לה דגם, היא לא נכתבה עד הסוף, או סוכן ישן) — **לא** `no_match`. ‏**`slot_name`** (‏#704) — השם שהמפעיל נתן לחיבור של המגירה (‏`sata:<port>`, ובלי port ‏`serial:<serial>`; ראו "שמות לחיבורי כוננים" בסעיף 2), או `null` — המסך מציג "דיסק N". לצד `drawer_list` כל מכונה נושאת גם **`slot_names`** — כל השמות שלה, גם של חריץ ריק. תווית בלבד: `selected` ו-`port` אינם תלויים בה. הגואי הנייטיב של מחשב הבנייה מקבל אותם כשדה 11 של `room_drawer=` ורשומות `room_slot_name=` (‏`agent/lib/gui/guistate.sh`, ‏`native-gui/README.md`).
- **מסך מחשב הבנייה בהפצה ישירה** (‏#2849, הכרעת נדב 11/11): מחשב הבנייה מציג **אותו כרטיס `cloner`** כמו המשכפל, עם אותם נתונים. ההבדל היחיד הוא בכותרת: "הפצה ישירה · משדר מהדיסק <sda>". בזמן שמשימת `direct_send` שלו `pending`/`running`, הקיוסק (`agent/lib/gui/directgui.sh`) קורא את `GET /room`, אותה תשובה שמסך החדר קורא, ובלי שדה חדש בשרת. הוא כותב לקובץ המצב את רשומות המשכפל עצמו:
  - `cloner=<round.image_name>`.
  - לכל משכפל בגל: `cloner_group=<name>|<mac>`, ואחריה `drawer=` לכל מגירה שהיא יעד (`state` לא `null`, או `selected`): `port|dev|state|bytes_written|bytes_total|error|rate_bps|eta_s|drawer|conn|cancel.text_he|` (‏`null` של קצב או של זמן שנותר נכתב כ-`-1`). כשבגל יש משכפל אחד, נכתבת לפני הרשומות גם `cused=<dev>|<size_bytes>|-1` לכל מגירה, והכרטיס מציג "500 GB". עם כמה משכפלים היא לא נכתבת: ‏`dev` מזהה דיסק רק בתוך מכונה אחת.
  - חדר שלא נקרא נכתב כ-`direct_targets=unread`, והמסך אומר "מצב המגירות לא נקרא מהשרת". הוא אף פעם לא נכתב כרשימה ריקה, ואף פעם לא מכשיל את שאר קובץ המצב.
  - במחשב הבנייה אין "בטל…" על מגירה של משכפל.
- **`round.wave_session_id`** (‏17/10) — מזהה הגל הנוכחי של הסבב. `/api/console/overview` מחזיר את אותו גל גם כ-`session`; הקונסולה מזהה אותו לפי המזהה ומציגה סבב אחד בשורה אחת (האחוז — הבייטים של הגל בזמן שהוא משדר, אחרת דיסקים שנכתבו מתוך היעד; הקצב — `round.rate_bps`). ‏`expected_clients` של גל בסבב עם `target_slots` הוא מספר המחשבים בבחירה, לא כל הקבוצה (לגל של חדר השיכפולים הוא אינו תנאי התחלה).
- **זמן, קצב והערכת סיום** (‏#410) — לכל מגירה `rate_bps` ו-`eta_s`, וב-`round`: `started_at` (מתי הגל יצא; `null` כשאינו `running`), `elapsed_s`, `rate_bps`, `eta_s`. הקצב של מגירה הוא **הקצב העדכני** (‏17/10, ברזל): ‏`recent_bps` — הבייטים שהמגירה כתבה בחלון האחרון של 10 שניות לפחות, חלקי אורכו. החלון נמדד מחותמות **השרת** על הדיווחים (‏`rate_at`/`rate_bytes`/`recent_bps` ב-`targets_json`, סעיף 4; שדות באותו שם מהסוכן נזרקים): דיווח ראשון, מונה שירד או חותמת פגומה פותחים חלון בלי קצב; חלון מלא מודד ומתחיל מחדש. עד 17/10 הקצב היה ממוצע מאז שהגל יצא, והמכנה כלל את ההמתנה לפני הבייט הראשון ובין המחיצות (38 ש' ב-`ses_fbd8f9ca`; דקות כששאלת SMART פתוחה). חלון שלא זז (‏`recent_bps` ‏0) או שלא התחדש 30 שניות (הדיווחים פסקו) — `null`; העצירה עצמה נראית ב-`stalled_s`. ‏`eta_s` של מגירה (**#3638**, J3b 18/11) = היתרה חלקי **הקצב הממוצע מהבייט הראשון** (`first_moved_at`, #447), לא קצב החלון: קצב חלון של 10 שניות נע בגל תקין בין 25 ל-90MB/s, וה-`max` של הגל בחר תמיד את הנמוך (הוצג 526 ש' מול 333 בפועל, ו-34 מול 78). `null` כשעברו פחות מ-`ETA_MIN_SAMPLE_S` (90 ש') מהבייט הראשון, כשאין `first_moved_at`, או כשאין `bytes_total` — והקונסולה נופלת אז להערכה לפי היסטוריה; `rate_bps` נשאר קצב החלון. ‏`round.eta_s` כולל גם את **שלב האימות** (`readback`) כשיש לו אומדן שהשרת מדד בגלים קודמים של אותן מכונות (`forecast.machines[].stages_s.readback`, המכונה האיטית); **`round.eta_verify_s`** הוא החלק הזה בשניות, ו-`null` = האימות לא נכלל (אין היסטוריה, או שמכונה אחת בלי שלב מדוד) — לא 0, ולא קבוע מומצא. מגירה `writing` עם יתרה ובלי `eta_s` נמדד (גם כשהקצב שלה נמדד, אך עוד לפני הסף) מותירה את `round.eta_s` `null`. ב-`round`, `rate_bps` הוא **האיטית** מבין המגירות הכותבות שנמדדו ו-`eta_s` הוא **הארוך** — הגל נגמר כשהאחרונה נגמרת, וממוצע היה מסתיר מגירה שמפגרת. **#3598:** ‏`round.eta_s` הוא `null` גם כשיש מגירה `writing` שנשארו לה בייטים (`bytes_total > bytes_written`) ו-`rate_bps` שלה `null` — מגירה שלא נמדדה אינה נשמטת מה-`max` (ב-J1 הוצג "13 שניות" כשעל מגירה אחת נשארו 15.5GB); `rate_bps` של הגל נשאר האיטית מבין הנמדדות, והקונסולה נופלת אז להערכה לפי היסטוריה או ל"סיום לא נמדד". ⚠️ ‏`null` ≠ `0` (עיקרון 5): חלון שטרם נמדד, חלון ישן, חלון בלי תנועה, מגירה שאינה `writing`, גל שאינו `running` — כולם `null`, "לא נמדד"; מסך שמצייר אותם כאפס אומר "עצר". המסכים (הקונסולה, `guistate.sh`→`round=` ב-GUI) מדפיסים על `null` "לא נמדד". **טריות:** אין חותמת שרת — כל מסך מודד "עודכן לפני N שניות" מהרגע שבו **הוא** קרא בהצלחה (`updated=` ב-GUI), כדי שרענון שנכשל יראה גיל גדל ולא תמונה ישנה שנראית עדכנית.
- **טווח זמן הסיום ושלוש שורות המוח** (‏#3638, ‏#3667, נדב 01/12, מוקאפ ב' פריט 4) — ב-`round`: ‏**`eta_range_s`** = `{"low_s", "high_s"}` סביב `eta_s` (‏`ETA_RANGE_FAST` 0.78 ו-`ETA_RANGE_SLOW` 1.64 ב-`room.py`, פריטי `T-ETA-RANGE-*` בקטלוג של המוח; **הערכה מגל אחד** על ברזל, R2 18/11, שבו הוצג/בפועל נע בין 0.61 ל-1.29), `null` כש-`eta_s` הוא `null` — אין טווח סביב "לא נמדד", ולעולם לא טווח של 0. ‏**`eta_min_sample_s`** = ‏`ETA_MIN_SAMPLE_S` (90): כמה שניות עד שה-ETA הראשון נמדד, כדי שהמסך יגיד "זמן הסיום עוד לא נמדד, יחושב אחרי כדקה וחצי של שידור" בלי קבוע משלו. הקונסולה מציירת "נותרו בערך 6 עד 11 דקות" (מעגלת החוצה) ואינה מחשבת; שרת ישן בלי השדה — המספר כמו שהיה. ‏**`/room.brain_notes[]`** (ברמת התשובה, לא ב-`round`) — `[{kind, level, lead_he, text_he}]`, עד שלוש שורות מתחת לחדר: `wol_no_wake` (‏`warn`; מכונה שלא מתעוררת, `learn/wol.py`, רצף `FAIL_STREAK`), ‏`net_loss_jump` (‏`warn`; קפיצת אבדן החבילות, `learn/netloss.py`, ‏`latest_jumps`), ‏`wiring` (‏`info`, "המלצה:"; `learn/wiring.py`, רק כשיש ראיה ומה לעשות). המוח מציע ולא פוסל; אין ממצא = אין שורה, ומקור שנכשל = בלי השורות שלו (לא "הכול תקין"). נשמר 30 שניות לכל קבוצת משכפלים. הקוד: `server/rounds/room_brain_notes.py`.
- **`round.forecast` — זמן צפוי לפי היסטוריה** (‏#1843, ‏`server/learn/eta.py`) — `{"seconds", "ends_at", "why", "machines", "missing"}`, לגל `open` או `running` (אחרת `null`). לכל מחשב שיכפול בגל, **עם אותו מספר מגירות** שיש לו בגל: עד 5 הגלים האחרונים שלו שהסתיימו כולם (‏`wave_rates.stream.ended = "send_done"`, כל מגירה שלו `done` ב-`delivered`, הגל `closed`, לא ישיר, זרם ≥60ש' ו-≥1GB למגירה) → ‏`goodput_bps` = חציון (בייטים שהמגירות כתבו / מגירות / ‏`stream.wall_s`), ‏`fixed_s` = חציון (‏`closed_at − started_at` של הגל פחות `wall_s` — ההמתנה לבייט הראשון, האימות וההרחבה, כפי שנמדדו), ‏`seconds` = ‏`fixed_s + total_compressed_bytes / goodput_bps`. **#3549, גל של מנוע החתיכות:** אין לו `wall_s` ו-`ended` ברמה העליונה של `stream` (הכול תחת `stream.chunk`), ולכן משך הזרם שלו הוא `stream.chunk.first_pass_s` ו-`ended` הוא `stream.chunk.ended` (אותו מיפוי כמו `learn/tuning.py`); ההשלמה אחרי המעבר הראשון נופלת ל-`fixed_s`. לפני התיקון גלי חתיכות לא נכנסו להיסטוריה כלל, וההערכה (וגם `K16/TIME_FORECAST`) נבנתה מגלי udpcast בלבד. ‏`round.forecast.seconds` = **המכונה האיטית**; ‏`ends_at` = ‏`started_at + seconds` (‏`null` לגל פתוח). ‏`machines[]` — לכל מכונה: `mac`, ‏`drawers`, ‏`waves` (כמה גלים נמדדו), ‏`sessions`, ‏`goodput_bps`, ‏`fixed_s`, ‏`seconds` — המקור של המספר. ‏**`seconds: null` = "אין עדיין הערכה"**, לעולם לא 0, ו-`why` אומר למה: ‏`no_history` (‏`missing` — המכונות בלי גל כזה; **אין גזירה ממספר מגירות אחר**, #1842; **ואין גזירה מאימג' בגודל שונה ביותר מפי 2 לכל כיוון, #4331**: ‏`fixed_s` כולל את זנב ההשלמה, שגדל עם האימג' ועם הכונן האיטי, והמכונה שאין לה מדידה בטווח הזה נשארת `no_history`) · ‏`no_image_size` (אין `total_compressed_bytes` — כולל גל מדיסק חי, #715) · ‏`no_drives` · ‏`error` (החישוב נכשל — נרשם ב-log, המסך לא נופל). **הלמידה אינה חוסמת דבר** — רק מספר על המסך. הקונסולה: גל פתוח — "לפי היסטוריה: כ-X" בשורת ההמתנה; גל רץ — "צפוי להסתיים ב-HH:MM (לפי היסטוריה)" **רק עד ש-`eta_s` של #410 נמדד**; מאז "נותרו ~X" (הקצב בפועל) מחליף אותה, כך שההערכה מתעדכנת לפי מה שקורה עכשיו והשורה נשארת זהה לשורה של הגואי (‏`deploy_room_page.test.cjs`). השעה בשעון הדפדפן. ‏**`round.forecast.clock`** (‏#2684, וכן `forecast.clock` ב-`/overview.pulls[]` וב-`/tasks[]`) — `true` רק על ראיה חיובית שעון השרת מסונכרן (‏chrony `synchronized is True`, טרי; אותו `ClockTrust` ואותה קריאה כמו `session.forecast.clock` ב-hello, ‏`ctx.clock_trust`); `false` כשלא הוכח (כולל מדידה שנכשלה). ‏`seconds` ו-`ends_at` נשארים כפי שהם; **הקונסולה מציירת שעה רק כש-`clock === true`**, אחרת "לפי היסטוריה: כ-N דק'" (או "כ-N דק' נותרו" מהקצב שנמדד) — שעה משעון שרת שזז גרועה מהיעדר שעה. **הגואי של המשכפל מציג אותה** דרך `session.forecast` ב-hello (סעיף 3, #1843).
- **קצב הזרם וכרטיס "מצב הרשת"** (‏#989, ‏#3173, ‏#3978, `server/rounds/room_stream.py`) — ב-`round`: `throughput_bps` ו-`network`,
  ממנוע החתיכות. עד #3173 היו כאן `throughput_bps` ו-`loss_blocks`, המונים של `udp-sender`; ‏`loss_blocks` יצא מ-`round`
  (בלוקים של השולח הישן אינם חתיכות), והאריח "בלוקים שודרו שוב" ירד (#3978, אפשרות א, נדב 21/11). ‏`throughput_bps` =
  בייטים לשנייה בקו: הבייטים הדחוסים שהמעברים הראשונים **שהסתיימו** שידרו (`pass1[i].zbytes`), חלקי השניות שלהם בשעון
  המנוע (`ChunkEngine.stream_view`; בסוף הגל זה `stream.chunk.sent_bps / 8`). סבבי התיקון אינם בו. ‏`network` =
  `{"measuring", "state", "loss_permille", "repair_warn", "chunks", "lost_chunks", "repair_rounds", "multicast_chunks",
  "fetched_chunks", "first_pass_s", "stream_zbytes", "away", "paced_ms", "write_kbps"}` של **גל אחד**: ‏`chunks` = החתיכות
  של המעברים הראשונים; ‏`lost_chunks` = מה שלא הגיע בהם ושה-`skipped` של הדיסק אינו מסביר, של המחשב הגרוע (`null` =
  מחשב לא דיווח `skipped`); ‏`loss_permille` = `1000 × lost_chunks / chunks`; ‏`repair_rounds`, ‏`multicast_chunks`,
  ‏`fetched_chunks` = סבבי התיקון ומה שהם שלחו שוב במולטיקאסט וב-HTTP, כפי שהמנוע תכנן (נספרים **רק** בסבבי התיקון);
  ‏`first_pass_s` = שניות המעברים הראשונים; ‏`stream_zbytes` = הבייטים הדחוסים שעברו ברשת; ‏`away` = מכונות שהשרת
  איבד באמצע מעבר ראשון; ‏`paced_ms` = `{"wire", "disk"}`, כמה השולח ישן ל-`--kbps` (הרשת) ול-`--write-kbps` (דיסקי
  המשכפלים); ‏`write_kbps` = ה-`--write-kbps` של המעברים. ‏`state` = הכרעת השרת: `ok` (עד `NET_OK_PERMILLE` = 1‰, הוא
  `chunk_rate.LOSS_PERMILLE`), `loss`, `bad` (מעל `NET_BAD_PERMILLE` = 100‰), `null` = האבדן לא נמדד; ‏`repair_warn` =
  יותר מ-`NET_REPAIR_WARN_ROUNDS` (2) סבבי תיקון. שלושת הספים הם פריטים בקטלוג המוח (T-NET-OK, ‏T-NET-BAD, ‏T-NET-REPAIRS,
  `source = "estimate"`), לא הגדרות, ולא נמדדו על ברזל; הקונסולה אינה מחשבת סף. **המקור:** (1) הגל שהמנוע מחזיק עכשיו,
  כשהוא הגל הנוכחי של הסבב — עד שמעבר ראשון שלו הסתיים, `network` = `{"measuring": true, ...}` וכל המספרים `null`
  (הגל הקודם אינו הגל הזה), ו-`throughput_bps` נופל לגל הקודם; (2) אחרת הגל החדש ביותר של הסבב (חלון `created_at`..`closed_at`
  של הסבב, כמו `/room/history`) ש-`chunk_rate.record` רשם לו `wave_rates.stream.chunk`. אין גל כזה: `network: null`.
  ‏`null` בכל שדה = "לא נמדד" (עיקרון 5), לא 0: גודל או זמן לא ידועים, השרת אינו המשדר (מחשב בנייה, #715), או
  `learned_rate_enabled` כבוי (אז `chunk_rate.record` אינו רושם). ‏`repair_rounds: 0` הוא ספירה של המנוע. שורת `wave_rates`
  של השולח הישן (בלי `chunk`) אינה נקראת.
- **הקצב לגל** (‏#447 + קצב אוטומטי, הכרעת נדב 11/10: "השרת לבד מחליט") — **#3173:** הכללים שכאן שנשענים על המונים של `udp-sender` (‏goodput, ‏`climb`/`peak`/`back`/`held`, ‏`unsafe_rates`, ‏`dropped_clients`/`timeouts`, "המונה בסוף הגל") הם של השולח שהוסר; ענף הלמידה של #3173 מוחק אותם, ושורות `wave_rates` ישנות נשארות בטבלה ואינן נקראות להחלטה. הקצב של גל חתיכות — `chunk_rate`, למטה. ב-`round`: `wave_rate`, באיזה `--max-bitrate` הגל יוצא (או יצא) ולמה: `{"max_bitrate", "ceiling", "start", "basis", "by", "previous", "drives", "unknown_drives", "projected"}`. ‏`ceiling` = הגג: ‏`IMAGESRV_MAX_BITRATE` כפי שהוא, ובלעדיו `"900m"`; ‏`start` = קצב הפתיחה, `min(600m, הגג)` (‏`null` רק ב-`bad_ceiling`); ‏`max_bitrate` = מה שהשולח מקבל, **לעולם לא מעל הגג ולא מתחת לרבע מ-`start`** (600m → רצפה 150m). ‏`previous` = הגל שממנו נגזר הקצב (‏`null` — אין כזה): `{"session_id", "max_bitrate", "loss_blocks", "sent_bytes", "stream_bps", "rcvbuf", "drawers", "mac"}` — מה ש-udp-sender ספר בסוף אותו גל, ‏`null` = לא נמדד; ‏`rcvbuf` (הכרעת נדב 17/10) = סכום `udp_drops.rcvbuf` של מחשבי השיכפול באותו גל (‏`wave_rates.drops`, סעיף 4), ‏`null` = מכונה אחת לפחות לא דיווחה או דיווחה "לא נקרא"; ‏`drawers` = כמה מגירות היו למכונה שקבעה באותו גל; ‏`mac` (‏#1471) = מחשב השיכפול שהגל הקודם **שלו** קבע את הקצב (המינימום על המכונות). בחירות שנשמרו לפני #1471 — בלי `mac`. ‏(‏#1758) כשהקצב נקבע לפי goodput, ב-`previous` גם: ‏`rule: "goodput"`, ‏`wall_s` (משך הזרם של הגל ההוא בשעון, `null` = לא נמדד), ‏`goodput_bps` (ה-goodput של המכונה שקבעה **באותו גל**, בבייטים לשנייה למגירה; `null` = לא נמדד) ו-`best: {"session_id", "max_bitrate", "goodput_bps", "eff"}` — השיא שממנו נגזר הקצב; בלעדיהם — הכלל של לפני #1758. ‏`direct: true` — המשדר הוא מחשב בנייה (#715; השדה חסר בגל מספרייה): ‏`start` או `learned` בלבד, ראו `task.direct`. ‏`basis`: ‏`start` (מחשב שיכפול בגל — או כונן בלי `mac` — שאין לו גל קודם בזיכרון: **כל הגל** בקצב הפתיחה) · **‏goodput (‏#1758) — הכלל הראשי:** לכל מכונה, מ-10 הגלים האחרונים שלה באותו מספר מגירות, נקודת goodput לכל גל = סכום `bytes_written` של המגירות שלה שסיימו (`done`) ÷ מספר המגירות שלה בגל ÷ `wall_s` (‏`wave_rates.delivered` ו-`wave_rates.stream`, למטה); מגירה שלא סיימה תורמת אפס. נקודה דורשת `loss_blocks` שנקרא, `sent_bytes ≥ 10⁹`, ‏`wall_s ≥ 60` ושהמכונה דיווחה בסוף הגל — אחרת אין נקודה (לא נמדד ≠ איטי); שולח שנכשל (`ended: "send_failed"`) עם שידורים חוזרים מעל 0.1% = נקודה של goodput 0, ובלעדיהם — אין נקודה. ‏`eff` = ‏goodput ÷ (‏`max_bitrate` / 8). **השיא** — לכל קצב המדידה החדשה שלו; מהנמוך לגבוה, קצב גבוה מחליף רק כשה-goodput שלו גבוה ביותר מ-3% (ברזל 18/10: היעילות של 270m/361m/370m — ‏92.7%/90.9%/90.0%). ואז: ‏`back` (השיא לא רץ בקצב שלו, `eff < 0.8`, ואין מתחתיו קצב שנוסה — ‏×0.75) · ‏`peak` (השיא נמצא — נשארים בו: `eff < 0.8` ויש מתחתיו קצב שנוסה, או שמעליו קצב שלא היה מהיר יותר בפער של פחות מ-50m, או שהקצב שמעליו **לא בטוח**) · ‏`held` (בשיא עצמו שידורים חוזרים מעל 2% — מעבר לכל גל שהסתיים על ברזל, ‏1.70% ב-17/10 ו-1.47% ב-18/10 — או שבשיא אבדה מגירה עם שידורים חוזרים מעל 0.1%) · ‏`climb` (השיא רץ בקצב שלו: אין מעליו קצב שנוסה — ‏+100m; יש מעליו קצב בטוח שלא היה מהיר יותר, בפער ≥ 50m — באמצע הדרך אליו). **"לא בטוח"** = בגל ההוא אבדה מגירה (או נכשל השולח) עם שידורים חוזרים מעל 0.1% — מגירה לכתוב מחדש היא גל שלם, ולכן לא מחפשים ביניהם. **‏#1761 — האות הישיר מהשולח:** גל שבו udp-sender כתב `Dropping client` (‏`wave_rates.stream.dropped_clients > 0`; ‏udpcast מנתק מקלט רק כשההמתנה ל-REQACK פגה יותר מ-`--retries-until-drop` פעמים, senddata.c:930-967) — נקודה של goodput 0 ו**לא בטוח**, בכל סיום; ‏`Timeout notAnswered` בשיא עצמו מעל 5 לכל GB שנשלח (‏`timeouts × 10⁹ / sent_bytes > 5.0`, ‏`TIMEOUTS_PER_GB_HELD`) — ‏`held` (ברזל 19/10, משכפל 2, 1-2 מגירות, 19.5GB: פקיעות הן חלק רגיל מזרם שהצליח — עד 67 ב-577m, ‏3.4/GB, אפס ניתוקים ו-14/14 מגירות; פקיעה אחת ב-277m); ויומן שולח שלא נקרא (‏`dropped_clients`/`timeouts` ‏`null`, וכל גל מלפני #1761) — ‏`unmeasured` במקום `climb` (ירידה — ‏`back` — אינה צריכה אותו). **קצב לא בטוח אינו נשכח:** הוא נרשם בטבלת `unsafe_rates` (‏`{mac, drawers, rate_bps, session_id, at}`, מפתח `(mac, drawers, rate_bps)`, נכתבת ב-`record_stream` וב-`record_wave` — מי שמגיע שני), ואינה נמחקת. לכל מכונה נקראים הקצבים שנרשמו לה עם מספר מגירות עד max(שבגל, שנבחר ב-`_pick`) — קצב שלא היה בטוח עם פחות מגירות אינו בטוח עם יותר: קצב רשום בשיא או מתחתיו — ‏`held`; הקצב הקרוב מעל השיא — בחלון או ברשום — לא בטוח — ‏`peak`. **אבדן אינו מטרה** — הוא כבר בתוך `wall_s`; הוא הגנה רק בשלושת המקומות שלמעלה. נקודה יוצאת מהחלון אחרי 10 גלים, ולכן קצב שלא היה מהיר יותר נבדק שוב — אבל קצב **לא בטוח** לא (‏`unsafe_rates`, ‏#1761). **בלי אף נקודה** (גלים מלפני #1758, או גל שהמכונה לא דיווחה בסופו) — הכלל הקודם על הגל האחרון של המכונה, `up`/`down`/`held`/`unmeasured`: · ‏`up` (הגל הקודם נקי: ‏שידורים חוזרים עד הסף — `loss_blocks ≤ 0.001 × ⌈sent_bytes / 1456⌉` — **וגם** כל מחשב שיכפול בגל ההוא דיווח `rcvbuf`, וה**סכום** שלהם בתוך אותו תקציב — `rcvbuf ≤ 0.001 × ⌈sent_bytes / 1456⌉` (datagram של udpcast = בלוק) (הכרעת נדב 17/10; עד אז `loss_blocks == 0` בדיוק, ומחשב שיכפול שזורק מעט בכל קצב ירד ולא עלה לעולם: ‏600→450→337→252. "‏`rcvbuf` = 0 בדיוק" נפסל במדידה: ‏ses_54a923dd דיווח `rcvbuf=189`, ‏`loss_blocks=187` על ~13M בלוקים — אחוז זעיר, ובכלל אפס המכונה לא הייתה עולה לעולם) **וגם** לכל כונן שלו דגימה ב-`drive_rates` שעמד בה בקצב — חוץ ממגירות שהסוכן דיווח שנכשלו (`wave_rates.drops[mac].failed_drawers`; ‏rc2, ‏ses_54a923dd: מגירה שנפלה ב-`device offline` בדקה הראשונה חסמה עלייה של גל שהוכיח את הקצב), ולכל מכונה לפחות דגימה אחת — **וגם** הזרם עצמו רץ ב-80% מקצב הגל לפחות — `stream_bps ≥ 0.8 × max_bitrate / 8`, על פני `stream_s ≥ 60` שניות; התנאי השלישי כי `bytes_written` של כונן נספר אחרי פריסת הדחיסה — ‏+100m; קצב זרם חסר או קצר מדקה = `unmeasured`, נמוך = `held`) · ‏`down` (שידורים חוזרים מעל 0.1% מהבלוקים, `loss_blocks > 0.001 × ⌈sent_bytes / 1456⌉` — ‏×0.75) · ‏`held` (בין לבין: מעט שידורים חוזרים ומקלטים שהקרנל שלהם זרק מעל התקציב — `rcvbuf > 0.001 × ⌈sent_bytes / 1456⌉`, או כונן שלא עמד בקצב / בלי דגימה — נשאר) · ‏`unmeasured` (המונה של הגל הקודם לא נקרא, או `sent_bytes` אפס, או `rcvbuf` ‏`null` — נשאר; **לא נמדד אינו נקי**) · ‏`drawers` (‏#1842 — המכונה שקבעה ירשה מגל עם **פחות** מגירות, והקצב הוקטן לפי מספר המגירות; ראו "ולפי מספר המגירות" למטה) · ‏`learned` (כונן מוכר הוריד — הוא ב-`by`: `{"serial", "model", "mac", "port", "rate_bps"}`, ‏`rate_bps` בבייטים לשנייה = הקצב המוגבל הגבוה שנמדד לו בחלון) · ‏`ceiling` (הקצב היה עובר את הגג — נעצר בו) · ‏`disabled` (ההגדרה `learned_rate_enabled` אינה `"true"` — ‏`ceiling`, קבוע; ‏#3036, הכרעת נדב 12/11: לא `start`, והקצב הנלמד `learned_start_mbps` אינו משפיע) · ‏`bad_ceiling` (התקרה אינה `<מספר>[k|m|g]` — עוברת כמות שהיא, בלי למידה) · ‏`no_ceiling` — רק בגלים שנבחרו **לפני** הקצב האוטומטי (‏`max_bitrate` ‏`null`). **"הגל הקודם" — לפי מחשב שיכפול (‏#1471, הכרעת נדב 16/10):** בחדר מחליפים מגירות בכל גל, ולכן הזיכרון הוא של המכונה ולא של הכונן. לכל `mac` בגל — הגל האחרון ב-`wave_rates` (מתוך 50 האחרונים, לא הגל עצמו, לא גל `direct`, עם `max_bitrate` מספרי) שה-`mac` היה ב-`roster` שלו; הגל ההוא מוריש קצב לפי הכללים שלמעלה (`up`/`down`/`held`/`unmeasured` — נבחנים על **הגל ההוא כולו**: כל כונן שלו עמד בקצב, המונה והזרם שלו). הקצב = **המינימום על המכונות**, ו-`basis`/`previous` הם של המכונה שקבעה. מכונה שאין לה גל כזה (חדשה, או הוחלפה — `mac` חדש), או כונן בלי `mac` = `start` לכל הגל; הגל נמדד, ובפעם הבאה המכונה מוכרת. מגירות חדשות במכונה מוכרת **אינן** מחזירות לפתיחה — ההגנה מכונן איטי היא הזיכרון לכל כונן (`learned`, למטה) ובדיקת הכתיבה בסוכן. אין שינוי במבנה ה-DB: `roster` שמר `mac` מאז #447. **ולפי מספר המגירות** (הכרעת נדב 17/10): המעבד של מחשב השיכפול עובד לכל מגירה, וקצב שנלמד עם שלוש מגירות אינו מעניש גל של אחת — "הגל האחרון" של המכונה הוא האחרון שבו היו לה **אותו מספר** מגירות (ספירת ה-`mac` שלה ב-`roster`); בלעדיו — הקרוב במספר, ובתיקו **היותר** מגירות (קצב שעמד בעומס גדול בטוח לעומס קטן). **מגל עם פחות מגירות — הקצב מוקטן לפי מספר המגירות** (‏#1842): `min(הקצב שהגל ההוא מוריש, הקצב שהוכח × 0.75^log2(מגירות עכשיו ÷ מגירות אז))` — ‏×0.75 **לכל הכפלה** של מספר המגירות (2→4: ‏×0.75; 1→4: ‏×0.5625), ‏`basis: "drawers"`; "הקצב שהוכח" = השיא בכלל ה-goodput, או הקצב שהגל ההוא רץ בו בכלל הקודם. הכרעת נדב 20/10, על ברזל 19/10, משכפל 2, ‏19.5GB: סבב של 4 מגירות ב-432m — הקצב של 2 מגירות כמות שהוא (‏ses_5002758a) — ‏963k שידורים חוזרים, ‏623 פקיעות, ‏10:27; הבא, ב-324m (‏432 × 0.75) — ‏437k, ‏78 פקיעות, ‏9:18. ואם הקצב הנגזר עדיין בקצב שרשום ב-`unsafe_rates` למכונה (מספר מגירות עד הנוכחי) או מעליו — ‏×0.75 מתחת לנמוך שבהם. מגל עם **יותר** מגירות — כמות שהוא. עד #1842: מגל עם פחות מגירות "לכל היותר הקצב שהגל ההוא רץ בו" (`held`) — 432m של 2 מגירות על 4. ‏`drives` = כמה כוננים בגל (המגירות הטריות בפורטים שנבחרו, של המצטרפים — אותן ש-`ready_drives` סופר), ‏`unknown_drives` = כמה מהם בלי אף גל קודם בזיכרון; כונן לא מוכר **אינו מוריד** (לא מנחשים). ‏`projected: true` = גל `open`, הבחירה לפי מי שהצטרף עד עכשיו; ‏`false` = מה שנשמר כשהשולח יצא לגל (טבלת `wave_rates`). ⚠️ ‏`null` = לא ידוע: גל רץ/סגור שלא נשמרה לו בחירה — **לא** "התקרה". (עד הקצב האוטומטי גם מקור מחשב בנייה היה `null`; מאז הוא מוצג עם `direct: true`.) יומן `wave_rate` בכל יציאה של גל (`<session> <max_bitrate> basis=<…>[(loss=<אחוז|?>,rcvbuf=<מונה|None>)] [by=<דגם> <סידורי>] [from=<גל קודם> <קצב> rexmits=<מונה|None> mac=<המכונה שקבעה> drawers=<מגירות אז>/<מגירות עכשיו>]`; הסוגריים אחרי `up`/`held`/`down`/`unmeasured` — על מה הבסיס נקבע, למשל `basis=up(loss=0.04%,rcvbuf=0)`; ובכלל ה-goodput (‏#1758) גם השיא, היעילות שלו וה-goodput של הגל הקודם עצמו: `basis=climb(best=482m:52.0MB/s,eff=86%,goodput=52.0MB/s,loss=1.47%,rcvbuf=198228)`, אחרי `climb`/`peak`/`back`/`held`/`drawers`); כשל בבחירה — `drive_rates_failed`, והגל יוצא בקצב הפתיחה; כשל ברישום — `drive_rates_failed`, והגל אינו מושפע. **המונה בסוף הגל:** כשהשולח של השרת מסיים גל (‏`send_done`, ‏`send_failed` או `send_stopped`), ‏`wave_rates.stream` מקבל `{"sent_bytes", "loss_blocks", "stream_bps", "stream_s", "wall_s", "ended", "dropped_clients", "timeouts"}` (‏#1761: ‏`dropped_clients` / ‏`timeouts` = כמה שורות `Dropping client` / ‏`Timeout notAnswered` כתב udp-sender בלוגים הפר-מחיצתיים של הגל, מהקובץ כולו — ‏`sender.wave_events`; לוג אחד שלא נקרא = שניהם `null`, "לא נבדק" ולא אפס; ‏#1758: ‏`wall_s` = משך הזרם של הגל כולו בשעון — מהדגימה הראשונה שבה המונה של מחיצה 1 זז ועד `send_done`, כולל הזנב של השידורים החוזרים, ה-ACK האחרון והמעברים בין המחיצות, ובלי ההמתנה למקבלים ולשאלות SMART לפני הבייט הראשון; ‏`null` בגל שלא הגיע ל-`send_done`. ‏`ended` = האירוע שסגר את השולח: `send_done` / `send_failed` / `send_stopped`) — שני הראשונים סכום על כל המחיצות של הגל משורת ההתקדמות של udp-sender (אותם כללים כמו `loss_blocks` למעלה: מחיצה ששודרה בלי שורה מוכרת = שניהם `null`); ‏`stream_bps`/`stream_s` = הבייטים שהמונה זז חלקי השניות שבהן זז, מדגימה של השורה כל 0.5ש' בזמן שהשולח ממתין ל-udp-sender (קריאת קובץ מקומית, בלי תעבורה): מהדגימה הראשונה מעל אפס ועד האחרונה שבה גדל — בלי ההמתנה למקבלים ובלי ההמתנה ל-ACK האחרון; מחיצה שזזה בדגימה אחת לא תורמת, ובלי אף אחת — `null`. סימולציה, מחשב בנייה, או גל שלא נבחר לו קצב — אין מונה, והגל הבא אינו עולה.
- **כרטיס ההפצה בקצב לגל** (הכרעת נדב 15/10: "הכי מהר שאפשר, והשרת מגביל לפי כרטיס הרשת שלו") — ב-`wave_rate`: `link`, ‏`{"interface", "speed_mbps", "why", "applied"}` — מהירות הקישור של כרטיס ההפצה מ-`/sys/class/net/<if>/speed` (‏`drive_rates.read_link`, נקרא בכל בחירה). ‏`applied: true` (‏`speed_mbps` מספר חיובי, ‏`why` ‏`null`): **הגג = 90% מהקישור** (‏`900000` ביט לכל Mb/s) ו**הפתיחה = 60%** (‏`600000` לכל Mb/s) — על 1GbE **בדיוק** 900m/600m של היום, על 2.5G ‏2250m/1500m, על 10G ‏9000m/6000m; ‏`IMAGESRV_MAX_BITRATE`, כשהוגדר, נשאר גג — הנמוך מבין השניים, וגם הקצב מהזיכרון (`up`/`held`) לעולם אינו מעל הגג (`basis: "ceiling"`). **הרצפה אינה גדלה עם הקישור** — רבע מ-`min(start, 600m)`, כלומר 150m: כרטיס 10G בשרת אינו אומר שהמקבלים ב-10G. ‏`applied: false` = **ההתנהגות של היום בדיוק** (600m/900m), ו-`why` אומר למה המהירות לא נקראה: ‏`no_interface` · ‏`absent` (אין כרטיס/קובץ) · ‏`unreadable` (‏OSError — לינוקס מחזיר EINVAL כשהקישור למטה) · ‏`unknown` (‏`-1` או לא מספר) · ‏`virtual` (‏`device/uevent` אומר `DRIVER=` ‏vmxnet3/virtio_net/hv_netvsc/xen_netfront — המהירות היא הצהרת המארח, לא הקו) · ‏`not_wired` (השולח בלי קורא — בדיקות; ‏`server.main` מחבר תמיד). ‏bond = הסלייב האיטי (זרם מולטיקאסט אחד יוצא בסלייב אחד); סלייב שלא נקרא = ה-bond לא נקרא. **"לא נקרא" לעולם אינו 1GbE** (עיקרון 5). השדה חסר בגל ממחשב בנייה (#715, הזרם יוצא מהכרטיס שלו) ובגל שנבחר לפני השינוי. יומן `wave_rate` מוסיף `link=<if> <מהירות>Mb/s ceiling=<גג>` או `link=<if> <why> ceiling=900m`.
- **קצב הרשת של גל חתיכות נלמד מגלי חתיכות** (#3163, #3174, `server/rounds/chunk_rate.py`) — בסוף כל גל של מנוע החתיכות (`send_done`, `send_failed`, `send_stopped`) `wave_rates.stream` מקבל מפתח `chunk`: `{"asked_bps", "sent_bps", "achieved_bps", "loss_permille", "lost_chunks", "chunks", "packets", "lost_packets", "packet_loss_permille", "first_pass_s", "bytes", "cloners", "repair_rounds", "multicast_chunks", "fetched_chunks", "away", "ended", "skip", "teaches"}` (‏#3978: `multicast_chunks`/`fetched_chunks` = מה שסבבי התיקון שלחו שוב, ו-`away` = מכונות שאבדו במעבר ראשון -- המקור של `round.network` אחרי הגל; `null` = לא נמדד). ‏#3553: וגם `sendstats` = `{"read_ms", "readq_empty_ms", "reader"}` (`chunklog.sendstats_of` על לוג השולח, מסוכם על המעברים הראשונים של כל המחיצות; `reader` = `inline`/`thread`; `null` = לא נמדד: מחיצה שלא נקראה, שולח שלא הדפיס `sendstats`, או קורא שאינו ידוע) -- הראיה לכמה השולח חיכה לקובץ הספרייה (`server_io.library_wait`). ‏#3556: וגם `sendcounts` = שאר המונים של אותה שורה `sendstats`, בדיוק `chunklog.SENDCOUNTS` (`over_ms`, `readq_full_ms`, `lag_forgiven_wire`, `lag_forgiven_disk`, `forgiven_ms_wire`, `forgiven_ms_disk`, `enobufs`, `eagain`, `eintr`, `refused`), מסוכמים על המעברים הראשונים; שדה ששולח ישן לא הדפיס = `null` בתוכו, ו-`sendcounts` עצמו `null` = לא נמדד (מחיצה שלא נקראה). ההיסטוגרמה של ה-backlog וספירת ה-tick לפי סיבה (`cc_feedback_tick`) עדיין אינן בשולח. ‏#3295: וגם `behind` = `{serial: {"bytes", "seconds"}}`: לכל דיסק שהמקלט ויתר בשבילו על חתיכות במעבר ראשון ("the drive was behind"), החתיכות שהיו עמידות עליו בסוף המעברים האלה × ‏4MiB, והשניות שלהם (`ChunkEngine.rate_outcome`). דיסק שלא פיגר אינו בו. `asked_bps` = הקצב שהגל יצא בו; `sent_bps` = מה שהמנוע שידר במעבר הראשון: `stream_zbytes` (הבייטים הדחוסים של הפריימים, אותה יחידה ש-`chunkcast --kbps` מקצב ו-`asked_bps` מבקש) חלקי `first_pass_s`, בלי סבבי ההשלמה; `null` כשהגדלים לא ידועים (‏#3302: לא `bytes`, שהוא החתיכות לפני דחיסה — "לא נמדד" אינו "עמד בקצב"); `loss_permille` = חלקים שלא הגיעו במעבר הראשון ושה-`skipped` של הדיסק אינו מסביר (`repair.Plan.lost_in_net`, #3141), של המחשב הגרוע, מתוך חלקי המעבר, באלפית; `null` = לא נמדד (סוכן שלא דיווח `skipped`), לא אפס. **#4880 (הכרעת נדב 08/12) -- הבלם קורא חבילות, לא חתיכות:** `loss_permille` סופר חתיכות, וחתיכה שחסרה בה חבילה אחת אבודה כולה (ברזל 08/12, r3296: 0.02% מהחבילות = 396‰ מהחתיכות, והקצב ירד שלושה גלים ברציפות ב-25%). לכן `ChunkEngine.rate_outcome` נושא גם `lost_packets` ו-`packets` (חבילות הנתונים שהמחשב הגרוע לא קיבל במעברים הראשונים -- `loss_shape.lost + loss_shape.unseen_packets` של כל מקלט, #4440 -- ומתוך כמה חבילות היה אמור לקבל, `loss_shape.packets + loss_shape.unseen_packets`; המחשב הגרוע הוא זה שאיבד הכי הרבה חבילות, בכל מחיצה, והמחיצות מסוכמות) ו-`sample_of` מוסיף `packet_loss_permille` = `1000 × lost_packets / packets`. `null` בשלושתם = לא נמדד, לא אפס: מקלט שלא דיווח `loss_shape` (מקלט של מהדורה ישנה, או שלא סיים את המעבר), או דיווח בלי `unseen_packets` (מלפני #4440), או דיווח שאינו מסתדר (לא מספר שלם, יותר אבוד מצפוי), מבטל את המספר של כל הגל. **דגימה בלי מספר חבילות** (מקלט ישן, או דגימה ששמורה מלפני #4880): `packet_loss_permille` הוא `0` רק כש-`loss_permille` הוא בדיוק `0` (אף חתיכה לא חסרה חבילה = אף חבילה לא אבדה); כל מקרה אחר `null`, ו-`next_rate` **מחזיק** (`chunk_hold`): לא מקצץ -- זה היה הבאג -- ולא עולה, והשרת אומר זאת (שורת `chunk_rate_recorded` ביומן: `packet_loss=?`, ואזהרה בלוג `chunk rate: <גל> lost chunks (...) but its packet loss was not measured`). המספר שעליו הוחלט נשמר גם ב-`wave_rates.decision.previous.packet_loss_permille` (`null` = לא נמדד). `loss_permille` (חתיכות) נשאר כמו שהיה לכל מי שקורא אותו (למידת הכונן, מדד הקפיצה של netloss, מתאם הרשת). `achieved_bps` = `sent_bps` כפול החלק שהגיע, ורק כשהאובדן נמדד. `ChunkEngine.rate_outcome(session)` הוא המקור, ושם נקודת החיבור למדד של #3164 (`lost_chunks`). `teaches: false` ו-`skip` = למה: `ended=<אירוע>` (לא `send_done`) · `chunk_net_gap` (השרת איבד מחשב באמצע המעבר הראשון: ניתוק) · `target_failed` (#4653: יעד של הגל נכשל או נשלף -- מכונה שסיימה `failed`/`partial`, מגירה `failed` בדיווח, או שורה ב-`disk_failures`; האובדן שנמדד הוא של מי שנשלף ולא של הרשת, ו-`rate_outcome` נושא רק את המחשב הגרוע ולכן אי אפשר ללמוד מ"היעדים התקינים" בלבד) · `targets_unread` (מחשב שה-`targets_json` שלו לא נקרא: לא הוכח נקי) · `server_disk` (דיסק הספרייה עיכב, `server_io.bound`) · `too_short` (פחות מ-60ש' או מ-10^9 בייטים) · `no_first_pass` · `no_decision`. הגל הבא (`choose` → `chunk_rate.adjust`, דרך `decide(adjust=)`): הקצב של הגל האחרון **שלימד** (עד 50 הגלים האחרונים) — אובדן **חבילות** (`packet_loss_permille`, #4880) מעל `LOSS_PERMILLE` = קיצוץ ל-`CUT_PERCENT` אחוז (`basis: "chunk_down"`); אובדן חבילות שנמדד בתוך הסף והמנוע עמד ב-80% מהקצב שהתבקש = `STEP_MBPS` למעלה (`chunk_up`), אבל לא למספר מחשבים גדול ממה שהגל לימד עליו; אחרת נשאר (`chunk_hold`). **#3498, שחרור הורדה שהשרת מסביר** (`chunk_rate.server_release`, נקרא מ-`adjust` רק כשהבסיס היה יוצא `chunk_down`): הגל ש"הוריד" הוא הגל האחרון שלימד, וגלים שלא לימדו (`server_disk`) אינם מחליפים אותו אף פעם, ולכן ההורדה נשארה לתמיד (LabRoot 15/11: 892m -> 669m ואז כל גל `KEEP 669m(chunk_down)`, נשלח כ-312Mb/s). כעת, אם **כל אחד** מ-`RELEASE_WAVES` (2) הגלים האחרונים אחרי הגל שהוריד מקיים **שני** תנאים -- (1) `skip == "server_disk"` (הגבול שנמדד הוא דיסק הספרייה, לא `chunk_net_gap`/כשל/קצר) **וגם** השולח עצמו לא ישן בגלל הקצב שלו (`--kbps`, `--write-kbps`) יותר מ-`100 - CUT_PERCENT` אחוז (25) ממעבר הראשון -- התווית לבדה אינה ראיה (ברזל 15/11, `lab/metal-1115-compare`: גלי המנוע החדש סומנו `server_disk` עם util של 30-34% ו-await של 15.5ms על כל הגל, בזמן שדיסק הספרייה היה פנוי 64% מהזרם והשולח ישן 74% ב-`hrtimer_nanosleep`, מוחזק ב-`--write-kbps`) ו-(2) `sent_bps` נמוך מ-`CUT_PERCENT` אחוז (75) מ-`asked_bps` של אותו גל (רחוק מהתקרה: הורדה ל-75% אינה יכולה לשנות זרם שלא מגיע ל-75% ממה שביקשו) -- ההורדה אינה נשמרת: `basis: "chunk_release"`, קצב הגל האחרון + `STEP_MBPS`, בהדרגה, עד התקרה (`cap_of`). הסף בהשוואה למדידה עצמה ובקבוע של הכלל, **לא** מספר בלי מקור. `sent_bps`/`asked_bps`/`paced_ms` לא נמדדו = `UNDECIDED`, וכל תשובה אחרת (מעט גלים, גבול אחר, זרם קרוב לתקרה) = `KEEP`: ההורדה נשארת כמו קודם. גל שמלמד אבדן אמיתי (דיסק תקין) הוא הגל האחרון שלימד -- והוא מוריד מעצמו. ההחלטה והראיה נשמרות ב-`wave_rates.decision.previous.release` = `{"verdict": "RELEASE"|"KEEP"|"UNDECIDED", "why", "asked_bps", "waves": [{"session_id", "skip", "teaches", "asked_bps", "sent_bps"}]}`, ומועתקות ל-`start_check.release` ולשורת `WAVE_START` של K8 (`reason`: `[release=<פסק>: <סיבה>]`). הסף והמספר הם קבועי פתיחה, לא נמדדו על ברזל. **`paced_ms`** (חדש ב-`wave_rates.stream.chunk`, ב-`ChunkEngine.rate_outcome` ובהחזרה של `sample_of`): `{"wire": ms, "disk": ms}` -- כמה זמן `chunkcast send` ישן ל-`--kbps` ול-`--write-kbps` במעברים הראשונים (השורה `paced <wire_ms> <disk_ms>` האחרונה בלוג של כל מחיצה, `chunklog.paced_of`, מסוכם על המחיצות); `null` אם לא כל מחיצה נקראה (לוג חסר, שולח שאינו `chunkcast`) -- לא אפס. **מה שעדיין חסר:** מונה של זמן ההמתנה של השולח **לקריאה** מהדיסק (הוא סופר רק את השינה לשני הקצבים); "לא ישן בגלל הקצב שלו" היא הראיה שיש, ומונה המתנה-לקריאה ב-`chunkcast send` יהיה הראיה החיובית. לעולם לא מעל הנמוך מבין הגג של הגל (`choose`: הכרטיס, המחשב האיטי, `IMAGESRV_MAX_BITRATE`) לבין `brain_net_ceiling_mbps` פחות מה ש-HTTP שומר לעצמו (`budget.FLOOR_BPS`; `chunk_cap`, ו-`previous.capped_by`), ולעולם לא מתחת לרצפה של `choose` (150m). בלי גל שלימד: הקצב של היום, בלי שינוי. `learned_rate_enabled` כבוי: לא נרשם דבר ולא משתנה דבר. הספים הם קבועי פתיחה בקוד, **לא** הגדרות (הכרעת נדב 14/11: ספים טכניים — של המוח, שיכול לכייל אותם מהזיכרון): `LOSS_PERMILLE` (1), `STEP_MBPS` (100), `CUT_PERCENT` (75) — הועתקו מהשולח הישן (udpcast, עד #3173: `LOSS_DOWN_RATIO`, `STEP_UP`, `DOWN_FACTOR`), לא נמדדו על chunkcast. יומן: `chunk_rate_recorded` בסוף כל גל, `chunk_rate_failed` בכשל (הגל יוצא בקצב של היום).
- **תקרת רשת נלמדת לכל נתיב -- בצל** (#3462, `server/brain/netcap.py`). אין סכמה חדשה: `netcap.learn(conn, interface, macs, loss_permille)` קורא את `wave_rates` (`MEMORY_SCAN` הגלים האחרונים) ומחזיר לכל נתיב -- `card:<interface>` (`decision.link.interface`) ו-`cloner:<mac>` (רשימת הגל) -- `{"path", "bps", "waves", "session_id", "lossy_bps", "disk_unmeasured"}`. `bps` = **הקצב הגבוה ביותר שהוכח בלי אבדן**: `min(asked_bps, sent_bps)` של גל שלימד (`stream.chunk.teaches`, בלי `skip`), ש-`loss_permille` שלו נמדד ועד `chunk_rate.LOSS_PERMILLE`, **וש`netcap._pushed` נותן ראיה חיובית שהרשת ולא השולח הגבילה אותו (#3536)**: `server_io.basis == "ok"` (דיסק הספרייה נמדד ולא קבע; `None` = לא נמדד, **אינו הוכחה**), השולח נמדד ולא ישן לקצב שלו מעל `SENDER_ASLEEP_MAX` מהמעבר הראשון (`server_io.sender_asleep`: `paced_ms` ו-`first_pass_s` של הדגימה; חסר = לא נמדד = אין הוכחה. #3553: `server_io.basis` של גל חתיכות כבר אינו נקבע לפי השינה הזאת אלא לפי המתנת השולח לקובץ הספרייה, ולכן גל חתיכות יכול להגיע ל-`ok`; השינה והקצב נשארים תנאים נפרדים כאן), והוא שלח לפחות `drive_rates.KEEP_UP` ממה שהתבקש (`sent_bps` חסר או 0 = אין הוכחה). גל נקי בלי הראיה הזאת אינו מוכיח ואינו מבטל. ברזל 16/11 (`metal-1116-r12`): בכל ריצות החתיכות השולח ישן 63-66% ושלח 349-372Mb/s מתוך 669m, ו"התקרה" שנלמדה (371m) הייתה הקצב שלו -- מאז `UNPROVEN`. `disk_unmeasured` נשאר במבנה (תמיד `false` לנתיב עם הוכחה). ⚠️ `KEEP_UP` ו-`SENDER_ASLEEP_MAX` ניחוש מנומק, לא כויל על chunkcast; הכלל שמרני (גל שהשולח ישן בו מעל הסף נדחה גם אם עמד בקצב). גל עם אבדן מעל הסף (שלימד) מבטל באותו נתיב הוכחות מקצב שווה או גבוה ממנו (`lossy_bps` = הקצב הנמוך ביותר שאיבד), לא הוכחות מקצב נמוך; `loss_permille` הוא של המחשב הגרוע, ולכן האבדן נחשב לכל משכפל בגל. **אין הוכחה = `bps: null` = אין תקרה**, לא מספר. `netcap.bound(bits, caps)` הוא ה-`min` הטהור ונקודת החיבור (מי שמוסיף תקרה -- תקרת שרת, `waveeta` -- מוסיף מפתח עם `{"bps": N}`). **השימוש בצל בלבד:** `chunk_rate.start` קורא ל-`netcap.shadow`, שרושם ב-`brain_decisions` שורה אחת לגל (`mode=shadow`, `rule=K8`, `action=WAVE_NETCAP`, `verdict` = `WOULD_CAP` / `WITHIN` / `UNPROVEN`, ראיות `asked=`, `would=` ושורה לכל נתיב). **הקצב של הגל אינו משתנה.** לא נמדד על ברזל: הסף והחלון הם של `chunk_rate`. **#4427 (הכרעת נדב 01/12): בדיקת קיבולת רשת של `netcap.PROBE_SECONDS` (10) ש' לפני גל, רק לנתיב שאין עליו הוכחה** (`netcap.probe_paths`: `card:`/`cloner:` עם `bps: null`, לא `server:`). בצל, ראיה אחת בשורת `WAVE_NETCAP`: `probe=NEEDED secs=10 paths=<נתיבים>`, `probe=NOT_NEEDED secs=10`, או `probe=unmeasured secs=10` כשאין נתיבי רשת בכלל (לא נקרא אינו "לא נדרש"). **הבדיקה רצה בפועל (פרוסה שנייה, בצל)** -- `server/brain/netprobe.py`, `netprobe_api.py` ו-`agent/lib/hw/netcapprobe.sh`. **הצעה:** תשובת ה-hello של משכפל נושאת `net_probe: {"seconds": 10, "token": "<hex>"}` רק כשאין סבב פעיל ואין גל פתוח או רץ (`sessions.state` `open`/`running`), ל-`cloner:<mac>` אין הוכחה (`probe_paths`), לא נבדק ב-`netprobe.RETRY_S` (900) האחרונות (גם מדידה שנכשלה לא חוזרת בכל hello), ואין בדיקה אחרת בעיצומה -- **אחת בכל פעם בכל השרת** (כרטיס חי `GRANT_TTL_S` = 40 ש'). השדה חסר כשאין הצעה. **שידור:** `GET /api/v1/agent/netprobe?mac=&token=` (פורט הסוכן, זיהוי לפי חכירת DHCP כמו `ask-answer`): אפסים מהזיכרון, בלי דיסק בשום צד, **משך קבוע** `SECONDS` (10) עם תקרה קשיחה `MAX_SECONDS` (12); 409 `no_probe` בלי כרטיס חי, 409 `busy` כשנפתח סבב או גל אחרי ההצעה, **ו-409 `already_streamed` לבקשה שנייה עם אותו כרטיס (כרטיס אחד = זרם אחד, וכרטיס אחד בכל השרת)**; **באמצע השידור נבדק כל שנייה שעדיין אין סבב או גל, ואם נפתח אחד או שהקריאה נכשלה הזרם נקטע** והמדידה הקצרה היא `UNMEASURED`. **תוצאה:** `POST /api/v1/agent/netprobe` גוף `{"mac", "token", "bytes", "elapsed_ms", "rc"}` -- מה ש-curl במשכפל מדד, כמו שהוא; הסוכן אינו שופט. `netprobe.judge` מחליט: **מדידה רק מראיה חיובית** (בייטים חיוביים, `rc` 0, זמן בין 80% מהמשך לתקרה ועוד 5 ש'); אחרת `UNMEASURED` בשמו עם הסיבה (עיקרון 5). התשובה `{"ok", "verdict", "bps"}`; 409 `no_probe` בלי כרטיס חי. הכרטיס נשרף בתוצאה. **ההוכחה:** שורת `brain_decisions` (`rule=K8`, `action=NETCAP_PROBE`, `verdict` `MEASURED`/`UNMEASURED`, ראיה `bps=<N>`), בלי טבלה חדשה. `netcap.learn` קורא אותה (`_probes`) כהוכחה לנתיב `cloner:<mac>` **רק כשאין לו הוכחה מגל** (`waves: 0`, `session_id: "probe:<id>"`); גל נקי תמיד גובר, וגל עם אבדן בקצב שווה או נמוך ממנה מבטל אותה. `UNMEASURED` אינה הוכחה לכלום. ⚠️ מה שנמדד הוא קצב TCP של משכפל אחד מול השרת: **חסם תחתון** לנתיב (גם השולח או ה-TLS יכולים להיות הגבול), ואינו מוכיח שמולטיקאסט בקצב הזה נקי מאבדן. **הקצב של הגל אינו משתנה.** הספ `T-NETCAP-PROBE-S` בקטלוג, `source=measured` (LabRoot, 01/12).
- **שני קלטים של קצב הגל שלא עברו למנוע החתיכות ב-#3173: goodput לכל משכפל, והקצב שמשכפל נפל בו** (#3977, `server/brain/rateinputs.py`, נקרא מ-`chunk_rate.record` ומ-`chunk_rate.adjust`) — שניהם חלק מ-K8, **בצל כברירת מחדל** (המתג `brain_rate_inputs`, בסוף הסעיף), ושניהם יכולים רק **להחזיק או להוריד** את מה שה-AIMD נתן: אף פעם לא להעלות, ואף פעם לא מתחת לרצפה של `choose`. **מה נוסף ל-`wave_rates.stream.chunk`:** `goodput` = `{mac: {"bps", "drives"}}` — מה שהמגירות של כל משכפל כתבו במעברים הראשונים: סכום `drives[mac][serial]` (בייטים דחוסים) כפול 8, חלקי `first_pass_s`, חלקי מספר המגירות שנמדדו (`drives`); מגירה `null` לא נספרת, משכפל בלי מגירה שנמדדה אינו במילון, ו-`null` = לא נמדד דבר (לא אפס). `away_macs` = רשימת המשכפלים שהשרת הפסיק לספור בין החיים במעבר ראשון (`ChunkEngine.rate_outcome`, ליד `away` שהוא המספר); `null` = המנוע לא אמר מי. **goodput (`rateinputs.peak`):** רק כשה-AIMD נתן `chunk_up`. מבין `GOODPUT_WINDOW` (10) הגלים האחרונים שלימדו, נקודה היא גל ששידר אותו זרם כמו הגל האחרון (`stream_zbytes` זהה), רץ בקצב שביקש (`sent_bps` ≥ `KEEP_UP` × `asked_bps`), ושכל משכפל של הגל היוצא נמדד בו עם אותו מספר מגירות. לכל קצב המדידה החדשה; מהנמוך לגבוה, קצב גבוה מחליף רק כשמשכפל אחד כתב בו יותר מ-`GOODPUT_NOISE` (3%). קצב שנוסה מעל השיא ולא היה מהיר יותר = `basis: "chunk_peak"`, הקצב של השיא (`PEAK`); השיא הוא הקצב הגבוה שנוסה = `CLIMB`, בלי שינוי; הגל האחרון אינו נקודה (`last_wave_not_measured`) או שנוסה קצב אחד (`one_rate_tried`) = `UNDECIDED`, בלי שינוי. **הקצב שמשכפל נפל בו (`rateinputs.remember_drops`, `wall_of`, `unsafe`):** בסוף גל, כל משכפל ב-`away_macs` נרשם ב-`brain_decisions` (`rule=K8`, `point=#3977`, `action=CLONER_DROP`, `verdict=DROPPED`, ישות `machine`, ראיה `{"asked_bps"}`). לפני כל גל, לכל משכפל שבו נקראות הנפילות של `UNSAFE_AGE_DAYS` (90) הימים האחרונים דרך `memory.decisions`: נפילה מופרכת בגל נקי שלימד (אבדן נמדד ולא מעל `LOSS_PERMILLE`), עם המשכפל, בקצב שלה או מעליו, אחריה; פחות מ-`UNSAFE_MIN_DROPS` (2) נפילות שנשארו = אין חומה (`few_drops`); `REPROBE_WAVES` (3) גלים נקיים אחרי הנפילה האחרונה = החומה נוצלה (`spent`); אחרת החומה היא הקצב השני מלמטה של הנפילות. גל שהקצב שלו על החומה הנמוכה של המשכפלים שבו או מעליה יוצא צעד אחד (`STEP_MBPS`) מתחתיה: `basis: "chunk_unsafe"` — גם כשאין אף גל שלימד (אז `previous.session_id` הוא `null`), וגם כש-`chunk_rate.start` מחליף קצב ישן בבדיקת הכתיבה (`start_check.why` מקבל `unsafe_wall`). זיכרון שלא נקרא = `UNDECIDED`, בלי שינוי. המשכפל אינו מוצא מהגל. **הרישום:** `wave_rates.decision.previous.goodput` = `{"verdict", "why", "rate", "tried": [{"session_id", "rate", "bps": {mac: bps}}]}` ו-`previous.unsafe` = `{"verdict": "WALL"|"NO_WALL"|"UNDECIDED", "why", "rate", "mac", "cloners": {mac: {"drops", "why", "wall"}}, "unread"}` (חסר כשלאף משכפל בגל אין נפילה בזיכרון), ושורה לכל אחד ב-`brain_decisions` (`action=WAVE_GOODPUT` / `WAVE_UNSAFE_RATE`). הספים הם קבועי פתיחה בקוד, **לא** הגדרות, עם שורה ב-`catalog.toml` (`T-GOODPUT-NOISE`, `T-GOODPUT-WINDOW`, `T-UNSAFE-DROPS`, `T-UNSAFE-AGE`): כולם הערכות, אף אחד לא נמדד על מנוע החתיכות. `learned_rate_enabled` כבוי: לא נרשם דבר ולא משתנה דבר. **שני שומרים מהגל הקודם (#3977, 16/12, `rateguards.holds`, נקרא מ-`_inputs`):** כשה-AIMD נותן קצב מעל הקצב שהגל הקודם שלימד יצא בו, גל הקודם ששילם על הקצב שלו ב-`repair_rounds` מעל `REPAIR_ROUNDS_PER_GB_MAX` (0.25) לכל GB של `stream_zbytes` (גל של לפחות `MIN_STREAM_GB`), או שמשכפל של הגל הנוכחי קיבל מהקרנל חוצץ קבלה קטן ממה שביקש (`rcvbuf_bytes` מול `rcvbuf_asked`, 16MB כשלא דווח), מחזיק את הגל בקצב של הגל הקודם: `basis: "chunk_hold"`, `previous.guards` = `[{"action": "WAVE_TIMEOUTS"|"WAVE_RCVBUF", "verdict": "HOLD"|"GUARD", ..., "mode", "aimd_bps", "would_bps"}]` (חסר כשאין), ושורה ב-`brain_decisions` (`action=WAVE_TIMEOUTS` / `WAVE_RCVBUF`, ישות הסבב הנוכחי, עם שני הקצבים). רק עלייה מוחזקת: הקצב אינו יורד מתחת לקצב הגל הקודם, ו`UNDECIDED` (לא נמדד) משאיר את הקצב כפי שהוא. אותו מתג כמו שני הקלטים: ב-`shadow` (ברירת המחדל) השורה נרשמת והקצב הוא של ה-AIMD. **המתג `brain_rate_inputs`** (נדב 21/11: "צל 3 פעמים ואז בלי צל פעם אחת ולבדוק עם Jev אם היה נכון"; `off` / `shadow` / `enforce`, **`shadow` היא ברירת המחדל**, ‏`GET`/`POST /api/console/settings`, מנהל בלבד, בלי שורה בקונסולה; ערך אחר נדחה ב-400, וערך שמור שאינו אחת משלוש המילים או שלא נקרא = `shadow`): ב-`shadow` שני הקלטים מחושבים בדיוק כמו ב-`enforce`, כל הכרעה נרשמת ב-`brain_decisions` עם `mode: "shadow"` ו-`outcome: "shadow"`, והקצב שהגל יוצא בו וה-`basis` שלו הם של ה-AIMD, בלי שינוי. בכל הכרעה (גם ב-`enforce`), בשורה וב-`previous.goodput` / `previous.unsafe`: `mode`, ‏`aimd_bps` (הקצב בלי שני הקלטים) ו-`would_bps` (הקצב איתם) -- שניהם אחרי הרצפה של `choose` ולפני תקציב הרשת (`chunk_cap`), שיכול רק להוריד אותם; `would_bps` < `aimd_bps` = הקלט היה מוריד את הקצב. נפילה (`CLONER_DROP`) נרשמת גם ב-`shadow` (עם `mode: "shadow"`), והנפילות של גלי הצל הן החומה של הגל הראשון ב-`enforce`: הקריאה אינה מסננת לפי `mode`. ב-`chunk_rate.start`, חומה של גל שהוכרע ב-`shadow` אינה מחזיקה את הקצב: `start_check.unsafe_wall` = `{"mode", "would"}` אומר מה הייתה עושה (ב-`enforce` אותו שדה, ו-`why` מקבל `unsafe_wall`). ב-`off`, או כש-`brain_veto_mode` הוא `off`: דבר לא מחושב, לא נרשם ולא נזכר (המדידות `goodput` ו-`away_macs` ב-`wave_rates.stream.chunk` נשארות). ההגדרה נקראת בכל גל, בלי הפעלה מחדש של השרת.

- **נקודת ההתחלה של גל חתיכות, ושרת עמוס** (#3269, `chunk_rate.start`, `chunk_rate.server_pressure`) — `ChunkEngine.wave_start(session_id, bits, {(mac, serial): MB/s})` נשאל פעם אחת לגל, אחרי שהמגירות של המחיצה הראשונה התייצבו (אז בדיקת הכתיבה של הגל ידועה). קצב שנבחר מבסיס נלמד (`learned`, `climb`, `peak`, `back`, `held`, `up`, `down`, `drawers`, `unmeasured`, `fleet`, `chunk_*`) שהוא ישן (`STALE_HOURS`, 12 שעות), ממשכפל אחר, ממספר מגירות אחר, או שבדיקת הכתיבה של היום רחוקה ממה שנלמד ביותר מ-`PROBE_DIFF_PERCENT` (50%; בלי ערך להשוואה = `no_reference`) — מוחלף ב-min(בדיקת הכתיבה האיטית בגל, `cap_of`), לא מתחת לרצפה (`basis: "probe"`). מגירה בלי בדיקת כתיבה = הקצב שנבחר (`no_probe`). `wave_rates.decision.start_check`: `{"was", "was_basis", "why", "probe_mbps", "cap", "capped_by", "from": {"session_id", "at", "mac", "serial", "ref_mbps"}}`; שינוי = שורת `wave_rate` שנייה ביומן; כל החלטה = שורה ב-`brain_decisions` (`rule=K8`, `point=#3269`, `action=WAVE_START`, `verdict=PROBE/KEEP`). גל שבו `server_io` הראה `server_disk` (#3365: util ו-await של דיסק הספרייה; **לא** PSI של המערכת כולה, #3367 — ב-LabRoot דיסק השורש הדליק `psi_some` של 9-38% בזמן שדיסק הספרייה היה פנוי): `chunk.skip = "server_disk"` (לא מלמד), ו-`drive_rates.record_wave` אינו רושם דגימה שלא עמדה בקצב (`wave_rates.stream.drives_unlearned = {"reason", "serials"}`, יומן `drive_rates_unlearned`, `brain_decisions` `verdict=UNLEARNED`). דגימה שעמדה בקצב נרשמת כרגיל. **#4878, אובדן ברשת:** גם בלי `server_disk`, דגימה מתחת ל-`KEEP_UP` אינה נרשמת (אותו `drives_unlearned`, עם `reason = "net_loss"`) כשהאובדן ברשת מסביר את הפער מהמוצע: `chunk.loss_permille` נמדד וגדול מאפס, `chunk.behind` נמסר ואין בו את סידורי הכונן (המקלט לא ויתר על חתיכות בשבילו), והכונן עמד ב-`KEEP_UP` × המוצע × (1 − האובדן) — מה שהגיע אליו. אובדן שלא נמדד (`null`), `behind` שלא נמסר, או כונן שאיטי גם מעבר לאובדן — נלמדים כמו קודם. (מדידה: LabRoot 08/12, אובדן UDP של 0.02% הפיל 39.6% מהחתיכות ולימד כונן של 220MB/s קצב של 36MB/s; הירידה של הקצב שיוצא ב-492m, 369m, 276m באותן ריצות היא `chunk_down` של האובדן, לא זיכרון הכוננים.) שני הספים (`STALE_HOURS`, `PROBE_DIFF_PERCENT`) הם קבועי פתיחה בקוד (`chunk_rate.py`), **לא** הגדרות (הכרעת נדב 14/11: ספים טכניים — של המוח). **קצב הכונן בגל חתיכות נלמד מהשידור בלבד** (#3296): `decide` מסמן גל של מנוע החתיכות ב-`wave_rates.decision.engine = "chunk"`. `ChunkEngine.rate_outcome` מוסיף `stream_zbytes` (הבייטים הדחוסים שהמעברים הראשונים שידרו, לפי אורכי הפריימים באינדקס) ו-`drives` (`{mac: {serial: בייטים דחוסים}}`: מה שהיה עמיד על כל כונן כשהמעבר הראשון של כל מחיצה הסתיים; כונן שחסר במעבר אחד = `null`), ושניהם נשמרים ב-`wave_rates.stream.chunk`. `drive_rates.record_wave` רושם לכונן של גל כזה `rate_bps` = הבייטים שלו מהשידור חלקי `first_pass_s`, ו-`cap_bps` = `stream_zbytes` חלקי `first_pass_s` (מה שהשידור הציע לו), ולא את `bytes_written` חלקי `first_moved_at → moved_at`, שכולל את ההשלמה ב-HTTP ואת ההמתנה להשלמה של מגירה שכנה. כונן בלי מדידה כזו אינו נרשם: `wave_rates.stream.drives_unmeasured = {serial: why}`, ‏`why` = `no_first_pass` (אין מדידה של המעברים הראשונים, או שהחדר נסגר לפני `send_done`) · `not_in_first_pass` · `http_majority` (רוב מה שכתב הגיע ב-HTTP: הגל אינו מלמד אותו ירידה); יומן `drive_rates_unmeasured`, ‏`brain_decisions` (`point=#3296`, `action=DRIVE_MEMORY`, `verdict=UNLEARNED`). **`learned_rate_enabled` כבוי** (#3046): `record_wave` אינו רושם שורת `drive_rates` לאף מגירה, בשני המנועים; `wave_rates.drops` ו-`delivered` (מוני הגל) נרשמים כרגיל.

  **המקבלים (15/10 ב'):** ‏`cloner` = מחשב השיכפול האיטי בגל, ‏`{"mac", "speed_mbps", "source", "why", "assumed"}` (‏`nic_speed` של `GET /machines`; ‏`assumed` = כל ה-MAC-ים שמהירותם הונחה). **מחשב שמהירותו לא ידועה מונח 1Gb/s וחוסם** (הכרעת נדב, שמרני). הגג והפתיחה = הנמוכים מבין כרטיס השרת (שרת שלא נקרא — הגג של היום, ‏`IMAGESRV_MAX_BITRATE` או 900m, ופתיחה 600m) לבין 90%/60% מהמחשב האיטי; **גם בגל ישיר** (המקבלים אותם מקבלים). בשוויון — המונח נבחר, כדי שהמסך יאמר שהתקרה נשענת על הנחה. ‏`cap_by`: ‏`configured` (‏`IMAGESRV_MAX_BITRATE` הוא הנמוך) · ‏`cloner` (המחשב האיטי נמוך מכרטיס השרת, או שהשרת לא נקרא) · ‏`server` · ‏`null` (שום דבר לא נקרא — של היום). שורת החדר: "תקרה לפי <מכונה>: 1Gb/s", ועם הנחה — "(הנחה — המהירות לא ידועה)". היומן מוסיף `cloner=<mac> <N>Mb/s <manual|reported|assumed_1g(<why>)> assumed=<n> cap_by=<…>`. ⚠️ שינוי התנהגות: ‏`IMAGESRV_MAX_BITRATE` מעל 900m אינו מגביה עוד את הגג כשמחשב בגל ב-1G (מדווח או מונח).
- **`POST /api/console/room`** — פתיחה: `{"image_id", "target_drives", "expand_partition"}`
  (האחרון רשות — ראו `session.expand_partition` לעיל; חל על **כל** גלי
  הסבב, לא רק על הראשון). פותח את הגל הראשון (ותופס את חריץ הסבב היחיד במערכת — 409 אם יש סבב פעיל) ומעיר את כל החדר ב-WoL. אחרי כשל מפורש זו גם פעולת ה"פתח מחדש": היא משאירה את רשומת ה-`failed` הקודמת ככשל היסטורי ופותחת סבב וגל חדשים; שום שעון אינו עושה זאת במקומה.
  ב-`target_slots[].ports`, ‏`port` נשאר מספר `ataN`; הוא חוקי רק אם
  `sata:<port>` נמצא ב-`drawer_slots` האפקטיבי של המכונה. בלי מיפוי מותאם
  זה בדיוק הכלל הישן `1..drawer_count`.
  **NVMe ו-SAS/SCSI (‏#3561, הכרעת נדב 01/12: "בדיוק כמו SATA"):** פריט של `target_slots` נושא גם
  **`keys`** — מפתחות החיבור של המגירות האינן-SATA שנבחרו (‏`nvme:<PCI>`, ‏`scsi:<PCI של ה-HBA>:<ערוץ>:<יעד>`; **מחרוזת,
  לעולם לא מספר פורט מומצא**): `{"mac": "...", "ports": [1], "keys": ["nvme:0000:03:00.0"]}`. כל מפתח חייב להיות ב-`drawer_slots`
  האפקטיבי של המכונה (אחרי `nvme#n` → ‏`nvme:<PCI>`), ייחודי, ומחובר עם serial; אחרת ‏400 ושום סבב לא נפתח.
  ‏`ports` רשאי להיות `[]` או חסר כשיש `keys`; פריט בלי אף אחד מהם נדחה. אותן בדיקות כמו ל-`ports`: ‏serial, אדום
  (‏"דיסק NVMe 03:00.0 ב־<mac> — ..."), ו-`displayed` (פריט `{"key": ..., "serial", "size_bytes"}` במקום `port`).
  ‏`keys` נשמר ב-`target_slots_json` **רק כשיש מפתח**: סבב שנבחר ב-`ports` בלבד נשמר ונשלח בדיוק כמו קודם. ‏`target_drives`
  סופר פורטים ומפתחות יחד. **דרייברים (`driver_models`), שמות מחשב (`hostnames`) ופס ייצור (יותר דיסקים ממגירות)
  נקשרים גם למגירת NVMe/SAS (‏#3561 גל 3):** פריט נושא `"key"` במקום `"port"` — ראו בסעיפים שלהם להלן; ‏400 "…אינם נתמכים
  במגירות NVMe/SAS" הוסר. משכפל כבוי: ‏`expect` (#1954) נקשר רק לפורטים; מגירת NVMe/SAS מושווה לפי `shown` בסוכן.
  **מגירה אדומה נדחית** (‏#1732, נדב 18/10): פורט שה-hello האחרון של המכונה דיווח
  עליו `smart: "fail"` — ‏400, ‏`detail` = ‏`אי אפשר לפתוח סבב: דיסק <port> ב־<mac> — SMART נכשל — לא כותבים על הדיסק הזה; אפשר להעתיק ממנו או לחלץ לשרת`,
  ושום סבב לא נפתח. אותה בדיקה (‏`_validate_target_slots`) חלה על הפצה ישירה ממחשב
  בנייה (‏`source.kind: build_disk`) ועל סבב שמחשב שיכפול פותח על המגירות שלו
  (‏`POST /api/v1/agent/cloner-round`). ‏`unchecked` אינו אדום. הסוכן מדלג על מגירה
  אדומה גם כשהבקשה עברה בכל זאת (‏`smart_gate`, סעיף 12).
  **משכפל כבוי** (‏#1954, הכרעת נדב 22/10): הקונסולה מאפשרת לסמן דיסקים של משכפל
  שאינו ער (‏`awake: false`), לפי המלאי האחרון שדיווח, עם "יידלק ב-WoL" על הדיסק. השרת
  קובע "כבוי" בעצמו (‏`net_devices.last_seen` מחוץ לחלון `AWAKE_SECONDS`) ושומר לפריט של
  המכונה ב-`target_slots_json` גם **`expect: {"<port>": "<serial>"}`** — ה-serial של כל
  דיסק שנבחר, מהמלאי השמור. (‏#3561: מגירת NVMe/SAS שנבחרה (`keys`) נקשרת באותו אופן, והמפתח הוא
  מפתח החיבור: `{"nvme:<PCI>": "<serial>"}`, ‏`{"scsi:...": "<serial>"}`.) ב-hello הראשון של המכונה בסבב (‏`room.wake_check`, לפני
  שער ההצטרפות) כל חריץ קשור מוכרע פעם אחת מול המלאי של **אותו** hello: אותו serial —
  ‏`expect` יורד והחריץ נכתב כרגיל (גם בגלים הבאים, עם מגירות שהוחלפו, כמו משכפל ער);
  serial אחר או חריץ ריק — **החריץ יוצא מ-`ports` ולא נכתב**, `target_drives` יורד
  באחד לכל חריץ כזה (‏`MAX(0, …)`), הפריט מקבל `wake_skipped: [{"port", "serial", "found"}]` (‏#3561: למגירת NVMe/SAS `"key"` במקום `"port"`, והיומן `key=<מפתח>`)
  (‏`found: null` = חריץ ריק), והיומן `room_drawer_wake_mismatch` (‏warn): `<round> <שם>
  port=<p> chosen=<serial> found=<serial|missing>`. העדכון מותנה ב-`target_slots_json`
  שנקרא (שני hello במקביל — אחד מכריע). hello **בלי** מלאי — או חריץ שנראה ריק כשבמלאי יש דיסק בלי `port` (סוכן ישן, כונן לא ממופה) — אינו מכריע: החריצים
  הקשורים אינם ב-`session.target_ports` עד שיש מלאי (‏"לא בדקנו" אינו "אותו דיסק").
  הקונסולה מציגה כל `wake_skipped` כהערה כתומה מתחת לחדר ("המגירה דולגה ולא נכתבה").
  **חריץ שנבחר ואין בו דיסק** (‏#2201, הכרעה 03/11; ברזל 25/10, ‏`room_edc35340`): המשכפל
  כותב את המגירות שיש ועל חריץ שנבחר ואין בו דיסק רק רושם ביומן שלו — אין לו יעד בדיווח
  (סעיף 4). כשהגל נסגר (`_finish_wave`, ובמסלול השחזור `_resume`) השרת מכריע לכל מחשב
  שיכפול: חריץ שנשלח לו ב-`session.target_ports` של הגל ואין עליו יעד בדיווח — **אין בו
  דיסק**. היעד ממוקם לפי `port` שבו, ובלעדיו לפי ה-`dev` במלאי של ה-hello. **אין הכרעה**
  (עיקרון 5) כשהדיווח בלי יעדים בכלל (סוכן ישן שעצר על המגירה, מכונה שאבדה לפני הדיווח
  הראשון) או כשיעד אחד אינו ממוקם בחריץ. חריץ כזה **נסגר לסבב** כמו אדום (‏#1760) או מבוטל
  (‏#1936): יוצא מ-`ports` (לא נשלח שוב, והגל הבא ו-`round.missing` אינם ממתינים לו),
  והפריט מקבל **`no_disk: [<port>, …]`**. ‏`target_drives` **אינו** יורד — המגירה נספרת
  כנכשלת, לא כ"דולגה" כמו `wake_skipped`: ‏`remaining_drives` יורד באחד לכל חריץ כזה, ואחת
  שנכתבה ואחת בלי דיסק מתוך 2 הן ‏`room_done … written=1/2 no_disk=1` — לא `room_wave`. גל
  שאף מגירה לא נכתבה בו נשאר "גל מת" (‏`room_failed`), גם אם חריץ נסגר בו כך. הסגירה נכתבת
  באותה תביעה כמו הספירה, ומותנית ב-`target_slots_json` שנקרא (‏`wake_check` כותב אותו גם).
  היומן: ‏`room_drawer_no_disk` (‏err) — `<round> <שם> port=<p>`, פעם אחת לכל חריץ.
  הקונסולה משאירה את השורה של החריץ בכרטיס המשכפל בסבב, אדומה: "נכשל", ומתחת "אין דיסק
  במגירה N — לא נכתבה בסבב הזה" — גם כשהחריץ ריק עכשיו; והכרטיס אדום ("דיסק N אדום — אין
  דיסק במגירה"), כמו מגירה שנכשלה. סכמת הדיווח לא השתנתה (`schema` 1);
  ‏`no_disk` הוא מפתח חדש בתוך `target_slots_json`, לא עמודה.
  משכפל ער בזמן הפתיחה — בלי `expect`, כמו קודם.
  **מה הוצג בבחירה** (‏#2458): לכל פריט, ער או כבוי, נשמר גם **`shown: [{"port", "serial",
  "size_bytes"}]`** — לכל חריץ שנבחר, ה-serial והגודל שבמלאי השמור (`net_devices.disks_json`, ממנו
  הקונסולה מציירת את הדיסקים) ברגע שהבקשה עוברת את `_validate_target_slots`, באותו פורמט ובאותם
  כללי `null` כמו `session.target_disks`. ‏`shown` אינו יורד לעולם; ‏`session.target_disks` נשלח
  ממנו בגל 1 בלבד (לעיל). זהו המלאי שהשרת מחזיק כשהבקשה מגיעה — לא מה שהדפדפן צייר: hello
  שהגיע בין הציור לבין הלחיצה כבר נמצא בו.
  **‏409 גם כשהאימג' אינו נכנס למגירה הקטנה ביותר** (‏#953): הרצפה היא `disk_floor` — או, כשנמסר `target_slots` (‏#695), הקטנה מבין המגירות **שנבחרו** בלבד — והדרישה היא `required_bytes` הנגזר מהגיאומטריה (סעיף 1), מה שבדיקה 2.7 אוכפת. ה-`detail` הוא **אותה מחרוזת** שהמסך מציג על האפשרות המושבתת: `דיסק 2 במחשב 2 הוא 256GB, האימג' צריך 300GB` (GB עשרוני, 10⁹ — כמו על מדבקת הכונן; הדיסק לקרוב, האימג' כלפי מעלה; מגירה בלי `port` נקראת בשם ההתקן). בלי דיווח (`disk_floor: null`) אין סירוב — בדיקה 2.7 במכונה היא הקו האחרון, מגירה-מגירה. **‏#1863:** דרישה שאינה ניתנת לקביעה (`min_target_bytes: null` — פריסה חסרה, או מחיצת מערכת שאינה זו שגדלה ואין דיסק שבו יישארו בה `min_free_gb`) **היא** סירוב, בכל רצפה — עם מחרוזת הסוכן ("לא נכנס — יישארו רק …"); עד #1863 הסבב נפתח והסוכן סירב בכל מגירה. זו אותה הכרעה שמסתירה אותו מ-`allowed_images`.
- **`POST /api/v1/agent/cloner-round`** (‏16/10, הכרעת נדב; ‏`server/rounds/cloner_round.py`) —
  סבב חדר **של מכונה אחת, על המגירות שלה**, שנפתח ממסך הבחירה של מחשב השיכפול עצמו
  ("שחזור אימג' מהשרת", סעיף 34). **פורט הסוכן, בלי שם משתמש וסיסמה**: הנוכחות ליד
  המכונה היא ההרשאה, ולכן הנתיב **נכשל סגור** (סקירת אבטחה 16/10). גוף: ‏`{"mac",
  "nonce", "image_id", "ports": [int, ...]}` (‏#3561: וגם `"keys": [str, ...]` למגירות NVMe/SAS, כמו `target_slots[].keys`) — פורטים (‏`ataN`, כמו `target_slots[].ports`),
  **לא** MAC-ים ולא דיסקים: השרת בונה `target_slots` של MAC אחד, המאומת, ובודק אותו מול
  הנתונים **שלו** (המיפוי הרשום וה-hello האחרון השמור); כל שדה אחר בגוף — מתעלמים.
  תנאים, לפי הסדר — כל סירוב ‏`{"ok": false, "error": <עברית>, "code"}`, וכל ניסיון ביומן:
  זהות כמו כל נתיב סוכן (‏`identity_gate`, ‏#855/#997 — ‏403 `identity_refused`/
  ‏`identity_unverifiable`), **וכאן גם שומר שאינו מותקן או `identity_check=false` הם
  ‏403 `identity_unverifiable`** — לא היתר · ‏MAC רשום (‏403 `unknown_mac`) · בקבוצת מחשבי
  השיכפול ובתפקיד `cloner` (‏403 `not_a_cloner` — תחנה, מחשב בנייה) · ניסיון אחד למכונה
  בכל `RATE_S` (‏10) שניות (‏429 `rate_limited`) · **אסימון המסך**: ‏`nonce` שהשרת נתן
  למכונה הזו ב-**`POST /api/v1/agent/cloner-round/nonce`** (‏`{"mac"}` → ‏`{"ok": true,
  "nonce", "ttl_s": 900}`, אותם תנאי זהות ותפקיד; הסוכן מבקש אותו כשמסך השחזור עולה
  ואחרי כל ניסיון) — חד-פעמי (נצרך בכל ניסיון שעבר את הקצב), פג אחרי `NONCE_TTL_S`, של
  ה-MAC הזה בלבד; בזיכרון השרת, ולכן שרת שאותחל = אסימון חדש (‏403 `bad_nonce`).
  ⚠️ **האסימון אינו הרשאה:** כל מי שעובר את שער הזהות מקבל אותו; הוא מעיד רק שמסך
  השחזור במכונה הגיע לשלב הזה, וחוסם שידור חוזר של בקשה ישנה. ההרשאה של הנתיב היא
  זהות ‏MAC↔חכירה ותפקיד `cloner` + נוכחות פיזית (הכרעת נדב) — **ואין גורם שני**:
  במערכת אין אישור לכל מכונה (`agent_credentials` של `station.py` הוא שם וסיסמה של
  משתמש קונסולה). מי שבוילן ההפצה ומזייף גם MAC וגם חכירה יכול לפתוח סבב על המגירות
  של אותה מכונה — הסיכון הזה מקובל או לא בהכרעת נדב · ‏`ports` רשימה לא-ריקה של
  שלמים (‏400 `bad_ports`) · ‏`image_id` (‏400 `bad_image`) **ובאימג'ים שמוצעים למכונות**
  — קיים, זמין, וברירת המחדל של השושלת (‏#1334; ‏403 `image_not_allowed`). **בלי** הגודל:
  עד #1863 זו הייתה רשימת `allowed_images` של המכונה, והמשפחה (256/500) שבה דחתה כאן
  אימג' שהקונסולה פתחה · ואז `open_round` כמו בקונסולה: ‏`_validate_target_slots`
  (חריץ ממופה, מחובר, עם serial, בלי כפילות, **ולא אדום** — ‏400 `bad_round`), אימג' קשור (‏#381),
  סבב פעיל אחר (‏409 `round_conflict`), ו**הגודל** — ‏`fit_refusal` מול המגירה הקטנה שנבחרה,
  לפי הדיסקים מה-hello האחרון השמור (‏#953/#1354), **אותה הכרעה ואותו משפט כמו בקונסולה**:
  ‏409 **`fit`** ("דיסק 3 במחשב 1 הוא 43GB, האימג' צריך 61GB"; ‏#1863). ‏`target_drives` = מספר
  הפורטים. הצלחה: ‏`{"ok": true, "id", "wave_session_id"}`; מכאן זה סבב חדר רגיל —
  ה-hello הבא של המכונה מצטרף לגל עם `target_ports` שלה, והגל יוצא לבד כשהמגירות מוכנות.
  ‏`opened_by` = ‏"מחשב שיכפול <שם>"; היומן: ‏`room_open` (כרגיל) ו-**`room_open_cloner`**
  ‏"<round> — נפתח ממחשב שיכפול <שם> (<mac>), <image>, מגירות 1,3", היוזם = המכונה;
  סירוב — ‏`cloner_round_refused` עם הסיבה. **הנתיב פותח בלבד**: אין בו סגירה, "התחל
  עכשיו", הערה או כיבוי — אלה נשארים בקונסולה ובמסך מחשב הבנייה, בחשבון.
- **דרייברים לפי דגם, לכל דיסק יעד** (‏#1269; הכרעת נדב 10/10 — אופציונלי,
  "לפי דיסק יעד ולפי מחשב שיכפול", גם בסבב מהספרייה וגם בהפצה ישירה
  ‏#715). המגירות הולכות למכונות **אחרות**, והמלאי של המשכפל אינו שלהן
  (סעיף 17) — ולכן **אין כאן "אוטומטי לפי החומרה שזוהתה"**: המפעיל בוחר
  דגם, או בלי.
  - **#1445 (B48, צל) — `round.wave_split`** ב-`GET /api/console/room`: `{"mode", "verdict", "one_s", "split_s", "ran": "one", "waves": [{"kind":
    "fast" | "slow", "eta_s", "machines": [{"mac", "name", "mbps", "source", "drawers"}]}]}` מהשורה האחרונה של `B48/WAVE_SPLIT` של הגל
    (`wavesplit.view`); `null` = אין החלטה, יכולת אחת (`split_s` לא נרשם), או שורה שלא נקראה. `ran` תמיד `"one"`: המוח בצל והגל יוצא כמו היום.
    מספר שלא נרשם הוא `null` ("לא נמדד"), לא אפס.
  - **#2885 — `GET /api/console/tasks[].round.drawers`** (משימת `direct_send` שפתחה סבב): `null` = הסבב עוד פעיל או שאין בחירה שמורה; אחרת `[{"machine", "drawer", "state": "written" | "failed" | "cancelled" | "silent" | "unknown", "reason"}]` לכל מגירה שנבחרה, בסדר הבחירה (`server/rounds/direct_result.py`): `written` = ה-serial שלה ב-`written_serials`; `failed` = דולגה כאדומה (`skipped_serials`) או שהסוכן דיווח כישלון ליעד שלה (`session_members.targets_json`, עם `error`); `cancelled`; `silent` = לא נכתבה ואיש לא אמר למה; `unknown` = אין serial שנבחר (אין ראיה, לא "נכתבה"). בנוסף `round.opened_by` ו-`round.created_at`.
  - **#3665 (S20) — קישור נמוך לפני סבב.** ‏`GET /api/console/room` נושא ל**כל משכפל** `link`: `{"state": "low" | "ok" | "unread" |
    "undecided", "mbps", "max_mbps"}` — פסק המוח (`linkverdict.chip` = `judge_banner`, אותו סף כמו באנר הגואי: 100Mb/s ומטה, או מתחת ליכולת
    הכרטיס). `unread` = לא נקרא עכשיו או דיווח חצי-שלם (`mbps: null`, לעולם לא "תקין"); `undecided` = הכלל נפל, המדידה בלבד.
    **`GET /api/console/room/link-warn?image_id=`** (כל מחובר שמורשה לחדר; קריאה בלבד): `{"image_bytes", "machines": [{"mac", "name", "mbps",
    "eta_s", "normal_eta_s", "text_he"}]}` — רק משכפלים עם `nic_warn` של המוח (`linkwarn.attach`; מתג המוח `off` = ריק). `eta_s` = החזוי בקישור
    שלו, `normal_eta_s` = בקישור של 1Gb/s; שניהם `null` כשהאימג' לא נבחר או שגודלו לא ידוע — "לא ידוע", לא אפס.
  - **`GET /api/console/room/driver-models`** (כל מחובר שמורשה לחדר —
    הראוטר של החדר, ולכן גם על פורט הסוכן למסך מחשב הבנייה): ‏`[{"vendor",
    "model", "packages": [...]}]` — הדגמים שיש להם חבילה בספרייה **עכשיו**,
    רק מ**כללי הדגם** של המניפסטים (‏`drivers.models`, סעיף 17); חבילה עם
    כללי PCI בלבד אינה מוסיפה דגם. כפילות לפי vendor+model בלי רישיות
    ורווחים בקצוות; התצוגה מהחבילה הראשונה לפי שם; ממוין לפי vendor ואז
    model. רשימה ריקה = אין בספרייה חבילה עם כלל דגם — המסך מציג את המתג
    מושבת עם הסיבה.
  - **`driver_models`** ב-`POST /api/console/room` (רשות, בשני סוגי הסבב):
    `[{"mac": "aa:bb:cc:00:00:21", "port": 2, "vendor": "LENOVO", "model":
    "ThinkCentre M70q Gen 3"}]`; למגירת NVMe/SAS (‏#3561) `"key": "nvme:0000:03:00.0"` במקום `"port"`. חסר / `null` / `[]` = **בלי דרייברים** —
    הסבב בדיוק כמו לפני ה-Issue (זה המתג "להוסיף דרייברים" כבוי). "דגם
    לכל הסבב" במסך הוא אותו דגם בפריט לכל דיסק שנבחר; "בלי" לדיסק = הדיסק
    אינו ברשימה. **400, בשמו, ושום סבב לא נפתח**: בלי `target_slots` ("דרייברים
    לפי דיסק דורשים בחירת דיסקי יעד" — אין "כל הדיסקים"); חריץ שאינו
    ב-`target_slots`; אותו `(mac, port)` פעמיים; פריט שאינו אובייקט / ‏MAC
    פגום / ‏`port` שאינו int; ודגם **שאין לו חבילה בספרייה ברגע הפתיחה**
    ("אין בשרת חבילת דרייברים לדגם …"). ‏vendor/model מושווים בלי רישיות
    ורווחים, ו**נשמרים בכתיב של הספרייה** — לא במה שנשלח. נשמר ב-`room_rounds.driver_models_json`
    (ממוין לפי mac ואז port) וחל על **כל** גלי הסבב, כמו `target_slots`;
    יומן `room_open` / `room_open_direct` מקבל ` drivers=N`.
  - **המסירה לסוכן**: `session.driver_ports` (ו-`driver_keys` למגירת NVMe/SAS, ‏#3561) ב-hello (סעיף 3), ו-`GET
    /api/v1/agent/drivers?mac=&session=&port=` (או `&key=<מפתח חיבור>`, אחד משניהם) לכל מגירה (סעיף 17).
  - **התוצאה**: `targets[].drivers` בדיווח (סעיף 4) → `drawer_list[].drivers`
    כאן, ויומן `drivers_staged` / `drivers_failed` לכל מגירה, פעם אחת, עם
    המעבר הטרמינלי של המכונה (‏`<mac> <dev> in <session> — …`).
- **שמות מחשב** (‏#2786, נדב 09/11; המוקאפ המאושר ב-PR #2788) — שם מחשב לכל דיסק יעד, שנכתב
  לדיסק אחרי השחזור. הקונסולה מחשבת את השמות (תבנית: קידומת, ‏`-<סיומת המרצה>` לדיסק הראשון כש"הוסף
  דיסק מרצה" מסומן, ו-`-01`… לשאר; או "פרטני" — שם לכל דיסק), בסדר אחד: **משכפל לפי המספר בשמו, ובתוכו
  לפי הפורט** (‏SATA 0, 1, 2). השרת **אינו** מחשב תבנית — הוא מקבל את השם לכל `(mac, port)` כפי שהוצג
  בתצוגה המקדימה, ומאמת.
  - **`hostnames`** ב-`POST /api/console/room` (רשות, **סבב מהספרייה בלבד**): `{"names": [{"mac":
    "aa:bb:cc:00:00:21", "port": 1, "name": "100-INS"}], "os": ["windows"] | null}` (‏#3561: למגירת NVMe/SAS `"key"` במקום
    `"port"`; הסדר: משכפל, SATA לפי הפורט, ואחריו NVMe ו-SAS). חסר / `null` = בלי
    שמות — הסבב בדיוק כמו לפני ה-Issue (המתג "שמות מחשב" כבוי). **400, בשמו, ושום סבב לא נפתח**: שם
    שאינו עובר את `hostname_rule.computer_name_refusal` — אותיות אנגליות, ספרות ומקף, עד 15, לא מתחיל
    ולא נגמר במקף, **ולא כולו ספרות** (‏Windows; החיתוך של NetBIOS ו-RFC 1123); דיסק יעד בלי שם ("חסר שם
    מחשב ל-N דיסקים …"); שם לחריץ שאינו ב-`target_slots`; אותו `(mac, port)` פעמיים; פריט שאינו אובייקט /
    ‏MAC פגום / `port` שאינו int; **`target_drives` גדול ממספר הדיסקים שנבחרו** — דיסקים של גל נוסף היו
    מקבלים את אותם שמות ("שמות מחשב ניתנים רק לסבב של גל אחד…"); ‏`os` באימג' שאין בו גם Windows וגם
    לינוקס; ‏`os` ריק, כפול, או עם ערך שאינו `windows`/`linux`. ‏`os` של שתיהן נשמר כ-`null`. בסבב
    **ישיר** (`source: build_disk`) — ‏`hostnames` שאינו `null` נדחה ב-400 ("רק בסבב מהספרייה"), לא
    נשמט בשקט. נשמר ב-`room_rounds.hostnames_json` (ממוין לפי mac ואז port) וחל על **כל** גלי הסבב;
    יומן `room_open` מקבל ` names=<הראשון>..<האחרון>`. ‏"פתח מחדש" (סבב `failed`) שולח את אותם שמות.
  - **המסירה לסוכן**: `session.hostnames` / `session.hostname_os` ב-hello (סעיף 3).
  - **התוצאה**: כמו `name_this_machine` (‏#856) — יעד `done` עם `error` = "‏`שם המחשב לא נכתב: <סיבה>`"
    כשהכתיבה נכשלה, ובנוסף "השרת לא שלח שם לחריץ N" / "שמות המחשב בתשובת השרת לא נקראו". אין שדה חדש
    בדיווח.
  - **ההגדרות** (‏`POST /api/console/settings`, מנהל בלבד; לשונית "שמות מחשב" בעמוד ההגדרות):
    ‏**`clone_name_pad`** — מספר הספרות בריפוד, 1–4 (ברירת מחדל `"2"`; מספר שגדול מהריפוד אינו נחתך), ו-
    ‏**`clone_name_instructor`** — סיומת הדיסק של המרצה, אותיות באנגלית וספרות, 1–8 תווים (ברירת מחדל
    `"INS"`; בלי מקף, כי היא מצטרפת אחרי `-`). ערך אחר — 400 לפני שנכתב דבר (#1794). ‏`GET` — הערך
    שבתוקף (ברירת המחדל כשלא נקבע או כשהשמור פגום). הקונסולה מגבילה את הקידומת **בזמן ההקלדה** ל-15
    פחות הסיומת הארוכה ביותר של הסבב (`-<סיומת המרצה>` או `-` + המספר הגבוה אחרי ריפוד: 30 דיסקים עם
    מרצה ‏→ ‏`-INS`; ‏120 בלי ‏→ ‏`-120`), ותו אסור אינו נכנס לשדה כלל.
- **פס ייצור** (‏#3181, נדב 14/11: "פס ייצור זה אותו דבר, רק כמה דברים קטנים") — סבב שמבקשים בו **יותר
  דיסקים ממספר המגירות במשכפלים שנבחרו**. **אין מתג ואין חלון נפרד:** ‏`POST /api/console/room` הרגיל (החלון של
  #2786), והשרת מכריע לבד (`server/rounds/prodline.py`, ‏`is_line`): ‏`target_drives` > סכום המגירות של המשכפלים
  שב-`target_slots` (המיפוי האפקטיבי, ‏`drawer_slots.effective` — אותו שהבחירה מאומתת מולו; משכפל נספר לפחות כמספר
  החריצים שנבחרו בו). **9 מגירות ו-9 דיסקים = סבב רגיל. 9 ו-10 = פס ייצור.** יומן `room_open` מקבל
  ` line=drawers:<N>`. רק בפס ייצור יש: "נכתבו X מתוך Y", "אפשר להוציא" אחרי ניתוק בטוח, "הכנס דיסק" עם השם הבא,
  ודיסק חדש שמצטרף באמצע הסבב. כל השאר (שליפה והחזרה, השלמה, המוח, קריאה חוזרת, צבעים) — בכל סבב.
  - **השמות** — ב-`hostnames`, שם **לכל דיסק שביקשו**: ‏`names` לדיסקים שסומנו (כמו למעלה), ו-**`queue`** — רשימת
    שמות לשאר, לפי הסדר: `{"names": [...], "queue": ["LAB-10", "LAB-11"], "os": null}`. ‏**400, בשמו**: ‏`queue` חסר
    או ש-`len(names) + len(queue) != target_drives` ("בפס ייצור צריך שם לכל דיסק שביקשו: 18 שמות, ונשלחו 9");
    שם בתור שאינו עובר את `computer_name_refusal`; שם שמופיע פעמיים בסבב (בלי הבחנה בין אותיות גדולות לקטנות);
    ‏`queue` שאינו ריק **בסבב רגיל** ("רשימת שמות בתור ניתנת רק לפס ייצור…"). בפס ייצור הסירוב "שמות מחשב ניתנים רק
    לסבב של גל אחד" **אינו חל** — הוא נשאר לסבב רגיל שיש בו יותר דיסקים מהמסומנים (ולא יותר ממגירות). ‏`hostnames`
    ‏`null` בפס ייצור = בלי שמות: הסבב עדיין סופר ומנהל את המגירות, והשורות בלי שם.
  - **המצב** — טבלאות `prodline_rounds` (‏`drawers` בפתיחה) ו-`prodline_disks`: שורה לכל דיסק שהסבב ביקש
    (`seq` לפי סדר השמות — קודם הדיסקים שסומנו, ממוינים לפי mac ואז port, ואחריהם `queue`). המצבים: `queued` (בתור),
    `reserved` (שמור למגירה ריקה), `writing`, `done`, `removable` ("אפשר להוציא"), `removed` (נכתב והוצא), `failed`.
    הכללים, מתוך דיווח ההתקדמות של המשכפל (סעיף 4): יעד `done` → `done`; ‏`done` עם `detached: true` → `removable`
    (**לא לפני**: "נכתב" אינו "אפשר להוציא"); ‏`removed: true` על דיסק שנכתב → `removed`, והמגירה שלו **שומרת לעצמה את
    השם הבא בתור** (`reserved`) כל עוד יש שמות — מה שמוצג על המגירה הוא מה שייכתב לדיסק שייכנס אליה (#2786); ‏`failed`
    → `failed`, **והדיסק שומר את השם שלו** (B22, 15/11: השם נקשר לדיסק כשהוא נכנס, כמו במוקאפ של #2786 "דיסק שנכשל
    שומר את המספר שלו", כדי שהשם יתאים למדבקה; הוא נכתב ל-Windows בסוף). אותו serial שחוזר לכתיבה ממשיך עם אותו שם.
    ‏**דיסק חדש** — serial שהסבב לא ראה, בחריץ של המשכפל: לוקח את השם השמור למגירה שלו, ואם אין — את הפנוי הראשון
    בתור (`queued` בלבד, לפי `seq`). אין שם פנוי, אבל השורות שאינן `failed` פחות מ-`target` — שורה חדשה **בלי שם**
    (`name: null`, השם שבאימג' נשאר), ויומן `prodline_unnamed` (כתום), ולא `refused`. דיסק בגל הראשון
    שהקונסולה לא ידעה את ה-serial שלו לוקח את השורה של החריץ שלו, לא שם מהתור. יעד `failed`/`skipped`/`cancelled`
    **לעולם אינו לוקח שם**. אין שם פנוי = הסבב קיבל את כל הדיסקים: ה-serial ב-`refused`, יומן `prodline_full`
    (כתום). יעד בלי serial ובלי חריץ (גם לא דרך `dev` במלאי של ה-hello) מדולג — "לא ידוע" אינו "דיסק חדש". כל שינוי
    נרשם ביומן `prodline` (‏`join`/`done`/`removable`/`removed`/`failed`/`reserved` עם seq, שם, ‏`mac:port`, ‏serial).
    **פס הייצור לעולם אינו מכשיל דיווח**: חריגה נרשמת ביומן השרת, והתשובה בלי `production_line`.
  - **המונה** — "נכתבו X מתוך Y": ‏`X` = ‏`written_drives` (מה שנספר עד הגל הקודם) ועוד כל serial במצב
    `done`/`removable`/`removed` שעוד אינו ב-`written_serials`; ‏`Y` = ‏`target_drives`. בסוף גל, ‏`_tally` מוסיף את
    ה-serials האלה ל-`written_serials` — גם דיסק שהוצא ואינו במלאי ולא בדיווח האחרון. פעם אחת לכל serial.
  - **ב-`GET /api/console/room`**, ‏**`round.production_line`** — ‏`null` בסבב רגיל; אחרת `{"drawers", "target",
    "written", "remaining", "next_name", "queue_left", "waiting": [{"mac", "since_s"}], "disks": [{"seq", "name",
    "mac", "port", "serial", "state", "changed_at"}], "decisions": [...]}` (‏#3561: ‏`port` של מגירת NVMe/SAS הוא מפתח
    החיבור שלה, מחרוזת; אותו דבר ב-`insert` וב-`removable` שלהלן, ובדיווח `targets[]` הסוכן מוסיף `"key"` כש-`port` הוא `null`). ‏`next_name` = הפנוי הראשון בתור (‏`null` =
    אין עוד שמות פנויים). ‏**`waiting`** — המשכפלים ש**ממתינים לדיסק** עכשיו (סעיף 4, ‏`line_wait`): כל הדיסקים שלהם
    סיימו, הם אמרו זאת בדיווח, ויש להם למה לחכות (שם פנוי בתור, או שם ששמור למגירה ריקה שלהם). ‏`since_s` = כמה זמן,
    בשניות: מה שהסוכן אמר ועוד הזמן שעבר מאז. משכפל שלא דיווח 30 שניות אינו ברשימה ("לא ידוע" אינו "ממתין").
    הקונסולה מציגה "ממתין לדיסק · <זמן>" בשורת המשכפל.
    ‏`decisions` — 12 ההחלטות האחרונות של המוח בסבב הזה (`brain_memory.decisions(round_id=…)`, אותה צורה כמו
    `GET /api/console/brain/decisions`), לחלון "החלטות המוח". הרשאה כמו `GET /room`: כל מחובר, כולל deploy.
  - **לסוכן** — ‏**`production_line`** בתשובת `POST /api/v1/agent/progress` (סעיף 4) של חבר בגל הנוכחי, ו-
    ‏`session.production_line` ב-hello (סעיף 3). ‏`null`/חסר = סבב רגיל:
    ```json
    {"written": 14, "target": 30, "remaining": 16, "next_name": "LAB-20", "queue_left": 9,
     "names": {"S3TWNE0JB04745": "LAB-21"}, "insert": {"3": "LAB-20"}, "removable": [2], "refused": []}
    ```
    ‏**`queue_left`** — כמה שמות אף דיסק אינו מחזיק (`queued` בלבד — שם של דיסק שנכשל נשאר שלו, B22): לפיו ולפי `insert` משכפל שסיים
    יודע אם לחכות לדיסק (סעיף 4, ‏`line_wait`). שרת שאינו שולח אותו = הסוכן מסיים את הסבב כמו בסבב רגיל.
    ‏`names` — השם לכל דיסק של **המכונה הזו** לפי serial (גם מי שהצטרף באמצע; ‏`session.hostnames` לפי חריץ נשאר
    לגל הראשון), בלי דיסק שנכשל. ‏`insert` — חריץ ריק של המכונה → השם שמחכה לו ("הכנס דיסק"). ‏`removable` — החריצים
    שלה שאפשר להוציא. ‏`refused` — serials שהוכנסו אחרי שהסבב קיבל את כל הדיסקים: לא לכתוב אותם.
- **`round_id` בגוף של `/room/start`, ‏`/room/drawer/cancel`, ‏`/room/interrupt` ו-`/room/close`** (#3898, S2c; מאחורי `room.PARALLEL_ROUNDS`, כבוי כברירת מחדל). ‏`round_id` (מחרוזת, מזהה הסבב) בוחר את הסבב. בלעדיו, ובדיוק סבב אחד פעיל: כמו תמיד. בלעדיו וכשיש כמה סבבים פעילים: ‏`409` עם שמות הסבבים, ואין ניחוש. סבב שאינו קיים או אינו במצב שמאפשר את הפעולה: ‏`409`; ‏`round_id` שאינו מחרוזת: ‏`400`. ב-`/room/close` עם `round_id` המזהה הוא האישור, ו-`confirm_name` נשאר רק לבקשה בלי מזהה (תאימות לאחור).
- **`POST /api/console/room/start`** — "התחל עכשיו" לגל הפתוח. ‏`409`
  כשאף מכונת שיכפול עוד לא הצטרפה לגל (#843), והגל נשאר `open`.
- ~~**`POST /api/console/room/answer`**~~ — **הוסר ב-#2044** עם שאלת ה-SMART של המשכפל (סעיף 2,
  `ask`). אין endpoint שמחליף אותו: אין שאלה שעונים עליה. יומן `smart_answered` שכבר נכתב נשאר
  בהיסטוריה ומתורגם כמו קודם.
- **`POST /api/console/room/wake`** — WoL חוזר למחשבי השיכפול. גוף אופציונלי `{"macs": ["<mac>", ...]}` (‏נדב 17/10, מסך הבחירה של מחשב הבנייה): רק המחשבים שברשימה מתעוררים; רשימה ריקה, לא-רשימה, או MAC שאינו מחשב שיכפול רשום (בכל קבוצה שתפקידה `cloner`) — ‏`400` ואף מחשב אינו מתעורר. גם גוף שאינו JSON, JSON שאינו אובייקט, או אובייקט בלי `macs` — ‏`400` (בקשה שלא הובנה אינה "כל החדר"). **רק בלי גוף בכלל** (הקונסולה) — כל החדר, כמו קודם. היומן: `wol_sent grp_CLONERS count=N` ועם בחירה גם `macs=<mac>,<mac>`. **פתיחת סבב** (‏`POST /room`) מעירה ומצרפת רק את המחשבים שב-`target_slots` (‏`roster` של הגל, כמו בסבב ישיר #715), וכך גם כל גל הבא של אותו סבב; סבב ישן בלי בחירה — כל החדר.
- **`POST /api/console/machines/{mac}/wake`** (‏#984) — WoL למכונה **אחת**: מחשב בנייה או משכפל בודד (‏`role` של קבוצתה ב-`build`/`cloner`). תחנת כיתה → ‏`403` "WoL לתחנות כיתה — v2" (הכרעת נדב 17/09: לא נפתח "כי זה אותו קוד"); MAC לא רשום → ‏`404`; MAC לא תקין → ‏`400`. התשובה כמו `/room/wake`: `{"sent", "failed", "reasons"}` — ‏`sent` ולא `woken`: UDP בלי ACK, אין ראיה שהמכונה קמה (‏#528). יומן `wol_sent` (‏`<mac> count=1`, עם המשתמש) בהצלחה, ‏`wol_failed` עם הסיבה בכשל. הרשאה: ‏`ROOM_OPERATOR_ROLES` (admin + deploy), כמו `/room/wake`.
- **`POST /api/console/machines/{mac}/memtest`** (‏#2232, **admin**) — בקשה לבדיקת זיכרון (memtest86+) באתחול **הבא** של מחשב בנייה או משכפל, **פעם אחת**; בלי גוף ובלי אישור בהקלדה (הבדיקה אינה פוגעת בנתונים; האישור הוא חלון בקונסולה). התשובה `{"requested": true, "ttl_s": 3600}`. הבקשה נרשמת (`memtest_next:<mac>` ב-`settings`) ונאספת ב-hello/תפריט האתחול הבא של המכונה (`memtest: true`, למעלה); מכונה עם משימה או סבב עובר מחכה לה, והיא פוקעת אחרי שעה. `400` MAC לא תקין, `404` לא רשום, `403` תחנת כיתה ("בדיקת זיכרון לתחנות כיתה — v2") או משתמש שאינו admin, **`409`** כשהשרת אינו מגיש את הבינארי (`memtest.efi`/`memtest.bin` חסרים או שאינם תואמים ל-`memtest.sha256`). יומן `memtest_requested`. **נדרש אימות על ברזל** (‏`needs:metal`): אתחול אמיתי של מחשב UEFI ושל BIOS.
- **`DELETE /api/console/machines/{mac}/memtest`** (‏#2232, **admin**) — ביטול בקשה שעוד לא נאספה. `{"cancelled": true}` כשהייתה בקשה והיא ירדה (נקרא בחזרה), `{"cancelled": false}` כשלא הייתה (נאספה, פקעה או בוטלה: לא שגיאה). יומן `memtest_cancelled`. שורת מכונה ב-`GET /machines` נושאת **`memtest_pending`**: `true`/`false`, או `null` כשהבקשות לא נקראו (הקונסולה אינה מציירת "אין בקשה" על קריאה שנכשלה).
- **`POST /api/console/machines/{mac}/reboot`** (‏#977 §4, **admin**) — אתחול מכונה **אחת** (מחשב בנייה או משכפל) **דרך הסוכן**: השרת רושם בקשה ב-`power_requests`, והיא נמסרת ב-`power_action: "reboot"` של ה-hello הבא (סעיף 3 — המסירה והפקיעה כמו בכיבוי החדר). הגוף `{"confirm_name": "<suffix>"}` — **בדיוק** שם המחשב (‏`suffix` מ-`GET /machines`), ו-`"confirm_local_copy": true` (‏#1367) כשהקונסולה הציגה את אזהרת השיכפול המקומי (`local_copy` של המכונה) — ואז `power_confirmed`; הקונסולה שולחת אותו מחלון האישור (‏#1270 — בלי הקלדה), והוא שומר ה-API מפני קריאה עיוורת, כמו `POST /monitor/{mac}/power`. חסר/שגוי → ‏`400`; גוף שאינו JSON → ‏`422`; MAC לא תקין → ‏`400`; לא רשום → ‏`404`; תחנת כיתה → ‏`403` "אתחול מרחוק לתחנות כיתה — v2". **‏`409`** כשלמכונה משימה `pending`/`running` (הסוכן אינו ממתין, ו"תאותחל כשתסיים" אינו מה שביקשו), וכשהמכונה משכפל ויש סבב חדר `active`/`closing`. התשובה: `{"requested": 1, "ttl_s": 120}` — **בקשה נרשמה, לא "אותחלה"**: הראיה היא שה-hello נפסק וחוזר. יומן `machine_reboot` (‏`<mac>`, עם המשתמש), ואחריו `power_delivered` / `power_expired` (‏`<mac> reboot`). **נדרש אימות על ברזל** (‏`needs:metal`): אתחול אמיתי של מחשב בנייה בתפריט ושל משכפל ממתין.
- **`POST /api/console/machines/{mac}/poweroff`** (‏#2031, **מפעיל סבבים** — admin; ‏deploy אין לו קונסולה, #1073) — "כבה" למשכפל שמחזיק את התוצאות עד לחיצה (#2024), **ורק לו**: ‏**`409`** כשאין למכונה דיווח held טרי (‏`held` של `GET /machines` הוא `null`) — לכיבוי כללי יש את כיבוי החדר. בקשה ב-`power_requests` (כמו `reboot`), והיא נמסרת ב-`power_action: "poweroff"` **בתשובת דיווח ה-held הבא** (סעיף 4) — הסוכן מכבה דרך `safe_poweroff` (‏`arm_wol` קודם, #587). אין סירוב בזמן סבב: במוחזק אין כתיבה. גוף `{"confirm_name": "<suffix>"}` מחלון האישור (#1270); שם שגוי / MAC לא תקין → ‏`400`; לא רשום → ‏`404`. התשובה `{"requested": 1, "ttl_s": 120}`. יומן `held_poweroff` (‏`<mac>`, עם המשתמש), ואחריו `power_delivered`. ‏`POST /room/missing/{mac}/poweroff` מגיע אליו באותה דרך כשהוא חסר בגל פתוח (`reason: held`).
- **`POST /api/console/groups/{gid}/wake`** (‏#984) — כל מכונות הקבוצה (אותה `wake_group`); בפועל ל-`grp_BUILD` — ‏`grp_CLONERS` מכוסה ב-`/room/wake`. קבוצת כיתה → ‏`403` (v2); קבוצה לא קיימת → ‏`404`. תשובה, יומן והרשאה כמו למעלה.
- **`POST /api/console/room/poweroff`** (‏#980, **admin**; קונסולה בלבד — לא בקיוסק) — כיבוי **כל** מחשבי השיכפול, **דרך הסוכן**: השרת רושם בקשה לכל מכונה ב-`grp_CLONERS`, והיא נמסרת ב-`power_action` של ה-hello הבא (סעיף 3 — שם המסירה, הפקיעה והכלל של `arm_wol`). פעולה הרסנית מאחורי חלון אישור עם כפתור אדום, בלי הקלדת מילה (#1270): `{"confirm_name": "<label>"}` (הקונסולה ממלאת לבד) — **בדיוק** ה-`label` של `grp_CLONERS` מ-`GET /groups` ("מחשבי שיכפול"); חסר/שגוי/גוף שאינו JSON → ‏`400`, ושום בקשה לא נרשמת. **‏`409` כשיש סבב חדר `active`/`closing`** — כיבוי באמצע גל מפיל כתיבה חיה; הסבב נעצר קודם (`/close`, בהקלדה משלו). סבב `failed` אינו חוסם. התשובה: `{"requested": N, "ttl_s": 120}` — **כמה בקשות נרשמו, לא כמה מכונות נכבו**: הראיה לכיבוי היא שה-hello נפסק (`awake`/"מחובר"). יומן `room_poweroff` (‏`requested=N`, עם המשתמש).
- **`POST /api/console/room/missing/{mac}/poweroff`** (‏#65; **מפעיל סבבים**; גם על
  פורט הסוכן — רשימת-ההיתר של מחשב הבנייה, `server/agent/kiosk.py`, כי שם הבחירה מוצגת) —
  "כבה אותו": כיבוי **מכונה אחת** שהגל הפתוח מראה ב-`round.missing`, כדי להחליף בה
  מגירות. **דרך הסוכן**, באותו ערוץ כמו כיבוי החדר: בקשה ב-`power_requests`, ‏`power_action:
  "poweroff"` ב-hello הבא, ‏`arm_wol` לפני `poweroff -f` (‏#587), פקיעה אחרי 120 ש'.
  ⚠️ **באותו hello שמוסר את הכיבוי המכונה יוצאת מהגל הפתוח** (‏`session_members`) —
  אחרת המגירות שדיווחה לפני שכבתה נספרות ב-`ready_drives`, ו"התחל בכל זאת" היה
  משגר גל עם מכונה כבויה; כשתעלה אחרי ההחלפה ה-hello שלה מצרף אותה שוב. גוף:
  `{"confirm_name": "<suffix>"}` — **בדיוק** שם המחשב, מחלון האישור (‏#1270, בלי
  הקלדה); ‏`"confirm_local_copy": true` (‏#1367) — רק מחלון האזהרה כש-`local_copy`
  של המכונה אמת, ואז `power_confirmed` (סעיף 3). ‏MAC לא תקין / שם שגוי → ‏`400`; ‏**`409`**: אין סבב `active`, הגל אינו
  `open` (כיבוי באמצע כתיבה מפיל אותה), המכונה אינה ב-`missing`, או
  ‏`can_poweroff: false` (אינה עונה — אין למי למסור). התשובה `{"requested": 1,
  "ttl_s": 120}` — בקשה נרשמה, לא "כובתה". יומן `room_missing_poweroff` (‏`<mac>
  (<שם>)`, עם המשתמש). כיבוי **כל** החדר (`POST /room/poweroff`) נשאר בקונסולה בלבד.
- **`GET /api/console/room/history?limit=N`** (‏#980, כל מחובר; קונסולה בלבד) — סבבי החדר שהסתיימו (‏`state` ‏`closed`/`failed`) מטבלת `room_rounds`, מהחדש לישן; **בלי** הסבב שמוצג עכשיו ב-`GET /room` (פעיל, או כושל שטרם נסגר). ‏`limit` ברירת מחדל 10, תקרה 50, ‏`<1` → ‏`400`. כל שורה: `{"id", "state", "image_id", "image_name", "source_kind", "target_drives", "written_drives", "opened_by", "created_at", "closed_at", "failed_reason", "machine_count", "stopped_by"}` — ‏`image_name` כמו ב-`GET /room` (שם האימג', ‏`image_id` כשכבר אינו בספרייה, `<מכונה>:<דיסק>` לסבב מדיסק הבנייה). ‏`machine_count` (#980 §3, עמודת "מחשבים") = כמה מחשבים נבחרו לסבב (`target_slots_json`, מחשבים שונים ולא חריצים); ‏`null` = סבב ישן בלי בחירה, לא `0`. ‏`stopped_by` (#980 §3) = המשתמש שבשורת היומן `room_close` של הסבב, שנכתבת **רק** בעצירה ("עצור סבב", או השלמת עצירה שהשרת נפל באמצעה — אז `""`, המשתמש לא נרשם); סבב שנסגר מעצמו כותב `room_done`/`room_failed`, ולכן `null` = לא נעצר ידנית (או שהיומן נוקה). סבב שנעצר באמצע כתיבה הוא `closed` עם `failed_reason: null` — `stopped_by` הוא מה שמבדיל אותו מסבב שנסגר מעצמו לפני היעד; הקונסולה מציגה "נעצר ידנית על ידי X" ליד "N מתוך M". רשימה ריקה = אין סבבים קודמים; הקונסולה מציגה קריאה שנכשלה כ"לא נקראה", לא כרשימה ריקה. **אין כאן מספר גלים** — ממתין להכרעת נדב (‏#989 §3).
- **`POST /api/console/room/drawer/cancel`** (‏#1386, "בטל דיסק זה") — מגירה אחת יוצאת מגל שכותב; שאר המגירות ממשיכות באותו זרם. גוף `{"mac": "<mac>", "dev": "<dev>"}` — המגירה כפי שהיא ב-`drawer_list`. הרשאה: ‏`ROOM_OPERATOR_ROLES` (admin + deploy, ‏`room_operator`), כמו `/room/wake`; הראוטר יושב גם על פורט הסוכן (הקיוסק של מחשב הבנייה), ושם הבקשה נרשמת כ-`build` ("ממחשב הבנייה"), בקונסולה כ-`console` ("על ידי"). בלי הקלדת שם (‏#1270): חלון האישור הוא האישור. **‏400** — גוף שאינו אובייקט, ‏MAC לא תקין, או `dev` שאינו אלפאנומרי; **‏409** (עם הסיבה בעברית) — אין סבב פעיל, הגל עוד לא יצא (`open` — אין כתיבה לבטל), המחשב אינו בגל, הדיסק כבר בוטל (הסיבה אומרת על ידי מי), או שהדיווח האחרון של המגירה אינו `writing` (רק לשורה שכותבת יש כפתור). ‏**200** `{"ok": true}` = **הבקשה נרשמה** (טבלת `drawer_cancels`), לא "בוטל": היא נמסרת לסוכן בתשובת הדיווח הבא (~2 ש', סעיף 4), והיומן רושם `room_drawer_cancel_requested` עם המשתמש. ב-`GET /room`, ‏**`drawer_list[].cancel`** — ‏`null`, או `{"by", "source", "requested_at", "done_at", "done", "text_he"}`: ‏`done` = הסוכן דיווח `cancelled`; בקשה בלי `done` על מגירה שכותבת מוצגת "מבטל…"; ‏`text_he` = "בוטל על ידי nadav · 16:06" (השעה באזור הזמן של השרת). הגואי הנייטיב של מחשב הבנייה מקבל את `dev` כשדה 18 של `room_drawer=`, את `text_he` כשדה 19 ואת `done` (‏1/0) כשדה 20, ושולח `room-drawer-cancel` עם `cloner=` ו-`dev=` (‏`roomflow.sh:room_drawer_cancel`); מחשב השיכפול מקבל ב-`drawer=` את מי ביטל (שדה 11, ריק = אף אחד) ומתי בוצע (שדה 12, epoch), ושולח `drawer-cancel|<dev>`. **בקשה שהסוכן כבר לא יכול לקיים** (‏#2916: הדיווח הבא אומר שהמגירה `verifying`/`done`/`failed` — הסוכן מקבל ביטול רק על `writing`) נמחקת מ-`drawer_cancels` ביומן `room_drawer_cancel_refused` עם הסיבה ("הכתיבה כבר הסתיימה — באימות"), ו-`cancel` של המגירה חוזר `null` — לא "מבטל…" עד סוף הסבב, ולא "בוטל".
- **`POST /api/console/room/close`** — עצירת סבב פעיל **או שנכשל** (וסגירת הגל הפעיל). פעולה הרסנית מאחורי חלון אישור עם כפתור אדום, בלי הקלדת מילה (#1270): הגוף הוא `{"confirm_name": "<image_name>"}` (הקונסולה ממלאת אותו לבד), והערך הוא **בדיוק ה-`image_name` שה-`GET` מחזיר** — כלומר שם האימג' מהמניפסט, או ה-`image_id` כשהאימג' כבר אינו בספרייה. אישור חסר או שגוי = 400, והסבב ממשיך לשדר. לפני עצירת המשדר השרת שומר `room_round.state = closing`; דופק החדר מתעלם ממצב זה ואינו יכול לפתוח גל בחלון שבין `sender.stop()` ל-`closed`. כשל עצירה מחזיר את המצב הקודם במקום לדווח הצלחה.

#### סבב שהמקור שלו הוא מחשב הבנייה (‏#715)

- **`POST /api/console/room`** עם `source` במקום `image_id`:
  `{"source": {"kind": "build_disk", "mac": "<מחשב הבנייה>", "disk": "sda"},
  "target_slots": [...]}`. ‏`mac` חייב להיות מכונה רשומה בתפקיד `build`
  שדיווחה את `disk` ב-hello (סעיף 2), בלי משימה פתוחה; ‏`target_slots`
  **חובה** (אין "כל הדיסקים"); ‏`target_drives` רשות — ואם נמסר, חייב
  להיות בדיוק מספר הדיסקים שנבחרו: **סבב יחיד**, לא מצטבר. התשובה:
  `{"id", "wave_session_id", "task_id", "image_id"}` — ‏`image_id` הוא
  מזהה חי (`live_…`), ו-`task_id` היא משימת `direct_send` שמחשב הבנייה
  מקבל ב-hello הבא (סעיף 3). הגל מעיר ב-WoL **רק את המכונות שנבחרו**
  (‏`roster`), ורק הן מצטרפות. ‏400 לכל סירוב, בשמו; ‏409 כשיש סבב פעיל או
  משימה פתוחה למחשב הבנייה.
- **`round.source`** ב-`GET`: ‏`{"kind": "library"}` לסבב רגיל, או
  `{"kind": "build_disk", "mac", "disk", "name", "task_state",
  "manifest_ready"}` — ‏`task_state` הוא מצב משימת המקור (‏`pending` /
  `running` / `done` / `failed` / `cancelled`), ‏`manifest_ready` = המניפסט
  החי כבר הגיע. ‏`image_name` הוא `<שם המכונה>:<דיסק>` (למשל `01:sda`), וזה
  מה שמקלידים ב-`/close`.
- **`PUT /api/v1/direct/<task_id>/manifest`** (‏`X-Imagesrv-Task-Token`) —
  מחשב הבנייה מוסר את המניפסט של הדיסק (סעיף 1, בלי `id`/`name` — השרת
  ממלא). השרת מאמת: `schema` 1, מחיצות, ולכל מחיצה עם `file` — ‏`sha256`
  בן 64 ספרות הקסה; ‏`total_compressed_bytes` מספר; ומניפסט שנושא
  `machine_mac` (‏#381) מסורב אלא אם היעד הנבחר הוא בדיוק אותה מכונה.
  פגום → 400 והמשימה `failed` עם הסיבה — **וגם הסבב והגל** (‏#2906: `room_rounds.state=failed`,
  ‏`failed_reason` = "מחשב הבנייה שלח מניפסט שנדחה: <הסיבה>", הגל `failed`, והחברים שהצטרפו
  `failed` באותה סיבה; יומן `room_failed`) — אין סבב `active` שממתין למניפסט שלא יגיע; תקין → המשימה `running`, ‏`manifest_ready: true`,
  ו-`GET /api/v1/images/<image_id>/manifest` מגיש אותו. 404 למשימה שאינה
  `direct_send` פתוחה, 401 בלי אסימון, 403 אסימון זר.
- **הגל אינו יוצא לפני המניפסט**: לא אוטומטית (‏`tick`) ולא ב-`/start`
  (‏409 "המניפסט טרם הגיע"). ‏**השרת אינו משדר** גל כזה: מנוע החתיכות מתזמר אותו
  — ביומן `send_delegated engine=chunk`; מחשב הבנייה רואה
  `direct.session_state = running` ומשדר.
- **סיום**: הגל שנגמר הוא הסבב — ‏`room_done` ואין `room_wave`, גם כשמגירה
  נכשלה (היא נשארת טרייה, והחלטה לשדר שוב היא של אדם: סבב חדש). המשימה
  של המקור נסגרת **מהדיווח הסופי של מחשב הבנייה** (`done`/`failed`), לא
  מסיום הגל. ‏`/close` (או גל שנעלם, `_resume`) מבטל אותה (‏`cancelled`) —
  ומחשב הבנייה, שרואה ב-hello משימה שאינה שלו עוד, אינו משדר.
- יומן: ‏`room_open_direct`, ‏`direct_manifest`, ‏`send_delegated`,
  ‏`direct_done`, ‏`direct_failed`, ‏`direct_cancel`.

### כללי הגלים

- **מגירה נספרת לפי `serial`** (מסעיף 2), פעם אחת לכל סבב. כשהשרת
  מקבל יעד `done` הוא מטביע ב-`targets_json` את ה-serial שנמצא באותו
  `dev` בדיווח ה-hello האחרון **באותו רגע**. בספירת סוף הגל נדרשת התאמה
  של `dev` וגם של ה-serial השמור ל-serial שנמצא עכשיו. מגירה שהוחלפה בין
  `done` לספירה אינה נספרת, והיומן רושם `room_drawer_changed` בשם המכונה
  ועם שני הסידוריים. תאימות לאחור: יעד `done` שנשמר בידי שרת ישן בלי
  שדה `serial` נספר לפי ה-serial שנמצא כעת באותו `dev`; היעדר החותמת
  החדשה אינו ראיה להחלפת מגירה. אם גם במלאי הנוכחי אין serial, אין זהות
  שאפשר לספור והיעד אינו נספר — והיומן רושם `room_drawer_unidentified`
  (ולא `room_drawer_changed`: המגירה לא הוחלפה, #105). בחירת חריץ כזה
  כיעד (`target_slots`) נדחית ב-400 עם "לא ניתן לזהות את הכונן בחריץ N".
- **גל יוצא מעצמו** כשהמגירות הטריות של המצטרפים מכסות את היתרה — או בלחיצה. **אין טיימר** בחדר. ה-hello **המצטרף** שמשלים את הכיסוי מוציא את הגל **באותה תשובה** (`session.state: "running"`, ‏#1703) — לא בדופק הבא; עד #1703 התשובה הייתה `open`, והמשכפל שהוער ב-WoL למד שהגל יצא רק מה-hello הבא (22–23 ש' על ברזל, 17/10).
- **מכונה שכל המגירות שלה כבר נכתבו** בסבב לא מצטרפת לגל (מקבלת `session: null` וממשיכה לדגום). החלפת מגירות משנה serials — וההצטרפות חוזרת מעצמה.
- **גל חוזר כותב רק מה שעוד פתוח** (‏#1790, ברזל D2 19/10, ‏room_41d7feed: גל 2 כתב מחדש את מגירה 3 שכבר הצליחה בגל 1 — ~6 דקות וכתיבה מלאה על דיסק תקין). ‏`session.target_ports` של מחשב שיכפול בגל (סעיף 3) הוא החריצים שנבחרו **פחות** חריץ שהמלאי של **אותו hello** (`disks`) שם בו דיסק שהסידורי שלו כבר סגור בסבב — ב-`written_serials`, ב-`skipped_serials` (אדום, ‏#1760), או ב-`cancelled_serials` (בוטל בידי מפעיל, ‏#1936). חריץ יוצא רק על הראיה הזו (עיקרון 5): דיסק שהוחלף (סידורי אחר), דיסק בלי סידורי, חריץ ששני דיסקים טוענים לו, או hello בלי `disks` — החריץ נשאר והמגירה נכתבת. ‏`null` נשאר "סבב ישן בלי בחירה". ‏`drawer_list` לא השתנה: מגירה כזו היא `fresh: false` בלי `state` בגל (אינה יעד), וכרטיס המשכפל בקונסולה מציג אותה "נכתב" (ירוק, 100%) ולא "—". סוכן ישן כותב בדיוק את `target_ports` כפי שקיבל — אין שדה חדש, ‏`schema` נשאר 1.
- **סידורי שמכונה אחרת מחזיקה אינו נסגר** (‏#2421). הסבב סוגר לפי סידורי בלבד, בכוונה (מגירה שנכתבה ונדדה למשכפל אחר אינה נכתבת שוב). אבל `_tally` אינו מוסיף ל-`written_serials`/`skipped_serials`/`cancelled_serials` סידורי שנמצא גם במלאי (ה-hello האחרון) של מכונה **אחרת** ש(א) דיברה עם השרת מאז שהגל התחיל, או (ב) הסידורי יושב אצלה בחריץ שנבחר לה בסבב הזה (גם כשהיא כבויה) — שני כוננים עם סידורי זהה מהמפעל, או תחנה שהכריזה ב-hello שלה על מגירה של מכונה אחרת. הכתיבה לא נספרת, המגירה של המכונה האחרת נשארת טרייה, ויומן `room_drawer_serial_conflict` ("‹round› ‹mac› ‹dev› serial=… also on ‹mac›") פעם אחת. המחיר המוצהר: מגירה שעברה ממשכפל שנבחר בסבב וכבוי נכתבת שוב בגל הבא, עד שה-hello של המשכפל הכבוי מעדכן את המלאי שלו (‏`room_rewake` מעיר אותו). מלאי של מכונה שלא נבחרה ולא דיברה מאז תחילת הגל אינו עוצר דבר.
- **משכפל שאותחל באמצע הזרם אינו חוזר לאותו גל** (‏#1728, ברזל rc5 18/10): hello **מצטרף** (`joining` אינו `false`) של חבר בגל `running` שמצבו כבר אינו `waiting` — כלומר הוא כבר נכנס לזרם — מקבל `session: null` וממשיך לדגום. חבר שהיה באמצע (לא `done`/`partial`/`failed`) מסומן `lost` בגל, ויומן `room_rejoin` (‏`<mac> in <session>`, פעם אחת). ה-hello הראשון אחרי שהגל יצא (`waiting`) והדופק הלא-מצטרף של הגואי — כמו קודם.
- **כשגל מסתיים** (כל החברים `done`/`partial`/`failed` — שלושת המצבים הסופיים של סעיף 4) והיעד לא הושג — הגל הבא נפתח אוטומטית. הושג — הסבב נסגר. גל שלא כתב אף מגירה מסיים את הסבב `failed` (`room_failed`, 17/10) — **אלא אם** חבר `lost` בו חזר (‏`room_rejoin` בגל הזה, ו-hello בחלון `AWAKE_SECONDS`): אז נפתח הגל הבא (‏#1728).
- **`send_failed` הוא סיום מפורש, לא סוף גל רגיל** (‏#854/#1126): אירוע
  המשדר נרשם ביומן, ה-session עובר ב-CAS מ-`open`/`running` ל-`failed`
  עם הסיבה, חבריו הלא-סופיים עוברים ל-`failed`, ואם זה גל חדר גם
  `room_round` עובר מ-`active` ל-`failed`. לא נפתח גל נוסף אוטומטית;
  רק `POST /room` של מפעיל פותח חדש. כך `send_failed`, ‏`closed` וגל
  שהסתיים בדיווחי חברים נשארים שלושה מצבים נבדלים.
- מגירה שנכשלה לא נספרת, נשארת "טרייה", ותיכתב שוב בגל הבא — כשל גלוי, לא שקט.
- **WoL חוזר לגל פתוח** (‏#1721, ‏`room._rewake`): ה-WoL של פתיחת הגל יוצא כשהמשכפל עוד בספירת הכיבוי (20 ש', עד 300 כשעצרו אותה) ונבלע. כל עוד הגל `open`, מחשב שיכפול שנבחר (`target_slots`), שנשארה לו לפי הדיווח האחרון מגירה נבחרת שלא נכתבה, שלא הצטרף ושה-`last_seen` שלו קודם ל-`created_at` של הגל — מקבל WoL חוזר כל `REWAKE_SECONDS` (60), עד `REWAKE_MAX` (6) פעמים; כל שליחה היא שורת `room_rewake` (`<wave> <round> n=k/6 <שמות>`), והספירה נקראת משם ושורדת אתחול. אחרי התקרה ועוד `REWAKE_BOOT_SECONDS` (180) מכונה שעדיין לא נראתה — הגל נסגר והסבב `failed` עם `failed_reason` שנוקב בשמה, יומן `room_wake_failed`. סבב ישן בלי בחירה — ללא שינוי. **#3986 (הכרעת נדב 01/12):** מכונה שהשרת סימן `lost` באמצע גל של **אותו סבב** (`client_lost`; פרוקסי לקטיעת חשמל) מקבלת תקרה ארוכה: עד `silence.REWAKE_CUT_MAX` (12) הערות ועוד `REWAKE_BOOT_S`, כלומר `REWAKE_CUT_LIMIT_S` = 900 ש' (15 דקות) במקום 540, ו-K-REWAKE מקבל `cut` ורושם `cut=1` בראיה. ההודעה הגלויה: ב-`round.missing[]` של `GET /room`, בשורת המכונה (`reason: off`), `text_he` נמשך ב-"מחכה למחשב שיתעורר ..." ונוסף `wake_wait: {sent, of, limit_s, he}`. מכונה שלא אבדה, או שאבדה בסבב קודם, נשארת בתקרה הרגילה.
- **הזיכרון של קצב הכוננים** (‏#447, ‏`server/rounds/drive_rates.py`, טבלת `drive_rates`): בסוף כל גל (גם גל שנסגר מבחוץ, `_resume`), כל יעד `done` עם `serial` משאיר שורה: `rate_bps` = ‏`bytes_written` חלקי הזמן מ-`first_moved_at` עד `moved_at` (שתי חותמות שרת ב-`targets_json`, סעיף 4; **#3769:** לצידן `first_moved_mono`/`moved_mono` (שניות monotonic של תהליך השרת) ו-`first_moved_boot`/`moved_boot` (מזהה התהליך) — כששני המזהים שווים הזמן נמדד מהם ולא משעון הקיר, אחרת (דיווח ישן, אתחול באמצע הגל) מהקיר; שדות באותו שם מהסוכן נזרקים), ו-`cap_bps` = תקרת הגל באותו גל (מ-`wave_rates`), שניהם בבייטים לשנייה; זהות = דגם + סידורי. **אין שורה** כשאין לגל תקרה ידועה, כשהיעד לא `done`, בלי `serial`, בלי חותמות, מתחת ל-60 שניות או ל-10⁹ בייטים — **ו**כשהזוג (מכונה, `serial`) לא היה ברשימת הגל כשיצא (`roster` ב-`wave_rates`, כפי שהשרת ראה לפני הגל; הדגם נלקח משם, לא מהמלאי בסוף הגל). לפני גל: לכל כונן — ‏5 השורות האחרונות; שורה שבה `rate_bps < 0.8 × cap_bps` היא "הכונן הגביל" ומצדיקה `rate × 8 × 0.9` ביטים, ושורה שעמד בה בקצב מצדיקה את `cap_bps × 8` כמות שהיא; ההערכה = המקסימום בחלון, ו**בפחות משתי שורות מגבילות (שני גלים שונים) — הכונן אינו מגביל**: דגימה אחת אינה תכונה. הכונן האיטי מוריד את הקצב שנגזר מהגל הקודם (`wave_rate` לעיל) אל המינימום על הכוננים; התוצאה חסומה מלמעלה בגג (‏`IMAGESRV_MAX_BITRATE`, ובלעדיו 900m) ו**מלמטה ברבע מקצב הפתיחה** (600m → 150m; ‏200m → 50m — דגימות מורעלות, כונן גוסס או מקבל שמבקש שידור חוזר על הכול אינם משתקים חדר), ביחידות `m` (מעוגל מטה). **ייחוס אינו מושלם:** במולטיקאסט כל הכוננים בגל כותבים בקצב האיטי שבהם, ולכן כונן מהיר שישב עם איטי נרשם "הגביל" — גל אחד שבו עמד בקצב הגל מנקה אותו, ואחרת השורה יוצאת מהחלון אחרי 5 גלים. ⚠️ כונן שעמד פעם בקצב X מוכיח X — ולכן כונן שהגביל פעמיים ועמד ב-X בגל אחר מגביל את העלייה ל-X עד ששורות ההגבלה יוצאות מהחלון.
- **עליית השרת אינה ממשיכה גל** (‏#411, הכרעת נדב 06/09): מצב המשדר חי
  בזיכרון בלבד, ולכן סבב (`sessions`) שנשאר `running` אחרי אתחול הוא
  סבב בלי משדר. ‏`server/rounds/reconcile.py` רץ ב-`create_runtime`, אחרי
  ה-sweep ולפני שהקונסולה עונה: כל חבר שלא הגיע למצב סופי → `failed`
  עם `error: "השרת עלה מחדש — המשדר אבד"`, הסבב → `failed` עם
  `failed_reason` (‏#2907; גל של חדר השיכפולים נשאר `closed`, ראו להלן), יומן
  `session_orphaned`. **לא נמחק דבר.** גל של החדר הוא סבב כזה; הסבב
  המצטבר נשאר `active` והדופק הבא (`_resume`) סופר את המגירות שכן
  נכתבו ופותח גל חדש (`room_wave_lost`) — הגל שנפל נכשל, לא נמשך.
  **סבב מדיסק חי** (הפצה ישירה) אין לו גל שני: ‏`_resume` שרואה אותו עם
  גל סגור, אף מגירה שלא נכתבה וחברים `failed` — מכשיל את הסבב
  (`failed_reason` = "כל המגירות נכשלו: …"; יומן `room_failed`), ולא סוגר
  `closed` 0/N. כך גם `_finish_wave` כשכל המגירות דיווחו `failed` (‏#2907) סבב
  `open` (ממתין למצטרפים) אינו נוגע. באותו מעבר: משימת קליטה `running`
  → `failed` (`"השרת עלה מחדש — הקליטה אבדה"`, יומן `capture_failed`),
  אלא אם `<library>/<image_id>/manifest.json` כבר קיים — ה-`rename`
  קרה וה-`UPDATE 'done'` אבד — ואז `done` (יומן `capture_done`). משימה
  `pending` ממתינה למכונה כרגיל. **קליטה `verifying`** (‏#1470 — האימות ברקע
  רץ בתהליך שמת) **לעולם אינה נכנסת בלי אימות:** אם `<library>/<image_id>/
  manifest.json` כבר קיים — ה-`rename` קורה רק אחרי שכל sha256 נקרא שוב ותאם —
  ‏`done`; אם באזור הביניים יש `manifest.json` — האימות **רץ מחדש מההתחלה**
  (‏`tasks_reverify`, ‏`create_runtime` מפעיל, יומן `capture_verifying`), והאימג'
  בחוץ עד שהוא עובר; אחרת → `failed` (`"השרת עלה מחדש — קבצי הקליטה לא נמצאו
  לאימות; האימג' לא נכנס לספרייה"`). ה-sweep משאיר את אזור הביניים של משימה
  ‏`verifying`. **סבב חדר `closing`** (‏#2904 — "עצור סבב" עושה commit ל-`closing`
  לפני שהוא סוגר את הגל ועוצר את המשדר, והשרת מת בחלון) → ‏`closed` עם `closed_at`,
  יומן `room_close` (‏`"השרת אותחל באמצע עצירת הסבב; העצירה הושלמה בעלייה"`); גל
  ‏`open` שלו נסגר איתו (גל `running` כבר נסגר למעלה). לא `active` — המפעיל ביקש
  לעצור. גל שהמנוע מעיד שהוא משדר — הסבב שלו אינו נוגע.
- **משימה `running` שהמכונה שלה שקטה נסגרת `failed`** (‏#2905, ‏`server/system/silent_tasks.py`,
  משעון החדר — לא רק בעלייה). שקט = אין דיווח (‏`tasks.updated_at`, זז בכל דיווח
  ובסוף כל העלאה) **ואין בייט חדש** (ה-mtime של קבצי אזור הביניים, בקליטה) מעל
  `brain.silence.SILENT_S` (600; K-SILENT). ‏`error` = "המכונה הפסיקה לדווח — אין דיווח ואין בייטים
  חדשים מאז HH:MM (מעל 10 דקות)", יומן `capture_failed` (ואזור הביניים נמחק) או
  `direct_failed`. חל על קליטה ועל `direct_send` — גם מקור של סבב ישיר שהגל שלו
  כבר נגמר: ‏`_finish_wave` אינו סוגר אותו (הדיווח הסופי של המקור סוגר), וזה מה
  שסוגר מקור שלא ידווח עוד. ‏`pending` ו-`verifying` אינם נוגעים; חותמת שאינה
  נקראת = לא נמדד, לא נסגר; קפיצת שעון מזיזה גם את `updated_at` של משימות
  `running` (‏`clockstep.rebase`, ‏#1947). **השקט נמדד מ-`max(updated_at, עליית השרת)`**:
  עד `SILENT_S` אחרי שהשרת עלה שום משימה אינה נסגרת כאן — שרת שהיה למטה לא שמע
  איש, וזה אינו שקט של המכונה (העלייה בשעון מונוטוני). כשל של הסחיפה עצמה — יומן `task_sweep_failed`.

---

## 4. דיווח התקדמות

**`POST /api/v1/agent/progress`** — כל 2 שניות בזמן כתיבה.

דיווח שהתקבל (`ok: true` — חבר בסבב פתוח, או אסימון משימה תקף) נרשם
ב-`net_devices.progress_seen` של ה-MAC (‏#1839, `db.agent_seen`): בזמן כתיבה
זה הקשר היחיד של המכונה עם השרת, ו"מחובר" של המוניטור (סעיף 14) קורא אותו
לצד `last_seen`. עמודה **נפרדת** במכוון: `last_seen` נשאר "שלח hello",
ו-`room` נשען על זה (‏#1721 — hello אחרי פתיחת הגל = המשכפל עלה מחדש).
לא כתובת, לא סוד, ולא שורה חדשה — ורק כשהחותמת ישנה מ-15ש' (חניקת #136),
כלומר כתיבה אחת ל-15ש' למכונה ולא אחת לכל דיווח. דיווח שנדחה אינו ראיה
שהמכונה חיה ואינו נוגע בה.

```json
{
  "session_id": "ses_a91f",
  "mac": "b4:2e:99:07:1a:c4",
  "state": "writing",
  "targets": [
    { "dev": "sda", "bytes_written": 22481223680, "bytes_total": 57982058496, "state": "writing" },
    { "dev": "sdb", "bytes_written": 57982058496, "bytes_total": 57982058496, "state": "done",
      "crc_delta": 5 },
    { "dev": "sdc", "bytes_written": 4194304, "bytes_total": 57982058496, "state": "failed",
      "error": "partition 3: fsync errno=5",
      "serial": "S3TWNE0JB04745", "port": 3, "ata_port": 3,
      "ata_log": ["[  312.401183] ata3: SError: { UnrecovData HostInt 10B8B Handshk }",
                  "[  312.401201]          res 40/00:00:00:00:00/00:00:00:00:00/00 Emask 0x50 (ATA bus error)"] }
  ]
}
```

**‏`targets[].dev` הוא השם שבו הסבב בחר את המגירה** (‏#3108, ברזל 13/11): מגירה שנשלפה באמצע סבב
במנוע החתיכות וחזרה **באותו serial** — גם בשם התקן אחר (‏`sdd` → ‏`sde`) וגם בחריץ אחר — ממשיכה
להיות מדווחת בשם הראשון, והשרת מזהה אותה מול מלאי ה-hello כמו קודם (‏`slot_names`, ‏`stamp_done_serials`,
‏`_tally`). אין שדה חדש: אותה רשומה עוברת `failed` → `writing` → `done`, וה-`error` של השליפה יורד ממנה
כשהיא חוזרת לכתיבה. מה שחסר לה הסוכן משלים **ברקע** (‏`agent/lib/restore/drawerback.sh`, ‏#3112), ומאז #3181 בשלושה
שלבים (‏`drawerfill.sh`): **השידור שרץ** — כשהמעבר הראשון של המחיצה באוויר במכונה, מקלט משלה מאזין לאותו מעבר;
**מגירה שכנה** באותו משכפל (‏`neighborfill_run`, אימות xxh64 לפני כתיבה); ו-**HTTP** למה שנשאר. היא נמצאת כשהקרנל אומר
(אירוע hot-plug, ‏`drawerplug.sh`), ולא רק בנקודות הקבועות של הסבב. בזמן הזה הסבב ממשיך בלעדיה, והודעות `chunk-pass`
אינן מזכירות אותה — השרת לא מחכה לה ולא מתכנן לה (מגירה שחזרה בתוך מעבר, לפני שהשרת שמע שיצאה, נאמרת לו פעם אחת
כ-`failed`). כשהיא שווה לסבב בתחילת מחיצה היא מצטרפת לזרם שלה; אחרת היא משלימה עד הסוף, והאימות מחכה לה. דיסק עם serial
**אחר** שהוכנס לחריץ אינו מצטרף לסבב רגיל (‏#3064); בפס ייצור הוא יעד חדש — "דיסק חדש באמצע הסבב", למטה.

### פס ייצור והמגירה שחזרה — `detached`, ‏`removed`, ‏`pulled`, ‏`rejoin` (‏#3181)

שדות **רשות** ביעד, ותוספות בתשובה. סוכן שאינו שולח אותם מקבל את ההתנהגות של היום.

```json
{ "dev": "sdb", "serial": "S3TWNE0JB04745", "port": 2, "state": "done", "detached": true },
{ "dev": "sdc", "serial": "WD-WCC4N1234567", "port": 3, "state": "done", "removed": true },
{ "dev": "sdd", "serial": "Z1E0ABCD", "port": 1, "state": "writing",
  "rejoin": { "part": 3, "missing": 412, "chunks": 18254, "away_s": 21.5, "step": "neighbor" } },
{ "dev": "sda", "serial": "S2R5NX0J", "port": 4, "state": "failed", "pulled": true, "error": "הכונן נעלם מהמערכת (נשלף או נותק)" }
```

- **`serial` ו-`port` בכל יעד** — הסוכן שולח אותם **בכל סבב**, לכל יעד שהוא יודע אותם עליו (‏`drawer_back_json`,
  ‏`drawerplug.sh`; מה שנקרא מהדיסק עכשיו **רק כשהוא הדיסק שנבחר** (‏`target_same`), ואחרת — דיסק שיצא מ-sysfs, או ששם
  ההתקן שלו כבר של דיסק אחר — מה שנשמר ב-`target_init`). "לא ידוע" אינו נשלח. יעד
  שנכשל נושא אותם כבר עם הראיה (‏`ata_log`, ‏#874). בלעדיהם השרת מחפש במלאי ה-hello לפי `dev`; יעד שאינו מזוהה כך
  אינו נספר ואינו מקבל שם (עיקרון 5).
- **`detached: true`** — על יעד `done`, רק **אחרי** ניתוק בטוח שהצליח. הסוכן (‏`drawerout.sh`) מנתק **רק בפס ייצור**,
  ורק יעד ש**אומת** בקריאה חוזרת (‏`readback`: ‏`verified`/‏`sampled`), אחרי השם, הדרייברים והסרת הסימון: ריקון המטמון
  של כל מחיצה ושל הדיסק (‏`blockdev --flushbufs`), עצירת סיבוב לדיסק מסתובב (‏`hdparm -y`; סירוב נרשם ואינו הראיה),
  ו-`echo 1 > /sys/block/<d>/device/delete`. **הראיה:** קוד היציאה של הריקון **ו**שההתקן יצא מ-`/sys/block`. אחד מהם
  חסר = אין שדה, והסיבה ביומן הסוכן. יעד `done` שלא אומת (‏`unverified`) אינו מנותק. השרת מציג "אפשר להוציא" רק מהשדה.
- **`removed: true`** — הדיסק הוצא מהמגירה. לדיסק מנותק אין התקן שייעלם, ולכן הראיה היא **שורת הקרנל על הפורט שלו,
  אחרי הניתוק**: ‏`DevExch`, או `SATA link down` בלי `link up` אחריו (‏`drawer_port_gone`) — או דיסק אחר שעונה בחריץ
  שלו. **הסוכן ממשיך לדווח את היעד** (‏`done` + ‏`removed`) עד סוף הגל, **או עד שדיסק חדש תופס את החריץ שלו**: אז
  היעד הישן יוצא מהדיווח (שני יעדים בחריץ אחד הם שתי שורות של מגירה אחת), אחרי שהשרת **ענה** לדיווח שנשא `removed`.
  דיסק **חדש** במגירה הוא יעד **חדש** (‏`serial` ו-`port` משלו), לא אותה רשומה; ה-`dev` שלו הוא שם ההתקן שהקרנל נתן,
  **וייתכן שזה השם של היעד שהיה שם** — הזהות היא ה-serial.
- **`pulled: true`** — על יעד `failed` שיצא כי **נשלף**, והסבב עוד מחכה לו ("נשלף, ממתין" ולא "נכשל"). בדיווח
  ההתקדמות כל עוד המכונה כותבת, וב-`chunk-pass` ליד `failed: true`. **המצב נשאר `failed`**: השרת מוציא לפיו את היעד
  מתוכנית הגל, ומזהה לפי רשומת הכשל מגירה שחזרה בשם אחר (‏#3139). השדה יורד כשהמגירה חזרה, כשההשלמה שלה נכשלה, או
  כשהכתיבה נגמרה (אחריה אף אחד לא מחכה לה). שרת שאינו מכיר אותו מתעלם ממנו.
  **מתי הסוכן קובע "נשלף" (‏#3270, ברזל 18/11):** ראיה של הפורט (‏`DevExch`, או `SATA link down` בלי `link up`), או
  ש-`/sys/block/<d>` נעלם. דיסק שהקרנל **הסיר** (`device/delete`, או שליפה בלי אירוע בפורט) מקבל קודם דחיית WRITE
  ("device offline error") כשהצומת עוד ב-sysfs, ולכן נכשל בנימוק "הקרנל דחה כתיבה" בלי `pulled`. **אחרי שהצומת יצא מ-sysfs, או
  ששמו הוא של דיסק אחר,** `drawer_left_mark` (‏`drawerplug.sh`, בכל סיבוב של `chunk_watch` ובכל חיפוש של מגירה שחזרה)
  נותן לו `pulled`. דיסק שעדיין עונה בשמו, או שאי אפשר לקרוא את ה-serial שלו, נשאר `failed`. **אין תנאי של פס ייצור:** מגירה
  שחזרה חוזרת לכל סבב (‏`drawerback.sh`); פס הייצור מוסיף רק דיסק **חדש**.
- **`rejoin`** — מגירה שחזרה (אותו serial) או דיסק חדש שמצטרף לשידור החי: **כמה חסר לפי ה-ledger מול האינדקס**,
  במחיצה הנוכחית. ‏`missing` (חובה בתוך השדה; שלם ≥ 0) — חתיכות שאינן ב-`durable` של המגירה; ‏`chunks` — מספר
  החתיכות של המחיצה; ‏`part` — אינדקס המחיצה במניפסט; ‏`away_s` — כמה זמן המגירה לא הייתה (בדיקת שפיות בלבד, לא קלט
  להחלטה; ‏`null` = לא נמדד, וכך תמיד בדיסק חדש); ‏`step` — מאיפה ההשלמה עכשיו, ‏`neighbor` או `http` (תוספת של
  הסוכן, השרת מתעלם). נמדד **אחרי** המעבר שהמגירה הצטרפה אליו. נשלח **בכל דיווח** עד שההשלמה נגמרה, ואז יורד מהיעד.
  ‏`missing` שאינו שלם אי-שלילי = השדה כולו "לא נאמר", ואין החלטה.
- **`fill_applied`** (‏#5103; אובייקט, **רשות**) — מה שההשלמה של המגירה הזו רצה איתו, לצד `rejoin` (‏`fill_word`, `fillword.sh`; נכתב ל-`targets/<dev>/fill.applied` ונשלח בכל דיווח עד שהיעד נסגר):
  `{"part": N, "bad_max": [own, applied, "b"|"o"], "word_s": [...], "ceiling_mibps": [...]}`. ‏`part` — המחיצה שאליה המדידה (אותו `rejoin.part`). בכל שדה: ‏`own` הקבוע של הסוכן (`NF_BAD_MAX`, `FILL_WORD_S`,
  `NF_CAP_MAX_MIBS`: הקוד הישן), ‏`applied` מה שהחיל, ‏`b` = המוח אמר (בתוכנית ב-`enforce`), ‏`o` = הקבוע. שדה שאינו שלם חיובי **חסר**. השרת (‏`server/brain/fill.py`, `old_match`) משווה את `FILL_LIMITS` של
  (גל, מגירה, מחיצה) ל-`own` ש**הסוכן דיווח**, וכותב `matched`: שלושת השדות דווחו ושווים = 1, אחד שונה = 0, אחד חסר (ואף אחד לא שונה) = `NULL`. `speed_kibs`/`speed_s` אינם בשדה: לסוכן אין להם
  ברירת מחדל (#4342), הוא מחיל את ההוראה. סוכן ישן: השדה חסר, והשורה נשארת `NULL`.
- **`node`** (‏#4671; מחרוזת, **רשות**) — שם ההתקן **הנוכחי** של מגירה שחזרה בשם אחר מזה שהסבב בחר בו. `dev` נשאר השם שבו היעד
  נבחר (המפתח של תוכנית הגל, ה-hello וה-serial), ו-`node` נשלח **רק** כשהשם הנוכחי שונה ממנו (‏`drawer_back_json`,
  ‏`drawerplug.sh`; ‏`targets/<node>/dev` שונה משם התיקייה). חסר = אותו שם, וכך סוכן ישן. השרת (‏`_target_name`,
  ‏`server/agent/reports.py`) נוקב ב-`node` בשורת הכשל — `error` של החבר וה-`client_failed` ביומן — כדי שהמפעיל יראה את הדיסק
  שאפשר לשלוף ולא שם שהוא כבר של דיסק אחר (‏#2528: ‏`sda` נקבע לדיסק זר, והכושל היה `sdb`). `node` שאינו שם התקן תקין
  (`[A-Za-z0-9_.:-]`, עד 32 תווים) אינו נקרא, והשורה נוקבת ב-`dev`. המפתחות האחרים של השרת נשארים לפי `dev`.
- **`skipped`** (שלם ≥ 0, מצטבר במעבר) — כמו ב-`chunk-pass`; כאן הוא קלט לתקציב ההשלמה של המוח. חסר = "לא נמדד".

**המוח (K5, ‏`server/brain/fill.py`) — במצב צל כברירת מחדל** (המתג `brain_veto_mode`): לכל יעד עם `rejoin` הוא מחליט
אחת משלוש, ורושם בלוגר `imagesrv.brain` (‏`brain {...}`) וב-`brain_decisions` (‏`rule: "K5"`, ‏`action: "FILL_SOURCE"`,
ישות `disk` = ה-serial):

| ההחלטה | מתי | המקור |
|---|---|---|
| ``FEW`` | ‏`missing` ≤ 64 חתיכות (256MiB, הערכה — M3 לא נמדדה) | ‏``NEIGHBOR``: שכנה אחת, עם כל התקציב. אין שכנה: ``HTTP``. ‏`missing` 0: ``NONE`` |
| ``MANY`` | יותר מ-64 | ‏``NEIGHBORS``: כל השכנות, התקציב מחולק שווה. אין שכנות: ``HTTP`` |
| ``REPASS`` | חסר הרבה, וגם לפחות 2 מגירות **ולפחות מחצית** ממגירות הסבב חסרות הרבה בתוך 2 דקות | ``PASS``: מעבר שידור נוסף |

שכנה = יעד אחר **באותו דיווח** (אותו משכפל), `done` או `writing`, בלי `rejoin` משלו; ‏`done` קודמת (היא כבר לא כותבת).
**התקציב לכל משכפל** — תקרה של 100MiB/s (‏M1/M2, ‏#3181, ברזל 14/11: מעל ~100MiB/s של קריאה כל המשכפל האט). AIMD:
‏`RcvbufErrors` (מ-`udp_drops_json` של החבר) או `skipped` שעלו מאז הדיווח הקודם = **חצי**; שניהם נמדדו ולא עלו = **‏+8MiB/s**;
אין מדידה = לא זז. רצפה 8MiB/s. שינוי משפחה וכל קיצוץ נרשמים (‏`action: "FILL_BUDGET"`, ישות `machine`).
**בצל הסוכן אינו שומע דבר.** ב-``enforce`` התשובה נושאת **`fill`**: `{"<serial>": {"verdict", "source", "neighbors":
["sdb"], "per_neighbor_bps", "budget_bps"}}` — ‏`neighbors` לפי ה-`dev` בדיווח. ההשלמה עצמה (‏`neighborfill_run`, אימות
xxh64 לפני כתיבה, ונפילה ל-HTTP) היא של הסוכן; המוח רק אומר מאיפה וכמה מהר.

**מה הסוכן עושה ב-`fill`** (‏`agent/lib/restore/fillword.sh`): לפני שהוא קורא משכנות הוא מחכה לתשובה של **הדיווח שנשא את
המדידה** (עד 6 שניות, שלושה דיווחים). אין תשובה, או אין בה תוכנית ל-serial הזה (צל) = כמו היום: כל השכנות, התקרה של
`neighborfill.sh` עצמה. יש תוכנית: ‏`budget_bps` (בתים לשנייה, לכל המשכפל) נכתב ב-MiB/s ל-`$RUN_DIR/neighborfill.cap`,
ש-`neighborfill.sh` קורא לפני כל מקטע (הנמוך קובע; **בלי מילה** = 100, ‏`NF_CAP_MAX_MIBS`, ונאמר ביומן; ‏#3659) — ומתעדכן בכל טיק לפי התשובה האחרונה, כך שקיצוץ
של המוח באמצע השלמה נכנס לתוקף; ‏`source` ‏`HTTP` = לא קוראים משכנות; ‏`NEIGHBOR`/‏`NEIGHBORS` = רק אלה שב-`neighbors`
(‏`NF_ONLY` ל-`neighborfill_run`, שמות היעדים במכונה); כל ערך אחר (‏`PASS`, ‏`NONE`) = כמו היום. החלוקה בין השכנות היא של
`neighborfill.sh` (התקרה חלקי הקוראות), וזה ה-`per_neighbor_bps` של חלוקה שווה. ‏`budget_bps` שאינו מספר = אין קובץ
תקרה, ונאמר ביומן.

**מגירה שמשלימה ומגירה חשודה — `HOLD_COMPLETING`, ‏`VERIFY_REPAIR`, ‏`drawer_fill=`** (‏#3064: ‏B16, ‏B34, ‏B30, ‏R5; ‏`server/brain/completing.py`,
במצב צל):

- **B16 — לא לסגור סבב ולא להכשיל מחיצה כשמשכפל משלים.** ההתנהגות **קיימת בסוכן** (‏`drawerback.sh` ‏`drawer_back`: ההשלמה ברקע ואינה
  מעכבת מגירה אחרת; ‏`drawerhold.sh` ‏`drawer_hold`: מגירה אחרונה שנשלפה מחזיקה את המשכפל בסבב) ואינה נכתבת שוב. המוח רושם מ-`rejoin`
  **החלטה אחת לכל מגירה ומחיצה** ב-`brain_decisions`: ‏`rule: "K6"`, ‏`action: "HOLD_COMPLETING"`, ‏`verdict: "HOLD"`, ישות `disk` = ה-serial,
  ראיות `mac`, `join`, `missing`, `chunks`, `part`, `missing_share`, `away_s` (כל אחת `unmeasured` כשלא נאמרה). ‏**K5 (`FILL_SOURCE`)** רושם בדיקת היגיון (#3814): ‏`sanity: away Ns x R = ~K chunks`, או `sanity=unmeasured:away` / `:stream` / `:away+stream` -- איזה קלט חסר (`away_s` מהסוכן, או הקצב ששודר; הקצב האחרון ששודר נשמר לפי הגל גם אחרי שהגל הפסיק לשדר). אין שדה חדש בדיווח. התוצאה נסגרת **מהדיווח
  הבא שבו השדה ירד**, בשם מה שהדיווח אומר: "ההשלמה נכשלה: …" (היעד `failed`), "השדה rejoin ירד מהדיווח, והמגירה במצב X", "היעד יצא
  מהדיווח" או "הסוכן עבר למחיצה N" — לעולם לא "הושלם" שלא נראה. ההחלטה מופיעה בחלון "החלטות המוח" של הקונסולה (`production_line.decisions`).
- **B34 — מדיניות ההצטרפות, בראיות `join=` של כל החלטה כאן וב-`FILL_SOURCE`:** ‏`CURRENT` = חסרות 0 חתיכות (מצטרפת מהנקודה הנוכחית ולא
  מבקשת עבר), ‏`ALL` = חסר משהו (מצטרפת לשידור החי ומשלימה את כל מה שעבר, משכנה ואז ב-HTTP). `rejoin` בלי ספירה = אין שם.
- **B30 — מגירה חשודה מאומתת ולא נמחקת.** מגירה שנכשלה בקריאה החוזרת עם `readback_failed_chunks` (‏`[{"partition": P, "chunk_index": K}]`, ‏#3323,
  סעיף 4) מקבלת החלטה `VERIFY_REPAIR` (‏`rule: "K5"`, ‏`verdict: "REPAIR"`): להוריד **רק את החתיכות שלא תאמו**, דרך הזרימה של מגירה
  שחזרה. רשימה חסרה, ריקה או עם ערך פגום אחד = אין החלטה. **הביצוע מאחורי מתג כבוי:** ההגדרה `brain_verify_repair` (‏`on`/`off`, ברירת מחדל
  `off`). רק ב-`enforce` **וגם** `on` התשובה לדיווח נושאת `verify`: ‏`{"<serial>": {"verdict": "REPAIR", "partitions": {"<P>": [K, ...]}}}`.
  בכל מצב אחר ההחלטה רק נרשמת. **סוכן שאינו מכיר `verify` מתעלם ממנו.**
  **הסוכן (#3064, `agent/lib/restore/rbrepair.sh`, נקרא מ-`_rb_apply` במקום להכשיל את המגירה):** (1) מחכה לתשובה לדיווח שנשא את הרשימה (`_pl_heard`, עד
  `RB_VERIFY_WAIT_S` = 6 דיווחים); אין `verify` לסידורי שלו, או אין תשובה = המגירה נכשלת באותן מילים כמו קודם (צל, ברירת המחדל, עולה דיווח אחד). (2) מאמין למילה
  **רק אם היא בדיוק החתיכות שהסוכן עצמו נקב בהן** (`targets/<d>/rb_chunks`); מילה שמוסיפה, גורעת או פגומה אינה מילה. (3) מוריד אותן ב-HTTP בדרך של
  השלמה (`_chunk_fetch`), לקובץ מצב פרטי שמחזיק את כל שאר חתיכות המגירה, כך ש-`chunkcast apply` כותב אותן ובודק כל אחת מול האינדקס ורשימת ה-BLAKE3; הראיה
  היא שורת המגירה בקובץ המצב אחרי ההורדה, לא קוד יציאה. (4) קורא את המחיצה המתוקנת **במלואה** ומשווה כל חתיכה לרשימת האימג' (מדגם עלול להחמיץ אותן).
  (5) שופט את הדיסק מחדש כמו בפעם הראשונה: `verified`/`sampled` — המגירה ממשיכה, עם `note` ("N חתיכות נכתבו מחדש ותוקנו — מומלץ לבדוק את הדיסק"); כל
  תוצאה אחרת — נכשלת במילים של הקריאה האחרונה, עם "הורדו מחדש N חתיכות ועדיין נכשל", והחתיכות בדיווח הן של הקריאה האחרונה. ניסיון אחד לדיסק. **לא נבדק על ברזל.**
- **R5 — מה המפעיל רואה** (המוקאפ המאושר `production-line-mockup-1114`: התג "מצטרף ומשלים" והשורה "חסרים N%"; אין רכיב חדש).
  ‏`drawer_list[].rejoin` בקונסולה: `{"missing", "chunks", "part", "step"}` או `null` (רק על `writing`, ו-`missing` שלם ≥ 0; כל שדה
  שאינו שלם = `null`). בגואי של המשכפל רשומה אחרי `drawer=`: ‏`drawer_fill=<dev>|<part>|<missing>|<chunks>` (‏`clonergui.sh`, מ-`targets/<dev>/rejoin`; מספרים
  בלבד, ו-`missing` חובה: אחרת אין רשומה) — שורת כתיבה רגילה (בלי תג משלה) ומתחתיה שורה "משלים: נשארו N חתיכות" (#4644, הכרעת נדב 03/12); `missing` נקרא מחדש תוך כדי ההורדה ב-HTTP ויורד, ובו נעלמת השורה; מגירה שעומדת (`drawer_stall` או קצב 0) אינה "משלימה" ואין שורה.

**דיסק חדש באמצע הסבב — צד הסוכן** (‏`agent/lib/restore/prodline.sh`, רק כשהשרת אמר `production_line`; בסבב רגיל הוא
שורה ביומן, ‏#3064): (1) **נראה** כשהקרנל אומר ובנקודות הקבועות. חייב serial וחריץ. היעד שהסבב החזיק בחריץ הזה יצא
מהמכונה: יעד שנכתב מדווח `removed` והשרת **ענה** לדיווח הזה; יעד שעוד נכתב — ממתינים שהמעקב ינקוב בשליפה שלו.
(2) **יעד משלו** (‏`target_init`, הזהות נקשרת, ‏#2434), במצב `waiting`, **מחוץ לרשימה שמעבר מקבל** עד שהוא כותב.
(3) **השערים**, כל אחד מכשיל אותו לבדו ובשמו: תאום (‏#2448); **SMART — דיסק אדום לעולם אינו יעד** (‏`skipped`, בסיבה
שלו; ה-hello של השער מעדכן את מלאי השרת); **המילה של השרת** — דיווח שנשא את ה-serial נענה, והתשובה אינה מסרבת לו
(‏`refused` = ‏`skipped`, "הסבב כבר קיבל את כל הדיסקים שביקשו"; אין תשובה תוך 60 שניות = ‏`skipped`); גודל, תוכנית ובדיקת
כתיבה כמו בתחילת סבב. (4) **נכתב:** TRIM, טבלת מחיצות והרחבה, ואז ההשלמה של מגירה שחזרה מהמחיצה הראשונה — השידור
שרץ, שכנה, ‏HTTP — עם `rejoin` בדיווח. דיסק שקיבל שם התקן שהסבב כבר השתמש בו **אינו יורש** את החתיכות של הדיסק
הקודם. (5) **הסיום:** קריאה חוזרת, **השם ש-`production_line.names` נותן ל-serial שלו** (השם של החריץ ב-`session.hostnames`
היה של הדיסק הקודם; אין שם ל-serial = היעד `done` עם הסיבה ב-`error`), דרייברים, הסרת הסימון, ‏`done` וניתוק. דיסק חדש
שעוד משלים כשמגירות הסבב כבר כתובות **אינו מעכב אותן**: הן מסיימות ומנותקות, והוא מסיים אחריהן. **המכונה נשארת בגל**
(‏`state: "writing"`, מדווחת) כל עוד דיסק כזה נכתב, ודיסק שהוכנס בזמן הזה מצטרף באותה דרך. אין במה לעכב (כל מגירות
הסבב נכשלו) = הסבב מחכה לו, כמו למגירה שחזרה.

**משכפל שממתין לדיסק — `line_wait`** (‏#3181; ‏`agent/lib/restore/linewait.sh`, רק בפס ייצור). משכפל שכל הדיסקים
שלו סיימו (נכתבו ונותקו, או נכשלו) **אינו בסוף הסבב** כל עוד נשארו שמות: המפעיל מוציא את הכתובים ומכניס את הבאים,
והמכונה דלוקה. שדה **ברמת הגוף** של הדיווח (לא ביעד):

```json
{ "session_id": "ses_ab12cd34", "mac": "aa:bb:cc:00:00:21", "state": "writing", "line_wait": { "s": 754 }, "targets": [ ... ] }
```

- **מה הסוכן אומר:** "אין לי מה לכתוב, כבר `s` שניות" (שלם ≥ 0). הוא נשאר **`writing`** — לא מצב סופי, ולכן **הגל והסבב
  אינם נסגרים**; והוא ממשיך לדווח כל 2 שניות, ולכן **אינו `lost`**. השדה יורד כשדיסק נכתב במכונה, וכשההמתנה נגמרה.
- **מה השרת עונה:** ‏`production_line.queue_left` ו-`insert` (סעיף 3). אחד מהם אינו ריק = המכונה **ממתינה**: "הכנס דיסק" עם
  השם הוא של מסך המשכפל (מ-`insert`), ובקונסולה "ממתין לדיסק" עם הזמן שעבר (‏`round.production_line.waiting`). שניהם
  ריקים = לפס אין עוד דבר למכונה הזו, והיא מסיימת **כמו כל סבב**: הדיווח הסופי, צפצוף, ספירה של 20 שניות וכיבוי; עם
  דיסק שנכשל — אדום, בלי כיבוי. שדה שאינו `{"s": שלם אי-שלילי}` = "לא נאמר".
- **הראיה (עיקרון 5):** הסוכן מכריע רק לפי **תשובה לדיווח שנשא את השאלה** — התשובה נקראת טיק אחרי שהגוף נראה, כמו
  ב-`prodline.sh`. תשובה שלא נקראה אינה "לא נשאר דבר".
- **אין תקרה להמתנה:** שיכפול נעשה בנוכחות אדם, והשרת **אינו סוגר לבד**. ההמתנה נגמרת כשהשרת עונה שלא נשאר דבר, כשהסבב
  נסגר (המפעיל, מהקונסולה: התשובה `not_open`), או כשאיש לא ענה לשאלה **הראשונה** תוך 60 שניות (‏`LINE_WAIT_ASK_S`) —
  ואז המכונה מסיימת כמו לפני השדה הזה, והסיבה ביומן. שרת שהשתתק **אחרי** שאמר לחכות אינו מסיים את ההמתנה.
- **בזמן ההמתנה** המגירות נבדקות בכל טיק, גם בלי אירוע מהקרנל; דיסק שהוכנס הוא "דיסק חדש באמצע הסבב", למעלה.
  דיסק חדש שהקרנל נתן לו שם התקן של דיסק כתוב **מחריץ אחר** (אחרי ניתוק השם הנמוך הפנוי הוא של הדיסק הבא) מצטרף
  כשהדיסק ההוא הוצא והשרת שמע; היעד הישן יוצא אז מהדיווח, כמו יעד שדיסק חדש תפס את החריץ שלו.
- **לא ממתינה:** מכונה שכבר דיווחה מצב סופי (למשל כל המגירות נכשלו בזמן הכתיבה: `failed`) — השרת כבר אינו מחכה לה.
**השלמה ממשכפל שכן (B29, `server/brain/peer.py`) — במצב צל כברירת מחדל** (המתג **`brain_peer_mode`**: `off` /
`shadow` / `enforce`; חסר או לא מוכר = `shadow`; `brain_veto_mode=off` מכבה גם אותו). לאותו יעד עם `rejoin`
(`part` חובה כאן) המוח בוחר אחת משלוש, ורושם **כשההחלטה לדיסק משתנה** בלוגר `imagesrv.brain` וב-`brain_decisions`
(`rule: "B29"`, `action: "FILL_PEER"`, `verdict` = המקור, ישות `disk` = ה-serial; בראיות `peer=<mac>` ו-`peer_disk=<serial>`):

| המקור | מתי |
|---|---|
| ``DRAWER`` | המגירות של אותו משכפל מחזיקות לפי ה-ledger של השרת את **כל** החסר, או שאין שכן כשר והן מחזיקות חלק |
| ``PEER`` | שכן כשר, עומס השרת **נמדד**, והזמן המשוער להשלמה ממנו (והשאר ב-HTTP) קצר מזה של השרת. שרת עמוס (K7 קיצץ, או תקציב ה-HTTP ברצפה) = HTTP בקצב הרצפה |
| ``HTTP`` | כל השאר. **עומס השרת לא נמדד = ``HTTP``**, כמו היום, ולא "השרת פנוי" |

**החסר** = המשלים של ה-ledger של הדיסק בשרת (`chunk_ledger`, אותו `round_id`=הגל ואותו `part`; אין שורה = כל המחיצה).
**שכן כשר** = שורת `chunk_ledger` של **משכפל אחר** באותו גל ובאותה מחיצה, עם אותו `image_id` ואותו `index_xxh64`, לא
תאום; החבר שלו לא `failed`; `net_devices.ip` שלו כתובת IPv4; ה-dev של הדיסק ידוע מה-hello שלו; ותקציב K5 שלו **לא
קוצץ** (הכתיבה שלו כבר נפגעת). **הקצב משכן** = המינימום של 100MiB/s (M1/M2), של מה שנשאר מגבול הרשת אחרי השידור
(`limit_bps` של K7; לא נמדד = 8MiB/s) ושל תקציב K5 של המשכפל החסר. **בצל הביצוע נשאר HTTP, והתשובה אינה נושאת דבר.**

**ב-`enforce` (B29, PR ב'; אגיס 15/11: מאושר בתנאים, ולא מדליקים בסבב אמיתי לפני גיבוב קריפטוגרפי לכל חתיכה — BLAKE3, ‏#3332).** השרת לבדו
משבץ: לכל מגירה חסרה שכן אחד, אסימון חדש לכל שיבוץ (`secrets.token_hex(16)`, לא נכתב לשום יומן), פורט מ-7717, קצב
ותפוגה (פי 3 מזמן הקצב ועוד 120 ש', עד 1800). לשכן לכל היותר 2 שיבוצים, ויחד עד 100MiB/s. **השכן שומע ראשון:**

- **`peer_serve`** (בתשובה לשכן): `[{"id", "dev", "part", "listen", "port", "allow", "token", "rate_mibs", "until_s"}]`.
  ‏`listen` = ה-IP של השכן עצמו (`net_devices.ip`), `allow` = ה-IP של החסר. הסוכן (`peer_serve_take`, ‏`agent/lib/restore/peerfill.sh`)
  מריץ `chunkcast serve --listen <listen>:<port> --allow <allow> --token-file <0600> $CHUNK_IMAGE_ARGS --device <המחיצה>
  --until-s <until_s> --read-mibs <rate>`, פעם אחת לכל `id`. מסרב בשמו: כתובת שאינה IPv4 או `0.0.0.0`, פורט מחוץ ל-1024–65535,
  אסימון שאינו 32 hex, מגירה שאינה `writing`/`verifying`/`done` או מסומנת pulled/foreign/dead. הקצב יורד למה שנשאר מ-100MiB/s
  של קריאות המשכפל (`neighborfill.sh` מפחית את `$RUN_DIR/pserve/*.mibs` מהתקרה שלו).
- **`peer_fill`** (בתשובה לחסר, רק אחרי שהשכן קיבל): `{"<serial>": {"id", "dev", "part", "ip", "port", "me", "token", "ranges":
  [[a, b]], "rate_mibs", "until_s", "speed_kibs", "speed_s"}}`. ‏`peerfill_run <dev> <רשימת החסר> <ההוראה>` מושך ב-`curl -K <0600> --interface <me>
  --max-time <עד התפוגה> --speed-limit <speed_kibs>KiB/s --speed-time <speed_s>` (‏#3659: הרצפה היא מילה של המוח, 1024 ו-30; הוראה בלי השדות = `PF_SPEED_BPS`/`PF_SPEED_S` של הסוכן, ונאמר ביומן; שדה שאינו מספר שלם = הוראה שנדחית), דרך `chunkcast apply $CHUNK_IMAGE_ARGS` (שנושאים את `--b3-file p<N>.b3`, ‏`chunk_b3` למעלה),
  ואז קריאה חוזרת מהמגירה. **אין רשימת BLAKE3 = אין P2P בכלל** (`result: "none"`).
- **`targets[].peer_fill_result`** (בדיווח של החסר): `{"id", "result": "ok"|"bad"|"none", "why"}`. ‏`bad` = השכן לא מסר חתיכות
  שלמות, או לא עמד בתפוגה: הוא **יוצא מכל השיבוצים בגל ולא משובץ שוב בו**, יומן `chunk_peer_failed` (כתום), ובזיכרון `PEER_BANNED`.
  ‏`none` = הכשל של החסר עצמו (אין רשימת BLAKE3, ה-apply לא עלה): השכן אינו מואשם.

**איפה זה מחובר בסוכן (`agent/lib/restore/peerwire.sh`, #3064).** המילים של השרת נקראות בשני מקומות בלבד, ושניהם לא עושים דבר כשהתשובה
אינה נושאת `peer_serve` / `peer_fill` (כלומר ב-`shadow`, ברירת המחדל):

- **`progress_loop`** (`progress.sh`) מעביר כל `progress.reply` ל-`peer_reply_take`: `peer_serve_take` לשכן, ו-`peer_fill_take` שומר את
  `peer_fill[<serial>]` ב-`$RUN_DIR/pfill/<serial>.json` (0600, האסימון בתוכו) עם הזמן שהגיע, פעם אחת לכל `id`.
- **`_db_part`** (`drawerback.sh`) קורא ל-`peerfill_try <מגירה> <מחיצה> <back.answer.json>` **לפני** `_chunk_fetch` של מגירה שחזרה. הוראה
  שייכת למחיצה אחת ומנוסה **פעם אחת**; ה-`until_s` שלה מחושב מחדש לפי השניות שעברו מאז שהגיעה, והוראה שפגה לא נוגעת בשכן
  (`result: "none"`, לא `bad`). מה שהשכן לא מסר שלם נשאר בקובץ התשובה, ו-HTTP מביא בדיוק אותו; השכן כותב לקובץ המצב של
  המגירה עצמה (`PF_STATE`), ולכן הספירה הסופית של `_db_part` רואה אותו. **כל סירוב, כשל או הקשר חסר = הכול ב-HTTP.**
- התוצאה לשרת נשמרת ב-`$RUN_DIR/targets/<מגירה>/pf_result` ונשלחת כ-`targets[].peer_fill_result` בכל דיווח (`peerfill_result_json`).

**`chunkcast serve --until-s N --read-mibs M`** (B29): השרת נגמר מעצמו אחרי N שניות, ומת עם המעטפת שהפעילה אותו
(`PR_SET_PDEATHSIG`); קורא מהדיסק לכל היותר M MiB/s לאורך כל חייו (4MiB לחתיכה, לפני כל קריאה). אחד בלי השני, או שניהם
בלי `--allow`, או עם `--listen 0.0.0.0` = לא עולה (exit 2).

**"רק רשומים" ב-P2P נשען על שלושה דברים בלבד: `--allow`, האסימון וה-VLAN של ההפצה. במשכפל אין חומת אש.** מי שמתחזה לכתובת
של שכן יכול רק לשלוח פריימים, וכל פריים נבדק מול האינדקס ורשימת ה-BLAKE3 שהגיעו מהשרת. החיבור הוא TCP בלי TLS, אותה חשיפה כמו
המולטיקאסט.

**בתשובה**, לחבר בגל הנוכחי של סבב פס ייצור: **`production_line`** (סעיף 3, "פס ייצור").

### החתיכות העמידות — `targets[].durable` (‏#2533, ‏#2528)

שדה **רשות** בכל יעד: אילו חתיכות (סעיף 7, "אימג' חתיכות") כבר **עמידות** על הדיסק.

```json
{ "dev": "sda", "bytes_written": 22481223680, "bytes_total": 57982058496, "state": "writing",
  "durable": [ { "part": 3, "ranges": [[0, 8811], [8815, 9000]] } ] }
```

- `part` — אינדקס המחיצה במניפסט. `ranges` — טווחים **סגורים** `[ראשונה, אחרונה]` של מספרי חתיכות, ממוינים, בלי חפיפה ובלי טווחים צמודים (שניים צמודים הם טווח אחד). **אין תקרה קבועה למספר הטווחים**: מפת חורים מפוזרת של אימג' גדול היא אלפי טווחים, והתקרה היא המבנה עצמו — רשימה תקינה אינה מחזיקה יותר מ-`(chunks + 1) // 2` טווחים, ורשימה ארוכה מזה נדחית לפי מספרה. התקרה של גוף הבקשה כולו (‏1MiB, ‏`server/agent/body.py`) אינה נחצית: הדיווח הוא **דלתא, בחתיכות** (למטה).
- **רק אחרי fsync שהצליח.** חתיכה נכנסת לשדה רק אם נכתבה למקומה **לפני** שהתחיל fsync על הדיסק, וה-fsync הזה חזר 0. חתיכה שנכתבה תוך כדי ה-fsync מחכה לבא; ‏fsync שנכשל אינו מוסיף דבר. חתיכה שה-hash שלה לא תאם לאינדקס לא נכתבה, ולכן לעולם אינה כאן. בסוכן: ‏`ledger_sync` / ‏`ledger_json` (‏`agent/lib/restore/chunkledger.sh`), מהקבצים `$RUN_DIR/targets/<dev>/ledger/written.<part>` (של הכותב: שורה `<ראשונה>-<אחרונה>` לרצף, מצטבר, מוחלף ב-rename) ו-`durable.<part>` (מה שהיה ב-`written` לפני fsync שחזר 0).
- **דלתא ממוספרת, לא רשימה מצטברת** (הכרעת המתאם, 13/11). עד כאן כל דיווח נשא את כל מה שעמיד עד עכשיו. הרשימה גדלה עם הנזק — אימג' של 200GB שחסרה בו כל חתיכה שנייה, על שני דיסקים, הוא 47,500 טווחים, מעבר לתקרת הגוף — ונשלחה שוב כל שתי שניות. עכשיו:
  - **הסוכן שולח רק טווחים שנעשו עמידים מאז הדיווח האחרון שהשרת אישר**, ולכל היותר 30,000 טווחים בבקשה (‏`LEDGER_PIECE_RANGES`; ‏16 בתים לטווח לכל היותר, כלומר 480KB — מתחת ל-512KB). מה שלא נכנס אינו נחתך: הוא נשאר לא-מאושר ויוצא בבקשה הבאה. דיווח שיש בו טווחים נושא ברמה העליונה `"durable_seq": N` — המספר האחרון שהשרת ענה לו (0 בהתחלה). דיווח בלי טווחים חדשים אינו נושא לא `durable` ולא `durable_seq`.
  - **התשובה** נושאת `"durable_seq": N+1`: מה שנשלח הוא של השרת, והסוכן מסמן אותו כמאושר (`ledger/acked.progress.<part>`). **רק אז.** בקשה שלא נענתה אינה מאשרת דבר, והטווחים שלה יוצאים שוב.
  - **המספר מתקדם רק על דיווח שהיומן רשם.** עם רשימה מצטברת, דיווח שכתיבתו נכשלה תיקן את עצמו בדיווח הבא; עם דלתא הטווחים האלה לא היו נשלחים שוב, והדיסק היה נראה לשלב ההשלמה חסר יותר ממה שהוא. שלושה מקרים, לפי מה ש-`chunkledger.note_report` מחזיר: (א) **היומן לא נכתב** (`NOT_WRITTEN`: ‏`database is locked`, כל חריגה) או **סורב בסיבה שתחלוף** (`RETRY_LATER`: האינדקס עוד לא אומת, האימג' של הסבב או הדיסק עוד לא ידועים) — המספר אינו מתקדם, והתשובה **אינה נושאת `durable_seq` כלל**. הדיווח עצמו עדיין `ok: true`. הסוכן אינו מסמן דבר כמאושר, ובדיווח הבא שולח שוב את כל מה שמאז האישור האחרון (דלתא מצטברת, באותן חתיכות). **לא `durable_full`**: השרת לא איבד את מקומו, ואין סיבה לשלוח את היומן כולו בכל מחזור. (ב) **סירוב קבוע בשמו** (תאומים, רשימה לא תקינה, מחיצה שאינה במניפסט) — המספר מתקדם: שליחה חוזרת לא תשנה אותו. הסירוב ביומן השרת. (ג) דיווח בלי `session_id` אינו נרשם ביומן כלל (היומן לסבבים בלבד), במכוון. בערוץ `pass` כתיבה שנכשלה אינה נענית כלל (500), והסוכן אינו מאשר דבר; דיסק שהיומן מסרב לו שם נכשל בשמו (סעיף 7).
  - **פער.** כשהמספר שבדיווח אינו המספר שבידי השרת — תשובה שאבדה בדרך, או שרת שאותחל (המספרים בזיכרון בלבד, במכוון) — התשובה נושאת `"durable_full": true` ואת המספר שבידי השרת. הסוכן שוכח מה שחשב שאושר, לוקח את המספר, ושולח **הכול** מחדש, בחתיכות. היומן הוא איחוד, ולכן שליחה חוזרת אינה משנה בו דבר.
  - המספר רץ לכל (סבב, מכונה, **ערוץ**): דיווח ההתקדמות הוא הערוץ `progress`, והודעת הבקרה של מנוע החתיכות (`chunk-pass`, סעיף 7) היא הערוץ `pass`, עם מספר וקבצים משלה. סבב אחר על אותו אתחול מתחיל את הערוץ מחדש.
  - **סוכן שלפני הדלתא** שולח רשימה מלאה בלי `durable_seq`: היא נרשמת כמו קודם, ואינה נספרת.
- **היעדר השדה הוא "אין מידע", לא "אפס חתיכות".** הכותב הישן (`curl | zstd -dc | partclone -r` בשחזור ב-HTTP; עד #3173 גם `udp-receiver`) אינו שולח אותו: ‏partclone הוא קופסה סגורה, ואין דרך לדעת אילו חתיכות כתב לפני fsync נתון. הכותב הראשון של השדה הוא המקלט של שלב 3.
- **השרת** (`server/rounds/chunkledger.py`, טבלת `chunk_ledger`) שומר אותו כ**יומן הכתיבה** — בשרת בלבד (הכרעת נדב 12/11; על הדיסק נשאר רק הסימן של #1798): שורה לכל (דיסק, מחיצה), עם הסבב (`round_id` = ה-`session_id` של הדיווח), ה-`image_id`, ה-`index_xxh64` ומספר החתיכות של המחיצה. **איחוד בלבד** בתוך אותה כתיבה — דיווח ישן שהגיע באיחור אינו מוחק. היומן יכול רק לפגר אחרי הדיסק, לעולם לא להקדים אותו.
- **זהות של דיסק ביומן = המספר הסידורי והגודל**, כפי שה-hello האחרון של המכונה דיווח אותם (`net_devices.disks_json`). החריץ אינו חלק מהזהות. **תאומים אין להם יומן:** שני דיסקים באותה מכונה עם אותו serial ואותו גודל, או שתי מכונות שמדווחות על אותה זהות באותו סבב — היומן של הזהות נמחק, ועד סוף הסבב כל דיווח עליה נדחה.
- **כל כתיבה לדיסק, בכל מנוע, מאפסת יומן ישן שלו.** כל דיווח התקדמות של סבב שהתקבל — **גם בלי `durable`**, כלומר גם בכותב הישן ב-HTTP — הוא ראיה שהיעדים שבו נכתבים עכשיו, ולכן שורות יומן של אותם דיסקים מ**סבב אחר** נמחקות (`chunkledger.forget_others`). כך דיסק שנכתב מחדש אינו "ממשיך" לעולם מיומן של כתיבה קודמת. המשך של אותה כתיבה בסבב חדש (שלב 4) הוא העברה מפורשת של היומן לסבב החדש (`adopt`) **לפני** הדיווח הראשון שלו.
- **היומן אינו מכשיל דיווח.** כל חריגה בכתיבתו נרשמת ביומן השרת; התשובה לדיווח נשארת `ok: true`.
- **דיווח שאינו עקבי נדחה כולו** ליעד הזה, ונרשם ביומן השרת: מחיצה שאינה במניפסט, מחיצה שהאינדקס שלה עוד לא אומת (אין `readback_chunks` — אין מול מה לבדוק), טווח מחוץ ל-`[0, chunks)`, טווחים שאינם ממוינים, או דיסק שהמספר הסידורי או הגודל שלו אינם ידועים לשרת (**בלי serial וגודל אין יומן**). ההתקדמות עצמה מתקבלת כרגיל: יומן שנדחה אינו מכשיל כתיבה.
- נרשם רק לדיווח של **סבב** (`session_id`) שהתקבל (`ok: true`). דיווח של משימה (`task_id`) אינו נרשם עדיין.

### מה המגירה מחזיקה עכשיו — `targets[].have` (‏#3497, ‏#3568, פרוסה 2, **מצב צל**)

שדה **רשות** ביעד של דיווח התקדמות של **סבב**: `"have": [ { "part": 3, "ranges": [[0, 8811], [8815, 9000]] } ]`. **תמונת מצב ולא דלתא**: כל דיווח נושא את כל מה שהמגירה מחזיקה, והבא מחליף אותו. אין אישור מהשרת ואין `durable_seq`.

- **גבול תחתון, לא יותר:** הסוכן בונה אותו מ-`durable.<part>` (‏`have_json`, ‏`agent/lib/restore/chunkledger.sh`), כלומר מטווחי מצב ה-chunkcast: חתיכות שאומתו, נכתבו, ועברו flush שהצליח. חתיכה שנכתבה ועוד לא הוצפה אינה בו (שאלה פתוחה 1 במסמך התכנון הפנימי: האם "נכתבה" לפני flush מספיקה לתורם).
- **חסר = אין מידע, לא "ריק":** מחיצה עם יותר מ-`HAVE_MAX_RANGES` (‏128) טווחים, או שורה שאינה `<ראשונה>-<אחרונה>`, אינה נשלחת כלל, כי רשימה חתוכה הייתה טוענת לחורים שאינם. יעד בלי שום טווח אינו נושא את השדה.
- **בשרת** (‏`server/brain/havebook.py`, בזיכרון בלבד): נשמר לכל (סבב, מכונה, התקן, מחיצה). טווחים סגורים, ממוינים, בלי חפיפה, עד 128 למחיצה, מחיצה פעם אחת. שדה שאינו כזה נדחה **כולו ליעד הזה** ונרשם ביומן השרת (‏`WARNING`); מה שנשלח קודם נשאר, והדיווח עצמו נשאר `ok: true`. **אף אחד אינו קורא אותו עדיין**: פרוסה 3 מזינה אותו ל-`rarest.plan` לצד `choose`, בצל.
- **`targets[].backlog_bytes`** (‏#5026 של #3497, פרוסה 3ב, שדה **רשות** לצד `have`): מה שהמגירה עוד חייבת לדיסק שלה — בתים בתור הכתיבה או בכתיבה, ועוד תור המאמת וחתיכות שלמות שמחכות למקום. ‏`chunkcast recv` כותב `<state>.backlog` (שורה `<node> <bytes>` לכל יעד חי, ב-rename), ‏`chunk_backlog_tick` (‏`chunkledger.sh`) מעתיק לכל מגירה אחת לטיק, ו-`backlog_json` מוסיף אותו לדיווח. **חסר = לא ידוע, לעולם לא 0:** קובץ חסר, שורה שאינה מספר, יותר מ-2^40, יעד שנכשל, או מעבר שנגמר — אין שדה.
- **`targets[].backlog_bytes` (‏#3568, שדה רשות נוסף, צד השרת בלבד):** מספר שלם אי-שלילי, כמה כתיבה ממתינה למגירה אל הדיסק שלה (הסף `BACKLOG_MAX` של `rarest.py` כויל על המספר הזה). נשמר לכל (סבב, מכונה, התקן); ערך שאינו כזה נדחה בשמו והקודם נשאר. **חסר = `None` = לא תורם, לא "אפס".** הסוכן שולח אותו מאז #5026 (הפסקה הקודמת): המקור הוא `backlog_bytes` בתוך `chunkcast recv` (C), והוכחה שהכתיבה לא מואטת היא עבודת ברזל (`needs:metal`).
- **`backlog_bytes` (‏#3497, פרוסה 3א, הכרעה 10/12):** שדה **רשות** נוסף באותו יעד, מספר שלם 0..2^40: הבייטים שהמגירה עוד חייבת לדיסק שלה (המקבילה לאותו `backlog` שהסוכן שולח לשולח בהודעת TRF1). בלי השדה, `rarest.plan` פוסל כל תורם (`backlog_bytes is None`) והשורה `agree=` הייתה מודדת חוסר נתון ולא את הכלל. בשרת (`HaveBook.backlog`, בזיכרון, לכל סבב/מכונה/התקן): חסר = אין מידע (**`None`, לעולם לא 0**; 0 שנאמר הוא מגירה פנויה); ערך שאינו מספר שלם בטווח נדחה בשם ונרשם ביומן, והמספר הקודם נשאר; אינו תלוי ב-`have`. הסוכן שולח אותו מאז #5026 (הפסקה הקודמת: הקולט ב-C כותב את המספר לקובץ, ו-`progress.sh` נושא אותו).
  - **שתי הפסקאות הן אותו שדה JSON, `targets[].backlog_bytes`, ואותו מפתח בזיכרון של `HaveBook`** (שני PRs מימשו אותו במקביל; אין שני שדות ואין התנגשות מפתח). ההבדל בקוד בלבד: `HaveBook.backlog()` (#3568) מחזיר `int | None`, ו-`HaveBook.backlog_aged()` (#3497) מחזיר `(בייטים, גיל) | None`. התקרה 2^40 ודחיית ערך פגום חלות על שניהם.
- סוכן ישן אינו שולח אותו, ושרת ישן מתעלם ממנו. `schema` נשאר 1.

### סדר הדיווחים — `boot_id` ו-`seq` (‏#3331, אינווריאנט I14 של המוח)

שני שדות **רשות** בכל דיווח התקדמות (סבב ומשימה כאחד), ברמה העליונה:

| שדה | משמעות | חסר = |
|---|---|---|
| `boot_id` | מזהה האתחול של הקרנל (‏`/proc/sys/kernel/random/boot_id`) — אותה צורה כמו ב-hello: UUID באותיות קטנות, ‏36 תווים | "לא ידוע": סוכן שלפני #3331, או מזהה שלא נקרא |
| `seq` | מספר שלם, ‏1 עד 10¹⁰: **מאיות שנייה מאז האתחול** (‏`/proc/uptime`). עולה עם כל דיווח באותו אתחול | כמו `boot_id` |

דיווח שהתעכב ברשת (או נשלח שוב אחרי אתחול) היה מגיע אחרי דיווח חדש ממנו, מחזיר את המצב והיומן אחורה, ומרענן את `session_members.updated_at` — שהמוח (K1) קורא כראיית חיים. לכן **השרת מחזיק לכל מכונה את `(boot_id, seq)` האחרון שהתקבל** (‏`server/agent/reportorder.py`) ו**זורק דיווח ישן ממנו**:

- אותו `boot_id` ו-`seq` **קטן** ממה שנקלט ← ישן. אותו `seq` בדיוק מתקבל (שליחה חוזרת אחרי תשובה שאבדה: אינה מחזירה דבר אחורה, והיומן הוא איחוד).
- `boot_id` של **אתחול קודם** של אותה מכונה (השרת זוכר את 8 האחרונים) ← ישן, גם אם ה-`seq` שלו גדול.
- `boot_id` שלא נראה ← אתחול חדש: מתקבל, והקודם יוצא משימוש.
- **דיווח ישן נרשם ונזרק לפני `reports.ingest`**: הוא לא נוגע ב-`session_members` (מצב, בייטים, `updated_at`), לא ביומן החתיכות ולא ב-`progress_seen`. התשובה `{"ok": true, "stale": true}` — `ok`, כי הדיווח הוחלף בחדש ממנו ואין מה לשלוח שוב (`report_final` לא יחזור עליו); בלי `durable_seq`, ולכן הסוכן אינו מסמן דבר כמאושר. שורת `WARNING` ביומן השרת (‏`imagesrv.reportorder`).
- **בלי השדות** (סוכן ישן) **או עם שדות שאי אפשר לקרוא** (‏`boot_id` שאינו בצורת הקרנל, ‏`seq` שאינו שלם חיובי, שדה אחד בלי השני): הדיווח **מתקבל כמו קודם** ונרשם "בלי `(boot_id, seq)`" (שורת `INFO`, פעם אחת לכל מכונה). דיווח שאי אפשר לסדר אינו "חדש" (עיקרון 5): הוא אינו מעדכן מה שהשרת זוכר. הוא גם אינו נזרק, כי מכונה שדיווחיה נזרקים בגלל באג בשדה נראית מתה.
- **הבסיס מתעדכן רק אחרי שהדיווח התקבל** (`ok: true`). דיווח שנדחה (אסימון שגוי, סבב סגור, מכונה שאינה חברה) לא מזיז אותו, אחרת מי ששולח `seq` ענק היה גורם לדיווחים אמיתיים להיזרק.
- **הבסיס בזיכרון בלבד** (כמו `durable_seq`; בלי שינוי סכמה). שרת שאותחל אינו יודע מה קיבל, והדיווח הראשון אחרי העלייה הוא הבסיס. הסיכון ("דיווח ישן מיד אחרי העלייה") סגור ל-K2 בחלון החסד של השרת (‏KT5, #3330).

**למה `seq` הוא ה-uptime ולא מונה בקובץ:** מונה ב-`$RUN_DIR` מתחיל מ-1 כשהספרייה נמחקת או שהסוכן מופעל מחדש באותו אתחול, וכל דיווח אחריו היה נראה לשרת **ישן** — מכונה חיה שנזרקת בשקט. ה-uptime רק עולה, לא צריך מצב, ושני דיווחים אינם נבנים באותה מאית שנייה. הסוכן (‏`agent/lib/core/reportseq.sh`, נקרא מ-`machine_extra_json`) אינו ממציא ערך: בלי `boot_id` בצורת הקרנל או בלי uptime הוא שולח את הדיווח **בלי** השדות.

**מחוץ להיקף (‏#3331):** הודעת הבקרה של מנוע החתיכות (`chunk-pass`, סעיף 7), דיווח `held`, וה-hello (נושא `boot_id` משלו, לאתחול ולא לסדר). `chunk-pass` נוגע בקוד שאחרים עובדים עליו (`chunksend.py`), ותשובתו נושאת פעולה, ולכן זריקה שלו דורשת תיאום.

### דיווח held (‏#2031)

משכפל שמחזיק את התוצאות עד "כבה" (‏#2024, ‏`end_countdown` — סעיף 13, "סוף משימה של משכפל") אינו שולח hello — בכוונה, ראו שם. במקומו, כל `HELD_BEAT_S` (‏15ש' — תקרת ה-polling בהמתנה, ‏`POLL_MAX`) **בלי סבב ובלי משימה**:

```json
{ "mac": "b4:2e:99:07:1a:c4", "state": "held",
  "problems": [ { "disk": "sdb", "level": "r", "reason": "הכתיבה נכשלה" } ] }
```

‏`problems` — שורות `$RUN_DIR/end.problems` (‏`<disk>|<r|o>|<reason>`); קובץ שאינו נקרא = `[]`. השרת (‏`server/agent/held.py`): ‏`mac` שאינו נקרא → ‏`400` `bad_mac`; מכונה לא רשומה → ‏`403` `unknown_machine` (ושום שורה לא נוצרת); זהות המכונה נבדקת כמו בכל דיווח. פריט פגום נזנח (עד 16 פריטים, סיבה עד 300 תווים). נרשם ב-`net_devices.held_at`/`held_json` (בחניקת #136) **וב-`progress_seen`** ("מחובר" במוניטור) — **לעולם לא ב-`last_seen`** ולא ב-`session_members`: המשכפל אינו מצטרף לגל ואינו "נראה" ל-#1721, ולכן גל שממתין לו מעיר אותו לשווא עד התקרה ונכשל **בשמו**, עם הסיבה "דלוק ומחכה ללחיצה על 'כבה'" במקום "לבדוק חשמל ו-WoL". התשובה `{"ok": true}`, ועם `power_action` כשיש בקשה מהקונסולה (סעיף 3 — נמסרת פעם אחת, ו-`held` מתנקה); הסוכן שומר אותה ב-`power.resp` (כמו `attended_keep`) ולולאת ההחזקה מבצעת (‏`attended_power_check`). הסוכן אינו מנסה שוב מהר יותר כשדיווח נכשל.

### כללים

- **`mac` מנורמל בשרת** — שלוש הווריאציות של סעיף 6 (`B4:2E:99…` / `b4-2e-99…` / `b42e99…`) מגיעות לאותה שורה, כמו ב-hello וב-פתיחת המשיכה. ‏`session_members.mac` ו-`tasks.mac` קנוניים לפי הסכימה, והשוואה גולמית מולם החזירה `not_member` על מכונה שכן חברה — והגל שלה לא נסגר (‏#108).
- **שגיאות**: `bad_report` (400 — חסר `session_id`/`task_id`, ‏`mac` או `targets`), `bad_mac` (400 — יש `mac` ואי אפשר לקרוא אותו), `not_member` (400 — המזהה נקרא, ואין לו שורה בסבב או במשימה). ‏`bad_mac` ו-`not_member` **אינם** אותו מצב: "לא הצלחנו לקרוא את המזהה" אינה טענה על חברוּת (עיקרון 5). דיווח ממי שנקרא ואינו חבר נרשם ביומן כ-`report_from_nonmember`, עם הצורה הקנונית **ועם הצורה שנשלחה** כשהן נבדלות.
- **דיווח על משימה (`task_id`) דורש את אסימון המשימה** (‏#855) — הכותרת `X-Imagesrv-Task-Token` עם ה-`token` שהגיע ב-hello (סעיף 3), בדיוק כמו ההעלאה. משימה **פתוחה** שהדיווח עליה הגיע בלי כותרת, או עם אסימון שאינו שלה → **‏403** עם `bad_token`, היומן רושם `task_token_refused`, והמשימה אינה משתנה. עד #855 `task_id` (‏65,536 ערכים) ו-MAC (מתפרסם ב-ARP) הספיקו לדיווח `failed` שהרג קליטה חיה ממכונה אחרת בוילן. **הסדר מכוון:** משימה שכבר נסגרה עונה `not_open` (200) גם בלי אסימון — זה מה ש-`report_final` מקבל אחרי שהמניפסט סגר את המשימה, ואסור שייהפך לסירוב. דיווח **סבב** (`session_id`) אינו דורש אסימון — לסבב אין כזה; מה שמגן עליו הוא **זהות המכונה** (סעיף 21). **סוכן ישן** שאינו שולח את הכותרת מקבל 403 על כל דיווח קליטה, והקליטה שלו תיראה בקונסולה כתקועה ב-`pending`: שרת ו-initrd נפרסים **יחד** (כמו #846).
- **זהות המכונה נבדקת לפני הדיווח, בסבב ובמשימה כאחד** (‏#855, סעיף 21): כתובת המקור של הבקשה חייבת להתאים לחכירת ה-DHCP של ה-`mac` שבגוף. אי-התאמה → **‏403** `identity_refused`; אין חכירה / אין קובץ → **‏403** `identity_unverifiable`. הבדיקה רצה רק כשיש `mac` שנקרא — `bad_mac` נשאר 400 (‏"לא הצלחנו לקרוא את המזהה" קודם ל"המזהה אינו תואם"). לקליטה זה שומר **שני**, לצד האסימון: אסימון נכון מכתובת זרה מסורב.
- **`targets` הוא מערך** גם כשיש יעד אחד. מחשב שיכפול מדווח 2-3.
- **יעד שנכשל בכתיבה נושא את הראיה, לא סימון** (‏#874; ‏#845 — הסימון
  על הדיסק — **נפסל** בהכרעת נדב 16/09, והוסר). ליעד
  ‏`failed` שהכשל נקבע עליו **עכשיו** (‏`fail_written_target` ב-`failmark.sh`)
  הסוכן מצרף: **`serial`** ו-**`port`** (כמו ב-hello, סעיף 2 — הזהות, כי
  אותיות `sd*` מתחלפות בין אתחולים), **`ata_port`** (ה-N של `ata<N>` ב-sysfs,
  לקריאה מול dmesg), ו-**`ata_log`** — עד 40 שורות `dmesg` של אותו פורט
  (‏`ata<N>` / `I/O error, dev <dev>`) מאז שהיעד אותחל (‏`target_init`
  רושם את ה-uptime), כמות שהן. **40 הראשונות מה-`exception Emask` (או
  `I/O error, dev`) הראשון, לא האחרונות** (‏#890, נמדד על ברזל 16/09: הראיה
  — ‏SError, הפקודות שנכשלו — יושבת בראש הרצף, ו-`tail` מחק אותה); בלי
  exception — 40 הראשונות בחלון. הרעש שאחרי כל איפוס קו מושמט: ‏`ACPI cmd …
  filtered out`, ‏`SATA link up`, ‏`configured for UDMA`, ‏`EH complete`.
  **הסוכן אינו מסווג** — השרת עושה זאת
  במקום אחד (‏`server/disks/ata_cause.py`), בסדר הזה: ‏`Operation not permitted` /
  `Read-only file system` (‏EPERM/EROFS של הכתיבה עצמה — ההתקן לקריאה בלבד;
  ‏#1742, D6 18/10) → **`readonly`**, לפני כל סימן קו או דיסק; ‏`ATA bus error` / `10B8B` / `Handshk`
  / `ICRC` / `limiting SATA link speed` / `interface fatal error` → **`cable`**;
  ‏`UNC` / `media error` / `ABRT` **בלי** אף סימן קו →
  **`disk`**; בלי אף אחד מאלה, ראיה חיובית לשליפת המגירה (נדב 17/10) →
  **`removed`**: ה-`error` של הסוכן אומר "הכונן נעלם מהמערכת" (‏`/sys/block/<d>`
  נעלם), דגל `DevExch` ב-SError (‏hot-unplug), או `device offline error` /
  "הקרנל סימן את הכונן offline" **בלי** `exception Emask` (דיסק שגווע עובר
  קודם טיפול שגיאות של ATA). הסיווג קורא גם את `error` — סוכן לפני #1602 לא
  שמר את שורת ה-offline ב-`ata_log`. בלי אף סימן קרנל, ה-`error` של הסוכן אומר
  "השרת לא ענה במשך N שניות" (תקרת ההמתנה של המקלט, `chunkrecv.sh`) →
  **`network`** (#3844): הרשת נפלה, לא הדיסק — כמו `removed` אינו צובע את הדיסק
  (`disk_failures.quiet`), ו-K9 אומר `NETWORK`. אחרת **`unclassified`** (עיקרון 5 — לא
  לנחש). ‏`Read log …
  failed` **לבדו אינו סימן**: הקרנל מדפיס אותו אחרי כל איפוס קו, והוא מה
  שסיווג את הכבל הידוע כ"דיסק" (‏#890). התוצאה נרשמת
  **פעם אחת** ליעד (הדיווח חוזר כל 2 שניות) בטבלת `disk_failures`
  (‏`session_id, mac, dev, serial, port, ata_port, at, cause, error, ata_log,
  cleared_at`), נענית ב-hello (סעיף 3, `disk_failures`), ומוצגת בקונסולה
  ("דיסקים אדומים", מסך המחשבים) עם "נקה". יעד `failed` **בלי** `ata_log`
  (סוכן ישן, או כשל לפני שהטבלה נכתבה — אין ראיה על הקו) אינו נרשם.
  ‏`schema` נשאר 1: שדות אופציונליים שסוכן ישן אינו שולח.
- **`state` לכל יעד בנפרד** — זה מה שמאפשר לכונן אחד להיכשל בלי להפיל את השאר. הסקריפט עם הבידוד חייב לדווח ככה.
- **`targets[].drivers`** (‏#1269) — תוצאת הנחת הדרייברים על **המגירה הזו**
  של מחשב שיכפול, באותה צורה בדיוק כמו `drivers` העליון (להלן) — ‏`staged` /
  ‏`skipped` (‏`reason`: ‏`not_windows`, או **`no_model`** — השרת אומר שלא
  נבחר דגם לחריץ) / ‏`failed` (‏`error`). ‏`no_match` אינו מגיע ממגירה: דגם
  שנבחר ושאין לו חבילה בשרת הוא **`failed`** ("the server has no driver
  package for the chosen model"), כי מישהו ביקש דרייברים והם לא הונחו
  (עיקרון 1: השחזור עצמו `done`). הסוכן כותב אותו ב-`targets/<dev>/drivers.json`
  ו-`build_progress` מצרף. השרת מעביר אותו דרך `well_formed_drivers` ב-ingest:
  פגום — נזנח מהיעד ואינו נשמר ב-`targets_json`. **שדה חסר = השלב לא רץ על
  המגירה.** ‏`drivers` העליון נשאר של תחנה בודדת (‏#720) ואינו נשלח ממגירה.
- **`readback`, `readback_reason` — אימות קריאה חוזרת מהדיסק** (‏#1805, ‏#1864 — הכרעת נדב 20/10, אופציונליים): אחרי שכל המחיצות של היעד נכתבו ולפני `finish_grow` (ההרחבה משנה את מה שעל הדיסק), בכל מסלול — סבב/משיכה (`run_restore_drawers`), תחנה ו"שחזור לדיסק הזה" (`run_restore`), הפצה ישירה (המשכפלים בסבב), ושיכפול מקומי (`lc_finish`, מול דיסק המקור) — הסוכן (`agent/lib/restore/readback.sh`, ‏`readbacklc.sh`): **(1)** fsync על הדיסק (`dd conv=fsync`, בלי לכתוב — המטמון של הכונן), ‏`blockdev --flushbufs` על הדיסק ועל כל צומת מחיצה — כל קוד יציאה נבדק (CLR-03) — דיסק המקור של שיכפול מקומי אינו נשטף ואינו נפתח לכתיבה (#1466); **(2)** ‏`partclone.<fs> -c -s <מחיצה>` נותן את הכותרת ואת מפת הסיביות של מערכת הקבצים **שנכתבה**, ו-`fanout --readback -x` קורא את הבלוקים שבה ב-`O_DIRECT` ומדפיס `c <מספר> <16 hex>` לכל חתיכה ו-`n <חתיכות> <בייטים>` בסוף; ‏`partclone.dd` — `fanout --readback -x <מחיצה> <readback_bytes>`; **(3)** **המצב** (`readback_mode` שהשרת מוסיף למניפסט שהסוכן מושך, מההגדרה `readback_full`; בשיכפול מקומי — מתשובת ה-hello האחרונה; ‏**#2218 (03/11): מניפסט חי של הפצה ישירה מוגש תמיד `full`** — לאימג' חי אין רשימה בשרת, וההשוואה היא מול `readback_xxh64` שמעבר 1 של מחשב הבנייה שם בו; כשההגדרה היא מדגם השרת רושם ביומן `readback_mode_switched`): **`sample` (ברירת המחדל)** — ‏`-s <זרע> 50`: החתיכה הראשונה, האמצעית והאחרונה, והשאר נבחרות ב-splitmix64(זרע) עד 5% — **רק הבלוקים שלהן נקראים**; הזרע נבחר בסוכן ונרשם ביומן (אותו זרע = אותן חתיכות). הסוכן מוריד את רשימת השרת (`GET /api/v1/images/<id>/readback/<index>`), בודק ש-XXH64 שלה = `readback_xxh64` ושמספר השורות = `readback_chunks`, ומשווה כל חתיכה שנבחרה לשורה שלה. **`full`** — כל החתיכות, ‏XXH64 של הרשימה שנבנתה = `readback_xxh64` (בלי להוריד). בשיכפול מקומי המקור נקרא באותו מצב ובאותו זרע, והשורות של כל יעד חייבות להיות של המקור. כל היעדים של המכונה במקביל (תקרה `WAIT_READBACK_S`, ‏7200ש' ליעד, ‏waits.sh). היעד ב-`state: verifying` בזמן הזה. ‏**`readback`**: ‏`verified` — **כל** החתיכות תאמו (אומת במלואו); ‏**`sampled`** — החתיכות שנבחרו תאמו: **"נבדק במדגם"**, לעולם לא "אומת" (‏`readback_reason`: כמה מתוך כמה לכל מחיצה); ‏`unverified` — אין רשימה (טרם גובבה, הורדה שנכשלה או שאינה של המניפסט, הפצה ישירה שבמניפסט החי שלה אין `readback_xxh64`): היעד `done` **ואומר "לא אומת"** — שורה כתומה בקונסולה (`readbackLine`). **‏#1907 (הכרעת נדב 22/10):** רשימה שלא ירדה (או שאינה של המניפסט) מורדת שוב — עד `RB_LIST_TRIES` (‏4) ניסיונות, `RB_LIST_PAUSE_S` (‏5ש') ביניהם, ואין ניסיון חדש אחרי `RB_LIST_WAIT_S` (‏60ש') מתחילת התוכנית של הגל (כל ניסיון חסום ב-`--max-time`/`--retry` של `http_get`). אם עדיין לא ירדה — היעד `done`, ‏`readback: "unverified"` **ו-`readback_why: "list_not_fetched"`** (שדה אופציונלי; חסר = כל סיבה אחרת). הסבב אינו נכשל. השרת מעביר אותו ל-`drawer_list[].readback_why` (רק הערך הזה, אחרת `null`) ורושם ביומן `readback_list_not_fetched` (חומרה `warn`, פעם אחת עם המעבר הטרמינלי, עם שם החריץ); הקונסולה אומרת "הושלם · לא נבדק — רשימת הבדיקה לא הורדה" בכתום (`readbackLine`; עד #2987 "לא אומת — הרשימה לא הורדה"), והגואי של מחשב השיכפול מקבל רשומה `drawer_rb=<dev>|list_not_fetched` אחרי ה-`drawer=` שלה (`clonergui.sh`) ואומר בשורה הכתומה "הושלם · לא אומת — הרשימה לא הורדה". **כשל** אינו ערך של השדה אלא `state: failed` ו-`error`: "מחיצה N: האימות אחרי הכתיבה נכשל — הדיסק לא שמר את מה שנכתב" (במדגם: "(חתיכה K של 4MiB מתוך M)"; מפה שונה: "(מפת הבלוקים בדיסק: X בייט, באימג': Y)"), או "האימות אחרי הכתיבה לא רץ — אין ראיה שהדיסק שמר את מה שנכתב — <למה>" (ריקון מטמון שנכשל, מפה שלא נקראה, קריאה שנשברה, תקרה) — **שניהם מכשילים את המגירה** (עיקרון 5), עם ראיית ATA ומחיקת ה-GPT של מגירה. השדה חסר = לא דווח. השרת מעביר אותם ל-`drawers[]` של החדר (`readback` רק `verified`/`sampled`/`unverified`, אחרת `null`). **‏#2996/#2633:** הגואי של מחשב הבנייה מקבל אותם ב-`room_drawer_rb=<machine-index>|<serial>|<verdict>|<why>` (אחרי ה-`room_drawer=` של המגירה, `guistate.sh`; `why` = ‏`list_not_fetched` או ריק), ושורת המגירה ב-`done` אומרת את אותן מילים כמו מסך המשכפל — ‏"הושלם · נבדק" / "הושלם · נבדק במדגם" / "הושלם · לא אומת" בכתום; בלי רשומה, או עם מילה שאינה אחת משלוש — "הושלם" בלבד, בלי טענה על בדיקה. **ההגדרה** `readback_full` (‏`POST /api/console/settings`, מנהל בלבד): ‏`true`/`false` בלבד (מחרוזת או JSON boolean), כל ערך אחר — 400 "אימות מלא אחרי הכתיבה: true או false" לפני שנכתב דבר (#1794); ב-`GET` — הערך שבתוקף (`false` כשלא נקבע). בעמוד ההגדרות: "אימות מלא אחרי הכתיבה" עם "אימות מלא מוסיף כ-5 דק' לסבב של 4 מגירות". ‏`readback_mode` נכלל גם בתשובת ה-hello. ‏`schema` נשאר 1.
- **`readback_failed_chunks` — החתיכות שנכשלו באימות** (#3064, K4; אופציונלי; הסוכן שולח אותו מ-#3287 — S63 בקטלוג
  המוח). רשימה של `{"partition": <מספר המחיצה במניפסט>, "chunk_index": <אינדקס החתיכה בתוך המחיצה, מ-0>}`, שני מספרים שלמים
  לא שליליים (`bool` אינו מספר). כל רשומה טוענת שהחתיכה **נקראה ולא תאמה**. השרת שומר אותו ב-`targets_json` כמו שהוא, והקורא
  היחיד הוא המוח (`server/brain/integrity.py`): אותה `(partition, chunk_index)` בשני סידוריים שונים באותו גל = כשל מקור. רשימה
  ריקה אינה "אומת" (רק `readback` אומר זאת), ושדה פגום = "לא ניתן לאמת", לעולם לא "אין כשל". השדה חסר = לא דווח.
  **מה הסוכן שולח (#3287, `agent/lib/restore/rbchunks.sh`):** **רשימה ריקה `[]`** רק אחרי השוואה שעברה — `readback` הוא
  `verified` או `sampled`. **רשימה מלאה** ביעד שנכשל באימות כשאפשר לנקוב בחתיכות: **במדגם**, כל החתיכות שנבחרו ולא תאמו (לא רק
  הראשונה, שמופיעה ב-`error`); **במצב full** ה-XXH64 של הרשימה כולה לא תאם, ואז בלבד הסוכן מוריד את רשימת השרת (`GET
  /api/v1/images/<id>/readback/<index>`, נבדקת מול `readback_xxh64` ו-`readback_chunks` של המניפסט) ומשווה חתיכה מול חתיכה.
  **השדה לא נשלח** כשהבדיקה לא רצה או רצה חלקית ("לא רץ": ריקון מטמון, מפה שלא נקראה, קריאה שנשברה, תקרה), כשהמפה בדיסק שונה,
  כשהדיסק לא החזיר את הבייטים, כשרשימת full לא ירדה, וכשאין מול מה להשוות (`unverified`). **הגבול:** לכל היותר `RB_BAD_MAX`
  (‏64) חתיכות, הנמוכות; ביומן הסוכן — כמה לא תאמו בסך הכול. **רק המחיצה הראשונה שנכשלה** — האימות נעצר בה, כמו קודם.
  פסק הדין של היעד וה-`error` לא השתנו. בשיכפול מקומי (`readbacklc.sh`, ‏`readbackinline.sh`) נשלח רק `[]` אחרי השוואה שעברה — חתיכות אינן נקובות בכשל.
- **`readback_first_bad_offset` — ההיסט הראשון שלא תאם** (#3287, S63; אופציונלי, תצוגה ואבחון בלבד — **אף קוד בשרת אינו קורא
  אותו**). `{"partition": P, "offset": B}`, נשלח רק לצד `readback_failed_chunks` לא ריק: החתיכה הנמוכה שבו, `B` = `chunk_index` ×
  4194304 — בייט **בזרם הקריאה החוזרת של המחיצה** (הבלוקים שבשימוש לפי הסדר, כמו ש-`fanout --readback` חותך אותם), **לא** היסט
  בדיסק. השדה חסר = לא דווח.
- **`note` — הערה על יעד שהושלם** (‏#3167, הכרעת נדב 14/11; אופציונלי): משפט למפעיל על יעד `done` שאינו בעיה — היום רק שם המחשב שנכתב לאימג' שלא כובה נקי (סעיף 5, ‏`hive_dirty`). הסוכן שולח אותו מ-`targets/<dev>/note` (‏`target_extra_json`, ‏`datareport.sh`), ו-`target_init` מוחק אותו. **אינו `error`**: לא כתום, לא עוצר את הכיבוי של סוף הסבב (‏`end_problem`), והצפצוף הוא של הצלחה. השרת מעביר אותו ל-`drawer_list[].note` של `GET /room` (רק ליעד `done`, מחרוזת לא ריקה, אחרת `null`) ורושם ביומן `target_note` (חומרה `info`, פעם אחת עם המעבר הטרמינלי, עם שם החריץ). **בקונסולה** — שורה אפורה בכרטיס המשכפל, והמגירה נשארת ירוקה. **בגואי** של מחשב השיכפול — רשומה `drawer_note=<dev>|<text>` אחרי ה-`drawer=` שלה (‏`clonergui.sh`), והשורה הירוקה אומרת את ההערה אחרי הסטטוס ("אומת — זהה לאימג׳ · <הערה>"), באפור, עד שתי שורות.
- **`error_short` — המשפט למפעיל** (‏#2987, הכרעת נדב 12/11, מוקאפ `06-bay-states`/`05-done-shared`; אופציונלי). לכל יעד שיש לו `error`, הסוכן (‏`op_say`, ‏`agent/lib/core/opsay.sh`) שולח לצדו משפט קצר: מה קרה, עד כמה הכתיבה הגיעה, ומה לעשות — **בלי** `/dev`, ‏host, ‏RAID, מדיניות חשמל או שם אלגוריתם. דוגמאות: "הדיסק נעלם באמצע הכתיבה (74%). בדקו שהמגירה סגורה והכבל מחובר, וכתבו אותו שוב בגל הבא." · "לא ניתן לקרוא את סוף הדיסק — לא נכתב. בדקו דיסק, כבל או מגירה." **`error` לא השתנה** — הוא האבחון המלא (שורת הקרנל, המחיצה, ‏rc, ‏`/dev`, ‏`host5=…`), והוא שנשמר, שנכנס ליומן, שמופיע בריחוף על הדיסק בקונסולה (‏`diskTitle`) ושממנו `server/disks/ata_cause.py` מסווג. ההשערה "ייתכן שהכונן נרדם" (מדיניות ה-SATA, ‏#1827) נכתבת ל-`error` **רק כשאין סימן לשליפה** בפורט (‏`drawer_port_gone`: ‏DevExch, או link down בלי link up), ולעולם לא ל-`error_short`. השרת מעביר את השדה ל-`drawer_list[].error_short` של `GET /room` (מחרוזת לא ריקה, אחרת `null` = סוכן ישן — הקונסולה מתרגמת את `error` כמו קודם, ‏`drawerErrorText`). **בקונסולה** כרטיס המשכפל אומר שורה לכל דיסק אדום — "דיסק 1 — <המשפט>" — ולא פסקה אחת מחוברת ב-";", והתגית סופרת: "דיסק אדום" / "2 דיסקים אדומים" (גם בכרטיס של "מחשבי שיכפול"). **בגואי** של מחשב השיכפול שדה 6 של `drawer=` של מגירה `failed` הוא המשפט הזה (‏`clonergui.sh`; במצבים אחרים — `error` כמו שהוא), וכך גם שדה 7 של `lc_tgt=` בשיכפול מקומי (בלי "בגל הבא"), ושדה 6 של `drawer=` שמחשב הבנייה בונה מהחדר בהפצה ישירה (‏`directgui.sh`). **שורות הבדיקה אחרי הכתיבה בקונסולה** (‏`readbackLine`) עברו לנוסח המוקאפ: "הושלם · נבדק במדגם", "הושלם · נבדק במלואו", "הושלם · לא נבדק — הבדיקה אחרי הכתיבה לא רצה", ו-"הושלם · לא נבדק — רשימת הבדיקה לא הורדה" (‏`list_not_fetched`); ההסבר הארוך — בריחוף.
- **`stall`, `stall_s`, `stall_limit_s` — מגירה שעומדת באמצע הכתיבה** (‏#2988, הכרעת נדב 12/11; אופציונליים, **תצוגה בלבד**). עד כה דיסק שנשלף או כבל רשת שנותק השאירו את המגירה על "כותב" עם המהירות האחרונה כ-30 שניות, עד שהגיע הכשל. **ההמתנות עצמן לא השתנו** — ההכרעה נשארת אצל הראיה של הקרנל (‏`drawer_watch`), אצל ההוצאות של fanout (‏45 ש' של זרם עצור, ‏#1796; ‏120 ש' בלי התקדמות, ‏#674; עד 18/11: 150) ואצל `WAIT_STREAM_STALL_S` של הזרם. ‏`drawer_stall_tick` (‏`agent/lib/restore/stall.sh`) רץ בכל סיבוב של `drawer_watch` (~1 ש') ובודק מתי המונה של כל מגירה שכותבת זז לאחרונה (‏`targets/<dev>/stall.mv`) ומתי זז המונה של הזרם עצמו (‏`bytes.raw`, ‏`$RUN_DIR/stall.src`). מגירה שלא זזה `STALL_SHOW_S` (‏3) שניות מקבלת `targets/<dev>/stall` = `"<kind> <epoch של הבייט האחרון> <limit>"`, **רק על ראיה**: ‏**`waiting_disk`** — הזרם המשיך להגיע לפחות `STALL_GAP_S` (‏2) שניות אחרי שהמגירה הפסיקה לקבל בייטים (fanout מזין את השכנות עד שהטבעת שלה מתמלאת); ‏**`waiting_net`** — לאף כרטיס רשת אין carrier (כבל נשלף), או שהזרם עצמו עצר לא אחרי המגירה ואף שכנה אינה `waiting_disk` (טבעת מלאה של שכנה עוצרת גם את הזרם — היא זו שנקראת בשמה, השאר לא). כשאף אחד מהשניים עוד לא ברור — כלום. לא נבדק: ההמתנה לבייט הראשון של המחיצה, הזמן אחרי סוף הזרם (`source.rc`), ושיכפול מקומי (שלב `copying`/`shrinking`/`verifying`, ‏lccopy.sh — המתנות משלו). ‏**`limit`** = המאוחר ביותר שבו הסוכן מכריע לפי כלל שהוא מחזיק: לרשת `WAIT_STREAM_STALL_S` (‏120 כברירת מחדל, או `drawer_net_wait_seconds`, ‏timing.sh; עד 18/11: 300, או `lost_wait_seconds`+120), לדיסק `FANOUT_STALL_EVICT_MS`/1000 (‏120 כברירת מחדל, או `drawer_disk_wait_seconds`, ‏`agent/lib/restore/stall.sh:_stall_set`) — הראיה של הקרנל או ה-45 ש' של fanout מגיעות בדרך כלל קודם. **בלוג:** כניסה ("sdb: no bytes for 3s -- waiting_disk (shown now; …)"), ו**זרימה שחזרה נרשמת כהפרעה שהתאוששה** ("sdb: the bytes moved again after 9s (waiting_net) -- a disruption that recovered"); מגירה שנכשלה או זרם שהסתיים — "stood still Ns (<kind>), then failed". **על החוט** (‏`build_progress` → `target_extra_json`, ‏datareport.sh): ‏`"stall":"waiting_disk"|"waiting_net"`, ‏`"stall_s":<שניות מאז הבייט האחרון של המגירה>`, ‏`"stall_limit_s":<מספר>|null` — רק על יעד `writing` שעומד; זז = השדות חסרים. השרת (‏`_stall`, ‏`server/rounds/room.py`) מעביר אותם ל-`drawer_list[]` רק על `state: writing`, מילה מוכרת ו-`stall_s` שלם לא שלילי — אחרת שלושתם `null` (לעולם לא "ממתין" בלי ראיה). **בקונסולה** (‏`stallText`): פס כתום ושורה "ממתין לדיסק… הכתיבה עומדת N ש' · ייכשל אחרי <limit> ש'" / "הרשת נותקה — ממתין (עד <limit> ש') · הדיסק לא נמחק" (בלי `limit` — בלי מספר). **בגואי** רשומה אחרי `drawer=`: ‏`drawer_stall=<dev>|<waiting_disk|waiting_net>|<שניות>|<limit, ריק = אין>` (‏`clonergui.sh`, ומחשב הבנייה בהפצה ישירה מ-`drawer_list[]` של החדר, ‏`directgui.sh`). אין רשומה = המגירה זזה. כשיש רשומה, שדות 7–8 של אותה `drawer=` (קצב, זמן שנותר) הם `0`/`-1` מיד — "עומד", נמדד, ולא המהירות האחרונה (עד כה רק אחרי `CLONER_STALL_S`=10, ‏#2055). ‏`net=lost` (‏#2067, בגל או בין מחיצות כשכבל נקרא מנותק — **בטיק הבא, בלי `NETLOST_AFTER_S`** (‏#4647, #4649, הכרעת נדב 02/12: carrier 0 בכל כרטיס שנקרא, ‏`stall.sh` `stream_cable_out`/`stream_cable_tick`, בסבב רשת בלבד: ‏state=writing, בלי העתקה מקומית, ‏`$RUN_DIR/chunk` קיים); כשהכבל בפנים החסד נשאר, ורק לבתים שעומדים (‏`NETLOST_AFTER_S`=30 והמנגינה). בין מחיצות/אחרי סוף המקור/לפני הבייט הראשון אין זרם לשפוט, ולכן `<epoch>` ריק — הרשומה אינה ממציאה בייט אחרון; ‏"חזרה" דורשת carrier 1 **וגם** תשובת שרת מאז. ‏`waiting_net` של מגירה מוצג שנייה אחרי הבייט האחרון כשהכבל נקרא מנותק והזרם לא זז באותו טיק (לא אחרי `STALL_SHOW_S`/`CHUNK_STALL_SHOW_S`); לדיסק אין carrier, והשערים נשארים. **דיסק שנשלף:** ‏`drawer_dead_reason` (`verdict.sh`) מכריע ‏`pulled` ברגע ש-`drawer_port_gone` אומר (‏DevExch, או link down בלי link up אחריו ובלי media error) — לא מחכה לשגיאת WRITE ולא להסרת הצומת מ-sysfs (ברזל D25 02/12: ‏0.7 ש' מהשליפה במקום 11.6). הצליל `pulled` והמילה `pulled` ב-`drawer=` (אפור, "ממתין להחזרה") מופיעים באותו טיק; "נכשל" וצליל הכישלון — רק בסוף החלון (`DRAWER_HOLD_S`). ‏`schema` נשאר 1. **גל חתיכות (‏#3336):** עד #3336 הרשומה לא נכתבה כלל בגל חתיכות — ‏`drawer_stall_tick` נקרא רק מתוך `drawer_watch`, שאינו רץ שם. עכשיו `chunk_watch` (‏`chunkwatch.sh`) קורא ל-`chunk_stall_tick` (‏`agent/lib/restore/chunkstall.sh`) בכל סיבוב, ושאר החוזה (השדות, הסוגים, הלוג, `drawer=`/`drawer_stall=`) זהה. מה שהשתנה הוא **המדדים**, כי `bytes.raw` בגל חתיכות הוא סימן "הגיע" ולא מונה: מונה המגירה = הבייטים **העמידים** שלה (‏`feed.bytes`, ‏`_chunk_counters`); מונה הזרם = דאטגרמות ה-UDP שהמכונה קיבלה (‏`InDatagrams` ב-`/proc/net/snmp`, נספרים רק בסיבוב שהביא `CHUNK_STALL_PKTS`=20 ומעלה — שידור מקרי אינו הזרם), ובמשיכה (‏HTTP) מספר החתיכות ש-`apply` לקח (‏`<state>.taken`, #3149) — ‏durable עומד בפלאש איטי. **התקרה שמוצגת היא זו שחלה בפועל:** לרשת `WAIT_STREAM_STALL_S` (‏`--stall-s` של `chunkcast`, ‏`speed-time` של curl); לדיסק `CHUNKCAST_WRITE_STALL_MS`/1000 (‏120, או `drawer_disk_wait_seconds`; עד 18/11: 150), ולא `FANOUT_STALL_EVICT_MS` (#3035). **מוצג אחרי `CHUNK_STALL_SHOW_S`=6** ולא 3: המונה העמיד זז פעם בפלאש (‏`--sync-ms 2000`), ו-3 שניות היו קוראות לכונן תקין בין שני פלאשים "ממתין לדיסק". **לא נשפט:** מגירה שמחזיקה את כל החתיכות של המחיצה (אין מה שמגיע לה), סיבוב שמצב `chunkcast` בו לא נקרא (עיקרון 5), השלמה ברקע (`drawerback.sh`), והמתנה לחתיכה הראשונה. הרשומות מתנקות בסוף כל מעבר. **לא נמדד על ברזל.** **תצוגה (הכרעת נדב 12/11, #2997; #3726):** הקונסולה מציגה **רק את הזמן שעבר** (`stall_s`): "ממתין לדיסק… הכתיבה עומדת N ש'" ו"הרשת נותקה — ממתין N ש' · הדיסק לא נמחק", בלי "ייכשל אחרי" ובלי "עד". ‏`stall_limit_s` נשאר בחוט וביומן ואינו מוצג.
- **`pulled` — מגירה שנשלפה והסבב עוד מחכה לה** (‏#3209; תצוגה בלבד). הסוכן (‏`drawer_back_json`, ‏#3288) שולח `"pulled": true` ליד יעד `failed` שהסבב מחכה לו, **רק כשהמכונה `writing`**; אחרי הכתיבה אין מי שמחכה, והיעד נכשל בסיבה שלו. השרת (‏`_pulled`, ‏`server/rounds/room.py`) מעביר ל-`drawer_list[]` את `pulled: true` רק כשיעד `failed`, הסוכן אמר `true` מפורש **והמכונה עצמה עוד `writing`** — אחרת `false` (לא "לא ידוע"). **`state` נשאר `failed`**: השרת, ההחלטות והקונסולה קוראים אותו. מחשב הבנייה בהפצה ישירה (‏`directgui.sh`) מצייר `failed` + `pulled` כמילה `pulled` של רשומת `drawer=` — אפור, "נשלף · ממתין להחזרה", כמו מסך המשכפל (‏#3270). מגירה שלא חזרה עד סוף הסבב: המכונה כבר אינה `writing`, ולכן `failed` אדום בשמה. `returned` ("הוחזר · ממתין להצטרפות") עדיין אינה מגיעה לשם: לשרת אין ראיה אחרת מ-`pulled` עצמו. **הקונסולה** (‏`drawerPulled(d)` ב-`console.js`: `state` = `failed` **ו-`pulled` = `true` בדיוק**) מציירת את אותה מגירה אפורה בכרטיס הסבב ובעמוד המכונה — תג "נשלף", פס אפור (`.bar.idle`) באחוז שנכתב, והשורה "נשלף · ממתין להחזרה"; בטבלת פס הייצור — תג `mut` "נשלף" באותה שורה; בלי מסגרת אדומה, בלי "דיסק אדום" בכרטיס המשכפל ובלי שורה ברשימת האדומים. שרת ישן (בלי השדה), `pulled: false` וכל ערך שאינו `true` מפורש — אדום "נכשל" כמו קודם; SMART אדום של אותו דיסק נשאר אדום.
- **`drawer=` שדה 3: `pulled` / `returned`** (‏#3270, הכרעת נדב 14/11, מסך מחשב השיכפול; **תצוגה בלבד**). מגירה שנשלפה באמצע הכתיבה כבר אינה מצוירת באדום "נכשל": השדה אומר **`pulled`** (‏`targets/<dev>/state` = `failed` עם הסמן `pulled`, בלי `foreign` ובלי `back_failed`; ‏`drawer_gui_word` ב-`agent/lib/restore/stall.sh`), ו-**`returned`** כשמגירה כלשהי מחזיקה כבר דיסק עם ה-serial והגודל שהיעד נקשר אליו (‏`bound`, בשם חדש גם כן). המסך מצייר אפור, מצב תהליך: מספר המגירה, הפס והנקודה באפור, הנקודה ושני הקווים שלידה נשארים, והתג ("נשלף" / "הוחזר") בגודל של "SMART תקין"; השורה "נשלף · ממתין להחזרה" / "הוחזר · ממתין להצטרפות" (ההצטרפות עצמה: #3181). אדום נשאר לכשל אמיתי, וגם לשליפה שהסבב הסתיים בלעדיה (‏`end_poweroff` קיים: היא נקראת "נכשל", ובלי `error` — "הדיסק נשלף ולא חזר בזמן"). **`targets/<dev>/state` לא השתנה** — השרת, הצפצוף, `drawer_back` ו-`drawer_hold` ממשיכים לקרוא `failed`. **מול `"pulled": true` שבדיווח ההתקדמות** (‏#3181, ‏`drawer_waits`/`drawer_back_json` ב-`drawerplug.sh`): אותו תנאי על אותם סמנים, **ואותו שער** (#3209): `pulled` / `returned` רק כש-`$RUN_DIR/state` = `writing`. אחרי הכתיבה (`drawer_back all`, ואז `verifying`) אין מי שמחפש את המגירה, ולכן היא `failed` — אדומה, עם הסיבה שלה — במסך ובחוט גם יחד; מצב שלא נקרא אינו `writing`. המסך אינו קורא את השדה שעל החוט: הוא קורא את `drawer=` שהסוכן בונה מאותם סמנים. ‏`schema` נשאר 1.
- **`plan_why` — הסיבה הקבועה לתוכנית שנדחתה** (‏#1212, הכרעת נדב 06/11, אופציונלי): ערך יחיד, `"windows_no_partition_guid"` — אימג' Windows (מחיצה בתפקיד `windows`, סוג Microsoft basic data; אותו כלל כמו `unique_guid_gate` בקליטה ו-`_image_os`) שלמחיצה כלשהי בו אין `unique_guid`, כלומר נקלט לפני ששמרנו את מזהי המחיצות. ‏`plan_preflight` (‏`agent/lib/restore/expand.sh`) דוחה אותו **לפני כל כתיבה** — לפני בדיקת הכתיבה, ה-TRIM, מחיקת ה-RAID ו-`sgdisk` (גם `--pretend`) — בתחנה, בכל מגירה של סבב (כולל הפצה ישירה) וב-`apply_gpt` (שיכפול מקומי). היעד `state: failed`, ו-`error` הוא ההודעה למפעיל: "האימג' נקלט לפני שמירת מזהי המחיצות — Windows לא יעלה ממנו. קלטו את האימג' מחדש. הדיסק לא שונה." ‏`plan_why` נשלח לצדה כדי שהסיבה תהיה ניתנת לזיהוי בלי לפרסר עברית. אימג' לינוקס בלי `unique_guid` משוחזר כמו קודם ("not checked" ביומן הסוכן). השדה חסר = כל סיבה אחרת, או שלא נדחה. השרת שומר אותו ב-`targets_json` כמו שהוא ואינו כותב אותו ליומן — ליומן מגיעה ההודעה העברית (‏`client_failed`), ולכן אין לו כלל תרגום ב-`journal_he_detail.py`; מי שיוסיף אירוע יומן עליו מוסיף גם את הכלל. ‏`schema` נשאר 1.
- **התקדמות הבדיקה אחרי הכתיבה — `fanout --readback -p`, `rb_prog`, `drawer_rbp=`, `rb_mode=`** (‏#2046, מוקאפ 11, הכרעת נדב 24/10: הפס הכחול של המגירה נשאר שלם, ירוק מתמלא מעליו מהצד שבו הפס מתחיל, עם אחוז). **תצוגה בלבד — שום פסק דין אינו נקרא ממנה** (עיקרון 5): היעדר הקובץ או קובץ שבור = אין פס, לעולם לא 0% ולא 100% מומצאים. **‏(1) המונה:** ‏`fanout --readback [-p <קובץ> <base> <total>] [-x …] <התקן> [<בייטים>]` — `-p` בא ראשון; הקובץ נדרס בשורה אחת `"<done> <total>\n"` לכל היותר כל 250ms (ובכתיבה מאולצת אחת בסוף, גם אחרי כשל: הבייט שאליו הבדיקה הגיעה), כש-`total` = בייטים של **כל** מחיצות הדיסק ו-`done` = `base` (המחיצות שלפני) + מה שהבדיקה עברה במחיצה הזו; חתיכה שהמדגם לא בחר נספרת כעברה (לא נקראה), ולכן במדגם הפס רץ מהר דרך מה שלא נבחר. `base`/`total` שאינם ספרות (גם `-5`) או `total` 0 = שימוש שגוי (rc 2); קובץ שאי אפשר לכתוב אליו נאמר ב-stderr והבדיקה ממשיכה ללא פס (אותה רשימה, אותו rc). **‏(2) הסוכן** (‏`agent/lib/restore/rbprog.sh`): ‏`rb_pflags` נותן את הדגלים רק כש-`RB_TOTAL` > 0 ויש תיקיית יעד `$RUN_DIR/targets/<dev>` (מקור של שיכפול מקומי אין לו פס); הקובץ הוא `targets/<dev>/rb_prog` (‏`target_init` ו-`job_reset` מנקים אותו עם שאר הסבב). בסבב/משיכה/תחנה ה-total הוא סכום `readback_bytes` של המחיצות שיש להן רשימה, וה-base מצטבר לפי אותם בייטים; מחיצה בלי רשימה אינה נספרת, ודיסק בלי אף רשימה לא מקבל פס. בשיכפול מקומי ה-total הוא **הערכה** (גודל המחיצה כשהיא נקראת שלמה, אחרת `used_bytes` מהמניפסט) וה-base מצטבר לפי מה שהמחיצה הקודמת **באמת** עברה (שורת `n` של fanout) — הפס חסום ב-total ולכן אינו עובר 100%. **‏(3) הקיוסק** (‏`clonergui.sh`: ‏`gui_rb_state`, ‏`gui_rb_print`): שורה אחרי ה-`drawer=` של כל יעד שיש לו פס או פסק דין: `drawer_rbp=<dev>|<done>|<total>|<verdict>|<rate>` — `done`/`total` ריקים = אין פס; `verdict` = `verified`/`sampled`/`unverified` מהקובץ `targets/<dev>/readback` (ריק עד שהבדיקה הסתיימה); `rate` = בייטים לשנייה של **הבדיקה** (ממוצע מעוגן כמו קצב הכתיבה, ב-`pace.rb.<dev>`; ‏`-1` = לא נמדד, וגם בדיקה שעומדת 10ש' היא `-1` — לעולם לא "ממתין לזרם"), ובזמן `verifying` אותו קצב וזמן-שנותר נכנסים לשדות 7–8 של `drawer=` במקום מוני הכתיבה שכבר מלאים. מספרים בלבד, `done` ≤ `total`, `total` > 0 — אחרת אין רשומה. בנוסף `rb_mode=full|sample` (מ-`readback_mode` של ה-hello; ברירת מחדל `sample`) בכל קובץ מצב. **‏(4) המסך** (מוקאפ 11): ‏`state: verifying` ופס — הכחול שלם, הירוק לפי `done/total`, האחוז הוא של הבדיקה והשורה "בודק"; כשכל המגירות בבדיקה הכותרת היא "בודק את הדיסקים — X מתוך Y אומתו" (`rb_mode=full`) או "…נבדקו" (מדגם — ״אומתו״ נאמר רק על קריאה מלאה), המספר הגדול הוא ממוצע הפסים, "קצב בדיקה" הוא סכום הקצבים, וספירת הכלוב "N מתוך M בבדיקה". יעד `failed` שיש לו פס ואין לו `verdict` — הבדיקה נכשלה: הירוק נעצר, סימן אדום בנקודה, והשורה "הבדיקה נכשלה ב-N%: <השגיאה>"; כשל אחר (כתיבה, הגדלה, דרייברים) אין לו פס או שיש לו `verdict`, ונשאר "נכשל: <השגיאה>". "אומת" (תווית ירוקה, "אומת — זהה לאימג'/למקור") מופיע רק על `done` עם `verdict` = `verified`; **‏#2613 — מה כתוב על שורת `done` שאינה "אומת":** ‏`sampled` — "הושלם · נבדק במדגם"; ‏`unverified` — "הושלם · לא אומת" **בכתום** (`list_not_fetched` שומר על הנוסח שלו, "…— הרשימה לא הורדה", #1907); בלי `verdict` כלל — "הושלם", **בלי טענה על בדיקה** ("לא דווח" אינו "נבדק", עיקרון 5). ומשפטי הסיום של הסבב ("כל היעדים נכתבו ונבדקו", "N דיסקים נכתבו ונבדקו") נאמרים רק כשלכל מגירה שהסתיימה יש `verified`/`sampled`; עם מגירה `unverified` — "כל היעדים נכתבו — אבל לא כולם נבדקו מול האימג׳.", ובלי `verdict` — "כל היעדים נכתבו.". הקונסולה אמרה "לא אומת" בכתום כבר מ-#1805 (`readbackLine`).
- **`readback_mode: "inline"` — אימות מלא במקביל לשיכפול מקומי** (#2023, בחירה מפורשת; ברירת המחדל נשארת `sample`, והשרת עדיין שולח רק `sample`/`full` — אין היום מתג שמפעיל את המצב הזה). המצב נלקח מתשובת ה-hello ונשמר בתחילת ההעתקה (`$LC/run/inline/mode`), כך ש-hello מאוחר אינו משנה את הראיות שנדרשות. במחיצות NTFS, FAT ו-ext2/3/4, הזרם הקיים של `partclone -c -a0` מגיע דרך הפיצול והממסר אל `fanout --inline-write <מחיצה> <מחיצת-המקור> <קובץ-תוצאה> <פיגור-בייטים> <תקרת-זנב-בשניות>` (`agent/fanout-inline.h`, ‏`agent/lib/localclone/readbackinline.sh`), במקום `partclone -r`. הכותב בודק את כותרת v2 (כולל `checksum_mode`/`checksum_size` = 0), ה-CRC של הכותרת והמפה, מספר הבלוקים, גודל היעד ו-EOF מדויק, וכותב את הבלוקים במקומם לפי המפה. הוא מחשב מתוך הנתונים שכבר התקבלו XXH64 בזרע 0 לכל 4194304 בייט של בלוקים בשימוש, ומדפיס את אותו פורמט `c`/`n` של `--readback -x` (`<יעד>.N.source`). ה-XXH64 הקיים של הזרם כולו עדיין חייב להתאים בין המקור לכל ממסר. **אין קריאה שנייה של המקור במחיצה שנבחרה ל-inline** — חוץ מתיקון (למטה).
  **הקורא:** לכל יעד תהליך נפרד, ‏`O_DIRECT` בלי נסיגה למטמון. הכותב מבצע `fdatasync` למחיצה כל `LC_INLINE_LAG_BYTES` בייט ורק אחריו מפרסם עד היכן נשטף; חתיכה נקראת רק כשהיא **נשטפה** וגם נכתבו אחריה לפחות `LC_INLINE_LAG_BYTES` בייט (קריאת `O_DIRECT` של דפים מלוכלכים הייתה כותבת אותם בעצמה וקוראת אותם ישר ממטמון הכונן). ברירת המחדל **536870912 (512MiB)**; משתנה סביבה של הסוכן, בין 4MiB ל-1TiB; בחומרה — גדול ממטמון ה-DRAM של הכונן. בסוף המחיצה `fsync` לפני שחרור הזנב, והקורא משלים את כל החתיכות שנותרו. תקרת הזנב היא `WAIT_READBACK_S` (7200ש'), וכך גם ההמתנה לצינור של מחיצה במצב זה.
  **תיקון לפני כשל** (נדב 22/10): חתיכה שלא תואמת (או שקריאתה נכשלה) נקראת מחדש **ממחיצת המקור** (`O_RDONLY|O_DIRECT` — המקור לעולם לא נפתח לכתיבה, #1466), נבדקת מול ה-XXH64 של הזרם, נכתבת על בלוקי היעד, נשטפת (`fdatasync`) ונקראת שוב מהדיסק — עד **2** ניסיונות. **הצליח** ← ממשיכים; בסוף היעד `done` עם `readback: "repaired"` ושורת `error` כתומה: "N חתיכות נכתבו מחדש ותוקנו — מומלץ לבדוק את הדיסק (מחיצה i: n, …)" — **לעולם לא `verified`**. **נכשל שוב** ← הקורא מסמן, הכותב **מפסיק לכתוב** בחתיכה הבאה (קוד יציאה 5), ו-`lc_judge` (`rb_inline_judge`) מכשיל את היעד מיד, לפני המחיצה הבאה: "מחיצה N: האימות אחרי הכתיבה נכשל … (חתיכה K של 4MiB לא תאמה למקור גם אחרי 2 כתיבות מחדש)". שאר היעדים ממשיכים.
  **קובץ התוצאה** `$LC/run/inline/<יעד>.N.result`: ‏`ok` · ‏`repaired|<חתיכות>` · ‏`failed|<חתיכה>` · ‏`unchecked|<סיבה> (writer=… reader=…)`. פתיחת קורא שנכשלה, חריגה מהתקרה, שטיפה שנכשלה או תוצאה חסרה הן `unchecked` ומוצגות דרך `האימות אחרי הכתיבה לא רץ`, לעולם לא `verified`. כותרת/מפה פגומה, זרם קצר או ארוך מדי ושגיאת כתיבה מכשילים את ההעתקה עצמה. תיקון סקטור האתחול של NTFS וההרחבה נשארים בשלבים הקיימים.
  **נסיגה מפורשת ל-`full` אחרי ההעתקה, לכל מחיצה:** מקור או יעד עם `/sys/block/<דיסק>/queue/rotational = 1`, מצב סיבוב שלא נקרא, סוג מחיצה שאינו נתמך (raw/`partclone.dd`, btrfs), או פיגור לא תקין — הסיבה ומספר המחיצה ביומן; המקור נקרא בה פעם אחת מול כל היעדים. מחיצות swap נשארות במסלול `mkswap`. ‏`inline` מחוץ לשיכפול מקומי = `full` (`rb_mode`; היומן אומר "mode full"). התיקון בשחזור מהשרת (מולטיקאסט) **אינו** כאן.
- **`write_preflight` — בדיקת הכתיבה לפני הזרם** (‏#1366, נדב 13/10): ‏`{"state", "reason", "mbps"}`. לכל דיסק **שנבחר לסבב** בלבד (מגירה שלא נבחרה אינה נכתבת לעולם, #1275), אחרי שער ה-SMART ו-`disk_fits` (ובתחנה גם שער ה-CA) ולפני `apply_gpt`: ‏`WRITECHECK_MIB` (4) MiB בשלושה מקומות — התחלה / אמצע / סוף — נכתבים ישירות (`oflag=direct`, ‏`conv=fsync`), כל השלושה לפני שאחד נקרא בחזרה (`iflag=direct`) ומושווה (`cmp`), בדפוס אחר לכל מקום (דיסק שמקפל כתובות נתפס). ‏**#1805 (CLR-02):** שלושה מקומות נוחתים כולם במה שיש לדיסק מזויף שמחזיר כתובות מעבר לסופו האמיתי, ולכן אחריהם סמן אקראי של 4KiB ב-0, בכל חזקה של 2 MiB מתחת לסוף ובארבעת ה-KiB האחרונים — כולם נכתבים ורק אז נקראים; סמן שסמן גבוה ממנו דרס = "סמן ב-N MiB נקרא בחזרה שונה — הדיסק מחזיר תוכן של מקום אחר (קיבולת מזויפת?)" (‏failed). תקרה לכל דיסק: `WAIT_WRITECHECK_S` (30ש'). ‏`state`: ‏**`ok`** · ‏**`failed`** — כתיבה/קריאה נכשלה, נקרא משהו אחר, או לא הסתיים בזמן; גם `targets[].state="failed"` ו-`error` = "הדיסק לא מקבל כתיבה — <מקום> (<N> MiB): <השורה של dd>" (או "…— מה שנקרא בחזרה שונה ממה שנכתב" / "…— לא סיים לכתוב ולקרוא בחזרה תוך 30 שניות"), לפני הזרם, והשאר ממשיכים; הראיה של הקרנל נאספת כמו בכל כשל כתיבה (‏`ata_log`). · ‏**`slow`** — נכתב ונקרא נכון, אבל מתחת **לסף שבתוקף** (‏#2338: ‏`writecheck_min_mbps` מהמניפסט; ברירת המחדל `WRITECHECK_MIN_MBPS` = 50 MB/s — מתחת לחצי מתקרת הגל, 900 Mbit/s = 112 MB/s; נדב 13/10), או מתחת לחצי מהחציון של **שאר** המגירות **מאותו סוג** שנמדדו במכונה (שתיים לפחות; ‏#2037, 03/11: מוצק מול מוצק ומכני מול מכני לפי `/sys/block/<dev>/queue/rotational`; כל החציונים נלקחים לפני שנפסל דיסק כלשהו, כך שסדר המגירות אינו משנה; דיסק יחיד מסוגו, או שסוגו לא נקרא — רק הסף הקבוע): **אדום** — `failed`, ‏`error` "איטי — N MB/s, …" (היחסי: "…של שאר המגירות מאותו סוג (מכני)") (אדום מדלג בלי תשובה; דיסק איטי מעכב את כל הגל). · ‏**`unchecked`** — הבדיקה עצמה לא יכלה לרוץ (לא התקן בלוק, dd בלי `direct`, גודל שלא נקרא, `cmp` שנשבר): ‏`reason` "לא נבדק: …", **ממשיכים וכותבים** — לעולם לא `ok` (עיקרון 5). ‏**`mbps`** — מספר שלם, MB (‏10^6) לשנייה של שלוש הכתיבות, משורת הסיכום של `dd` עצמו (בייטים ושניות, כולל ה-fsync); ‏**`null` = לא נמדד** (כתיבה שנכשלה, שורה שלא נקראה) — לעולם לא 0, ושום תנאי אינו נבנה עליו (עיקרון 5ב). השדה אופציונלי — סוכן ישן אינו שולח; ‏`schema` נשאר 1. ‏**הסף — #2338 (נדב 03/11):** ‏**אינו הגדרה בקונסולה (נדב 14/11 בערב: "ספים טכניים לא בהגדרות", בדוגמה "מהירות מינימלית לדיסק איטי"; מחליף את ההכרעה של הבוקר):** המפתח `settings.writecheck_min_mbps` (שלם 10–500, `writefloor.mbps`) הוא האחסון של **הלמידה** (LR5, `learn/tuning.py`) בלבד. הוא אינו ב-`GET /api/console/settings`, וכתיבה אליו ב-`POST` היא 400 "הגדרה לא מוכרת"; אין לו שורה בעמוד ההגדרות. ערך שנשמר בו לפני כן (בידי המפעיל) לא נמחק: אי אפשר להבדיל אותו מערך נלמד, והוא נקרא כנקודת ההתחלה של הלמידה. ערך ההתחלה בקוד: 50. **המניפסט** שהסוכן מושך (`GET /api/v1/images/<id>/manifest`, ספרייה וחי) נושא `writecheck_min_mbps` (מספר שלם), כמו `readback_mode`; לא בתשובת ה-hello — בשיכפול מקומי אין בדיקת כתיבה. הסוכן (`writecheck_floor`, ‏writecheck.sh) לוקח את הסף משם — בסבב (`write_check_round`) ובשחזור בודד (`run_restore`) — ורושם ביומן "write check floor: N MB/s". ‏**חסר או פגום** (שרת ישן; לא מספר שלם 10–500, מניפסט שלא נקרא) = `WRITECHECK_MIN_MBPS` (50) **ושורת יומן** "write check floor: writecheck_min_mbps <הערך> in the manifest is not 10-500 -- 50 MB/s" — לעולם לא 0 ולא "בלי סף". הבדיקה היחסית (#2037) אינה תלויה בסף, והודעת הכישלון נוקבת בסף שבתוקף: "איטי — N MB/s, מתחת לסף <הסף> MB/s".
- **היומן `disk_write_slow` — דיסק שנפסל כ-`slow` נרשם בשמו** (‏#2956). עד כאן הפסילה (`write_preflight.state = "slow"`, ‏`targets[].state = "failed"`) הייתה קיימת רק ב-`session_members.targets_json`; ביומן הופיעה לכל היותר אזהרת ה-CRC (`room_precheck_warned`), והמפעיל לא ראה למה המגירה לא נכתבה. עכשיו `reports.ingest` (‏`server/disks/slow_write.py`) כותב שורה אחת לכל יעד, **במעבר** — כשהדיווח הקודם של אותו `dev` עוד לא נשא `slow` (הדיווח חוזר כל 2 שניות; ‏`targets_json` פגום = שורה כפולה ולא שורה חסרה). רק `slow`: ‏`failed` (כשל כתיבה, נרשם ב-`disk_failure`), ‏`unchecked`, ‏`ok` וערך פגום אינם נרשמים כאן. הפירוט הגולמי: `<mac> <dev> serial=<סידורי|?> port=<חריץ|?> drawer=<מגירה|?>[ name="<שם החריץ>"] mbps=<נמדד|?> others=<a,b|-> model=<דגם|?> — <write_preflight.reason>` (‏`drawer` = מספר המגירה שהמסך מציג, מאותו מיפוי כמו `drawer_list[].drawer` (‏`drawer_slots.effective` + `drawer_of`, ‏#2677/#2945) — **לא** ה-`port`; ‏`?` = אין מיפוי, והתרגום אומר "דיסק" בלי מספר; ‏`?` בשאר השדות = לא דווח ב-hello; ‏`others` = ה-`mbps` של שאר יעדי המכונה שבדיווח הזה עם `state = "ok"` — מי שנפסל גם הוא אינו ברשימה; ‏`-` = אף אחד). **הסף והיחס אינם מחושבים בשרת:** ‏`reason` הוא נוסח הסוכן עצמו ("מתחת לסף N MB/s", או "פחות מחצי מ-M MB/s של שאר המגירות מאותו סוג") — הסוכן יודע סוג דיסק (מוצק/מכני) והסף שבתוקף במניפסט, והשרת לא. שדות הדיווח לא השתנו. התרגום (‏`journal_he.slow_write_he`) בקריאה: "מגירה N (שם) נפסלה כאיטית בבדיקת הכתיבה ולא נכתבה — דגם …, סיריאל …. נמדד 96 MB/s, <הסף/היחס>. שאר המגירות שנמדדו בגל: 209, 211 MB/s." ‏`port` נשמר בגולמי כראיה בלבד. חומרה `err` (אדום), והשורה מקבלת `· <set_text>` בסוף כמו `disk_failure` (סעיף 1857).
- **בדיקת הכתיבה במסך ההמתנה, עם עותק** (‏#3268, הכרעת נדב 14/11 -- **מעדכנת את הכרעת 16/09 ואת #2848 לגבי בדיקת הכתיבה בלבד**). עד כאן הבדיקה רצה רק על דיסק שנבחר לסבב, ו"איטי" נקבע רק לפי הסבב הנוכחי; נדב: "היה צריך לסמן לי באדום לפני תחילת הסבב". עכשיו הסוכן של **משכפל** (‏`agent/lib/restore/idlecheck.sh`) בודק כל דיסק שבמגירה **בעלייה ובכל הכנסה** (‏uevent/סריקה כל שנייה), לפני כל בחירה של המפעיל. הבדיקה כותבת על דיסק שאיש לא בחר, ולכן היא **כותבת עם שחזור**: (1) קוראת בדיוק את האזורים שהבדיקה תדרוס (3×4MiB + סמני 4KiB של #1805) ושולחת **עותק לשרת** -- בלי אישור (`ok` ו-sha256 זהה) **לא כותבים** ("לא נבדק"); (2) כותבת ומודדת כמו בסבב (‏`_wc_io`); (3) מחזירה את המקור, ‏fsync, קוראת בחזרה ומשווה sha256 -- ורק אז השרת מוחק את העותק; (4) **עותק פתוח** (הבדיקה נקטעה) מוחזר **בלוק אחרי בלוק של 4KiB** (`idle_wc_recover`, ‏#3271 H3): בלוק שמחזיק את המקור -- לא נוגעים; בלוק שמחזיק את הדפוס של הבדיקה (של המקום, או של סמן שמעליו) -- המקור מוחזר; כל דבר אחר -- לא נוגעים. העותק נמחק מהשרת רק כשאין אף בלוק "אחר"; אחרת הוא **נשאר**: חלק "אחר" = מסומן `stale` ונשמר, הכול "אחר" (בלי מקור ובלי דפוס) = כנראה דיסק תאום עם אותו סידורי ואותו גודל, ולא נוגעים בעותק כלל. נרשם ביומן הסוכן ("WRITE CHECK RECOVERY"). ההחזרה רצה בסריקה, **ולפני כל משימה שקוראת את הדיסק** (ראו "מי נוגע במגירה" למטה); (4א) **לפני כל כתיבה** (הבדיקה, וכל אזור בהחזרה) הדיסק שבשם נשאל שוב על סידורי וגודל (‏`_ic_same`, כמו `assert_target`, ‏#3271 H1) -- מגירה שהוחלפה בינתיים לא נכתבת, והעותק של הקודמת נשאר; (4ב) **בדיקה שעברה את התקרה** (`WAIT_WRITECHECK_S`): ה-dd שלה נמצאים ב-`/proc` (‏`of=<הצומת>`) ונהרגים, וההחזרה רצה רק כש-`/proc` מראה שאין אף אחד חי (‏`IDLE_WC_KILL_S`, ‏#3271 H4); אחרת `failed` בלי החזרה עכשיו, והעותק נשאר; (5) **לא נבדק, ולא נכתב**: מחיצה מחוברת, BitLocker (‏`bitlocker_state`), ‏NTFS שנכבה בשינה או לא נקי (‏`ntfs-3g.probe`), דיסק בלי סידורי, ‏SMART אדום או שלא נקרא, תקלה פתוחה בשרת (`disk_failures`, ‏#3271 M2), דיסק שאינו מגירה (USB/SD/eMMC -- `list_drawers`, ‏M1), ובזמן שמשימה מחזיקה במגירות; (6) **התוצאה היא לפי הכנסה**: דיסק שיצא וחזר, או שהסידורי שלו הוחלף, נבדק מחדש גם אם הסידורי מוכר. הסבב לוקח את תוצאת הדיסק שלו (‏`idle_wc_adopt`) ולא כותב את הבדיקה שוב; תוצאה `failed`/`unchecked` נכתבת בסבב כמו קודם. הסף מגיע ב-hello (`writecheck_min_mbps`, אותה הגדרה של #2338); ‏"איטי" נקבע באותה פונקציה של הסבב (‏`_wc_slow_why`: הסף, או חצי מהחציון של אותו סוג).
  **מי נוגע במגירה** (‏`agent/lib/restore/idlegate.sh`, ‏#3271 H2): משימה שקוראת או כותבת מגירה -- סבב (`do_restore_drawers`), שיכפול מקומי והחזרה מהשרת (בבחירה במסך), קליטה והפצה ישירה (`capture_source_reason`) -- מציבה `hold`, והסריקה לא מתחילה בדיקה חדשה (הבדיקה לוקחת את המנעול `busy.<dev>` ורק אז מסתכלת על `hold`, כך שאחד מהשניים תמיד רואה את השני). לפני שהמשימה נוגעת בדיסק (`idle_wc_ready`): הבדיקה עליו הסתיימה, אין dd חי שכותב אותו, ולדיסק **שנקרא** (מקור) אין עותק פתוח -- ואם יש, הוא מוחזר עכשיו. לא מוכן = הדיסק נדחה בשמו ("…— לא נקלט" / "דיסק המקור: …" / היעד `failed`). ‏`hold` משתחרר כשהמכונה חוזרת למסך ההמתנה (`wait_poll`); בזמן שהוא מוצב, דיסק בלי תוצאה מוצג `unchecked` "המגירות בשימוש" ולא "נבדק…" (‏M3). כרטיסי `targets/<dev>` של סבב שהסתיים **אינם** עוצרים את הבדיקה עוד (‏M3). רק במשכפל שמדבר עם שרת; במקל השיכפול (בלי שרת) הכול no-op.
  **שרת** (‏`server/disks/write_backup.py`, בפורט הסוכן; ‏`POST` מוכרז ב-`body.STREAM_ROUTES`, הגוף נקרא עד תקרה משלו): ‏`POST /api/v1/agent/write-backup?mac&serial&size&regions&sha256` (גוף בינארי = **שרשור המקורות של האזורים, ואחריו מה שהבדיקה תכתוב בכל אזור, באותם אורכים** -- פעמיים סכום האזורים, ‏#3271 H3; `regions` = `offset:length,...` בבתים) -- נשמר רק שלם ורק עם ה-sha256 שבא איתו (400 אחרת), עותק פתוח אחד לכל סידורי (409 `open_copy`), ו-`ok` רק אחרי ‏fsync של הקבצים ושל התיקייה (‏M4); **רק משכפל רשום** (`role = cloner`) משתמש בנתיבים האלה, וכל מכונה אחרת מקבלת 403 `not_a_cloner` (#3283); תקרה כוללת של 2GiB לתיקייה, וחריגה = 507 `quota` (הסוכן לא כותב: בלי `ok` אין כתיבה); ובדיקת "אין עותק פתוח" והכתיבה הן צעד אחד תחת נעילה, כך ששני POST לאותו סידורי לא יוצרים שני עותקים (#3300); ‏`GET /api/v1/agent/write-backup?mac&serial` -- העותקים הפתוחים (רשומה שאי אפשר לקרוא = 500 `unreadable`, לעולם לא "אין"; ‏M4); ‏`GET .../{id}/blob`; ‏`DELETE .../{id}` -- רק אחרי ששחזור אומת; ‏`POST .../{id}/stale?blocks=N` -- העותק **נשאר**, מסומן (`stale` ברשומה), ונרשם ביומן פעם אחת. קבצים תחת `<data>/write-backups/<hex(serial)>/` ולא טבלה. היומן: `write_backup_saved` / ‏`write_backup_released` / ‏`write_backup_stale`.
  **מתג המדיניות "תמיכה ב-HDD"** (‏`hdd_support`, הגדרה בוליאנית, **כבוי כברירת מחדל**, נדב 14/11; בתשובת ה-hello כ-`hdd_support: true|false`): ‏**כבוי** -- דיסק מכני (‏`/sys/block/<d>/queue/rotational` = 1) נתמך כמקור בלבד, וכיעד הוא מסומן "איטי" (אדום) כבר בבדיקה בהכנסה ובסבב, גם כשמדד מהר ("איטי — דיסק מכני (HDD), נמדד N MB/s: נתמך כמקור בלבד"); ‏**דלוק** -- הוא נמדד מול ציפייה של דיסק מכני: הסף הקבוע (שדיסק מוצק עומד בו) אינו חל עליו, ורק היחס לחציון **שאר הדיסקים המכניים** (חצי מהחציון, שניים לפחות) פוסל. אין תשובה (שרת ישן) = הכלל כמו לפני #3268. דיסק מוצק לא מושפע מהמתג. לא נוסף סף להגדרות; הסף הקיים (`writecheck_min_mbps`) לא שונה.
  **מסך המשכפל** -- ל-`cdisk=` נוספו שני שדות בסוף (‏18-19): `checking|ok|slow|failed|unchecked` ומילותיו. ‏`slow` = **אדום עם הסיבה** ("איטי — 59 MB/s, מתחת לסף 74 MB/s", ו"לא כותבים על הדיסק הזה"), ‏`checking` = אפור "בודק מהירות…" (#3268, 18/11; היה "נבדק…"), ‏`failed`/`unchecked` נאמרים ואינם ירוקים לעולם; סוכן ישן = השדות חסרים והמסך כמו קודם.
  **החלק המתמשך של הבדיקה** (‏#3268, הכרעת נדב 18/11: "כמה מאות MB, כדי לעבור את המטמון של SSD זול"; הוא אישר ש"זה בסדר" שזה מוסיף 10–30 ש' לכל דיסק במסך ההמתנה; נדב אישר גם לשלב בזה את הזיכרון בשרת לפי serial -- PR נפרד). **למה:** ‏APS-SL3N-512, משכפל 2, ‏14-17/11 (#3295): ‏**209 MB/s** בבדיקה הקצרה (3×4MiB) ו-**43-55 MB/s** בכתיבה מתמשכת (diskstats; ב-`APS1-1-chunk` של 17/11, לבד על המשכפל: 43.3 MB/s, ‏util 98.2%). הוא עבר את 74 MB/s, נשאר ירוק במסך ההמתנה, והתגלה איטי רק באמצע הגל. **מה:** אחרי שהבדיקה הקצרה עברה והוחזרה (`idlecheck.sh`), ‏`idle_long` (‏`agent/lib/restore/idlelong.sh`) כותב **`WRITECHECK_LONG_MIB`** (‏256; מכפלה של 16, עד 1024; ‏**0 = כבוי**; ברירת מחדל בקוד כמו `WRITECHECK_MIB`, לא שורה בהגדרות -- "ספים טכניים לא בהגדרות") ברצף באמצע הדיסק, בחתיכות של 8MiB (`oflag=direct`, ‏`conv=fsync`), ו**הקצב נלקח מהחצי האחרון בלבד** (‏128MiB; ‏`/proc/uptime`, כמו הבדיקה הקצרה, רזולוציה 10ms): החצי הראשון הוא מה שהמטמון בולע. ‏`mbps` של התוצאה (`write_check_mbps`, ולכן `write_preflight.mbps` ו-`--write-kbps` ‏×0.9) הוא הקצב **המתמשך**; בסיבה נאמרים שניהם ("כתיבה מתמשכת של 256MiB: 52 MB/s בחצי האחרון (188 בחצי הראשון)"). ‏`slow` נקבע באותה `_wc_slow_why` (הסף, או חצי מהחציון של אותו סוג) והמסך לא השתנה. ‏**קצב שלא נמדד** (השעון לא נקרא) = `unchecked`, לעולם לא `ok` (5ב); ‏**דיסק קטן מפעמיים** מה שנכתב = הבדיקה הקצרה בלבד, ו"בדיקה קצרה בלבד: …" בסיבה. תקרה לכתיבה עצמה: ‏`IDLE_WC_LONG_WAIT_S` (120ש'; עבר = נהרג ו-`failed`, עם אותה בדיקת `/proc` של H4); להעלאה והורדה: ‏`IDLE_WC_LONG_NET_S` (180ש'). ‏**מקביליות:** ‏`idle_wc_scan` מפעיל כל מגירה בתהליך משלו (המנעול `busy.<dev>` כמו קודם), כך שהזמן הכולל הוא של הדיסק האיטי ולא הסכום. ‏משימה (סבב, שיכפול) שמתחילה בזמן שהבדיקה רצה מחכה לה עד `IDLE_WC_BUSY_WAIT_S` (הועלה מ-120 ל-300ש: הבדיקה ארוכה יותר) ואז הדיסק נדחה בשמו.
  **איפה המקור נשמר, ולמה לא ב-RAM:** ‏256MiB × 4 מגירות הוא ג'יגה; ה-RAM של המשכפל הוא ה-tmpfs של ה-initramfs, בגודל שלא נמדד במכונות המכללה; ועותק ב-RAM **אינו שורד את הפסקת החשמל שבשבילה הוא קיים** (הכרעת 14/11: עותק בשרת, בעלייה מוחזר). לכן העותק **אינו יושב במשכפל**: הוא יוצא כזרם (`dd | curl -T -`, ‏`Expect:` כבוי) ונקרא חזרה כזרם (`curl | head -c | dd iflag=fullblock`); הדבר היחיד שמחזיק אותו שלם במשכפל הוא **שחזור אחרי הפסקת חשמל** (נדיר, עם בדיקת `MemAvailable` וגם נעילה אחת לכל המשכפל). ‏**הראיה:** ‏sha256 של האזור ואחריו הדפוס, לפני הכתיבה (הקריאה פעמיים; השרת סופר בייטים ו-sha256 ודוחה קריאה שהתקצרה או הייתה שונה) ואחרי השחזור -- הבייטים של הדיסק עצמו נקראים מחדש, ולא דברו של `dd`. שחזור שלא אומת (3 ניסיונות) = `failed` בשם, והעותק נשאר בשרת ויוחזר בעלייה הבאה; דיסק שהוחלף בזמן הבדיקה לא נכתב. **גוף העותק:** האזור (המקור) ואחריו **דפוס אחד של 8MiB** אקראי (`/dev/urandom`, פעם לריצה) שנכתב מעליו שוב ושוב -- העותק גדל ב-8MiB ולא כפול. ‏**עותק פתוח** (נפילה באמצע) מוחזר **MiB אחרי MiB** באותו סיווג של הבדיקה הקצרה (`_ic_restore_ours`: המקור -- לא נוגעים; הדפוס -- מחזירים; כל דבר אחר -- לא נוגעים והעותק נשאר `stale`), ורק כש-`MemAvailable` מכיל את העותק + 128MiB.
  **שרת:** ‏`POST /api/v1/agent/write-backup/long?mac&serial&size&regions=<off>:<len>&pattern=<bytes>&sha256` (‏`body.STREAM_ROUTES`): גוף בינארי = האזור ואחריו הדפוס; **נכתב לקובץ בזרם ואינו מוחזק בזיכרון**; ‏`MAX_LONG_BYTES` 1.25GiB; רק אזור אחד, מיושר 4KiB, בתוך הדיסק; ‏400 על גוף שאינו מה שהוא אומר, ‏409 `open_copy` (עותק פתוח אחד לכל סידורי, **משותף** עם העותק הקצר), ‏507 `quota`. רשומת העותק נושאת `kind: "long"` ו-`pattern`, ו-`GET /write-backup` מחזיר אותם -- כך הסוכן יודע להחזיר בדרך הנכונה; סוכן ישן שרואה עותק כזה אינו מחזיר אותו (אורך שאינו מתאים) ונשאר "לא נבדק". ‏**תקרה כוללת 8GiB** (היה 2GiB: שישה משכפלים × ארבע מגירות × 257MiB פתוחים יחד ≈ 6GiB). ‏**עלות, חישוב ולא מדידה (לא נמדד על ברזל):** העלאה והורדה של 257MiB ב-~110MB/s = ~2.4 ש' כל אחת; כתיבה של 256MiB ב-43MB/s (APS) = ~6.2 ש', ב-400MB/s = ~0.7 ש'; ועוד שתי קריאות ואימות. כלומר ~10-15 ש' לדיסק ביחיד, ובארבע מגירות שחולקות קישור של Gb/s ~+7 ש' לכל כיוון. מספר משכפלים שמדליקים יחד מוסיף לעומס על השרת (‏6 משכפלים × 4 × 257MiB ≈ 6.2GB ≈ דקה של הקישור): לא נמדד.
  **מקטעים (18/11, אחרי הברזל):** ‏256MiB לא הספיק: ה-APS עבר אותו ב-**213** (חצי ראשון) ו-**216** MB/s (חצי אחרון), סף 74, ובגל עצמו הוא כותב **43**. המטמון שלו גדול מ-256MiB (משכפל 2, ‏LabRoot `49d64a9f6`, ‏18/11, ‏n=1). **"לכתוב עד שהקצב מתייצב" אינו כלל עצירה:** המטמון הוא גם רמה יציבה (213 מול 216 הם הפרש של 1.4%), והכלל היה עוצר בדיוק היכן שה-256MiB עצר. לכן מה שנכתב הוא **מקטע** של `WRITECHECK_LONG_MIB` (העותק, הכתיבה, השחזור המאומת והשחרור שלו, כמו קודם; עותק פתוח אחד לכל serial), ואחריו עוד מקטע, ברצף, כל עוד: החלון **האחרון** אינו מתחת לסף (איטי הוא איטי, אין מה לגלות), אף משימה אינה מחזיקה את המגירות, יש מקום בדיסק, והמקטע הבא עדיין יסתיים בתוך **`IDLE_WC_LONG_BUDGET_S`** (30 ש', ברירת מחדל בקוד; נדב 18/11: 10-30 ש' לדיסק; כולל העותק והשחזור; ההערכה היא משך המקטע האחרון; שעון שלא נקרא = אין עוד מקטע; **0 = מקטע אחד**, כמו קודם). **הקצב שנשפט הוא החלון האחרון של המקטע האחרון** (`mbps`); ‏`first` הוא החלון הראשון של הראשון. כשל **לפני** כתיבה במקטע מאוחר (השרת לא אישר עותק, הדיסק הוחלף בזמן השליחה) מסיים את הלולאה, והתוצאה היא של מה שנכתב ושוחזר; כשל **אחרי** כתיבה הוא כשל הדיסק, בשמו, כמו במקטע הראשון. **כמה צריך כדי לעבור את המטמון של ה-APS:** כ-**6GiB (~6144MiB)**, לא "כמה מאות MB". מקור: `lab/metal-1117-r19/runs/RD2-2-chunk/xcsamp.part` (‏`/proc/diskstats`, דגימה כל ~1 ש', ה-APS הוא `sdc`, סבב שני דיסקים של 77.4GB, ‏17/11; הסיכום ב-`lab/metal-1117-r19/results.md`). בחלוקה ל-GiB מצטבר שנכתב, ששת הראשונים נכתבו ב-52 / 145 / 179 / 46 / 248 / 245 MB/s (כ-105 MB/s בממוצע, 62 ש') ומהשביעי והלאה ב-30-58 MB/s לכל GiB (66GiB ב-1818 ש', כ-39 בממוצע). **מה זה לא:** מדידה של כתיבה ישירה (`dd oflag=direct`): זה סבב של chunkcast בקצב מתואם (74 MB/s), ולכן הספירה היא הערכה (n=1, דיסק אחד); כתיבה ישירה על ה-APS לא נבדקה. **מה זה אומר על התקציב:** ב-213 MB/s, 6GiB הם כ-29 ש' של כתיבה בלבד, והעותק והשחזור של אותם 6GiB (כ-110 MB/s ברשת, ואז כתיבה לדיסק שכבר איטי) הם דקות. ‏**30 ש' (כלומר שני מקטעים של 256MiB, כ-512MiB) אינן חושפות את ה-APS**; הן חושפות דיסק שהמטמון שלו קטן מזה. מה שכן חושף אותו: ההיסטוריה לפי serial (#3650/B62: 48 MB/s בגל הקודם) כשהבדיקה של עכשיו מאשרת אותה, או תקציב של דקות לדיסק (הכרעת נדב).
- **`crc_delta` — בכמה עלה מונה ה-CRC (מאפיין 199) של היעד בסבב הזה** (‏#872). מספר שלם: 199 נקרא לפני הכתיבה (המטמון של שער ה-SMART, סעיף 13) ופעם אחת אחרי סיום/כשל הכתיבה (‏`agent/lib/smart/crcdelta.sh`, לא בלולאה), וההפרש מדווח. ‏`0` = נמדד ולא עלה; **השדה חסר = לא נמדד** (אין baseline — דיסק `unchecked`; או שהקריאה השנייה לא פתחה את הדיסק) — לא 0 (עיקרון 5). המונה המצטבר עצמו נשאר באירוע ה-disk_event (`crc`) ואינו כאן: על 6 דיסקי הכיתה הוא 137–55,242 ומספר על ההיסטוריה של הכבלים, לא על הסבב. **אינו צובע את הדיסק ואינו עוצר**: מסך החדר מציג ליד המגירה "‏CRC +N · לבדוק כבל" כש-N>0 (‏`drawer_list[].crc_delta`, ‏`null` כשלא נמדד). ‏`schema` נשאר 1 — שדה אופציונלי שסוכן ישן אינו שולח.
- **`temp_c` — מעלות צלזיוס מיד אחרי הכתיבה** (‏#1859, "194 מעל סף בזמן כתיבה"): מאותה קריאה של `crcdelta.sh` (194, או 190, או NVMe Temperature). **חסר = לא נקרא**, לא 0. השרת שומר אותו על שורת הסבב ב-`smart_history` (לפי הסידורי של ה-`dev` מה-hello האחרון), ובסבב הבא `hot` נלמד כשהוא מעל `TEMP_WARN_C` (סעיף 3).
- **יעד `done` עם `error` = "הושלם, עם אזהרה"** (‏#856). ‏`error` אינו שמור ליעד `failed`: יעד שהתמונה נכתבה אליו בשלמותה ואחריה שלב best-effort נכשל מסיים `done` **ומשאיר את הסיבה** בשדה — "‏`done (grow deferred): …`" כשההרחבה נדחתה (‏#648), "‏`המקור לא הוחזר לגודלו …`" אחרי קליטה (‏#87), ומאז #856 **"‏`שם המחשב לא נכתב: <סיבה>`"** כש-`write_hostname` (סעיף 5) החזיר כשל — הסיבה היא `error` מאובייקט התוצאה שלו (`registry edit failed`, `could not mount the windows partition`, …). שתי אזהרות על אותו יעד מצטרפות עם `‏ | `, לא דורסות. השחזור עצמו **אינו** נכשל (ההכרעה "Never fatal" של `name_this_machine` עומדת): `session_members.done` נדלק, הגל נסגר, והשרת שומר את הטקסט ב-`session_members.error` וביומן (`client_done … — sda: שם המחשב לא נכתב: …`) בדיוק כמו לכשל. **ההבחנה היא של התצוגה:** הקונסולה צובעת `done`+`error` **כתום** (‏`.notice.warn`, כמו אזהרת ה-shrink של #927) ליד החבר בסבב ובמגירת התחנה, ואדום נשאר ל-`failed` בלבד. עד #856 הכשל נכתב ל-`hostname.json` ב-tmpfs בלבד ונמחק באתחול (‏#106) — הדיווח היה `done` נקי. ‏`schema` נשאר 1 — שדה קיים, ערך חדש.
- **`state` ברמה העליונה** — `waiting` / `writing` / `verifying` / `naming` / **`staging`** / `capturing` / `done` / `partial` / `failed`. שלושת האחרונים הם **סופיים**: המכונה אמרה את דברה ואין מה להמתין לה עוד (‏`server/agent/reports.py:TERMINAL`). ‏`staging` (‏#720) הוא הנחת הדרייברים אחרי השם ולפני האתחול — ואינו סופי; ‏#1935: ‏`done`/`partial` נכתבים רק אחרי השם, הדרייברים והסרת סימן הכתיבה — ב-`do_restore`, ב-`do_restore_drawers` וב-`single_restore_run`, מיד לפני הדיווח הסופי. עד אז המצב נשאר לא-סופי (`verifying`/`naming`/`staging`), כי השרת נועל חבר שדיווח מצב סופי ומה שמגיע אחריו נזנח.
- **`udp_drops` — מה שהקרנל של המקלט עצמו זרק בזרם המולטיקאסט** (הכרעת נדב 17/10, על #1571), אובייקט אופציונלי ברמה העליונה של דיווח סבב: `{"rcvbuf": <מספר|null>, "inerrors": <מספר|null>}` — **סכום** הפרשי `RcvbufErrors`/`InErrors` של `/proc/net/snmp` מלפני כל מחיצה משודרת לאחריה, על כל מחיצות המולטיקאסט של השחזור הזה עד עכשיו (עד #3173 `udp_drops_add` של `agent/lib/core/waits.sh`; מאז רק בגל חתיכות, `chunkloss.sh`, למטה; מאופס בתחילת השחזור, `udp_drops_reset`). **מחיצה אחת שהמונה לא נקרא בה = `null` לכל הסכום** — סכום חלקי היה נקרא כ"אפס". **שדה חסר** = עוד לא שודרה מחיצה, יוניקאסט, או סוכן ישן. השרת שומר אותו ב-`session_members.udp_drops_json` (‏`COALESCE` — דיווח בלי השדה משאיר את הקודם; ערך **פגום** — לא אובייקט, או ערך שאינו מספר שלם לא שלילי או `null` — נשמר כ-`{"rcvbuf": null, "inerrors": null}`, "לא נקרא", ולא נזנח: דיווח סופי פגום אינו משאיר אפס של מחיצה קודמת), ובסוף הגל (`drive_rates.record_wave`) מעתיק לכל `mac` ברשימת הגל ל-`wave_rates.drops` (`{mac: {"rcvbuf", "inerrors", "failed_drawers"} | null}`; ‏`failed_drawers` = כמה יעדים של המכונה במצב `failed` ב-`targets_json` בסוף הגל). משם `wave_rate.previous.rcvbuf`, והקצב עולה רק כשהוא נקרא אצל כל המקלטים ובתוך תקציב 0.1% מהבלוקים (סעיף 3, `wave_rate` — הכלל של לפני #1758; בכלל ה-goodput הוא נרשם ביומן ואינו מכריע). באותה כתיבה (‏#1758) — ‏`wave_rates.delivered`: ‏`{mac: {"drawers", "done", "written_bytes"} | null}` לכל `mac` ברשימת הגל — כמה מגירות היו לה ב-`roster`, כמה מהן `done` ב-`targets_json`, וסכום ה-`bytes_written` שלהן (רק זוגות (מכונה, `serial`) שהיו ב-`roster`); ‏`null` = המכונה לא הייתה בין החברים בסוף הגל ("לא נמדד", לא אפס). ‏NULL בשורות שקדמו ל-#1758. ‏`schema` נשאר 1 — שדה אופציונלי. **‏`rcvbuf_asked` / ‏`rcvbuf_bytes`** (‏#2994, ‏#2555, ‏`agent/lib/core/rcvbuf.sh`), שני מפתחות אופציונליים באותו אובייקט: חוצץ הקבלה שהזרמים נשאבו ממנו. עד #3173 `rcvbuf_asked` היה הבקשה של `udp-receiver --rcvbuf` (`UDPCAST_RCVBUF`); מנוע החתיכות אינו שולח
אותו — `chunkcast recv` מבקש את החוצץ בעצמו (`CC_RCVBUF`), והשרת נוקט במקומו את הבקשה של הקוד
(‏`server/brain/rxlimit.py`). הסוכן מעלה את `net.core.rmem_max` אל `RECV_RCVBUF` (ברירת מחדל 16777216)
**פעם אחת לכל אתחול** (לעולם אינו מוריד), וקורא אותו בחזרה **לפני כל מעבר**: הקרנל נותן
`min(בקשה, rmem_max) × 2` (‏socket(7)). ‏`rmem_max` קטן מהבקשה נרשם ביומן הסוכן `WARNING: udp rcvbuf:
rmem_max M, below N -- the receiver's socket is cut to 2M bytes`, וערך שהורד אחרי האתחול **אינו מוחזר**. **השרת שומר אותם** (#3064 G7): `well_formed_udp_drops` שומר `rcvbuf_asked`/`rcvbuf_bytes` (מספר שלם לא שלילי, או `null`) ו-`pass_word` (למטה) כשהם נשלחו, וחסרים נשארים חסרים; שדה כזה שפגום הוא `null` **לבדו** ואינו הופך את המונים ל"לא נקרא". **גל חתיכות (#3064 שלב 4, G6/G7):** בנוסף לשלושת המונים הסוכן שולח שני נתונים שמסבירים אותם. `rcvbuf_bytes` = ה-`SO_RCVBUF` שהקרנל נתן בפועל לסוקט של המקלט (**הערך המוכפל:** הקרנל מכפיל את הבקשה, `socket(7)`, ולכן `getsockopt` מחזיר פי 2 מהחוצץ שניתן ומה שנשמר כאן הוא הערך כמו שחזר; כל השוואה מול `rcvbuf_asked` מחלקת ב-2, `rxlimit.granted`, #5588; `chunkcast recv` מדפיס `rcvbuf <N>` מה-`getsockopt` שאחרי הבקשה; **הקטן** מבין מעברי השחזור, `null` כשמעבר אחד לא אמר -- סוכן ישן, או `chunkcast` שמת לפני). `pass_word` = איך המעבר **האחרון** נגמר, כמו ש-`chunkcast` אמר (`pass <word>`: `complete`, `ended`, `stalled`, `no-stream`, `no-target`, `stopped`, `another-index`, `bad-chunk`) -- `null` בזמן שמעבר רץ ואם לא נאמרה מילה. כך השרת מבחין "נגמר" מ"נתקע". אבחון בלבד: אף כלל אינו קורא אותם. `udp_drops` נשלח גם שם, **תוך כדי המעבר** ולא רק בסופו (`agent/lib/restore/chunkloss.sh`): `{"rcvbuf", "inerrors", "abandoned", "softnet", "nic"}` — ‏rcvbuf/inerrors מאז תחילת המעבר של המקלט, ו-`abandoned` = חתיכות ש-`chunkcast recv` נטש באמצע (השורה האחרונה `abandoned <N>` שהוא הדפיס), כל אחד ועוד סכום המעברים הקודמים של אותו שחזור. ‏(#3168) `softnet` = עמודת ה-dropped (עמודה 2, הקסה) של `/proc/net/softnet_stat` מסוכמת על כל המעבדים — תור הקלט של מעבד התמלא לפני ש-UDP ראה את החבילה; `nic` = סכום מוני ה-drop של צד הקבלה ב-`ethtool -S $IFACE` (`NIC_DROP_NAMES` ב-`chunkloss.sh`: `rx_dropped`, `rx_missed_errors`, `rx_fifo_errors`, `rx_over_errors`, `rx_no_buffer_count`, `rx_discards`, `rx_out_of_buffer`; ‏`tx_*` ושאר המונים אינם נספרים) — הכרטיס או ה-ring זרקו לפני הקרנל. שניהם הפרש מתחילת המעבר ועוד המעברים הקודמים. אותו כלל: מונה שלא נקרא = `null` לכל הסכום, ו-`chunkcast` שלא הדפיס `abandoned` = `null`. ‏`nic` הוא `null` גם כשאין `ethtool` או `IFACE`, ‏`ethtool` נכשל, התשובה בלי אף שם מוכר (דרייבר אחר), או שמונה **ירד** (הכרטיס אותחל) — "לא נקרא" ואינו "הכרטיס לא זרק". אבחון בלבד: אינו מכשיל דיסק ואינו משנה תוצאה, והשרת אינו מחליט לפיו (K7 קורא `rcvbuf` ו-`abandoned` בלבד). ‏`nic` הוא `null` גם כשאין `ethtool` או `IFACE`, ‏`ethtool` נכשל, התשובה בלי אף שם מוכר (דרייבר אחר), או שמונה **ירד** (הכרטיס אותחל) — "לא נקרא" ואינו "הכרטיס לא זרק". אותו כלל: מונה שלא נקרא = `null` לכל הסכום, ו-`chunkcast` שלא הדפיס `abandoned` = `null`. השרת שומר את חמשת השדות (שדה פגום, ב-`abandoned`/`softnet`/`nic`, = כל האובייקט "לא נקרא"), ותקציב הרשת של המוח (K7) לוקח הפרשים של הסכומים על כל המקלטים של הגלים שרצים (`netsense.receivers_rcvbuf`/`receivers_abandoned`): עלייה = מחצית. בגל חתיכות `wave_rate` עדיין אינו ניזון מהם (אין `stream`).
- **`round_notes` — משפטים שהסוכן ידע והיומן של השרת לא** (‏#3125; L12, ‏U5, ‏U6 בקטלוג המוח), מערך אופציונלי ברמה העליונה של דיווח סבב
  (`agent/lib/restore/roundnote.sh`, ‏`round_notes_json` דרך `machine_extra_json`): `[{"kind", "key", "text"}]`. **כל** משפטי העבודה בכל דיווח (דיווח
  שאבד אינו מאבד משפט), ורק בדיווח של סבב (לא של משימה, ולא בלי גל). ‏`kind` מרשימה סגורה: **`drawer_back`** (מגירה שנשלפה חזרה והמשכפל משלים אותה),
  **`drawer_back_part`** (ההחלטה להשלים מחיצה: על איזו מגירה, כמה טווחים, כמה חתיכות במחיצה), **`drawer_stranger`** (דיסק אחר הוכנס לחריץ ואינו מצטרף).
  ‏`key` = איזה מופע (`<שם>@<שניות>`, `<שם>/p<מחיצה>`, `<שם>|<serial>`), ו-`text` = המשפט, בעברית. המשפט נכתב פעם אחת לכל (סוג, מפתח) בעבודה, ולכל היותר 30
  משפטים לעבודה (`ROUND_NOTES_MAX`; מה שמעבר נזנח ונאמר ביומן הסוכן); ‏`job_reset` מנקה. ה-JSON נבנה פעם אחת בכתיבה. **בשרת:** `server/agent/round_notes.py` --
  ‏`well_formed` זונח איבר פגום **לבדו** (סוג לא מוכר, מפתח או משפט ריק או לא מחרוזת, מפתח מעל 120 תווים), וחותך משפט מעל 300 תווים (לא זונח);
  ‏`record` כותב כל משפט ליומן פעם אחת (`drawer_back` / `drawer_back_part` / `drawer_stranger`, עם `machine` ו-`round_id`): בזיכרון התהליך, ואחרי
  אתחול -- בבדיקה ביומן עצמו. אין טבלה חדשה ואין שינוי בסכמה. ‏`schema` נשאר 1 (שדה אופציונלי). **אינו S45/G1:** המשכפל עדיין אינו מדווח לשרת מעבר השלמה,
  והמנוע אינו יודע שמגירה משלימה -- זה רק היומן.
- **`wave_senses` — מה שהמשכפל עצמו חש בגל חתיכות** (‏#3041, ‏#3125: חושים S46–S50; הכרעת נדב 15/11 שהמוח לומד את יכולת המשכפל מכל גל), אובייקט אופציונלי ברמה העליונה של דיווח סבב (`agent/lib/restore/wavesense.sh`, ‏`wave_sense_json` דרך `machine_extra_json`). נמדד רק במעבר קבלה של מנוע החתיכות: בתחילת המעבר (`chunk_loss_mark`) נפתח חלון, ובכל `WAVE_SENSE_S` שניות (ברירת מחדל 5) נסגר חלון ונכתב הסיכום של הגל עד עכשיו. הצורה: `{"window_s": <שניות>, "windows": <כמה חלונות נסגרו>, "cpu": [...] | null, "nic": {...} | null, "disks": {...}}`. **‏`cpu`** (‏S48, ‏S49) — לכל ליבה: `{"core", "busy", "busy_max", "irq", "softirq", "softirq_max", "net_rx_ps", "net_rx_ps_max"}` — ‏`busy`/`irq`/`softirq` = אחוז מזמן החלון האחרון (`/proc/stat`; עסוק = לא idle ולא iowait), ‏`net_rx_ps` = softirq של NET_RX לשנייה בחלון (`/proc/softirqs`), ו-`*_max` = החלון הגבוה בגל. **‏`nic`** (‏S50) — `{"iface", "ethtool", "rx_missed", "rx_no_buffer", "ring_rx", "ring_rx_max"}`: ‏`rx_missed` = הפרש `statistics/rx_missed_errors` ב-sysfs מתחילת הגל, ‏`rx_no_buffer` = הפרש `rx_no_buffer_count` של `ethtool -S` (igb/e1000e), ‏`ring_rx`/`ring_rx_max` = ה-RX של `ethtool -g` (הנוכחי והמרבי של הכרטיס, נקרא פעם אחת בתחילת הגל). **‏`ethtool: false` = אין ethtool במכונה — "לא זמין"**, ו-`rx_no_buffer`/‏`ring_rx`/‏`ring_rx_max` הם `null`, לעולם לא 0. ‏`nic` הוא `null` כשאין `IFACE`. **‏`disks`** (‏S46, ‏S47) — לכל מגירה לפי שם: `{"util", "util_max", "inflight", "inflight_max", "w_ms", "w_ms_max", "util_first_max"}` מ-`/proc/diskstats` (**`util_first_max`** — #3555: ה-util הגבוה של **המעבר הראשון** בלבד, ממנו נלמד קצב הכונן; `null` = לא נקרא או סוכן ישן): ‏`util` = אחוז ה-io_ticks מזמן החלון, ‏`inflight` = בקשות בתור ההתקן ברגע סגירת החלון, ‏`w_ms` = זמן הכתיבה חלקי הכתיבות שהושלמו בחלון (`null` כשלא הושלמה כתיבה). **עיקרון 5:** חוש שלא נקרא הוא `null` ולא 0 — `/proc/stat` שלא נקרא = `"cpu": null`, מגירה בלי שורה ב-diskstats = `null`, מונה שירד (הכרטיס אותחל) = `null`, ו-`windows: 0` = עוד לא נסגר חלון. **בשרת:** `server/brain/wavesense.py` — `well_formed` שומר כל ערך כמו שנשלח, וערך פגום (טיפוס לא נכון, שלילי, אחוז מעל 100) הוא `null` **לבדו**; סיכום שאינו אובייקט אינו נשמר, והקודם נשאר. נשמר בטבלה `wave_senses` — שורה לכל (`session_id`, `mac`), מוחלפת בכל דיווח (`record`), ואחרי 90 יום מסוכמת לזיכרון המוח (`brain_memory`, ‏kind ‏`machine`, ‏`memory.SOURCES`) ולא נמחקת; הקריאה דרך `memory.knowledge` בלבד. **אבחון בלבד:** אף כלל אינו קורא אותו עדיין — הלמידה וההחלטה הן של #3041. ‏`schema` נשאר 1 — שדה אופציונלי; הסכמה של ה-DB עלתה ל-23.
  **#3064 (K9), ‏`kernel` ב-`wave_senses`:** מפתח נוסף ברמה העליונה, `{"<dev>": [שורות] | null}`: לכל מגירה, שורות ה-ATA של הפורט שלה ב-`dmesg` מאז תחילת היעד (עד 20, אותו סינון של `ata_capture` ב-`failmark.sh`: מהחריגה הראשונה, בלי הרעש שאחרי איפוס). **רשימה, גם ריקה = ‏dmesg נקרא**; **`null` = לא נקרא** (אין dmesg, ריק, או שפורט ה-ATA של המגירה לא ידוע) ואינו "קרנל נקי". המפתח חסר = סוכן שלא שולח אותו. השרת: `wavesense.well_formed` שומר, ו-`wavesense.kernel_lines(conn, session_id, mac, serial)` מוצא את המגירה לפי הסידורי כמו `reports._bound_serial` ומעביר ל-`cause.judge(kernel=...)` בנקודות D11, D12, D14, D15 (`chunksend._tell_cause`). בלי זה K9 קיבל `kernel=None` בכל נקודה של המנוע.
  **#3064 (B5, X13), ‏`server/brain/parallelhttp.py`:** מכל דיווח שנושא `wave_senses`, לכל מגירה, זמן הריקון של התור = `inflight × w_ms`, ונרשמת `B5/PARALLEL_HTTP` (ישות `machine`, ה-MAC) **רק כשהמצב של המגירה משתנה**: ‏`OPEN` (עד 250ms: היה פותח HTTP במקביל לזרם), ‏`CLOSE` (מ-1 ש', ובין השניים בלי מצב קודם), ‏`UNMEASURED` (‏`inflight` או `w_ms` הם null; **#3440:** חלון בלי כתיבה שהושלמה שולח `w_ms: null`, ואז נלקח `w_ms_max` של הגל, והראיה `w_ms_from=window|wave_max|none:no_writes|none:no_counters` אומרת ממה, ושניהם ריקים = `UNMEASURED`; **#3819:** `none:no_writes` = המונים נקראו (`inflight` מספר) ואף כתיבה לא הושלמה בגל, `none:no_counters` = מונה הדיסק לא נקרא בכלל; אין מילוי באפס ואין הסקה שהתור ריק). בין שני הספים המצב הקודם נשאר. בראיות: ‏`drawer`, ‏`drain_ms`, ‏`inflight`, ‏`w_ms`, ‏`w_ms_from`, ‏`util`, ‏`start_ms`, ‏`stop_ms`, ‏`was`. **צל בלבד:** אין ביצוע (כותב יחיד ב-chunkcast לא נבנה). ‏`brain_veto_mode=off` = לא מחושב ולא נרשם.
  **#3064 (K12, נדב 15/11), ‏`server/brain/cpucap.py`: כוח העיבוד של השרת.** לפני פתיחת סבב (`open_round`) או גל (`_attach_wave`) נרשמת ב-`brain_decisions` (כלל `K12`, פעולה `CPU_GATE`) החלטה: ‏`OPEN`, ‏`WAIT` (ב-`predicted` שניות עד שגל חי מסתיים, `unit` = `s`) או `UNDECIDED` כשליבות, למידה (פחות מ-3 גלים שנמדדו) או PSI לא נקראו. הקלט: `cores` (זיקה ו-`cpu.max`), ‏PSI `some avg10`, וכמה מעבד גל עולה (חציון עד 20 גלים אחרונים ב-`server_io`: ‏`result_json.server.unit_cpu`, ואחרת סכום `server_cpu`+`children_cpu`+`chunkcast_cpu` כשכולם נקראו; חלקי `nic_tx_mbps`). שדה חדש: ‏`result_json.server.unit_cpu` ו-`peaks.unit_cpu` (ליבות, מה-cgroup של היחידה; `null` = לא נמדד). ‏`GET /health` מקבל שורה `brain_cpu` ("השרת מחזיק עד ~N גלים במקביל (נלמד מ-M גלים)", או "עדיין לא נלמד") רק כשה-hook הוזרק (`main.py`). ההגדרה `brain_cpu_gate` (`true`/`false`, חסר = `false`): רק `true` מחזיק ‏`WAIT` בפועל (`open_round` מסרב ב-409, ו-`_attach_wave` מנסה בדופק הבא); `UNDECIDED` לעולם אינו מחזיק. שני הספים (`HEADROOM`, ‏`PSI_BUSY`) ניחוש, לא מדידה. ‏`brain_veto_mode=off` = לא מחושב.
  **#3064 (K13, נדב 15/11), ‏`server/brain/services.py`: השירותים שהסבב צריך.** באותן נקודות נרשמת `K13`/`SERVICES_FOR_ROUND`: ‏`READY`/`BLOCKED`/`UNDECIDED`, עם סיבה בעברית ("TFTP כבוי, הסבב ייכשל"). dnsmasq ו-imagesrv: `systemctl is-active` (קוד יציאה **ופלט** יחד: ‏`0`+`active` פעיל, ‏`3`+`inactive`/`failed` כבוי, כל השאר "לא נבדק"); TFTP/DHCP/HTTP/NTP/syslog: פורט מאזין ב-`ss`. dnsmasq, TFTP ו-HTTP נדרשים תמיד, ‏DHCP רק כשהשרת מוגדר לשרת אותו. **ממליץ ואינו מדליק:** שורת `brain_services` ב-`GET /health` (רק כשהוזרקה), ובה `actions: [{"id", "label_he", "url"}]` לשירותים מהרשימה הסגורה `tftp`/`http_boot` שנמדדו כבויים. ‏`POST /api/console/brain/services/{id}/start` (מנהל בלבד): 404 = אין שירות כזה; 409 = שירות בלי כפתור (‏`dhcp`, ‏`dnsmasq`, ‏`ntp`...), שאינו נמדד כבוי, או ‏`tftp` כשיש סבב חדר, גל חי או משיכה חיה (הדלקתו מפעילה מחדש את dnsmasq; מה שלא ניתן לבדוק נחשב עסוק; ב-`actions` של השורה הוא מופיע עם `disabled: true` ו-`reason_he`, והקונסולה מציגה "יש סבב פעיל" במקום כפתור); ובהצלחה `{"ok", "verified", "detail", "service"}` -- ‏`verified` רק כשהסוקט מאזין אחרי ההפעלה. אותו מתג כמו `PUT /ports/{id}` (`port:<id>`), ושורת יומן `port_toggle`.
  **#3478 (B59), ‏`server/brain/rxlimit.py`:** במעבר הטרמינלי של מכונה בגל (`done`/`failed`/`partial`) נרשמת שורה אחת `B59/RX_LIMIT` ב-`brain_decisions` (ישות `machine`, ה-MAC; `point` = `<mac>/rx`; `mode=shadow`): מה הגביל את הקצב בצד המקלט. הקלט כולו כבר ב-DB: ‏`session_members.udp_drops_json` (‏`rcvbuf`, ‏`inerrors`, ‏`abandoned`, ‏`rcvbuf_asked`, ‏`rcvbuf_bytes`, ‏`pass_word`), ‏`wave_senses` (דרך `wavesense.numbers`), ‏`senses` של הדיווח הסופי (‏`rx`, ‏`http`, ‏`psi`) ו-`session_members.cpu_json`. פסקים, לפי סדר עדיפות קבוע (מהקרוב לחוט): ‏`NIC_DROPS` (‏`rx_missed` ועוד `rx_no_buffer` לפחות `NIC_DROPS_MIN` = 300 חבילות בגל; #3558: "מעל 0" הפעיל אותו ב-60% מהמכונות, ומתחת לסף הספירה היא רק ראיה, `nic_drops_min=` ב-`evidence`), ‏`RX_DROPS` (‏`rcvbuf`/`abandoned` מעל 0, ‏`inerrors` מעל `rcvbuf`, או `rcvbuf_bytes` קטן ממה שביקשנו; גל חתיכות אינו מדווח `rcvbuf_asked`, ולכן נלקחת ברירת המחדל של הקוד, 16MB, והראיה אומרת `default`), ‏`CPU_BOUND` (כל הליבות מעל 85% בחלון האחרון, הכרעת נדב 15/11, או `cpu.throttle_delta` מעל 0), ‏`DISK_BOUND` (‏`util` מרבי מעל 90%, או `rx.busy` מעל 0), ‏`STALLED_PASS` (‏`pass_word` = `stalled`), ‏`NO_LIMIT_SEEN` (ארבעת החושים נמדדו ואין אות), ‏`NO_LIMIT_PARTIAL` (בנמדדים אין אות וחוש אחד לפחות לא נמדד), ‏`NOT_MEASURED` (אף חוש לא נמדד). כל האותות שפעלו כתובים ב-`reason`; ב-`evidence` כל חוש עם ערכו או `unmeasured`, ו-`unmeasured=<רשימה>`. ‏`null`/חסר = לא נמדד, לעולם לא 0. ‏`http.curl_failed` מעל 0 מוסיף משפט לסיבה, בלי פסק. **ספי ההתחלה הם הערכה ולא נמדדו על ברזל. צל בלבד:** אין פעולה; ‏`brain_veto_mode=off` = לא נקרא ולא נרשם. **לא נבנה:** פסק לכל מעבר (מוני המקלט מצטברים לגל).
  **#3816 (K17), ‏`senses.tune` ו-`server/brain/drawertune.py`:** שדה נוסף ב-`senses` של המכונה, `{"decode": "shared"|"each", "nice": 0-19, "direct": 0|1, "drawers": <מגירות חיות>, "cpus": <מעבדים לוגיים> | null, "partition": <אינדקס>}` -- **הבחירה האפקטיבית** של `drawer_tune` (`agent/lib/restore/drawerfeed.sh`) במחיצה האחרונה, נכתבת ל-`$RUN_DIR/drawer_tune.json` (נמחק ב-`job_reset`). `null` = `drawer_tune` לא רץ (מנוע חתיכות, שיכפול מקומי) או סוכן ישן; `cpus` שלא נקרא הוא `null`, לעולם לא 0. במעבר הטרמינלי נרשמת שורה `K17/DRAWER_TUNE` (ישות `machine`, `point` = `<mac>/drawer_tune`, `mode=shadow`, `outcome='n/a: shadow'`): `OBSERVED` או `NOT_READ`. **אין סף חדש ואין שינוי התנהגות:** הסוכן ממשיך לבחור לבד והשרת אינו כותב ל-`tune`. "2 מגירות" (שבו `auto` עובר ל-`shared`) = `measured`, Testrunner i7-10700 על 2 CPU לוגיים, 18/10, מדידה אחת. **תקרת הפינוי של הזרם היא 120000 ms** (`chunkcast.c` `CC_WRITE_STALL_MS`, `fanout.c` `STALL_EVICT_MS`, ופי 2 ב-`drawerfeed.sh`), והמפה `A29` (`decisions-map-1118.md`) תוקנה לאותו ערך (Issue #3852). הקוד לא שונה. תקרת הפינוי עוד לא מדווחת כאן.
  **#3659 (אפיק #3653, הכרעת נדב 18/11; נקודה A27), ‏`server/brain/fill.py` (`limits`): גבולות ההשלמה הם החלטה של המוח, והסוכן מבצע.** ל-`FILL_SOURCE` של K5 נוספה שורה אחת לכל (גל, מגירה, מחיצה): ‏`rule: "K-FILL"`, ‏`point: "A27"`, ‏`action: "FILL_LIMITS"`, ישות `disk` = ה-serial, ‏`verdict` = `NEIGHBORS_THEN_HTTP` (המקור `NEIGHBOR`/`NEIGHBORS`: שכנות קודם, ומה שלא הוכח שנכתב שלם ב-HTTP) או `HTTP_ONLY`. בראיות: התקרה (תקציב K5), ‏`bad_max`, רצפת השכן-משכפל (`peer_speed`) ו-`word_s`; **הערכים הם אלה שהיו קבועים בסוכן** (‏`NF_BAD_MAX` 3, ‏`PF_SPEED_BPS` 1MiB/s ו-`PF_SPEED_S` 30, ‏`FILL_WORD_S` 6), ולכן אין שינוי התנהגות בצל. מקור `PASS` או `NONE` = אין החלטה ואין שורה. **ב-`enforce`** התשובה נושאת: ‏`fill[serial].bad_max` (חתיכות שלא הגיעו שלמות משכנה לפני שלא שואלים אותה עוד -> `$RUN_DIR/neighborfill.bad`), ‏`fill[serial].word_s` (כמה מחכים לתשובת המוח על מדידה, מהמדידה הבאה -> `$RUN_DIR/fillword.word_s`; 1-60), ו-`peer_fill[serial].speed_kibs`/`speed_s` (ההוראה לשכן-משכפל). **אין החלטה** (הכלל נפל, צל, שרת ישן, מילה שאינה מספר שלם בטווח) = הסוכן משתמש בקבוע שלו ורושם ביומן שלו איזה (‏`no word from the brain for: ...`, ‏`אין החלטה: שכנות קודם, ואז HTTP`). **התקרה של 100MiB/s בסוכן** (`NF_CAP_MAX_MIBS`) חלה רק כשאין מילה: מילה של המוח (`budget_bps`) או `NF_CAP_MIBS` מחליפה אותה, ואת התקרה העליונה קובע `fill.CEILING_BPS`. ‏`schema` נשאר 1: שדות אופציונליים. **לא נבנה:** אימות על ברזל (needs:metal) והפעלת `brain_peer_mode`.
  **#3657 (אפיק #3653, הכרעת נדב 18/11), ‏`server/brain/silence.py`: חיות הגל בשרת, המוח מחליט והשרת מבצע.** הסף וההשוואה עברו מ-`room.py` למוח, ובשרת נשארו איסוף העובדות וביצוע התוצאה. נרשמות ב-`brain_decisions` (`mode=shadow` כברירת מחדל; `off` מחליט ואינו רושם), החלטה לפני הביצוע ותוצאה אחריו (`outcome`): **‏`K-LOST`/`MARK_LOST`** (נקודה `S22`, ישות `machine`, ה-MAC; `round_id` = הגל): ‏`LOST` (חבר גל שלא דיווח התקדמות מעל סף האובדן בפועל (`server/agent/timing.py:effective_lost_seconds`); הראיות: מצב, החותמת ומקורה, הגיל והסף), ‏`FUTURE` (חותמת בעתיד = קפיצת שעון, מכוילת ל'עכשיו' ואינה אבוד) או `UNMEASURED` (אין חותמת: לא נמדד, לא נרשם ולא מסומן). מחיקת יומן הכתיבה **לא עברה** ונשארה מאחורי הווטו K2/D21. **‏`K-STALL`/`STREAM_STALL`** (נקודה `S23`, ישות `round`): ‏`STREAM_STALLED` כשכל המגירות הכותבות (שתיים לפחות, כולן נמדדו) עצרו 180 ש' ומעלה; נרשמת רק הכניסה לעצירה, והתוצאה נסגרת כשהיא נגמרת. **#3723:** אחרי `send_done` של הגל (שורת יומן עם `round_id` = הגל) הפסק הוא `STREAM_ENDED` ("לא רלוונטי": המגירות רק מסיימות לכתוב, אין זרם שיכול לעצור) ולא `STREAM_STALLED`; עצירה שנפתחה לפני כן נסגרת בתוצאה "השידור הסתיים" ולא נרשמת מחדש, ושידור שלא ידוע שהסתיים נשפט כמו קודם. התווית `stream_stalled` ב-`GET /api/console/room` לא השתנתה. **‏`K-REWAKE`/`REWAKE`** (נקודה `S24`, ישות `round`): ‏`SEND` (הערה N מתוך 6, כל 60 ש' מאז שהגל נפתח, רק למחשבים השקטים), ‏`FAIL` (אחרי 6x60 ועוד 180 ש' לאתחול הסבב נכשל בשם המחשבים; מחשב דלוק שמחזיק תוצאות נספר רק לקראת הכשל) או `CALIBRATE` (חותמת פתיחת הגל בעתיד ואין הערה שנשלחה למדוד ממנה: מכיילים ל'עכשיו'); 'ממתין' אינו נרשם. שורות היומן `room_rewake` ו-`room_wake_failed` ללא שינוי. **‏`K-SILENT`/`SILENT_PULL`/`SILENT_TASK`** (נקודה `S30`, ישות `machine`; `round_id` = מזהה המשיכה או המשימה): ‏`FAIL_SILENT` (משיכה שאין ממנה שום דיווח מעל 600 ש', או `lost_wait_seconds` ועוד 180 כשזה יותר; משימה `running` שאין ממנה דיווח ואין בה בייט חדש מעל 600 ש', ורק 600 ש' אחרי שהשרת עלה), או `FAIL_REPORTED` (משיכה שכל חבריה במצב סופי ולא כולם `done`: המכונה אמרה שנכשלה); נרשמת רק ההכשלה, לפניה, והתוצאה אחריה. `KEEP` ו-`UNMEASURED` (חותמת שאינה נקראת) אינם נרשמים ואינם מכשילים. ניקוי אזור הביניים של קליטה שנכשלה (`silent_tasks`, #1915) לא עבר ונשאר פעולת השרת. המוח שנפל מחזיר `UNDECIDED` (שורה אחת לכל כלל וגל): השרת אינו מסמן, אינו שולח WoL, אינו מכשיל, והתווית אינה מוצגת.
- **יכולת הקבלה הנלמדת של משכפל** (‏#3041, ‏LR24; הכרעת נדב 15/11) — **אינה שדה בדיווח**, ואין בה שינוי סכמה: השרת מחשב אותה מדיווח הגל (`udp_drops`, `wave_senses`, `senses.rx`, וקצב הגל מ-`wave_rates`) במעבר הטרמינלי `done` של משכפל (`capability.learn`), ושומר אותה לתמיד ב-`brain_memory` (‏`kind=machine`, ‏`key=<MAC>`, ‏`source=capability`; `memory.remember`): `clean_bps` (המקסימום = הקצב הגבוה ביותר בלי אובדן), `limited_bps` (המינימום = הקצב הנמוך ביותר שבו המכונה עיכבה), `cpu_at_best`, `cpu_at_loss`, `link_mbps`, `iface` ו-`best_at`. **רק עיכוב של המכונה נלמד** (אובדן, או כל הליבות מעל הרף הנלמד, כשהדיסקים לא עמוסים — `busy` ב-rxstats או util); עיכוב של דיסק או חוש שלא נקרא אינם נלמדים (עיקרון 5). **#3554: CLEAN = "קיבל לפחות X" דורש שהגל הגיע ל-X:** `achieved_bps` (גל חתיכות: `wave_rates.stream.chunk.achieved_bps`; udpcast: `stream_bps` x 8, שהוא בייטים לשנייה) לפחות `drive_rates.KEEP_UP` x הקצב שהתבקש, **והדיסקים נמדדו ולא פיגרו** (`disks_behind` הוא `false`, לא `null`). אחרת פסק עם שם ושום דבר לא נלמד: `DISK_BOUND` (הדיסקים פיגרו), `NOT_PUSHED` (הגל לא הגיע ל-KEEP_UP מהקצב: השולח, הדיסק או הרשת עצרו אותו, והמשכפל לא התבקש לקבל X), `UNDECIDED` (הקצב שהושג, או אם הדיסקים פיגרו, לא נקרא). ברזל 16/11 (RS-1): אובדן 0, `disks_behind`, הושגו 419.6Mb/s מתוך 669 -- ונרשם CLEAN. `brain_decisions.evidence` נושא עכשיו גם `achieved_bps=`. **היכולת** (`capability.learned`, בביטים לשנייה) קיימת רק כשיש אות `limited_bps`, והיא מחליפה את 'כרטיס × 90%' ב-B48 (`wavesplit`), ב-K3 (`linkwarn`, `waveeta`). החלפת כרטיס (`iface`) או שינוי מהירות קישור שנקראה מאפסים אותה: שורת יומן `capability_reset` ושורה ב-`brain_decisions` (`LR24`/`MACHINE_CAPABILITY`, פסק `RESET`). **#4090: מהירות הקישור נבדקת בכל hello** (`nic_link.speed_mbps`, `capability.reset_on_hello`): כשהיא שונה מזו שהיכולת נשמרה מולה (`link_mbps`), היא מתאפסת **באותו hello**, לפני ה-precheck של הסבב ולפני חיזוי ה-ETA של הגל הבא (`brain_decisions` נושא `seen_at=hello` בראיות); האיפוס בסוף הגל נשאר רשת ביטחון (`seen_at=wave_end`). hello בלי מהירות (`nic_link` חסר, `speed_mbps` ‏`null`/`-1`/לא מספר) **אינו מאפס**: "לא נקרא" אינו "השתנה". מהירות ידנית של המפעיל (`nic_speed.manual`) אינה נשפטת על ידי ה-hello. **צל:** ההשפעה על קצב הגל נרשמת (`LR24`/`WAVE_RATE_LEARNED`) ואינה מבוצעת.
- **`drivers` — תוצאת הנחת הדרייברים** (‏#720, סעיף 16), אובייקט אופציונלי ברמה העליונה, שנשלח **מהרגע שהשלב רץ** (הסוכן כותב `drivers.json` ו-`build_progress` מצרף אותו): `{"state": "staged", "packages": ["intel-i219-nic"]}` / `{"state": "no_match", "packages": []}` / `{"state": "skipped", "packages": [], "reason": "not_windows"}` / `{"state": "failed", "packages": [], "error": "sha256 mismatch: …"}`. **שדה חסר = השלב לא רץ** (סוכן ישן, או דיווח שקדם לו) — ואינו `no_match`. השרת שומר אותו ב-`session_members.drivers_json` (‏`COALESCE` — דיווח בלי השדה משאיר את הקודם; ערך פגום — `state` שאינו אחד מארבעת אלה, `packages` שאינו רשימת מחרוזות — נזנח), מחזיר אותו לקונסולה כ-`members[].drivers` ב-`/api/console/overview`, ורושם ביומן **פעם אחת**, עם המעבר הטרמינלי: `drivers_staged` / `drivers_failed`. ‏`failed` **אינו** מפיל את השחזור: "הושלם, דרייברים לא הונחו" הוא מצב שהקונסולה מציגה ליד המחשב (עיקרון 5), לא כשל שקט. ‏`schema` נשאר 1 — שדה אופציונלי. **‏`drivers.boot`** (‏#1331, סעיף 17 צעד 5א) — אובייקט אופציונלי; מ-15/11 גם כשאין חבילה (‏`no_match`, ‏`skipped`/`no_model`, מגירה בלי חבילה לדגם), לא רק כשהחבילות הונחו: `{"state": "enabled"|"already", "service": "storahci"}` / `{"state": "skipped", "reason": "unknown_bus"}` / `{"state": "failed", "service": "stornvme", "error": "…"}`. ‏`boot` פגום נזנח **לבדו** (שאר `drivers` נשמר); ‏`failed` נרשם ביומן `boot_storage_failed` פעם אחת עם המעבר הטרמינלי — גם למגירה (‏`targets[].drivers.boot`, עם ` name=` של החריץ). **‏`drivers.linux`** (‏#1331 T8, סעיף 17 צעד 1ל) — אובייקט אופציונלי, רק ביעד לינוקס (לצד `state: "skipped"`, ‏`reason: "not_windows"`): `{"state": "generic"|"hostonly"|"unsupported"|"failed"|"skipped", "module": "nvme"|"ahci", "kver": "6.12.48+deb13-amd64", "initrd": "/boot/initrd.img-…", "os": "Debian GNU/Linux 13 (trixie)", "error": "…"}` (‏`skipped` נושא `reason: "unknown_bus"` במקום `error`; כל שדה מלבד `state` אופציונלי). **רק `generic` הוא ראיה שהדיסק יעלה על bus אחר**; ‏`hostonly` = ה-initramfs נבנה למכונה המקורית ואין בו את מודול ה-bus של הדיסק — אזהרה; ‏`unsupported` / ‏`failed` = **לא נבדק** — אזהרה, לא "תקין" (עיקרון 5). ‏`linux` פגום נזנח לבדו; ‏`hostonly`/`unsupported`/`failed` נרשמים ביומן `linux_initramfs_warning` (חומרה `warn`) פעם אחת עם המעבר הטרמינלי — גם למגירה (‏`targets[].drivers.linux`). **התצוגה** (מוקאפ הדרייברים גרסה 2, אושר 17/10): שורה מתחת לפס של כל דיסק — בקונסולה (‏`roundDskHtml` בדף החדר, ‏`driversHtml` בשורת החבר) ובגואי הנייטיבי (‏`lc_bay_drivers` ב-`lcbay.c`, במסך "שיכפול במקביל" ובמסך ההפצה של מחשב הבנייה). **אפור** = הונחו ("דרייברים הונחו (N חבילות): …", ועם `boot.state=enabled` גם "דרייבר האחסון <svc> הוגדר לעלייה") או אין חבילה / לא נבחר דגם; **כתום** = `failed` — "לא הונחו", המחשב יעלה בלעדיהם (#856); **אדום** = `boot.state=failed` — "דרייבר האחסון <svc> לא הוגדר לעלייה — <error>", הדיסק עלול לא לעלות (0x7B): הכרטיס/השורה באדום והערה אדומה מתחת לחדר. ‏`already`/`skipped`/חסר אינם מוסיפים דבר. **שורת לינוקס** (‏#1331 T8): ביעד לינוקס `drivers.linux` **מחליפה** את "דרייברים דולגו — האימג' אינו Windows" (‏`linuxDriversText` ב-`console.js`, ‏`lc_bay_linux` ב-`lcbay.c`, אותן מילים — `tests/test_linux_drivers_line_1331.py`): **אפור** = `generic` ("קובץ האתחול כולל את מודול הדיסק (nvme) — נבדק, הדיסק אמור לעלות גם על בקר אחר") או `skipped` (עם `unknown_bus`: "סוג החיבור של הדיסק לא מוכר — קובץ האתחול לא נבדק", בגלוי); **כתום** = `hostonly` ("קובץ האתחול כולל רק את בקר הדיסק של המחשב המקורי — עלול לא לעלות כאן"), `unsupported`, `failed` ("לא נבדק" אינו "תקין"). אין אדום ואין הערה מתחת לחדר, וסיכומי "הונחו / לא" של הגואי אינם סופרים אותה. `linux` שה-`state` שלו אינו אחד מחמשת הערכים נזנח לבדו. לגואי זה מגיע בקובץ המצב: למחשב הבנייה — `room_drawer=` שדות 21–23 (אחרי שדות הביטול 18–20 של #1386) (`boot` state/service/error, ‏`guistate.sh`); למחשב השיכפול, שכתב את התוצאה בעצמו ל-`targets/<dev>/drivers.json` — ‏`drawer=` שדות 13–17 (אחרי שדות הביטול 11–12 של #1386) (state/detail/boot-state/boot-service/boot-error, ‏`drvgui.sh`); ביעד לינוקס מתווספים **אחרי** שדות ה-boot: למחשב הבנייה `room_drawer=` שדות 24–26, ולמחשב השיכפול `drawer=` שדות 18–20 — `linux-state|module|error-or-reason` (כל אחד רק כשיש אובייקט `linux`; בלעדיו הרשומה כמו שהייתה, 23 ו-17 שדות). בלי הקובץ הרשומה נשארת בת שנים-עשר שדות (השלב לא רץ), וקובץ ש-jq אינו קורא אינו מתפרסם כתמונה (עיקרון 5).
- **`drivers.boot` מוצג ליד כל `drivers.state`** (‏#3418): מאז #1331 (הכרעת הבעלים 15/11) דרייבר האחסון הופך ל-boot-start גם בלי חבילה, ולכן `drivers.boot` נשא גם ליד `no_match` / `skipped` (`no_model`) / `failed`. ‏`boot.state=failed` מוצג **באדום ובאותו נוסח** ("דרייבר האחסון <svc> לא הוגדר לעלייה — <error>", ו"הדיסק עלול לא לעלות (0x7B)") בכל `state`: בקונסולה (‏`driversTone` / `driversOutcomeText` / `driversHtml`), בגואי הנייטיב (‏`lc_bay_drivers`), ובהערה מתחת לחדר; השורה הקיימת של ה-`state` נשארת מעליו בקונסולה. ‏`enabled` / `already` / `skipped` ליד `state` שאינו `staged` אינם מוסיפים דבר (האפור נשאר). שדות הגשר (‏`drvgui.sh`, ‏`guistate.sh`) לא השתנו — הם נשאו את `boot` בכל `state` גם קודם. ‏`schema` נשאר 1.
- **`state` ברמה העליונה** — `waiting` / `writing` / `verifying` / `naming` / `capturing` / `sending` / `done` / `partial` / `failed`. שלושת האחרונים הם **סופיים**: המכונה אמרה את דברה ואין מה להמתין לה עוד (‏`server/agent/reports.py:TERMINAL`). ‏`sending` (‏#715) הוא מחשב הבנייה שמשדר מהדיסק שלו — משימת `direct_send`, סעיף 3.
- **`partial` — "הושלם חלקית"** (‏#67). מחשב עם כמה יעדים שחלקם הגיעו ל-`done` וחלקם ל-`failed`. עד כאן היו שני מצבים בלבד, ו"מגירה אחת מתוך שלוש שנכשלה" דיווח בדיוק כמו מחשב שכל מגירותיו נכתבו: ברמת היעד הכשל היה גלוי כל הזמן, וברמת המחשב הוא נבלע — וזה מה שהמפעיל רואה (עיקרון 4). ההבחנה:
  - **סופי כמו `done`** — הגל של חדר השיכפולים מסתיים ונפתח הבא. אחרת מכונה שאיבדה מגירה הייתה תולה גל שלם.
  - **אינו הצלחה מלאה** — הדגל `done` של חבר הסבב **אינו** נדלק (ראיה חיובית, עיקרון 5), הקונסולה מציגה "הושלם חלקית" ולא "הסתיים", והיומן רושם `client_partial`. הספירה של הסבב ממילא לפי מגירה: המגירה שנכשלה לא נספרת, נשארת טרייה ונכתבת בגל הבא.
  - **`schema` נשאר 1.** זהו ערך חדש בשדה קיים, לא שדה חדש. **סוכן ישן שממשיך לשלוח `done` על מחשב שאיבד מגירה תקף וממשיך לעבוד בדיוק כמו קודם**: השרת שומר את מה שקיבל, סופר `done` יעד-יעד (ולכן המגירה שנכשלה עדיין לא נספרת ותיכתב שוב), ומסך החדר עדיין מצייר את שורת המגירות עם המגירה האדומה. מה שחסר לו הוא רק המילה ברמת המחשב. הכיוון ההפוך — סוכן חדש מול שרת ישן — אינו קיים במערכת הזו (‏initramfs נבנה מאותו ריפו), ולכן הוא לא נתמך: שרת שלא מכיר `partial` לא יראה בו סיום, והגל ימתין למכונה שכבר סיימה.
- **`bytes_written` / `bytes_total` הם בייטים דחוסים** — כפי שמוגדר בסעיף 7. `bytes_total` של סבב שלם = `total_compressed_bytes` מהמניפסט. שני הצדדים מודדים את אותו זרם, ולכן המספרים בקונסולה ובמניפסט זהים. בסוכן, `bytes_written` הוא סכום המספר האחרון בכל קובץ מחיצה יציב `targets/<dev>/bytes.<n>`; שורה שאינה מספר (כולל שגיאת `pv`) אינה מדידה, וקובץ ריק או בלי מספר תורם אפס. ‏`bytes.raw` הוא רק קישור למונה של המחיצה הנוכחית, ו-`base` אינו חלק מהפריסה עוד (‏#1657).
- **הדיווח האחרון של עבודה נשלח סינכרונית והתשובה נקראת** (‏#101). דיווח תקופתי הוא "שלח ושכח" — הוא ייחזור בעוד שתי שניות. הדיווח שאומר שהעבודה נגמרה אינו חוזר: הוא **הראיה החיובית** שעליה השרת מדליק את `session_members.done`, ולכן הסוכן שולח אותו אחרי שהוא עוצר את הלולאה (כותב אחד ל-`progress.json`), קורא את קוד התשובה, ומנסה שוב עד תקרת ניסיונות (`FINAL_REPORT_TRIES`, ברירת מחדל 5). ‏**200 הוא האישור היחיד** — ‏`{"ok":false}` מוחזר עם 400. מכונה שהתקרה נגמרה בלי אישור **אינה מאתחלת ואינה נכבית**: היא נעצרת עם הודעה, כי אתחול ממנה נענה באותו סבב `running` ובאותו שחזור (לולאת שחזור). **ארבעת** המסלולים — סבב כיתה, חדר שיכפולים, משיכת יוניקאסט **וקליטת אימג'** — עוברים דרך `report_final` אחת (‏#127). בקליטה זה חמור אף יותר: הצעד הבא הוא `poweroff -f` והדיסק נשלף, ולכן גם דיווח ה-`failed` נשלח סינכרונית, ומכונה שלא קיבלה אישור **נעצרת עם הודעה במקום להיכבות** — משימה פתוחה מול מחשב כבוי אינה מצב שאפשר לפענח.
- **הדיווח האחרון נשמר בשרת יעד-יעד** (לא רק כסכום): ביעד `done` של
  session השרת מוסיף את `serial` שממופה ל-`dev` ב-hello האחרון ברגע
  הדיווח; הוא אינו סומך על serial שהלקוח שלח. סבב חדר השיכפולים סופר
  בסוף הגל רק יעד שה-`dev` וה-serial השמור שלו עדיין תואמים למגירה
  המחוברת (ראו כללי הגלים לעיל).
- **דיווח סופי חוזר הוא idempotent.** חבר שכבר `done`/`partial`/`failed`
  מחזיר `{"ok": true}` בלי לשנות state, ‏`targets_json` או `updated_at`
  ובלי שורת יומן נוספת. אחרי `done`, ‏hello מיידי מאותה מכונה אינו
  מחזיר שוב את אותו סבב. דיווח ל-session שמצבו `failed` או `closed`
  נדחה כ-`not_open`; אלה שני מצבים שונים בנתונים אף שהתשובה לדיווח זהה.
- **‏`session_id` בתשובה — הראיה ששער הכתיבה דורש** (‏#2657). דיווח סבב
  שנרשם לחבר **פעיל** (לא טרמינלי) בסבב `open`/`running` עונה
  `{"ok": true, "session_id": "<המזהה שבדיווח>"}` (ו-`cancel` כשיש, #1386).
  התשובה ה-idempotent של חבר שכבר סיים (למעלה) נשארת `{"ok": true}` **בלי**
  המזהה, וכך גם דיווח משימה ודיווח `held`. **הסוכן אינו נוגע בדיסק לפני
  התשובה הזו:** אחרי `job_reset`/`target_init` ולפני `progress_loop`,
  ‏`session_open_gate` (‏`agent/lib/core/opengate.sh`) שולח את הדיווח הראשון
  (`waiting`) סינכרונית וממשיך רק על `ok: true` עם **אותו** `session_id`.
  ‏`not_open`, ‏`not_member`, חבר שכבר סיים, שגיאה, אין תשובה, גוף שאינו
  JSON, `ok` בלי המזהה או עם מזהה אחר — ‏`die_local` לפני שערי ה-SMART/RAID,
  בדיקת הכתיבה, ה-TRIM והטבלה (עיקרון 1, עיקרון 5). חל על **שני** המסלולים
  שנפתחים מתשובת hello: התחנה הבודדת (`do_restore`) וחדר השיכפולים
  (`do_restore_drawers`) — ובהם גם המקבלים של הפצה ישירה (#715), שהם גל
  רגיל. השחזור מהגואי (`single_restore.sh`) נפתח במשיכה: מזהה בתשובת
  `pull_open` אינו לבדו ראיה, ולכן אותו שער רץ גם שם על `PULL_SESSION`, לפני
  בדיקת הכתיבה והטבלה (סעיף "משיכת יוניקאסט"). **מקור השידור** של
  הפצה ישירה (`direct_send`) אינו כותב לדיסק; לפני הדאטגרם הראשון הוא כבר
  דורש ראיה חיובית — ‏`PUT /direct/<task>/manifest` עם האסימון (‏`curl -f`).
  ‏`schema` נשאר 1: שדה חדש בתשובה; שרת ו-initrd נפרסים יחד.
- **‏`not_open` על סבב עוצר את מסלול המגירות כולו** (ברזל 17/10). עד אז
  ‏`progress_loop` עצר רק את עצמו, והמסלול הראשי המשיך לטבלה ולזרם מול
  שולח שכבר יצא. עכשיו הלולאה משאירה `$RUN_DIR/session-closed` (מזהה
  הסבב), ו-`run_restore_drawers` עוצר עליו לפני בדיקת הכתיבה והטבלה, בין
  מחיצות, ובאמצע ההמתנה לזרם (‏`WAIT_ABORT_FILE` של `wait_progress` הורג
  את הצינור). כל מגירה חיה נכשלת בשמה — "השרת סגר את הסבב -- הכתיבה
  הופסקה" — והמכונה נעצרת על `the server closed this round -- writing
  stopped`, שמגיע לקונסולה כ-`prompt` של דופק ההמתנה. מסלול התחנה הבודדת
  (`restore.sh`) עוד אינו קורא את הסמן.
- **‏`reason` ב-`not_open` — למה הסבב נסגר** (‏#1928, S4 ‏20/10). כשה-session
  ‏`failed` ויש לו `failed_reason`, התשובה היא `{"ok": false, "code": "not_open",
  "error": "...", "reason": "<failed_reason>"}`. ‏(FI O1, 21/10) סבב `closed` שמשתמש
  מחובר סגר — עצירת הסבב מהקונסולה או מחדר השיכפולים (‏`session_close` ביומן עם
  המשתמש) — ‏`"reason": "המפעיל <user> עצר את הסבב"`. סבב שהשרת סגר בעצמו (גל
  שהסתיים, משיכה שנגמרה — ‏`session_close` בלי משתמש), או `failed` בלי סיבה, — בלי
  השדה. ‏`progress_loop` כותב אותו ל-`$RUN_DIR/session-closed.why`
  **לפני** הסמן, ו-`round_closed_why` (‏`verdict.sh`) נותן למגירה "השרת סגר את
  הסבב: <reason> -- הכתיבה הופסקה"; בלי הקובץ — הנוסח הישן. השולח כותב לקובץ
  מחיצה שאינו בספרייה "קובץ מחיצה חסר באימג' <id>: <file> — האימג' חסר או פגום
  בשרת" (‏`send_failed`), וזה ה-`failed_reason`. **נעילת אימג':** מחיקה מהקונסולה
  כבר מסורבת (409) כשהשידור הפעיל או החדר הפעיל משתמשים בו, ומ-#1928 גם משיכה
  (יוניקאסט) פעילה. הזזה ידנית של התיקייה בשרת אינה ניתנת לנעילה מכאן.
- **"בטל דיסק זה" — `cancel` בתשובה ו-`cancelled` ביעד** (‏#1386, נדב 17/10). תשובת דיווח **סבב** (`session_id`) נושאת, כשיש בקשות, `{"ok": true, "cancel": [{"dev": "sdb", "who_he": "על ידי nadav"}]}` — כל בקשת ביטול מהקונסולה או ממחשב הבנייה (‏`POST /api/console/room/drawer/cancel`, סעיף 3) למכונה הזו בגל הזה, שהסוכן עוד לא דיווח שבוצעה. ‏`who_he` הוא מה שמסך מחשב השיכפול כותב ("בוטל <who_he>": ‏`על ידי <user>` מהקונסולה, ‏`ממחשב הבנייה (<user>)` מפורט הסוכן). הסוכן (`agent/lib/restore/cancel.sh`, ‏`cancel_drawer` ב-`verdict.sh`) מקבל רק מגירה שכותבת, הורג את ה-zstd שלה (‏fanout מקבל EPIPE ומפיל רק אותה — המנגנון של #1603), מחכה שה-partclone שלה ייצא, מוחק את טבלת המחיצות (ראשית וגיבוי — אותה מחיקה של #1388, רק על הדיסק שהריצה כתבה לפי הסידורי, #1427), ומדווח את היעד **`"state": "cancelled"`**. ביטול ממסך מחשב השיכפול עצמו (המקש של המגירה, בלי כניסה — כמו הכרעת SMART) אינו עובר בשרת קודם: הוא מגיע כ-`cancelled` בלי בקשה, והשרת רושם אותו כ"ממסך מחשב השיכפול". **‏`cancelled` אינו `failed`:** אין `ata_log`, ולכן אין `disk_failures` (‏#874) — בסבב הבא הדיסק ירוק ונכתב רגיל; והוא אינו `done`, ולכן `_tally` אינו סופר אותו כנכתב. ‏**הסידורי שנסגר הוא זה שבמלאי של המכונה המדווחת** באותו `dev` (‏#2421, ‏`room._own_serial`) — לא `targets[].serial` שבדיווח: סידורי בדיווח שאינו זה שבמלאי אינו סוגר כלום (כך גם `skipped`); ‏`done` נקשר כך כבר ב-`reports.stamp_done_serials`. ‏**(#1936, ‏FI O2 21/10) הביטול סופי לסבב:** `_tally` סוגר את הסידורי ב-`room_rounds.cancelled_serials` — כמו אדום (‏#1760): המגירה אינה טרייה, אינה פותחת גל, אינה מעירה ואינה נכתבת שוב בגל הבא של אותו סבב (‏`target_ports` מוציא את החריץ שלה). ‏`remaining_drives` = ‏`target_drives − written_drives − skipped_drives − ` המבוטלות; אחת נכתבה ואחת בוטלה מתוך 2 — ‏`room_done … written=1/2 cancelled=1`, לא `room_wave` ולא `room_failed`. גל שבו מגירה בוטלה אינו "גל מת" (‏`room_failed` נשאר לגל שאף מגירה לא נכתבה, נסגרה או בוטלה בו). ‏GPT שלא נמחק (אין סידורי / המחיקה נכשלה) — היעד עדיין `cancelled`, ו-`error` אומר "טבלת המחיצות לא נמחקה" (עיקרון 5). המצב העליון: מגירה שבוטלה אינה נספרת לא כנכתבה ולא כנכשלה — שאר המגירות `done` → ‏`done`; **כולן** בוטלו → ‏`partial` (המכונה סיימה את חלקה בלי לכתוב), לא `failed`. היומן: ‏`room_drawer_cancelled` ("בוטל על ידי …") נרשם **כשהיעד מדווח `cancelled`** — הראיה — פעם אחת, במעבר.
- **בקליטת אימג'** הדיווח נשלח עם `task_id` במקום `session_id`, ו-`targets` מחזיק ערך אחד — דיסק המקור. `state` העליון מקבל את הערך `capturing`. הדיווח נשמר יעד-יעד ב-`tasks.targets_json`, כמו בסבב, ומשם `capture_progress` שולף אותו לקונסולה.
- **`stage` — שלב הקליטה** (‏#980 §4, אופציונלי, **רק בדיווח עם `task_id`**): אחד מ-`ntfs_check` (בדיקות המקור — GPT, מחיצות, מצב שינה) · ‏`shrink` (בדיקת המקום בשרת + כיווץ) · ‏`stream` (קריאה, דחיסה, sha256 והעלאה) · ‏`restore_size` (החזרת מחיצת המקור לגודלה) · ‏`verify` (ה-PUT של המניפסט, ואחריו האימות ברקע — ‏#1470: **השרת** כותב את `verify` כשהמניפסט מתקבל, כי המשימה כבר אינה פתוחה לדיווחי הסוכן). הסוכן כותב אותו ל-`$RUN_DIR/stage` (‏`capture_stage`, ‏`capturesink.sh`) ו-`build_progress` מצרף אותו; קובץ חסר = השדה חסר. השרת שומר `tasks.stage` ו-`tasks.stage_started_at` (‏`now` רק כשהשלב **השתנה**); ערך שאינו ברשימה, או דיווח בלי השדה (סוכן ישן), משאירים את השלב הקודם — לא מוחקים ולא ממציאים (עיקרון 5א: לא נגזר מ-bytes). ‏"PXE" אינו שלב של הסוכן — הוא `state: pending`.
- **בקליטה `bytes_total` נשאר 0, ובכוונה** (‏#435). המונה (‏`fanout -P`, עד #1438 ‏`pv`) סופר בייטים **דחוסים** (אחרי zstd), ואת הגודל הדחוס אי אפשר לדעת מראש — ולכן אין לו מכנה. השרת מקפל `0` ל-`null` (`progress_view.capture_progress`), והקונסולה מציגה פס **בלתי-מוגדר**, לא `0%`. **בסיום** — כשהמניפסט מתקבל והמשימה עוברת ל-`verifying` (‏#1470; עד אז: נסגרת כ-`done`) — השרת ממלא את `bytes_total` מ-`total_compressed_bytes` שבמניפסט (‏#1370); ערך שאינו מספר שלם אי-שלילי אינו מנוחש, והשדה נשאר כמו שהיה. "אין מכנה" ו"לא התקדמנו" הם שני מצבים שונים ואסור לרנדר אותם זהה (עיקרון 5, בצורתו התצוגתית).
- **`source_progress` — המכנה האמיתי, בציר הלא-דחוס** (‏#435). מכיוון ש-`bytes_*` דחוסים ואין להם סוף ידוע, הסוכן מוסיף ליעד הקליטה אובייקט `{"partition": N, "blocks_read": R, "blocks_total": T}` — אחוז ה-partclone של המחיצה הנקראת עכשיו, שאותו `agent/lib/core/progress.sh` גוזר מ-`partclone.log` (‏`Space in use … Blocks` ו-`Completed: P%`). הוא נשלח **רק בקליטה** (guistate.sh היה מעדיף אותו על מכנה בייטים אמיתי בסבב), ורק כשנקרא בשלמותו: `0 < partition ≤ 128`, ‏`0 ≤ blocks_read ≤ blocks_total`, ‏`blocks_total > 0`. חסר, סותר, או בלתי-קריא → השדה **מושמט** (לא אפס), והקונסולה חוזרת לפס הבלתי-מוגדר. השרת מאמת שוב ב-`capture_progress` לפני שהוא מעביר.
  - **מאיפה האחוז** (‏#1254): ‏partclone כותב ל-`-L` (‏`partclone.log`) את הכותרת — ‏`Starting to clone device (/dev/sdaN)` ו-`Space in use … Blocks`, ומהן המחיצה והמכנה — ואת שורת ההתקדמות (‏`\rElapsed: … Completed: P%`) הוא מדפיס ל-**stderr**. עד #1254 ה-stderr הלך ליומן הסוכן, ולכן על ברזל (‏10/10, ‏tsk_749e) הדיווח יצא בלי `source_progress` אחרי 50.8GB. ‏`capture.sh` שומר אותו ב-`targets/<dev>/partclone.err`, **מאופס לכל מחיצה** (ולכן אחוז של מחיצה קודמת לא נמשך), ומצרף אותו ליומן אחרי המחיצה. ‏`_source_progress_json` לוקח ממנו את ה-`Completed:` האחרון בלבד; בלי הקובץ (‏`directsend.sh`) — מה-`-L` כמקודם. ⚠️ שהאחוז יוצא ל-stderr ולא ל-`-L` — מסקנה מהקוד ומהסימפטום, לא מדידה של partclone חי; האימות הוא קליטה על ברזל.
  - **`partition_seq` ו-`partitions_total`** (‏#1254, אופציונליים, בתוך `source_progress`): "מחיצה K מתוך M". ‏M = מספר השורות ב-`$RUN_DIR/parts.txt` (טבלת המחיצות שהקליטה עוברת עליה, כולל swap ומחיצות שנקראות כ-`partclone.dd`), ‏K = המקום של `partition` בה — **מקום, לא אינדקס**: טבלה 1,2,5 ומחיצה 5 = ‏`3` מתוך `3`. בלי הטבלה, או כשהמחיצה אינה בה — שניהם מושמטים והשאר נשלח. השרת מעביר אותם רק כששניהם int ו-`0 < partition_seq ≤ partitions_total ≤ 128`; סתירה מורידה **את שניהם בלבד**, והאחוז נשאר. הקונסולה (‏`progress.js`) מציגה "N% · מחיצה K מתוך M", ובלעדיהם "N% · מחיצה P (בלוקים)" כמקודם.
  - **`partitions` ו-`compression` — פירוט הקליטה לקונסולה** (‏#1505, אופציונליים, ביעד הקליטה, **רק בדיווח עם `task_id`**). הסוכן (`agent/lib/capture/capturedetail.sh`) בונה את `$RUN_DIR/cdetail.txt` — שורה למחיצה בטבלה שהקליטה עוברת עליה — ו-`build_progress` נושא אותה: `"partitions":[{"index":N,"role":"esp|msr|recovery|windows|linux|swap|data","fs":"ntfs|vfat|ext4|…|unknown","size_bytes":B,"used_bytes":B|null,"state":"waiting|shrinking|reading|done"}]` ו-`"compression":"zstd-<רמה>"` (‏`CAPTURE_LEVEL`). ‏`size_bytes` — גודל המחיצה כרגע (נבנה מחדש אחרי הכיווץ, לכן מכווצת מראה את הגודל החדש). ‏`used_bytes` — מ-`_used_bytes` (preflight, ובקליטה ישירה כשהמחיצה נפתחת); **`null` = לא נמדד, לא אפס**; ל-swap `0` (נרשמת ולא נקראת, כמו במניפסט). ‏`state`: ‏`shrinking` רק בזמן ש-`ntfsresize` רץ על המחיצה (`shrink.sh`), ‏`reading` מהרגע ש-partclone נפתח עליה, ‏`done` אחרי שה-sha256 שלה נקרא. ‏`role` מתחיל כניחוש מ-GUID ומתעדכן לערך הסופי (‏#1369) כשהמחיצה נקראת. הקריאות בסוכן הן `… 2>/dev/null || :` — הטבלה היא תצוגה, וחסרונה אינו עוצר קליטה; בלי הקובץ השדות **מושמטים** (לא רשימה ריקה). **השרת** (`server/library/capture_detail.py`) מנקה לפני השמירה: רשימה פגומה — אינדקס כפול/מחוץ ל-1..128, `state` לא מוכר, תו מחוץ ל-`[A-Za-z0-9_.+-]`, מספר שלילי או לא שלם, יותר מ-128 — **נזרקת בשלמותה** (מחיצה שהושמטה היא סכום שגוי), והדיווח עצמו מתקבל; `compression` שאינו `zstd-N` נזרק. **מה שנגזר בשרת** ומוצג ב-`GET /api/console/tasks` כ-`capture_detail` (ראו שם) — ‏`bytes done` של מחיצה, קצב ו-ETA — כי רק לשרת יש היסטוריה של דיווחים.
  - **בדף האימג'ים** (‏#1254): שורת קליטה בתהליך מציגה את ההתקדמות בעמודת "בשימוש" — "נקלט… N% · מחיצה K מתוך M", ובלי מכנה "נקלט… X GB נכתבו לשרת · הסך לא ידוע" (‏`bytes_written`, דחוס). עמודת "אימות" אומרת "בסוף הקליטה": ‏sha256 נבדק כשהאימג' נכנס לספרייה (עיקרון 6).
- **היעד של הקליטה נרשם לפני הבדיקה הראשונה** (‏#106), ולכן הוא מופיע בדיווח גם כשהקליטה נדחתה בלי שזז בייט אחד: אין דיסק כזה, הכונן אינו GPT, לא נמצאו מחיצות, לא הצלחנו לחשב את פריסת המחיצות. **השדה `error` לא השתנה** — הוא פשוט מתמלא גם במצבים האלה, ולכן `schema` נשאר 1 וסוכן ישן שאינו ממלא אותו נקלט כרגיל. כל סירוב הוא **הודעה משלו**: "אינו GPT" ו"אין מחיצות" הם שני דברים שהטכנאי עושה בהם שני דברים שונים, וקיפולם למחרוזת אחת הוא בדיוק מה שעיקרון 5 אוסר. עד #106 ארבעתם הגיעו לקונסולה כ-`failed` **בלי `error`**, כי הסיבה נכתבה ליומן שיושב ב-tmpfs ונמחק באתחול.

---

## 5. כתיבת שם מחשב

- **No Linux partition** (#2586): a readable partition plan with no `role: "linux"` makes `_mount_linux` return 5 before any mount. Hostname returns exit 1 and `{"ok":false,"error":"אין מחיצת לינוקס במניפסט","code":"no_linux_partition"}`. An attempted mount that fails retains `mount_failed`; a mounted non-btrfs partition without `/etc` retains `no_etc`. `hostname.json` keeps the code; `name_this_machine` forwards the Hebrew error with the prefix `שם המחשב לא נכתב: ` into the target error. Server reports and overview, the console, and native GUI display that text unchanged; they do not translate hostname codes.

מורץ אחרי השחזור, לפני אתחול.

**קלט:**
```json
{
  "target_dev": "sda",
  "partition_role": "windows",
  "hostname": "LAB1-05"
}
```

**פלט:**
```json
{ "ok": true, "hostname": "LAB1-05", "method": "offline-registry" }
```

- **`partition_role`** — `windows` או `linux`, לפי מה שיש במניפסט. Windows: הרג'יסטרי offline (`method: "offline-registry"`). לינוקס: `/etc/hostname` ושורת `127.0.1.1` ב-`/etc/hosts` (`method: "etc-hostname"`).
- **dual-boot — שתי המחיצות במניפסט** (‏#107): השם נכתב **לשני הצדדים**, כל צד בנפרד, וכשל בצד אחד אינו מבטל את השני. הצלחה של שניהם: `method: "offline-registry+etc-hostname"`. כל מצב אחר הוא `ok:false` עם `code` שאומר **מה כן נכתב**: ‏`named_windows_only`, ‏`named_linux_only`, ‏`named_neither` — וה-`error` נושא את השגיאה של הצד שנכשל (או של שניהם), למשל "‏`the linux side was not named (windows was): could not mount the linux partition`". עד #107 נכתב רק צד ה-Windows, ו-`ok:true`.
- **שורש btrfs** (‏#89): קודם העיגון הרגיל (ה-subvolume ברירת המחדל — ב-openSUSE זה השורש עצמו). אין בו `/etc` → מעוגן ה-top level (‏`subvolid=5`), והשורש הוא **הילד היחיד** שיש בו `etc/` — ‏`@` של אובונטו, ‏`root` של פדורה, או כל שם אחר. לא מנחשים שם: אפס מועמדים = `code: "no_root_subvolume"`, יותר מאחד = `code: "ambiguous_root_subvolume"`, ומחיצה שעוגנה בלי `/etc` (לא btrfs) = `code: "no_etc"`. שלושתם נפרדים מ-`mount_failed` (לא עוגן). עד #89 נוסה רק `subvol=@`, וכל כשל נקרא `mount_failed`.
- **קובץ שאינו קובץ רגיל** (‏#2486): מחיצת הלינוקס מעוגנת `nodev,nosuid`, ולפני הכתיבה `/etc/hostname`, ‏`/etc/hosts` ו-`/etc/hosts.new` חייבים להיות קובץ רגיל או לא קיימים. קישור (מוחלט או `../..` — הוא נפתר בשורש של הסוכן, לא של האימג'), התקן, FIFO או תיקייה = `code: "hostname_target_not_regular"`, וה-`error` נוקב בקובץ. לא נכתב דבר, ולא דרכו.
  גם קישור במקום תיקיית `/etc` בשורש או בתת־כרך btrfs מחזיר `hostname_target_not_regular` לפני הכתיבה (#3083).
- **Windows שעבר sysprep** (‏#1976, ‏`agent/lib/postdeploy/unattend.sh`): אחרי כתיבת ה-hive נקרא `ImageState` מ-`SOFTWARE\Microsoft\Windows\CurrentVersion\Setup\State`. ‏`IMAGE_STATE_GENERALIZE_RESEAL_TO_*` — שלב ה-specialize ירוץ ויקבע את השם מקובץ התשובות, ולכן השם נכתב גם לשם: לקובץ הראשון שקיים בסדר החיפוש של Setup (`Windows\Panther\Unattend`, ‏`Windows\Panther`, ‏`Windows\System32\Sysprep`; ‏`unattend.xml` ואז `autounattend.xml`, בלי רגישות לאותיות). ‏`ComputerName` קיים (גם `*` או ריק) — מקבל את השם; חסר — נוסף לרכיב Shell-Setup של ה-specialize, או רכיב/שלב חדש; אין קובץ — נוצר `Windows\Panther\unattend.xml` עם ה-specialize בלבד (ה-OOBE נשאר כמו שהיה). ההצלחה היא השם שנקרא בחזרה מהקובץ. כל מצב אחר — אין שינוי ואין קובץ. ‏`ImageState` שלא נקרא, קובץ ב-UTF-16 או שם שלא נקרא בחזרה = `code: "unattend_failed"` (ה-hive כבר נכתב). ‏`method` לא השתנה.
- **כוורת SYSTEM שלא סונכרנה** (‏#1821; ‏**#3167, הכרעת נדב 14/11** — כמו FOG ו-Clonezilla): לפני הכתיבה נקראים מספרי הרצף של כותרת ה-regf (‏offset 4 ו-8). שונים = ‏Windows לא סיים כתיבה, ובעלייה הוא עלול לשחזר מ-`SYSTEM.LOG1/LOG2` מעל השם. **השם נכתב בכל מקרה** ונקרא בחזרה כמו בכוורת נקייה, והתוצאה היא הצלחה עם הערה: `{"ok": true, …, "note": "האימג' לא כובה נקי, ייתכן ש-Windows יחזיר את השם הישן.", "note_code": "hive_dirty"}` (גם ב-dual-boot, בתוצאה המשותפת). כתיבה או קריאה חוזרת שנכשלו — כשל כמו תמיד (`hive_write_failed`). **עד #3167** זה היה סירוב (`ok:false`, ‏`code: "hive_dirty"`) ולא נכתב דבר. הקורא (`name_this_machine`, ‏`name_drawers`) שומר את ההערה ב-`targets/<dev>/note` — **לא** ב-`error`: המגירה ירוקה, הסבב נכבה כרגיל (‏`end_problem` אינו קורא אותה), וההערה עוברת כשדה היעד `note` (סעיף 4). כותרת שלא נקראה = `code: "hive_unchecked"`, ו**לא נכתב דבר** (לא השתנה). לוגים לא ריקים ליד כוורת שמספריה שווים אינם הערה — ‏Windows מתעלם מהם (מפרט regf של Suhanov).
- **צד אחד של dual-boot** (‏#2786): ‏`HOSTNAME_OS=windows` / ‏`linux` בסביבה של `write_hostname` (סבב חדר
  ששלח `session.hostname_os` של ערך אחד) — רק הצד הזה נכתב, והתוצאה היא של הצד הזה בלבד
  (`method: "offline-registry"` / ‏`"etc-hostname"`). ריק — שני הצדדים, כמו קודם. בדיסק עם מערכת אחת
  אין לו השפעה.
- **מגירות של סבב חדר** (‏#2786): ‏`name_drawers` (‏`agent/lib/postdeploy/drawernames.sh`) קורא ל-`write_hostname`
  לכל מגירה `done`, עם השם של החריץ שלה מ-`session.hostnames`, אחרי `assert_target` (‏#2434). התוצאה
  נשמרת ב-`targets/<dev>/hostname.json` המקומי.
- **הדרך לשרת לא השתנתה:** אין שדה חדש. התוצאה נשארת ב-`hostname.json` המקומי, ו-`error` שלה עולה ל-`error` של היעד (סעיף 4, ‏#856) — ערכים חדשים בשדה קיים, ‏`schema` נשאר 1.

**הרכבת השם:** `<prefix>-<suffix>` — הקידומת מהסבב, הסיומת מטבלת ה-MAC. `INS` תמיד באותיות גדולות. שם שאינו `[A-Za-z0-9-]`, שמתחיל או נגמר במקף, או ארוך מ-15, נדחה לפני הכתיבה (`code: "bad_hostname"`), וה-`error` נוקב בשם ובכלל (‏#1977).

**שם מחשב או שרת = hostname באנגלית** (‏#1997, נדב 22/10). כלל אחד — `server/core/hostname_rule.py`: אותיות אנגליות, ספרות ומקף, עד 15 תווים, לא מתחיל ולא נגמר במקף. הוא חל על שם מכונה (בנייה ושיכפול — הוספה, הדבקה ועריכה ב-`registry`; כיתה נשארת 01-99/INS), על שם השרת (‏`POST /api/console/hostname`, האשף, המתקין — `installer/lib/answers.sh`) ועל שם שרת משנה (‏`storage_nodes.check_label` ברישום — **לפני** ה-pairing — ובעריכה). אותו כלל ב-`write_hostname` כאן; טסט (`tests/test_hostname_rule_1997.py`) משווה את הסוכן ואת המתקין לגרסת ה-Python. עברית מותרת רק בשם אימג', תיקייה ודיסק; תווית של קבוצה היא תצוגה ואינה שם מחשב. **שם קיים שאינו חוקי אינו משתנה ואינו חוסם**: השרת מחזיר אותו כמו שהוא, ולצדו את הסיבה — ‏`name_problem` לכל מכונה ב-`GET /api/console/machines`, ‏`label_problem` לכל שרת משנה ב-`GET /api/console/storage-nodes`, ו-`server_name_problem` ב-`GET /api/console/me` (מחרוזת בעברית, או `null` = חוקי). הסקירה מציגה אותם ב"דורש טיפול" עם "שינוי שם". שם קיים של שרת משנה שנשלח שוב כמו שהוא (עריכת קבוצה בלבד) אינו נחסם.

**זהות לינוקס של המשוכפל** (‏#1979): ‏`finish_grow` ב-`grow.sh` (כל מגירה, סבב ושיכפול מקומי; המניפסט ב-`$3`) עובר על **כל** מחיצת לינוקס במניפסט (‏`/boot` ו-`/home` נושאות את אותו type GUID; מחיצה שעוגנה בלי `/etc` אינה שורש ומדולגת), ובכל שורש מרוקן את `/etc/machine-id`, מוחק את `/var/lib/dbus/machine-id` כשאינו קישור, מוחק `ssh_host_*` ומתקין `imagesrv-ssh-hostkeys.service` (‏`ssh-keygen -A` לפני sshd, ב-`multi-user.target.wants`). בלי `/etc/systemd/system` המפתחות נשארים. כשל — היעד `done` עם `error` "‏`זהות הלינוקס לא אופסה: <סיבה>`", כמו הרחבה שנדחתה.

**כשל אינו מפיל את השחזור, ואינו שקט** (‏#856): `name_this_machine` (‏`agent/lib/postdeploy/hostname.sh`) שומר את קוד היציאה של `write_hostname`, וכשהוא לא-אפסי היעד מדווח `done` עם `error` = "‏`שם המחשב לא נכתב: <error>`" — ראו הכלל בסעיף 4. `hostname.json` ב-`$RUN_DIR` נשאר לאבחון מקומי בלבד (tmpfs).

### רשומת האתחול של UEFI אחרי השחזור (‏#433)

שחזור מחיצות משחזר דיסק, לא NVRAM: `Boot####` ו-`BootOrder` יושבים על הלוח, ולכן דיסק משוחזר יכול להיות תקין ובלי רשומת אתחול (זה מה שנראה כ"אין דיסק" ב-F12, ‏#416). `ensure_boot_entry` (‏`agent/lib/postdeploy/bootentry.sh`) רץ מאותו hook כמו הדרייברים — `stage_drivers` ב-`postdeploy.sh`, אחרי השם ולפני הדיווח הסוגר — בשני מסלולי השחזור (הסבב ו-`single_restore.sh`).

| מצב | מה קורה | `bootentry.json` |
|---|---|---|
| האימג' אינו Windows | כלום | `{"state":"skipped","reason":"not_windows"}` |
| מחיצה מוצפנת ב-BitLocker, ואין מחיצת `windows` (‏#1840) | כלום — הכרך לא נפתח | `{"state":"skipped","reason":"bitlocker"}` |
| אין `efivars` (‏Legacy BIOS, או efivarfs שלא נעגן) | כלום — אין API | `{"state":"skipped","reason":"no_efivars"}` |
| יש רשומה ל-`HD(<ESP>,GPT,<PARTUUID של הדיסק הזה>)/…bootmgfw.efi` (גם באותיות גדולות, כפי שווינדוס כותב) | משתמשים בה — **בלי כפילות**, ה-NVRAM סופי | `{"state":"present","entry":"0000"}` |
| אין רשומה | `efibootmgr --create-only` (‏`-C`), ואז **קריאה בחזרה** ב-`efibootmgr -v`: הרשומה חייבת להופיע ולהצביע על ה-ESP של הדיסק הזה | `{"state":"created","entry":"0003"}` |
| הרשומה לא נקראה בחזרה / `BootNext` לא נקרא בחזרה | כשל, בשם | `{"state":"failed","error":"…"}` |

**‏`BootNext`** נקבע לרשומה (קיימת או חדשה) ונקרא בחזרה — האתחול הראשון אחרי השחזור ודאי. **‏`BootOrder` אינו נוגעים בו**: ברשת הזאת התחנות חייבות PXE ראשון, ו-`-c` (בלי `-C`) היה מקדים את ווינדוס לצמיתות.

**הראיה היא הקריאה בחזרה, לא קוד היציאה** (‏R17, עיקרון 5): ‏UEFI מתיר לקושחה להשמיט רשומה שכתיבתה "הצליחה".

**כשל אינו מפיל את השחזור, ואינו שקט** — כמו השם (#856): היעד נשאר `done` עם `error` = "‏`רשומת האתחול (Boot####) לא נוצרה: <error>`" (מצטרף אחרי שגיאת השם אם יש). **מכוון שלא `failed`**: `hello` מציע את הסבב שוב לחבר שאינו `done` (‏`hello.py`, ‏`member_done`), וכשל NVRAM מתמיד היה הופך ללולאת שחזור. `bootentry.json` ב-`$RUN_DIR` הוא לאבחון מקומי בלבד (tmpfs) — הוא **אינו** בדיווח ההתקדמות.

#### רשומות אתחול מתות (‏#2231)

אחרי שחזור או שיכפול הדיסק מביא PARTUUID משלו, וב-NVRAM נשארות רשומות של הדיסק שהיה (עיכוב, "אין התקן אתחול", תפריט). ‏`agent/lib/postdeploy/bootorphans.sh`:

* **`bootorphans_scan`** — קריאה בלבד, נקראת מאותו hook (`stage_drivers`, אחרי `ensure_boot_entry`). כותבת `$RUN_DIR/bootorphans.json` (טמפ'-fs, לאבחון מקומי — **לא** בדיווח ההתקדמות, כמו `bootentry.json`): `{"state":"found","entries":[{"num":"0003","partuuid":"…","label":"ubuntu"}]}` · `{"state":"none"}` · `{"state":"unchecked","reason":"…"}` · `{"state":"skipped","reason":"no_efivars"}`. **מתה = ראיה חיובית בלבד:** נתיב `HD(n,GPT,<uuid>,…)` ו-`<uuid>` אינו PARTUUID של אף מחיצה שהקרנל מונה, **ואחרי שכל מחיצה נקראה**. מחיצה ש-`blkid` לא קרא, אין מחיצות, או `efibootmgr -v` שנכשל = `unchecked` — לעולם לא "הכול מת". ‏PXE, ‏USB, רשת, ‏MBR ורשומות בלי `HD(..GPT..)` אינן מועמדות.
* **`bootorphans_clean NUM…`** — מוחקת **רק** את המספרים שקיבלה; **האישור הוא הארגומנט**, בלי ארגומנט = לא נמחק דבר (קוד 3). כל מספר נבדק מול סריקה **טרייה** (לא סומכים על הרשימה של הקורא), הכול-או-כלום. אחרי `efibootmgr -B -b` הטבלה נקראת בחזרה: המספרים חייבים להיעלם, ‏`BootOrder` חייב להיות מה שהיה פחות הם (**PXE נשאר ראשון; אין `-o`**), ושום `Boot####` אחר לא זז. כתיבה ב-`$RUN_DIR/bootorphans-clean.json`: `cleaned` (קוד 0) · `refused` (3, כלום לא נמחק) · `failed` (1, עם הסיבה).
* **רשימה מלאה וערוץ האישור** (‏#2231, מוקאפ 17 שאושר ב-01/12):
  * **הרשימה:** ‏`boot_entries` ב-hello (סעיף 2) — כל הרשומות עם `dead`, גם של מכונה שעלתה לפני חודש, לא רק אחרי
    שחזור. ‏`bootorphans.json` נשאר לאבחון מקומי.
  * **‏`GET /api/console/machines/{mac}/boot-entries`** (‏**admin**): `{"reported": bool, "state": "ok" |
    "unchecked" | "skipped" | null, "reason", "changed_at" (epoch של השינוי האחרון בטבלה), "order": [...],
    "entries": [...כמו ב-hello...], "dead": ["0003"], "pending": {"id", "nums"} | null, "last": {"id", "state",
    "deleted", "revived", "reason", "at", "by", "nums"} | null, "busy": "<סיבה בעברית>" | null, "supported": bool}`.
    ‏`reported: false` = סוכן ישן או שלא דיווח. ‏`busy` — למה אי אפשר לבקש עכשיו (משימה פתוחה, או סבב חדר פעיל
    למשכפל); ‏`supported: false` = תחנת כיתה (v2). MAC לא תקין → ‏`400`; לא רשום → ‏`404`; לא admin → ‏`403`.
  * **‏`POST /api/console/machines/{mac}/boot-entries/clean`** (‏**admin**) `{"nums": ["0003", "0004"]}` — **בקשה**
    שנוסעת ב-`boot_clean` של ה-hello הבא (סעיף 3). בלי הקלדת מילה (נדב 10/10): האישור הוא חלון האישור בקונסולה, ו-`nums` הוא
    מה שהוצג בו. התשובה `{"requested": N, "id": "bc_…", "nums": [...], "ttl_s": 300}` — **נרשמה, לא "נמחקה"**: הראיה היא
    `last` ב-GET (`deleted` מהסוכן, אחרי קריאה בחזרה). ‏`400` — רשימה ריקה/פגומה/יותר מ-40; ‏`403` — תחנת כיתה (v2) ;
    ‏`404`; ‏**`409`** עם `{"detail": {"code", "error"}}`: ‏`not_reported` (אין דיווח `ok` — אי אפשר למחוק מה שלא
    נקרא) · ‏`not_dead` (רשומה שהדיווח האחרון אינו אומר עליה `dead: true` — **חיה, PXE, לא ידועה (`null`) או לא קיימת**;
    השרת לעולם לא רושם בקשה כזו) · ‏`pending` (בקשה קודמת עוד ממתינה) · משימה פתוחה / סבב חדר פעיל למשכפל (טקסט בלבד).
    בקשה שפגתה אחרי 300 שניות נמחקת ונרשמת. ‏`settings`: `boot_clean_req:<mac>` / `boot_clean_res:<mac>`.
  * **יומן:** ‏`boot_clean_requested` (‏`Boot0003, Boot0004`, עם המשתמש) · ‏`boot_clean_done` (המצב, מה נמחק ומה הוחיה) ·
    ‏`boot_clean_expired`.
  * **שרת משני:** ה-POST אינו ברשימת `CONSOLE_WRITES` של 7700 — מכונה על שרת משני מטופלת בקונסולה שלו.
  ⚠️ ‏**`needs:metal`** — כל השרשרת נבדקה מול `efibootmgr` ו-`blkid` מזויפים (קובץ כ-NVRAM), לא מול NVRAM אמיתי. מה שהברזל
  צריך לאמת מפורט ב-PR #2231. דיסק שה-initramfs אינו רואה (דרייבר חסר) ייקרא "מת" — ולכן המחיקה רק באישור, הרשומה
  מוצגת עם ה-PARTUUID שלה, והסוכן בודק שוב.
* **ערוץ האישור (#3673, אפיק #3653, מוקאפ מאושר 20/11 `m3673` מסך 6, A40; הכרעה טכנית 01/12): השאלה אינה חוסמת.** ‏`_bo_offer` (בסוף `bootorphans_scan`, כשנמצאו עד 8) כותב `$RUN_DIR/bootorphans.ask`
  (`<שניות>|<NUM>:<uuid8>:<שם>,...`, ‏`WAIT_BOOTORPHANS_S`=1800) ואת `bootorphans.floor` (מספר השאלה האחרונה בנקודה, **לפני** ה-hello שנושא את ההצעה); ‏`bootorphans_json` מוסיף אותה ל-hello כ-`boot_orphans`
  בכל hello כל עוד הקובץ קיים. הסבב והפס נסגרים כרגיל; שום דבר לא ממתין. ‏`server/brain/bootorphask.py` (`point = BOOT-ORPHANS`): ‏`leave` ("להשאיר את הרשומות", **ברירת המחדל**: שום דבר לא נמחק בלי אדם שאמר
  כן), ‏`delete` ("למחוק N רשומות", **הרסנית**: כפתור אדום "מחיקת הרשומות", ההשלכה "הרשומות יימחקו מהקושחה של המחשב הזה ולא יחזרו"). ‏`ttl_s` 1800, ‏`who = [admin, machine]`, ‏`rows` = "הרשומות שיימחקו"
  (רשומה / שם / הדיסק שלה "אינו במחשב" + 8 תווים של ה-PARTUUID) עם "רשומות USB ו-PXE לא נמחקות, וסדר האתחול נשמר". אוסף אחר על אותה מכונה = שאלה חדשה והישנה נמשכת (`CANCELLED`); hello בלי השדה סוגר
  אותה; מכונה שכבתה אינה שולחת hello ולכן השאלה פתוחה עד שפקעה, ופקיעה = `leave`, לא תשובה.
* **ההחזרה לסוכן:** ‏`bootorphans_apply` (נקראת מ-`read_answer`, אחרי כל hello): ‏`ask_decided BOOT-ORPHANS "delete leave" <floor>` -- **רק** "answered delete" מאדם, ושאלה חדשה מהרצפה, מריצה
  `bootorphans_clean` על **בדיוק** המספרים שנשאלו (סריקה טרייה, הכול-או-כלום, קריאה חוזרת של הטבלה). כל תשובה אחרת, תשובה ישנה, פקיעה, רצפה שלא נקראה או רשימה שלא נקראה = לא נמחק דבר. הקובץ נמחק
  אחרי תשובה: תשובה אחת, פעם אחת. **"רק כשהמכונה עוד זמינה":** תשובה שמגיעה אחרי שהמכונה כבתה אינה מבוצעת ואינה נשמרת כהרשאה (NVRAM עלול להשתנות); הסריקה של האתחול הבא שואלת מחדש. המסך הנייטיבי
  מציג את השאלה דרך מסך שאלות המוח הכללי (#3654), בלי מסך חדש. ⚠️ לא נבדק על ברזל (`needs:metal`).

---

## 6. מוסכמות רוחביות

| | |
|---|---|
| MAC | lowercase, נקודתיים: `b4:2e:99:07:1a:c4` |
| גדלים | **בייטים**, מספר שלם. אף פעם לא "GB" כמחרוזת |
| זמנים | ISO 8601 עם אזור זמן |
| מזהים | `img_` / `grp_` / `ses_` / `tsk_` + hex |
| מזהה אימג' | `img_` + **שש** ספרות הקסה קטנות (`img_7f3a91`) — זה מה שהשרת מקצה, וזה גם שם התיקייה בספרייה. הצורה נאכפת בשני המסלולים שמכניסים אימג' לספרייה, קליטה וייבוא ארכיון: מניפסט עם מזהה בצורה אחרת **נדחה בשמו** ואינו מנוקה לצורה תקינה (‏#110) |
| שם כרטיס רשת | רשימת-היתר: `[A-Za-z0-9][A-Za-z0-9._:-]{0,14}` — אות/ספרה ואחריה עד 14 תווים מתוך `. _ : -`, כלומר `IFNAMSIZ`. זה השדה היחיד שנכתב לקובץ dnsmasq **כטקסט חופשי**, ולכן שם פסול **נדחה בשמו** ב-400 בשני המסלולים (`POST /api/console/net/interfaces` ו-`PUT /api/console/net/interfaces/{שם}`, גם עם `allow_missing`) ואינו מנוקה לצורה תקינה (‏#102) |
| DHCP vendor class (אופציה 60) | ‏#2040: ה-udhcpc של הסוכן שולח `ImageSrv-agent` (‏`-V` ב-`agent/init` = `AGENT_VENDOR_CLASS` ב-`server/net/dhcp.py`, נבדק בטסט). בכרטיס ההפצה dnsmasq עונה **רק** לתג הזה ול-`PXEClient` (קושחת PXE) — ‏`dhcp-ignore=tag:<הפצה>,tag:!imagesrv-boot` (שם הכרטיס עצמו, שכל בקשה מתויגת בו — תג `set:` של `dhcp-range` עוד אינו קיים כש-`dhcp-ignore` נבדק; נמדד על dnsmasq 2.91); ‏Windows (‏`MSFT 5.0`) ולקוח בלי vendor class לא מקבלים כתובת. הסוכן בוחר כרטיס לפי **server-id** של החכירה (= ה-host של `imagesrv.server`), לא לפי סדר, ומוריד את השאר לכל הריצה |
| קידוד | UTF-8. שמות בעברית מותרים בכל שדה טקסט |
| שגיאות | `{ "ok": false, "error": "...", "code": "..." }` |
| גוף JSON מהסוכן | ‏#2410/#2416 (‏`server/agent/body.py`). **התקרה — בכל נתיב כתיבה בפורט הסוכן** (‏`BodyCap`, middleware של `create_agent_app`: נתיבי `api.py`, ‏`station.py`, ‏`cloner_round.py`, מניפסטי הקליטה וההפצה הישירה, ‏`preflight`, והקיוסק `/api/console/{login,sessions,room…}`), **חוץ** מהעלאת נתוני האימג' `PUT /api/v1/capture/{task_id}/files/{filename}` (‏`STREAM_ROUTES`) — ‏`tests/test_agent_body_cap_2410.py` עובר על כל ה-route-ים. הפענוח בשמו (`read_json`) — ב-`api.py`, ב-`POST /api/v1/agent/sessions`, ב-`cloner-round` וב-`preflight`. עד **1MiB** (`MAX_BYTES`) — ‏`Content-Length` גדול יותר נדחה לפני שנקרא בייט, וגוף בלי `Content-Length` (chunked) נעצר ברגע שעבר את התקרה: ‏`413 payload_too_large`. ‏JSON פגום, עמוק מ-32 רמות (`MAX_DEPTH`), עם `NaN`/`Infinity` או מספר שאינו סופי (`1e999`, ‏#2493), או כזה שהמפענח קרס עליו — ‏`400 bad_json`. מחרוזת (או מפתח) עם surrogate בודד (‏`"\ud800"`) מוחלפת ב-`?` לפני שהגוף מגיע לקוד — ‏`errors="replace"`. הבדיקות האלה קודמות לשער הזהות. ‏`/agent/log` שומר על התקרה שלו (‏128KB, ‏`agent_logs.MAX_BODY`) |
| שדה לא ידוע | מתעלמים, לא נכשלים |
| תוצאת בדיקה | "לא רצה" הוא שדה נפרד מ"לא נמצא" — למשל `checked` לצד `servers` ב-`/api/console/net/interfaces/{שם}/probe`, ו-`reason` שאומר למה לא רצה (‏#2417). היעדר ממצא אינו "נקי" (עיקרון 5) |

---

### DHCP probe failure reasons (#2394)

`ProbeResult.reason` and `GET /api/console/net/interfaces/{name}/probe` use
`link_down` for `ENETUNREACH`/`ENETDOWN`, `port_busy` for `EADDRINUSE`,
`permission` for `EACCES`/`EPERM`, and `os_error` for other socket setup/send
errors. These results always have `checked=false` and empty `servers`.
Other incomplete probes retain their existing explanatory reason text.
An empty server list is clean only when `checked=true`.

Enabling DHCP with an unchecked probe returns HTTP 409 with a Hebrew `detail`
message explaining the reason. For `link_down`, it says the deploy card is
disabled and must be brought up first. `PUT /api/console/net/interfaces/{name}`
does not bring it up. `PUT /api/console/net/config/{name}/deploy` does (#2805):
when the card was admin-down (`admin_up: false`) and the probe says `link_down`,
it runs `ip link set dev <name> up` (no address), waits up to 10 s for carrier
(`link_up: true`), and probes again on the raised link. A failed `ip link`, no
carrier, or an unchecked/positive second probe is a 409 like any other, and
every refusal before the address is applied sets the card back down.
The explicit `ignore_existing` override is unchanged. The raw-socket probe
does not bind UDP port 68, so address-in-use errors do not imply that port is busy.

### DHCP live state and divergence (#762, #2913)

`GET /api/console/net/interfaces` returns, per card, `dhcp_live`
(`state`, `interface_in_conf`, `service_active`, `checked`, `content_checked`,
`detail`) and `dhcp_diverged`. `dhcp_diverged` is true only on positive
evidence that what runs differs from the DB: the card is enabled but not in the
active file (or the reverse), the unit is not active, **or the card's block
(`# --- <name> ---`: range, options, `server_ip`, boot lines) in the active file
differs from the block the DB renders now** (#2913: a save whose `restart` failed
restores the old file, and the card stays in it). `content_checked=false` means
the content comparison did not run (the stored records could not be rendered, or
the file/unit could not be read); it is not "no divergence". The same fields are
in `PUT /api/console/net/interfaces/{name}` -> `interface`, so a failed save shows
the drift in its own reply. The proxy instance file is not compared.

## 10. מחשבים שנופלים לסוכן בלולאה (‏#112)

מכונה בלי משימה ובלי סבב פתוח לקבוצה שלה מקבלת מהתפריט
`set default=local`. `POST /api/v1/agent/hello` ממנה הוא **ראיה חיובית**
שהסוכן רץ אצלה, כלומר שהשרשור לדיסק המקומי נכשל — התסמין של
"לתלמיד לא עולה הדיסק". `hello` הוא ההוכחה; בקשת התפריט אינה מוכיחה
דבר על היעד, ולכן היא **אינה** נספרת כאן (זה תפקידו של `boot_attempts`
ב-#75, שסופר לפי הקשר תחום בזמן).

### מי נספר

‏hello שמתקיימים בו **כל** התנאים:

| תנאי | למה |
|---|---|
| התשובה מסתיימת בדיסק מקומי (`decide(answer).action == LOCAL`) | זו כל ההגדרה: השרת שלח אותה לדיסק, והיא הגיעה לסוכן |
| ה-hello התקבל על כתובת וילן ההפצה (`off_deploy_vlan == false`) | מחוץ לווילן השרת אינו מגיש את שרשרת האתחול; סוכן משם הוא בדרך כלל אשף השחזור (‏#42) |
| אין סבב פעיל לקבוצת המכונה | תחנה שמדברת עם הסוכן בזמן סבב היא תקינה. מסך שמתמלא בכל סבב לא ייקרא |

מכונה **שאינה רשומה** נספרת ומוצגת לפי MAC — אין לה קבוצה, ולכן אין
סבב שיכול להסביר אותה. מחשב שיכפול לעולם אינו נספר: ברירת המחדל שלו
היא מסך ההמתנה של הסוכן (`cloner-wait`, ‏#17), והגעתו מוסברת.

כשלא ניתן לקרוא את מצב הסבב — התוצאה היא "לא ידוע", **לא** "אין סבב":
ה-hello אינו נספר והמכונה אינה מוצגת כחשודה (עיקרון 5, לשני הכיוונים).

### מה נשמר (טבלת `agent_loops`)

`mac` (מפתח), `hits`, `first_at`, `last_at`. טבלה נפרדת ולא עמודה
ב-`net_devices`: שם מלאי קבוע שלא מתאפס, וכאן כל שדה בן-חלוף.

**זו תצוגה חיה, לא ארכיון.** שורה מתארת את הלולאה **הנוכחית**: שתיקה
של `SILENCE_SECONDS` (‏600 — חמישה מחזורים של ~2 דקות שנמדדו ב-#75)
מורידה את השורה, והמונה מתאפס איתה בכתיבה הבאה. ירידה מהרשימה **אינה
"נפתר"**: מכונה כבויה שותקת בדיוק כמו מכונה שתוקנה, ואין אירוע "נרפא".

### מה מוצג — `GET /api/console/health` (admin)

באותו מבנה של כל בדיקת בריאות (`id`/`label`/`state`/`detail`), בסוף
הרשימה:

- `agent_loops` — שורת סיכום. `ok` כשאיש לא הגיע בעשר הדקות האחרונות
  (והנוסח אומר מה **נמדד**, לא "אין מחשבים תקועים"), `bad` כשיש,
  ו-`bad` גם כשהרשימה **לא נקראה** — מסך ריק מפני שהשאילתה נפלה נראה
  בדיוק כמו מסך ריק מפני שהכול תקין.
- `agent_loop:<mac>` — שורה אחת למחשב, לא לכל hello. ה-`label` הוא
  "כיתה ושם" (`כיתה LAB1-05`) או MAC כשאינו רשום, וה-`detail` הוא
  כמה פעמים בלולאה הנוכחית ולפני כמה זמן נראה לאחרונה.

### היומן

`agent_loop` נכתב **פעם אחת ללולאה** (‏`hits == 1`), לא לכל hello, והוא
נשאר אחרי שהשורה ירדה — כך אפשר לשאול "המחשב הזה עשה את זה שלוש פעמים
השבוע" ולזהות דיסק גוסס. `agent_loop_unverified` נכתב כשהספירה עצמה לא
אושרה בקריאה חוזרת.

## 11. מחשבים שפונים מרשת שאינה וילן ההפצה (‏#137)

`POST /api/v1/agent/hello` שהתקבל על כתובת מקומית של השרת שאינה כתובת
וילן ההפצה. הקריטריון הוא בדיוק `off_deploy_vlan` של #42 — ‏`scope["server"]`,
ה-sockname של החיבור, ולא כותרת `Host` שהיא קלט של הלקוח. **כל ספק
עונה "בתוך הווילן"**, ולכן `scope` חסר, שם מארח, או `--server-url`
בלי כתובת מספרית אינם מייצרים שורה.

**זו אינה לולאה.** ‏`agent_loops` (סעיף 10) ממשיך להוציא את המקרה
מפורשות, ובצדק: מחוץ לווילן השרת אינו מגיש את שרשרת האתחול. שתי
הרשימות נפרדות, ומכונה נכנסת לכל היותר לאחת מהן.

**וזו התראה, לא שער.** התשובה שנשלחת למכונה זהה לחלוטין — משימה, סבב,
‏`allowed_images` — ומכונה לא מוכרת ממשיכה לקבל `known:false` ואתחול
מהדיסק (עיקרון 1). הדרישה היחידה שכן משתנה מחוץ לווילן היא הכניסה,
וזו #42 שקדמה לזה.

### מה נשמר (טבלת `off_vlan_contacts`)

`mac` (מפתח), `address` — הרגל של השרת שעליה הבקשה התקבלה, כלומר
מאיזו רשת המכונה מדברת — `hits`, `first_at`, `last_at`. ‏`address`
נדרסת בכל פנייה: מה שמוצג הוא מהיכן היא פונה **עכשיו**.

**תצוגה חיה, לא ארכיון**, ובאותו חלון של סעיף 10 (`SILENCE_SECONDS`,
‏600) — חלון אחד למסך, לא שניים שיסטו זה מזה. ירידה מהרשימה **אינה
"נפתר"**: מחשב כבוי שותק בדיוק כמו מחשב שהועבר לשקע הנכון.

### מה מוצג — `GET /api/console/health` (admin)

- `off_vlan` — שורת סיכום. `bad` כשיש, `bad` גם כשהרשימה **לא נקראה**,
  ו-`ok` כשאין — בנוסח שאומר מה **נמדד** ולא "כולם בשקע הנכון".
- `off_vlan:<mac>` — שורה למחשב, תמיד `bad`. אין כאן דירוג בין
  "לגיטימי" ל"תקלה": לשרת אין ממה להסיק אותו, ואותה פנייה בדיוק היא
  גם משיכת אימג' ידנית וגם מחשב שיכפול בשקע הלא נכון. ה-`detail` אומר
  **מאיזו כתובת** נפתחה הפנייה ומה כתובת וילן ההפצה — בלי זה השורה
  שולחת לחפש במקום הלא נכון.

### היומן

`off_vlan_contact` (‏`<mac> from <address>`) נכתב **פעם אחת לחלון**,
ונשאר אחרי שהשורה ירדה. `off_vlan_unverified` נכתב כשהרישום עצמו לא
אושר בקריאה חוזרת.

### שורת `agent_tls` — "ערוץ הסוכן (TLS)" (‏#4000)

שורה ב-`GET /api/console/health`, רק כש-`main` הזריק את ה-hook (בדיקות והרצה ישירה: אין שורה). היא שואלת את שתי השאלות
שהמכונה שואלת, ו**החמור מבין הממצאים קובע** (כל ממצא נאמר ב-`detail`):

| ממצא | מצב |
|---|---|
| לחיצת-יד כמו של הסוכן מול כתובת השרת והפורט שהמכונות רואות (`server_base`, פורט `http_boot` = 7712) נכשלה: אין מאזין, עלה שפג, עלה של CA אחר או שם אחר | `bad` |
| `http_boot` כבוי על ידי המפעיל (אז לא נבדק) | `off` |
| `ca.img` (#2966) נושא CA אחר מ-`agent-tls/ca/ca.crt` (גובר גם על initrd שנבנה נכון, כי הקרנל פורס אותו מעליו) | `bad` |
| בלי `ca.img`: `initrd.img` / `initrd.img.gui` שליד קובצי הלוואי `<initrd>.ca.pem` ו-`<initrd>.agent-name` נושא CA אחר, שם אחר, או **בלי קובצי לוואי** (נבנה בלי CA) | `bad` |
| ה-CA של השרת, התיקייה, או קובצי הלוואי לא נקראו, או שאין initrd בתיקיית האתחול | `unknown` (לא "תקין", עיקרון 5) |
| לפני שרשת ההפצה הוגדרה | `not_applicable` |
| הכול תואם | `ok` |

אין פורט נפרד לערוץ ה-TLS ואין כללי חומת אש חדשים: מאז #3871 ערוץ ה-TLS הוא פורט הסוכן עצמו (7712), שחומת האש כבר פותחת (`--agent-port`).

## 12. שביל פירורים של האתחול (‏#400)

מחשב שיכפול הוא חסר-ראש **בהגדרה** (#17): אין לו מסך, מקלדת או עכבר.
בין ‏`GET /boot/menu` ל-`POST /api/v1/agent/hello` השרת לא ידע עליו
כלום, ולכן מכונה שנעצרת שם היא חור שחור. זה מה שחסם את הבדיקה
הראשונה על הברזל (‏HP, ‏`78:ac:c0:9b:11:c2`, 2026-09-05).

### `GET /boot/uki-fail?mac=<mac>` (#2442)

GRUB (UEFI) קורא לו כשה-UKI החתום שהוצע לו לא נטען או לא התחיל, ממש לפני שהוא ממשיך לקרנל וה-initrd של היום. תשובה: 200 ובייט אחד, כמו פירור. השרת רושם `uki_boot_failed` ביומן, פעם בעשר דקות לכל מכונה, ורק לפונה שהזהות שלו אומתה מול החכירה (#2411), ורק למכונה **רשומה**, ולא לבדיקה העצמית של השרת ולא לבקשה מחוץ לווילן ההפצה (אותה הכרעה כמו בפירור, #4635); הזיכרון של הריסון חסום ל-1024 מכונות (הישן ביותר יוצא). ה-UKI מוצע בתפריט (`GrubConfig.uki_path` / `uki_recovery_path`, `boot/uki.py`) רק כשהרשומה שליד הקובץ (`uki.efi.json`, מ-`tools/uki_build.py`) תואמת את הקובץ, את `vmlinuz` ואת `initrd.img` שעל השרת עכשיו, ושורת הפקודה שנבנתה לתוכו היא בדיוק זו ש-GRUB היה נותן לקרנל. **עוגן האמון (#4635):** כשהשרת מגיש `ca.img` (#2966) לנתיב הקרנל, ה-UKI מוצע רק אם הרשומה נושאת `ca_sha256` של אותו `ca.img` (`tools/uki_build.py --ca-initrd`, שמכניס אותו כ-initrd שני כמו ש-`initrd A B` טוען אותו); UKI שנבנה בלי CA, או עם CA שהשרת אינו מגיש עכשיו, אינו מוצע, ובמקרה כזה השורה ביומן השרת אומרת למה.

### `GET /boot/step?mac=<mac>&s=<שלב>`

בלי אימות — ‏GRUB אינו יודע להתחבר. **תמיד `200`**, וגוף באורך בייט
אחד (`.`): קוד שגיאה כאן היה שגיאה על מסך האתחול, ובמכונה חסרת-ראש
גם זה חסר ערך. הרישום עצמו יכול להידחות (‏MAC פגום, שלב שאינו
ברשימה) — הדחייה נכתבת ליומן השרת, לא מוחזרת ללקוח.

הפרמטר האופציונלי `up=` נשלח רק מ-`agent/init` עם `agent-net`, כרשימה
מופרדת בפסיקים של `key:seconds`. המפתחות הסגורים הם
`init,modules,nic,link,dhcp,gui` (`boot/trace.py: INIT_MARKS`; ‏`gui` — הגואי הופעל לפני DHCP, ‏#1709), והערכים הם שניות
`/proc/uptime`; מפתח חסר פירושו שהנקודה לא הושגה או לא נצפתה (למשל, בלי
`nic` לא הופיע ממשק תוך 2 שניות). השרת כותב אותם ליומן uvicorn (`boot marks ...`)
**וגם** שומר אותם בטבלה `boot_marks` (‏#2830, ראו להלן). ערך פגום מייצר אזהרה אך
הצעד עדיין נרשם, והסמנים לא נשמרים כלל (לא "0"); אם הצעד עצמו לא נרשם
(מחוץ ל-VLAN, #584, או זהות לא מאומתת, #2411), גם הסמנים אינם נכתבים. התשובה נשארת תמיד
`200` וגוף `.`.

### הרשימה הסגורה (`boot/trace.py`)

**היעדר צעד הוא המידע**, ולכן הצעדים מנויים מראש בקוד — אחרת "לא הגיע
לשלב 3" הוא ניחוש. לפי הסדר:

| # | צעד | מי שולח | מה הוא מוכיח |
|---|---|---|---|
| 1 | `menu` | השרת עצמו | התפריט נמסר |
| 2 | `entry` | ‏GRUB | נכנס לערך ImageSrv |
| 3 | `http-ok` | ‏GRUB | ‏`insmod http` חזר |
| 4 | `pre-linux` | ‏GRUB | לפני משיכת הקרנל |
| 5 | `pre-initrd` | ‏GRUB | הקרנל נטען |
| 6 | `pre-boot` | ‏GRUB | ה-initramfs נטען |
| 7 | `agent-net` | ‏`agent/init` | ‏initramfs נפרק, ‏init רץ, ‏DHCP ענה |
| 8 | `agent-start` | הסוכן | שורת הפקודה, ‏`net.conf` ו-MAC נקראו |
| 9 | `agent-hello` | הסוכן | ‏`build_hello` הצליח, לפני ה-POST |

אין צעד "‏`init` התחיל" לפני `agent-net` **במכוון**: לפני ש-DHCP ענה
אין רשת ואין דרך לדווח.

#### ענף הדיסק המקומי (‏#416) — `LOCAL_STEPS`

רשימה סגורה **שנייה**, הסתעפות אחרי `menu` ולא המשך: מכונה שבחרה
"Boot from local disk" לא תגיע ל-`entry`, ומכונה שנכנסה ל-ImageSrv לא
תגיע לכאן. עד #416 הענף הזה היה היחיד בלי פירורים — והוא זה שנכשל
(מחשב הבנייה, 05/09).

| צעד | מי שולח | מה הוא מוכיח |
|---|---|---|
| `local-entry` | ‏GRUB | נכנס ל-`chain_local` |
| `local-search-ok` | ‏GRUB | ‏`search --file` מצא מטען אתחול (פעם אחת לכניסה, גם אם נמצאו כמה). ‏chainloader מיד אחריו; אם עלה — זה הפירור האחרון |
| `local-search-empty` | ‏GRUB | **יש דיסק** — ‏`probe --driver (hd0)` הצליח — ואף נתיב לא נמצא עליו |
| `local-no-disk` | ‏GRUB | ‏GRUB **אינו רואה (hd0) כלל**. לא "אין מערכת": אין דיסק |
| `local-chain-refused` | ‏GRUB | נמצא ונדחה (‏#61) |

שלושת האחרונים הם מסכי עצירה, ואחריהם אין פירור. ב-`describe`:
‏`next_step` תמיד `null`, ‏`next_label` מתאר את התוצאה שבאה אחרי (לא
צעד), ‏`index/total` הם `1/2` (נכנס) או `2/2` (תוצאה), ו-`stalled`
נדלק **רק** ל-`local-entry` שלא דיווח תוצאה תוך `STALL_SECONDS`.
ב-`idx` (טבלת `boot_steps`) הם ממוקמים אחרי `agent-hello`, כך ש-`menu`
אחריהם הוא אתחול חדש. הפירורים נפלטים **רק בקובץ שיש בו את הפונקציה**
(מכונה רשומה עם ערך ImageSrv): הקובץ הקבוע שעל ה-TFTP רץ כשהשרת שקט,
ומכונה לא רשומה אינה נרשמת (עיקרון 1) — ההבחנה בין המסכים עצמה אינה
תלויה בפירורים ופועלת גם שם.

### מה נשמר (טבלת `boot_steps`)

`mac` (מפתח), `step`, ‏`idx` (מקומו ברשימה), ‏`at`, ‏`first_at`.
**תמונה חיה, לא ארכיון** — שורה אחת למכונה. צעד שאינו מתקדם (אותו
צעד או קודם לו) פירושו אתחול חדש, ואז `first_at` מתאפס.

### מה מוצג — `GET /api/console/net`

לכל התקן נוסף השדה `boot`, או `null` כשאין שביל:

```json
{"step": "entry", "label": "GRUB נכנס לערך ImageSrv", "index": 2,
 "total": 9, "at": "2026-09-05T11:15:49+00:00", "seconds": 421,
 "next_step": "http-ok", "next_label": "מודול ה-HTTP נטען", "stalled": true}
```

`next_label` הוא כל הרעיון: **שם הצעד שלא הגיע**. `stalled` נדלק אחרי
`STALL_SECONDS` (60), **וגם כשלא הצלחנו לקרוא את החותמת** — "לא בדקנו"
אינו "הכל בסדר" (עיקרון 5).

### מה שאסור

הפירור **אינו רשאי להפיל אתחול**. ב-GRUB הקריאה עומדת בשורה משל
עצמה, לא בתוך `if` ולא לפני `&&`; בסוכן `trace_step` מחזיר תמיד `0`
ורושם ליומן שהוא לא נמסר. שורת הפקודה של הקרנל אינה מקבלת דבר
(עיקרון 2) — השביל עובר ב-HTTP בלבד.

**‏`?mac=` אינו זהות** (‏#2411): על וילן ההפצה פירור נרשם רק כשה-MAC תואם את
חכירת ה-DHCP של הכתובת שממנה הבקשה באה — אותה בדיקה כמו בתפריט (‏`identity_refused`/
‏`identity_unverifiable` ביומן, מרוסן לפי #1949). אחרת — ‏200 ל-GRUB ושום דבר לא נרשם,
כמו מחוץ לווילן (#584). בקשה של השרת עצמו (‏`server_source`) נרשמת כמו קודם.

### הבדיקה העצמית של השרת אינה נרשמת (‏#976)

‏`/api/console/health` ו-`/ports` מושכים בחזרה
‏`GET /boot/menu?mac=00:00:00:00:00:00` (עד #1266 — גם `?mac=<MAC רשום>`; וגם
‏`/boot/vmlinuz`, ‏`/boot/initrd.img`) — הראיה החיובית שהשרת מגיש
תפריט בכתובת ההפצה ומה כתוב בשורת הקרנל. הבקשות האלה נושאות את
הכותרת **`X-ImageSrv-Probe: 1`**, והשרת מכבד אותה **רק כשהפונה הוא
השרת עצמו**: ‏`scope["client"]` הוא loopback, או שווה לכתובת המקומית
שעליה החיבור התקבל (חיבור מקומי ל-`http://<כתובת ההפצה>:7711`, מאזין ה-/boot, יוצא
ממנה, לא מ-`127.0.0.1`). בקשה כזו מקבלת את התפריט האמיתי ואינה כותבת
דבר — לא `net_devices`, לא `boot_steps` ולא `boot_attempts` (‏#75).

מכל כתובת אחרת הכותרת **מתעלמת** והבקשה נרשמת כמו כל GRUB — היא אינה
דרך לאתחל בלי להשאיר עקבות. ‏GRUB עצמו אינו שולח אותה לעולם. בלי
הכותרת גם בקשה מ-loopback נרשמת: הסימון הוא הכותרת, לא הכתובת.

---
