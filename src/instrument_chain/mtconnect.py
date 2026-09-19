"""MTConnect as a read-only declaration and commitment source.

MTConnect is a shop-floor *vocabulary* and an HTTP protocol. It is not a control
bus and not a BIM schema, which is why it lives here and not in a CSE adapter.

    adapter (machine dialect, often :7878)
        -> agent (buffer + normalize, often :5000)
            -> client (this module)

All client traffic is HTTP GET. The agent takes no setpoints, so MTConnect can
feed an observation and can never be a Set. This module issues GET and nothing
else; ``test_mtconnect.py`` asserts that no write verb appears in it.

What this module does
---------------------

``probe(url)``    reads ``/probe`` and returns a declaration: the device uuid and
                  the DataItem inventory, with each item's id, category, type,
                  subType and declared units. That inventory is the ``I`` for one
                  machine. Units are read, never invented -- a DataItem in
                  MILLIMETER or PERCENT stays in the unit the device declared.

``current(...)``  reads ``/current`` (optionally narrowed by an XPath ``path=``)
                  and returns a record plus a SHA-256 over the canonical payload.
                  That hash is the commitment.

What it refuses
---------------

* A ``dataItemId`` absent from the declaration. An agent may report items a probe
  did not list, and admitting one would mean accepting a quantity whose units and
  category are unknown.
* ``UNAVAILABLE`` becoming a number. It maps to ``AcquisitionStatus.UNAVAILABLE``
  with ``value=None``: in CSE's terms a request for evidence, never a guessed zero
  and never the previous value repeated.
* A silent sequence gap. The agent buffer is finite; if a requested ``from`` has
  fallen behind ``firstSequence`` the series has a hole, and the record says
  ``gap: true`` rather than interpolating.
* A silent agent restart. ``instanceId`` identifies one agent life. If it changes,
  the sequence clock restarted and the new stream is not a continuation of the
  old one.

What it does not claim
----------------------

* **No traceability.** MTConnect carries no GUM uncertainty components. A
  0.001 mm position is encoder resolution only if the DataItem says so, and most
  do not. Every record here is ``traceability: none_claimed``; a budget may be
  cited separately by digest.
* **No survey timebase.** The timestamp is the agent's clock. It is not a total
  station epoch, and the two may not be mixed without a declared offset, so the
  record carries ``correlated_to_survey_epoch: false``.
* **No plant-to-building inference.** ``Execution=ACTIVE`` is machine state. It is
  not a space disposition and must never be written into one.
* **No geometry authority.** An asset (tool, fixture, pallet) is an identity
  object. A tool asset does not make a beam COMPLETE.

Standard: MTConnect 2.x (Part 1.0 Fundamentals 2.5.0, 5 Jan 2026); 1.x text and
XSD remain valid against 2.x agents. The normative model is SysML
(MTConnectSysMLModel.xml). Adjacent specs -- the OPC UA companion (OPC 30070-1),
B2MML, and the AOUSD-template USD mapping -- are cited, not swallowed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Mapping
import urllib.request
import xml.etree.ElementTree as ElementTree

from .digest import canonical_digest

DECLARATION_SCHEMA = "rci-mtconnect-declaration-v1"
RECORD_SCHEMA = "rci-mtconnect-current-v1"
TIMEBASE_SCHEMA = "rci-timebase-v1"
CLAIM_SCOPE = "record-integrity-only"

#: The three DataItem axes. A category decides how a value may be read at all.
CATEGORIES = frozenset({"SAMPLE", "EVENT", "CONDITION"})

#: CONDITION is latched health, worst case wins. Ordered least to most severe.
CONDITION_SEVERITY = ("UNAVAILABLE", "NORMAL", "WARNING", "FAULT")

#: The text an agent sends when it has no value. It is not a number.
UNAVAILABLE = "UNAVAILABLE"

_DEFAULT_TIMEOUT = 10.0


class MTConnectError(ValueError):
    """A response cannot be admitted as declared. Nothing is recorded."""


def _local(tag: str) -> str:
    """Element local-name, dropping any ``{namespace}``."""
    return tag.rsplit("}", 1)[-1]


def _require(mapping: Mapping[str, str], key: str, label: str) -> str:
    value = mapping.get(key)
    if not value:
        raise MTConnectError(f"{label} is missing required attribute {key!r}")
    return value


@dataclass(frozen=True)
class DataItem:
    """One declared quantity on one device, as the probe describes it."""

    data_item_id: str
    category: str
    type: str
    component_path: str
    name: str | None = None
    sub_type: str | None = None
    units: str | None = None
    native_units: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "data_item_id": self.data_item_id,
            "category": self.category,
            "type": self.type,
            "component_path": self.component_path,
            "name": self.name,
            "sub_type": self.sub_type,
            "units": self.units,
            "native_units": self.native_units,
        }


@dataclass(frozen=True)
class Header:
    """Agent header. ``instance_id`` identifies one agent life."""

    instance_id: str
    creation_time: str
    sender: str | None = None
    version: str | None = None
    buffer_size: int | None = None
    next_sequence: int | None = None
    first_sequence: int | None = None
    last_sequence: int | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "instance_id": self.instance_id,
            "creation_time": self.creation_time,
            "sender": self.sender,
            "version": self.version,
            "buffer_size": self.buffer_size,
            "next_sequence": self.next_sequence,
            "first_sequence": self.first_sequence,
            "last_sequence": self.last_sequence,
        }


@dataclass(frozen=True)
class Declaration:
    """The DataItem inventory for one device: this machine's declared ``I``."""

    device_uuid: str
    device_name: str | None
    header: Header
    items: Mapping[str, DataItem]
    source_url: str | None = None

    def item(self, data_item_id: str) -> DataItem:
        try:
            return self.items[data_item_id]
        except KeyError:
            raise MTConnectError(
                f"dataItemId {data_item_id!r} is not in the probe declaration for "
                f"device {self.device_uuid}; a value whose category and units were "
                "never declared cannot be admitted"
            ) from None

    def as_dict(self) -> dict[str, object]:
        return {
            "schema": DECLARATION_SCHEMA,
            "claim_scope": CLAIM_SCOPE,
            "device_uuid": self.device_uuid,
            "device_name": self.device_name,
            "header": self.header.as_dict(),
            "source_url": self.source_url,
            "items": [self.items[key].as_dict() for key in sorted(self.items)],
            "not_claimed": [
                "an inventory is not a calibration certificate",
                "declared units are the device's, not converted to SI here",
                "a probe says what exists, not that any value is available",
            ],
        }


