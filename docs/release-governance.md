# Production release governance

Status: defined by SH-09f on 2026-12-09. This document does not authorize a
release. It does not create a tag, publish artifacts, deploy, or activate
SH-01/SH-05 defaults. A production release requires a separate explicit
maintainer decision after every gate below is satisfied.

## Scope

This policy applies to the first production release and every later release
produced by `.github/workflows/release.yml`. It covers approval, evidence,
residual-risk acceptance, retention and final review. Artifact verification
steps remain in [release verification](release-verification.md).

## Roles and separation of duties

- **Release owner:** prepares the evidence pack, confirms repository settings
  and proposes the exact tag and commit.
- **Independent reviewer:** read-only reviewer who did not implement the
  release; checks the evidence pack, diff since the prior release and residual
  acceptance.
- **Release approver:** protected `release` environment reviewer who authorizes
  attestation and publication.
- **Security approver:** accepts or rejects residual security risk and SCA
  exceptions; must be independent of the release owner and the final reviewer.

The release owner cannot be the sole approver. Record names, dates, exact
commit, tag and verdict for every approval. If only one maintainer is available,
the release is blocked unless an external independent reviewer provides the
second approval; record that exception and the reviewer's identity. A documented
single-maintainer exception never waives the independent review.

## Evidence pack

Before a tag is proposed, record and retain:

- exact commit SHA, with the commit on `main`; the tag is created only after the
  pre-tag review below;
- clean worktree and clean-build confirmation;
- successful full Python and Node suites;
- player rebuild, platform and application CI run IDs;
- two-build reproducibility comparison;
- `SHA256SUMS` verification and `package_app.py --verify` output;
- application, player and asset SBOMs;
- runtime and build-chain SCA reports, including unexpired exception ownership;
- P0-gate mapping with links to executed validation evidence;
- known platform/browser gaps and accepted residual risks;
- reconciled CHANGELOG, version, compatibility and user documentation.

An evidence manifest must list every pre-tag asset with its full digest.
Truncated hashes alone are not sufficient.

## SH-07 residual acceptance

SH-07 remains Partial. Before a release, the security approver must either
declare each deferred item in the plan's `SH-07 residual deferral` section a
release blocker or record an acceptance containing:

- item and affected environments;
- owner and rationale;
- mitigation and user-visible limitation;
- review date and expiry (maximum 12 months);
- explicit accept/reject decision and approvers;
- reopen trigger.

The acceptance must cover every item in that plan section: weak/removable/network
filesystem detection and policy, full same-inode mutation protection, downstream
path-based player reads and application path reacquisition, user-destination
pack partials and recovery, power-loss/durability injection and real SIGKILL
evidence, lock-scoped upload cleanup, and legacy/other-SHA player staging.
Windows/macOS coverage remains outside the current platform scope and must also
be accepted or blocked explicitly.

Acceptance does not close SH-07 or change its plan status.

## Retention

Retain immutable release artifacts, checksums, SBOMs, provenance and
attestation bundles for the supported release lifetime plus at least three
years. Retain SCA reports, exceptions and final-review records for at least
three years after supersession; retain SH-07 acceptance records for their
validity period plus one year. Keep approval and final-review records with the
release evidence.

The `v0.0.0` tag and assets are non-production test evidence, not an approved
release. Mark them as pre-release/test evidence now where immutable-release and
tag rules permit; retain them until the governance process has been exercised,
then remove or clearly mark them according to the tag ruleset and
immutable-release settings. A checksum or retained artifact without a valid attestation detects
corruption only, not a coordinated replacement.

## Final review gate

The independent reviewer receives the pre-tag evidence pack, diff since the
prior release, validation results and residual acceptance. The reviewer must not
be the release owner, an implementer of the release changes, or the security
approver who accepted the residuals. Findings are classified `BLOCKING`,
`RECOMMENDED` or `OPTIONAL` with file/line references. No tag is created while a
blocking finding remains. Approval is bound to the exact commit and tag; any
evidence-changing commit after review requires a new review.

## Post-tag verification

After the tag workflow creates attestations, the release approver verifies every
release and evidence asset before announcing the release. If that post-tag
verification fails, do not direct users to the release; mark it withdrawn or
revoke it according to the tag and immutable-release policy, and record the
incident. A failed post-tag check is a blocking release finding.

## Tag and publication preconditions

Before creating a `vX.Y.Z` tag, confirm and record:

- release-owner and independent-reviewer approval before tagging (or the
  external-review exception above);
- protected `release` environment with required reviewers;
- tag ruleset preventing moved or deleted `v*` tags;
- immutable releases enabled where available;
- green required CI and reproducible-build checks;
- valid, unexpired SCA exceptions;
- recorded SH-07 residual acceptance or blocker resolution;
- completed final review with no blocking findings;
- no evidence-changing commits after the reviewed SHA.

The workflow gates attestation and publication through the protected `release`
environment, but it cannot verify repository settings or prevent an
unauthorized tag push. The release owner must record the settings confirmation
and approvers before tagging; a tag that bypasses this policy is not an
approved production release.

## Records

The release owner is the evidence custodian and records where approval,
residual-acceptance, final-review and retention records are stored alongside the
release evidence. Keep the evidence manifest, approval record, residual
acceptance and final review verdict with the release evidence. Record any
post-release incident, revocation or retention action in the same location.
