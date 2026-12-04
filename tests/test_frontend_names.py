"""The frontend's scripts share one global scope (static/js/*.js, loaded in the
order of index.html): a second top-level function or variable with the same
name silently replaces the first, or fails to load. That once broke the
remembered fields (two loadSettings) and the game pack editor (two
renderGameEditor)."""
import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "static"
ORDER = re.findall(r'<script src="/static/js/([\w-]+\.js)"></script>', (STATIC / "index.html").read_text())


def test_every_script_is_loaded_once_and_exists():
    files = sorted(p.name for p in (STATIC / "js").glob("*.js"))
    assert sorted(ORDER) == files and len(set(ORDER)) == len(ORDER)
    assert ORDER[-1] == "main.js"                      # starts the app after everything is loaded


def test_top_level_names_are_unique_across_all_scripts():
    names = []
    for name in ORDER:
        text = (STATIC / "js" / name).read_text()
        names += [(n, name) for n in re.findall(r"^(?:async )?function (\w+)", text, flags=re.M)]
        names += [(n, name) for n in re.findall(r"^(?:let|const|var) (\w+)", text, flags=re.M)]
    seen, dups = {}, []
    for n, f in names:
        if n in seen:
            dups.append(f"{n} in {seen[n]} and {f}")
        seen.setdefault(n, f)
    assert dups == []


def test_top_level_code_only_uses_functions_of_this_or_earlier_scripts():
    """A function is known across a whole script, but another script's only once
    that script has loaded: registering a handler from a later file by name
    fails at load ('updateArmyButtons is not defined'). Use () => f() there."""
    defined = {}
    for i, name in enumerate(ORDER):
        for n in re.findall(r"^(?:async )?function (\w+)", (STATIC / "js" / name).read_text(), flags=re.M):
            defined[n] = i
    problems = []
    for i, name in enumerate(ORDER):
        for number, line in enumerate((STATIC / "js" / name).read_text().split("\n"), 1):
            refs = re.findall(r"addEventListener\(\s*\"[\w-]+\",\s*(\w+)\s*\)", line) + \
                re.findall(r"^(\w+)\(", line) + re.findall(r"\.forEach\((\w+)\)", line)
            problems += [f"{name}:{number} {ref} (from {ORDER[defined[ref]]})"
                         for ref in refs if defined.get(ref, -1) > i]
    assert problems == []
