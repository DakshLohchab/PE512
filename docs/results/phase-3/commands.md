# Phase 3 run record

The pinned source was exported with `git archive HEAD` into empty base and prior directories. Each used the checkout's existing .venv and .tools via symlinks. See [environment](baseline/environment.txt), [gate commands, UTC times and exits](baseline/gates.tsv) and [versions](logs/env.log). The optional companion ran only inside the baseline export after the historical checks. Its archive hash is in the environment file. The SHA-256 list checked 38 files. The generator used the pinned Git file identities for all 214 tracked paths.

The following are the component commands relative to the PE512 root. Some ran in parallel and stdout and stderr were saved under logs. The [runner](../../../verification/phase3/run.sh) provides the maintained entry points. There is no dependency on companion output.

~~~bash
export PATH="$PWD/.venv/bin:$PWD/.tools/usr/bin:$PATH"
export PYTHONPATH="$PWD"
export YOSYS="$PWD/.tools/yosys-env/bin/yowasp-yosys"
unset PYTHONOPTIMIZE
bash verification/phase3/startup.sh
bash verification/phase3/build.sh
python -u verification/phase3/live.py power
python -u verification/phase3/races.py
python -u verification/phase3/protocols.py
for g in short 512 long 2601 4096
do
    python -u verification/phase3/record.py "$g"
done
python verification/phase3/peers.py short
python -u verification/phase3/peers.py 512-normal 512-stretch 512-nack
python -u verification/phase3/peers.py 512-timeout
python -u verification/phase3/peers.py long
python -u verification/phase3/live.py live
python -u verification/phase3/races.py drain
for seed in 2601 4096
do
    for variant in normal stretch nack timeout
    do
        python -u verification/phase3/peers.py "$seed-$variant"
    done
done
python -u verification/phase3/summary.py
python verification/phase3/formal.py
python verification/phase3/compress.py
~~~

The independent baseline comparison ran from the base export using the new baseline.py and its fresh check-controller.log. The first bridge compilation stopped on unused outputs. The corrected compilation passed. The original finite SPI check failed on MOSI timing after UART passed. The follow-up `python -u verification/phase3/protocols.py finite` and `python -u verification/phase3/protocols.py sweep` passed. The aggregate quick run repeated all protocol cases in the same command after correction. The first formal run timed out only on the 14-step trial. The logs formal1, attempt14, formal2 and formal-clean distinguish the attempts.

A third clean export with verification/phase3 overlaid ran the following commands. All deterministic quick JSON, VCD and CSV outputs were compared to the initial runs. The formal summary was compared byte for byte. The review ZIP includes a separate replay path and full checksums.

~~~bash
bash verification/phase3/run.sh quick
bash verification/phase3/run.sh formal
~~~

The top-level [report](../../phase-3.md) gives the scope of the resulting claims. The 571 test is an intentional host exception, X100xxxx is an expected four-state observation, and the formal mutants require concrete counterexamples.
