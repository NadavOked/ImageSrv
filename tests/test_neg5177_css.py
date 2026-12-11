"""#5177: negative control for the three static stylesheets that had none: progress.css, learning.css, nicsvc.css.

A stylesheet has no function to call, so the behaviour here is what a browser would compute from the declarations: the
file is parsed the way a browser reads it (comments gone, rules and at-rules split, a comma group becomes one rule per
selector, later declarations win) and each test asserts the *effective value* of a declaration that carries behaviour --
which bar moves, what stops it, what the reduced-motion query overrides, which column a grid has on a phone, which edge
is "start" in a right-to-left page. Colours, radii and spacing on the 4px scale are design values and are not asserted
here (the spacing of learning.css and nicsvc.css is bound by test_spacing_learning_2922.py / test_spacing_console_2922.py).
"""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "server" / "static"


def parse(name: str) -> list[tuple[str, str, dict[str, str]]]:
    """[(context, selector, {property: value})]; context is '' or the enclosing '@media (...)' / '@keyframes name'."""
    text = re.sub(r"/\*.*?\*/", "", (STATIC / name).read_text(encoding="utf-8"), flags=re.S)
    out: list[tuple[str, str, dict[str, str]]] = []

    def walk(src: str, ctx: str) -> None:
        i = 0
        while True:
            j = src.find("{", i)
            if j < 0:
                return
            prelude = " ".join(src[i:j].split())
            depth, k = 1, j + 1
            while depth and k < len(src):
                depth += {"{": 1, "}": -1}.get(src[k], 0)
                k += 1
            body = src[j + 1:k - 1]
            if prelude.startswith(("@media", "@keyframes")):
                walk(body, (ctx + " " + prelude).strip())
            else:
                decls = {}
                for one in body.split(";"):
                    prop, _, val = one.partition(":")
                    if prop.strip():
                        decls[prop.strip()] = " ".join(val.split())
                for sel in prelude.split(","):
                    out.append((ctx, " ".join(sel.split()), decls))
            i = k

    walk(text, "")
    return out


def decl(rules, selector: str, ctx: str = "") -> dict[str, str]:
    """The declarations a browser applies to `selector` in `ctx`: every matching rule, later ones win."""
    merged: dict[str, str] = {}
    hit = False
    for c, s, d in rules:
        if c == ctx and s == selector:
            merged.update(d)
            hit = True
    assert hit, f"no rule {selector!r} in context {ctx!r}"
    return merged


def test_the_parser_reads_what_a_browser_reads():
    rules = parse("progress.css")
    assert decl(rules, ".bar.stopped > i") == {"animation": "none"}
    assert decl(rules, ".bar > i.stopped") == {"animation": "none"}          # a comma group: one rule per selector
    assert decl(rules, "to", "@keyframes progress-unknown") == {"transform": "translateX(145%)"}
    assert decl(rules, ".bar.indeterminate > i", REDUCED) == {"animation": "none"}


# ---------------------------------------------------------------------------------------------------- progress.css

PROGRESS = parse("progress.css")
UNKNOWN = (".bar.indeterminate > i", ".bar > i.indeterminate")
REDUCED = "@media (prefers-reduced-motion: reduce)"


def test_an_unknown_total_is_a_fixed_width_stripe_that_slides_forever():
    for sel in UNKNOWN:
        d = decl(PROGRESS, sel)
        assert d["width"] == "40%", sel
        assert d["animation"] == "progress-unknown 1.5s ease-in-out infinite alternate", sel
        assert d["background"] == "repeating-linear-gradient(110deg, #4188af 0 8px, #a2cfe5 8px 16px)", sel


def test_the_animation_name_is_defined_and_slides_by_145_percent_of_the_stripe():
    names = {c.split()[-1] for c, _, _ in PROGRESS if c.startswith("@keyframes")}
    for sel in UNKNOWN:
        assert decl(PROGRESS, sel)["animation"].split()[0] in names, sel
    frames = {s: d for c, s, d in PROGRESS if c == "@keyframes progress-unknown"}
    assert frames == {"to": {"transform": "translateX(145%)"}}


def test_an_idle_unknown_bar_is_dimmed_hatched_and_does_not_move():
    for sel in (".bar.unknown-idle > i", ".bar > i.unknown-idle"):
        d = decl(PROGRESS, sel)
        assert d["opacity"] == ".25", sel
        assert d["background"] == "repeating-linear-gradient(110deg, #82939d 0 2px, transparent 2px 8px)", sel
        assert "animation" not in d and "width" not in d, sel


def test_a_stopped_bar_stops_moving_but_keeps_its_stripe():
    for sel in (".bar.stopped > i", ".bar > i.stopped"):
        assert decl(PROGRESS, sel) == {"animation": "none"}, sel


