# Code Review with Independent LLMs

[Documentation index](README.md)

Independent LLM reviews are part of Paydirt's development practice for nontrivial
changes. A reviewer with a different perspective can catch correctness issues,
regressions, missing tests and unclear assumptions that are easy to miss while
implementing the change. Treat these reviews as an additional layer: they do not
replace test-first development, local validation, CI or owner review.

## Review profiles

Run reviewers from the repository root so they can see the current checkout. The
installed profiles are read-only and are selected with `codex --profile <name>`.

| Command | Role | Use it for |
| --- | --- | --- |
| `codex --profile review-mistral` | Fast, low-cost daily pass | Small or routine diffs, documentation, test-only changes and iterative checks during development. |
| `codex --profile review-kimi` | Ongoing diff and PR review | Multi-file or behavior-changing work, ongoing branch review, and substantive pull requests before merge. |
| `codex --profile review-opus` | Deep analysis only | Architecture, statistical or modeling questions, complex debugging, and high-risk or ambiguous changes. Avoid routine use because of cost and latency. |

Use a reviewer model different from the one that implemented the change when
possible. Start with Mistral for a routine pass; escalate to Kimi for substantive
work; reach for Opus only when the complexity or risk justifies a deep review.
Do not run every profile by default. If the profiles are unavailable in another
environment, use any read-only external reviewer with the same scope and prompt.

## Recommended review loop

1. Complete the author's self-review and focused validation before requesting
   external review. For behavior changes, follow the test-first workflow in
   [AGENTS.md](../AGENTS.md).
2. Choose the smallest review profile that fits the change. Request a review of
   the working tree for in-progress work, or an explicit branch range for a pull
   request, for example `git diff main...HEAD`.
3. Triage every finding against the code and tests. Confirm the failure scenario
   before changing code, fix confirmed defects with a failing-first regression,
   and rerun the affected checks after the fix.
4. Record important accepted findings, rejected suggestions and residual risks in
   the pull request or change summary. Repeat the review after substantial
   revisions if the original review no longer covers the final diff.

## Reviewer prompt

Keep the reviewer read-only and give it a bounded scope. This prompt works for a
working-tree review; replace the diff instruction for a pull request.

```text
Review the uncommitted changes in this repository. Read AGENTS.md first.
Inspect the changed files, their callers and the relevant tests. Do not edit
files. Return only actionable findings ranked by severity, each with a
file:line reference, the failure scenario and a recommended fix. Prioritize
correctness, regressions, missing tests, architecture violations and data or
security risks. If you find no issues, say so and list residual risks or
validation gaps. Ignore formatting nits already covered by the project linters.
```

For a pull request, ask the reviewer to inspect the branch range relative to the
base branch, for example:

```text
Review git diff main...HEAD as a pull request. Read AGENTS.md first and inspect
the changed files, their callers and the relevant tests. Do not edit files.
Return severity-ranked findings with file:line references, failure scenarios and
recommended fixes. Call out missing tests, behavioral regressions, architecture
violations and data or security risks, and state explicitly if no issues were
found.
```

## Data and review boundaries

- Review repository source, tests, documentation, public sample data and synthetic
  fixtures only. Never include private charts, workbooks, raw source data,
  credentials, ignored local audits or private game logs in a prompt or diff.
- Treat reviewer output as advice from another model. Verify claims against the
  code, tests and project rules before acting on them.
- Independent LLM reviews supplement maintainer review; they do not establish
  release approval or replace the validation required by `AGENTS.md`.
