"""Repository shim so ``python -m kestrel`` works without installing."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from kestrel.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())