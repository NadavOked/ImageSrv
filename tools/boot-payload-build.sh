#!/usr/bin/env bash
#
# ImageSrv — מטען האתחול של התחנות: ה-initrd (אחד או יותר) ו-vmlinuz
# ב-/srv/imagesrv/boot. **מימוש אחד** לשני המקומות שבונים אותו (#1230):
# ‏tools/iso/firstboot.sh בהתקנה, ו-tools/server-upgrade.sh בכל עדכון.
#
# מה נגזר כאן **בכל ריצה** ולכן לעולם אינו נרשם בקובץ הדגלים:
#   * הקרנל — המותקן החדש ביותר שאינו cloud (build_initramfs.sh מסרב
#     ל-cloud, #904). עדכון שרץ אחרי שדרוג קרנל בונה מול הקרנל החדש
#     ומעתיק את ה-vmlinuz שלו; ‏--kernel-version קבוע היה בונה מול הישן.
#   * ‏SOURCE_DATE_EPOCH (#1125) — זמן הקומיט של העץ שנבנה (יש .git), אחרת
#     ‏source_date_epoch ממניפסט ה-ISO (עץ בלי .git, בניית --source).
#     בלי אף אחד מהם — כישלון בשם, לא `date` שקט.
#   * Site CA and expected certificate name, for authenticated HTTPS.

#
# קובץ הדגלים (/etc/imagesrv/initrd.flags) — שורה לכל הרצת
# ‏build_initramfs.sh: רק מה שקבוע (תפקיד ו---output). ‏# ושורה ריקה
# מדולגות. זה הפורמט ש-firstboot כותב (--write-flags) ושהעדכון קורא.
#
# אטומיות: כל initrd נבנה ל-<output>.new; רק כשכולם נבנו ואינם ריקים —
# והקרנל הועתק ל-vmlinuz.new — כולם מוחלפים. בנייה שנכשלה משאירה את
# המטען הקודם שלם, ולכן חזרה לגרסה הקודמת היא גם חזרה ל-initrd שלה.
#
# הודעות ה-runtime ב-ASCII: firstboot מציג את השורה האחרונה על מסך השרת.
#
#   boot-payload-build.sh --http-root DIR (--flags-file FILE | --iso-default)
#                         [--manifest FILE] [--write-flags FILE] [--build-log FILE]
#                         [--version VER] [--lab] [--no-agent-ca] [--require-memtest]
#
# ‏--no-agent-ca (#1076): מטען **כללי** — ה-ISO וה-Release (#1788). מטען מוכן מראש
# מותקן בכל שרת, ולכן אסור שיישא CA של שרת כלשהו: בלי הדגל נאפה ה-CA של המכונה
# שבונה — ובמכונת שחרור זה היה CA זר בכל initrd של כל מכללה.
#
# ‏--version: המחרוזת שנחתמת ב-initrd (agent-version) במקום `git describe`. רק
# מי שבונה מטען מוכן מראש ל-Release מעביר אותה: הוא בונה מהעץ הפרטי, שאין בו
# עדיין התג שיתפרסם (#1788).
#
# ‏--lab (#1630): כל initrd שנבנה עובר את tools/iso/initrd-lab-gate.sh לפני שהוא
# מחליף משהו — אותו שער של ה-ISO ושל ה-USB. גישת מעבדה (overlay, ‏hook, ‏SSH) בלי
# ‏--lab עוצרת את הבנייה והמטען הקודם נשאר. רק build-iso.sh --lab מעביר אותו;
# ‏firstboot וכפתור העדכון לעולם לא — ‏IMAGESRV_EXTRA_OVERLAY שנשאר בסביבה שלהם
# היה מכניס את dropbear ואת מפתח הטכנאי לכל תחנה.
#
# ‏--require-memtest (#2232): memtest86+ של Debian (‏memtest86+x64.efi/.bin ב-IMAGESRV_KERNEL_DIR, ‏/boot) מועתק ל-memtest.efi ו-memtest.bin
# ליד ה-initrd, וה-sha256 שלהם נכתב ל-memtest.sha256 (פורמט sha256sum) -- זה מה שהשרת בודק לפני שהוא מפנה מכונה אליהם.
# **לא מורידים את החבילה כאן.** חסרה: בלי הדגל -- הודעה בשם, והבנייה ממשיכה (שרת בלי בדיקת זיכרון הוא שרת תקין, והכפתור יסרב בשם);
# עם הדגל -- הבנייה נעצרת והמטען הקודם נשאר. מי שבונה מטען מוכן ל-Release או ל-ISO מעביר אותו.
#
# משתני סביבה (לבדיקות): IMAGESRV_MODULES_DIR (/lib/modules),
# ‏IMAGESRV_KERNEL_DIR (/boot), IMAGESRV_BUILD_TMPDIR (/var/tmp),
# ‏IMAGESRV_DATA_DIR (/var/lib/imagesrv — זהות ה-TLS של ערוץ הסוכן, #1076).

