---
name: database-schema-design
description: >-
  Design minimal, normalized relational or document database schemas for hackathon MVPs
  with proper constraints, indexes, and safe parameterized queries.
  Use when designing tables, collections, relationships, or migrations.
---

# Database Schema Design

## Steps
1. **Model Core Entities Only**: List the minimum tables/collections needed for the MVP and define primary keys (`id`) and timestamps (`created_at`, `updated_at`).
2. **Define Relationships & Constraints**: Specify foreign keys, `NOT NULL`, `UNIQUE`, and check constraints to enforce integrity early.
3. **Add Targeted Indexes**: Index foreign keys and columns frequently used in `WHERE`, `JOIN`, or `ORDER BY`.
4. **Start Local & Safe**: Prefer local SQLite for fast hackathon prototyping, or an isolated dev Postgres/Supabase project when multi-user sync is required.
5. **Seed Demo Data**: Provide a deterministic seed script so teammates and judges immediately see realistic data.

## Verification
- Schema initializes cleanly from scratch with zero manual SQL fixes.
- All queries use parameterized statements or an ORM — no string-concatenated SQL.
