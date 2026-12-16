"""Review candidate pair classes excluded by SPEC hardware-tier rules."""

from __future__ import annotations

import csv
import json
import re
import statistics
from collections import Counter
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv

DEFAULT_DETAILS = Path("data/derived/spec/hardware-audit/candidate-pair-details.csv")
DEFAULT_OUTPUT = Path("data/derived/spec/hardware-audit")
DEFAULT_RESEARCH_DIR = Path("research/data/spec/hardware-audit")

REVIEW_EXTRA_FIELDS = (
    "old_architecture",
    "new_architecture",
    "architecture_group",
    "clock_ratio",
    "clock_delta_percent",
    "non_x86",
    "clock_only",
    "review_scope",
    "disposition",
    "disposition_reason",
    "manual_review_priority",
    "manual_review_note",
)
SUMMARY_FIELDS = (
    "old_generation",
    "new_generation",
    "track",
    "old_architecture",
    "new_architecture",
    "architecture_group",
    "review_scope",
    "review_class",
    "disposition",
    "pairs",
)


def _architecture(processor_key: str, processor_text: str) -> str:
    text = f"{processor_key} {processor_text}".lower()
    if "itanium" in text:
        return "Itanium"
    if "alpha" in text:
        return "Alpha"
    if "pa-risc" in text or "parisc" in text or re.search(r"\bpa[- ]?(?:7|8)\d", text) or "hp 9000" in text:
        return "PA-RISC"
    if "sparc" in text:
        return "SPARC"
    if "power" in text or "rs64" in text or "powerpc" in text:
        return "POWER"
    if "mips" in text or re.search(r"\br[148]\d{3,4}\b", text) or "sgi" in text:
        return "MIPS"
    if any(marker in text for marker in ("intel", "amd", "xeon", "pentium", "opteron", "athlon", "core", "celeron", "atom")):
        return "x86"
    return "unknown"


