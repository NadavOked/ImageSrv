"""מילות הכשל של דיסק וההכרעה שהן מזינות (#2531: עלה, כדי ש-`brain.cause` לא ייבא את `disk_failures`, שקורא ל-K9 שבתוך `cause`)."""

from __future__ import annotations


#: #1580 (נדב 17/10): כשל שהוא **עצירה באמצע** — הסבב נעצר או נסגר, המכונה
#: כובתה, הזרם לא הגיע — אינו שגיאת דיסק, ו"סיבה כזו לא צובעת את הדיסק".
#: הסיווג לפי מה שנרשם: `cause` מה-ATA (כבל/דיסק גוברים — אם הקרנל ראה
#: שגיאה, היא ההסבר) ו-`error` של הסוכן. הביטויים הם המילים שהסוכן כותב
#: (drawers.sh, verdict.sh, localclone) — מקום אחד, נבדק בטסט מולם.
INTERRUPTION_PHRASES = (
    "הזרם לא הגיע",                 # chunkrecv.sh: פג הזמן -- הזרם לא הגיע
    "השרת לא ענה במשך",             # chunkrecv.sh: the stream's server went silent mid-partition (#3173)
    "השרת סגר את הסבב",             # verdict.sh: ROUND_CLOSED_WHY (ברזל 17/10)
    "כובה מהקונסולה",                # localclone: המחשב כובה באמצע
    "השיכפול נעצר לפני מחיצה",       # localclone: נעצר
)
#: #3173: what an agent before the chunk engine wrote, and is still in `disk_failures` rows recorded then: its fanout
#: verdict on a source (curl / the previous receiver) that left mid-stream. No agent writes it now; a row of it stays quiet.
LEGACY_INTERRUPTION_PHRASES = (
    "הזרם נקטע לפני סופו",
)


def interrupted(cause: str | None, error: str | None) -> bool:
    """האם הרשומה היא עצירה באמצע ולא שגיאת דיסק (#1580). `cable`/`disk`
    לעולם אינם עצירה; בלי `error` אין ראיה — הרשומה נשארת כמות שהיא."""
    if cause in ("cable", "disk") or not isinstance(error, str):
        return False
    return any(p in error for p in INTERRUPTION_PHRASES + LEGACY_INTERRUPTION_PHRASES)


#: #1728 (ברזל rc5, 18/10): פסק האורך של fanout על הזרם עצמו — כל המגירות
#: קיבלו אותם בייטים, ולכן הוא של הזרם ולא של אף דיסק. `_write_fail` של
#: verdict.sh בסוכן לפני #1728 כתב אותו כ"הכתיבה לדיסק נכשלה (fanout: …)"
#: ושלח `ata_log` — ושני דיסקים תקינים נצבעו כתום.
STREAM_PHRASES = ("fanout: empty stream", "fanout: short stream", "fanout: long stream")


def stream_fault(cause: str | None, error: str | None) -> bool:
    """האם הכשל הוא של הזרם ואין ראיה מהדיסק עצמו (#1728). `cable`/`disk`
    הם ראיה מהקרנל וגוברים; בלי `error` אין ממה לקבוע — לא."""
    if cause in ("cable", "disk") or not isinstance(error, str):
        return False
    return any(p in error for p in STREAM_PHRASES)
