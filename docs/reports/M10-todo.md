# M10 待办表格与关联文件夹

2026-11-09。分支 `feature/todo-board`（基于 `feature/dsh-collector` 的 `5eeda28`）。
按用户要求增加类似飞书多维表格的待办视图，区别在于任务可以关联本机文件夹。

## 功能

- `noesis todo`（或 `noesis todo serve`）在 `127.0.0.1` 启动本机页面并打开浏览器；`--port` 固定端口，
  `--no-open` 只打印地址。`noesis todo list`、`noesis todo add 标题 --tag … --folder 路径` 供命令行使用。
- 表格列：任务名称、任务标签（重要紧急 / 重要不紧急 / 紧急不重要 / 不重要不紧急）、状态、任务类别、
  解决办法/备忘、**关联文件夹**、任务耗时、更新时间、创建时间、父记录。
- 按状态（未开始 / 进行中 / 已完成）分组，可折叠并显示记录数；首列冻结，横向滚动；
  子任务可展开，父行显示 `↳ 数量`；单元格点击即编辑，标签和状态用下拉选择，类别提供已有值补全。
- 关联文件夹：点击 ＋ 弹出 macOS 原生选择框；点击文件夹在访达中打开；悬停可取消关联。
  若该目录属于 NOESIS 已知项目，提示中显示项目名和最近一次活动时间；目录被删后显示删除线。
- 任务耗时：未完成按创建至今，已完成按创建至完成时间；重新打开任务会清除完成时间。
- 支持搜索（名称、类别、备忘、文件夹路径）、勾选批量删除；删除会连同子任务一起删除并先确认。

## 实现

- `noesis/todo.py`：数据存放在数据目录 `todos.json`，沿用 `focus.json` 的文件锁 + 原子替换（0600）。
  文本字段复用 `focus._text` 校验并经 `redact` 脱敏；文件夹必须是已存在的绝对路径，去重，最多 10 个。
- `noesis/todo_server.py`：标准库 `ThreadingHTTPServer`，仅监听回环地址。每次启动生成随机令牌：
  页面需 URL 令牌，API 需 `X-Noesis-Token` 请求头，并校验 `Host` 为 `127.0.0.1:端口`，
  阻止其他网页跨站调用或 DNS 重绑定。只能打开已关联到任务的文件夹，不接受任意路径。
  请求日志关闭，避免令牌出现在终端或日志中。不发起任何外部网络请求，也不调用模型。
- `noesis/todo_page.py`：单文件页面以 Python 字符串保存，保证 `noesis.pyz` 运行包能携带；
  页面全部用 `textContent` 构建 DOM，不拼接用户文本到 HTML。展开/折叠状态存于 `localStorage`，失败时忽略。

## 写后审查

- 已直接精简：`todo._text` 与 `focus._text` 职责相同，删除新写的副本改为复用；
  文件夹校验中对绝对路径多余的 `expanduser` 已删除。
- Bug（已修复）：`noesis todo --port 8765` 报参数错误，因为端口参数只挂在 `serve` 子命令上；
  已移到 `todo` 本身，裸命令与 `serve` 均可用。
- Bug（已修复）：页面滚动时关闭浮层会直接移除编辑框，可能丢失未保存的输入；关闭前先触发保存。
- 样式中预留的“目录已删除”状态原本没有数据来源；接口补充 `exists` 字段并在页面使用。
- 本轮未发现其他已证实 bug。
- 验证：`.venv/bin/python -m pytest -q`，**253 passed**；新增 `tests/test_todo.py` 13 项，
  覆盖完成时间、字段校验、级联删除、脱敏、令牌/Host 校验、文件夹打开限制和 CLI。`git diff --check` 通过。
  用合成数据在临时数据目录启动服务，在浏览器中验证分组、展开子任务、编辑名称、选择标签、
  改为已完成、折叠分组及文件夹显示；控制台无错误；无令牌和伪造 Host 的请求均返回 403。
- 未验证：原生文件夹选择框与“在访达中打开”依赖 macOS 交互，本轮只在测试中替换了 `open` 调用，
  需实机点击确认；未更新后台运行包（不涉及后台任务）。

## 桌面应用（M10.1）

用户提出改用 Electron 以免来回切终端；比较后选择原生 Swift（用户确认）：与晨报窗口同一套技术，
约 110 KB，不引入 Node/npm，安装脚本仍可离线运行。

