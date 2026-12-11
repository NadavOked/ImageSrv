#!/bin/sh
# ImageSrv — מחולל /etc/nftables.conf לפי כרטיסי וילן (R20-F1 / #1074).
#
# POSIX sh. מדפיס קובץ שלם ל-stdout. המתקין בודק תחביר (nft -c -f)
# ואז מניח ב-/etc/nftables.conf ומפעיל את השירות.
#
# מודל האתר: שלושה וילנים. הכיתות (v2) אינן נפתחות כאן כלל.
#   הפצה  — DHCP/TFTP/סוכן/מולטיקאסט. WoL יוצא ב-output (לא נחסם).
#   שרתים — קונסולה HTTPS. 7700: במשני רק מכתובת הראשי; בראשי "אתה שם?" (#1310).
#   אין כלל TCP 22 בשום מצב (#1266).
#   כיתות — כלום.
#
# ‏#705 — מצב "לפי כרטיס" (‎--per-nic / ‎--service): המפעיל בחר בקונסולה
# אילו שירותים השרת נותן דרך כל כרטיס, והכללים נגזרים מזה בלבד — במקום
# שני התפקידים הקבועים למעלה. בלי הדגלים הפלט זהה בית-בבית לקודם.
#   console     — tcp קונסולה (המוניטור עובר בה, אין לו פורט משלו)
#   netboot     — udp 67 + udp 69 + tcp סוכן; proxy mode also opens udp 4011
#   multicast   — udp של מנוע החתיכות: portbase+2 (נתונים) ו-portbase+3 (משוב הקצב)
#   interserver — tcp 7700 (במשני: רק מכתובת הראשי)
#
# שימוש:
#   nftables-rules.sh --deploy-if <if> --servers-if <if> \
#     [--primary-ip <ip>] [--mcast-ports a-b] \
#     [--console-port 443 [--console-port-also N]] [--agent-port 7712] [--boot-port 7711] \
#     [--interserver-port 7700]
#   nftables-rules.sh --per-nic [--service IF:svc,svc]... [options]

set -eu

DEPLOY_IF=""
SERVERS_IF=""
PRIMARY_IP=""
# הפורטים: server/core/ports.py הוא המקור, ו-tests/test_ports_3871.py משווה את ברירות המחדל כאן אליו (#3871).
# MCAST_PORTS = Trident (מנוע החתיכות): הנתונים, והבקרה שאליה המקבלים שולחים את משוב הקצב.
MCAST_PORTS="7713-7714"
CONSOLE_PORT="443"
CONSOLE_PORT_ALSO=""   # #5040: a second console port, only while a port swap waits for its confirmation
AGENT_PORT="7712"
BOOT_PORT="7711"   # #3486: ‏/boot של GRUB והקושחה במאזין משלו (ports.BOOT)
INTERSERVER_PORT="7700"
PER_NIC=""
SERVICE_SPECS=""
PROXY_IFS=" "
NTP_IFS=" "

die() { printf '%s\n' "nftables-rules: $*" >&2; exit 2; }

