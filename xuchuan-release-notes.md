# v36.8 · Package 4b: TurnResult, domain repositories, unit_of_work, split `_ask_model`, unified submission check, five non-widget names (candidate)

Developer: 知津 (Gemini 4 Neon Medium). Work order compiled by 十一七 (Claude Sonnet 5.5 Medium). Formal review: 鉴川. Independent substantive review (B): 拾遗 (Claude Opus 5.5 Medium). Base: v36.7 candidate r4 (ZIP SHA-256 `ebc7f6f108d373060c45873e48be919e6500760fcf94e1cf2094698f5c710a03`, entry file SHA-256 `27b2bbff65116c2790fc9b42f2f55ee23bc97cf25331a2f44e41589c38582914`).

This is the eighth of ten packages and the second interface-changing package of the split. It changes no user-visible behaviour, no outbound request bytes, no stored bytes (including the key order of stored `diagnostics` JSON), and no SQLite schema. `audit_trail.py`, `submission_guidance.py`, `test_fixtures_v36_2/`, `xuchuan/outbound/*`, `xuchuan/tools/*`, and `xuchuan/shared.py` remain byte-identical to v36.7 r4; `xuchuan/config.py` changes only line 28 (`VERSION = "36.8"`).

| Item | Proposer | Approver | Executor | Change |
| --- | --- | --- | --- | --- |
| Package 4b architecture (`TurnResult`, domain repositories, `unit_of_work`, split `_ask_model`, unified submission check, five non-widget names) | 川衡 | 精华 | 知津 (Gemini 4 Neon Medium) | Replaced the 9-tuple and Chinese-key diagnostics dict boundary with frozen `TurnResult`, moved all 35 UI SQL sites and 5 `with connection:` blocks behind layer-2 domain repository functions and `unit_of_work(connection)`, split `_ask_model` into named steps, unified requirements/appendix validation in `submission_problem`, and relocated `snapshot_database` and `save_task` out of UI. |
| Decisions 13–17 (`TurnResult` frozen dataclass, verbatim domain repository functions + zero-SQL UI gate, `unit_of_work`, five non-widget names disposition, `test_fixtures_v36_8/` overlay leaving `test_fixtures_v36_6/ui_moves.json` untouched) | 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-12-10 | 知津 (Gemini 4 Neon Medium) | Implemented as proposed; `TurnSaved` returns the four post-commit values (`delivery_reply_id`, `appendix_request_id`, `requirement_request_id`, `archive_warning`) so `save_turn` never mutates `TurnResult`; `guidance_record_status` snapshot verification moved into `xuchuan/domain/turns.py` keeping the 8-file root-import exception set exact. |
| Cleanup items C1–C3 (cover v36.7 uncovered `local_files.py:464` without runtime changes, attach raw Shield outputs for all shipped/helper scripts, deduplicate `package-delta.tsv`) | 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-12-10 | 知津 (Gemini 4 Neon Medium) | Added `CleanupC1LocalFilesLine464Test` in `test_v36_8.py` covering `local_files.py:464` with zero runtime edits; attached raw Shield outputs for candidate and standalone acceptance helper; ensured `package-delta.tsv` lists itself once. |
| Development rules update (2026-12-10) | 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-12-10 ("强制全覆盖") | 十一七 (Claude Sonnet 5.5 Medium) | Updated `DEVELOPMENT_RULES.md` (old SHA-256 `faf91cafd3953afaf93e0758b71a62105da181d46d0c44858f8b4448f80b5df4`, new SHA-256 `87048c9da5daca6afad6e738a39d3adba8e73832c24f4b5f9de1f15f7cbe59a2`), effective from v36.8 (package 4b). Rule 8 item 3 (Changed-line coverage) became mandatory from the first candidate after 2026-12-10, and the pure-move exception (proposed by 川衡, approved 2026-12-04) came into force on the same day, judged by AST tool output rather than developer declaration. |

Changes in runtime modules:

1. `xuchuan/config.py`: bumped `VERSION` from `"36.7"` to `"36.8"` (line 28 only; rest byte-identical).
2. `xuchuan/storage/db.py`: added `unit_of_work(connection)` context manager with exact `with connection:` semantics.
3. `xuchuan/domain/submissions.py`: added unified `submission_problem(connection, kind, content, *, check_format=True)` preserving both `_ask_model` (`check_format=True`) and `save_turn` (`check_format=structured`) behaviors (R10).
4. `xuchuan/domain/turns.py`: added frozen `TurnResult` (`DIAGNOSTIC_FIELDS`, `to_diagnostics`), extended `TurnSaved` with the four post-commit outcome fields, updated `save_turn(connection, question, result)` to accept only `TurnResult` inside `unit_of_work(connection)` without mutating `result`, moved `save_task` and `verify_records_and_replies_snapshot` here, and added turn repository functions (`record_problem_event`, `reply_program_status_content`, `reply_integrity_mismatch`, `fetch_history_page`, `has_earlier_conversation`).
5. `xuchuan/domain/settings.py`, `archive.py`, `notes.py`, `outputs.py`, `memory.py`, `security_log.py`: moved `snapshot_database` byte-identical into `domain/settings.py` (AST pure move) and added verbatim non-committing repository functions for all remaining UI SQL sites.
6. `xuchuan/agent/turn_runner.py`: split `_ask_model` into `_build_turn_payload`, `_execute_turn_model`, `_parse_and_validate_reply`, and `_assemble_program_status`, calling `submission_problem(..., check_format=True)`, preserving `mark_delivered` timing, and returning `TurnResult`.
7. `xuchuan/ui/app.py`, `chat_view.py`, `dialogs/archive.py`, `dialogs/backup.py`, `dialogs/logs.py`, `dialogs/memory_notes.py`, `dialogs/settings.py`, `dialogs/turn.py`: removed all 35 SQL statements and 5 raw `with connection:` blocks in favor of domain repository functions and `unit_of_work(self.connection)`, updated `poll_reply` to consume `TurnResult` and `TurnSaved`, and left `empty_reply_status`, `choose_restore`, and `TurnApproval` in UI.

Synthetic test fixtures under `test_fixtures_v36_8/` (`lineage.json`, `ui_moves_overlay.json`) are synthetic development/test fixtures only. No live API test is in scope for this package. Windows offline acceptance on the user's machine remains pending.

Candidate revision 2 addresses all findings from `B_VERIFICATION_36.8_r1.md` (拾遗, 2026-12-10) with **zero changes to any runtime module** (all 43 runtime files remain byte-identical to candidate revision 1, `runtime_package_sha256` = `dc60df8736cb6dec8f56b0514d3fe40e8e077436d0cf2fc9e8e0e870d46593b0`): (F1) expanded changed-line branch/arc coverage to include every executable statement of all newly extracted functions (including all 4 steps extracted from `_ask_model` in `xuchuan/agent/turn_runner.py`, 125/125 lines) and added `test_ask_model_quote_and_reference_conflict_lines` in `test_v36_8.py`, achieving **372/372 (100.0%)** with 678 observed arcs and `gate_passed: true`; (F2) added raw Rule 5 forbidden-pattern scan output (`evidence/v36.8/rule5-forbidden-scan.txt`, 0 matches outside `test_fixtures_*`); (F3) expanded `ast-audit-v36_8.json` and added `evidence/v36.8/removal-rename-audit.txt` covering all removed import-level names and 9-tuple unpacking with raw repository-wide zero-hit search output; (F4) updated `evidence/v36.8/source-text-dependencies.json` with per-site `still_valid` vs `changed_to` detail; (H1–H4) updated the standalone acceptance helper (`xuchuan_v36.8_r2_acceptance_helper.py`) to verify pinned ZIP SHA-256 and unzip in-memory bytes in `ui-dump`, require `package_ok` plus parsed 0-failure (and 0-skip under Administrator) summaries in `tests`, clarify human visual sign-off in `startup`, and verify per-round audit-kind sequences plus recorded v36.7 r4 baselines for rounds M and X in `offline`.

# v36.7 · Package 4a: TurnContext, Approver, Opener, is_outbound_active, tighter network gate (candidate)

Developer: 知津 (Gemini 4 Neon Medium). Work order compiled by 十一七 (Claude Sonnet 5.5 Medium). Base: v36.6 candidate r2 (ZIP SHA-256 `d93adb8912d4db85371c5a3030e1ec4ebac436e222c946d0930c166cdc3c5ef2`, entry file SHA-256 `27b2bbff65116c2790fc9b42f2f55ee23bc97cf25331a2f44e41589c38582914`).

This is the first interface-changing package of the ten-package split. It changes no user-visible behaviour, no outbound request bytes, no stored bytes, and no SQLite schema. The two root runtime modules (`audit_trail.py`, `submission_guidance.py`) and `test_fixtures_v36_2/` remain byte-identical to v36.6 r2.