- `noesis/todo_app.swift`：程序坞应用，启动运行包的 `noesis todo --no-open --exit-on-stdin-eof`，
  从标准输出读取带令牌的地址后在 WKWebView 中加载；只允许该地址的导航，外部链接交给默认浏览器。
  提供编辑菜单（WKWebView 输入框依赖它支持 ⌘C/⌘V/⌘A/⌘Z），实现 `confirm` 对话框
  （否则删除确认恒为“取消”），关联文件夹改用原生 `NSOpenPanel`，经消息通道回传页面。
- 服务进程持有应用传入的 stdin 管道；应用退出或崩溃导致管道关闭时，服务随之停止，不残留端口。
- `install.py`：每次安装编译到 `~/Applications/NOESIS 待办.app`（不依赖晨报开关）并临时签名、注册；
  卸载时仅在 Bundle ID 为 `com.justin.noesis.todo` 时删除该应用，避免误删同名应用。

写后审查：
- Bug（已修复）：卸载最初以可执行文件是否存在为删除条件，同名的其他应用也可能被删；改为核对 Bundle ID。
- 本轮未发现其他已证实 bug。
- 验证：完整测试 **254 passed**（新增 stdin 关闭后服务退出、安装/卸载应用两项断言）；
  `swiftc` 编译通过；实际运行 `scripts/install.sh` 成功安装，打开应用后服务监听 127.0.0.1；
  正常退出与 `kill -9` 应用后，服务进程均在 2 秒内退出。
- 未验证：当前终端没有屏幕录制权限，未能截取应用窗口画面；原生文件夹选择框需实机点击确认。

## 侧边栏与日报（M10.2）

用户希望日报和待办在左侧边栏切换。应用更名为 `NOESIS.app`（Bundle ID 不变），
安装时删除旧的 `NOESIS 待办.app`（同样先核对 Bundle ID），窗口标题跟随当前页面。

- 页面改为左侧边栏 + 主区域：「待办」显示未完成数量，「日报」显示日志份数；
  地址片段 `#todo`、`#daily/YYYY-MM-DD` 支持前进后退，上次所在视图记在 `localStorage`。
- 日报视图：中间按月份列出日期和星期，右侧渲染所选日期；默认打开最新一份。
- `GET /api/daily` 只列出 `daily/` 下文件名为 `YYYY-MM-DD.md` 的文件；`GET /api/daily/<日期>` 用同一正则限定，
  不会读取目录外文件。去掉 front matter；Obsidian 的 `[[路径|标题]]` 在页面中无法打开，改为显示 `📎 标题`。
- 渲染复用 `BriefingRenderer`（转义 HTML、只保留 http/https 链接、不加载图片），仅为日报视图把软换行
  渲染为 `<br>`，与 Obsidian 的显示一致；晨报的渲染方式不变。外部链接在默认浏览器打开。

写后审查：
- 已直接精简：复用晨报的 Markdown 渲染器与插件列表，没有另写一套渲染器；旧应用和新应用共用一个删除函数。
- Bug（已修复）：日志中的「备注」「摘录」续行被合并为一行，改为软换行渲染为 `<br>`。
- 本轮未发现其他已证实 bug。
- 验证：完整测试 **255 passed**（新增日报列表排序、front matter 与 wikilink 处理、`<script>` 转义、
  非日期/穿越路径返回 400，以及旧应用迁移）；`swiftc` 编译通过。用合成日报在浏览器中验证侧边栏切换、
  日期列表、渲染和地址片段，控制台无错误。重新运行 `scripts/install.sh`：旧应用已移除，`NOESIS.app` 启动后服务正常。
- 未验证：终端没有屏幕录制和辅助功能权限，无法读取应用窗口画面和标题，需实机查看。

## 日报 Markdown 显示（M10.3）

用户反馈日报中 AI 回复的标题、表格等显示为 `## …⏎ ⏎ |---|` 原文。原因：`daily.py` 为保持 Obsidian
列表结构，把每条消息压成一行（换行变 `⏎`、代码围栏变 `ʼʼʼ`），Markdown 无法解析。

- 只在应用的日报视图中还原：`👤 时间`、`🤖`、`备注：`、`摘录：` 开头且含 `⏎` 的行，把正文恢复为多行，
  缩进到该列表项内，再按 Markdown 渲染；启用 `table_in_list` 支持列表内表格。
  会话标题标题行中的 `⏎` 改为空格。磁盘上的日报文件和 Obsidian 中的显示不变。
