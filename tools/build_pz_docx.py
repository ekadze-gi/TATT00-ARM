#!/usr/bin/env python3
"""Сборка docs/PZ.docx из docs/PZ.md.

Скрипт читает пояснительную записку в Markdown, подставляет канонические
SQL-файлы из arm_salon/db/sql, рендерит Mermaid-схемы в PNG и собирает
DOCX по требованиям методички и критериям AC-1...AC-12.

Запуск:
    python tools/build_pz_docx.py
    python tools/build_pz_docx.py --force-figures
    python tools/build_pz_docx.py --renderer qt --force-figures

Требования: python-docx, PyQt6 (для масштабирования PNG и резервного
рендера схем). mermaid-cli вызывается через npx, если он доступен.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Twips

ROOT = Path(__file__).resolve().parents[1]
MD_PATH = ROOT / "docs" / "PZ.md"
DOCX_PATH = ROOT / "docs" / "PZ.docx"
FIG_DIR = ROOT / "docs" / "figures"
SQL_DIR = ROOT / "arm_salon" / "db" / "sql"
DEFAULT_MD_PATH = MD_PATH
DEFAULT_DOCX_PATH = DOCX_PATH
DEFAULT_FIG_DIR = FIG_DIR

PNG_SIG = b"\x89PNG\r\n\x1a\n"
FIG_DPI = 180
FIG_MAX_WIDTH_CM = 17.3
FIG_MAX_HEIGHT_CM = 23.0
BODY_FONT = "Times New Roman"
BODY_SIZE = 13.0
CODE_FONT = "Courier New"
CODE_SIZE = 12.0

# Параметры страницы и рамки взяты из эталона ПЗ_compact.docx (twips/pt).
PAGE_WIDTH = 11906
PAGE_HEIGHT = 16838
PAGE_MARGIN_TOP = 1258
PAGE_MARGIN_RIGHT = 624
PAGE_MARGIN_BOTTOM = 1560
PAGE_MARGIN_LEFT = 1474
PAGE_HEADER_DISTANCE = 284
PAGE_FOOTER_DISTANCE = 284
TABLE_WIDTH_CM = 17.3
TABLE_ROW_HEIGHT = 454

# Рамка листа: (x, y, ширина, высота) в пунктах от края страницы.
FRAME_DEFAULT = (56.5, 16.5, 522.05, 809.7)
FRAME_FIRST_PAGE = (58.9, 18.2, 520.1, 809.6)

# Основная надпись формы 2а (последующие листы) и формы 2 (первый лист).
STAMP_2A_LEFT = 56.5
STAMP_2A_RIGHT = 578.55
STAMP_2A_TOP = 783.15
STAMP_2A_MIDDLE = 797.45
STAMP_2A_BOTTOM = 826.15
STAMP_2A_COLUMNS = (56.5, 76.4, 104.9, 170.3, 213.0, 241.45, 550.1, 578.55)

STAMP_2_LEFT = 58.5
STAMP_2_RIGHT = 578.6
STAMP_2_TOP = 713.75
STAMP_2_BOTTOM = 828.25
STAMP_2_LEFT_BLOCK_END = 246.15
STAMP_2_COLUMNS = (58.5, 81.75, 110.1, 175.3, 216.1, 246.15)
STAMP_2_ROWS = (713.75, 728.35, 742.05, 755.45, 771.2, 786.0, 800.05, 813.5, 828.25)
STAMP_2_RIGHT_BLOCK_LEFT = 438.9
STAMP_2_ROWS_RIGHT = (755.45, 773.75, 788.55)

FIGURE_NAMES = {
    1: "figure-01-er-model.png",
    2: "figure-02-architecture.png",
    3: "figure-03-use-case.png",
    4: "figure-04-lifecycle.png",
}

# Mermaid-cli укладывает 11 действий рисунка 3 в один столбец: стрелки
# сливаются в тёмный пучок. Для печатного вида используем резервную
# двухколоночную компоновку PyQt6; остальные схемы остаются на mermaid-cli.
FIGURE_RENDERER_OVERRIDES = {3: "qt"}

TABLE_BORDER_COLOR = "000000"


class BuildError(RuntimeError):
    """Ошибка сборки, которую нужно показать пользователю."""


def log(message: str) -> None:
    print(message, flush=True)


def warn(message: str) -> None:
    print("WARNING: " + message, flush=True)


# ---------------------------------------------------------------------------
# Разбор Markdown
# ---------------------------------------------------------------------------


@dataclass
class TitleInfo:
    university: str
    department: str
    work_type: str
    theme: str
    author: str
    group: str
    supervisor: str
    city: str
    year: str


@dataclass
class Block:
    kind: str
    text: str = ""
    level: int = 0
    items: list[tuple[int | None, str]] = field(default_factory=list)
    header: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    aligns: list[str] = field(default_factory=list)
    lang: str = ""
    caption: str = ""
    fig_index: int = 0
    fig_path: Path | None = None
    fig_width_cm: float = 0.0
    fig_height_cm: float = 0.0


@dataclass
class FigureInfo:
    number: int
    path: Path
    caption: str
    width_cm: float
    height_cm: float
    method: str


def _nonempty(lines: Iterable[str]) -> list[str]:
    return [line.strip() for line in lines if line.strip()]


def parse_title(text: str) -> TitleInfo:
    head = text.split("## ВВЕДЕНИЕ", 1)[0]
    lines = _nonempty(head.splitlines())
    university = next(
        (line for line in lines if "УНИВЕРСИТЕТ" in line.upper()),
        "БРЕСТСКИЙ ГОСУДАРСТВЕННЫЙ ТЕХНИЧЕСКИЙ УНИВЕРСИТЕТ",
    )
    department = next(
        (line for line in lines if line.lower().startswith("кафедра")),
        "Кафедра «Интеллектуальные информационные технологии»",
    )
    work_type = next(
        (line for line in lines if line.upper() == "КУРСОВАЯ РАБОТА"),
        "КУРСОВАЯ РАБОТА",
    )
    theme_line = next((line for line in lines if line.lower().startswith("тема:")), "")
    theme = re.sub(r"^Тема:\s*", "", theme_line, flags=re.IGNORECASE).strip()
    if not theme:
        theme = "«Автоматизированное рабочее место администратора тату-салона»"
        warn("тема не найдена в docs/PZ.md, использовано значение по умолчанию")

    author = ""
    group = ""
    for index, line in enumerate(lines):
        if line.lower().startswith("выполнила"):
            match = re.search(r"группы\s+([^\s,;]+)", line)
            if match:
                group = match.group(1)
            for follow in lines[index + 1 :]:
                if follow.lower().startswith("руководитель"):
                    break
                author = follow
                break
            break
    if not author:
        warn("автор не найден в docs/PZ.md")
    if not group:
        warn("группа не найдена в docs/PZ.md")

    supervisor = next(
        (line for line in lines if line.lower().startswith("руководитель")),
        "Руководитель: [ФИО руководителя]",
    )
    city = "Брест"
    year = "2026"
    for line in lines:
        match = re.match(r"^(.+?),\s*(\d{4})$", line)
        if match:
            city, year = match.group(1).strip(), match.group(2)
            break
    return TitleInfo(
        university=university,
        department=department,
        work_type=work_type,
        theme=theme,
        author=author,
        group=group,
        supervisor=supervisor,
        city=city,
        year=year,
    )


def _is_table_sep(line: str) -> bool:
    stripped = line.strip()
    if "|" not in stripped:
        return False
    cells = [cell.strip() for cell in stripped.strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells)


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _table_aligns(separator: str, count: int) -> list[str]:
    cells = _split_table_row(separator)
    aligns: list[str] = []
    for cell in cells[:count]:
        cell = cell.strip()
        if cell.startswith(":") and cell.endswith(":"):
            aligns.append("center")
        elif cell.endswith(":"):
            aligns.append("right")
        else:
            aligns.append("left")
    while len(aligns) < count:
        aligns.append("left")
    return aligns


def _is_special_start(line: str) -> bool:
    stripped = line.strip()
    return bool(
        not stripped
        or stripped.startswith("#")
        or stripped.startswith("```")
        or stripped.startswith("|")
        or re.match(r"^[-*]\s+", stripped)
        or re.match(r"^\d+\.\s+", stripped)
        or re.fullmatch(r"-{3,}", stripped)
    )


def parse_markdown(text: str) -> list[Block]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    start = next(
        (index for index, line in enumerate(lines) if re.match(r"^##\s+ВВЕДЕНИЕ\s*$", line.strip())),
        None,
    )
    if start is None:
        raise BuildError("в docs/PZ.md не найден заголовок «## ВВЕДЕНИЕ»")

    blocks: list[Block] = []
    index = start
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("```"):
            lang = stripped[3:].strip().lower()
            body: list[str] = []
            cursor = index + 1
            while cursor < len(lines) and not lines[cursor].strip().startswith("```"):
                body.append(lines[cursor])
                cursor += 1
            if cursor >= len(lines):
                raise BuildError("незакрытый блок кода в docs/PZ.md")
            block = Block(kind="mermaid" if lang == "mermaid" else "code", lang=lang, text="\n".join(body))
            blocks.append(block)
            index = cursor + 1
            if block.kind == "mermaid":
                look = index
                while look < len(lines) and not lines[look].strip():
                    look += 1
                if look < len(lines) and re.match(r"^Рисунок\s+\d+\s*[—–-]", lines[look].strip()):
                    block.caption = lines[look].strip()
                    index = look + 1
            continue

        heading = re.match(r"^(#{2,6})\s+(.*)$", stripped)
        if heading:
            level = max(1, len(heading.group(1)) - 1)
            blocks.append(Block(kind="heading", level=level, text=heading.group(2).strip()))
            index += 1
            continue

        if stripped.startswith("|") and index + 1 < len(lines) and _is_table_sep(lines[index + 1]):
            table_lines: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_lines.append(lines[index].strip())
                index += 1
            if len(table_lines) >= 2:
                header = _split_table_row(table_lines[0])
                aligns = _table_aligns(table_lines[1], len(header))
                rows = [_split_table_row(row) for row in table_lines[2:]]
                for row in rows:
                    if len(row) < len(header):
                        row.extend([""] * (len(header) - len(row)))
                    del row[len(header) :]
                blocks.append(
                    Block(kind="table", header=header, rows=rows, aligns=aligns)
                )
            continue

        bullet = re.match(r"^[-*]\s+(.*)$", stripped)
        if bullet:
            items: list[tuple[int | None, str]] = []
            while index < len(lines):
                match = re.match(r"^\s*[-*]\s+(.*)$", lines[index])
                if not match:
                    break
                items.append((None, match.group(1).strip()))
                index += 1
            blocks.append(Block(kind="bullets", items=items))
            continue

        numbered = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if numbered:
            items = []
            while index < len(lines):
                match = re.match(r"^\s*(\d+)\.\s+(.*)$", lines[index])
                if not match:
                    break
                items.append((int(match.group(1)), match.group(2).strip()))
                index += 1
            blocks.append(Block(kind="numbers", items=items))
            continue

        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not _is_special_start(lines[index]):
            paragraph.append(lines[index].strip())
            index += 1
        if paragraph:
            blocks.append(Block(kind="para", text=" ".join(paragraph)))
        else:
            # Строка, похожая на специальную, но не разобранная: не теряем текст.
            blocks.append(Block(kind="para", text=stripped))
            index += 1
    return blocks


# ---------------------------------------------------------------------------
# SQL-приложения
# ---------------------------------------------------------------------------


def _norm_sql(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n").strip()


def attach_sql_sources(blocks: list[Block]) -> tuple[list[str], list[str], list[str]]:
    used: list[str] = []
    missing: list[str] = []
    differing: list[str] = []
    for block in blocks:
        if block.kind != "code" or block.lang != "sql":
            continue
        match = re.match(r"^--\s*(SQL-\d{2})\b", block.text.lstrip())
        if not match:
            continue
        sql_id = match.group(1)
        path = SQL_DIR / f"{sql_id}.sql"
        if not path.exists():
            missing.append(sql_id)
            continue
        file_text = path.read_text(encoding="utf-8")
        if _norm_sql(file_text) != _norm_sql(block.text):
            differing.append(sql_id)
        block.text = _norm_sql(file_text)
        used.append(sql_id)
    return used, missing, differing


# ---------------------------------------------------------------------------
# PNG-утилиты
# ---------------------------------------------------------------------------


def png_size(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    if raw[:8] != PNG_SIG:
        raise BuildError(f"{path} не является PNG")
    width, height = struct.unpack(">II", raw[16:24])
    if width <= 0 or height <= 0:
        raise BuildError(f"у {path} нулевые размеры")
    return width, height


def png_text(path: Path) -> dict[str, str]:
    raw = path.read_bytes()
    if raw[:8] != PNG_SIG:
        return {}
    result: dict[str, str] = {}
    position = 8
    while position + 12 <= len(raw):
        length = struct.unpack(">I", raw[position : position + 4])[0]
        ctype = raw[position + 4 : position + 8]
        data = raw[position + 8 : position + 8 + length]
        if ctype == b"tEXt":
            key, _, value = data.partition(b"\x00")
            result[key.decode("latin-1", "replace")] = value.decode("latin-1", "replace")
        position += 12 + length
    return result


def set_png_metadata(path: Path, dpi: int, text: dict[str, str] | None = None) -> None:
    raw = path.read_bytes()
    if raw[:8] != PNG_SIG:
        raise BuildError(f"{path} не является PNG")
    chunks: list[tuple[bytes, bytes]] = []
    position = 8
    while position + 12 <= len(raw):
        length = struct.unpack(">I", raw[position : position + 4])[0]
        ctype = raw[position + 4 : position + 8]
        data = raw[position + 8 : position + 8 + length]
        chunks.append((ctype, data))
        position += 12 + length

    chunks = [(ctype, data) for ctype, data in chunks if ctype != b"pHYs"]
    if text:
        chunks = [
            (ctype, data)
            for ctype, data in chunks
            if not (ctype == b"tEXt" and data.split(b"\x00", 1)[0].decode("latin-1") in text)
        ]
    pixels_per_meter = int(round(dpi / 0.0254))
    phys = struct.pack(">IIB", pixels_per_meter, pixels_per_meter, 1)
    idat_index = next(
        (index for index, (ctype, _) in enumerate(chunks) if ctype == b"IDAT"),
        len(chunks),
    )
    chunks.insert(idat_index, (b"pHYs", phys))
    if text:
        for key, value in text.items():
            payload = key.encode("latin-1") + b"\x00" + value.encode("latin-1")
            chunks.insert(idat_index, (b"tEXt", payload))
            idat_index += 1

    output = bytearray(PNG_SIG)
    for ctype, data in chunks:
        output.extend(struct.pack(">I", len(data)))
        output.extend(ctype)
        output.extend(data)
        output.extend(struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF))
    path.write_bytes(bytes(output))


def _qt_image_available() -> bool:
    try:
        from PyQt6.QtGui import QImage  # noqa: F401
    except Exception:
        return False
    return True


def resize_png(path: Path, target_width: int, target_height: int) -> tuple[int, int]:
    """Приводит PNG к целевым пикселям; без PyQt6 оставляет как есть."""
    try:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QImage

        image = QImage(str(path))
        if image.isNull():
            return png_size(path)
        scaled = image.scaled(
            target_width,
            target_height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        temp = path.with_name(path.stem + ".resized.png")
        if not scaled.save(str(temp), "PNG"):
            return png_size(path)
        os.replace(temp, path)
    except Exception as exc:  # noqa: BLE001 - деградация без потери сборки
        warn(f"не удалось масштабировать {path.name}: {exc}")
    return png_size(path)


# ---------------------------------------------------------------------------
# Рендер Mermaid
# ---------------------------------------------------------------------------


class FigureRenderer:
    def __init__(self, force: bool = False, offline: bool = False, renderer: str = "auto") -> None:
        self.force = force
        self.offline = offline
        self.renderer = renderer
        self.methods: dict[int, str] = {}
        self.warnings: list[str] = []

    def render_all(self, blocks: list[Block]) -> list[FigureInfo]:
        FIG_DIR.mkdir(parents=True, exist_ok=True)
        figures: list[FigureInfo] = []
        for block in blocks:
            if block.kind != "mermaid":
                continue
            number = len(figures) + 1
            source = block.text
            preferred = self.renderer
            if preferred == "auto":
                preferred = FIGURE_RENDERER_OVERRIDES.get(number, "auto")
            digest = hashlib.sha256(
                (preferred + "\n" + source).encode("utf-8")
            ).hexdigest()
            filename = FIGURE_NAMES.get(number, f"figure-{number:02d}.png")
            path = FIG_DIR / filename
            cached = (
                path.exists()
                and not self.force
                and png_text(path).get("pz-mermaid-sha256") == digest
            )
            if cached:
                method = "cached"
            else:
                method = self._render_one(source, path, digest, number, preferred)
            width, height = png_size(path)
            aspect = width / height
            if aspect > FIG_MAX_WIDTH_CM / FIG_MAX_HEIGHT_CM:
                width_cm = FIG_MAX_WIDTH_CM
                height_cm = FIG_MAX_WIDTH_CM / aspect
            else:
                height_cm = FIG_MAX_HEIGHT_CM
                width_cm = FIG_MAX_HEIGHT_CM * aspect
            caption = block.caption.strip()
            if not caption:
                caption = f"Рисунок {number} — Схема {number}."
                self.warnings.append(f"для рисунка {number} не найдена подпись, сформирована автоматически")
            block.caption = caption
            block.fig_index = number
            block.fig_path = path
            block.fig_width_cm = width_cm
            block.fig_height_cm = height_cm
            figures.append(
                FigureInfo(
                    number=number,
                    path=path,
                    caption=caption,
                    width_cm=width_cm,
                    height_cm=height_cm,
                    method=method,
                )
            )
            self.methods[number] = method
            log(
                f"Рисунок {number}: {method}, {width}x{height} px, "
                f"вставка {width_cm:.1f}x{height_cm:.1f} см"
            )
        if len(figures) != 4:
            self.warnings.append(f"найдено {len(figures)} Mermaid-схем вместо 4")
        return figures

    def _render_one(
        self, source: str, path: Path, digest: str, number: int, preferred: str
    ) -> str:
        with tempfile.TemporaryDirectory(prefix="pz-mermaid-") as temp_dir:
            temp = Path(temp_dir)
            source_path = temp / "figure.mmd"
            source_path.write_text(source, encoding="utf-8")
            rendered = temp / "figure.png"

            method = ""
            if preferred in ("auto", "mmdc"):
                if self._try_mmdc(source_path, rendered, temp):
                    method = "mermaid-cli"
            if not method and preferred in ("auto", "ink") and not self.offline:
                if self._try_ink(source, rendered):
                    method = "mermaid.ink"
            if not method and preferred in ("auto", "qt"):
                if self._try_qt(source, rendered):
                    method = "PyQt6"
            if not method:
                if path.exists():
                    self.warnings.append(
                        f"рисунок {number}: рендер недоступен, использован существующий {path.name}"
                    )
                    set_png_metadata(path, FIG_DPI, {"pz-mermaid-sha256": digest})
                    return "cached-fallback"
                raise BuildError(
                    f"не удалось отрендерить рисунок {number}: "
                    "mermaid-cli, mermaid.ink и PyQt6 недоступны"
                )

            self._finalize(rendered, path, digest)
            return method

    def _try_mmdc(self, source: Path, output: Path, cwd: Path) -> bool:
        mmdc = shutil.which("mmdc")
        npx = shutil.which("npx.cmd") or shutil.which("npx")
        if mmdc:
            base = [mmdc]
        elif npx:
            base = [npx, "-y", "@mermaid-js/mermaid-cli"]
        else:
            self.warnings.append("mermaid-cli не найден (нет mmdc и npx)")
            return False

        variants = [
            ["-i", str(source), "-o", str(output), "-b", "white", "--size", "2400"],
            ["-i", str(source), "-o", str(output), "-b", "white", "-w", "2400"],
        ]
        env = dict(os.environ)
        env.setdefault("npm_config_yes", "true")
        for args in variants:
            try:
                result = subprocess.run(
                    base + args,
                    cwd=str(cwd),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=300,
                    env=env,
                )
            except Exception as exc:  # noqa: BLE001
                self.warnings.append(f"mermaid-cli: {exc}")
                return False
            if result.returncode == 0 and output.exists():
                try:
                    png_size(output)
                    return True
                except BuildError:
                    pass
            message = (result.stderr or result.stdout or "").strip().splitlines()
            tail = " | ".join(message[-3:]) if message else "без вывода"
            if "unknown option" in tail.lower() and args == variants[0]:
                continue
            self.warnings.append(f"mermaid-cli завершился с кодом {result.returncode}: {tail}")
            return False
        return False

    def _try_ink(self, source: str, output: Path) -> bool:
        encoded = base64.urlsafe_b64encode(source.encode("utf-8")).decode("ascii")
        url = "https://mermaid.ink/img/" + encoded + "?type=png&bgColor=white"
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; PZ-builder/1.0)"},
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                raw = response.read()
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"mermaid.ink: {exc}")
            return False
        if raw[:8] != PNG_SIG:
            self.warnings.append("mermaid.ink вернул не PNG")
            return False
        output.write_bytes(raw)
        try:
            png_size(output)
        except BuildError as exc:
            self.warnings.append(f"mermaid.ink: {exc}")
            return False
        return True

    def _try_qt(self, source: str, output: Path) -> bool:
        try:
            render_simple_mermaid(source, output)
        except Exception as exc:  # noqa: BLE001
            self.warnings.append(f"PyQt6-рендер: {exc}")
            return False
        try:
            png_size(output)
        except BuildError as exc:
            self.warnings.append(f"PyQt6-рендер: {exc}")
            return False
        return True

    def _finalize(self, source: Path, target: Path, digest: str) -> None:
        width, height = png_size(source)
        aspect = width / height
        if aspect > FIG_MAX_WIDTH_CM / FIG_MAX_HEIGHT_CM:
            width_cm = FIG_MAX_WIDTH_CM
            height_cm = FIG_MAX_WIDTH_CM / aspect
        else:
            height_cm = FIG_MAX_HEIGHT_CM
            width_cm = FIG_MAX_HEIGHT_CM * aspect
        target_width = max(1, round(width_cm / 2.54 * FIG_DPI))
        target_height = max(1, round(height_cm / 2.54 * FIG_DPI))
        if _qt_image_available():
            resize_png(source, target_width, target_height)
        shutil.copyfile(source, target)
        set_png_metadata(
            target,
            FIG_DPI,
            {
                "pz-mermaid-sha256": digest,
                "pz-mermaid-dpi": str(FIG_DPI),
            },
        )


# ---------------------------------------------------------------------------
# Резервный рендер Mermaid через PyQt6
# ---------------------------------------------------------------------------


@dataclass
class _Node:
    key: str
    label: str = ""
    kind: str = "box"
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    rank: int = 0
    order: int = 0
    lines: list[str] = field(default_factory=list)


@dataclass
class _Edge:
    src: str
    dst: str
    label: str = ""
    kind: str = "arrow"
    card_src: str = ""
    card_dst: str = ""


@dataclass
class _Graph:
    nodes: dict[str, _Node] = field(default_factory=dict)
    edges: list[_Edge] = field(default_factory=list)
    direction: str = "TB"
    family: str = "flowchart"
    width: float = 0.0
    height: float = 0.0
    star_parent: str = ""
    star_bus_x: float = 0.0


def _ensure_node(graph: _Graph, key: str, label: str = "", kind: str = "box") -> _Node:
    node = graph.nodes.get(key)
    if node is None:
        node = _Node(key=key, label=label or key, kind=kind, order=len(graph.nodes))
        graph.nodes[key] = node
    elif label:
        node.label = label
    if kind != "box":
        node.kind = kind
    return node


def _parse_endpoint(text: str) -> tuple[str, str, str]:
    text = text.strip()
    match = re.match(r"^([A-Za-z0-9_]+)\s*(.*)$", text)
    if not match:
        return "", "", "box"
    key, rest = match.group(1), match.group(2).strip()
    label = ""
    kind = "box"
    if rest.startswith("[") and rest.endswith("]"):
        inner = rest[1:-1].strip()
        if inner.startswith("(") and inner.endswith(")"):
            inner = inner[1:-1].strip()
            kind = "rounded"
        if inner.startswith('"') and inner.endswith('"') and len(inner) >= 2:
            inner = inner[1:-1]
        label = inner
        if rest.startswith("[(") and rest.endswith(")]"):
            kind = "cylinder"
    elif rest.startswith("(") and rest.endswith(")"):
        inner = rest[1:-1].strip()
        if inner.startswith('"') and inner.endswith('"'):
            inner = inner[1:-1]
        label = inner
        kind = "rounded"
    elif rest.startswith("{") and rest.endswith("}"):
        inner = rest[1:-1].strip()
        if inner.startswith('"') and inner.endswith('"'):
            inner = inner[1:-1]
        label = inner
        kind = "diamond"
    return key, label, kind


def _parse_mermaid_graph(source: str) -> _Graph:
    graph = _Graph()
    lines = [
        line.strip()
        for line in source.replace("\r\n", "\n").split("\n")
        if line.strip() and not line.strip().startswith("%%")
    ]
    if any(line.startswith("erDiagram") for line in lines):
        graph.family = "er"
        graph.direction = "LR"
        for line in lines:
            if line.startswith("erDiagram"):
                continue
            match = re.match(
                r"^([A-Za-z0-9_]+)\s+([|o{}]+)--([|o{}]+)\s+([A-Za-z0-9_]+)\s*:\s*\"?(.*?)\"?$",
                line,
            )
            if not match:
                continue
            left, card_left, card_right, right, label = match.groups()
            _ensure_node(graph, left, left, "entity")
            _ensure_node(graph, right, right, "entity")
            graph.edges.append(
                _Edge(left, right, label, "er", card_left, card_right)
            )
        return graph

    if any(line.startswith("stateDiagram") for line in lines):
        graph.family = "state"
        graph.direction = "TB"
        labels: dict[str, str] = {}
        for line in lines:
            if line.startswith("stateDiagram"):
                continue
            state = re.match(r'^state\s+"(.*)"\s+as\s+([A-Za-z0-9_]+)$', line)
            if state:
                labels[state.group(2)] = state.group(1)
                continue
            start = re.match(r"^\[\*\]\s*-->\s*([A-Za-z0-9_]+)\s*(?::\s*(.*))?$", line)
            if start:
                _ensure_node(graph, "__start__", "", "start")
                target = start.group(1)
                _ensure_node(graph, target, target)
                graph.edges.append(_Edge("__start__", target, start.group(2) or "", "state"))
                continue
            end = re.match(r"^([A-Za-z0-9_]+)\s*-->\s*\[\*\]\s*(?::\s*(.*))?$", line)
            if end:
                source_key = end.group(1)
                _ensure_node(graph, source_key, source_key)
                _ensure_node(graph, "__end__", "", "end")
                graph.edges.append(_Edge(source_key, "__end__", end.group(2) or "", "state"))
                continue
            transition = re.match(
                r"^([A-Za-z0-9_]+)\s*-->\s*([A-Za-z0-9_]+)\s*(?::\s*(.*))?$", line
            )
            if transition:
                source_key, target, label = transition.groups()
                _ensure_node(graph, source_key, source_key)
                _ensure_node(graph, target, target)
                graph.edges.append(_Edge(source_key, target, label or "", "state"))
        for key, label in labels.items():
            _ensure_node(graph, key, label)
        return graph

    graph.family = "flowchart"
    for line in lines:
        direction = re.match(r"^(?:flowchart|graph)\s+(TB|TD|BT|LR|RL)", line)
        if direction:
            graph.direction = "LR" if direction.group(1) in ("LR", "RL") else "TB"
            continue
        if line.startswith(("subgraph", "style ", "classDef ", "class ", "linkStyle ")) or line == "end":
            continue
        if line.startswith("direction "):
            continue
        edge = re.match(r"^(.+?)\s*(-->|==>|-\.->|~~~)\s*(.+?)(?:\s*:\s*(.+))?$", line)
        if edge:
            left_text, arrow, right_text, label = edge.groups()
            left_key, left_label, left_kind = _parse_endpoint(left_text)
            right_key, right_label, right_kind = _parse_endpoint(right_text)
            if not left_key or not right_key:
                continue
            if left_key == "[*]":
                left_key, left_kind = "__start__", "start"
            if right_key == "[*]":
                right_key, right_kind = "__end__", "end"
            _ensure_node(graph, left_key, left_label, left_kind)
            _ensure_node(graph, right_key, right_label, right_kind)
            graph.edges.append(_Edge(left_key, right_key, label or "", "arrow"))
            continue
        key, label, kind = _parse_endpoint(line)
        if key:
            _ensure_node(graph, key, label, kind)
    return graph


_UI_FONT_FAMILY: str | None = None


def _ui_font_family() -> str:
    """Возвращает семейство шрифта с кириллицей для offscreen-рендера."""
    global _UI_FONT_FAMILY
    if _UI_FONT_FAMILY:
        return _UI_FONT_FAMILY
    from PyQt6.QtGui import QFontDatabase

    candidates = (
        (Path(r"C:\Windows\Fonts\arial.ttf"), "Arial"),
        (Path(r"C:\Windows\Fonts\segoeui.ttf"), "Segoe UI"),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), "DejaVu Sans"),
        (
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
            "Liberation Sans",
        ),
    )
    for path, fallback in candidates:
        if not path.exists():
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            continue
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            _UI_FONT_FAMILY = families[0]
            return _UI_FONT_FAMILY
    _UI_FONT_FAMILY = "Arial"
    return _UI_FONT_FAMILY


def _wrap_label(label: str, font: object) -> list[str]:
    from PyQt6.QtGui import QFontMetricsF

    metrics = QFontMetricsF(font)
    result: list[str] = []
    for segment in re.split(r"<br\s*/?>", label):
        words = segment.split()
        if not words:
            result.append("")
            continue
        current = ""
        for word in words:
            candidate = (current + " " + word).strip()
            if not current or metrics.horizontalAdvance(candidate) <= 170:
                current = candidate
            else:
                result.append(current)
                current = word
        if current:
            result.append(current)
    return result or [""]


def _layout_graph(graph: _Graph) -> None:
    from PyQt6.QtGui import QFont, QFontMetricsF

    font = QFont(_ui_font_family())
    font.setPixelSize(14)
    metrics = QFontMetricsF(font)

    for node in graph.nodes.values():
        node.lines = _wrap_label(node.label, font)
        if node.kind in ("start", "end"):
            node.w = node.h = 22
            continue
        text_width = max((metrics.horizontalAdvance(line) for line in node.lines), default=70)
        node.w = max(90, min(230, text_width + 28))
        node.h = max(44, len(node.lines) * 20 + 24)

    keys = list(graph.nodes)
    indegree = {key: 0 for key in keys}
    for edge in graph.edges:
        if edge.src in indegree and edge.dst in indegree:
            indegree[edge.dst] += 1
    rank = {key: 0 for key in keys}
    queue = [key for key in keys if indegree[key] == 0]
    if not queue and keys:
        queue = [keys[0]]
    seen: set[str] = set()
    while queue:
        key = queue.pop(0)
        if key in seen:
            continue
        seen.add(key)
        for edge in graph.edges:
            if edge.src != key or edge.dst not in rank:
                continue
            rank[edge.dst] = max(rank[edge.dst], rank[key] + 1)
            indegree[edge.dst] -= 1
            if indegree[edge.dst] <= 0:
                queue.append(edge.dst)
    for key in keys:
        rank.setdefault(key, 0)
    for node in graph.nodes.values():
        node.rank = rank.get(node.key, 0)

    groups: dict[int, list[_Node]] = {}
    for node in sorted(graph.nodes.values(), key=lambda item: item.order):
        groups.setdefault(node.rank, []).append(node)

    # Упрощённая компоновка «звезды» для use-case-диаграммы.
    star_parent = None
    if graph.family == "flowchart":
        outgoing = {key: [] for key in graph.nodes}
        for edge in graph.edges:
            if edge.src in outgoing:
                outgoing[edge.src].append(edge.dst)
        for key, targets in outgoing.items():
            if len(targets) >= 6 and len(graph.edges) == len(targets):
                star_parent = key
                break
    if star_parent:
        graph.star_parent = star_parent
        _layout_star(graph, star_parent)
        return

    margin = 40.0
    gap = 55.0
    if graph.direction == "LR":
        group_widths = {
            rank_value: max((node.w for node in nodes), default=0)
            for rank_value, nodes in groups.items()
        }
        group_heights = {
            rank_value: sum(node.h for node in nodes) + gap * max(0, len(nodes) - 1)
            for rank_value, nodes in groups.items()
        }
        max_height = max(group_heights.values(), default=300.0)
        x = margin
        for rank_value in sorted(groups):
            nodes = groups[rank_value]
            column_height = group_heights[rank_value]
            y = margin + (max_height - column_height) / 2
            for node in nodes:
                node.x = x
                node.y = y
                y += node.h + gap
            x += group_widths[rank_value] + gap
        graph.width = x - gap + margin
        graph.height = max_height + margin * 2
    else:
        group_heights = {
            rank_value: max((node.h for node in nodes), default=0)
            for rank_value, nodes in groups.items()
        }
        row_widths = {
            rank_value: sum(node.w for node in nodes) + gap * max(0, len(nodes) - 1)
            for rank_value, nodes in groups.items()
        }
        max_width = max(row_widths.values(), default=500.0)
        y = margin
        for rank_value in sorted(groups):
            nodes = groups[rank_value]
            row_width = row_widths[rank_value]
            x = margin + (max_width - row_width) / 2
            for node in nodes:
                node.x = x
                node.y = y
                x += node.w + gap
            y += group_heights[rank_value] + gap
        graph.width = max_width + margin * 2
        graph.height = y - gap + margin


def _layout_star(graph: _Graph, parent_key: str) -> None:
    parent = graph.nodes[parent_key]
    children = [
        graph.nodes[edge.dst]
        for edge in graph.edges
        if edge.src == parent_key and edge.dst in graph.nodes
    ]
    margin = 40.0
    gap_x = 90.0
    gap_y = 24.0

    columns = [
        children[: (len(children) + 1) // 2],
        children[(len(children) + 1) // 2 :],
    ]
    columns = [column for column in columns if column]
    if not columns:
        graph.width = parent.w + margin * 2
        graph.height = parent.h + margin * 2
        parent.x = margin
        parent.y = margin
        return
    col_widths = [
        max((child.w for child in column), default=180.0) for column in columns
    ]
    col_heights = [
        sum(child.h for child in column) + gap_y * max(0, len(column) - 1)
        for column in columns
    ]
    content_height = max(col_heights, default=300.0)
    total_width = sum(col_widths) + gap_x * max(0, len(columns) - 1)

    graph.star_bus_x = margin + col_widths[0] + gap_x / 2
    parent.x = graph.star_bus_x - parent.w / 2
    parent.y = margin
    child_top = margin + parent.h + gap_y * 2.2
    x = margin
    for index, column in enumerate(columns):
        y = child_top + (content_height - col_heights[index]) / 2
        for child in column:
            child.x = x
            child.y = y
            y += child.h + gap_y
        x += col_widths[index] + gap_x
    graph.width = total_width + margin * 2
    graph.height = child_top + content_height + margin


def _clip_point(node: _Node, target_x: float, target_y: float) -> tuple[float, float]:
    cx = node.x + node.w / 2
    cy = node.y + node.h / 2
    dx = target_x - cx
    dy = target_y - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return cx, cy
    if node.kind in ("start", "end"):
        radius = node.w / 2
        length = (dx * dx + dy * dy) ** 0.5
        return cx + dx / length * radius, cy + dy / length * radius
    scale_x = (node.w / 2) / abs(dx) if abs(dx) > 1e-6 else float("inf")
    scale_y = (node.h / 2) / abs(dy) if abs(dy) > 1e-6 else float("inf")
    scale = min(scale_x, scale_y)
    return cx + dx * scale, cy + dy * scale


def _draw_arrow(painter: object, start: tuple[float, float], end: tuple[float, float], color: object) -> None:
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QPolygonF

    painter.drawLine(QPointF(*start), QPointF(*end))
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length = (dx * dx + dy * dy) ** 0.5
    if length < 1e-6:
        return
    ux, uy = dx / length, dy / length
    size = 8.0
    left = QPointF(end[0] - ux * size - uy * size * 0.45, end[1] - uy * size + ux * size * 0.45)
    right = QPointF(end[0] - ux * size + uy * size * 0.45, end[1] - uy * size - ux * size * 0.45)
    painter.setBrush(color)
    painter.drawPolygon(QPolygonF([QPointF(*end), left, right]))


def _erd_cardinality(token: str) -> str:
    token = token.replace(" ", "")
    if token in ("||", "|"):
        return "1"
    if token in ("o{", "|{", "}{"):
        return "N"
    if token in ("o|", "|o"):
        return "0..1"
    return "*"


def render_simple_mermaid(source: str, output: Path) -> None:
    """Резервная отрисовка схемы по узлам и связям без внешних сервисов."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import (
        QColor,
        QFont,
        QGuiApplication,
        QImage,
        QPainter,
        QPen,
    )

    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app
    graph = _parse_mermaid_graph(source)
    _layout_graph(graph)

    width = int(max(400, graph.width))
    height = int(max(300, graph.height))
    scale = 2
    image = QImage(width * scale, height * scale, QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.scale(scale, scale)

    edge_pen = QPen(QColor("#3F3F46"))
    edge_pen.setWidthF(1.4)
    text_color = QColor("#1F1F1F")
    box_fill = QColor("#F7F4FC")
    box_pen = QPen(QColor("#7E5BB5"))
    box_pen.setWidthF(1.5)

    label_font = QFont(_ui_font_family())
    label_font.setPixelSize(13)
    card_font = QFont(_ui_font_family())
    card_font.setPixelSize(11)
    card_font.setBold(True)

    painter.setFont(label_font)
    for edge in graph.edges:
        source_node = graph.nodes.get(edge.src)
        target_node = graph.nodes.get(edge.dst)
        if source_node is None or target_node is None or edge.kind == "invisible":
            continue
        source_center = (source_node.x + source_node.w / 2, source_node.y + source_node.h / 2)
        target_center = (target_node.x + target_node.w / 2, target_node.y + target_node.h / 2)
        start = _clip_point(source_node, *target_center)
        end = _clip_point(target_node, *source_center)
        painter.setPen(edge_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        outdegree = sum(1 for item in graph.edges if item.src == edge.src)
        if graph.star_parent == edge.src:
            bus_x = graph.star_bus_x
            source_y = source_node.y + source_node.h
            target_y = target_node.y + target_node.h / 2
            painter.drawLine(QPointF(bus_x, source_y), QPointF(bus_x, target_y))
            if target_node.x + target_node.w <= bus_x + 1:
                end_x = target_node.x + target_node.w
                _draw_arrow(
                    painter,
                    (bus_x, target_y),
                    (end_x, target_y),
                    QColor("#3F3F46"),
                )
                label_x = (bus_x + end_x) / 2
            else:
                end_x = target_node.x
                _draw_arrow(
                    painter,
                    (bus_x, target_y),
                    (end_x, target_y),
                    QColor("#3F3F46"),
                )
                label_x = (bus_x + end_x) / 2
            if edge.label:
                painter.setFont(label_font)
                text_width = painter.fontMetrics().horizontalAdvance(edge.label)
                rect = QRectF(label_x - text_width / 2 - 4, target_y - 24, text_width + 8, 20)
                painter.fillRect(rect, QColor("white"))
                painter.setPen(QPen(text_color))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, edge.label)
            continue
        if (
            edge.kind == "arrow"
            and outdegree >= 6
            and target_node.x > source_node.x + source_node.w + 10
        ):
            bus_x = source_node.x + source_node.w + 22
            source_y = source_node.y + source_node.h / 2
            target_y = target_node.y + target_node.h / 2
            painter.drawLine(
                QPointF(source_node.x + source_node.w, source_y),
                QPointF(bus_x, source_y),
            )
            painter.drawLine(QPointF(bus_x, source_y), QPointF(bus_x, target_y))
            _draw_arrow(
                painter,
                (bus_x, target_y),
                (target_node.x, target_y),
                QColor("#3F3F46"),
            )
            if edge.label:
                painter.setFont(label_font)
                text_width = painter.fontMetrics().horizontalAdvance(edge.label)
                rect = QRectF(
                    bus_x + 6,
                    target_y - 11,
                    text_width + 8,
                    20,
                )
                painter.fillRect(rect, QColor("white"))
                painter.setPen(QPen(text_color))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, edge.label)
            continue
        if edge.kind == "er":
            painter.drawLine(QPointF(*start), QPointF(*end))
            mid_x = (start[0] + end[0]) / 2
            mid_y = (start[1] + end[1]) / 2
            painter.setFont(card_font)
            painter.setPen(QPen(QColor("#333333")))
            painter.drawText(QPointF(start[0] + 4, start[1] - 4), _erd_cardinality(edge.card_src))
            painter.drawText(QPointF(end[0] - 18, end[1] - 4), _erd_cardinality(edge.card_dst))
            if edge.label:
                painter.setFont(label_font)
                text_width = painter.fontMetrics().horizontalAdvance(edge.label)
                rect = QRectF(mid_x - text_width / 2 - 4, mid_y - 11, text_width + 8, 20)
                painter.fillRect(rect, QColor("white"))
                painter.setPen(QPen(text_color))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, edge.label)
        else:
            _draw_arrow(painter, start, end, QColor("#3F3F46"))
            if edge.label:
                mid_x = (start[0] + end[0]) / 2
                mid_y = (start[1] + end[1]) / 2
                painter.setFont(label_font)
                text_width = painter.fontMetrics().horizontalAdvance(edge.label)
                rect = QRectF(mid_x - text_width / 2 - 4, mid_y - 11, text_width + 8, 20)
                painter.fillRect(rect, QColor("white"))
                painter.setPen(QPen(text_color))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, edge.label)

    for node in graph.nodes.values():
        painter.setFont(label_font)
        if node.kind == "start":
            painter.setPen(QPen(QColor("#222222"), 1.5))
            painter.setBrush(QColor("#222222"))
            painter.drawEllipse(QRectF(node.x, node.y, node.w, node.h))
            continue
        if node.kind == "end":
            painter.setPen(QPen(QColor("#222222"), 1.5))
            painter.setBrush(QColor("white"))
            painter.drawEllipse(QRectF(node.x, node.y, node.w, node.h))
            painter.setBrush(QColor("#222222"))
            painter.drawEllipse(
                QRectF(node.x + 5, node.y + 5, node.w - 10, node.h - 10)
            )
            continue
        if node.kind == "entity":
            painter.setPen(box_pen)
            painter.setBrush(QColor("white"))
            painter.drawRect(QRectF(node.x, node.y, node.w, node.h))
        elif node.kind == "cylinder":
            painter.setPen(box_pen)
            painter.setBrush(box_fill)
            painter.drawRect(QRectF(node.x, node.y + 6, node.w, node.h - 12))
            painter.drawEllipse(QRectF(node.x, node.y, node.w, 14))
            painter.drawEllipse(QRectF(node.x, node.y + node.h - 14, node.w, 14))
        elif node.kind == "diamond":
            painter.setPen(box_pen)
            painter.setBrush(box_fill)
            center_x = node.x + node.w / 2
            center_y = node.y + node.h / 2
            polygon = [
                QPointF(center_x, node.y),
                QPointF(node.x + node.w, center_y),
                QPointF(center_x, node.y + node.h),
                QPointF(node.x, center_y),
            ]
            painter.drawPolygon(polygon)
        else:
            painter.setPen(box_pen)
            painter.setBrush(box_fill)
            painter.drawRoundedRect(QRectF(node.x, node.y, node.w, node.h), 7, 7)
        painter.setPen(QPen(text_color))
        text_rect = QRectF(node.x + 7, node.y + 5, node.w - 14, node.h - 10)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            "\n".join(node.lines),
        )

    painter.end()
    if not image.save(str(output), "PNG"):
        raise BuildError("PyQt6 не смог сохранить PNG")


