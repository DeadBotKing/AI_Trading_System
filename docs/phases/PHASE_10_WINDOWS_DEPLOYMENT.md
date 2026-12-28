# Phase 10 — Windows Packaging and Operations

**Goal:** Install, update, diagnose, back up, restore and safely operate the application on Windows 11.  
**Dependencies:** Phases 00–09; packaging can be prototyped earlier but final acceptance depends on stable application/data contracts.  
**Initial status:** OPEN — installer/updater/recovery automation and target restore evidence are documented gaps.

## Work packages

### 10.1 Installation and startup
- [ ] Verify clean installation layout for application, PostgreSQL data, models, configuration, logs and artifacts.
- [ ] Implement/verify setup, doctor, start and stop commands/scripts.
- [ ] Verify startup diagnostics for Python, PostgreSQL, MT5, local model, disk and hardware resources.
- [ ] Ensure no secrets are packaged or committed.

### 10.2 Update and rollback
- [ ] Implement/verify incremental updates without destroying user data or configuration.
- [ ] Verify package integrity, migration backup, safe maintenance state and in-flight operation checks.
- [ ] Test interrupted update, failed health check and rollback/recovery.
- [ ] Record application and migration versions.

### 10.3 Backup and restore
- [ ] Back up PostgreSQL, configuration, model metadata/artifacts, audit/supervisor records and required outputs.
- [ ] Restore into an isolated target and verify data integrity and application startup.
- [ ] Verify Kopia/backup integration only if explicitly in product scope; document operator setup separately.
- [ ] Test unexpected shutdown and recovery.

## Exit criteria
A clean Windows 11 install, incremental update, rollback and isolated restore all pass with evidence; operations runbook commands are verified against the shipped scripts.