def _float(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _classify(row: dict[str, str], old_arch: str, new_arch: str) -> dict[str, str]:
    reasons = {item for item in row.get("mismatch_reasons", "").split(",") if item}
    old_gen = row["old_generation"]
    new_gen = row["new_generation"]
    track = row["track"]
    review_class = row["review_class"]
    arch_group = "non_x86" if "x86" not in (old_arch, new_arch) else "x86"
    if old_arch == "unknown" or new_arch == "unknown" or old_arch != new_arch:
        arch_group = "mixed_or_unknown"

    old_clock = _float(row.get("old_clock_mhz", ""))
    new_clock = _float(row.get("new_clock_mhz", ""))
    clock_ratio = old_clock / new_clock if old_clock and new_clock else None
    clock_delta = (clock_ratio - 1.0) * 100.0 if clock_ratio is not None else None

    if old_gen == "cpu92" and new_gen == "cpu95" and track == "speed" and "clock" in reasons:
        review_scope = "cpu92_cpu95_speed_clock_mismatch"
    elif old_gen == "cpu95" and new_gen == "cpu2000" and track == "speed" and "clock" in reasons:
        review_scope = "cpu95_cpu2000_speed_clock_mismatch"
    elif old_gen == "cpu2000" and new_gen == "cpu2006":
        review_scope = "cpu2000_cpu2006"
    elif old_gen == "cpu2017" and new_gen == "cpu2026" and reasons & {"threads", "cores"}:
        review_scope = "cpu2017_cpu2026_topology"
    elif arch_group == "non_x86":
        review_scope = "non_x86_candidate"
    elif review_class == "review_memory_rank_diff":
        review_scope = "memory_rank_diff"
    elif "clock" in reasons:
        review_scope = "other_clock_mismatch"
    elif review_class == "review_memory_capacity_only":
        review_scope = "memory_capacity_config_review"
    else:
        review_scope = "other_candidate"

    if review_class == "clock_differs":
        disposition = "keep_excluded_clock_difference"
        reason = (
            "Clock differs by more than 1%; do not admit to an equal-clock hardware tier. "
            "Clock-only candidates are retained for a separate clock-scaling study."
        )
    elif review_class == "review_memory_capacity_only":
        disposition = "keep_excluded_memory_configuration_unconfirmed"
        reason = (
            "Cache matches, but DIMM slots/speed are not both confirmed equal; keep excluded pending "
            "manual memory-configuration review."
        )
    elif review_class == "review_memory_rank_diff":
        disposition = "keep_excluded_memory_rank_difference"
        reason = "Cache and DIMM slots/speed agree, but memory rank differs; the capacity-tier rule requires equal ranks."
    elif review_class == "review_topology":
        disposition = "keep_excluded_topology_difference"
        reason = "Core or thread topology differs; keep outside hardware-near cohorts."
    elif review_class == "review_identity":
        disposition = "manual_identity_review_required"
        reason = "Processor identity rule excluded the pair; compare processor/cache wording and capacity manually."
    elif review_class == "review_memory_and_other":
        disposition = "keep_excluded_multiple_hardware_differences"
        reason = "Memory and at least one other hardware field (cache, cores/threads or identity) differ."
    else:
        disposition = "keep_excluded_other"
        reason = "Unclassified hardware mismatch; keep excluded."

    is_target = old_gen == "cpu2000" and new_gen == "cpu2006"
    manual_priority = is_target and review_class in {"review_identity", "review_memory_capacity_only"}
    manual_note = ""
    if review_class == "review_identity":
        manual_note = (
            f"cache={row.get('cache_match', '')}; clock={row.get('old_clock_mhz', '')}->{row.get('new_clock_mhz', '')}; "
            "verify whether processor naming and cache reporting are equivalent."
        )
    elif review_class == "review_memory_capacity_only":
        manual_note = (
            f"slots_same={row.get('memory_slots_same', '')}; speed_same={row.get('memory_speed_same', '')}; "
            f"ranks_same={row.get('memory_ranks_same', '')}; old={row.get('old_memory_raw', '')}; new={row.get('new_memory_raw', '')}"
        )
    return {
        "old_architecture": old_arch,
        "new_architecture": new_arch,
        "architecture_group": arch_group,
        "clock_ratio": f"{clock_ratio:.6f}" if clock_ratio is not None else "",
        "clock_delta_percent": f"{clock_delta:.3f}" if clock_delta is not None else "",
        "non_x86": str(arch_group == "non_x86").lower(),
        "clock_only": str(reasons == {"clock"}).lower(),
        "review_scope": review_scope,
        "disposition": disposition,
        "disposition_reason": reason,
        "manual_review_priority": str(manual_priority).lower(),
        "manual_review_note": manual_note,
    }


def _format_counts(mapping: dict) -> dict[str, int]:
    return {str(key): value for key, value in sorted(mapping.items())}


def build_candidate_review(details: Path, output_dir: Path, research_dir: Path) -> dict[str, object]:
    if not details.exists():
        raise ValueError(f"missing candidate pair details: {details}; run `cpushowspeed spec audit-candidates` first")
    rows = []
    with details.open(encoding="utf-8", newline="") as stream:
        for original in csv.DictReader(stream):
            old_arch = _architecture(original.get("processor_key", ""), original.get("old_processor", ""))
            new_arch = _architecture(original.get("processor_key", ""), original.get("new_processor", ""))
            extra = _classify(original, old_arch, new_arch)
            rows.append({**original, **extra})

    base_fields = [field for field in (rows[0].keys() if rows else []) if field not in REVIEW_EXTRA_FIELDS]
    detail_fields = tuple(base_fields) + REVIEW_EXTRA_FIELDS
    summary_counter = Counter(
        (
            row["old_generation"],
            row["new_generation"],
            row["track"],
            row["old_architecture"],
            row["new_architecture"],
            row["architecture_group"],
            row["review_scope"],
            row["review_class"],
            row["disposition"],
        )
        for row in rows
    )
    summary_rows = [
        {
            "old_generation": key[0],
            "new_generation": key[1],
            "track": key[2],
            "old_architecture": key[3],
            "new_architecture": key[4],
            "architecture_group": key[5],
            "review_scope": key[6],
            "review_class": key[7],
            "disposition": key[8],
            "pairs": count,
        }
        for key, count in sorted(summary_counter.items())
    ]
    priority_fields = (
        "old_generation",
        "new_generation",
        "track",
        "processor_key",
        "old_system",
        "new_system",
        "old_processor",
        "new_processor",
        "old_clock_mhz",
        "new_clock_mhz",
        "old_memory_raw",
        "new_memory_raw",
        "cache_match",
        "memory_class",
        "memory_slots_same",
        "memory_speed_same",
        "memory_ranks_same",
        "mismatch_reasons",
        "review_class",
        "review_scope",
        "disposition",
        "manual_review_note",
        "old_source_url",
        "new_source_url",
    )
    priority_rows = [
        {field: row.get(field, "") for field in priority_fields} for row in rows if row["manual_review_priority"] == "true"
    ]
    clock_rows = [row for row in rows if row["clock_only"] == "true"]

    output_dir.mkdir(parents=True, exist_ok=True)
    research_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "candidate-review-details.csv", rows, fields=detail_fields, lineterminator="\n")
    write_csv(output_dir / "candidate-review-summary.csv", summary_rows, fields=SUMMARY_FIELDS, lineterminator="\n")
    write_csv(output_dir / "candidate-review-priority.csv", priority_rows, fields=priority_fields, lineterminator="\n")
    write_csv(output_dir / "clock-scaling-candidates.csv", clock_rows, fields=detail_fields, lineterminator="\n")
    write_csv(research_dir / "candidate-review-summary.csv", summary_rows, fields=SUMMARY_FIELDS, lineterminator="\n")
    write_csv(research_dir / "candidate-review-priority.csv", priority_rows, fields=priority_fields, lineterminator="\n")

    architectures = Counter(row["old_architecture"] for row in rows)
    non_x86_by_arch = Counter(row["old_architecture"] for row in rows if row["non_x86"] == "true")
    non_x86_by_gen = Counter(
        (row["old_generation"], row["new_generation"], row["track"]) for row in rows if row["non_x86"] == "true"
    )
    cpu2000_2006 = [row for row in rows if row["old_generation"] == "cpu2000" and row["new_generation"] == "cpu2006"]
    cpu2017_2026 = [row for row in rows if row["old_generation"] == "cpu2017" and row["new_generation"] == "cpu2026"]
    clock_cpu92_95 = [
        row
        for row in rows
        if row["old_generation"] == "cpu92"
        and row["new_generation"] == "cpu95"
        and row["track"] == "speed"
        and "clock" in row["mismatch_reasons"].split(",")
    ]
    clock_cpu95_2000 = [
        row
        for row in rows
        if row["old_generation"] == "cpu95"
        and row["new_generation"] == "cpu2000"
        and row["track"] == "speed"
        and "clock" in row["mismatch_reasons"].split(",")
    ]
    rank_diff = [row for row in rows if row["review_class"] == "review_memory_rank_diff"]
    ratios = [float(row["clock_ratio"]) for row in clock_cpu92_95 + clock_cpu95_2000 if row["clock_ratio"]]
    summary = {
        "total_candidates": len(rows),
        "architecture_counts": _format_counts(architectures),
        "non_x86_total": sum(non_x86_by_arch.values()),
        "non_x86_by_architecture": _format_counts(non_x86_by_arch),
        "non_x86_by_generation": {f"{key[0]}->{key[1]} {key[2]}": count for key, count in sorted(non_x86_by_gen.items())},
        "disposition_counts": _format_counts(Counter(row["disposition"] for row in rows)),
        "review_scope_counts": _format_counts(Counter(row["review_scope"] for row in rows)),
        "clock_mismatch_review": {
            "cpu92_to_cpu95_speed_rows": len(clock_cpu92_95),
            "cpu92_to_cpu95_clock_only_rows": sum(row["clock_only"] == "true" for row in clock_cpu92_95),
            "cpu95_to_cpu2000_speed_rows": len(clock_cpu95_2000),
            "cpu95_to_cpu2000_clock_only_rows": sum(row["clock_only"] == "true" for row in clock_cpu95_2000),
            "clock_only_total": len(clock_rows),
            "clock_ratio_min": f"{min(ratios):.6f}" if ratios else "",
            "clock_ratio_median": f"{statistics.median(ratios):.6f}" if ratios else "",
            "clock_ratio_max": f"{max(ratios):.6f}" if ratios else "",
        },
        "cpu2000_to_cpu2006": {
            "total": len(cpu2000_2006),
            "cache_same": sum(row["cache_match"] == "same" for row in cpu2000_2006),
            "cache_different": sum(row["cache_match"] == "different" for row in cpu2000_2006),
            "memory_ranks_same": sum(row["memory_ranks_same"] == "True" for row in cpu2000_2006),
            "review_classes": _format_counts(Counter(row["review_class"] for row in cpu2000_2006)),
            "dispositions": _format_counts(Counter(row["disposition"] for row in cpu2000_2006)),
            "manual_review_rows": sum(row["manual_review_priority"] == "true" for row in cpu2000_2006),
        },
        "cpu2017_to_cpu2026": {
            "total": len(cpu2017_2026),
            "review_topology_rows": sum(row["review_class"] == "review_topology" for row in cpu2017_2026),
            "topology_or_thread_mismatch_rows": sum(
                bool(set(row["mismatch_reasons"].split(",")) & {"threads", "cores"}) for row in cpu2017_2026
            ),
        },
        "memory_rank_diff_total": len(rank_diff),
        "memory_rank_diff_by_generation": {
            f"{key[0]}->{key[1]} {key[2]}": count
            for key, count in sorted(
                Counter((row["old_generation"], row["new_generation"], row["track"]) for row in rank_diff).items()
            )
        },
        "manual_review_rows": len(priority_rows),
        "decision": "keep_excluded_pending_manual_configuration_review",
        "decision_notes": [
            "No candidate is automatically promoted into a production hardware tier.",
            "Clock mismatches remain excluded; 79 clock-only pairs (65 in CPU92->CPU95 and CPU95->CPU2000 speed) are isolated for a separate clock-scaling study.",
            "CPU2000->CPU2006 has no rank-different rows; 167/177 candidates also differ in cache and remain excluded.",
            "Non-x86 candidates follow the same exclusion decisions; 126 rows are summarized by architecture rather than admitted automatically.",
        ],
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


@click.command("review-candidates")
@click.option("--details", type=click.Path(path_type=Path), default=DEFAULT_DETAILS, show_default=True)
@click.option("--output-dir", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
@click.option("--research-dir", type=click.Path(path_type=Path), default=DEFAULT_RESEARCH_DIR, show_default=True)
def review_candidates_command(details: Path, output_dir: Path, research_dir: Path) -> None:
    """Review excluded SPEC candidate pairs and write disposition summaries."""
    try:
        summary = build_candidate_review(details, output_dir, research_dir)
    except (OSError, ValueError, KeyError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(summary, sort_keys=True))
