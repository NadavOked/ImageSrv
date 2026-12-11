"""הסף האחד של "הקישור נמוך" (#3663; #2531: עלה, כדי ש-`nic_live` לא ייבא את `linkwarn`. `linkwarn.link_low` ו-`SLOW_MBPS` הם אותו אובייקט לקריאה; הסף המשתנה בטסט הוא כאן)."""

from __future__ import annotations

#: הסף: קישור של 100Mb/s ומטה. **מכללה 11/11 (#2841): 100Mb/s.** מהירויות Ethernet הן 10/100/1000/2500...,
#: ולכן "100 ומטה" זהה ל"מתחת ל-1000" (ח7, מקור חיצוני) -- המקרה שנמדד חייב להזהיר, ולכן הסף כולל אותו.
SLOW_MBPS = 100


def link_low(mbps: int, top: int | None) -> bool:
    """#3663 (G2): הקישור נמוך -- `SLOW_MBPS` ומטה (צוואר בקבוק בכל רשת), או מתחת ליכולת הכרטיס עצמו (``top``, ``None`` = לא ידוע:
    רק הרצפה). הסף היחיד של הבאנר: היה גם ב-`screens_standby.c` (הגואי) וב-`nic_live.is_low`, שקוראת לכאן."""
    return mbps <= SLOW_MBPS or (top is not None and mbps < top)
