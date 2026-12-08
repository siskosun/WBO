---
name: test-case-generation
description: Turn product requirements into traceable, risk-based manual and automated test cases.
metadata:
  version: "1.0.0"
  min_wbo_version: "0.3.2"
---
# Test Case Generation

Use when creating or reviewing test cases from a requirement, design, API contract, or defect.

1. Extract scope, actors, preconditions, acceptance criteria, dependencies, and explicit non-goals.
2. Build a traceability map from each acceptance criterion to test scenarios.
3. Cover normal paths, invalid inputs, boundaries, state transitions, permissions, concurrency, recovery, compatibility, and regression risks where relevant.
4. For each case define ID, title, priority, preconditions, data, steps, expected result, and linked requirement.
5. Avoid duplicate cases and distinguish test scenarios from implementation details.
6. Identify untestable or ambiguous requirements as questions; do not silently fill them with assumptions.
7. Review coverage and propose missing cases before importing into a test management system.

Do not claim a test passed unless an execution record proves it. Do not create or modify test runs in external systems without authorization.
