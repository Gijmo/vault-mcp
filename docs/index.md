# vault-mcp

`vault-mcp` is an MCP server (the `mcp` Python SDK's `MCPServer`) that gives an AI assistant query and governed-write access to an Obsidian-compatible vault. Reads come from a TTL-cached index over frontmatter, filenames and the wikilink graph, plus an optional bridge to Obsidian's Local REST API. Governed writes (`write_note`, `delete`, `move_note`, `materialize` and the compute verbs) pass through the **Convention Gate**, which generates compliant frontmatter, checks tags against a closed glossary, routes the note to the schema-resolved directory, enforces per-directory write protection and stamps provenance before anything reaches disk. A few direct-edit verbs bypass it; see [Write protections](security/write-protections.md#writes-that-skip-the-gate).

No LLM runs inside the process. Synthesis-shaped features (compute rollups, materialized notes) are pure template substitution over a payload produced elsewhere.

## Where it runs

| Item | Value |
|:---|:---|
| Catalog entity | `Component` `vault-mcp`, type `library`, lifecycle `experimental`, owner `group:default/rob` |
| Process | Python 3.14, console script `vault-mcp` (entry `vault_mcp.server:main`) |
| Transports | `stdio` (default), `sse`, `streamable-http` (default port `8100`) |
| Deployment | The NSSM service `vault-mcp` on the Windows workstation `hephaestus`, beside the vault. The repo ships no Dockerfile, and `flux` has no manifest for it. See [Operations](operations.md#deploy-path) |
| Cluster link | None. In `flux`, `prime/hades-config.yaml` only lists `vault-mcp` among the stars whose verbs Hades treats as personal history |

## Who calls it and what it calls

- **Callers:** MCP clients (Claude Code, Claude Desktop), over streamable HTTP to the running service or over stdio to a process of their own.
- **Obsidian Local REST API:** `rest_client.py` calls it over loopback HTTP for the `[REST-backed]` verbs and for the Gate's note I/O.
- **Hades gateway:** `hades_client.py` makes MCP-over-HTTP calls when `HADES_URL` is set. `dissolve`, `materialize` and `plan_freshness` use Calliope (entity notes go to Harmonia); `atom` goes to Tartarus.
- **phdb:** when `HADES_URL` is unset, `phdb_client.py` falls back to phdb's HTTP routes at `PHDB_HTTP_URL`. Those routes are retired, so `dissolve`, `materialize` and `atom` need `HADES_URL`.
- **Vault git repo:** `gitops.py` commits Gate writes in-process with dulwich; a periodic sweep commits everything else and can push.

## Quickstart

```bash
git clone https://git.notusmi.com/rob/vault-mcp.git
cd vault-mcp
uv venv && uv pip install -e ".[dev]"

export VAULT_MCP_PATH=/path/to/vault       # optional when the package sits inside the vault
export VAULT_MCP_SCHEMA=/path/to/vault-mcp.schema.yml   # needed for write verbs
uv run vault-mcp
```

Run one read-only verb from the shell without an MCP client:

```bash
uv run vault-mcp-cli --tool read_note --json '{"stem_or_path": "AGENTS"}'
```

Next: [Fresh start](fresh-start.md), [Client setup](configuration.md), [Architecture](architecture.md).