@dataclass(frozen=True)
class Observation:
    """One reported value, bound to its declared DataItem.

    ``value`` is ``None`` exactly when the agent said UNAVAILABLE. ``units`` comes
    from the declaration, never from the stream.
    """

    data_item_id: str
    category: str
    type: str
    sequence: int
    timestamp: str
    value: str | None
    units: str | None = None
    sub_type: str | None = None
    condition_state: str | None = None

    @property
    def available(self) -> bool:
        return self.value is not None or self.condition_state not in (
            None,
            UNAVAILABLE,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "data_item_id": self.data_item_id,
            "category": self.category,
            "type": self.type,
            "sequence": self.sequence,
            "timestamp": self.timestamp,
            "value": self.value,
            "units": self.units,
            "sub_type": self.sub_type,
            "condition_state": self.condition_state,
            "acquisition": "received" if self.available else "unavailable",
        }


def parse_probe(xml_text: str, *, source_url: str | None = None) -> Declaration:
    """Read an ``MTConnectDevices`` document into a declaration.

    One device per declaration: a probe naming several devices is ambiguous about
    which machine an observation belongs to, and guessing is how a value ends up
    attributed to the wrong spindle.
    """
    root = _parsed(xml_text, "MTConnectDevices")
    header = _header(root)
    devices = [
        node
        for node in root.iter()
        if _local(node.tag) == "Device" or _local(node.tag) == "Agent"
    ]
    devices = [node for node in devices if _local(node.tag) == "Device"]
    if not devices:
        raise MTConnectError("probe response declares no Device")
    if len(devices) > 1:
        names = ", ".join(node.get("uuid", "?") for node in devices)
        raise MTConnectError(
            f"probe response declares {len(devices)} devices ({names}); request one "
            "device with a path= filter so an observation cannot be attributed to "
            "the wrong machine"
        )
    device = devices[0]
    uuid = _require(device.attrib, "uuid", "Device")

    items: dict[str, DataItem] = {}
    for item, path in _walk_data_items(device, ()):
        category = _require(item.attrib, "category", "DataItem")
        if category not in CATEGORIES:
            raise MTConnectError(
                f"DataItem category {category!r} is not one of {sorted(CATEGORIES)}"
            )
        data_item_id = _require(item.attrib, "id", "DataItem")
        if data_item_id in items:
            raise MTConnectError(f"duplicate dataItemId {data_item_id!r} in probe")
        items[data_item_id] = DataItem(
            data_item_id=data_item_id,
            category=category,
            type=_require(item.attrib, "type", "DataItem"),
            component_path="/".join(path) or uuid,
            name=item.get("name"),
            sub_type=item.get("subType"),
            units=item.get("units"),
            native_units=item.get("nativeUnits"),
        )
    if not items:
        raise MTConnectError("probe response declares no DataItem")
    return Declaration(
        device_uuid=uuid,
        device_name=device.get("name"),
        header=header,
        items=items,
        source_url=source_url,
    )


