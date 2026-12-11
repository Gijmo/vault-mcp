# Architecture

## Shape

```mermaid
graph TD
    client[MCP client] --> server[server.py MCPServer]
    server --> vq[verbs_query]
    server --> vr[verbs_rest]
    server --> vb[verbs_bases]
    server --> vw[verbs_write]
    server --> vc[verbs_compute / verbs_dissolve / verbs_plan]
    vq --> index[index.py + parsers.py]
    watcher[watcher.py] --> index
    vw --> gate[gate.py Convention Gate]
    vc --> gate
    gate --> schema[schema.py external YAML]
    gate --> lint[lint.py]
    gate --> rest[rest_client.py]
    vw --> git[gitops.py]
    vc --> git
    vc --> hades[hades_client.py]
    vc --> phdb[phdb_client.py]
    phdb --> hades
```

`server.py` builds the `MCPServer` instance (the `mcp` SDK), resolves config from the environment, and owns the lazy singletons (index, Gate, git committer). The `verbs_*.py` modules are registration modules: each defines its `@mcp.tool()` functions and reaches back into `server` by module reference, so tests can monkeypatch the singletons.

## Packages

All code lives in `src/vault_mcp/`.

| Group | Modules | Role |
|:---|:---|:---|
| Entry | `server.py`, `cli.py`, root `server.py` | MCP entry, `vault-mcp-cli` smoke runner, and a shim that calls `vault_mcp.server.main` |
| Read side | `index.py`, `index_governance.py`, `index_links.py`, `index_queries.py`, `parsers.py`, `watcher.py` | TTL-cached index of frontmatter, filenames and links; a watchdog observer invalidates only the changed file's entries |
| REST bridge | `rest_client.py`, `patch_confirm.py` | `httpx` client for the Obsidian Local REST API with a uniform `ok`/`data`/`error` envelope and backoff; checks that a PATCH landed |
| Bases | `bases.py`, `bases_parser.py`, `bases_eval.py`, `bases_exec.py`, `bases_io.py`, `bases_model.py`, `verbs_bases.py`, `subscriptions.py` | Obsidian Bases parser, restricted formula evaluator, writer and live subscriptions |
| Gate | `gate.py`, `gate_frontmatter.py`, `gate_writer.py`, `gate_auditor.py`, `lint.py`, `schema.py`, `schema_types.py`, `provenance.py` | The governed write path and its collect-all validator |
| Lifecycle | `lifecycle.py`, `lifecycle_verbs.py`, `translator.py`, `compute.py`, `carve.py`, `carve_policy.py` | `materialize`, `dissolve`, and the Compute Receiver |
| Plan freshness | `plan_freshness.py`, `plan_reconcile.py`, `verbs_plan.py` | Detects vault master-plans that drifted from their Calliope copies and re-dissolves them on a schedule |
| Outbound | `hades_client.py`, `phdb_client.py`, `gitops.py` | MCP-over-HTTP to Hades, HTTP to phdb, in-process git |
| Ops | `health.py`, `heartbeat.py`, `settings.py` | `{live, ready, metrics}` state, a Kafka heartbeat publisher and its pydantic settings. Nothing starts the heartbeat |

## Data flow: a governed write

```mermaid
sequenceDiagram
    participant C as Client
    participant V as verbs_write
    participant G as Gate
    participant S as Schema
    participant O as Obsidian REST
    participant Git as gitops
    C->>V: write_note(title, note_type, body, fields)
    V->>G: write
    G->>S: route, tags, field rules, protection
    G->>G: lint.collect all findings
    G->>O: put / patch note
    G-->>V: WriteResult (path, warnings)
    V->>Git: commit the path (server._commit_write)
    V-->>C: result with commit_sha or commit_skipped
```

Validation is collect-all: `lint.py` returns every `Finding` without raising, and the Gate raises the first as a `GateError` subclass (`TagError`, `FieldError`, `ProtectionError`, `BodyError`, `LinkError`, `WriteModeError`, `FilenameError`, `MoveVerifyError`). The `lint` verb exposes the same validator as a dry run.

Five write verbs do not take this path, so nothing validates them against the schema or commits them: `patch_note`, `append_note`, `set_field` and `periodic_append` call the REST API directly, and `write_base` writes the file itself. The periodic git sweep picks their changes up when commits are enabled.

## Stores and identity

| Item | Detail |
|:---|:---|
| Vault | Markdown files on disk, read directly; written through Obsidian's REST API |
| Index | In memory, rebuilt on TTL expiry (`VAULT_MCP_TTL_SECONDS`) or by the `reindex` verb |
| Vault git | The committer is the sole AI writer to the vault repo; commits use a bot identity |
| Calliope, Harmonia, Tartarus | Reached through Hades; vault-mcp never opens their databases |
| CNPG, Redis, SeaweedFS | Not used |
| SPIFFE id, ServiceAccount | None: the process is not a pod |
| Redpanda | Not used: `heartbeat.py` can publish to `vault-mcp._ops.heartbeat`, but nothing calls `start_heartbeat` |

## Design decisions visible in the code

- **Governance is data.** Filing rules, tag glossary, write modes and protections come from the YAML at `VAULT_MCP_SCHEMA`. Without it, the Gate raises `SchemaConfigError` rather than write ungoverned.
- **Write modes.** `pure-DB` types are refused (use `atom`), `materialize-only` types need the `materialize` verb or COMPUTE mode, and directories can be `fully-immutable`, `body-immutable`, `compute-only` or `voice-only`. See [Write protections](security/write-protections.md).
- **Formula safety.** The Bases evaluator is a restricted AST evaluator with a regex timeout (the `regex` package, since stdlib `re` holds the GIL) and a nesting depth limit.
- **Git in-process.** `gitops.py` uses dulwich instead of spawning `git`, so identity is explicit and there is no `safe.directory` relaxation.
- **Secure bind default.** HTTP transports bind `127.0.0.1` unless `VAULT_MCP_HOST` says otherwise.
