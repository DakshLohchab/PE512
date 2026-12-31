#!/bin/bash
# Run at repository root. Existing Phase 2 evidence and build outputs stay separate.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PATH="$PWD/.venv/bin:$PWD/.tools/usr/bin:$PATH" PYTHONPATH="$PWD"
unset PYTHONOPTIMIZE
if [[ -z ${YOSYS:-} && -x .tools/yosys-env/bin/yowasp-yosys ]]; then
    export YOSYS="$PWD/.tools/yosys-env/bin/yowasp-yosys"
fi
src=verification/phase3
case ${1:-} in
formal)
    python -u "$src/formal.py"
    ;;
quick|full)
    bash "$src/startup.sh"
    bash "$src/build.sh"
    python -u "$src/live.py" power
    python -u "$src/races.py"
    python -u "$src/protocols.py"
    python -u "$src/record.py" short
    python -u "$src/peers.py" short
    if [[ $1 == full ]]; then
        for group in 512 long 2601 4096; do
            python -u "$src/record.py" "$group"
            python -u "$src/peers.py" "$group"
        done
        python -u "$src/live.py" live
        python -u "$src/races.py" drain
        python -u "$src/summary.py"
        python -u "$src/formal.py"
    fi
    ;;
replay)
    bash "$src/startup.sh" &
    startup_pid=$!
    bash "$src/build.sh"
    wait "$startup_pid"
    python -u "$src/races.py"
    python -u "$src/replay.py"
    ;;
*) echo 'Usage: bash verification/phase3/run.sh quick|full|formal|replay' >&2; exit 2;;
esac
echo "PASS Phase 3 $1"
