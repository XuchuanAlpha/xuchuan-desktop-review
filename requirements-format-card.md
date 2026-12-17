# Requirements-list format

The first line starts with the exact requirements ID provided by the program.
For every open item use four consecutive lines. Blank lines between items are optional.

```text
## A7 [P1]
现象与证据：Describe what happened and cite the evidence.
预期行为：Describe the expected result.
验收测试：Describe how the user can verify it.
```

Use one line per field and a unique item ID. Move separate rationale to an appendix.
The requirements body defaults to 8,192 UTF-8 bytes. The appendix body defaults
to 12,288 UTF-8 bytes. The user may configure both limits. The identifier line is
included in the byte count. A reply may hold at most one block of each kind
(requirements list, appendix, note, memory edit) in any order. A second block of
the same kind is not accepted; the other valid blocks proceed. Ordinary prose may
precede the first block.
The first line of an appendix must
be the approved list identifier, a single space, and Appendix, for example
v35.3-1 Appendix. An appendix needs a list approved in an earlier turn. A list
submitted in the same reply is not approved yet, so its appendix is not accepted.
The approved archive is read-only in the application.
