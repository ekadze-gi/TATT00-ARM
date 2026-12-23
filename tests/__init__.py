"""Тесты среза 1 проекта ``tattoo_arm`` (stdlib ``unittest``).

Пакет только добавляет корень проекта в ``sys.path``, чтобы тесты можно
было запускать из каталога ``tattoo_arm`` командой::

    python -m unittest discover -s tests -t . -v
"""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
