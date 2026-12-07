# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build code edited without changing the output keeps its old fingerprint, so an update does not mark projects 'to rebuild'."""
import glob, hashlib, os
from scanner.stages.code_same import SAME

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _now():
    files = [os.path.join(ROOT, "fuse.py")] + glob.glob(os.path.join(ROOT, "*.py")) + glob.glob(os.path.join(ROOT, "scanner", "**", "*.py"), recursive=True)
    return {hashlib.blake2b(open(f, "rb").read(), digest_size=16).hexdigest(): os.path.relpath(f, ROOT) for f in files}


def test_every_entry_is_a_file_as_it_is_now():
    """An entry that matches no file is dead: that file was edited again and existing projects will be marked 'to rebuild'.
    If the edit changes what a build makes, delete the entry. If it does not (build one scan with the last release and with
    this code: same model.ply), write the file's new fingerprint as the key and keep the release's fingerprint as the value."""
    now = _now(); dead = [k for k in SAME if k not in now]
    assert not dead, "scanner/stages/code_same.py: no build file has these fingerprints any more: %s" % dead


def test_a_listed_file_reports_the_old_fingerprint(tmp_path):
    from scanner.stages.engine import Engine
    e = Engine.__new__(Engine); e._fcode = {}
    now = _now(); key = next(k for k in SAME if now[k] == "fuse.py")
    assert e._file_code(os.path.join(ROOT, "fuse.py")) == SAME[key]            # stands for the 2.0.7 contents
    other = tmp_path / "x.py"; other.write_text("x = 1\n")
    assert e._file_code(str(other)) == hashlib.blake2b(b"x = 1\n", digest_size=16).hexdigest()      # anything else: its own
    assert e._file_code(str(tmp_path / "gone.py")) == "-"
