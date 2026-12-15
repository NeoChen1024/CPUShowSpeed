"""Review SPECint89 -> SPECint92 bridge candidates and run cohort sensitivity."""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import TypedDict

import click
import numpy as np
from cpushowspeed.classical.calibration_edges import bridge_log, joint_bootstrap
from cpushowspeed.classical.composite_fit import SPEED_EDGE, speed_edges
from cpushowspeed.research_io import write_csv
from cpushowspeed.spec89.backlog import _joined, _match_key, _read_csv
from cpushowspeed.spec.source_fields import collect_speed92

DEFAULT_AGGREGATE = Path("data/raw/spec89/aggregate89-plus-helman.csv")
DEFAULT_EVIDENCE = Path("research/data/classic/spec89-bridge-evidence.csv")
DEFAULT_OBSERVATIONS = Path("data/curated/observation.jsonl")
DEFAULT_SYSTEM_MODELS = Path("data/curated/system_model.jsonl")
DEFAULT_HARDWARE_TABLES = (
    Path("research/data/spec/cpu92-hp700-brief-1992-systems.csv"),
    Path("research/data/spec/cpu89-decstation-1992-systems.csv"),
)
DEFAULT_RAW_SPEC = Path("data/raw/spec")
DEFAULT_HP700_TABLE = Path("research/data/spec/cpu92-hp700-brief-1992-systems.csv")
DEFAULT_OUTPUT = Path("data/derived/spec89/bridge-review")
DEFAULT_RESEARCH_DIR = Path("research/data/classic")
DEFAULT_DRAWS = 10000
DEFAULT_SEED = 20260926
CORE_HARDWARE_FIELDS = ("cpu", "clock", "cache", "memory", "os", "compiler")


class SnapshotSystem(TypedDict):
    names: set[str]
    record_ids: list[str]
    specint89: list[str]
    specmark89: list[str]
    specfp89: list[str]


REVIEW_FIELDS = (
    "candidate_id",
    "candidate_group",
    "system",
    "system_key",
    "model_key",
    "snapshot_match",
    "duplicate_baseline_model",
    "specint89",
    "specint89_raw",
    "specint92",
    "int92_to_int89",
    "log_ratio",
    "spec89_source",
    "spec92_source",
    "hardware_cpu",
    "hardware_clock_mhz",
    "hardware_cache",
    "hardware_memory_mb",
    "hardware_os",
    "hardware_compiler",
    "hardware_source",
    "hardware_status",
    "hardware_missing_core_fields",
    "review_status",
    "review_notes",
)
SENSITIVITY_FIELDS = (
    "cohort",
    "description",
    "rows",
    "models",
    "bridge_factor",
    "ci95_low",
    "ci95_high",
    "delta_factor_vs_baseline",
    "uses_baseline",
    "uses_hp700_brief",
    "uses_dec_n3909",
    "note",
)


def _snapshot_systems(path: Path) -> dict[str, SnapshotSystem]:
    systems: dict[str, SnapshotSystem] = {}
    for row in _read_csv(path):
        key = _match_key(row["system_normalized"])
        item = systems.setdefault(key, {"names": set(), "record_ids": [], "specint89": [], "specmark89": [], "specfp89": []})
        item["names"].add(row["system_normalized"])
        item["record_ids"].append(row["record_id"])
        for field, target in (("SPECint89", "specint89"), ("SPECmark89", "specmark89"), ("SPECfp89", "specfp89")):
            value = row.get(field, "").strip()
            if value:
                item[target].append(value)
    for item in systems.values():
        item["record_ids"] = sorted(set(item["record_ids"]))
        item["specint89"] = sorted(set(item["specint89"]))
        item["specmark89"] = sorted(set(item["specmark89"]))
        item["specfp89"] = sorted(set(item["specfp89"]))
    return systems


def _model_key_map(path: Path) -> dict[str, list[str]]:
    result: dict[str, list[str]] = defaultdict(list)
    for row in map(json.loads, path.read_text().splitlines()):
        name = row.get("name", "")
        if name:
            result[_match_key(name)].append(row["system_id"])
    return result


