"""Analytic IBM 1410 ADP-mix reconstruction from documented instruction timings."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv

DEFAULT_WEIGHTS = Path("research/data/classic/mix-study/weights.csv")
DEFAULT_TIMINGS = Path("research/data/classic/mix-study/ibm-1410-core-timings.csv")
DEFAULT_OUTPUT = Path("research/data/classic/mix-study")

CORE_CYCLE_US = 4.5
LONGBOTTOM_ADP_KIPS = 11.0
BASELINE_FIELD_LENGTH = 3
BASELINE_LOGICAL_PROXY = "branch"

CATEGORY_ORDER = (
    ("Fixed Point Add/Subtract", "add"),
    ("Fixed Point Multiply", "mul"),
    ("Fixed Point Divide", "div"),
    ("Branch", "branch"),
    ("Compare", "compare"),
    ("Transfer 8 characters", "transfer"),
    ("Logical", "logical"),
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _weights(path: Path) -> dict[str, float]:
    rows = _read_csv(path)
    categories = {label: category for label, category in CATEGORY_ORDER}
    selected: dict[str, float] = {}
    for row in rows:
        if row["mix"] != "ADP Mix":
            continue
        category = categories.get(row["operation"])
        if category is None:
            raise ValueError(f"unexpected ADP weight category {row['operation']}")
        selected[category] = float(row["weight"])
    if len(selected) != len(CATEGORY_ORDER):
        raise ValueError("ADP weight categories changed")
    if abs(sum(selected.values()) - 1.0) > 1e-9:
        raise ValueError("ADP weights do not sum to one")
    return selected


def _validate_timings(path: Path) -> dict[str, dict[str, str]]:
    rows = {row["timing_id"]: row for row in _read_csv(path)}
    required = {
        "add": ("ibm1410-add-two-fields", "1.5 * R * B"),
        "mul": ("ibm1410-multiply", "2.5 * M + 1.5"),
        "div": ("ibm1410-divide", "6.5 * Q"),
        "branch": ("ibm1410-branch-unconditional", "L + 2"),
        "compare": ("ibm1410-compare", "L + 1 + A + B"),
        "transfer": ("ibm1410-move-data", "L + 1 + A + 1.5 * B"),
    }
    for timing_id, formula_part in required.values():
        if timing_id not in rows:
            raise ValueError(f"missing timing row {timing_id}")
        if formula_part not in rows[timing_id]["timing_formula_us"]:
            raise ValueError(f"timing formula mismatch for {timing_id}")
    return rows


def _times(length: int, logical_proxy: str, recomplement: bool) -> dict[str, float]:
    extra_recomplement = 1.5 * length if recomplement else 0.0
    add = CORE_CYCLE_US * (11 + 1 + length + 1.5 * length + extra_recomplement)
    multiply = CORE_CYCLE_US * (11 + 1 + 2.5 * length + (2.5 * length + 1.5) * (2.5 * length + 3))
    divide = CORE_CYCLE_US * (11 + 1 + 6.5 * length * (length + 1.5 * (length + 2)))
    branch = CORE_CYCLE_US * (7 + 2)
    compare = CORE_CYCLE_US * (11 + 1 + length + length)
    transfer = CORE_CYCLE_US * (12 + 1 + 8 + 1.5 * 8)
    logical = branch if logical_proxy == "branch" else compare
    return {
        "add": add,
        "mul": multiply,
        "div": divide,
        "branch": branch,
        "compare": compare,
        "transfer": transfer,
        "logical": logical,
    }


def _scenario(
    weights: dict[str, float],
    length: int,
    logical_proxy: str,
    recomplement: bool,
) -> tuple[dict[str, float], float, float, float]:
    times = _times(length, logical_proxy, recomplement)
    weighted_time_us = sum(weights[category] * times[category] for _, category in CATEGORY_ORDER)
    weighted_cycles = weighted_time_us / CORE_CYCLE_US
    return times, weighted_cycles, weighted_time_us, 1000.0 / weighted_time_us


@click.command("ibm1410-adp")
@click.option("--weights", type=click.Path(path_type=Path), default=DEFAULT_WEIGHTS, show_default=True)
@click.option("--timings", type=click.Path(path_type=Path), default=DEFAULT_TIMINGS, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
def mix_ibm1410_adp(weights: Path, timings: Path, output: Path) -> None:
    """Reconstruct the IBM 1410 ADP mix analytically from documented instruction timings."""
    weights_by_category = _weights(weights)
    timing_rows = _validate_timings(timings)
    weights_by_label = {label: weights_by_category[category] for label, category in CATEGORY_ORDER}
    baseline_times, baseline_cycles, baseline_weighted_time_us, baseline_kips = _scenario(
        weights_by_category, BASELINE_FIELD_LENGTH, BASELINE_LOGICAL_PROXY, False
    )

    instructions = {
        "Fixed Point Add/Subtract": (
            "ibm1410-add-two-fields",
            "three-character fields; two-address instruction; no recomplement",
        ),
        "Fixed Point Multiply": (
            "ibm1410-multiply",
            "three-character multiplier and multiplicand; approximate manual formula",
        ),
        "Fixed Point Divide": (
            "ibm1410-divide",
            "three-character divisor and quotient; approximate manual formula",
        ),
        "Branch": ("ibm1410-branch-unconditional", "unconditional branch with L=7"),
        "Compare": ("ibm1410-compare", "three-character A and B fields; L=11"),
        "Transfer 8 characters": (
            "ibm1410-move-data",
            "eight-character A and B fields; basic move instruction with L=12",
        ),
        "Logical": (
            "ibm1410-branch-unconditional",
            "proxy: unconditional branch; IBM 1410 has no native bitwise logical instruction",
        ),
    }
    baseline_rows = []
    for label, category in CATEGORY_ORDER:
        time_us = baseline_times[category]
        weighted_us = weights_by_label[label] * time_us
        baseline_rows.append(
            {
                "category": label,
                "weight": weights_by_label[label],
                "timing_id": instructions[label][0],
                "mapping_note": instructions[label][1],
                "field_length_chars": BASELINE_FIELD_LENGTH,
                "core_cycle_us": CORE_CYCLE_US,
                "instruction_cycles": time_us / CORE_CYCLE_US,
                "instruction_time_us": time_us,
                "weighted_cycles": weighted_us / CORE_CYCLE_US,
                "weighted_time_us": weighted_us,
                "source_formula": timing_rows[instructions[label][0]]["timing_formula_us"],
            }
        )

    sensitivity_rows = []
    for length in (2, 3, 4, 5, 6, 8):
        for logical_proxy in ("branch", "compare"):
            for recomplement in (False, True):
                _, weighted_cycles, weighted_time_us, kips = _scenario(weights_by_category, length, logical_proxy, recomplement)
                sensitivity_rows.append(
                    {
                        "field_length_chars": length,
                        "logical_proxy": logical_proxy,
                        "add_subtract_recomplement": str(recomplement).lower(),
                        "weighted_cycles": weighted_cycles,
                        "weighted_time_us": weighted_time_us,
                        "kips_factor_1_0": kips,
                        "kips_factor_1_25": kips * 1.25,
                        "longbottom_adp_kips": LONGBOTTOM_ADP_KIPS,
                        "delta_vs_longbottom_pct": (kips / LONGBOTTOM_ADP_KIPS - 1.0) * 100.0,
                    }
                )
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "ibm-1410-adp-baseline.csv", baseline_rows, lineterminator="\n")
    write_csv(output / "ibm-1410-adp-sensitivity.csv", sensitivity_rows, lineterminator="\n")
    sensitivity_values = [row["kips_factor_1_0"] for row in sensitivity_rows]
    summary = {
        "machine": "IBM 1410",
        "core_cycle_us": CORE_CYCLE_US,
        "weight_source": str(weights),
        "timing_source": str(timings),
        "baseline_assumptions": {
            "field_length_chars": BASELINE_FIELD_LENGTH,
            "logical_proxy": BASELINE_LOGICAL_PROXY,
            "add_subtract_recomplement": False,
            "multiply_multiplier_length": BASELINE_FIELD_LENGTH,
            "multiply_multiplicand_length": BASELINE_FIELD_LENGTH,
            "divide_divisor_length": BASELINE_FIELD_LENGTH,
            "divide_quotient_length": BASELINE_FIELD_LENGTH,
            "two_address_instruction_length": 11,
            "branch_instruction_length": 7,
            "move_instruction_length": 12,
            "transfer_characters": 8,
            "accelerator_feature": False,
            "architecture_factor": 1.0,
        },
        "sensitivity_kips_min_factor_1_0": min(sensitivity_values),
        "sensitivity_kips_max_factor_1_0": max(sensitivity_values),
        "baseline_weighted_cycles": baseline_cycles,
        "baseline_weighted_time_us": baseline_weighted_time_us,
        "baseline_kips": baseline_kips,
        "longbottom_adp_kips": LONGBOTTOM_ADP_KIPS,
        "longbottom_implied_time_us": 1000.0 / LONGBOTTOM_ADP_KIPS,
        "baseline_delta_vs_longbottom_pct": (baseline_kips / LONGBOTTOM_ADP_KIPS - 1.0) * 100.0,
        "uses_native_bitwise_logical": False,
        "fit_eligible": False,
        "note": "Analytic manual reconstruction; Longbottom does not publish operand lengths, multiply/divide assumptions or architecture factor for this row.",
    }
    (output / "ibm-1410-adp-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    click.echo(json.dumps(summary, sort_keys=True))
