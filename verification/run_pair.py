"""Run clean or isolated negative controls. Only exact behavioral failures count."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

BUILD = Path("build/phase25")
TOP = "pe512_pair_fixture"
PAIR = "rtl/pe512_pair.sv"
FIXTURE = "verification/pe512_pair_fixture.sv"
RTL = [
    "rtl/pe512_" + s + ".sv"
    for s in ("decode", "execute_comb", "lane", "fifo", "fetch_bank", "pair")
]
SOURCES = RTL + ["verification/pe512_fetch_memory.sv", FIXTURE]
DIGEST = "3da35f2e3c354496d0a7146a6445457d93b914139a16fefd3263eedd0e033292"
MUX = "next_pc[returning_odd]"
BANK_HALT = ".halt(halt),\n        .successor_pc"
MUTATIONS = {
    "sticky-freeze": (
        PAIR,
        BANK_HALT,
        ".halt(halt), .freeze(fault[1]),\n        .successor_pc",
        "case0 E8 slot_valid expected=1 observed=0",
    ),
    "late-jump": (
        PAIR,
        MUX,
        "(commit[0] && opcode == 1 ? pc[6:0] : next_pc[returning_odd])",
        "case0 E8 successor expected=0 observed=2",
    ),
    "wrong-tag": (
        PAIR,
        "wire returning_odd = slot_lane[0];",
        "wire returning_odd = mem_addr[7];",
        "case0 E2 successor expected=1 observed=0",
    ),
    "stale": (
        PAIR,
        MUX,
        "pc[7*returning_odd +: 7]",
        "case0 E2 successor expected=1 observed=0",
    ),
    "block-stall": (
        PAIR,
        BANK_HALT,
        ".halt(halt), .freeze(|blocked),\n        .successor_pc",
        "case0 E4 slot_valid expected=1 observed=0",
    ),
    "early-sample": (
        FIXTURE,
        "{17'd0, s2}",
        "{17'd0, s1}",
        "case2 E7 commit expected=0 observed=2",
    ),
    "reset-neighbor": (
        PAIR,
        ".rst_n(rst_n), .ena(ena), .run(run),\n            .run_enable",
        ".rst_n(rst_n && (ID[0] || !fault[1])), .ena(ena), .run(run),\n            .run_enable",
        "case0 E8 slot expected=1 observed=0",
    ),
    "borrow-space": (
        PAIR,
        ".rx_room(!rx_full)",
        ".rx_room(!rx_full || poll[i])",
        "collision0 E24 commit expected=0 observed=1",
    ),
}


def fresh(path):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def generate():
    path = BUILD / "expected.csv"
    with TemporaryDirectory(dir=BUILD) as tmp:
        stage = Path(tmp) / "expected.csv"
        result = subprocess.run(
            [sys.executable, "verification/vectors/pair_cases.py"],
            capture_output=True,
            check=True,
            timeout=30,
        )
        data = result.stdout
        assert (
            len(data.splitlines()) == 343 and hashlib.sha256(data).hexdigest() == DIGEST
        )
        stage.write_bytes(data)
        stage.replace(path)
        print(result.stderr.decode().strip())


def simulate(bank, path, sources, negative=None):
    env = dict(
        os.environ,
        PAIR_OUT=str(path),
        PAIR_BANK=str(bank),
        COMPILE_ARGS=f"-P{TOP}.BANK_ID={bank}",
        COCOTB_RANDOM_SEED="512",
    )
    args = [
        "make",
        "verify",
        "TOP=" + TOP,
        "SOURCES=" + " ".join(sources),
        "OUT=" + str(path),
        "TEST_MODULE=verification.check_pair",
    ]
    log = path / "simulation.log"
    with log.open("w") as f:
        result = subprocess.run(
            args, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=180, check=False
        )
    print(f"bank={bank} exit={result.returncode} see {log}", flush=True)
    (test,) = ElementTree.parse(path / "results.xml").iter("testcase")
    assert (test.get("classname"), test.get("name")) == (
        "verification.check_pair",
        "pair",
    )
    assert (path / "cocotb" / (TOP + ".fst")).stat().st_size > 0
    if negative:
        (failure,) = test
        assert result.returncode == 2 and failure.tag == "failure"
        assert failure.get("error_type") == "AssertionError"
        assert failure.get("error_msg") == negative, failure.attrib
        info = json.loads((path / "first.json").read_text())
        assert info["bank"] == bank and info["message"] == negative
        return info
    assert result.returncode == 0 and len(test) == 0
    assert (
        f"PASS pair bank={bank} masks=4 isolation=1536 stress=10240 seed=512"
        in log.read_text()
    )
    assert len((path / "diagnostic.csv").read_text().splitlines()) == 13
    coverage = json.loads((path / "coverage.json").read_text())
    assert len(coverage) == 2 and all(c["edges"] == 10240 for c in coverage)
    return coverage


def frozen_scheduler(tmp, sources):
    # A local stall holds the entire scheduler, including the outstanding
    # tag. Suppress its outputs while frozen. Leave global clear dominant.
    bank = "rtl/pe512_fetch_bank.sv"
    copy = Path(tmp) / Path(bank).name
    text = Path(bank).read_text()
    for old, new in (
        ("input  logic        clk,", "input logic freeze, clk,"),
        ("!clear && running;", "!clear && running && !freeze;"),
        ("!clear && fetch_pending;", "!clear && fetch_pending && !freeze;"),
        ("fetch_pending <= fetch;", "if (clear || !freeze) fetch_pending <= fetch;"),
        ("else if (running) begin", "else if (running && !freeze) begin"),
    ):
        assert text.count(old) == 1
        text = text.replace(old, new)
    copy.write_text(text)
    sources[sources.index(bank)] = str(copy)


def mutations():
    out = BUILD / "mutations"
    fresh(out)
    generate()
    records = []
    for name, (source, old, new, message) in MUTATIONS.items():
        text = Path(source).read_text()
        assert text.count(old) == 1, name
        with TemporaryDirectory(dir=out) as tmp:
            mutant = Path(tmp) / Path(source).name
            mutant.write_text(text.replace(old, new))
            sources = [str(mutant) if s == source else s for s in SOURCES]
            if name in ("sticky-freeze", "block-stall"):
                frozen_scheduler(tmp, sources)
            for bank in range(2):
                path = out / f"{name}-{bank}"
                path.mkdir()
                record = simulate(bank, path, sources, message)
                if name in ("sticky-freeze", "late-jump"):
                    prefix = (path / "observed.csv").read_bytes().splitlines()
                    expected = (BUILD / "expected.csv").read_bytes().splitlines()
                    start = 1 + bank * 171
                    assert prefix == expected[:1] + expected[start : start + 7]
                    got = record["observed"]
                    if name == "sticky-freeze":
                        assert got["mem_en"] == got["slot"] == 0
                        assert got["running"] and got["prime"] == 128
                    else:
                        assert (
                            got["commit"] == 1
                            and got["even_pc"] == 0
                            and got["prime"] == 2
                        )
                records.append({"mutation": name, **record})
                print("REJECT", name, message, flush=True)
    assert len(records) == 16
    (out / "results.json").write_text(json.dumps(records, indent=2) + "\n")
    print("PASS 16 functional mutation detections")


def clean():
    out = BUILD / "clean"
    fresh(out)
    observed = BUILD / "observed.csv"
    observed.unlink(missing_ok=True)
    generate()
    rows = []
    coverage = {}
    for bank in range(2):
        path = out / str(bank)
        path.mkdir()
        for top in ("pe512_pair", TOP):
            subprocess.run(
                [
                    os.environ.get("VERILATOR", "verilator-cli"),
                    "--lint-only",
                    "-Wall",
                    "--assert",
                    "--top-module",
                    top,
                    f"-GBANK_ID=1'b{bank}",
                    *SOURCES,
                ],
                check=True,
                timeout=60,
            )
        native = "tb_pe512_pair"
        subprocess.run(
            [
                "iverilog",
                "-g2012",
                "-Wall",
                "-s",
                native,
                f"-P{native}.BANK_ID={bank}",
                "-o",
                path / "native.vvp",
                *SOURCES,
                "verification/tb_pe512_pair.sv",
            ],
            check=True,
            timeout=60,
        )
        with (path / "native.log").open("w") as f:
            subprocess.run(
                ["vvp", "native.vvp"],
                cwd=path,
                stdout=f,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=30,
            )
        assert (
            f"PASS native bank={bank} cancellations=15"
            in (path / "native.log").read_text()
        )
        assert (path / "pair.vcd").stat().st_size > 0
        coverage[bank] = simulate(bank, path, SOURCES)
        part = (path / "observed.csv").read_bytes().splitlines(keepends=True)
        assert len(part) == 172 and (not rows or rows[0] == part[0])
        rows.extend(part[bank:])
    data = b"".join(rows)
    observed.write_bytes(data)
    assert (
        data == (BUILD / "expected.csv").read_bytes()
        and hashlib.sha256(data).hexdigest() == DIGEST
    )
    summary = {
        "observed_sha256": DIGEST,
        "rows": 342,
        "columns": 37,
        "seed": 512,
        "stress": coverage,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("PASS pair both banks 342 rows", DIGEST)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    BUILD.mkdir(parents=True, exist_ok=True)
    {"mutations": mutations, "clean": clean}[sys.argv[1]]()
