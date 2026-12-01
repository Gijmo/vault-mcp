# vault-mcp

`vault-mcp` is a FastMCP server that gives an AI assistant query and governed-write access to an Obsidian-compatible vault. Reads come from a TTL-cached index over frontmatter, filenames and the wikilink graph, plus an optional bridge to Obsidian's Local REST API. Every write passes through the **Convention Gate**, which generates compliant frontmatter, checks tags against a closed glossary, routes the note to the schema-resolved directory, enforces per-directory write protection and stamps provenance before anything reaches disk.

No LLM runs inside the process. Synthesis-shaped features (compute rollups, materialized notes) are pure template substitution over a payload produced elsewhere.

## Where it runs

| Item | Value |
|:---|:---|
| Catalog entity | `Component` `vault-mcp`, type `library`, lifecycle `experimental`, owner `group:default/rob` |
| Process | Python 3.14, console script `vault-mcp` (entry `vault_mcp.server:main`) |
| Transports | `stdio` (default), `sse`, `streamable-http` (default port `8100`) |
| Deployment | A plain process beside the vault. The repo ships no Dockerfile and no `star.toml`, and `foundry/flux` has no manifest for it |
| Cluster link | The Hades gateway lists it as an upstream with no verb prefix (`prime/star-hades.yaml`) |

`CLAUDE-INIT.md` describes the live process as an NSSM service on `nas01` that runs `python server.py`. That claim cannot be verified from this repo: the root `server.py` is a shim that calls `vault_mcp.server.main`.

## Who calls it and what it calls

- **Callers:** MCP clients (Claude Code, Claude Desktop) over stdio, and the Hades gateway over streamable HTTP.
- **Obsidian Local REST API:** `rest_client.py` calls it over loopback HTTP for the `[REST-backed]` verbs and for the Gate's note I/O.
- **Hades gateway:** `hades_client.py` makes MCP-over-HTTP calls for the typed writes `dissolve`, `materialize` and `atom` use, when `HADES_URL` is set.
- **phdb:** when `HADES_URL` is unset, `phdb_client.py` falls back to POSTing phdb's `PHDB_HTTP_URL` routes (`/emit`, `/write/entity`, `/write/document`).
- **Vault git repo:** `gitops.py` commits Gate writes in-process with dulwich, and optionally pushes.

## Quickstart

```bash
git clone https://git.notusmi.com/rob/vault-mcp.git
cd vault-mcp
uv venv && uv pip install -e ".[dev]"

export VAULT_MCP_PATH=/path/to/vault       # or let it walk up from cwd to find .obsidian/
export VAULT_MCP_SCHEMA=/path/to/vault-mcp.schema.yml   # needed for write verbs
uv run vault-mcp
```

Run one read-only verb from the shell without an MCP client:

```bash
uv run vault-mcp-cli --tool read_note --json '{"stem_or_path": "AGENTS"}'
```

Next: [Fresh start](fresh-start.md), [Client setup](configuration.md), [Architecture](architecture.md).
