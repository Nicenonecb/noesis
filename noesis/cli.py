"""Local initialization, diagnostics and one-shot conversation collection."""

import argparse
from dataclasses import asdict
from datetime import timedelta
import json
from pathlib import Path
import sqlite3
import sys

from . import __version__
from .config import ConfigError, initialize, load_config
from .doctor import diagnose
from .models import USAGE_SOURCES
from .redact import redact
from .runtime import AlreadyRunning, run_logger, collection_lock


def backfill_window(value):
    if value == 'all':
        return value
    if value.endswith('d') and value[:-1].isdigit() and int(value[:-1]) > 0:
        return timedelta(days=int(value[:-1]))
    raise argparse.ArgumentTypeError('使用 7d、30d 或 all。')


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="noesis",
        description="NOESIS · 求是 本地活动采集（M1）",
        epilog="从实事中求是，让每一次循环都进到高一级",
    )
    root.add_argument("--version", action="version", version=__version__)
    root.add_argument("--data-dir", type=Path, help="数据目录（默认 ~/NOESIS 或 NOESIS_DATA_DIR）")
    sub = root.add_subparsers(dest="command", required=True)
    collect = sub.add_parser("collect", help="增量采集本地 Claude Code / Codex / DSH 对话")
    collect.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS)
    collect.add_argument("--source", choices=["all", "claude_code", "codex", "dsh", 'git','browser_history'], default="all")
    history = collect.add_mutually_exclusive_group()
    history.add_argument("--replay", action="store_true", help="重读完整来源，幂等回填且不改变增量游标")
    history.add_argument('--backfill', type=backfill_window, help='回填 7d / 30d / all，更新增量游标')
    collect.add_argument('--dry-run', action='store_true', help='解析并统计，不修改数据库和游标')
    stats = sub.add_parser("stats", help="查看来源事件数量与最近采集状态")
    stats.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS)
    search = sub.add_parser("search", help="搜索本地记录（中文短词同样支持）")
    search.add_argument("query")
    search.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS)
    search.add_argument("--source", choices=["claude_code", "codex", "dsh", "git", "browser_history", "capture"])
    search.add_argument("--limit", type=int, default=50)
    repos=sub.add_parser('repos',help='查看、添加或停用 Git 仓库')
    repos.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    actions=repos.add_subparsers(dest='action',required=True)
    actions.add_parser('list')
    for action in ('add','disable'):
        actions.add_parser(action).add_argument('path',type=Path)
    reproject=sub.add_parser('reproject',help='统一既有事件和会话的项目名')
    reproject.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    capture=sub.add_parser('capture',help='截图收藏，后台识别文字')
    capture.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    capture.add_argument('--window-id',type=int)
    capture.add_argument('--app',default='')
    capture.add_argument('--app-name',default='')
    capture.add_argument('--window-title',default='')
    capture.add_argument('--region',action='store_true')
    for command in ('capture-ocr','annotate'):
        child=sub.add_parser(command)
        child.add_argument('id')
        child.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
        if command=='annotate':
            child.add_argument('--note',required=True)
    inbox=sub.add_parser('import-inbox',help='导入收件箱目录里已经保存的截图')
    inbox.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    inbox.add_argument('--wait',type=float,default=1.0,help='启动后等待文件写完的秒数')
    inbox.add_argument('--limit',type=int,default=50,help='本次最多导入的数量')
    organize=sub.add_parser('organize',help='让 AI 整理收藏的标题、摘要与标签')
    organize.add_argument('id')
    organize.add_argument('--force',action='store_true',help='忽略已有整理结果，重新调用模型')
    organize.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    for command in ('build-daily','daily-run'):
        daily=sub.add_parser(command,help='生成每日 Markdown；daily-run 先采集')
        daily.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
        choice=daily.add_mutually_exclusive_group()
        choice.add_argument('--date',default='today')
        choice.add_argument('--catch-up',type=int)
    audit=sub.add_parser('audit-redaction',help='仅报告脱敏命中位置，可修复并重建 Markdown')
    audit.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    audit.add_argument('--fix',action='store_true')
    focus = sub.add_parser('focus', help='设置发展方向，记录每日行动与反馈')
    focus.add_argument('--data-dir', type=Path, default=argparse.SUPPRESS)
    focus_actions = focus.add_subparsers(dest='action', required=True)
    focus_actions.add_parser('list')
    for action in ('add', 'update', 'pause', 'resume', 'checkin'):
        command = focus_actions.add_parser(action)
        command.add_argument('--expected-day', help=argparse.SUPPRESS)
        if action != 'add':
            command.add_argument('id')
        if action in {'add', 'update'}:
            command.add_argument('--title', required=action == 'add')
            command.add_argument('--direction', required=action == 'add')
            command.add_argument('--step', required=action == 'add')
        if action == 'checkin':
            command.add_argument('--outcome', choices=['done', 'missed', 'snoozed'], required=True)
            command.add_argument('--note', default='')
            command.add_argument('--until', help='延后到 YYYY-MM-DD，默认明天')
    todo = sub.add_parser('todo', help='打开本机待办表格，可为任务关联文件夹')
    todo.add_argument('--data-dir', type=Path, default=argparse.SUPPRESS)
    todo.add_argument('--port', type=int, default=0, help='监听 127.0.0.1 的端口，默认随机')
    todo.add_argument('--no-open', action='store_true', help='不自动打开浏览器')
    todo.add_argument('--exit-on-stdin-eof', action='store_true', help=argparse.SUPPRESS)
    todo_actions = todo.add_subparsers(dest='action')
    todo_actions.add_parser('serve', help='启动本机表格页面（默认）')
    todo_actions.add_parser('list')
    add_todo = todo_actions.add_parser('add')
    add_todo.add_argument('title')
    add_todo.add_argument('--tag', choices=['urgent_important', 'important', 'urgent', 'neither'])
    add_todo.add_argument('--category', default='')
    add_todo.add_argument('--folder', action='append', default=[], help='关联文件夹，可重复')
    from .usage import PERIODS
    usage = sub.add_parser('usage', help='统计本机 AI 模型与 Token 消耗（当天/7天/30天/本年度/365天/累计）')
    usage.add_argument('--data-dir', type=Path, default=argparse.SUPPRESS)
    usage.add_argument('--period', choices=list(PERIODS), default='30d')
    usage.add_argument('--day', help='查看指定日期 YYYY-MM-DD 的按小时消耗')
    usage.add_argument('--source', choices=['all', *sorted(USAGE_SOURCES)], default='all')
    usage.add_argument('--no-sync', action='store_true', help='仅读取已入库数据，不增量扫描会话文件')
    digest=sub.add_parser('digest',help='用 DeepSeek 生成指定完整日期的晨报')
    digest.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    digest.add_argument('--date',default='yesterday')
    digest.add_argument('--force',action='store_true',help='重新调用模型，替换已有晨报')
    for command, help_text in [('digest-check','检查本地环境变量与官方模型接口'),
                               ('digest-key','隐藏输入 DeepSeek Key，保存到数据目录 .env')]:
        model=sub.add_parser(command,help=help_text)
        model.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    morning=sub.add_parser('morning-run',help='按计划生成晨报；解锁后请求展示')
    morning.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    morning.add_argument('--unlocked',action='store_true')
    morning.add_argument('--unlock-event',action='store_true',help='原生观察器报告一次真实解锁，可补一次临时故障重试')
    ack=sub.add_parser('morning-ack',help='由本机晨报窗口确认已经展示')
    ack.add_argument('date')
    ack.add_argument('--failure',action='store_true')
    ack.add_argument('--data-dir',type=Path,default=argparse.SUPPRESS)
    wb_hook = sub.add_parser('workbench-hook', help='接收官方 Hook 回调并更新工作台状态')
    wb_hook.add_argument('tool', choices=['antigravity', 'codex', 'claude_code', 'dsh'])
    wb_hook.add_argument('state', choices=['idle', 'running', 'waiting', 'done'])
    wb_hook.add_argument('--summary', default='')
    wb_hook.add_argument('--session-id', default='')
    wb_hook.add_argument('--data-dir', type=Path, default=argparse.SUPPRESS)
    wb_hook.add_argument('extra', nargs='*', help=argparse.SUPPRESS)
    for name, help_text in [("init", "初始化目录、配置与数据库，可重复运行"), ("doctor", "只读检查路径与权限，列出手动操作")]:
        command = sub.add_parser(name, help=help_text)
        command.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS, help="数据目录")
        if name == "doctor":
            command.add_argument("--strict", action="store_true", help="检测到 ❌ 时返回退出码 1")
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    config = None
    try:
        if args.command == "init":
            config = initialize(args.data_dir)
            print(redact(f"✅ 初始化完成：{config.root}（保留已有配置与数据）"))
            return 0
        config = load_config(args.data_dir)
        if args.command == 'focus':
            from .focus import change_focus, read_focuses
            from .digest.render import refresh_focus
            if args.action == 'list':
                result = read_focuses(config)
            else:
                fields = {key: getattr(args, key) for key in ('title', 'direction', 'step', 'outcome', 'note', 'until', 'expected_day')
                          if hasattr(args, key)}
                result = change_focus(config, args.action, identity=getattr(args, 'id', None), **fields)
                # No model request: refresh today's local reminder after feedback.
                result['path'] = refresh_focus(config)
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.command == 'todo':
            from .todo import change_todo, read_todos
            if args.action in {None, 'serve'}:
                from .todo_server import serve
                return serve(config, port=args.port, open_browser=not args.no_open, exit_on_stdin_eof=args.exit_on_stdin_eof)
            if args.action == 'list':
                result = read_todos(config)
            else:
                result = change_todo(config, 'create', title=args.title, tag=args.tag, category=args.category,
                                     folders=[str(Path(path).expanduser().resolve()) for path in args.folder])
            print(json.dumps(result, ensure_ascii=False))
            return 0
        if args.command in {'digest','digest-key','digest-check','morning-run','morning-ack'}:
            from datetime import date,datetime
            from .digest import client
            from .digest.digest import generate
            from .digest.schedule import morning_run,acknowledge
            try:
                if args.command=='digest-key':
                    import getpass
                    if not sys.stdin.isatty():
                        raise client.DigestError('interactive_terminal_required')
                    try:
                        key=getpass.getpass('DeepSeek API Key（隐藏输入）: ')
                    except (EOFError,KeyboardInterrupt):
                        return 130
                    client.save_api_key(config.root / '.env',key)
                    result={'status':'saved','variable':client.ENV_NAME,'path':str(config.root / '.env')}
                elif args.command=='digest-check':
                    result=client.check_model(config.root / '.env')
                elif args.command=='digest':
                    selected=datetime.now(config.timezone).date()-timedelta(days=1) if args.date=='yesterday' else date.fromisoformat(args.date)
                    result=generate(config,selected,force=args.force)
                elif args.command=='morning-ack':
                    result=acknowledge(config,args.date,failure=args.failure)
                else:
                    result=morning_run(config,unlocked=args.unlocked or args.unlock_event,unlock_event=args.unlock_event)
                print(json.dumps(result,ensure_ascii=False))
                return 1 if result.get('status')=='failed' else 0
            except client.DigestError as exc:
                print(json.dumps({'status':'failed','error':str(exc)},ensure_ascii=False))
                return 1
        if args.command in {'build-daily','daily-run'}:
            from .render.daily import build_daily
            collected=None
            if args.command=='daily-run':
                from .collectors.collect import collect
                collected=collect(config)
            result=build_daily(config,day=args.date,catch_up=args.catch_up)
            print(json.dumps({'daily':result,'collect':collected} if collected is not None else result,ensure_ascii=False))
            return 1 if collected and any(r['status'] in {'partial','failed'} for r in collected.values()) else 0
        if args.command=='audit-redaction':
            from .audit import audit_redaction
            result=audit_redaction(config,fix=args.fix)
            print(json.dumps(result,ensure_ascii=False))
            return 1 if result['remaining'] else 0
        if args.command in {'capture','capture-ocr','annotate'}:
            from .capture.capture import create_capture,enrich_capture,annotate
            if args.command=='capture':
                result=create_capture(config,window_id=args.window_id,app=args.app,app_name=args.app_name,window_title=args.window_title,region=args.region)
            elif args.command=='capture-ocr':
                result=enrich_capture(config,args.id)
            else:
                result=annotate(config,args.id,args.note)
            print(json.dumps(result,ensure_ascii=False))
            return 0
        if args.command=='import-inbox':
            from .capture.inbox import run_inbox
            if args.wait<0 or args.limit<1:
                raise ValueError('wait 不能为负，limit 必须大于零。')
            print(json.dumps(run_inbox(config,wait=args.wait,limit=args.limit),ensure_ascii=False))
            return 0
        if args.command=='organize':
            from .organize import organize_capture
            result=organize_capture(config,args.id,force=args.force)
            print(json.dumps(result,ensure_ascii=False))
            return 0 if result['status'] in {'done','cached'} else 1
        if args.command in {'repos','reproject'}:
            from .db import Database
            from . import queries
            from .collectors.git_log import repo_info
            with collection_lock(config.root), Database(config.db_path) as db:
                with db.transaction():
                    if args.command=='reproject':
                        output={'updated':db.reproject()}
                    elif args.action=='list':
                        output=queries.get_repos(db.connection)
                    elif args.action=='add':
                        info=repo_info(args.path)
                        db.upsert_repo(info,'config')
                        db.set_repo_enabled(info['path'],True)
                        output=info
                    else:
                        db.set_repo_enabled(args.path,False)
                        output={'disabled':str(args.path.resolve())}
                print(json.dumps(output,ensure_ascii=False))
                return 0
        if args.command == 'usage':
            from .usage import read_usage
            output = read_usage(config, period=args.period, day=args.day,
                                source=args.source, sync=not args.no_sync)
            print(json.dumps(output, ensure_ascii=False))
            return 0
        if args.command == 'workbench-hook':
            from .workbench_status import record_hook_event
            output = record_hook_event(
                config, args.tool, args.state, summary=args.summary, session_id=args.session_id
            )
            print(json.dumps(output, ensure_ascii=False))
            return 0
        if args.command in {"stats", "search"}:
            from . import queries
            # Read-only commands never migrate or acquire the writer lock.
            connection = sqlite3.connect(config.db_path.as_uri() + "?mode=ro", uri=True)
            connection.row_factory = sqlite3.Row
            try:
                if args.command == "stats":
                    output = asdict(queries.stats(connection, tz=config.timezone))
                else:
                    hits = queries.search(connection, args.query, limit=args.limit, sources=args.source)
                    output = [{"id": hit.event.id, "source": hit.event.source, "ts": hit.event.ts,
                               "project": hit.event.project, "title": hit.event.title,
                               "snippet": hit.snippet} for hit in hits]
                print(json.dumps(output, ensure_ascii=False, sort_keys=True))
                return 0
            finally:
                connection.close()
        if args.command == "collect":
            from .collectors.collect import collect
            results = collect(config, args.source, replay=args.replay, backfill=args.backfill, dry_run=args.dry_run)
            print(json.dumps(results, ensure_ascii=False, sort_keys=True))
            return 1 if any(result.get("status") in {"partial", "failed"}
                            for result in results.values()) else 0
        checks = diagnose(config)
        for check in checks:
            print(check.render())
        failed = sum(check.status == "fail" for check in checks)
        manual = sum(check.status == "manual" for check in checks)
        print(f"诊断完成：{failed} 项失败，{manual} 项需要手动验证；未启动采集或定时任务。")
        return 1 if args.strict and failed else 0
    except AlreadyRunning as exc:
        with run_logger(config) as logger:
            logger.info(str(exc))
        print(str(exc))
        return 0
    except ConfigError as exc:
        print(f"❌ {exc}", file=sys.stderr)
    except (OSError, sqlite3.Error, ValueError) as exc:
        if config is not None and args.command in {'capture','capture-ocr','annotate','import-inbox','organize'}:
            import traceback
            frames=';'.join(f'{Path(frame.filename).name}:{frame.lineno}:{frame.name}' for frame in traceback.extract_tb(exc.__traceback__))
            try:
                with run_logger(config) as logger:
                    logger.error('command=%s error=%s frames=%s',args.command,type(exc).__name__,frames)
            except OSError:
                pass  # A log write error must not obscure the original failure.
        # Paths, SQLite errors, and invalid data can contain source text/secrets.
        print(f"❌ 操作失败（{type(exc).__name__}）。请检查本机配置、目录权限和数据库。", file=sys.stderr)
    return 2