| Item | Proposer | Approver | Executor | Change |
| --- | --- | --- | --- | --- |
| Package 4a architecture (`TurnContext`, `Approver`, `Opener`, `is_outbound_active`, tighter network gate) | 川衡 | 精华 | 知津 (Gemini 4 Neon Medium) | Replaced `GUIDANCE_TURN`, `AUDIT_NOTICE`, and `OUTBOUND_APPROVAL` `ContextVar` globals with explicit `TurnContext`, injected `Approver` and `Opener` protocols, private `_ACTIVE_OUTBOUND` behind read-only `is_outbound_active(request_id)`, and consolidated all `urllib` imports into `xuchuan/outbound/transport.py`. |
| Decisions 12–16 (read-only helper in `shared.py`, frozen `TurnContext`, `QueueApprover` with 180s deadline, call-time default `Opener`, `urllib` helpers in `transport.py`) | 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-12-08 | 知津 (Gemini 4 Neon Medium) | Implemented as proposed; `NETWORK_ALLOWED` tightened to `xuchuan/outbound/transport.py` alone and T5 extended to cover all of `urllib` plus dynamic import primitives (`__import__`, `importlib`). |
| Cleanup items C1–C4 (manifest ancestor alignment, `TRUSTED_TRACEBACK_FILES` deduplication, helper Shield output, `package-delta.tsv` deduplication) | 知津 (Gemini 4 Neon Medium), compiled by 十一七 | 精华, 2026-12-08 | 知津 (Gemini 4 Neon Medium) | Aligned `source_ancestor_version` (`36.6`) and `source_baseline_sha256` (`27b2bbff...`), removed 13 duplicate entries in `TRUSTED_TRACEBACK_FILES`, attached raw Shield output for the standalone helper, and removed the duplicate self-row in `package-delta.tsv`. |
| Development rules update (2026-12-08) | 十一七 (Claude Sonnet 5.5 Medium), from the v36.6 offline acceptance record written by 砚舟 | 精华, 2026-12-08 | 十一七 (Claude Sonnet 5.5 Medium) | Updated `DEVELOPMENT_RULES.md` (old SHA-256 `c89b77d98b6c14b913926e248879e250e02569b4728de74840bb63a7fd570b4e`, new SHA-256 `faf91cafd3953afaf93e0758b71a62105da181d46d0c44858f8b4448f80b5df4`), effective from v36.7. Added three provisions to rule 8: (1) Helper versions recorded with SHA-256 and sent to the reviewer before the user runs them (unreviewed versions marked "diagnostic iteration"); (2) Source-text dependencies listed alongside removal/rename audits; (3) Interpreter independence (item 5, canonical stored forms and Python 3.14 verification with interpreter version recorded in raw outputs). |

Changes in runtime modules:

1. `xuchuan/config.py`: removed `ContextVar`, `GUIDANCE_TURN`, and `AUDIT_NOTICE`; bumped `VERSION` to `36.7`.
2. `xuchuan/shared.py`: removed `ContextVar`, `OUTBOUND_APPROVAL`, and `ACTIVE_OUTBOUND`; added private `_ACTIVE_OUTBOUND`, read-only `is_outbound_active(request_id)`, private writers `_mark_outbound_active` / `_clear_outbound_active`, `Approver`, `Opener`, `CallableApprover`, and frozen `TurnContext`.
3. `xuchuan/outbound/transport.py`: added `default_opener` (resolves `urlopen` at call time so test and acceptance stand-ins continue to work), `HTTP_ERRORS`, `NETWORK_ERRORS`, `split_url`, and `build_attachment_request`; updated `authorize_outbound`, `prepare_guidance_request`, `outbound_logging_problem`, `audited_transport`, and `request_api` to take explicit `turn_context` and `opener`.
4. `xuchuan/tools/search.py` and `xuchuan/tools/local_files.py`: removed all `urllib` imports, delegated URL splitting, HTTP/network error tuples, and attachment `Request` construction to `xuchuan/outbound/transport.py`, and threaded `turn_context` and `opener` explicitly.
5. `xuchuan/agent/turn_runner.py`: removed `urllib` imports and all `ContextVar` usage; added GUI-free `QueueApprover` (180s default deadline, injectable for tests); constructed `TurnContext` once per turn in `ask_model` and passed it explicitly; deduplicated `TRUSTED_TRACEBACK_FILES` (43 unique entries matching all runtime files).
6. `xuchuan/ui/dialogs/logs.py`: replaced `ACTIVE_OUTBOUND` import and membership check with read-only `is_outbound_active(request_id)`.

No live API test is in scope for this package. Windows offline acceptance on the user's machine remains pending.

Candidate revision 2 addresses the substantive review (B, 砚舟, 2026-12-08) items B1, B2, B4, and B5 with zero changes to any runtime module (all 43 runtime files remain byte-identical to candidate revision 1): (B1) the standalone Windows acceptance helper (`xuchuan_v36.7_r2_acceptance_helper.py`) now instruments `QueueApprover.approve_outbound` to distinguish manual cancellation (round B) from genuine 180-second timeout expiry (round T, elapsed >= 179 s) and rejects two manual cancellations in a negative self-check; (B2) the earlier failing UI diagnostic is retained as `evidence/v36.7/ui-compare-diagnostic-r1.json`, while fresh 16-window dumps and comparator output bound to the final r2 ZIP and helper are delivered alongside the package; (B4) the self-referential `package-files.tsv` inside the ZIP is replaced by a detached post-package listing (`v36.7-r2-package-contents.tsv`) read directly from the final ZIP archive; (B5) adds the full 32-file / 222-site `evidence/v36.7/source-text-dependencies.json` audit and a clean exit-0 changed-line coverage trace (`140/141`, 99.3%). `ACCEPTANCE_v36.7_zh.md` adds per-round stop conditions, search/file approval specifics, and explicit `conversation`-table comparison wording.

Candidate revision 3 resolves the remaining substantive-review items from `B_VERIFICATION_v36_7_r2.md` with zero changes to any runtime module (all 43 runtime files remain byte-identical to candidate revisions 1 and 2): (B1) `xuchuan_v36.7_r3_acceptance_helper.py` tracks the actual `queue.Empty` expiry vs. manual cancellation inside `QueueApprover._ask` and correlates the `T` expiry event to the exact `outbound_pending` SHA-256 of the cancelled audit group, verified by a 3-case self-check including a 179.5-second near-deadline manual cancellation (rejected); (B5) `evidence/v36.7/changed-line-coverage.json` and `.txt` now record per-frame `(from_line, to_line)` branch/arc execution (248 arcs touching changed lines, 140/141 changed executable lines, exit 0); `ACCEPTANCE_v36.7_zh.md` step 2 clarifies that `busy_files` checks only `-wal` / `-journal` sidecars (not `.xuchuan.lock`) and aligns round T with the exact `timeout_empty` check.

Candidate revision 4 resolves the remaining B1 timing-race finding from `B_VERIFICATION_v36_7_r3.md` with zero changes to any runtime module (all 43 runtime files remain byte-identical to candidate revisions 1–3): `xuchuan_v36.7_r4_acceptance_helper.py` tracks both automatic expiry paths on the same T request — the GUI expiry timer (`root.after(remaining_ms, turn.cancel)` -> `reason='timeout_gui_timer'`) and worker queue expiry (`queue.Empty` -> `reason='timeout_worker_empty'`) — accepting either automatic expiry with zero sends and correlated audit records while rejecting manual cancellation at any time (including 179.5 s). Verified by a 4-case regression exercising the real `TurnApproval`, `Desktop.poll_reply`, `QueueApprover`, and r4 observer.

# v36.6 · UI layer split (candidate)

The desktop interface moves into theme, widget, chat, application and dialog modules. The entry file retains startup and explicit startup dependencies. Existing method bodies and user-facing text are preserved. The traceback registry includes the new modules. The two root runtime modules and storage schema are unchanged.

| Change | Proposer | Approver | Executor |
| --- | --- | --- | --- |
| UI layer split | 川衡 | 精华 | 砚舟 (GPT-6.2 Sol Medium) |
| Mixin grouping, five helper placements, startup-only entry and widget comparison | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 砚舟 (GPT-6.2 Sol Medium) |
| Root-module dependency exceptions and Windows database-copy scope | 砚舟 | 精华 | 砚舟 (GPT-6.2 Sol Medium) |
| UI import and call boundaries | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 砚舟 (GPT-6.2 Sol Medium) |

2026-12-07. DEVELOPMENT_RULES.md is carried unchanged (SHA-256 `c89b77d98b6c14b913926e248879e250e02569b4728de74840bb63a7fd570b4e`). Test data under `test_fixtures_*` is synthetic.

Candidate revision 1 fixes the standalone acceptance helper and removes duplicated records in the layer fixture. The application sources and runtime inventory are byte-identical to the diagnostic build. The root-module dependency exception until package 6 and the Windows widget-dump approach were approved by 精华 on 2026-12-07. Linux offline evidence does not include the actual Tk window comparisons.

Candidate revision 2 fixes two Windows acceptance tests: the send-hint assertion follows its moved UI definition and runs without a display, and the definition check hashes a canonical AST encoding instead of Python's display formatting. Candidate revision 2 changes no runtime module. The external acceptance helper carries forward the widget-layout fix and uses a separate evidence directory.

# v36.5 candidate — module split package 2 (transport, tools, turn runner) — 2026-12-07

Developer: 拾遗 (Claude Opus 5.5 Medium). Work order and move plan compiled by 十一七 (Claude Sonnet 5.5 Medium). Base: the v36.4 candidate (ZIP SHA-256 `063fb788f9535548d8c28ef624e4468a749f99659fb65fa2d9672d97798ffa97`, entry file SHA-256 `50d9f3e3da40ace0c89a7e0ce7bf55f4e0e2ed83ced15ad2ea1ca13888813fb5`).

The outbound transport (approval, audit records, the network call), the local file tools, the public search, the context helpers and the turn runner moved from `xuchuan_desktop.pyw` to `xuchuan/outbound/transport.py`, `xuchuan/tools/local_files.py`, `xuchuan/tools/search.py`, `xuchuan/agent/context.py` and `xuchuan/agent/turn_runner.py`. Six names that these modules share are in the new `xuchuan/shared.py`. Their code is unchanged, Chinese strings included. The entry file re-exports all 70 moved names and lists them in `__all__`. Behaviour, request bytes, stored bytes and the database structure are unchanged. `audit_trail.py` and `submission_guidance.py` stay at the root, byte-identical to v36.2.1.

