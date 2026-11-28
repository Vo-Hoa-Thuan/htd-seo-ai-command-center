# P7-DB-006 — Crash-safe migration architecture, local/copy-only

Production cutover **NO-GO**. This task does not implement a production commit,
replace a database, grant approval, or change the PENDING cutover request.
The historical P7-DB-002 runbook remains a preflight document, not an executable
production procedure for this architecture.

## Architecture decision

| Concern | A: Native SQLite transaction on a file | B: Copy-on-write generation |
|---|---|---|
| Transaction and crash recovery | SQLite rollback journal/WAL supplies recovery under documented filesystem and sync assumptions | Schema transaction runs in memory; disk failure can damage the new generation, never the prepared input |
| Windows identity | Python sqlite3 opens by pathname; its writable open conflicts with the existing no-write-sharing pin. Needs separately proven handle/VFS and sidecar namespace controls | SQLite only opens `:memory:`. Native CREATE_NEW handle owns each new artifact and pins its ancestors |
| Hardlinks | Aliases share file bytes, but alternate SQLite journal names can undermine safe coordination | Existing input/backup are never overwritten; an alias created during a generation write may still observe partial bytes before detection |
| Concurrent access | SQLite locks coordinate conforming clients, not malicious namespace modification | Native pin denies external write/delete opens; whole-operation guards deny concurrent/reentrant executor calls. Ordinary readers are allowed |
| Durability | Requires appropriate journal, sync, storage and maintenance design | FlushFileBuffers and readback precede receipt. Process-crash preservation tested; hardware/OS power-loss durability not proven |
| Final commit | Native SQLite commit is suitable only after identity/journal controls are established | Replacement deliberately omitted. No claim that os.replace or ReplaceFileW is a universally safe production commit |
| Restore | Hot-journal recovery must preserve exact journal/database pairing | Start a new owned copy from the verified backup; never overwrite/adopt an orphan or rebind an existing path |

**Selected: B, restricted to immutable input + separate staged generation.**
This is an intentional safe subset of B. Atomic replacement, a durable multi-file
receipt transaction, restart adoption, and production rollback are **not implemented**.
It addresses destructive in-place copy writes without claiming the entire migration
or production-cutover problem solved.

SQLite documents transaction atomicity and its journal/flush assumptions in
[Atomic Commit](https://www.sqlite.org/atomiccommit.html). Microsoft documents that
[hardlink aliases share changes](https://learn.microsoft.com/en-us/windows/win32/fileio/hard-links-and-junctions)
and that [ReplaceFileW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-replacefilew)
has multiple error outcomes and no supported REPLACEFILE_WRITE_THROUGH flag.
These documents inform the decision; they do not prove this executor survives a
power failure on the user's storage.

## Artifact and approval contract

1. `prepare_copy` consumes a previously verified backup using a retained read handle.
   SQLite Online Backup runs between memory connections. CREATE_NEW writes the
   prepared input once, flushes/readbacks, then seals this API's write capability.
2. The plan binds the input identity/hash, schema/data/object hashes, model and
   implementation hashes, the exact 16 DDL statements, and an explicit unique output
   path. Copy approval must additionally match that output path. Approval is still
   copy-only; caller attestations never authorize production.
3. Missing schema is created in one memory transaction with the existing DML/DDL
   authorizer. Existing schema, business data, website timestamps and sqlite_sequence
   must match their baseline. New tables must be empty and match reference constraints.
4. A separate CREATE_NEW output is written, flushed, sealed and read back through the
   same retained handle. Exact serialized bytes and input bytes are checked again;
   integrity/FK and approval expiry are checked before an in-memory receipt is issued.
   Both input and output protected production roles are explicitly denied, including
   an absent protected output path. No replace/rename is used.
5. Receipt names the input and output separately, carries output identity/hash,
   `production_committed=false`, `power_loss_durability=NOT_VERIFIED`, and manual-only
   restart reconciliation. Consumers must use `read_output(plan)` while the same
   executor owns the live capability; neither a bare path nor saved JSON grants it.
6. Replay checks both retained identities and both hashes, returning the same artifact
   without another write. Failures after output creation revoke the copy capability,
   close its pins and preserve the orphan. Exceptions before staging leave input intact.

Sealing is an API guard, not an NTFS ACL or sandbox against malicious same-process
code. Pins apply only while handles live. After process exit, files are ordinary
untrusted artifacts until separately reconciled; no automatic recovery/adoption API
exists. No directory ACL isolation or service-account separation is established by
this task.

## Crash/failure acceptance boundaries

Real child processes terminate using `os._exit` before migration, after five DDL
operations, before/after memory commit, after output creation, during partial output
write, after flush, before receipt and after receipt. Every case must preserve the
prepared input and backup hashes, original schema/data/sequence, integrity and FK.
Restore means preparing and migrating a fresh fixture copy from the unchanged backup.

Disk-full, permission, short-write and actual failed FlushFileBuffers injection must
produce no usable receipt and must not overwrite the input. A new generation may be
empty, partial or complete; it is an orphan. Crash during replacement is not a runnable
path: replacement is absent and tests forbid both rename and replace calls. This is
**NOT_IMPLEMENTED/BLOCKED**, rather than an atomic-replacement PASS or unexplained SKIP.

Process termination tests do not emulate host crash, NTFS metadata loss, controller
cache behavior, or power interruption. Those remain NOT_VERIFIED.

## Remaining blockers

- A privileged namespace actor can add a hardlink while a new generation is being
  written. Native fixture demonstrates alias exposure before post-write link checking;
  no receipt is issued, but exposure has already occurred. Universal hardlink safety
  remains BLOCKED. Existing input and backup are preserved in the tested scope.
- No proven production commit/rollback protocol, atomic replacement, durable receipt
  publication, or restart adoption. These features are deliberately unavailable.
- Windows power-loss durability and exclusive namespace/service isolation remain
  unverified. The software must not infer them from test counts or caller booleans.
- Production maintenance approval, operator, fresh backup, stopped writers and Task
  Scheduler verification remain unresolved. `production_gate` always returns BLOCKED.

Machine-readable final test totals, checksums, independent review and unchanged
protected-file evidence are recorded in `logs/p7_db_006_results.json` and referenced
by the updated ai_context checkpoint. No next task or cutover is started.

## Final verification

- Final targeted: 97 PASS, 0 FAIL/ERROR/SKIPPED; 69.51s (JUnit).
- Integration: 180 PASS, including 16 Streamlit AppTests; 100.55s (JUnit).
- One complete frozen-source full: 1059 PASS, 59 modules, 700.86s; 0 FAIL/ERROR/SKIPPED/TIMEOUT.
- Independent bounded verdict: REVIEW_PASS_COPY_GENERATION_ONLY. Overall acceptance BLOCKED, N1 HIGH OPEN; production NO-GO.
- `.env`, production DB/WAL state and PENDING approval checksum unchanged. Existing application, writer, QA, approval, scheduler and CMS transports unchanged.
- Initial integration invocation had incorrect test filenames and ran 0 tests; preserved separately, then corrected. No acceptance result is inferred from it.
- Full JUnit/log/checksum inventory and source/protected-file hashes: `logs/p7_db_006_results.json`. Prior full artifacts preserved under `logs/p7_db_005_full_archive/`.
