"""Validering af filtre for get_data og formatering af resultatet.

Filtre valideres mod tabellens metadata, før API'et kaldes. Det giver bedre fejlbeskeder end
API'ets egne ("Kan ikke finde værdien: Aarhus (OMRÅDE)") og sparer kald.
"""

from __future__ import annotations

import csv
import difflib
import io
import re
from dataclasses import dataclass, field

from danmark_mcp.shared.areas import AreaRegistry, normalize
from danmark_mcp.shared.errors import ToolError
from danmark_mcp.shared.formatting import (
    STATBANK_SOURCE,
    fmt_int,
    fmt_number,
    markdown_table,
    parse_number,
    shorten,
    source_line,
)
from danmark_mcp.sources.statbank.client import TableMeta, Variable

MAX_CELLS = 5000
TIME_ALIASES = {"tid", "time", "år", "aar", "periode", "period", "year", "dato"}
AREA_ALIASES = {"område", "omraade", "area", "kommune", "region", "geografi", "sted"}
LATEST_WORDS = {"latest", "seneste", "nyeste", "sidste", "newest", "last"}
FIRST_WORDS = {"first", "første", "ældste", "earliest"}


@dataclass
class ResolvedQuery:
    meta: TableMeta
    selections: dict[str, list[str]]  # variabel-id -> koder (kun de angivne)
    eliminated: list[Variable] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def api_variables(self) -> list[dict[str, object]]:
        return [{"code": vid, "values": codes} for vid, codes in self.selections.items()]

    @property
    def cells(self) -> int:
        n = 1
        for codes in self.selections.values():
            n *= len(codes)
        return n


def find_variable(meta: TableMeta, key: str) -> Variable | None:
    k = key.strip().lower()
    for v in meta.variables:
        if v.id.lower() == k or v.text.lower() == k:
            return v
    if k in TIME_ALIASES:
        return meta.time_variable
    if k in AREA_ALIASES or normalize(k) in {normalize(a) for a in AREA_ALIASES}:
        for v in meta.variables:
            if v.map or any(w in v.text.lower() for w in ("område", "kommune", "region")):
                return v
    return None


def _var_list(meta: TableMeta) -> str:
    return ", ".join(f"{v.id} ({v.text})" for v in meta.variables)


def _examples(var: Variable, n: int = 6) -> str:
    vals = var.values
    if var.time and len(vals) > n:
        return f"{vals[0][0]} … {vals[-1][0]}"
    shown = ", ".join(f"{c}={t}" for c, t in vals[:n])
    return shown + (f", … ({len(vals)} i alt)" if len(vals) > n else "")


def _is_area_variable(var: Variable) -> bool:
    return bool(var.map) or any(w in var.text.lower() for w in ("område", "kommune", "region"))


def _resolve_time(meta: TableMeta, var: Variable, raw: str, notes: list[str]) -> list[str]:
    codes = var.codes
    v = raw.strip()
    low = v.lower()
    if low in LATEST_WORDS:
        return [codes[-1]]
    if low in FIRST_WORDS:
        return [codes[0]]
    m = re.fullmatch(r"(latest|seneste|sidste|last)[\s:\-]*(\d+)", low)
    if m:
        k = max(1, min(int(m.group(2)), len(codes)))
        return codes[-k:]
    if v == "*":
        return list(codes)
    if v in codes:
        return [v]
    upper = v.upper()
    if upper in codes:
        return [upper]
    if ":" in v or ".." in v:
        start_raw, end_raw = re.split(r":|\.\.", v, maxsplit=1)
        start_raw, end_raw = start_raw.strip().upper(), end_raw.strip().upper()
        if end_raw.lower() in LATEST_WORDS or not end_raw:
            end_raw = codes[-1]
        if start_raw.lower() in FIRST_WORDS or not start_raw:
            start_raw = codes[0]
        start_idx = next((i for i, c in enumerate(codes) if c >= start_raw or c.startswith(start_raw)), None)
        end_idx = next((i for i in range(len(codes) - 1, -1, -1) if codes[i] <= end_raw or codes[i].startswith(end_raw)), None)
        if start_idx is None or end_idx is None or start_idx > end_idx:
            raise ToolError(
                f"Perioden '{raw}' ligger uden for tabellen {meta.id}, som dækker {codes[0]} til {codes[-1]}. "
                f"Brug f.eks. '{codes[max(0, len(codes) - 12)]}:{codes[-1]}' eller 'latest'."
            )
        if start_raw < codes[0]:
            notes.append(f"Tabellen {meta.id} starter først {codes[0]}, så perioden er afkortet.")
        return codes[start_idx : end_idx + 1]
    # Et årstal i en måneds- eller kvartalstabel betyder hele året.
    if re.fullmatch(r"\d{4}", v):
        year_codes = [c for c in codes if c.startswith(v)]
        if year_codes:
            if len(year_codes) > 1:
                notes.append(f"'{v}' er udvidet til alle {len(year_codes)} perioder i {v}.")
            return year_codes
    near = difflib.get_close_matches(upper, codes, n=3, cutoff=0.6)
    hint = f" Mente du {', '.join(near)}?" if near else ""
    raise ToolError(
        f"Perioden '{raw}' findes ikke i {meta.id}. Tabellen dækker {codes[0]} til {codes[-1]} "
        f"(format som '{codes[-1]}').{hint} Du kan også bruge 'latest', 'latest:12', et årstal "
        f"som '2024' eller et interval som '{codes[max(0, len(codes) - 12)]}:{codes[-1]}'."
    )


