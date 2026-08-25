# 会话监督器

[English](README.md) | [中文](README.zh.md)

这是一个 **session-supervisor skill**。用法是：**新开一个对话**，去监督**另一个正在进行的任务**。

它对宿主中立。同一份 skill 正文可在 Codex、Cursor、Claude Code、Grok 里用。薄适配器只负责发现会话，不改监督循环。

监督者是客观旁观者，不当主实现者。它会：

1. 先读主会话的**全部历史**（不是最后几条）
2. 写出带标签的 `UNDERSTANDING.md`
3. 把至少 **500 篇论文 + 500 个 skill** 写入本地 SQLite
4. 写出 `ROUTE.md`；在路线上只记录，偏离则在下一节点 **暂停**
5. 改路线 / 回滚：**先查本地库**，不够再上网；同一问题重复则加大检索量
6. 总账 `LEDGER.md`（统计+标签）和拆分节点 md（进度、利弊）
7. **ACT**：暂停 / 催促 / 恢复
8. 默认 **`auto`**：自己叫醒下一轮

各宿主官方都没有现成的「盯另一个长期会话 + 记节点 md + 卡住先读旧文档」skill，所以才有这一份。

## 安装

权威正文（不要再复制出三份各自演化的 fork）：

```text
.agents/skills/session-supervisor/
```

`./install.sh` 会把该目录复制到各宿主的 skill 路径（或用 `--mode link` 建链接）。

```bash
./install.sh
./install.sh --project
./install.sh --project /path/to/repo --hosts cursor,claude
./install.sh --user --hosts grok
./install.sh --mode link
```

| 宿主 | 项目路径 | 用户路径 | 调用 |
|---|---|---|---|
| Codex | `.agents/skills/session-supervisor/` | `~/.agents/skills/` 与 `~/.codex/skills/` | `$session-supervisor` |
| Cursor | `.cursor/skills/session-supervisor/` | `~/.cursor/skills/` | `/session-supervisor` |
| Claude Code | `.claude/skills/session-supervisor/` | `~/.claude/skills/` | `/session-supervisor` |
| Grok Build | `.grok/skills/session-supervisor/` | `~/.grok/skills/` | `/session-supervisor` |

Grok **不会**自动读取项目里的 `.agents/skills`。项目级必须装 `.grok/skills`，用户级装 `~/.grok/skills`。不要装到 `~/.cursor/skills-cursor/`。

用户级安装后请重启对应宿主。

## 用法

在主任务**同一个工作区**里新开一个对话：

```text
用 session-supervisor 监督另一个正在进行的会话。
主会话：<transcript 路径 | session id | Cursor agent URL | 「这个仓库里最新的另一个会话」>
目标：<一句话>
模式：auto（默认，自己叫醒）。演练用 manual，只跑一轮。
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
  UNDERSTANDING.md     # 全历史客观阅读
  ROUTE.md             # 里程碑 + 500/500 进度
  LEDGER.md            # 总账（标签+短说明）
  store.sqlite
  DIRECTIVES.md
  act-log.jsonl
  PENDING_SEND.json
  SCHEDULE.md
  schedule-log.jsonl
  PENDING_WAKE.json
  nodes/<id>.md
  snapshots/<utc>.md
  chores/
```

已实现的 `TARGET.md` kind：

`codex-rollout` | `cursor-cloud` | `cursor-local` | `grok-bot` | `claude-project` | `grok-build` | `workspace-only`

如果找不到任何 transcript，写成 `kind: workspace-only`，只凭 git / 测试 / 进度文件监督。不要编造会话格式。

## 会话发现

```text
scripts/list_sessions.py --kind auto|codex|cursor-cloud|cursor-local|grok-bot|claude|grok-build
scripts/snapshot_session.py --kind … --id … --path … --workspace … --out …
scripts/act_session.py --kind … --id … --status paused|idle|running --intent pause|nudge|record --directives .supervisor/<run-id>/DIRECTIVES.md
scripts/auto_tick.py --mode auto|manual --host auto --kind … --id … --status … --verdict … --directives .supervisor/<run-id>/DIRECTIVES.md
scripts/spine.py history|fill|route|align|change|ledger --run-dir .supervisor/<run-id>
```

路径与出处见 [`.agents/skills/session-supervisor/references/session-adapters.md`](.agents/skills/session-supervisor/references/session-adapters.md)。

| kind | 读取内容 |
|---|---|
| `codex-rollout` | `~/.codex/sessions/**/rollout-*.jsonl` |
| `claude-project` | `~/.claude/projects/<cwd-with-/-to-->/<uuid>.jsonl` |
| `cursor-local` | `~/.cursor/projects/*/agent-transcripts/` |
| `cursor-cloud` | MCP 转储 `/tmp/cursor/cloud-agent-transcripts/` |
| `grok-build` | `~/.grok/sessions/<urlencoded-cwd>/<id>/{summary.json,chat_history.jsonl,events.jsonl,subagents/}` |
| `grok-bot` | `/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl` 以及其他配置根目录 |
| `workspace-only` | 只看 git 和工作区证据 |

