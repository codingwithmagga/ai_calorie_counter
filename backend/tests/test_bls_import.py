from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import bls_import
from app.bls_import import BlsImportError, parse_rows, parse_value
from app.models import Food
from tests.bls_fixture import FIXTURE_ROWS, HEADER, Cell, build_zip, food_row


def run(db: Session, path: Path, sha: str | None = None) -> tuple[int, list[str]]:
    lines: list[str] = []
    code = bls_import.run([str(path)], db, expected_sha256=sha or "", out=lines.append)
    return code, lines


def import_rows(
    db: Session, tmp_path: Path, rows: Sequence[Sequence[Cell]], name: str = "bls"
) -> tuple[int, list[str]]:
    path = tmp_path / f"{name}.zip"
    sha = build_zip(path, rows)
    return run(db, path, sha)


def bls_foods(db: Session) -> dict[str, Food]:
    return {
        f.external_id or "": f
        for f in db.scalars(select(Food).where(Food.source == "bls"))
    }


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Food)) or 0


def test_import_creates_all_fixture_foods(db_session: Session, tmp_path: Path) -> None:
    code, lines = import_rows(db_session, tmp_path, FIXTURE_ROWS)
    assert code == 0, lines
    assert f"{len(FIXTURE_ROWS)} new" in lines[0]
    foods = bls_foods(db_session)
    assert len(foods) == len(FIXTURE_ROWS)
    egg = foods["E111100"]
    assert egg.name == "Hühnerei roh"
    assert egg.basis_unit == "g"
    assert egg.kcal == Decimal(135)
    assert egg.carbohydrate == Decimal("0.34")
    assert egg.provenance["dataset"] == "BLS 4.0 (2025)"
    assert egg.provenance["nutrients"]["fat"] == {"origin": "Analyse"}


def test_import_twice_creates_no_duplicates(
    db_session: Session, tmp_path: Path
) -> None:
    import_rows(db_session, tmp_path, FIXTURE_ROWS)
    ids = {code: food.id for code, food in bls_foods(db_session).items()}
    code, lines = import_rows(db_session, tmp_path, FIXTURE_ROWS)
    assert code == 0
    assert f"0 new, 0 updated, {len(FIXTURE_ROWS)} unchanged" in lines[0]
    assert count(db_session) == len(FIXTURE_ROWS)
    assert {code: food.id for code, food in bls_foods(db_session).items()} == ids


def test_reimport_updates_values_and_keeps_primary_keys(
    db_session: Session, tmp_path: Path
) -> None:
    import_rows(db_session, tmp_path, FIXTURE_ROWS)
    apple_id = bls_foods(db_session)["F110100"].id
    changed = [
        food_row("F110100", "Apfel roh (neu)", kcal=60) if row[0] == "F110100" else row
        for row in FIXTURE_ROWS
    ]
    code, lines = import_rows(db_session, tmp_path, changed, "changed")
    assert code == 0
    assert "0 new, 1 updated" in lines[0]
    apple = bls_foods(db_session)["F110100"]
    assert apple.id == apple_id
    assert apple.kcal == Decimal(60)
    assert apple.name == "Apfel roh (neu)"
    assert apple.search_name == "apfel roh neu"


def test_foods_missing_from_a_new_file_are_kept_and_reported(
    db_session: Session, tmp_path: Path
) -> None:
    import_rows(db_session, tmp_path, FIXTURE_ROWS)
    code, lines = import_rows(db_session, tmp_path, FIXTURE_ROWS[1:], "smaller")
    assert code == 0
    assert "F110100" in lines[1]
    assert "F110100" in bls_foods(db_session)


def test_missing_values_stay_unknown_and_markers_are_zero(
    db_session: Session, tmp_path: Path
) -> None:
    import_rows(db_session, tmp_path, FIXTURE_ROWS)
    rum = bls_foods(db_session)["P744000"]
    assert rum.fibre is None
    assert rum.saturated_fat is None
    assert rum.protein == 0
    assert rum.fat == 0
    nutrients = rum.provenance["nutrients"]
    assert nutrients["protein"]["marker"] == "trace"
    assert nutrients["fat"]["marker"] == "below_lod"
    assert "fibre" not in nutrients