def _resolve_value(meta: TableMeta, var: Variable, raw: str, areas: AreaRegistry, notes: list[str]) -> list[str]:
    v = raw.strip()
    if v == "*":
        return list(var.codes)
    codes_upper = {c.upper(): c for c in var.codes}
    if v.upper() in codes_upper:
        return [codes_upper[v.upper()]]
    # Kommunekoder skrevet med 4 cifre (DAGI/DMI-stil): 0751 -> 751
    if _is_area_variable(var) and re.fullmatch(r"0\d{3}", v) and v[1:] in var.codes:
        notes.append(f"'{v}' er en DAGI/DMI-kode; Statistikbanken bruger '{v[1:]}'.")
        return [v[1:]]

    by_text: dict[str, list[str]] = {}
    for code, text in var.values:
        by_text.setdefault(normalize(text), []).append(code)
    hits = by_text.get(normalize(v), [])
    if not hits and _is_area_variable(var):
        for area in areas.exact(v):
            if area.dst in var.codes:
                hits.append(area.dst)
    hits = list(dict.fromkeys(hits))
    if len(hits) >= 1:
        code = hits[0]
        text = dict(var.values)[code]
        if len(hits) > 1:
            others = ", ".join(f"{c}={dict(var.values)[c]}" for c in hits[1:])
            notes.append(f"'{v}' er tolket som {code}={text}. Andre muligheder: {others}.")
        else:
            notes.append(f"'{v}' er oversat til koden {code} ({var.id}).")
        return [code]

    texts = [t for _, t in var.values]
    close = difflib.get_close_matches(v, texts, n=5, cutoff=0.5)
    if _is_area_variable(var):
        for area in areas.find(v, limit=3):
            if area.dst in var.codes and area.name not in close:
                close.insert(0, dict(var.values)[area.dst])
    suggestions = ", ".join(f"{c}={t}" for c, t in var.values if t in close[:5])
    msg = f"Værdien '{v}' findes ikke i variablen {var.id} i tabel {meta.id}. Variablen accepterer koder, ikke navne."
    if suggestions:
        msg += f" Mente du: {suggestions}?"
    if _is_area_variable(var):
        msg += f" Brug find_area_code('{v}') for at finde koden."
    msg += f" Se alle værdier med describe_table('{meta.id}', variable='{var.id}', search='{v[:20]}')."
    raise ToolError(msg)


