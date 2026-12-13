"""Loopback-only todo board. Requests need the per-launch token, so other sites cannot drive it."""

from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

from .config import ConfigError
from .files import atomic_write
from .goal import check_goal, create_goal, goal_path, load_goal
from .routine import check_routine, create_routine, read_routine, routine_path
from .runtime import file_lock
from .projects import resolve_project
from .todo import STATUSES, TAGS, change_todo, read_todos
from .usage import PERIODS, parse_usage_filter, read_usage, try_sync_usage
from .workbench import TOOL_IDS, TOOLS, ack_tool, hook_snippets, tool_descriptor
from .workbench_dispatch import DispatchManager, list_runs, worktree_diff
from .workbench_status import collect_statuses, record_hook_event
from .render.markdown import PLUGINS, BriefingRenderer
from ._vendor.mistune import create_markdown
from ._vendor.mistune.plugins.table import table_in_list
from .todo_page import PAGE

MAX_BODY = 128 * 1024
DEFAULT_PREFS = {
    'lang': 'zh', 'view': 'todo', 'folded': ['done'], 'expanded': [], 'widths': {}, 'usage_period': '30d',
    'workbench_notify': True, 'workbench_sound': False, 'workbench_auto_submit': False,
}
VIEWS = ('goal', 'routine', 'todo', 'daily', 'usage', 'settings', 'dispatch', *(f'tool:{tid}' for tid in TOOL_IDS))
GROUPS = (*STATUSES, 'done_today')
COLUMNS = ('title', 'tag', 'status', 'cat', 'note', 'folder', 'dur', 'upd', 'crt', 'parent')
DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
FRONT_MATTER = re.compile(r'\A---\n.*?\n---\n', re.S)


class DailyRenderer(BriefingRenderer):
    def softbreak(self):
        return '<br>\n'  # Match Obsidian: note/excerpt lines under a list item stay on their own lines.


_render = create_markdown(renderer=DailyRenderer(escape=True), plugins=[*PLUGINS, table_in_list])
FLAT = re.compile(r'^(?P<lead>[ \t]*(?:- )?)(?P<tag>👤 \d{2}:\d{2} |🤖 |备注：|摘录：)(?P<body>.*⏎.*)$', re.M)
BLOCK = re.compile(r'(#{1,6} |\||[-*+] |>|\d+\. |```)')


def _unflatten(match):
    # daily.py folds each message onto one line (⏎ for newlines, ʼʼʼ for fences) so
    # Obsidian keeps the list intact; the viewer restores it as Markdown nested in the item.
    pad = ' ' * len(match['lead'].expandtabs())
    lines = match['body'].replace('ʼʼʼ', '```').replace(' ⏎ ', '\n').replace('⏎', '\n').split('\n')
    head = match['lead'] + match['tag'].rstrip()
    if lines and not BLOCK.match(lines[0]):
        head += ' ' + lines.pop(0)
    return head + ('\n' + '\n'.join(pad + line if line else pad for line in lines) if lines else '')


def render_daily(text):
    # What remains are session-title headings, which must stay on one line.
    return _render(FLAT.sub(_unflatten, text).replace(' ⏎ ', ' '))
WIKILINK = re.compile(r'\[\[([^\]|]+)(?:\|([^\]]*))?\]\]')


