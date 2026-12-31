## Agent skills

### Issue tracker

Issues live in GitHub Issues for lejmr/zig-hocon, managed via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

Issues that are fully specified get `ready-for-agent`, whatever they touch; `ready-for-human` is for what needs the maintainer's decision first, `c/` and `python/` included.

## Writing docs

In `.md` files a paragraph or a list item is one line, however long; the editor wraps it.

## c/ and python/ are what users build on

`c/hocon.h` and the `zig_hocon` package are contracts with people we never hear from: a C program compiled against the header, a service on pyhocon that switched its import. Keep every existing call working as it did:

- `c/`: no change at all without talking it through with the maintainer first. The header's comments are the C documentation and say what the code does; `src/capi.zig`'s header test stays green.
- `python/`: the package interface counts as much as the API: `pip install zig-hocon`, the module names, `python -m zig_hocon` and its flags, the Python versions and platforms the wheels cover, the metadata in `pyproject.toml`. Talk a change to any of it through with the maintainer first. Python keeps pyhocon's names and behaviour where it has them; a difference goes into `python/MIGRATING.md`.
- Add, never rename or remove: a changed signature, struct layout, enum value or default breaks someone's build or behaviour without a word.
- The tests in `c/tests/`, `python/tests/` and `python/examples/` are the users' side of the contract: they stay as they are and pass on every change. A red one means the change is wrong, never the test; only the maintainer edits them. New tests may be added.
- `zig build test-python` stays at 100 % coverage, and a user-visible change gets a CHANGELOG.md line.

## conformance/ is released on its own

The suite has versions of its own (`conformance-vX.Y.Z`, CONTRIBUTING.md, Releasing) and other people's CI runs it through `conformance/action.yml`. Its inputs and outputs, `run.sh`'s options, the adapter contract and the report's fields follow the same rule as `c/` and `python/`: add, never rename or remove. A change someone running the suite would notice gets a line in `conformance/CHANGELOG.md`, not the top-level one; `conformance/README.md`, "Versions", says whether it is a major, minor or patch change. `mise run conformance:test` covers the package.

### Writing a `why`

`why` is the case's argument: a reader with only `spec/HOCON.md` at hand can follow it from the input to the expected result.

- **Rule first, then the steps.** The spec's rule with its lines, `(L714-716)`, then how this input gets from it to the result. The simple case stays one sentence. Open the cited lines before writing them down.
- **Every accepted answer has its reason.** Where the result depends on the resolution order, walk through each order and say which one gives `expect` and which gives each entry of `also_valid`. Where every order ends the same, say so.
- **`"rejected"` in `also_valid` means the parser may also refuse the file**: it ends with an error, any error, instead of printing a value, and the case still passes. The `why` says which rule allows that error, mostly the undefined order (L866-881). Where an error is the only right answer the case has `error` instead of `expect`, and no `"rejected"`.
- **A neighbour by its number.** A case that differs in one thing names the other and the difference, "as 070 with b += ${?d}"; two cases that look alike and expect different things each say why.
- **Other parsers last, and only as run.** The spec decides; what lightbend/config or pyhocon does is a closing remark, checked on the real parser, with the version when versions differ. On a cycle run lightbend/config with renamed keys as well: its answer can depend on their names.
- **True when read later.** "1.4.10 (lightbend/config#861)", not "on main" or "unreleased".
- **A reading that decides several cases** also goes into `conformance/README.md`, "Readings the suite takes", in the same words.

## Branches and agent worktrees

- `main` is the public release line, a release is a tag (`v0.1.0`) that only the Release workflow makes (CONTRIBUTING.md, Releasing). Commits are conventional, and a user-visible `feat`/`fix` gets a CHANGELOG.md line. `dev` is the integration branch and stays on this machine: work there is committed locally, never pushed, no PRs.
- Agents work in herdr worktrees on `agent/<issue>-…` branches and implement `src/` there too. Text sitting unsent in an agent's input is the maintainer's draft; act on what this session asks.
- Branches stack: each one sits on the branch below it (`dev` ← #6 ← #5 ← …). The maintainer decides when anything is squashed into `dev`; after a squash, move the next branch with `git rebase --onto dev <old tip> <branch> --update-refs`.

### Restacking a branch

When asked to rebase an agent branch onto another one:

1. Back up the old tip as `backup/<issue>-before-<what>`. Rebase a copy branch in a scratch worktree, so the agent's worktree and its uncommitted files stay as they are.
2. Uncommitted agent work gets committed first — one commit per conformance suite section where it splits cleanly. `.idea/` and stray files like `test.conf` stay out.
3. Resolve conflicts by keeping the lower branch's logic and porting the upper branch's feature onto it. Code the lower branch made obsolete goes; tests it made wrong are rewritten to the new behaviour, with the reason in a comment.
4. Generated files (`conformance/reports/`, the `conformance:start` block in `conformance/README.md`, `conformance/report.html`) take the lower branch's version on conflict. Regenerate them by running `sh tools/hooks/pre-push` after committing; it measures HEAD and amends the results in.
5. Done when: `zig build test` is green, `zig fmt --check src` is clean, `conformance/run.sh --spec` and `--java` are at least the lower branch's score, and every error the stack introduces has a caret test.
6. Move the agent's branch onto the result with `git -C <agent worktree> reset --keep <new tip>`, then remove the scratch worktree and the copy branch.
