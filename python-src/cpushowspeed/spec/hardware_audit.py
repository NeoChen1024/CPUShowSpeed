"""Extract normalized hardware and execution details from cached SPEC integer results."""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv
from cpushowspeed.spec.collect import GENERATIONS
from cpushowspeed.spec.execution_resources import integer, load_disclosure
from cpushowspeed.spec.result_pairing import clock_mhz, disclosure_url, memory_mib, positive, read_checked_bulk

DETAIL_FIELDS = (
    "generation",
    "track",
    "company",
    "system",
    "processor",
    "base_score",
    "peak_score",
    "enabled_chips",
    "enabled_cores",
    "cores_per_chip",
    "threads_per_core",
    "nominal_mhz",
    "max_mhz",
    "l1_cache",
    "l2_cache",
    "l3_cache",
    "other_cache",
    "memory_raw",
    "memory_mib",
    "processor_characteristics",
    "orderable",
    "base_pointer_size",
    "peak_pointer_size",
    "parallelization",
    "os",
    "compiler",
    "compiler_category",
    "test_date",
    "published",
    "base_runtime_quantity",
    "base_runtime_status",
    "base_runtime_min",
    "base_runtime_max",
    "peak_runtime_quantity",
    "peak_runtime_status",
    "peak_runtime_min",
    "peak_runtime_max",
    "disclosure_status",
    "disclosure_url",
    "disclosure_path",
)

COVERAGE_FIELDS = (
    "enabled_chips",
    "enabled_cores",
    "cores_per_chip",
    "threads_per_core",
    "nominal_mhz",
    "max_mhz",
    "l1_cache",
    "l2_cache",
    "l3_cache",
    "other_cache",
    "memory_raw",
    "memory_mib",
    "processor_characteristics",
    "orderable",
    "base_pointer_size",
    "peak_pointer_size",
    "parallelization",
    "os",
    "compiler",
    "compiler_category",
    "base_runtime_min",
    "peak_runtime_min",
    "disclosure_path",
)


def _number(text):
    if text in (None, ""):
        return None
    try:
        value = float(str(text).strip())
    except ValueError:
        return None
    return value if value > 0 else None


def _text(row, *names):
    for name in names:
        value = row.get(name, "").strip()
        if value:
            return value
    return ""


def _cache(row, first, second=None):
    return _text(row, second, first) if second else _text(row, first)


def _detail_rows(generation, rows, raw_dir):
    prefix = "CINT" + generation[3:]
    for original in rows:
        row = {key.strip(): (value or "").strip() for key, value in original.items()}
        benchmark = row.get("Benchmark", "")
        if benchmark not in {prefix, prefix + "rate"}:
            continue
        track = "rate" if benchmark.endswith("rate") else "speed"
        source = disclosure_url(row["Disclosure"])
        detail = load_disclosure(raw_dir, source, generation, track)
        hardware_raw = detail.get("hardware_raw", {})
        hardware = detail.get("hardware", {})
        processor = _text(row, "Processor", "CPU")
        memory_raw = _text(row, "Memory") or hardware_raw.get("memory", "")
        enabled = {
            "enabled_chips": integer(row.get("# Chips") or row.get("# chips") or ""),
            "enabled_cores": integer(row.get("# Cores") or row.get("# cores") or ""),
            "cores_per_chip": integer(row.get("# Cores Per Chip") or row.get("# cores per chip") or ""),
            "threads_per_core": integer(row.get("# Enabled Threads Per Core") or row.get("# Threads Per Core") or ""),
        }
        for key, value in enabled.items():
            if value is None:
                enabled[key] = hardware.get(key)
        nominal = clock_mhz(
            {"Processor MHz": row.get("Processor MHz", ""), "System": row.get("System", "")},
            processor,
        )
        if nominal is None:
            nominal = _number(hardware_raw.get("nominal_mhz"))
        record = {
            "generation": generation,
            "track": track,
            "company": _text(row, "Hardware Vendor", "Company"),
            "system": _text(row, "System"),
            "processor": processor,
            "base_score": positive(row.get("Base Result") or row.get("Baseline")),
            "peak_score": positive(row.get("Peak Result") or row.get("Result")),
            **enabled,
            "nominal_mhz": nominal,
            "max_mhz": _number(hardware_raw.get("max_mhz")),
            "l1_cache": _cache(row, "1st Cache", "1st Level Cache"),
            "l2_cache": _cache(row, "2nd Cache", "2nd Level Cache"),
            "l3_cache": _cache(row, "3rd Cache", "3rd Level Cache"),
            "other_cache": _text(row, "Other Cache"),
            "memory_raw": memory_raw,
            "memory_mib": memory_mib(memory_raw),
            "processor_characteristics": _text(row, "Processor Characteristics")
            or hardware_raw.get("processor_characteristics", ""),
            "orderable": _text(row, "CPU(s) Orderable") or hardware_raw.get("orderable", ""),
            "base_pointer_size": _text(row, "Base Pointer Size"),
            "peak_pointer_size": _text(row, "Peak Pointer Size"),
            "parallelization": _text(row, "Auto Parallelization", "Parallel") or hardware_raw.get("parallel", ""),
            "os": _text(row, "Operating System", "Op. Sys."),
            "compiler": _text(row, "Compiler"),
            "compiler_category": _text(row, "Compiler Category"),
            "test_date": _text(row, "Test Date"),
            "published": _text(row, "Published"),
        }
        modes = detail.get("modes", {})
        for mode in ("base", "peak"):
            mode_info = modes.get(mode, {})
            record[f"{mode}_runtime_quantity"] = mode_info.get("quantity", "")
            record[f"{mode}_runtime_status"] = mode_info.get("status", "")
            record[f"{mode}_runtime_min"] = mode_info.get("minimum")
            record[f"{mode}_runtime_max"] = mode_info.get("maximum")
        record.update(
            disclosure_status=detail.get("status", ""),
            disclosure_url=source,
            disclosure_path=detail.get("source_path", ""),
        )
        yield track, record


