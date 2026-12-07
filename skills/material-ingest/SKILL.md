---
name: material-ingest
description: Ingest historical or new documents, record provenance, and propose durable knowledge updates.
---
# Material Ingest
1. Read workspace purpose and index.
2. Use only user-designated paths and approved connectors.
3. Run `wbo scan` to record hashes and duplicate candidates; this does not interpret content.
4. Use the pinned Knowledge Compiler for extraction; consult upstream CLI help for exact flags.
5. Inspect tables and embedded assets when material.
6. Create source notes with original path, hash, source/retrieval dates, scope, and limitations.
7. Separate facts, calculations, inferences, and unknowns. AI-authored notes are not independently verified.
8. Propose updates; preserve originals and history. Validate before finishing.
