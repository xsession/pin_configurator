"""KiCad schematics in the board builder: web/kicad.js reads and edits them, both servers only carry the text."""

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

import server

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "tests" / "kicad"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


@pytest.fixture
def project(tmp_path):
    for file in SAMPLE.glob("*.kicad_sch"):
        shutil.copy(file, tmp_path)
    return tmp_path / "sample.kicad_sch"


def run(root, script):
    """The script sees K, files (path: text), root and links(files) = {ref: {pin name: [chip pins]}}; it returns JSON."""
    code = """const K = require(process.argv[1]), fs = require('fs'), path = require('path'), root = process.argv[2], files = {};
      (function load(p) { files[p] = fs.readFileSync(p, 'utf8'); K.children(files[p], p).filter((c) => !(c in files)).forEach(load); })(root);
      const links = (f) => { const d = K.read(f, root); return Object.fromEntries(K.links(d, 'U1').map((l) => [l.part.ref, Object.fromEntries(l.pins.filter((p) => p.at.length).map((p) => [p.pin.name, p.at]))])); };
      const write = (wish) => { const made = K.write(files, root, { chip: 'U1', ...wish }); return { ...made, files: Object.keys(made.files).map((f) => path.basename(f)), links: links({ ...files, ...made.files }), texts: made.files }; };
      const failed = (f) => { try { f(); return ''; } catch (e) { return e.message; } };
      console.log(JSON.stringify((() => {""" + script + "})()));"
    done = subprocess.run([NODE, "-e", code, str(ROOT / "web" / "kicad.js"), str(root)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_the_parts_at_the_pins_of_the_chip_over_sheets_and_resistors(project):
    got = run(project, "const d = K.read(files, root); return { chips: K.chips(d).map((c) => c.ref), links: links(files), supply: d.parts.get('U1').pins.filter((p) => p.net.supply).map((p) => p.name) };")
    assert got["chips"][0] == "U1"
    assert got["links"] == {"D1": {"A": ["15"]}, "U2": {"SDI": ["43"], "SCK": ["42"], "INT": ["10"]}}   # the LED through its resistor
    assert sorted(got["supply"]) == ["VBAT", "VDD", "VSS"]


@needs_node
def test_a_wire_moves_and_everything_else_stays_as_it_was(project):
    got = run(project, "return write({ set: [{ ref: 'U2', number: '5', to: '11' }] });")
    assert got["links"] == {"D1": {"A": ["15"]}, "U2": {"SDI": ["43"], "SCK": ["42"], "INT": ["11"]}}
    for path, text in got["texts"].items():
        old, new = Path(path).read_text().splitlines(), text.splitlines()
        assert len(set(old) - set(new)) <= 4                                                              # edited in place, not written anew
    same = run(project, "return write({ set: [{ ref: 'U2', number: '5', to: '10' }] });")
    assert same["files"] == []


@needs_node
def test_two_wires_change_places_and_the_resistor_goes_along(project):
    got = run(project, "return write({ set: [{ ref: 'U2', number: '3', to: '42' }, { ref: 'U2', number: '4', to: '43' }, { ref: 'D1', number: '2', to: '46' }] });")
    assert got["links"] == {"D1": {"A": ["46"]}, "U2": {"SDI": ["42"], "SCK": ["43"], "INT": ["10"]}}


@needs_node
def test_a_new_part_and_a_removed_one(project):
    got = run(project, """return write({ remove: ['D1'], add: [{ key: 'x', name: 'SHT31', value: 'SHT31', prefix: 'U',
        pins: [{ name: 'VCC', supply: 'power' }, { name: 'GND', supply: 'GND' }, { name: 'SDA', to: '43' }, { name: 'SCL', to: '42' }] }] });""")
    ref = got["added"]["x"]
    assert ref == "U3" and "D1" not in got["links"]
    assert got["links"][ref] == {"SDA": ["43"], "SCL": ["42"]} and got["links"]["U2"]["SDI"] == ["43"]


@needs_node
def test_a_supply_pin_is_refused_and_a_shared_one_is_told(project):
    got = run(project, """return { supply: failed(() => write({ set: [{ ref: 'D1', number: '2', to: '9' }] })), broken: failed(() => K.read({ [root]: '(kicad_sch (version 1' }, root)),
        shared: write({ set: [{ ref: 'U2', number: '5', to: '15' }] }) };""")
    assert "supply" in got["supply"] and got["broken"]
    assert got["shared"]["links"]["U2"]["INT"] == ["15"] == got["shared"]["links"]["D1"]["A"]              # as drawn, and said so
    assert "PA5" in got["shared"]["notes"][0] and "D1" in got["shared"]["notes"][0]


class Http:
    """The TypeScript server under the few calls of Flask's test client that are used here."""

    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"

    def post(self, url, json=None):
        request = urllib.request.Request(self.base + url, json_bytes(json), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                return answer.status, __import__("json").loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, __import__("json").loads(error.read())


def json_bytes(value):
    return json.dumps(value).encode()


class Flask:
    def __init__(self):
        self.client = server.app.test_client()

    def post(self, url, json=None):
        answer = self.client.post(url, json=json)
        return answer.status_code, answer.get_json()


@pytest.fixture(scope="module", params=["python", "typescript"])
def api(request):
    if request.param == "python":
        yield Flask()
        return
    main = ROOT / "vscode-extension" / "runtime" / "backend_ts" / "dist" / "server_entry.js"
    found = main.parents[1] / "node_modules" / "express", *(Path(p) / "express" for p in os.environ.get("NODE_PATH", "").split(os.pathsep) if p)
    if not any(p.is_dir() for p in found):
        pytest.skip("express is not installed")
    if NODE is None or not main.is_file() or "/api/kicad/write" not in main.with_name("server.js").read_text(encoding="utf-8"):
        pytest.skip("the TypeScript backend is not built")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    child = subprocess.Popen([NODE, str(main), "--host", "127.0.0.1", "--port", str(port)], cwd=main.parents[1], env=dict(os.environ), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), .2).close(); break
            except OSError:
                time.sleep(.1)
        yield Http(port)
    finally:
        child.terminate(); child.wait(10)


def test_the_files_come_and_go_and_a_copy_is_kept(api, project):
    child, gone, old = str(project.with_name("sample_sensors.kicad_sch")), str(project.with_name("none.kicad_sch")), project.read_text()
    status, got = api.post("/api/kicad/read", json={"paths": [str(project), child, gone]})
    assert status == 200 and got["missing"] == [gone] and got["files"][str(project)]["text"] == old
    stamp = got["files"][str(project)]["stamp"]
    assert api.post("/api/kicad/stamps", json={"paths": [str(project)]})[1]["stamps"][str(project)] == stamp
    status, done = api.post("/api/kicad/write", json={"files": {str(project): {"text": old + "\n", "stamp": stamp}}})
    assert status == 200 and project.read_text() == old + "\n"
    assert (Path(done["backup"]) / project.name).read_text() == old and Path(done["backup"]).parent == project.parent / "embeddyn-backups"
    assert done["stamps"][str(project)] == api.post("/api/kicad/stamps", json={"paths": [str(project)]})[1]["stamps"][str(project)]


def test_nothing_is_written_over_changes_or_an_open_file(api, project):
    child = project.with_name("sample_sensors.kicad_sch"); old = project.read_text()
    files = {p: {"text": f["text"] + "\n", "stamp": f["stamp"]} for p, f in api.post("/api/kicad/read", json={"paths": [str(project), str(child)]})[1]["files"].items()}
    lock = project.with_name(f"~{project.name}.lck"); lock.write_text("{}")
    status, told = api.post("/api/kicad/write", json={"files": files})
    assert status == 409 and told["open"] and project.read_text() == old
    lock.unlink()
    child.write_text(child.read_text() + "\n\n")                                                          # one of the two was changed: neither is written
    status, told = api.post("/api/kicad/write", json={"files": files})
    assert status == 409 and told["changed"] and project.read_text() == old
    for bad in ({str(project.with_suffix(".txt")): {"text": "(kicad_sch", "stamp": ""}}, {"sample.kicad_sch": {"text": "(kicad_sch", "stamp": ""}}):
        assert api.post("/api/kicad/write", json={"files": bad})[0] == 400
    now = api.post("/api/kicad/stamps", json={"paths": [str(project)]})[1]["stamps"][str(project)]
    assert api.post("/api/kicad/write", json={"files": {str(project): {"text": "", "stamp": now}}})[0] == 400
    assert not (project.parent / "embeddyn-backups").exists()
