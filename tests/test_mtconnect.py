"""MTConnect is read-only, declared, and never guesses a number.

The three tests that matter, named before the module was written: the header's
instanceId and nextSequence parse; an undeclared dataItemId raises; UNAVAILABLE
does not become 0.0.
"""

from pathlib import Path

import pytest

from instrument_chain.mtconnect import (
    CONDITION_SEVERITY,
    Header,
    MTConnectError,
    continues,
    current_url,
    parse_current,
    parse_probe,
    probe_url,
    timebase,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "mtconnect"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture
def declaration():
    return parse_probe(_read("probe.xml"), source_url="http://agent.example:5000/probe")


@pytest.fixture
def record(declaration):
    return parse_current(_read("current.xml"), declaration)


# -- the probe is an inventory, and that is all it is ----------------------


def test_probe_yields_the_declared_data_item_inventory(declaration):
    assert declaration.device_uuid == "VMC-3AXIS-001"
    assert declaration.device_name == "VMC-3Axis"
    assert set(declaration.items) == {"avail", "Xact", "Sspeed", "Sload", "mode", "exec", "servo"}


def test_units_come_from_the_device_not_from_us(declaration):
    # A client that converts to SI here has invented a quantity the device never
    # declared. MILLIMETER stays MILLIMETER.
    assert declaration.item("Xact").units == "MILLIMETER"
    assert declaration.item("Xact").native_units == "MILLIMETER"
    assert declaration.item("Sload").units == "PERCENT"
    assert declaration.item("Sspeed").units == "REVOLUTION/MINUTE"
    # An EVENT has no units at all, and none are supplied.
    assert declaration.item("exec").units is None


def test_each_item_carries_its_category_and_component_path(declaration):
    assert declaration.item("Xact").category == "SAMPLE"
    assert declaration.item("exec").category == "EVENT"
    assert declaration.item("servo").category == "CONDITION"
    assert "Linear[X]" in declaration.item("Xact").component_path
    assert "Path[path]" in declaration.item("exec").component_path


def test_the_declaration_does_not_claim_to_be_a_certificate(declaration):
    document = declaration.as_dict()
    assert document["claim_scope"] == "record-integrity-only"
    assert "an inventory is not a calibration certificate" in document["not_claimed"]


def test_a_multi_device_probe_is_refused():
    # Which spindle a value belongs to is not a guess worth making.
    two = _read("probe.xml").replace(
        "</Device>\n  </Devices>",
        '</Device>\n    <Device id="d2" name="Lathe" uuid="LATHE-002">'
        '<DataItems><DataItem category="EVENT" id="a2" type="AVAILABILITY"/></DataItems>'
        "</Device>\n  </Devices>",
    )
    with pytest.raises(MTConnectError, match="declares 2 devices"):
        parse_probe(two)


# -- test 1: the header parses, because the agent life depends on it -------


def test_header_instance_id_and_sequences_parse(record):
    times = record["timebase"]
    assert times["agent_instance_id"] == "1767614400"
    assert times["next_sequence"] == 1024
    assert times["first_sequence"] == 512
    assert times["last_sequence"] == 1023
    assert times["creation_time"] == "2026-01-05T12:00:03Z"


def test_a_changed_instance_id_is_not_a_continuation():
    # instanceId identifies one agent life. If it changes the sequence clock
    # restarted, and numbers from either side are not comparable.
    first = Header(instance_id="1767614400", creation_time="2026-01-05T12:00:03Z")
    same = Header(instance_id="1767614400", creation_time="2026-01-05T12:09:00Z")
    restarted = Header(instance_id="1767700800", creation_time="2026-01-06T09:00:00Z")
    assert continues(first, same)
    assert not continues(first, restarted)


def test_a_response_without_a_header_is_refused(declaration):
    headerless = _read("current.xml").replace("<Header", "<Ignored").replace("/>", "/>", 1)
    with pytest.raises(MTConnectError, match="no Header"):
        parse_current(headerless, declaration)


def test_falling_behind_the_buffer_is_a_gap_not_a_smooth_series():
    # The agent buffer is finite. Requesting from 100 when the buffer starts at
    # 512 means 412 observations are simply gone.
    header = Header(
        instance_id="1767614400",
        creation_time="2026-01-05T12:00:03Z",
        first_sequence=512,
        last_sequence=1023,
        next_sequence=1024,
    )
    assert timebase(header, requested_from=100)["gap"] is True
    assert timebase(header, requested_from=600)["gap"] is False
    assert timebase(header, requested_from=None)["gap"] is False


def test_the_clock_is_the_agents_and_says_so(record):
    times = record["timebase"]
    assert times["clock"] == "agent"
    # A total-station epoch and creationTime may not be mixed without a declared
    # offset, so the record refuses the correlation rather than implying it.
    assert times["correlated_to_survey_epoch"] is False


# -- test 2: an undeclared dataItemId raises ------------------------------


def test_an_undeclared_data_item_id_is_refused(declaration):
    # The agent reports a spindle temperature the probe never listed. Its units
    # and category are unknown, so it cannot be admitted.
    with pytest.raises(MTConnectError, match="Stemp.*not in the probe declaration"):
        parse_current(_read("current_undeclared.xml"), declaration)


def test_a_stream_for_another_device_is_refused(declaration):
    other = _read("current.xml").replace('uuid="VMC-3AXIS-001"', 'uuid="LATHE-002"')
    with pytest.raises(MTConnectError, match="does not transfer between"):
        parse_current(other, declaration)


def test_an_observation_without_a_sequence_is_refused(declaration):
    unordered = _read("current.xml").replace(' sequence="1020"', "")
    with pytest.raises(MTConnectError, match="no sequence"):
        parse_current(unordered, declaration)


def test_an_agent_error_document_is_reported_as_one(declaration):
    with pytest.raises(MTConnectError, match="MTConnectError.*from"):
        parse_current(_read("error.xml"), declaration)


# -- test 3: UNAVAILABLE does not become 0.0 -----------------------------


def test_unavailable_does_not_become_zero(record):
    by_id = {obs["data_item_id"]: obs for obs in record["observations"]}
    load = by_id["Sload"]
    assert load["value"] is None
    assert load["acquisition"] == "unavailable"
    # The three ways this goes wrong, refused explicitly.
    assert load["value"] != 0.0
    assert load["value"] != "0"
    assert load["value"] != "UNAVAILABLE"


def test_a_real_zero_is_still_a_zero(record):
    # The counterpart: a spindle genuinely stopped reports 0, and that is a
    # value. Conflating it with "no reading" in either direction is the bug.
    by_id = {obs["data_item_id"]: obs for obs in record["observations"]}
    assert by_id["Sspeed"]["value"] == "0"
    assert by_id["Sspeed"]["acquisition"] == "received"


def test_values_are_carried_as_declared_text(record):
    by_id = {obs["data_item_id"]: obs for obs in record["observations"]}
    assert by_id["Xact"]["value"] == "123.4567"
    assert by_id["Xact"]["units"] == "MILLIMETER"
    assert by_id["exec"]["value"] == "ACTIVE"


def test_a_condition_is_latched_health_not_a_number(record):
    by_id = {obs["data_item_id"]: obs for obs in record["observations"]}
    servo = by_id["servo"]
    assert servo["condition_state"] == "NORMAL"
    assert servo["value"] is None
    assert servo["acquisition"] == "received"
    assert CONDITION_SEVERITY == ("UNAVAILABLE", "NORMAL", "WARNING", "FAULT")


def test_an_unknown_condition_state_is_refused(declaration):
    bogus = _read("current.xml").replace("<Normal ", "<Probably ")
    with pytest.raises(MTConnectError, match="condition state"):
        parse_current(bogus, declaration)


# -- the commitment, and what it does not claim ---------------------------


def test_the_record_carries_a_stable_commitment(declaration):
    first = parse_current(_read("current.xml"), declaration)
    second = parse_current(_read("current.xml"), declaration)
    digest = first["commitment"]["digest"]
    assert len(digest) == 64
    assert digest == second["commitment"]["digest"]
    assert first["commitment"]["claim_scope"] == "record-integrity-only"


def test_the_commitment_moves_when_a_value_moves(declaration):
    moved = _read("current.xml").replace("123.4567", "123.4568")
    before = parse_current(_read("current.xml"), declaration)["commitment"]["digest"]
    after = parse_current(moved, declaration)["commitment"]["digest"]
    assert before != after


def test_no_traceability_and_no_calibration_are_claimed(record):
    assert record["traceability"] == "none_claimed"
    assert record["calibration"] == "none"
    claims = record["not_claimed"]
    assert "no GUM uncertainty component is carried by MTConnect" in claims
    assert "the agent clock is not a survey epoch" in claims
    assert "machine state is not a space disposition" in claims
    assert "an asset is identity, not geometry authority" in claims


# -- read-only, checkably ------------------------------------------------


def test_the_module_issues_get_and_nothing_else():
    """The read-only claim, as a check rather than a sentence.

    MTConnect agents accept no setpoints, so a client that cannot express a write
    is the honest shape. If a POST or PUT ever appears here, this fails.
    """
    source = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "instrument_chain"
        / "mtconnect.py"
    ).read_text(encoding="utf-8")
    assert 'method="GET"' in source
    for verb in ('"POST"', '"PUT"', '"PATCH"', '"DELETE"', "urlopen(request, data"):
        assert verb not in source, f"{verb} appears in a read-only client"