def resolve_filters(meta: TableMeta, filters: dict[str, list[str] | str] | None, areas: AreaRegistry) -> ResolvedQuery:
    filters = filters or {}
    notes: list[str] = []
    selections: dict[str, list[str]] = {}
    for key, raw_values in filters.items():
        var = find_variable(meta, key)
        if var is None:
            raise ToolError(
                f"Tabel {meta.id} har ingen variabel '{key}'. Gyldige variabler: {_var_list(meta)}. "
                f"Brug describe_table('{meta.id}') for at se dem."
            )
        values = [raw_values] if isinstance(raw_values, str) else list(raw_values)
        # "000,751" som én streng
        if len(values) == 1 and "," in values[0] and values[0] not in var.codes:
            values = [x for x in values[0].split(",") if x.strip()]
        if not values:
            raise ToolError(f"Filteret for {var.id} er tomt. Angiv mindst én værdi, f.eks. {_examples(var, 3)}.")
        codes: list[str] = []
        for raw in values:
            got = _resolve_time(meta, var, str(raw), notes) if var.time else _resolve_value(meta, var, str(raw), areas, notes)
            codes.extend(c for c in got if c not in codes)
        if var.time:
            order = {c: i for i, c in enumerate(var.codes)}
            codes.sort(key=order.__getitem__)
        selections[var.id] = codes

    eliminated: list[Variable] = []
    for var in meta.variables:
        if var.id in selections:
            continue
        if var.time:
            selections[var.id] = [var.codes[-1]]
            notes.append(f"Ingen periode angivet, så den seneste ({var.codes[-1]}) er brugt.")
        elif len(var.values) == 1:
            selections[var.id] = var.codes
        elif var.elimination:
            eliminated.append(var)
        else:
            raise ToolError(
                f"Variablen {var.id} ({var.text}) i tabel {meta.id} kan ikke udelades og skal angives. "
                f"Eksempler: {_examples(var)}. Se alle med describe_table('{meta.id}', variable='{var.id}')."
            )
    # Hold API'ets variabelrækkefølge
    ordered = {v.id: selections[v.id] for v in meta.variables if v.id in selections}
    rq = ResolvedQuery(meta=meta, selections=ordered, eliminated=eliminated, notes=notes)
    if rq.cells > MAX_CELLS:
        biggest = max(ordered.items(), key=lambda kv: len(kv[1]))
        raise ToolError(
            f"Udtrækket ville give {fmt_int(rq.cells)} tal (grænsen er {fmt_int(MAX_CELLS)}). "
            f"Indsnævr filteret. Den største variabel er {biggest[0]} med {len(biggest[1])} værdier. "
            f"Vælg f.eks. færre værdier dér, eller brug 'latest:12' for tid."
        )
    return rq


@dataclass
class DataResult:
    text: str
    rows: int


def parse_csv(text: str) -> tuple[list[str], list[list[str]]]:
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";")
    rows = [r for r in reader if r]
    if not rows:
        return [], []
    return rows[0], rows[1:]


def format_data(rq: ResolvedQuery, csv_text: str, max_rows: int = 60) -> DataResult:
    meta = rq.meta
    header, rows = parse_csv(csv_text)
    unit = (meta.unit or "ikke angivet").rstrip(".")
    out: list[str] = [f"**{meta.text}** ({meta.id}). Enhed: {unit}."]
    if not rows:
        out.append("Udtrækket gav ingen rækker.")
        out.append(source_line(STATBANK_SOURCE, f"tabel {meta.id} (opdateret {meta.updated_date})"))
        return DataResult("\n\n".join(out), 0)

    dims = header[:-1]
    time_col = next((i for i, h in enumerate(dims) if h.upper() == "TID"), None)
    varying = [i for i in range(len(dims)) if len({r[i] for r in rows}) > 1]
    fixed = [i for i in range(len(dims)) if i not in varying]

    fixed_desc = [f"{dims[i].lower()}: {rows[0][i]}" for i in fixed if i != time_col]
    if time_col is not None and time_col in fixed:
        fixed_desc.append(f"periode: {rows[0][time_col]}")
    if rq.eliminated:
        fixed_desc.append("udeladt (total): " + ", ".join(v.text for v in rq.eliminated))
    if fixed_desc:
        out.append("Fast for alle tal: " + "; ".join(fixed_desc) + ".")

    values = [r[-1] for r in rows]
    periods = sorted({r[time_col] for r in rows}) if time_col is not None else []
    other_varying = [i for i in varying if i != time_col]
    n_series = len({tuple(r[i] for i in other_varying) for r in rows})

    table_lines: list[str]
    shown_rows: int
    if not varying:
        out.append(f"Værdi: **{values[0]}**")
        shown_rows = 1
        table_lines = []
    elif time_col in varying and 2 <= len(periods) <= 12 and n_series * len(periods) == len(rows):
        # Pivot: tid som kolonner
        series: dict[tuple[str, ...], dict[str, str]] = {}
        for r in rows:
            key = tuple(r[i] for i in other_varying)
            series.setdefault(key, {})[r[time_col]] = r[-1]
        headers = [dims[i].capitalize() for i in other_varying] or ["Serie"]
        headers += periods
        body = [[*(k or ("værdi",)), *(s.get(p, "") for p in periods)] for k, s in series.items()]
        numeric = set(range(len(headers) - len(periods), len(headers)))
        body, shown_rows, cut = _cut(body, max_rows)
        table_lines = [markdown_table(headers, body, numeric)]
        if cut:
            table_lines.append(cut)
    elif time_col in varying and len(periods) > 12 and n_series <= 6 and n_series * len(periods) == len(rows):
        # Lang tidsserie med få serier: tid som rækker, hver serie som kolonne
        series_t: dict[tuple[str, ...], dict[str, str]] = {}
        for r in rows:
            series_t.setdefault(tuple(r[i] for i in other_varying), {})[r[time_col]] = r[-1]
        headers = ["Tid"] + [" / ".join(k) if k else "Værdi" for k in series_t]
        body = [[p, *(s.get(p, "") for s in series_t.values())] for p in periods]
        body, shown_rows, cut = _cut(body, max_rows)
        table_lines = [markdown_table(headers, body, set(range(1, len(headers))))]
        if cut:
            table_lines.append(cut)
    else:
        headers = [dims[i].capitalize() for i in varying] + ["Værdi"]
        body = [[*(r[i] for i in varying), r[-1]] for r in rows]
        body, shown_rows, cut = _cut(body, max_rows)
        table_lines = [markdown_table(headers, body, {len(headers) - 1})]
        if cut:
            table_lines.append(cut)
    out.extend(table_lines)

    # Opsummering af lange tidsserier, så modellen ikke skal læse alle rækker
    if time_col in varying and len(periods) > 12 and n_series <= 6:
        out.append(_summarize_series(rows, time_col, other_varying, dims))

    notes = list(rq.notes)
    if meta.footnote:
        notes.append("Fodnote: " + shorten(meta.footnote, 300))
    if "foreløbig" in meta.text.lower():
        notes.append("Tallene er foreløbige og kan blive revideret.")
    if notes:
        out.append("Noter:\n" + "\n".join(f"- {n}" for n in notes))
    out.append(source_line(STATBANK_SOURCE, f"tabel {meta.id} (opdateret {meta.updated_date})"))
    return DataResult("\n\n".join(out), shown_rows)


