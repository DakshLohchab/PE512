set -u
unset PYTHONOPTIMIZE
R=$(pwd)
cd "$1" || exit 1
export PATH="$PWD/.venv/bin:$PWD/.tools/usr/bin:$PATH" PYTHONPATH="$PWD" YOSYS="$PWD/.tools/yosys-env/bin/yowasp-yosys"
function gate {
 local name=$1 command=$2 start=$(date -u +%FT%TZ) code
 (set -eo pipefail; eval "$command") > "$R/logs/$name.log" 2>&1
 code=$?
 printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$name" "$code" "$start" "$(date -u +%FT%TZ)" "${PWD##*/}" "$command" >> "$R/logs/gates.tsv"
 echo "$name $code"
}
if [ "$1" = base ]; then
 gate env 'python -VV; python -c "import sys; assert __debug__;print(sys.executable)"; make --version; g++ --version; "$YOSYS" -V; uname -sm'
 gate source 'sha256sum -c docs/results/phase-2-8/source.sha256'
 gate evidence 'sha256sum -c docs/results/phase-2-8/evidence.sha256'
 for t in doctor check check-controller check-controller-mutations check-controller-synth; do gate "$t" "make $t"; done
 gate csv 'cmp build/phase28/run/observed.csv docs/results/phase-2-8/observed.csv'
else
 for t in check-fifo check-fetch check-decode check-lane check-lane-synth check-pair check-pair-synth check-core check-core-synth; do gate "$t" "make $t"; done
 gate fifo-mutation 'python verification/vectors/check_mutation.py'
 for t in check-fetch-mutations check-decode-mutations check-lane-mutations check-pair-mutations check-core-mutations check-spi check-spi-mutations check-spi-synth; do gate "$t" "make $t"; done
 gate core-cmp 'cmp build/phase26/expected.csv build/phase26/clean/sim/observed.csv'
 gate full 'python -m pe512 full --out build/full'
 gate sweep 'python tools/sweep_review.py > build/sweep.csv; cmp build/sweep.csv docs/results/sweep.csv'
fi
