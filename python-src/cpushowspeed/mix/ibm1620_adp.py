"""Analytic IBM 1620 Model 2 ADP-mix reconstruction from documented instruction timings."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv

DEFAULT_WEIGHTS = Path("research/data/classic/mix-study/weights.csv")
DEFAULT_TIMINGS = Path("research/data/classic/mix-study/ibm-1620-model2-core-timings.csv")
DEFAULT_OUTPUT = Path("research/data/classic/mix-study")

CORE_CYCLE_US = 10.0
LONGBOTTOM_ADP_KIPS = 8.1
CATEGORY_ORDER = (
    ("Fixed Point Add/Subtract", "add"),
    ("Fixed Point Multiply", "mul"),
    ("Fixed Point Divide", "div"),
    ("Branch", "branch"),
    ("Compare", "compare"),
    ("Transfer 8 characters", "transfer"),
    ("Logical", "logical"),
)
BASELINE_FIELD_LENGTH = 4
BASELINE_LOGICAL_PROXY = "branch"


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
        "add": ("ibm1620-add", "6.5+0.5*D_Q+D_P"),
        "mul": ("ibm1620-multiply", "4*D_P*(D_Q-L_Z)"),
        "div": ("ibm1620-divide", "13.5*Q_T+9.75*D_V*Q_T"),
        "branch": ("ibm1620-branch", "T=40"),
        "compare": ("ibm1620-compare-like-signs", "6.5+0.5*D_Q+D_P"),
        "transfer": ("ibm1620-transmit-field", "6.5+1.5*D_Q"),
    }
    for label, (timing_id, formula_part) in required.items():
        if timing_id not in rows:
            raise ValueError(f"missing timing row {timing_id}")
        if formula_part not in rows[timing_id]["timing_formula_us"]:
            raise ValueError(f"timing formula mismatch for {timing_id}")
    return rows


def _times(
    length: int,
    logical_proxy: str,
    recomplement: bool,
    divide_with_load: bool,
) -> dict[str, float]:
    add = 10.0 * (6.5 + 0.5 * length + length)
    if recomplement:
        add += 10.0 * length
    multiply = 10.0 * (16.0 + length + 4.0 * length * length)
    divide = 10.0 * (6.0 + 13.5 * length + 9.75 * length * length)
    if divide_with_load:
        dividend_digits = 2 * length
        divide = 10.0 * (23.5 + 1.5 * dividend_digits + 13.5 * length + 9.75 * length * length)
    branch = 40.0
    compare = 10.0 * (6.5 + 0.5 * length + length)
    return {
        "add": add,
        "mul": multiply,
        "div": divide,
        "branch": branch,
        "compare": compare,
        "transfer": 10.0 * (6.5 + 1.5 * 8.0),
        "logical": branch if logical_proxy == "branch" else compare,
    }


def _scenario(
    weights: dict[str, float],
    length: int,
    logical_proxy: str,
    recomplement: bool,
    divide_with_load: bool,
) -> tuple[dict[str, float], float, float]:
    times = _times(length, logical_proxy, recomplement, divide_with_load)
    weighted_time_us = sum(weights[category] * times[category] for _, category in CATEGORY_ORDER)
    return times, weighted_time_us, 1000.0 / weighted_time_us


@click.command("ibm1620-adp")
@click.option("--weights", type=click.Path(path_type=Path), default=DEFAULT_WEIGHTS, show_default=True)
@click.option("--timings", type=click.Path(path_type=Path), default=DEFAULT_TIMINGS, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
def mix_ibm1620_adp(weights: Path, timings: Path, output: Path) -> None:
    """Reconstruct the IBM 1620 Model 2 ADP mix analytically from documented instruction timings."""
    weights_by_category = _weights(weights)
    timing_rows = _validate_timings(timings)
    weights_by_label = {label: weights_by_category[category] for label, category in CATEGORY_ORDER}
    baseline_times, baseline_weighted_time_us, baseline_kips = _scenario(
        weights_by_category, BASELINE_FIELD_LENGTH, BASELINE_LOGICAL_PROXY, False, False
    )

    instructions = {
        "Fixed Point Add/Subtract": ("ibm1620-add", "four-digit add/subtract; no recomplement"),
        "Fixed Point Multiply": ("ibm1620-multiply", "four-digit fields; zero digits in multiplier = 0"),
        "Fixed Point Divide": ("ibm1620-divide", "divide only; dividend already in product area"),
        "Branch": ("ibm1620-branch", "unconditional Branch B-49"),
        "Compare": ("ibm1620-compare-like-signs", "like-sign comparison with four-digit fields"),
        "Transfer 8 characters": ("ibm1620-transmit-field", "Transmit Field with D_Q=8"),
        "Logical": ("ibm1620-branch", "proxy: unconditional branch; no native bitwise logical instruction"),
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
                "field_length_digits": BASELINE_FIELD_LENGTH,
                "core_cycle_us": CORE_CYCLE_US,
                "instruction_time_us": time_us,
                "weighted_time_us": weighted_us,
                "source_formula": timing_rows[instructions[label][0]]["timing_formula_us"],
            }
        )

    sensitivity_rows = []
    for length in (2, 3, 4, 5, 6, 8):
        for logical_proxy in ("branch", "compare"):
            for recomplement in (False, True):
                for divide_with_load in (False, True):
                    _, weighted_time_us, kips = _scenario(
                        weights_by_category, length, logical_proxy, recomplement, divide_with_load
                    )
                    sensitivity_rows.append(
                        {
                            "field_length_digits": length,
                            "logical_proxy": logical_proxy,
                            "add_subtract_recomplement": str(recomplement).lower(),
                            "divide_with_load_dividend": str(divide_with_load).lower(),
                            "weighted_time_us": weighted_time_us,
                            "kips_factor_1_0": kips,
                            "kips_factor_1_25": kips * 1.25,
                            "longbottom_adp_kips": LONGBOTTOM_ADP_KIPS,
                            "delta_vs_longbottom_pct": (kips / LONGBOTTOM_ADP_KIPS - 1.0) * 100.0,
                        }
                    )
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "ibm-1620-adp-baseline.csv", baseline_rows, lineterminator="\n")
    write_csv(output / "ibm-1620-adp-sensitivity.csv", sensitivity_rows, lineterminator="\n")
    summary = {
        "machine": "IBM 1620 Model 2",
        "core_cycle_us": CORE_CYCLE_US,
        "weight_source": str(weights),
        "timing_source": str(timings),
        "baseline_assumptions": {
            "field_length_digits": BASELINE_FIELD_LENGTH,
            "logical_proxy": BASELINE_LOGICAL_PROXY,
            "add_subtract_recomplement": False,
            "divide_with_load_dividend": False,
            "divide_dividend_digits_assumed": 2 * BASELINE_FIELD_LENGTH,
            "multiply_zero_digits_assumed": 0,
            "compare_like_signs": True,
            "transfer_characters": 8,
            "architecture_factor": 1.0,
        },
        "baseline_weighted_time_us": baseline_weighted_time_us,
        "baseline_kips": baseline_kips,
        "longbottom_adp_kips": LONGBOTTOM_ADP_KIPS,
        "longbottom_implied_time_us": 1000.0 / LONGBOTTOM_ADP_KIPS,
        "baseline_delta_vs_longbottom_pct": (baseline_kips / LONGBOTTOM_ADP_KIPS - 1.0) * 100.0,
        "uses_native_bitwise_logical": False,
        "fit_eligible": False,
        "note": "Analytic manual reconstruction; Longbottom does not publish operand lengths, quotient assumptions or architecture factor for this row.",
    }
    (output / "ibm-1620-adp-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    click.echo(json.dumps(summary, sort_keys=True))
