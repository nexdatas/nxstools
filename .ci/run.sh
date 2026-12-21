#!/usr/bin/env bash

echo "run python3-nxstools"
# coverage only with pytest-cov, e.g. not in ubuntu26.10py
COV=""
if docker exec ndts python3 -c "import pytest_cov" 2> /dev/null; then
    COV="--cov=nxstools --cov-report=term-missing"
fi
# -X faulthandler: the traceback of a crash, -v: the last test of a killed run
LOG=$(mktemp)
docker exec ndts python3 -X faulthandler -m pytest -v -p no:cacheprovider $COV test 2>&1 | tee "$LOG"
ERR=${PIPESTATUS[0]}

echo "ERROR: "$ERR

# a crash at the exit only after a pytest summary without failures
if [ "$ERR" = 139 ]; then
    if grep -qE "^=+ .*[0-9]+ passed" "$LOG" && ! grep -qE "^=+ .*[0-9]+ (failed|errors?)\b" "$LOG"; then
	echo "crash at the exit after the passed tests: ignored"
	ERR=0
    fi
fi
rm -f "$LOG"
exit $ERR
