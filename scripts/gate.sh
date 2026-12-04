#!/usr/bin/env sh
# The deploy gate: the Gate workflow runs it on every pull request and Jenkins
# runs it again on the image about to ship. Coverage is part of it, so a route
# without a test cannot reach production.
set -eu

python3 -m coverage run -m pytest -v --tb=short "$@" tests/
python3 -m coverage report
python3 -m pycodestyle app run.py tests scripts --max-line-length=100