- 截断（`…`）后未闭合的代码块被限制在本条列表项内，不会吞掉后续消息；未闭合的 `**` 按原文显示。
- 列表内标题统一为 14px，避免消息内的 `#` 标题比日报本身的标题还大。

写后审查：
- 已直接精简：沿用 `DailyRenderer` 与现有插件列表，只增加 `table_in_list`。
- Bug（已修复）：首版还原后会话标题行仍有 `⏎`（46 行），改为空格。
- 本轮未发现其他已证实 bug。
- 验证：完整测试 **256 passed**（新增消息还原回归测试，含表格、列表、截断代码块）。
  对本机 21 份真实日报只统计计数：渲染出 158 个表格、66 个代码块，残留 `⏎` 为 0；未输出任何正文。
  用合成日报在浏览器中检查显示效果；重新运行 `scripts/install.sh`，`NOESIS.app` 启动正常。

## 设置、中英文切换与整体布局（M10.4）

用户要求：设置里加中英文切换（只切换界面），整体优化页面、不出现滚动条；多 agent 协作先做规划
（见 [MULTI_AGENT_PLAN.md](../MULTI_AGENT_PLAN.md)）。

- 侧边栏底部新增「设置」，可在中文和 English 间切换；切换范围包括侧边栏、表头、标签和状态、按钮、提示、
  日报日期列表，以及原生菜单和对话框（页面通过消息通道通知应用）。任务内容和日报正文保持原文。
  英文模式下服务端的中文校验提示改为通用英文提示。
- 界面偏好改存数据目录 `ui.json`（语言、当前视图、折叠分组、展开的子任务），经 `GET/PUT /api/prefs`
  读写并校验取值。原先存在 `localStorage`，但应用每次启动端口不同、来源随之变化，偏好每次重启都会丢失。
- 布局：隐藏全部滚动条（仍可用触控板和滚轮滚动）。表格列改为按窗口宽度分配，名称列权重最高；
  去掉无用的末尾空列，日期改为短格式（当年省略年份），窗口宽度不足 1600px 时隐藏「父记录」列
  （缩进的树形结构已体现父子关系）。日报中的长表格和代码块自动换行，不再横向撑开。
  编辑框和下拉菜单靠近窗口右边缘时自动左移，窗口缩放时关闭浮层。

写后审查：
- 已直接精简：页面整体重写，表头和数据行共用列定义，删去旧的 `localStorage` 读写和占位列；
  标签和状态的显示名改由页面字典提供，不再依赖服务端返回的中文名。
- Bug（已修复）：应用内偏好在每次重启后丢失（见上）。
- Bug（已修复）：英文标签和状态名过长（如 “Urgent & important”）在列内被截断，改为 Critical / Important /
  Urgent / Low 和 To do / Doing / Done。
- 本轮未发现其他已证实 bug。
- 验证：完整测试 **257 passed**（新增偏好持久化与非法取值测试）；`swiftc` 编译通过。浏览器中以
  1440×760（应用默认窗口）检查：表格横向溢出为 0，中英文下表头、标签、状态、耗时均无截断；
  切换语言后重启服务仍保持；日报视图无横向溢出；控制台无错误。重新运行 `scripts/install.sh` 并启动应用。
- 未验证：原生菜单的语言切换和应用内画面需实机查看（终端无屏幕录制权限）。

## 表头图标统一与原生标题栏

- 表头原用 ◎、A≡、▭、ƒx、◷ 等字符，字体与粗细不一；改为同一描边风格的 14px SVG，按列类型区分
  （文本、单选、文件夹、耗时、日期、父记录）。任务名称列权重 5→3，减少空白。
- 侧边栏计数改为浅色圆角徽标，等宽数字，为 0 时隐藏。
- 窗口改为透明标题栏 + 全尺寸内容，侧边栏与表头颜色直通到窗口顶部；页面在应用内加 `native` 类为
  红绿灯留位。顶部可拖动区域由页面上报（表头左侧到第一个控件为止），原生 `DragStrip` 负责拖动与双击缩放，
  搜索框和按钮不受影响。
