# P7-DB-007 — Hardlink isolation and controlled cutover decision

**HIGH N1: OPEN / BLOCKED. Production: NO-GO.**
This task supplies fixture evidence and a conditional architecture decision. It does
not claim to fix N1 or deliver production deployment. Runtime executor/identity code,
production database, environment, website and approval remain unchanged.

## Exact failure and gate timing

The retained Windows handle identifies the file receiving writes. It does not make
that identity accessible through only one pathname. `GetFileInformationByHandle`
reports the same volume/file ID and link count 2 after an alias is added. Repeating
that check cannot reserve the namespace until the next check.

| Fixture boundary / alias role | Observation | Gate/result |
|---|---|---|
| Backup already aliased before prepare | Native link-count guard rejects it | No prepared input created |
| Prepared input already aliased before apply | Native identity/link-count guard rejects it | No output created |
| Input alias added during staging write | Alias still reads original baseline; no migrated tables | Later input check denies receipt; input and backup unchanged |
| Backup alias added after prepare | Alias reads unchanged backup; prepared snapshot is separate | Copy staging may finish; this is not proof of fresh production backup or namespace isolation |
| Staging alias added after write validation, before WriteFile | Alias reads new bytes following real native write | Late link check rejects; bytes were already exposed |
| Staging alias added inside WriteFile wrapper | Actual alias bytes match the written chunk and contain migrated schema | Exposure occurs before native call returns to the postwrite check, flush/readback and receipt |
| Staging alias added after generation flush/seal | Completed candidate bytes are readable through alias | Subsequent validation denies receipt; API seal does not revoke filesystem reads |
| Alias added after last validation/receipt registration | Copy receipt can return while alias exists | Next read_output rejects the changed link count; receipt never grants production commit |

Independent native fixture read **516096 actual staging bytes**, matching the real
write and containing new `category_snapshots` schema plus a synthetic marker before
receipt. Input alias read **360448 baseline bytes**, without new schema. Only hashes,
counts and synthetic observations are logged; production content was not used.

**Data written before all gates complete: YES, for the new private staging file.**
The copy approval precedes apply's staging writes, but postwrite integrity/link checks
and receipt are later. There is no proven OS namespace-isolation gate. `prepare_copy`
also writes a newly owned private input under the authorized local-copy operation;
it is not production migration. Source/backup and production are never migrated by
these writes. A failed later gate cannot undo data already observed through an alias.

The late-alias fixture deliberately uses the existing fixture hook to schedule a
namespace change. The timing demonstrates an unreserved race boundary, not a claim
that an attacker needs that hook in deployed code.

## A/B/C architecture decision

| Concern | A: Native SQLite + maintenance | B: COW + controlled replacement | C: Offline migration + controlled deployment |
|---|---|---|---|
| Hardlinks | SQLite transaction locks coordinate SQLite clients, not namespace actors. Journal filenames may differ through aliases | Staging exposure exists before replacement; replacing a name does not retarget other aliases | Needs a separately enforced trust boundary before any artifact creation. Offline status alone does not fix aliases |
| Symlink/identity | Need verified handle/SQLite-open binding and protected sidecar namespace | Need source/candidate identity checks and trusted handoff after closing pins | Verify source/export/candidate identity, link count, reparse state, directory identity and descriptor at each handoff; checks supplement isolation |
| Open handles | Existing pinned handle denies SQLite's writable reopen; needs a new reviewed VFS/pin design | Current no-delete-sharing pins block replacement. Closing them creates a new handoff to secure | All clients offline; retain verified artifacts until controlled handoff; any unknown handle blocks deployment |
| Antivirus/locking | Sharing violations or interference can fail opens/commit | Replace/rename may fail; no blind retry or assumed atomicity | Keep maintenance closed, inspect failure, revalidate identities before any bounded retry; do not disable antivirus |
| Crash consistency | Native DELETE journal fixture recovers interrupted DDL; postcommit state survives tested process exits | Fixtures observe old/new bytes before/after completed replacement; not proof about crashes inside kernel or power loss | Preserve original generation and verified backup; incomplete/uncertain release stays offline pending reconciliation |
| Rollback | Hot-journal recovery must retain exact DB/journal pairing | Failure can leave different namespace states; retain verified backup and inventory | Restore/reselect only a verified generation under stopped writers. Restore failure means no restart |
| Downtime | Maintenance covers backup, migration and validation | Maintenance covers staging and handoff/recovery | Longest explicit maintenance window; favors verifiability over automatic restart |
| WAL/journal | Must resolve current journal state using SQLite under maintenance | Never separate main DB from required WAL/hot journal | Online Backup captures consistent source; complete safe checkpoint/export before handoff; never blindly delete sidecars |

**Decision: C, CONDITIONAL DESIGN ONLY.** Reuse the existing copy-only schema
transformation for offline candidate preparation after isolation is established.
Keep original files immutable and preserve a verified backup. Deployment is a
separate, approval-bound operation with app stopped, independent verification and
manual Go/No-Go. A new versioned DB path selected under maintenance is preferable
to assuming an in-place database replacement is universally atomic; the configuration
handoff itself still needs a separately tested implementation and approval.

No production commit API, configuration switch, replacement or deployment command
is added here. Existing `production_gate` remains unconditionally BLOCKED. C is not
accepted as production-ready, and it does not close N1 by narrowing the threat model.

## Isolation prerequisite — no boolean or path-only substitute

