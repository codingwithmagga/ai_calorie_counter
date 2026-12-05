"""A small BLS-shaped ZIP for tests, built in memory (no dataset in the repo).

It mirrors the real file's layout: one ``*_Daten_*.xlsx`` with shared strings,
numbers stored as doubles ("9.3000000000000007"), the markers ``-``, ``TR``,
``<LOD`` and a trailing "Hinweis" column that is usually empty.
"""

import hashlib
import io
import zipfile
from collections.abc import Sequence
from pathlib import Path
from xml.sax.saxutils import escape

# (code, label, unit) in the order of the real file, plus WATER as an extra
# column the importer ignores.
_COLUMNS = [
    ("ENERCJ", "Energie (Kilojoule)", "kJ"),
    ("ENERCC", "Energie (Kilokalorien)", "kcal"),
    ("WATER", "Wasser", "g"),
    ("PROT625", "Protein (Nx6,25)", "g"),
    ("FAT", "Fett", "g"),
    ("CHO", "Kohlenhydrate, verfügbar", "g"),
    ("FIBT", "Ballaststoffe, gesamt", "g"),
    ("NACL", "Salz (Natriumchlorid)", "g"),
    ("SUGAR", "Zucker (Mono- und Disaccharide), gesamt", "g"),
    ("FASAT", "Fettsäuren, gesättigt, gesamt", "g"),
]
_FIELDS = {
    "kj": "ENERCJ",
    "kcal": "ENERCC",
    "water": "WATER",
    "protein": "PROT625",
    "fat": "FAT",
    "carbohydrate": "CHO",
    "fibre": "FIBT",
    "salt": "NACL",
    "sugar": "SUGAR",
    "saturated_fat": "FASAT",
}

HEADER: list[str] = ["BLS Code", "Lebensmittelbezeichnung", "Food name"]
for _code, _label, _unit in _COLUMNS:
    HEADER += [
        f"{_code} {_label} [{_unit}/100g]",
        f"{_code} Datenherkunft",
        f"{_code} Referenz",
    ]
HEADER.append("Hinweis")

Cell = str | int | float


def food_row(code: str, name: str, **values: Cell) -> list[Cell]:
    """A data row. Nutrients default to plausible numbers; pass "-" for missing."""
    defaults: dict[str, Cell] = {
        "kj": 418,
        "kcal": 100,
        "water": 80,
        "protein": 1,
        "fat": 1,
        "carbohydrate": 20,
        "fibre": 2,
        "salt": 0.01,
        "sugar": 10,
        "saturated_fat": 0.2,
    }
    unknown = set(values) - set(defaults)
    if unknown:
        raise TypeError(f"unknown fields {unknown}")
    merged = {**defaults, **values}
    by_code = {_FIELDS[k]: v for k, v in merged.items()}
    row: list[Cell] = [code, name, f"{name} (en)"]
    for col_code, _label, _unit in _COLUMNS:
        value = by_code[col_code]
        origin = "-" if value == "-" else "Analyse"
        row += [value, origin, "-"]
    row.append("")  # Hinweis, empty for most foods
    return row


# Covers the acceptance examples, raw versus cooked, umlauts and the markers.
FIXTURE_ROWS: list[list[Cell]] = [
    food_row("F110100", "Apfel roh", kcal=58, protein="0.42399999999999999"),
    food_row("F110700", "Apfel getrocknet", kcal=263),
    food_row("F171100", "Granatapfel roh", kcal=82),
    food_row("C352000", "Reis poliert, roh", kcal=350, carbohydrate=77.8),
    food_row("C352032", "Reis poliert, gekocht", kcal=129, carbohydrate=28.6),
    food_row("X820162", "Reis gekocht", kcal=112, carbohydrate=24.6),
    food_row("E111100", "Hühnerei roh", kcal=135, fat=9, carbohydrate=0.34),
    food_row("E111132", "Hühnerei gekocht", kcal=139),
    food_row("U672132", "Schwein Vordereisbein/Vorderhaxe, gekocht", kcal=230, fat=15),
    # Trace protein, fat below the detection limit, fibre unknown.
    food_row(
        "P744000",
        "Rum 80 % vol",
        kcal=550,
        protein="TR",
        fat="<LOD",
        carbohydrate=0,
        fibre="-",
        saturated_fat="-",
    ),
    # Unknown kcal: converted from kJ.
    food_row(
        "S110000", "Zucker weiß", kj=1674, kcal="-", protein=0, fat=0, carbohydrate=99.8
    ),
]


def _cell_xml(ref: str, value: Cell, strings: dict[str, int]) -> str:
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value!r}</v></c>'
    if value == "":
        return ""
    if value.replace(".", "", 1).replace("-", "", 1).isdigit():
        return f'<c r="{ref}"><v>{value}</v></c>'  # a double stored as text
    index = strings.setdefault(value, len(strings))
    return f'<c r="{ref}" t="s"><v>{index}</v></c>'


def _ref(column: int, row: int) -> str:
    letters = ""
    column += 1
    while column:
        column, rest = divmod(column - 1, 26)
        letters = chr(65 + rest) + letters
    return f"{letters}{row}"


def build_xlsx(rows: Sequence[Sequence[Cell]]) -> bytes:
    strings: dict[str, int] = {}
    sheet_rows = []
    for r, row in enumerate(rows, start=1):
        cells = "".join(_cell_xml(_ref(c, r), v, strings) for c, v in enumerate(row))
        sheet_rows.append(f'<row r="{r}">{cells}</row>')
    main_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    shared = "".join(
        f"<si><t>{escape(s)}</t></si>"
        for s, _ in sorted(strings.items(), key=lambda item: item[1])
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as xlsx:
        xlsx.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{main_ns}" xmlns:r="{rel_ns}"><sheets>'
            '<sheet name="BLS" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        xlsx.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{pkg_ns}"><Relationship Id="rId1" '
            'Type="worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        xlsx.writestr("xl/sharedStrings.xml", f'<sst xmlns="{main_ns}">{shared}</sst>')
        xlsx.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{main_ns}"><sheetData>'
            f"{''.join(sheet_rows)}</sheetData></worksheet>",
        )
    return buffer.getvalue()


def build_zip(path: Path, rows: Sequence[Sequence[Cell]]) -> str:
    """Write a BLS-shaped ZIP with HEADER plus rows; return its SHA-256."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("BLS_TEST/BLS_TEST_Components_DE_EN.xlsx", b"not read")
        archive.writestr(
            "BLS_TEST/BLS_TEST_Daten_2025_DE.xlsx", build_xlsx([HEADER, *rows])
        )
    return hashlib.sha256(path.read_bytes()).hexdigest()
