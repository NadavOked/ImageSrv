"""#5166 -- `server/disks/smart_names.py`: SMART in Hebrew and its verdict, from the two knowledge tables of #1921.

`test_smart_tables_1921.py` proves the server and the agent read the same tables and agree on the fixtures; `test_smart_table_1859.py`
and `test_smart_history_1859.py` cover the rise-of-a-critical-counter rule. What is asserted here is the module's own lookups against the
REAL tables: how a table file is read (columns, comments, '-'), how a row is found (by id AND the name smartctl printed, never by id
alone), what an unknown attribute is called ("not known" and never "fine"), the NVMe and hardware indexes, and the temperature rule
that needs the disk's own WCTEMP.

Equivalent mutant, not tested: `row` without its `if vendor` guard. `ATA.get((attr_id, None))` needs a table row named by nothing; there is
none (`test_no_row_of_the_tables_is_named_by_nothing...` keeps it so), and `(attr_id, "")` is no key either.
"""

from __future__ import annotations

import pytest

from server.disks import smart_names as sn

ROW = "\t".join(["ata", "5", "Reallocated_Sector_Ct", "raw", ">", "0", "orange", "reallocated", "any", "he name", "he explain"])


def table(tmp_path, *lines: str):
    path = tmp_path / "t.tsv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --- reading a table file ----------------------------------------------------------------------------------------------


def test_a_table_line_becomes_a_row_with_every_column_named_and_a_dash_is_none(tmp_path):
    dashes = "\t".join(["ata", "1", "Raw_Read_Error_Rate", "-", "-", "-", "info", "-", "any", "he", "explain"])
    got = sn._load(table(tmp_path, "# a comment", "", ROW, dashes))
    assert [r["id"] for r in got] == ["5", "1"]                              # the comment and the blank line are no rows
    assert got[0] == dict(zip(sn.COLUMNS, ROW.split("\t")))
    assert got[1]["field"] is None and got[1]["op"] is None and got[1]["word"] is None and got[1]["media"] == "any"


@pytest.mark.parametrize("cells", [10, 12])
def test_a_line_with_the_wrong_number_of_columns_is_refused_by_name_and_not_read_as_something(tmp_path, cells):
    line = "\t".join(ROW.split("\t")[:cells] + ["x"] * max(0, cells - 11))
    assert len(line.split("\t")) == cells
    with pytest.raises(ValueError, match=f"{cells} columns, not 11"):
        sn._load(table(tmp_path, line))


# --- finding a row -----------------------------------------------------------------------------------------------------


def test_a_row_is_found_by_the_id_and_the_name_smartctl_printed(tmp_path):
    got = sn.row(5, "Reallocated_Sector_Ct")
    assert got is not None and got["word"] == "reallocated" and got["table"] == "smart"
    assert sn.row(5, "Some_Other_Name") is None                              # the id alone is not a match (#1923)
    assert sn.row(4242, "Reallocated_Sector_Ct") is None


@pytest.mark.parametrize("vendor", [None, ""])
def test_an_attribute_without_a_name_is_not_matched_even_when_its_id_is_in_the_table(vendor):
    assert sn.row(5, vendor) is None and sn.word(5, vendor) is None and sn.judge_ata(5, vendor, 100, 50) == "unknown"


def test_the_indexes_hold_the_right_rows_under_the_right_keys():
    assert all(isinstance(k, tuple) and isinstance(k[0], int) for k in sn.ATA)          # (int id, name)
    assert sn.ATA[(5, "Reallocated_Sector_Ct")]["table"] == "smart"
    assert set(sn.NVME) >= {"critical_warning", "temperature", "available_spare", "percentage_used"}
    assert all(r["kind"] == "nvme" and r["id"] == k for k, r in sn.NVME.items())        # keyed by the line's id
    assert set(sn.HW) == {r["word"] for r in sn.HW.values()} and "link_reset" in sn.HW
    assert all(r["kind"] == "hw" and r["table"] == "hw" for r in sn.HW.values())        # keyed by the reason word
    assert sn.NVME_NAMES["temperature"] == (sn.NVME["temperature"]["name_he"], sn.NVME["temperature"]["explain_he"])
    assert sn.NVME_NAMES["temperature"][0] == "טמפרטורה"


