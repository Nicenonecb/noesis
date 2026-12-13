# NOESIS · 求是

**从实事中求是，让每一次循环都进到高一级。**

NOESIS 是面向 macOS 的个人活动记录工具，将散落在对话、代码提交和浏览记录中的工作线索，
整理成可搜索、可回溯的本地日志。数据保存为 SQLite 和 Markdown，可以用 Obsidian 浏览、关联和复盘。

## 能做什么

| 能力 | 说明 |
|---|---|
| 对话归档 | 增量采集 Claude Code、Codex 与 DeepSeek Harness（DSH）的本机会话，去重并保留来源线索。 |
| 代码记录 | 采集 Git 提交，按仓库和项目统一组织，支持 worktree 去重。 |
| 浏览历史 | 采集 Chrome、Arc、Safari 历史，支持过滤和连续访问合并。 |
| 截图收藏 | 快捷键收藏窗口或区域，补充备注、网页正文和本地 Vision OCR。 |
| 中文搜索 | 按关键词检索记录，可限定来源与返回数量。 |
| 每日日志 | 按项目生成 Markdown 日志，通过后台任务定期采集与整理。 |
| 额度消耗 | 统计 Codex、Claude Code、DSH 与 NOESIS 的模型与 Token 消耗，提供 GitHub 风格 365 天热力图及当天/7天/30天/365天趋势图表。 |
| 桌面应用 | 侧边栏切换目标、作息、待办、日报与额度消耗；目标页展示截止倒计时与检查点进度，作息页展示当天时间线与一周日历并支持打卡，待办为多维表格样式，支持标签、分组、子任务和关联文件夹。 |

采集、搜索、截图 OCR 和日志生成均在本机完成。Python 运行时无第三方依赖需要另行安装；
Markdown 解析器 Mistune 已随代码打包。

## 快速开始

需要 **Python 3.11 或更高版本**。后台任务、浏览器采集路径和截图集成面向 macOS；
截图快捷键另需 Hammerspoon，OCR 编译需要可用的 Swift 工具链。

### 1. 安装命令行工具

```sh
git clone https://github.com/Nicenonecb/noesis.git
cd noesis
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
noesis init
noesis doctor
```

请确保 `python3` 指向 Python 3.11+。安装阶段可能下载构建工具；日常运行无需再安装 Python 依赖。
默认数据目录为 `~/NOESIS`，配置文件为 `~/NOESIS/config.toml`。
可以用 `--data-dir` 或 `NOESIS_DATA_DIR` 指定其他目录，**数据目录必须位于代码仓库之外**。

### 2. 预览、采集和搜索

```sh
# 先预览最近 7 天的记录数量，不写入数据
noesis collect --backfill 7d --dry-run

# 确认后采集，再查看统计与搜索结果
noesis collect --backfill 7d
noesis stats
noesis search "数据库"
noesis search "索引" --source codex --limit 20

# 生成昨天的日志
noesis build-daily --date yesterday
```

首次直接运行 `noesis collect` 可能导入已启用来源的全部历史；之后按游标增量采集。
`--backfill` 忽略旧游标并回填指定窗口，`--dry-run` 使用内存数据库副本，不修改持久化数据或运行日志。
在配置文件的 `[sources]` 中选择采集来源，在 `[browser]` 中选择浏览器和过滤规则。

### 3. 浏览记录

用 Obsidian 打开 `~/NOESIS` 作为库，也可以直接用文本编辑器查看 Markdown。

| 路径 | 内容 |
|---|---|
| `db/noesis.sqlite` | 统一事件库与搜索索引 |
| `daily/` | 按日期生成的每日日志 |
| `captures/YYYY-MM/` | 收藏截图及对应 Markdown |
| `logs/` | 运行状态和后台任务日志 |
| `config.toml` | 数据来源、路径与运行配置 |

## 常用命令