- 验证：完整测试 **257 passed**；`swiftc` 编译通过并重新安装应用；浏览器中检查 800/1440 宽度下表头图标一致。
- 已直接精简：删除重复的列宽注释；`applyText` 与拖动区域共用 `BRIDGE`；拖动条的 autoresizing 只在创建时设置一次。
- Bug：本轮未发现已证实 bug。
- 未验证：终端无屏幕录制权限，未截取应用画面；用户已在应用内确认标题栏外观。

## 应用图标

- 新增 `noesis/assets/icon.svg`（蓝色圆角方底、白色圆头 N、右上黄色圆点）与由它生成的 `NOESIS.icns`；
  `scripts/make_icon.swift` 用 AppKit 渲染 16–1024px 并调用 `iconutil`，改 SVG 后重跑即可。
- `compile_todo` 将 icns 复制到 `Contents/Resources` 并设置 `CFBundleIconFile`，在签名前完成。
- 已直接精简：未发现需要精简的重复或防御逻辑。
- Bug：本轮未发现已证实 bug。
- 验证：完整测试 **257 passed**；重新运行 `scripts/install.sh`，确认 Resources 含 NOESIS.icns、Info.plist 指向它、
  `codesign -v` 通过；icns 转 PNG 目视检查。
- 未验证：Dock/Launchpad 可能缓存旧图标，需重启应用或 Dock 后实机查看。

## 列宽拖动

- 每个表头右缘加 7px 拖动条，悬停显示蓝线；拖动设定该列固定宽度（60–1200px），双击恢复默认。
  宽度存入 `ui.json` 的 `widths`，服务端校验列名与整数范围；表格最小宽度随列宽总和增长，超出时可横向滑动。
- 已直接精简：未发现需要精简的重复或防御逻辑。
- Bug（已修复）：双击会先触发两次无位移的拖动并各发一次保存请求；改为仅在实际移动后保存。
- Bug：除此之外本轮未发现已证实 bug。
- 验证：完整测试 **257 passed**（偏好测试新增宽度保存与非法值）；浏览器中用临时数据目录实测鼠标拖动、
  所有行对齐、刷新后保持、双击恢复 240px。重新运行 `scripts/install.sh`。
- 未验证：桌面应用内的拖动手感需实机查看。

## 今日完成展示

- 顶栏搜索框左侧新增 `今日完成` 计数胶囊（有完成项时呈浅绿 `✓ 今日完成 N`，点击展开并平滑滚动至该分组，
  分组设 `scroll-margin-top: 44px` 避开吸顶表头；为 0 时禁用且自动隐藏「今日完成」分组）。
- 将已完成项按 `done_at` 与服务端当前日期 `state.now` 拆分为「今日完成」（默认展开，无底部新建行，
  更新时间列显示 `HH:mm`）与「历史已完成」（默认折叠；今日 0 条时仍显示为「已完成」）。
- 未完成父任务下今日完成的子任务会提升展示到「今日完成」并附轻量父任务前缀，若祖先已今日完成则不重复列出；
  `todo_server.py` 的 `folded` 偏好校验同步支持 `done_today`，并补齐中英文文案。
- 已直接精简：移除 `hasDoneTodayAncestor` 中无必要的环检测 `Set`（`parent` 仅在创建时写入，不会成环）；
  合并 `dataRow` 中对 `shortTime` 的重复调用；移除 `#today-pill` 点击回调里冗余的二次空判断。
- Bug（已修复）：初版 `reportDragArea()` 在填充 `#today-pill` 文案前执行，会导致原生窗口把该按钮划入拖动区；
  已调至 `#today-pill` 更新后再上报。
- Bug：除此之外本轮未发现已证实 bug。
- 验证：完整测试 **257 passed**（含 `folded: ['done', 'done_today']` 持久化校验）；无头 Chrome 1440×900
  实测有今日完成（含子任务提升与防重复）、今日 0 条隐藏分组及英文切换，并目视检查截图；已重新运行 `scripts/install.sh`。
- 未验证：原生 macOS 窗口内拖动区与滚动手感需重启应用后实机确认。

## 行拖动与拖出父任务

- `noesis/todo.py` 新增原子 `move` 操作并在 `noesis/todo_server.py` 暴露 `POST /api/move`：支持同级/跨级排序
  （`before` / `after` / `position`）、修改 `parent`（含设回 `null` 拖出到顶层）、跨状态分组同步更新 `status` 与 `done_at`，
  并与 `delete` 共用 `_subtree` 做防成环校验；`PATCH /api/todos/<id>` 拒绝直接改 `parent` 或位置参数。