def test_kcal_is_converted_from_kj_only_when_missing(
    db_session: Session, tmp_path: Path
) -> None:
    import_rows(db_session, tmp_path, FIXTURE_ROWS)
    foods = bls_foods(db_session)
    sugar = foods["S110000"].kcal
    assert sugar is not None
    assert round(sugar, 4) == Decimal("400.0956")  # 1674 / 4.184
    assert foods["S110000"].provenance["nutrients"]["kcal"]["converted_from"] == "kJ"
    # Both given: the kcal value wins (418 kJ would be 99.9 kcal).
    assert foods["F110100"].kcal == Decimal(58)


def test_malformed_rows_are_reported_and_nothing_is_written(
    db_session: Session, tmp_path: Path
) -> None:
    import_rows(db_session, tmp_path, FIXTURE_ROWS)
    bad: list[list[Cell]] = [
        food_row("F110100", "Apfel roh", kcal=60),  # a valid change ...
        food_row("bad code", "Birne roh"),
        food_row("F120000", "Banane roh", fat="viel"),
        food_row("F130000", "Pflaume roh", protein=-1),
        food_row("F140000", "Kiwi roh", kcal=901),
        food_row("F150000", "", kcal=50),
        food_row("F110700", "Apfel getrocknet"),
        food_row("F110700", "Apfel getrocknet doppelt"),
        ["F160000", "Kurz"],
    ]
    code, lines = import_rows(db_session, tmp_path, bad, "bad")
    assert code == 1
    text = "\n".join(lines)
    assert "nothing was imported" in lines[0]
    assert "F110100" not in text
    assert "Row 3 (bad code): invalid BLS code" in text
    assert "Row 4 (F120000): fat: unexpected value 'viel'" in text
    assert "Row 5 (F130000): protein: negative value" in text
    assert "Row 6 (F140000): kcal must be between 0 and 900" in text
    assert "Row 7 (F150000): empty name" in text
    assert "Row 9 (F110700): duplicate BLS code, first in row 8" in text
    assert "Row 10 (F160000): has 2 columns" in text
    # ... is not applied: the import is all or nothing.
    assert bls_foods(db_session)["F110100"].kcal == Decimal(58)
    assert count(db_session) == len(FIXTURE_ROWS)


def test_a_failing_write_leaves_no_half_imported_data(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(db_session, "commit", fail)
    with pytest.raises(RuntimeError):
        import_rows(db_session, tmp_path, FIXTURE_ROWS)
    monkeypatch.undo()
    assert count(db_session) == 0


def test_missing_header_columns_are_reported() -> None:
    header = [h for h in HEADER if not h.startswith("FAT ")]
    with pytest.raises(BlsImportError) as error:
        parse_rows([(1, header)])
    assert any("FAT" in problem for problem in error.value.problems)


def test_a_file_with_another_checksum_is_refused(
    db_session: Session, tmp_path: Path
) -> None:
    path = tmp_path / "bls.zip"
    build_zip(path, FIXTURE_ROWS)
    code, lines = run(db_session, path, "0" * 64)
    assert code == 1
    assert "unexpected SHA-256" in lines[0]
    assert count(db_session) == 0


def test_a_zip_without_the_data_workbook_is_refused(
    db_session: Session, tmp_path: Path
) -> None:
    path = tmp_path / "empty.zip"
    import zipfile

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("readme.txt", "nothing here")
    import hashlib

    code, lines = run(db_session, path, hashlib.sha256(path.read_bytes()).hexdigest())
    assert code == 1
    assert "Expected one *_Daten_*.xlsx" in lines[1]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("9.3000000000000007", (Decimal("9.3"), None)),
        ("4.9500000000000004E-3", (Decimal("0.00495"), None)),
        ("1443", (Decimal(1443), None)),
        ("343.0", (Decimal(343), None)),
        ("0", (Decimal(0), None)),
        ("-", (None, None)),
        ("", (None, None)),
        ("TR", (Decimal(0), "trace")),
        ("<LOD", (Decimal(0), "below_lod")),
        ("<LOQ", (Decimal(0), "below_loq")),
        ("<LOD or <LOQ", (Decimal(0), "below_lod_or_loq")),
    ],
)
def test_parse_value(raw: str, expected: tuple[Decimal | None, str | None]) -> None:
    value, marker = parse_value(raw)
    assert (value, marker) == expected
    if value is not None:
        assert str(value) == str(expected[0])


@pytest.mark.parametrize("raw", ["-1", "abc", "1e999", "n/a", "1,5"])
def test_parse_value_rejects(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_value(raw)
