---
name: resource-management
description: Inventory, reconcile, allocate, and review operational resources such as budgets, people, rooms, devices, licenses, and inventory.
metadata:
  version: "1.0.0"
  min_wbo_version: "0.3.2"
---
# Resource Management

Use when a team needs to understand resource availability, ownership, utilization, allocation, lifecycle, or capacity constraints.

1. Define the resource type, unit of measure, scope, time window, and decision to support.
2. Identify the authoritative source for each field. Record data owner, extraction time, source path, and update cadence.
3. Normalize stable resource IDs and the minimum useful fields: type, owner, location, status, total capacity, assigned amount, reserved amount, available amount, constraints, and expiry where relevant.
4. Reconcile duplicate IDs, inconsistent units, missing owners, stale records, invalid statuses, and conflicting source values. Preserve unresolved conflicts rather than silently choosing a value.
5. Distinguish capacity from utilization, assigned from reserved, planned from actual, and available now from available during the requested period.
6. Identify shortages, idle capacity, over-allocation, single points of failure, expiry risks, and resource dependencies.
7. Produce allocation options with explicit assumptions, constraints, trade-offs, and consequences. Do not treat an optimization score as a decision.
8. Define operational metrics and review triggers, including data freshness and ownership.
9. Obtain explicit approval before changing live allocations, access, procurement, staffing, or production configuration.

Do not infer employee performance from resource utilization. Minimize personal and sensitive data. Never claim an allocation changed unless an authorized system confirms it.
