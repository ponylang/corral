# Corral

The Pony dependency manager. It manages `corral.json` (deps, packages, info) and `lock.json` (locked revisions).

<!-- contributor-only -->
## Contributing with an AI assistant

Load the `pony-skills` skill when you start work on this project (see [ponylang/llm-skills](https://github.com/ponylang/llm-skills) to install or update it). Use the Pony skills it identifies for your task.

Read [CONTRIBUTING.md](CONTRIBUTING.md).
<!-- /contributor-only -->

## Linting

Run `make lint` before considering any work done. Fix all issues it reports. `make lint` runs pony-lint, which checks for style and correctness problems in Pony source files. A clean lint run is part of "done" — don't open a PR or report completion with lint issues outstanding.

## Building and testing

```bash
make                      # build the corral binary
make test                 # build + run unit and integration tests
make unit-tests           # unit tests only
make test-one t=TestName  # run a single test by name
make integration          # integration tests only (needs the built binary)
make clean                # remove build artifacts
make config=debug         # debug build
```

Corral builds with `ponyc` directly and has no corral dependencies — it bootstraps itself. The Makefile generates `version.pony` from `version.pony.in` and the `VERSION` file, so don't edit `version.pony` by hand. Integration tests find the built binary through the `CORRAL_BIN` environment variable the Makefile sets.

## Architecture

`Main` parses the CLI and hands off to `Executor`, which resolves directories, builds a `Context` and `Project`, and calls the chosen command. Each command implements the `CmdType` trait; most load a `Bundle` from the project, operate on it, and save. `_Updater` — the async actor behind `update` and `fetch` — walks the dependency graph transitively and chains each dep's VCS work as `RepoOperation` steps (sync → tag_query → checkout), each step spawning the next on completion. Commands receive a `VCSBuilder`, so a test can inject a double (`_RecordedVCS`) instead of running real VCS. Cloned repos live in a `_repos/` cache beside the bundle; checked-out workspaces go in `_corral/`.

## Testing

- Register new tests in `corral/test/_test.pony`, or they won't run.
- Name integration tests `integration/…` — the Makefile selects them with `--only`/`--exclude=integration`.

## Conventions

- Log through the short-circuit form `ctx.log(Level) and ctx.log.log("message")`, so a filtered level never builds the string.
- Fallible operations return the value or a `String` error (for example `Project.load_bundle(): (Bundle iso^ | String)`); callers match `| let err: String =>`.
