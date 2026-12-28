"""Run the same pin checker on two isolated, independently altered schedulers."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "phase22-mutations"


def substitute(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Review mutation anchor {old!r}")
    return source.replace(old, new)


def reject(name, source, divergence):
    log = BUILD / f"{name}.log"
    with TemporaryDirectory(dir=BUILD) as directory:
        work = Path(directory).relative_to(ROOT)
        rtl = work / "pe512_fetch_bank.sv"
        (ROOT / rtl).write_text(source)
        sources = (
            f"{rtl} verification/pe512_fetch_memory.sv verification/pe512_fetch_pair.sv"
        )
        with log.open("w") as output:
            run = subprocess.run(
                [
                    "make",
                    "verify",
                    "TOP=pe512_fetch_pair",
                    f"SOURCES={sources}",
                    "TEST_MODULE=verification.check_fetch",
                    f"OUT={work}",
                ],
                check=False,
                cwd=ROOT,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=90,
            )
        path = ROOT / work / "results.xml"
        if run.returncode == 0 or not path.is_file():
            raise AssertionError(f"Expected a failed simulation. See {log}")
        (test,) = ElementTree.parse(path).iter("testcase")
        (failure,) = test.findall("failure")
        message = failure.get("error_msg", "")
        if (
            test.get("name") != "fetch_pair"
            or failure.get("error_type") != "AssertionError"
            or not message.startswith(f"partial mask=1 E2 bank=0 {divergence} ")
        ):
            raise AssertionError(f"Unexpected failure in {log}: {message}")
        print(f"PASS: rejected {name} exit={run.returncode} {message}")
        return {"mutation": name, "exit": run.returncode, "first_failure": message}


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    source = (ROOT / "rtl/pe512_fetch_bank.sv").read_text()
    live = substitute(source, "{BANK_ID, read_tag[7]}", "{BANK_ID, mem_addr[7]}")
    stale = substitute(
        source,
        "logic [7:0] read_tag;",
        """logic [7:0] read_tag;
    logic [6:0] delayed_pc;
    always_ff @(posedge clk) delayed_pc <= successor_pc;""",
    )
    stale = substitute(
        stale, "fetch_pending ? successor_pc", "fetch_pending ? delayed_pc"
    )
    results = [
        reject("live-lane", live, "slot_lane expected=0 observed=1"),
        reject("stale-successor", stale, "prime_addr expected=37 observed=127"),
    ]
    (BUILD / "mutations.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
