# Notations Metrology Adapter

**Keep raw observations, indicated values, calibration, uncertainty and delivery history distinct.**

[Run](#run) · [Implemented scope](#implemented-scope) · [Research profile](#research-profile) · [Contracts](#contracts-and-limits)

## Notation Systems and this instrument

**Notation Systems — Frontier Tooling and Instrumentation for Digital Futures.** We develop computational instruments and operational tooling connecting scientific methods, specialized computation and human expertise.

This instrument owns host-side measurement-chain records. [Notations Systems Terminal](https://github.com/giasonpooni/Notations-Systems-Terminal) coordinates supported workflows without absorbing its measurement semantics. NET / `net` / `ciw` and RCI record identities remain intact. Cartesian Graphics develops interactive worlds, simulation technology and digital IP with separate creative state and approval. Public-interest tooling and private creative work do not themselves change legal status, ownership or licences. [Organization profile](https://github.com/giasonpooni/Notations-Systems-Terminal/blob/b41b84922d4963a9206202029afd1e78b9451f9c/PUBLIC_POSITIONING.md).

| Identity | Scope |
| --- | --- |
| User-facing capability | **Sensor Adapter** |
| Proposed NET operation family | `measure.sensor` |
| Current repository | `Notations-Metrology-Adapter` |
| Existing provider | Retrofitted Computational Instrumentation / RCI |
| Current implementation | Python host-side records and simulated acquisition; no deployable acquisition firmware |

`measure.sensor` is a discovery target, not a newly installed command or proof of arbitrary hardware support. Calibration (`measure.calibrate`) remains a separate operation family. Source observations, specifications, execution attempts and verification records keep their identities; a repository rename does not rewrite historical records.

[Stack role](docs/STACK_ROLE.md) · [Diagram atlas](https://github.com/giasonpooni/Notations-Systems-Terminal/blob/main/docs/DIAGRAMS.md)

## Implemented scope

The included example uses a simulated displacement bench. Its assembly declares a LILYGO T-Display-S3 board profile, simulated bridge counts, an installation binding and the prototype conversion `y = 0.01 * (raw - 0)` mm. This is host-side software; no deployable acquisition firmware is included and electrical compatibility is not inferred from the board declaration.

Raw observations and indicated values remain distinct. Acquisition, timing, calibration and inference have separate status fields. A disconnected channel produces unavailable values; a repeated delivery keeps the same observation identity. The example's inference status is `not_run`.

## Host-side measurement workflow

```mermaid
flowchart TD
    Assembly["Assembly and calibration declaration"] --> Acquire["Acquire simulated sample"]
    Raw["Raw sample or unavailable input"] --> Acquire
    Acquire --> Observation["Observation record"]
    Observation --> Values["Raw and indicated values kept distinct"]
    Observation --> Quality["Four quality dimensions"]
    Observation --> Delivery["Outbox and delivery attempt"]
    Delivery --> Receiver["Receiver keyed by observation ID"]
    Receiver --> Log["Replayable JSONL log"]
    Observation --> Digest["Observation commitment"]
```

Solid arrows describe the host example. Missing acquisition remains unavailable; retries preserve observation identity while recording separate delivery attempts. The commitment excludes delivery metadata. Calibration and uncertainty remain declarations, not certified measurements.

## Run

Use Python 3.12 or newer and uv:

```bash
git clone https://github.com/giasonpooni/Notations-Metrology-Adapter.git
cd Notations-Metrology-Adapter
uv run --python 3.12 --dev python -m pytest
uv run --python 3.12 python examples/displacement_bench.py
```

Alternatively, in an activated Python 3.12-or-newer environment:

```bash
python -m pip install -e . pytest
python -m pytest
python examples/displacement_bench.py
```

The example writes `results/displacement_bench.jsonl` and `results/displacement_commitments.jsonl`. All observations are simulated. [Reference digests](validation/rci-displacement-digests-v1.json) exercise record encoding, not field measurement. The separate [displacement-budget example](examples/displacement_budget.py) exercises explicit uncertainty-budget components.

## Record commitment interoperability

An `rci-evidence-commitment-v1` JSON record carries an observation digest. From a separately installed CSE checkout, its harness can bind that commitment:

```bash
python -m gat.demo.experiment_harness \
  --disposition validation/beam-b1-disposition-v1.json \
  --commit path/to/rci-evidence-commitment.json \
  -o out/harness-bundle.json
```

The `gat` command and disposition fixture belong to that separate repository. Binding a digest does not establish that the observation measures a beam, material property, pressure or another consumer-specific quantity.

## Research profile

**Question:** what must a measurement record preserve as it passes through acquisition, conversion, delivery and reuse? The simulated bench provides a bounded specimen for missing data, repeated delivery, quality dimensions and source identity.

Test record fidelity and failure behavior before claiming hardware capability. Compare uncertainty assumptions and lineage under explicitly defined handoffs; measure serialization, replay and human review cost separately. A hash authenticates neither the instrument nor its calibration. Broader composition theory and physical validation remain separate work.

[Shared research protocol](https://github.com/giasonpooni/Notations-Systems-Terminal/blob/b41b84922d4963a9206202029afd1e78b9451f9c/RESEARCH_PROGRAMME.md). Additional Python/Julia/Rust/C++ or CUDA providers require their own implemented contracts and qualification; this profile installs none.

## Contracts and limits

- [Measurement records and validation invariants](docs/KERNEL.md)
- [Implemented data flow](docs/MAP.md)
- [Invariant-corpus record](docs/invariant-corpus-cite-v1.md)
- [Validation status](validation/STATUS.md)

The conversion and uncertainty are prototype assumptions. Neither a matching digest nor a successful computation establishes calibration traceability, electrical compatibility, a certified device or physical truth. JSPT is not imported. No hardware acquisition, observer or proof runtime is supplied.

Former names include `Sensing-Metrology-Adapter` and `Retrofitted-Computational-Instrumentation`. Existing source notices, licence terms, code, tests, workflows and publication state are unchanged. This documentation claims no new test run, hardware qualification or deployment.
