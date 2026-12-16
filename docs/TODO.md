# Research roadmap

Unchecked items are not implemented or verified. Move stable findings to their
owning document as work lands; remove superseded items.

## SPEC hardware matching and bridge expansion

- [x] Re-extract cached integer SPEC disclosures (CPU95–CPU2026) into a
      hardware detail table covering cache, RAM, chips/cores/threads, copies,
      OS/compiler/flags; quantify missing fields per generation before expanding
      bridge fits.
- [x] Review remaining candidate pairs excluded by the hardware-tier rules with
      `cpushowspeed spec review-candidates` (679 pairs dispositioned; no
      automatic admissions; non-x86 candidates retained for architecture review).
- [ ] Manually verify the 12 CPU2000→CPU2006 priority candidates (4 identity and
      8 cache-same memory-configuration rows) before updating aliases or memory
      rules.
- [ ] Evaluate the 79 pure clock-only candidate pairs in a separate
      clock-scaling study before admitting them to any equal-clock fit.
- [x] Build the local SPEC89/92 system, hardware-field and bridge-candidate
      backlog with `cpushowspeed spec89 audit-backlog`.
- [x] Review recovered SPEC89→SPEC92 bridge candidates and run source-cohort
      sensitivity with `cpushowspeed spec89 audit-bridge`; keep the production
      bridge unchanged pending configuration review.
- [ ] Resolve HP 700 brief and DEC N3909 candidate run configurations
      (compiler, OS and test setup) before deciding whether to broaden or refit
      the SPEC89→SPEC92 bridge factor.
- [x] Extract the recovered HP 700 Performance Brief (G05) system and
      configuration tables into `research/data/spec/cpu92-hp700-brief-1992-systems.csv`
      and consume them in the backlog audit.
- [x] Extract the DEC Alpha OSF/1 official SPEC CINT92/CFP92 sheet hardware and
  scores from CHM 102749938 into
  `research/data/spec/cpu92-dec-alpha-osf1-spec-sheets-1993-systems.csv`, plus
  the OpenVMS/OSF/1 Server and Workstation performance-brief summary tables
  into `research/data/spec/cpu92-dec-alpha-performance-briefs-1992-1993-systems.csv`,
  and consume both in the backlog audit.
- [x] Extract the recovered DECstation v2.1, VAXstation v3.0, VAX 4000/6000
  and DTJ VAX system tables into
  `research/data/spec/cpu89-decstation-1992-systems.csv`,
  `research/data/spec/cpu89-dec-vaxstation-1992-systems.csv` and
  `research/data/spec/cpu89-dec-vax-4000-6000-1992-systems.csv`, and consume
  them in the backlog audit.
- [ ] Recover SPEC89–SPEC92 source documents and hardware configurations
  (original newsletters/scans, Netlib, Usenet, vendor reports) to rebuild
  early bridges beyond the narrow SPEC89→SPEC92 peak bridge.
- [ ] Finish Chandra OCR publication of CHM 102749954 dense raw-table pages
  11/15/17/18/19 (needs larger model context or page splitting; the relevant
  hardware and score pages are already extracted).
- [x] Pilot OpenBenchmarking/Phoronix download and normalization:
      latest-120 and targeted-test batches downloaded; CoreMark, 7-Zip and
      Simdjson pilot slice produced by
      `cpushowspeed benchmarks openbenchmarking-pilot`.
- [ ] Extend the auxiliary benchmark pilot to Geekbench Browser API,
      Blender Open Data and vendor/architecture reports; decide source terms
      and whether normalized pilot outputs become tracked data.

- [ ] Refit the CPU2026 edge as its published integer-rate cohort grows, and
      seek independent nonadjacent or three-suite overlaps for a cycle check.
- [ ] Assess systematic calibration bias separately from the implemented
      conditional chain bootstrap intervals before treating the result as a
      public historical performance index.
- [ ] Keep the 1992 Digital manufacturer brief separate from official
      submissions; it is supporting source evidence, not a SPEC submission.
- [ ] Extend the [historical JSONL observations](../research/data/historical/README.md)
      with source-checked mix definitions, configuration details and timing
      conditions; reproduce published KIPS calculations before fitting them.
- [ ] Work through the [pre-SPEC source catalog](sources.md#pre-spec-collection-phase):
      recover original Gibson/ADP/Process Control definitions and COPRXX leads;
      collect historical results and source programs before choosing an assembly
      reconstruction pilot. Build a configuration-by-benchmark coverage table.
- [ ] Search the completed watchlist DocIR for benchmark and timing evidence;
      verify candidate tables and page mappings against local PDFs before
      curating values. The early-benchmark batch is processed; review its nine
      recovered Honeywell compound tables against original PDFs, including the
      12 inline images with unresolved assets. The v2 structural migration is
      complete; transcription and image resolution remain separate work.
- [ ] Inspect shortlisted bitsavers PDFs for model-specific timings and cite
      page numbers; reproduce published instruction-mix capacity examples.
- [ ] Work through the [machine watchlist](machine-watchlist.md), including
      original LINC timing and Honeywell 6180 hardware revisions.
- [ ] Assess CoreMark public score coverage, certification and concurrency,
      then seek same-system overlaps only if its rate convention is comparable.

## Historical calibration follow-up

- [ ] Validate older-machine estimates against independent evidence; agreement
      with inferred SPEC89 targets is not observed-target validation.
- [ ] Assess architecture/source holdouts and chronological extrapolation while
      retaining valid diverse observations regardless of residual magnitude.
- [ ] Define a trace/timing measurement contract before implementing the PDP-8/E
      assembly/SIMH pilot. No simulator wall-clock conversion is established.
