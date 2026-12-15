"""Compare SPEC adjacent-suite fits with and without the memory-capacity-only tier."""

from __future__ import annotations

import json
import math
from pathlib import Path

import click
import numpy as np
from cpushowspeed.calibration_stats import bootstrap_log_means
from cpushowspeed.database.curated_tables import DATABASE
from cpushowspeed.database.observation_store import connect, spec_results
from cpushowspeed.research_io import write_csv
from cpushowspeed.spec.rate_chain import SEED as RATE_SEED
from cpushowspeed.spec.rate_chain import configuration_logs
from cpushowspeed.spec.rate_fit import GENERATIONS as RATE_GENERATIONS
from cpushowspeed.spec.rate_fit import collect_rate
from cpushowspeed.spec.result_pairing import automatic_pairs, ratio_statistics
from cpushowspeed.spec.speed_chain import GENERATIONS as SPEED_GENERATIONS
from cpushowspeed.spec.speed_chain import SEED as SPEED_SEED

MEMORY_TIER = "hardware_near_memory_capacity"
BASE_TIERS = {"hardware_near"}
EXTENDED_TIERS = BASE_TIERS | {MEMORY_TIER}
EDGE_FIELDS = (
    "track",
    "old_generation",
    "new_generation",
    "mode",
    "base_pairings",
    "base_systems",
    "base_configs",
    "base_factor",
    "base_ci_low",
    "base_ci_high",
    "base_heldout_p95",
    "extended_pairings",
    "extended_systems",
    "extended_configs",
    "extended_factor",
    "extended_ci_low",
    "extended_ci_high",
    "extended_heldout_p95",
    "memory_tier_pairs",
    "added_pairings",
    "added_configs",
    "factor_change_pct",
    "ci_width_change_pct",
)
CHAIN_FIELDS = (
    "track",
    "mode",
    "reference_generation",
    "generation",
    "base_factor",
    "base_ci_low",
    "base_ci_high",
    "extended_factor",
    "extended_ci_low",
    "extended_ci_high",
    "factor_change_pct",
    "ci_width_change_pct",
)


def _stats_fields(prefix, stats):
    if stats is None:
        return {f"{prefix}_{name}": "" for name in ("pairings", "systems", "configs", "factor", "ci_low", "ci_high", "heldout_p95")}
    return {
        f"{prefix}_pairings": stats["candidate_pairings_used"],
        f"{prefix}_systems": stats["system_groups"],
        f"{prefix}_configs": stats["processor_configs"],
        f"{prefix}_factor": stats["factor_old_per_new"],
        f"{prefix}_ci_low": stats["cluster_bootstrap_95_low"],
        f"{prefix}_ci_high": stats["cluster_bootstrap_95_high"],
        f"{prefix}_heldout_p95": stats["model_center_p95_percent"],
    }


def _pct_change(new, old):
    if not new or not old:
        return ""
    return 100 * (float(new) / float(old) - 1)


def _tracks(database):
    with connect(database) as db:
        rate = collect_rate(db)
        speed = {g: spec_results(db, g, "speed") for g in SPEED_GENERATIONS}
    return [
        ("rate", RATE_GENERATIONS, rate, RATE_SEED),
        ("speed", SPEED_GENERATIONS, speed, SPEED_SEED),
    ]