- `noesis/todo_page.py` 每行左侧新增 6 点拖动手柄（悬停显示，也可直接拖任务名称单元格，点击仍正常编辑）：
  支持同级排序、拖入任意任务中部设为子任务（自动展开目标父任务）、拖到分组头或底部 `＋` 行跨分组移至顶层，
  以及将子任务拖到顶层行边缘、末位子任务左下侧或直接向左拉出父任务；拖动过程显示跟随浮标、对应缩进蓝线/高亮框与自动滚动，
  并支持 `Esc` 取消。
- 已直接精简：提取后端 `_subtree` 与 `_require_item` 合并删除与移动的公共子树/查找逻辑，合并 `start`/`end` 插入分支；
  前端合并 `ghead` 与 `done_today` 行的 `groupPlan` 构造，移除未读取的 `row.dataset.parent` 和多余的 `onCancel` 包装。
- Bug（已修复）：
  1. 初版拖动经过目标行时仍触发 `.data:hover` 工具按钮和复选框，导致目标标题被截断；拖动时已通过 `body.dragging` 抑制无关悬停态。
  2. 初版靠近滚动容器顶部或底部边缘时，即使已到顶/底仍会持续 `requestAnimationFrame` 空转；改为仅在 `scrollTop` 实际变化时继续调度。
  3. 补齐拖动手柄点击阻断冒泡（不误触标题编辑）与 `历史已完成` 同序判重。
- 验证：完整测试 **260 passed**（含移动排序、嵌套、拖出、跨状态 `done_at` 与防成环单测和接口测试）；
  无头 Chrome 1440×900 临时数据目录实测 7 个拖拽场景（拖出到顶层行、向左拉出父任务、拖入设子任务、拖出至其他分组 `＋` 行、
  顶层排序、`Esc` 取消、普通点击编辑）全部通过并目视核对截图；重新运行 `scripts/install.sh` 打包本地应用并验证签名。
- 未验证：原生 macOS `NOESIS.app` 窗口内的实际拖动手感需重启应用后实机确认。

## AI 额度消耗（模型与 Token 统计）

- `noesis/migrations/v005.py`（schema v5）新增独立 `token_usage` 账本表与时间/模型/来源索引，不混入对话 `events`：
  - `noesis/usage.py` 使用独立 `token_usage` 游标增量扫描 Codex（`token_usage_record` 及旧版 `token_count` 回退，
    从 `turn_context` / `thread_settings_applied` 追踪会话内模型切换，跳过 `compacted` 快照防重）、
    Claude Code（按 `session:message.id` 幂等合并多段流式分片，将 `input_tokens + cache_creation + cache_read`
    归一化为总输入，且包含 `subagents/` 消耗）、DSH（同时采集含文本与纯工具调用步的 `assistant/message`
    以及 `compaction/summary` 用量）和 NOESIS 自身 DeepSeek 调用（`briefings/*.json` 与收藏 `organize`）。
  - `collect`、`digest`、`organize` 执行时自动同步 `token_usage`；`noesis usage` CLI 与桌面服务
    `GET /api/usage`、`POST /api/usage/sync` 支持 `today`（24 小时）、`7d`、`30d`、`365d`（按月）及单日下钻与来源筛选。
- `noesis/todo_page.py` 侧边栏新增「额度消耗 / AI Usage」（带今日消耗徽标）：顶部提供来源筛选、
  `当天 / 近 7 天 / 近 30 天 / 近 365 天` 切换与手动同步；展示 4 张核心指标卡（总 Token 与调用数、输入与缓存命中率、
  输出与思考推理、日均/主力模型与峰值）、GitHub 提交记录风格 365 天 5 级绿色热力图（支持悬停浮层与点击任意日期下钻至
  24 小时分布）、按模型堆叠的趋势柱状图，以及模型消耗排行表、客户端来源占比与每日明细列表。
