# Reference

The server registers 49 MCP verbs. Descriptions below paraphrase each verb's registered description; call `tools/list` for the authoritative schema.

## Read and query

| Verb | Purpose |
|:---|:---|
| `find_notes_by_frontmatter` | Notes whose frontmatter matches every `key=value` |
| `find_by_filename` | Glob over filename stems |
| `recent_edits` | Notes modified since an ISO-8601 date |
| `read_note` | Frontmatter, body and resolved links for one note |
| `reindex` | Force a full index rebuild |
| `backlinks_to` | Notes linking to a stem by wikilink or `up:` |
| `outbound_links` | Wikilinks in one note, resolved |
| `find_orphans` | Notes with no inbound link and no `up:` |
| `find_dangling_links` | Links pointing at missing notes |
| `tag_glossary_check` | Body tags outside the closed glossary |
| `all_tags` | Every tag with counts, from the index |
| `vault_stats` | Counts by `@type`, top tags, edit volume, last rebuild |

## Obsidian REST bridge

| Verb | Purpose |
|:---|:---|
| `rest_health` | Probe the Local REST API |
| `active_note` | The note in the active pane, buffer included |
| `periodic_note` | Daily to yearly note for a date |
| `unsaved_buffer` | A note's editor buffer, unsaved edits included |
| `patch_note` | Edit one heading, block or frontmatter field in place |
| `append_note` | Append markdown to a note |
| `set_field` | Set one frontmatter field |
| `periodic_append` | Append to a periodic note, creating it |
| `obsidian_search` | Obsidian's own search, query passed verbatim |
| `execute_command` | Run an allowlisted Obsidian command |
| `jsonlogic_search` | JsonLogic query over path, frontmatter, tags, stat |
| `vault_tags` | Tags with counts from Obsidian's live index |
| `list_directory` | Filenames and subdirectories of a directory |
| `open_in_obsidian` | Open a file in the editor UI |
| `document_map` | PATCH-targetable structure of a note |

## Bases

| Verb | Purpose |
|:---|:---|
| `parse_base` | Read Bases blocks in a file as structure |
| `execute_base` | Run a Base query against the index |
| `write_base` | Write or replace an inline Base block, validated first |
| `validate_base_tool` | Check a Base config without writing |
| `subscribe_base`, `unsubscribe_base` | Push `notifications/bases/update` when a result set changes |

## Convention Gate

| Verb | Purpose |
|:---|:---|
| `write_note` | Create or update a note through the Gate. Parameters: `title`, `note_type`, `pillar`, `body`, `tags`, `fields`, `actor`, `mode` (default `upsert`), `commit_message` |
| `delete` | Move a note to `.trash/` through the Gate |
| `move_note` | Move a note, content intact. Does not rewrite backlinks |
| `lint` | Dry-run the validator and return every finding |
| `list_types`, `list_tags`, `list_keys` | Schema introspection |
| `query` | A note type's authoring contract |
| `audit` | Scan a directory for schema drift; `resolve=True` heals the deterministic cases |

## Lifecycle and compute

| Verb | Purpose |
|:---|:---|
| `dissolve` | Send one note to Calliope (Harmonia for entity types) and delete the original |
| `dissolve_sweep` | Bulk carve under the scope policy; dry run by default |
| `materialize` | Rehydrate a dissolved row into a Gate note |
| `compute_receive` | Render a compute payload through a named template and write it |
| `compute_receiver` | Write a compute result with `mode=COMPUTE` |
| `atom` | Record an AI-observed decision, reversal, tension or pushback |
| `plan_freshness` | Report drift between vault master-plans and Calliope copies |

## CLI

| Command | Flags |
|:---|:---|
| `vault-mcp` | `--transport {stdio,sse,streamable-http}`, `--host`, `--port` |
| `vault-mcp-cli` | `--tool <name>`, `--json '<args>'`; the read and REST verbs listed in `cli.py`, no note writes |

Environment variables are listed in [Operations](operations.md). The protection vocabulary is in [Write protections](security/write-protections.md).
