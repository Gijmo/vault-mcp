# Client setup

## Environment variables

The full table is in [Operations](operations.md#configuration). Set `VAULT_MCP_PATH` and, for write verbs, `VAULT_MCP_SCHEMA` in the client's `env` block.

## MCP server setup

### Claude Code

Add to your project's `.claude/settings.json`:

```json
{
  "mcpServers": {
    "vault-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/vault-mcp", "run", "vault-mcp"],
      "env": {"VAULT_MCP_PATH": "/path/to/vault"}
    }
  }
}
```

### Claude Desktop

Add to your Claude Desktop config (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "vault-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/vault-mcp", "run", "vault-mcp"],
      "env": {"VAULT_MCP_PATH": "/path/to/vault"}
    }
  }
}
```
