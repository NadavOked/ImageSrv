"""#2531: אין ב-`server/` שום רכיב קשיר של מודולים שמייבאים זה את זה -- לא ברמת המודול, ולא בתוך פונקציה, ולא תחת `TYPE_CHECKING`.

הטסט הקודם בכל פרוסה נעל זוג אחד. כאן נועלים את **הכול**: גרף הייבוא של `server/` (AST, בלי לייבא דבר), ורכיב קשיר
בגודל 2 ומעלה נכשל עם רשימת החיצים שסוגרים אותו. ייבוא בתוך פונקציה נספר, כי הוא ה"מעגל המוסתר" שכל הפרוסות הקודמות קטעו;
ייבוא תחת `if TYPE_CHECKING:` נספר גם הוא (הוא נקי מ-runtime אבל לא מהניתוח הסטטי).

בקרה שלילית: ראה גוף ה-PR -- כל קובצי הייצור שה-PR נגע בהם חוזרים ל-main והטסט נופל עם הרכיבים שנשארו שם.
"""
from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"


def _modules() -> dict[str, Path]:
    mods: dict[str, Path] = {}
    for path in SERVER.rglob("*.py"):
        rel = path.relative_to(ROOT).with_suffix("")
        name = ".".join(rel.parts)
        mods[name[: -len(".__init__")] if name.endswith(".__init__") else name] = path
    return mods


def _edges(mods: dict[str, Path]) -> dict[str, dict[str, list[int]]]:
    """{מודול: {מודול מיובא: [שורות]}} -- כל `import`/`from ... import`, בכל עומק."""
    out: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for name, path in mods.items():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:         # קובץ שלא נקרא אינו "אין מעגל": הטסט נכשל בקול
            raise AssertionError(f"{path} does not parse -- the import graph is unknown")
        package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                targets = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package.split(".")
                    base = base[: len(base) - (node.level - 1)] if node.level > 1 else base
                    module = ".".join(base + ([node.module] if node.module else []))
                else:
                    module = node.module or ""
                targets = [module] + [f"{module}.{a.name}" for a in node.names]
            else:
                continue
            for target in targets:
                if target in mods and target != name:
                    out[name][target].append(node.lineno)
    return out


def _components(nodes: list[str], edges: dict[str, dict[str, list[int]]]) -> list[list[str]]:
    """Tarjan, איטרטיבי."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    found: list[list[str]] = []
    counter = 0
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(edges.get(root, ())))]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, it = work[-1]
            advanced = False
            for nxt in it:
                if nxt not in index:
                    index[nxt] = low[nxt] = counter
                    counter += 1
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, iter(edges.get(nxt, ()))))
                    advanced = True
                    break
                if nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                comp = []
                while True:
                    top = stack.pop()
                    on_stack.discard(top)
                    comp.append(top)
                    if top == node:
                        break
                if len(comp) > 1:
                    found.append(sorted(comp))
    return found


def test_the_import_graph_of_server_has_no_cycle():
    mods = _modules()
    assert len(mods) > 300, f"only {len(mods)} modules found -- the scan did not read server/"   # לא "אין מעגל" אלא "לא נסרק"
    edges = _edges(mods)
    comps = _components(sorted(mods), edges)
    lines = []
    for comp in comps:
        inside = set(comp)
        arrows = [f"    {a} -> {b} (line {', '.join(map(str, edges[a][b]))})"
                  for a in comp for b in edges[a] if b in inside]
        lines.append(f"{len(comp)} modules: {comp}\n" + "\n".join(arrows))
    assert not comps, f"{len(comps)} import cycle(s) in server/:\n" + "\n".join(lines)


def test_the_scan_sees_a_cycle_when_there_is_one():
    """בלי זה "אין מעגל" יכול להיות סורק שמוצא מעט: שלושה מודולים במעגל נמצאים כרכיב אחד, ושרשרת אינה כזו."""
    edges = {"a": {"b": [1]}, "b": {"c": [1]}, "c": {"a": [1]}, "d": {"a": [1]}}
    assert _components(["a", "b", "c", "d"], edges) == [["a", "b", "c"]]
    assert _components(["a", "b", "c"], {"a": {"b": [1]}, "b": {"c": [1]}}) == []
