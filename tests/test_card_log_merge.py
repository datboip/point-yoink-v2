# SPDX-License-Identifier: AGPL-3.0-or-later
from app2.qt.build_view import merge_rows


def test_the_same_result_in_a_row_is_one_row_with_a_count():
    rows = merge_rows([("0:08", "warn", "Line-up", "done, with a warning"),
                       ("0:08", "check", "Delete", "done, needs a look\n- a"), ("0:08", "check", "Delete", "done, needs a look\n- b"),
                       ("0:08", "check", "Delete", "done, needs a look\n- a"), ("0:09", "start", "Fusion", "frame 1"),
                       ("0:09", "start", "Fusion", "frame 1")])
    assert rows[0] == ("0:08", "warn", "Line-up", "done, with a warning")
    assert rows[1] == ("0:08", "check", "Delete (3)", "done, needs a look\n- a\n- b")
    assert [r[2] for r in rows[2:]] == ["Fusion", "Fusion"]          # running rows stay apart