def build_hardware_audit(raw_dir, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    details = []
    counts = defaultdict(Counter)
    for generation in GENERATIONS:
        rows, _ = read_checked_bulk(raw_dir / generation / "bulk.csv")
        for track, record in _detail_rows(generation, rows, raw_dir):
            details.append(record)
            counts[generation, track]["rows"] += 1
    write_csv(output_dir / "hardware-details.csv", details, fields=DETAIL_FIELDS, lineterminator="\n")
    coverage = []
    by_group = defaultdict(list)
    for record in details:
        by_group[record["generation"], record["track"]].append(record)
    for (generation, track), rows in sorted(by_group.items()):
        for field in COVERAGE_FIELDS:
            present = sum(record[field] not in (None, "") for record in rows)
            total = len(rows)
            coverage.append(
                dict(
                    generation=generation,
                    track=track,
                    field=field,
                    total_rows=total,
                    present_rows=present,
                    missing_rows=total - present,
                    missing_percent=round(100 * (total - present) / total, 1) if total else 0.0,
                )
            )
    write_csv(output_dir / "hardware-coverage.csv", coverage, fields=list(coverage[0]) if coverage else [], lineterminator="\n")
    return {
        "details": str(output_dir / "hardware-details.csv"),
        "coverage": str(output_dir / "hardware-coverage.csv"),
        "rows": len(details),
        "by_generation": {f"{g}/{t}": c["rows"] for (g, t), c in sorted(counts.items())},
    }


@click.command("audit-hardware")
@click.option("--raw-dir", type=click.Path(path_type=Path), default=Path("data/raw/spec"), show_default=True)
@click.option("--output-dir", type=click.Path(path_type=Path), default=Path("data/derived/spec/hardware-audit"), show_default=True)
def audit_hardware(raw_dir, output_dir):
    """Extract hardware and runtime fields from every cached integer SPEC disclosure."""
    try:
        result = build_hardware_audit(raw_dir, output_dir)
    except (OSError, ValueError, KeyError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, sort_keys=True))


