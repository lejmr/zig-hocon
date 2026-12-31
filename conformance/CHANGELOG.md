# Changelog

What changed for someone running the HOCON conformance suite on their parser: the cases, `run.sh`, the report it prints and the GitHub Action. The suite is released apart from zig-hocon, as `conformance-vX.Y.Z`; README.md, "Versions", says what a major, a minor and a patch release may change.

## [0.11.0] - 2026-12-31

### Changed

- Four cases accept more answers, since what they come to depends on the order two fields resolve in, and the spec allows either result or an error there (L866-881): an error in self-referential-examples/035, 037, 048 and 058, and in 048 also `{"a": [[1]], "p": [1]}`. 058 no longer counts as a difference between the spec and lightbend/config. No passing case fails against the spec.
- The `why` of the cases is rewritten to one shape: the rule with its lines in the spec, the steps from the input to the result, a reason for each answer in `also_valid`, and last what other parsers do and since which version. Several were wrong or out of date, and what hides a substitution unevaluated is now said once for all cases in README.md, "Readings the suite takes". What each case expects is unchanged.

### Fixed

- The job summary lists every failing case and every regression, not the first 50 of each: with `min-percent` and no `baseline`, a case that had just broken could be missing from it.
- The gate no longer stops with a `UnicodeEncodeError` when a failing case has half a surrogate pair in what the parser printed; the summary shows it as `\ud83d`.

## [0.10.0] - 2026-12-31

### Changed

- Four cases expect an error where they expected a value: a concatenation with a list or text in it, under an object. Only "a non-object value" hides a substitution unevaluated (L778), so `c = [1] ${x}`, `c = { a = 1 }` with text in `x` mixes a list with text. They are self-referential-examples/051, 052, 053 and 067; lightbend/config 1.4.10 rejects all four, 1.4.9 the second and the third. Their file names, which say "never evaluated" and "makes no cycle", stay, so a baseline still finds them; measure it again.
- What lightbend/config changed after 1.4.9 is recorded as `1.4.10`, the release that has it, where it was `main`: `--java-version 1.4.10` scores against that release. `--java-version main` scores as before, but for the four cases above.

## [0.9.0] - 2026-12-24

### Added

- The suite is released on its own: a tag `conformance-vX.Y.Z`, a GitHub release with `hocon-conformance-X.Y.Z.tar.gz` and its SHA-256, `conformance-vX`, which follows the newest X.y.z, and `conformance-latest`, which follows the newest release: pin a release, follow a major one, or take the latest. The tarball holds the 589 cases, `run.sh`, the CI gate, the example adapter and the documents the cases point at; it needs a POSIX shell and python3, nothing from zig-hocon.
- A GitHub Action, `uses: lejmr/zig-hocon/conformance@conformance-latest` with `command:` your adapter: it runs the suite, writes the result to the job summary and fails the job on a case that passed in a `baseline` report and fails now, below `min-percent`, or, with neither, on any failing case. `mode` is `spec`, `java` or `both`: the two in one step, the spec run gated and the java run measured beside it, with outputs of its own (`java-percent`, `java-report`, …). Outputs: `passed`, `total`, `percent`, `failed`, `regressions`, `improvements`, `report` and `suite-version`, the release a floating ref stood for. The step only measures; it commits, pushes and publishes nothing.
- `ci/gate.py`, the decision the action makes, for any CI: `python3 ci/gate.py result.json --baseline last.json`, exit 1 on a regression, with a Markdown summary on request.
- A badge of the score, `HOCON 0.9.0 | java 84.6% · spec 97.3%`, or of the spec alone, `HOCON 0.9.0 | 97.3%`: the action writes it as a shields.io endpoint file (inputs `badge`, `badge-label`, and `badge-spec` to put a spec run beside a java one; outputs `badge` and, with `mode: both`, `spec-badge`), and `ci/gate.py --badge` for any CI. The job summary shows it as shields.io draws it, before anything is published. Served from a URL, `https://img.shields.io/endpoint?url=<that URL>` shows it; README.md, "Badges", publishes it with GitHub Pages, without a commit.
- `ci/github-init.py --into <their repository> -- <adapter>`: the suite in another parser's GitHub Actions, as two files, a workflow on `@conformance-latest` (or `--version X.Y.Z`) and a measured baseline; without an adapter it starts one from `adapters/example.sh`.
- `run.sh` stops a case the parser does not finish in 30 seconds (`--timeout N`), names it on stderr and fails it, also where the input should be rejected. A parser that loops used to hold up the whole run.
- `run.sh` exits 2, not with a score, when the command does not run: it is not found, or in a run of the whole suite it prints JSON for no case. The inputs that must be rejected used to count as passed, 26 % for a parser that is not there.
- `run.sh` counts every hundred cases on stderr, and `--help` prints all of its options.
- The report `run.sh` prints names the release it was scored against: `"suite_version"`, `unreleased` in a checkout between releases, where `suite_digest` tells one set of cases from another.
