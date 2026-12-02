<div dir="rtl">

# הגדרות הסוויץ' לפני התקנה במכללה (דוגמה ל-Cisco)

עמוד להעתקה: **מה מגדירים בסוויץ' לפני שמתקינים**. הוא הפכי ל[רשימת הבדיקה](switch-checklist-cisco.md),
שאינה משנה דבר ורק מריצה `show` אחרי ההגדרה. הנימוקים והפירוט, כולל DHCP snooping, port
security, storm-control ו-LACP, ב[מדריך מנהל ה-IT](admin-guide-he.md) (פרק 4).

> **מה לא אומת.** אף שורה כאן לא הורצה על הסוויץ' של המכללה. דגם הסוויץ' וגרסת התוכנה (IOS או
> IOS-XE) לא נבדקו, והתחביר משתנה בין דגמים (2960, 9200, 9300). אם שורה נדחית, `?` ותיעוד הדגם
> גוברים עליה. ההגדרות מבוססות על המדריך ועל תיעוד פומבי של Cisco, ולא נמדדו אצלנו.
> הבדיקה אינה אוטומטית: לשרת אין שער שבודק את הסוויץ' לפני סבב.

בדוגמאות: וילן ההפצה הוא `44`, והכתובת `10.44.0.2` היא כתובת ה-querier. מחליפים בערכים של המכללה.

## 1. מיפוי הוילנים והפורטים

| מה מחובר | סוג פורט | וילן | הערות |
|---|---|---|---|
| כרטיס ההפצה של השרת | access, בלי תיוג | וילן ההפצה | 10GbE מומלץ. פורט 100Mb אחד מאט את כל הסבב |
| מחשב בנייה, מחשבי שיכפול | access, בלי תיוג | וילן ההפצה | PortFast ו-BPDU guard (סעיף 2) |
| כרטיס הניהול של השרת | access, בלי תיוג | וילן הניהול או השרתים | ההגבלה ל-`443` מעמדות ה-IT היא בחומת האש, ואם הניהול הוא רשת הכיתות, ב-ACL במתג ([כללי חומת האש](firewall-rules.md)) |
| קישורים בין סוויצ'ים (ליבה, קומה, כיתה) | trunk | וילן ההפצה עובר בכולם | לא edge, בלי PortFast |

- **וילן ההפצה אינו מנותב** לשום מקום, ואין עליו `ip helper-address` לכיוון השרת.
- **השרת אינו מתייג** (802.1Q): כל כרטיס שלו הוא פורט access בוילן שלו.
- **לא להפעיל 802.1X** בפורטי ההפצה: מחשב שעולה מהרשת עוד אין לו מערכת שתזדהה.
- תוויות פיזיות על כל פורט (איזו מכונה יושבת בו) חוסכות את השאלה "כבל, פורט או תוכנה".

## 2. פורטי משכפלים ומחשבי בנייה: PortFast

פורט בלי PortFast ממתין ל-spanning tree בעליית הקישור, ומכונה שמדליקה את הכרטיס ב-BIOS
עלולה לפספס את בקשת ה-DHCP הראשונה, כך ש-PXE מתעכב או נכשל. בנוסף, פורט שעולה ויורד
בלי PortFast יוצר שינוי טופולוגיה שמציף מולטיקאסט זמנית. הסבר מלא: מדריך המנהל, סעיף 4.3.

```
conf t
 interface range GigabitEthernet1/0/2 - 24
  description IMAGESRV-STATIONS
  switchport mode access
  switchport access vlan 44
  switchport nonegotiate
  spanning-tree portfast
  spanning-tree bpduguard enable
 exit

 ! פורט השרת (כרטיס וילן ההפצה)
 interface GigabitEthernet1/0/1
  description IMAGESRV-SERVER
  switchport mode access
  switchport access vlan 44
  switchport nonegotiate
  spanning-tree portfast
  spanning-tree bpduguard enable
 exit
end
```

- **לא** `portfast trunk`, ולא PortFast על פורט שמחובר לסוויץ'.
- בשרת וירטואלי, שה-vSwitch שלו מעביר BPDU, ה-guard ישבית את הפורט: שם משאירים `portfast` בלי `bpduguard`.
- זו אזהרה רגילה, לא תקלה: "PortFast has been configured ... will only have effect when the interface is in a non-trunking mode".

## 3. IGMP snooping ו-querier בוילן ההפצה

השידור משתמש בקבוצת מולטיקאסט אחת, `239.84.82.1`. בלי snooping הסוויץ' מציף את כל הפורטים
בוילן. עם snooping ובלי querier, טבלת החברות פוקעת אחרי כ-4 דקות והשידור **נעצר באמצע
שיכפול**. לכן: snooping דלוק בכל סוויץ' בנתיב, ו**querier אחד בלבד** בוילן.

**מי ה-querier:** השרת (ברירת מחדל: `igmp_querier` דלוק בקונסולה, שאילתה כללית כל 125 שניות),
או סוויץ' הליבה. לא שניהם: אם שניהם שולחים, הנמוך בכתובת מנצח והשני שותק. אם בוחרים בסוויץ',
מכבים את "IGMP querier ברשת ההפצה" בהגדרות הקונסולה. אם בוחרים בשרת, מפעילים snooping במתגים
**בלי** querier.

```
conf t
 ip igmp snooping
 ip igmp snooping vlan 44

 ! רק כשהסוויץ' הוא ה-querier (הליבה בלבד). הכתובת בתוך תת-הרשת של הוילן ולא מתנגשת עם איש.
 ip igmp snooping querier
 ip igmp snooping querier address 10.44.0.2
 ip igmp snooping vlan 44 querier
 ip igmp snooping vlan 44 querier address 10.44.0.2

 ! הגנה מפני הצפה אחרי שינוי טופולוגיה (שכבה נוספת, לא תחליף ל-PortFast)
 ip igmp snooping tcn flood query count 2
end
```

- **גרסת IGMP:** עקבית בכל השכבות. השרת שולח IGMPv2, ולכן לא מפעילים v3-only.
- לא כל דגם מקבל את כל השורות. לרוב מספיקה אחת משתי הצורות של ה-querier (גלובלית או לפי וילן).
  "snooping is disabled on this VLAN" אומר ש-snooping עוד לא הופעל על הוילן.

## 4. סדר העבודה

1. וילן ההפצה, פורטי access ו-trunks: בליבה, אחר כך בכל קומה וכיתה.
2. PortFast ו-BPDU guard בפורטי התחנות והשרת.
3. IGMP snooping בכל סוויץ' בנתיב, ו-querier אחד.
4. [רשימת הבדיקה](switch-checklist-cisco.md): פקודות `show` ופלט צפוי, ובזמן סבב `show ip igmp snooping groups vlan 44` אמור להציג את `239.84.82.1`.

הפורטים שהסוויץ' חייב להעביר בתוך הוילן: [כללי חומת האש](firewall-rules.md), סעיף 2.

</div>