def _cut(body: list[list[str]], max_rows: int) -> tuple[list[list[str]], int, str]:
    if len(body) <= max_rows:
        return body, len(body), ""
    head = max_rows - 5
    cut_body = body[:head] + [["…"] * len(body[0])] + body[-5:]
    note = (
        f"Viser {max_rows} af {fmt_int(len(body))} rækker (de første {head} og de sidste 5). "
        "Indsnævr filteret for at se resten, f.eks. færre områder eller 'latest:12' for tid."
    )
    return cut_body, max_rows, note


def _summarize_series(rows: list[list[str]], time_col: int, other: list[int], dims: list[str]) -> str:
    lines = ["Opsummering (beregnet af danmark-mcp ud fra alle tal i udtrækket):"]
    series: dict[tuple[str, ...], list[tuple[str, float]]] = {}
    for r in rows:
        x = parse_number(r[-1])
        if x is not None:
            series.setdefault(tuple(r[i] for i in other), []).append((r[time_col], x))
    for key, pts in series.items():
        if not pts:
            continue
        pts.sort()
        lo = min(pts, key=lambda p: p[1])
        hi = max(pts, key=lambda p: p[1])
        name = " / ".join(key) if key else "Serien"
        lines.append(
            f"- {name}: {pts[0][0]} = {fmt_number(pts[0][1])}, {pts[-1][0]} = {fmt_number(pts[-1][1])}; "
            f"min {fmt_number(lo[1])} ({lo[0]}), max {fmt_number(hi[1])} ({hi[0]})."
        )
        # Årsgennemsnit for måneds- og kvartalsdata
        if len(pts[0][0]) > 4 and pts[0][0][:4].isdigit():
            years: dict[str, list[float]] = {}
            for period, x in pts:
                years.setdefault(period[:4], []).append(x)
            full = max(len(v) for v in years.values())
            parts = [
                f"{y}: {fmt_number(round(sum(v) / len(v), 2))}" + ("*" if len(v) < full else "")
                for y, v in years.items()
            ]
            incomplete = " (* = ufuldstændigt år)" if any(p.endswith("*") for p in parts) else ""
            lines.append(f"  Årsgennemsnit: {' · '.join(parts)}{incomplete}")
    return "\n".join(lines)
