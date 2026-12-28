#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# SOFTPLC_PROGRAM_DIR: a build can take its PLC program from any directory, and
# a directory with no program in it stops the configure.
#
#   tests/program_dir_check.sh [scratch-dir]
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
work=${1:-$(mktemp -d)}

cmake -S "$root" -B "$work/probe" -DSOFTPLC_WERROR=ON -DSOFTPLC_BUILD_TESTS=OFF \
      -DSOFTPLC_PROGRAM_DIR="$root/tests/program_dir" > "$work/configure.log"
cmake --build "$work/probe" -j"$(nproc)" --target softplc > "$work/build.log"
SOFTPLC_ADAPTERS=loopback SOFTPLC_CYCLE_US=1000 SOFTPLC_MAX_SCANS=5 \
    timeout 20 "$work/probe/softplc" > "$work/run.log" 2>&1
grep -q 'probe program running' "$work/run.log" \
    || { echo "FAIL: the supplied program did not run"; cat "$work/run.log"; exit 1; }

mkdir -p "$work/empty"
for bad in "$work/empty" "$work/no-such-dir"; do
    if cmake -S "$root" -B "$work/bad" -DSOFTPLC_PROGRAM_DIR="$bad" > "$work/bad.log" 2>&1; then
        echo "FAIL: configure accepted SOFTPLC_PROGRAM_DIR=$bad"; exit 1
    fi
    grep -q 'SOFTPLC_PROGRAM_DIR' "$work/bad.log" \
        || { echo "FAIL: the error does not name SOFTPLC_PROGRAM_DIR"; cat "$work/bad.log"; exit 1; }
    rm -rf "$work/bad"
done
echo "PASS: SOFTPLC_PROGRAM_DIR"