def _hardware(row: dict[str, str]) -> dict[str, str]:
    cache = row.get("cache", "")
    if not cache and row.get("primary_cache"):
        cache = "; ".join(
            value
            for value in (row.get("primary_cache", ""), row.get("secondary_cache", ""), row.get("other_cache", ""))
            if value and value.lower() != "none"
        )
    if not cache and row.get("cache_instr_kb"):
        cache = f"{row.get('cache_instr_kb', '')}/{row.get('cache_data_kb', '')} KB"
    compiler = row.get("compiler", "") or "; ".join(
        value for value in (row.get("c_compiler", ""), row.get("fortran_compiler", "")) if value
    )
    return {
        "cpu": row.get("processor", "").strip(),
        "clock": row.get("clock_mhz", "").strip(),
        "cache": cache,
        "memory": f"{row.get('memory_mb', '').strip()} MB" if row.get("memory_mb", "").strip() else "",
        "os": row.get("operating_system", "").strip(),
        "compiler": compiler,
    }


def _missing_core(hardware: dict[str, str]) -> list[str]:
    return [field for field in CORE_HARDWARE_FIELDS if not hardware.get(field)]


def _hardware_tables(paths: tuple[Path, ...]) -> dict[str, list[tuple[Path, dict[str, str]]]]:
    result: dict[str, list[tuple[Path, dict[str, str]]]] = defaultdict(list)
    for path in paths:
        if not path.exists():
            continue
        for row in _read_csv(path):
            result[_match_key(row["system"])].append((path, row))
    return result


def _hardware_cells(hardware: dict[str, str]) -> dict[str, str]:
    return {
        f"hardware_cpu": hardware.get("cpu", ""),
        f"hardware_clock_mhz": hardware.get("clock", ""),
        f"hardware_cache": hardware.get("cache", ""),
        f"hardware_memory_mb": hardware.get("memory", ""),
        f"hardware_os": hardware.get("os", ""),
        f"hardware_compiler": hardware.get("compiler", ""),
    }


def _model_key(system_key: str, baseline_by_key: dict[str, str], models: dict[str, list[str]]) -> str:
    if system_key in baseline_by_key:
        return baseline_by_key[system_key]
    candidates = sorted(set(models.get(system_key, [])))
    if len(candidates) == 1:
        return candidates[0]
    return "sys:candidate:" + system_key