| Item | Proposer | Approver | Executor | Change |
| --- | --- | --- | --- | --- |
| Move of package 2 | 川衡 | 精华 | 拾遗 (Claude Opus 5.5 Medium) | Moved the 70 names of the move plan into the new modules. The AST comparison shows 68 identical definitions; the other two are the edits below. |
| `xuchuan/shared.py` and the whole `_ask_model` in the turn runner | 十一七 (Claude Sonnet 5.5 Medium) | 精华, on acceptance of the work order | 拾遗 (Claude Opus 5.5 Medium) | `OUTBOUND_APPROVAL`, `ACTIVE_OUTBOUND`, `AttachmentError`, `SEARCH_URL`, `MAX_FILE_READ` and `LOCAL_TOOLS` are in `xuchuan/shared.py`, so the modules import each other without a circle. `_ask_model` moved whole; it is not split. |
| Root-file exception and network gate wording | 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-12-07 | 拾遗 (Claude Opus 5.5 Medium) | `xuchuan/outbound/transport.py` and `xuchuan/agent/turn_runner.py` join the recorded exception for importing `audit_trail` and `submission_guidance` (until package 6). Only `xuchuan/outbound/transport.py` may import `build_opener`, `urlopen`, `http.client`, `socket` or `ssl`; `xuchuan/tools/local_files.py` may import `Request`, which sends nothing. |
| Development rules | — | — | — | Unchanged, carried from v36.4: `DEVELOPMENT_RULES.md`, SHA-256 `c89b77d98b6c14b913926e248879e250e02569b4728de74840bb63a7fd570b4e`. |

Edits, none of which changes behaviour:

1. `request_reply` finds the program folder through `config.ENTRY_FILE` instead of its own `__file__`. The rest of the expression is unchanged, so an error location still names the source file and line, for example `xuchuan/agent/turn_runner.py:416`. Because `ENTRY_FILE` is resolved, a program folder reached through a link, a junction or a mapped drive may show 「内部调用」 instead of a file and line.
2. `TRUSTED_TRACEBACK_FILES` lists the nine new files. The layer table, the manifest and the runtime package inventory list them too. The three `__init__.py` files are empty.
3. The entry file no longer imports `io`, `textwrap`, `stat`, `ContextVar`, `NamedTuple`, `HTTPError`, `Request`, `build_opener`, `HTTPRedirectHandler`, `parse_qsl` or `urlsplit`, which only moved code used. It keeps `URLError`.
4. Tests and acceptance scripts set `urlopen`, `request_api`, `model_response`, `authorize_outbound`, `ask_model` and the other patched names in every module that holds them. A test checks that each calling function sees the patched object.
5. `VERSION` is 36.5.

New tests compare the outbound confirmation text, the file approval items, the worker error messages and the stored records of eight synthetic rounds with the v36.4 code, and they are the same. The request replay keeps version 36.2, so the request bytes, hash chain and stored rows equal the v36.2 fixtures byte for byte. No live API test is in scope for this package. The detached checksum identifies the candidate ZIP.

Candidate revision 2 changes only the test `test_v36_5.py` and its fixture `test_fixtures_v36_5/visible_baseline.json`; the program files are unchanged. In revision 1 the fixture was recorded on Linux and wrote file paths as `PosixPath(...)`, so the same results did not compare on Windows (`WindowsPath(...)`). Paths are now written in one form on every system, and the fixture was recorded again with the v36.4 code; only those two path spellings changed. On Windows the input `/abs` has no drive letter, so `scoped_path` refuses it through the file system instead of with 「路径超出所选资料目录。」; this was already so in v36.4, whose `scoped_path` is identical. The test now checks on Windows that this input is refused. Found in the Windows acceptance by 精华, 2026-12-07; fixed by 拾遗 (Claude Opus 5.5 Medium).

## Earlier release history

# v36.4 candidate — module split package 1b (storage, migrations, program record) — 2026-12-07

Developer: 拾遗 (Claude Opus 5.5 Medium). Work order and move plan compiled by 十一七 (Claude Sonnet 5.5 Medium). Base: the v36.3 candidate revision 2 (ZIP SHA-256 `21a220f8a397c69b6f853ff98f447a365e12fcb46a1f6970dcb1582d5e40b038`, entry file SHA-256 `1c9e2f6c74ceb17a38cf6635db190dfdbac9169d99b18a30d403439ddc637e5b`).

The database checks, backup, restore, single-instance lock and compaction moved from `xuchuan_desktop.pyw` to `xuchuan/storage/db.py` and `xuchuan/storage/backup.py`. The startup migration code moved to `xuchuan/migrations.py`, and the program-record helper to `xuchuan/domain/program_record.py`. Their code is unchanged, Chinese strings included. The entry file re-exports all 22 moved names and the new `upgrade_database`, and lists them in `__all__`. Behaviour, request bytes, stored bytes and the database structure are unchanged. `audit_trail.py` and `submission_guidance.py` stay at the root, byte-identical to v36.2.1.

| Item | Proposer | Approver | Executor | Change |
| --- | --- | --- | --- | --- |
| Move of package 1b | 川衡 | 精华 | 拾遗 (Claude Opus 5.5 Medium) | Moved the 22 names of the move plan into the new modules. The AST comparison shows all 22 definitions identical. |
| Migration judgement as one function | 十一七 (Claude Sonnet 5.5 Medium), from the framework's "run_desktop 里的迁移判断" | 精华 | 拾遗 (Claude Opus 5.5 Medium) | The seven statements of `run_desktop` from `backed_up = ...` to the `migration:v35.3` marker are now `upgrade_database(connection, existing)` in `xuchuan/migrations.py`. The statements, their order, arguments and backup name prefixes are unchanged. `run_desktop` calls the function between `validate_database(connection)` and `sync_requirements_file`. |
| `snapshot_database` stays in the entry file | 十一七 (Claude Sonnet 5.5 Medium) | 精华, on acceptance of the work order | 拾遗 (Claude Opus 5.5 Medium) | It calls `backup_retention` of the domain layer, which a storage module may not import. It moves with the repository work of package 4b. `choose_restore`, `save_task`, `task_progress` and `empty_reply_status` also stay. |
| `xuchuan/migrations.py` imports the root files | 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-12-07 | 拾遗 (Claude Opus 5.5 Medium) | Added to the recorded exception for `audit_trail` and `submission_guidance` (until package 6), as for two domain modules in v36.3. |
| Development rules | see below | 精华 | 十一七 (Claude Sonnet 5.5 Medium) | New `DEVELOPMENT_RULES.md`, SHA-256 `c89b77d98b6c14b913926e248879e250e02569b4728de74840bb63a7fd570b4e`. |

Development rules (SHA-256 c89b77d98b6c14b913926e248879e250e02569b4728de74840bb63a7fd570b4e): rule 8 gains item 4 (package contents check), the visible-result test, and the acceptance-instruction rule. Proposers: 十一七 (Claude Sonnet 5.5 Medium) and 砚舟 (GPT-6.2 Sol Medium) for the acceptance-instruction wording. Approver: 精华, 2026-12-05 and 2026-12-06. Executor: 十一七. Effective from v36.4.

Other edits, none of which changes behaviour:

1. The entry file imports `closing` without `contextmanager`, which only the moved `desktop_lock` used.
2. `TRUSTED_TRACEBACK_FILES`, the layer table, the manifest and the runtime package inventory list the new files. `xuchuan/storage/__init__.py` is new and empty.
3. `VERSION` is 36.4.

The four synthetic old databases of v36.1 were opened through `run_desktop` and through `upgrade_database` with the v36.3 code and with this code. The backups, their contents, the upgraded tables, both audit checks and the `migration:v35.3` marker are the same, and a second startup makes no new backup. Restore, the lock and compaction have direct tests. The request replay keeps version 36.2, so the request bytes, hash chain and stored rows equal the v36.2 fixtures byte for byte. No live API test is in scope for this package. The detached checksum identifies the candidate ZIP.

## Earlier release history

# v36.3 candidate — module split package 1a (pure move) — 2026-12-05

Developer: 拾遗 (Claude Opus 5.5 Medium). Work order and move plan compiled by 十一七 (Claude Sonnet 5.5 Medium). Base: the v36.2.1 candidate (ZIP SHA-256 `7ffe466788c207015c513066b8cb7904600ac00145b077cd90108342fb4fb710`, entry file SHA-256 `bb26e34b44e711f74899296bb88d23aa244bef8cc1e20072340eb5a1365b705b`).

Constants, text-safety helpers and the domain functions moved from `xuchuan_desktop.pyw` to `xuchuan/config.py`, `xuchuan/text_safety.py` and `xuchuan/domain/` (`memory`, `notes`, `submissions`, `archive`, `turns`, `security_log`, `settings`, `integrity`). Their code is unchanged, Chinese strings included. The entry file re-exports all 118 moved names and lists them in `__all__`. Behaviour, request bytes, stored bytes and the database structure are unchanged. `audit_trail.py` and `submission_guidance.py` stay at the root, byte-identical to v36.2.1.

| Item | Proposer | Approver | Executor | Change |
| --- | --- | --- | --- | --- |
| Move of package 1a | 川衡 | 精华 | 拾遗 (Claude Opus 5.5 Medium) | Moved the 118 names of the move plan into the new modules. The AST comparison shows 111 identical definitions. The other 7 are the forced edits and the version field below. |
| Root files stay at the root until package 6 | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | — | Kept `audit_trail.py` and `submission_guidance.py` unmoved because the per-turn integrity rows name them. Moved modules import them by their flat names. The layer table records this exception. |
| Forced edits | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 拾遗 (Claude Opus 5.5 Medium) | Data directory, release check location, call-time reads and registries, as listed below. |
| Patch targets and the data-path setter | 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-12-05 | 拾遗 (Claude Opus 5.5 Medium) | Tests and acceptance scripts set the data paths, version, clock and id source in each module that reads them. |

Forced edits, none of which changes behaviour:

1. Data directory. The entry file calls `config.set_entry_file(__file__)` before it imports the moved modules. The function derives `ENTRY_FILE`, `DATABASE`, `BACKUP_DIRECTORY`, `REQUIREMENTS_FILE`, `RELEASE_NOTES_FILE` and `RELEASE_MANIFEST_FILE` with the same expressions as before, so the paths are the same as v36.2.1 when the program runs from the same folder. Code under `xuchuan/` does not use its own `__file__`.
2. `release_integrity` reads the entry file through `ENTRY_FILE` instead of its own `__file__`. Its status texts and hashes are unchanged.
3. Code that stays in the entry file reads `config.DATABASE`, `config.BACKUP_DIRECTORY`, `config.VERSION` and `config.REQUIREMENTS_FILE` at call time (53 reads on 47 lines). Moved modules keep their own imported names. Tests and scripts set every copy through `set_runtime` and `runtime_patch` in `windows_preview_check.py`. A test checks that no copy is missed.
4. `TRUSTED_TRACEBACK_FILES` lists the new files. The entry file drops the imports of `Counter` and `tempfile`, which only moved code used.
5. `VERSION` is 36.3. The manifest, the layer table and the runtime package inventory include the new files.

In real runs, the per-turn integrity rows list the new files of the runtime package. The request replay keeps the v36.2 synthetic inventory, version 36.2 and release status, so its request bytes, hash chain and stored rows equal the v36.2 fixtures byte for byte. Program-layer strings are translated in package 5. No live API test is in scope for this package. The detached checksum identifies the candidate ZIP.

Candidate revision 2 removes two synthetic data files (`xuchuan.sqlite`, `xuchuan_requirements.md`) that an intermediate test run had left in the first package. Source files are unchanged. Packaging now refuses a release folder that holds files at the default data paths, and the gate records that the test runs add no file (proposer 拾遗 (Claude Opus 5.5 Medium), approver 精华, 2026-12-05).

## Earlier release history

# v36.2.1 candidate — startup package status fix — 2026-12-05

Developer: 砚舟 (GPT-6.2 Sol Medium). Windows finding reported by 精华 during v36.2 offline acceptance step 7.

The startup header now bases package success on the aggregate inventory row. In v36.2 a matching individual file could make the header display success when another file and the aggregate failed. The file hashing algorithm and the separate release metadata check are unchanged. The headless startup regression uses the real desktop constructor and verifies the header text for both clean and modified fixture copies. The v36.2 request and storage baselines keep replaying their archived version and release status.

## Earlier release history

# v36.2 candidate — module split pilot — 2026-12-05

Developer: 砚舟 (GPT-6.2 Sol Medium). Work order compiled by 十一七 (Claude Sonnet 5.5 Medium). Base: the archived v36.1 candidate (`b63c29b4d611f77e1d5dee8ee6f1d4a80e184ce0f72ece516142c5b25df507f4`), whose application version is 35.5.

| Item | Proposer | Approver | Executor | Change |
| --- | --- | --- | --- | --- |
| Tasks 1–2 | 川衡 | 精华 | 砚舟 (GPT-6.2 Sol Medium) | Moved Windows input handling and delivery receipts, with explicit compatibility exports at the entry point. |
| Task 3 | 川衡 | 精华 | 砚舟 (GPT-6.2 Sol Medium) | Added a manifest-backed runtime package integrity target with per-file results and intermediate-directory checks. |
| Startup status | 砚舟 | 精华 | 砚舟 (GPT-6.2 Sol Medium) | The startup status requires the overall package check as well as the existing release check and displays details on a package mismatch. |
| Tasks 4–8 | 川衡 | 精华 | 砚舟 (GPT-6.2 Sol Medium) | Applied the request baseline, module registries, move checker, offline verification and Windows acceptance to the pilot candidate. |
| T2/T3 baseline approval | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 砚舟 (GPT-6.2 Sol Medium) | Re-recorded the new synthetic turn once, with strict field masking and independent chain recomputation. Retained the v36.1 upgrades, old snapshots and rollback test. |

The manifest key `runtime_package_sha256` holds the SHA-256 of a UTF-8 inventory. Each line consists of the release-relative POSIX path (starting with `xuchuan/`), one TAB, its lowercase SHA-256 and an LF, including the final line. Paths are sorted in Unicode code-point order. The inventory includes only Python sources and ignores `__pycache__`. Expected per-file hashes live in `integrity_files`. The `runtime_package` result compares against the manifest alone. Existing witness format and comparisons for other targets remain in effect.

The receipt and input implementations have moved, while SQLite schemas and previously stored audit rows retain their original format. The split introduces no network dependency or change to approval rules. No live API test is in scope for v36.2. The detached checksum identifies the candidate ZIP.

## Earlier release history

# v36.1 — package 0 — 2026-12-04

Editor: 砚舟 (GPT-6.2 Sol Medium). This is the test and evidence layer of the split, based on v35.5 candidate revision 3. The application and runtime manifest version are 35.5. The three runtime source files are byte-identical to the base. The manifest refreshes the notes hash, designated development-rules hash and editor attribution.

## Changes and attribution

| Item | Proposer | Approver | Executor | Change |
| --- | --- | --- | --- | --- |
| T1 | 川衡 (Claude Opus 5.5) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Captured the final request bodies from five deterministic synthetic turns, including auxiliary sends. |
| T2 | 川衡 (Claude Opus 5.5) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Recorded the audit and guidance chain digests, with four archived synthetic databases and migration expectations. |
| T3 | 川衡 (Claude Opus 5.5) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Recorded every table after four synthetic saves and verified rollback after an injected chain-write failure. |
| T4 | 川衡 (Claude Opus 5.5) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Installed and exercised an offline socket guard throughout the standard-library test runner. |
| T5 | 川衡 (Claude Opus 5.5) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Recorded the proposed module layers and added the current AST dependency and network checks. |
| T6 | 川衡 (Claude Opus 5.5) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Checked the runtime release registry, local database path and exception-source whitelist. |
| T7 | 川衡 (Claude Opus 5.5) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Added and self-tested the AST move comparison and reference inventory. |
| T8 | 川衡 (Claude Opus 5.5) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Reported the number of Chinese string literals in each runtime source. |
| A109 | 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-12-04 | 砚舟 (GPT-6.2 Sol Medium) | Separated permission-dependent link checks from other assertions and replaced the reserved NUL-device fixture name. |
| Development rules §5 and §8 delivery gate and coverage exception (effective under the rules supplied for v36.1) | 拾遗 (Claude Opus 5.5 Medium), design. 川衡 (Claude Opus 5.5), pure-move exception. | 精华, 2026-12-03 and 2026-12-04 | 十一七 (Claude Sonnet 5.5 Medium), wording and rule edits. 砚舟 (GPT-6.2 Sol Medium), packaging. | Shipped the separately designated development rules. |

The application reads the new notes hash from the runtime manifest. The ZIP hash is recorded in a detached checksum so the archive does not contain its own hash. See the v36.1 delivery evidence for executed checks and limitations.

## Base release notes

# v35.5 candidate revision 3 — 2026-12-03

Editor: 拾遗 (Claude Opus 5.5 Medium). Base: v35.4.2 candidate revision 3 (source SHA-256 96e9325fdf48b4c7678741fd9175aaaf3f9b62584a527e5ef5f07566319c6d8c).
Work order: `TASK_BRIEF_v35_5_round.md`, reissued 2026-12-01 by 十一七 (Claude Sonnet 5.5 Medium).

## Attribution

| Item | Proposer | Approver | Executor |
| --- | --- | --- | --- |
| A102, A103, A104 | 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-11-30 and 2026-12-01 | 拾遗 (Claude Opus 5.5 Medium) |
| A96, A97, A98 | 精华 (acceptance findings of v35.4.2 r3), compiled by 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-11-30 | 拾遗 (Claude Opus 5.5 Medium); A97 deferred |
| A99, A100, A101 | 续川DS (in-program agent feedback), compiled by 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-11-30 | 拾遗 (Claude Opus 5.5 Medium) |
| R-07, A77, §8.2 | design and code reviews; inclusion proposed by 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-12-01 | 拾遗 (Claude Opus 5.5 Medium) |
| A37 (guidance version line) | 十一七 (Claude Sonnet 5.5 Medium); wording direction 精华 | 精华, 2026-12-01 | 拾遗 (Claude Opus 5.5 Medium) |
| Guidance text update (A103 description) | 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-12-01; takes effect only after the Moral Council vote and the user's in-program approval | 拾遗 (Claude Opus 5.5 Medium) |
| Format card change (A103) | 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-12-01 | 拾遗 (Claude Opus 5.5 Medium); effective v35.5 |
| Revision 3 fixes R1–R4 | 鉴川 (Gemini 4 Neon Medium); checked against the code by 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-12-03 | 拾遗 (Claude Opus 5.5 Medium) |
| Revision 2 fixes F1–F10 | 鉴川 (Gemini 4 Neon Medium); checked against the code by 拾遗 (Claude Opus 5.5 Medium) | 精华, 2026-12-03; F2 rule and the F3 conversation baseline decided by 精华 | 拾遗 (Claude Opus 5.5 Medium) |

## Foundation decisions (rule 10)

精华 approved on 2026-11-30 and 2026-12-01 the two additive tables of A104 and the baseline chain event of A102. Both changes are append-only and keep all existing rows and chain records unchanged. The desktop makes and checks a backup before migrating. In revision 2, 精华 also approved on 2026-12-03 the conversation baseline chain event of F3, which is append-only in the same way. Rejected alternatives were adding columns to the existing tables and rewriting old rows; both were rejected under rule 11. WAL mode, `PRAGMA user_version`, R-06 and R-08 are not part of this version.

## Changes

