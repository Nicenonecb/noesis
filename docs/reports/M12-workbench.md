# M12 统一 AI 工作台（外壳贴合 + 实时状态灯 + 一任务多发）

2026-12-14。将 NOESIS 升级为个人统一 AI 工作台容器，在一个窗口内收口 **反重力（Antigravity）、Codex、CC（Claude Code）与 DSH（DeepSeek Harness）**，并严格遵守零封号安全底线（不抽离官方凭证、不逆向私有协议、不注入目标客户端）。

## 功能与架构

### 1. 外壳贴合容器（路线 B）
- `noesis/workbench.py`：维护 4 个工具的元数据（Bundle ID、应用名、官方 CLI 探测路径、快捷键）、已读确认持久化（`run/workbench-ack.json`，0600 权限）以及 Claude Code / Codex 官方 Hook 配置片段生成器。
- `noesis/todo_app.swift`：新增原生 `WindowDockManager`（基于 macOS `AXUIElement` 辅助功能 API 与 `NSWorkspace`）：
  - 以主屏 `NSScreen.screens.first` 高度做精确 Quartz 坐标换算，将目标官方桌面 App 窗口严格锁定在 NOESIS 右侧主内容区（`x = window.x + sidebarWidth`），与左侧边栏零重叠。
  - 切换工具时仅隐藏同属托管集合的其他工具，绝不触碰用户无关应用；拖动、缩放、最小化/恢复 NOESIS 窗口时实时同步几何位置。
  - 新增原生菜单快捷键 `⌘0`（协同派发）与 `⌘1`–`⌘4`（4 个 AI 工具秒切）。
  - 提供系统级剪贴板 + `CGEvent` 桌面辅助粘贴（`pasteToApp`），发送后自动恢复原剪贴板内容，支持 `autoSubmit` 开关。

### 2. 实时任务状态感知与官方 Hook
- `noesis/workbench_status.py`：结合 3 类纯本地合规信号（NOESIS 正在跑的协同任务 > 官方 Hook 回调 > 本机只读会话尾部解析）输出 `idle / running / waiting / done` 与 `unread_done`：
  - Codex：读取 `~/.codex/sessions/` 最新 JSONL 尾部事件（`task_started` / `task_complete` / `function_call` / `message`）。
  - Claude Code：读取 `~/.claude/projects/` 最新 JSONL 尾部（区分 `end_turn`、`tool_use` 运行中与等待授权）。
  - DSH：监控 `~/.dsh/sessions/` 最新 `session.v4.jsonl.zstd` 修改时间，并用 `(mtime_ns, size)` 缓存避免重复解压。
  - 反重力：读取 `~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl` 尾部 `PLANNER_RESPONSE` 与 `tool_calls` 状态。
- `noesis/cli.py`：新增 `noesis workbench-hook <tool> <state> [--summary ...] [--session-id ...]`，兼容 Codex `notify` 自动追加的尾部 JSON 参数；写入 `<data_dir>/run/workbench-hooks/<tool>.json`（0600），跨端口重启稳定生效。

### 3. 一任务多发并行执行与 Git Worktree 隔离
- `noesis/workbench_dispatch.py`：
  - 支持一次勾选多个工具并行派发；优先使用各自官方原版 CLI（通过 stdin 传入 prompt，不拼入命令行参数；独立进程组支持整树取消；基于 `threading.Timer` 的静音防卡死超时机制；输出写盘前脱敏并按 0600 落盘到 `<data_dir>/runs/<run_id>/run.json`）。
  - 对无 CLI 或用户指定桌面粘贴的工具，返回 `gui_dispatches` 交由 `NOESIS.app` 原生桥顺序辅助粘贴（浏览器模式降级复制剪贴板）。
  - 代码仓库写入模式默认自动创建 `<repo>/.noesis-worktrees/<run_id>-<tool>` 独立分支 `noesis/<run_id>/<tool>`，互不覆盖；提供 Diff 查看、✓ 主体选择与安全 Worktree 清理。
- `noesis/todo_server.py` / `noesis/todo_page.py`：新增 `/api/workbench*` 全部接口（沿用 `Host` 与 `X-Noesis-Token` 校验）、侧边栏 AI 工作台分组与状态呼吸灯、「协同派发」视图、桌面贴合占位/授权引导卡以及设置页工作台开关与 Hook 片段复制。

## 写后审查（post-code-review）

- **已直接精简**：
  - `noesis/todo_app.swift`：抽取 `WindowDockManager.emitCurrentState(message:)`，合并 `registerManaged` 与 `checkAccessibility` 中重复的状态字典构造；移除 `mainMenu()` 快捷键元组中未使用的字段；新增 `activateApp(_:)` 消除 macOS 14 `activateIgnoringOtherApps` 编译废弃告警。
  - `noesis/workbench_dispatch.py`：移除 `_run_cli_worker` 中的生产代码 `assert`；已完成任务写盘后自动从内存 `_runs` 淘汰，避免长驻进程内存只增不减。
