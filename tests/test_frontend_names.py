"""app.js is one script: a second top-level function or variable with the same
name silently replaces the first. That broke the remembered fields once (two
loadSettings) and the game pack editor (two renderGameEditor)."""
import re
from pathlib import Path

APP_JS = (Path(__file__).parent.parent / "static" / "app.js").read_text()


def test_top_level_names_are_unique():
    functions = re.findall(r"^(?:async )?function (\w+)", APP_JS, flags=re.M)
    variables = re.findall(r"^(?:let|const|var) (\w+)", APP_JS, flags=re.M)
    names = functions + variables
    assert sorted({n for n in names if names.count(n) > 1}) == []
