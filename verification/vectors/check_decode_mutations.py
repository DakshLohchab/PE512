"""Require the ordinary pin checker to reject three independently changed copies."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "phase23" / "mutations"
MUTATIONS = [
    (
        "jbit-isr",
        "if (osr[0] == operand[7])",
        "if (isr[0] == operand[7])",
        "jbit pc_next expected=37 observed=0 word=D0A5",
    ),
    (
        "clear-blocked-push",
        "isr_next = isr;",
        "isr_next = push_req ? 16'd0 : isr;",
        "denied-push isr_next expected=16912 observed=0 word=CF00",
    ),
    (
        "shift-before-owner",
        "osr_next = osr;",
        "osr_next = eligible && opcode == 4'h9 ? (operand[5] ? osr << 1 : osr >> 1) : osr;",
        "denied-out osr_next expected=32769 observed=16384 word=9005",
    ),
]


def reject(source, name, anchor, change, first):
    if source.count(anchor) != 1:
        raise ValueError(f"Review {name} mutation anchor")
    log = OUT / f"{name}.log"
    with TemporaryDirectory(dir=OUT) as directory:
        work = Path(directory).relative_to(ROOT)
        copy = work / "pe512_execute_comb.sv"
        (ROOT / copy).write_text(source.replace(anchor, change))
        with log.open("w") as output:
            run = subprocess.run(
                [
                    "make",
                    "verify",
                    "TOP=pe512_decode_fixture",
                    f"SOURCES=rtl/pe512_decode.sv {copy} verification/pe512_decode_fixture.sv",
                    "TEST_MODULE=verification.check_decode",
                    f"OUT={work}",
                ],
                cwd=ROOT,
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
                timeout=120,
            )
        xml = ROOT / work / "results.xml"
        if run.returncode == 0 or not xml.is_file():
            raise AssertionError(f"Expected a functional mismatch. See {log}")
        (test,) = ElementTree.parse(xml).iter("testcase")
        (failure,) = test.findall("failure")
        message = failure.get("error_msg", "")
        if (
            test.get("classname") != "verification.check_decode"
            or test.get("name") != "decode"
            or failure.get("error_type") != "AssertionError"
            or not message.startswith(first + " ")
        ):
            raise AssertionError(
                f"Unexpected divergence for {name}. See {log}\n{message}"
            )
        print(f"PASS: {name} rejected with exit {run.returncode} at {first}")
        return {"mutation": name, "exit": run.returncode, "first_failure": message}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    source = (ROOT / "rtl/pe512_execute_comb.sv").read_text()
    results = [reject(source, *m) for m in MUTATIONS]
    (OUT / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("PASS: three decode mutations rejected")
