set -u
R=$PWD
cd base
export PYTHONPATH="$PWD" PATH="$PWD/.venv/bin:$PWD/.tools/usr/bin:$PATH" YOSYS="$PWD/.tools/yosys-env/bin/yowasp-yosys"
unset PYTHONOPTIMIZE
mkdir build/audit build/preflight
cp "$R/audit/build/audit/"{blobs28.json,compare.py} build/audit
cp "$R/audit/build/preflight/"{*.py,*.sv,*.sh,controller.csv} build/preflight
cp "$R/logs/check-controller.log" build/audit
function gate {
 local name=$1 command=$2 start=$(date -u +%FT%TZ) code
 (set -eo pipefail; eval "$command") > "$R/logs/$name.log" 2>&1
 code=$?
 printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$name" "$code" "$start" "$(date -u +%FT%TZ)" "${PWD##*/}" "$command" >> "$R/logs/gates.tsv"
 echo "$name $code"
}
gate compare 'python build/audit/compare.py'
gate lifetime 'sh build/preflight/lifetime.sh'
gate sat9 'sh build/preflight/fifo.sh'
gate pins 'python -u build/preflight/run_pins.py'
gate long10 'python -u build/preflight/long.py 10'
gate long30 'python -u build/preflight/long.py 30'
gate drain 'python -u build/preflight/drain.py'
gate offline 'python -u build/preflight/offline.py'
