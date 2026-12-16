"""Consolidate primary-source analytic ADP reconstructions and Longbottom reconciliation."""

from __future__ import annotations

import json
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv

DEFAULT_STUDY = Path("research/data/classic/mix-study")
DEFAULT_OUTPUT = DEFAULT_STUDY / "adp-reconstruction-results.csv"

FIELDS = (
    "record_id",
    "system",
    "variant",
    "adp_kips",
    "weighted_time_us",
    "architecture_factor",
    "evidence_class",
    "primary_timing_table",
    "longbottom_adp_kips",
    "longbottom_implied_factor",
    "reconciliation_status",
    "include_status",
    "note",
)


def _record(row: dict) -> dict:
    factor = row["longbottom_implied_factor"]
    if factor is None:
        status = "no_longbottom_comparison"
    elif 0.98 <= factor <= 1.05:
        status = "within_rounding_or_minor_assumption_range"
    elif 1.0 <= factor <= 2.0:
        status = "within_longbottom_documented_architecture_factor_range"
    else:
        status = "outside_longbottom_documented_architecture_factor_range"
    row["reconciliation_status"] = status
    row["include_status"] = "included_as_analytic_manual_reconstruction"
    return {field: row.get(field, "") for field in FIELDS}


def _write_rows(study: Path, output: Path) -> list[dict]:
    sources = [
        (
            "ibm1401-adp",
            "IBM 1401",
            "baseline",
            "ibm-1401-adp-summary.json",
            "ibm-1401-core-timings.csv",
            "baseline_kips",
            "baseline_weighted_time_us",
            "longbottom_adp_kips",
        ),
        (
            "ibm1410-adp",
            "IBM 1410",
            "baseline",
            "ibm-1410-adp-summary.json",
            "ibm-1410-core-timings.csv",
            "baseline_kips",
            "baseline_weighted_time_us",
            "longbottom_adp_kips",
        ),
        (
            "ibm1620-adp",
            "IBM 1620 Model 2",
            "baseline",
            "ibm-1620-adp-summary.json",
            "ibm-1620-model2-core-timings.csv",
            "baseline_kips",
            "baseline_weighted_time_us",
            "longbottom_adp_kips",
        ),
        (
            "pdp8s-adp",
            "DEC PDP-8/S",
            "baseline",
            "pdp-8s-adp-summary.json",
            "pdp-8s-core-timings.csv",
            "baseline_kips",
            "baseline_weighted_time_us",
            "longbottom_adp_kips",
        ),
        (
            "pdp8e-adp-software",
            "DEC PDP-8/E",
            "software multiply/divide",
            "pdp-8e-adp-summary.json",
            "pdp-8e-core-timings.csv",
            "baseline_kips",
            "baseline_weighted_time_us",
            "longbottom_adp_kips",
        ),
        (
            "pdp8e-adp-eae",
            "DEC PDP-8/E KE8-E EAE",
            "EAE multiply/divide",
            "pdp-8e-adp-summary.json",
            "pdp-8e-core-timings.csv",
            "eae_kips",
            "eae_weighted_time_us",
            "longbottom_eae_adp_kips",
        ),
        (
            "pdp7-adp-eae",
            "DEC PDP-7 with Type 177 EAE",
            "baseline",
            "pdp-7-adp-summary.json",
            "pdp-7-core-timings.csv",
            "baseline_kips",
            "baseline_weighted_time_us",
            "longbottom_adp_kips",
        ),
    ]
    rows = []
    for record_id, system, variant, summary_name, timing_name, kips_key, time_key, long_key in sources:
        summary = json.loads((study / summary_name).read_text(encoding="utf-8"))
        kips = float(summary[kips_key])
        longbottom = float(summary[long_key]) if summary.get(long_key) is not None else None
        factor = longbottom / kips if longbottom is not None else None
        note = "Analytic instruction-timing reconstruction from primary manual; factor 1.0 baseline."
        if record_id == "pdp7-adp-eae":
            note = (
                "Working hypothesis: Longbottom's PDP-7 ADP value 14.0 may omit a digit from ~114 "
                "(our Type 177 EAE baseline 113.759); included as primary-source analytic reconstruction, "
                "while retaining Longbottom as secondary comparison evidence."
            )
        rows.append(
            _record(
                {
                    "record_id": record_id,
                    "system": system,
                    "variant": variant,
                    "adp_kips": kips,
                    "weighted_time_us": summary[time_key],
                    "architecture_factor": 1.0,
                    "evidence_class": "analytic_manual_reconstruction",
                    "primary_timing_table": timing_name,
                    "longbottom_adp_kips": longbottom if longbottom is not None else "",
                    "longbottom_implied_factor": factor if factor is not None else "",
                    "note": note,
                }
            )
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    write_csv(output, rows, lineterminator="\n")
    return rows


@click.command("adp-results")
@click.option("--study", type=click.Path(path_type=Path), default=DEFAULT_STUDY, show_default=True)
@click.option("--output", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
def mix_adp_results(study: Path, output: Path) -> None:
    """Consolidate primary-source ADP analytic reconstructions with Longbottom reconciliation status."""
    rows = _write_rows(study, output)
    click.echo(json.dumps({"rows": len(rows), "output": str(output)}, sort_keys=True))