class Board:
    def __init__(self, config, port, *, command_builder=None):
        self.config = config
        self.port = port
        self.token = secrets.token_urlsafe(24)
        self._projects = {}
        self._last_usage_sync = 0.0
        self.dispatcher = DispatchManager(config, command_builder=command_builder)

    @property
    def url(self):
        return f'http://127.0.0.1:{self.port}/?token={self.token}'

    def _folder_info(self, paths):
        """Map linked folders to NOESIS projects and their latest recorded activity (read-only)."""
        if not paths or not self.config.db_path.exists():
            return {path: {'project': None, 'last_activity': None, 'exists': Path(path).is_dir()} for path in paths}
        connection = sqlite3.connect(self.config.db_path.as_uri() + '?mode=ro', uri=True)
        connection.row_factory = sqlite3.Row
        try:
            missing = [path for path in paths if path not in self._projects]
            if missing:  # Project resolution may call git, so it is cached per server run.
                repos = [dict(row) for row in connection.execute('SELECT * FROM repos WHERE enabled=1')]
                self._projects |= {path: resolve_project(path, repos) for path in missing}
            return {path: {'project': self._projects[path], 'last_activity': connection.execute(
                'SELECT max(ts) FROM events WHERE project=?', (self._projects[path],)).fetchone()[0],
                'exists': Path(path).is_dir()}
                for path in paths}
        finally:
            connection.close()

    def snapshot(self):
        todos = read_todos(self.config)
        paths = sorted({path for item in todos for path in item['folders']})
        return {'todos': todos, 'folders': self._folder_info(paths), 'tags': TAGS, 'statuses': STATUSES,
                'now': datetime.now(self.config.timezone).isoformat(timespec='seconds')}

    def daily_days(self):
        return sorted((path.stem for path in (self.config.root / 'daily').glob('*.md') if DAY.fullmatch(path.stem)),
                      reverse=True)

    def daily(self, day):
        # The fixed pattern keeps lookups inside daily/; logs hold collected text, so render escaped.
        path = self.config.root / 'daily' / f'{day}.md'
        if not DAY.fullmatch(day) or not path.is_file():
            raise ConfigError('没有这一天的日报。')
        text = FRONT_MATTER.sub('', path.read_text())
        # Obsidian links point at vault files the page cannot open; keep their labels.
        text = WIKILINK.sub(lambda match: '📎 ' + (match.group(2) or Path(match.group(1)).stem), text)
        return {'date': day, 'html': render_daily(text)}

    def usage(self, params, *, force_sync=False):
        period = params.get('period', ['30d'])[0]
        day = params.get('day', [''])[0] or None
        source = params.get('source', ['all'])[0]
        parse_usage_filter(period, day, source)
        if force_sync or params.get('sync', ['0'])[0] == '1' or (time.monotonic() - self._last_usage_sync >= 15.0):
            if try_sync_usage(self.config)[0]:
                self._last_usage_sync = time.monotonic()
        return read_usage(self.config, period=period, day=day, source=source)

    def workbench_snapshot(self):
        statuses = collect_statuses(self.config, dispatch_statuses=self.dispatcher.active_statuses())
        tools = [tool_descriptor(self.config, tool) | {'status': statuses[tool.id]} for tool in TOOLS]
        return {'tools': tools, 'statuses': statuses, 'hooks': hook_snippets(self.config)}

    def workbench_statuses(self):
        return {'statuses': collect_statuses(self.config, dispatch_statuses=self.dispatcher.active_statuses())}

    def prefs(self):
        path = self.config.root / 'ui.json'
        stored = json.loads(path.read_text()) if path.exists() else {}
        return DEFAULT_PREFS | {key: value for key, value in stored.items() if key in DEFAULT_PREFS}

    def save_prefs(self, changes):
        """Interface choices live in the data dir: the app's loopback origin changes port every launch."""
        checks = {'lang': lambda v: v in ('zh', 'en'),
                  'view': lambda v: v in VIEWS,
                  'usage_period': lambda v: v in PERIODS,
                  'workbench_notify': lambda v: type(v) is bool,
                  'workbench_sound': lambda v: type(v) is bool,
                  'workbench_auto_submit': lambda v: type(v) is bool,
                  'folded': lambda v: isinstance(v, list) and set(v) <= set(GROUPS),
                  'expanded': lambda v: isinstance(v, list) and len(v) <= 500
                  and all(isinstance(i, str) and len(i) <= 32 for i in v),
                  'widths': lambda v: isinstance(v, dict) and set(v) <= set(COLUMNS)
                  and all(type(px) is int and 60 <= px <= 1200 for px in v.values())}
        for key, value in changes.items():
            if key not in checks or not checks[key](value):
                raise ConfigError(f'界面设置 {key} 无效。')
        with file_lock(self.config.root / 'run/ui.lock'):
            merged = self.prefs() | changes
            atomic_write(self.config.root / 'ui.json', json.dumps(merged, ensure_ascii=False, indent=2) + '\n')
        return merged

    def _folder(self, body):
        item = next((item for item in read_todos(self.config) if item['id'] == body.get('id')), None)
        index = body.get('index')
        if item is None or not isinstance(index, int) or not 0 <= index < len(item['folders']):
            raise ConfigError('未找到该关联文件夹。')
        return item['folders'][index]

    def dispatch(self, method, target, headers, body=b''):
        """Return (status, content type, bytes). Kept free of sockets so tests stay offline."""
        if headers.get('Host') != f'127.0.0.1:{self.port}':
            return 403, 'text/plain', b'forbidden'  # Blocks DNS rebinding to the loopback port.
        parsed = urlsplit(target)
        if method == 'GET' and parsed.path == '/':
            if parse_qs(parsed.query).get('token') != [self.token]:
                return 403, 'text/plain', b'forbidden'
            page = PAGE.replace('__TOKEN__', self.token)
            return 200, 'text/html; charset=utf-8', page.encode()
        if not parsed.path.startswith('/api/') or not secrets.compare_digest(headers.get('X-Noesis-Token', ''), self.token):
            return 403, 'text/plain', b'forbidden'
        try:
            data = json.loads(body or b'{}')
            if not isinstance(data, dict):
                raise ConfigError('请求格式无效。')
            route = (method, parsed.path)
            if route == ('GET', '/api/todos'):
                result = self.snapshot()
            elif route == ('GET', '/api/prefs'):
                result = self.prefs()
            elif route == ('PUT', '/api/prefs'):
                result = self.save_prefs(data)
            elif route == ('GET', '/api/daily'):
                result = {'days': self.daily_days()}
            elif method == 'GET' and parsed.path.startswith('/api/daily/'):
                result = self.daily(parsed.path.rsplit('/', 1)[1])
            elif route == ('GET', '/api/usage'):
                result = self.usage(parse_qs(parsed.query))
            elif route == ('POST', '/api/usage/sync'):
                result = self.usage(parse_qs(parsed.query), force_sync=True)
            elif route == ('GET', '/api/goal'):
                result = load_goal(self.config)
            elif route == ('POST', '/api/goal/check'):
                result = check_goal(self.config, **{key: data.get(key) for key in ('line', 'done', 'version')})
            elif route == ('POST', '/api/goal/create'):
                result = create_goal(self.config)
            elif route == ('POST', '/api/goal/open'):
                if not goal_path(self.config).is_file():
                    raise ConfigError('目标文件不存在，请先创建。')
                subprocess.run(['open', '-t', str(goal_path(self.config))], check=True, timeout=10)
                result = {'status': 'opened'}
            elif route == ('GET', '/api/routine'):
                anchor = parse_qs(parsed.query).get('date', [''])[0]
                result = read_routine(self.config, date.fromisoformat(anchor) if anchor else None)
            elif route == ('POST', '/api/routine/check'):
                result = check_routine(self.config, day=data.get('date'), title=data.get('title'), done=data.get('done'))
            elif route == ('POST', '/api/routine/create'):
                result = create_routine(self.config)
            elif route == ('POST', '/api/routine/open'):
                if not routine_path(self.config).is_file():
                    raise ConfigError('作息文件不存在，请先创建。')
                subprocess.run(['open', '-t', str(routine_path(self.config))], check=True, timeout=10)
                result = {'status': 'opened'}
            elif route == ('POST', '/api/todos'):
                result = change_todo(self.config, 'create', **data)
            elif method == 'PATCH' and parsed.path.startswith('/api/todos/'):
                result = change_todo(self.config, 'update', identity=parsed.path.rsplit('/', 1)[1], **data)
            elif route == ('POST', '/api/move'):
                result = change_todo(self.config, 'move', identity=data.get('id'),
                                     **{key: value for key, value in data.items() if key != 'id'})
            elif route == ('POST', '/api/delete'):
                result = change_todo(self.config, 'delete', ids=[str(item) for item in data.get('ids', [])])
            elif route == ('POST', '/api/pick-folder'):
                result = pick_folder()
            elif route == ('POST', '/api/open-folder'):
                subprocess.run(['open', self._folder(data)], check=True, timeout=10)
                result = {'status': 'opened'}
            elif route == ('GET', '/api/workbench'):
                result = self.workbench_snapshot()
            elif route == ('GET', '/api/workbench/status'):
                result = self.workbench_statuses()
            elif route == ('POST', '/api/workbench/ack'):
                result = {'acks': ack_tool(self.config, data.get('tool'))}
            elif route == ('POST', '/api/workbench/hook'):
                result = record_hook_event(
                    self.config, data.get('tool'), data.get('state'),
                    summary=data.get('summary', ''), session_id=data.get('session_id', ''),
                )
            elif route == ('GET', '/api/workbench/runs'):
                result = {'runs': list_runs(self.config)}
            elif route == ('POST', '/api/workbench/dispatch'):
                result = self.dispatcher.start_run(
                    prompt=data.get('prompt'),
                    cwd=data.get('cwd'),
                    tools=data.get('tools'),
                    channels=data.get('channels'),
                    isolate_worktree=bool(data.get('isolate_worktree', True)),
                    read_only=bool(data.get('read_only', False)),
                    auto_submit=bool(data.get('auto_submit', False)),
                )
            elif parsed.path.startswith('/api/workbench/runs/'):
                parts = parsed.path[len('/api/workbench/runs/'):].split('/')
                run_id = parts[0]
                if method == 'GET' and len(parts) == 1:
                    result = self.dispatcher.get_run(run_id)
                elif method == 'GET' and len(parts) == 2 and parts[1] == 'diff':
                    tool_param = parse_qs(parsed.query).get('tool', [''])[0]
                    result = worktree_diff(self.config, run_id, tool_param)
                elif method == 'POST' and len(parts) == 2 and parts[1] == 'stop':
                    result = self.dispatcher.stop_run(run_id, data.get('tool'))
                elif method == 'POST' and len(parts) == 2 and parts[1] == 'select':
                    result = self.dispatcher.select_winner(run_id, data.get('tool'))
                elif method == 'POST' and len(parts) == 2 and parts[1] == 'cleanup':
                    result = self.dispatcher.cleanup_worktrees(run_id)
                else:
                    return 404, 'application/json', b'{"error":"not_found"}'
            else:
                return 404, 'application/json', b'{"error":"not_found"}'
        except (ConfigError, ValueError, TypeError) as exc:
            # ConfigError carries user-facing Chinese text; other parse errors stay generic.
            message = str(exc) if isinstance(exc, ConfigError) else '请求格式无效。'
            return 400, 'application/json', json.dumps({'error': message}, ensure_ascii=False).encode()
        except (OSError, subprocess.SubprocessError):
            return 500, 'application/json', json.dumps({'error': '本机操作失败。'}, ensure_ascii=False).encode()
        return 200, 'application/json', json.dumps(result, ensure_ascii=False).encode()