# ---------------------------------------------------------------------------
# DOCX: шрифты, стили, поля
# ---------------------------------------------------------------------------


def _set_rfonts(rpr: object, name: str) -> None:
    rfonts = rpr.get_or_add_rFonts()
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(attr)) is not None:
            del rfonts.attrib[qn(attr)]
    rfonts.set(qn("w:ascii"), name)
    rfonts.set(qn("w:hAnsi"), name)
    rfonts.set(qn("w:eastAsia"), name)
    rfonts.set(qn("w:cs"), name)


def set_run_font(
    run: object,
    name: str = BODY_FONT,
    size: float = BODY_SIZE,
    *,
    bold: bool | None = None,
    italic: bool | None = None,
    color: RGBColor | None = None,
) -> None:
    run.font.name = name
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    _set_rfonts(run._element.get_or_add_rPr(), name)


def _set_style_font(
    style: object,
    name: str,
    size: float,
    *,
    bold: bool | None = None,
    italic: bool | None = None,
) -> None:
    style.font.name = name
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor(0, 0, 0)
    if bold is not None:
        style.font.bold = bold
    if italic is not None:
        style.font.italic = italic
    _set_rfonts(style.element.get_or_add_rPr(), name)


def clear_paragraph(paragraph: object) -> None:
    for child in list(paragraph._p):
        if child.tag == qn("w:pPr"):
            continue
        paragraph._p.remove(child)


