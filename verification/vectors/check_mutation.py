"""Prove that the FIFO checker rejects a full write on a concurrent read."""

import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]


def main():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    log = build / "phase21-mutation.log"
    with TemporaryDirectory(dir=build) as directory:
        work = Path(directory).relative_to(ROOT)
        fifo = work / "pe512_fifo.sv"
        fixture = work / "pe512_fifo_xfer.sv"
        source = (ROOT / "rtl" / fifo.name).read_text()
        original = "active && write_req && !full;"
        if source.count(original) != 1:
            raise RuntimeError("Review the write grant before applying this mutation")
        (ROOT / fifo).write_text(
            source.replace(original, "active && write_req && (!full || read_req);")
        )
        shutil.copyfile(ROOT / "verification" / fixture.name, ROOT / fixture)
        with log.open("w") as output:
            run = subprocess.run(
                [
                    "make",
                    "verify",
                    "TOP=pe512_fifo_xfer",
                    f"SOURCES={fifo} {fixture}",
                    "TEST_MODULE=verification.check_fifo_xfer",
                    f"OUT={work}",
                ],
                cwd=ROOT,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=120,
            )
        results = ElementTree.parse(ROOT / work / "results.xml")
        failures = results.findall(".//testcase[@name='fifo_xfer']/failure")
        if run.returncode == 0 or len(failures) != 1:
            raise AssertionError(f"Expected a failed simulation. See {log}")
        failure = failures[0]
        message = failure.get("error_msg", "")
        expected = (
            "case=118 ", "pins expected=", "'push_accepted': 0",
            "observed=", "'push_accepted': 1",
        )
        if failure.get("error_type") != "AssertionError" or not all(
            part in message for part in expected
        ):
            raise AssertionError(f"Unexpected failure. See {log}\n{message}")
        print(f"PASS: mutant rejected with make exit {run.returncode}\n{message}")


if __name__ == "__main__":
    main()