usage() {
    cat <<'EOF'
Usage: nftables-rules.sh --servers-if IF [--deploy-if IF] [options]

  --deploy-if IF          כרטיס וילן ההפצה; בלעדיו (#1088: טרם הוגדר מהקונסולה)
                          נכתבים כללי וילן השרתים בלבד, וההפצה סגורה
  --servers-if IF         כרטיס וילן השרתים (חובה)
  --primary-ip IP         כתובת הראשי — רק במשני; פותח 7700 ממנה בלבד
  --proxy-if IF           PXE proxy enabled on IF (repeatable); opens UDP 4011
                          only on --deploy-if or a per-NIC netboot interface
  --mcast-ports A-B       טווח UDP של מנוע החתיכות: portbase+2..portbase+3
                          (ברירת מחדל 7713-7714; שרת שרץ עם --sender-portbase P
                          מקבל כאן (P+2)-(P+3), וה-Python שקורא למחולל גוזר אותו).
                          ‏portbase ו-portbase+1 אינם נפתחים עוד: המנוע הישן שהשתמש בהם הוסר (#3173)
  --ntp-if IF             (ברירת המחדל, לא --per-nic) הכרטיס ש-chrony מגיש בו זמן:
                          פותח UDP 123 עליו (חוזר לכל כרטיס). ב-per-nic: IF:ntp
  --console-port N        קונסולה (ברירת מחדל 443)
  --console-port-also N   (#5040) פורט קונסולה שני, באותם כרטיסים בדיוק: החלפת פורט הקונסולה ממתינה לאישור
                          מהחדש, והישן נשאר פתוח לצדו עד אז. בלי הדגל: פורט אחד (גם "רק החדש" אחרי אישור)
  --agent-port N          סוכן (ברירת מחדל 7712)
  --boot-port N           (#3486) מאזין ה-/boot של GRUB והקושחה (ברירת מחדל 7711) —
                          פתוח גם למחשב לא רשום; פורט הסוכן משרת רק רשומים
  --interserver-port N    בין-שרתים (ברירת מחדל 7700)
  --per-nic               (#705) כללים לפי כרטיס בלבד — בלי --deploy-if/--servers-if
  --service IF:LIST       (#705) מה הכרטיס נותן: console,monitor,multicast,netboot,interserver,ntp
                          (חוזר לכל כרטיס; מפעיל --per-nic)
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --deploy-if)        DEPLOY_IF="${2:?}"; shift 2 ;;
        --servers-if)       SERVERS_IF="${2:?}"; shift 2 ;;
        --primary-ip)       PRIMARY_IP="${2:?}"; shift 2 ;;
        --proxy-if)
            proxy_if="${2:?}"
            case "$proxy_if" in
                *[!A-Za-z0-9_.:-]*) die "proxy interface name is not safe for nftables" ;;
            esac
            PROXY_IFS="${PROXY_IFS}${proxy_if} "; shift 2 ;;
        --ntp-if)
            ntp_if="${2:?}"
            case "$ntp_if" in
                *[!A-Za-z0-9_.:-]*) die "ntp interface name is not safe for nftables" ;;
            esac
            NTP_IFS="${NTP_IFS}${ntp_if} "; shift 2 ;;
        --mcast-ports)      MCAST_PORTS="${2:?}"; shift 2 ;;
        --console-port)     CONSOLE_PORT="${2:?}"; shift 2 ;;
        --console-port-also) CONSOLE_PORT_ALSO="${2:?}"; shift 2 ;;
        --agent-port)       AGENT_PORT="${2:?}"; shift 2 ;;
        --boot-port)        BOOT_PORT="${2:?}"; shift 2 ;;
        --interserver-port) INTERSERVER_PORT="${2:?}"; shift 2 ;;
        --per-nic)          PER_NIC=1; shift ;;
        --service)          SERVICE_SPECS="${SERVICE_SPECS}${2:?}
"; PER_NIC=1; shift 2 ;;
        -h|--help)          usage; exit 0 ;;
        *)                  die "unknown option: $1" ;;
    esac
done

[ -n "$SERVERS_IF" ] || [ -n "$PER_NIC" ] || die "--servers-if is required"
# --ntp-if שייך לברירת המחדל. ב-per-nic השירות הוא `--service IF:ntp`; שני הדגלים יחד
# היו שני מקורות לאותו כלל, וכלל שנשמט בשקט הוא בדיוק מה שהדגל הזה בא לתקן.
[ "$NTP_IFS" = " " ] || [ -z "$PER_NIC" ] || die "--ntp-if is for the default mode; with --per-nic use --service IF:ntp"

# שמות כרטיסים נכנסים ל-nft כמחרוזת מצוטטת. תו שיכול לשבור את הציטוט
# או את הדקדוק — סירוב, לא "ניקוי" בשקט.
case "$DEPLOY_IF$SERVERS_IF" in
    *[!A-Za-z0-9_.:-]*|*"'"*|*"\""*) die "interface name is not safe for nftables" ;;
