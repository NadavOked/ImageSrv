"""#2234 (מוקאפ 02, נדב 01/12): "מצב רשת" בכרטיס המכונה, מ-`probe.nic` ו-`probe.netprobe` שה-hello כבר נושא.

הלוגיקה כולה ב-`console.js` (`netStateRows`, `netStateVerdict`, `machineNetStateHtml`) ונבדקת ב-node, ב-`tests/net_state_2234.test.cjs`.
הקובץ הזה מריץ אותו כחלק מ-pytest, כדי שהבקרה השלילית תיפול על פסק ולא על ייבוא; חוסר node הוא כשל, לא דילוג (עיקרון 5).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

NODE_TEST = Path(__file__).with_name("net_state_2234.test.cjs")


def test_the_network_state_section_follows_the_mockup_and_never_calls_an_unread_layer_fine():
    node = shutil.which("node")
    assert node, "node לא נמצא: הבדיקה של הקונסולה לא רצה, וזה כשל ולא דילוג"
    done = subprocess.run([node, "--test", str(NODE_TEST)], capture_output=True, text=True, timeout=120,
                          stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1000:]
