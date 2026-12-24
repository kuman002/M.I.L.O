"""Compare installed packages with requirements.txt. Uses only the standard library.

Exit code 1 if a package is missing. A different version is only a warning.
"""

import re
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def main() -> int:
    default = Path(__file__).resolve().parents[1] / "requirements.txt"
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else default
    if sys.version_info[:2] != (3, 11):
        print(f"WARNING: tested with Python 3.11, this is {sys.version.split()[0]}")

    missing = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"([\w.-]+)==([^\s;]+)", line)
        if not match:
            continue
        name, wanted = match.groups()
        try:
            found = version(name)
        except PackageNotFoundError:
            missing.append(name)
            continue
        # A GPU build of torch reports a suffix such as 2.16.0+cu132.
        if found.split("+")[0] != wanted:
            print(f"WARNING: {name} is {found}, tested with {wanted}")

    if missing:
        print("MISSING: " + ", ".join(missing))
        return 1
    print("All required packages are installed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
