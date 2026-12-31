# PE512 Phase 3 review and reproduction

Read **docs/phase-3.md** from the repository root. All instructions below run from the root of an extraction or a fresh copy of `12ea7a77220a50a12e30779548031fb1a70ef57a` with the Phase 3 files overlaid. The review archive includes the pinned tracked tree, verification/phase3, docs/phase-3.md, docs/results/phase-3 and captures. It contains no .git or tool installation. The supplied Phase 2.8 companion is optional.

## Environment

Use Linux x86-64 with Python 3.12, GNU Make, g++, Perl and coreutils in a path without spaces. Allow several GB of free space and memory. Use the existing project toolchain if available. On a new machine follow docs/systemverilog.md and run the following setup once. The extra environment pins the Yosys build used here.

~~~bash
make setup
python3 -m venv .tools/yosys-env
.tools/yosys-env/bin/python -m pip install yowasp-yosys==0.72.0.0.post1310
make doctor
~~~

A preinstalled Yosys can be selected via `YOSYS`. The recorded versions were CPython 3.12.14, cocotb 2.0.1, Verilator wheel 5.38.0, Icarus 12.0, g++ 14.2.0, GNU Make 4.4.1 and YoWASP Yosys 0.72. Keep assertions enabled. Run suites separately because they share build/phase3. Logs and generated captures are written under build, leaving the archived evidence untouched.

## Review ZIP

Extract into a new directory. First verify the files and then rerun the integrated traffic from the supplied inputs.

~~~bash
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c docs/results/phase-3/baseline/tracked.sha256
bash verification/phase3/run.sh replay
~~~

Replay builds both simulators, repeats the three startup configurations and directed races and replays all 18 completed serial schedules through the unchanged native RTL. It reads only the two input bytes per edge into the DUT, with the documented fixture reset and creation sequence. It compares all settled pin bytes, native hashes, retained state, wire decodes, event timelines and fresh peers. It verifies stored passive probe digests. It uses two independent replay processes by default. Set `PE512_JOBS=1` to limit peak memory. To regenerate the Python oracle and extra probes from scratch use full.

## Maintained suites

| Command | Coverage |
|---|---|
| `bash verification/phase3/run.sh quick` | Four-state startup, fresh power lifetimes, races, NOP spacing, protocols, five short schedules and the 571 abort |
| `bash verification/phase3/run.sh full` | Quick plus 12 isolation runs, long drain, all wire and peer checks, three live runs, restart, ledgers and formal checks |
| `bash verification/phase3/run.sh formal` | Production FIFO SAT, strengthened induction, witnesses, two buildable fault controls and relational SAT |

All maintained tests run without the optional audit ZIP. The full run can take many minutes. Inspect build/phase3/results, build/phase3/startup and build/phase3/formal. Run logs in docs/results/phase-3/logs reflect the component invocations, some run concurrently. The full runner groups those commands into one sequential job. The root Makefile and existing manifests are unchanged.

## Historical gates

Run the following in a fresh export with the project toolchain. The local audit used separate base and prior exports of the same commit, with .venv and .tools linked to the existing installation. The exact commands, return codes and overlapping UTC intervals appear in docs/results/phase-3/baseline/gates.tsv. The base and prior scripts are also preserved there. The companion commands require a separately unpacked audit and are supplementary.

~~~bash
set -euo pipefail
export PATH="$PWD/.venv/bin:$PWD/.tools/usr/bin:$PATH" PYTHONPATH="$PWD"
export YOSYS="$PWD/.tools/yosys-env/bin/yowasp-yosys"
unset PYTHONOPTIMIZE
sha256sum -c docs/results/phase-2-8/source.sha256
sha256sum -c docs/results/phase-2-8/evidence.sha256
make doctor check
make check-controller 2>&1 | tee build/controller-phase3.log
make check-controller-mutations
make check-controller-synth
cmp build/phase28/run/observed.csv docs/results/phase-2-8/observed.csv
python verification/phase3/baseline.py build/controller-phase3.log
for t in check-fifo check-fetch check-decode check-lane check-lane-synth check-pair check-pair-synth check-core check-core-synth
do
    make "$t"
done
python verification/vectors/check_mutation.py
for t in check-fetch-mutations check-decode-mutations check-lane-mutations check-pair-mutations check-core-mutations check-spi check-spi-mutations check-spi-synth
do
    make "$t"
done
cmp build/phase26/expected.csv build/phase26/clean/sim/observed.csv
python -m pe512 full --out build/full
python tools/sweep_review.py > build/sweep.csv
cmp build/sweep.csv docs/results/sweep.csv
~~~

## Capture format

All records are little-endian. Absolute rising edges are numbered from 1. Service and relative lane events use E0 at accepted RUN. Positive trial labels are 540, 570, vary, nop, margin, long and each seed followed by a hyphen and variant. Seeds 512, 2601 and 4096 select both vector and varying gap generators. UART phase is 17 q. Power tests use 53 and 191. The negative 571 case terminates at the first excessive gap, so its evidence is the abort record and native digest.

| Suffix under captures | Meaning |
|---|---|
| .pins.gz | Five bytes at every edge from the first reset through final NOP, ordered UI, UIO input, UO, UIO output, OE. Long includes three extra frames after the frozen cutoff. |
| .drive.gz | Repeated `<IB` absolute q and management UI. Use the last drive at or before an edge. MISO is sampled three q before each management rising edge. |
| .events.gz | JSON with q-stamped scheduled UART source edges, peer changes, resolved SDA/SCL events, controller drive changes and target stretch starts. Ignore scheduled UART transitions after the cutoff. |
| .state.xz | Original `<8I40H` records from E0 through the HALT edge inclusive, one per edge. The first eight fields are actions, control, command, pins, occupancy, reply, KNOWN and event pulses. The 40 halfwords are registers 0–7 and 16–47 in order. See verification/controller_fixture.sv. |
| .probe.xz | `<IIIHHQQI` from E0 to the end of capture. Pre-edge PC, tags, instructions, bank addresses, settled delay, OSR, ISR and pre-edge actions. Four 7-bit PCs, four 4-bit delays and four 16-bit shifters put L0 first in the low bits. See verification/phase3/probe.sv. |

Standard gzip and xz readers undo compression including the XZ delta filter. Build outputs use gzip before review packaging. To rebuild the review archive from the local Git branch with evidence already collected, run `python verification/phase3/compress.py` and `python verification/phase3/bundle.py /absolute/new/path.zip` after full. The destination must be outside the repository and unused. These commands preserve existing archives.

Waveforms use GTKWave-compatible VCD. The reset files show the Icarus testbench clock. E502 and drain show sampled values, one core interval per record rounded to the nearest ps, with explicit edge numbers. The final drain is a core-edge view. For exact half periods and odd-q events use the drive and event files.
