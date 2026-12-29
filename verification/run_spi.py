"""Isolated builds and required first-mismatch signatures."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from verification.spi_replay import reference
from verification.spi_traffic import (
    collisions,
    directed,
    host_controls,
    random_traffic,
    service,
)

ROOT = Path("build/phase27")
RTL = sorted(Path("rtl").glob("*.sv"))
FIXTURE = [
    "verification/pe512_fetch_memory.sv",
    "verification/pe512_spi_fixture.sv",
    "verification/tb_pe512_spi.sv",
]
HASHES = {
    "edges": "793b64329e231e0512541faa03d08143dc0ea3d05a894369365aff0b027b19f2",
    "frames": "506703b0325a36dabb9743b252ee076716d6648f7be863a5a84899a7efb3c5a2",
}


def fresh(path):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def model(directory="model"):
    dest = ROOT / directory
    fresh(dest)
    subprocess.run(
        [sys.executable, "verification/vectors/spi_cases.py", dest],
        check=True,
        timeout=60,
    )
    for name, digest in HASHES.items():
        assert (
            hashlib.sha256((dest / (name + ".csv")).read_bytes()).hexdigest() == digest
        )
    return dest


def compile_dut(path, files):
    subprocess.run(
        [
            "iverilog",
            "-g2012",
            "-Wall",
            "-s",
            "tb_pe512_spi",
            "-o",
            path / "dut.vvp",
            *files,
            *FIXTURE,
        ],
        check=True,
        timeout=30,
    )


SPI = "mgmt_spi"
MUTATIONS = {
    "early": (
        SPI,
        "cs = stage2[2]",
        "cs = stage1[2]",
        2,
        "11 active expected=0 observed=1",
    ),
    "late": (
        SPI,
        "wire cs = stage2[2];",
        "logic late; always_ff @(posedge clk) late <= stage2[2]; wire cs = stage2[2] && late;",
        6,
        "502 request expected=3569925871 observed=-2",
    ),
    "wrap": (
        SPI,
        "if (count < 6'd33)",
        "if (1'b1)",
        4,
        "1554 count expected=33 observed=34",
    ),
    "bad-field": (
        "xfer",
        "wire bad = (|word[17:16])",
        "wire bad = 1'b0",
        4,
        "4724 reply expected=973078528 observed=177733632",
    ),
    "bit31": (
        SPI,
        "miso <= reply[31]",
        "miso <= reply[30]",
        4,
        "11 miso expected=1 observed=0",
    ),
    "bank": (
        "xfer",
        "rx_lane = word[19:18]",
        "rx_lane = {word[21],word[18]}",
        6,
        "502 reply expected=71836161 observed=67633152",
    ),
    "pre-credit": (
        "managed_core",
        ".tx_credit(tx_credit)",
        ".tx_credit(3'd4 - tx_count[3*tx_lane +: 3])",
        2,
        "501 reply expected=9961472 observed=10485760",
    ),
    "coupled": (
        "xfer",
        "offered[tx_lane],",
        "offered[tx_lane] && polled[rx_lane],",
        2,
        "501 reply expected=9961472 observed=1572864",
    ),
    "stale": (
        SPI,
        "reply <= response;",
        "reply <= reply;",
        2,
        "501 reply expected=9961472 observed=0",
    ),
    "ready": (
        SPI,
        "ready <= cs && !waiting;",
        "ready <= cs;",
        5,
        "1917 ready expected=0 observed=1",
    ),
}


def mutations(dest):
    parent = ROOT / "mutations"
    fresh(parent)
    signatures = {}
    for name, (module, before, after, case, signature) in MUTATIONS.items():
        p = parent / name
        p.mkdir()
        original = Path(f"rtl/pe512_{module}.sv")
        contents = original.read_text()
        assert contents.count(before) == 1
        mutant = p / original.name
        mutant.write_text(contents.replace(before, after))
        compile_dut(p, [mutant if f == original else f for f in RTL])
        try:
            reference(p, dest, [case])
        except AssertionError as ex:
            message = json.loads((p / "first.json").read_text())["message"]
            print("REJECT", name, message, flush=True)
            assert message == str(ex) == f"case{case} E{signature}"
            signatures[name] = message
        else:
            raise AssertionError(f"{name} survived")
    p = parent / "clean"
    p.mkdir()
    compile_dut(p, RTL)
    reference(p, dest, sorted({m[3] for m in MUTATIONS.values()}))
    (parent / "summary.json").write_text(json.dumps(signatures, indent=2) + "\n")
    print("PASS ten independent mutations and clean controls")


def integration():
    path = ROOT / "integration"
    fresh(path)
    dest = model()
    compile_dut(path, RTL)
    reference(path, dest)
    for name in HASHES:
        assert (path / (name + ".csv")).read_bytes() == (
            dest / (name + ".csv")
        ).read_bytes()
    results = {
        "host": host_controls(),
        "dual": directed(path),
        "boundaries": collisions(path),
        "random": random_traffic(path),
    }
    results["services"] = {}
    for label, gap, nops in (
        ("540", 540, ()),
        ("570", 570, ()),
        ("vary", "vary", ()),
        ("570-nop", 570, range(0, 100, 24)),
        ("571", 571, ()),
    ):
        results["services"][label] = service(path, gap, nops)
        (path / "summary.json").write_text(json.dumps(results, indent=2) + "\n")
    print("PASS raw-pin integration and service")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    {
        "mutations": lambda: mutations(model("mutation-model")),
        "integration": integration,
    }[sys.argv[1]]()
