"""טסט אינו מנמיך את התהליכון הראשי של pytest (#4909).

``priority.lower_this_thread`` מנמיך את התהליכון **שקורא לו** (nice 10, ionice 2/7). קוד שרת שנקרא ישירות מטסט, כמו
``capture.run_verification``, מנמיך אז את pytest עצמו, וכל תהליך-בן שנוצר אחר כך באותו תהליך pytest יורש את ההנמכה:
טסט אחר (``test_touch_map_3126``) נכשל לפי סדר הרסיסים, רחוק מהטסט שגרם לכך. הבדיקה כאן נכשלת בטסט **המדליף** עצמו.
"""

import os
import threading

import pytest


def _nice() -> int | None:
    getpriority = getattr(os, "getpriority", None)
    if getpriority is None:
        return None
    return getpriority(getattr(os, "PRIO_PROCESS", 0), threading.get_native_id())


@pytest.fixture(autouse=True)
def priority_guard():
    thread = threading.get_native_id()
    before = _nice()
    yield
    assert threading.get_native_id() == thread
    assert _nice() == before, (f"the test lowered the priority of pytest's own thread (nice {before} -> {_nice()}): "
                               "stub `priority.lower_this_thread` or run the code on a thread of its own (#4909)")
