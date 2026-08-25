# Codex 会话监督器

[English](README.md) | [中文](README.zh.md)

这是一个 **Codex skill**。用法是：**新开一个对话**，去监督**另一个正在进行的任务**。

监督者不当主实现者。它会：

1. 先在网上做**足够大检索量**的论文和 `SKILL.md` 搜索
2. **只读**读取另一个会话的进度
3. 自动判断节点，标记原文件（只做引用，不改源码），并为每个节点写出 md
4. 维护一份**总览 md**：记录每个节点的 md，以及相关论文和 skills（每一条都标注用途）
5. 自动判断主任务是否卡住
6. 卡住时先读总览找解决方案；没有再用网络扩检索
7. 帮主对话处理杂活（复现、隔离失败、写指令、在 side branch 上打补丁）

Cursor / Codex 官方没有现成的「盯另一个长期会话 + 记节点 md + 卡住先读旧文档」skill，所以才有这一份。

## 安装

### 本仓库（Codex 会自动发现）

Skill 路径：

```text
.agents/skills/session-supervisor/
```

在本项目里打开 Codex，调用 `$session-supervisor`，或直接说「监督另一个正在进行的会话」。

### 全局安装（任意仓库可用）

```bash
mkdir -p ~/.agents/skills ~/.codex/skills
cp -R .agents/skills/session-supervisor ~/.agents/skills/session-supervisor
cp -R .agents/skills/session-supervisor ~/.codex/skills/session-supervisor
```

复制后重启 Codex。

也可以运行：

```bash
./install.sh
```

### Cursor

把同一个文件夹拷到 `.cursor/skills/session-supervisor` 或 `~/.cursor/skills/session-supervisor`。如果当前环境有 Cursor Cloud MCP（`list-cloud-agents`、`batch-fetch-details`），监督者会用它们只读查看另一个 Cloud Agent。

## 用法

在主任务**同一个工作区**里新开一个 Codex / Cursor 对话：

```text
用 $session-supervisor 监督另一个正在进行的会话。
主会话：<rollout 路径 | session uuid | Cursor agent URL | 「这个仓库里最新的另一个会话」>
目标：<一句话>
每 10 分钟检查一次。
```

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

## Skill 强制执行的规则

- 第一轮必须做 **24 条不同检索**（论文 8 + skills 8 + 相邻 8）。只搜三五下算失败。
- 每篇留下的论文、每个留下的 skill 都必须标注用途：`diagnose`、`algorithm`、`eval`、`harness`、`recovery`、`tooling`、`architecture`、`negative`。
- 主会话的 rollout / transcript **只读**。
- 原文件只在 `FILE_INDEX.md` 里标记，不往源码里插注释。
- 卡住后的顺序：**先读总览 → 没有方案再扩检索 → 再做杂活**。
- 杂活只进 side branch 或 `DIRECTIVES.md`，监督者不能接管主功能实现。

## 目录

```text
.agents/skills/session-supervisor/
  SKILL.md
  agents/openai.yaml
  references/
    search-protocol.md      # 大检索量协议
    read-only-contract.md   # 只读契约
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
```

## 还没有 GitHub 仓库吗？

这份 skill 目前还在本地。创建公开仓库需要一个带 `public_repo`（或 `repo`）权限的 GitHub token。加上之后会发布为：

```text
https://github.com/<your-username>/codex-session-supervisor
```

## 许可证

MIT
