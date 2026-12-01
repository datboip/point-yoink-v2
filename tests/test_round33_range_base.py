# SPDX-License-Identifier: AGPL-3.0-or-later
"""A RANGE on a plain turntable (no dots, so no live plane) sees the desk under it: the side's base is still found and cut,
while a close-up with no base in view stays uncut (2026-11-24)."""
import json
from scanner.stages.methods import side_platter as SP
from scanner.stages.runner import StepError


class Ctx:
    def __init__(self, text=None, fail=False): self.text, self.fail, self.calls = text, fail, []
    params = {"margin": 1.0}
    def call(self, args, **kw):
        self.calls.append(args)
        if self.fail: raise StepError("boom", "", 1, "crash")
        return self.text


def out(support=False, check=None, wrong=False):
    lines = ["STAGE turntable_support " + json.dumps({"verified": support})]
    if check: lines.append("STAGE plane_check " + json.dumps(check))
    if wrong: lines.append("STAGE wrong_plane " + json.dumps({"removed_share": .7}))
    return "\n".join(lines)


def look(text=None, fail=False):
    return SP.PlatterAuto().round_table(Ctx(text, fail), ["strip_table.py"])


RAISED = {"on_plane": 0.18, "near_under": 0.0, "desk": 0.13}          # side 6 of 2026-11-24


def test_a_raised_table_over_a_desk_counts_as_a_base():
    assert look(out(check=RAISED))


def test_a_round_rim_on_a_stand_counts_as_a_base():
    assert look(out(support=True, check=dict(RAISED, on_plane=0.05)))


def test_no_desk_far_below_stays_no_base():
    assert not look(out(check=dict(RAISED, desk=0.01)))                 # a close-up: no desk in view


def test_part_right_under_the_plane_stays_no_base():
    assert not look(out(check=dict(RAISED, near_under=0.10)))           # a part face: its walls are under it


def test_a_refused_plane_or_a_failed_cut_stays_no_base():
    assert not look(out(check=RAISED, wrong=True))
    assert not look(fail=True)
    assert not look(out(check=dict(RAISED, on_plane=0.04)))