```sh
# 按来源采集
noesis collect --source claude_code --backfill 7d
noesis collect --source codex --backfill all --dry-run
noesis collect --source git
noesis collect --source browser_history
noesis collect --source dsh

# 查看本机 AI 模型与 Token 消耗（支持 today / 7d / 30d / 365d）
noesis usage --period 30d
noesis usage --day 2026-12-07

# 管理 Git 仓库与项目归属
noesis repos list
noesis repos add /绝对路径/仓库
noesis repos disable /绝对路径/仓库
noesis reproject

# 补齐日志与检查敏感文本
noesis build-daily --catch-up 7
noesis daily-run --catch-up 7
noesis audit-redaction
noesis audit-redaction --fix
```

`noesis collect --replay` 可以重读对话并保留正常采集游标。`stats` 的“今天新增”按入库时间统计。
DSH 会话保存在 `~/.dsh/sessions/` 的 `session.v4.jsonl.zstd`；采集需要 `zstd` 命令
（`brew install zstd`），只读取用户与助手文本，跳过推理、工具调用和系统注入。
退出码 `0` 表示完成或被并发锁跳过，`1` 表示部分来源失败或审计有未处理命中，`2` 表示配置或运行错误。
`daily-run` 即使部分来源失败也会生成日志，并通过退出码保留失败状态。

## 截图收藏

安装下面的后台集成后，在 Hammerspoon 中重载配置：

- `⌥⌘S`：收藏当前窗口。
- `⌥⌘⇧S`：框选区域。
- 截图后填写备注，网页正文与 OCR 在后台补齐。
- Chrome、Arc、Safari 支持提取正文、标题、URL 和选中文字；其他应用使用截图和 OCR。

```sh
noesis capture-ocr <收藏ID>
noesis annotate <收藏ID> --note "备注"
```

在 macOS 系统设置中为 Hammerspoon 授予辅助功能、屏幕录制和浏览器自动化权限。
浏览器还需开启“允许 Apple 事件中的 JavaScript”。未安装 Hammerspoon 时，命令行仍可使用。
Safari 历史采集需要完全磁盘访问权限，可用 `noesis doctor` 检查实际运行路径和授权情况。

## 桌面应用：待办与日报

运行 `scripts/install.sh` 后，`~/Applications/NOESIS.app` 可从启动台、聚焦搜索或程序坞打开。
左侧边栏切换「待办」和「日报」：日报按日期列出 `daily/` 中的每日日志并直接渲染。
应用自行启动本机服务，退出（或意外退出）时服务随之停止；关联文件夹使用系统原生选择框。
也可以不安装应用，直接在命令行使用：

```sh
noesis todo                 # 启动本机页面并在浏览器打开，Ctrl+C 停止
noesis todo --port 8765     # 固定端口；--no-open 只打印地址
noesis todo add "整理文稿" --tag important --folder ~/code/demo
noesis todo list
```

按“未开始 / 进行中 / 已完成”分组，点击单元格即可编辑名称、标签、状态、类别和备忘，可添加子任务。
在“关联文件夹”列点击 ＋ 选择本机文件夹，点击文件夹即可在访达中打开；若目录属于已采集的项目，
悬停会显示项目名和最近活动时间。数据保存在数据目录的 `todos.json`，页面仅监听 `127.0.0.1`
并要求每次启动生成的令牌，不联网也不调用模型。

### 目标

侧边栏最上方的「目标」页展示人生方向与当前阶段，内容来自数据目录的 `goal.md`（首次打开可一键生成模板）。
文件头部写 `title`、`motto`、`stage`（当前阶段）、`start`（立下日期）、`deadline`，正文按 `##` 分段，用 `- [ ]` 写检查项：

```md
---
title: 我的人生
motto: 达标就走，不达标就推迟。
stage: 明年 5 月有条件地辞职创业
start: 2026-12-10
deadline: 2027-05-01
---

## 辞职条件

- [ ] 存款够撑 12 个月
```

页面顶部显示距截止天数、时间进度和检查项完成数，下方按分段显示进度条，侧边栏徽标显示剩余天数。
在页面里勾选会直接写回 `goal.md`；也可以点「编辑原文」或用 Obsidian 修改，切回应用即刷新。
文件在页面打开后被别处修改时，勾选会被拒绝并自动刷新，避免覆盖。`goal.md` 只在本机读取，不发送给模型。