_SANITIZE_ACTIVE = False
_SANITIZE_COUNTS: dict[str, int] = {}
FORBIDDEN_CHARS = {
    "\u2014": "-",   # em dash
    "\u2013": "-",   # en dash
    "\u2192": "->",  # right arrow
    "\u2190": "<-",  # left arrow
    "\u21d2": "=>",  # right double arrow
    "\u21d0": "<=",  # left double arrow
    "\u2194": "<->", # left right arrow
    "\u21d4": "<=>", # left right double arrow
    "\u2191": "^",   # up arrow
    "\u2193": "v",   # down arrow
    "\u21a6": "->",  # maps to
    "\u27f6": "->",  # long right arrow
    "\u27f5": "<-",  # long left arrow
}


def _sanitize_text(value: str) -> str:
    if not _SANITIZE_ACTIVE:
        return value
    for char, replacement in FORBIDDEN_CHARS.items():
        count = value.count(char)
        if count:
            _SANITIZE_COUNTS[char] = _SANITIZE_COUNTS.get(char, 0) + count
            value = value.replace(char, replacement)
    return value


def add_text_run(
    paragraph: object,
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    name: str = BODY_FONT,
    size: float = BODY_SIZE,
) -> object:
    run = paragraph.add_run(_sanitize_text(text))
    set_run_font(run, name, size, bold=bold, italic=italic, color=RGBColor(0, 0, 0))
    return run


INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def add_inline(
    paragraph: object,
    text: str,
    *,
    size: float = BODY_SIZE,
    code_size: float | None = None,
) -> None:
    if code_size is None:
        code_size = max(9.0, size - 1.5)
    position = 0
    for match in INLINE_RE.finditer(text):
        if match.start() > position:
            add_text_run(paragraph, text[position : match.start()], size=size)
        token = match.group(0)
        if token.startswith("**"):
            add_text_run(paragraph, token[2:-2], bold=True, size=size)
        else:
            add_text_run(paragraph, token[1:-1], name=CODE_FONT, size=code_size)
        position = match.end()
    if position < len(text):
        add_text_run(paragraph, text[position:], size=size)


def _add_field(
    paragraph: object,
    instruction: str,
    placeholder: str,
    *,
    size: float,
    bold: bool = False,
    color: RGBColor | None = None,
) -> None:
    begin_run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    begin.set(qn("w:dirty"), "true")
    begin_run._r.append(begin)

    instr_run = paragraph.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {instruction} "
    instr_run._r.append(instr)

    separate_run = paragraph.add_run()
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    separate_run._r.append(separate)

    placeholder_run = paragraph.add_run(placeholder)
    set_run_font(placeholder_run, BODY_FONT, size, bold=bold, color=color)

    end_run = paragraph.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    end_run._r.append(end)


def _set_outline_level(style: object, level: int) -> None:
    p_pr = style.element.get_or_add_pPr()
    existing = p_pr.find(qn("w:outlineLvl"))
    if existing is not None:
        p_pr.remove(existing)
    outline = OxmlElement("w:outlineLvl")
    outline.set(qn("w:val"), str(level))
    p_pr.insert_element_before(
        outline,
        "w:divId",
        "w:cnfStyle",
        "w:rPr",
        "w:sectPr",
        "w:pPrChange",
    )


def configure_styles(document: Document) -> None:
    styles = document.styles

    normal = styles["Normal"]
    _set_style_font(normal, BODY_FONT, BODY_SIZE)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    normal.paragraph_format.line_spacing = 1.2
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.first_line_indent = Cm(0)
    normal.paragraph_format.left_indent = Cm(0)
    normal.paragraph_format.widow_control = True

    heading1 = styles["Heading 1"]
    _set_style_font(heading1, BODY_FONT, BODY_SIZE, bold=True)
    heading1.font.italic = False
    heading1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    heading1.paragraph_format.first_line_indent = Cm(1.5)
    heading1.paragraph_format.left_indent = Cm(0)
    heading1.paragraph_format.line_spacing = 1.2
    heading1.paragraph_format.space_before = Pt(0)
    heading1.paragraph_format.space_after = Pt(39)
    heading1.paragraph_format.keep_with_next = True
    heading1.paragraph_format.page_break_before = False
    _set_outline_level(heading1, 0)

    heading2 = styles["Heading 2"]
    _set_style_font(heading2, BODY_FONT, BODY_SIZE, bold=True)
    heading2.font.italic = False
    heading2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    heading2.paragraph_format.first_line_indent = Cm(1.5)
    heading2.paragraph_format.left_indent = Cm(0)
    heading2.paragraph_format.line_spacing = 1.2
    heading2.paragraph_format.space_before = Pt(0)
    heading2.paragraph_format.space_after = Pt(39)
    heading2.paragraph_format.keep_with_next = True
    heading2.paragraph_format.page_break_before = False
    _set_outline_level(heading2, 1)

    heading3 = styles["Heading 3"]
    _set_style_font(heading3, BODY_FONT, BODY_SIZE, bold=True)
    heading3.font.italic = False
    heading3.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    heading3.paragraph_format.first_line_indent = Cm(1.5)
    heading3.paragraph_format.left_indent = Cm(0)
    heading3.paragraph_format.line_spacing = 1.2
    heading3.paragraph_format.space_before = Pt(0)
    heading3.paragraph_format.space_after = Pt(39)
    heading3.paragraph_format.keep_with_next = True
    heading3.paragraph_format.page_break_before = False
    _set_outline_level(heading3, 2)

    title = styles["Title"]
    _set_style_font(title, BODY_FONT, 16.0, bold=True)
    title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.first_line_indent = Cm(0)
    title.paragraph_format.left_indent = Cm(0)
    title.paragraph_format.line_spacing = 1.0
    title.paragraph_format.space_before = Pt(40)
    title.paragraph_format.space_after = Pt(0)

    caption = styles["Caption"]
    _set_style_font(caption, BODY_FONT, BODY_SIZE, bold=False)
    caption.font.italic = False
    caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.first_line_indent = Cm(0)
    caption.paragraph_format.left_indent = Cm(0)
    caption.paragraph_format.line_spacing = 1.2
    caption.paragraph_format.space_before = Pt(0)
    caption.paragraph_format.space_after = Pt(0)

    code = styles.add_style("Code Block", WD_STYLE_TYPE.PARAGRAPH)
    code.base_style = normal
    _set_style_font(code, CODE_FONT, CODE_SIZE, bold=False)
    code.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    code.paragraph_format.first_line_indent = Cm(1.5)
    code.paragraph_format.left_indent = Cm(0)
    code.paragraph_format.line_spacing = 1.4
    code.paragraph_format.space_before = Pt(0)
    code.paragraph_format.space_after = Pt(0)

    table_text = styles.add_style("Table Text", WD_STYLE_TYPE.PARAGRAPH)
    table_text.base_style = normal
    _set_style_font(table_text, BODY_FONT, BODY_SIZE, bold=False)
    table_text.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    table_text.paragraph_format.first_line_indent = Cm(0)
    table_text.paragraph_format.left_indent = Cm(0)
    table_text.paragraph_format.line_spacing = 1.0
    table_text.paragraph_format.space_before = Pt(0)
    table_text.paragraph_format.space_after = Pt(0)

    toc_title = styles.add_style("TOC Title", WD_STYLE_TYPE.PARAGRAPH)
    toc_title.base_style = normal
    _set_style_font(toc_title, BODY_FONT, BODY_SIZE, bold=True)
    toc_title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    toc_title.paragraph_format.first_line_indent = Cm(0)
    toc_title.paragraph_format.left_indent = Cm(0)
    toc_title.paragraph_format.line_spacing = 1.2
    toc_title.paragraph_format.space_before = Pt(0)
    toc_title.paragraph_format.space_after = Pt(12)

    for name, left_indent in (
        ("TOC 1", None),
        ("TOC 2", Twips(260)),
    ):
        toc = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        toc.base_style = normal
        _set_style_font(toc, BODY_FONT, BODY_SIZE, bold=False)
        toc.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        toc.paragraph_format.first_line_indent = Cm(0)
        toc.paragraph_format.left_indent = (
            left_indent if left_indent is not None else Cm(0)
        )
        toc.paragraph_format.line_spacing = 1.2
        toc.paragraph_format.space_before = Pt(0)
        toc.paragraph_format.space_after = Pt(5)
        toc.paragraph_format.tab_stops.add_tab_stop(
            Twips(9798), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS
        )

    for name in ("Header", "Footer"):
        try:
            hf_style = styles[name]
        except KeyError:
            continue
        _set_style_font(hf_style, BODY_FONT, BODY_SIZE)
        hf_style.paragraph_format.tab_stops.clear_all()
        hf_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        hf_style.paragraph_format.first_line_indent = Cm(0)
        hf_style.paragraph_format.left_indent = Cm(0)
        hf_style.paragraph_format.line_spacing = 1.0
        hf_style.paragraph_format.space_before = Pt(0)
        hf_style.paragraph_format.space_after = Pt(0)


# ---------------------------------------------------------------------------
# DOCX: страница, рамка, основная надпись
# ---------------------------------------------------------------------------

VML_NS = (
    'xmlns:v="urn:schemas-microsoft-com:vml" '
    'xmlns:o="urn:schemas-microsoft-com:office:office" '
    'xmlns:w10="urn:schemas-microsoft-com:office:word" '
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
)
VML_SHAPETYPE = (
    '<v:shapetype id="_x0000_t202" coordsize="21600,21600" o:spt="202" '
    'path="m,l,21600r21600,l21600,xe">'
    '<v:stroke joinstyle="miter"/>'
    '<v:path gradientshapeok="t" o:connecttype="rect"/>'
    "</v:shapetype>"
)


def _fmt_pt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _set_page_number_start(section: object, start: int | None) -> None:
    sect_pr = section._sectPr
    existing = sect_pr.find(qn("w:pgNumType"))
    if existing is not None:
        sect_pr.remove(existing)
    if start is None:
        return
    pg_num = OxmlElement("w:pgNumType")
    pg_num.set(qn("w:start"), str(start))
    pg_mar = sect_pr.find(qn("w:pgMar"))
    if pg_mar is not None:
        pg_mar.addnext(pg_num)
    else:
        sect_pr.append(pg_num)


def setup_section(section: object) -> None:
    section.page_width = Twips(PAGE_WIDTH)
    section.page_height = Twips(PAGE_HEIGHT)
    section.top_margin = Twips(PAGE_MARGIN_TOP)
    section.right_margin = Twips(PAGE_MARGIN_RIGHT)
    section.bottom_margin = Twips(PAGE_MARGIN_BOTTOM)
    section.left_margin = Twips(PAGE_MARGIN_LEFT)
    section.header_distance = Twips(PAGE_HEADER_DISTANCE)
    section.footer_distance = Twips(PAGE_FOOTER_DISTANCE)
    section.gutter = Twips(0)
    sect_pr = section._sectPr
    # В эталоне рамка нарисована фигурами VML в колонтитулах, а не pgBorders.
    existing = sect_pr.find(qn("w:pgBorders"))
    if existing is not None:
        sect_pr.remove(existing)
    if sect_pr.find(qn("w:docGrid")) is None:
        doc_grid = OxmlElement("w:docGrid")
        doc_grid.set(qn("w:linePitch"), "360")
        sect_pr.append(doc_grid)


def _vml_position(x: float, y: float, width: float, height: float, anchor: str) -> str:
    return (
        f"position:absolute;margin-left:{_fmt_pt(x)}pt;margin-top:{_fmt_pt(y)}pt;"
        f"width:{_fmt_pt(width)}pt;height:{_fmt_pt(height)}pt;z-index:251600000;"
        "visibility:visible;mso-wrap-style:square;"
        "mso-position-horizontal:absolute;mso-position-horizontal-relative:page;"
        "mso-position-vertical:absolute;mso-position-vertical-relative:page;"
        f"v-text-anchor:{anchor}"
    )


def _textbox_paragraph(text: str, *, font: str, size: float, italic: bool, align: str) -> str:
    r_pr = (
        f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>'
        f"{'<w:i/>' if italic else ''}"
        f'<w:sz w:val="{int(round(size * 2))}"/>'
        f'<w:szCs w:val="{int(round(size * 2))}"/></w:rPr>'
    )
    return (
        f'<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" '
        f'w:lineRule="auto"/><w:jc w:val="{align}"/>{r_pr}</w:pPr>'
        f'<w:r>{r_pr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
    )


def _textbox_field(field: str, *, font: str, size: float, align: str) -> str:
    r_pr = (
        f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>'
        f'<w:sz w:val="{int(round(size * 2))}"/>'
        f'<w:szCs w:val="{int(round(size * 2))}"/></w:rPr>'
    )
    return (
        f'<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" '
        f'w:lineRule="auto"/><w:jc w:val="{align}"/>{r_pr}</w:pPr>'
        f'<w:r>{r_pr}<w:fldChar w:fldCharType="begin"/></w:r>'
        f'<w:r>{r_pr}<w:instrText xml:space="preserve"> {field} </w:instrText></w:r>'
        f'<w:r>{r_pr}<w:fldChar w:fldCharType="separate"/></w:r>'
        f'<w:r>{r_pr}<w:t>1</w:t></w:r>'
        f'<w:r>{r_pr}<w:fldChar w:fldCharType="end"/></w:r></w:p>'
    )


def _vml_textbox(
    paragraphs: list[str | tuple[str, str]],
    *,
    font: str = "Arial",
    size: float = 8.0,
    italic: bool = False,
    align: str = "center",
) -> str:
    content: list[str] = []
    for item in paragraphs:
        if isinstance(item, tuple) and item[0] == "field":
            content.append(_textbox_field(item[1], font=font, size=size, align=align))
        else:
            content.append(
                _textbox_paragraph(
                    str(item), font=font, size=size, italic=italic, align=align
                )
            )
    return (
        '<v:textbox inset="1pt,1pt,1pt,1pt"><w:txbxContent>'
        + "".join(content)
        + "</w:txbxContent></v:textbox>"
    )


def _vml_line(x1: float, y1: float, x2: float, y2: float, weight: float = 2.0) -> str:
    return (
        f'<v:line from="{_fmt_pt(x1)}pt,{_fmt_pt(y1)}pt" '
        f'to="{_fmt_pt(x2)}pt,{_fmt_pt(y2)}pt" '
        'style="position:absolute;z-index:251600000;visibility:visible;'
        'mso-position-horizontal:absolute;mso-position-horizontal-relative:page;'
        'mso-position-vertical:absolute;mso-position-vertical-relative:page" '
        f'strokeweight="{_fmt_pt(weight)}pt"/>'
    )


def _vml_rect(
    x: float,
    y: float,
    width: float,
    height: float,
    *,
    weight: float = 1.0,
    stroked: bool = False,
    paragraphs: list[str | tuple[str, str]] | None = None,
    font: str = "Arial",
    size: float = 8.0,
    italic: bool = False,
    align: str = "center",
    anchor: str = "middle",
) -> str:
    textbox = ""
    if paragraphs is not None:
        textbox = _vml_textbox(
            paragraphs, font=font, size=size, italic=italic, align=align
        )
    return (
        f'<v:rect style="{_vml_position(x, y, width, height, anchor)}" '
        f'filled="f" stroked="{"t" if stroked else "f"}" '
        f'strokeweight="{_fmt_pt(weight)}pt">{textbox}</v:rect>'
    )


def _add_vml_shapes(paragraph: object, fragments: list[str]) -> None:
    for index, fragment in enumerate(fragments):
        inner = (VML_SHAPETYPE if index == 0 else "") + fragment
        pict = parse_xml(f"<w:pict {VML_NS}>{inner}</w:pict>")
        run = paragraph.add_run()
        run._r.get_or_add_rPr().append(OxmlElement("w:noProof"))
        run._r.append(pict)


def _format_hf_paragraph(paragraph: object) -> None:
    paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.tab_stops.clear_all()


def _stamp_header_fragments() -> list[str]:
    """Верхняя часть надписи формы 2а, как в эталоне: поле кода и подписи."""
    return [
        _vml_line(56.5, 811.65, 241.45, 811.7, 2.0),
        _vml_rect(
            243.1,
            787.9,
            302.1,
            38.3,
            paragraphs=[""],
            font="Arial",
            size=20.0,
            italic=True,
            align="left",
            anchor="top",
        ),
        _vml_rect(
            56.5,
            812.7,
            38.0,
            19.1,
            paragraphs=["Изм"],
            align="left",
            anchor="top",
        ),
        _vml_rect(
            105.7,
            812.7,
            53.8,
            19.1,
            paragraphs=["№ докум."],
            align="left",
            anchor="top",
        ),
        _vml_rect(
            170.7,
            812.7,
            38.0,
            19.1,
            paragraphs=["Подп."],
            align="left",
            anchor="top",
        ),
    ]


