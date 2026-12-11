Codebase orientation for AI sessions. Posture and governance live in AGENTS.md; this file is the repo-specific map, read on demand.

`vault-mcp` is a Python MCP server (the `mcp` 2.x SDK, `MCPServer`) over an Obsidian vault. It reads the vault from disk through an in-memory index, and writes it through the Convention Gate: a deterministic layer that routes a note, builds its frontmatter, validates it and stamps who wrote it. No model runs in this process.

## Commands

```bash
uv sync --all-extras --locked                       # environment from uv.lock, as CI does
uv run pytest                                       # whole suite
uv run pytest tests/test_server.py -k every_verb --no-cov   # one test, without the coverage table
uv run ruff check src/ tests/ && uv run ruff format --check src/ tests/
uv run mypy src tests                               # strict; the type gate CI runs
uv run pyright                                      # strict too, but CI does not run it

VAULT_MCP_PATH=$PWD/tests/fixtures/mini-vault uv run vault-mcp-cli --tool read_note --json '{"stem_or_path": "Stoicism"}'
VAULT_MCP_PATH=<vault> VAULT_MCP_SCHEMA=<schema.yml> uv run vault-mcp   # stdio; --transport streamable-http --port 8100 for HTTP
```

`vault-mcp-cli` runs read and REST verbs only, from the `TOOLS` table in `cli.py`. CI is the door's gate lane (ruff, forge-testkit lints, mypy, pip-audit, pytest, SAST); read it with `repo_ci_logs`. The commit and push hooks run nothing.

## Architecture

**How a change reaches production.** Merging deploys nothing: there is no image and no flux manifest. The server is a Windows service named `vault-mcp` (NSSM, LocalSystem) on `hephaestus`, the workstation that hosts the rob02 WSL machine. It runs `uv run --extra kafka python server.py --transport streamable-http --port 8100` from the Windows clone `Forge\Outputs\vault-mcp` in the user's profile, so a change is live only after that clone is pulled and the service restarted. WSL shares the host's loopback, so sessions on rob02 reach it at `http://127.0.0.1:8100/mcp`. Read `git log -1` in the Windows clone (under `/mnt/c`) before you assume production has a commit.

**Modules** (`src/vault_mcp/`):

| Part | Modules |
|:---|:---|
| Entry | `server.py` builds the `mcp` instance, reads the environment and holds the lazy singletons (index, REST client, Gate, git committer). The `verbs_*.py` modules register the tools. The root `server.py` is a shim the Windows service starts |
| Read side | `index.py` with `index_queries.py`, `index_links.py`, `index_governance.py`; `parsers.py`; `watcher.py` |
| Obsidian | `rest_client.py`: the Local REST API client (`ok`/`data`/`error` envelope, back-off after failures) and `RestNoteIO`, the Gate's only production IO |
| Gate | `gate.py` with `gate_writer.py`, `gate_frontmatter.py`, `gate_auditor.py`; `lint.py`, `schema.py`, `schema_types.py`, `provenance.py` |
| Bases | `bases.py` re-exports `bases_parser.py`, `bases_model.py`, `bases_eval.py`, `bases_exec.py`, `bases_io.py`; `subscriptions.py` |
| Leaving the vault | `lifecycle_verbs.py`, `lifecycle.py`, `translator.py`, `carve.py`, `carve_policy.py`, `compute.py`, `plan_freshness.py`, `plan_reconcile.py` |
| Outbound | `hades_client.py` (Hades verbs over HTTP), `phdb_client.py` (the dispatcher that picks Hades or phdb), `gitops.py` |

**A governed write** (`write_note`, `delete`, `move_note`, `materialize`, `compute_receive`, `compute_receiver`):

1. The verb calls the Gate. `schema.py` resolves the directory from note type and pillar; the Gate builds the frontmatter.
2. `lint.py` collects every finding; the Gate raises the first error as a `GateError` subclass. The `lint` verb is the same validator without the write.
3. `RestNoteIO` sends the note to Obsidian, which writes the file. With Obsidian closed, Gate writes fail while index reads still work.
4. `server._commit_write` commits the path to the vault's git with dulwich, in process, and adds `commit_sha` to the answer, or `commit_skipped` with the reason.