def test_the_hardware_sentence_is_the_tables_and_an_unknown_word_has_none():
    assert sn.hw_sentence("link_reset") == sn.HW["link_reset"]["explain_he"] and sn.hw_sentence("link_reset")
    assert sn.hw_sentence("no_such_word") is None


# --- naming ------------------------------------------------------------------------------------------------------------


def test_a_known_attribute_is_named_in_hebrew_with_its_explanation_and_flagged_known():
    he, explain, known = sn.name(5, "Reallocated_Sector_Ct")
    assert known is True and he == "סקטורים שהועברו" and explain.startswith("סקטורים")


def test_an_unknown_name_is_shown_by_the_vendors_name_and_never_as_fine():
    assert sn.name(5, "Brand_New_Counter") == ("Brand_New_Counter", "לא מוכר", False)


def test_an_attribute_with_no_name_at_all_is_shown_by_its_id_and_says_the_vendor_name_did_not_arrive():
    assert sn.name(5) == ("מאפיין 5", "לא מוכר — שם היצרן לא התקבל", False)
    assert sn.name(5, None) == ("מאפיין 5", sn.NO_NAME_HE, False)
    assert sn.NO_NAME_HE != sn.UNKNOWN_HE


def test_the_reason_word_of_an_attribute_is_its_rows_and_none_when_unknown():
    assert sn.word(5, "Reallocated_Sector_Ct") == "reallocated"
    assert sn.word(5, "Brand_New_Counter") is None and sn.word(4242, "Reallocated_Sector_Ct") is None


# --- the temperature rule needs the disk's own WCTEMP ---------------------------------------------------------------------


def test_the_nvme_temperature_rule_without_the_disks_wctemp_judges_nothing():
    rule = sn.NVME["temperature"]
    assert rule["value"] == "wctemp"
    assert sn._holds(rule, 99, None) is False                                # no WCTEMP: no verdict, not "hot"
    assert sn._holds(rule, 70, 70) is True and sn._holds(rule, 69, 70) is False    # `>=` the disk's own limit


@pytest.mark.parametrize("op, x, t, want", [(">", 5, 5, False), (">", 6, 5, True), (">=", 5, 5, True), (">=", 4, 5, False),
                                            ("<", 5, 5, False), ("<", 4, 5, True), ("<=", 5, 5, True), ("<=", 6, 5, False),
                                            ("!!", 5, 5, False), ("!!", 4, 5, False)])
def test_every_operator_of_a_rule_is_judged_at_its_boundary_and_an_unknown_operator_never_holds(op, x, t, want):
    assert sn._holds({"value": str(t), "op": op}, x, None) is want


# --- the verdict of one ATA attribute (judge_ata) --------------------------------------------------------------------------


def test_an_attribute_the_tables_do_not_know_is_unknown_and_never_ok():
    assert sn.judge_ata(5, "Brand_New_Counter", 100, 0) == "unknown"
    assert sn.judge_ata(4242, "Reallocated_Sector_Ct", 100, 0) == "unknown"


def test_an_attribute_the_table_only_describes_is_info_whatever_its_number():
    assert sn.judge_ata(9, "Power_On_Hours", 100, 99999) == "info"


def test_a_raw_counter_rule_judges_the_raw_value_at_its_boundary():
    assert sn.judge_ata(5, "Reallocated_Sector_Ct", 100, 0) == "ok"
    assert sn.judge_ata(5, "Reallocated_Sector_Ct", 100, 1) == "orange"
    assert sn.judge_ata(5, "Reallocated_Sector_Ct", 0, 0) == "ok"                  # the normalised value is not what is judged


def test_a_normalised_value_rule_judges_the_value_and_not_the_raw_number():
    assert sn.judge_ata(177, "Wear_Leveling_Count", 11, 0) == "ok"
    assert sn.judge_ata(177, "Wear_Leveling_Count", 10, 99999) == "orange"
    assert sn.judge_ata(177, "Wear_Leveling_Count", 0, 99999) == "orange"


def test_a_rule_whose_number_did_not_arrive_is_info_and_not_ok():
    assert sn.judge_ata(5, "Reallocated_Sector_Ct", 100, None) == "info"
    assert sn.judge_ata(177, "Wear_Leveling_Count", None, 0) == "info"


