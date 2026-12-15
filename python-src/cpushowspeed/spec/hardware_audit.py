"""Extract normalized hardware and execution details from cached SPEC integer results."""

from __future__ import annotations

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
