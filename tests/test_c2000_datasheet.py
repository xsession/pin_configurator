"""TI C2000 signal tables (pdf_parser._c2000_parse_tables) on made-up rows shaped like pdfplumber's output."""

from src.pdf_parser import _c2000_parse_tables, _c2000_function

HEADER = [["", "PIN NO.", None, "", ""], ["PIN NAME", "PZ\nPZP", "PN\nPFP", "I/O/Z(1)", "DESCRIPTION"]]


def _table():
    rows = [
        ["GPIO AND PERIPHERAL SIGNALS (2)", None, None, None, None],
        ["GPIO0\nEPWM1A\nReserved\nReserved", "87", "69", "I/O/Z\nO\n–\n–", "..."],
        ["GPIO28\nSCIRXDA\nSDAA\nTZ2", "50", "40", "I/O/Z\nI\nI/OD\nI", "..."],
        ["GPIO34\nCOMP2OUT\nReserved\nCOMP3OUT", "68", "–", "I/O/Z\nO\n–\nO", "..."],
        ["ADCINA6\nCOMP3A\nAIO6", "17", "14", "I\nI\nI/O", "..."],
        ["XCLKOUT", "See GPIO18", None, "O/Z", "..."],
        ["V\nDD", "3", "2", "", "..."],
        [None, "14", "12", None, None],
        ["XRS", "11", "9", "I/OD", "..."],
    ]
    # enough plain pins that each package counts as a pin table
    rows += [[f"GPIO{n}\nReserved\nReserved\nReserved", str(n), str(n), "I/O/Z", "..."] for n in range(40, 60)]
    return HEADER + rows


def test_packages_and_mux_order():
    packages, mux = _c2000_parse_tables([_table()])
    by_name = {p.name: p for p in packages}
    assert set(by_name) == {"LQFP-87", "LQFP-69"}            # named after the highest pin number seen
    pz = by_name["LQFP-87"]
    numbers = {p.name: [q.number for q in pz.pins if q.name == p.name] for p in pz.pins}
    assert numbers["GPIO0"] == [87] and numbers["VDD"] == [3, 14] and numbers["XRS"] == [11]
    assert "XCLKOUT" not in numbers                           # "See GPIO18": no pin of its own
    assert "GPIO34" not in {p.name for p in by_name["LQFP-69"].pins}   # "–": not in this package
    assert [(e.function_id, e.function_name, e.peripheral, e.signal) for e in mux["GPIO28"]] == [
        (0, "GPIO28", "gpioa", "28"), (1, "SCIRXDA", "scia", "rx"), (2, "SDAA", "i2ca", "sda"), (3, "TZ2", "epwm", "tz2")]
    assert [e.function_id for e in mux["GPIO34"]] == [0, 1, 3]          # Reserved keeps its mux position
    assert mux["GPIO34"][0].peripheral == "gpiob"
    assert [e.direction for e in mux["ADCINA6/COMP3A/AIO6"]] == ["analog", "analog", "io"]
    kinds = {p.name: p.kind for p in pz.pins}
    assert kinds["VDD"] == "power" and kinds["GPIO0"] == "io"


def test_mux_position_column():
    table = [["PIN NAME", "MUX POSITION", "100\nPZP", "PIN TYPE", "DESCRIPTION"]]
    table += [[f"GPIO{n}\nEPWM{n}A\nSPISIMOB\nOUTPUTXBAR{n}", "0, 4, 8, 12\n1\n3\n5", str(n + 1), "I/O\nO\nI/O\nO", ""] for n in range(20)]
    table = [[r[0], r[1].replace("0, 4, 8, 12", "0"), *r[2:]] for r in table]
    _, mux = _c2000_parse_tables([table])
    assert [e.function_id for e in mux["GPIO3"]] == [0, 1, 3, 5]


def test_function_names():
    assert _c2000_function("SPISOMIA", "I/O") == ("spia", "somi", "io")
    assert _c2000_function("EQEP1A", "I") == ("eqep1", "a", "io")
    assert _c2000_function("MDXA", "O") == ("mcbspa", "mdx", "io")
    assert _c2000_function("SOMETHING", "O") == ("something", "", "out")