esac
# ‏#2441: גלוב **שלילי** קודם. ב-sh ה-`*` של `[0-9]*-[0-9]*` תופס גם רווח ושורה
# חדשה, ו-"7713-7714 accept<LF>iifname ... accept" עבר ונכתב לחומת האש.
case "$MCAST_PORTS" in
    *[!0-9-]*|*-*-*) die "--mcast-ports must be A-B (got: $MCAST_PORTS)" ;;
    [0-9]*-[0-9]*) ;;
    *) die "--mcast-ports must be A-B (got: $MCAST_PORTS)" ;;
esac

for p in "$CONSOLE_PORT" "$AGENT_PORT" "$INTERSERVER_PORT"; do
    case "$p" in
        *[!0-9]*|"") die "port must be a number (got: $p)" ;;
    esac
done
# ‏#5040: הפורט השני של הקונסולה: מספר, ושונה מהראשון (שני כללים זהים הם טעות של הקורא, לא "פתוח לשניהם").
if [ -n "$CONSOLE_PORT_ALSO" ]; then
    case "$CONSOLE_PORT_ALSO" in
        *[!0-9]*) die "--console-port-also must be a number (got: $CONSOLE_PORT_ALSO)" ;;
    esac
    [ "$CONSOLE_PORT_ALSO" != "$CONSOLE_PORT" ] || die "--console-port-also must differ from --console-port ($CONSOLE_PORT)"
fi
# ‏#3486: ערך שאינו מספר (או ריק) הוא סירוב, לא כלל שנשמט.
case "$BOOT_PORT" in
    *[!0-9]*|"") die "--boot-port must be a number (got: $BOOT_PORT)" ;;
esac

if [ -n "$PRIMARY_IP" ]; then
    case "$PRIMARY_IP" in
        *[!0-9.]*|*.*.*.*.*) die "--primary-ip must be an IPv4 address (got: $PRIMARY_IP)" ;;
        [0-9]*.[0-9]*.[0-9]*.[0-9]*) ;;
        *) die "--primary-ip must be an IPv4 address (got: $PRIMARY_IP)" ;;
    esac
fi

# ‏#705: הכללים לפי כרטיס. כל שם כרטיס נבדק כמו --deploy-if, וכל שירות
# חייב להיות מוכר — שירות שלא זוהה הוא סירוב, לא כלל שנשמט בשקט.
PER_NIC_RULES="		# --- לפי כרטיס (#705): מה שהשרת נותן דרך כל כרטיס, מהקונסולה ---"
add_rule() { PER_NIC_RULES="${PER_NIC_RULES}
		$1"; }
if [ -n "$PER_NIC" ]; then
    specs_left="$SERVICE_SPECS"
    any_spec=""
    while [ -n "$specs_left" ]; do
        spec="${specs_left%%
*}"
        specs_left="${specs_left#*
}"
        [ -n "$spec" ] || continue
        case "$spec" in
            *:*) ;;
            *) die "--service must be IF:LIST (got: $spec)" ;;
        esac
        nic="${spec%%:*}"
        list="${spec#*:}"
        case "$nic" in
            ""|*[!A-Za-z0-9_.:-]*) die "interface name is not safe for nftables" ;;
        esac
        case "$list" in
            *[!a-z,]*) die "--service list may hold only service names (got: $list)" ;;
        esac
        any_spec=1
        add_rule "# ${nic}: ${list:-אף שירות}"
        old_ifs="$IFS"; IFS=","
        for svc in $list; do
            case "$svc" in
                console)
                    add_rule "iifname \"${nic}\" tcp dport ${CONSOLE_PORT} accept"
                    # ‏#5040: אותו כרטיס, אותו כלל -- לא פתיחה לכל הכרטיסים
                    [ -z "$CONSOLE_PORT_ALSO" ] || add_rule "iifname \"${nic}\" tcp dport ${CONSOLE_PORT_ALSO} accept" ;;
                monitor)
                    add_rule "# monitor: rides the console port (${CONSOLE_PORT}) -- no rule of its own" ;;
                netboot)
                    add_rule "iifname \"${nic}\" udp dport 67 accept"
                    add_rule "iifname \"${nic}\" udp dport 69 accept"
                    case "$PROXY_IFS" in
                        *" ${nic} "*) add_rule "iifname \"${nic}\" udp dport 4011 accept" ;;
                    esac
                    add_rule "iifname \"${nic}\" tcp dport ${AGENT_PORT} accept"
                    # ‏#3486: מאזין ה-/boot של GRUB — אותו כרטיס, פורט משלו.
                    add_rule "iifname \"${nic}\" tcp dport ${BOOT_PORT} accept" ;;
                multicast)
                    # נדב 01/12 (#2220): מחשב בנייה שאין לו hello פעיל (עלה ל-Windows או ללינוקס) נחסם
                    add_rule "iifname \"${nic}\" udp dport ${MCAST_PORTS} ether saddr @build_macs ether saddr != @hello_macs limit rate 5/minute log prefix \"imagesrv-build-local \" level info"
                    add_rule "iifname \"${nic}\" udp dport ${MCAST_PORTS} ether saddr @build_macs ether saddr != @hello_macs counter drop"
                    # נדב 14/11 (#2485): משוב הקצב רק ממחשב רשום (known_macs, server/net/known_fw.py)
                    add_rule "iifname \"${nic}\" udp dport ${MCAST_PORTS} ether saddr @known_macs accept"
                    add_rule "iifname \"${nic}\" udp dport ${MCAST_PORTS} limit rate 5/minute log prefix \"imagesrv-unregistered \" level info"
                    add_rule "iifname \"${nic}\" udp dport ${MCAST_PORTS} counter drop"
                    # ‏#1972: שאילתות IGMP של querier אחר — בלעדיהן השרת לא שומע אותו.
                    add_rule "iifname \"${nic}\" ip protocol igmp accept" ;;
                interserver)
                    if [ -n "$PRIMARY_IP" ]; then
                        add_rule "iifname \"${nic}\" ip saddr ${PRIMARY_IP} tcp dport ${INTERSERVER_PORT} accept"
                    else
                        add_rule "iifname \"${nic}\" tcp dport ${INTERSERVER_PORT} accept"
                    fi ;;
                ntp)
                    add_rule "iifname \"${nic}\" udp dport 123 accept" ;;
                "") ;;
                *) IFS="$old_ifs"; die "unknown service: $svc" ;;
            esac
        done
        IFS="$old_ifs"
    done
    [ -n "$any_spec" ] || add_rule "# no interface offers any service -- everything is closed except loopback"
