# Operations

## Deploy path

`foundry/flux` has no manifest for vault-mcp and the repo has no container build. The server runs as a process beside the vault and the Obsidian instance that hosts the REST plugin. The cluster only knows about it as a Hades upstream (`prime/star-hades.yaml`, entry `vault-mcp`, `verb_prefix: null`).

Start it:

```bash
vault-mcp                                            # stdio
vault-mcp --transport streamable-http --host 0.0.0.0 --port 8100
```

## Configuration

Unset variables take the default shown. The startup line on stderr prints the resolved vault, TTL, watch and REST state.

| Variable | Default | Effect |
|:---|:---|:---|
| `VAULT_MCP_PATH` | walk up from cwd to `.obsidian/` | Vault root. `OBSIDIAN_VAULT_PATH` is the fallback |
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
| `VAULT_MCP_GIT_PUSH` | `0` | `1` pushes after commit |
| `VAULT_MCP_GIT_SWEEP_SECONDS` | `3600` | Interval of the commit-and-merge sweep |
| `VAULT_MCP_GIT_AUTHOR_NAME`, `VAULT_MCP_GIT_AUTHOR_EMAIL` | bot identity | Commit author |
| `HADES_URL`, `HADES_TOKEN` | empty | Hades gateway for typed writes. Unset falls back to phdb HTTP |
| `PHDB_HTTP_URL` | `http://localhost:8101` | phdb fallback target |
| `VAULT_MCP_PLAN_RECONCILE` | on | `0`/`false`/`no`/`off` stops the plan reconcile loop |
| `VAULT_MCP_PLAN_RECONCILE_SECONDS` | module default | Reconcile interval. The loop only starts when `HADES_URL` is set |

`settings.py` defines a pydantic `Settings` (log level, OTLP endpoint, Kafka bootstrap, heartbeat topic, host, port) under the same prefix. The verbs read `os.environ` directly, so the table above is the effective surface.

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
| Write verbs raise `SchemaConfigError` | `VAULT_MCP_SCHEMA` unset or unreadable | Set it to a valid schema file |
| `Could not locate an Obsidian vault` at start | No `VAULT_MCP_PATH` and no `.obsidian/` above cwd | Set `VAULT_MCP_PATH` |
| `[REST-backed]` verbs return an error envelope | Obsidian closed or plugin off | Start Obsidian; check `rest_health`. The client backs off 30 s, 5 min, then 30 min |
| Results look stale | Watcher off or TTL not elapsed | Call `reindex`, or set `VAULT_MCP_WATCH=1` |
| Write refused with `ProtectionError` or `WriteModeError` | Directory protection or write mode in the schema | Use the verb the message names (`materialize`, `atom`) or leave the note alone |
| `dissolve`, `materialize` or `atom` fail with phdb unreachable | `HADES_URL` stale or token rejected | Check `HADES_URL` and `HADES_TOKEN`; the error names the URL dialed |
| Plan reconcile backs off | Hades refused auth | The delay doubles per refusal up to a cap; fix the token |
| Git sweep withholds its push | Merge conflict with origin | The tree is left untouched; resolve in the vault repo |
