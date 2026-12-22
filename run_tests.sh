#!/bin/sh
# Runs every test file, three at a time. Extra arguments go to pytest.
cd "$(dirname "$0")" || exit 1
ls tests/test_*.py | xargs -P 3 -I{} sh -c \
    '.venv/Scripts/python -m pytest -q -p no:cacheprovider "$@" > "$TMPDIR/$(basename {}).log" 2>&1 {}; code=$?
     echo "{}: $(tail -1 "$TMPDIR/$(basename {}).log")"; [ $code = 0 ] || { cat "$TMPDIR/$(basename {}).log"; exit 1; }' sh "$@"