def _walk_data_items(node, path: tuple[str, ...]):
    """Yield (DataItem element, component path) depth-first."""
    for child in node:
        tag = _local(child.tag)
        if tag == "DataItems":
            for item in child:
                if _local(item.tag) == "DataItem":
                    yield item, path
        elif tag == "Components":
            for component in child:
                label = _local(component.tag)
                name = component.get("name") or component.get("id") or label
                yield from _walk_data_items(component, path + (f"{label}[{name}]",))


def parse_current(
    xml_text: str,
    declaration: Declaration,
    *,
    requested_from: int | None = None,
) -> dict[str, object]:
    """Read an ``MTConnectStreams`` document against a declaration.

    Every reported ``dataItemId`` must appear in the declaration. UNAVAILABLE stays
    unavailable. The record carries the timebase from the header rather than a
    clock read here.
    """
    root = _parsed(xml_text, "MTConnectStreams")
    header = _header(root)

    streams = [node for node in root.iter() if _local(node.tag) == "DeviceStream"]
    for stream in streams:
        uuid = stream.get("uuid")
        if uuid and uuid != declaration.device_uuid:
            raise MTConnectError(
                f"stream reports device {uuid!r} but the declaration is for "
                f"{declaration.device_uuid!r}; a value does not transfer between "
                "devices"
            )

    observations: list[Observation] = []
    for stream in streams:
        for container in stream.iter():
            kind = _local(container.tag)
            if kind not in {"Samples", "Events", "Condition"}:
                continue
            for element in container:
                observations.append(
                    _observation(element, declaration, condition=kind == "Condition")
                )

    observations.sort(key=lambda obs: (obs.data_item_id, obs.sequence))
    payload = {
        "schema": RECORD_SCHEMA,
        "claim_scope": CLAIM_SCOPE,
        "device_uuid": declaration.device_uuid,
        "observations": [obs.as_dict() for obs in observations],
        "timebase": timebase(header, requested_from=requested_from),
        "traceability": "none_claimed",
        "calibration": "none",
        "not_claimed": [
            "no GUM uncertainty component is carried by MTConnect",
            "the agent clock is not a survey epoch",
            "machine state is not a space disposition",
            "an asset is identity, not geometry authority",
        ],
    }
    return {
        **payload,
        "commitment": {
            "schema": "rci-evidence-commitment-v1",
            "claim_scope": CLAIM_SCOPE,
            "digest": canonical_digest(payload),
        },
    }


def _observation(element, declaration: Declaration, *, condition: bool) -> Observation:
    attrib = element.attrib
    data_item_id = _require(attrib, "dataItemId", _local(element.tag))
    declared = declaration.item(data_item_id)
    sequence = attrib.get("sequence")
    if sequence is None:
        raise MTConnectError(
            f"{data_item_id}: observation carries no sequence; it cannot be ordered "
            "against the agent buffer"
        )
    timestamp = _require(attrib, "timestamp", _local(element.tag))

    if condition:
        state = _local(element.tag).upper()
        if state not in CONDITION_SEVERITY:
            raise MTConnectError(
                f"{data_item_id}: condition state {state!r} is not one of "
                f"{list(CONDITION_SEVERITY)}"
            )
        return Observation(
            data_item_id=data_item_id,
            category=declared.category,
            type=declared.type,
            sequence=int(sequence),
            timestamp=timestamp,
            value=None,
            units=declared.units,
            sub_type=declared.sub_type,
            condition_state=state,
        )

    text = (element.text or "").strip()
    # The one mapping that matters most: an agent with no value did not send a
    # zero and did not send the previous value again.
    value = None if text == UNAVAILABLE or text == "" else text
    return Observation(
        data_item_id=data_item_id,
        category=declared.category,
        type=declared.type,
        sequence=int(sequence),
        timestamp=timestamp,
        value=value,
        units=declared.units,
        sub_type=declared.sub_type,
    )


