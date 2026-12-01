# vault-mcp

MCP server exposing an Obsidian-compatible vault as query + governed-write tools for AI assistants.

Full documentation lives in [docs/](docs/index.md) and renders as the Docs tab of the `vault-mcp` component in Backstage.

## Quickstart

```bash
git clone https://git.notusmi.com/rob/vault-mcp.git
cd vault-mcp
uv venv && uv pip install -e ".[dev]"

export VAULT_MCP_PATH=/path/to/vault
export VAULT_MCP_SCHEMA=/path/to/vault-mcp.schema.yml   # required for write verbs
uv run vault-mcp
```

Smoke-test one read-only verb without an MCP client:

```bash
uv run vault-mcp-cli --tool read_note --json '{"stem_or_path": "AGENTS"}'
```

## Documentation

- [Overview](docs/index.md)
- [Architecture](docs/architecture.md)
- [Operations](docs/operations.md)
- [Reference](docs/reference.md)
- [Development](docs/development.md)

## License

[Apache-2.0](LICENSE)
