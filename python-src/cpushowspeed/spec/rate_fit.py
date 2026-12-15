"""Exploratory adjacent-suite integer-rate fitting from official SPEC exports."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import click
from cpushowspeed.database.curated_tables import DATABASE
from cpushowspeed.database.observation_store import connect, inputs_digest, spec_results
from cpushowspeed.spec.result_pairing import (
    HARDWARE_TIERS,
    INTERVAL_FIELDS,
    PAIR_FIELDS,
    Result,
    automatic_pairs,
    ratio_statistics,
)

GENERATIONS = ("cpu95", "cpu2000", "cpu2006", "cpu2017", "cpu2026")
MODES = ("base", "peak")
METHOD_VERSION = "integer-rate-fit-v6-memory-capacity"
POINT_FIELDS = (
    "mode",
    "old_generation",
    "new_generation",
    "tier",
    "old_result_id",
    "new_result_id",
    "old_source_url",
    "new_source_url",
    "old_system",
    "new_system",
    "old_processor",
    "new_processor",
    "chips",
    "old_score",
    "new_score",
    "old_per_new_ratio",
    "processor_key",
)
FACTOR_FIELDS = (
    "method_version",
    "scenario",
    "old_generation",
    "new_generation",
    "mode",
    "candidate_pairings",
    "fit_pairings",
    "system_groups",
    "processor_configs",
    "factor_old_per_new",
    "cluster_bootstrap_95_low",
    "cluster_bootstrap_95_high",
    "config_ratio_min",
    "config_ratio_max",
    "heldout_median_absolute_pct_error",
    "loglog_slope_diagnostic",
    "inputs_sha256",
    "pair_export_sha256",
    "heldout_p95_absolute_pct_error",
    *INTERVAL_FIELDS,
)

FACTOR_FIELDS = (*FACTOR_FIELDS, "model_center_p95_percent")


def collect_rate(db) -> dict[str, list[Result]]:
    """Integer-rate results per suite, keyed by resolved system model and processor entity."""
    return {generation: spec_results(db, generation, "rate") for generation in GENERATIONS}


def _fit_edges(results: dict[str, list[Result]]) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    pairs: list[dict[str, object]] = []
    edges: list[dict[str, object]] = []
    for old, new in zip(GENERATIONS, GENERATIONS[1:]):
        cohort = automatic_pairs(results, old, new)
        pairs.extend(cohort)
        edge = {"old_generation": old, "new_generation": new}
        for mode in MODES:
            edge["strict", mode] = ratio_statistics(cohort, mode, HARDWARE_TIERS)
        edges.append(edge)
    pairs.sort(key=lambda row: (str(row["old_generation"]), str(row["old_result_id"]), str(row["new_result_id"])))
    return pairs, edges


def _chain(edges: list[dict[str, object]], scenario: str, mode: str) -> dict[str, object]:
    factors = {GENERATIONS[0]: 1.0}
    for edge in edges:
        fit = edge[scenario, mode]
        if fit is None:
            return {"status": "disconnected", "relative_to": "CPU95 integer rate score", "factors": factors}
        factors[str(edge["new_generation"])] = factors[str(edge["old_generation"])] * float(fit["factor_old_per_new"])
    return {"status": "exploratory_chain_only", "relative_to": "CPU95 integer rate score", "factors": factors}


def analyze_rate_generations(database: Path, output_dir: Path, research_dir: Path) -> dict[str, object]:
    with connect(database) as db:
        results = collect_rate(db)
        digest = inputs_digest(db)
    pairs, edges = _fit_edges(results)
    nonadjacent = []
    for old_index, old in enumerate(GENERATIONS):
        for new in GENERATIONS[old_index + 2 :]:
            candidates = automatic_pairs(results, old, new)
            nonadjacent.append(
                {
                    "old_generation": old,
                    "new_generation": new,
                    "candidate_pairings": len(candidates),
                    "hardware_pairings": sum(row["match_tier"] in HARDWARE_TIERS for row in candidates),
                    "base": ratio_statistics(candidates, "base"),
                    "peak": ratio_statistics(candidates, "peak"),
                }
            )
    output_dir.mkdir(parents=True, exist_ok=True)
    research_dir.mkdir(parents=True, exist_ok=True)
    records_path = output_dir / "integer-rate-source-records.csv"
    with records_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(Result.__dataclass_fields__), lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            {k: json.dumps(v, sort_keys=True) if isinstance(v, dict) else v for k, v in asdict(item).items()}
            for generation in GENERATIONS
            for item in results[generation]
        )
    pair_path = output_dir / "integer-rate-generation-pairs.csv"
    with pair_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=PAIR_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(pairs)
    point_path = output_dir / "integer-rate-scatter-points.csv"
    points = []
    for mode in MODES:
        for pair in pairs:
            ratio = pair[f"{mode}_ratio"]
            if ratio == "":
                continue
            points.append(
                {
                    "mode": mode,
                    "old_generation": pair["old_generation"],
                    "new_generation": pair["new_generation"],
                    "tier": pair["match_tier"],
                    "old_result_id": pair["old_result_id"],
                    "new_result_id": pair["new_result_id"],
                    "old_source_url": pair["old_source_url"],
                    "new_source_url": pair["new_source_url"],
                    "old_system": pair["old_system"],
                    "new_system": pair["new_system"],
                    "old_processor": pair["old_processor"],
                    "new_processor": pair["new_processor"],
                    "chips": pair["chips"],
                    "old_score": pair[f"old_{mode}"],
                    "new_score": pair[f"new_{mode}"],
                    "old_per_new_ratio": ratio,
                    "processor_key": pair["processor_key"],
                }
            )
    with point_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=POINT_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(points)
    pair_hash = hashlib.sha256(pair_path.read_bytes()).hexdigest()
    factor_path = research_dir / "integer-rate-factors.csv"
    with factor_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FACTOR_FIELDS, lineterminator="\n")
        writer.writeheader()
        for edge in edges:
            old, new = str(edge["old_generation"]), str(edge["new_generation"])
            for mode in MODES:
                fit = edge["strict", mode] or {}
                writer.writerow(
                    {
                        "method_version": METHOD_VERSION,
                        "scenario": "strict",
                        "old_generation": old,
                        "new_generation": new,
                        "mode": mode,
                        "candidate_pairings": sum(
                            pair["old_generation"] == old and pair["new_generation"] == new for pair in pairs
                        ),
                        "fit_pairings": fit.get("candidate_pairings_used", 0),
                        "system_groups": fit.get("system_groups", 0),
                        "processor_configs": fit.get("processor_configs", 0),
                        **{name: fit.get(name, "") for name in FACTOR_FIELDS[9:16]},
                        **{
                            name: fit.get(name, "")
                            for name in ("heldout_p95_absolute_pct_error", "model_center_p95_percent", *INTERVAL_FIELDS)
                        },
                        "inputs_sha256": digest,
                        "pair_export_sha256": pair_hash,
                    }
                )
    chain_path = research_dir / "integer-rate-cpu95-relative-chain.csv"
    with chain_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("method_version", "scenario", "mode", "generation", "cpu95_rate_equivalent_per_score", "status"),
            lineterminator="\n",
        )
        writer.writeheader()
        for mode in MODES:
            chain = _chain(edges, "strict", mode)
            for generation in GENERATIONS:
                writer.writerow(
                    {
                        "method_version": METHOD_VERSION,
                        "scenario": "strict",
                        "mode": mode,
                        "generation": generation,
                        "cpu95_rate_equivalent_per_score": chain["factors"].get(generation, ""),
                        "status": chain["status"],
                    }
                )
    summary = {
        "method_version": METHOD_VERSION,
        "scope": "integer rate, CPU95 through CPU2026; dependent submission pairings retained",
        "source_records": {generation: len(results[generation]) for generation in GENERATIONS},
        "database": str(database),
        "inputs_sha256": digest,
        "pair_records": str(pair_path),
        "source_record_export": str(records_path),
        "scatter_points": str(point_path),
        "factor_csv": str(factor_path),
        "chain_csv": str(chain_path),
        "nonadjacent_diagnostics": nonadjacent,
        "edges": [
            {
                "old_generation": edge["old_generation"],
                "new_generation": edge["new_generation"],
                "fits": {mode: edge["strict", mode] for mode in MODES},
            }
            for edge in edges
        ],
        "limitations": [
            "CPU95 rate is an internal reference; the separate CPU92 rate fit supplies the VAX throughput anchor",
            "rate copy counts are absent from bulk CSV and have not been checked against every per-result disclosure",
            "pairs share a resolved system model, processor entity and chip count; a family-level processor needs the clock check",
            "hardware-near matches use bulk fields, not a full OS/compiler/tuning audit",
            "repeated submission pairings are dependent; processor-configuration medians limit their fit weight",
        ],
    }
    summary_path = output_dir / "integer-rate-generation-fit.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    summary["summary_file"] = str(summary_path)
    return summary


@click.command("fit-rate-generations")
@click.option("--database", type=click.Path(path_type=Path, dir_okay=False), default=DATABASE, show_default=True)
@click.option("--output-dir", type=click.Path(path_type=Path), default=Path("data/derived/spec/fitting"), show_default=True)
@click.option("--research-dir", type=click.Path(path_type=Path), default=Path("research/data/spec/fitting"), show_default=True)
def fit_rate_generations_command(database: Path, output_dir: Path, research_dir: Path) -> None:
    """Fit CPU95–CPU2026 integer-rate overlaps from the built database and export the paired scores."""
    try:
        summary = analyze_rate_generations(database, output_dir, research_dir)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps({"summary_file": summary["summary_file"], "source_records": summary["source_records"]}, sort_keys=True))
