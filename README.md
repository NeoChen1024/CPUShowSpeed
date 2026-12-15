# CPUShowSpeed

CPUShowSpeed collects historical CPU benchmark results and puts them on a common
VAXen scale.

## The VAXen unit

Two quantities are kept separate and never converted into each other:

| Quantity | Meaning | Definition |
| --- | --- | --- |
| **rate-VAXen** | Whole-machine integer throughput | `SPECrate_int92 × 25500 / 604800` (VAX-11/780 = 1) |
| **speed-VAXen** | Single-job integer speed | `SPECint92` or `SPECbase_int92` (VAX-11/780 = 1) |

The same definitions apply to base scores. Values estimated from other suites —
SPEC89, classical benchmarks or instruction mixes — are always speed-VAXen, and
stay labeled as estimates rather than measured SPEC92 results. On multicore
machines, rate ÷ speed is a diagnostic of effective parallelism, not a conversion
rule. Stored numbers are unprefixed; `1 VAX`, `2 VAXen`, `1k VAXen` are display
labels only. See the [unit definitions](research/README.md#the-vaxen-unit) and
the [SPEC CPU92 rate definition](https://www.spec.org/cpu92/specrate.txt).

## Calibration model

Cross-suite scale factors use a multiplicative relationship through the origin,
`y = k × x`. The factor `k` is a geometric ratio estimator: take medians within
declared model/configuration groups, average the group log ratios, then
exponentiate. For adjacent modern suites, `x` is the newer suite's score and `y`
the older suite's; the direction is recorded for every model. This is not
ordinary least squares, and a free slope is reported only as a diagnostic.

Base and peak are fitted separately. Repeated submissions are retained, with
grouping controlling their weight. The relationship is approximate and may vary
across architectures, workloads and software. Classical composites use a fixed
equal-weight geometric mean of specified benchmark scores with a separate `k` for
each combination. Factor CI95, held-out P95 error and prediction uncertainty are
reported separately. Integer speed follows its own chain to SPECint92 and is
never fitted against rate.

## Research tracks

| Track | Purpose | Current state |
| --- | --- | --- |
| [1. VAXen reference](research/README.md#the-vaxen-unit) | Define the common unit and evidence classes | rate-VAXen (CPU92 rate normalization) and speed-VAXen (SPECint92 = 1) |
| [2. SPEC92–2026 rate and speed chains](research/spec-chains.md) | Fit successive integer-rate and integer-speed suites separately | Implemented; conditional calibration, CPU2026 coverage still limited |
| [3. SPEC89 recovery and bridge](research/spec89.md) | Recover SPEC89 scores and link SPECint89 → SPECint92 | One-edge peak estimate implemented |
| [4. Classical benchmark extension](research/classical-fits.md) | Calibrate early workloads to speed-VAXen | Direct and joint pair/triple experiments; older-machine extrapolation conditional |

CPUShowSpeed is an exploratory research project. A complete sixty-year series
has not been established, and the routes in the diagram are not all independent
evidence or equally validated. Start with the [research index](research/README.md);
the [model registry](research/model-registry.json) records metric types,
datasets, dependencies and shared evidence, and its [generated catalog](research/catalog.md)
maps every research document.

## Quick start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/). `requirements.txt`
is the single dependency list, and `uv.lock` pins the resolved environment.

```sh
uv sync
uv run cpushowspeed --help
uv run cpushowspeed research validate
uv run python -m unittest discover -s tests
```

Raw documents and derived datasets (`data/raw/`, `data/derived/`) are generated
locally and not tracked in Git. To build and view the [combined timeline](docs/timeline.md),
initialize the submodules once, then run the export and serve it over HTTP:

```sh
git submodule update --init
uv run cpushowspeed plot timeline
```

No npm build is required. The timeline's **Calculator** tab converts a SPEC score
or a classical score subset to VAXen with calibration CI95; see the
[classical prediction contract](docs/classical-prediction.md).

## Documentation

- [Documentation index](docs/README.md): contracts, methods and acquisition tools
- [Research index](research/README.md): analyses, source evidence and diagnostics
- [Roadmap](docs/TODO.md): open evidence and validation work

## License

Project code is released under the [MIT License](LICENSE). Third-party submodules
and archived source material keep their own provenance and terms; see
`third-party/` and [classic-benchs/original](classic-benchs/original/README.md).
