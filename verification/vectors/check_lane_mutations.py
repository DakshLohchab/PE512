"""Reject isolated faults only on the specified functional divergence."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/phase24/mutations"
FAULTS = [
    (
        "ignore-carry",
        "div_sum[16:8]",
        "{1'b0, div[15:8]}",
        "fraction E4 count expected=1 observed=0",
    ),
    (
        "core-countdown",
        "else if (live) begin",
        "else if (live || count != 0) begin",
        "fraction E5 count expected=1 observed=0",
    ),
    (
        "early-timeout",
        "age_inc >=",
        "age_inc + 17'd1 >=",
        "last_match E4 timeout_evt expected=0 observed=1",
    ),
    (
        "stale-successor",
        "commit ? pc_next : pc",
        "pc",
        "delay E2 successor_pc expected=1 observed=0",
    ),
    (
        "clear-denied-push",
        "blocked <= 1'b1;",
        "blocked <= 1'b1; if (push_req) isr <= 16'd0;",
        "full E6 isr expected=1 observed=0",
    ),
]


def reject(source, name, old, new, expected):
    if source.count(old) != 1:
        raise ValueError(f"Review {name} anchor")
    with TemporaryDirectory(dir=OUT) as temp:
        work = Path(temp).relative_to(ROOT)
        lane = work / "pe512_lane.sv"
        (ROOT / lane).write_text(source.replace(old, new))
        log = OUT / f"{name}.log"
        with log.open("w") as output:
            run = subprocess.run(
                [
                    "make",
                    "verify",
                    "TOP=pe512_lane",
                    f"SOURCES=rtl/pe512_decode.sv rtl/pe512_execute_comb.sv {lane}",
                    "TEST_MODULE=verification.check_lane",
                    f"OUT={work}",
                ],
                cwd=ROOT,
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
                timeout=90,
            )
        xml = ROOT / work / "results.xml"
        if run.returncode == 0 or not xml.is_file():
            raise AssertionError(f"Missing failed simulation. See {log}")
        (test,) = ElementTree.parse(xml).iter("testcase")
        (failure,) = test.findall("failure")
        message = failure.get("error_msg", "")
        if (
            test.get("classname") != "verification.check_lane"
            or test.get("name") != "lane"
            or failure.get("error_type") != "AssertionError"
            or not message.startswith(expected + " ")
        ):
            raise AssertionError(f"Unexpected divergence. See {log}\n{message}")
        trace = json.loads((ROOT / work / "first_failure.json").read_text())
        print(f"PASS: {name} exit={run.returncode} {message}")
        return {
            "mutation": name,
            "exit": run.returncode,
            "message": message,
            "trace": trace,
        }


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    source = (ROOT / "rtl/pe512_lane.sv").read_text()
    failures = [reject(source, *fault) for fault in FAULTS]
    (OUT / "results.json").write_text(json.dumps(failures, indent=2) + "\n")
    print("PASS: five lane mutations rejected")
