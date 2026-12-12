# SPDX-License-Identifier: AGPL-3.0-or-later
"""Remove grid stripes: the Fused step can leave out depth seen nearly edge-on (fuse.py --edge-cut). Regular stripes on flat
faces came from those readings (measured 2026-12-08 on a four-side MIRACO scan and on a perfect made-up slab)."""
import os, re
from scanner.stages import params as PR
from scanner.stages.methods import legacy_flags

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_switch_changes_nothing_for_a_build_that_leaves_it_off():
    """Adding the switch must not mark existing projects 'to rebuild': while it is off it is not in a step's key and sends
    no flag. On, both change."""
    for name in ("tsdf", "plus"):
        schema = PR.METHOD_PARAMS[("fused", name)]; off = {p.name: p.default for p in schema}; on = dict(off, edge_cut=True)
        assert off["edge_cut"] is False
        assert "edge_cut" not in PR.key_params("fused", name, off) and PR.key_params("fused", name, on)["edge_cut"] is True
        assert "--edge-cut" not in legacy_flags(off, schema)
        flags = legacy_flags(on, schema); assert flags[flags.index("--edge-cut") + 1] == "True"
    assert "edge_cut" not in {p.name for p in PR.COMMON["side.fuse"]}       # the per-side previews are left as they were


def test_the_cut_works_without_the_jump_filter_and_keeps_the_filter_as_it_was():
    """MIRACO builds run with --filter 0 (the jump filter softened a recess), so the cut must not need it, and must not
    turn the jump test on: with the filter off no depth jump is big enough to count."""
    src = open(os.path.join(ROOT, "fuse.py")).read()
    assert re.search(r'add_argument\("--edge-cut", default="False"', src)
    assert "clean_on = a.filter > 0 or edge_cut" in src and 'jump_mm = a.filter if a.filter > 0 else float("inf")' in src
    assert "if a.filter > 0: d = clean_frame(" not in src               # every frame path asks clean_on
    assert re.search(r"^EDGE_CUT_DEG = 70\.0", src, re.M)


def test_the_build_page_offers_it_for_both_methods():
    words = open(os.path.join(ROOT, "app2", "qt", "build_words.py")).read()
    assert 'toggle("Remove grid stripes", "fused.tsdf.edge_cut", False, show_if="tsdf"' in words
    assert 'toggle("Remove grid stripes", "fused.plus.edge_cut", False, show_if="plus"' in words


def test_plus_reads_depth_between_pixels_only_with_the_switch_on():
    """Plus snapped each grid point to the nearest depth pixel; on a tilted face that is a step, and the steps line up
    into stripes (perfect plate: ripple 0.056 -> 0.005 mm with the switch on). Off, a build is the same as before."""
    import inspect, fuse
    src = inspect.getsource(fuse._plus_integrate)
    assert 'between = str(getattr(a, "edge_cut", "")).lower() in ("true", "on", "1")' in src
    assert src.index("if between:") < src.index("sdf = dd - z") and "dd = flat[lin]" in src
