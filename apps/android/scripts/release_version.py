"""Which BSM AI phone app version a release run builds (.github/workflows/android-release.yml).

A pushed tag android-v<version> names it; a push to main uses PHONE_VERSION from apps/api/app/pc_link.py, so a new
version on main is released without anyone pushing a tag.

    python release_version.py <ref type: tag|branch> <ref name> <path to pc_link.py>
"""

import re
import sys
from pathlib import Path

VERSION = re.compile(r"\d+\.\d+\.\d+")


def version(ref_type: str, ref_name: str, pc_link: str) -> str:
    if ref_type == "tag":
        found = ref_name.removeprefix("android-v") if ref_name.startswith("android-v") else ""
        if not VERSION.fullmatch(found):
            raise ValueError(f"The tag must look like android-v0.1.0, not {ref_name}")
        return found
    m = re.search(r'^PHONE_VERSION = "([^"]*)"', pc_link, re.M)
    if not m or not VERSION.fullmatch(m.group(1)):
        raise ValueError("pc_link.py has no PHONE_VERSION like 0.1.0")
    return m.group(1)


if __name__ == "__main__":
    ref_type, ref_name, path = sys.argv[1:4]
    try:
        print(version(ref_type, ref_name, Path(path).read_text(encoding="utf-8")))
    except ValueError as e:
        print(e, file=sys.stderr)
        sys.exit(1)