def test_a_temperature_is_read_from_the_low_byte_of_the_raw_value_when_the_raw_is_packed():
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 60) == "ok"
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 61) == "orange"
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 0x0010_003D) == "orange"       # min/max packed above the low byte: 0x3D = 61 ...
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 0x0010_0033) == "ok"           # ... 0x33 = 51
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 256 + 70) == "orange"          # 326 % 256 = 70
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 151) == "info"                 # 151 % 256 = 151: not a temperature


@pytest.mark.parametrize("raw", [0, -3, 151, 151 + 256])
def test_a_temperature_outside_one_to_one_fifty_is_not_judged(raw):
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, raw) in ("info", "ok")
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, raw) != "orange"


def test_a_temperature_of_one_and_of_one_fifty_is_judged_and_the_one_in_between_is_not_hot():
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 1) == "ok"
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 150) == "orange"
    assert sn.judge_ata(190, "Airflow_Temperature_Cel", 60, 0) == "info"


def test_a_rule_for_ssd_only_is_info_on_a_disk_and_on_a_medium_nobody_knows_and_judged_on_an_ssd():
    assert sn.row(183, "Runtime_Bad_Block")["media"] == "ssd"
    assert sn.judge_ata(183, "Runtime_Bad_Block", 100, 5, media="ssd") == "orange"
    assert sn.judge_ata(183, "Runtime_Bad_Block", 100, 0, media="ssd") == "ok"
    assert sn.judge_ata(183, "Runtime_Bad_Block", 100, 5, media="hdd") == "info"
    assert sn.judge_ata(183, "Runtime_Bad_Block", 100, 5, media=None) == "info"
    assert sn.judge_ata(183, "Runtime_Bad_Block", 100, 5) == "info"


def test_a_rule_for_any_medium_is_judged_on_every_medium():
    for media in ("ssd", "hdd", None):
        assert sn.judge_ata(5, "Reallocated_Sector_Ct", 100, 1, media=media) == "orange"


# --- the lists the console and the history lean on -----------------------------------------------------------------------------


def test_every_critical_word_is_a_real_row_and_the_critical_ids_and_nvme_lines_are_the_ones_nadav_took():
    words = {r["word"] for r in sn.ATA.values()}
    assert sn.CRITICAL_WORDS <= words
    assert sn.CRITICAL == frozenset({5, 10, 187, 196, 197, 198, 199})
    assert sn.CRITICAL_NVME == {"critical_warning", "media_errors"} and sn.CRITICAL_NVME <= set(sn.NVME)
    assert "crc" not in sn.CRITICAL_WORDS and "hot_now" not in sn.CRITICAL_WORDS      # the cable and the heat are not "replace the disk"
    assert "link_reset" not in sn.CRITICAL_WORDS


def test_the_critical_words_are_the_ones_nadav_took_and_no_other():
    assert sn.CRITICAL_WORDS == {"reallocated", "spin_retry", "reported_uncorrectable", "realloc_event", "pending_sectors",
                                 "uncorrectable", "bad_blocks"}


def test_the_nvme_rules_hold_at_their_boundaries_and_the_info_lines_never_hold():
    spare, used, media = sn.NVME["available_spare"], sn.NVME["percentage_used"], sn.NVME["media_errors"]
    assert (sn._holds(spare, 10, None), sn._holds(spare, 11, None)) == (True, False)
    assert (sn._holds(used, 90, None), sn._holds(used, 89, None)) == (True, False)
    assert (sn._holds(media, 1, None), sn._holds(media, 0, None)) == (True, False)
    assert sn.NVME["error_log_entries"]["op"] is None
    assert sn.NVME["error_log_entries"]["verdict"] == "info" and sn.NVME["error_log_entries"]["word"] is None


# --- the indexes, on rows made here -----------------------------------------------------------------------------------------------


def test_the_hardware_index_is_keyed_by_the_reason_word_and_not_by_the_id_of_its_line():
    rows = [dict(zip(sn.COLUMNS, ("hw", "line_id", "drawer", "-", "-", "-", "hw", "the_word", "any", "he", "ex")))]
    ata, nvme, hw = sn._index([{k: (None if v == "-" else v) for k, v in rows[0].items()}], "hw")
    assert list(hw) == ["the_word"] and ata == {} and nvme == {}
    assert hw["the_word"]["table"] == "hw"


def test_no_row_of_the_tables_is_named_by_nothing_so_an_attribute_without_a_name_can_never_match_one():
    assert all(name_ is not None for (_, name_) in sn.ATA)
