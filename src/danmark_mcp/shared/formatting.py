"""Kompakte svar: markdown-tabeller, tal, afkortning og kildelinjer."""

from __future__ import annotations

from collections.abc import Sequence


def fmt_int(n: int) -> str:
    """2316 -> '2.316' (dansk tusindtalsseparator)."""
    return f"{n:,}".replace(",", ".")


def parse_number(value: str) -> float | None:
    """Tal fra Statistikbanken ('3,9', '1.234', '..') til float. Ukendte værdier giver None."""
    v = value.strip()
    if not v or v in {"..", ".", "-", ":"}:
        return None
    try:
        return float(v.replace(".", "").replace(",", ".")) if "," in v else float(v)
    except ValueError:
        return None


def fmt_number(x: float) -> str:
    """Float til dansk notation med højst 2 decimaler."""
    if x == int(x) and abs(x) < 1e15:
        return fmt_int(int(x))
    s = f"{x:,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def shorten(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _escape(cell: str) -> str:
    return cell.replace("|", "\\|").replace("\n", " ")


def markdown_table(headers: Sequence[str], rows: Sequence[Sequence[str]], numeric_cols: set[int] | None = None) -> str:
    """Lille markdown-tabel. Numeriske kolonner højrestilles."""
    numeric_cols = numeric_cols or set()
    head = "| " + " | ".join(_escape(h) for h in headers) + " |"
    sep = "|" + "|".join("---:" if i in numeric_cols else "---" for i in range(len(headers))) + "|"
    body = ["| " + " | ".join(_escape(str(c)) for c in row) + " |" for row in rows]
    return "\n".join([head, sep, *body])


def source_line(source: str, detail: str = "", license_: str = "CC BY 4.0") -> str:
    parts = [f"Kilde: {source}"]
    if detail:
        parts[0] += f", {detail}"
    return parts[0] + f". {license_}."


STATBANK_SOURCE = "Danmarks Statistik, Statistikbanken"
DMI_SOURCE = "DMI Open Data"
# DMI's og Dataforsyningens vilkår kræver link til licensen ved CC BY 4.0.
CC_BY_LINK = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
