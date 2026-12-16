"""Analytic IBM 1401 ADP-mix reconstruction from extracted instruction timings."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv

DEFAULT_WEIGHTS = Path("research/data/classic/mix-study/weights.csv")
DEFAULT_TIMINGS = Path("research/data/classic/mix-study/ibm-1401-core-timings.csv")
DEFAULT_OUTPUT = Path("research/data/classic/mix-study")

CYCLE_TIME_US = 11.5
LONGBOTTOM_ADP_KIPS = 6.2
CATEGORY_ORDER = (
    ("Fixed Point Add/Subtract", "add"),
    ("Fixed Point Multiply", "mul"),
    ("Fixed Point Divide", "div"),
    ("Branch", "branch"),
    ("Compare", "compare"),
    ("Transfer 8 characters", "transfer"),
    ("Logical", "logical"),
)
BASELINE_FIELD_LENGTH = 3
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
        "add": ("ibm1401-add-two", "L_A + L_B"),
        "mul": ("ibm1401-multiply", "5*L_C*L_M"),
        "div": ("ibm1401-divide", "7*L_R*L_Q"),
        "branch": ("ibm1401-branch-unconditional", "L_I + 1"),
        "compare": ("ibm1401-compare", "2*L_W"),
        "transfer": ("ibm1401-mcw-two", "2*L_W"),
    }
    for label, (timing_id, formula_part) in required.items():
        if timing_id not in rows:
            raise ValueError(f"missing timing row {timing_id}")
        if formula_part not in rows[timing_id]["timing_formula_1401"]:
            raise ValueError(f"timing formula mismatch for {timing_id}")
    return rows


def _cycles(length: int, logical_proxy: str, recomplement: bool) -> dict[str, int]:
    add_cycles = 7 + 3 + length + (4 * length if recomplement else length)
    compare_cycles = 7 + 1 + 2 * length
    branch_cycles = 4 + 1
    return {
        "add": add_cycles,
        "mul": 7 + 3 + 2 * length + 5 * length * length + 7 * length,
        "div": 7 + 2 + 7 * length * length + 8 * length,
        "branch": branch_cycles,
        "compare": compare_cycles,
        "transfer": 7 + 1 + 2 * 8,
        "logical": branch_cycles if logical_proxy == "branch" else compare_cycles,
    }


def _scenario(
    weights: dict[str, float],
    length: int,
    logical_proxy: str,
    recomplement: bool,
) -> tuple[dict[str, int], float, float]:
    cycles = _cycles(length, logical_proxy, recomplement)
    weighted_cycles = sum(weights[category] * cycles[category] for _, category in CATEGORY_ORDER)
    weighted_time_us = weighted_cycles * CYCLE_TIME_US
    kips = 1000.0 / weighted_time_us
    return cycles, weighted_cycles, kips


@click.command("ibm1401-adp")
@click.option("--weights", type=click.Path(path_type=Path), default=DEFAULT_WEIGHTS, show_default=True)
@click.option("--timings", type=click.Path(path_type=Path), default=DEFAULT_TIMINGS, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
def mix_ibm1401_adp(weights: Path, timings: Path, output: Path) -> None:
    """Reconstruct the IBM 1401 ADP mix analytically from documented instruction timings."""
    weights_by_category = _weights(weights)
    timing_rows = _validate_timings(timings)
    weights_by_label = {label: weights_by_category[category] for label, category in CATEGORY_ORDER}
    baseline_cycles, baseline_weighted_cycles, baseline_kips = _scenario(
        weights_by_category, BASELINE_FIELD_LENGTH, BASELINE_LOGICAL_PROXY, False
    )

    instructions = {
        "Fixed Point Add/Subtract": ("ibm1401-add-two", "two-field add/subtract; no recomplement"),
        "Fixed Point Multiply": ("ibm1401-multiply", "multiply-divide special feature"),
        "Fixed Point Divide": ("ibm1401-divide", "multiply-divide special feature"),
        "Branch": ("ibm1401-branch-unconditional", "unconditional branch; L_I=4"),
        "Compare": ("ibm1401-compare", "word-mark compare; L_W = field length"),
        "Transfer 8 characters": ("ibm1401-mcw-two", "move characters, L_W=8"),
        "Logical": ("ibm1401-branch-unconditional", "proxy: unconditional branch; no native bitwise logical instruction"),
    }
    baseline_rows = []
    for label, category in CATEGORY_ORDER:
        cycles = baseline_cycles[category]
        cycle_us = cycles * CYCLE_TIME_US
        weighted_us = weights_by_label[label] * cycle_us
        baseline_rows.append(
            {
                "category": label,
                "weight": weights_by_label[label],
                "timing_id": instructions[label][0],
                "mapping_note": instructions[label][1],
                "field_length_chars": BASELINE_FIELD_LENGTH,
                "cycles": cycles,
                "cycle_time_us": CYCLE_TIME_US,
                "instruction_time_us": cycle_us,
                "weighted_time_us": weighted_us,
                "weighted_cycles": weights_by_label[label] * cycles,
                "source_formula": timing_rows[instructions[label][0]]["timing_formula_1401"],
            }
        )

    sensitivity_rows = []
    for length in (2, 3, 4, 5, 6, 8):
        for logical_proxy in ("branch", "compare"):
            for recomplement in (False, True):
                _, weighted_cycles, kips = _scenario(weights_by_category, length, logical_proxy, recomplement)
                sensitivity_rows.append(
                    {
                        "field_length_chars": length,
                        "logical_proxy": logical_proxy,
                        "add_subtract_recomplement": str(recomplement).lower(),
                        "weighted_cycles": weighted_cycles,
                        "weighted_time_us": weighted_cycles * CYCLE_TIME_US,
                        "kips_factor_1_0": kips,
                        "kips_factor_1_25": kips * 1.25,
                        "longbottom_adp_kips": LONGBOTTOM_ADP_KIPS,
                        "delta_vs_longbottom_pct": (kips / LONGBOTTOM_ADP_KIPS - 1.0) * 100.0,
                    }
                )

    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "ibm-1401-adp-baseline.csv", baseline_rows, lineterminator="\n")
    write_csv(output / "ibm-1401-adp-sensitivity.csv", sensitivity_rows, lineterminator="\n")
    summary = {
        "machine": "IBM 1401",
        "cycle_time_us": CYCLE_TIME_US,
        "weight_source": str(weights),
        "timing_source": str(timings),
        "baseline_assumptions": {
            "field_length_chars": BASELINE_FIELD_LENGTH,
            "logical_proxy": BASELINE_LOGICAL_PROXY,
            "add_subtract_recomplement": False,
            "multiply_divide_special_feature": True,
            "transfer_characters": 8,
            "architecture_factor": 1.0,
        },
        "baseline_weighted_cycles": baseline_weighted_cycles,
        "baseline_weighted_time_us": baseline_weighted_cycles * CYCLE_TIME_US,
        "baseline_kips": baseline_kips,
        "longbottom_adp_kips": LONGBOTTOM_ADP_KIPS,
        "longbottom_implied_time_us": 1000.0 / LONGBOTTOM_ADP_KIPS,
        "baseline_delta_vs_longbottom_pct": (baseline_kips / LONGBOTTOM_ADP_KIPS - 1.0) * 100.0,
        "uses_native_bitwise_logical": False,
        "fit_eligible": False,
        "note": "Analytic manual reconstruction; Longbottom does not publish operand lengths or architecture factor for this row.",
    }
    (output / "ibm-1401-adp-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    click.echo(json.dumps(summary, sort_keys=True))
