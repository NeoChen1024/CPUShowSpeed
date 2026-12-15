"""Inventory SPEC89/92 systems, missing hardware fields, and bridge candidates."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv
from cpushowspeed.spec.source_fields import collect_cpu92_rate, collect_speed92

SNAPSHOT_CSV = Path("data/raw/spec89/v2.0.0/csv")
DEFAULT_AGGREGATE = Path("data/raw/spec89/aggregate89-plus-helman.csv")
DEFAULT_RAW_SPEC = Path("data/raw/spec")
DEFAULT_CPU92_RATE = Path("data/derived/spec/cpu92-rate/cpu92-rate-records.csv")
DEFAULT_OBSERVATIONS = Path("data/curated/observation.jsonl")
DEFAULT_SOURCES = Path("data/curated/source.jsonl")
DEFAULT_ALPHA_BRIEF = Path("research/data/spec/cpu92-dec-alpha-openvms-1992.csv")
DEFAULT_HP700_BRIEF = Path("research/data/spec/cpu92-hp700-brief-1992-systems.csv")
DEFAULT_ALPHA_SPEC_SHEETS = Path("research/data/spec/cpu92-dec-alpha-osf1-spec-sheets-1993-systems.csv")
DEFAULT_DECSTATION_REPORT = Path("research/data/spec/cpu89-decstation-1992-systems.csv")
DEFAULT_VAX_REPORT = Path("research/data/spec/cpu89-dec-vax-4000-6000-1992-systems.csv")
DEFAULT_VAXSTATION_REPORT = Path("research/data/spec/cpu89-dec-vaxstation-1992-systems.csv")
DEFAULT_ALPHA_BRIEFS = Path("research/data/spec/cpu92-dec-alpha-performance-briefs-1992-1993-systems.csv")

HARDWARE_FIELDS = ("cpu", "clock", "cache", "os", "compiler", "chips", "cores", "threads", "memory")
SNAPSHOT_SPEC_FIELDS = ("SPECint89", "SPECfp89", "SPECmark89")
SYSTEM_FIELDS = (
    "system",
    "record_ids",
    "rows",
    "source_ids",
    "source_urls",
    "has_specint89",
    "specint89_values",
    "has_specfp89",
    "specfp89_values",
    "has_specmark89",
    "specmark89_values",
    "cpu_values",
    "clock_mhz_values",
    "cache_values",
    "os_values",
    "compiler_values",
    "missing_hardware_fields",
    "missing_score_fields",
    "bridge_roles",
    "existing_spec92_roles",
    "backlog_status",
)
SPEC92_SYSTEM_FIELDS = (
    "match_key",
    "system_names",
    "processor_values",
    "clock_mhz_values",
    "chips_values",
    "tracks",
    "record_count",
    "result_ids",
    "peak_scores",
    "base_scores",
    "memory_mib_values",
    "memory_raw_values",
    "primary_cache_values",
    "secondary_cache_values",
    "other_cache_values",
    "os_values",
    "compiler_values",
    "missing_hardware_fields",
    "source_urls",
    "matched_spec89_systems",
)
EXISTING_SCORE_FIELDS = (
    "source_class",
    "record_id",
    "source_id",
    "system",
    "match_key",
    "metric",
    "score",
    "mode",
    "os_condition",
    "source_url",
    "locator",
    "matched_spec89_systems",
)
BRIDGE_TABLE_FIELDS = (
    "bridge_id",
    "record_id",
    "source_id",
    "system",
    "match_key",
    "bridge_type",
    "measurement_type",
    "source_date",
    "SPECint89",
    "SPECint92",
    "SPECmark89",
    "SPECfp92",
    "operating_system",
    "cpu",
    "clock_mhz",
    "cache",
    "chips",
    "cores",
    "threads",
    "memory",
    "missing_hardware_fields",
    "missing_score_fields",
    "usable_for_int89_int92",
    "record_source_url",
    "bridge_source_url",
    "page_table",
    "notes",
)
CANDIDATE_FIELDS = (
    "candidate_kind",
    "candidate_id",
    "spec89_system",
    "spec89_record_ids",
    "spec89_specint89",
    "spec89_specmark89",
    "spec89_cpu",
    "spec89_clock_mhz",
    "spec89_cache",
    "spec89_os",
    "spec89_compiler",
    "spec89_missing_hardware_fields",
    "spec92_source",
    "spec92_system",
    "spec92_metric_or_track",
    "spec92_scores",
    "spec92_processor",
    "spec92_clock_mhz",
    "spec92_chips",
    "spec92_memory",
    "spec92_cache",
    "spec92_os",
    "spec92_compiler",
    "spec92_missing_hardware_fields",
    "candidate_status",
    "hardware_match_notes",
    "already_in_bridge_table",
    "spec89_source_urls",
    "spec92_source_urls",
)
TARGET_FIELDS = (
    "system",
    "record_ids",
    "specint89_values",
    "missing_hardware_fields",
    "SPECmark89_values",
    "source_ids",
    "source_urls",
)
LEAD_FIELDS = (
    "lead_type",
    "lead_id",
    "target",
    "status",
    "location_or_url",
    "notes",
    "updated_or_date",
    "source_id",
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _values(rows: list[dict[str, str]], field: str) -> list[str]:
    return sorted({str(row.get(field, "")).strip() for row in rows if str(row.get(field, "")).strip()})


def _joined(values, separator=" | "):
    return separator.join(sorted({str(value).strip() for value in values if value is not None and str(value).strip()}))


def _match_key(name: str) -> str:
    text = name.lower().replace("&", " and ")
    text = re.sub(r"\(r\)|\(tm\)|®|™", "", text)
    text = text.replace("hewlett-packard", "hewlett packard").replace("hewlett packard", "hp")
    text = text.replace("digital equipment", "dec").replace("sun microsystems", "sun").replace("silicon graphics", "sgi")
    text = re.sub(r"\bseries\s+700\b", "", text)
    text = re.sub(r"\b(model|series|server|workstation|system|personal)\b", " ", text)
    text = re.sub(r"\b(axp|alpha)\b", " ", text)
    text = text.replace("+", "plus")
    return re.sub(r"[^a-z0-9]+", "", text)


def _missing_hardware(values: dict[str, list[str] | str]) -> list[str]:
    missing = []
    for field in HARDWARE_FIELDS:
        value = values.get(field, [])
        if isinstance(value, str):
            present = bool(value.strip())
        else:
            present = any(str(item).strip() for item in value if item is not None)
        if not present:
            missing.append(field)
    return missing


def _spec89_hardware(rows: list[dict[str, str]]) -> dict[str, list[str] | str]:
    return {
        "cpu": _values(rows, "cpu_raw"),
        "clock": _values(rows, "clock_MHz_raw"),
        "cache": _values(rows, "cache_raw"),
        "os": _values(rows, "operating_system"),
        "compiler": _values(rows, "compiler"),
        "chips": [],
        "cores": [],
        "threads": [],
        "memory": [],
    }


def _result_values(records, field):
    return [str(getattr(record, field)) for record in records if getattr(record, field) not in (None, "")]


def _raw_values(records, *names):
    values = []
    for record in records:
        raw = record.raw_fields
        value = next((raw[name] for name in names if raw.get(name) not in (None, "")), None)
        if value is not None and str(value).strip():
            values.append(str(value).strip())
    return values


def _spec92_hardware(records):
    caches = []
    for record in records:
        if record.track == "rate":
            caches.append((record.raw_fields.get("primary_cache", ""), record.raw_fields.get("secondary_cache", ""), ""))
        else:
            caches.append(
                (
                    record.raw_fields.get("Primary Cache", ""),
                    record.raw_fields.get("Secondary Cache", ""),
                    record.raw_fields.get("Other Cache", ""),
                )
            )
    memory_raw = _raw_values(records, "memory", "Memory")
    return {
        "cpu": _result_values(records, "processor"),
        "clock": _result_values(records, "clock_mhz"),
        "cache": {
            "primary": _joined(cache[0] for cache in caches),
            "secondary": _joined(cache[1] for cache in caches),
            "other": _joined(cache[2] for cache in caches),
        },
        "os": _result_values(records, "os"),
        "compiler": _result_values(records, "compiler"),
        "chips": _result_values(records, "chips"),
        "cores": [],
        "threads": [],
        "memory_mib": _result_values(records, "memory_mib"),
        "memory_raw": memory_raw,
    }


def _score_items(records):
    entries = []
    for record in records:
        for mode, value in (("base", record.base), ("peak", record.peak)):
            if value is not None:
                entries.append(f"{record.track}:{mode}={value}")
    return _joined(entries)


def _candidate_status(spec89_int89, spec92_metrics, hardware_notes, vendor_int89=False):
    has_int92 = any("SPECint92" in item or "speed" in item for item in spec92_metrics)
    has_int89 = bool(spec89_int89) or vendor_int89
    if has_int89 and has_int92:
        if "clock_mismatch" in hardware_notes:
            return "direct_overlap_clock_mismatch"
        if vendor_int89:
            return "direct_overlap_vendor_brief_needs_review"
        return "direct_overlap_needs_hardware_review"
    if has_int92 and not has_int89:
        return "needs_specint89"
    if has_int89 and not has_int92:
        return "needs_specint92"
    return "needs_int89_and_int92"


def _conversion_notes(spec89_hw, spec92_hw):
    notes = []
    spec89_clocks = spec89_hw["clock"]
    spec92_clocks = spec92_hw["clock"]
    if spec89_clocks and spec92_clocks:
        old = set()
        for item in spec89_clocks:
            for value in re.findall(r"\d+(?:\.\d+)?", item):
                old.add(float(value))
        new = {float(item) for item in spec92_clocks if re.fullmatch(r"\d+(?:\.\d+)?", str(item))}
        if old and new and not any(abs(a / b - 1) <= 0.01 for a in old for b in new if b):
            notes.append(f"clock_mismatch={sorted(old)}<->{sorted(new)}")
    if not spec89_hw["cpu"]:
        notes.append("spec89_cpu_missing")
    if spec89_hw["cpu"] and spec92_hw["cpu"]:
        notes.append(f"spec89_cpu={_joined(spec89_hw['cpu'], ';')};spec92_cpu={_joined(spec92_hw['cpu'], ';')}")
    return ";".join(notes)


def _system_report_scores(rows: list[dict[str, str]], source_class: str) -> list[dict[str, str]]:
    out = []
    for row in rows:
        memory_raw = f"{row.get('memory_mb', '')} MB" if row.get("memory_mb") else ""
        cache_raw = row.get("cache", "")
        if not cache_raw and row.get("cache_instr_kb"):
            cache_raw = f"{row.get('cache_instr_kb', '')}/{row.get('cache_data_kb', '')} KB"
        if row.get("primary_cache"):
            cache_raw = "; ".join(
                value
                for value in (
                    row.get("primary_cache", ""),
                    row.get("secondary_cache", ""),
                    row.get("other_cache", ""),
                )
                if value and value.lower() != "none"
            )
        compiler = row.get("compiler", "") or "; ".join(
            value for value in (row.get("c_compiler", ""), row.get("fortran_compiler", "")) if value
        )
        source_id = row.get("source_document") or row.get("source_order_number") or row.get("source_title", "")
        for metric in ("SPECmark89", "SPECint89", "SPECfp89", "SPECint92", "SPECfp92"):
            score = row.get(metric, "").strip()
            if not score:
                continue
            out.append(
                dict(
                    source_class=source_class,
                    record_id=row["record_id"],
                    source_id=source_id,
                    system=row["system"],
                    match_key=_match_key(row["system"]),
                    metric=metric,
                    score=score,
                    mode="",
                    os_condition=row.get("operating_system", ""),
                    source_url=row.get("source_url", ""),
                    locator=f"PDF pp. {row.get('pdf_page_range', '')}; printed pp. {row.get('printed_page_range', '')}",
                    processor=row.get("processor", ""),
                    clock_mhz=row.get("clock_mhz", ""),
                    memory_raw=memory_raw,
                    cache=cache_raw,
                    compiler=compiler,
                    chips=row.get("chips", ""),
                )
            )
    return out


def build_backlog(
    snapshot: Path,
    aggregate: Path,
    raw_spec: Path,
    cpu92_rate: Path,
    observations: Path,
    sources_path: Path,
    alpha_brief: Path,
    hp700_brief: Path,
    alpha_spec_sheets: Path,
    decstation_report: Path,
    vax_report: Path,
    vaxstation_report: Path,
    alpha_briefs: Path,
    output_dir: Path,
) -> dict[str, object]:
    aggregate_rows = _read_csv(aggregate)
    bridge_rows = _read_csv(snapshot / "csv" / "bridges89_92.csv")
    gap_rows = _read_csv(snapshot / "csv" / "gaps.csv")
    lead_rows = _read_csv(snapshot / "csv" / "recovery_leads.csv")
    aggregate_by_id = {row["record_id"]: row for row in aggregate_rows}
    source_urls = {}
    if sources_path.exists():
        for line in sources_path.read_text().splitlines():
            row = json.loads(line)
            source_urls[row["source_id"]] = row.get("url", "")
    source_urls.update({row["source_id"]: row.get("url", "") for row in lead_rows})

    rate = collect_cpu92_rate(cpu92_rate, raw_spec if raw_spec.exists() else None)
    speed, _ = collect_speed92(raw_spec)
    netlib = rate + speed

    curated_rows = []
    if observations.exists():
        for line in observations.read_text().splitlines():
            row = json.loads(line)
            if row.get("metric_id") in {"SPECint92", "SPECrate_int92", "SPECrate_base_int92"}:
                curated_rows.append(
                    dict(
                        source_class="dec_n3909_curated",
                        record_id=row.get("result_id", ""),
                        source_id=row.get("source_id", ""),
                        system=row.get("system", ""),
                        match_key=_match_key(row.get("system", "")),
                        metric=row.get("metric_id", ""),
                        score=row.get("value", ""),
                        mode=row.get("mode", ""),
                        os_condition=(row.get("conditions") or {}).get("os", ""),
                        source_url=source_urls.get(row.get("source_id", ""), ""),
                        locator=row.get("locator", ""),
                    )
                )
    alpha_rows = _read_csv(alpha_brief) if alpha_brief.exists() else []
    alpha_existing = [
        dict(
            source_class="dec_alpha_openvms_1992",
            record_id=row["record_id"],
            source_id=row["source_document_number"],
            system=row["system"],
            match_key=_match_key(row["system"]),
            metric=row["metric"],
            score=row["reported_score"],
            mode="",
            os_condition=row.get("operating_system", ""),
            source_url=row.get("source_url", ""),
            locator=f"PDF p.{row.get('pdf_page', '')}; printed p.{row.get('printed_page', '')}",
        )
        for row in alpha_rows
        if row.get("metric") in {"SPECint92", "SPECrate_int92", "SPECrate_base_int92"}
    ]
    hp_rows = _read_csv(hp700_brief) if hp700_brief.exists() else []
    hp_existing = []
    for row in hp_rows:
        memory_raw = f"{row.get('memory_mb', '')} MB"
        cache_raw = f"{row.get('cache_instr_kb', '')}/{row.get('cache_data_kb', '')} KB"
        compiler = "; ".join(value for value in (row.get("c_compiler", ""), row.get("fortran_compiler", "")) if value)
        for metric in ("SPECmark89", "SPECint89", "SPECfp89", "SPECint92", "SPECfp92"):
            score = row.get(metric, "").strip()
            if not score:
                continue
            hp_existing.append(
                dict(
                    source_class="hp700_performance_brief",
                    record_id=row["record_id"],
                    source_id=row.get("source_order_number", ""),
                    system=row["system"],
                    match_key=_match_key(row["system"]),
                    metric=metric,
                    score=score,
                    mode="",
                    os_condition=row.get("operating_system", ""),
                    source_url=row.get("source_url", ""),
                    locator=f"PDF pp. {row.get('pdf_page_range', '')}; printed pp. {row.get('printed_page_range', '')}",
                    processor=row.get("processor", ""),
                    clock_mhz=row.get("clock_mhz", ""),
                    memory_raw=memory_raw if row.get("memory_mb") else "",
                    cache=cache_raw if row.get("cache_instr_kb") else "",
                    compiler=compiler,
                )
            )
    alpha_sheets_rows = _read_csv(alpha_spec_sheets) if alpha_spec_sheets.exists() else []
    alpha_sheets_existing = []
    for row in alpha_sheets_rows:
        memory_raw = f"{row.get('memory_mb', '')} MB"
        cache_raw = "; ".join(
            value
            for value in (
                row.get("primary_cache", ""),
                row.get("secondary_cache", ""),
                row.get("other_cache", ""),
            )
            if value and value.lower() != "none"
        )
        compiler = "; ".join(value for value in (row.get("c_compiler", ""), row.get("fortran_compiler", "")) if value)
        for metric in ("SPECint92", "SPECfp92"):
            score = row.get(metric, "").strip()
            if not score:
                continue
            alpha_sheets_existing.append(
                dict(
                    source_class="dec_alpha_osf1_spec_sheets_1993",
                    record_id=row["record_id"],
                    source_id=row.get("source_document", ""),
                    system=row["system"],
                    match_key=_match_key(row["system"]),
                    metric=metric,
                    score=score,
                    mode="",
                    os_condition=row.get("operating_system", ""),
                    source_url=row.get("source_url", ""),
                    locator=f"PDF pp. {row.get('pdf_page_range', '')}; printed pp. {row.get('printed_page_range', '')}",
                    processor=row.get("processor", ""),
                    clock_mhz=row.get("clock_mhz", ""),
                    memory_raw=memory_raw if row.get("memory_mb") else "",
                    cache=cache_raw,
                    compiler=compiler,
                    chips=row.get("chips", ""),
                )
            )
    decstation_rows = _read_csv(decstation_report) if decstation_report.exists() else []
    vax_rows = _read_csv(vax_report) if vax_report.exists() else []
    vaxstation_rows = _read_csv(vaxstation_report) if vaxstation_report.exists() else []
    alpha_briefs_rows = _read_csv(alpha_briefs) if alpha_briefs.exists() else []
    existing_scores = (
        curated_rows
        + alpha_existing
        + hp_existing
        + alpha_sheets_existing
        + _system_report_scores(decstation_rows, "decstation_performance_summary_1992")
        + _system_report_scores(vax_rows, "dec_vax_performance_reports_1992")
        + _system_report_scores(vaxstation_rows, "dec_vaxstation_performance_summary_1992")
        + _system_report_scores(alpha_briefs_rows, "dec_alpha_performance_briefs_1992_1993")
    )

    # Group CPU92 Netlib records by canonical system key plus processor/clock configuration.
    netlib_groups = defaultdict(list)
    for record in netlib:
        clock = round(record.clock_mhz, 1) if record.clock_mhz is not None else None
        netlib_groups[(_match_key(record.system), record.processor_key, clock)].append(record)

    # Group existing non-Netlib SPEC92 scores by system key and source.
    existing_groups = defaultdict(list)
    for row in existing_scores:
        existing_groups[(row["match_key"], row["source_class"], row["source_id"])].append(row)

    # SPEC89 systems by canonical key.
    spec89_by_key = defaultdict(list)
    for row in aggregate_rows:
        spec89_by_key[_match_key(row["system_normalized"])].append(row)
    spec89_system_by_key = defaultdict(set)
    for row in aggregate_rows:
        spec89_system_by_key[_match_key(row["system_normalized"])].add(row["system_normalized"])
    all_spec89_systems = defaultdict(list)
    for row in aggregate_rows:
        all_spec89_systems[row["system_normalized"]].append(row)

    # Bridge table rows enriched from the aggregate record.
    bridge_table = []
    bridge_roles_by_system = defaultdict(set)
    for row in bridge_rows:
        record = aggregate_by_id.get(row["record_id"], {})
        system = record.get("system_normalized") or row.get("system", "")
        role = (
            "integer_89_92_source"
            if row.get("SPECint89", "").strip() and row.get("SPECint92", "").strip()
            else "specmark89_bridge_source"
        )
        bridge_roles_by_system[system].add(role)
        hw = _spec89_hardware([record] if record else [])
        missing = _missing_hardware(hw)
        missing_scores = [field for field in SNAPSHOT_SPEC_FIELDS if not row.get(field, "").strip()]
        bridge_table.append(
            dict(
                bridge_id=row["bridge_id"],
                record_id=row["record_id"],
                source_id=row["source_id"],
                system=system,
                match_key=_match_key(system),
                bridge_type=row["bridge_type"],
                measurement_type=row["measurement_type"],
                source_date=row["source_date"],
                SPECint89=row.get("SPECint89", ""),
                SPECint92=row.get("SPECint92", ""),
                SPECmark89=row.get("SPECmark89", ""),
                SPECfp92=row.get("SPECfp92", ""),
                operating_system=row.get("operating_system", "") or record.get("operating_system", ""),
                cpu="; ".join(hw["cpu"]),
                clock_mhz="; ".join(hw["clock"]),
                cache="; ".join(hw["cache"]),
                chips="",
                cores="",
                threads="",
                memory="",
                missing_hardware_fields=";".join(missing),
                missing_score_fields=";".join(missing_scores),
                usable_for_int89_int92=str(bool(row.get("SPECint89", "").strip() and row.get("SPECint92", "").strip())).lower(),
                record_source_url=record.get("source_url", ""),
                bridge_source_url=row.get("source_url", ""),
                page_table=row.get("page_table", ""),
                notes=row.get("notes", ""),
            )
        )

    # Matched additional candidates between SPEC89 systems and existing SPEC92 sources.
    candidates = []
    candidate_roles_by_key = defaultdict(set)
    existing_keys = {group_key[0] for group_key in existing_groups}
    for key in sorted(set(spec89_by_key) & (set(group_key[0] for group_key in netlib_groups) | existing_keys)):
        # netlib groups matching this key
        for group_key, records in sorted(netlib_groups.items()):
            if group_key[0] != key:
                continue
            spec89_rows = spec89_by_key[key]
            spec89_systems = spec89_system_by_key[key]
            spec89_hw = _spec89_hardware(spec89_rows)
            spec92_hw = _spec92_hardware(records)
            spec89_int89 = _joined(_score_values(spec89_rows, "SPECint89"))
            spec89_mark89 = _joined(_score_values(spec89_rows, "SPECmark89"))
            scores = _score_items(records)
            metrics = [f"netlib_speed" if r.track == "speed" else "netlib_rate" for r in records]
            notes = _conversion_notes(spec89_hw, spec92_hw)
            candidate_roles_by_key[key].add("netlib_speed" if any(r.track == "speed" for r in records) else "netlib_rate")
            candidates.append(
                dict(
                    candidate_kind="netlib_system_match",
                    candidate_id=f"netlib:{key}:{group_key[1] or ''}:{group_key[2]}",
                    spec89_system="; ".join(sorted(spec89_systems)),
                    spec89_record_ids=_joined(row["record_id"] for row in spec89_rows),
                    spec89_specint89=spec89_int89,
                    spec89_specmark89=spec89_mark89,
                    spec89_cpu="; ".join(spec89_hw["cpu"]),
                    spec89_clock_mhz="; ".join(spec89_hw["clock"]),
                    spec89_cache="; ".join(spec89_hw["cache"]),
                    spec89_os="; ".join(spec89_hw["os"]),
                    spec89_compiler="; ".join(spec89_hw["compiler"]),
                    spec89_missing_hardware_fields=";".join(_missing_hardware(spec89_hw)),
                    spec92_source="netlib_cpu92",
                    spec92_system=_joined(r.system for r in records),
                    spec92_metric_or_track=";".join(sorted(set(metrics))),
                    spec92_scores=scores,
                    spec92_processor="; ".join(spec92_hw["cpu"]),
                    spec92_clock_mhz="; ".join(spec92_hw["clock"]),
                    spec92_chips="; ".join(spec92_hw["chips"]),
                    spec92_memory="; ".join(spec92_hw["memory_raw"]),
                    spec92_cache="; ".join(
                        value
                        for value in (
                            spec92_hw["cache"]["primary"],
                            spec92_hw["cache"]["secondary"],
                            spec92_hw["cache"]["other"],
                        )
                        if value
                    ),
                    spec92_os="; ".join(spec92_hw["os"]),
                    spec92_compiler="; ".join(spec92_hw["compiler"]),
                    spec92_missing_hardware_fields=";".join(
                        _missing_hardware(
                            {
                                "cpu": spec92_hw["cpu"],
                                "clock": spec92_hw["clock"],
                                "cache": [spec92_hw["cache"]["primary"], spec92_hw["cache"]["secondary"]],
                                "os": spec92_hw["os"],
                                "compiler": spec92_hw["compiler"],
                                "chips": spec92_hw["chips"],
                                "memory": spec92_hw["memory_mib"],
                            }
                        )
                    ),
                    candidate_status=_candidate_status(spec89_int89, metrics, notes),
                    hardware_match_notes=notes,
                    already_in_bridge_table=str(any(_match_key(row["system"]) == key for row in bridge_rows)).lower(),
                    spec89_source_urls=_joined(row["source_url"] for row in spec89_rows),
                    spec92_source_urls=_joined(r.source_url for r in records),
                )
            )
        for group_key, rows in sorted(existing_groups.items()):
            if group_key[0] != key:
                continue
            spec89_rows = spec89_by_key[key]
            spec89_systems = spec89_system_by_key[key]
            spec89_hw = _spec89_hardware(spec89_rows)
            spec89_int89 = _joined(_score_values(spec89_rows, "SPECint89"))
            spec89_mark89 = _joined(_score_values(spec89_rows, "SPECmark89"))
            metric_list = [row["metric"] for row in rows]
            scores = _joined(f"{row['metric']}={row['score']}" for row in rows)
            candidate_roles_by_key[key].add(group_key[1])
            spec92_cpu = [row.get("processor", "") for row in rows if row.get("processor")]
            spec92_clock = [row.get("clock_mhz", "") for row in rows if row.get("clock_mhz")]
            spec92_cache = [row.get("cache", "") for row in rows if row.get("cache")]
            spec92_compiler = [row.get("compiler", "") for row in rows if row.get("compiler")]
            spec92_memory = [row.get("memory_raw", "") for row in rows if row.get("memory_raw")]
            spec92_chips = [str(row.get("chips", "")) for row in rows if row.get("chips")]
            spec92_os = [row.get("os_condition", "") for row in rows if row.get("os_condition")]
            notes = _conversion_notes(
                spec89_hw,
                {
                    "cpu": spec92_cpu,
                    "clock": spec92_clock,
                    "cache": spec92_cache,
                    "os": spec92_os,
                    "compiler": spec92_compiler,
                    "chips": spec92_chips,
                    "memory": spec92_memory,
                },
            )
            vendor_int89 = any(row["metric"] == "SPECint89" for row in rows)
            candidates.append(
                dict(
                    candidate_kind=f"{group_key[1]}_system_match",
                    candidate_id=f"{group_key[1]}:{key}:{group_key[2]}",
                    spec89_system="; ".join(sorted(spec89_systems)),
                    spec89_record_ids=_joined(row["record_id"] for row in spec89_rows),
                    spec89_specint89=spec89_int89,
                    spec89_specmark89=spec89_mark89,
                    spec89_cpu="; ".join(spec89_hw["cpu"]),
                    spec89_clock_mhz="; ".join(spec89_hw["clock"]),
                    spec89_cache="; ".join(spec89_hw["cache"]),
                    spec89_os="; ".join(spec89_hw["os"]),
                    spec89_compiler="; ".join(spec89_hw["compiler"]),
                    spec89_missing_hardware_fields=";".join(_missing_hardware(spec89_hw)),
                    spec92_source=group_key[2],
                    spec92_system=_joined(row["system"] for row in rows),
                    spec92_metric_or_track=";".join(sorted(set(metric_list))),
                    spec92_scores=scores,
                    spec92_processor=_joined(spec92_cpu, "; "),
                    spec92_clock_mhz=_joined(spec92_clock, "; "),
                    spec92_chips=_joined(spec92_chips, "; "),
                    spec92_memory=_joined(spec92_memory, "; "),
                    spec92_cache=_joined(spec92_cache, "; "),
                    spec92_os=_joined(spec92_os, "; "),
                    spec92_compiler=_joined(spec92_compiler, "; "),
                    spec92_missing_hardware_fields=";".join(
                        _missing_hardware(
                            {
                                "cpu": spec92_cpu,
                                "clock": spec92_clock,
                                "cache": spec92_cache,
                                "os": spec92_os,
                                "compiler": spec92_compiler,
                                "chips": spec92_chips,
                                "memory": spec92_memory,
                            }
                        )
                    ),
                    candidate_status=_candidate_status(spec89_int89, metric_list, notes, vendor_int89=vendor_int89),
                    hardware_match_notes=notes,
                    already_in_bridge_table=str(any(_match_key(row["system"]) == key for row in bridge_rows)).lower(),
                    spec89_source_urls=_joined(row["source_url"] for row in spec89_rows),
                    spec92_source_urls=_joined(row["source_url"] for row in rows),
                )
            )

    # System inventory.
    system_rows = []
    for system, rows in sorted(all_spec89_systems.items()):
        hw = _spec89_hardware(rows)
        missing = _missing_hardware(hw)
        missing_scores = [field for field in SNAPSHOT_SPEC_FIELDS if not _values(rows, field)]
        key = _match_key(system)
        has_int89 = bool(_values(rows, "SPECint89"))
        has_spec92_int92 = any(
            ("SPECint92" in item["spec92_metric_or_track"] or "speed" in item["spec92_metric_or_track"])
            for item in candidates
            if item["spec89_system"] and system in item["spec89_system"].split("; ")
        )
        in_integer_bridge = "integer_89_92_source" in bridge_roles_by_system.get(system, set())
        if has_int89 and in_integer_bridge:
            status = "source_paired_integer_bridge"
        elif has_int89 and has_spec92_int92:
            status = "direct_overlap_needs_hardware_review"
        elif has_int89:
            status = "needs_spec92_source"
        elif has_spec92_int92:
            status = "mark_only_with_spec92_match"
        elif _values(rows, "SPECmark89"):
            status = "mark_only_no_spec92_match"
        else:
            status = "no_score"
        system_rows.append(
            dict(
                system=system,
                record_ids=_joined(row["record_id"] for row in rows),
                rows=len(rows),
                source_ids=_joined(row["source_id"] for row in rows),
                source_urls=_joined(row["source_url"] for row in rows),
                has_specint89=str(has_int89).lower(),
                specint89_values=_joined(_values(rows, "SPECint89")),
                has_specfp89=str(bool(_values(rows, "SPECfp89"))).lower(),
                specfp89_values=_joined(_values(rows, "SPECfp89")),
                has_specmark89=str(bool(_values(rows, "SPECmark89"))).lower(),
                specmark89_values=_joined(_values(rows, "SPECmark89")),
                cpu_values=" | ".join(hw["cpu"]),
                clock_mhz_values=" | ".join(hw["clock"]),
                cache_values=" | ".join(hw["cache"]),
                os_values=" | ".join(hw["os"]),
                compiler_values=" | ".join(hw["compiler"]),
                missing_hardware_fields=";".join(missing),
                missing_score_fields=";".join(missing_scores),
                bridge_roles=";".join(sorted(bridge_roles_by_system.get(system, set()))),
                existing_spec92_roles=";".join(sorted(candidate_roles_by_key.get(key, set()))),
                backlog_status=status,
            )
        )

    # CPU92 Netlib system/configuration inventory.
    netlib_rows = []
    for (key, _processor_key, clock), records in sorted(
        netlib_groups.items(), key=lambda item: (item[0][0], str(item[0][1]), item[0][2] or -1)
    ):
        hw = _spec92_hardware(records)
        missing = _missing_hardware(
            {
                "cpu": hw["cpu"],
                "clock": hw["clock"],
                "cache": [hw["cache"]["primary"], hw["cache"]["secondary"]],
                "os": hw["os"],
                "compiler": hw["compiler"],
                "chips": hw["chips"],
                "memory": hw["memory_mib"],
            }
        )
        netlib_rows.append(
            dict(
                match_key=key,
                system_names=_joined(r.system for r in records),
                processor_values=" | ".join(hw["cpu"]),
                clock_mhz_values=" | ".join(hw["clock"]),
                chips_values=" | ".join(hw["chips"]),
                tracks=";".join(sorted({r.track for r in records})),
                record_count=len(records),
                result_ids=_joined(r.result_id for r in records),
                peak_scores=_joined(f"{r.track}:{r.peak}" for r in records if r.peak is not None),
                base_scores=_joined(f"{r.track}:{r.base}" for r in records if r.base is not None),
                memory_mib_values=" | ".join(hw["memory_mib"]),
                memory_raw_values=" | ".join(hw["memory_raw"]),
                primary_cache_values=hw["cache"]["primary"],
                secondary_cache_values=hw["cache"]["secondary"],
                other_cache_values=hw["cache"]["other"],
                os_values=" | ".join(hw["os"]),
                compiler_values=" | ".join(hw["compiler"]),
                missing_hardware_fields=";".join(missing),
                source_urls=_joined(r.source_url for r in records),
                matched_spec89_systems=_joined(spec89_system_by_key.get(key, [])),
            )
        )

    existing_rows = []
    for row in existing_scores:
        existing_rows.append(
            {
                **{field: row.get(field, "") for field in EXISTING_SCORE_FIELDS if field != "matched_spec89_systems"},
                "matched_spec89_systems": _joined(spec89_system_by_key.get(row["match_key"], [])),
            }
        )

    # Targets with SPECint89 but no existing SPEC92 score match.
    targets = [
        dict(
            system=row["system"],
            record_ids=row["record_ids"],
            specint89_values=row["specint89_values"],
            missing_hardware_fields=row["missing_hardware_fields"],
            SPECmark89_values=row["specmark89_values"],
            source_ids=row["source_ids"],
            source_urls=row["source_urls"],
        )
        for row in system_rows
        if row["has_specint89"] == "true" and row["backlog_status"] in {"needs_spec92_source"}
    ]

    leads = []
    for row in gap_rows:
        leads.append(
            dict(
                lead_type="snapshot_gap",
                lead_id=row.get("gap_id", ""),
                target=row.get("item", ""),
                status=row.get("status", ""),
                location_or_url=row.get("lead_url", ""),
                notes=row.get("notes", ""),
                updated_or_date=row.get("updated", ""),
                source_id="",
            )
        )
    for row in lead_rows:
        leads.append(
            dict(
                lead_type="recovery_lead",
                lead_id=row.get("source_id", ""),
                target=row.get("target", ""),
                status="historical_location_recorded",
                location_or_url=row.get("historical_location", ""),
                notes=row.get("notes", ""),
                updated_or_date=row.get("publication_date", ""),
                source_id=row.get("source_id", ""),
            )
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "spec89-systems.csv", system_rows, fields=SYSTEM_FIELDS, lineterminator="\n")
    write_csv(output_dir / "spec92-netlib-systems.csv", netlib_rows, fields=SPEC92_SYSTEM_FIELDS, lineterminator="\n")
    write_csv(output_dir / "spec92-existing-scores.csv", existing_rows, fields=EXISTING_SCORE_FIELDS, lineterminator="\n")
    write_csv(output_dir / "bridge-table-rows.csv", bridge_table, fields=BRIDGE_TABLE_FIELDS, lineterminator="\n")
    write_csv(output_dir / "bridge-candidates.csv", candidates, fields=CANDIDATE_FIELDS, lineterminator="\n")
    write_csv(output_dir / "specint89-without-spec92.csv", targets, fields=TARGET_FIELDS, lineterminator="\n")
    write_csv(output_dir / "source-leads.csv", leads, fields=LEAD_FIELDS, lineterminator="\n")

    bridge_missing = Counter()
    for row in bridge_table:
        if row["usable_for_int89_int92"] == "true":
            for field in row["missing_hardware_fields"].split(";"):
                if field:
                    bridge_missing[field] += 1
    candidate_counts = Counter(row["candidate_status"] for row in candidates)
    status_counts = Counter(row["backlog_status"] for row in system_rows)
    summary = {
        "spec89_rows": len(aggregate_rows),
        "spec89_systems": len(system_rows),
        "spec89_systems_with_specint89": sum(row["has_specint89"] == "true" for row in system_rows),
        "spec89_systems_missing_hardware": dict(
            Counter(field for row in system_rows for field in row["missing_hardware_fields"].split(";") if field)
        ),
        "spec89_backlog_status": dict(status_counts),
        "bridge_table_rows": len(bridge_table),
        "bridge_table_integer_rows": sum(row["usable_for_int89_int92"] == "true" for row in bridge_table),
        "bridge_table_integer_systems": len({row["system"] for row in bridge_table if row["usable_for_int89_int92"] == "true"}),
        "bridge_table_integer_missing_hardware": dict(bridge_missing),
        "cpu92_netlib_records": len(netlib),
        "cpu92_netlib_rate_records": len(rate),
        "cpu92_netlib_speed_records": len(speed),
        "cpu92_netlib_configurations": len(netlib_rows),
        "existing_spec92_score_rows": len(existing_rows),
        "existing_hp700_brief_systems": len(hp_rows),
        "existing_hp700_brief_score_rows": len(hp_existing),
        "existing_alpha_osf1_spec_sheet_systems": len(alpha_sheets_rows),
        "existing_alpha_osf1_spec_sheet_score_rows": len(alpha_sheets_existing),
        "existing_decstation_report_systems": len(decstation_rows),
        "existing_vax_report_systems": len(vax_rows),
        "existing_vaxstation_report_systems": len(vaxstation_rows),
        "existing_alpha_briefs_systems": len(alpha_briefs_rows),
        "additional_bridge_candidates": len(candidates),
        "additional_candidate_status": dict(candidate_counts),
        "specint89_systems_without_spec92": len(targets),
        "source_gap_rows": len(gap_rows),
        "recovery_lead_rows": len(lead_rows),
        "output_dir": str(output_dir),
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


def _score_values(rows, field):
    return [row.get(field, "").strip() for row in rows if row.get(field, "").strip()]


@click.command("audit-backlog")
@click.option("--snapshot", type=click.Path(path_type=Path), default=SNAPSHOT_CSV.parent, show_default=True)
@click.option("--aggregate", type=click.Path(path_type=Path), default=DEFAULT_AGGREGATE, show_default=True)
@click.option("--raw-spec", type=click.Path(path_type=Path), default=DEFAULT_RAW_SPEC, show_default=True)
@click.option("--cpu92-rate", type=click.Path(path_type=Path), default=DEFAULT_CPU92_RATE, show_default=True)
@click.option("--observations", type=click.Path(path_type=Path), default=DEFAULT_OBSERVATIONS, show_default=True)
@click.option("--sources", "sources_path", type=click.Path(path_type=Path), default=DEFAULT_SOURCES, show_default=True)
@click.option("--alpha-brief", type=click.Path(path_type=Path), default=DEFAULT_ALPHA_BRIEF, show_default=True)
@click.option("--hp700-brief", type=click.Path(path_type=Path), default=DEFAULT_HP700_BRIEF, show_default=True)
@click.option("--alpha-spec-sheets", type=click.Path(path_type=Path), default=DEFAULT_ALPHA_SPEC_SHEETS, show_default=True)
@click.option("--decstation-report", type=click.Path(path_type=Path), default=DEFAULT_DECSTATION_REPORT, show_default=True)
@click.option("--vax-report", type=click.Path(path_type=Path), default=DEFAULT_VAX_REPORT, show_default=True)
@click.option("--vaxstation-report", type=click.Path(path_type=Path), default=DEFAULT_VAXSTATION_REPORT, show_default=True)
@click.option("--alpha-briefs", type=click.Path(path_type=Path), default=DEFAULT_ALPHA_BRIEFS, show_default=True)
@click.option("--output-dir", type=click.Path(path_type=Path), default=Path("data/derived/spec89/backlog"), show_default=True)
def audit_backlog_command(
    snapshot: Path,
    aggregate: Path,
    raw_spec: Path,
    cpu92_rate: Path,
    observations: Path,
    sources_path: Path,
    alpha_brief: Path,
    hp700_brief: Path,
    alpha_spec_sheets: Path,
    decstation_report: Path,
    vax_report: Path,
    vaxstation_report: Path,
    alpha_briefs: Path,
    output_dir: Path,
) -> None:
    """Inventory SPEC89/92 systems, hardware-field gaps, and bridge candidates."""
    try:
        result = build_backlog(
            snapshot,
            aggregate,
            raw_spec,
            cpu92_rate,
            observations,
            sources_path,
            alpha_brief,
            hp700_brief,
            alpha_spec_sheets,
            decstation_report,
            vax_report,
            vaxstation_report,
            alpha_briefs,
            output_dir,
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, sort_keys=True))
