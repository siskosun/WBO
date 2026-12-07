---
name: material-ingest
description: Ingest historical or new documents into a WBO workspace, preserve provenance, and compile source-linked knowledge.
metadata:
  version: "1.2.0"
---
# Material Ingest

1. Resolve the workspace. Read purpose.md and index.md.
2. Use only source paths explicitly supplied by the user or approved connectors.
3. Run wbo scan to record new, modified, removed, and duplicate source candidates.
4. Run wbo ingest <source-path>. WBO preserves an external original under materials/ and extracts PDF/Office files into raw/. Plain-text sources are copied verbatim into raw/. Install with the extract extra for PDF and Office support.
5. Record the returned material_path and source_sha256. Inspect extracted tables and embedded assets when they materially affect interpretation.
6. Search the existing wiki before creating new notes. Use wbo search for workspace assets and wbo query for the Knowledge Compiler wiki.
7. Create a draft source note with wbo note new "<title>" --type source-summary --source "<material_path>". Then fill the note with a concise synthesis, source-supported facts, relevant tables, limitations, and unresolved questions.
8. Update relevant entity, concept, pattern, method, decision, or synthesis notes only when the source materially changes them. Link notes and update indexes.
9. Distinguish source statements, calculations, inferences, and unknowns. An AI-authored note is not independently verified.
10. Run wbo validate and wbo lint. Append a dated entry to log.md. Preserve originals and historical conclusions.

A hash proves file identity, not truth or completeness. Never upload raw company materials, credentials, personal data, or restricted information to the public WBO repository. A date mentioned in a document does not prove an event occurred.
