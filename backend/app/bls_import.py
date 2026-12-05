"""Import the Bundeslebensmittelschlüssel (BLS) 4.0 into the foods table.

Run inside the backend container with the ZIP from https://www.blsdb.de/download:

    python -m app.import_bls /data/BLS_4_0_2025_DE.zip

The ZIP holds one data workbook (``*_Daten_*.xlsx``, one sheet, one row per
food, values per 100 g). For each nutrient there is a value column
(``CODE Name [unit/100g]``), an origin column (``CODE Datenherkunft``) and a
reference column. Values are numbers or markers, described in the dataset's
documentation (section 4.4):

- ``-`` means no data and is stored as NULL (unknown, never zero). An empty
  cell is treated the same way.
- ``TR`` (trace) and ``<LOD``, ``<LOQ``, ``<LOD or <LOQ`` (below the limit of
  detection or quantification) are stored as 0, and the marker is kept in the
  food's provenance.

The import is all or nothing: every row is checked before anything is written,
problems are reported together, and the database is changed in one
transaction. Re-running it updates foods in place (unique per source and BLS
code), so primary keys stay the same. Foods that are no longer in the file are
reported, not deleted.

Licence: CC BY 4.0, publisher Max Rubner-Institut (see app.data_sources).
"""

import hashlib
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Food
from app.nutrition import kcal_from_kj, plausibility_problems

SOURCE = "bls"
DATASET = "BLS 4.0 (2025)"
# SHA-256 of BLS_4_0_2025_DE.zip as downloaded on 2026-12-05 (Last-Modified
# 2026-09-07). A different file needs a review of its format before import.
BLS_4_0_SHA256 = "12b7a6ba62807ec9b301eb276f897dc85f99b2292311618dec3749a12d984c91"

_CODE_COLUMN = "BLS Code"
_NAME_COLUMN = "Lebensmittelbezeichnung"
# Stored field -> (BLS component code, unit in the column header).
NUTRIENTS: dict[str, tuple[str, str]] = {
    "kcal": ("ENERCC", "kcal"),
    "protein": ("PROT625", "g"),
    "fat": ("FAT", "g"),
    "carbohydrate": ("CHO", "g"),
    "fibre": ("FIBT", "g"),
    "sugar": ("SUGAR", "g"),
    "saturated_fat": ("FASAT", "g"),
    "salt": ("NACL", "g"),
}
# Only used when ENERCC (kcal) is missing.
_KJ = ("ENERCJ", "kJ")

_MISSING = {"-", ""}
_MARKERS = {
    "TR": "trace",
    "<LOD": "below_lod",
    "<LOQ": "below_loq",
    "<LOD or <LOQ": "below_lod_or_loq",
}
_NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")
_BLS_CODE = re.compile(r"[A-Z][A-Z0-9]{6}")
_NAME_MAX = 255
_MAX_REPORTED_PROBLEMS = 50

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