CANDIDATE_FIELDS = (
    "old_generation",
    "new_generation",
    "track",
    "processor_key",
    "old_processor",
    "new_processor",
    "old_system",
    "new_system",
    "old_clock_mhz",
    "new_clock_mhz",
    "chips",
    "old_cores",
    "new_cores",
    "old_enabled_threads_per_core",
    "new_enabled_threads_per_core",
    "old_processor_basis",
    "new_processor_basis",
    "old_memory_mib",
    "new_memory_mib",
    "old_memory_raw",
    "new_memory_raw",
    "memory_class",
    "memory_slots_same",
    "memory_speed_same",
    "memory_ranks_same",
    "cache_match",
    "old_l1_cache",
    "new_l1_cache",
    "old_l2_cache",
    "new_l2_cache",
    "old_l3_cache",
    "new_l3_cache",
    "mismatch_reasons",
    "review_class",
    "hardware_details_joined",
    "old_source_url",
    "new_source_url",
)

CANDIDATE_SUMMARY_FIELDS = (
    "old_generation",
    "new_generation",
    "track",
    "mismatch_reasons",
    "memory_class",
    "cache_match",
    "review_class",
    "pairs",
)


def _normalized(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value).lower()).split())


def _cache_key(row, prefix):
    values = []
    for field in ("l1_cache", "l2_cache", "l3_cache", "other_cache"):
        raw = row.get(f"{prefix}_{field}", "") if prefix else row.get(field, "")
        value = re.sub(r"[^a-z0-9]+", "", str(raw).lower())
        values.append("" if value in {"", "none", "na"} else value)
    return tuple(values)


def _memory_traits(text):
    text = str(text or "")
    slots = re.search(r"\b(\d+)\s*[x×*]\s*\d+(?:\.\d+)?\s*(?:GB|MB|TB)\b", text, re.I)
    speeds = set()
    for match in re.finditer(r"running\s+at\s+(\d+)", text, re.I):
        speeds.add("running:" + match.group(1))
    for match in re.finditer(r"(?:DDR\d?|PC\d)[-/]?[\w]+", text, re.I):
        speeds.add(match.group(0).lower().replace(" ", ""))
    for match in re.finditer(r"\b(\d+(?:\.\d+)?)\s*MHz\b", text, re.I):
        speeds.add("mhz:" + match.group(1))
    ranks = {token.lower() for token in re.findall(r"\b\d+Rx\d+\b", text, re.I)}
    return slots.group(1) if slots else "", frozenset(speeds), frozenset(ranks)


def _candidate_class(row, old, new, joined):
    reasons = []
    try:
        old_clock = float(row["old_clock_mhz"])
        new_clock = float(row["new_clock_mhz"])
    except (TypeError, ValueError):
        old_clock = new_clock = 0.0
    if not (old_clock and new_clock and abs(old_clock / new_clock - 1) <= 0.01):
        reasons.append("clock")
    try:
        old_mem = float(row["old_memory_mib"])
        new_mem = float(row["new_memory_mib"])
    except (TypeError, ValueError):
        old_mem = new_mem = 0.0
    memory_agrees = bool(old_mem and new_mem and old_mem == new_mem)
    if not memory_agrees:
        reasons.append("memory")
    if row.get("old_cores") and row.get("new_cores") and row["old_cores"] != row["new_cores"]:
        reasons.append("cores")
    if (
        row.get("old_enabled_threads_per_core")
        and row.get("new_enabled_threads_per_core")
        and row["old_enabled_threads_per_core"] != row["new_enabled_threads_per_core"]
    ):
        reasons.append("threads")
    same_system = _normalized(row.get("old_system", "")) == _normalized(row.get("new_system", ""))
    if ("broad_family" in (row.get("old_processor_basis", ""), row.get("new_processor_basis", ""))) and not same_system:
        reasons.append("processor_identity")
    if not reasons:
        reasons.append("identity_rule")
    old_traits = _memory_traits(old.get("memory_raw", "") if old else row.get("old_memory_raw", ""))
    new_traits = _memory_traits(new.get("memory_raw", "") if new else row.get("new_memory_raw", ""))
    slots_same = bool(old_traits[0] and new_traits[0] and old_traits[0] == new_traits[0])
    speeds_same = bool(old_traits[1] and new_traits[1] and old_traits[1] == new_traits[1])
    ranks_same = old_traits[2] == new_traits[2]
    if memory_agrees:
        memory_class = "same_capacity"
    elif old_mem and new_mem and slots_same and speeds_same:
        memory_class = "capacity_diff_same_slots_speed"
    elif old_mem and new_mem:
        memory_class = "capacity_diff_other"
    else:
        memory_class = "missing_capacity"
    if old and new:
        cache_match = "same" if _cache_key(old, None) == _cache_key(new, None) else "different"
    else:
        cache_match = "unavailable"
    if "clock" in reasons:
        review_class = "clock_differs"
    elif reasons == ["memory"] and memory_class == "capacity_diff_same_slots_speed" and cache_match == "same":
        review_class = "priority_memory_capacity_only"
    elif reasons == ["memory"] and cache_match == "same":
        review_class = "review_memory_capacity_only"
    elif "memory" in reasons:
        review_class = "review_memory_and_other"
    elif "cores" in reasons or "threads" in reasons:
        review_class = "review_topology"
    else:
        review_class = "review_identity"
    return dict(
        old_memory_raw=(old or {}).get("memory_raw", row.get("old_memory_raw", "")),
        new_memory_raw=(new or {}).get("memory_raw", row.get("new_memory_raw", "")),
        memory_class=memory_class,
        memory_slots_same=slots_same,
        memory_speed_same=speeds_same,
        memory_ranks_same=ranks_same,
        cache_match=cache_match,
        old_l1_cache=(old or {}).get("l1_cache", ""),
        new_l1_cache=(new or {}).get("l1_cache", ""),
        old_l2_cache=(old or {}).get("l2_cache", ""),
        new_l2_cache=(new or {}).get("l2_cache", ""),
        old_l3_cache=(old or {}).get("l3_cache", ""),
        new_l3_cache=(new or {}).get("l3_cache", ""),
        mismatch_reasons=",".join(reasons),
        review_class=review_class,
        hardware_details_joined=bool(old and new),
    )


