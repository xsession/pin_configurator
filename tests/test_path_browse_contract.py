"""Every field that takes a file or folder path has a Browse button next to it, and every Browse button is wired."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
SCRIPTS = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "web").glob("*.js")))

# A path field: its id ends in Path, or its placeholder looks like a path on Windows or Unix.
PATH_FIELD = re.compile(r'<input\b(?=[^>]*\bid="([^"]+)")[^>]*>', re.S)
PATHLIKE_ID = re.compile(r"(Path|FilePath|Dir|Folder|Root)$")
PATHLIKE_PLACEHOLDER = re.compile(r'placeholder="(/path/|[A-Z]:\\|~/)')


def _path_fields():
    for match in PATH_FIELD.finditer(HTML):
        tag, field = match.group(0), match.group(1)
        if 'type="search"' in tag or 'type="hidden"' in tag or 'type="file"' in tag:
            continue
        if PATHLIKE_ID.search(field) or PATHLIKE_PLACEHOLDER.search(tag):
            yield field, match.end()


def test_the_scan_finds_the_known_path_fields():
    found = {field for field, _ in _path_fields()}
    assert {"projectPath", "projectFilePath", "arduinoProjectPath", "baremetalOutputPath", "fpgaToolPath"} <= found


def test_every_path_field_has_a_browse_button_beside_it():
    missing = []
    for field, end in _path_fields():
        after = HTML[end:end + 400]
        nearby = after[:after.find("</div>") if "</div>" in after else 400]
        if not re.search(r"<button\b[^>]*>\s*Browse", nearby):
            missing.append(field)
    assert not missing, f"path fields without a Browse button: {missing}"


def test_every_browse_button_is_wired_up():
    buttons = re.findall(r'<button\b[^>]*\bid="([^"]+)"[^>]*>\s*Browse', HTML)
    assert buttons
    unwired = [b for b in buttons if not re.search(rf"""['"]#?{re.escape(b)}['"]""", SCRIPTS)]
    assert not unwired, f"Browse buttons no script handles: {unwired}"
