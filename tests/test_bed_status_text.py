# SPDX-License-Identifier: AGPL-3.0-or-later
"""The bed part of the status line never says "Auto" for a side on which no bed is placed. With a learned bed that the
first frames did not find, it says the bed is being looked for until Auto has found a bed of its own in the side's
frames. The other texts are as they were."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scanner'))
import numpy as np


def adapter(**kw):
    from app2.scan.bed_adapter import ScannerBed
    a = ScannerBed.__new__(ScannerBed); a.plane = None; a.freehand = False
    for k, v in kw.items(): setattr(a, k, v)
    return a


def side(idx=0, found=False, state='looking', learned=True, plane=None, table=True):
    """A side `idx` frames into its pass. plane: what Auto has found in its frames so far (None: nothing yet)."""
    sb = NS(bed=object() if learned else None, found=found, dots_matched=14, state=state, look_from=lambda ps: 0)
    sd = NS(bed=NS(sb=sb), idx=idx, ps=0)
    if table: sd.table = NS(cached_plane=lambda: plane)
    return sd


PLANE = (np.array([0.0, 0.0, 1.0]), -310.0)


def test_looking_for_it_while_no_bed_is_placed():
    import bed as bedlib
    a = adapter(); late = bedlib.POOL_TO + 50
    assert a.base_text(side(idx=5), True) == 'bed: looking for it'                 # the first frames, as before
    assert a.base_text(side(idx=late), True) == 'bed: looking for it'              # later, with nothing placed: not "Auto"
    assert a.base_text(side(idx=0), False) == 'bed: looking for it'                # before Start and while paused too
    assert a.base_text(side(idx=late, table=False), True) == 'bed: looking for it'
    for sd, recording in ((side(idx=5), True), (side(idx=late), True), (side(idx=0), False)):
        assert 'Auto' not in a.base_text(sd, recording)


def test_auto_once_auto_has_placed_a_bed():
    import bed as bedlib
    a = adapter(); late = bedlib.POOL_TO + 50
    assert a.base_text(side(idx=late, plane=PLANE), True) == 'bed: Auto'
    assert a.base_text(side(idx=late, plane=PLANE), False) == 'bed: Auto'
    assert a.base_text(side(idx=5, plane=PLANE), True) == 'bed: looking for it'    # a new pass looks for the learned bed first


def test_the_other_texts_are_as_they_were():
    a = adapter()
    assert a.base_text(side(idx=200, found=True), True) == 'bed: found (14 dots)'
    assert a.base_text(side(idx=200, state='vetoed (plane)'), True) == 'bed: Auto (bed disagreed)'
    assert a.base_text(side(idx=200, learned=False), True) == 'bed: Auto (no bed learned)'
    assert adapter(plane=object()).base_text(side(idx=200, learned=False), True) == 'bed: Auto (flat bed, no dots)'
    assert adapter(freehand=True).base_text(NS(bed=None), True) == 'bed: none (freehand)'
    assert adapter().base_text(NS(bed=None), True) == 'bed: Auto (no bed learned)'


def test_the_side_card_says_looking_for_it_under_the_same_condition():
    import bed as bedlib
    a = adapter(); late = bedlib.POOL_TO + 50
    assert a.card_base(side(idx=late)) == 'looking' and a.card_base(side(idx=0)) == 'looking'      # no bed placed yet: not "Auto"
    assert a.card_base(side(idx=late, table=False)) == 'looking'
    assert a.card_base(side(idx=late, plane=PLANE)) == 'auto'                      # Auto has placed one of its own
    assert a.card_base(side(idx=late, found=True)) == 'bed'
    assert a.card_base(side(idx=late, state='vetoed (plane)')) == 'auto'           # the other texts stay Auto on the card
    assert a.card_base(side(idx=late, learned=False)) == 'auto'
    assert adapter(plane=object()).card_base(side(idx=late, learned=False)) == 'auto'
    assert adapter(freehand=True).card_base(NS(bed=None)) == 'auto'
    from app2.scan.bedhook import NullBed
    assert NullBed.card_base(None, side()) == 'auto'


def test_the_side_card_shows_the_words():
    import os
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen'); os.environ.setdefault('XMODIFIERS', '@im=none')
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.widgets import SideCard
    c = SideCard()
    try:
        for base, want in (('looking', 'bed: looking for it'), ('auto', 'bed: Auto'), ('bed', 'bed: from its dots')):
            c.set_info(dict(no=1, name='side', frames=12, lost=0, picked=True, base=base), None)
            assert c.base.text() == want
    finally: c.close()