**Dissolve and materialize.** `dissolve` sends a note to Calliope (`calliope_dissolve_note`), or to Harmonia for entity types such as `Movie` or `WebPage`, then deletes the file. `materialize` reads the stored copy back (`calliope_materialize_note`) and writes it through the Gate. `atom` writes no file: it sends a decision, reversal, tension or pushback to Tartarus (`tartarus_emit`). All three go through `HADES_URL` with `HADES_TOKEN`.

**Governance is data.** Types, tags, routes, write modes and directory protection come from the YAML file at `VAULT_MCP_SCHEMA`. The source is `vault-mcp.schema.yml` at the root of the `forge` repo; the service reads the copy in the Windows `Forge` directory, and editing one does not change the other.

**Configuration** is read from the environment by the module that uses it; `docs/operations.md` has the table. `settings.py` serves only `heartbeat.py`, and nothing starts the heartbeat, so its host and port are not the server's.

## Traps

- **Add a verb in three places.** Write it in a `verbs_*.py` module; list a new module in `_VERB_MODULES` in `server.py`, or it never registers; raise `EXPECTED_VERB_COUNT` in `tests/test_server.py`. That file also caps the total length of all tool descriptions, because every session pays for them.
- **Types in a verb's signature are evaluated at registration.** Moving such an import under `TYPE_CHECKING` breaks the server at import, and ruff suggests that move. Keep the import used at runtime instead, as `subscribe_base` does with `isinstance(ctx, Context)`. The `runtime-evaluated-decorators` setting in `pyproject.toml` does not help, because `ruff.toml` overrides that table.
- **Importing `vault_mcp.server` needs a vault.** The path resolves at import, from `VAULT_MCP_PATH`, `OBSIDIAN_VAULT_PATH` or a parent holding `.obsidian/`. `tests/conftest.py` sets it to the mini-vault.
- **Verb modules reach singletons as `server._get_gate()`,** never by importing the function, so tests can replace them.
- **Four write verbs skip the Gate:** `patch_note`, `append_note`, `set_field` and `periodic_append` go straight to the REST API. Nothing validates them or commits them; the periodic sweep picks the change up.
- **A Gate commit is not a push.** Only the sweep pushes, and only when it committed something itself, so Gate commits wait for the next sweep that finds an uncommitted change. The sweep merges origin first and withholds the push on a conflict. `VAULT_MCP_GIT_COMMIT` and `VAULT_MCP_GIT_PUSH` are both off by default.
- **Without `HADES_URL`, typed writes fall back to phdb's HTTP routes, which are retired.** `materialize` with `table="plans"` takes that path even when `HADES_URL` is set.
- **A local server with `HADES_URL` in its environment writes to production Calliope.** Sessions on rob02 can inherit that variable. After the first index use, a thread re-dissolves changed plans every 15 minutes; set `VAULT_MCP_PLAN_RECONCILE=0`, as the Windows service does, or unset `HADES_URL`.
- **`dissolve_sweep` and `dissolve` delete vault files.** The sweep is a dry run unless you pass `dry_run=False` and `confirm="DISSOLVE"`.
- **Tests run offline and fail loudly.** Sockets are blocked unless a test carries `allow_network`, warnings are errors, and unknown markers fail. A `Fake*` or `Stub*` class outside `tests/substrate/` fails the gate; `TapeRESTClient` there refuses any call its tape does not hold.
- **The Bases formula timeout needs the `regex` package.** The stdlib `re` holds the GIL while it matches, so no timeout can stop it.
- **`just bump` fails here.** It looks for `[tool.hatch.version]`; the version is the static `version` in `pyproject.toml`.
- **`ruff.toml` and `rules/sast/` are generated** by foundry-tools, and CI runs its own embedded copy, so a hand edit changes no check and fails `fleet:ci-config-current`. Ruff ignores `[tool.ruff]` in `pyproject.toml` while `ruff.toml` exists.
- **`GEMINI.md`, `CONTRIBUTING.md` and `specs/` describe earlier designs.** `docs/architecture.md`, `docs/operations.md` and `docs/reference.md` are closer; check them against the code.
- **Fixtures are synthetic.** Never commit real vault content or personal data to `tests/fixtures/`.

## Related repos

- `calliope`, `harmonia`, `tartarus`: the stars that receive dissolved notes, entities and atoms. A changed verb there breaks `hades_client.py`.
- `hades`: the gateway those calls go through.
- `forge`: holds `vault-mcp.schema.yml`.