`goal.md` 的每次改动都会记入 `goal-history.jsonl`：时间、来源（页面勾选 / 编辑文件）、改动的行和完整快照。
页面右上角切到「修订记录」可按日期回看；外部编辑在下次打开或切回应用时记录。
改计划的理由建议写在正文的「决策记录」段，与修订记录对照着复盘。

### 作息

「作息」页按数据目录的 `routine.toml` 展示每天的安排（首次打开可一键生成模板）。每个 `[[day]]` 是一类日子，
`weekdays` 用 1–7 表示周一到周日，七天都要覆盖；时间写 `HH:MM`，凌晨写成 `24:30` 表示次日 00:30：

```toml
[[day]]
name = "工作日"
weekdays = [1, 2, 3, 4, 5]
note = "固定起床时间。"
blocks = [
  { start = "07:30", end = "08:50", title = "晨间写作", kind = "side", check = true, note = "8:50 准时停" },
  { start = "23:30", end = "24:30", title = "睡前放松", kind = "rest", check = true },
]
```

`kind` 可选 `side`（副业）、`work`、`move`、`rest`、`life`、`commute`；第一项视为起床，最后一项结束视为熄灯，
两者之间自动算出当晚睡眠。「日」视图是当天时间线：高亮正在进行的项目和剩余时间，右侧显示接下来做什么、当天要点和时间分配；
`check = true` 的项目可以打卡（不能给未来打卡），记录保存在 `routine-log.json`。「周」视图是日历网格，带当前时间红线，
顶部统计平均睡眠、副业与运动时长和打卡完成数；可以切到前后几周回看。凌晨 4 点前仍算前一天。
侧边栏徽标显示此刻该做的类别（如“副业”“睡眠”）。文件写错时页面会提示具体位置，修正后切回应用即刷新。

### AI 工作台

侧边栏下方提供「AI 工作台」，在一个窗口里收口 **反重力（Antigravity）、Codex、CC（Claude Code）与 DSH（DeepSeek Harness）**，全程坚持零封号底线（不抽离凭证、不逆向协议、不注入目标进程）：

- **外壳贴合容器**：在 `NOESIS.app` 内点击工具 Tab 或按 `⌘1`–`⌘4`（浏览器内 `⌥1`–`⌥4`），通过 macOS 辅助功能（`AXUIElement`）将对应官方桌面客户端精准对齐到右侧主内容区，左侧边栏常驻外露不遮挡；拖动、缩放或最小化 NOESIS 时自动同步跟随。
- **实时任务状态灯**：只读监听本机会话日志，并支持官方 Hook 回调（`noesis workbench-hook <tool> <state>`），侧边栏 Tab 实时显示运行中（蓝色脉冲）、待确认（橙点）与已完成（绿点，切入查看自动消红点），可选开启本机完成通知与提示音。
- **一任务多发与 Worktree 隔离**：切到「协同派发」（`⌘0`）可一次勾选多个工具并行处理同一任务；支持自动为每个工具创建独立 `git worktree` 隔离改动、查看各自 Diff、勾选 ✓ 主体并一键清理临时 Worktree。支持官方 CLI 并行执行（stdin 传参，不暴露于进程列表）与桌面辅助粘贴（默认仅填入待人工确认，可在设置中开启自动回车）。

## 自动收件箱

不想每次都按快捷键时，可以让系统截图直接落进 NOESIS：

1. 按 `⇧⌘5` → 选项 → 存储到 → 其他位置，选择 `~/NOESIS/inbox`（只需设置一次）。
2. 在 `config.toml` 的 `[capture]` 中设置 `auto_import = true`。
3. 运行 `scripts/install.sh`，安装或更新 `com.justin.noesis.inbox` 后台任务。

之后 `⇧⌘4` / `⇧⌘5` 保存的截图会在文件写完后自动入库、OCR，并按内容哈希去重；
也可以手动运行 `noesis import-inbox`。`watch_dirs` 支持多个目录，相对路径位于数据目录内，
默认 `["inbox"]`。导入失败的文件会留在原目录；重复文件不会产生第二条记录。

