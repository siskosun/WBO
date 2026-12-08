---
name: material-ingest
description: Register local files or explicit Feishu Docx and document Wiki links in a WBO workspace, preserve source versions, and create source-linked notes.
metadata:
  version: "1.4.0"
  min_wbo_version: "0.3.2"
---
# Material Ingest

## Feishu document registration

When the user asks to register a Feishu Docx link or a Wiki link to a cloud document, resolve the private WBO workspace and use [the Feishu registration helper](scripts/register_feishu.py). Run it with the Python environment that runs WBO. Replace the link and workspace placeholders with the supplied values.

```text
python "<workspace>/skills/material-ingest/scripts/register_feishu.py" --doc "<Feishu URL>" -w "<workspace>"
```

The helper reads the whole document through `lark-cli` in the authorized user identity, then registers a local Markdown snapshot. Use its JSON receipt to report the `source_id`, `source_sha256`, `material_path`, Feishu revision and capture path. Keep the workspace private. If the CLI reports a read or access failure, surface the error and the missing access. A read-only summarization request uses the Feishu reader directly and leaves registration for explicit ingestion requests.

Run wbo review list after a source update. Use the registered material path if the user also asks for source-linked notes. For Feishu Sheets, Base, or separately linked assets, select their own authorized export workflow and ingest the exported files.

## Local material ingestion

1. Resolve the workspace. Read purpose.md and index.md.
2. Use only source paths explicitly supplied by the user or approved connectors.
3. Run wbo scan to record new, modified, removed, and duplicate source candidates.
4. Run wbo ingest <source-path> or wbo ingest --pending. WBO preserves versioned originals under materials/ and separate versioned extractions under raw/. Plain-text sources are copied verbatim into raw/. Install with the extract extra for PDF and Office support.
5. Record the returned material_path, source_id and source_sha256. For a historical version, use --historical. Run wbo review list after ingestion; never silently rebind existing claims to the new source. Only the human may resolve a pending review. Inspect extracted tables and embedded assets when they materially affect interpretation.
6. Search the existing wiki before creating new notes. Use wbo search for workspace assets and wbo query for the Knowledge Compiler wiki.
7. Create a draft source note with wbo note new "<title>" --type source-summary --source "<material_path>". Then fill the note with a concise synthesis, source-supported facts, relevant tables, limitations, and unresolved questions.
8. Update relevant entity, concept, pattern, method, decision, or synthesis notes only when the source materially changes them. Link notes and update indexes.
9. Distinguish source statements, calculations, inferences, and unknowns. An AI-authored note is not independently verified.
10. Run wbo validate and wbo lint. Append a dated entry to log.md. Preserve originals and historical conclusions.

A hash proves file identity, not truth or completeness. Never upload raw company materials, credentials, personal data, or restricted information to the public WBO repository. A date mentioned in a document does not prove an event occurred.