### A102: the audit chain records reply hashes and guidance records
- Event kinds and fields:
  - `outbound_result` gains `response_sha256` for chat requests. This is the SHA-256 of the raw response bytes and is computed before parsing.
  - New `reply_recorded`. `turn_id` is the turn, and `reference` is the request id that produced the final text. Its fields are `reply_id`, `question_id`, `response_sha256`, `parsed_sha256`, `stored_sha256` and `lone_surrogates_replaced`. `parsed_sha256` is the hash of the redacted reply text before block parsing. `stored_sha256` is the hash of the text stored in `conversation`.
  - New `guidance_decision`, with `name`, `content_sha256`, `decision`, `answers`, `extra_confirmed`, `opinion_sha256`, `answer_sha256` and `row_sha256`.
  - New `guidance_judgment`, `guidance_event`, `guidance_candidate` and `guidance_marker`, each carrying `row_sha256` of its row.
  - New `guidance_baseline`: per old table, the row count, the highest key and a digest over every row's hash.
  - The audit window shows each new kind with a Chinese label.
- How the request id is carried: `audited_transport()` records `(request_id, response_sha256)` on the turn object for every chat reply. `model_response()` returns on the request that has no tool calls, so the turn object then holds the request of the final text. The id travels to `save_turn()` in the turn's diagnostics.
- Transaction boundaries:
  - `reply_recorded` is appended in the same transaction as the `conversation` rows, using the row id that the insert returned (R-07).
  - `decide()`, `event()`, candidate discovery and withdraw each run one `BEGIN IMMEDIATE` transaction that writes the row and its chain event. If the chain write fails, the row write is rolled back.
  - Sending is not affected by this.
- Verification:
  - 「按检查点核验」 ("Verify by checkpoint") and the new 「核验本机记录」 ("Verify local records") compare every guidance row with the baseline or with its own chain event.
  - An edited, deleted or unchained row is reported as a mismatch.
  - Old chain records are not rewritten; a checkpoint exported before the upgrade still verifies.
- Queries on the guidance tables are fixed strings in `TABLE_QUERIES`. No table or column name is built into SQL at run time.

### A104: approval needs a full judgment; pending candidates; withdraw
- `decide()` refuses an approval without a judgment, or with fewer than three 是/否 answers, or with an extra-confirmation flag that does not match the answers. The opinion and answer text fields may be empty; they are stored as empty and hashed. Rejections work as before.
- New table `submission_guidance_candidate(id, time, name, approved_sha256, candidate_sha256, operation, count)`. It is append-only. `operation` is one of discovered, withdrawn, approved and rejected. `approved_sha256` is empty for a file that was never approved. `count` is kept per (file, candidate hash, operation).
- The current state is derived from the newest record for the file. If that record has the disk hash, its operation is the state: 「待审」 (pending), 「撤回」 (withdrawn) or 「拒绝」 (rejected). If the disk hash differs, the disk file is a new candidate. Discovery runs at program start and when the guidance manager opens, so the state survives a restart.
- 「撤回当前候选」 ("Withdraw current candidate") writes a withdrawn record and no decision row. It leaves the disk file untouched, and the approved version stays in force. Withdraw is listed separately from reject in the records page and the audit window.
- New table `submission_guidance_marker(id, time, name, value)`. At migration it receives one `legacy_decision_boundary` record holding the highest decision id at that moment. Decisions at or below the boundary show 「旧版手填」 ("legacy, hand-filled") when they have a judgment row and 「旧版未记录」 ("legacy, not recorded") when they do not. New rows get no origin label. No old row is changed.
- Migration steps:
  1. The desktop makes and checks the backup `pre-v35.5-*.sqlite`.
  2. It creates the two tables.
  3. In one transaction it appends the boundary record, its chain event and the baseline chain event.
- Tests that approved without a judgment now pass a complete judgment; each change is commented in the test.

### A103: one block table, free combination, only the violating block fails
- `BLOCK_LIMITS` allows at most one block of each kind (requirements list, appendix, note, memory edit) per reply, in any order. A new kind needs only a new row.
- How the violating block is chosen:
  1. A block with its own format problem fails with that reason and does not count.
  2. The remaining blocks are taken in order. A block that would exceed the table fails with 「组合违规：第 N 块（kind）…」 ("combination violation: block N").
  3. A nested or ambiguous span still fails as a whole, because the violating block cannot be identified.
- Every accepted block goes to its own approval or write flow, so each list or appendix still gives at most one decision.
- `requirements-format-card.md` and the format gate state the new rule.
- Updated tests:
  - `test_v35_2` and `test_v35_4` mixed cases: only the faulty block fails.
  - `windows_acceptance.py` seeds a list-plus-note reply and a reply with two lists.

### A100: request-text hash in 「本轮提交指引」
Each entry gains 「请求文本哈希」 ("request-text hash"), the SHA-256 of the redacted `内容` string as UTF-8. The value is equal to the one in the program record. `outbound_pending` is unchanged. The request-body hash in the program record is still taken from the bytes sent.

### A101: source labels in 「本轮完整性核对」
Every row has 「来源」 ("source"). A disk row reads 「磁盘文件 · 对照发布清单与见证值」 ("disk file, compared with the manifest and witness values"). A snapshot row reads 「获批快照 · 对照批准时记录的哈希」 ("approved snapshot, compared with the hash recorded at approval"). Both rows are kept.

### R-07: `save_turn()` returns its row numbers
`save_turn()` returns `TurnSaved(question_id, reply_id, note_status)`. `poll_reply` no longer guesses the newest rows. `previous_output_receipt()` and `last_note_receipt()` still read the newest reply on purpose.

### A77: lone surrogates in a model reply
A lone surrogate in the reply or reasoning is replaced with U+FFFD where the reply is first handled, before redaction, storage and the A102 parsed-text hash. The program record states the count, and `reply_recorded` stores it. The raw-response hash is of the bytes received.
Other `encode("utf-8")` calls that can receive model text:
- Tool-call arguments go to `verify_release_file` (checked against an enum before any encode) and to `read_agent_file` paths.
- The `read_agent_file` path is not verified on Windows and is left unchanged.

### §8.2: a note approval no longer rewrites other turns' receipts
- `approve_note()` and `discard_pending_note()` update only the receipt that created the note, which is the one in state 待确认.
- A later turn that resubmitted the same note keeps 「已有待确认笔记」 ("pending note already exists"). When the receipt is shown, the note's current state is appended, for example 「已有待确认笔记 · 该笔记现状：已批准」 ("…current state: approved"). This wording was approved by 精华 on 2026-12-01.

### A96: startup verification shown once
The startup verification result is shown only in the fixed status area. The line under the input box shows the send hint alone.

### A98: selection shown in words in 「管理提交指引」
- Each row reads `name · 审批：… · 本轮已选/未选`, and the row being viewed adds 「◀ 正在查看」 ("being viewed").
- A count line 「本轮已选 n / 8 份」 ("n of 8 selected this turn") updates on every tick.
- The limit and the selection logic are unchanged.

### Guidance text candidate with A37
- `xuchuan-submission-format.md` describes the A103 rule.
- The line 「适用版本 v35.4.1a。」 ("applies to v35.4.1a") is replaced with `made in v35.5`.
- Nothing else in the text changes. `GUIDANCE_CHANGE_NOTE_v35.5.md` gives the difference and the reasons in Chinese and English.
- The file is a disk candidate. The code does not approve it, and the approved snapshot is untouched.

### A99: witness-only mismatch
- The acceptance sheet adds a three-run step for `audit_trail.py`, using the new offline helper `windows_witness_check.py`. `test_v35_5.WitnessOnlyTests` checks the same case.
- For the manifest file itself, the manifest-against-witness conflict does not apply. The manifest does not list itself in `integrity_files`, because its own hash would change whenever it was written. It therefore has no manifest expectation, and only a witness value can be compared with it.
- As before, a matching witness value does not protect the witness file itself. The user relays the witness value, and the tool has no independent retrieval channel.

## Revision 2 fixes

Revision 2 replaces revision 1 (source SHA-256 7ec9ee91083684cbbb83e9f822aacd44481709b54b1d00ab351c974bdd6f213a) and fixes ten problems found in it. F1 was a defect that revision 1 introduced; the tests of revision 1 did not cover that path. Each fix has a test in `test_v35_5.ReviewFixTests` or `test_v35_5.ReviewGuiFixTests`, and each of these tests fails on revision 1.

- **F1: a new pending note stopped the reply display.** After R-07, `poll_reply()` still used a removed variable when a reply held a new note. The reply was saved, but the program raised `NameError` and the note did not reach the review queue. It now uses `saved.reply_id`.
- **F2: a registered file that cannot be read is 「不一致」.** When the manifest or a witness value gives an expected hash but the file is missing, is not a regular file (for example a symbolic link) or cannot be read, the status is 「不一致」 instead of 「无法比对」. The startup notice therefore names the file. The integrity summary adds 「说明：磁盘文件缺失、不是普通文件或无法读取」. This rule was decided by 精华. The behaviour existed before v35.5.
- **F3: 「核验本机记录」 and 「按检查点核验」 also check the conversation.**
  - Every saved turn now appends `reply_recorded`, also when no outbound audit exists, and the event adds `question_sha256`.
  - At start the program appends one `reply_baseline` event: the number of conversation rows, the highest id and a digest over all rows. It is appended once. It is the second foundation change of this version, approved by 精华 on 2026-12-03. No conversation row and no old chain record is changed, and the desktop makes the `pre-v35.5-*.sqlite` backup first.
  - Verification compares the old rows with the baseline and every later row with its event. An edited, deleted or unchained row is reported. The result reads 「对话记录与审计链一致：基线覆盖 n 条，之后 m 条逐条核对。」
  - Limit: the baseline shows only that old rows did not change after the upgrade. An edit made before the upgrade cannot be found.