def test_a_non_http_url_is_refused():
    from instrument_chain.mtconnect import fetch

    with pytest.raises(MTConnectError, match="non-HTTP"):
        fetch("file:///etc/passwd")


def test_path_narrowing_is_available_and_encoded():
    # XPath path= is how a client refuses to ingest a whole machine.
    assert probe_url("http://host:5000/") == "http://host:5000/probe"
    assert current_url("http://host:5000") == "http://host:5000/current"
    narrowed = current_url(
        "http://host:5000",
        path='//Axes/Components/Rotary/DataItems/DataItem[@type="ROTARY_VELOCITY"]',
    )
    assert narrowed.startswith("http://host:5000/current?path=")
    assert "%2F%2FAxes" in narrowed
    assert " " not in narrowed


def test_a_declaration_must_record_where_it_came_from(declaration, tmp_path):
    """A demo agent and a plant endpoint are not interchangeable.

    The file is worthless if it does not say which one it came from, so
    provenance is required rather than defaulted.
    """
    from instrument_chain.mtconnect import write_declaration

    with pytest.raises(MTConnectError, match="where it came from"):
        write_declaration(declaration, tmp_path / "d.json", provenance="   ")

    written = write_declaration(
        declaration, tmp_path / "d.json", provenance="local docker mtconnect/agent"
    )
    import json

    document = json.loads(written.read_text(encoding="utf-8"))
    assert document["provenance"] == "local docker mtconnect/agent"
    assert document["schema"] == "rci-mtconnect-declaration-v1"
    assert len(document["items"]) == 7


def test_the_shipped_declaration_says_it_is_synthetic():
    """The inventory in declarations/ came from a fixture, and says so."""
    import json

    shipped = (
        Path(__file__).resolve().parents[1]
        / "declarations"
        / "mtconnect-vmc-3axis-v1.json"
    )
    document = json.loads(shipped.read_text(encoding="utf-8"))
    assert document["device_uuid"] == "VMC-3AXIS-001"
    assert "not a plant endpoint" in document["provenance"]
    assert "an inventory is not a calibration certificate" in document["not_claimed"]
