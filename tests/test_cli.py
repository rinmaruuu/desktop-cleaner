import subprocess
import sys


def test_help_lists_the_plan_command():
    result = subprocess.run(
        [sys.executable, "-m", "desktop_cleaner", "--help"], capture_output=True, text=True
    )
    assert result.returncode == 0
    assert "plan" in result.stdout