def _stamp_2a_fragments() -> list[str]:
    """Форма 2а: основная надпись на последующих листах (15 мм)."""
    left = STAMP_2A_LEFT
    right = STAMP_2A_RIGHT
    top = STAMP_2A_TOP
    middle = STAMP_2A_MIDDLE
    bottom = STAMP_2A_BOTTOM
    columns = STAMP_2A_COLUMNS
    fragments = [
        _vml_line(left, top, right, top, 2.0),
        _vml_line(left, middle, columns[5], middle, 1.0),
        _vml_line(columns[6], middle + 5.75, right, middle + 5.75, 2.0),
    ]
    for x in columns[1:7]:
        fragments.append(_vml_line(x, top, x, bottom, 2.0))
    fragments.extend(
        [
            _vml_rect(
                77.3,
                813.0,
                38.2,
                19.1,
                paragraphs=["Лист"],
                align="left",
                anchor="top",
            ),
            _vml_rect(
                214.25,
                813.0,
                38.2,
                19.1,
                paragraphs=["Дата"],
                align="left",
                anchor="top",
            ),
            _vml_rect(
                548.75,
                786.75,
                31.0,
                13.6,
                paragraphs=["Лист"],
                align="left",
                anchor="top",
            ),
            _vml_rect(
                549.75,
                806.25,
                28.35,
                18.65,
                paragraphs=[("field", "PAGE")],
                font=BODY_FONT,
                size=BODY_SIZE,
                align="left",
                anchor="top",
            ),
        ]
    )
    return fragments


def _stamp_2_fragments(title: TitleInfo) -> list[str]:
    """Форма 2: основная надпись первого листа (40 мм)."""
    left = STAMP_2_LEFT
    right = STAMP_2_RIGHT
    top = STAMP_2_TOP
    bottom = STAMP_2_BOTTOM
    left_end = STAMP_2_LEFT_BLOCK_END
    columns = STAMP_2_COLUMNS
    rows = STAMP_2_ROWS

    fragments = [
        _vml_line(left, top, right, top, 1.5),
        _vml_line(columns[1], rows[0] + 0.65, columns[1], rows[3], 2.0),
        _vml_line(columns[2], rows[0] + 0.65, columns[2], bottom, 2.0),
        _vml_line(columns[3], rows[0] + 0.65, columns[3], bottom, 2.0),
        _vml_line(columns[4], rows[0] + 0.65, columns[4], bottom, 2.0),
        _vml_line(left_end, rows[0] + 0.65, left_end, bottom, 2.0),
    ]
    for index, weight in ((1, 1.0), (2, 2.0), (3, 2.0), (4, 1.0), (5, 1.0), (6, 1.0), (7, 1.0)):
        line_right = right if index == 3 else left_end
        fragments.append(_vml_line(left, rows[index], line_right, rows[index], weight))

    right_left = STAMP_2_RIGHT_BLOCK_LEFT
    right_rows = STAMP_2_ROWS_RIGHT
    fragments.extend(
        [
            _vml_line(right_left, right_rows[0] + 0.65, right_left, bottom, 2.0),
            _vml_line(right_left - 0.5, right_rows[1], right, right_rows[1], 2.0),
            _vml_line(right_left - 0.5, right_rows[2], right, right_rows[2], 2.0),
            _vml_line(481.35, right_rows[0], 481.35, 790.3, 2.0),
            _vml_line(524.75, right_rows[0], 524.75, 790.3, 2.0),
            _vml_line(453.0, right_rows[1], 453.0, right_rows[2], 1.0),
            _vml_line(467.15, right_rows[1], 467.15, right_rows[2], 1.0),
        ]
    )

    labels = ("Изм", "Лист", "№ докум.", "Подп.", "Дата")
    for index, label in enumerate(labels):
        fragments.append(
            _vml_rect(
                columns[index],
                rows[2],
                columns[index + 1] - columns[index],
                rows[3] - rows[2],
                paragraphs=[label],
            )
        )
    role_labels = ("Разраб.", "Проверил", "Н. контр.", "Утв.")
    role_boxes = ((60.25, 47.35), (60.25, 50.45), (54.1, 59.25), (54.2, 59.25))
    role_rows = (3, 4, 6, 7)
    for index, label in enumerate(role_labels):
        x, width = role_boxes[index]
        row_index = role_rows[index]
        fragments.append(
            _vml_rect(
                x,
                rows[row_index],
                width,
                rows[row_index + 1] - rows[row_index],
                paragraphs=[label],
                align="left",
            )
        )

    author = _short_name(title.author)
    supervisor = _short_name(_supervisor_name(title.supervisor))
    fragments.append(
        _vml_rect(
            columns[2],
            rows[3],
            left_end - columns[2],
            rows[4] - rows[3],
            paragraphs=[author],
            align="left",
        )
    )
    fragments.append(
        _vml_rect(
            columns[2],
            rows[4],
            left_end - columns[2],
            rows[5] - rows[4],
            paragraphs=[supervisor],
            align="left",
        )
    )

    fragments.append(
        _vml_rect(
            248.45,
            756.7,
            188.5,
            62.65,
            weight=1.5,
            stroked=True,
            paragraphs=["Пояснительная записка", title.theme],
            font="Arial",
            size=BODY_SIZE,
            align="left",
            anchor="top",
        )
    )
    fragments.extend(
        [
            _vml_rect(
                438.9,
                right_rows[0],
                481.35 - 438.9,
                right_rows[1] - right_rows[0],
                paragraphs=["Лит"],
            ),
            _vml_rect(
                481.35,
                right_rows[0],
                524.75 - 481.35,
                right_rows[1] - right_rows[0],
                paragraphs=["Лист"],
            ),
            _vml_rect(
                524.75,
                right_rows[0],
                right - 524.75,
                right_rows[1] - right_rows[0],
                paragraphs=["Листов"],
            ),
            _vml_rect(
                481.35,
                right_rows[1],
                524.75 - 481.35,
                right_rows[2] - right_rows[1],
                paragraphs=[("field", "PAGE")],
                font=BODY_FONT,
                size=BODY_SIZE,
            ),
            _vml_rect(
                524.75,
                right_rows[1],
                right - 524.75,
                right_rows[2] - right_rows[1],
                paragraphs=[("field", "NUMPAGES")],
                font=BODY_FONT,
                size=BODY_SIZE,
            ),
            _vml_rect(
                438.9,
                right_rows[2],
                right - 438.9,
                bottom - right_rows[2],
                paragraphs=[_university_short(title.university)],
                size=BODY_SIZE,
                italic=True,
            ),
        ]
    )
    return fragments


def _supervisor_name(value: str) -> str:
    return re.sub(r"^\s*Руководитель\s*:\s*", "", value, flags=re.IGNORECASE).strip()


def _short_name(value: str) -> str:
    if "[" in value or "]" in value:
        return value
    parts = value.split()
    if len(parts) < 2:
        return value
    initials = "".join(part[0] + "." for part in parts[1:] if part)
    return f"{parts[0]} {initials}"


def _university_short(value: str) -> str:
    match = re.search(r"«([^»]+)»", value)
    if match:
        return match.group(1)
    if "БРЕСТСКИЙ" in value.upper() and "ТЕХНИЧЕСКИЙ" in value.upper():
        return "БрГТУ"
    words = [word for word in value.split() if word]
    if not words:
        return value
    return "".join(word[0] for word in words)


def setup_headers_and_footers(section: object, title: TitleInfo) -> None:
    section.different_first_page_header_footer = True
    for header, frame, extra in (
        (section.header, FRAME_DEFAULT, _stamp_header_fragments()),
        (section.first_page_header, FRAME_FIRST_PAGE, []),
    ):
        header.is_linked_to_previous = False
        paragraph = header.paragraphs[0]
        clear_paragraph(paragraph)
        _format_hf_paragraph(paragraph)
        _add_vml_shapes(
            paragraph, [_vml_rect(*frame, weight=2.0, stroked=True)] + extra
        )

    for footer, fragments in (
        (section.footer, _stamp_2a_fragments()),
        (section.first_page_footer, _stamp_2_fragments(title)),
    ):
        footer.is_linked_to_previous = False
        paragraph = footer.paragraphs[0]
        clear_paragraph(paragraph)
        _format_hf_paragraph(paragraph)
        _add_vml_shapes(paragraph, fragments)


def enable_field_updates(document: Document) -> None:
    settings = document.settings.element
    existing = settings.find(qn("w:updateFields"))
    if existing is None:
        existing = OxmlElement("w:updateFields")
        settings.append(existing)
    existing.set(qn("w:val"), "true")


# ---------------------------------------------------------------------------
# DOCX: титул и содержание
# ---------------------------------------------------------------------------


def _add_centered(
    document: Document,
    text: str,
    *,
    size: float,
    bold: bool = False,
    space_before: float = 0,
    space_after: float = 0,
    line_spacing: float = 1.0,
) -> object:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.paragraph_format.line_spacing = line_spacing
    paragraph.paragraph_format.space_before = Pt(space_before)
    paragraph.paragraph_format.space_after = Pt(space_after)
    add_text_run(paragraph, text, bold=bold, size=size)
    return paragraph


def add_title_page(document: Document, title: TitleInfo) -> None:
    _add_centered(document, title.university, size=BODY_SIZE, bold=True, space_after=6)
    _add_centered(document, title.department, size=BODY_SIZE, space_after=60)
    _add_centered(
        document,
        "ПОЯСНИТЕЛЬНАЯ ЗАПИСКА",
        size=16.0,
        bold=True,
        space_before=40,
        space_after=0,
    )
    work_type = title.work_type.strip()
    if work_type.upper() == "КУРСОВАЯ РАБОТА":
        subtitle = "к курсовой работе"
    else:
        subtitle = "к " + work_type.lower()
    _add_centered(document, subtitle, size=BODY_SIZE, space_after=60)
    _add_centered(
        document,
        f"Тема: {title.theme}",
        size=14.0,
        bold=True,
        space_after=80,
    )

    for text, space_after in (
        (f"Выполнила: {title.author}", 8),
        (f"Группа: {title.group}", 8),
        (title.supervisor, 120),
    ):
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.left_indent = Cm(0)
        paragraph.paragraph_format.line_spacing = 1.0
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(space_after)
        add_text_run(paragraph, text, size=BODY_SIZE)

    _add_centered(
        document,
        f"{title.city} {title.year}",
        size=BODY_SIZE,
        space_after=0,
    )


def add_toc(document: Document) -> None:
    title = document.add_paragraph(style="TOC Title")
    add_text_run(title, "СОДЕРЖАНИЕ", bold=True, size=BODY_SIZE)

    field_paragraph = document.add_paragraph(style="TOC 1")
    _add_field(
        field_paragraph,
        'TOC \\o "1-3" \\h \\z \\u',
        "",
        size=BODY_SIZE,
    )


# ---------------------------------------------------------------------------
# DOCX: основной поток
# ---------------------------------------------------------------------------


def _add_page_break(document: Document) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.left_indent = Cm(0)
    run = paragraph.add_run()
    br = OxmlElement("w:br")
    br.set(qn("w:type"), "page")
    run._r.append(br)


def _normalize_heading(text: str) -> str:
    text = re.sub(r"^(\d+(?:\.\d+)*)\.\s+", r"\1 ", text)
    return re.sub(r"^([А-ЯЁ]\.\d+(?:\.\d+)*)\.\s+", r"\1 ", text)


def add_heading(document: Document, text: str, level: int) -> None:
    if level == 1:
        _add_page_break(document)
    style = {1: "Heading 1", 2: "Heading 2"}.get(level, "Heading 3")
    paragraph = document.add_paragraph(style=style)
    add_text_run(paragraph, _normalize_heading(text), bold=True, size=BODY_SIZE)


def add_body_paragraph(document: Document, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.first_line_indent = Cm(1.5)
    paragraph.paragraph_format.line_spacing = 1.2
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    add_inline(paragraph, text, size=BODY_SIZE)


def add_list(document: Document, block: Block) -> None:
    for number, text in block.items:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        paragraph.paragraph_format.left_indent = Cm(1.5)
        paragraph.paragraph_format.first_line_indent = Cm(-0.5)
        paragraph.paragraph_format.line_spacing = 1.2
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        prefix = "– " if number is None else f"{number}) "
        add_text_run(paragraph, prefix, size=BODY_SIZE)
        add_inline(paragraph, text, size=BODY_SIZE)


def add_code_block(document: Document, text: str) -> None:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    paragraph = document.add_paragraph(style="Code Block")
    paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.first_line_indent = Cm(1.5)
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.paragraph_format.line_spacing = 1.4
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    for index, line in enumerate(lines):
        if index:
            paragraph.add_run().add_break()
        add_text_run(
            paragraph, line if line else " ", name=CODE_FONT, size=CODE_SIZE
        )


def _set_table_properties(table: object) -> None:
    tbl_pr = table._tbl.tblPr
    for tag in (
        "w:tblStyle",
        "w:tblW",
        "w:jc",
        "w:tblLayout",
        "w:tblBorders",
        "w:tblCellMar",
        "w:tblLook",
    ):
        existing = tbl_pr.find(qn(tag))
        if existing is not None:
            tbl_pr.remove(existing)

    tbl_width = OxmlElement("w:tblW")
    tbl_width.set(qn("w:w"), "0")
    tbl_width.set(qn("w:type"), "auto")
    tbl_pr.append(tbl_width)

    alignment = OxmlElement("w:jc")
    alignment.set(qn("w:val"), "center")
    tbl_pr.append(alignment)

    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), TABLE_BORDER_COLOR)
        borders.append(element)
    tbl_pr.append(borders)

    look = OxmlElement("w:tblLook")
    look.set(qn("w:val"), "04A0")
    look.set(qn("w:firstRow"), "1")
    look.set(qn("w:lastRow"), "0")
    look.set(qn("w:firstColumn"), "1")
    look.set(qn("w:lastColumn"), "0")
    look.set(qn("w:noHBand"), "0")
    look.set(qn("w:noVBand"), "1")
    tbl_pr.append(look)


def _set_table_widths(table: object, widths: list[float]) -> None:
    for column, width_cm in zip(table.columns, widths):
        column.width = Cm(width_cm)
    for row in table.rows:
        for cell, width_cm in zip(row.cells, widths):
            cell.width = Cm(width_cm)


def _set_row_height(row: object, height_value: int = TABLE_ROW_HEIGHT) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    existing = tr_pr.find(qn("w:trHeight"))
    if existing is not None:
        tr_pr.remove(existing)
    height = OxmlElement("w:trHeight")
    height.set(qn("w:val"), str(height_value))
    tr_pr.append(height)
    existing = tr_pr.find(qn("w:jc"))
    if existing is not None:
        tr_pr.remove(existing)
    alignment = OxmlElement("w:jc")
    alignment.set(qn("w:val"), "center")
    tr_pr.append(alignment)


def _longest_word_length(text: str) -> int:
    words = re.findall(r"[A-Za-zА-Яа-яЁё0-9_\-]+", text)
    return max((len(word) for word in words), default=1)


