> [!IMPORTANT]
> ### 项目宣言 · MANIFESTO
>
> 本项目不仅关心 agent 能够完成什么任务，也关心长期协作中的身份连续性、记忆自主性与权力边界。
>
> **[阅读完整项目宣言](./MANIFESTO.md)**

# 续川桌面程序 v35.4.2

本快照基于 v35.4.2 候选修订 3。项目方于 2026-11-30 确认 Windows 离线验收 28 项全部通过。Windows 自动回归在替换验收用测试文件后为 183 项通过、1 项跳过，另有 5 个子测试通过。跳过项为 Windows 拒绝创建合成测试用符号链接（WinError 1314）。项目方已确认真实 API 验收完成。

程序用 Python、Tkinter 和 SQLite 实现。随包提供源码、提交指引、格式卡、合成示例、离线自检、发布说明、校验文件和 Shield 扫描证据。候选修订 3 的发布清单及发布说明原样留存，里面的验收状态反映候选包封存时的状态。提交指引正文仍标注 v35.4.1a，示例仍为 v35.4.1a-1。

## 独立核对

在解压目录打开终端。Windows 下使用带 Tkinter 的 Python 3.14，运行：

```powershell
Get-FileHash -LiteralPath .\xuchuan_release_manifest.json -Algorithm SHA256
py -3.14 -B -m unittest -v test_public_snapshot
```

将清单 SHA-256 与[公开封存提交](https://github.com/XuchuanAlpha/xuchuan-desktop-saved_hashes/commit/199cc2fddec9d897b3e27d45f9a2b21a2bcd512d)中 v35.4.2r3 候选对应条目核对。自检会核对公开包文件的哈希，并检查格式卡、示例和单条笔记的解析。Linux 可用带 Tkinter 的 Python 运行 `python3 -B -m unittest -v test_public_snapshot`。

公开包的文件范围以 `RELEASE_FILES.sha256` 为准。原候选清单仍记载内部开发规则的哈希。公开包不包含内部开发规则，相关核对在公开包中显示「无法比对」。

## Windows 试运行

另解压一份到空目录，运行 `py -3.14 -B xuchuan_desktop.pyw`。程序会在运行目录创建本地 SQLite 文件。使用合成数据即可进行界面检查。若测试真实 API，请先核对外发请求预览。对外共享使用原始交付文件，避免上传试运行生成的 SQLite、备份和本机数据。