set -euo pipefail

say() { printf 'boot-payload-build: %s\n' "$*" >&2; }
die() { say "$*"; exit 1; }

APP_DIR=$(cd "$(dirname "$0")/.." && pwd)
MODULES_DIR="${IMAGESRV_MODULES_DIR:-/lib/modules}"
KERNEL_DIR="${IMAGESRV_KERNEL_DIR:-/boot}"
DATA_DIR="${IMAGESRV_DATA_DIR:-/var/lib/imagesrv}"
HTTP_ROOT=""
FLAGS_FILE=""
ISO_DEFAULT=0
MANIFEST=/etc/imagesrv/iso-release.json
WRITE_FLAGS=""
BUILD_LOG=""
VERSION=""
LAB=""
NO_AGENT_CA=0
REQUIRE_MEMTEST=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --http-root)   HTTP_ROOT="${2:?}"; shift 2 ;;
        --flags-file)  FLAGS_FILE="${2:?}"; shift 2 ;;
        --iso-default) ISO_DEFAULT=1; shift ;;
        --manifest)    MANIFEST="${2:?}"; shift 2 ;;
        --write-flags) WRITE_FLAGS="${2:?}"; shift 2 ;;
        --build-log)   BUILD_LOG="${2:?}"; shift 2 ;;
        --version)     VERSION="${2:?}"; shift 2 ;;
        --lab)         LAB=1; shift ;;
        --no-agent-ca) NO_AGENT_CA=1; shift ;;
        --require-memtest) REQUIRE_MEMTEST=1; shift ;;
        *) die "unknown option: $1" ;;
    esac
done
[[ -n "$HTTP_ROOT" ]] || die "--http-root is required"
[[ -n "$FLAGS_FILE" || "$ISO_DEFAULT" == 1 ]] || die "pass --flags-file FILE or --iso-default"
[[ -z "$FLAGS_FILE" || "$ISO_DEFAULT" == 0 ]] || die "--flags-file and --iso-default are exclusive"

# --- מה בונים: השורות, מהקובץ או ברירת המחדל של ה-ISO -------------------------
lines=()
if [[ "$ISO_DEFAULT" == 1 ]]; then
    # מה שה-ISO מתקין: initrd טקסטואלי, והגרפי למחשבי בנייה ושיכפול (#835).
    # ‏--skip-apt: החבילות כבר מותקנות מה-ISO (tests/test_iso_build.py שומר).
    lines=("--skip-apt --output $HTTP_ROOT/initrd.img"
           "--skip-apt --with-gui --output $HTTP_ROOT/initrd.img.gui")