- **Bug（已修复）**：
  1. **[高] `noesis/todo_app.swift`**：`activeTool as Any` 在 `activeTool == nil` 时传入 `JSONSerialization.data(withJSONObject:)` 会触发未捕获 Objective-C 异常崩溃；已改为 `activeTool ?? NSNull()`。
  2. **[高] `noesis/workbench_dispatch.py`**：初版超时检查写在 `stdout.readline()` 循环内，子进程静默挂起时会无限阻塞；已改为独立 `threading.Timer` 超时终止进程组。
  3. **[中] `noesis/workbench_status.py`**：`_inspect_dsh_tail` 的 `_DSH_CACHE` 写入缩进误落在 `for` 循环 `break` 之后，导致命中消息时缓存失效；已修正缩进并加上 64 条上限防内存增长。
  4. **[中] `noesis/workbench_dispatch.py` & `noesis/todo_server.py`**：清理 Worktree 时未同步更新内存 `_runs` 缓存，会导致同进程内 `GET /api/workbench/runs/<id>` 仍返回旧标记；已改为通过 `DispatchManager.cleanup_worktrees` 同步更新。
  5. **[中] `noesis/todo_page.py`**：1.2 秒流式轮询期间重建整个 `#wb-dispatch-main` 会导致输入框失焦；已拆分为 `#wb-composer-slot` 与 `#wb-run-slot`，轮询仅刷新结果区。
  6. **[低] `noesis/todo_server.py`**：`MAX_BODY` 原为 64KB，2 万字中文 prompt 加 JSON 包装可能超限；已放宽至 128KB。
  7. **[高] `noesis/workbench_dispatch.py`**：并行多工具几乎同时结束时，在 `self._lock` 外调用 `_save_run` 可能发生先完线程反写覆盖后完线程快照的竞态；已将 `_save_run` 串行收敛进 `self._lock` 锁内，保证内存与磁盘落盘严格同序。
- **本轮未发现其他已证实 bug**。

## 验证

- `.venv/bin/python -m pytest -q`：**303 passed**（含新增 `tests/test_workbench.py` 8 组测试，覆盖配置校验、CLI 解析、4 工具本地只读状态与未读消除、DSH zstd 状态、官方 Hook CLI 与超时失效、并行派发 + Git Worktree 隔离/Diff/清理、停止与静音超时、GUI 辅助交接以及全部 HTTP API 安全校验）。
- `node --check` 提取 `noesis/todo_page.py` 内嵌脚本语法检查通过。
- `swiftc -O noesis/todo_app.swift` 编译零警告、零错误通过（`NOESIS Todo 2`）。
- `git diff --check` 无空白或格式错误。
- **未在当前无头环境运行**：macOS 实机辅助功能弹窗授权、真实桌面窗口拖动贴合与 `scripts/install.sh` 重装打包后的视觉验收（需在本机运行 `scripts/install.sh` 后实测）。

## 已知限制

- macOS 窗口贴合依赖系统「辅助功能」权限，且无法与 macOS 原生绿色全屏模式同时使用（建议使用最大化窗口铺满屏幕）。
- 桌面 GUI 辅助粘贴（`pasteToApp`）依赖目标应用当前处于打开状态且焦点可接受粘贴，建议保持默认「仅填入不自动回车」以防发错对话上下文。
- 修改源码后需重新运行 `scripts/install.sh` 更新 `~/Applications/NOESIS.app` 与 `~/NOESIS/bin/noesis.pyz`。

## 实机反馈迭代：磁吸双向联动与克制侧边栏样式（2026-12-14）

- **磁吸双向联动（`noesis/todo_app.swift`）**：
  - 切入 AI 工具并成功定位窗口后，NOESIS 自动收窄为 `208px` 独立侧边栏窗口（记忆原大窗宽度），与右侧官方 App 保持 `6px` 呼吸间距且**零重叠**，彻底消除拖动 NOESIS 时遮挡右侧窗口的问题。
  - 引入原生 `AXObserver` 监听目标窗口的 `kAXMovedNotification` / `kAXResizedNotification` 并配合双向防回环守卫：拖右侧工具标题栏时 NOESIS 侧边栏实时跟随，拉伸高度/宽度时自动同步；监听 `NSWorkspace.didActivateApplicationNotification`，切回右侧工具时 NOESIS 侧边栏自动 `orderFrontRegardless()` 同步浮起且不抢键盘焦点；切回待办/日报/协同派发时原地展开回完整宽窗。
- **侧边栏视觉精简（`noesis/todo_page.py`）**：
  - 统一侧边栏为柔和中性灰（`#f7f7f8`）与轻量中性选中态，移除突兀的高饱和蓝色块与灰底胶囊徽标；快捷键提示 `⌘0`–`⌘4` 默认隐藏、仅悬停淡入；收窄磁吸模式下隐藏右侧分隔线与主内容区，避免双层边框。
- **审查与验证**：`swiftc -O noesis/todo_app.swift` 零警告通过，JS 语法、`git diff --check` 及 `pytest tests/test_workbench.py tests/test_todo.py` 28 passed，已通过 `scripts/install.sh` 重装并启动 `NOESIS.app`。
