"""Dates in the window follow the order of the system's locale; names of folders do not."""
from datetime import datetime

import pytest
from PySide6.QtCore import QLocale

from app2 import dates

T = datetime(2025, 9, 10, 22, 9, 5)
US, PT, SE = "en_US", "pt_PT", "sv_SE"


@pytest.fixture
def system(monkeypatch):
    def use(name): monkeypatch.setattr(QLocale, "system", staticmethod(lambda: QLocale(name)))
    return use


@pytest.mark.parametrize("name,order,day,short,clock", [
    (US, "mdy", "Sep 10, 2025", "Sep 10", "10:09 PM"), (PT, "dmy", "10 Sep 2025", "10 Sep", "22:09"),
    (SE, "ymd", "2025-09-10", "Sep 10", "22:09"), ("C", "mdy", "Sep 10, 2025", "Sep 10", "10:09 PM")])
def test_order_and_clock(system, name, order, day, short, clock):
    system(name)
    assert dates.order() == order and dates.day(T) == day and dates.day(T, year=False) == short and dates.clock(T) == clock


def test_every_place_uses_it(system):
    from app2.qt.device_projects import capture_text, scanned_text
    from app2.qt.history import version_row
    from app2.qt.organize_sides import side_when
    from app2.recipe_pictures import when
    from app2.scan.fmt import project_when
    from app2.scan.ui_model import _when
    def shown():
        return [capture_text("09102025220905.mp4"), scanned_text("Project09102025220905"), version_row({"created": T.timestamp()})[0],
                side_when("09102025220905"), when(T.timestamp()), project_when("/x/ProjectLive09102025220905"),
                _when("2025-09-10T22:09:05", datetime(2025, 12, 1).date()), _when("2025-09-10T22:09:05", datetime(2026, 1, 1).date())]
    system(US)
    assert shown() == ["Sep 10, 2025, 10:09:05 PM", "Sep 10, 2025", "Sep 10 22:09", "Sep 10, 10:09 PM", "Sep 10", "Sep 10, 2025, 22:09",
                       "Sep 10 22:09", "Sep 10, 2025"]
    system(PT)
    assert shown() == ["10 Sep 2025, 22:09:05", "10 Sep 2025", "10 Sep 22:09", "10 Sep, 22:09", "10 Sep", "10 Sep 2025, 22:09",
                       "10 Sep 22:09", "10 Sep 2025"]


def test_card_name_changes_and_the_folder_does_not(system, tmp_path):
    from app2.project_preview import project_rows
    (tmp_path / "ProjectLive09102025220905" / "data").mkdir(parents=True); system(PT)
    row, = project_rows(tmp_path)
    assert row["name"] == "Scan · 10 Sep, 22:09" and row["folder"] == "ProjectLive09102025220905"


def test_new_folder_names_keep_their_pattern(system):
    from app2.scan.fmt import stamp_now
    system(PT); assert datetime.strptime(stamp_now(), "%m%d%Y%H%M%S").year >= 2025


def test_a_broken_saved_date_is_shown_as_it_is(): assert dates.iso_day("soon") == "soon"