else
    [[ -r "$FLAGS_FILE" ]] || die "Cannot read $FLAGS_FILE"
    while IFS= read -r line || [[ -n "$line" ]]; do
        [[ -n "$line" && "$line" != \#* ]] || continue
        lines+=("$line")
    done < "$FLAGS_FILE"
    ((${#lines[@]} > 0)) || die "$FLAGS_FILE has no build lines; nothing would be built"
fi

outputs=()
for line in "${lines[@]}"; do
    read -r -a words <<<"$line"
    out=""
    for i in "${!words[@]}"; do
        case "${words[$i]}" in
            --kernel-version|--source-date-epoch|--server-ca|--server-name)
                die "$FLAGS_FILE pins ${words[$i]}; it is derived at build time and must not be recorded ($line)" ;;
            --output) out="${words[$((i + 1))]:-}" ;;
        esac
    done
    [[ -n "$out" ]] || die "Build line without --output: $line"
    outputs+=("$out")
done

# --- הקרנל וה-epoch — נגזרים עכשיו ---------------------------------------------
KVER=$(find "$MODULES_DIR" -mindepth 1 -maxdepth 1 -printf '%f\n' \
    | awk '$0 !~ /cloud/' | sort -V | tail -n1) \
    || die "Could not inspect installed kernels in $MODULES_DIR"
[[ -n "$KVER" ]] || die "No non-cloud kernel found in $MODULES_DIR; is linux-image-amd64 installed?"
VMLINUZ="$KERNEL_DIR/vmlinuz-$KVER"
[[ -f "$VMLINUZ" ]] || die "Missing $VMLINUZ"

if [[ -e "$APP_DIR/.git" ]]; then
    EPOCH=$(git -C "$APP_DIR" log -1 --format=%ct) \
        || die "git log failed in $APP_DIR; cannot derive SOURCE_DATE_EPOCH"
else
    EPOCH=$(python3 -c 'import json,sys; print(int(json.load(open(sys.argv[1]))["source_date_epoch"]))' \
        "$MANIFEST" 2>/dev/null) \
        || die "No .git in $APP_DIR and no source_date_epoch in $MANIFEST"
fi
[[ "$EPOCH" =~ ^[0-9]+$ ]] || die "SOURCE_DATE_EPOCH is not a number: '$EPOCH'"
# #2232: --require-memtest נבדק לפני הבנייה (דקות של בנייה לא נזרקות בגלל חבילה חסרה).
if ((REQUIRE_MEMTEST)) && ! [[ -s "$KERNEL_DIR/memtest86+x64.efi" && -s "$KERNEL_DIR/memtest86+x64.bin" ]]; then
    die "memtest86+ is not installed (need $KERNEL_DIR/memtest86+x64.efi and .bin; apt install memtest86+); the previous payload is untouched"
fi
say "kernel $KVER, SOURCE_DATE_EPOCH=$EPOCH, ${#lines[@]} build(s)"

# Release payloads are generic. Installed servers always bake their own CA.
ca_args=()
CA_FILE=""; CA_NAME=""
if [[ "$NO_AGENT_CA" == 0 ]]; then
    CA_OUT=$(cd "$APP_DIR" && python3 -m server.agent.tls ca --data-dir "$DATA_DIR") || die "Cannot load agent TLS identity"
    { read -r CA_FILE; read -r CA_NAME; } <<<"${CA_OUT//$'\r'/}"
    [[ -s "$CA_FILE" && -n "$CA_NAME" ]] || die "Incomplete agent TLS identity"
    ca_args=(--server-ca "$CA_FILE" --server-name "$CA_NAME")
fi

# --- הבנייה, ל-.new — במקביל (#1465) ---------------------------------------------
# שתי הבניות היו 498 ש' זו אחר זו (שרת המעבדה, 6 vCPU, 16/10); במקביל — הארוכה
# מביניהן. עץ ה-staging (מאות MB לבנייה) הולך ל-/var/tmp שעל הדיסק ולא ל-/tmp,
# שבדביאן 13 הוא tmpfs: שתי בניות במקביל היו שתיים כאלה ב-RAM.
# סדרתי בכל זאת: שורת --with-gui (שתיים כאלה היו מריצות `make -B` לאותו
# native-gui/imagesrv-station-gui) ושורה בלי --skip-apt (נעילת dpkg). כולן בתור אחד.
# הפסק לפי ראיה חיובית בלבד: קובץ rc שאומר 0 ו-.new לא ריק; כל השאר — כשל בשם.
if [[ -n "$BUILD_LOG" ]]; then exec 3>>"$BUILD_LOG"; else exec 3>&1; fi
install -d "$HTTP_ROOT"
BUILD_TMP="${IMAGESRV_BUILD_TMPDIR:-/var/tmp}"
[[ -d "$BUILD_TMP" && -w "$BUILD_TMP" ]] \
    || die "build temp dir $BUILD_TMP is not a writable directory; the previous payload is untouched"
export TMPDIR="$BUILD_TMP"
LOGDIR=$(mktemp -d "$TMPDIR/imagesrv-payload.XXXXXX")
trap 'rm -rf "$LOGDIR"' EXIT
t0=$SECONDS

build_line() {   # build_line <n>: one build_initramfs.sh run; the verdict is $LOGDIR/<n>.rc
    local n=$1 out i rc
    local -a words
    out="${outputs[$n]}"
    read -r -a words <<<"${lines[$n]}"
    for i in "${!words[@]}"; do
        [[ "${words[$i]}" == --output ]] && words[i + 1]="$out.new"
    done
    rm -f "$out.new" "$out.new.ca.pem" "$out.new.agent-name"
    say "building $out (${lines[$n]})"
    # ‏--tools-all (#3056): הבנייה רצה לפני שמפעיל סימן משהו, ולכן אורזים את כל כלי הקטלוג
    # שיש להם מודול; מה שהתחנה מציעה נקבע בזמן ריצה, בתשובת ה-hello.
    if bash "$APP_DIR/tools/build_initramfs.sh" "${words[@]}" "${ca_args[@]}" --tools-all ${VERSION:+--version "$VERSION"} \
        --kernel-version "$KVER" --source-date-epoch "$EPOCH" >"$LOGDIR/$n.log" 2>&1; then
        rc=0
    else
        rc=$?
    fi
    echo "$rc" > "$LOGDIR/$n.rc"
}

serial=()
parallel=()
for n in "${!lines[@]}"; do
    case " ${lines[$n]} " in
        *" --with-gui "*) serial+=("$n") ;;
        *" --skip-apt "*) parallel+=("$n") ;;
        *) serial+=("$n") ;;
    esac
