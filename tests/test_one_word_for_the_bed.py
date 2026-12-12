# SPDX-License-Identifier: AGPL-3.0-or-later
"""One word for the thing the part sits on: bed (user, 2026-12-07: "we are calling the base a base and not bed";
2026-12-09: "yea bed"). "Base side" in Line-up is something else (the side the others are matched to) and stays."""
import ast, glob, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD = re.compile(r"\b(Remove base|Cut base|Auto remove base|Keep the base|Mark the base|base: |Base found|base cut)\b")


def test_no_screen_text_calls_the_bed_a_base():
    hits = []
    for f in glob.glob(os.path.join(ROOT, "app2", "**", "*.py"), recursive=True):
        tree = ast.parse(open(f).read())
        docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))
                and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        hits += ["%s:%d %s" % (os.path.relpath(f, ROOT), n.lineno, n.value[:60]) for n in ast.walk(tree)
                 if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and OLD.search(n.value)]
    assert not hits, hits


def test_the_words_people_see():
    from app2.qt import build_words as W
    src = open(os.path.join(ROOT, "app2", "qt", "build_words.py")).read()
    assert 'setbase="Remove bed"' in src and '"Keep the bed"' in src and 'label="Base side"' in src
    assert any(r.get("row") == "Cut bed" for r in W.STAGES)