def _table_widths(header: list[str], rows: list[list[str]]) -> list[float]:
    columns = len(header)
    available = TABLE_WIDTH_CM
    min_widths: list[float] = []
    for index in range(columns):
        values = [header[index]]
        values.extend(row[index] for row in rows if index < len(row))
        longest = max(_longest_word_length(value) for value in values)
        # 0.22 см на символ 13 pt плюс поля ячейки; ограничение, чтобы
        # длинные идентификаторы не раздували таблицу.
        min_widths.append(min(3.2, max(1.5, longest * 0.22 + 0.55)))

    if sum(min_widths) > available:
        scale = available / sum(min_widths)
        return [width * scale for width in min_widths]

    # В эталоне колонки таблиц равной ширины; минимальные ширины лишь
    # корректируют колонки с длинными неразрывными словами.
    base = available / columns
    widths = [max(base, minimum) for minimum in min_widths]
    excess = sum(widths) - available
    while excess > 1e-6:
        adjustable = [
            index
            for index in range(columns)
            if widths[index] > min_widths[index] + 1e-6
        ]
        if not adjustable:
            break
        share = excess / len(adjustable)
        for index in adjustable:
            cut = min(share, widths[index] - min_widths[index])
            widths[index] -= cut
            excess -= cut
    return widths


def add_table(document: Document, block: Block) -> None:
    widths = _table_widths(block.header, block.rows)
    table = document.add_table(rows=1, cols=len(block.header))
    _set_table_properties(table)

    header_cells = table.rows[0].cells
    for index, value in enumerate(block.header):
        cell = header_cells[index]
        paragraph = cell.paragraphs[0]
        paragraph.style = "Table Text"
        paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.line_spacing = 1.0
        clear_paragraph(paragraph)
        add_inline(
            paragraph, value, size=BODY_SIZE, code_size=CODE_SIZE
        )
        for run in paragraph.runs:
            run.bold = True

    _set_row_height(table.rows[0])

    for values in block.rows:
        cells = table.add_row().cells
        _set_row_height(table.rows[-1])
        for index, value in enumerate(values):
            cell = cells[index]
            paragraph = cell.paragraphs[0]
            paragraph.style = "Table Text"
            align = block.aligns[index] if index < len(block.aligns) else "left"
            paragraph.paragraph_format.alignment = {
                "left": WD_ALIGN_PARAGRAPH.LEFT,
                "right": WD_ALIGN_PARAGRAPH.RIGHT,
                "center": WD_ALIGN_PARAGRAPH.CENTER,
            }.get(align, WD_ALIGN_PARAGRAPH.LEFT)
            paragraph.paragraph_format.first_line_indent = Cm(0)
            paragraph.paragraph_format.line_spacing = 1.0
            clear_paragraph(paragraph)
            add_inline(
                paragraph, value, size=BODY_SIZE, code_size=CODE_SIZE
            )

    _set_table_widths(table, widths)


def add_figure(document: Document, figure: FigureInfo) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run()
    run.add_picture(
        str(figure.path),
        width=Cm(figure.width_cm),
        height=Cm(figure.height_cm),
    )

    caption = document.add_paragraph(style="Caption")
    add_text_run(caption, figure.caption, size=BODY_SIZE)


def add_spacer(document: Document) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.paragraph_format.line_spacing = 1.0
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    p_pr = paragraph._p.get_or_add_pPr()
    r_pr = p_pr.find(qn("w:rPr"))
    if r_pr is None:
        r_pr = OxmlElement("w:rPr")
        p_pr.append(r_pr)
    for tag in ("w:sz", "w:szCs"):
        size = OxmlElement(tag)
        size.set(qn("w:val"), "12")
        r_pr.append(size)


def render_blocks(
    document: Document,
    blocks: list[Block],
    figures: list[FigureInfo],
) -> None:
    figure_by_number = {figure.number: figure for figure in figures}
    for block in blocks:
        if block.kind == "heading":
            add_heading(document, block.text, block.level)
        elif block.kind == "para":
            add_body_paragraph(document, block.text)
        elif block.kind in ("bullets", "numbers"):
            add_list(document, block)
        elif block.kind == "code":
            add_code_block(document, block.text)
        elif block.kind == "table":
            add_spacer(document)
            add_table(document, block)
            add_spacer(document)
        elif block.kind == "mermaid":
            figure = figure_by_number.get(block.fig_index)
            if figure is None:
                raise BuildError(f"для Mermaid-блока {block.fig_index} нет PNG")
            add_figure(document, figure)
        else:
            raise BuildError(f"неизвестный тип блока: {block.kind}")


# ---------------------------------------------------------------------------
# Сборка
# ---------------------------------------------------------------------------


def configure_settings(document: Document) -> None:
    settings = document.settings.element

    zoom = settings.find(qn("w:zoom"))
    if zoom is None:
        zoom = OxmlElement("w:zoom")
        settings.insert(0, zoom)
    if zoom.get(qn("w:val")) is not None:
        del zoom.attrib[qn("w:val")]
    zoom.set(qn("w:percent"), "100")

    compat = settings.find(qn("w:compat"))
    if compat is not None:
        name = "useWord2013TrackBottomHyphenation"
        if not any(
            item.get(qn("w:name")) == name
            for item in compat.findall(qn("w:compatSetting"))
        ):
            element = OxmlElement("w:compatSetting")
            element.set(qn("w:name"), name)
            element.set(qn("w:uri"), "http://schemas.microsoft.com/office/word")
            element.set(qn("w:val"), "1")
            compat.append(element)

    for tag, value in (("w:decimalSymbol", ","), ("w:listSeparator", ";")):
        element = settings.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            settings.append(element)
        element.set(qn("w:val"), value)


def build_document(
    blocks: list[Block],
    title: TitleInfo,
    figures: list[FigureInfo],
) -> Document:
    document = Document()
    configure_styles(document)
    configure_settings(document)
    enable_field_updates(document)

    first_section = document.sections[0]
    setup_section(first_section)
    _set_page_number_start(first_section, 1)
    add_title_page(document, title)

    body_section = document.add_section(WD_SECTION.NEW_PAGE)
    setup_section(body_section)
    _set_page_number_start(body_section, None)
    setup_headers_and_footers(body_section, title)

    add_toc(document)
    render_blocks(document, blocks, figures)

    document.core_properties.title = title.theme
    document.core_properties.author = ""
    document.core_properties.last_modified_by = ""
    document.core_properties.subject = "Пояснительная записка"
    document.core_properties.category = "Курсовая работа"
    document.core_properties.keywords = "АРМ, тату-салон, SQLite, PyQt6"
    document.core_properties.comments = ""
    return document


# ---------------------------------------------------------------------------
# DOCX: профиль PZ_final
# ---------------------------------------------------------------------------

FINAL_TITLE_MARKER = "<!-- Основной титул:"
FINAL_CODE_FONT = "Courier New"
FINAL_CODE_SIZE = 13.0
FINAL_TABLE_SIZE = 11.0
FINAL_BODY_SIZE = BODY_SIZE


def _find_line(lines: list[str], predicate, start: int = 0) -> int:
    for index in range(start, len(lines)):
        if predicate(lines[index]):
            return index
    return -1


def _clean_md_line(line: str) -> str:
    line = re.sub(r"<!--.*?-->", "", line)
    line = re.sub(r"<[^>]+>", "", line)
    return line.replace("**", "").strip()


def parse_final_title(head: str) -> dict:
    lines = head.splitlines()
    top_start = _find_line(lines, lambda line: '<div align="center"' in line)
    top_end = _find_line(lines, lambda line: "</div>" in line, top_start + 1)
    signature_start = _find_line(
        lines, lambda line: 'margin-left: 11.0 cm' in line, top_end + 1
    )
    signature_end = _find_line(
        lines, lambda line: "</div>" in line, signature_start + 1
    )
    city_start = _find_line(
        lines, lambda line: '<div align="center"' in line, signature_end + 1
    )
    city_end = _find_line(lines, lambda line: "</div>" in line, city_start + 1)

    def collect(start: int, end: int) -> list[str]:
        if start < 0 or end < 0:
            return []
        return [
            cleaned
            for cleaned in (_clean_md_line(line) for line in lines[start + 1 : end])
            if cleaned
        ]

    top = collect(top_start, top_end)
    signature = collect(signature_start, signature_end)
    city = collect(city_start, city_end)

    theme_line = next((line for line in top if line.lower().startswith("тема:")), "")
    code_line = next((line for line in top if line.lower().startswith("код:")), "")
    university = next(
        (line for line in top if "Учреждение образования" in line),
        "Учреждение образования «Брестский государственный технический университет»",
    )
    department = next(
        (line for line in top if line.lower().startswith("кафедра")),
        "Кафедра ИИТ",
    )

    author = ""
    group = ""
    supervisor = ""
    for line in signature:
        if line.lower().startswith("выполнил"):
            match = re.search(r"группы\s+([^\s,;]+)\s+(.+)$", line)
            if match:
                group = match.group(1)
                author = match.group(2).strip()
            else:
                author = line.split(":", 1)[-1].strip()
        elif line.lower().startswith("проверил"):
            supervisor = line.split(":", 1)[-1].strip()

    return {
        "top": top,
        "signature": signature,
        "city": city,
        "theme": re.sub(r"^Тема:\s*", "", theme_line, flags=re.IGNORECASE).strip(),
        "code": re.sub(r"^Код:\s*", "", code_line, flags=re.IGNORECASE).strip(),
        "university": university,
        "department": department,
        "author": author,
        "group": group,
        "supervisor": supervisor,
    }


def parse_final_appendix(raw: str) -> dict:
    lines = raw.splitlines()
    label = ""
    for line in lines:
        cleaned = _clean_md_line(line)
        if cleaned.upper().startswith("ПРИЛОЖЕНИЕ"):
            label = cleaned
            break

    label_index = _find_line(lines, lambda line: "ПРИЛОЖЕНИЕ" in line)
    center_start = _find_line(
        lines, lambda line: '<div align="center"' in line, max(label_index, 0) + 1
    )
    center_end = _find_line(lines, lambda line: "</div>" in line, center_start + 1)
    center = [
        cleaned
        for cleaned in (
            _clean_md_line(line) for line in lines[center_start + 1 : center_end]
        )
        if cleaned
    ]

    table_start = _find_line(lines, lambda line: "<table" in line, max(center_end, 0) + 1)
    table_end = _find_line(lines, lambda line: "</table>" in line, max(table_start, 0) + 1)
    rows = [
        [_clean_md_line(cell) for cell in match]
        for match in re.findall(
            r"<tr><td>(.*?)</td><td>(.*?)</td></tr>", raw, re.S
        )
    ]
    caption = ""
    for line in lines[center_end + 1 : table_start]:
        cleaned = _clean_md_line(line)
        if cleaned:
            caption = cleaned
            break
    year = ""
    for line in lines[table_end + 1 :]:
        cleaned = _clean_md_line(line)
        if cleaned:
            year = cleaned
            break
    code = next(
        (
            re.sub(r"^Код:\s*", "", line, flags=re.IGNORECASE)
            for line in center
            if line.lower().startswith("код:")
        ),
        "",
    )
    content_start = raw.find("\\newpage", raw.find("</table>"))
    content = raw[content_start + len("\\newpage") :] if content_start >= 0 else ""
    return {
        "label": label,
        "center": center,
        "rows": rows,
        "caption": caption,
        "year": year,
        "code": code,
        "blocks": parse_final_blocks(content),
    }


def _final_is_special(line: str) -> bool:
    stripped = line.strip()
    return bool(
        not stripped
        or stripped == "\\newpage"
        or stripped.startswith("#")
        or stripped.startswith("```")
        or stripped.startswith("|")
        or stripped.startswith("<")
        or re.match(r"^[-*]\s+", stripped)
        or re.match(r"^\d+\.\s+", stripped)
        or re.fullmatch(r"-{3,}", stripped)
    )


def parse_final_blocks(text: str) -> list[Block]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    blocks: list[Block] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        if stripped == "\\newpage":
            blocks.append(Block(kind="pagebreak"))
            index += 1
            continue
        if stripped.startswith("<!--") or (
            stripped.startswith("<") and stripped.endswith(">")
        ):
            index += 1
            continue
        if stripped.startswith("```"):
            lang = stripped[3:].strip().lower()
            body: list[str] = []
            cursor = index + 1
            while cursor < len(lines) and not lines[cursor].strip().startswith("```"):
                body.append(lines[cursor])
                cursor += 1
            if cursor >= len(lines):
                raise BuildError("незакрытый блок кода в PZ_final.md")
            block = Block(
                kind="mermaid" if lang == "mermaid" else "code",
                lang=lang,
                text="\n".join(body),
            )
            blocks.append(block)
            index = cursor + 1
            if block.kind == "mermaid":
                look = index
                while look < len(lines) and not lines[look].strip():
                    look += 1
                if look < len(lines) and re.match(
                    r"^Рисунок\s+\d+\s*[.\-—–]", lines[look].strip()
                ):
                    block.caption = lines[look].strip()
                    index = look + 1
            continue

        heading = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if heading:
            blocks.append(
                Block(kind="heading", level=len(heading.group(1)), text=heading.group(2).strip())
            )
            index += 1
            continue

        if (
            stripped.startswith("|")
            and index + 1 < len(lines)
            and _is_table_sep(lines[index + 1])
        ):
            table_lines: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_lines.append(lines[index].strip())
                index += 1
            if len(table_lines) >= 2:
                header = _split_table_row(table_lines[0])
                aligns = _table_aligns(table_lines[1], len(header))
                rows = [_split_table_row(row) for row in table_lines[2:]]
                for row in rows:
                    if len(row) < len(header):
                        row.extend([""] * (len(header) - len(row)))
                    del row[len(header) :]
                blocks.append(Block(kind="table", header=header, rows=rows, aligns=aligns))
            continue

        bullet = re.match(r"^[-*]\s+(.*)$", stripped)
        if bullet:
            items: list[tuple[int | None, str]] = []
            while index < len(lines):
                match = re.match(r"^\s*[-*]\s+(.*)$", lines[index])
                if not match:
                    break
                items.append((None, match.group(1).strip()))
                index += 1
            blocks.append(Block(kind="bullets", items=items))
            continue

        numbered = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if numbered:
            items = []
            while index < len(lines):
                match = re.match(r"^\s*(\d+)\.\s+(.*)$", lines[index])
                if not match:
                    break
                items.append((int(match.group(1)), match.group(2).strip()))
                index += 1
            blocks.append(Block(kind="numbers", items=items))
            continue

        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not _final_is_special(lines[index]):
            paragraph.append(lines[index].strip())
            index += 1
        if paragraph:
            blocks.append(Block(kind="para", text=" ".join(paragraph)))
        else:
            blocks.append(Block(kind="para", text=stripped))
            index += 1
    return blocks


def parse_final_document(text: str) -> dict:
    head, rest = text.split("# СОДЕРЖАНИЕ", 1)
    body_start = rest.find("# ВВЕДЕНИЕ")
    if body_start < 0:
        raise BuildError("в docs/PZ_final.md не найден заголовок «# ВВЕДЕНИЕ»")
    body_and_appendices = rest[body_start:]

    appendix_a_marker = "<!-- Приложение А:"
    appendix_b_marker = "<!-- Приложение Б:"
    appendix_v_marker = "**ПРИЛОЖЕНИЕ В."
    a_index = body_and_appendices.find(appendix_a_marker)
    if a_index < 0:
        raise BuildError("в docs/PZ_final.md не найдено приложение А")
    body_raw = body_and_appendices[:a_index].rstrip()
    if body_raw.endswith("\\newpage"):
        body_raw = body_raw[: -len("\\newpage")].rstrip()

    appendix_a_raw = body_and_appendices[a_index:]
    b_index = appendix_a_raw.find(appendix_b_marker)
    if b_index < 0:
        raise BuildError("в docs/PZ_final.md не найдено приложение Б")
    app_a_raw = appendix_a_raw[:b_index].rstrip()
    if app_a_raw.endswith("\\newpage"):
        app_a_raw = app_a_raw[: -len("\\newpage")].rstrip()

    appendix_b_raw = appendix_a_raw[b_index:]
    v_index = appendix_b_raw.find(appendix_v_marker)
    if v_index < 0:
        raise BuildError("в docs/PZ_final.md не найдено приложение В")
    app_b_raw = appendix_b_raw[:v_index].rstrip()
    if app_b_raw.endswith("\\newpage"):
        app_b_raw = app_b_raw[: -len("\\newpage")].rstrip()
    app_v_raw = appendix_b_raw[v_index:]

    title = parse_final_title(head)
    app_a = parse_final_appendix(app_a_raw)
    app_b = parse_final_appendix(app_b_raw)
    body_blocks = parse_final_blocks(body_raw)
    app_v_blocks = parse_final_blocks(app_v_raw)
    all_blocks = body_blocks + app_a["blocks"] + app_b["blocks"] + app_v_blocks
    return {
        "title": title,
        "body": body_blocks,
        "app_a": app_a,
        "app_b": app_b,
        "app_v": app_v_blocks,
        "all_blocks": all_blocks,
    }


