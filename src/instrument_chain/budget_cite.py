"""Cite a budget by digest, so a consumer can admit u_c without re-deriving it.

RCI owns the budget: components, the GUM law of propagation, Welch-Satterthwaite,
coverage factors, a Monte Carlo cross-check. A consumer downstream -- CSE's
estimator, for instance -- needs one number from it and must not reimplement the
rest.

A cite is that handoff: the budget's digest, its measurand and unit, and the
combined standard uncertainty it produced. The digest is what makes the cite
checkable, because a cite that carries ``u_c`` can also contradict the budget it
names, and a consumer must be able to catch that rather than trust the number.

What a cite is not:

* Not traceability. ``traceability`` is copied from the budget, unchanged and
  usually ``none_claimed``. A cite never upgrades it, and a consumer that admits
  only ``none_claimed`` is being correct, not obtuse: repeating an unverified
  chain is how a claim about national standards ends up in a record nobody
  checked.
* Not evidence. A cite says how well a quantity is known, not that it was
  measured on site.
* Not a conversion. The unit is the budget's. Nothing here rescales.

The digest deliberately excludes ``k``, ``U``, ``p``, ``dof_eff`` and
``contributions``. Those are reporting choices, so the same budget reported at
95% and at 99% has one identity -- two budgets with the same components and the
same combination are the same budget.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping

from .digest import canonical_digest
from .uncertainty_budget import SCHEMA as BUDGET_SCHEMA, Budget

CITE_SCHEMA = "rci-budget-cite-v1"
CLAIM_SCOPE = "record-integrity-only"

#: The digest covers what defines a budget, not how it was reported.
DIGEST_FIELDS = (
    "schema",
    "measurand",
    "unit",
    "components",
    "correlations",
    "combination",
    "u_c",
    "traceability",
)


class BudgetCiteError(ValueError):
    """A budget cannot be cited as written. Nothing is emitted."""


def budget_digest(record: Mapping[str, object]) -> str:
    """Canonical digest over the fields that define a budget."""
    if record.get("schema") != BUDGET_SCHEMA:
        raise BudgetCiteError(
            f"expected {BUDGET_SCHEMA}, got {record.get('schema')!r}"
        )
    try:
        return canonical_digest({key: record.get(key) for key in DIGEST_FIELDS})
    except ValueError as exc:
        # canonical_digest sets allow_nan=False. A NaN or infinity buried in a
        # component escaped as "Out of range float values are not JSON compliant",
        # which names neither the budget nor the component.
        raise BudgetCiteError(
            "budget contains a non-finite number and cannot be digested; every "
            "component value must be finite. A NaN in a component is an absent "
            f"uncertainty, not a wide one ({exc})"
        ) from exc


@dataclass(frozen=True)
class BudgetCite:
    measurand: str
    unit: str
    u_c: float
    traceability: str
    budget_digest: str
    component_count: int

    def as_dict(self) -> dict[str, object]:
        return {
            "schema": CITE_SCHEMA,
            "claim_scope": CLAIM_SCOPE,
            "budget_schema": BUDGET_SCHEMA,
            "budget_digest": self.budget_digest,
            "measurand": self.measurand,
            "unit": self.unit,
            "u_c": self.u_c,
            "traceability": self.traceability,
            "component_count": self.component_count,
            "not_claimed": [
                "a cite does not upgrade traceability",
                "a cite is not field evidence",
                "u_c is in the budget's unit and is not converted here",
            ],
        }


def cite_record(record: Mapping[str, object]) -> BudgetCite:
    """Cite an already-serialised ``uncertainty-budget-v1`` record.

    Validation runs before the digest, not after. canonical_digest refuses
    non-finite floats (allow_nan=False), so digesting first let a budget with an
    infinite u_c escape as a ValueError from the JSON encoder -- technically a
    refusal, and useless to the caller, who learns that a float is "not JSON
    compliant" rather than that their uncertainty is infinite.
    """
    if record.get("schema") != BUDGET_SCHEMA:
        raise BudgetCiteError(
            f"expected {BUDGET_SCHEMA}, got {record.get('schema')!r}"
        )
    measurand = record.get("measurand")
    unit = record.get("unit")
    u_c = record.get("u_c")
    components = record.get("components")
    if not isinstance(measurand, str) or not measurand.strip():
        raise BudgetCiteError("budget needs a non-empty measurand to be cited")
    if not isinstance(unit, str) or not unit.strip():
        raise BudgetCiteError(
            "budget needs a declared unit to be cited; a consumer cannot place a "
            "bare number on a quantity"
        )
    if isinstance(u_c, bool) or not isinstance(u_c, (int, float)):
        raise BudgetCiteError("budget u_c must be a number")
    u_c = float(u_c)
    if not math.isfinite(u_c) or u_c <= 0.0:
        raise BudgetCiteError(f"budget u_c must be positive and finite, got {u_c!r}")
    if not isinstance(components, list) or not components:
        raise BudgetCiteError("a budget with no components reports nothing")
    traceability = record.get("traceability")
    if not isinstance(traceability, str) or not traceability.strip():
        raise BudgetCiteError(
            "budget must state traceability, even to say none_claimed; silence is "
            "not a declaration"
        )
    return BudgetCite(
        measurand=measurand.strip(),
        unit=unit.strip(),
        u_c=u_c,
        traceability=traceability,
        budget_digest=budget_digest(record),
        component_count=len(components),
    )


def cite(budget: Budget, *, p: float = 0.95) -> BudgetCite:
    """Cite a live :class:`Budget`."""
    return cite_record(budget.to_record(p=p))


def attach_cite(
    record: Mapping[str, object],
    budget: Budget | Mapping[str, object],
    *,
    p: float = 0.95,
) -> dict[str, object]:
    """Return ``record`` with a ``budget_cite`` block added.

    Used to hang a budget on an observation record -- an MTConnect ``/current``
    snapshot, a bench measurement -- without touching anything already in it. The
    record keeps its own digest and its own claims; the cite sits beside them.
    """
    cited = cite(budget, p=p) if isinstance(budget, Budget) else cite_record(budget)
    if "budget_cite" in record:
        raise BudgetCiteError(
            "record already carries a budget_cite; two budgets for one record is "
            "ambiguous about which one a consumer should admit"
        )
    block = cited.as_dict()
    if "commitment" in record:
        # An MTConnect /current record already carries a commitment over its
        # observations, computed before this cite existed. Adding the cite beside
        # it does not change those bytes and is not covered by that digest. Say
        # so in the cite rather than leaving a reader to assume one hash covers
        # both: the cite has its own budget_digest, which is what makes it
        # checkable.
        block["covered_by_record_commitment"] = False
    return {**record, "budget_cite": block}
