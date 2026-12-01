"""כיסוי tools/docs/md2pdf_he.py (#1474): ההמרה של Markdown עברי ל-HTML, ומסלול ה-PDF.

ההמרה עצמה היא פונקציה טהורה, ולכן נבדקת על קלט ופלט. מסלול ה-PDF מריץ דפדפן; כאן הדפדפן הוא סקריפט
קטן על ה-PATH (קבצים שנכתבים בפועל, קוד יציאה אמיתי), כי Edge/Chrome אינם בכל מכונת בדיקה.
"""

from __future__ import annotations

import importlib.util
import os
import stat
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("md2pdf_he_under_test", REPO / "tools" / "docs" / "md2pdf_he.py")
md2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(md2)

needs_posix = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in browser is a shell script")


# ---- inline ---------------------------------------------------------------------------------------------------

def test_a_code_span_is_an_ltr_isolate_and_nothing_inside_it_is_touched():
    out = md2.inline("הפורט `443/tcp` פתוח, **ולא** `**x**`")
    assert '<code dir="ltr">443/tcp</code>' in out
    assert '<code dir="ltr">**x**</code>' in out          # bold markup inside code stays literal
    assert "<strong>ולא</strong>" in out


def test_a_latin_run_is_isolated_and_a_comma_ends_the_run():
    out = md2.inline("שרת DHCP, TFTP ו-Windows Update")
    assert '<bdi dir="ltr">DHCP</bdi>' in out and '<bdi dir="ltr">TFTP</bdi>' in out
    assert '<bdi dir="ltr">Windows Update</bdi>' in out


def test_a_link_keeps_its_target_escaped_and_isolates_the_latin_label():
    out = md2.inline("ראו [the guide](https://x.test/a?b=1&c=2) כאן")
    assert '<a href="https://x.test/a?b=1&amp;c=2"><bdi dir="ltr">the guide</bdi></a>' in out


def test_badges_the_v1_badge_is_a_separate_class_and_a_br_passes_through():
    out = md2.inline("[[לפי עיצוב אושר]] [[ממתין]]<br>שורה")
    assert '<span class="badge v1">לפי עיצוב אושר</span>' in out
    assert '<span class="badge">ממתין</span>' in out
    assert "<br>" in out and "&lt;br&gt;" not in out


def test_html_in_plain_text_is_escaped():
    out = md2.inline("a <script> b")
    assert "<script" not in out and "&lt;" in out and "&gt;" in out


def test_a_lone_backtick_is_not_a_code_span():
    out = md2.inline("a ` b")
    assert "<code" not in out


# ---- cells ----------------------------------------------------------------------------------------------------

def test_cells_strip_the_outer_pipes_and_keep_an_escaped_pipe_in_the_cell():
    assert md2._cells("| a | b\\|c | d |") == ["a", "b\\|c", "d"]
    assert md2._cells("a | b") == ["a", "b"]


# ---- convert --------------------------------------------------------------------------------------------------

def test_headings_rule_pagebreak_and_a_comment_block():
    html = md2.convert("# כותרת\n\n---\n\n<!-- pagebreak -->\n\n<!-- הערה\nעל כמה שורות\n-->\n\n#### ד")
    assert "<h1>כותרת</h1>" in html and "<h4>ד</h4>" in html
    assert "<hr>" in html and '<div class="pagebreak"></div>' in html
    assert "הערה" not in html and "על כמה שורות" not in html      # a comment prints nothing


def test_a_fenced_code_block_is_escaped_and_blank_lines_survive():
    html = md2.convert("```\nif a < b:\n\n    x = '&'\n```\nאחרי")
    assert "<pre><code>if a &lt; b:\n\n    x = &#x27;&amp;&#x27;</code></pre>" in html
    assert "<p>אחרי</p>" in html


def test_a_table_gets_head_and_body_rows():
    html = md2.convert("| שם | פורט |\n|---|:-:|\n| `dhcp` | 67 |\n| tftp | 69 |\n\nפסקה")
    assert html.count("<th>") == 2 and html.count("<td>") == 4
    assert "<td><code dir=\"ltr\">dhcp</code></td>" in html
    assert "<p>פסקה</p>" in html


def test_a_pipe_line_without_a_separator_row_is_a_paragraph_not_a_table():
    html = md2.convert("| לא טבלה |")
    assert "<table" not in html and html.startswith("<p>")


def test_a_blockquote_is_converted_recursively():
    html = md2.convert("> **שים לב**\n> שורה שנייה\n\nאחרי")
    assert html.startswith("<blockquote><p><strong>שים לב</strong> שורה שנייה</p></blockquote>")


def test_a_bullet_list_with_sub_items_and_a_wrapped_line():
    md = "- ראשון\n  המשך השורה\n  - תת א\n  - תת ב\n  המשך תת\n- שני\n* שלישי"
    html = md2.convert(md)
    assert html.startswith("<ul>") and html.count("<li>") == 5
    assert "<li>ראשון המשך השורה<ul><li>תת א</li><li>תת ב המשך תת</li></ul></li>" in html


def test_a_list_ends_at_the_first_line_that_is_not_part_of_it():
    html = md2.convert("- א\n\nפסקה אחרי")
    assert html.startswith("<ul><li>א</li></ul>") and "<p>פסקה אחרי</p>" in html


def test_an_ordered_list_is_ol():
    html = md2.convert("1. א\n2. ב")
    assert html.startswith("<ol>") and "<li>ב</li>" in html


def test_a_checklist_has_boxes_and_no_bullets():
    html = md2.convert("- [ ] א\n- [ ] ב")
    assert 'style="list-style:none;padding-right:4pt"' in html
    assert html.count('<span class="box"></span>') == 2


