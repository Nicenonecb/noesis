"""Read-only local status detection and official hook receiver for the AI workbench."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess

from .config import ConfigError
from .files import atomic_write
from .runtime import file_lock
from .workbench import TOOL_IDS, read_acks, require_tool

STATES = ('idle', 'running', 'waiting', 'done')
RUNNING_WINDOW_SEC = 90.0
WAITING_WINDOW_SEC = 180.0
DONE_WINDOW_SEC = 7200.0
HOOK_FRESH_RUNNING_SEC = 300.0
TAIL_BYTES = 65536

_DSH_CACHE: dict[str, tuple[int, int, str, str]] = {}


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec='seconds')


def _parse_iso(value: str | None) -> float | None:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _hook_path(config, tool_id: str) -> Path:
    return config.root / 'run/workbench-hooks' / f'{tool_id}.json'


def record_hook_event(
    config,
    tool_id: str,
    state: str,
    *,
    summary: str = '',
    session_id: str = '',
    now: float | None = None,
) -> dict:
    """Persist an official local hook callback (e.g. Claude Code Hooks or Codex notify)."""
    require_tool(tool_id)
    if state not in STATES:
        raise ConfigError(f'工作台状态无效：{state}')
    stamp = _iso(now if now is not None else datetime.now(timezone.utc).timestamp())
    payload = {
        'tool': tool_id,
        'state': state,
        'summary': str(summary or '').strip()[:80],
        'session_id': str(session_id or '').strip()[:120],
        'updated_at': stamp,
        'signal': 'hook',
    }
    with file_lock(config.root / 'run/workbench-hooks.lock'):
        atomic_write(_hook_path(config, tool_id), json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    return payload


def read_hook_event(config, tool_id: str) -> dict | None:
    path = _hook_path(config, tool_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('state') not in STATES:
        return None
    return data


def _tail_jsonl(path: Path, max_bytes: int = TAIL_BYTES) -> list[dict]:
    try:
        size = path.stat().st_size
        with path.open('rb') as handle:
            if size > max_bytes:
                handle.seek(size - max_bytes)
                handle.readline()  # Discard partial leading line.
            raw_lines = handle.read().splitlines()
    except OSError:
        return []
    records = []
    for raw in raw_lines:
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except (ValueError, UnicodeError):
            continue
        if isinstance(obj, dict):
            records.append(obj)
    return records


def _newest_path(candidates) -> tuple[Path, os.stat_result] | None:
    best = None
    best_mtime = -1
    for path in candidates:
        try:
            if path.is_symlink() or not path.is_file():
                continue
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime_ns > best_mtime:
            best_mtime = stat.st_mtime_ns
            best = (path, stat)
    return best


def _newest_codex_file(root: Path):
    if not root.is_dir():
        return None
    # Fast path for standard YYYY/MM/DD hierarchy; fall back to flat rglob for test fixtures.
    year_dirs = sorted(
        (p for p in root.iterdir() if p.is_dir() and p.name.isdigit() and len(p.name) == 4),
        reverse=True,
    )
    for ydir in year_dirs[:2]:
        month_dirs = sorted((p for p in ydir.iterdir() if p.is_dir() and p.name.isdigit()), reverse=True)
        for mdir in month_dirs[:2]:
            day_dirs = sorted((p for p in mdir.iterdir() if p.is_dir() and p.name.isdigit()), reverse=True)
            for ddir in day_dirs[:3]:
                hit = _newest_path(ddir.glob('*.jsonl'))
                if hit is not None:
                    return hit
    return _newest_path(root.rglob('*.jsonl'))


def _detect_codex(config, now: float) -> dict | None:
    root = config.source_path('codex', 'sessions_root')
    hit = _newest_codex_file(root)
    if hit is None:
        return None
    path, stat = hit
    age = max(0.0, now - stat.st_mtime)
    if age > DONE_WINDOW_SEC:
        return None
    records = _tail_jsonl(path)
    state = 'idle'
    for rec in reversed(records):
        kind = rec.get('type')
        payload = rec.get('payload') if isinstance(rec.get('payload'), dict) else {}
        ptype = payload.get('type')
        if kind == 'event_msg' and ptype in {'task_complete', 'turn_aborted'}:
            state = 'done'
            break
        if kind == 'event_msg' and ptype in {'task_started', 'user_message', 'agent_reasoning'}:
            state = 'running' if age <= RUNNING_WINDOW_SEC else 'idle'
            break
        if kind == 'response_item' and ptype in {
            'function_call', 'function_call_output', 'custom_tool_call', 'custom_tool_call_output', 'reasoning'
        }:
            state = 'running' if age <= RUNNING_WINDOW_SEC else 'idle'
            break
        if kind == 'response_item' and ptype == 'message':
            role = payload.get('role')
            if role == 'assistant':
                state = 'done' if (payload.get('phase') == 'final_answer' or age >= 2.0) else 'running'
                break
            if role == 'user':
                state = 'running' if age <= RUNNING_WINDOW_SEC else 'idle'
                break
        if kind == 'event_msg' and ptype == 'agent_message':
            state = 'done' if age >= 2.0 else 'running'
            break
        if kind == 'event_msg' and ptype == 'item_completed':
            item = payload.get('item') if isinstance(payload.get('item'), dict) else {}
            itype = item.get('type')
            if itype == 'AgentMessage':
                state = 'done' if age >= 2.0 else 'running'
                break
            if itype == 'UserMessage':
                state = 'running' if age <= RUNNING_WINDOW_SEC else 'idle'
                break
    return {'state': state, 'updated_at': _iso(stat.st_mtime), 'signal': 'session', 'session_id': path.stem}


def _detect_claude_code(config, now: float) -> dict | None:
    root = config.source_path('claude_code', 'root')
    if not root.is_dir():
        return None
    candidates = (p for p in root.rglob('*.jsonl') if 'subagents' not in p.parts)
    hit = _newest_path(candidates)
    if hit is None:
        return None
    path, stat = hit
    age = max(0.0, now - stat.st_mtime)
    if age > DONE_WINDOW_SEC:
        return None
    records = _tail_jsonl(path)
    state = 'idle'
    for rec in reversed(records):
        role = rec.get('type')
        if role not in {'user', 'assistant'}:
            continue
        if role == 'user':
            state = 'running' if age <= RUNNING_WINDOW_SEC else 'idle'
            break
        message = rec.get('message') if isinstance(rec.get('message'), dict) else {}
        blocks = message.get('content')
        has_tool_use = isinstance(blocks, list) and any(
            isinstance(b, dict) and b.get('type') == 'tool_use' for b in blocks
        )
        stop_reason = message.get('stop_reason')
        if stop_reason == 'tool_use' or has_tool_use:
            if age <= 12.0:
                state = 'running'
            elif age <= WAITING_WINDOW_SEC:
                state = 'waiting'
            else:
                state = 'idle'
        else:
            state = 'done'
        break
    return {'state': state, 'updated_at': _iso(stat.st_mtime), 'signal': 'session', 'session_id': path.stem}


def _inspect_dsh_tail(path: Path, stat) -> tuple[str, str]:
    key = str(path)
    cached = _DSH_CACHE.get(key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2], cached[3]
    zstd_bin = shutil.which('zstd')
    if not zstd_bin:
        return 'idle', path.parent.name
    try:
        proc = subprocess.run([zstd_bin, '-dc', str(path)], capture_output=True, timeout=15)
        if proc.returncode != 0:
            return 'idle', path.parent.name
        lines = proc.stdout.decode('utf-8', errors='replace').splitlines()[-40:]
    except (OSError, subprocess.SubprocessError):
        return 'idle', path.parent.name
    last_kind = 'idle'
    session_id = path.parent.name.removeprefix('session-')
    for raw in reversed(lines):
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        kind = rec.get('type')
        if kind == 'assistant/message':
            data = rec.get('data') if isinstance(rec.get('data'), dict) else {}
            msg = data.get('message') if isinstance(data.get('message'), dict) else {}
            content = msg.get('content')
            has_tool = isinstance(content, list) and any(
                isinstance(item, dict) and item.get('type') in {'tool_call', 'tool_use'} for item in content
            )
            last_kind = 'tool_pending' if has_tool else 'assistant_done'
            break
        if kind == 'user/message':
            last_kind = 'user_sent'
            break
    if len(_DSH_CACHE) > 64:
        _DSH_CACHE.clear()
    _DSH_CACHE[key] = (stat.st_mtime_ns, stat.st_size, last_kind, session_id)
    return last_kind, session_id


def _detect_dsh(config, now: float) -> dict | None:
    root = config.source_path('dsh', 'root')
    if not root.is_dir():
        return None
    hit = _newest_path(root.rglob('session.v4.jsonl.zstd'))
    if hit is None:
        return None
    path, stat = hit
    age = max(0.0, now - stat.st_mtime)
    if age > DONE_WINDOW_SEC:
        return None
    if age <= 8.0:
        return {'state': 'running', 'updated_at': _iso(stat.st_mtime), 'signal': 'session',
                'session_id': path.parent.name.removeprefix('session-')}
    last_kind, session_id = _inspect_dsh_tail(path, stat)
    if last_kind == 'assistant_done':
        state = 'done'
    elif last_kind in {'user_sent', 'tool_pending'}:
        state = 'running' if age <= RUNNING_WINDOW_SEC else 'idle'
    else:
        state = 'idle'
    return {'state': state, 'updated_at': _iso(stat.st_mtime), 'signal': 'session', 'session_id': session_id}


def _detect_antigravity(config, now: float) -> dict | None:
    candidates = []
    for raw in config.values.get('antigravity', {}).get('roots', []):
        root = Path(raw).expanduser()
        if not root.is_dir():
            continue
        brain = root / 'brain'
        if brain.is_dir():
            candidates.extend(brain.glob('*/.system_generated/logs/transcript.jsonl'))
        else:
            candidates.extend(root.rglob('transcript.jsonl'))
    hit = _newest_path(candidates)
    if hit is None:
        return None
    path, stat = hit
    age = max(0.0, now - stat.st_mtime)
    if age > DONE_WINDOW_SEC:
        return None
    records = _tail_jsonl(path)
    state = 'idle'
    conv_id = path.parents[2].name if len(path.parents) >= 3 and path.parent.name == 'logs' else path.stem
    for rec in reversed(records):
        rtype = rec.get('type')
        if rtype == 'PLANNER_RESPONSE':
            has_tools = bool(rec.get('tool_calls'))
            done_flag = rec.get('status') == 'DONE'
            if has_tools or not done_flag:
                state = 'running' if age <= RUNNING_WINDOW_SEC else 'idle'
            else:
                state = 'done' if age >= 2.0 else 'running'
            break
        if rtype in {'USER_INPUT', 'GENERIC'}:
            state = 'running' if age <= RUNNING_WINDOW_SEC else 'idle'
            break
    return {'state': state, 'updated_at': _iso(stat.st_mtime), 'signal': 'session', 'session_id': conv_id}


_DETECTORS = {
    'codex': _detect_codex,
    'claude_code': _detect_claude_code,
    'dsh': _detect_dsh,
    'antigravity': _detect_antigravity,
}


def _pick_status(tool_id: str, hook: dict | None, session: dict | None, dispatch: dict | None, now: float) -> dict:
    # Active NOESIS dispatch always wins while running.
    if dispatch and dispatch.get('state') == 'running':
        return dispatch

    candidates: list[tuple[float, int, dict]] = []
    for priority, item in ((3, dispatch), (2, hook), (1, session)):
        if not item:
            continue
        ts = _parse_iso(item.get('updated_at'))
        if ts is None:
            continue
        age = max(0.0, now - ts)
        state = item.get('state', 'idle')
        # Expire stale transient running/waiting hooks so a killed session doesn't spin forever.
        if state == 'running' and age > (HOOK_FRESH_RUNNING_SEC if item.get('signal') == 'hook' else RUNNING_WINDOW_SEC):
            state = 'idle'
        elif state == 'waiting' and age > (HOOK_FRESH_RUNNING_SEC if item.get('signal') == 'hook' else WAITING_WINDOW_SEC):
            state = 'idle'
        elif state == 'done' and age > DONE_WINDOW_SEC:
            state = 'idle'
        normalized = dict(item, state=state)
        candidates.append((ts, priority, normalized))

    if not candidates:
        return {'tool': tool_id, 'state': 'idle', 'updated_at': None, 'summary': '', 'signal': 'none', 'session_id': ''}
    candidates.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    chosen = candidates[0][2]
    return {
        'tool': tool_id,
        'state': chosen.get('state', 'idle'),
        'updated_at': chosen.get('updated_at'),
        'summary': chosen.get('summary', ''),
        'signal': chosen.get('signal', 'session'),
        'session_id': chosen.get('session_id', ''),
    }


def collect_statuses(
    config,
    *,
    dispatch_statuses: dict[str, dict] | None = None,
    now: float | None = None,
) -> dict[str, dict]:
    """Return real-time status map for all workbench tools with unread_done calculation."""
    current = now if now is not None else datetime.now(timezone.utc).timestamp()
    acks = read_acks(config)
    result: dict[str, dict] = {}
    for tool_id in TOOL_IDS:
        hook = read_hook_event(config, tool_id)
        session = _DETECTORS[tool_id](config, current)
        dispatch = (dispatch_statuses or {}).get(tool_id)
        picked = _pick_status(tool_id, hook, session, dispatch, current)
        ack_ts = _parse_iso(acks.get(tool_id))
        upd_ts = _parse_iso(picked.get('updated_at'))
        unread = picked['state'] == 'done' and upd_ts is not None and (ack_ts is None or upd_ts > ack_ts)
        picked['unread_done'] = unread
        result[tool_id] = picked
    return result