def test_reduced_motion_only_removes_the_animation_so_the_total_stays_visibly_unknown():
    for sel in UNKNOWN:
        assert decl(PROGRESS, sel, REDUCED) == {"animation": "none"}, sel
        base = decl(PROGRESS, sel)          # the stripe (width + hatching) is untouched outside the query
        assert base["width"] == "40%" and base["background"].startswith("repeating-linear-gradient(110deg, #4188af")
    assert {c for c, _, _ in PROGRESS} == {"", "@keyframes progress-unknown", REDUCED}


# ---------------------------------------------------------------------------------------------------- learning.css

LEARNING = parse("learning.css")
PHONE = "@media (max-width:720px)"


def test_the_levels_are_three_equal_columns_that_may_shrink_and_one_column_on_a_phone():
    assert decl(LEARNING, ".learn-levels")["display"] == "grid"
    assert decl(LEARNING, ".learn-levels")["grid-template-columns"] == "repeat(3,minmax(0,1fr))"
    assert decl(LEARNING, ".learn-levels", PHONE) == {"grid-template-columns": "1fr"}


def test_on_a_phone_the_steps_and_the_offer_stack_and_stretch():
    for sel in (".learn-steps", ".learn-offer"):
        assert decl(LEARNING, sel, PHONE) == {"flex-direction": "column", "align-items": "stretch"}, sel
    assert decl(LEARNING, ".learn-steps")["display"] == "flex"
    assert decl(LEARNING, ".learn-offer")["align-items"] == "center"


def test_each_step_takes_an_equal_share_and_the_offer_text_takes_the_rest_without_overflowing():
    assert decl(LEARNING, ".learn-steps .st")["flex"] == "1"
    assert decl(LEARNING, ".learn-steps .st")["min-width"] == "0"
    assert decl(LEARNING, ".learn-offer .t")["flex"] == "1"
    assert decl(LEARNING, ".learn-offer .t")["min-width"] == "0"


def test_the_step_states_are_told_apart_by_their_border_colour_token():
    assert decl(LEARNING, ".learn-steps .st.done")["border-color"] == "var(--clr-success)"
    assert decl(LEARNING, ".learn-steps .st.bad")["border-color"] == "var(--clr-warning)"
    now = decl(LEARNING, ".learn-steps .st.now")
    assert now["border-color"] == "var(--clr-action)" and now["box-shadow"] == "0 0 0 1px var(--clr-action)"


def test_the_delta_table_strikes_the_old_value_and_keeps_numbers_on_one_line():
    assert decl(LEARNING, ".learn-delta .old")["text-decoration"] == "line-through"
    assert decl(LEARNING, ".learn-delta .num")["white-space"] == "nowrap"
    assert decl(LEARNING, ".learn-delta .act") == {"white-space": "nowrap", "text-align": "end"}
    assert decl(LEARNING, ".learn-delta .new")["font-weight"] == "600"


def test_the_delta_table_is_full_width_with_collapsed_borders_and_no_zebra_and_start_aligned_headers():
    table = decl(LEARNING, ".learn-delta")
    assert table["width"] == "100%" and table["border-collapse"] == "collapse"
    assert decl(LEARNING, ".learn-delta tr")["background"] == "none"
    assert decl(LEARNING, ".learn-delta tbody tr:nth-child(even)")["background"] == "none"
    assert decl(LEARNING, ".learn-delta th")["text-align"] == "start"


def test_the_connection_map_table_keeps_wires_on_one_line_and_names_at_least_130px():
    assert decl(LEARNING, ".smap-t td.wire")["white-space"] == "nowrap"
    assert decl(LEARNING, ".smap-t td.name") == {"width": "auto", "min-width": "130px"}
    assert decl(LEARNING, ".smap-t td .sub")["display"] == "block"


def test_the_connection_map_recommendation_row_is_a_start_aligned_flex_row_with_a_success_border():
    reco = decl(LEARNING, ".smap-reco")
    assert reco["display"] == "flex" and reco["align-items"] == "flex-start" and reco["gap"] == "12px"
    assert reco["border"] == "1px solid var(--clr-success)" and reco["margin"] == "0 24px 12px"
    assert decl(LEARNING, ".smap-note.warn")["border-inline-start-color"] == "var(--clr-warning)"
    assert decl(LEARNING, ".smap-t tr.use td")["background"] == "var(--clr-success-soft)"
    assert decl(LEARNING, ".smap-t tr.avoid td")["background"] == "var(--clr-warning-soft)"


# ---------------------------------------------------------------------------------------------------- nicsvc.css

NIC = parse("nicsvc.css")
NARROW = "@media (max-width:560px)"
NO_MOTION = "@media (prefers-reduced-motion:reduce)"


def test_the_app_grid_gives_the_pending_strip_its_own_collapsing_row_between_header_and_body():
    assert decl(NIC, "#app")["grid-template-rows"] == "var(--header-height) min-content minmax(0,1fr)"
    assert decl(NIC, ".ns-pend-slot")["min-width"] == "0"


