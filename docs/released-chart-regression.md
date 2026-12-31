# Released chart regression

Unchanged published charts need a regression check against their published
identity. New or regenerated charts need source reproduction and historical-fit
qualification. These checks answer different questions.

## Immutable baseline

`python3 -m paydirt.released_chart_regression_audit --season 2024 --output .ai-audits/released-2024.json`

The only built-in baseline is tag `v1.10.3`, pinned to commit
`1467b11e151fe9981177890e2a7a6b805402b3f0`, for 1983 (28 teams) and
2024 (32 teams). The tag must still resolve to that commit. The tool reads trusted
Git objects, compares the complete season file inventory and validation contract,
and rejects changed or missing bytes, symlinks, extra files and self-declared
replacement provenance. Public sanitized manifests are compared as published;
raw private source inventories are neither needed nor emitted.

The current public 1983 directory is `seasons/1983`. The auditor explicitly maps
that location to `seasons/1983-generated` in the immutable baseline tree. Complete
relative inventories and every file byte, including sanitized provenance and the
validation contract, must match except for the owner-reviewed DATA-047 corrections:

| 1983 metadata | Original short_name | Accepted short_name |
| --- | --- | --- |
| Chargers/team.yaml | LAC '83 | SD '83 |
| Cardinals/team.yaml | ARI '83 | STL '83 |
| Raiders/team.yaml | OAK '83 | LA '83 |

This allowance requires the exact pinned baseline commit and complete original
and corrected file bytes. It does not normalize YAML or ignore metadata fields.
Extra fields, whitespace changes, different labels, symlinks, changed charts,
contracts and gameplay still fail. The receipt records each accepted correction,
its issue ID and both SHA-256 hashes; trusted baseline hashes remain unchanged.
The owner approved this narrow route on November 10, 2026; see the
[DATA-047 audit](dev-notes/data-047-team-name-audit.md).

Historical audit cohort IDs and contract source-path bindings retain their original
`1983-generated` identity; they are not player-visible season directory names.

The DATA-052/DATA-053/DATA-054 regenerations changed the committed 1977, 1983
and 2024 charts and field-goal columns after v1.14.7, so the current directories
intentionally no longer match the immutable v1.10.3 baseline bytes. Refreshing
that pinned baseline is a separate reviewed release task; until it lands, the
two local `released_chart_regression_audit` full-regression steps report the
known drift while the public-chart audit and `--fg-qualify` gates qualify the
current committed charts.

The public structure and actual chart decoders must pass. Chart, provenance,
contract and metadata bytes must match the trusted release, with the reviewed
DATA-047 labels as the only accepted correction. Engine and backend modules are
compared too, but a difference is recorded in `gameplay_identity` instead of
failing the chart result: an intentional gameplay change cannot claim to be the
released engine, and byte identity with the v1.10.3 charts is not the evidence
that qualifies an engine change. Engine changes are qualified by the full unit,
gameplay, browser, historical-calendar and AI regression in AGENTS.md plus code
review. Only the package version literal and the `FastAPI(version=...)` metadata
literals are excused from the reported difference, so the allowance cannot hide
a behavior change from the receipt. Explicit candidate-generation/source-validation
tools are excluded because they do not resolve player games; adding exclusions
requires review. Before November 14, 2026 this gate failed closed on any gameplay
change; that route had no implemented comparison, so a gameplay release could not
pass it at all.

The exact `paydirt-web/backend/tests/` subtree is excluded from gameplay source
identity after independent review on November 10, 2026: the source launcher
imports routes directly, and tests are neither bundled nor imported during player
games. Similarly named production
paths remain checked. This classification correction permits the launcher test
repair without waiving production identity. Backend tests remain in readiness
inventories and the mandatory full regression.

Frontend implementation identity is explicitly not checked by this chart gate.
The current release boundary is accepted only after the frontend diff is
reviewed as display/transport/test-port changes and the complete source
HTTP-backed real-engine browser regression and browser-edition suites pass.
This is not a permanent exemption for UI gameplay behavior: future changes
still require relevant review and regression of submitted plays, modifiers,
penalties, possession and displayed engine results. Frontend changes require
actual review and browser regression; the receipt cannot establish release
readiness by itself. The core engine remains authoritative for outcomes and
rules. The receipt reports this frontend limitation and
`release_certified: false`.

The full engine, backend, browser, integration, historical calendar and AI audits
in AGENTS.md remain required. Exact chart and gameplay identity establishes that
these inputs have not worsened; it does not prove historical accuracy or replace
those functional checks. New random fit estimates are not compared naively against
old estimates.

## Existing limitations remain visible

Receipts explicitly set `strict_fit_passed`, `historical_accuracy_checked` and
`source_reproduction_checked` to false. Trusted contract exceptions are copied
without relabeling them as passes: 1983 49ers/Falcons completion-rate misses and
the 2024 Ravens rushing-efficiency miss remain documented exceptions. Consult the
trusted contracts for measured values and tolerances. Other contract limitations
and source coverage remain bound by the exact contract hash.

