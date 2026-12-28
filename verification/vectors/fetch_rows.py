"""Validate and pair the unmodified reference generator's decimal output."""

import csv
import hashlib
import sys
from itertools import product
from pathlib import Path
from typing import NamedTuple

BUILD = Path("build/phase22")
DIGEST = "4b37c2b2a4324841ec4d1d20a711a9124e9f98e50e8278c333de6b4d573d3234"


class Row(NamedTuple):
    mask: int
    edge: int
    op: str
    bank: int
    sample_addr: int
    consume_lane: int
    consume_pc: int
    consume_word: int
    successor_pc: int
    prime_after: int


def pairs():
    if not __debug__ or sys.version_info[:2] not in ((3, 11), (3, 12)):
        raise RuntimeError("Use Python 3.11/3.12 with assertions enabled")
    path = BUILD / "fetch.csv"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == DIGEST, digest
    with path.open(newline="", encoding="ascii") as source:
        reader = csv.reader(source)
        assert tuple(next(reader)) == Row._fields
        rows = [
            Row(*(int(x) if i != 2 else x for i, x in enumerate(r))) for r in reader
        ]
    assert [(r.mask, r.edge, r.bank) for r in rows] == list(
        product(range(1, 16), range(20), range(2))
    )
    result = list(zip(rows[::2], rows[1::2], strict=True))
    assert all(a.op == b.op for a, b in result)
    return result


if __name__ == "__main__":
    assert len(pairs()) == 300
    print("PASS: 600 unique bank edges, 300 paired edges")
