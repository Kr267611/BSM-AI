"""Which phone app version a release run builds. Run: uv run --no-project --with pytest pytest -q apps/android/scripts"""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import release_version  # noqa: E402

PC_LINK = 'DESKTOP_VERSION = "0.1.2"\nPHONE_VERSION = "0.2.0"\n'


def test_a_tag_names_the_version():
    assert release_version.version("tag", "android-v0.2.0", "") == "0.2.0"


def test_a_push_to_main_reads_phone_version():
    assert release_version.version("branch", "main", PC_LINK) == "0.2.0"


@pytest.mark.parametrize("ref_type, ref_name, text", [
    ("tag", "android-v0.2", ""),
    ("tag", "desktop-v0.1.2", ""),
    ("branch", "main", 'DESKTOP_VERSION = "0.1.2"\n'),
    ("branch", "main", 'PHONE_VERSION = "latest"\n'),
])
def test_anything_else_is_refused(ref_type, ref_name, text):
    with pytest.raises(ValueError):
        release_version.version(ref_type, ref_name, text)


def test_command_line_prints_the_version(tmp_path):
    f = tmp_path / "pc_link.py"
    f.write_text(PC_LINK)
    script = Path(__file__).parent / "release_version.py"
    out = subprocess.run([sys.executable, str(script), "branch", "main", str(f)], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "0.2.0"
    bad = subprocess.run([sys.executable, str(script), "tag", "android-vX", str(f)], capture_output=True, text=True)
    assert bad.returncode == 1 and "android-v0.1.0" in bad.stderr
