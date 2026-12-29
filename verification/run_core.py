"""Fresh Icarus simulations for the production core and isolated negative controls."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from run_pair import RTL as PAIR_RTL
from run_pair import fresh

ROOT = Path("build/phase26")
TOP = "pe512_core_fixture"
CORE = "rtl/pe512_core.sv"
INPUTS = "rtl/pe512_inputs.sv"
PINS = "rtl/pe512_pins.sv"
RTL = [*PAIR_RTL, INPUTS, PINS, CORE]
SOURCES = RTL + [
    "verification/pe512_fetch_memory.sv",
    "verification/pe512_core_fixture.sv",
]
DIGEST = "5883d9307b7a6396924805738b5b2d6ceea26eab6acbf3775eb31c5859947213"
STIM = "f7508d7e07ee699d286747e3e8cfc45cad1905206855a717ca7daa43b8a3d1a6"

FAULTS = {
    "lose-bank-b": (
        PINS,
        "wire write_b =",
        "wire write_b = !(|pin_write[1:0]) &&",
        "case4 E2 fixed expected=5 observed=1",
    ),
    "global-stop": (
        PINS,
        "stopped(owners[3*i +: 3], stop_evt)",
        "(|stop_evt) && !(write_a || write_b)",
        "case27 E9 fixed expected=5 observed=0",
    ),
    "early-input": (
        INPUTS,
        "{stage2[12:5], 5'd0, stage2[4:0]}",
        "{stage1[12:5], 5'd0, stage1[4:0]}",
        "case19 E7 isr1 expected=0 observed=1",
    ),
    "od-drives-high": (
        PINS,
        " && !od[J]",
        "",
        "case19 E4 uio_out expected=0 observed=1",
    ),
    "internal-read": (
        CORE,
        ".pad_in(uio_in)",
        ".pad_in(uio_out)",
        "case19 E11 isr1 expected=1 observed=0",
    ),
    "truncate-owner": (
        CORE,
        ".owners(owners), .samples",
        ".owners(owners & {13{3'b011}}), .samples",
        "case7 E3 commit expected=8 observed=0",
    ),
    "wrong-poll": (
        CORE,
        "poll} << rx_lane",
        "poll} << {tx_lane[1],rx_lane[0]}",
        "cross0 E28 rx_count expected=192 observed=256",
    ),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(out):
    vectors = out / "vectors"
    vectors.mkdir()
    stim = vectors / "stim.txt"
    expected = vectors / "expected.csv"
    with expected.open("wb") as f:
        subprocess.run(
            [sys.executable, "verification/vectors/four_cases.py", stim],
            stdout=f,
            check=True,
            timeout=30,
        )
    assert digest(expected) == DIGEST and digest(stim) == STIM
    rows = expected.read_bytes().splitlines()
    assert len(rows) == 1057 and all(len(r.split(b",")) == 44 for r in rows)
    assert len(stim.read_bytes().splitlines()) == 44 * 153
    if out.name == "clean":
        for file in (stim, expected):
            (ROOT / file.name).write_bytes(file.read_bytes())


def simulate(path, sources, failure=None):
    path.mkdir()
    log = path / "simulation.log"
    with log.open("w") as f:
        run = subprocess.run(
            [
                "make",
                "verify",
                "TOP=" + TOP,
                "TEST_MODULE=verification.check_core",
                "SOURCES=" + " ".join(sources),
                "OUT=" + str(path),
            ],
            env=dict(os.environ, CORE_OUT=str(path), COCOTB_RANDOM_SEED="512"),
            timeout=480,
            stdout=f,
            stderr=subprocess.STDOUT,
            check=False,
        )
    print("exit", run.returncode, log, flush=True)
    (test,) = ElementTree.parse(path / "results.xml").iter("testcase")
    assert (test.get("classname"), test.get("name")) == (
        "verification.check_core",
        "core",
    )
    assert (path / "cocotb" / (TOP + ".fst")).stat().st_size > 0
    if failure:
        (err,) = test
        assert (
            run.returncode == 2
            and err.tag == "failure"
            and err.get("error_type") == "AssertionError"
        ), err.attrib
        assert err.get("error_msg") == failure, err.attrib
        record = json.loads((path / "first.json").read_text())
        assert record["message"] == failure
        print("REJECT", failure, flush=True)
        return record
    assert run.returncode == 0 and not len(test) and not (path / "first.json").exists()
    for marker in (
        "PASS 44 cases 1056 rows 44 columns",
        "PASS 4 cross-bank",
        "PASS 18 cancellations",
        "PASS 6 pending host read cancellations",
        "PASS 4 dual jumps",
        "PASS 20 open-drain",
        "PASS isolation",
        "PASS core stress=20480 seeds=512,2601",
    ):
        assert marker in log.read_text(), marker
    observed = path / "observed.csv"
    assert (
        digest(observed) == DIGEST
        and observed.read_bytes() == (ROOT / "expected.csv").read_bytes()
    )
    coverage = json.loads((path / "coverage.json").read_text())
    assert set(coverage) == {"512", "2601"} and all(
        c["edges"] == 10240 for c in coverage.values()
    )
    assert len(json.loads((path / "trace.json").read_text())) == 178
    return {
        "sim_time_ns": test.get("sim_time_ns"),
        "observed_sha256": digest(observed),
        "rows": 1056,
        "columns": 44,
        "stress": coverage,
    }


def mutations(out):
    records = []
    for name, (file, old, new, expected) in FAULTS.items():
        source = Path(file).read_text()
        assert source.count(old) == 1, name
        with TemporaryDirectory(dir=out) as tmp:
            mutant = Path(tmp) / Path(file).name
            mutant.write_text(source.replace(old, new))
            sources = [str(mutant) if s == file else s for s in SOURCES]
            record = simulate(out / name, sources, expected)
            if name == "wrong-poll":
                for key, want, actual in (
                    ("polled", 4, 0),
                    ("rx_next", 192, 256),
                    ("rx_count", 192, 256),
                ):
                    assert (
                        record["expected"][key] == want
                        and record["observed"][key] == actual
                    )
            records.append({"mutation": name, **record})
    assert len(records) == 7
    (out / "results.json").write_text(json.dumps(records, indent=2) + "\n")
    print("PASS seven functional core mutations")


def clean(out):
    for name in ("pe512_inputs", "pe512_pins", "pe512_core", TOP):
        subprocess.run(
            [
                os.getenv("VERILATOR", "verilator-cli"),
                "--lint-only",
                "--assert",
                "-Wall",
                "--top-module",
                name,
                *SOURCES,
            ],
            timeout=60,
            check=True,
        )
    subprocess.run(
        [
            "iverilog",
            "-g2012",
            "-Wall",
            "-s",
            "tb_pe512_core",
            "-o",
            out / "native.vvp",
            *SOURCES,
            "verification/tb_pe512_core.sv",
        ],
        check=True,
        timeout=60,
    )
    with (out / "native.log").open("w") as f:
        subprocess.run(
            ["vvp", "native.vvp"],
            cwd=out,
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=30,
        )
    assert (
        "PASS native dual write, inactive X, timeout and jump"
        in (out / "native.log").read_text()
    )
    assert (out / "core.vcd").stat().st_size > 0
    result = simulate(out / "sim", SOURCES)
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PASS core 1056 rows 44 columns", DIGEST)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    mode = sys.argv[1]
    action = {"clean": clean, "mutations": mutations}[mode]
    directory = ROOT / mode
    fresh(directory)
    generate(directory)
    action(directory)