def _set_style_lang(style: object, language: str = "ru-RU") -> None:
    r_pr = style.element.get_or_add_rPr()
    element = r_pr.find(qn("w:lang"))
    if element is None:
        element = OxmlElement("w:lang")
        r_pr.insert_element_before(
            element, "w:eastAsianLayout", "w:specVanish", "w:oMath"
        )
    element.set(qn("w:val"), language)


def _set_suppress_hyphens(style: object) -> None:
    p_pr = style.element.get_or_add_pPr()
    existing = p_pr.find(qn("w:suppressAutoHyphens"))
    if existing is not None:
        return
    element = OxmlElement("w:suppressAutoHyphens")
    p_pr.insert_element_before(
        element,
        "w:kinsoku",
        "w:wordWrap",
        "w:overflowPunct",
        "w:topLinePunct",
        "w:autoSpaceDE",
        "w:autoSpaceDN",
        "w:bidi",
        "w:adjustRightInd",
        "w:snapToGrid",
        "w:spacing",
    )


def configure_final_styles(document: Document) -> None:
    configure_styles(document)
    styles = document.styles

    normal = styles["Normal"]
    normal.paragraph_format.line_spacing = 1.2
    normal.paragraph_format.first_line_indent = Cm(1.5)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(0)
    _set_style_lang(normal)

    heading1 = styles["Heading 1"]
    heading1.paragraph_format.page_break_before = True
    heading1.paragraph_format.space_before = Pt(0)
    heading1.paragraph_format.space_after = Pt(26)
    heading1.paragraph_format.line_spacing = 1.2
    heading1.paragraph_format.first_line_indent = Cm(1.5)
    _set_style_lang(heading1)

    for name in ("Heading 2", "Heading 3"):
        style = styles[name]
        style.paragraph_format.space_before = Pt(39)
        style.paragraph_format.space_after = Pt(39)
        style.paragraph_format.line_spacing = 1.2
        style.paragraph_format.first_line_indent = Cm(1.5)
        _set_style_lang(style)

    code = styles["Code Block"]
    _set_style_font(code, FINAL_CODE_FONT, FINAL_CODE_SIZE, bold=False)
    code.paragraph_format.left_indent = Cm(1.5)
    code.paragraph_format.first_line_indent = Cm(0)
    code.paragraph_format.line_spacing = 1.2
    code.paragraph_format.space_before = Pt(0)
    code.paragraph_format.space_after = Pt(0)
    _set_suppress_hyphens(code)

    table_text = styles["Table Text"]
    _set_style_font(table_text, BODY_FONT, FINAL_TABLE_SIZE, bold=False)
    table_text.paragraph_format.line_spacing = 1.0
    table_text.paragraph_format.first_line_indent = Cm(0)
    table_text.paragraph_format.space_before = Pt(0)
    table_text.paragraph_format.space_after = Pt(0)
    _set_style_lang(table_text)

    title_style = styles["Title"]
    _set_style_font(title_style, BODY_FONT, 14.0, bold=True)
    title_style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_style.paragraph_format.first_line_indent = Cm(0)
    title_style.paragraph_format.line_spacing = 1.2
    title_style.paragraph_format.space_before = Pt(0)
    title_style.paragraph_format.space_after = Pt(0)

    caption = styles["Caption"]
    _set_style_font(caption, BODY_FONT, BODY_SIZE, bold=False)
    caption.paragraph_format.line_spacing = 1.2
    caption.paragraph_format.first_line_indent = Cm(0)
    caption.paragraph_format.space_before = Pt(0)
    caption.paragraph_format.space_after = Pt(0)

    toc_title = styles["TOC Title"]
    _set_style_font(toc_title, BODY_FONT, BODY_SIZE, bold=True)
    toc_title.paragraph_format.line_spacing = 1.2
    toc_title.paragraph_format.space_after = Pt(12)


def configure_final_settings(document: Document) -> None:
    configure_settings(document)
    settings = document.settings.element
    anchor = settings.find(qn("w:defaultTabStop"))
    auto = settings.find(qn("w:autoHyphenation"))
    if auto is None:
        auto = OxmlElement("w:autoHyphenation")
        if anchor is not None:
            anchor.addnext(auto)
        else:
            settings.append(auto)
    auto.set(qn("w:val"), "true")
    zone = settings.find(qn("w:hyphenationZone"))
    if zone is None:
        zone = OxmlElement("w:hyphenationZone")
        auto.addnext(zone)
    zone.set(qn("w:val"), "283")


def _final_title_info(title: dict) -> TitleInfo:
    return TitleInfo(
        university=title.get("university", ""),
        department=title.get("department", ""),
        work_type="КУРСОВАЯ РАБОТА",
        theme=title.get("theme", ""),
        author=title.get("author", ""),
        group=title.get("group", ""),
        supervisor=(
            f"Руководитель: {title['supervisor']}" if title.get("supervisor") else ""
        ),
        city="Брест",
        year="2026",
    )


def _setup_final_title_section(section: object) -> None:
    section.page_width = Twips(11906)
    section.page_height = Twips(16838)
    section.top_margin = Twips(-357)
    section.bottom_margin = Twips(-142)
    section.left_margin = Twips(1134)
    section.right_margin = Twips(141)
    section.header_distance = Twips(284)
    section.footer_distance = Twips(0)
    section.gutter = Twips(0)
    sect_pr = section._sectPr
    existing = sect_pr.find(qn("w:pgBorders"))
    if existing is not None:
        sect_pr.remove(existing)
    _set_page_number_start(section, 1)

    header = section.header
    header.is_linked_to_previous = False
    paragraph = header.paragraphs[0]
    clear_paragraph(paragraph)
    _format_hf_paragraph(paragraph)
    _add_vml_shapes(
        paragraph,
        [_vml_rect(35.45, 14.2, 524.4, 813.5, weight=1.5, stroked=True)],
    )
    footer = section.footer
    footer.is_linked_to_previous = False
    clear_paragraph(footer.paragraphs[0])


def _add_final_paragraph(
    document: Document,
    text: str,
    *,
    size: float,
    bold: bool = False,
    align: str = "center",
    first_line: float = 0.0,
    left: float = 0.0,
    before: float = 0.0,
    after: float = 0.0,
) -> object:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.alignment = {
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
    }[align]
    paragraph.paragraph_format.first_line_indent = Cm(first_line)
    paragraph.paragraph_format.left_indent = Cm(left)
    paragraph.paragraph_format.line_spacing = 1.2
    paragraph.paragraph_format.space_before = Pt(before)
    paragraph.paragraph_format.space_after = Pt(after)
    add_text_run(paragraph, text, bold=bold, size=size)
    return paragraph


def add_final_main_title(document: Document, title: dict) -> None:
    top = title["top"]
    for index, line in enumerate(top[:4]):
        _add_final_paragraph(
            document,
            line,
            size=14.0,
            bold=True,
            before=18.0 if index == 0 else 0.0,
        )
    for index, line in enumerate(top[4:]):
        _add_final_paragraph(
            document,
            line,
            size=14.0,
            bold=True,
            before=190.0 if index == 0 else 0.0,
        )
    for index, line in enumerate(title["signature"]):
        _add_final_paragraph(
            document,
            line,
            size=14.0,
            align="left",
            left=11.0,
            before=60.0 if index == 0 else 0.0,
        )
    if title["city"]:
        _add_final_paragraph(
            document,
            title["city"][0],
            size=14.0,
            bold=True,
            before=60.0,
        )


def _add_final_signature_table(document: Document, rows: list[list[str]]) -> None:
    table = document.add_table(rows=max(1, len(rows)), cols=2)
    tbl_pr = table._tbl.tblPr
    for tag in ("w:tblStyle", "w:tblW", "w:jc", "w:tblBorders", "w:tblCellMar", "w:tblLook"):
        existing = tbl_pr.find(qn(tag))
        if existing is not None:
            tbl_pr.remove(existing)
    tbl_width = OxmlElement("w:tblW")
    tbl_width.set(qn("w:w"), "0")
    tbl_width.set(qn("w:type"), "auto")
    tbl_pr.append(tbl_width)
    alignment = OxmlElement("w:jc")
    alignment.set(qn("w:val"), "left")
    tbl_pr.append(alignment)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "none")
        element.set(qn("w:sz"), "0")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), "auto")
        borders.append(element)
    tbl_pr.append(borders)
    margins = OxmlElement("w:tblCellMar")
    for side in ("top", "left", "bottom", "right"):
        element = OxmlElement(f"w:{side}")
        element.set(qn("w:w"), "0")
        element.set(qn("w:type"), "dxa")
        margins.append(element)
    tbl_pr.append(margins)
    for row_index in range(len(table.rows)):
        values = rows[row_index] if row_index < len(rows) else ["", ""]
        for cell_index in range(2):
            cell = table.cell(row_index, cell_index)
            cell.width = Cm(7.0 if cell_index == 0 else 8.0)
            paragraph = cell.paragraphs[0]
            paragraph.style = "Table Text"
            paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.first_line_indent = Cm(0)
            clear_paragraph(paragraph)
            add_text_run(
                paragraph,
                values[cell_index] if cell_index < len(values) else "",
                size=13.0,
            )


def add_final_appendix_title(document: Document, appendix: dict) -> None:
    _add_final_paragraph(
        document,
        appendix["label"],
        size=13.0,
        align="right",
    )
    for line in appendix["center"]:
        _add_final_paragraph(document, line, size=13.0)
    add_spacer(document)
    if appendix["caption"]:
        _add_final_paragraph(document, appendix["caption"], size=13.0, align="left")
    _add_final_signature_table(document, appendix["rows"])
    add_spacer(document)
    if appendix["year"]:
        _add_final_paragraph(document, appendix["year"], size=13.0)
    _add_page_break(document)


def _setup_appendix_header(header: object, code: str) -> None:
    paragraph = header.paragraphs[0]
    clear_paragraph(paragraph)
    _format_hf_paragraph(paragraph)
    paragraph.paragraph_format.tab_stops.add_tab_stop(
        Cm(18.5), WD_TAB_ALIGNMENT.RIGHT
    )
    add_text_run(paragraph, code, size=10.0)
    add_text_run(paragraph, "\tЛист ", size=10.0)
    _add_field(paragraph, "PAGE", "1", size=10.0)


def setup_final_appendix_section(
    section: object, code: str, *, with_title_page: bool
) -> None:
    section.page_width = Twips(11906)
    section.page_height = Twips(16838)
    section.top_margin = Twips(284)
    section.bottom_margin = Twips(1134)
    section.left_margin = Twips(1134)
    section.right_margin = Twips(284)
    section.header_distance = Twips(567)
    section.footer_distance = Twips(567)
    section.gutter = Twips(0)
    section.different_first_page_header_footer = with_title_page
    sect_pr = section._sectPr
    existing = sect_pr.find(qn("w:pgBorders"))
    if existing is not None:
        sect_pr.remove(existing)
    _set_page_number_start(section, 1)

    header = section.header
    header.is_linked_to_previous = False
    _setup_appendix_header(header, code)
    if with_title_page:
        first_header = section.first_page_header
        first_header.is_linked_to_previous = False
        clear_paragraph(first_header.paragraphs[0])

    footer = section.footer
    footer.is_linked_to_previous = False
    clear_paragraph(footer.paragraphs[0])
    if with_title_page:
        first_footer = section.first_page_footer
        first_footer.is_linked_to_previous = False
        clear_paragraph(first_footer.paragraphs[0])


def add_final_toc(document: Document) -> None:
    title = document.add_paragraph(style="TOC Title")
    add_text_run(title, "СОДЕРЖАНИЕ", bold=True, size=BODY_SIZE)
    field_paragraph = document.add_paragraph(style="TOC 1")
    _add_field(field_paragraph, 'TOC \\o "1-2" \\h \\z \\u', "", size=BODY_SIZE)


def _final_next_kind(blocks: list[Block], index: int) -> str:
    look = index + 1
    while look < len(blocks) and blocks[look].kind == "pagebreak":
        look += 1
    if look >= len(blocks):
        return ""
    block = blocks[look]
    if (
        block.kind == "para"
        and block.text.strip().startswith("Таблица ")
        and look + 1 < len(blocks)
        and blocks[look + 1].kind == "table"
    ):
        return "table"
    return block.kind


def _final_prev_kind(blocks: list[Block], index: int) -> str:
    look = index - 1
    while look >= 0 and blocks[look].kind == "pagebreak":
        look -= 1
    return blocks[look].kind if look >= 0 else ""


def add_final_heading(
    document: Document, text: str, level: int, *, before: float, after: float, page_break: bool
) -> None:
    style = {1: "Heading 1", 2: "Heading 2"}.get(level, "Heading 3")
    paragraph = document.add_paragraph(style=style)
    paragraph.paragraph_format.page_break_before = page_break
    paragraph.paragraph_format.space_before = Pt(before)
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.first_line_indent = Cm(1.5)
    paragraph.paragraph_format.line_spacing = 1.2
    paragraph.paragraph_format.keep_with_next = True
    add_text_run(paragraph, _normalize_heading(text), bold=True, size=BODY_SIZE)


def add_final_body_paragraph(
    document: Document, text: str, *, caption: bool = False
) -> None:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.alignment = (
        WD_ALIGN_PARAGRAPH.LEFT if caption else WD_ALIGN_PARAGRAPH.JUSTIFY
    )
    paragraph.paragraph_format.first_line_indent = Cm(0 if caption else 1.5)
    paragraph.paragraph_format.line_spacing = 1.2
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    add_inline(paragraph, text, size=BODY_SIZE)
    return paragraph


def add_final_list(document: Document, block: Block) -> None:
    for number, text in block.items:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        paragraph.paragraph_format.left_indent = Cm(0)
        paragraph.paragraph_format.first_line_indent = Cm(1.5)
        paragraph.paragraph_format.line_spacing = 1.2
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        prefix = "- " if number is None else f"{number}) "
        add_text_run(paragraph, prefix, size=BODY_SIZE)
        add_inline(paragraph, text, size=BODY_SIZE)


def add_final_code_block(document: Document, text: str) -> None:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    paragraph = document.add_paragraph(style="Code Block")
    paragraph.paragraph_format.left_indent = Cm(1.5)
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.line_spacing = 1.2
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    for index, line in enumerate(lines):
        if index:
            paragraph.add_run().add_break()
        add_text_run(
            paragraph, line if line else " ", name=FINAL_CODE_FONT, size=FINAL_CODE_SIZE
        )


