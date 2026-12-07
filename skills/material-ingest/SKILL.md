---
name: material-ingest
description: Ingest historical or new documents into a WBO workspace, preserve provenance, and compile source-linked knowledge.
metadata:
  version: "1.1.0"
---
# Material Ingest

1. Resolve the workspace. Read purpose.md and index.md.
2. Use only source paths explicitly supplied by the user or approved connectors.
3. Run wbo scan to record new, modified, removed, and duplicate source candidates.
4. Run wbo ingest <source-path> to copy plain text or extract Office/PDF material into raw/. Install WBO with the extract extra for PDF and Office support.
5. Inspect extracted tables and embedded assets when they materially affect interpretation.
6. Search the existing wiki before creating new notes. Use wbo search for workspace assets and wbo query for the Knowledge Compiler wiki.
7. Compile the source into wiki/sources and update relevant entities, concepts, methods, decisions, or synthesis notes. Include source path, SHA-256, source date if known, retrieval date, scope, and extraction limitations.
8. Distinguish source statements, calculations, inferences, and unknowns. An AI-authored note is not independently verified.
9. Update index.md and the relevant subdirectory index when adding durable notes. Append a dated entry to log.md.
10. Run wbo validate and wbo lint. Preserve originals and historical conclusions.

A hash proves file identity, not truth or completeness. Never upload raw company materials, credentials, personal data, or restricted information to the public WBO repository. A date mentioned in a document does not prove an event occurred.