def build_sensitivity(database, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    edge_rows, chain_rows = [], []
    tier_counts = {}
    for track, generations, results, seed in _tracks(database):
        edges = list(zip(generations, generations[1:]))
        edge_data = []
        for old, new in edges:
            pairs = automatic_pairs(results, old, new)
            base_cohort = [row for row in pairs if row["match_tier"] == "hardware_near"]
            extended_cohort = [row for row in pairs if row["match_tier"] in EXTENDED_TIERS]
            memory_pairs = sum(row["match_tier"] == MEMORY_TIER for row in pairs)
            if memory_pairs:
                tier_counts[f"{track}:{old}-{new}"] = memory_pairs
            for mode in ("base", "peak"):
                base_stats = ratio_statistics(base_cohort, mode, BASE_TIERS)
                extended_stats = ratio_statistics(extended_cohort, mode, EXTENDED_TIERS)
                row = dict(
                    track=track,
                    old_generation=old,
                    new_generation=new,
                    mode=mode,
                    **_stats_fields("base", base_stats),
                    **_stats_fields("extended", extended_stats),
                    memory_tier_pairs=memory_pairs,
                )
                if base_stats and extended_stats:
                    row["added_pairings"] = extended_stats["candidate_pairings_used"] - base_stats["candidate_pairings_used"]
                    row["added_configs"] = extended_stats["processor_configs"] - base_stats["processor_configs"]
                    row["factor_change_pct"] = _pct_change(extended_stats["factor_old_per_new"], base_stats["factor_old_per_new"])
                    base_width = base_stats["cluster_bootstrap_95_high"] / base_stats["cluster_bootstrap_95_low"]
                    extended_width = extended_stats["cluster_bootstrap_95_high"] / extended_stats["cluster_bootstrap_95_low"]
                    row["ci_width_change_pct"] = _pct_change(extended_width, base_width)
                else:
                    row["added_pairings"] = ""
                    row["added_configs"] = ""
                    row["factor_change_pct"] = ""
                    row["ci_width_change_pct"] = ""
                edge_rows.append(row)
                edge_data.append(
                    dict(
                        old=old,
                        new=new,
                        mode=mode,
                        base=base_stats,
                        extended=extended_stats,
                        base_cohort=base_cohort,
                        extended_cohort=extended_cohort,
                    )
                )

        for mode in ("base", "peak"):
            base_draws = np.zeros(10000)
            extended_draws = np.zeros(10000)
            base_log = 0.0
            extended_log = 0.0
            base_points = [base_log]
            extended_points = [extended_log]
            base_draw_points = [base_draws]
            extended_draw_points = [extended_draws]
            usable = True
            for item in [entry for entry in edge_data if entry["mode"] == mode]:
                if item["base"] is None or item["extended"] is None:
                    usable = False
                    break
                base_logs = configuration_logs(item["base_cohort"], mode)
                extended_logs = configuration_logs(item["extended_cohort"], mode)
                stream = (
                    f"{mode}:{item['old']}-{item['new']}:strict" if track == "rate" else f"speed:{mode}:{item['old']}-{item['new']}"
                )
                base_draws = base_draws + bootstrap_log_means(base_logs, seed, stream, 10000)
                extended_draws = extended_draws + bootstrap_log_means(extended_logs, seed, stream, 10000)
                base_log += item["base"]["log_factor"]
                extended_log += item["extended"]["log_factor"]
                base_points.append(base_log)
                extended_points.append(extended_log)
                base_draw_points.append(base_draws)
                extended_draw_points.append(extended_draws)
            if not usable:
                continue
            for index, generation in enumerate(generations):
                base_factor = math.exp(base_points[index])
                extended_factor = math.exp(extended_points[index])
                base_low, base_high = np.quantile(np.exp(base_draw_points[index]), [0.025, 0.975], method="linear")
                ext_low, ext_high = np.quantile(np.exp(extended_draw_points[index]), [0.025, 0.975], method="linear")
                base_width = base_high / base_low
                ext_width = ext_high / ext_low
                chain_rows.append(
                    dict(
                        track=track,
                        mode=mode,
                        reference_generation=generations[0],
                        generation=generation,
                        base_factor=base_factor,
                        base_ci_low=float(base_low),
                        base_ci_high=float(base_high),
                        extended_factor=extended_factor,
                        extended_ci_low=float(ext_low),
                        extended_ci_high=float(ext_high),
                        factor_change_pct=_pct_change(extended_factor, base_factor),
                        ci_width_change_pct=_pct_change(ext_width, base_width),
                    )
                )
    write_csv(output_dir / "memory-capacity-edge-comparison.csv", edge_rows, fields=EDGE_FIELDS, lineterminator="\n")
    write_csv(output_dir / "memory-capacity-chain-comparison.csv", chain_rows, fields=CHAIN_FIELDS, lineterminator="\n")
    summary = {
        "edge_comparison": str(output_dir / "memory-capacity-edge-comparison.csv"),
        "chain_comparison": str(output_dir / "memory-capacity-chain-comparison.csv"),
        "memory_tier_pairs": tier_counts,
        "total_memory_tier_pairs": sum(tier_counts.values()),
    }
    (output_dir / "memory-capacity-sensitivity.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


@click.command("audit-memory-capacity")
@click.option("--database", type=click.Path(path_type=Path, dir_okay=False), default=DATABASE, show_default=True)
@click.option("--output-dir", type=click.Path(path_type=Path), default=Path("data/derived/spec/memory-capacity"), show_default=True)
def audit_memory_capacity_command(database, output_dir):
    """Compare rate and speed edge factors with and without memory-capacity-only pairs."""
    try:
        result = build_sensitivity(database, output_dir)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(result, sort_keys=True))
