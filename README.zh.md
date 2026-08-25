# 会话监督器

[English](README.md) | [中文](README.zh.md)

这是一个 **session-supervisor skill**。用法是：**新开一个对话**，去监督**另一个正在进行的任务**。

它对宿主中立。同一份 skill 正文可在 Codex、Cursor、Claude Code、Grok 里用。薄适配器只负责发现会话，不改监督循环。

监督者不当主实现者。它会：

1. 先在网上做**足够大检索量**的论文和 `SKILL.md` 搜索
2. **只读**读取另一个会话的进度
3. 自动判断节点，标记原文件（只做引用，不改源码），并为每个节点写出 md
4. 维护一份**总览 md**：记录每个节点的 md，以及相关论文和 skills（每一条都标注用途）
5. 自动判断主任务是否卡住
6. 卡住时先读总览找解决方案；没有再用网络扩检索
7. 帮主对话处理杂活（复现、隔离失败、写指令、在 side branch 上打补丁）

各宿主官方都没有现成的「盯另一个长期会话 + 记节点 md + 卡住先读旧文档」skill，所以才有这一份。

## 安装

权威正文（不要再复制出三份各自演化的 fork）：

```text
.agents/skills/session-supervisor/
```

`./install.sh` 会把该目录链接或复制到各宿主的 skill 路径。优先用链接，避免分叉。

```bash
./install.sh              # 本仓库链接 + 用户目录
./install.sh --project    # 只装到本仓库
./install.sh --user       # 只装到家目录
./install.sh --mode copy  # 不能建 symlink 时用复制
```

| 宿主 | 项目路径 | 用户路径 | 调用 |
|---|---|---|---|
| Codex | `.agents/skills/session-supervisor/` | `~/.agents/skills/` 与 `~/.codex/skills/` | `$session-supervisor` |
| Cursor | `.cursor/skills/session-supervisor/`（也会读 `.agents/skills/`） | `~/.cursor/skills/` | `/session-supervisor` |
| Claude Code | `.claude/skills/session-supervisor/` | `~/.claude/skills/` | `/session-supervisor` |
| Grok Build | `.grok/skills/session-supervisor/`（也会读 `~/.agents/skills/`） | `~/.grok/skills/` | `/session-supervisor` |

用户级安装后请重启对应宿主。本仓库已提交项目内链接，Unix 上 Cursor / Claude Code / Grok 可直接发现。

## 用法

在主任务**同一个工作区**里新开一个对话：

```text
用 session-supervisor 监督另一个正在进行的会话。
主会话：<transcript 路径 | session id | Cursor agent URL | 「这个仓库里最新的另一个会话」>
目标：<一句话>
每 10 分钟检查一次。
```

各宿主调用方式：

- Codex：`用 $session-supervisor 监督另一个正在进行的会话。`
- Cursor：`/session-supervisor`，然后用上面那段说明
- Claude Code：`/session-supervisor`，然后用上面那段说明
- Grok：`/session-supervisor`，然后用上面那段说明

监督者会写出：

```text
.supervisor/<run-id>/
  TARGET.md
  OVERVIEW.md          # 总览，唯一真相源
  SEARCH_LOG.md
  FILE_INDEX.md        # 标记原文件，不改源码
  DIRECTIVES.md        # 卡住时给主会话的指令
  nodes/N00X-*.md
  snapshots/<utc>.md
  chores/
```

已实现的 `TARGET.md` kind：

`codex-rollout` | `cursor-cloud` | `cursor-local` | `claude-code` | `grok-build` | `grok-agent` | `workspace-only`

如果找不到任何 transcript，写成 `kind: workspace-only`，只凭 git / 测试 / 进度文件监督。不要编造会话格式。

## 会话发现

`scripts/list_sessions.py` 和 `scripts/snapshot_session.py` 使用薄适配器。路径与出处见 [`.agents/skills/session-supervisor/references/session-adapters.md`](.agents/skills/session-supervisor/references/session-adapters.md)。

| kind | 读取内容 |
|---|---|
| `codex-rollout` | `~/.codex/sessions/**/rollout-*.jsonl` |
| `claude-code` | `~/.claude/projects/**/*.jsonl` |
| `cursor-local` | `~/.cursor/projects/*/agent-transcripts/` |
| `cursor-cloud` | MCP 列出/拉取后，读取 `/tmp/cursor/cloud-agent-transcripts/` 转储 |
| `grok-build` | `~/.grok/sessions/**/summary.json` + `updates.jsonl` / `chat_history.jsonl` |
| `grok-agent` | `/home/box/agent-data/agent-transcripts/<agentId>/*.jsonl` 以及其他配置根目录 |
| `workspace-only` | 只看 git 和工作区证据 |

Cursor Cloud：不要向仍在运行的 agent 发送 follow-up，只观察。

本地验证「不止 Codex rollout」：

```bash
python3 .agents/skills/session-supervisor/scripts/tests/test_adapters.py
python3 .agents/skills/session-supervisor/scripts/tests/run_dry_run.py
```

## Skill 强制执行的规则

- 第一轮必须做 **24 条不同检索**（论文 8 + skills 8 + 相邻 8）。只搜三五下算失败。
- 每篇留下的论文、每个留下的 skill 都必须标注用途：`diagnose`、`algorithm`、`eval`、`harness`、`recovery`、`tooling`、`architecture`、`negative`。
- 主会话的 rollout / transcript **只读**。
- 原文件只在 `FILE_INDEX.md` 里标记，不往源码里插注释。
- 卡住后的顺序：**先读总览 → 没有方案再扩检索 → 再做杂活**。
- 杂活只进 side branch 或 `DIRECTIVES.md`，监督者不能接管主功能实现。

## 目录

```text
.agents/skills/session-supervisor/   # 权威正文
.cursor/skills/session-supervisor/   # 链接或副本
.claude/skills/session-supervisor/   # 链接或副本
.grok/skills/session-supervisor/     # 链接或副本
  SKILL.md
  agents/openai.yaml
  references/
    search-protocol.md      # 大检索量协议
    read-only-contract.md   # 只读契约
    session-adapters.md     # 会话发现与出处
    node-detection.md       # 节点切分与文件标记
    stuck-detection.md      # 卡住判定
    chore-help.md           # 杂活边界
  templates/
  scripts/
    init_run.sh
    list_sessions.py
    snapshot_session.py
    fingerprint_progress.py
    validate_overview.py
    adapters/
    tests/
```

## 许可证

MIT