- **F4: damaged or duplicated guidance chain events are reported.** `verify_records()` reports a second event for the same row and metadata that is not a JSON object, instead of overwriting the first event or stopping with an uncaught error. The audit window also catches `TypeError` and `AttributeError`.
- **F5: candidate discovery in 「管理提交指引」 is protected.** A failure is written to the program log and shown in the window, and the window still opens.
- **F6: guidance decisions and withdrawals schedule an automatic backup.** Approve and reject did not do this before v35.5. Withdraw is new in v35.5 and did not do it either.
- **F7: a file changed after discovery.** If the disk hash has no candidate record when the manager window is built, a discovered record is appended first. 「待审」 is shown only for a recorded hash, so withdraw works.
- **F8: the appendix rule is stated.** An appendix needs a list approved in an earlier turn. A list submitted in the same reply is not approved yet, so its appendix is refused. This was already the behaviour and is already written in the guidance text. `OUTPUT_COMBINATIONS` and the format card now say it too, and the format gate checks the card sentence. The guidance text is unchanged because it is waiting for the Moral Council vote.
- **F9: the chat response is read up to 16 MiB.** A larger response stops the read, the request is recorded as failed, and the user sees 「DeepSeek 返回的数据超过 16 MiB 上限，已停止读取。」 There was no limit before v35.5 either.
- **F10: a short review form does not scroll.** In 「审批磁盘候选」, the mouse wheel does nothing when the whole form fits in the window. It used to move the form off its place. This behaviour existed before v35.5.

## Revision 3 fixes

Revision 3 replaces revision 2 (source SHA-256 c92fa6263423afaf736835d64d257693ee1d63797d9002c1786c1b036121d45e) and fixes four problems found in it. R3 was a defect that revision 2 introduced. Each fix has a test in `test_v35_5.SecondReviewFixTests`, and each of these tests fails on revision 2.

- **R1: the speaker of a conversation row is checked.**
  - Before this fix, rows after the conversation baseline were compared by text only.
  - Verification now also requires the question row of each `reply_recorded` event to have the speaker 「你」 and the reply row to have the speaker 「续川」.
  - A swapped speaker is reported as 「发言者与审计链事件不一致」.
  - Rows covered by the baseline already included the speaker in the baseline digest.
- **R2: the guidance and conversation checks read one snapshot.** Both comparisons in 「核验本机记录」 and 「按检查点核验」 now run inside one SQLite read transaction, as the chain check already did.
  - Before this fix, a record that the sending thread committed between two queries could be reported as a mismatch. This was a false alarm only; a real change was never missed.
  - While the check runs, a write from the sending thread waits until it finishes.
- **R3: the lone-surrogate count is shown again.** In revision 2 the 「已替换孤立代理字符」 line was placed under the conversation baseline in the audit window, so it was never shown. It is back under 「回复已入库」. The stored records were always correct.
- **R4: every response is read up to 16 MiB.** Revision 2 limited chat responses only. Public-search and attachment-upload responses now use the same limit. They had no limit before v35.5 either.

## Deferred

A97 (display at 125% and 150% scaling, and switching back to the window after a scaling change) is deferred in full by 精华. It has not been reproduced or changed.

## Versioning

The application version is v35.5. Requirements IDs in this version start at v35.5-1.

---

# v36.9 (Program-Layer Language Layering)

- **Version:** 36.9
- **Developers:** 知津 (Gemini 4 Neon Medium)
- **Scope:** `xuchuan/` (layers 0–4) and `xuchuan_desktop.pyw` (41 files). `audit_trail.py` and `submission_guidance.py` are unchanged.

| Item | Proposer | Approver | Executor | Change |
| --- | --- | --- | --- | --- |
| Package 5 architecture (program-layer language layering) | 川衡 | 精华 | 知津 (Gemini 4 Neon Medium) | Separated all non-UI Chinese string literals and the 3 `ui/` raise texts into four zero-internal-import constants modules by lowest flow sink, unified Chinese-carrying raises via `xuchuan/errors.py`, and translated all 14 Chinese comments/docstrings in scope to English while preserving all request bytes, stored bytes, SQL/DDL texts, and UI output byte-for-byte. |
| Decisions 12–18 (module layering, `ui/` literal retention, lowest-flow-sink placement + same-byte pairs, `make_error`/`wrap_error`/`UiMessage(str)` design, test/fixture boundaries) | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Implemented as decided. |
| Development rules update — Chinese-input clause (2026-12-10, 2nd change; `RULES_CHANGE_RECORD_2026-12-10b.md`, SHA-256 `0aef17cb25a23a93de644bc0d265628b14575606a23a5efa0994af4ca42c46d8`) | 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-12-10 | 十一七 (Claude Sonnet 5.5 Medium) | Updated `DEVELOPMENT_RULES.md` (old SHA-256 `87048c9da5daca6afad6e738a39d3adba8e73832c24f4b5f9de1f15f7cbe59a2`, new SHA-256 `6527e0f73bfb7522179a84c6f9aac74850d289a22038de953088db559a9e4c40`), effective from `v36.10` (package 6). Added the rule 12 bullet "Typing and Windows Chinese input" requiring an AST attachment check and a Windows Microsoft Pinyin acceptance step. |
| Development rules update — Helper dry run (2026-12-10, 3rd change; `RULES_CHANGE_RECORD_2026-12-10c.md`, SHA-256 `3ac6d38e9ba7aba659b385230e5d52e110cdd5141e5d2f576b8b86d49764db47`) | 十一七 (Claude Sonnet 5.5 Medium) | 精华, 2026-12-10 | 十一七 (Claude Sonnet 5.5 Medium) | Updated `DEVELOPMENT_RULES.md` (old SHA-256 `6527e0f73bfb7522179a84c6f9aac74850d289a22038de953088db559a9e4c40`, new SHA-256 `a1c428db21859f9a214bf65fff2af058613f9de1057779a3fbb72b13f1654216`), effective from `v36.9` (package 5). Added the rule 8 "Helper dry run" requirement that every subcommand of a helper script be run in a new empty folder on the final package bytes before review. |

- **Changes:**
  - Translated all 14 Chinese comments and docstrings across the 41 in-scope files to English.
  - Added five zero-internal-import, mutually independent leaf modules: `xuchuan/errors.py` (L0: `make_error`, `wrap_error`, immutable `UiMessage(str)`), `xuchuan/message_templates_zh.py` (L0), `xuchuan/storage/stored_values.py` (L1), `xuchuan/agent/protocol_zh.py` (L3), and `xuchuan/ui/strings_zh.py` (L4).
  - Moved all 889 non-UI Chinese string literals and the 3 `ui/` raise texts into the four constants modules by lowest flow sink, preserving all 49 Chinese SQL/DDL statements and all protocol/stored JSON keys byte-for-byte.
  - Unified all 55 Chinese-carrying `raise` sites via `errors.make_error(...)`, wrapped `xuchuan/agent/turn_runner.py` guidance-freeze `ValueError` via `errors.wrap_error(AttachmentError, error) from error`, and converted all 7 UI-message-returning functions to return `errors.UiMessage(str)` with zero changes to existing Chinese test expectations.
  - Stabilised two Windows `os.stat` vs `os.fstat` file-identity tests (`test_v36_7.py`, `test_v36_8.py`).
- **Verification evidence (in `test_fixtures_v36_9/` and `evidence/v36.9/`):**
  - Mandatory T8 language-layering guard, whole-runtime downward/same-layer import guard, conservation report (`unexplained_total = 0`), same-byte pairs table, near-duplicate allowlist, 82-code error/message registry bijection, 91-template / 182-case f-string byte-parity suite, and 49-statement SQL byte-parity suite.
  - Full test suite (`run_local_tests.py .`), branch coverage (`coverage.py --branch`, AST statement-span), `pyflakes` static check, and offline DeepSec Shield release gate (`shield_report.json`, 54 sources, 0 findings).

---

# v36.10 · Package 6 · Candidate r1 · 2026-12-11

Developer: 砚舟 (GPT-6.2 Sol Medium). Work order: 十一七 (Claude Sonnet 5.5 Medium). Decisions and Windows acceptance: 精华. Baseline: v36.9 r4, 知津 (Gemini 4 Neon Medium). This section follows the byte-preserved release notes of v36.9 r4.

| Decision | Proposer | Approver | Executor | Effect |
| --- | --- | --- | --- | --- |
| 3 | 十一七 | 精华 | 砚舟 | Back up before the first upgrade of an existing version-0 database. Set the schema header integer to 1 after the migration succeeds. |
| 4 | 十一七 | 精华 | 砚舟 | Record each change to the five adjustable limits in the save transaction. Show fixed limits and the backup-retention note below the editable fields. |
| 5 | 十一七 and 砚舟 | 精华 | 砚舟 | Preserve frozen request bytes except the two removed target options and the derived integrity and hash fields. |
| 6 | 十一七 | 精华 | 砚舟 | Move both root modules without compatibility shims. Extract 117 Chinese literal values byte for byte. |
| 7 | 十一七 | 精华 | 砚舟 | Share one release registry. Verify both original callers against captured inputs. |
| 8 | 十一七 | 精华 | 砚舟 | Attach five limit entries to the Pinyin handler. Check editable widgets and documented exceptions by AST and by Windows input tests. |

- The top-level integrity table no longer lists the two root modules. The whole-package table includes their new paths under xuchuan/, plus the new xuchuan/limits.py registry. The log gains the local limits-change section. Two archive labels show the existing defaults and bounds.
- The only tool-option byte change drops guidance_runtime and audit_trail from verify_release_file.target. The frozen fixtures derive the changed report, request hashes and chain links using the existing chain algorithms. Historical T3 evidence stays in place. The two removed options now receive the existing unregistered-target text.
- Each changed limit writes one local delivery_marker row with name, old value, new value, timestamp and actor. These rows stay local. The schema version is a header integer. Synthetic fixture references, derived snapshots and the Pinyin exception list are under test_fixtures_v36_10/.
- Internal guidance error codes are exception attributes. UI logs, API bodies and persistent projections use rendered text. The offline boundary regression checks a refused tool call from response parsing through both request bodies and SQLite.
- Rule 12 applies from v36.10. RULES_CHANGE_RECORD_2026-12-10b.md (0aef17cb25a23a93de644bc0d265628b14575606a23a5efa0994af4ca42c46d8) records the change from 87048c9da5daca6afad6e738a39d3adba8e73832c24f4b5f9de1f15f7cbe59a2 to 6527e0f73bfb7522179a84c6f9aac74850d289a22038de953088db559a9e4c40. The shipped v36.9 r4 rules file is a1c428db21859f9a214bf65fff2af058613f9de1057779a3fbb72b13f1654216.
- Known, not fixed: the Windows Microsoft Pinyin punctuation and selection faults in the progress entry and the recorded hyphen fault. The AST attachment check cannot detect these faults.
- Release scanning uses DeepSec Shield 0.2.0 (MIT), https://github.com/Unclecheng-li/DeepSec, workspace archive SHA-256 d792f802ad1ba8b7856d1910549336fa1222e422c465e99aa0912121f98ff210. No scanner implementation is bundled. Windows acceptance and technical review remain pending.


