# Convention Gate — write-protection / deny surface

Security model for the vault-mcp Convention Gate. The Gate is the governed write
path over an Obsidian-compatible vault; this document enumerates every
rule that **denies or constrains** a Gate write, its trigger, and the caller-facing
error. It is the MSL-applicability + obligations record for the deny surface.

## Threat model (scope)

The Gate is a deterministic, local, single-user write API. Over HTTP the server
binds `127.0.0.1` unless `VAULT_MCP_HOST` or `--host` says otherwise, with no
authentication, and it reaches Obsidian's REST API on loopback. The protections
below are **integrity / governance** controls — they prevent an automated
caller (an AI agent) from corrupting vault structure, overwriting human-authored
content, or writing records that belong in the database rather than the vault.
They are not authentication controls; the trust boundary is "any caller that can
invoke the Gate is already inside the user's machine."

## Writes that skip the Gate

`patch_note`, `append_note`, `set_field` and `periodic_append` call the Obsidian
REST API directly, and `write_base` writes the file itself after checking the Base
config. None of the rules below apply to them.

## Deny rules

A refused write answers `{"ok": false, "error": "rejected", "detail": <message>}`.
On an update, a finding on a field the update did not touch is a warning, not an
error. `VAULT_MCP_MATERIALIZE_LINT=0` skips the linter for COMPUTE-mode creates.

| Control | Trigger | Caller-facing error | Source |
|---|---|---|---|
| **Write-mode: pure-DB** | create of a `@type` whose `write_mode: pure-DB` (AI-observed atoms, Conversation, Event) | "{type} is pure-DB; use atom emit or phdb directly, not a vault write" | `_check_write_mode` (#126) |
| **Write-mode: materialize-only** | agent-create (mode ≠ COMPUTE) of a `materialize-only` type (Handoff, Task, Plan, consumed-media) | "{type} is materialize-only; use the materialize verb, not agent-create" | `_check_write_mode` (#125) |
| **Directory write-protection: fully-immutable** | any write into a `fully-immutable` directory (the live schema declares none) | schema-supplied error | `check_protection` |
| **body-immutable** | body-touching write into a `body-immutable` directory (Records, Artifacts) | schema-supplied error | `check_protection` |
| **compute-only** | non-COMPUTE write into a `compute-only` directory (Atlas, except `Atlas/Audits`) | schema-supplied error | `check_protection` |
| **voice-only** | non-human write into a `voice-only` directory (Tao / Hammer / Diuniverse / Garden) | schema-supplied error | `check_protection` |
| **Provenance body-protection** | AI body edit to a note whose `author_type` is human/external (metadata-only OK; Outputs/ Article exception) | "human/external-authored; AI may edit metadata only" | `update_note` (#128) |
| **Non-pillar guard** | write into a directory listed in the schema's `forbidden_dirs` (`attachments`, `.obsidian`, `.trash`) | "writes are not allowed in non-pillar directory {dir}" | `_check_directory` (#133) |
| **Required / value enforcement** | missing required field, off-vocabulary value, bad format, invalid status | field-and-type-specific `FieldError` | `_check_required_frontmatter`, `_check_status`, `_check_type_rules` |
| **Body rules** | bare `<placeholder>`, non-empty consumed-media body, literal template fence | `BodyError` | `_check_body` |
| **Link resolution** | `prev`/`next` that does not resolve to an existing note | `LinkError` | `_check_links` |
| **Unknown tag** | tag outside the closed glossary | `TagError` (with nearest-match hint) | `_check_tags` |
| **Filename** | numeric folder prefix, or ` -- ` in the filename | `FilenameError` | `_check_filename` |

## Advisory (non-blocking) signals

Surfaced in `WriteResult.warnings`, never block the write: reserved-tag use by an
agent (#todo/#starred/…), and missing recommended links (`isBasedOn`, `up:`).

## Writes to other stores

Four verbs write outside the vault. Each calls a Hades verb with `HADES_TOKEN`; vault-mcp
opens no database itself.

| Verb | What it writes | Discipline | Source |
|---|---|---|---|
| `atom` | one session event per AI-observed atom (decision / reversal / tension / pushback), through `tartarus_emit` | per-type payload contract validated; **unknown fields rejected** (typo guard) | `phdb_client.py` |
| `dissolve` | the note, through `calliope_dissolve_note`, or `harmonia_write_entity_typed` for entity types | the vault file is deleted only after every write answers `ok` | `lifecycle_verbs.py` |
| `dissolve_sweep` | every note in a dissolvable pillar, as `dissolve` does | dry run unless `dry_run=False` and `confirm="DISSOLVE"` | `carve.py`, `carve_policy.py` |
| `plan_freshness` | changed master-plans, through `calliope_dissolve_note` | reports only unless `refresh=True`; never deletes the file. The background reconcile loop runs it with `refresh=True` | `plan_freshness.py`, `plan_reconcile.py` |

When the far side cannot be reached, `atom` answers `phdb_unavailable` whichever store was
dialed, and the other verbs return the failure. The rest of the server is unaffected.

## Obligations / notes

- All deny rules are deterministic and unit-tested against single-file fixtures
  (`tests/test_gate.py`); no live Obsidian instance is required.
- The `write_mode` and directory-protection vocabularies are schema-driven
  (`vault-mcp.schema.yml`), so the policy is auditable as config, not buried in code.
- COMPUTE mode is the sole bypass for materialize-only — it is reachable only via
  the Compute Receiver / materialize verb, not the agent create path.
- The writes to other stores are unit-tested with injected posters and transports, never
  a live Hades (`tests/test_phdb_client.py`, `tests/test_hades_client.py`).
