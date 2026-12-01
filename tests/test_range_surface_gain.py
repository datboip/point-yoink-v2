# SPDX-License-Identifier: AGPL-3.0-or-later
"""On a RANGE the Surface presets use the RANGE's own brightness steps; the MIRACO keeps its measured gains."""
from app2.scan import range_device
from app2.scan.surface import RANGE_STEP, preset, profiles


def test_range_sprayed_starts_at_step_3_not_the_miraco_gain_of_1():
    assert preset("far", "Sprayed")["gain"] == 1                    # the MIRACO measurement, unchanged (what a RANGE got 2026-11-27)
    assert preset("far", "Sprayed", "range")["gain"] == 3


def test_every_range_step_is_a_real_brightness_step_and_other_settings_stay():
    for name in ("Normal", "Dark", "Shiny", "Sprayed"):
        r, m = preset("far", name, "range"), preset("far", name)
        assert 1 <= r["gain"] <= len(range_device.BRIGHTNESS)
        assert {k: v for k, v in r.items() if k != "gain"} == {k: v for k, v in m.items() if k != "gain"}
    assert RANGE_STEP["Dark"] > RANGE_STEP["Normal"] > RANGE_STEP["Shiny"]


def test_miraco_presets_are_untouched():
    for name, p in profiles("near")["presets"].items(): assert preset("near", name) == dict(p)
