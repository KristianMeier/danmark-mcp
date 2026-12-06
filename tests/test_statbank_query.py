"""Enhedstests af filtervalidering og formatering uden netværk (syntetisk tabel)."""

from __future__ import annotations

import pytest

from danmark_mcp.shared.areas import registry
from danmark_mcp.shared.errors import ToolError
from danmark_mcp.sources.statbank.client import TableMeta, Variable
from danmark_mcp.sources.statbank.query import format_data, resolve_filters

MONTHS = [f"{y}M{m:02d}" for y in (2023, 2024, 2025) for m in range(1, 13)]


def meta() -> TableMeta:
    return TableMeta(
        id="TEST01",
        text="Testtabel (foreløbig opgørelse)",
        description="",
        unit="Pct.",
        updated="2026-11-30T08:00:00",
        variables=[
            Variable("OMRÅDE", "område", True, False, [("000", "Hele landet"), ("101", "København"), ("751", "Aarhus")], map="x"),
            Variable("ENHED", "enhed", False, False, [("PCT", "Procent"), ("ANT", "Antal")]),
            Variable("Tid", "tid", False, True, [(m, m) for m in MONTHS]),
        ],
    )


def resolve(filters):  # noqa: ANN001, ANN201
    return resolve_filters(meta(), filters, registry())


def test_missing_required_variable_is_explained() -> None:
    with pytest.raises(ToolError, match=r"ENHED .* kan ikke udelades.*PCT=Procent"):
        resolve({"OMRÅDE": ["751"]})


def test_time_shortcuts() -> None:
    assert resolve({"ENHED": "PCT", "Tid": "latest"}).selections["Tid"] == ["2025M12"]
    assert resolve({"ENHED": "PCT", "Tid": "latest:3"}).selections["Tid"] == ["2025M10", "2025M11", "2025M12"]
    assert resolve({"ENHED": "PCT", "Tid": "2024"}).selections["Tid"] == [f"2024M{m:02d}" for m in range(1, 13)]
    assert resolve({"ENHED": "PCT", "Tid": "2024M11:2025M02"}).selections["Tid"] == ["2024M11", "2024M12", "2025M01", "2025M02"]
    assert resolve({"ENHED": "PCT", "Tid": "2025:latest"}).selections["Tid"] == MONTHS[-12:]


def test_range_starting_before_table_is_cut_with_note() -> None:
    rq = resolve({"ENHED": "PCT", "Tid": "2020M01:2023M02"})
    assert rq.selections["Tid"] == ["2023M01", "2023M02"]
    assert any("starter først 2023M01" in n for n in rq.notes)


def test_default_time_is_latest_with_note() -> None:
    rq = resolve({"ENHED": "PCT"})
    assert rq.selections["Tid"] == ["2025M12"]
    assert any("seneste" in n for n in rq.notes)


def test_area_codes_names_and_dagi_codes() -> None:
    rq = resolve({"ENHED": "PCT", "område": "000,0751", "Tid": "latest"})
    assert rq.selections["OMRÅDE"] == ["000", "751"]
    assert any("DAGI" in n for n in rq.notes)
    rq = resolve({"ENHED": "PCT", "kommune": ["Københavns Kommune"]})
    assert rq.selections["OMRÅDE"] == ["101"]


def test_value_text_is_case_insensitive() -> None:
    assert resolve({"ENHED": ["procent"]}).selections["ENHED"] == ["PCT"]


def test_eliminated_variables_are_listed() -> None:
    rq = resolve({"ENHED": "PCT"})
    assert [v.id for v in rq.eliminated] == ["OMRÅDE"]
    assert "OMRÅDE" not in rq.selections


def csv(rows: list[tuple[str, str, str]]) -> str:
    return "﻿OMRÅDE;TID;INDHOLD\r\n" + "".join(f"{a};{t};{v}\r\n" for a, t, v in rows)


def test_format_pivots_short_series() -> None:
    rq = resolve({"ENHED": "PCT", "OMRÅDE": ["000", "751"], "Tid": "latest:2"})
    rows = [("Hele landet", "2025M11", "2,8"), ("Hele landet", "2025M12", "2,9"), ("Aarhus", "2025M11", "3,4"), ("Aarhus", "2025M12", "3,5")]
    text = format_data(rq, csv(rows)).text
    assert "| Område | 2025M11 | 2025M12 |" in text
    assert "| Aarhus | 3,4 | 3,5 |" in text
    assert "foreløbige" in text
    assert text.rstrip().endswith("CC BY 4.0.")


def test_format_long_series_has_time_rows_summary_and_cut() -> None:
    rq = resolve({"ENHED": "PCT", "OMRÅDE": ["751"], "Tid": "*"})
    rows = [("Aarhus", m, f"{i % 7},{i % 10}") for i, m in enumerate(MONTHS)]
    result = format_data(rq, csv(rows), max_rows=10)
    assert "| Tid | Værdi |" in result.text
    assert "Viser 10 af 36 rækker" in result.text
    assert "Årsgennemsnit: 2023:" in result.text
    assert result.rows == 10


def test_format_single_value() -> None:
    rq = resolve({"ENHED": "PCT", "OMRÅDE": ["751"], "Tid": "latest"})
    text = format_data(rq, csv([("Aarhus", "2025M12", "3,5")])).text
    assert "Værdi: **3,5**" in text
    assert "område: Aarhus" in text and "periode: 2025M12" in text