class BlsImportError(Exception):
    """The file cannot be imported. Nothing was written."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__(f"{len(problems)} problem(s)")
        self.problems = list(problems)


# --- Reading the workbook ---------------------------------------------------


def _column_index(cell_ref: str) -> int:
    letters = re.match(r"[A-Z]+", cell_ref)
    if letters is None:
        raise BlsImportError([f"Unexpected cell reference {cell_ref!r}"])
    index = 0
    for ch in letters.group(0):
        index = index * 26 + ord(ch) - ord("A") + 1
    return index - 1


def _first_sheet_path(xlsx: zipfile.ZipFile) -> str:
    workbook = ET.fromstring(xlsx.read("xl/workbook.xml"))
    sheet = workbook.find(f"{_NS}sheets/{_NS}sheet")
    if sheet is None:
        raise BlsImportError(["The workbook has no sheet"])
    rel_id = sheet.get(f"{_REL_NS}id")
    rels = ET.fromstring(xlsx.read("xl/_rels/workbook.xml.rels"))
    for rel in rels.iter(f"{_PKG_REL_NS}Relationship"):
        if rel.get("Id") == rel_id:
            target = rel.get("Target", "")
            return target.lstrip("/") if target.startswith("/") else f"xl/{target}"
    raise BlsImportError(["The workbook's first sheet cannot be found"])


def _shared_strings(xlsx: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in xlsx.namelist():
        return []
    strings: list[str] = []
    with xlsx.open("xl/sharedStrings.xml") as f:
        for _, element in ET.iterparse(f):
            if element.tag == f"{_NS}si":
                strings.append("".join(t.text or "" for t in element.iter(f"{_NS}t")))
                element.clear()
    return strings


def read_xlsx_rows(stream: IO[bytes]) -> Iterator[tuple[int, list[str]]]:
    """Yield (row number, cell texts) of the first sheet, streaming.

    Numbers are returned as their stored text. Only the standard library is
    used; the data sheet is about 100 MB of XML, so it is never fully loaded.
    """
    with zipfile.ZipFile(stream) as xlsx:
        shared = _shared_strings(xlsx)
        with xlsx.open(_first_sheet_path(xlsx)) as sheet:
            for _, element in ET.iterparse(sheet):
                if element.tag != f"{_NS}row":
                    continue
                cells: dict[int, str] = {}
                for cell in element.iter(f"{_NS}c"):
                    kind = cell.get("t")
                    value = cell.find(f"{_NS}v")
                    if kind == "inlineStr":
                        text = "".join(t.text or "" for t in cell.iter(f"{_NS}t"))
                    elif value is None or value.text is None:
                        text = ""
                    elif kind == "s":
                        text = shared[int(value.text)]
                    else:
                        text = value.text
                    cells[_column_index(cell.get("r", ""))] = text
                width = max(cells) + 1 if cells else 0
                yield (
                    int(element.get("r", "0")),
                    [cells.get(i, "") for i in range(width)],
                )
                element.clear()


def read_bls_zip(path: Path) -> Iterator[tuple[int, list[str]]]:
    """Rows of the data workbook inside the BLS ZIP."""
    with zipfile.ZipFile(path) as archive:
        members = [
            name
            for name in archive.namelist()
            if re.search(r"_Daten_[^/]*\.xlsx$", name)
        ]
        if len(members) != 1:
            raise BlsImportError(
                [f"Expected one *_Daten_*.xlsx in the ZIP, found {len(members)}"]
            )
        data = archive.read(members[0])
    yield from read_xlsx_rows(io.BytesIO(data))


# --- Parsing rows -----------------------------------------------------------


@dataclass(frozen=True)
class ParsedFood:
    external_id: str
    name: str
    values: dict[str, Decimal | None]
    provenance: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _Columns:
    code: int
    name: int
    # field -> (value column, origin column)
    nutrients: dict[str, tuple[int, int]]
    kj: tuple[int, int]

    @property
    def last(self) -> int:
        return max(
            self.code,
            self.name,
            *(i for pair in self.nutrients.values() for i in pair),
            *self.kj,
        )


def _find_columns(header: list[str]) -> _Columns:
    problems: list[str] = []

    def exact(name: str) -> int:
        matches = [i for i, h in enumerate(header) if h.strip() == name]
        if len(matches) != 1:
            problems.append(f"Header: expected one column {name!r}")
            return -1
        return matches[0]

    def nutrient(code: str, unit: str) -> tuple[int, int]:
        values = [
            i
            for i, h in enumerate(header)
            if h.startswith(f"{code} ") and h.strip().endswith(f"[{unit}/100g]")
        ]
        if len(values) != 1:
            problems.append(f"Header: expected one column '{code} ... [{unit}/100g]'")
            return -1, -1
        return values[0], exact(f"{code} Datenherkunft")

    columns = _Columns(
        code=exact(_CODE_COLUMN),
        name=exact(_NAME_COLUMN),
        nutrients={f: nutrient(code, unit) for f, (code, unit) in NUTRIENTS.items()},
        kj=nutrient(*_KJ),
    )
    if problems:
        raise BlsImportError(problems)
    return columns


def parse_value(raw: str) -> tuple[Decimal | None, str | None]:
    """Return (value, marker). Raises ValueError for text that is not allowed."""
    text = raw.strip()
    if text in _MISSING:
        return None, None
    if text in _MARKERS:
        return Decimal(0), _MARKERS[text]
    if not _NUMBER.fullmatch(text):
        raise ValueError(f"unexpected value {text[:40]!r}")
    # The workbook stores binary doubles ("9.3000000000000007"); the shortest
    # text that reads back as the same double is the value that was entered.
    try:
        value = Decimal(repr(float(text)))
    except (InvalidOperation, OverflowError) as error:
        raise ValueError(f"unexpected value {text[:40]!r}") from error
    if not value.is_finite():
        raise ValueError(f"unexpected value {text[:40]!r}")
    if value < 0:
        raise ValueError("negative value")
    if value == value.to_integral_value():
        value = value.quantize(Decimal(1))  # "343.0" -> "343"
    return value, None


def _parse_row(
    row: list[str], columns: _Columns
) -> tuple[ParsedFood | None, list[str]]:
    if len(row) <= columns.last:
        return None, [f"has {len(row)} columns, expected at least {columns.last + 1}"]
    problems: list[str] = []
    code = row[columns.code].strip()
    if not _BLS_CODE.fullmatch(code):
        problems.append(f"invalid BLS code {code[:20]!r}")
    name = " ".join(row[columns.name].split())
    if not name:
        problems.append("empty name")
    elif len(name) > _NAME_MAX:
        problems.append(f"name longer than {_NAME_MAX} characters")

    values: dict[str, Decimal | None] = {}
    nutrients: dict[str, dict[str, str]] = {}
    for field_name, (value_col, origin_col) in columns.nutrients.items():
        try:
            value, marker = parse_value(row[value_col])
        except ValueError as error:
            problems.append(f"{field_name}: {error}")
            continue
        values[field_name] = value
        info = {"origin": row[origin_col].strip()}
        if marker is not None:
            info["marker"] = marker
        if value is not None:
            nutrients[field_name] = info

    if "kcal" in values and values["kcal"] is None:
        try:
            kj, _marker = parse_value(row[columns.kj[0]])
        except ValueError as error:
            problems.append(f"kJ: {error}")
        else:
            if kj is not None:
                values["kcal"] = kcal_from_kj(kj)
                nutrients["kcal"] = {
                    "origin": row[columns.kj[1]].strip(),
                    "converted_from": "kJ",
                }

    if not problems:
        problems.extend(
            plausibility_problems(
                "g",
                kcal=values["kcal"],
                protein=values["protein"],
                fat=values["fat"],
                carbohydrate=values["carbohydrate"],
                other_macros={
                    k: values[k] for k in ("fibre", "sugar", "saturated_fat", "salt")
                },
            )
        )
    if problems:
        return None, problems
    return (
        ParsedFood(
            external_id=code,
            name=name,
            values=values,
            provenance={"dataset": DATASET, "nutrients": nutrients},
        ),
        [],
    )


def parse_rows(rows: Iterable[tuple[int, list[str]]]) -> list[ParsedFood]:
    """Check every row; raise BlsImportError with all problems if any."""
    iterator = iter(rows)
    first = next(iterator, None)
    if first is None:
        raise BlsImportError(["The sheet is empty"])
    columns = _find_columns(first[1])

    foods: list[ParsedFood] = []
    problems: list[str] = []
    seen: dict[str, int] = {}
    for row_number, row in iterator:
        if not any(cell.strip() for cell in row):
            continue
        food, row_problems = _parse_row(row, columns)
        code = row[columns.code].strip()[:20] if len(row) > columns.code else ""
        label = f"Row {row_number}" + (f" ({code})" if code else "")
        problems.extend(f"{label}: {p}" for p in row_problems)
        if food is None:
            continue
        if food.external_id in seen:
            problems.append(
                f"{label}: duplicate BLS code, first in row {seen[food.external_id]}"
            )
            continue
        seen[food.external_id] = row_number
        foods.append(food)
    if problems:
        raise BlsImportError(problems)
    if not foods:
        raise BlsImportError(["The sheet has no food rows"])
    return foods


# --- Writing ----------------------------------------------------------------


@dataclass(frozen=True)
class ImportReport:
    inserted: int
    updated: int
    unchanged: int
    # BLS codes in the database but not in the file (kept, not deleted).
    missing_from_file: list[str]


def _apply(food: Food, parsed: ParsedFood) -> bool:
    changed = False
    wanted: dict[str, Any] = {
        "name": parsed.name,
        "basis_unit": "g",
        "provenance": parsed.provenance,
        **parsed.values,
    }
    for attribute, value in wanted.items():
        if getattr(food, attribute) != value:
            setattr(food, attribute, value)
            changed = True
    return changed


def import_foods(db: Session, foods: Sequence[ParsedFood]) -> ImportReport:
    """Insert or update all foods in one transaction (committed here)."""
    try:
        existing = {
            food.external_id: food
            for food in db.scalars(select(Food).where(Food.source == SOURCE))
        }
        inserted = updated = 0
        for parsed in foods:
            food = existing.get(parsed.external_id)
            if food is None:
                food = Food(source=SOURCE, external_id=parsed.external_id)
                _apply(food, parsed)
                db.add(food)
                inserted += 1
            elif _apply(food, parsed):
                updated += 1
        in_file = {parsed.external_id for parsed in foods}
        missing = sorted(
            code for code in existing if code is not None and code not in in_file
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return ImportReport(
        inserted=inserted,
        updated=updated,
        unchanged=len(foods) - inserted - updated,
        missing_from_file=missing,
    )


# --- Command line -----------------------------------------------------------


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(
    argv: Sequence[str],
    db: Session,
    *,
    expected_sha256: str = BLS_4_0_SHA256,
    out: Callable[[str], None] = print,
) -> int:
    if len(argv) != 1:
        out("Usage: python -m app.import_bls PATH_TO_BLS_ZIP")
        return 2
    path = Path(argv[0])
    if not path.is_file():
        out(f"Error: {path} is not a file.")
        return 1
    actual = _sha256(path)
    if actual != expected_sha256:
        out(
            f"Error: unexpected SHA-256 {actual}. This importer was written for "
            f"{DATASET}; check the new file's format and licence, then update "
            "BLS_4_0_SHA256 in app/bls_import.py."
        )
        return 1
    try:
        foods = parse_rows(read_bls_zip(path))
        report = import_foods(db, foods)
    except (BlsImportError, zipfile.BadZipFile, ET.ParseError, KeyError) as error:
        problems = (
            error.problems if isinstance(error, BlsImportError) else [repr(error)]
        )
        out(f"Error: nothing was imported. {len(problems)} problem(s):")
        for problem in problems[:_MAX_REPORTED_PROBLEMS]:
            out(f"  {problem}")
        if len(problems) > _MAX_REPORTED_PROBLEMS:
            out(f"  ... and {len(problems) - _MAX_REPORTED_PROBLEMS} more")
        return 1
    out(
        f"Imported {DATASET}: {len(foods)} foods "
        f"({report.inserted} new, {report.updated} updated, "
        f"{report.unchanged} unchanged)."
    )
    if report.missing_from_file:
        out(
            f"{len(report.missing_from_file)} BLS food(s) in the database are not "
            f"in the file and were kept: {', '.join(report.missing_from_file[:20])}"
        )
    return 0