`--exclude-id` / `SUPERVISOR_SELF_ID` 用来排除本监督会话。`sand-subagent-*` 不当主会话。`--workspace <worker-root>` 会把匹配该工作区的会话排到前面，避免无关的 Codex rollout 盖住 Grok Bot。Cursor Cloud MCP 只在有 `bcId` 时使用；box / Grok Bot 演练通常没有。

### 实时催促与恢复（ACT）

先写 `DIRECTIVES.md`，再跑：

```text
scripts/act_session.py --kind … --id … --status paused|idle|waiting|running --verdict stuck --directives .supervisor/<run-id>/DIRECTIVES.md
```

| 时机 | 结果 |
|---|---|
| 暂停 / 空闲 / 等待 / 卡住 / 完成但未做完 | **发送** / resume |
| 仍在 **运行**（Cloud `CREATING`/`RUNNING`） | **入队**（`409`）；不要空转重试 |
| 仅工作区、缺少 `CURSOR_API_KEY`、CLI 不在 PATH | **unavailable**；留下 `DIRECTIVES.md` |
| Grok Bot / Cursor 本地且没有 hook | **needs_host_tool** → 调用 `SendToAgent` |

Cloud 跟进需要 `CURSOR_API_KEY`（官方 `POST /v1/agents/{id}/runs`；Cloud MCP 不能发）。Codex / Claude / Grok Build 用 PATH 上已文档化的无界面 resume。Grok Bot 可用可选的 `SUPERVISOR_SEND_HOOK`。日志：`.supervisor/<run-id>/act-log.jsonl`（`who`、kind、id、打码后的摘要、结果）。

### Auto 模式（实时监督）

**默认 `auto`。** 这样才能不用 Hengrui 回来也继续跑。每一轮：snapshot → 是否卡住 → 催促/恢复暂停的 worker → 落盘 → **自己叫醒**。不要在这一轮 `sleep()` 10 分钟。

| 宿主 | 打开 auto |
|---|---|
| Cursor Cloud | `subscribe_timer`（`delaySeconds`），然后结束本轮 |
| Cursor IDE | `/loop` |
| Claude Code | `/loop 1m …` 或 CronCreate |
| Grok Build | `/loop 90s …` 或 `scheduler_create` |
| Grok Bot | 建一条 **routine**，或 `SUPERVISOR_WAKE_HOOK` |
| Codex | 官方 CLI 没有 timer — 只用 hook，或记下 10 分钟 **fallback** |

节奏：卡住/暂停 **90 秒**，健康 **180 秒**。**`manual`** 只跑一轮（演练）。详见 [references/auto-mode.md](.agents/skills/session-supervisor/references/auto-mode.md)。

如果宿主 `Read()` 拒绝 `/home/box/agent-data/agent-transcripts`，仍要跑 Python 脚本。脚本也读不到时用 `--kind workspace-only --workspace <worker-root>`。即使 worker 目录不是 git 仓库，也只写 `.supervisor/<run-id>/`，不要要求 `cursor/session-supervisor-<run-id>`。

第一阶段硬底线是 `store.sqlite` 里 **500 篇论文 + 500 个 skill**（arXiv / OpenAlex / Semantic Scholar / GitHub `SKILL.md` / skills.sh / claudskills 分页；ROUTE 写剩余量）。后续 tick 从上次 offset 续抓。同一问题重复会加大检索量。不要编造行。空白模板不要带 `--strict-search-counts`。

本地验证列举：

```bash
python3 .agents/skills/session-supervisor/scripts/tests/test_adapters.py
python3 .agents/skills/session-supervisor/scripts/tests/test_act.py
python3 .agents/skills/session-supervisor/scripts/tests/test_auto.py
python3 .agents/skills/session-supervisor/scripts/tests/test_spine.py
python3 .agents/skills/session-supervisor/scripts/tests/run_dry_run.py
```

## Skill 强制执行的规则

- 先读**全部历史**，再写 `UNDERSTANDING.md`。
- 本地库硬底线：**500 论文 + 500 skill**。失败记 gap，不灌水。
- 在路线上只记录；偏离则在下一节点**暂停**。
- 改路线 / 回滚：**先查本地库**，再上网。同一问题重复则加大检索量。
- 总账 `LEDGER.md` 做标签索引；拆分 md 写进度和利弊。
- 监督者不能接管主功能实现。

## 目录

```text
.agents/skills/session-supervisor/   # 权威正文
.cursor/skills/session-supervisor/   # 副本或链接
.claude/skills/session-supervisor/   # 副本或链接
.grok/skills/session-supervisor/     # 副本或链接
  SKILL.md
  agents/openai.yaml
  references/
    search-protocol.md
    read-only-contract.md
    session-adapters.md
    auto-mode.md
    spine.md
    node-detection.md
    stuck-detection.md
    chore-help.md
  templates/
  scripts/
    init_run.sh
    list_sessions.py
    snapshot_session.py
    act_session.py
    auto_tick.py
    spine.py
    fingerprint_progress.py
    validate_overview.py
    adapters/
    tests/
```

## 许可证

MIT
