# v35.4.2 candidate revision 3 — 2026-11-29

## Attribution

| Work order item | Proposer | Approver (2026-11-29) | Executor |
| --- | --- | --- | --- |
| A89 (A60), A90 (A61), A91 (A62), A92 (A63), A93 (A64), A94 (A65) | 拾遗 (Claude Opus 5.5), compiled and renumbered by 十一七 (Claude Sonnet 5.5 Medium) | 精华 | 砚舟 (GPT-6.2 Sol Medium) |
| A28 | 精华, wording proposed by 砚舟 | 精华 | 砚舟 (GPT-6.2 Sol Medium) |
| A37 | 十一七 (Claude Sonnet 5.5 Medium) | 精华 | Assigned at public release |
| 8d, 8e | 砚舟 (GPT-6.2 Sol Medium) | 精华 | 砚舟 (GPT-6.2 Sol Medium) |
| 8f | 拾遗 (Claude Opus 5.5), confirmed by 砚舟 | 精华 | 砚舟 (GPT-6.2 Sol Medium) |

## Changes

- A89. Program records under replies fold by default. Pending human decisions stay visible. Program-generated failures, integrity mismatches and receipt anomalies open the record. Full stored records are still available.
- A90. Runtime integrity checks compare the version, source name and source and notes hashes. The packaging check verifies the attribution against the manifest's developer entry.
- A91. The integrity tool reads local witness values for every registered file. It presents the witness expectation and source and retains any distinct manifest expectation. Any conflicting expectation makes the program-side result a mismatch. Both four-column and legacy seven-column witness rows are supported. A matching value does not protect the witness file itself. The user relays the witness value and the tool has no independent retrieval channel.
- A92. Test file I/O uses explicit UTF-8. The list of affected calls is in the test results.
- A93. The Windows sheet includes the PowerShell 5.1 witness command, pytest entry point and separate disposable copies for byte-changing tests.
- A94. The five inherited failures were diagnosed and their tests were updated with user approval. The test results document each original assertion and its replacement.
- A28. Guidance approval records can include the original local opinion, the approver's response and three judgments. A positive answer requires an additional confirmation to approve. The new metadata table is additive and the desktop creates and validates a backup before migration. The approved snapshot mechanism and one-turn selection continue to apply.
- A37. The public README and repository About display are scheduled for public release after acceptance. The bundled guidance text and example identifier retain their v35.4.1c bytes.
- 8d. A failed audit finalisation keeps a received response and reports the affected request in the local program log. The pre-send audit write remains mandatory.
- 8e. Startup synchronisation preserves a differing disk requirements archive and logs the conflict. A missing disk archive can still be recreated from an approved database record. Recovery evidence uses synthetic databases.
- 8f. An unexpected worker exception now returns a terminal error to the interface. The status notice and local log contain a generated identifier without the raw exception or request data.

The unchanged v35.4.1c guidance states v35.4.1a and uses v35.4.1a-1 in its example. Its body is not used as a runtime version marker.

## A–B–A review corrections

Reviewer: 鉴川. Scope and decision: 精华. Implementation and self-verification: 砚舟 (GPT-6.2 Sol Medium). The application version remains v35.4.2 as approved, with candidate revision 2 identifying these bytes. Final review and Windows acceptance are pending.

| Review report item | Disposition |
| --- | --- |
| 2, 3 | Audit write failure during cancellation preserves the cancellation result. Audit write failures reach a separate UI notice even if the request fails and the local program log cannot be written. A mandatory pre-send audit failure still prevents transport. |
| 4 | Unexpected worker errors carry a reference, exception type and project filename/line. The exception message and local paths are excluded. |
| 5, 6 | Startup conflicts between the requirements archive and the database produce a fresh log event and a visible warning. Both originals are preserved. |
| 7 | The guidance review form scrolls while action buttons remain visible. All four inputs use the existing Windows IME integration, and both multiline controls use the editor's caret placement handler. |
| 8 | A stale note approval cannot report a successful decision or replace the recorded outcome. |
| 9 | Open requirements and appendix views refresh after new submissions and decisions. Appendix selection is retained by archive ID. |
| 10 | The settings command reuses its existing guidance manager. Approval at the selection limit records the decision and leaves the new file unchecked, with a notice. |
| 11 | The local problem section has a heading and spacing. |
| Windows IME incident | The Win32 message callback now reads the ctypes field `MSG.hWnd`. |
| 1 / R-02 | Deferred by 精华. |
| 12 | Closed as a wording review. `DeepSec` refers to Shield. |

The Windows checklist contains the new manual cases. Archive recovery and external calls in local tests use synthetic records and a mocked transport. The public repository update under A37 remains scheduled after acceptance.

## Second A–B–A review corrections

Reviewer: 鉴川. Scope and decision: 精华. Implementation and self-verification: 砚舟 (GPT-6.2 Sol Medium), 2026-11-29. This is candidate revision 3 of v35.4.2.

| Review item | Change |
| --- | --- |
| 1 | A disk-only requirements file remains available as a file import without a conflict warning. Two differing archives still produce a warning. |
| 2 | Worker diagnostics normalize registered project paths and traceback filenames before matching, including Windows case and relative paths. Diagnostics still expose only the registered basename and line. |
| 3 | A successful requirements approval clears the old startup archive warning. Failed or rejected decisions leave it visible. |
| 4 | Open automatic-note windows refresh after an item decision, keeping the selected note ID and updating the available actions. |
| 5 | Both entrances share one guidance manager. Opening it from a modal approval moves the unsaved selection into that dialog and restores the parent's grab and keyboard focus on close. |
| 6 | The guidance review form handles the mouse wheel on its outer controls and preserves the native scrolling of its text fields. |

The package retains revision 2's test evidence. The current test record binds results to the revision 3 source. Windows and live API acceptance remain pending.
