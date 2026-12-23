"""The FPGA pins workspace: its readers and checks (web/fpga-pins.js), the pin tables, the page for openhdl_designer, the files."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import server
from src.project_model import build_project_document

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run(script, *args):
    code = "const F = require(process.argv[1]); const C = require(process.argv[2]); const args = process.argv.slice(3); console.log(JSON.stringify((() => {" + script + "})()));"
    done = subprocess.run([NODE, "-e", code, str(WEB / "fpga-pins.js"), str(WEB / "fpga-constraints.js"), *args], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def table(family):
    return json.loads((WEB / "fpga-parts" / f"{family}.json").read_text(encoding="utf-8"))["parts"]


def test_the_pin_tables_of_the_devices():
    index = json.loads((WEB / "fpga-parts" / "index.json").read_text(encoding="utf-8"))
    assert {f["family"] for f in index} == {"iCE40", "ECP5", "MachXO", "MachXO2", "MachXO3", "MachXO3D", "Spartan-6", "Artix-7", "Spartan-7"}
    for family in index:
        parts = json.loads((WEB / "fpga-parts" / family["file"]).read_text(encoding="utf-8"))["parts"]
        assert {part: list(packages) for part, packages in parts.items()} == family["parts"]
        for packages in parts.values():
            for pins in packages.values():
                names = [pin.split("|")[0] for pin in pins.split(" ")]
                assert names and len(names) == len(set(names)) and all(re.fullmatch(r"[A-Z]*\d+", name) for name in names)
    assert {"C1", "M1", "N1"} <= {pin.split("|")[0] for pin in table("machxo3")["LCMXO3-2100"]["CSFBGA256"].split(" ")}   # with a space behind them in Trellis
    spartan6 = table("spartan-6")["xc6slx9"]["TQG144"].split(" ")
    assert len(spartan6) == 102 and spartan6[0] == "P1|3|IOB_W62_0"
    artix = table("artix-7")["xc7a100t"]["FGG484"].split(" ")
    assert len(artix) == 285 and "R4|34|IO_L13P_T2_MRCC_34|clock" in artix
    spartan7 = table("spartan-7")["xc7s50"]
    assert len(spartan7["CSGA324"].split(" ")) == 210 and "FGG484" not in spartan7


@needs_node
def test_signals_from_text_verilog_and_vhdl():
    got = run("""const names = (l) => l.map((s) => s.name + ' ' + s.direction);
      return { typed: names(F.typedSignals('clk\\nled[1:0] output, sda inout\\nx[5] out\\n not a signal!')),
        verilog: F.sourceSignals('module a(input x); endmodule\\nmodule top #(parameter W = 8)(input wire clk, rst, // both in\\n output reg [1:0] led, inout sda); endmodule'),
        old: F.sourceSignals('module top(clk, q);\\n input clk;\\n output [1:0] q;\\nendmodule'),
        vhdl: F.sourceSignals('entity t is port (clk, rst : in std_logic; -- both in\\n led : out std_logic_vector(1 downto 0)); end t;') };""")
    assert got["typed"] == ["clk input", "led[0] output", "led[1] output", "sda inout", "x[5] output"]
    flat = {k: (got[k]["top"], [f'{s["name"]} {s["direction"]}' for s in got[k]["signals"]]) for k in ("verilog", "old", "vhdl")}
    assert flat["verilog"] == ("top", ["clk input", "rst input", "led[0] output", "led[1] output", "sda inout"])
    assert flat["old"] == ("top", ["clk input", "q[0] output", "q[1] output"])
    assert flat["vhdl"] == ("t", ["clk input", "rst input", "led[0] output", "led[1] output"])


@needs_node
def test_what_is_wrong_is_told():
    got = run("""const pins = F.unpack('A1|0|IO_A A2|0|IO_B A3|1|CLK|clock');
      const doc = (pins_, clocks = []) => ({ ...F.blank(), signals: ['a', 'b', 'c'].map((name) => ({ name, direction: 'input' })), pins: pins_, clocks });
      const texts = (d) => F.check(d, pins).map((p) => p.level + ' ' + p.text);
      return { good: texts(doc([{ port: 'a', location: 'A1', ioStandard: 'LVCMOS33' }, { port: 'b', location: 'a2', ioStandard: '3.3-V LVTTL' }, { port: 'c', location: 'A3', ioStandard: 'LVCMOS18' }], [{ name: 'c', port: 'c', periodNs: 10 }])),
        twice: texts(doc([{ port: 'a', location: 'A1' }, { port: 'b', location: 'a1' }])), none: texts(doc([{ port: 'a', location: 'Z9' }, { port: 'zz', location: 'A2' }])),
        bank: texts(doc([{ port: 'a', location: 'A1', ioStandard: 'LVCMOS33' }, { port: 'b', location: 'A2', ioStandard: 'LVCMOS18' }])),
        clock: texts(doc([{ port: 'a', location: 'A1' }], [{ name: 'k', port: 'a', periodNs: 10 }, { name: 'n', port: 'b', periodNs: 0 }])) };""")
    assert got["good"] == []
    assert got["twice"] == ["error a and b are both on a1"]
    assert "Z9 (a) is no user pin" in got["none"][0] and got["none"][1].startswith("warning zz is no signal")
    assert len(got["bank"]) == 1 and "Bank 0" in got["bank"][0] and "1.8 V" in got["bank"][0]
    assert "no clock pin" in got["clock"][0] and "no period" in got["clock"][1]


@needs_node
def test_every_file_format_gives_back_what_was_written():
    got = run("""const doc = { ...F.blank(), name: 'x', top: 't', device: { family: 'any', part: 'p', package: 'q' }, signals: [], pins: [{ port: 'clk', location: 'A1' }, { port: 'led[0]', location: 'B2', ioStandard: 'LVCMOS33', pull: 'up', drive: '8', slew: 'fast' }], clocks: [{ name: 'clk', port: 'clk', periodNs: 20 }] };
      return Object.fromEntries(Object.keys(C.constraintFormats).map((f) => { const back = F.merge(F.blank(), F.text(doc, f), f); return [f, { pins: back.pins, signals: back.signals.map((s) => s.name), clocks: back.clocks.map((k) => [k.port, k.periodNs]) }]; }));""")
    full = {"port": "led[0]", "location": "B2", "ioStandard": "LVCMOS33", "pull": "up", "drive": "8", "slew": "fast"}
    for kind in ("qsf", "xdc", "lpf", "ucf", "pdc"):
        assert got[kind]["pins"] == [{"port": "clk", "location": "A1"}, full], kind
    assert got["cst"]["pins"][1] == {k: v for k, v in full.items() if k != "slew"}
    assert got["pcf"]["pins"][1] == {"port": "led[0]", "location": "B2", "pull": "up"}
    assert all(got[kind]["clocks"] == [["clk", 20]] for kind in ("sdc", "xdc", "pcf", "lpf", "ucf", "pdc"))
    assert got["xdc"]["signals"] == ["clk", "led[0]"]


PROJECT = {"schemaVersion": 2, "name": "demo", "top": "t", "revision": 3, "other": {"kept": "ä"},
           "modules": [{"id": "t", "name": "blinky", "language": "verilog", "ports": [{"name": "clk", "direction": "input"}, {"name": "led", "direction": "output", "width": "2"}]}],
           "constraints": {"device": {"family": "iCE40", "part": "hx1k", "package": "tq144"}, "pins": [{"port": "clk", "location": "21"}], "clocks": []}}


def test_a_project_of_openhdl_designer_is_read_and_written(tmp_path):
    client, file = server.app.test_client(), tmp_path / "project.ohdl.json"
    file.write_text(json.dumps(PROJECT), encoding="utf-8")
    got = client.post("/api/fpga/design/read", json={"path": str(file)}).get_json()
    if NODE:
        doc = run("return F.fromProject(JSON.parse(args[0]));", got["text"])
        assert [s["name"] for s in doc["signals"]] == ["clk", "led[0]", "led[1]"] and doc["top"] == "blinky" and doc["pins"] == PROJECT["constraints"]["pins"]
    new = {"device": PROJECT["constraints"]["device"], "pins": [{"port": "clk", "location": "20"}], "clocks": []}
    done = client.post("/api/fpga/design/write", json={"path": str(file), "stamp": got["stamp"], "constraints": new})
    assert done.status_code == 200
    assert json.loads(file.read_text(encoding="utf-8")) == {**PROJECT, "constraints": new, "revision": 4}
    late = client.post("/api/fpga/design/write", json={"path": str(file), "stamp": got["stamp"], "constraints": {}})
    assert late.status_code == 409 and late.get_json()["changed"]
    for path in (str(tmp_path / "secret.txt"), "project.ohdl.json"):
        assert client.post("/api/fpga/design/read", json={"path": path}).status_code == 400
        assert client.post("/api/fpga/design/write", json={"path": path, "stamp": "", "constraints": {}}).status_code == 400
    assert client.post("/api/fpga/design/read", json={"path": str(tmp_path / "none.xdc")}).status_code == 404


def test_both_pages_use_the_one_component():
    index, page = (WEB / "index.html").read_text(encoding="utf-8"), (WEB / "fpga-pins.html").read_text(encoding="utf-8")
    for html in (index, page):
        assert 'src="fpga-constraints.js' in html and 'src="fpga-pins.js' in html and 'href="fpga-pins.css' in html
    assert 'data-app-tab="fpga-pins"' in index and 'data-app-content="fpga-pins"' in index and '<option value="fpga-pins">' in index
    assert build_project_document({"fpga_pins": {"pins": [1]}, "builder": {"kicad": {}}})["fpga_pins"] == {"pins": [1]}


def test_the_constraint_code_is_openhdl_designer_s():
    source = ROOT.parent / "openhdl-designer" / "packages" / "hdl" / "src" / "constraints.ts"
    if not source.is_file():
        pytest.skip("openhdl-designer is not beside this program")
    from hashlib import sha256
    assert sha256(source.read_bytes()).hexdigest() in (WEB / "fpga-constraints.js").read_text(encoding="utf-8"), "run tools/fpga_constraints.sh"