def test_the_progress_ring_draws_a_100_5_dash_that_shrinks_with_the_fraction_and_starts_at_the_top():
    fg = decl(NIC, ".ns-ring .fg")
    assert fg["stroke-dasharray"] == "100.5"
    assert fg["stroke-dashoffset"] == "calc(100.5 * (1 - var(--p)))"
    assert fg["stroke-linecap"] == "round" and fg["transition"] == "stroke-dashoffset 1s linear"
    assert decl(NIC, ".ns-ring")["--p"] == "1"
    assert decl(NIC, ".ns-ring svg")["transform"] == "rotate(-90deg) scaleY(-1)"
    assert decl(NIC, ".ns-ring circle")["fill"] == "none"


def test_reduced_motion_turns_the_ring_transition_off_and_nothing_else():
    assert decl(NIC, ".ns-ring .fg", NO_MOTION) == {"transition": "none"}
    assert {c for c, _, _ in NIC} == {"", NARROW, NO_MOTION}


def test_the_big_ring_is_96px_with_its_own_stroke_width():
    big = decl(NIC, ".ns-ring.big")
    assert big["width"] == "96px" and big["height"] == "96px"
    assert decl(NIC, ".ns-ring.big circle")["stroke-width"] == "3"
    assert decl(NIC, ".ns-ring circle")["stroke-width"] == "3.5"
    assert decl(NIC, ".ns-ring")["width"] == "40px" and decl(NIC, ".ns-ring")["height"] == "40px"


def test_addresses_and_ports_stay_left_to_right_inside_a_right_to_left_page():
    addr = decl(NIC, ".ns-addr")
    assert addr["direction"] == "ltr" and addr["unicode-bidi"] == "isolate"
    port = decl(NIC, ".ns-svr .t .pt")
    assert port["direction"] == "ltr" and port["unicode-bidi"] == "isolate"


def test_a_service_message_is_indented_44px_from_the_start_edge_and_loses_it_on_a_narrow_screen():
    assert decl(NIC, ".ns-msg")["margin-inline-start"] == "44px"
    assert decl(NIC, ".ns-msg", NARROW)["margin-inline-start"] == "0"
    assert decl(NIC, ".ns-pend", NARROW)["padding"] == "12px 12px"


def test_the_service_row_is_an_icon_text_switch_grid_and_only_the_first_row_has_no_top_border():
    assert decl(NIC, ".ns-svr .rw")["grid-template-columns"] == "32px minmax(0,1fr) auto"
    assert decl(NIC, ".ns-svr:first-child")["border-top"] == "0"
    assert decl(NIC, ".ns-svr")["border-top"] == "1px solid var(--clr-row-border)"
    assert decl(NIC, ".ns-svl")["list-style"] == "none"


def test_the_pending_strip_wraps_and_the_text_block_may_shrink_below_its_320px_basis():
    assert decl(NIC, ".ns-pend")["flex-wrap"] == "wrap"
    assert decl(NIC, ".ns-pend .tx")["flex"] == "1 1 320px"
    assert decl(NIC, ".ns-pend .tx")["min-width"] == "0"
    assert decl(NIC, ".ns-pend>svg")["flex"] == "none"


def test_the_service_badges_never_wrap_and_an_unset_badge_is_dashed_while_none_is_a_solid_inset_line():
    assert decl(NIC, ".ns-sc")["white-space"] == "nowrap"
    assert decl(NIC, ".ns-svcs")["flex-wrap"] == "wrap"
    assert decl(NIC, ".ns-sc.unset")["outline"] == "1px dashed var(--clr-border)"
    assert decl(NIC, ".ns-sc.none")["box-shadow"] == "inset 0 0 0 1px var(--clr-border)"
    assert decl(NIC, "tr[data-nic]")["cursor"] == "pointer"


def test_the_four_status_words_use_four_different_colour_tokens():
    colours = {s: decl(NIC, f".ns-st.{s}")["color"] for s in ("on", "off", "chg", "w")}
    assert colours == {"on": "var(--clr-success-fg)", "off": "var(--clr-muted)",
                       "chg": "var(--clr-action-fg)", "w": "var(--clr-warning-fg)"}


def test_the_pending_strip_variants_and_message_variants_swap_the_background_token():
    assert decl(NIC, ".ns-pend")["background"] == "var(--clr-warning-soft)"
    assert decl(NIC, ".ns-pend.info")["background"] == "var(--clr-info-soft)"
    assert decl(NIC, ".ns-pend.bad")["background"] == "var(--clr-danger-soft)"
    assert decl(NIC, ".ns-msg.info")["background"] == "var(--clr-info-soft)"
    assert decl(NIC, ".ns-msg.bad")["background"] == "var(--clr-danger-soft)"


def test_the_handover_screen_is_a_centred_column_with_a_36ch_text_measure():
    hand = decl(NIC, ".ns-hand")
    assert hand["flex-direction"] == "column" and hand["align-items"] == "center" and hand["text-align"] == "center"
    assert decl(NIC, ".ns-hand p")["max-width"] == "36ch"
    assert decl(NIC, ".ns-hand .later")["width"] == "100%"
