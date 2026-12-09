from types import SimpleNamespace as NS

from ppa.intake import segments


def _e(label, v):
    return (v, None, "high", NS(label=label))


def test_clean_strips_enumerators_and_note_refs():
    assert segments.clean("(a) Sale of products (Note 21)") == "Sale of products"
    assert segments.clean("ii) Rendering of services") == "Rendering of services"


def test_streams_named_and_lined_up_across_years():
    chosen = {
        "FY24A": [_e("Sale of widgets (Note 5)", 100), _e("Service revenue (Note 5)", 40)],
        "FY23A": [_e("Sale of widgets", 90), _e("Service revenue", 30)],
        "FY25E": [_e("Sale of widgets", 120), _e("Service income", 50)],   # same stream, other word
    }
    plan = segments.assign(chosen)
    assert plan.labels == {"revenue_from_operations": "Sale of widgets", "revenue_segment_2": "Service revenue"}
    assert sum(e[0] for e in plan.values_by_segment["revenue_segment_2"]["FY25E"]) == 50


def test_extra_streams_share_the_last_segment():
    chosen = {"FY24A": [_e("Alpha", 1), _e("Beta", 2), _e("Gamma", 3), _e("Delta", 4)]}
    plan = segments.assign(chosen)
    assert plan.labels["revenue_segment_3"].startswith("Other: Gamma; Delta")
    assert [e[0] for e in plan.values_by_segment["revenue_segment_3"]["FY24A"]] == [3, 4]


def test_explicit_segment_is_kept_and_total_only_year_goes_to_segment_1():
    chosen = {"FY24A": [_e("Alpha", 1), _e("Beta", 2)], "FY22A": [_e("Revenue from operations", 3)]}
    plan = segments.assign(chosen, {"revenue_segment_2": ["Analyst stream"], "revenue_segment_3": []})
    assert plan.labels["revenue_segment_2"] == "Analyst stream"
    assert plan.labels["revenue_from_operations"] == "Alpha" and plan.labels["revenue_segment_3"] == "Beta"
    assert plan.values_by_segment["revenue_from_operations"]["FY22A"][0][0] == 3
    assert any("only available as a total" in n for n in plan.notes)


def test_single_generic_line_names_segment_1():
    plan = segments.assign({"FY24A": [_e("Revenue from operations", 10)]})
    assert plan.labels == {"revenue_from_operations": "Revenue from operations"}
