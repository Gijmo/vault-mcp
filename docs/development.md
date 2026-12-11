# Development

## Layout

| Path | Contents |
|:---|:---|
| `src/vault_mcp/` | The package |
| `server.py` | Root shim calling `vault_mcp.server.main` |
| `tests/` | pytest suite with synthetic fixtures; `pythonpath = ["src"]` |
| `benchmarks/` | Throwaway benchmark scripts |
| `specs/` | Numbered spec-kit feature specs |
| `rules/sast/` | opengrep taint rules |
| `docs/` | This site |

`CLAUDE-INIT.md` at the repo root is the orientation file sessions load; read it for conventions and gotchas. Where it and the code disagree, trust the code.

## Run the checks locally

```bash
uv sync --all-extras --locked   # or: just sync
uv run pytest                   # full suite
uv run pytest tests/test_gate.py
uv run ruff check src/ tests/
uv run mypy src/ tests/
uv run pyright                  # strict; CI does not run it
just types                      # mypy --strict
```

Ruff runs with `select = ["ALL"]` and an explicit ignore list in `ruff.toml`, a generated copy of CI's rules. Ruff ignores `[tool.ruff]` in `pyproject.toml` while that file exists, and CI uses its own embedded copy, so do not edit either to change a rule. Test fixtures must stay synthetic: never commit real vault content or PII.

## How a change lands

1. Work in a worktree on a branch named for its board item.
2. Commit with the changelog grammar (`feat:`, `fix:`, `docs:` ...). `CHANGELOG.md` is derived by git-cliff, so do not edit it.
3. Push. The door grades the head's lanes on the cluster; the commit and push hooks run nothing. `repo_ci_logs` reads the result.
4. Open the pull with `git_pr`. It lands on green as a merge commit; squash is not allowed.