fi

# ‏#1088: כללי וילן ההפצה רק כשיש כרטיס הפצה. בלעדיו — הערה במקומם, וההפצה
# סגורה עד שהקונסולה תריץ את המחולל שוב עם --deploy-if (server/net/deploy_net.py).
if [ -n "$DEPLOY_IF" ]; then
    DEPLOY_RULES="		# --- וילן ההפצה (${DEPLOY_IF}) ---
		# DHCP: מקור ראשוני עשוי להיות 0.0.0.0 — לא דורשים כתובת קיימת.
		iifname \"${DEPLOY_IF}\" udp dport 67 accept
		# TFTP: קריאת shim/GRUB. העברת הנתונים היא related אם nf_conntrack_tftp טעון.
		iifname \"${DEPLOY_IF}\" udp dport 69 accept
		# סוכן (hello/images) — HTTPS על כרטיס ההפצה בלבד. מחשב לא רשום מקבל ממנו 403 (חוץ מ-hello).
		iifname \"${DEPLOY_IF}\" tcp dport ${AGENT_PORT} accept
		# GRUB/boot (#3486): תפריט, קרנל ו-initrd, במאזין משלו. פתוח למחשב לא רשום, כי רק הוא
		# מחליט שם בין הדיסק המקומי למסך \"לא רשום\" (#1802).
		iifname \"${DEPLOY_IF}\" tcp dport ${BOOT_PORT} accept
		# מולטיקאסט: מנוע החתיכות portbase+2 ומשוב הקצב (feedback) שלו portbase+3 (ברירת מחדל 7713-7714, #3512, #3871).
		# ‏portbase ו-portbase+1 אינם נפתחים עוד: המנוע הישן שהשתמש בהם הוסר (#3173).
		# נדב 01/12 (#2220): מחשב בנייה שאין לו hello פעיל -- כלומר עלה למערכת מקומית ולא ל-ImageSrv --
		# נחסם כאן. DHCP, TFTP, /boot והסוכן שלמעלה נשארים פתוחים, כי הם הדרך שלו חזרה (החסימה משתחררת
		# ב-hello הבא). הקבוצות: build_macs ממלא השרת (server/net/build_fw.py), hello_macs מרענן ה-hello.
		iifname \"${DEPLOY_IF}\" udp dport ${MCAST_PORTS} ether saddr @build_macs ether saddr != @hello_macs limit rate 5/minute log prefix \"imagesrv-build-local \" level info
		iifname \"${DEPLOY_IF}\" udp dport ${MCAST_PORTS} ether saddr @build_macs ether saddr != @hello_macs counter drop
		# נדב 14/11 (#2485): רק ממחשב רשום -- ה-MAC שלו בקבוצה known_macs, שהשרת כותב בכל שינוי
		# ברשימת המכונות (server/net/known_fw.py). מחשב לא רשום: שורת יומן מרוסנת, ו-drop.
		# DHCP/TFTP/סוכן נשארים פתוחים לכולם: מחשב לא רשום מקבל מהם רק את הדרך לדיסק המקומי
		# או למסך \"לא רשום\" (#1802); שער ה-HTTP של הסוכן סוגר את השאר (server/agent/deploy_gate.py).
		iifname \"${DEPLOY_IF}\" udp dport ${MCAST_PORTS} ether saddr @known_macs accept
		iifname \"${DEPLOY_IF}\" udp dport ${MCAST_PORTS} limit rate 5/minute log prefix \"imagesrv-unregistered \" level info
		iifname \"${DEPLOY_IF}\" udp dport ${MCAST_PORTS} counter drop
		# IGMP (#1972): השרת הוא ה-querier, ושומע querier אחר לפי השאילתות שלו.
		iifname \"${DEPLOY_IF}\" ip protocol igmp accept
		# WoL (UDP 9) הוא יוצא — chain output ב-accept, אין כלל כניסה."
    case "$PROXY_IFS" in
        *" ${DEPLOY_IF} "*) DEPLOY_RULES="${DEPLOY_RULES}
		iifname \"${DEPLOY_IF}\" udp dport 4011 accept" ;;
    esac