def _numeric(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _sensitivity_row(cohort, description, rows, baseline_factor, *, uses_baseline, uses_hp, uses_dec, note):
    edges = speed_edges(rows)
    bridge = bridge_log(edges)
    _, samples, _ = joint_bootstrap([], edges, DEFAULT_DRAWS, DEFAULT_SEED)
    low, high = (float(value) for value in np.quantile(samples, [0.025, 0.975]))
    factor = math.exp(bridge)
    models = sum(len(values) for values in edges.values())
    return {
        "cohort": cohort,
        "description": description,
        "rows": len(rows),
        "models": models,
        "bridge_factor": f"{factor:.9f}",
        "ci95_low": f"{low:.9f}",
        "ci95_high": f"{high:.9f}",
        "delta_factor_vs_baseline": f"{factor - baseline_factor:.9f}",
        "uses_baseline": str(uses_baseline).lower(),
        "uses_hp700_brief": str(uses_hp).lower(),
        "uses_dec_n3909": str(uses_dec).lower(),
        "note": note,
    }


def build_bridge_review(
    aggregate: Path,
    evidence_path: Path,
    observations: Path,
    system_models: Path,
    hardware_tables: tuple[Path, ...],
    raw_spec: Path,
    output_dir: Path,
    research_dir: Path,
) -> dict[str, object]:
    snapshot = _snapshot_systems(aggregate)
    models = _model_key_map(system_models)
    baseline_rows = [row for row in _read_csv(evidence_path) if row.get("edge") == SPEED_EDGE]
    baseline_by_key = {_match_key(row["system"]): row["model_key"] for row in baseline_rows}
    baseline_models = {row["model_key"] for row in baseline_rows}
    hardware_by_key = _hardware_tables(hardware_tables)
    review_rows: list[dict[str, str]] = []

    # Existing bridge-table rows, with recovered same-model hardware where present.
    for row in baseline_rows:
        system = row["system"]
        system_key = _match_key(system)
        configs = hardware_by_key.get(system_key, [])
        hardware = _hardware(configs[0][1]) if configs else {}
        hardware_source = str(configs[0][0]) if configs else ""
        review_rows.append(
            {
                "candidate_id": row["result_id"].rsplit(":", 1)[-1],
                "candidate_group": "existing_bridge_baseline",
                "system": system,
                "system_key": system_key,
                "model_key": row["model_key"],
                "snapshot_match": "true",
                "duplicate_baseline_model": "false",
                "specint89": row["x"],
                "specint89_raw": row["x"],
                "specint92": row["y_vaxen"],
                "int92_to_int89": f"{float(row['y_vaxen']) / float(row['x']):.6f}",
                "log_ratio": row["log_ratio"],
                "spec89_source": row["result_id"],
                "spec92_source": row["result_id"],
                **_hardware_cells(hardware),
                "hardware_source": hardware_source,
                "hardware_status": "recovered_same_model_table_not_original_run" if hardware else "missing",
                "hardware_missing_core_fields": ";".join(_missing_core(hardware)),
                "review_status": "baseline_used",
                "review_notes": (
                    f"Hardware configuration from recovered same-model table {hardware_source}; original run configuration is not stated in this bridge row."
                    if hardware
                    else "No recovered hardware configuration for this system."
                ),
            }
        )

    # HP 700 Performance Brief source-paired candidates.
    hp_path = next((path for path in hardware_tables if "hp700" in path.name), DEFAULT_HP700_TABLE)
    hp_rows = _read_csv(hp_path) if hp_path.exists() else []
    hp_ev = []
    for row in hp_rows:
        system = row["system"]
        system_key = _match_key(system)
        snap = snapshot.get(system_key)
        snapshot_match = snap is not None
        model = _model_key(system_key, baseline_by_key, models)
        hardware = _hardware(row)
        duplicate_baseline = model in baseline_models
        x = _numeric(row.get("SPECint89", ""))
        y = _numeric(row.get("SPECint92", ""))
        log_ratio = f"{math.log(y / x):.15g}" if x and y else ""
        if not snapshot_match:
            status = "excluded_variant_not_in_spec89_snapshot"
            note = "System is absent from the SPEC89 snapshot; retained for review only."
        elif duplicate_baseline:
            status = "candidate_source_paired_vendor_brief_duplicate_model"
            note = "Source-paired HP brief pair for a model already in the baseline bridge table; values/config differ from the baseline row."
        else:
            status = "candidate_source_paired_vendor_brief"
            note = "Source-paired HP 1992 performance-brief row; vendor evidence, not a verified official SPEC submission."
        review_rows.append(
            {
                "candidate_id": row["record_id"],
                "candidate_group": "hp700_brief_source_paired",
                "system": system,
                "system_key": system_key,
                "model_key": model,
                "snapshot_match": str(snapshot_match).lower(),
                "duplicate_baseline_model": str(duplicate_baseline).lower(),
                "specint89": row.get("SPECint89", ""),
                "specint89_raw": _joined(snap["specint89"]) if snap else "",
                "specint92": row.get("SPECint92", ""),
                "int92_to_int89": f"{y / x:.6f}" if x and y else "",
                "log_ratio": log_ratio,
                "spec89_source": f"HP 700 Performance Brief PDF pp. {row.get('pdf_page_range', '')}",
                "spec92_source": f"HP 700 Performance Brief PDF pp. {row.get('pdf_page_range', '')}",
                **_hardware_cells(hardware),
                "hardware_source": str(hp_path),
                "hardware_status": "complete_in_source",
                "hardware_missing_core_fields": ";".join(_missing_core(hardware)),
                "review_status": status,
                "review_notes": note
                + (f" Snapshot SPECint89 values: {_joined(snap['specint89'])}." if snap and snap["specint89"] else ""),
            }
        )
        if snapshot_match and x and y:
            hp_ev.append(
                {
                    "edge": SPEED_EDGE,
                    "model_key": model,
                    "x": x,
                    "y_vaxen": y,
                    "log_ratio": math.log(y / x),
                    "source": "hp700_brief",
                }
            )

    # DEC N3909 curated SPECint92 observations matched to SPEC89 snapshot systems with SPECint89.
    curated = []
    for line in observations.read_text().splitlines():
        row = json.loads(line)
        if row.get("metric_id") != "SPECint92":
            continue
        system = row.get("system", "")
        system_key = _match_key(system)
        snap = snapshot.get(system_key)
        if not snap or not snap["specint89"]:
            continue
        curated.append((row, system, system_key, snap))
    dec_ev = []
    for row, system, system_key, snap in curated:
        model = _model_key(system_key, baseline_by_key, models)
        configs = hardware_by_key.get(system_key, [])
        hardware = _hardware(configs[0][1]) if configs else {}
        hardware_source = str(configs[0][0]) if configs else ""
        x = statistics.median(float(value) for value in snap["specint89"])
        y = float(row["value"])
        duplicate_baseline = model in baseline_models
        same_pair = any(
            abs(float(item["x"]) - x) < 1e-9 and abs(float(item["y_vaxen"]) - y) < 1e-9
            for item in baseline_rows
            if item["model_key"] == model
        )
        status = "candidate_cross_source_same_pair_as_baseline" if same_pair else "candidate_cross_source_needs_config_review"
        review_rows.append(
            {
                "candidate_id": row.get("observation_id", ""),
                "candidate_group": "dec_n3909_cross_source",
                "system": system,
                "system_key": system_key,
                "model_key": model,
                "snapshot_match": "true",
                "duplicate_baseline_model": str(duplicate_baseline).lower(),
                "specint89": f"{x:.9g}",
                "specint89_raw": _joined(snap["specint89"]),
                "specint92": f"{y:.9g}",
                "int92_to_int89": f"{y / x:.6f}",
                "log_ratio": f"{math.log(y / x):.15g}",
                "spec89_source": _joined(snap["record_ids"]),
                "spec92_source": f"{row.get('source_id', '')}: {row.get('locator', '')}",
                **_hardware_cells(hardware),
                "hardware_source": hardware_source,
                "hardware_status": "cross_document_same_model_config" if hardware else "missing",
                "hardware_missing_core_fields": ";".join(_missing_core(hardware)),
                "review_status": status,
                "review_notes": (
                    "SPECint89 from the SPEC89 snapshot and SPECint92 from DEC N3909 ("
                    + json.dumps(row.get("conditions", {}), sort_keys=True)
                    + "); hardware configuration from DECstation Family Performance Summary v2.1 same model/OS; compiler/test run are not stated in DEC N3909."
                ),
            }
        )
        dec_ev.append(
            {
                "edge": SPEED_EDGE,
                "model_key": model,
                "x": x,
                "y_vaxen": y,
                "log_ratio": math.log(y / x),
                "source": "dec_n3909",
            }
        )

    # Netlib CPU92 speed records can match snapshot systems; flag factual/software-era conflicts.
    speed_records, _ = collect_speed92(raw_spec)
    netlib_groups: dict[str, list] = defaultdict(list)
    for record in speed_records:
        system_key = _match_key(record.system)
        if system_key not in snapshot or not snapshot[system_key]["specint89"]:
            continue
        netlib_groups[system_key].append(record)
    for system_key, records in sorted(netlib_groups.items()):
        snap = snapshot[system_key]
        record = sorted(records, key=lambda item: (item.peak is None, -(item.peak or 0), -(item.base or 0)))[0]
        related_hp = [row for row in hp_rows if _match_key(row["system"]) == system_key]
        hardware = _hardware(related_hp[0]) if related_hp else {}
        values = [value for value in (record.base, record.peak) if value is not None]
        review_rows.append(
            {
                "candidate_id": record.result_id,
                "candidate_group": "netlib_cpu92_speed_conflict",
                "system": sorted(snap["names"])[0],
                "system_key": system_key,
                "model_key": _model_key(system_key, baseline_by_key, models),
                "snapshot_match": "true",
                "duplicate_baseline_model": "false",
                "specint89": f"{statistics.median(float(value) for value in snap['specint89']):.9g}",
                "specint89_raw": _joined(snap["specint89"]),
                "specint92": " / ".join(f"{value:g}" for value in values),
                "int92_to_int89": "",
                "log_ratio": "",
                "spec89_source": _joined(snap["record_ids"]),
                "spec92_source": record.source_url,
                **_hardware_cells(hardware),
                "hardware_source": str(hp_path) if related_hp else "",
                "hardware_status": "cross_document_same_model_config" if hardware else "missing",
                "hardware_missing_core_fields": ";".join(_missing_core(hardware)),
                "review_status": "hold_conflicting_software_era",
                "review_notes": (
                    f"Netlib CPU92 speed record CPU={record.raw_fields.get('CPU', '')}; compiler={record.raw_fields.get('Compilers & Version', '')}; "
                    f"base/peak={record.base}/{record.peak}. Source URL indicates a later submission era; do not pair with 1992 SPECint89 without configuration confirmation."
                ),
            }
        )

    # Baseline evidence for sensitivity.
    baseline_ev = [
        {
            "edge": SPEED_EDGE,
            "model_key": row["model_key"],
            "x": float(row["x"]),
            "y_vaxen": float(row["y_vaxen"]),
            "log_ratio": float(row["log_ratio"]),
            "source": "baseline",
        }
        for row in baseline_rows
    ]
    baseline_models_rows = {row["model_key"] for row in baseline_ev}
    new_hp = [row for row in hp_ev if row["model_key"] not in baseline_models_rows]
    new_dec = [row for row in dec_ev if row["model_key"] not in baseline_models_rows]
    baseline_edges = speed_edges(baseline_ev)
    baseline_factor = math.exp(bridge_log(baseline_edges))
    sensitivity = [
        _sensitivity_row(
            "baseline_existing_bridge",
            "Existing 17-row SPEC89 bridge table (15 model centers).",
            baseline_ev,
            baseline_factor,
            uses_baseline=True,
            uses_hp=False,
            uses_dec=False,
            note="Production baseline; not modified by this audit.",
        ),
        _sensitivity_row(
            "baseline_plus_hp700_brief_all",
            "Baseline plus 8 matched HP 700 Performance Brief source-paired rows.",
            baseline_ev + hp_ev,
            baseline_factor,
            uses_baseline=True,
            uses_hp=True,
            uses_dec=False,
            note="Two HP models duplicate baseline models; model centers use median of rows.",
        ),
        _sensitivity_row(
            "baseline_plus_hp700_brief_new_models",
            "Baseline plus the 6 HP brief models absent from the baseline bridge.",
            baseline_ev + new_hp,
            baseline_factor,
            uses_baseline=True,
            uses_hp=True,
            uses_dec=False,
            note="Excludes HP 9000/710 and HP 9000/750 duplicates.",
        ),
        _sensitivity_row(
            "baseline_plus_dec_n3909_all",
            "Baseline plus 5 DEC N3909 SPECint92 cross-source rows matched to snapshot SPECint89.",
            baseline_ev + dec_ev,
            baseline_factor,
            uses_baseline=True,
            uses_hp=False,
            uses_dec=True,
            note="DECstation 5000/240 repeats the baseline pair; four models are new.",
        ),
        _sensitivity_row(
            "baseline_plus_dec_n3909_new_models",
            "Baseline plus the 4 new DEC N3909 models.",
            baseline_ev + new_dec,
            baseline_factor,
            uses_baseline=True,
            uses_hp=False,
            uses_dec=True,
            note="Excludes baseline DECstation 5000/240 duplicate.",
        ),
        _sensitivity_row(
            "baseline_plus_all_recovered",
            "Baseline plus 8 matched HP brief rows and 5 DEC N3909 rows.",
            baseline_ev + hp_ev + dec_ev,
            baseline_factor,
            uses_baseline=True,
            uses_hp=True,
            uses_dec=True,
            note="All recoverable source-matched candidate rows, including duplicate model rows.",
        ),
        _sensitivity_row(
            "baseline_plus_new_models_only",
            "Baseline plus 6 new HP models and 4 new DEC models.",
            baseline_ev + new_hp + new_dec,
            baseline_factor,
            uses_baseline=True,
            uses_hp=True,
            uses_dec=True,
            note="Excludes models already in the baseline bridge.",
        ),
        _sensitivity_row(
            "baseline_replace_hp_duplicates_with_brief",
            "Baseline with HP 710/750 baseline rows removed and replaced by HP brief rows.",
            [row for row in baseline_ev if row["model_key"] not in {"sys:hp9000/710", "sys:hp9000/750"}] + hp_ev,
            baseline_factor,
            uses_baseline=True,
            uses_hp=True,
            uses_dec=False,
            note="Tests replacing the older HP baseline pairs with the 1992 HP brief pairs.",
        ),
        _sensitivity_row(
            "hp700_brief_only",
            "8 matched HP 700 Performance Brief source-paired rows only.",
            hp_ev,
            baseline_factor,
            uses_baseline=False,
            uses_hp=True,
            uses_dec=False,
            note="New-source cohort without the original bridge.",
        ),
        _sensitivity_row(
            "dec_n3909_only",
            "5 DEC N3909 cross-source DECstation pairs only.",
            dec_ev,
            baseline_factor,
            uses_baseline=False,
            uses_hp=False,
            uses_dec=True,
            note="New-source cohort without the original bridge.",
        ),
        _sensitivity_row(
            "recovered_only_combined",
            "8 HP brief rows plus 5 DEC N3909 rows only.",
            hp_ev + dec_ev,
            baseline_factor,
            uses_baseline=False,
            uses_hp=True,
            uses_dec=True,
            note="New-source cohort without the original bridge.",
        ),
    ]

    output_dir.mkdir(parents=True, exist_ok=True)
    research_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "bridge-review.csv", review_rows, fields=REVIEW_FIELDS, lineterminator="\n")
    write_csv(output_dir / "bridge-sensitivity.csv", sensitivity, fields=SENSITIVITY_FIELDS, lineterminator="\n")
    write_csv(research_dir / "spec89-bridge-review.csv", review_rows, fields=REVIEW_FIELDS, lineterminator="\n")
    write_csv(research_dir / "spec89-bridge-sensitivity.csv", sensitivity, fields=SENSITIVITY_FIELDS, lineterminator="\n")
    summary = {
        "review_rows": len(review_rows),
        "review_status_counts": dict(Counter(row["review_status"] for row in review_rows)),
        "hardware_status_counts": dict(Counter(row["hardware_status"] for row in review_rows)),
        "review_rows_with_snapshot_match": sum(row["snapshot_match"] == "true" for row in review_rows),
        "baseline_bridge_factor": f"{baseline_factor:.9f}",
        "sensitivity": sensitivity,
        "decision": "do_not_change_production_bridge_without_configuration_review",
        "decision_notes": [
            "HP 700 brief source-paired candidate cohort gives a materially lower bridge factor than the existing bridge.",
            "DEC N3909 cross-source DECstation cohort gives a higher factor than the existing bridge.",
            "The spread between recovered source cohorts is larger than the baseline confidence interval width; compiler/run configuration review is required before promotion.",
            "The HP 9000/720 Netlib CPU92 speed record is flagged as a conflicting later-era software/compiler measurement and is held out of the main sensitivity cohorts.",
        ],
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


@click.command("audit-bridge")
@click.option("--aggregate", type=click.Path(path_type=Path), default=DEFAULT_AGGREGATE, show_default=True)
@click.option("--evidence", type=click.Path(path_type=Path), default=DEFAULT_EVIDENCE, show_default=True)
@click.option("--observations", type=click.Path(path_type=Path), default=DEFAULT_OBSERVATIONS, show_default=True)
@click.option("--system-models", type=click.Path(path_type=Path), default=DEFAULT_SYSTEM_MODELS, show_default=True)
@click.option(
    "--hardware-table",
    "hardware_tables",
    type=click.Path(path_type=Path),
    multiple=True,
    default=DEFAULT_HARDWARE_TABLES,
    show_default=True,
)
@click.option("--raw-spec", type=click.Path(path_type=Path), default=DEFAULT_RAW_SPEC, show_default=True)
@click.option("--output-dir", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
@click.option("--research-dir", type=click.Path(path_type=Path), default=DEFAULT_RESEARCH_DIR, show_default=True)
def audit_bridge_command(
    aggregate: Path,
    evidence: Path,
    observations: Path,
    system_models: Path,
    hardware_tables: tuple[Path, ...],
    raw_spec: Path,
    output_dir: Path,
    research_dir: Path,
) -> None:
    """Review SPECint89 -> SPECint92 bridge candidates and run sensitivity."""
    try:
        summary = build_bridge_review(
            aggregate,
            evidence,
            observations,
            system_models,
            hardware_tables,
            raw_spec,
            output_dir,
            research_dir,
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(summary, sort_keys=True))
