"""Запуск АРМ тату-салона: ``python run.py``."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from arm_salon.ui.app import main  # noqa: E402 - путь добавлен выше

if __name__ == "__main__":
    raise SystemExit(main())
