"""#coverage: סימולציית הקצה-לקצה רצה ב-CI תחת `coverage run` (על 3.13), ולא רק כשלב ירוק/אדום.

`tools/e2e_simulation.py` ושלבי `tools/e2e/phase_*.py` רצים בתהליך הראשי של הסימולציה, אבל השלב ב-`tests.yml` הריץ אותם
בלי מדידה, ולכן Codecov ראה אותם כלא מכוסים: מאות שורות שרצות בכל ריצה. הטסט הזה נועל שהשלב מודד על 3.13 לאותו קובץ
נתונים שבו pytest-cov כותב (אחרת הדוח לא ימזג אותו), שעל 3.12 הוא רץ כמו תמיד, ושקוד היציאה של הסימולציה נשמר
(`pipefail`): מדידה שהופכת סימולציה אדומה לירוקה היא גרועה מהיעדר מדידה.
"""

from __future__ import annotations

import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "tests.yml"


def _step() -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index("- name: End-to-end simulation")
    nxt = text.find("\n      - name:", start + 1)
    nxt = len(text) if nxt == -1 else nxt
    # a comment block that precedes the next step belongs to that step, not to this one
    return re.split(r"\n\s*#", text[start:nxt], maxsplit=1)[0]


def test_the_simulation_step_measures_on_313_into_the_file_pytest_cov_writes():
    step = _step()
    assert 'PY: ${{ matrix.python-version }}' in step                     # via env, not interpolated into the script
    assert 'if [ "$PY" = "3.13" ]; then' in step
    assert 'export COVERAGE_FILE="$RUNNER_TEMP/cov/.coverage"' in step
    assert "python -m coverage run --append --source=tools tools/e2e_simulation.py 2>&1 | tee e2e.log" in step
    text = WORKFLOW.read_text(encoding="utf-8")
    assert 'export COVERAGE_FILE="$RUNNER_TEMP/cov/.coverage"' in text.split("- name: End-to-end simulation")[0], \
        "the pytest step must write the same file for the two to be one report"


def test_on_312_the_simulation_runs_as_before_and_its_exit_code_is_still_the_steps():
    step = _step()
    assert "else\n            python tools/e2e_simulation.py 2>&1 | tee e2e.log\n          fi" in step
    assert "set -o pipefail" in step                                       # `| tee` must not turn a failed run green
    assert step.index("set -o pipefail") < step.index("coverage run")
