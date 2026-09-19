# MTConnect probe and current v1

Status: read-only client, verified against hand-written fixtures only. **No real
agent has been contacted.** See *What has not been verified* before trusting the
parser against a plant endpoint.

## Why this is in RCI and not in CSE

MTConnect is a shop-floor vocabulary and an HTTP protocol. It is not a control bus
and not a BIM schema. Three layers:

```
adapter (machine dialect, often :7878)
    -> agent (buffer + normalize, often :5000)
        -> client (this module)
```

All client traffic is HTTP GET and the agent accepts no setpoints, which is why
MTConnect can feed an Observe and can never be a Set. The parser stays here: no
part of it belongs inside `World.compile`, and CSE sees a commitment only after a
bind file names the quantity.

## What the client does

| call | returns |
|---|---|
| `probe(base)` | a `Declaration` — device uuid plus the DataItem inventory |
| `write_declaration(decl, path, provenance=…)` | that inventory as `declarations/*.json` |
| `current(base, decl, path=…)` | a record plus a SHA-256 commitment |
| `parse_probe` / `parse_current` | the same, from XML text, with no socket |

The parse functions take text, so every refusal below is testable without a
network. That split is deliberate: a parser coupled to a socket can only be tested
where the machine is.

DataItems sit on three axes and the category decides how a value may be read:
`SAMPLE` numeric series, `EVENT` discrete state, `CONDITION` latched health where
the worst case wins (`UNAVAILABLE`, `NORMAL`, `WARNING`, `FAULT`).

XPath narrowing is how a client refuses to ingest a whole machine:

```
GET /current?path=//Axes/Components/Rotary/DataItems/DataItem[@type="ROTARY_VELOCITY"]
```

`current_url(base, path=…)` percent-encodes it.

## What it refuses

- **An undeclared `dataItemId`.** An agent may report an item the probe never
  listed; admitting it means accepting a quantity whose category and units are
  unknown. Raises, naming the id and the device.
- **`UNAVAILABLE` becoming a number.** It maps to `value=None` and
  `acquisition: unavailable` — in CSE's terms a request for evidence, never a
  guessed zero and never the previous value repeated. A genuine `0` stays `0`;
  conflating the two in *either* direction is the bug.
- **A silent sequence gap.** The agent buffer is finite. If a requested `from` has
  fallen behind `firstSequence`, `timebase.gap` is true. A gap is recorded, never
  interpolated.
- **A silent agent restart.** `instanceId` is one agent life. `continues(a, b)` is
  false when it changes, because sequence numbers across a restart are not
  comparable and must not be concatenated.
- **A multi-device probe.** Which spindle a value belongs to is not worth guessing;
  narrow with `path=` and declare one device.
- **A stream for another device**, an observation with no `sequence`, a response
  with no `Header`, an unknown condition state, a non-HTTP url, and an
  `MTConnectError` document — which is reported as the agent's error, with its
  text, rather than as a parse failure.

## Timebase

`rci-timebase-v1`, pulled from the header rather than from a clock read here:

```
agent_instance_id, creation_time, next_sequence, first_sequence,
last_sequence, requested_from, gap, clock: "agent",
correlated_to_survey_epoch: false
```

The last field is the one that matters. The timestamp is the agent's clock. It is
not a total-station epoch, and the two may not be mixed without a declared offset,
so the record refuses the correlation rather than implying it.

## What is not claimed

- **No traceability.** MTConnect carries no GUM uncertainty components. A 0.001 mm
  position is encoder resolution only if the DataItem says so, and most will not.
  Every record is `traceability: none_claimed` and `calibration: none`. A budget
  may be cited separately, by digest, and citing one does not make the chain
  traceable.
- **No plant-to-building inference.** `Execution=ACTIVE` is machine state, not a
  space disposition.
- **No geometry authority.** An asset — tool, fixture, pallet — is an identity
  object. A tool asset does not make a beam `COMPLETE`.
- **No control.** `test_the_module_issues_get_and_nothing_else` reads this module's
  own source and fails if `POST`, `PUT`, `PATCH`, `DELETE` or a request body ever
  appears. The read-only claim is a check, not a sentence.

## What has not been verified

This is the honest limit, and it is larger than the passing test count suggests.

- **No real agent was contacted.** From this container, `mtconnect.mazakcorp.com:5609`
  and `demo.metalogi.io:5000` time out, `agent.mtconnect.org` fails certificate
  verification through the egress proxy, and the Docker CLI is present with no
  daemon, so a local `mtconnect/agent` could not be started either.
- **The fixtures are hand-written**, to the MTConnect 2.x document shape described
  in Part 1.0 Fundamentals. They were not captured from a `cppagent` and were not
  validated against the published XSD. So this parser is known to accept documents
  of the shape I believe agents emit, which is weaker than conformance.
- **What would close it**, in order of strength: capture `/probe` and `/current`
  from a running `mtconnect/agent` into `tests/fixtures/mtconnect/` and keep them
  as regression fixtures; validate both against the 2.x XSD; then point
  `probe()` at a plant endpoint and write the declaration with its real
  provenance.

`declarations/mtconnect-vmc-3axis-v1.json` is the inventory from the synthetic
fixture and says so in its `provenance` field. A real device replaces that file; it
does not edit it.

## Adjacent specs: cite, do not swallow

The OPC UA companion (OPC 30070-1) carries the same device model as UA nodesets.
B2MML maps to MES/ISA-95. The USD mapping listed by the Institute is an
AOUSD-template mapping and a precursor to a companion spec — it is display of
machine pose and telemetry at most, never a BIM applied schema and never a restart
path. IO-Link IODD is a different contract (device self-description) and a possible
second declarations path later; it is not MTConnect.
