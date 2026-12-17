# 续川桌面程序 v37.2（审查候选包公开快照）

这是续川桌面程序 v37.2 候选包（r6）的公开审查快照。快照只保留与程序运行和完整性核对有关的文件，测试、证据和验收记录没有放进来。

快照里的每个文件，字节都与候选包 r6 里同名的文件完全一致。候选包 r6 的完整 ZIP 为 2,011,099 字节，SHA-256 为：

`ac4c81f69dae5dc9db2e261ec3669a8959b8c5a10ae546debe4e5632f92e7529`

## 这是什么

续川是一个本地运行的 Windows 桌面程序，用来保存与 AI 助手的对话、需求单和附录，并在联网时把请求发给外部模型服务。数据库和备份都在本机。程序只用 Python 标准库（Tkinter、SQLite），不需要安装任何第三方包。

清单 `xuchuan_release_manifest.json` 里的状态仍是 `review_candidate`，所以程序启动后显示的是“候选包哈希已校验”。这是有意保留的：公开的文件与测试过的文件逐字节相同，没有改动清单。

## 里面有什么

- `xuchuan_desktop.pyw`：程序入口。
- `xuchuan/`：程序本体，48 个 Python 文件。
- `xuchuan_release_manifest.json`：版本清单，记录各文件的 SHA-256。
- `xuchuan-release-notes.md`：发布说明。
- `DEVELOPMENT_RULES.md`：开发规则。程序启动时会核对它的哈希，所以一并公开。
- `requirements-format-card.md`、`EXAMPLE_requirements_list.md`、`EXAMPLE_appendix.md`、`xuchuan-submission-format.md`：需求单格式说明、示例和随程序提供的格式指引。程序会核对它们的哈希。
- `RELEASE_FILES.sha256`：本快照每个文件的 SHA-256，用 `sha256sum -c RELEASE_FILES.sha256` 可以核对。

## 怎样核对

在 Windows PowerShell 里，对任一文件：

```
Get-FileHash -Algorithm SHA256 .\xuchuan_desktop.pyw
```

把结果与 `RELEASE_FILES.sha256` 里同名文件的一行比较。在有 `sha256sum` 的环境里，直接在快照根目录运行 `sha256sum -c RELEASE_FILES.sha256`，应当全部显示 OK。

`xuchuan/` 下 48 个 `.py` 文件合起来的哈希（`runtime_package_sha256`）写在清单里，程序启动时会自己重算并核对。

## 怎样运行

需要 Windows 10 和 Python 3.14。把整个快照文件夹放到一个你自己的位置，双击 `xuchuan_desktop.pyw`，或在命令行运行 `pyw -3.14 xuchuan_desktop.pyw`。

数据库 `xuchuan.sqlite`、备份文件夹 `xuchuan_backups` 和需求单文件会生成在入口文件旁边。请先用自己准备的测试内容试用，不要把重要数据放进去后才发现用法不合适。使用联网功能前请自己评估：对话内容会发送到所配置的外部模型服务。

## 验收状态

- 离线验收：已在 Windows 10 + Python 3.14 上通过（2026-12-14）。
- 接入真实 API 的测试：已通过（2026-12-14）。
- 这是审查候选包，不是正式发布版。欢迎核对、审查和反馈。

## 已知的文字错误（不影响程序运行）

- `xuchuan-release-notes.md` 的 v37.2 一节把基线写成“v37.1 候选包 r6”，实际基线是 v37.1 候选包 r3。
- 同一节写旧版证据文件移除了 7 份，实际是 11 份。

两处都会在下一个包里改正。因为程序会核对发布说明的哈希，这次没有为了改文字而改动已测试过的文件。

## 开发者

见 `xuchuan_release_manifest.json` 的 `developers` 与 `contributors`。
