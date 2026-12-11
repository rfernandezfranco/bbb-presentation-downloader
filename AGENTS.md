# Project Working Agreement

This file is mandatory for every task in this repository. It exists so the
required workflow does not depend on chat memory. Follow it even when the task
looks small, documentation-only, or mechanical.

## Task Contract

Before implementation, state the task contract in chat:

- Goal.
- In scope.
- Out of scope.
- Acceptance criteria.
- Required tests and evidence.
- Definition of done: every acceptance criterion is met and no residual remains.

Do not start while scope is ambiguous. If new required work appears, stop and
either expand the task with user approval or create a separate task. Never commit
a partial result as if the task were complete.

## Closure Gate

A task is complete only when every acceptance criterion has executed evidence.
A commit does not close a task by itself. Partial checkpoints require explicit
user authorization and stay open. The final report must map criteria to evidence
and list any residual work.

## Hard Stop Gates

Before the first modifying tool call, output the task contract and exactly three
independent analysis IDs, all in chat. Do not edit files until that is visible.
Do not reuse earlier analyses unless the reopened task explicitly authorizes it.

Maintain `.agent-work/current-task.json` (local, excluded) with the contract,
three analyses, review result, executed tests, residuals and `commit_allowed`.
Before committing, set `commit_allowed: true` only after the review gate and
corrections are complete.

The `.githooks/pre-commit` gate is mandatory. Do not bypass it with
`--no-verify`, rewrite history, or weaken the gate to fit a task. If the gate or
required tooling is unavailable, stop and report the blocked task.

A user request to continue, finish, or commit never waives these gates.

## Mandatory Hardening Workflow

Every hardening task or slice must use this sequence:

1. **Independent analysis**
   - Launch exactly three independent subagents with the same detailed prompt.
   - The prompt must include the current repository state, goal, constraints,
     relevant files, acceptance criteria, and the instruction to be read-only.
   - Subagents must not edit files, commit, push, run workflows, or use the
     network.
   - If the subagent tool is unavailable, stop and tell the user. Do not silently
     skip this step.

2. **Decision**
   - Synthesize the three analyses.
   - Choose one coherent, reviewable scope and state the rationale.
   - Do not start implementation before the decision.

3. **TDD implementation**
   - Add or modify the smallest test that demonstrates the required behavior.
   - Confirm the test fails for the expected reason when practical.
   - Implement the smallest coherent change.
   - Run targeted tests until they pass.

4. **Documentation**
   - Update the security plan, validation evidence, architecture/resource docs,
     and CHANGELOG as applicable.
   - Do not claim a behavior is covered until it has been executed.

5. **Validation**
   - Run targeted tests, then the full Python suite:
     `python3.11 -B -m unittest discover`
   - Run frontend/i18n contracts:
     `node --test tests/frontend.test.cjs tests/i18n.test.cjs`
   - Run packaging/reproducibility checks when affected.
   - Never report a test, check, or command as successful unless it actually ran.

6. **Independent adversarial review**
   - After implementation and before any commit, launch a separate read-only
     reviewer that was not part of the three implementation analyses.
   - Provide the requirement, diff, tests, validation results, and relevant
     context.
   - Require findings classified as `BLOCKING`, `RECOMMENDED`, or `OPTIONAL`
     with file and line references.
   - A post-commit review is not a substitute for this gate.

7. **Corrections and revalidation**
   - Fix all blocking findings.
   - Fix recommended findings or explicitly justify why they are out of scope.
   - Re-run affected tests, then the full validation when practical.
   - If the review is unavailable, stop and report that the task is not ready to
     commit.

8. **Atomic commit**
   - Commit only after steps 6 and 7 are complete.
   - One logical change per commit; include implementation, tests, and the
     associated documentation/changelog.
   - Review the staged diff and commit only intended files.
   - Do not commit unrelated user changes, generated noise, or secrets.
   - Do not amend, rewrite history, push, tag, or publish unless explicitly
     authorized.

## Commit Gate

The commit gate is strict:

- No commit before the independent adversarial review.
- No commit while a blocking finding remains.
- No commit that silently skips a required step.
- If the user asks to commit before the workflow is complete, finish the review
  and corrections first, or stop and explain the missing step.

## Task Boundaries

- Treat each hardening slice as a separate logical change and commit.
- Do not mark a plan item complete until its implementation and required evidence
  exist.
- Do not create a production release, tag, or deployment until the user
  explicitly authorizes it.
- Preserve pre-existing work and unrelated working-tree changes.
- Do not push unless explicitly requested.
- If a required step cannot be completed, preserve the work, report exactly what
  is missing, and do not claim completion.

## Final Report

Keep the final report concise and factual. Include:

- What changed.
- Tests/checks actually run and their outcome.
- Adversarial review status and blocking findings resolved.
- Documentation/changelog updates.
- Commit hash/message, or why no commit was created.
- Remaining risks, skipped validation, or pending work.