else
    DEPLOY_RULES="		# --- וילן ההפצה: טרם הוגדר (#1088) ---
		# אין כרטיס הפצה — DHCP/TFTP/סוכן/מולטיקאסט סגורים. הקונסולה
		# כותבת את הקובץ הזה מחדש עם הכרטיס כשמודלק עליו DHCP."
fi

# משני: 7700 נכנס רק מכתובת הראשי (mTLS). ראשי (#1310): 7700 על וילן השרתים,
# ושם מאזין "אתה שם?" בלבד — הראשי אינו יודע מראש את כתובות המשניים, ו-FW
# האתר הוא שמגביל את המקור לאתרים המשניים.
if [ -n "$PRIMARY_IP" ]; then
    INTERSERVER_RULE="		# משני בלבד: 7700 נכנס רק מוילן השרתים ורק מכתובת הראשי.
		# הראשי יוזם; תשובות הן established. mTLS עדיין חובה מעל זה.
		iifname \"${SERVERS_IF}\" ip saddr ${PRIMARY_IP} tcp dport ${INTERSERVER_PORT} accept"
else
    INTERSERVER_RULE="		# ראשי: 7700 עונה רק ל\"אתה שם?\" של מתקין משני (#1310) — GET אחד,
		# בלי הזדהות ובלי פעולות. כל השאר ביוזמת הראשי.
		iifname \"${SERVERS_IF}\" tcp dport ${INTERSERVER_PORT} accept"
fi

CONSOLE_ALSO_RULE=""
if [ -n "$CONSOLE_PORT_ALSO" ]; then
    CONSOLE_ALSO_RULE="
		# ‏#5040: פורט הקונסולה השני, על אותו כרטיס שרתים בלבד (החלפת פורט שממתינה לאישור).
		iifname \"${SERVERS_IF}\" tcp dport ${CONSOLE_PORT_ALSO} accept"
fi