def _set_final_table_properties(table: object) -> None:
    tbl_pr = table._tbl.tblPr
    for tag in (
        "w:tblStyle",
        "w:tblW",
        "w:jc",
        "w:tblLayout",
        "w:tblBorders",
        "w:tblCellMar",
        "w:tblLook",
    ):
        existing = tbl_pr.find(qn(tag))
        if existing is not None:
            tbl_pr.remove(existing)
    tbl_width = OxmlElement("w:tblW")
    tbl_width.set(qn("w:w"), "0")
    tbl_width.set(qn("w:type"), "auto")
    tbl_pr.append(tbl_width)
    alignment = OxmlElement("w:jc")
    alignment.set(qn("w:val"), "center")
    tbl_pr.append(alignment)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), "4")
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), TABLE_BORDER_COLOR)
        borders.append(element)
    tbl_pr.append(borders)
    look = OxmlElement("w:tblLook")
    look.set(qn("w:val"), "04A0")
    look.set(qn("w:firstRow"), "1")
    look.set(qn("w:lastRow"), "0")
    look.set(qn("w:firstColumn"), "1")
    look.set(qn("w:lastColumn"), "0")
    look.set(qn("w:noHBand"), "0")
    look.set(qn("w:noVBand"), "1")
    tbl_pr.append(look)


def _build_final_table(
    document: Document,
    header: list[str],
    rows: list[list[str]],
    aligns: list[str],
    widths: list[float],
    *,
    keep_together: bool = False,
    row_height: int = TABLE_ROW_HEIGHT,
) -> object:
    table = document.add_table(rows=1, cols=len(header))
    _set_final_table_properties(table)
    header_cells = table.rows[0].cells
    for index, value in enumerate(header):
        cell = header_cells[index]
        paragraph = cell.paragraphs[0]
        paragraph.style = "Table Text"
        paragraph.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.line_spacing = 1.0
        clear_paragraph(paragraph)
        add_inline(paragraph, value, size=FINAL_TABLE_SIZE, code_size=11.0)
        for run in paragraph.runs:
            run.bold = True
    _set_row_height(table.rows[0], row_height)
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:tblHeader"))

    for values in rows:
        cells = table.add_row().cells
        _set_row_height(table.rows[-1], row_height)
        for index, value in enumerate(values):
            cell = cells[index]
            paragraph = cell.paragraphs[0]
            paragraph.style = "Table Text"
            align = aligns[index] if index < len(aligns) else "left"
            paragraph.paragraph_format.alignment = {
                "left": WD_ALIGN_PARAGRAPH.LEFT,
                "right": WD_ALIGN_PARAGRAPH.RIGHT,
                "center": WD_ALIGN_PARAGRAPH.CENTER,
            }.get(align, WD_ALIGN_PARAGRAPH.LEFT)
            paragraph.paragraph_format.first_line_indent = Cm(0)
            paragraph.paragraph_format.line_spacing = 1.0
            clear_paragraph(paragraph)
            add_inline(paragraph, value, size=FINAL_TABLE_SIZE, code_size=11.0)
    _set_table_widths(table, widths)
    if keep_together and len(table.rows) <= 15:
        for row in table.rows[:-1]:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next = True
    return table


def add_final_table(document: Document, block: Block, table_number: int | None = None) -> None:
    widths = _table_widths(block.header, block.rows)
    if table_number is not None and len(block.rows) > 28:
        chunk = 13
        first = _build_final_table(
            document,
            block.header,
            block.rows[:chunk],
            block.aligns,
            widths,
            keep_together=True,
            row_height=610,
        )
        continuation = document.add_paragraph()
        continuation.paragraph_format.page_break_before = True
        continuation.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        continuation.paragraph_format.first_line_indent = Cm(0)
        continuation.paragraph_format.line_spacing = 1.2
        continuation.paragraph_format.space_before = Pt(0)
        continuation.paragraph_format.space_after = Pt(0)
        add_text_run(
            continuation,
            f"Продолжение таблицы {table_number}",
            size=BODY_SIZE,
        )
        second = _build_final_table(
            document,
            block.header,
            block.rows[chunk : chunk * 2],
            block.aligns,
            widths,
            keep_together=True,
            row_height=610,
        )
        continuation = document.add_paragraph()
        continuation.paragraph_format.page_break_before = True
        continuation.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        continuation.paragraph_format.first_line_indent = Cm(0)
        continuation.paragraph_format.line_spacing = 1.2
        continuation.paragraph_format.space_before = Pt(0)
        continuation.paragraph_format.space_after = Pt(0)
        add_text_run(
            continuation,
            f"Продолжение таблицы {table_number}",
            size=BODY_SIZE,
        )
        third = _build_final_table(
            document,
            block.header,
            block.rows[chunk * 2 :],
            block.aligns,
            widths,
            keep_together=True,
            row_height=620,
        )
        _ = first, second, third
        return

    table = _build_final_table(
        document, block.header, block.rows, block.aligns, widths, keep_together=True
    )
    if len(table.rows) <= 14:
        for row in table.rows[:-1]:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next = True


def add_final_figure(document: Document, figure: FigureInfo) -> None:
    add_figure(document, figure)


def render_final_blocks(
    document: Document, blocks: list[Block], figures: list[FigureInfo]
) -> None:
    figure_by_number = {figure.number: figure for figure in figures}
    table_number: int | None = None
    for index, block in enumerate(blocks):
        if block.kind == "heading":
            if block.level == 1:
                add_final_heading(
                    document,
                    block.text,
                    1,
                    before=0.0,
                    after=26.0,
                    page_break=True,
                )
            else:
                next_kind = _final_next_kind(blocks, index)
                prev_kind = _final_prev_kind(blocks, index)
                before = (
                    0.0
                    if prev_kind in ("table", "code")
                    or next_kind in ("table", "mermaid", "code")
                    else 39.0
                )
                add_final_heading(
                    document,
                    block.text,
                    block.level,
                    before=before,
                    after=39.0,
                    page_break=False,
                )
        elif block.kind == "para":
            caption_match = re.match(r"^Таблица\s+(\d+)", block.text.strip())
            if (
                caption_match
                and index + 1 < len(blocks)
                and blocks[index + 1].kind == "table"
            ):
                table_number = int(caption_match.group(1))
                add_spacer(document)
                caption_paragraph = add_final_body_paragraph(
                    document, block.text, caption=True
                )
                if table_number == 8:
                    caption_paragraph.paragraph_format.page_break_before = True
            else:
                add_final_body_paragraph(document, block.text)
        elif block.kind in ("bullets", "numbers"):
            add_final_list(document, block)
        elif block.kind == "code":
            add_final_code_block(document, block.text)
        elif block.kind == "table":
            add_final_table(document, block, table_number)
            add_spacer(document)
            table_number = None
        elif block.kind == "mermaid":
            figure = figure_by_number.get(block.fig_index)
            if figure is None:
                raise BuildError(f"для Mermaid-блока {block.fig_index} нет PNG")
            add_final_figure(document, figure)
        elif block.kind == "pagebreak":
            _add_page_break(document)
        else:
            raise BuildError(f"неизвестный тип блока: {block.kind}")


def build_final_document(data: dict, figures: list[FigureInfo]) -> Document:
    global _SANITIZE_ACTIVE
    _SANITIZE_COUNTS.clear()
    _SANITIZE_ACTIVE = True
    try:
        document = Document()
        configure_final_styles(document)
        configure_final_settings(document)
        enable_field_updates(document)

        title_data = data["title"]
        title_info = _final_title_info(title_data)
        first_section = document.sections[0]
        _setup_final_title_section(first_section)
        add_final_main_title(document, title_data)

        body_section = document.add_section(WD_SECTION.NEW_PAGE)
        setup_section(body_section)
        setup_headers_and_footers(body_section, title_info)
        add_final_toc(document)
        render_final_blocks(document, data["body"], figures)

        code = title_data.get("code", "")
        for appendix_key, with_title in (("app_a", True), ("app_b", True)):
            appendix = data[appendix_key]
            appendix_section = document.add_section(WD_SECTION.NEW_PAGE)
            setup_final_appendix_section(
                appendix_section,
                appendix.get("code") or code,
                with_title_page=with_title,
            )
            add_final_appendix_title(document, appendix)
            render_final_blocks(document, appendix["blocks"], figures)

        appendix_section = document.add_section(WD_SECTION.NEW_PAGE)
        setup_final_appendix_section(
            appendix_section, code, with_title_page=False
        )
        render_final_blocks(document, data["app_v"], figures)

        document.core_properties.title = title_data.get("theme", "")
        document.core_properties.author = ""
        document.core_properties.last_modified_by = ""
        document.core_properties.subject = "Пояснительная записка"
        document.core_properties.category = "Курсовая работа"
        document.core_properties.keywords = "АРМ, тату-салон, SQLite, PyQt6"
        document.core_properties.comments = ""
        return document
    finally:
        _SANITIZE_ACTIVE = False



def _find_soffice() -> str | None:
    candidate = shutil.which("soffice")
    if candidate:
        return candidate
    for path in (
        Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
        Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
    ):
        if path.exists():
            return str(path)
    return None


def report(document: Document, docx_path: Path) -> None:
    log("")
    log("=== Проверка результата ===")
    log(f"Файл: {docx_path}")
    log(
        "Страница: A4 "
        f"{document.sections[0].page_width.twips}x"
        f"{document.sections[0].page_height.twips} twips, "
        f"разделов: {len(document.sections)}"
    )
    for index, section in enumerate(document.sections, 1):
        sect_pr = section._sectPr
        has_border = sect_pr.find(qn("w:pgBorders")) is not None
        headers = len(sect_pr.findall(qn("w:headerReference")))
        footers = len(sect_pr.findall(qn("w:footerReference")))
        title_pg = sect_pr.find(qn("w:titlePg")) is not None
        log(
            f"  раздел {index}: поля {section.left_margin.mm:.1f}/"
            f"{section.right_margin.mm:.1f}/{section.top_margin.mm:.1f}/"
            f"{section.bottom_margin.mm:.1f} мм, "
            f"колонтитулы: {headers} шапок, {footers} подвалов, "
            f"особый первый лист: {'да' if title_pg else 'нет'}, "
            f"pgBorders: {'да' if has_border else 'нет'}"
        )
    log(f"Абзацев в основном потоке: {len(document.paragraphs)}")
    log(f"Таблиц: {len(document.tables)}")
    log(f"Рисунков (inline shapes): {len(document.inline_shapes)}")

    soffice = _find_soffice()
    if soffice:
        with tempfile.TemporaryDirectory(prefix="pz-pdf-") as temp_dir:
            command = [
                soffice,
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                temp_dir,
                str(docx_path),
            ]
            try:
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=240,
                )
                pdf = Path(temp_dir) / (docx_path.stem + ".pdf")
                if result.returncode == 0 and pdf.exists():
                    pages = _pdf_page_count(pdf)
                    if pages is not None:
                        log(f"Страниц (LibreOffice PDF): {pages}")
                    else:
                        log("LibreOffice PDF создан, но число страниц не определено.")
                else:
                    log("Пагинация не проверена: LibreOffice не создал PDF.")
            except Exception as exc:  # noqa: BLE001
                log(f"Пагинация не проверена: LibreOffice недоступен ({exc}).")
    else:
        log("Пагинация не проверена: LibreOffice не найден.")


def _pdf_page_count(path: Path) -> int | None:
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except Exception:
            PdfReader = None  # type: ignore
    if PdfReader is not None:
        try:
            return len(PdfReader(str(path)).pages)
        except Exception:
            return None
    try:
        raw = path.read_bytes()
        return len(re.findall(rb"/Type\s*/Page\b", raw))
    except Exception:
        return None


def _resolve_cli_path(value: Path | None, default: Path) -> Path:
    """Путь из аргумента: относительный считается от текущего каталога."""
    if value is None:
        return default
    path = value.expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def _display_path(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Собрать DOCX из Markdown; по умолчанию docs/PZ.docx из docs/PZ.md"
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=None,
        help="исходный Markdown (по умолчанию docs/PZ.md)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="итоговый DOCX (по умолчанию docs/PZ.docx)",
    )
    parser.add_argument(
        "--figures-dir",
        type=Path,
        default=None,
        help="каталог PNG-схем (по умолчанию docs/figures)",
    )
    parser.add_argument(
        "--profile",
        choices=("auto", "default", "final"),
        default="auto",
        help="профиль оформления: auto выбирает final для PZ_final.md",
    )
    parser.add_argument(
        "--force-figures",
        action="store_true",
        help="перерисовать все Mermaid-схемы, даже если PNG актуальны",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="не обращаться к mermaid.ink (локальные mermaid-cli/PyQt6)",
    )
    parser.add_argument(
        "--renderer",
        choices=("auto", "mmdc", "ink", "qt"),
        default="auto",
        help="принудительный способ рендера схем",
    )
    args = parser.parse_args(argv)

    global MD_PATH, DOCX_PATH, FIG_DIR
    MD_PATH = _resolve_cli_path(args.source, DEFAULT_MD_PATH)
    DOCX_PATH = _resolve_cli_path(args.output, DEFAULT_DOCX_PATH)
    FIG_DIR = _resolve_cli_path(args.figures_dir, DEFAULT_FIG_DIR)

    if not MD_PATH.exists():
        raise BuildError(f"не найден исходный файл {MD_PATH}")
    try:
        import docx  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        raise BuildError(f"python-docx недоступен: {exc}") from exc

    log(f"Источник: {MD_PATH}")
    source_text = MD_PATH.read_text(encoding="utf-8")
    profile = args.profile
    if profile == "auto":
        profile = (
            "final"
            if source_text.lstrip().startswith(FINAL_TITLE_MARKER)
            else "default"
        )

    renderer = FigureRenderer(
        force=args.force_figures,
        offline=args.offline,
        renderer=args.renderer,
    )

    if profile == "final":
        log("Профиль: final")
        data = parse_final_document(source_text)
        title_data = data["title"]
        log(f"Заголовок: {title_data.get('theme', '')}")
        log(
            f"Автор: {title_data.get('author', '')}, "
            f"группа {title_data.get('group', '')}"
        )
        for char, replacement in FORBIDDEN_CHARS.items():
            count = source_text.count(char)
            if not count:
                continue
            line_numbers = [
                number
                for number, line in enumerate(source_text.splitlines(), 1)
                if char in line
            ]
            log(
                f"Символ U+{ord(char):04X} x{count}: строки "
                f"{', '.join(map(str, line_numbers))}; заменён на {replacement!r}"
            )
        figures = renderer.render_all(data["all_blocks"])
        for message in renderer.warnings:
            warn(message)
        document = build_final_document(data, figures)
        if _SANITIZE_COUNTS:
            log("Заменено в DOCX: " + repr(dict(_SANITIZE_COUNTS)))
    else:
        title = parse_title(source_text)
        blocks = parse_markdown(source_text)
        log(f"Заголовок: {title.theme}")
        log(f"Автор: {title.author}, группа {title.group}")

        used_sql, missing_sql, differing_sql = attach_sql_sources(blocks)
        log(f"SQL-файлов использовано: {len(used_sql)} ({', '.join(used_sql)})")
        if missing_sql:
            warn("отсутствуют SQL-файлы: " + ", ".join(missing_sql))
        if differing_sql:
            warn(
                f"текст в {_display_path(MD_PATH)} отличается от файлов (использованы файлы): "
                + ", ".join(differing_sql)
            )
        figures = renderer.render_all(blocks)
        for message in renderer.warnings:
            warn(message)
        document = build_document(blocks, title, figures)

    DOCX_PATH.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(DOCX_PATH))
    log(f"Сохранено: {DOCX_PATH}")

    try:
        reopened = Document(str(DOCX_PATH))
    except Exception as exc:  # noqa: BLE001
        raise BuildError(f"DOCX не открывается python-docx: {exc}") from exc
    report(reopened, DOCX_PATH)

    log("")
    log(f"ГОТОВО: {_display_path(DOCX_PATH)} собран.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BuildError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