- 已直接精简：提取 `usage.read_usage` 合并 `todo_server.py` 与 `cli.py` 的只读连接与同步样板；
  合并 `_parse_codex_record` 中 `session_meta` 与 `turn_context` 的重复 `cwd`/`model` 提取；
  `db.upsert_token_usage` 直接复用 `TokenUsage.id` 计算主键哈希；移除 `sync_usage` 中会导致部分回填污染完整历史游标的 `start` 截断；
  去除首屏 `#usage` 启动时的重复请求；提取 `usage._new_totals` / `_add_usage` / `_first_model` 合并 `usage_report` 中
  3 处重复的 7 字段累加与 7 次 `sum(...)` 扫描，将 `make_noesis_usage` 的时间格式异常收敛到内部，删除 `_sync_noesis` 两处重复捕获与冗余空字典兜底；
  前端提取 `bindUsageTip` 与 `toggleUsageDay` 合并热力图、趋势柱状图和每日明细列表的重复浮层与日期切换绑定，并清理 `db.py` 未使用导入。
- Bug（已修复）：
  1. 初版 `.day-chip` 的 `display: inline-flex` 覆盖了 `[hidden]`，未选单日时标题旁残留空白圆点；已补 `.day-chip[hidden] { display: none }`。
  2. 初版「当天」模式第 4 张指标卡用 24px 字号展示较长模型名会被截断；已为模型名设专用字号与悬停完整标题。
  3. 初版 `_sync_noesis` 每次同步都会对已整理的收藏重复执行 `upsert` 写事务；改为跳过已入库 `usage_id`，空闲同步零写事务。
  4. 初版按单一客户端筛选时 `summary.today_tokens` 只统计当前筛选来源；改为始终返回本机当日全来源总消耗，保证侧边栏徽标一致。
  5. 补齐 `tests/test_todo.py` 默认偏好断言对 `usage_period` 的校验。
  6. `read_usage` 与 `Board.usage` 原先在校验 `period` / `day` / `source` 前就执行 `sync_usage` 磁盘扫描，且 `collection.lock` 被其他采集任务占用跳过同步时仍刷新 15 秒节流时间戳；已抽离 `parse_usage_filter` 前置校验，并通过 `try_sync_usage` 仅在实际完成同步后更新节流时间。
  7. `_sync_dsh` 原先仅捕获 `OSError`，未捕获 `zstd` 子进程超时等 `subprocess.SubprocessError` 及单文件 `sqlite3.Error`，且独立 `reasoningTokens` 在 `total - output` 兜底时会误计入 `input_tokens`；已补齐单文件异常隔离并将独立推理 Token 归入 `output_tokens`。
  8. `todo_page.py` 的 `loadUsage` 缺少请求序号保护，同步请求与快速切换周期/来源并发时旧响应会覆盖新筛选结果（或同步完成后新筛选仍停留在旧快照）；已增加请求序号与在途同步计数，过期同步完成后自动按当前筛选刷新一次。
  9. 热力图月份表头固定 `span 3` 在末尾两列（如 53 列网格第 52 列进入新月份）会撑出 CSS Grid 隐式第 54/55 列，导致月份标题与下方周列错位；已将跨度钳制在 `totalCols - col` 内，并为内部横向滚动与窗口失焦补齐浮层关闭、仅对可下钻的按日柱状图显示手型光标。
  10. Claude Code 与 Codex 缺失消息 ID 时的行号回退键补入 `path.stem`，避免共享 `sessionId` 的多文件（如 `subagents/`）发生行号冲突。
- Bug：除此之外本轮未发现已证实 bug。
- 验证：完整测试 **267 passed**（含 `tests/test_usage.py` 覆盖 v4→v5 迁移、Codex 新旧格式防重与切模型、
  Claude Code 多段与 subagents、DSH 纯工具步/压缩摘要/独立推理 Token 与子进程超时隔离、参数前置校验与锁竞争节流、
  时区跨日分桶、热力图连续天数、接口鉴权与 CLI）；Node VM JS 语法检查与
  `git diff --check` 通过；无头 Chrome 1440×1040 核对当天/30天/365天及中英文截图无异常。
- 未验证：若需在已安装的 `~/Applications/NOESIS.app` 中直接看到新界面，需运行 `scripts/install.sh` 更新本地运行包后实机查看。

## 已知限制

- 命令行方式下页面需要终端中的 `noesis todo` 进程保持运行；桌面应用无此问题。
- 消息在生成日报时已被截断到 120/300 字，应用里只能显示截断后的内容。
- 修改源码后需重新运行 `scripts/install.sh`，应用使用的是数据目录中的运行包。
- 窗口宽度小于约 1360px 时表格仍会超出，可以横向滑动，但不显示滚动条。
- 分组固定为三种状态，暂不支持自定义列和新建分组。
- 待办尚未接入晨报或日报。
