# SPEC integer-rate collection and fitting

The active collector stores public SPEC result exports and individual
**integer speed and rate** disclosures with source URLs, retrieval dates and SHA-256 metadata.
Original downloaded bytes remain under `data/raw/spec/`; generated manifests,
parsed records and paired-score exports remain under ignored `data/derived/spec/`. The
versioned research tables under `research/data/spec/fitting/` contain
source-linked factors. [SPEC Fair Use](https://www.spec.org/products/fairuse/)
governs public presentation of these results.

## Official CPU95–CPU2026 exports

```sh
./.venv/bin/cpushowspeed spec dump
./.venv/bin/cpushowspeed spec index
./.venv/bin/cpushowspeed spec verify
./.venv/bin/cpushowspeed spec fetch --generation cpu2017 --limit 25
./.venv/bin/cpushowspeed spec fetch --generation cpu95 --period res9509 --limit 25
```

`dump` caches one official bulk CSV per generation; `index` caches quarterly
publication pages and records the individual result IDs. `verify` compares
those IDs. The first full bulk snapshot, retrieved on 2026-09-25, contained
2,574 CPU95, 7,654 CPU2000, 48,381 CPU2006, 46,865 CPU2017 and 499 CPU2026
rows, **105,973** in total. These bulk rows cover all metric types; the
rate fit selects only integer-rate rows. An index entry's parsed track decides
which disclosure `fetch` downloads. The default `--track` is `integer-rate`;
`floating-point-rate` is available for separate acquisition.

Collections are resumable: cached pages and disclosures are skipped unless a
refresh flag is requested where supported. Uncached requests use `--delay`.
CPU95 disclosures use HTML; later suites prefer per-result CSV. Month-only
source dates retain month precision, and original exports may contain
non-UTF-8 bytes. The first integer-rate fit parsed respectively **773, 2,481,
15,039, 13,359 and 176** submissions from these five generations.

## Recovered Netlib CPU92 integer-rate results

Netlib separately published `crint92` issue summaries and full CINT92 rate
disclosures. The collector caches 22 issue summaries and 274 unique detailed
rate reports, then checks composite scores against the issue summaries and
per-benchmark rate rows:

```sh
./.venv/bin/cpushowspeed spec cpu92-rate-index
./.venv/bin/cpushowspeed spec cpu92-rate-fetch
./.venv/bin/cpushowspeed spec cpu92-rate-parse
```

The parser writes [result records](../data/derived/spec/cpu92-rate/cpu92-rate-records.csv)
and [per-benchmark copy counts and timings](../data/derived/spec/cpu92-rate/cpu92-rate-benchmarks.csv).
Netlib's 305 CINT92 speed disclosures (`data/raw/spec/cpu92/netlib/details/`) are read
by the input catalogue directly, with each composite checked against its six ratios
and the issue summaries. Both tracks use one page parser
(`cpushowspeed.spec.cpu92_disclosure`) that keeps all 21 labelled fields of the fixed PDS
layout verbatim, the issue (volume, number, month), the result table, the reported
means and the tuning notes; hardware availability, software availability and test
months are normalized to `YYYY-MM` and an unreadable value (two rate pages print
`######`) stays empty. A second compiler line (often the Fortran compiler) is joined
with `; `. The same parser reads all 232 CFP92 pages, which no adapter consumes.

Netlib's combined rate list omits one detail linked from an issue summary;
the [source audit](../research/spec-sources.md#spec-cpu92-integer-rate-archive) identifies it and
preserves the issue-linked result. The separate 1992 Digital vendor brief is
source evidence, not part of this official-submission fit.

## Reproduce the rate fits

```sh
./.venv/bin/cpushowspeed data extract
./.venv/bin/cpushowspeed data build
./.venv/bin/cpushowspeed chain fit-rate-generations
./.venv/bin/cpushowspeed chain fit-cpu92-rate-anchor
```

Both fit commands read the built database (`--database`, default
`data/derived/schema/cpushowspeed.sqlite`), whose observations come from the
hash-checked bulk exports and parsed CPU92 rate records, and pair results over
resolved system and processor identity. The first fits CPU95→CPU2026 adjacent
integer-rate scores. The second fits CPU92 rate directly to CPU95 rate and
extends the chain using the first command's strict factors, after checking
that both were fitted from the same database inputs. Both retain repeated submission
pairings in source-linked point exports while weighting processor
configurations in the factor calculation. The [primary rate audit](../research/spec-chains.md)
owns the methods, tables and limits. The VAXen chain is an
exploratory **throughput** normalization, not a measured score for a modern
VAX or a validated general conversion.

The preserved SPEC89 source snapshot and historical documents are archival
material. They do not enter these rate commands.

## Whole-chain rate confidence intervals

```sh
./.venv/bin/cpushowspeed chain bootstrap-rate
```

Run after both rate-fitting commands. The source-hash and edge-overlap checks
precede resampling. The command writes the compact
[chain CI table](../research/data/spec/fitting/integer-rate-chain-intervals.csv)
and ignored NPZ replicate arrays and JSON diagnostics under
`data/derived/spec/fitting/`. See the rate audit for the independence assumption
and uncertainty scope before propagating the draws.

## SPEC95/CPU2000 overlap-loss audit

`uv run cpushowspeed chain audit-cpu95-cpu2000 --fetch-review` reproduces
the [SPEC95/CPU2000 overlap-loss audit](../research/spec-sources.md#cpu95cpu2000-overlap-audit).
It exports candidate aliases, RAM/resource ablations and source-field checks
without changing production matches or coefficients. Omit `--fetch-review`
for cached-source-only review.

## Field and execution-resource audit

    uv run cpushowspeed spec audit-fields
    uv run cpushowspeed spec fetch-resources --generation cpu2017 --track integer-speed --limit 25
    uv run cpushowspeed spec fetch-resources --generation cpu2017 --track integer-rate --limit 25

The audit's --fetch-samples option restores the versioned reviewed sample manifest.
fetch-resources shares the resumable collector, raw cache and manifest, and accepts
integer/floating-point speed/rate tracks. Current detailed audit scope is integer.
Selected CSV tables retain benchmark copies/threads by mode; legacy CPU95/2000 HTML
rate tables are supported. No runtime count is inferred from enabled CPU resources.
[Resource audit](../research/spec-sources.md#source-fields-and-execution-resources) owns findings and coverage.

`uv run cpushowspeed spec audit-hardware` combines each cached integer bulk row
with its parsed disclosure into `data/derived/spec/hardware-audit/hardware-details.csv`
and writes per-generation/track missing-field counts to `hardware-coverage.csv`.
The table retains cache strings, raw and normalized memory, chips/cores/threads,
clock/turbo fields, OS/compiler/compiler category, pointer size, parallelization,
and base/peak runtime copy or thread ranges. It does not change any fit inputs.

`uv run cpushowspeed spec audit-candidates` joins the automatic non-hardware-tier
pair exports from `data/derived/spec/fitting/` with that detail table and writes
`candidate-pair-details.csv` and `candidate-summary.csv` under
`data/derived/spec/hardware-audit/`. It classifies clock, memory, core/thread
and processor-identity differences, compares cache strings and memory
slots/speed, and flags memory-capacity-only candidates for review.

`uv run cpushowspeed spec review-candidates` reads
`candidate-pair-details.csv`, assigns architecture/scope/disposition fields,
and writes `candidate-review-details.csv`, `candidate-review-summary.csv`,
`candidate-review-priority.csv`, `clock-scaling-candidates.csv` and
`summary.json` under `data/derived/spec/hardware-audit/`; compact summary and
priority CSVs are also written to `research/data/spec/hardware-audit/`. It does
not change production fit inputs or admit any candidate automatically.

Production rate and speed fits admit `hardware_near_memory_capacity` alongside
`hardware_near` for pairs with the same CPU, clock, chips, cores/threads, cache
and DIMM slots/speed/rank where only memory capacity differs. The
`uv run cpushowspeed chain audit-memory-capacity` command compares that policy
with a `hardware_near`-only baseline and writes edge and conditional-chain
comparison tables under `data/derived/spec/memory-capacity/`.

## SPEC89/SPEC92 hardware backlog
`uv run cpushowspeed spec89 audit-backlog` combines the local-only SPEC89
snapshot (`data/raw/spec89/`), the existing CPU92 Netlib disclosures,
already-extracted DEC SPEC92 observations, the extracted HP 700
Performance Brief (G05) system table, the DEC Alpha OSF/1 official
SPEC92 sheet table, the DEC Alpha OpenVMS/OSF/1 performance-brief summary
table, and the DECstation/VAX/VAXstation performance-report tables. It writes
system inventories,
missing-hardware-field flags, source-paired bridge rows, additional bridge
candidates, SPECint89 targets lacking SPEC92 evidence and existing gap/lead
lists under `data/derived/spec89/backlog/`. The command does not fetch or
admit new sources.

`uv run cpushowspeed spec89 audit-bridge` reviews recovered SPECint89/SPECint92
bridge candidates and runs source-cohort sensitivity, writing
`data/derived/spec89/bridge-review/` and the compact research outputs
`research/data/classic/spec89-bridge-review.csv` and
`spec89-bridge-sensitivity.csv`. It does not alter the production bridge factor.