Before any real staging, a trusted operator would need to establish and independently
verify all of the following in a separately authorized operational task:

- Dedicated migration/service SID distinct from interactive/untrusted process SIDs;
  private namespace ownership and file/directory DACLs established **before creation**.
  A same-user temp folder is not a distinct security principal.
- Correct ACL inheritance and effective access for create, write, read, link-related
  access, delete, parent DELETE_CHILD, WRITE_DAC/WRITE_OWNER, and ancestor replacement.
  Enumerating current hardlink names or seeing link count 1 is only a snapshot.
- No preexisting handles, writable mappings, duplicate/inherited handles, process
  injection or impersonation access that bypass the intended account boundary.
- Explicit treatment of Administrator/SYSTEM/backup privileges and trusted security
  software. The executor cannot defend against an actor with equivalent/full host
  privileges merely by adding another check.
- Actual worker, scheduler, Streamlit, CLI and service quiescence; prevention of
  automatic restarts throughout maintenance; verified effective operator rights.
- Native handle identity/reparse/link-count checks on source, backup, candidate and
  directories before read, before candidate creation/write, after flush, before
  deployment handoff, after deployment and before restart. Unknown or changed state
  means BLOCKED. A caller's `True` flag is not independent evidence.

None of that OS isolation is established by this task. Therefore production migration
and deployment remain unavailable, regardless of copy test results or plan approval.

## Controlled cutover runbook — DESIGN, NOT AUTHORIZATION

| Step | PASS condition | FAIL/UNKNOWN action |
|---|---|---|
| 1. Scope/maintenance approval | Exact source and proposed active DB identities/paths, operator, migration/hash, backup destination, window, expiry, isolation and rollback procedure approved separately | Stop before any production write or service action |
| 2. Stop all writers | Authorized operator stops app/workers and prevents Task Scheduler/service restart; independently verifies process/handle inventory and namespace isolation | Keep maintenance; no staging/deployment |
| 3. Fresh backup | SQLite Online Backup from verified source under quiescence, unique protected destination; integrity/FK, logical fingerprints, SHA and restore rehearsal verified | No-Go; never substitute old checkpoint backup as fresh |
| 4. Stage schema-only | Verified isolated candidate; only permitted 16 tables, no init_db/seeds/business updates | Quarantine candidate; source remains unchanged |
| 5. Validate candidate | Full schema/index/constraint/FK checks; old data, website metadata and sqlite_sequence identical; no uncontrolled aliases/reparse/sidecars; app smoke on another private copy without scheduler | No deployment |
| 6. Commit/deployment | Separately implemented and reviewed handoff to verified versioned path while all writers remain stopped; durable generation/receipt inventory and exact ownership maintained | Unknown outcome => NEEDS_RECONCILIATION; no blind retry or restart |
| 7. Postcommit verify | Independently open intended identity, verify hashes/integrity/FK/data/schema and actual config binding, approval still valid | Preserve all artifacts and remain offline; assess rollback |
| 8. Rollback if needed | Writers still stopped; verified original/backup generation restored or reselected using separately proven procedure; config and DB/journal set verified | Restore failure => maintenance and No-Go; preserve incomplete output |
| 9. Controlled restart | Separate operator Go decision after verification; no unexpected changes/sidecars/unknown receipt | Keep production stopped; reconcile first |
| 10. Monitor | New verified heartbeat and read-only application smoke; rollback point retained under approved retention | Stop newly authorized service only under its approved incident procedure |

No step is executed on production in this task. DB path and approvals are read-only
reference inputs; no `.env` edit or operator approval is inferred from this document.

Preserve writes made after backup if any were unexpectedly admitted: stop the release,
retain DB/WAL/journal/generations and logs, reconcile externally, and obtain a new
decision. Restoring the earlier backup blindly could discard those writes. This
design assumes downtime/quiescence is enforced; a violation revokes that assumption.

## Tests and limits

New tests use synthetic SQLite data only. They read actual alias bytes at validation
boundaries; query native Windows file identity/link count; exercise input/staging
separation, reparse/identity denial, WAL/journal presence, concurrent SQLite locks,
open-handle replacement failure, actual child-process termination before/after native
transaction commit and before/after a completed fixture replacement, plus restore
permission/disk-full failure. Existing crash-generation tests remain relevant.

These are architecture experiments and vulnerability reproductions. PASS means the
specified observation/control was reproduced, **not N1 fixed or production accepted**.
Crash inside ReplaceFile/rename, OS crash, power failure, real antivirus behavior,
dedicated-principal ACL enforcement, production commit and production restore remain
NOT_VERIFIED/NOT_IMPLEMENTED. No unexplained skipped test supplies evidence for them.

Runtime code is unchanged; full regression is not rerun merely for new tests/docs.
The verified 1059-test P7-DB-006 full remains historical, not a fresh full run for the
expanded catalog. Fresh targeted/integration results and checksums are recorded in
`logs/p7_db_007_results.json` after independent review.

## Primary references

- [Microsoft CreateHardLinkW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-createhardlinkw): alias entries reference the same file and share changes.
- [SQLite corruption guidance](https://www.sqlite.org/howtocorrupt.html): multiple links, sidecar pairing, renaming while in use, and sync/locking limitations.
- [Microsoft ReplaceFileW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-replacefilew): sharing requirements, multiple failure outcomes and unsupported write-through flag.
- [SQLite atomic commit](https://www.sqlite.org/atomiccommit.html): rollback-journal process and storage assumptions, not proof of this deployment design.