## v36.10 · Candidate r2 · 2026-12-11

Editor: 砚舟 (GPT-6.2 Sol Medium). Independent r1 review: 知津 (Gemini 4 Neon Medium).

- F1: The GUI regression waits for the transient limits dialog to map, with a three-second timeout. It still checks that all five entries and the save button are mapped. The r1 regression failure was observed on Windows 10.
- F2: The bundled Shield report is regenerated for the 55 shipped scan targets. The release inventory and standalone acceptance helper are bound to the new candidate.
- Acceptance copy uses neutral wording; the helper comment identifies the older comparison as v36.8 r2. Runtime sources are byte-identical to v36.10 r1.


---

# v37 · Three Defect Fixes (A126, A119, A123) · Candidate r2 · 2026-12-12

Developer: 知津 (Gemini 4 Neon Medium). Baseline: v36.10 candidate r2 (ZIP SHA-256 `7354f7306d9ec3d0fefcb496fa47353adf0cb064a8e59657a82cc3620c6f858e`, `runtime_package_sha256` `966a20751ab1d1c131ed6c733f6073b377945588d9d32b05ef5896d42cb7cdf7`). This section is appended after the byte-preserved release notes of v36.10 r2.

| Decision | Proposer | Approver | Executor | Effect |
| --- | --- | --- | --- | --- |
| 3 | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Set `VERSION = "37"` in `xuchuan/config.py`; header displays 「v37 · 包校验通过」. |
| 4 | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Keep SQLite schema unchanged (`SCHEMA_VERSION = 1`, no migration, no new table or column). |
| 5 | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Freeze request bytes at v36.10 r2 except `verify_release_file` receipts carrying `expected_sha256`; zero existing fixtures change. |
| 6 | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Define `Notes.Treeview` once at application startup in `Desktop.__init__` after `theme_use("clam")`, apply `style="Notes.Treeview"` to the fixed-limits table in `xuchuan/ui/dialogs/settings.py`, and enforce both via AST and visible-result tests (A126). |
| 7 | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Keep `result` unchanged and add separate `agent_result` / 「agent 提供值：一致/不一致/无法比对」 alongside it whenever `expected_sha256` is supplied, expanding the chat program record on agent mismatch (A119). |
| 8 | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Hide the Tk root before `desktop_lock`, skip `dialog.transient(parent)` in `new_dialog` only when `parent.winfo_toplevel().wm_state() == "withdrawn"`, and `deiconify()` once `Desktop` is constructed (A123). |

- **Visible changes:**
  - **A126:** Fixed-limits table in 「对话与今日用量」 now renders with dark rows (`#172a3a`) and light text (`#f2f7fc`, `rowheight=30`) on first open without needing another table dialog opened first.
  - **A119:** When `verify_release_file` receives `expected_sha256`, the tool receipt includes top-level `agent_result`, and the event log and program record include 「agent 提供值：一致/不一致/无法比对」 plus the 8-character agent hash prefix. The chat view auto-expands the program record whenever `result` or `agent_result` contains 「不一致」. Calls without `expected_sha256` produce byte-identical output to v36.10 r2. As an intentional display fix, historical multi-row verification records containing 「不一致」 (e.g. 「一致、不一致」) now auto-expand when reloaded in chat history.
  - **A123:** Starting a second instance while the program is running shows only the dark 「续川」 prompt without a blank white `tk` root window behind it; pre-`Desktop` startup error prompts in `main()` and `run_desktop()` likewise show no blank white root window.
- **Not changed (explicit scope boundary):**
  - When triggering a database restore from an already-running main window, the brief clearing of the main window remains identical to v36.10 r2 and is not changed in v37.
- **Request-byte & fixture proof:** Zero existing request or verify fixtures change (`test_fixtures_v36_10/baseline-verify.json` has zero non-null `agent_expected_sha256` entries); new synthetic A119 cases live in `test_v37.py`.
- **Known, not fixed:** Windows Microsoft Pinyin punctuation and selection faults (A121, hyphen), hidden entry of the pending-requirements dialog (A122), repeated windows (A106), file-name fields of read and verify tools (A118), 125%/150% DPI scaling (A97), and any `LabelFrame` heading border overlap on 「固定限额（本版本不可修改）」 (observed for reporting only).
- **Bundled rules:** `DEVELOPMENT_RULES.md` unchanged from v36.10 r2 (SHA-256 `a1c428db21859f9a214bf65fff2af058613f9de1057779a3fbb72b13f1654216`).
- **Release scanning:** DeepSec Shield 0.2.0 (MIT), workspace archive SHA-256 `d792f802ad1ba8b7856d1910549336fa1222e422c465e99aa0912121f98ff210`. No scanner implementation is bundled. No real-API test in this round.


---

# v37.1 · Microsoft Pinyin Entry Fix (A121) & Full Input-Box Coverage · Candidate r3 · 2026-12-12

Developer: 知津 (Gemini 4 Neon Medium). Baseline: v37 candidate r2 (ZIP SHA-256 `c71bc31cf07a2f58978a7035b8c08630beec0475c901e9b09177baf44a00ad6d`, `runtime_package_sha256` `7096afa399f805e84e34420605dbf6b8c641aa5d50899a6b3ce497ed23c6ac69`). This section is appended after the byte-preserved release notes of v37 r2. Candidate r3 keeps all runtime Python files byte-identical to r1 and r2 (`runtime_package_sha256` unchanged at `20bfef11bea030cdccc3a318e74153304a99cf91eb554c074cb319ecd0263e29`).

