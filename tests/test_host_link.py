# SPDX-License-Identifier: Apache-2.0
"""The page inside another program (web/host-link.js) and what it needs from main.js."""

from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
RUNTIME = WEB.parent / "vscode-extension" / "runtime" / "web"


def test_the_link_is_loaded_after_the_page_and_in_both_copies():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert html.index("main.js?") < html.index("ask-sure.js?") < html.index("host-link.js?")
    for name in ("host-link.js", "main.js", "index.html"):
        assert (WEB / name).read_bytes() == (RUNTIME / name).read_bytes(), name


def test_unsaved_work_is_asked_for_and_messages_come_from_the_host_only():
    link = (WEB / "host-link.js").read_text(encoding="utf-8")
    assert "event.source === window.parent" in link
    assert link.index("askSure(") < link.index("await loadProjectFile(project)")


def test_a_project_loads_the_package_it_names():
    """mspm0g3507 (48 pins) has the board name lp_mspm0g3507, which is the id of the 64-pin package."""
    main = (WEB / "main.js").read_text(encoding="utf-8")
    assert "(boardSelect.value || boardData.board) !== boardId" in main
    assert '$("#projectFilePath").value = filePath' in main
