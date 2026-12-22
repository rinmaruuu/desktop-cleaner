"""Runs all tests in parallel: python run_tests.py"""

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

PARTS = 10
PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]


def run(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([*PYTEST, *arguments], capture_output=True, encoding="utf-8",
                          errors="replace", env={**os.environ, "PYTHONUTF8": "1"})


def main() -> int:
    with ThreadPoolExecutor(PARTS + 1) as pool:
        listing = pool.submit(run, "--collect-only")
        results = list(pool.map(run, [f"--part={n}/{PARTS}" for n in range(1, PARTS + 1)]))
    total = re.search(r"(\d+) tests? collected", listing.result().stdout)
    passed = 0
    for result in results:
        passed += sum(int(n) for n in re.findall(r"(\d+) passed", result.stdout))
        if result.returncode:
            print(result.stdout, result.stderr)
    # The count catches a part that did not run at all.
    expected = int(total.group(1)) if total else -1
    print(f"{passed} of {expected} tests passed")
    return 0 if passed == expected else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
