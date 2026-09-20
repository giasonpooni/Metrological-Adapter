# License policy

Review status: proposed transition on `codex/role-based-licensing`.
Counsel, contributor-ownership, and scope review remain pending. This
review branch does not adopt a new license on the default branch. The
license scope below describes the proposed state; existing grants and
separately licensed material remain preserved.

## Proposed original project source

The original project source distributed with this notice is licensed under
the Mozilla Public License, version 2.0 (`MPL-2.0`), except for the separately
licensed material identified below or an explicit applicable file notice.
The complete unmodified license is in [LICENSE](LICENSE). This policy explains
scope; it does not alter the MPL or third-party terms.

This Source Code Form is subject to the terms of the Mozilla Public License,
v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain
one at https://mozilla.org/MPL/2.0/.

## Legacy grant and attribution

The current pre-transition `main` baseline is
`cbcadfc4e53b33594d47e954f739bd859f0cd69a`.
The prepared review packet was originally based on
`df7a21798669c07fe18e35eb204ea9e1fcc93021`; that baseline
carried the same preserved MIT notice and its existing grants remain intact.
The root license distributed at that exact commit is reproduced byte-for-byte
in [LICENSE-MIT](LICENSE-MIT), including this original notice:

> Copyright (c) 2026 Notation Systems

Previously granted MIT permissions remain in effect for copies and material
already distributed under MIT, subject to that license's notice conditions.
This change does not revoke those grants, rewrite history, or make previously
public code confidential. Preserve the legacy notice for carried legacy
material. No copyright ownership, contribution assignment, or contributor
consent is invented by this policy.

The separately published `codex/ciw-calibration-adapter` branch at
`f863bdd69d49224e0cdc871943bbb052e5b0a975` was also distributed with the
legacy MIT license. Its prior grants remain intact. This policy does not merge
that branch or change its history. Other previously published branches retain
their applicable prior grants.

## Separately licensed material

No separately licensed vendored implementation was identified in the reviewed source tree. External dependencies retain their own licenses and notices. This statement is scoped to the inspected files; it is not an assertion of ownership over dependencies or third-party material.

## Public reference code and private deployment material

The public scope is general mathematical and scientific source, schemas,
synthetic test fixtures, and reusable reference interfaces. Customer-specific
adapters, real calibration certificates/profiles, credentials, site models,
observation logs, operational state, and customer evidence belong outside the
public repository unless separately authorized for publication.

A source-code license is not permission to publish customer data or secrets.
Conversely, calling an adapter private does not remove the MPL obligations
applicable to any covered source code it contains. No confidentiality claim
is made for material already published. Synthetic examples are reference
fixtures, not licensed access to a customer's measurements or installation.