## AI 整理

在 `config.toml` 的 `[organize]` 中设置 `enabled = true` 后，每张收藏会在 OCR 完成后调用一次
官方 DeepSeek 接口，生成标题、摘要、标签和分类，写入收藏 Markdown 与日报。只发送脱敏后的文字
（标题、网址、备注、OCR/网页正文），不发送截图图片；失败时保留原收藏并标记，不影响入库。
该功能默认关闭，`reasoning_effort` 默认 `low`、`max_input_chars` 默认 12000，用于控制费用。
`project` 只作为建议展示，不会自动改写项目归属。标签可在 Obsidian 中按 tag 浏览，
日报会在收藏行显示 `#标签`。

```sh
noesis import-inbox
noesis organize <收藏ID>
noesis organize <收藏ID> --force   # 重新调用模型
```

## 后台集成

```sh
scripts/install.sh

# 不再需要时卸载后台集成，保留已有数据
scripts/uninstall.sh
```

安装脚本离线创建或复用虚拟环境、安装本地项目、编译 OCR，生成 launchd 任务并配置 Hammerspoon 模块。
缺少缓存中的构建依赖时会停止，不自动联网下载；Hammerspoon 应用需自行安装。
已有 `init.lua` 会保留并在首次修改前备份，同名非 NOESIS 模块冲突时不会覆盖。

默认配置下，每 30 分钟采集一次，加载采集任务时也会运行；每天 23:30 采集并补生成最近 7 天的日志。
睡眠后的补触发由 launchd 处理，具体行为仍需在实际设备上验证。

后台运行包位于数据目录的 `bin/noesis.pyz`。修改源码后，重新运行安装脚本更新运行包。
`noesis doctor` 可查看 launchd 加载状态、上次退出码和实际执行程序；日志位于数据目录的 `logs/launchd-*.log`。
后台权限应以实际执行路径为准，当前终端权限不能代表后台任务权限。

## 数据与隐私

- 对话记录保留来源信息，排除工具结果、系统注入和推理内容；过长文本按配置截断。
- DSH 会话在本地用 zstd 解压后只采集用户与助手文本；图片、工具结果和推理内容不入库。
- Git 只采集配置及本机 Git 邮箱集合的提交，不保存 diff。
- 浏览器历史通过临时数据库副本读取；普通历史不保存网页正文，主动收藏才提取正文。
- 自动收件箱会导入监听目录中的全部图片；请只把截图保存位置指向该目录，或关闭 `auto_import`。
- AI 整理只把脱敏后的文字发送到官方 DeepSeek 接口，不发送截图图片；该功能默认关闭。
- 敏感文本在入库前按模式脱敏，但不能识别所有自由文本秘密，也不会处理截图像素。
- 日志和收藏 Markdown 是生成文件，手工修改可能在重建时被覆盖；独立笔记应另存。
- 项目时长根据事件间隔估算，不代表精确工时。

## 为什么叫「求是」

“求是”取意于“实事求是”：以本机活动记录为材料，通过整理、核对和关联形成认识，
让判断能够回到证据，并在后续行动中检验与修正。
命名参考[《改造我们的学习》第三节](https://www.marxists.org/chinese/maozedong/marxist.org-chinese-mao-19410519.htm)。

项目用四个阶段表达长期的处理理念：**去粗取精 → 去伪存真 → 由此及彼 → 由表及里**。
当前重点是可靠的采集、搜索和每日整理，完整的四阶段处理流水线仍属于后续规划。

## 开发与验证

```sh
python -m pip install -e '.[test]'
python -m pytest -q
```

测试使用合成 fixtures；macOS 上的 OCR 测试会编译 Swift 并识别合成中英图片。
系统授权、快捷键交互和隔夜唤醒需要实机验证。

开发约定见 [AGENTS.md](AGENTS.md)，阶段验收与已知限制见[交付总览](docs/reports/DELIVERY.md)。