def build_candidate_audit(pair_dir, hardware_details, output_dir):
    details = {}
    with hardware_details.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            details[row["generation"], row["track"], row["disclosure_url"]] = row
    candidates = []
    for track, filename in (
        ("rate", "integer-rate-generation-pairs.csv"),
        ("speed", "integer-speed-generation-pairs.csv"),
    ):
        path = pair_dir / filename
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                if row.get("match_tier") == "hardware_near":
                    continue
                old = details.get((row["old_generation"], track, row["old_source_url"]))
                new = details.get((row["new_generation"], track, row["new_source_url"]))
                extra = _candidate_class(row, old, new, bool(old and new))
                candidates.append(
                    dict(
                        {key: row.get(key, "") for key in CANDIDATE_FIELDS if key in row},
                        track=track,
                        **extra,
                    )
                )
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(
        output_dir / "candidate-pair-details.csv",
        candidates,
        fields=CANDIDATE_FIELDS,
        lineterminator="\n",
    )
    summary = Counter(
        (
            row["old_generation"],
            row["new_generation"],
            row["track"],
            row["mismatch_reasons"],
            row["memory_class"],
            row["cache_match"],
            row["review_class"],
        )
        for row in candidates
    )
    summary_rows = [
        dict(
            old_generation=key[0],
            new_generation=key[1],
            track=key[2],
            mismatch_reasons=key[3],
            memory_class=key[4],
            cache_match=key[5],
            review_class=key[6],
            pairs=count,
        )
        for key, count in sorted(summary.items())
    ]
    write_csv(
        output_dir / "candidate-summary.csv",
        summary_rows,
        fields=CANDIDATE_SUMMARY_FIELDS,
        lineterminator="\n",
    )
    return {
        "details": str(output_dir / "candidate-pair-details.csv"),
        "summary": str(output_dir / "candidate-summary.csv"),
        "pairs": len(candidates),
        "review_classes": dict(sorted(Counter(row["review_class"] for row in candidates).items())),
    }


@click.command("audit-candidates")
@click.option("--pair-dir", type=click.Path(path_type=Path), default=Path("data/derived/spec/fitting"), show_default=True)
@click.option(
    "--hardware-details",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=Path("data/derived/spec/hardware-audit/hardware-details.csv"),
    show_default=True,
)
@click.option("--output-dir", type=click.Path(path_type=Path), default=Path("data/derived/spec/hardware-audit"), show_default=True)
def audit_candidates(pair_dir, hardware_details, output_dir):
    """Classify excluded SPEC pair candidates against hardware detail records."""
    try:
        result = build_candidate_audit(pair_dir, hardware_details, output_dir)
    except (OSError, ValueError, KeyError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, sort_keys=True))