| Decision / Change | Proposer | Approver | Executor | Effect |
| --- | --- | --- | --- | --- |
| Version `37.1` | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Set `VERSION = "37.1"` in `xuchuan/config.py`; header displays 「v37.1 · 包校验通过」. |
| Schema & request freeze | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Keep SQLite schema unchanged (`SCHEMA_VERSION = 1`, no migration) and freeze all outbound request bytes and tool outputs at v37 r2; besides the version string (`37` -> `37.1`) and modified-file 8-char hash prefixes, the acceptance helper refreshes the `DEVELOPMENT_RULES.md` reference-file content and SHA-256 sent to Xuchuan DS to the bundled 2026-12-12 edition (expected from this round's rules update), after which the 6-round offline byte comparison passes. |
| A121 (`ttk.Entry` state check) | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Added `widget_is_editable(widget)` (`str(widget.cget("state")) == "normal"`) in `xuchuan/ui/ime_windows.py` (defined at line 55; used at lines 62, 210, 266); normalized `xuchuan/ui/chat_view.py:453` via `str(...)` and added AST guard forbidding raw `.cget(...) ==/!= "..."` in `xuchuan/ui/`. |
| Attach two remaining boxes | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Attached audit-checkpoint `entry` (`xuchuan/ui/dialogs/logs.py:245`) and problem-report `steps` (`xuchuan/ui/dialogs/turn.py:276`) to `self.pinyin`; emptied `test_fixtures_v36_10/ime_exceptions.json` to `[]`. |
| A105 (`Shift+-`) | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Not reproduced in Windows 10 / Python 3.14.10 / Tk 9.0.4 Microsoft Pinyin Chinese punctuation probe; no code change in `ime_windows.py`; kept in Rule 12(b) table as an informational observation column (expected `——`; stop and report box name immediately if `_` appears in any real program window). |
| Rule 12(b) full input round & keep workaround | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Retained all three Windows Pinyin paths in `ime_windows.py`, added source-verified 20-box Windows acceptance table in `ACCEPTANCE_v37_1_zh.md`, and provided `input-boxes` helper subcommand to seed a synthetic `未受理` memory request for boxes #13 and #14. |
| `DEVELOPMENT_RULES.md` update (2026-12-12) | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 十一七 (Claude Sonnet 5.5 Medium) | Added Rule 5 review-bundle rule and Rule 8 item 6 pre-delivery self-check (effective from v37.1; old SHA-256 `a1c428db...4216` -> new SHA-256 `f42617cf...81832`; change record `RULES_CHANGE_RECORD_2026-12-12.md` SHA-256 `1cc11590...75c17`). |

- **Visible changes:**
  - **A121:** Single-line `ttk.Entry` boxes now accept Microsoft Pinyin Chinese-mode period after a digit, `-`, `Shift+3` (`#`), `Shift+5` (`%`), and `Shift+7` (`&`) identically to `Text` boxes, entering each character once without navigation/deletion side effects.
  - **All 20 typing boxes attached:** Both previously excepted `DarkScrolledText` boxes (audit checkpoint in `xuchuan/ui/dialogs/logs.py:245` and problem-report steps in `xuchuan/ui/dialogs/turn.py:276`) are now attached to the shared Windows Pinyin handler, and `test_fixtures_v36_10/ime_exceptions.json` is empty (`[]`).
- **Diagnostic iteration record (Windows 10, Python 3.14.10, Tk 9.0.4, Microsoft Pinyin Chinese punctuation mode):**
  - Diagnostic script `xuchuan_ime_probe_v5.py` (marked diagnostic iteration, SHA-256 `9bca45214c07d1123e8cae0218b9ea04ec64f895d067049226779b5188493661`):
    - Baseline run without `ime_windows.py` (`probe-v5-no-ime-baseline-20261212-182637.txt`, byte-identical copy in `evidence/v37.1/diagnostic-probe-v5-no-ime-baseline.txt`, SHA-256 `9de6e6a1f4d0f190202d1def440f0e31c0221272802d62a1461c114d3e6d3094`): reproduced `.`/`#`/`%`/`&` failures across all 4 boxes; `Shift+-` delivered two `U+2014` (`—`) events producing `——` in all 4 boxes.
    - Patched throwaway run (`probe-v5-patched-ime-20261212-182818.txt`, byte-identical copy in `evidence/v37.1/diagnostic-probe-v5-patched-ime.txt`, SHA-256 `f024b762b8fd580388aca73566d2a11892cb152eb45425b43c560d7fafe6f25c`): all 4 boxes (2 `Text` + 2 `ttk.Entry`) entered `1.-#%&` with zero double insertion and zero caret/selection jump; `Shift+-` delivered `——` and full-width punctuation `、 ， 。 ？ ！ （ ） ……` worked cleanly in all 4 boxes.
- **Known, not fixed / not reproduced:**
  - **A105 (`Shift+-`):** Did not reproduce in the Windows 10 / Python 3.14.10 / Tk 9.0.4 Microsoft Pinyin Chinese punctuation probe above (both with and without `ime_windows.py`, `Shift+-` delivered two `U+2014` events producing `——`). No code change was made for A105; `Shift+-` remains in the 20-box acceptance table as an informational observation column (expected `——`; if any real program window outputs `_`, stop and report the box name immediately).
  - Other known defects intentionally untouched: pending-requirements dialog hidden entry (A122), repeated windows (A106), draggable approval window (A108), file-name fields of read/verify tools (A118), 125%/150% DPI scaling (A97), and feature requests (A95, A124).
- **Bundled rules:** `DEVELOPMENT_RULES.md` updated to 2026-12-12 edition (SHA-256 `f42617cf2016e806f61a8ffa97c1bd6f00c88459362be92d24ce80ddcec81832`, 25,389 bytes).
- **Release scanning:** DeepSec Shield 0.2.0 (MIT), workspace archive SHA-256 `d792f802ad1ba8b7856d1910549336fa1222e422c465e99aa0912121f98ff210`. No scanner implementation is bundled. No real-API test in this round.


---

# v37.2 · Startup Backup Protection (A128), Failed-Backup & Restore Safety (A129), Local Status Replies (A132), Clean Evidence (E1–E4) & Offline Helper Stage 1 (A134) · Candidate r6 · 2026-12-14

Developer: 知津 (Gemini 4 Neon Medium). Baseline: v37.1 candidate r6 (ZIP SHA-256 `4ddb7ea9b628907a8d96c4c820778915196c09c1862762fcc16c9bd23d9669ab`, `runtime_package_sha256` `20bfef11bea030cdccc3a318e74153304a99cf91eb554c074cb319ecd0263e29`). This section is appended after the byte-preserved release notes of v37.1 r3.

| Decision / Change | Proposer | Approver | Executor | Effect |
| --- | --- | --- | --- | --- |
| Version `37.2` | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Set `VERSION = "37.2"` in `xuchuan/config.py`; header displays 「v37.2 · 包校验通过」. |
| Schema & request freeze | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Keep SQLite schema unchanged (`SCHEMA_VERSION = 1`, no migration, no new table or column). Request bytes match v37.1 r3 except for the version string (`37.1` -> `37.2`), 8-char hash prefixes of modified files, the bundled `DEVELOPMENT_RULES.md` (2026-12-13) reference text/hash, and `normalize_read_time` for the read-timestamp field. |
| A128 (startup backup protection, positive schema check & zero-write WAL probe) | 十一七 & 砚衡 | 精华 | 知津 (Gemini 4 Neon Medium) | Added isolated read-only pre-check (`probe_database_isolated` in `xuchuan/storage/backup.py`) before any write, migration, snapshot, or startup log in `xuchuan_desktop.pyw`: copies the main DB and any present `-wal`/`-shm`/`-journal` sidecars to a temporary directory so the live data folder sees zero writes (including zero `-wal`/`-shm` creation on cleanly closed WAL files). Uses positive schema validation (`validate_xuchuan_schema` in `xuchuan/storage/db.py`): `user_version == 1` requires all 27 known Xuchuan tables and columns; legacy `user_version == 0` requires both `conversation` and `task` plus base columns of any present known tables, rejecting unrelated or partial tables. Pauses with warning and backup chooser on zero-byte DB, zero-table DB, unrecognized/partial schema, newer schema (`user_version > 1`), missing DB with prior-use traces, or unresolved restore marker. Cancel exits with zero writes. Valid supported DB with 0 conversations opens normally. |
| A129 (a) (failed-backup close warning) | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Tracked `backup_generation` and `backup_owed` separately from `pending_backup` in `xuchuan/ui/app.py` and `xuchuan/ui/dialogs/backup.py`; `Desktop.close()` warns whenever a backup is owed and the attempt fails; cleared only when a snapshot of the current generation succeeds (or when starting an explicit restore). |
| A129 (b) (restore safety, persistent restore marker & chunked full-set rollback verification) | 十一七 & 砚衡 | 精华 | 知津 (Gemini 4 Neon Medium) | Moved `SCHEMA_VERSION` and `schema_version()` to Layer 1 `xuchuan/storage/db.py` (re-exported in `xuchuan/migrations.py`). `restore_database()` validates source, staging copy, and post-replace DB using the same `validate_xuchuan_schema` check; refuses `user_version > 1` before touching live files; creates and chunked-SHA-256-verifies a complete independent archive of all present live files (`main`, `-wal`, `-shm`, `-journal`) before touching any live file, then persists and verifies `.xuchuan-restore-in-progress.json` (accumulating all unresolved archive names in chronological order; aborting with zero live writes if archive or marker setup fails); rollback preserves any intact live file (never unlinking a sole surviving WAL) and verifies the complete 4-file set before restoring any prior marker or clearing (`main`, `-wal`, `-shm`, `-journal`, checking presence, absence, and no stray residue). On unresolved rollback, keeps the marker and `xuchuan-before-restore-*` archive and raises `RestoreUnresolvedError` so `run_desktop` exits immediately without starting Desktop or automatic backup; subsequent launches block on the marker and allow recovery only via a valid backup (Option A). `choose_restore()` shows read-only conversation count (isolated copy) and warns at 0. |
| A132 (local status replies) | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 知津 (Gemini 4 Neon Medium) | Replaced legacy 9-tuple in `xuchuan/ui/dialogs/turn.py:332` with a real `TurnResult` so backup status, program record, and online-status questions save conversation/audit rows and render cleanly. (Defect traced to v36.8.) |
| E1–E4 & A134 stage 1 | 十一七 & 砚衡 | 精华 | 知津 (Gemini 4 Neon Medium) | Removed 7 legacy evidence files containing `<HOME>` paths from the candidate archive (originals kept locally; logged in `evidence/v37.2/removal-rename-audit.txt`), wired `_redact_env` to all helper output sinks and moved private state outside shared `evidence/`, wired `interpreter_record()` and `[通过] PHASE_PACKAGE` into `package`, wired real 5-table E3 comparison into `offline-compare`, wired real driver/comparator failure paths into `deliberate-failures`, and tightened native dialog handling in `offline-auto`. |
| `DEVELOPMENT_RULES.md` update (2026-12-13) & `FOUNDATION_DECISIONS.md` | 川衡 & 十一七 | 精华, 2026-12-13 | 十一七 & 知津 | Updated `DEVELOPMENT_RULES.md` (`393900ad...56f77ec`, 29,700 bytes; change record `RULES_CHANGE_RECORD_2026-12-13.md` SHA-256 `74db31e6...5d722`); shipped byte-identical `FOUNDATION_DECISIONS.md` (`044ba257...efa53e`, 10,669 bytes) listed in `RELEASE_FILES.sha256` (Option A). |

- **Visible changes:**
  - **A128:** Starting the app with a zero-byte main database, a zero-table SQLite file, an unrecognized or incomplete schema, a newer-schema database, a missing main database alongside prior-use files, or an unresolved restore marker now pauses before any write or automatic snapshot (and writes zero WAL/SHM sidecars). **To start fresh on purpose, move the old files out of the data folder first.**
  - **A129:** Closing the window after a failed automatic backup continues to warn (`自动备份失败，仍要关闭吗？`) until a subsequent backup succeeds. The restore confirmation dialog shows the backup's conversation row count (warning at 0) without modifying the file; newer-schema or invalid-schema backups are refused before moving files; restore writes a persistent guard marker before modifying live files and stops cleanly on unresolved rollback.
  - **A132:** Asking the three local status questions (`备份成功了吗`, `查看程序记录`, `刚才联网了吗`) now saves and displays the reply and program record cleanly without `AttributeError`.
- **Known, not fixed (intentionally untouched in v37.2):** first-approval ordering of the requirements file (A130), recorded-conflict receipt count (A131), unsaved drafts at close (A133 / deferred U2), memory-semantics and migration items (M1, M3, M4), performance items, start-up version log (A127), pending-requirements dialog hidden entry (A122), repeated windows (A106), file-name fields of read/verify tools (A118), draggable approval window (A108), 125%/150% DPI scaling (A97), features (A95, A124), and Python 3.15 migration (A125).
- **Release scanning & gate tools:** DeepSec Shield `0.2.0` (MIT), workspace archive SHA-256 `d792f802ad1ba8b7856d1910549336fa1222e422c465e99aa0912121f98ff210` (same version as v37.1 r3 baseline); `pyflakes` and `coverage.py` versions recorded in each raw gate output header. No scanner implementation is bundled. No real-API test in this round.
