# Operations

## Deploy path

Merging deploys nothing: the repo has no container build and `flux` has no manifest for it. The server is the NSSM service `vault-mcp` on the Windows workstation `hephaestus`, beside the vault and the Obsidian instance that hosts the REST plugin. It runs `uv run --extra kafka python server.py --transport streamable-http --port 8100` from the Windows clone `Forge\Outputs\vault-mcp` in the user's profile, and answers at `http://127.0.0.1:8100/mcp`.

To deploy a change, pull that clone and restart the service. `git log -1` there says which commit is running.

Start one by hand:

```bash
vault-mcp                                            # stdio
vault-mcp --transport streamable-http --host 0.0.0.0 --port 8100
```

## Configuration

Unset variables take the default shown. The startup line on stderr prints the resolved vault, TTL, watch and REST state.

| Variable | Default | Effect |
|:---|:---|:---|
| `VAULT_MCP_PATH` | walk up from the installed package to a directory holding `.obsidian/` | Vault root. `OBSIDIAN_VAULT_PATH` is the fallback |
| `VAULT_MCP_SCHEMA` | none | Path to `vault-mcp.schema.yml`. Required by every Gate write |
| `VAULT_MCP_TEMPLATES` | none | Directory of compute templates |
| `VAULT_MCP_TTL_SECONDS` | `300` | Index TTL |
| `VAULT_MCP_WATCH` | `1` | `0` disables the filesystem watcher |
| `VAULT_MCP_REST_DISABLE` | `0` | `1` disables the REST bridge |
| `VAULT_MCP_REST_URL` | `http://127.0.0.1:27123` | Obsidian Local REST API |
| `VAULT_MCP_REST_KEY_PATH` | empty | File holding the REST API key |
| `VAULT_MCP_REST_KEY` | empty | Key injected directly; wins over the path |
| `VAULT_MCP_MATERIALIZE_LINT` | `1` | `0` skips lint on compute writes |
| `VAULT_MCP_HOST` | `127.0.0.1` | Bind host for HTTP transports |
| `PORT` | `8100` | Bind port for HTTP transports |
| `VAULT_MCP_GIT_COMMIT` | `0` | `1` commits every Gate write and runs the sweep |
| `VAULT_MCP_GIT_PUSH` | `0` | `1` lets the sweep push. It pushes only when it committed something itself, so a Gate commit waits for a sweep that finds another change |
| `VAULT_MCP_GIT_SWEEP_SECONDS` | `3600` | Interval of the sweep that commits the whole tree, and with push on, merges origin and pushes |
| `VAULT_MCP_GIT_AUTHOR_NAME`, `VAULT_MCP_GIT_AUTHOR_EMAIL` | bot identity | Commit author |
| `HADES_URL`, `HADES_TOKEN` | empty | Hades gateway for `dissolve`, `materialize`, `atom` and plan freshness. Unset falls back to phdb's retired HTTP routes, so those verbs fail |
| `PHDB_HTTP_URL` | `http://localhost:8101` | phdb fallback target (routes retired). `materialize` with `table="plans"` uses it even when `HADES_URL` is set |
| `VAULT_MCP_PLAN_RECONCILE` | on | `0`/`false`/`no`/`off` stops the plan reconcile loop |
| `VAULT_MCP_PLAN_RECONCILE_SECONDS` | `900` | Reconcile interval. The loop starts on first index use, and only when `HADES_URL` is set |

`settings.py` defines a pydantic `Settings` (log level, OTLP endpoint, Kafka bootstrap, heartbeat topic, host, port) under the same prefix. Only `heartbeat.py` uses it, and nothing starts the heartbeat. The server reads `os.environ` directly, so the table above is the effective surface.

## Secrets

Names only. Values never go in this repo.

| Name | Where it comes from |
|:---|:---|
| Obsidian REST API key | `VAULT_MCP_REST_KEY` or the file at `VAULT_MCP_REST_KEY_PATH` |
| Hades bearer token | `HADES_TOKEN` |

## Health and metrics

`health.py` defines the `{live, ready, metrics}` contract, but `current_health` is a static body today. The HTTP transports expose no `/healthz` route. Use the `rest_health` verb to probe the Obsidian bridge, and `vault_stats` for index state.

## Logs

Everything goes to stderr through `logging`. Run the process under a supervisor that captures stderr.

## Failure modes

| Symptom | Cause | Action |
|:---|:---|:---|
| Write verbs answer `schema_unavailable` | `VAULT_MCP_SCHEMA` unset or unreadable | Set it to a valid schema file |
| `Could not locate an Obsidian vault` at start | No `VAULT_MCP_PATH` and no `.obsidian/` above the installed package | Set `VAULT_MCP_PATH` |
| `[REST-backed]` verbs return an error envelope | Obsidian closed or plugin off | Start Obsidian; check `rest_health`. The client backs off 30 s, 5 min, then 30 min |
| Results look stale | Watcher off or TTL not elapsed | Call `reindex`, or set `VAULT_MCP_WATCH=1` |
| Write refused with `rejected` and a protection or write-mode message | Directory protection or write mode in the schema | Use the verb the message names (`materialize`, `atom`) or leave the note alone |
| `dissolve`, `materialize` or `atom` fail with `phdb unreachable` | `HADES_URL` unset, so the call went to phdb's retired routes | Set `HADES_URL` and `HADES_TOKEN` |
| The same verbs fail with `hades unreachable at …` or `hades HTTP …` | `HADES_URL` stale, or the token rejected | Check `HADES_URL` and `HADES_TOKEN` |
| Plan reconcile backs off | Hades refused auth | The delay doubles per refusal up to a cap; fix the token |
| Git sweep withholds its push | Merge conflict with origin | The tree is left untouched; resolve in the vault repo |