def pick_folder():
    """Native macOS folder chooser; the browser alone cannot report absolute paths."""
    script = ('tell application (path to frontmost application as text) to '
              'POSIX path of (choose folder with prompt "选择要关联的文件夹")')
    result = subprocess.run(['osascript', '-e', script], capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        return {'status': 'cancelled'}
    return {'status': 'picked', 'path': result.stdout.strip().rstrip('/') or '/'}


def serve(config, *, port=0, open_browser=True, exit_on_stdin_eof=False):
    class Handler(BaseHTTPRequestHandler):
        def _respond(self):
            length = int(self.headers.get('Content-Length') or 0)
            if length > MAX_BODY:
                status, kind, payload = 413, 'text/plain', b'too large'
            else:
                status, kind, payload = board.dispatch(self.command, self.path, self.headers, self.rfile.read(length))
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_POST = do_PATCH = do_PUT = _respond

        def log_message(self, *args):
            pass  # Request lines carry the token; keep them out of terminals and logs.

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    board = Board(config, server.server_address[1])
    print(f'NOESIS 待办已启动：{board.url}\n按 Ctrl+C 停止。', flush=True)
    if open_browser:
        subprocess.run(['open', board.url], check=False)
    if exit_on_stdin_eof:
        # The desktop app holds stdin open; when it quits or crashes the server follows.
        threading.Thread(target=lambda: (sys.stdin.read(), server.shutdown()), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        board.dispatcher.shutdown()
        server.server_close()
    return 0
