"""Parallel multi-tool task dispatch with official local CLIs, GUI paste handoff and Git Worktree isolation."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import threading
import time

from .config import ConfigError
from .files import atomic_write
from .redact import redact
from .runtime import file_lock
from .workbench import TOOL_MAP, require_tool, resolve_cli

RUN_ID = re.compile(r'^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$')
MAX_PROMPT_CHARS = 20000
MAX_OUTPUT_CHARS = 200000
MAX_DIFF_CHARS = 40000
MAX_HISTORY_RUNS = 40


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _runs_root(config) -> Path:
    root = config.root / 'runs'
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def _run_dir(config, run_id: str) -> Path:
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        raise ConfigError('任务记录 ID 无效。')
    return _runs_root(config) / run_id


def _save_run(config, run: dict) -> None:
    path = _run_dir(config, run['id']) / 'run.json'
    with file_lock(config.root / 'run/workbench-runs.lock'):
        atomic_write(path, json.dumps(run, ensure_ascii=False, indent=2) + '\n')


def load_run(config, run_id: str) -> dict:
    path = _run_dir(config, run_id) / 'run.json'
    if not path.is_file():
        raise ConfigError('未找到该派发记录。')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ConfigError('派发记录已损坏。') from None
    if not isinstance(data, dict):
        raise ConfigError('派发记录格式无效。')
    return data


def list_runs(config, limit: int = MAX_HISTORY_RUNS) -> list[dict]:
    root = _runs_root(config)
    items: list[dict] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name, reverse=True):
        if not entry.is_dir() or not RUN_ID.fullmatch(entry.name):
            continue
        meta = entry / 'run.json'
        if not meta.is_file():
            continue
        try:
            data = json.loads(meta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        items.append({
            'id': data.get('id', entry.name),
            'prompt': (data.get('prompt') or '')[:160],
            'cwd': data.get('cwd', ''),
            'mode': data.get('mode', 'read_only'),
            'created_at': data.get('created_at'),
            'updated_at': data.get('updated_at'),
            'winner': data.get('winner'),
            'targets': {
                tid: {
                    'tool': tid,
                    'channel': t.get('channel'),
                    'state': t.get('state'),
                    'duration_ms': t.get('duration_ms'),
                    'has_worktree': bool(t.get('worktree_path')) and not t.get('worktree_cleaned'),
                }
                for tid, t in (data.get('targets') or {}).items()
            },
        })
        if len(items) >= limit:
            break
    return items


def find_git_root(cwd: Path) -> Path | None:
    try:
        proc = subprocess.run(
            ['git', '-C', str(cwd), 'rev-parse', '--show-toplevel'],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    raw = proc.stdout.strip()
    return Path(raw).resolve() if raw else None


def _has_git_head(git_root: Path) -> bool:
    try:
        proc = subprocess.run(
            ['git', '-C', str(git_root), 'rev-parse', '--verify', 'HEAD'],
            capture_output=True, text=True, timeout=10,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def create_worktree(git_root: Path, cwd: Path, run_id: str, tool_id: str) -> tuple[Path, Path, str]:
    """Create an isolated git worktree under <git_root>/.noesis-worktrees/ and return (wt_root, workdir, branch)."""
    if not _has_git_head(git_root):
        raise ConfigError('当前 Git 仓库还没有提交记录（HEAD），无法创建 Worktree。')
    base = git_root / '.noesis-worktrees'
    base.mkdir(parents=True, exist_ok=True)
    wt_root = base / f'{run_id}-{tool_id}'
    branch = f'noesis/{run_id}/{tool_id}'
    proc = subprocess.run(
        ['git', '-C', str(git_root), 'worktree', 'add', '-b', branch, str(wt_root), 'HEAD'],
        capture_output=True, text=True, timeout=30,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or '').strip()[:200]
        raise ConfigError(f'创建 Worktree 失败：{detail or "请检查 Git 状态。"}')
    try:
        rel = cwd.resolve().relative_to(git_root.resolve())
        workdir = (wt_root / rel) if str(rel) != '.' else wt_root
    except ValueError:
        workdir = wt_root
    if not workdir.is_dir():
        workdir = wt_root
    return wt_root, workdir, branch


def worktree_diff(config, run_id: str, tool_id: str) -> dict:
    require_tool(tool_id)
    run = load_run(config, run_id)
    target = (run.get('targets') or {}).get(tool_id)
    if not target or not target.get('worktree_path'):
        raise ConfigError('该工具本次未启用 Worktree 隔离。')
    if target.get('worktree_cleaned'):
        raise ConfigError('该 Worktree 已清理。')
    wt = Path(target['worktree_path'])
    if not wt.is_dir():
        raise ConfigError('Worktree 目录已不存在。')
    status = subprocess.run(['git', '-C', str(wt), 'status', '--short'], capture_output=True, text=True, timeout=15)
    stat = subprocess.run(['git', '-C', str(wt), 'diff', '--stat', 'HEAD'], capture_output=True, text=True, timeout=15)
    diff = subprocess.run(['git', '-C', str(wt), 'diff', 'HEAD'], capture_output=True, text=True, timeout=15)
    diff_text = redact(diff.stdout)
    truncated = len(diff_text) > MAX_DIFF_CHARS
    if truncated:
        diff_text = diff_text[:MAX_DIFF_CHARS] + '\n…（差异过长已截断）'
    return {
        'run_id': run_id,
        'tool': tool_id,
        'branch': target.get('branch'),
        'worktree_path': str(wt),
        'status': status.stdout.strip(),
        'stat': stat.stdout.strip(),
        'diff': diff_text,
        'truncated': truncated,
    }


def cleanup_worktrees(config, run_id: str) -> dict:
    run = load_run(config, run_id)
    git_root = Path(run['git_root']).resolve() if run.get('git_root') else None
    cleaned: list[str] = []
    if git_root and git_root.is_dir():
        allowed_parent = (git_root / '.noesis-worktrees').resolve()
        for tid, target in (run.get('targets') or {}).items():
            raw_wt = target.get('worktree_path')
            if not raw_wt or target.get('worktree_cleaned'):
                continue
            wt = Path(raw_wt).resolve()
            if not wt.is_relative_to(allowed_parent):
                continue
            if wt.exists():
                subprocess.run(
                    ['git', '-C', str(git_root), 'worktree', 'remove', '--force', str(wt)],
                    capture_output=True, text=True, timeout=30,
                )
            target['worktree_cleaned'] = True
            cleaned.append(tid)
    run['updated_at'] = _now_iso()
    _save_run(config, run)
    return {'run_id': run_id, 'cleaned': cleaned}


def build_cli_command(tool_id: str, executable: str, workdir: str, *, read_only: bool) -> list[str]:
    """Assemble official non-interactive CLI invocations; prompts are always sent via stdin."""
    if tool_id == 'antigravity':
        cmd = [executable, '-p', '--output-format', 'text']
        if read_only:
            cmd += ['--mode', 'plan']
        return cmd
    if tool_id == 'codex':
        sandbox = 'read-only' if read_only else 'workspace-write'
        return [executable, 'exec', '-C', workdir, '--sandbox', sandbox, '-']
    if tool_id == 'claude_code':
        cmd = [executable, '-p', '--output-format', 'text']
        if read_only:
            cmd += ['--permission-mode', 'plan']
        return cmd
    if tool_id == 'dsh':
        return [executable, '--profile', 'headless', '-']
    raise ConfigError(f'未知工作台工具：{tool_id}')


def _terminate_group(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
    except OSError:
        try:
            proc.terminate()
        except OSError:
            return
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass


class DispatchManager:
    """Manages concurrent official-CLI runs and GUI paste handoffs inside NOESIS."""

    def __init__(self, config, *, command_builder=None):
        self.config = config
        self._command_builder = command_builder or build_cli_command
        self._lock = threading.Lock()
        self._procs: dict[tuple[str, str], subprocess.Popen] = {}
        self._runs: dict[str, dict] = {}
        self._latest_by_tool: dict[str, dict] = {}

    def _update_latest(self, tool_id: str, run_id: str, state: str, summary: str = '') -> None:
        self._latest_by_tool[tool_id] = {
            'tool': tool_id,
            'state': state,
            'updated_at': _now_iso(),
            'summary': summary[:80],
            'signal': 'dispatch',
            'session_id': run_id,
        }

    def active_statuses(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self._latest_by_tool.items()}

    def get_run(self, run_id: str) -> dict:
        with self._lock:
            live = self._runs.get(run_id)
            if live is not None:
                return json.loads(json.dumps(live))
        return load_run(self.config, run_id)

    def start_run(
        self,
        *,
        prompt: str,
        cwd: str,
        tools: list[str],
        channels: dict[str, str] | None = None,
        isolate_worktree: bool = True,
        read_only: bool = False,
        auto_submit: bool = False,
    ) -> dict:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ConfigError('请输入要派发的任务内容。')
        clean_prompt = prompt.strip()
        if len(clean_prompt) > MAX_PROMPT_CHARS:
            raise ConfigError(f'任务内容过长（最多 {MAX_PROMPT_CHARS} 字）。')
        if not isinstance(cwd, str) or not cwd.strip():
            raise ConfigError('请选择目标工作目录。')
        cwd_path = Path(cwd).expanduser().resolve()
        if not cwd_path.is_dir():
            raise ConfigError('目标工作目录不存在。')
        if not isinstance(tools, list) or not tools:
            raise ConfigError('请至少选择一个目标工具。')
        ordered_tools: list[str] = []
        for tid in tools:
            if not isinstance(tid, str):
                raise ConfigError('目标工具格式无效。')
            require_tool(tid)
            if tid not in ordered_tools:
                ordered_tools.append(tid)

        channel_map = channels if isinstance(channels, dict) else {}
        run_id = datetime.now(self.config.timezone).strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(3)
        git_root = find_git_root(cwd_path)
        use_worktree = bool(isolate_worktree and not read_only and git_root is not None)
        mode = 'read_only' if read_only else ('worktree' if use_worktree else 'direct')

        now = _now_iso()
        run: dict = {
            'id': run_id,
            'prompt': redact(clean_prompt),
            'cwd': str(cwd_path),
            'git_root': str(git_root) if git_root else None,
            'mode': mode,
            'auto_submit': bool(auto_submit),
            'created_at': now,
            'updated_at': now,
            'winner': None,
            'targets': {},
        }

        gui_dispatches: list[dict] = []
        cli_jobs: list[tuple[str, list[str], str]] = []
        created_worktrees: list[tuple[Path, str]] = []

        try:
            for tid in ordered_tools:
                requested = channel_map.get(tid, 'auto')
                if requested not in {'auto', 'cli', 'gui'}:
                    raise ConfigError(f'工具 {tid} 的派发方式无效。')
                cli_exe = resolve_cli(self.config, tid)
                if requested == 'cli' and not cli_exe:
                    raise ConfigError(f'{TOOL_MAP[tid].name_zh} 未检测到可用的官方 CLI，请改用桌面辅助粘贴或在 config.toml 配置路径。')
                chosen_channel = 'cli' if (requested == 'cli' or (requested == 'auto' and cli_exe)) else 'gui'

                wt_path = None
                branch = None
                workdir = str(cwd_path)
                if use_worktree and git_root is not None:
                    wt_root, resolved_workdir, branch = create_worktree(git_root, cwd_path, run_id, tid)
                    wt_path = str(wt_root)
                    workdir = str(resolved_workdir)
                    created_worktrees.append((wt_root, tid))

                if chosen_channel == 'cli':
                    cmd = self._command_builder(tid, cli_exe, workdir, read_only=read_only)
                    run['targets'][tid] = {
                        'tool': tid,
                        'channel': 'cli',
                        'state': 'running',
                        'workdir': workdir,
                        'worktree_path': wt_path,
                        'worktree_cleaned': False,
                        'branch': branch,
                        'started_at': now,
                        'ended_at': None,
                        'duration_ms': None,
                        'exit_code': None,
                        'output': '',
                        'error': '',
                    }
                    cli_jobs.append((tid, cmd, workdir))
                else:
                    handoff_text = clean_prompt
                    if wt_path:
                        handoff_text = f'[工作目录（独立 Git Worktree）：{workdir}，分支：{branch}]\n\n{clean_prompt}'
                    run['targets'][tid] = {
                        'tool': tid,
                        'channel': 'gui',
                        'state': 'dispatched_gui',
                        'workdir': workdir,
                        'worktree_path': wt_path,
                        'worktree_cleaned': False,
                        'branch': branch,
                        'started_at': now,
                        'ended_at': now,
                        'duration_ms': 0,
                        'exit_code': None,
                        'output': '',
                        'error': '',
                    }
                    tool = TOOL_MAP[tid]
                    gui_dispatches.append({
                        'tool': tid,
                        'bundle_ids': list(tool.bundle_ids),
                        'app_names': list(tool.app_names),
                        'text': handoff_text,
                        'auto_submit': bool(auto_submit),
                    })
        except Exception:
            if git_root is not None:
                for wt_root, _ in created_worktrees:
                    subprocess.run(
                        ['git', '-C', str(git_root), 'worktree', 'remove', '--force', str(wt_root)],
                        capture_output=True, timeout=20,
                    )
            raise

        with self._lock:
            self._runs[run_id] = run
            for tid, _, _ in cli_jobs:
                self._update_latest(tid, run_id, 'running', 'NOESIS 协同任务执行中')
        _save_run(self.config, run)

        for tid, cmd, workdir in cli_jobs:
            thread = threading.Thread(
                target=self._run_cli_worker,
                args=(run_id, tid, cmd, workdir, clean_prompt),
                daemon=True,
            )
            thread.start()

        response = self.get_run(run_id)
        response['gui_dispatches'] = gui_dispatches
        return response

    def _run_cli_worker(self, run_id: str, tool_id: str, cmd: list[str], workdir: str, prompt: str) -> None:
        started = time.monotonic()
        timeout = int(self.config.values.get('workbench', {}).get('cli_timeout', 600))
        proc = None
        output_chunks: list[str] = []
        total_chars = 0
        state = 'done'
        error = ''
        exit_code = None

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=workdir,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                start_new_session=True,
            )
            with self._lock:
                self._procs[(run_id, tool_id)] = proc

            timed_out = threading.Event()

            def _on_timeout():
                timed_out.set()
                _terminate_group(proc)

            timer = threading.Timer(timeout, _on_timeout)
            timer.daemon = True
            timer.start()
            try:
                if proc.stdin is not None:
                    try:
                        proc.stdin.write(prompt + '\n')
                        proc.stdin.close()
                    except OSError:
                        pass

                if proc.stdout is not None:
                    for line in proc.stdout:
                        if total_chars < MAX_OUTPUT_CHARS:
                            chunk = line[: MAX_OUTPUT_CHARS - total_chars]
                            output_chunks.append(chunk)
                            total_chars += len(chunk)
                            with self._lock:
                                target = self._runs[run_id]['targets'][tool_id]
                                target['output'] = redact(''.join(output_chunks))
                                self._runs[run_id]['updated_at'] = _now_iso()
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _terminate_group(proc)
            finally:
                timer.cancel()

            exit_code = proc.poll()
            with self._lock:
                current_state = self._runs[run_id]['targets'][tool_id]['state']
            if current_state == 'stopped':
                state = 'stopped'
            elif timed_out.is_set():
                state = 'error'
                error = f'执行超时（超过 {timeout} 秒）'
            elif exit_code != 0:
                state = 'error'
                error = f'进程退出码 {exit_code}'
        except OSError as exc:
            state = 'error'
            error = f'启动 CLI 失败：{exc.strerror or type(exc).__name__}'
        finally:
            duration_ms = int((time.monotonic() - started) * 1000)
            ended = _now_iso()
            with self._lock:
                self._procs.pop((run_id, tool_id), None)
                run = self._runs[run_id]
                target = run['targets'][tool_id]
                if target['state'] == 'stopped':
                    state = 'stopped'
                target['state'] = state
                target['ended_at'] = ended
                target['duration_ms'] = duration_ms
                target['exit_code'] = exit_code
                target['output'] = redact(''.join(output_chunks))
                target['error'] = error
                run['updated_at'] = ended
                self._update_latest(
                    tool_id,
                    run_id,
                    'done' if state in {'done', 'error'} else 'idle',
                    '协同任务已完成' if state == 'done' else (error or '已停止'),
                )
                snapshot = json.loads(json.dumps(run))
                _save_run(self.config, snapshot)
                if all(t['state'] != 'running' for t in run['targets'].values()):
                    self._runs.pop(run_id, None)

    def stop_run(self, run_id: str, tool_id: str | None = None) -> dict:
        if tool_id is not None:
            require_tool(tool_id)
        procs_to_stop: list[tuple[str, subprocess.Popen]] = []
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return load_run(self.config, run_id)
            targets = [tool_id] if tool_id else list(run['targets'].keys())
            for tid in targets:
                target = run['targets'].get(tid)
                if target and target['state'] == 'running':
                    target['state'] = 'stopped'
                    target['ended_at'] = _now_iso()
                    self._update_latest(tid, run_id, 'idle', '已停止')
                proc = self._procs.get((run_id, tid))
                if proc is not None:
                    procs_to_stop.append((tid, proc))
            run['updated_at'] = _now_iso()
            snapshot = json.loads(json.dumps(run))
            _save_run(self.config, snapshot)
        for _, proc in procs_to_stop:
            _terminate_group(proc)
        return self.get_run(run_id)

    def select_winner(self, run_id: str, tool_id: str | None) -> dict:
        if tool_id is not None:
            require_tool(tool_id)
        with self._lock:
            run = self._runs.get(run_id) or load_run(self.config, run_id)
            if tool_id is not None and tool_id not in run.get('targets', {}):
                raise ConfigError('本次任务未包含该工具。')
            run['winner'] = tool_id
            run['updated_at'] = _now_iso()
            if run_id in self._runs:
                self._runs[run_id] = run
            snapshot = json.loads(json.dumps(run))
            _save_run(self.config, snapshot)
        return snapshot

    def cleanup_worktrees(self, run_id: str) -> dict:
        result = cleanup_worktrees(self.config, run_id)
        with self._lock:
            live = self._runs.get(run_id)
            if live is not None:
                for tid in result['cleaned']:
                    if tid in live.get('targets', {}):
                        live['targets'][tid]['worktree_cleaned'] = True
        return result

    def shutdown(self) -> None:
        with self._lock:
            running = list(self._procs.values())
            self._procs.clear()
        for proc in running:
            _terminate_group(proc)