def test_a_mixed_list_does_not_lose_the_unchecked_style():
    html = md2.convert("- [ ] א\n- ב")
    assert "list-style:none" not in html and html.count('<span class="box"></span>') == 1


def test_a_paragraph_stops_at_the_next_block_and_joins_its_own_lines():
    html = md2.convert("שורה א\nשורה ב\n## כותרת")
    assert "<p>שורה א שורה ב</p>" in html and "<h2>כותרת</h2>" in html


def test_page_is_a_complete_rtl_document_with_an_escaped_title():
    doc = md2.page("# x", "a<b")
    assert doc.startswith("<!doctype html>") and 'dir="rtl"' in doc
    assert "<title>a&lt;b</title>" in doc and "<h1>" in doc


# ---- find_browser ---------------------------------------------------------------------------------------------

def test_find_browser_takes_the_first_known_install_path(monkeypatch):
    class FakePath:
        def __init__(self, p):
            self.p = p

        def exists(self):
            return self.p.endswith("chrome.exe")

    monkeypatch.setattr(md2, "Path", FakePath)
    assert md2.find_browser().endswith("chrome.exe")


def test_find_browser_falls_back_to_the_path_and_gives_none_when_nothing_is_there(monkeypatch):
    class NoPath:
        def __init__(self, p):
            pass

        def exists(self):
            return False

    monkeypatch.setattr(md2, "Path", NoPath)
    monkeypatch.setattr(md2.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "chromium" else None)
    assert md2.find_browser() == "/usr/bin/chromium"
    monkeypatch.setattr(md2.shutil, "which", lambda name: None)
    assert md2.find_browser() is None


# ---- main -----------------------------------------------------------------------------------------------------

def _source(tmp_path):
    src = tmp_path / "guide.md"
    src.write_text("# מדריך\n\nטקסט `80/tcp`\n", encoding="utf-8")
    return src


def test_main_html_only_writes_the_page_where_asked_and_exits_zero(tmp_path, capsys):
    out = tmp_path / "x.html"
    assert md2.main([str(_source(tmp_path)), "--html", str(out), "--title", "T"]) == 0
    text = out.read_text(encoding="utf-8")
    assert "<title>T</title>" in text and '<code dir="ltr">80/tcp</code>' in text
    assert f"html: {out}" in capsys.readouterr().out
    assert not (tmp_path / "guide.pdf").exists()


def test_main_without_html_uses_a_temp_file_named_after_the_source(tmp_path, capsys):
    assert md2.main([str(_source(tmp_path))]) == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith("html: ") and line.endswith("guide.html")
    assert Path(line[6:]).read_text(encoding="utf-8").startswith("<!doctype html>")


def test_main_pdf_without_a_browser_exits_two_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(md2, "find_browser", lambda: None)
    assert md2.main([str(_source(tmp_path)), "--pdf", "--html", str(tmp_path / "x.html")]) == 2
    assert "PDF not written" in capsys.readouterr().err
    assert not (tmp_path / "guide.pdf").exists()


def _browser(tmp_path, body):
    exe = tmp_path / "fakebrowser"
    exe.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return str(exe)


@needs_posix
def test_main_pdf_counts_pages_and_replaces_a_stale_pdf(tmp_path, monkeypatch, capsys):
    # the stand-in prints to the path it is given, as Edge does: two /Page objects and a /Pages root
    exe = _browser(tmp_path, 'for a; do case "$a" in --print-to-pdf=*) f="${a#--print-to-pdf=}";; esac; done\n'
                             'printf "%%PDF-1.4 /Type /Pages /Type /Page /Type /Page\\n" > "$f"\n')
    monkeypatch.setattr(md2, "find_browser", lambda: exe)
    (tmp_path / "guide.pdf").write_bytes(b"STALE")
    assert md2.main([str(_source(tmp_path)), "--pdf", "--html", str(tmp_path / "x.html")]) == 0
    assert "(2 pages)" in capsys.readouterr().out
    assert (tmp_path / "guide.pdf").read_bytes().startswith(b"%PDF-")


@needs_posix
def test_main_pdf_exit_zero_of_the_browser_is_not_evidence(tmp_path, monkeypatch, capsys):
    exe = _browser(tmp_path, "exit 0\n")                       # rc 0 and no file written
    monkeypatch.setattr(md2, "find_browser", lambda: exe)
    assert md2.main([str(_source(tmp_path)), "--pdf", "--html", str(tmp_path / "x.html")]) == 3
    assert "PDF not written (rc=0)" in capsys.readouterr().err


@needs_posix
def test_main_pdf_a_file_that_is_not_a_pdf_is_a_failure_with_the_browsers_stderr(tmp_path, monkeypatch, capsys):
    exe = _browser(tmp_path, 'for a; do case "$a" in --print-to-pdf=*) f="${a#--print-to-pdf=}";; esac; done\n'
                             'echo "boom" > "$f"; echo "browser said no" >&2; exit 4\n')
    monkeypatch.setattr(md2, "find_browser", lambda: exe)
    assert md2.main([str(_source(tmp_path)), "--pdf", "--html", str(tmp_path / "x.html")]) == 3
    assert "rc=4" in capsys.readouterr().err


def test_running_the_file_as_a_script_exits_with_the_mains_code(tmp_path, monkeypatch, capsys):
    import runpy
    out = tmp_path / "s.html"
    monkeypatch.setattr(sys, "argv", ["md2pdf_he.py", str(_source(tmp_path)), "--html", str(out)])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(REPO / "tools" / "docs" / "md2pdf_he.py"), run_name="__main__")
    assert ex.value.code == 0 and out.exists()
