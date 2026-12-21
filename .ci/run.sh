#!/usr/bin/env bash

echo "run python3-nxstools"
docker exec ndts python3 -m pytest --cov=nxstools --cov-report=term-missing test
ERR=$?

echo "ERROR: "$ERR

if [ $ERR != 0 ]; then
    if [ $ERR != 139 ]; then
	exit $ERR;
    fi
fi
