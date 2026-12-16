# Classic collection and overlap snapshots

`acquisition.csv` inventories downloaded sources and hashes, not measurements.

`mix-study/source-hunt.csv` records the expanded Gibson/ADP source search;
`source-hunt-acquisition.csv` records downloaded PDF hashes and locations.
`additional-observations.csv` contains ten page-verified vendor table cells
(six absolute ratings and four relative cells), independently of the generated
Longbottom inventory. It is not yet consumed by fitting. Preserve reported
units, variant names, processor counts and reference identities; blank dates
and processor counts mean unknown. `fit_eligible=false` means equivalence has
not been approved. See the [mix study](../../instruction-mix.md).

`mix-study/sc3-observations.csv` records twelve page-verified scores from the
1991 SC-3 paper. Gibson operations/s, Dhrystones/s and millions of Whetstones/s
remain distinct reported units; `reported_per_mhz` preserves the source ratio
column (Whetstone uses MWIPS/MHz * 1000). Empty fields mean unspecified.
`dinkiac-mix-weights.csv` and `dinkiac-simulation-results.csv` preserve the
1971 reconstruction model, seven weight/timing groups and all 33 result cells
(31 durations and two source dashes). These simulations are not measurements.
`ocr-review-checks.json` records arithmetic and OCR/transcription cross-checks.
These curated files remain separate from model inputs pending integration and
variant/configuration review; no fitted coefficients were changed.

`mix-study/ibm-1401-core-timings.csv` contains the first extracted slice of
IBM 1401/1460 instruction timing formulas from Form A24-6447-0 (PDF pp. 5–7
and 23): 52 rows = 27 core arithmetic, branch/compare, data-moving, misc and
multiply/divide rows plus all 25 CPU-core branch variants on PDF pp.6/23
(carriage channel, character equal, BWZ word-mark/zone, I/O-check error
branches, high-low-equal compare, processing-overlap busy and overlap off/on)
with the page-4 symbol key `N = 0.0115 ms` (1401) / `0.006 ms` (1460). The
original PDF was downloaded to local
`data/raw/classic/mix-study/A24-6447-0_1401_1460_Instruction_and_Timing_Summary.pdf`
with matching BLAKE3 `b9d5a38e2387ff93025bfe8da3c886b227109dbce7fa19c71f829ad13c80f791`
(the same hash recorded in the Chandra DocIR). All rows were checked
against the PDF text layer and cross-checked with the DocIR; verification is
`verified_against_downloaded_pdf_text_layer_and_chandra_docir_2026-12-16`
and `fit_eligible=false`. The PDF confirms that Move Characters and Edit
(`MCE`, p.7) and Multiply/Divide (`M`/`D`, p.23) have no timing formula on
these pages, and that the Logic Instructions section has branch/compare
instructions but no direct bitwise logical instruction. Optional peripheral
I/O branch instructions on PDF pp.8–24 are not included in this CPU-core
table.

`overlap-coverage.csv` and `overlap-audit.json` are compact outputs of
`cpushowspeed classic parse-sources` (copies of `source-coverage.csv` and
`audit.json`). Full records remain in the ignored derived output directory and
are loaded by `data extract`. Pairing is by resolved system in the fitters; the
former name-based `overlap-summary.csv`/`overlap-models.csv` were removed and
remain in Git history.
See the [overlap report](../../classical-fits.md#hardware-overlap) for coverage limits.

## Primary direct rate composite experiment

`rate-composite-summary.csv`, `rate-composite-target-coverage.csv` and
`rate-composite-audit.json` preserve the direct SPEC92 integer-rate experiment.
Factors produce VAXen; base/peak and pair/triple variants remain separate.
See [method and validation](../../classical-fits.md#direct-composites).

## SPEC89 to rate bridge experiment

`spec89-rate-bridge-evidence.csv`, `spec89-rate-bridge-summary.csv`,
`spec89-rate-summary.csv`, `spec89-rate-estimates.csv` and `spec89-rate-audit.json`
retain the two-edge bridge and joint-model experiment. Estimate intervals cover
coefficient uncertainty only; these rows are not historical rate measurements.
The compact estimate table omits bulk raw provenance, retaining stable source
record IDs and URLs. See [interpretation and reproduction](../../spec89.md).

## SPEC89 speed-bridge candidate review

`spec89-bridge-review.csv` and `spec89-bridge-sensitivity.csv` are outputs of
`cpushowspeed spec89 audit-bridge`. They preserve the 33 candidate review rows
(existing bridge rows, HP 700 Performance Brief pairs, DEC N3909 cross-source
DECstation pairs, and the held-out HP 9000/720 Netlib conflict) and the
source-cohort sensitivity factors. The production SPEC89 bridge is not changed
by this audit; the HP brief and DEC N3909 cohorts disagree enough that
configuration review is required first. See
[the bridge candidate review](../../spec89.md#bridge-candidate-review-2026-12-16).

## Sparse per-benchmark network

`network-coefficients.csv`, `network-summary.csv`, `network-frequency-checks.csv`
and `network-audit.json` preserve the missing-data network experiment. Each
coefficient applies to its named metric/version/unit. Estimated hardware values
are not measured rate scores; intervals describe conditional calibration only.
See [method and validation](../../classical-fits.md#sparse-network).

`mix-network-coefficients.csv`, `mix-network-holdout-summary.csv`,
`mix-network-anchor-comparison.csv` and `mix-network-audit.json` hold the same
network with Gibson/ADP ratings attached, one row per link scenario, clock policy,
cohort and metric. Mix coefficients are VAXen per KIPS and rest on unapproved
system links. See the [mix network](../../instruction-mix.md#mix-network).

## Instruction-mix bridge preparation

`mix-candidate-aliases.csv` is the frozen input of the step-4 review import,
which turned it into open `system_link` reviews; it does not approve hardware
identity and no fitter reads it. `mix-study/weights.csv` and `audit.json`
snapshot `mix inventory`. Full source listings including missing scores
remain in the generated `mix-records.csv`. See
[the preparation report](../../instruction-mix.md).

`mix-study/bridge-classical-fit-summary.csv` records exploratory `y=kx` factors
in classical-score units per mix KIPS, never VAXen, for the `resolved_system`
and `plus_pending_links` scenarios, each with its own group counts, bootstrap
CI95 and shared relative-error policy. `bridge-classical-coverage.csv` counts
pairs, mix rows, classical results and systems per metric.
`bridge-spec89-target-coverage.csv` and `bridge-spec92-target-coverage.csv`
record direct-bridge feasibility (currently zero pairs), and the hand-written
`bridge-spec89-family-leads.csv` keeps a rejected-for-fitting CPU-family lead.
`bridge-audit.json` preserves the database input digest, seed and
interpretation boundaries.
