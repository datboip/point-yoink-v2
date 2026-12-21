"""The Build page's To check card: what the build could not settle, one row each, a click opens the place (2026-11-23)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from app2.qt.check_list import to_check, CheckList

SIDES = [{"id": "s%d" % n, "n": n, "active": True} for n in range(1, 8)]


def P(n, source=None, method="plate", **more):
    st = dict({"source": source} if source else {}, **more)
    return {"id": "side.platter@s%d" % n, "n": n, "method": method, "status": "fresh", "stats": st}


def test_sides_the_build_could_not_cut_are_listed_with_their_place():
    nodes = [P(1, "manual", "manual"), P(2, "live plane"), P(6, "uncut (plane crossed the part)"), P(7, "no bed in view", base_cut_skipped=True),
             P(5, "failed"), {"id": "side.fuse@s2", "n": 2, "stats": {}}]
    got = to_check(nodes, [], SIDES)
    assert [(i["text"], i["go"]) for i in got] == [("Side 5: bed cut failed", ("base", 5)), ("Side 6: bed still on", ("base", 6)),
                                                    ("Side 7: no bed found", ("base", 7))]


def test_a_scan_with_no_base_at_all_has_nothing_to_check():
    """A hand-held MIRACO scan: no side sees a base, and that is fine."""
    nodes = [P(n, "no bed in view", base_cut_skipped=True) for n in (1, 2, 3)]
    assert to_check(nodes, [], SIDES) == []


def test_a_kept_base_and_a_left_out_side_are_not_asked_about():
    nodes = [P(1, "live plane"), P(2, "uncut (plane crossed the part)", "none"), P(3, "uncut (plane crossed the part)")]
    sides = [dict(s, active=s["n"] != 3) for s in SIDES]
    assert to_check(nodes, [], sides) == []


def test_the_line_up_doubting_a_base_and_a_side_left_out_are_listed():
    nodes = [P(1, "live plane"), P(3, "manual", "manual"), P(6, "uncut (plane crossed the part)")]
    lineup = [{"id": "lineup.place", "warn": ["Side 3: its base plane was ignored for placing. 2 of its 3 good fits run through it, so it is probably not the real base.",
                                              "Side 6: its base plane was ignored for placing."]}]
    got = to_check(nodes, lineup, SIDES, {"s4": {"n": 4, "agree": 31}})
    # the line-up ignoring a base plane is not listed: on a side lying on another face that is right (2026-11-28)
    assert [(i["text"], i["go"]) for i in got] == [("Side 4: left out", ("base", 4)), ("Side 6: bed still on", ("base", 6))]


def test_rows_say_why_with_the_number_behind_it():
    got = to_check([P(6, "uncut (plane crossed the part)")], [], SIDES, {"s4": {"n": 4, "agree": 41.6}})
    assert got[0]["sub"].startswith("Only 42% of it matched") and got[0]["sid"] == "s4"
    assert "ran through the part" in got[1]["sub"]


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_the_card_hides_when_empty_and_a_clicked_row_goes_gray_and_goes_there():
    _app(); c = CheckList(); went = []; c.go.connect(went.append)
    c.set_items([]); assert c.isHidden()
    items = to_check([P(n, "uncut (plane crossed the part)") for n in range(1, 8)], [], SIDES)
    c.set_items(items); assert not c.isHidden() and len(c.rows) == 7 and c.more.text() == "4 more: scroll" and c.head.text().endswith("To check \u00b7 7")
    assert c.first()["go"] == ("base", 1)
    c.rows[0].clicked.emit(c.rows[0].item)
    assert went == [("base", 1)] and c.rows[0].seen and c.first()["go"] == ("base", 2)


def test_an_answer_ticks_the_row_and_opens_the_next():
    _app(); c = CheckList(); went = []; acts = []; c.go.connect(went.append); c.act.connect(lambda i, a: acts.append((i["n"], a)))
    c.set_items(to_check([P(n, "uncut (plane crossed the part)") for n in (1, 2)], [], SIDES))
    c.rows[0].clicked.emit(c.rows[0].item); assert c.rows[0].property("open") and not c.rows[0].ask.isHidden()
    c.rows[0].buttons["fine"].click()
    assert acts == [(1, "fine")] and c.rows[0].done == "fine" and c.rows[0].text.text().startswith("\u2713")
    assert c.open_key == "uncut:2" and went[-1] == ("base", 2) and c.head.text().endswith("1 of 2 done")
    c.rows[1].buttons["fine"].click(); assert c.head.text().endswith("all done") and len(c.rows) == 2
    c.set_items(to_check([P(n, "uncut (plane crossed the part)") for n in (1, 2)], [], SIDES))      # the next build: still answered
    assert [r.done for r in c.rows] == ["fine", "fine"]


def test_mark_the_base_goes_there_and_leaves_the_row_open():
    _app(); c = CheckList(); acts = []; c.act.connect(lambda i, a: acts.append(a))
    c.set_items(to_check([P(1, "uncut (plane crossed the part)")], [], SIDES))
    c.rows[0].clicked.emit(c.rows[0].item); c.rows[0].buttons["mark"].click()
    assert acts == ["mark"] and c.rows[0].done is None


def test_a_left_out_side_brought_back_stays_ticked_until_the_next_build():
    _app(); c = CheckList(); acts = []; c.act.connect(lambda i, a: acts.append(a))
    sides = [dict(s, active=s["n"] != 4) for s in SIDES]
    c.set_items(to_check([], [], sides, {"s4": {"n": 4, "agree": 30}}))
    r = c.rows[0]; assert set(r.buttons) == {"use", "fixbase", "fine"} and r.buttons["fine"].text() == "Keep it out" and "side 4 with its bed cut" in r.ask.text()
    r.buttons["use"].click(); assert acts == ["use"]
    c.set_items(to_check([], [], SIDES, {}))                          # side 4 is in again: its row stays, ticked
    assert len(c.rows) == 1 and c.rows[0].done == "use" and c.rows[0].sub.text() == "Back in"
    c.forget_seen(); assert c.rows == [] and c.isHidden()


def test_keep_it_out_reads_kept_out():
    _app(); c = CheckList(); sides = [dict(s, active=s["n"] != 4) for s in SIDES]
    c.set_items(to_check([], [], sides, {"s4": {"n": 4, "agree": 30}})); c.rows[0].buttons["fine"].click()
    assert c.rows[0].sub.text() == "Kept out"


def test_the_header_folds_the_card_and_a_new_build_opens_it():
    _app(); c = CheckList(); c.set_items(to_check([P(n, "uncut (plane crossed the part)") for n in range(1, 6)], [], SIDES))
    assert not c.collapsed and not c.scroll_row.isHidden() and c.head.text().startswith("\u25be")
    c.head.click(); assert c.collapsed and c.scroll_row.isHidden() and c.more.isHidden() and c.head.text().startswith("\u25b8")
    c.forget_seen(); assert not c.collapsed and not c.scroll_row.isHidden()


def test_a_thing_back_after_its_fix_offers_the_hands_on_tools():
    _app(); c = CheckList(); sides_out = [dict(s, active=s["n"] != 4) for s in SIDES]
    out = lambda: to_check([], [], sides_out, {"s4": {"n": 4, "agree": 30}})
    c.set_items(out()); c.rows[0].buttons["use"].click()
    c.set_items(to_check([], [], SIDES, {})); c.forget_seen()               # back in, built: the ticked row drops off
    c.set_items(out())                                                      # ...and the next build left it out again
    r = c.rows[0]; assert r.done is None and r.sub.text().startswith("Still left out after Use it again.")
    assert list(r.buttons) == ["manual", "edit", "fine"] and r.buttons["manual"].text() == "Remove bed by hand"
    acts = []; c.act.connect(lambda i, a: acts.append(a)); r.buttons["edit"].click(); assert acts == ["edit"] and c.rows[0].done is None


def test_a_model_with_loose_bits_is_listed_first_and_offers_deep_clean():
    from app2.qt.check_list import to_check
    got = to_check([], [], [{"id": "a", "n": 1, "active": True}], None, {"biggest_share": 0.8086})
    assert got[0]["kind"] == "loose" and "19% loose" in got[0]["text"] and "81%" in got[0]["sub"]
    assert to_check([], [], [{"id": "a", "n": 1, "active": True}], None, {"biggest_share": 0.998}) == []


def test_auto_on_a_range_project_becomes_deep_clean_unless_edited():
    from app2.builder.preset_store import auto_for, recipe_fragment, preset_facts
    plain = recipe_fragment(preset_facts("auto"))
    assert auto_for("auto", plain, "range") == ("revo-device", None)
    assert auto_for("auto", plain, "miraco") == ("auto", plain)
    edited = recipe_fragment(dict(preset_facts("auto"), cleanup=7.0))
    assert auto_for("auto", edited, "range")[0] == "auto"
    assert auto_for("today", None, "range") == ("today", None)


def test_a_delete_that_is_off_is_on_the_list_with_its_answers():
    from app2.qt.check_list import to_check, WORDS
    items = to_check([], [], [{"id": "a", "n": 1, "active": True}],
                     deletes=[dict(num=4, removed=292, drift=0.948, tok="t", oid="op-0004", stage="meshed")])
    d = items[-1]
    assert d["kind"] == "delete_off" and d["text"] == "Delete 4: 95% off" and "292 faces" in d["sub"]
    assert d["go"] == ("meshed", 0) and d["oid"] == "op-0004" and d["tok"] == "t"
    assert [a[0] for a in WORDS["actions"]["delete_off"]] == ["showdel", "deloff", "fine"]


def test_looks_fine_on_a_delete_is_saved_with_the_project(tmp_path):
    import types
    from app2.qt.build_step import BuildStepPage as BuildStep
    os_ = __import__("os"); os_.makedirs(tmp_path / "stages")
    fake = types.SimpleNamespace(host_root=str(tmp_path), _refresh_rows=lambda: None)
    fake._deletes_ok = types.MethodType(BuildStep._deletes_ok, fake)
    BuildStep._delete_ok(fake, dict(oid="op-0004", removed=15))
    assert fake._deletes_ok() == {"op-0004": 15}


def test_auto_is_deep_clean_on_a_miraco_far_project_too():
    from app2.builder.preset_store import auto_for, RANGE_AUTO
    assert auto_for('auto', None, 'miraco-far') == (RANGE_AUTO, None)
    assert auto_for('auto', None, 'miraco') == ('auto', None)
    assert auto_for('today', None, 'miraco-far') == ('today', None)


def test_mostly_no_bed_is_a_scan_without_one_and_one_flat_spot_flags_nothing():
    """A hand-held scan where one side found a flat spot: the sides without a bed are not asked about (user 2026-12-15)."""
    nodes = [P(n, "no bed in view", base_cut_skipped=True) for n in (1, 2, 3)] + [P(4, "plate top")]
    assert to_check(nodes, [], SIDES) == []
    # most sides with a bed: the one without is still worth a look
    nodes = [P(1, "no bed in view", base_cut_skipped=True)] + [P(n, "plate top") for n in (2, 3, 4)]
    assert [i["text"] for i in to_check(nodes, [], SIDES)] == ["Side 1: no bed found"]