done
pids=()
if ((${#serial[@]})); then
    (for n in "${serial[@]}"; do build_line "$n"; done) &
    pids+=("$!")
fi
for n in "${parallel[@]}"; do
    build_line "$n" &
    pids+=("$!")
done
for pid in "${pids[@]}"; do wait "$pid" || true; done   # the verdict is the .rc files, below

# היומנים לפי סדר השורות, לא משולבים.
for n in "${!lines[@]}"; do
    printf '=== build_initramfs.sh %s ===\n' "${lines[$n]}" >&3
    if [[ -f "$LOGDIR/$n.log" ]]; then cat "$LOGDIR/$n.log" >&3; fi
done

failures=()
for n in "${!lines[@]}"; do
    rc=unknown
    if [[ -f "$LOGDIR/$n.rc" ]]; then rc=$(<"$LOGDIR/$n.rc"); fi
    if [[ "$rc" != 0 ]]; then
        failures+=("Build failed: ${lines[$n]} (exit ${rc:-unknown})")
    elif [[ ! -s "${outputs[$n]}.new" ]]; then
        failures+=("${outputs[$n]} is empty after the build")
    elif [[ -n "$CA_FILE" ]]; then
        # ‏#1076: הבנאי כותב את קובץ הלוואי מתוך העץ שנארז — הראיה שה-CA בפנים.
        cmp -s "${outputs[$n]}.new.ca.pem" "$CA_FILE" \
            || failures+=("${outputs[$n]} was built without the CA it was given")
        [[ "$(cat "${outputs[$n]}.new.agent-name" 2>/dev/null)" == "$CA_NAME" ]] \
            || failures+=("${outputs[$n]} was built without the server name it was given")
    elif [[ -e "${outputs[$n]}.new.ca.pem" ]]; then
        failures+=("${outputs[$n]} carries a CA it was not given")
    fi
done
if ((${#failures[@]})); then
    for f in "${failures[@]}"; do say "$f"; done
    # השורה האחרונה היא מה ש-firstboot מציג: הכשל הראשון בשמו, ולא רק מספר.
    more=""
    if ((${#failures[@]} > 1)); then more=" (+$((${#failures[@]} - 1)) more)"; fi
    die "${failures[0]}$more; the previous payload is untouched"
fi
say "built ${#lines[@]} initrd(s) in $((SECONDS - t0)) s (${#parallel[@]} parallel, ${#serial[@]} in the serial queue)"

# --- #1630: שער המעבדה, על כל .new לפני שהוא מחליף משהו -------------------------
# ‏0 = נקי, או גישת מעבדה עם --lab; כל השאר — גישת מעבדה בלי --lab, או initrd
# שלא ניתן לבדוק — עוצר, ו-.new לא נשאר ב-HTTP root שממנו התחנות מושכות.
for out in "${outputs[@]}"; do
    if bash "$APP_DIR/tools/iso/initrd-lab-gate.sh" "$out.new" ${LAB:+--lab} >/dev/null; then
        continue
    fi
    for o in "${outputs[@]}"; do rm -f "$o.new"; done
    die "$out: lab access (overlay, site hook or SSH) without --lab, or the initrd could not be inspected; the previous payload is untouched"
done
install -m 0644 "$VMLINUZ" "$HTTP_ROOT/vmlinuz.new"

# --- #2232: memtest86+ -- מועתק לצד ה-initrd, ומוחלף יחד איתו -----------------------
# הראיה היא הקבצים עצמם ו-sha256 שנחשב מהעותק (לא מהמקור): ‏`cp` שהצליח ולא נקרא בחזרה אינו ראיה.
MEMTEST_SRC_EFI="$KERNEL_DIR/memtest86+x64.efi"
MEMTEST_SRC_BIN="$KERNEL_DIR/memtest86+x64.bin"
memtest_staged=0
if [[ -s "$MEMTEST_SRC_EFI" && -s "$MEMTEST_SRC_BIN" ]]; then
    install -m 0644 "$MEMTEST_SRC_EFI" "$HTTP_ROOT/memtest.efi.new"
    install -m 0644 "$MEMTEST_SRC_BIN" "$HTTP_ROOT/memtest.bin.new"
    efi_sum=$(sha256sum "$HTTP_ROOT/memtest.efi.new" | awk '{print $1}')
    bin_sum=$(sha256sum "$HTTP_ROOT/memtest.bin.new" | awk '{print $1}')
    if [[ "$efi_sum" =~ ^[0-9a-f]{64}$ && "$bin_sum" =~ ^[0-9a-f]{64}$ ]]; then
        printf '%s  memtest.efi
%s  memtest.bin
' "$efi_sum" "$bin_sum" > "$HTTP_ROOT/memtest.sha256.new"
        memtest_staged=1
    else
        rm -f "$HTTP_ROOT"/memtest.*.new
        if ((REQUIRE_MEMTEST)); then
            for o in "${outputs[@]}"; do rm -f "$o.new" "$o.new.ca.pem" "$o.new.agent-name"; done
            rm -f "$HTTP_ROOT/vmlinuz.new"
            die "could not compute the sha256 of memtest86+; the previous payload is untouched"
        fi
        say "WARNING: could not compute the sha256 of memtest86+ -- the memory test stays unavailable on this server"
    fi
else
    say "WARNING: memtest86+ is not installed ($MEMTEST_SRC_EFI / .bin missing) -- the memory test stays unavailable on this server"
fi

# --- הכול נבנה: מחליפים יחד -----------------------------------------------------
for out in "${outputs[@]}"; do
    mv -f "$out.new" "$out"
    if [[ -n "$CA_FILE" ]]; then
        mv -f "$out.new.ca.pem" "$out.ca.pem"; mv -f "$out.new.agent-name" "$out.agent-name"
    else
        rm -f "$out.ca.pem" "$out.agent-name"
    fi
done
mv -f "$HTTP_ROOT/vmlinuz.new" "$HTTP_ROOT/vmlinuz"
if ((memtest_staged)); then
    # הקבצים לפני הסכומים: שרת שקורא באמצע רואה סכומים ישנים מול קבצים חדשים (נכשל בשם), לא סכומים חדשים מול קבצים ישנים.
    mv -f "$HTTP_ROOT/memtest.efi.new" "$HTTP_ROOT/memtest.efi"
    mv -f "$HTTP_ROOT/memtest.bin.new" "$HTTP_ROOT/memtest.bin"
    mv -f "$HTTP_ROOT/memtest.sha256.new" "$HTTP_ROOT/memtest.sha256"
    say "memtest86+ packed: memtest.efi memtest.bin memtest.sha256"
fi

if [[ -n "$WRITE_FLAGS" ]]; then
    install -d "$(dirname "$WRITE_FLAGS")"
    {
        printf '# ImageSrv initrd builds (#1230): one build_initramfs.sh run per line.\n'
        printf '# --kernel-version and --source-date-epoch are derived at every build.\n'
        printf '%s\n' "${lines[@]}"
    } > "$WRITE_FLAGS.new"
    mv -f "$WRITE_FLAGS.new" "$WRITE_FLAGS"
    say "recorded ${#lines[@]} build line(s) in $WRITE_FLAGS"
fi
say "Boot payload ready for $KVER: ${outputs[*]} $HTTP_ROOT/vmlinuz"

# Record both the complete input fingerprint and hashes of the installed files.
# This is what makes a later "inputs unchanged" decision verifiable rather than
# relying on timestamps or on the mere presence of files.
if [[ -n "$WRITE_FLAGS" ]]; then
    # C-FIL-07: no checkout (an ISO install) is the expected fallback -- and it is said.
    SOURCE_COMMIT=$(git -C "$APP_DIR" rev-parse HEAD 2>/dev/null)         || { SOURCE_COMMIT="iso:$EPOCH"; say "no git commit in $APP_DIR -- source_commit recorded as $SOURCE_COMMIT"; }
    # #2232: the manifest declares the memtest86+ packed above (the sha256 of its three files); with --require-memtest it is not
    # written without them, and a release's manifest without them is refused again at publish (tools/git/release-sign.sh).
    memtest_args=(); ((REQUIRE_MEMTEST)) && memtest_args=(--require-memtest)
    python3 "$APP_DIR/deploy/boot-payload.py" create --source "$APP_DIR" \
        --kernel "$KVER" --flags "$WRITE_FLAGS" --payload-dir "$HTTP_ROOT" ${VERSION:+--version "$VERSION"} \
        --source-commit "$SOURCE_COMMIT" --output "$HTTP_ROOT/boot-payload.json" "${memtest_args[@]}"
fi
