"""A cite hands one number across a repository boundary, checkably.

RCI owns the GUM budget. A consumer needs u_c and must not reimplement the rest,
so a cite carries the budget's digest alongside its u_c -- the digest is what lets
the consumer catch a cite that contradicts its own budget.
"""

import copy
import json
import math
from pathlib import Path

import pytest

from instrument_chain.budget_cite import (
    BUDGET_SCHEMA,
    CITE_SCHEMA,
    DIGEST_FIELDS,
    BudgetCiteError,
    attach_cite,
    budget_digest,
    cite,
    cite_record,
)
from instrument_chain.uncertainty_budget import Budget, Dist, TypeA, TypeB


@pytest.fixture
def budget():
    return Budget(
        measurand="Width",
        unit="m",
        components=[
            TypeA(source="repeat-readings", s=0.0042, n=10, statistic="mean", unit="m"),
            TypeB(
                source="tape-resolution",
                dist=Dist.RECTANGULAR,
                half_width=0.0005,
                unit="m",
            ),
        ],
    )


def test_a_cite_reports_the_budgets_own_u_c(budget):
    cited = cite(budget)
    assert cited.u_c == budget.u_c()
    assert cited.measurand == "Width"
    assert cited.unit == "m"
    assert cited.component_count == 2


def test_the_cite_does_not_upgrade_traceability(budget):
    # The whole reason a consumer can admit u_c without auditing a chain.
    assert budget.traceability == "none_claimed"
    assert cite(budget).traceability == "none_claimed"
    assert "a cite does not upgrade traceability" in cite(budget).as_dict()["not_claimed"]


def test_the_digest_covers_what_defines_a_budget_not_how_it_is_reported(budget):
    """Reported at 95% and at 99%, it is the same budget.

    k, U, p, dof_eff and contributions are reporting choices. If they were in the
    digest, a consumer would see two identities for one budget and have to guess
    which cite to trust.
    """
    at_95 = budget.to_record(p=0.95)
    at_99 = budget.to_record(p=0.99)
    assert at_95["k"] != at_99["k"]
    assert budget_digest(at_95) == budget_digest(at_99)
    for field in ("k", "U", "p", "dof_eff", "contributions"):
        assert field not in DIGEST_FIELDS


def test_the_digest_moves_when_a_component_moves(budget):
    before = budget_digest(budget.to_record())
    wider = Budget(
        measurand=budget.measurand,
        unit=budget.unit,
        components=[
            TypeA(source="repeat-readings", s=0.0043, n=10, statistic="mean", unit="m"),
            budget.components[1],
        ],
    )
    assert budget_digest(wider.to_record()) != before


def test_a_wrong_schema_is_refused(budget):
    record = budget.to_record()
    record["schema"] = "uncertainty-budget-v2"
    with pytest.raises(BudgetCiteError, match="expected uncertainty-budget-v1"):
        budget_digest(record)


@pytest.mark.parametrize(
    "mutate, match",
    [
        (lambda r: r.update(measurand=""), "measurand"),
        (lambda r: r.pop("unit"), "declared unit"),
        (lambda r: r.update(u_c=0.0), "positive and finite"),
        (lambda r: r.update(u_c=float("inf")), "positive and finite"),
        (lambda r: r.update(u_c="0.001"), "must be a number"),
        (lambda r: r.update(components=[]), "reports nothing"),
        (lambda r: r.pop("traceability"), "must state traceability"),
    ],
)
def test_an_uncitable_budget_is_refused(budget, mutate, match):
    record = copy.deepcopy(budget.to_record())
    mutate(record)
    with pytest.raises(BudgetCiteError, match=match):
        cite_record(record)


def test_silence_about_traceability_is_not_a_declaration(budget):
    # none_claimed is a statement. A missing field is not.
    record = copy.deepcopy(budget.to_record())
    del record["traceability"]
    with pytest.raises(BudgetCiteError, match="silence is not a declaration"):
        cite_record(record)


def test_attach_adds_a_cite_without_touching_the_record(budget):
    observation = {
        "schema": "rci-measurement-v1",
        "observation_id": "p204-width-1",
        "indicated": 1.002,
    }
    attached = attach_cite(observation, budget)
    assert attached["observation_id"] == "p204-width-1"
    assert attached["indicated"] == 1.002
    assert attached["budget_cite"]["schema"] == CITE_SCHEMA
    assert attached["budget_cite"]["budget_schema"] == BUDGET_SCHEMA
    # the original is untouched
    assert "budget_cite" not in observation


def test_two_budgets_for_one_record_is_refused(budget):
    attached = attach_cite({"schema": "rci-measurement-v1"}, budget)
    with pytest.raises(BudgetCiteError, match="already carries a budget_cite"):
        attach_cite(attached, budget)


class TestMTConnectIntegration:
    """The chain RCI actually owns: agent -> record -> cite."""

    @staticmethod
    def _record():
        from instrument_chain.mtconnect import parse_current, parse_probe

        fixtures = Path(__file__).resolve().parent / "fixtures" / "mtconnect"
        declaration = parse_probe((fixtures / "probe.xml").read_text(encoding="utf-8"))
        return parse_current(
            (fixtures / "current.xml").read_text(encoding="utf-8"), declaration
        )

    def test_a_cite_attaches_to_an_mtconnect_record(self):
        record = self._record()
        budget = Budget(
            measurand="Position",
            unit="MILLIMETER",
            components=[
                TypeA(
                    source="repeat-probing",
                    s=0.004,
                    n=8,
                    statistic="mean",
                    unit="MILLIMETER",
                )
            ],
        )
        attached = attach_cite(record, budget)
        assert attached["budget_cite"]["unit"] == "MILLIMETER"
        assert len(attached["observations"]) == len(record["observations"])

    def test_the_records_commitment_does_not_cover_the_cite(self):
        """Said out loud, because one hash next to another invites the assumption.

        The commitment digests the MTConnect observations and was computed before
        the cite existed. The cite has its own budget_digest; that is what makes
        it checkable.
        """
        record = self._record()
        before = record["commitment"]["digest"]
        budget = Budget(
            measurand="Position",
            unit="MILLIMETER",
            components=[
                TypeB(
                    source="encoder-resolution",
                    dist=Dist.RECTANGULAR,
                    half_width=0.001,
                    unit="MILLIMETER",
                )
            ],
        )
        attached = attach_cite(record, budget)
        assert attached["commitment"]["digest"] == before
        assert attached["budget_cite"]["covered_by_record_commitment"] is False

    def test_mtconnect_traceability_survives_the_cite(self):
        # MTConnect carries no GUM components, so the record says none_claimed and
        # attaching a budget must not change that.
        record = self._record()
        assert record["traceability"] == "none_claimed"
        budget = Budget(
            measurand="Position",
            unit="MILLIMETER",
            components=[
                TypeB(
                    source="encoder-resolution",
                    dist=Dist.RECTANGULAR,
                    half_width=0.001,
                    unit="MILLIMETER",
                )
            ],
        )
        attached = attach_cite(record, budget)
        assert attached["traceability"] == "none_claimed"
        assert attached["budget_cite"]["traceability"] == "none_claimed"


def test_the_cite_is_json_serialisable(budget):
    # It crosses a repository boundary as text and nothing else.
    document = cite(budget).as_dict()
    assert json.loads(json.dumps(document)) == document
