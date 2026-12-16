"""Normalize selected OpenBenchmarking results into a clean auxiliary pilot slice."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import click
from cpushowspeed.research_io import write_csv

DEFAULT_INPUT = Path("data/raw/openbenchmarking/pilot-tests-2026-12-16")
DEFAULT_OUTPUT = Path("data/derived/openbenchmarking/pilot-slice-2026-12-16")

TARGETS = {
    "pts/coremark-1.0.1": {
        "label": "CoreMark",
        "descriptions": {"CoreMark Size 666 - Iterations Per Second"},
        "scale": "Iterations/Sec",
        "proportion": "HIB",
    },
    "pts/compress-7zip-1.13.1": {
        "label": "7-Zip",
        "descriptions": {"Test: Compression Rating", "Test: Decompression Rating"},
        "scale": "MIPS",
        "proportion": "HIB",
    },
    "pts/simdjson-2.4.0": {
        "label": "Simdjson",
        "descriptions": None,
        "description_prefix": "Throughput Test: ",
        "scale": "GB/s",
        "proportion": "HIB",
    },
}
OBS_FIELDS = (
    "observation_id",
    "source_result_id",
    "result_key",
    "system_identifier",
    "test_key",
    "test_label",
    "test_identifier",
    "test_profile_title",
    "app_version",
    "description",
    "arguments",
    "variant_key",
    "scale",
    "proportion",
    "value",
    "raw_count",
    "raw_min",
    "raw_median",
    "raw_max",
    "architecture",
    "architecture_raw",
    "processor",
    "os",
    "kernel",
    "compiler",
    "memory",
    "timestamp",
    "client_version",
    "parser_title",
    "source_url",
    "sha256",
)
VARIANT_FIELDS = (
    "test_key",
    "test_label",
    "app_version",
    "description",
    "arguments",
    "scale",
    "proportion",
    "architecture",
    "rows",
    "documents",
    "min_year",
    "max_year",
    "min_value",
    "median_value",
    "max_value",
)


def _architecture(kernel: str) -> tuple[str, str]:
    text = kernel or ""
    match = re.search(r"\((x86_64|aarch64|arm64|armv7l|ppc64le|ppc64|riscv64)\)", text)
    if not match:
        match = re.search(r"\b(x86_64|aarch64|arm64|armv7l|ppc64le|ppc64|riscv64)\b", text)
    raw = match.group(1) if match else ""
    normalized = {"arm64": "aarch64"}.get(raw, raw)
    return normalized, raw


def _target_row(item: dict, result: dict, system_id: str, system: dict) -> dict | None:
    identifier = (item.get("identifier") or "").strip()
    spec = TARGETS.get(identifier)
    if not spec:
        return None
    description = item.get("description", "")
    arguments = item.get("arguments", "")
    if spec["descriptions"] is not None and description not in spec["descriptions"]:
        return None
    prefix = spec.get("description_prefix")
    if prefix and not description.startswith(prefix):
        return None
    if item.get("scale") != spec["scale"] or item.get("proportion") != spec["proportion"]:
        return None
    value_block = item.get("results", {}).get(system_id, {})
    return {
        "source_result_id": result["_result_id"],
        "result_key": result["_result_key"],
        "system_identifier": system_id,
        "test_key": identifier,
        "test_label": spec["label"],
        "test_identifier": identifier,
        "test_profile_title": (item.get("title") or "").strip(),
        "app_version": item.get("app_version", ""),
        "description": description,
        "arguments": arguments,
        "scale": item.get("scale", ""),
        "proportion": item.get("proportion", ""),
        "raw_values": value_block.get("raw_values", []),
        "value": value_block.get("value", ""),
        "architecture": system["architecture"],
        "architecture_raw": system["architecture_raw"],
        "processor": system["processor"],
        "os": system["os"],
        "kernel": system["kernel"],
        "compiler": system["compiler"],
        "memory": system["memory"],
        "timestamp": system["timestamp"],
        "client_version": system["client_version"],
        "parser_title": system["parser_title"],
        "source_url": system["source_url"],
        "sha256": system["sha256"],
    }


def _numeric(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def build_pilot_slice(input_dir: Path, output_dir: Path) -> dict[str, object]:
    manifest_path = input_dir / "manifest.csv"
    if not manifest_path.exists():
        raise ValueError(f"missing OpenBenchmarking manifest: {manifest_path}")
    manifest = list(csv.DictReader(manifest_path.open()))
    observations = []
    excluded_missing_value = 0
    for entry in manifest:
        result_id = entry["result_id"]
        raw_path = input_dir / "json" / f"{result_id}.json"
        doc = json.loads(raw_path.read_text(encoding="utf-8"))
        doc["_result_id"] = result_id
        systems = {}
        for system_id, system in doc.get("systems", {}).items():
            hw = system.get("hardware", {})
            sw = system.get("software", {})
            kernel = sw.get("Kernel", "")
            architecture, architecture_raw = _architecture(kernel)
            systems[system_id] = {
                "architecture": architecture,
                "architecture_raw": architecture_raw,
                "processor": hw.get("Processor", ""),
                "os": sw.get("OS", ""),
                "kernel": kernel,
                "compiler": sw.get("Compiler", ""),
                "memory": hw.get("Memory", ""),
                "timestamp": system.get("timestamp", ""),
                "client_version": system.get("client_version", ""),
                "parser_title": doc.get("title", ""),
                "source_url": entry["url"],
                "sha256": entry["sha256"],
            }
        for result_key, item in doc.get("results", {}).items():
            if (item.get("identifier") or "").strip() not in TARGETS:
                continue
            for system_id in item.get("results", {}):
                system = systems.get(system_id)
                if not system:
                    continue
                row = _target_row(item, {**doc, "_result_key": result_key}, system_id, system)
                if not row:
                    continue
                number = _numeric(row["value"])
                if number is None:
                    excluded_missing_value += 1
                    continue
                raw = [value for value in (_numeric(v) for v in row.pop("raw_values", [])) if value is not None]
                row["variant_key"] = "|".join(
                    (row["test_label"], row["app_version"], row["description"], row["arguments"], row["scale"])
                )
                row["value"] = f"{number:.9g}"
                row["raw_count"] = len(raw)
                row["raw_min"] = f"{min(raw):.9g}" if raw else ""
                row["raw_median"] = f"{statistics.median(raw):.9g}" if raw else ""
                row["raw_max"] = f"{max(raw):.9g}" if raw else ""
                row["observation_id"] = hashlib.blake2b(
                    f"{result_id}|{row['result_key']}|{system_id}|{row['description']}|{row['arguments']}".encode(),
                    digest_size=12,
                ).hexdigest()
                observations.append(row)
    observations.sort(
        key=lambda row: (
            row["test_label"],
            row["variant_key"],
            row["architecture"],
            row["timestamp"],
            row["source_result_id"],
            row["system_identifier"],
        )
    )

    group_values = defaultdict(list)
    for row in observations:
        key = (
            row["test_key"],
            row["test_label"],
            row["app_version"],
            row["description"],
            row["arguments"],
            row["scale"],
            row["proportion"],
            row["architecture"],
        )
        group_values[key].append(row)
    variant_rows = []
    for key, rows in sorted(group_values.items()):
        numeric_values = [float(row["value"]) for row in rows]
        years = [row["timestamp"][:4] for row in rows if row["timestamp"]]
        variant_rows.append(
            {
                **dict(zip(VARIANT_FIELDS[:8], key)),
                "rows": len(rows),
                "documents": len({row["source_result_id"] for row in rows}),
                "min_year": min(years) if years else "",
                "max_year": max(years) if years else "",
                "min_value": f"{min(numeric_values):.9g}",
                "median_value": f"{statistics.median(numeric_values):.9g}",
                "max_value": f"{max(numeric_values):.9g}",
            }
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "pilot-observations.csv", observations, fields=OBS_FIELDS, lineterminator="\n")
    write_csv(output_dir / "pilot-variants.csv", variant_rows, fields=VARIANT_FIELDS, lineterminator="\n")
    tests = {}
    for test_key, spec in TARGETS.items():
        rows = [row for row in observations if row["test_key"] == test_key]
        tests[test_key] = {
            "label": spec["label"],
            "rows": len(rows),
            "result_documents": len({row["source_result_id"] for row in rows}),
            "architectures": dict(Counter(row["architecture"] for row in rows)),
            "app_versions": dict(Counter(row["app_version"] for row in rows)),
            "descriptions": dict(Counter(row["description"] for row in rows)),
        }
    filters = {
        key: {name: (sorted(value) if isinstance(value, set) else value) for name, value in spec.items()}
        for key, spec in TARGETS.items()
    }
    summary = {
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "observations": len(observations),
        "excluded_missing_value": excluded_missing_value,
        "variant_rows": len(variant_rows),
        "tests": tests,
        "filters": filters,
    }
    (output_dir / "pilot-summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


@click.group()
def benchmarks() -> None:
    """External auxiliary benchmark sources."""


@click.command("openbenchmarking-pilot")
@click.option("--input-dir", type=click.Path(path_type=Path), default=DEFAULT_INPUT, show_default=True)
@click.option("--output-dir", type=click.Path(path_type=Path), default=DEFAULT_OUTPUT, show_default=True)
def openbenchmarking_pilot_command(input_dir: Path, output_dir: Path) -> None:
    """Build the CoreMark/7-Zip/Simdjson pilot slice from local OpenBenchmarking JSON."""
    try:
        summary = build_pilot_slice(input_dir, output_dir)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(json.dumps(summary, sort_keys=True))


benchmarks.add_command(openbenchmarking_pilot_command)