def timebase(header: Header, *, requested_from: int | None = None) -> dict[str, object]:
    """Timebase pulled from the agent header, not invented here.

    ``gap`` is true when a requested ``from`` has already fallen off the front of
    a finite buffer. A gap is recorded, never interpolated.
    """
    gap = False
    if requested_from is not None and header.first_sequence is not None:
        gap = requested_from < header.first_sequence
    return {
        "schema": TIMEBASE_SCHEMA,
        "agent_instance_id": header.instance_id,
        "creation_time": header.creation_time,
        "next_sequence": header.next_sequence,
        "first_sequence": header.first_sequence,
        "last_sequence": header.last_sequence,
        "requested_from": requested_from,
        "gap": gap,
        "clock": "agent",
        "correlated_to_survey_epoch": False,
    }


def continues(previous: Header, current_header: Header) -> bool:
    """Whether two headers are the same agent life.

    A changed ``instanceId`` means the sequence clock restarted. Sequence numbers
    from before and after are not comparable and must not be concatenated.
    """
    return previous.instance_id == current_header.instance_id


def _parsed(xml_text: str, expected_root: str):
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError as exc:
        raise MTConnectError(f"response is not well-formed XML: {exc}") from exc
    actual = _local(root.tag)
    if actual == "MTConnectError":
        detail = " ".join(
            (node.text or "").strip() for node in root.iter() if _local(node.tag) == "Error"
        )
        raise MTConnectError(f"agent returned MTConnectError: {detail.strip() or 'no detail'}")
    if actual != expected_root:
        raise MTConnectError(f"expected {expected_root} document, got {actual}")
    return root


def _header(root) -> Header:
    for node in root:
        if _local(node.tag) != "Header":
            continue
        return Header(
            instance_id=_require(node.attrib, "instanceId", "Header"),
            creation_time=_require(node.attrib, "creationTime", "Header"),
            sender=node.get("sender"),
            version=node.get("version"),
            buffer_size=_int_or_none(node.get("bufferSize")),
            next_sequence=_int_or_none(node.get("nextSequence")),
            first_sequence=_int_or_none(node.get("firstSequence")),
            last_sequence=_int_or_none(node.get("lastSequence")),
        )
    raise MTConnectError("response carries no Header; the agent life is unknown")


def _int_or_none(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        raise MTConnectError(f"header integer field is not an integer: {value!r}") from None


# -- transport: GET only ----------------------------------------------------


def fetch(url: str, *, timeout: float = _DEFAULT_TIMEOUT) -> str:
    """One HTTP GET. The only network call in this module.

    MTConnect clients read; the agent accepts no setpoints. Keeping every request
    a GET here is what makes "this cannot command a machine" checkable rather
    than asserted.
    """
    if not url.startswith(("http://", "https://")):
        raise MTConnectError(f"refusing a non-HTTP url: {url!r}")
    request = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="strict")


def probe_url(base: str) -> str:
    return f"{base.rstrip('/')}/probe"


def current_url(base: str, *, path: str | None = None) -> str:
    url = f"{base.rstrip('/')}/current"
    if path:
        # XPath narrowing is how a client refuses to ingest a whole machine.
        from urllib.parse import quote

        url = f"{url}?path={quote(path, safe='')}"
    return url


def probe(base: str, *, timeout: float = _DEFAULT_TIMEOUT) -> Declaration:
    """GET /probe and return the declaration."""
    url = probe_url(base)
    return parse_probe(fetch(url, timeout=timeout), source_url=url)


def write_declaration(
    declaration: Declaration,
    path: str | Path,
    *,
    provenance: str,
) -> Path:
    """Write a declaration to ``declarations/`` as the machine's inventory.

    ``provenance`` is required and is written into the file, because a declaration
    read from a vendor demo agent, a local Docker agent and a plant endpoint are
    three different things and the file is worthless if it does not say which. A
    demo endpoint is not a calibration certificate, and neither is this file.
    """
    if not provenance.strip():
        raise MTConnectError(
            "a declaration must record where it came from; a demo agent and a "
            "plant endpoint are not interchangeable"
        )
    document = declaration.as_dict()
    document["provenance"] = provenance
    target = Path(path)
    target.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return target


def current(
    base: str,
    declaration: Declaration,
    *,
    path: str | None = None,
    timeout: float = _DEFAULT_TIMEOUT,
) -> dict[str, object]:
    """GET /current (optionally path-narrowed) and return record + commitment."""
    xml_text = fetch(current_url(base, path=path), timeout=timeout)
    return parse_current(xml_text, declaration)
