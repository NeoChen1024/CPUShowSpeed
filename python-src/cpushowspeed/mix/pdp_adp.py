"""Analytic ADP-mix reconstructions for PDP-8/S, PDP-8/E and PDP-7.

All values are manual reconstructions from documented instruction timings; they
are not measured benchmark results and remain outside production fit inputs.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv

DEFAULT_WEIGHTS = Path("research/data/classic/mix-study/weights.csv")
DEFAULT_OUTPUT = Path("research/data/classic/mix-study")
DEFAULT_PDP8S_TIMINGS = Path("research/data/classic/mix-study/pdp-8s-core-timings.csv")
DEFAULT_PDP8E_TIMINGS = Path("research/data/classic/mix-study/pdp-8e-core-timings.csv")
DEFAULT_PDP7_TIMINGS = Path("research/data/classic/mix-study/pdp-7-core-timings.csv")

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


def _timings(path: Path) -> dict[str, dict[str, str]]:
    rows = {row["timing_id"]: row for row in _read_csv(path)}
    if not rows:
        raise ValueError(f"empty timing table: {path}")
    return rows


def _us(rows: dict[str, dict[str, str]], timing_id: str) -> float:
    if timing_id not in rows:
        raise ValueError(f"missing timing row {timing_id}")
    value = rows[timing_id].get("direct_us", "").strip()
    if not value:
        raise ValueError(f"missing direct timing for {timing_id}")
    return float(value)


def _scenario(weights: dict[str, float], times: dict[str, float]) -> tuple[float, float]:
    weighted = sum(weights[category] * times[category] for _, category in CATEGORY_ORDER)
    return weighted, 1000.0 / weighted


def _baseline_rows(
    weights: dict[str, float],
    times: dict[str, float],
    mapping: dict[str, tuple[str, str]],
) -> list[dict[str, object]]:
    weight_by_label = {label: weights[category] for label, category in CATEGORY_ORDER}
    rows = []
    for label, category in CATEGORY_ORDER:
        timing_ids, note = mapping[category]
        time_us = times[category]
        rows.append(
            {
                "category": label,
                "weight": weight_by_label[label],
                "timing_ids": timing_ids,
                "mapping_note": note,
                "instruction_time_us": time_us,
                "weighted_time_us": weight_by_label[label] * time_us,
            }
        )
    return rows


def _pdp8s_times(
    rows: dict[str, dict[str, str]],
    add_mode: str,
    branch_mode: str,
    compare_mode: str,
    transfer_words: int,
) -> dict[str, float]:
    add = _us(rows, "pdp8s-tad")
    subtract = _us(rows, "pdp8s-subtract-sequence")
    if add_mode == "add":
        add_subtract = add
    elif add_mode == "subtract":
        add_subtract = subtract
    else:
        add_subtract = (add + subtract) / 2.0
    branch = _us(rows, "pdp8s-jmp") if branch_mode == "jmp" else _us(rows, "pdp8s-opr-group2")
    if compare_mode == "add_plus_skip":
        compare = add + _us(rows, "pdp8s-opr-group2")
    else:
        compare = subtract + _us(rows, "pdp8s-opr-group2")
    return {
        "add": add_subtract,
        "mul": _us(rows, "pdp8s-multiply-software"),
        "div": _us(rows, "pdp8s-divide-software"),
        "branch": branch,
        "compare": compare,
        "transfer": transfer_words * (_us(rows, "pdp8s-tad") + _us(rows, "pdp8s-dca")),
        "logical": _us(rows, "pdp8s-and"),
    }


@click.command("pdp8s-adp")
@click.option("--weights", type=click.Path(path_type=Path), default=DEFAULT_WEIGHTS, show_default=True)
@click.option("--timings", type=click.Path(path_type=Path), default=DEFAULT_PDP8S_TIMINGS, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
def mix_pdp8s_adp(weights: Path, timings: Path, output: Path) -> None:
    """Reconstruct the PDP-8/S ADP mix analytically from documented timings."""
    w = _weights(weights)
    rows = _timings(timings)
    baseline_args = {
        "add_mode": "average",
        "branch_mode": "jmp",
        "compare_mode": "subtract_plus_skip",
        "transfer_words": 8,
    }
    baseline_times = _pdp8s_times(rows, **baseline_args)
    weighted, kips = _scenario(w, baseline_times)
    mapping = {
        "add": ("pdp8s-tad;pdp8s-subtract-sequence", "mean of documented addition 36 us and subtraction 64 us"),
        "mul": ("pdp8s-multiply-software", "software multiply subroutine 5.35 ms"),
        "div": ("pdp8s-divide-software", "software divide subroutine 7.38 ms"),
        "branch": ("pdp8s-jmp", "direct JMP 28 us"),
        "compare": ("pdp8s-subtract-sequence;pdp8s-opr-group2", "subtract sequence + conditional skip"),
        "transfer": ("pdp8s-tad;pdp8s-dca", "eight 8-bit characters = eight 12-bit words; TAD+DCA per word"),
        "logical": ("pdp8s-and", "native bitwise AND, direct addressing"),
    }
    baseline = _baseline_rows(w, baseline_times, mapping)
    sensitivity = []
    for add_mode in ("add", "average", "subtract"):
        for branch_mode in ("jmp", "skip"):
            for compare_mode in ("subtract_plus_skip", "add_plus_skip"):
                for transfer_words in (4, 6, 8):
                    times = _pdp8s_times(rows, add_mode, branch_mode, compare_mode, transfer_words)
                    weighted_row, kips_row = _scenario(w, times)
                    sensitivity.append(
                        {
                            "add_subtract_mode": add_mode,
                            "branch_mode": branch_mode,
                            "compare_mode": compare_mode,
                            "transfer_words": transfer_words,
                            "weighted_time_us": weighted_row,
                            "kips_factor_1_0": kips_row,
                            "kips_factor_1_25": kips_row * 1.25,
                            "longbottom_adp_kips": 4.4,
                            "delta_vs_longbottom_pct": (kips_row / 4.4 - 1.0) * 100.0,
                        }
                    )
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "pdp-8s-adp-baseline.csv", baseline, lineterminator="\n")
    write_csv(output / "pdp-8s-adp-sensitivity.csv", sensitivity, lineterminator="\n")
    summary = {
        "machine": "DEC PDP-8/S",
        "weight_source": str(weights),
        "timing_source": str(timings),
        "baseline_assumptions": baseline_args,
        "baseline_weighted_time_us": weighted,
        "baseline_kips": kips,
        "longbottom_adp_kips": 4.4,
        "longbottom_implied_time_us": 1000.0 / 4.4,
        "baseline_delta_vs_longbottom_pct": (kips / 4.4 - 1.0) * 100.0,
        "fit_eligible": False,
        "note": "Analytic manual reconstruction from the PDP-8/S users manual; transfer assumes one 8-bit character per 12-bit word, while sensitivity covers 4/6/8 words; fit_eligible stays false.",
    }
    (output / "pdp-8s-adp-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    click.echo(json.dumps(summary, sort_keys=True))


def _pdp8e_times(
    rows: dict[str, dict[str, str]],
    add_mode: str,
    muldiv_mode: str,
    compare_mode: str,
    transfer_words: int,
) -> dict[str, float]:
    add = _us(rows, "pdp8e-add")
    subtract = _us(rows, "pdp8e-subtract")
    if add_mode == "add":
        add_subtract = add
    elif add_mode == "subtract":
        add_subtract = subtract
    else:
        add_subtract = (add + subtract) / 2.0
    if muldiv_mode == "eae":
        multiply = _us(rows, "pdp8e-multiply-eae")
        divide = _us(rows, "pdp8e-divide-eae")
    else:
        multiply = _us(rows, "pdp8e-multiply-software")
        divide = _us(rows, "pdp8e-divide-software")
    if compare_mode == "add_plus_skip":
        compare = add + _us(rows, "pdp8e-opr")
    else:
        compare = subtract + _us(rows, "pdp8e-opr")
    return {
        "add": add_subtract,
        "mul": multiply,
        "div": divide,
        "branch": _us(rows, "pdp8e-jmp"),
        "compare": compare,
        "transfer": transfer_words * (_us(rows, "pdp8e-tad") + _us(rows, "pdp8e-dca")),
        "logical": _us(rows, "pdp8e-and"),
    }


@click.command("pdp8e-adp")
@click.option("--weights", type=click.Path(path_type=Path), default=DEFAULT_WEIGHTS, show_default=True)
@click.option("--timings", type=click.Path(path_type=Path), default=DEFAULT_PDP8E_TIMINGS, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
def mix_pdp8e_adp(weights: Path, timings: Path, output: Path) -> None:
    """Reconstruct the PDP-8/E ADP mix analytically, including a KE8-E EAE variant."""
    w = _weights(weights)
    rows = _timings(timings)
    baseline_args = {
        "add_mode": "average",
        "muldiv_mode": "software",
        "compare_mode": "subtract_plus_skip",
        "transfer_words": 8,
    }
    baseline_times = _pdp8e_times(rows, **baseline_args)
    weighted, kips = _scenario(w, baseline_times)
    eae_times = _pdp8e_times(
        rows,
        add_mode=baseline_args["add_mode"],
        muldiv_mode="eae",
        compare_mode=baseline_args["compare_mode"],
        transfer_words=baseline_args["transfer_words"],
    )
    eae_weighted, eae_kips = _scenario(w, eae_times)
    mapping = {
        "add": ("pdp8e-tad;pdp8e-subtract", "mean of documented addition 2.6 us and subtraction 5.0 us"),
        "mul": ("pdp8e-multiply-software", "software multiply subroutine 256.5 us or less"),
        "div": ("pdp8e-divide-software", "software divide subroutine 342.4 us or less"),
        "branch": ("pdp8e-jmp", "direct JMP 1.2 us"),
        "compare": ("pdp8e-subtract;pdp8e-opr", "subtract sequence + conditional skip"),
        "transfer": ("pdp8e-tad;pdp8e-dca", "eight 8-bit characters = eight 12-bit words; TAD+DCA per word"),
        "logical": ("pdp8e-and", "native bitwise AND, direct addressing"),
    }
    baseline = _baseline_rows(w, baseline_times, mapping)
    sensitivity = []
    for add_mode in ("add", "average", "subtract"):
        for muldiv_mode in ("software", "eae"):
            for compare_mode in ("subtract_plus_skip", "add_plus_skip"):
                for transfer_words in (4, 6, 8):
                    times = _pdp8e_times(rows, add_mode, muldiv_mode, compare_mode, transfer_words)
                    weighted_row, kips_row = _scenario(w, times)
                    target = 124.0 if muldiv_mode == "eae" else 81.0
                    sensitivity.append(
                        {
                            "add_subtract_mode": add_mode,
                            "multiply_divide_mode": muldiv_mode,
                            "compare_mode": compare_mode,
                            "transfer_words": transfer_words,
                            "weighted_time_us": weighted_row,
                            "kips_factor_1_0": kips_row,
                            "kips_factor_1_25": kips_row * 1.25,
                            "longbottom_row": "PDP8 EAU" if muldiv_mode == "eae" else "PDP 8E",
                            "longbottom_adp_kips": target,
                            "delta_vs_longbottom_pct": (kips_row / target - 1.0) * 100.0,
                        }
                    )
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "pdp-8e-adp-baseline.csv", baseline, lineterminator="\n")
    write_csv(output / "pdp-8e-adp-sensitivity.csv", sensitivity, lineterminator="\n")
    summary = {
        "machine": "DEC PDP-8/E",
        "weight_source": str(weights),
        "timing_source": str(timings),
        "baseline_assumptions": baseline_args,
        "baseline_weighted_time_us": weighted,
        "baseline_kips": kips,
        "eae_weighted_time_us": eae_weighted,
        "eae_kips": eae_kips,
        "longbottom_adp_kips": 81.0,
        "longbottom_eae_adp_kips": 124.0,
        "baseline_delta_vs_longbottom_pct": (kips / 81.0 - 1.0) * 100.0,
        "eae_delta_vs_longbottom_pct": (eae_kips / 124.0 - 1.0) * 100.0,
        "fit_eligible": False,
        "note": "Analytic manual reconstruction; baseline uses software multiply/divide routines at the manual's stated maxima, while the KE8-E EAE variant uses 7.4 us MUY/DVI Mode A times. Transfer assumes one 8-bit character per 12-bit word.",
    }
    (output / "pdp-8e-adp-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    click.echo(json.dumps(summary, sort_keys=True))


def _pdp7_times(
    rows: dict[str, dict[str, str]],
    add_mode: str,
    transfer_words: int,
) -> dict[str, float]:
    add = _us(rows, "pdp7-tad")
    subtract = _us(rows, "pdp7-lac") + _us(rows, "pdp7-opr") + _us(rows, "pdp7-add")
    if add_mode == "add":
        add_subtract = add
    elif add_mode == "subtract":
        add_subtract = subtract
    else:
        add_subtract = (add + subtract) / 2.0
    return {
        "add": add_subtract,
        "mul": _us(rows, "pdp7-eae-multiply-average"),
        "div": _us(rows, "pdp7-eae-divide-average"),
        "branch": _us(rows, "pdp7-jmp"),
        "compare": _us(rows, "pdp7-sad"),
        "transfer": transfer_words * (_us(rows, "pdp7-lac") + _us(rows, "pdp7-dac")),
        "logical": _us(rows, "pdp7-and"),
    }


@click.command("pdp7-adp")
@click.option("--weights", type=click.Path(path_type=Path), default=DEFAULT_WEIGHTS, show_default=True)
@click.option("--timings", type=click.Path(path_type=Path), default=DEFAULT_PDP7_TIMINGS, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
def mix_pdp7_adp(weights: Path, timings: Path, output: Path) -> None:
    """Reconstruct the PDP-7 ADP mix analytically with documented Type 177 EAE timings."""
    w = _weights(weights)
    rows = _timings(timings)
    baseline_args = {"add_mode": "average", "transfer_words": 4}
    baseline_times = _pdp7_times(rows, **baseline_args)
    weighted, kips = _scenario(w, baseline_times)
    mapping = {
        "add": (
            "pdp7-tad;pdp7-lac;pdp7-opr;pdp7-add",
            "mean of TAD 3.5 us and documented one's-complement subtract sequence 8.75 us",
        ),
        "mul": ("pdp7-eae-multiply-average", "Type 177 EAE average multiply 6.1 us"),
        "div": ("pdp7-eae-divide-average", "Type 177 EAE average divide 9.0 us"),
        "branch": ("pdp7-jmp", "direct JMP 1.75 us"),
        "compare": ("pdp7-sad", "SAD compare-and-skip direct 3.5 us"),
        "transfer": ("pdp7-lac;pdp7-dac", "eight 8-bit characters packed into four 18-bit words; load/store each word"),
        "logical": ("pdp7-and", "native bitwise AND, direct addressing"),
    }
    baseline = _baseline_rows(w, baseline_times, mapping)
    sensitivity = []
    for add_mode in ("add", "average", "subtract"):
        for transfer_words in (3, 4, 5):
            times = _pdp7_times(rows, add_mode, transfer_words)
            weighted_row, kips_row = _scenario(w, times)
            sensitivity.append(
                {
                    "add_subtract_mode": add_mode,
                    "transfer_words": transfer_words,
                    "weighted_time_us": weighted_row,
                    "kips_factor_1_0": kips_row,
                    "kips_factor_1_25": kips_row * 1.25,
                    "longbottom_adp_kips": 14.0,
                    "delta_vs_longbottom_pct": (kips_row / 14.0 - 1.0) * 100.0,
                }
            )
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "pdp-7-adp-baseline.csv", baseline, lineterminator="\n")
    write_csv(output / "pdp-7-adp-sensitivity.csv", sensitivity, lineterminator="\n")
    summary = {
        "machine": "DEC PDP-7 with Type 177 EAE",
        "weight_source": str(weights),
        "timing_source": str(timings),
        "baseline_assumptions": baseline_args,
        "baseline_weighted_time_us": weighted,
        "baseline_kips": kips,
        "longbottom_adp_kips": 14.0,
        "longbottom_implied_time_us": 1000.0 / 14.0,
        "baseline_delta_vs_longbottom_pct": (kips / 14.0 - 1.0) * 100.0,
        "fit_eligible": False,
        "note": "Analytic manual reconstruction uses the documented Type 177 EAE average multiply/divide times because the user handbook gives no complete non-EAE software routine timing. The large gap from Longbottom's PDP7 row means its assumptions are not reproducible from this manual; fit_eligible stays false.",
    }
    (output / "pdp-7-adp-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    click.echo(json.dumps(summary, sort_keys=True))