if [ -z "$PER_NIC" ]; then
    MIDDLE="${DEPLOY_RULES}

		# --- וילן השרתים (${SERVERS_IF}) ---
		# קונסולה HTTPS — לא על כרטיס ההפצה.
		iifname \"${SERVERS_IF}\" tcp dport ${CONSOLE_PORT} accept${CONSOLE_ALSO_RULE}
${INTERSERVER_RULE}"
    # NTP: chrony מאזין על 0.0.0.0:123 ברגע שיש לו רשת להגיש לה (server/system/timesync.py,
    # `_write_server`), ובלי כלל כאן ה-policy drop זורק את השאלות. נפתח רק בכרטיס שנקרא במפורש.
    ntp_left="$NTP_IFS"
    while [ -n "${ntp_left# }" ]; do
        ntp_left="${ntp_left# }"
        MIDDLE="${MIDDLE}
		iifname \"${ntp_left%% *}\" udp dport 123 accept"
        ntp_left="${ntp_left#* }"
    done
else
    MIDDLE="${PER_NIC_RULES}"
fi

cat <<EOF
#!/usr/sbin/nft -f
# ImageSrv — נוצר על ידי deploy/nftables-rules.sh. אל תערוך ביד.
# מדיניות לפי וילן (R20 §4 / #1074): input drop, output accept, forward drop.
# פורטים 77xx (#3871): הסוכן, Trident, בין-שרתים, והקונסולה ב-443.
# Agent API requires TLS (#3580)
# /boot במאזין משלו (#3486): תפריט האתחול, הקרנל וה-initrd על BOOT_PORT, לא על פורט הסוכן.
# השרת אינו נתב — forward סגור כדי שכרטיס הפצה לא יהפוך לגשר לכיתות.

flush ruleset

table inet imagesrv {
	# המחשבים הרשומים (נדב 14/11, #1079/#2485): השרת ממלא, מהקובץ שבסוף (known_fw.py).
	set known_macs {
		type ether_addr
	}

	# מחשבי הבנייה (נדב 01/12, #2220): השרת ממלא, מהקובץ build-macs.nft (server/net/build_fw.py).
	set build_macs {
		type ether_addr
	}

	# מי שעשה hello לאחרונה (#2220): השרת מרענן בכל hello, והכניסה פוקעת (timeout) כשהוא שותק.
	# הקבוצה מתרוקנת בכל טעינה של הקובץ הזה, והרענון הבא ממלא אותה.
	set hello_macs {
		type ether_addr
		flags timeout
	}

	chain input {
		type filter hook input priority filter; policy drop;

		# loopback — pairing מקומי, קונסולה על 127.0.0.1, health עצמי.
		iifname "lo" accept

		# תשובות לחיבורים שאנחנו יזמנו, וחיבורים related (TFTP helper אם נטען).
		ct state established,related accept
		ct state invalid drop

		# ICMP/ICMPv6: echo לאבחון, ND ל-IPv6, ו-PMTU כדי ש-TCP לא ייחסם.
		icmp type { echo-request, echo-reply, destination-unreachable, time-exceeded } accept
		icmpv6 type { echo-request, echo-reply, destination-unreachable, packet-too-big, time-exceeded, nd-router-solicit, nd-router-advert, nd-neighbor-solicit, nd-neighbor-advert } accept

${MIDDLE}

		# כל השאר: יומן מצומצם ואז drop (ה-policy). כיתות = v2, לא נפתח כאן.
		# ‏level info: לא warning — אחרת השורה מודפסת על הקונסולה מעל ה-DCUI (#1195)
		# #3126 (C-NET-09): counter לפני ה-log -- כל חבילה שהגיעה לכאן נספרת, גם זו שהיומן המרוסן לא כתב.
		counter log prefix "imagesrv-drop " level info limit rate 5/minute
	}

	chain output {
		type filter hook output priority filter; policy accept;
	}

	chain forward {
		type filter hook forward priority filter; policy drop;
	}
}

# הרשימה שהשרת כותב (server/net/known_fw.py) -- כל טעינה של הקובץ הזה ממלאת את
# known_macs מחדש. תבנית שאינה תואמת אף קובץ (התקנה טרייה) אינה שגיאה.
include "/etc/imagesrv/nft.d/*.nft"
EOF