A passing released regression is neither a new-season certificate nor approval to
regenerate these charts with different inputs. New or changed charts, including
1977 candidates, retain strict source identity, independent reproduction, sample
requirements and unchanged fit tolerances. The owner separately authorized a
narrow 1977 statistical release exception after finite search and canonical final
characterization; it must bind exact inputs/reports and disclose every accepted
fit miss. That exception cannot turn a failed strict result into a pass, and
waives no source, mechanics, gameplay or release-verification requirement. Run the
normal generated-chart audit and require all non-exempt source/reproduction and
nonstatistical checks to pass. Strict fit failures remain recorded failures; only
the exact reviewed, hash-bound 1977 authorization can accept its documented
statistical misses for release. There is no automatic fallback between gate types.

## Local evidence

Keep receipts under ignored `.ai-audits/`. The receipt hashes only public release
inputs and records the immutable baseline identity, retained exceptions, mechanics
and any failures. It does not export raw historical source inventories or logs.

The frozen new-candidate collector `scripts/run_chart_regression.py` remains a
strict source/fit workflow. Its default command inventory and output validator
still require private source receipts and engine evidence. It is not the
unchanged-public-release collector. `required_regression_commands(released_charts=True)`
exposes the explicit AGENTS inventory; the default remains strict for existing
candidate tooling. Run and retain every AGENTS result for the released route.

## Unchanged released 1977 charts

The owner approved this route on November 17, 2026: carrying released charts
forward unchanged does not require repeating their original statistical study.
Compare the complete `seasons/1977` inventory and every file byte against immutable
v1.10.6 commit `88fd6ce4de042bb768933ef1e60cc9db55764e4a`. Reject extra, missing,
changed or symlinked files; retain a fresh ignored identity receipt. Also run:

```sh
python3 scripts/audit_public_charts.py --season-dir seasons/1977 --expected-teams 28 --output .ai-audits/public-chart-quality-1977.json
```

Keep the published statistical exceptions and failed bounds visible in the notes
and manifest. This verifies unchanged released data and current chart mechanics;
it does not claim fresh source reproduction or statistical fit. Changes confined
to the engine, runtime, backend, frontend, packaging or version metadata do not
require fresh 1977 statistical acceptance. Full applicable regression, code review
and published browser/source release verification remain mandatory. Missing original
private statistical evidence does not block this route.

New, regenerated or changed 1977 chart data, metadata, rules, provenance or source-
contract inputs require the qualification below. An identity mismatch cannot use
the unchanged-chart route. The original policy and statistical tolerances remain
unchanged.

## Exact 1977 statistical acceptance

This gate applies to new, regenerated or changed 1977 chart inputs, rather than
releases carrying the existing charts forward unchanged.

`scripts/audit_1977_release.py` invokes a separate, fail-closed acceptance gate.
It requires a reviewed policy pinned to an immutable Git commit and SHA-256;
a candidate cannot authorize its own replacement policy. The policy binds the
complete canonical and sanitized public inventories, source contract and raw
execution-report hash. The gate independently repeats source, reproduction,
decoder, mechanics, allocation, observer, runtime and accounting checks and
requires at least 72 repetitions and 1,000 games per team.

The public season must contain every canonical gameplay file. Its chart hashes,
accuracy flag and exact exception list must match independently measured results.
Private input inventories remain local. Strict failed bounds stay failed in the
receipt; `passed` describes only the exact reviewed release policy, and
`release_certified` remains false. Full regression and published browser/source
acceptance remain separate requirements. A missing or unpinned policy never falls back to
this route automatically.

```sh
python3 scripts/audit_1977_release.py --root . \
  --season-dir CANONICAL --contract CONTRACT --engine-report REPORT.json.gz \
  --policy POLICY --public-season-dir seasons/1977 --stats-dir STATS \
  --reproduced-dir REPRODUCED --input-files SOURCE_MAP.json \
  --output .ai-audits/1977-release-acceptance.json
```

Uppercase paths refer to the reviewed local source bundle and canonical evidence,
not distributed raw source files. The source map contains logical source keys and
paths, with relative paths resolved against `--root`. The output must be new and
outside all input directories. Exit zero requires the independently computed
acceptance result to be exactly true.

The owner-approved v1.10.5 correction permits one exact version-metadata
equivalence against v1.10.4 commit `a35153c26c8efbd07cd87d012e812520082e21e1`.
All 55 fingerprinted source files are compared: 53 must be byte-identical, while
the complete old/new hashes of `paydirt/__init__.py` and `paydirt/__main__.py`
permit only their reviewed 1.10.4-to-1.10.5 version literals. Complete engine
fingerprints and identical loaded/worker identities are also required. Run the
acceptance command with Python 3.12, matching the original execution evidence.
No version-pattern normalization or general runtime exemption is applied.

After verifying the immutable raw-report hash and complete source proof, the gate
uses an explicitly disclosed validation view with only `metadata.engine_fingerprint`
derived from the verified current source. The raw report and pinned policy remain
unchanged. `runtime_version_equivalence` records the baseline commit, both engine
identities, loaded runtime, file counts and accepted full-file hashes. The source
proof is repeated after validation. Statistical misses stay failed; all source,
sample, mechanics, accounting and other nonstatistical checks remain mandatory.
