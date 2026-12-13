"""AI model and token usage extraction, incremental sync and period analytics."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
from zoneinfo import ZoneInfo

from . import queries
from .collectors import dsh
from .config import ConfigError
from .db import Database
from .models import TokenUsage, USAGE_SOURCES, utc_timestamp
from .projects import resolve_project
from .redact import redact
from .runtime import AlreadyRunning, file_lock
from .sqlite_snapshot import history_snapshot
from .timeutils import day_range

PERIODS = ('today', '7d', '30d', 'year', '365d', 'all')
DAY_RE = re.compile(r'\d{4}-\d{2}-\d{2}')
EFFORT_SUFFIX_RE = re.compile(r'^(.+)-(?:low|medium|high|xhigh)$', re.IGNORECASE)
CODEX_UUID_RE = re.compile(r'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$', re.IGNORECASE)
CODEX_STATE_RE = re.compile(r'^state_(\d+)$')
CODEX_LINE_MARKERS = (
    b'"token_usage_record"',
    b'"token_count"',
    b'"session_meta"',
    b'"turn_context"',
    b'"thread_settings_applied"',
    b'"compacted"',
)
TOP_SERIES_MODELS = 6
TOKEN_KEYS = (
    'input_tokens', 'output_tokens', 'cache_read_tokens',
    'cache_write_tokens', 'reasoning_tokens', 'total_tokens',
)
MAGPIE_AGENT_SOURCES = {
    'codex': 'codex',
    'dsh': 'dsh',
    'claude_code': 'claude_code',
    'claude-code': 'claude_code',
    'claude': 'claude_code',
    'agy': 'antigravity',
    'antigravity': 'antigravity',
    'antigravity-cli': 'antigravity',
}


def _int(value) -> int:
    return value if type(value) is int and value >= 0 else 0


def _rollout_stem(path: Path) -> str:
    name = path.name
    if name.endswith('.jsonl.zst'):
        return name[:-10]
    if name.endswith('.jsonl'):
        return name[:-6]
    return path.stem


def _codex_thread_id(path: Path) -> str | None:
    match = CODEX_UUID_RE.search(_rollout_stem(path))
    return match.group(1) if match else None


def _find_zstd() -> str | None:
    found = shutil.which('zstd')
    if found:
        return found
    for candidate in ('/opt/homebrew/bin/zstd', '/usr/local/bin/zstd'):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def normalize_model(raw: str) -> str:
    clean = raw.strip()
    if '/' in clean:
        tail = clean.rsplit('/', 1)[-1].strip()
        if tail:
            clean = tail
    if match := EFFORT_SUFFIX_RE.match(clean):
        stem = match.group(1).strip()
        if stem:
            clean = stem
    return clean


def _first_model(*candidates, default: str) -> str:
    for item in candidates:
        if isinstance(item, str) and item.strip():
            return normalize_model(item)
    return normalize_model(default)


def parse_usage_filter(period: str = '30d', day: str | None = None,
                       source: str | None = None) -> tuple[str, date | None, str | None]:
    if period not in PERIODS:
        raise ConfigError('统计周期无效。')
    if source in ('', 'all'):
        source = None
    if source is not None and source not in USAGE_SOURCES:
        raise ConfigError('数据来源无效。')
    selected_date = None
    if day:
        if not DAY_RE.fullmatch(day):
            raise ConfigError('日期格式无效。')
        try:
            selected_date = date.fromisoformat(day)
        except ValueError:
            raise ConfigError('日期格式无效。') from None
    return period, selected_date, source


def make_noesis_usage(usage_id: str, ts: str, model: str, usage: dict, *, project: str | None = None) -> TokenUsage | None:
    if not isinstance(usage, dict) or not isinstance(ts, str):
        return None
    prompt = _int(usage.get('prompt_tokens', usage.get('prompt')))
    completion = _int(usage.get('completion_tokens', usage.get('completion')))
    cache_read = _int(usage.get('prompt_cache_hit_tokens', usage.get('cache_read')))
    reasoning = _int(usage.get('reasoning_tokens', usage.get('reasoning')))
    reported_total = _int(usage.get('total_tokens', usage.get('total')))
    if reported_total > 0 and prompt == 0 and completion == 0:
        prompt = reported_total
    input_total = max(prompt, cache_read)
    total = reported_total if reported_total >= input_total + completion else input_total + completion
    if total > input_total + completion:
        input_total = total - completion
    if total <= 0:
        return None
    clean_model = _first_model(model, default='deepseek-flash')
    try:
        return TokenUsage(
            'noesis', usage_id, ts, clean_model, project=project,
            input_tokens=input_total, output_tokens=completion,
            cache_read_tokens=cache_read, reasoning_tokens=reasoning, total_tokens=total,
        )
    except ValueError:
        return None


def _parse_claude_record(record, state, path, line, project_of):
    session = record.get('sessionId') or state.get('session') or path.stem
    if isinstance(session, str) and session:
        state['session'] = session
    if isinstance(record.get('cwd'), str) and record['cwd']:
        state['cwd'] = record['cwd']
    if record.get('type') != 'assistant':
        return None
    message = record.get('message')
    if not isinstance(message, dict):
        return None
    usage = message.get('usage')
    timestamp = record.get('timestamp')
    model = message.get('model') or record.get('requestedModel')
    if not isinstance(usage, dict) or not isinstance(timestamp, str):
        return None
    if not isinstance(model, str) or not model.strip() or model.strip() == '<synthetic>':
        return None
    uncached = _int(usage.get('input_tokens'))
    cache_read = _int(usage.get('cache_read_input_tokens'))
    cache_write = _int(usage.get('cache_creation_input_tokens'))
    output = _int(usage.get('output_tokens'))
    details = usage.get('output_tokens_details') if isinstance(usage.get('output_tokens_details'), dict) else {}
    reasoning = _int(details.get('thinking_tokens', usage.get('thinking_tokens')))
    input_total = uncached + cache_read + cache_write
    total = input_total + output
    if total <= 0:
        return None
    msg_id = message.get('id')
    uuid = record.get('uuid')
    sid = state.get('session') or path.stem
    if isinstance(msg_id, str) and msg_id.strip():
        usage_id = f'msg:{msg_id.strip()}'
    else:
        identity = uuid.strip() if isinstance(uuid, str) and uuid.strip() else f'{path.stem}:line:{line}'
        usage_id = f'{sid}:{identity}'
    return TokenUsage(
        'claude_code', usage_id, timestamp, normalize_model(model),
        session_id=sid, project=project_of(state.get('cwd')),
        input_tokens=input_total, output_tokens=output,
        cache_read_tokens=cache_read, cache_write_tokens=cache_write,
        reasoning_tokens=reasoning, total_tokens=total,
    )


def _parse_codex_record(record, state, path, line, project_of, *, fallback_model=None):
    kind, payload = record.get('type'), record.get('payload')
    if not isinstance(payload, dict):
        return None
    stem = _rollout_stem(path)
    if kind in {'session_meta', 'turn_context'}:
        if kind == 'session_meta':
            session = payload.get('id') or payload.get('session_id') or stem
            if not state.get('session') and isinstance(session, str) and session:
                state['session'] = session
        if isinstance(payload.get('cwd'), str) and payload['cwd']:
            state['cwd'] = payload['cwd']
        if isinstance(payload.get('model'), str) and payload['model'].strip():
            state['model'] = payload['model'].strip()
        return None
    if kind == 'event_msg' and payload.get('type') == 'thread_settings_applied':
        settings = payload.get('thread_settings')
        if isinstance(settings, dict):
            if isinstance(settings.get('cwd'), str) and settings['cwd']:
                state['cwd'] = settings['cwd']
            collab = settings.get('collaboration_mode')
            collab_model = (collab['settings'].get('model')
                            if isinstance(collab, dict) and isinstance(collab.get('settings'), dict) else None)
            model = settings.get('model') or collab_model
            if isinstance(model, str) and model.strip():
                state['model'] = model.strip()
        return None
    if kind == 'compacted':
        resume = payload.get('resume_metadata')
        prev = resume.get('previous_turn_settings') if isinstance(resume, dict) else None
        if not state.get('model') and isinstance(prev, dict) and isinstance(prev.get('model'), str) and prev['model'].strip():
            state['model'] = prev['model'].strip()
        return None
    usage = None
    suffix = None
    response_id = None
    if kind == 'token_usage_record':
        state['saw_usage_record'] = True
        usage = payload.get('usage')
        rid = payload.get('response_id')
        if isinstance(rid, str) and rid.strip():
            response_id = rid.strip()
        else:
            suffix = f'tur:{stem}:{line}'
    elif kind == 'event_msg' and payload.get('type') == 'token_count' and not state.get('saw_usage_record'):
        info = payload.get('info')
        if isinstance(info, dict):
            total_obj = info.get('total_token_usage')
            last_obj = info.get('last_token_usage')
            cum_total = _int(total_obj.get('total_tokens')) if isinstance(total_obj, dict) else 0
            last_cum = _int(state.get('last_cum_total'))
            if isinstance(last_obj, dict) and cum_total > 0:
                if cum_total > last_cum:
                    state['last_cum_total'] = cum_total
                    usage = last_obj
                elif cum_total < last_cum:
                    state['tc_epoch'] = _int(state.get('tc_epoch')) + 1
                    state['last_cum_total'] = cum_total
                    usage = last_obj
                if usage is not None:
                    epoch = _int(state.get('tc_epoch'))
                    suffix = f'tc:{cum_total}' if epoch == 0 else f'tc:{epoch}:{cum_total}'
    if not isinstance(usage, dict):
        return None
    timestamp = record.get('timestamp') or payload.get('timestamp')
    if not isinstance(timestamp, str):
        return None
    raw_input = _int(usage.get('input_tokens'))
    cache_read = _int(usage.get('cached_input_tokens'))
    cache_write = _int(usage.get('cache_write_input_tokens'))
    output = _int(usage.get('output_tokens'))
    reasoning = _int(usage.get('reasoning_output_tokens'))
    reported_total = _int(usage.get('total_tokens'))
    if reported_total > 0 and reported_total >= output:
        input_total = max(reported_total - output, cache_read + cache_write)
    else:
        input_total = max(raw_input, cache_read + cache_write)
    total = input_total + output
    if total <= 0:
        return None
    sid = state.get('session') or payload.get('thread_id') or payload.get('session_id') or stem
    if not isinstance(sid, str) or not sid:
        sid = stem
    inline_model = (payload.get('model') if isinstance(payload.get('model'), str) and payload['model'].strip()
                    else state.get('model'))
    if inline_model:
        model = normalize_model(inline_model)
    else:
        resolved_fallback = fallback_model() if callable(fallback_model) else fallback_model
        model = _first_model(resolved_fallback, default='codex')
    usage_id = f'resp:{response_id}' if response_id else f'{sid}:{suffix}'
    return TokenUsage(
        'codex', usage_id, timestamp, model,
        session_id=sid, project=project_of(state.get('cwd')),
        input_tokens=input_total, output_tokens=output,
        cache_read_tokens=cache_read, cache_write_tokens=cache_write,
        reasoning_tokens=reasoning, total_tokens=total,
    )


def _sync_jsonl_file(db, path: Path, source_name: str, parse_record, project_of, *, replay=False, reset=False):
    cursor_key = f'{source_name}:{path.resolve()}'
    old = None if (replay or reset) else db.get_cursor('token_usage', cursor_key)
    with path.open('rb') as handle:
        stat = os.fstat(handle.fileno())
        if (old and old.get('device') == stat.st_dev and old.get('inode') == stat.st_ino
                and old.get('size') == stat.st_size and old.get('mtime') == stat.st_mtime_ns
                and old.get('offset') == stat.st_size):
            return 0
        offset = old.get('offset', 0) if old else 0
        digest = hashlib.sha256()
        valid = bool(old and old.get('device') == stat.st_dev
                     and old.get('inode') == stat.st_ino and offset <= stat.st_size)
        if valid:
            remaining = offset
            while remaining:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    valid = False
                    break
                digest.update(chunk)
                remaining -= len(chunk)
            valid = valid and digest.hexdigest() == old.get('prefix_hash')
        if valid:
            state = dict(old.get('state') or {})
            line_number = _int(old.get('line'))
        else:
            offset, line_number, state = 0, 0, {}
            handle.seek(0)
            digest = hashlib.sha256()
        written = 0
        finished = False
        while not finished:
            batch = []
            for _ in range(1000):
                if handle.tell() >= stat.st_size:
                    finished = True
                    break
                raw = handle.readline(stat.st_size - handle.tell())
                if not raw.endswith(b'\n'):
                    finished = True
                    break
                digest.update(raw)
                offset = handle.tell()
                line_number += 1
                try:
                    record = json.loads(raw)
                    if not isinstance(record, dict):
                        continue
                    item = parse_record(record, state, path, line_number, project_of)
                except (ValueError, TypeError, KeyError, OverflowError):
                    continue
                if item is not None:
                    batch.append(item)
            with db.transaction():
                if batch:
                    written += db.upsert_token_usage(batch)
                if not replay:
                    db.set_cursor('token_usage', cursor_key, {
                        'offset': offset, 'line': line_number, 'device': stat.st_dev,
                        'inode': stat.st_ino, 'size': stat.st_size, 'mtime': stat.st_mtime_ns,
                        'prefix_hash': digest.hexdigest(), 'state': state,
                    })
        return written


def _magpie_first_ts(config) -> str | None:
    if not config.values['sources'].get('magpie', False):
        return None
    path = config.source_path('magpie', 'usage_file')
    if path.is_symlink() or not path.is_file():
        return None
    earliest = None
    try:
        with path.open('rb') as handle:
            for _ in range(30):
                raw = handle.readline(65536)
                if not raw:
                    break
                try:
                    record = json.loads(raw)
                except ValueError:
                    continue
                ts_raw = record.get('t') if isinstance(record, dict) else None
                if not isinstance(ts_raw, str):
                    continue
                try:
                    parsed = datetime.fromisoformat(ts_raw.replace('Z', '+00:00'))
                    if parsed.tzinfo is None or parsed.utcoffset() is None:
                        continue
                    shifted = utc_timestamp(parsed - timedelta(minutes=5))
                except ValueError:
                    continue
                earliest = shifted if earliest is None or shifted < earliest else earliest
    except OSError:
        return None
    return earliest


def _parse_dsh_session_usage(
    path: Path, project_of, *, skip_magpie_after: str | None = None,
) -> tuple[list[TokenUsage], list[str]]:
    lines = dsh._zstd(path)
    identity = path.parent.name.removeprefix('session-')
    session = identity
    cwd = None
    state_model = None
    state_provider = None
    records = []
    skipped_ids = []
    for number, raw in enumerate(lines, 1):
        try:
            record = json.loads(raw)
            if not isinstance(record, dict):
                continue
        except (ValueError, TypeError):
            continue
        kind = record.get('type')
        data = record.get('data') if isinstance(record.get('data'), dict) else {}
        if kind == 'session':
            if isinstance(record.get('id'), str) and record['id']:
                session = record['id']
            if isinstance(record.get('cwd'), str) and record['cwd']:
                cwd = record['cwd']
            continue
        if kind in {'request/context', 'model/selection'}:
            if isinstance(data.get('model'), str) and data['model'].strip():
                state_model = data['model'].strip()
            if isinstance(data.get('provider'), str) and data['provider'].strip():
                state_provider = data['provider'].strip()
            continue
        if kind == 'request/header':
            cfg = data['header'].get('config') if isinstance(data.get('header'), dict) else None
            if isinstance(cfg, dict) and isinstance(cfg.get('model'), str) and cfg['model'].strip():
                state_model = cfg['model'].strip()
            continue
        if kind not in {'assistant/message', 'compaction/summary'}:
            continue
        usage = data.get('usage')
        if not isinstance(usage, dict):
            continue
        try:
            stamp = utc_timestamp(dsh._timestamp(record.get('time')))
        except (ValueError, TypeError, OverflowError):
            continue
        if kind == 'assistant/message':
            msg = data.get('message') if isinstance(data.get('message'), dict) else {}
            src = msg.get('source') if isinstance(msg.get('source'), dict) else {}
            replay = src.get('replayState') if isinstance(src.get('replayState'), dict) else {}
            resp = replay.get('response') if isinstance(replay.get('response'), dict) else {}
            model = _first_model(resp.get('model'), src.get('model'), state_model, default='deepseek')
            provider = src.get('provider') or state_provider
            msg_id = msg.get('id')
            suffix = f"msg:{msg_id}" if isinstance(msg_id, str) and msg_id else f"seq:{record.get('seq', number)}"
        else:
            src = data.get('source') if isinstance(data.get('source'), dict) else {}
            model = _first_model(data.get('model'), src.get('model'), state_model, default='deepseek')
            provider = src.get('provider') or data.get('provider') or state_provider
            comp_id = data.get('compactionId')
            suffix = f"compact:{comp_id}" if isinstance(comp_id, str) and comp_id else f"seq:{record.get('seq', number)}"
        usage_id = f'{session}:{suffix}'
        if (skip_magpie_after is not None
                and isinstance(provider, str)
                and 'magpie' in provider.lower()
                and stamp >= skip_magpie_after):
            skipped_ids.append(redact(usage_id))
            continue
        uncached = _int(usage.get('inputTokens'))
        cache_read = _int(usage.get('cacheReadTokens'))
        cache_write = _int(usage.get('cacheWriteTokens'))
        output = _int(usage.get('outputTokens'))
        reasoning = _int(usage.get('reasoningTokens'))
        reported_total = _int(usage.get('totalTokens'))
        computed_input = uncached + cache_read + cache_write
        output_total = (output + reasoning if reasoning > 0 and reported_total >= computed_input + output + reasoning
                        else max(output, reasoning))
        total = max(reported_total, computed_input + output_total)
        input_total = max(computed_input, total - output_total)
        if total <= 0:
            continue
        records.append(TokenUsage(
            'dsh', usage_id, stamp, model,
            session_id=session, project=project_of(cwd),
            input_tokens=input_total, output_tokens=output_total,
            cache_read_tokens=cache_read, cache_write_tokens=cache_write,
            reasoning_tokens=reasoning, total_tokens=total,
        ))
    return records, skipped_ids


def _sync_dsh(config, db, project_of, *, replay=False, reset=False):
    root = config.source_path('dsh', 'root')
    if not root.is_dir():
        return 0
    skip_magpie_after = _magpie_first_ts(config)
    paths = []
    for directory, _, files in os.walk(root):
        if dsh.SESSION_FILE in files:
            candidate = Path(directory) / dsh.SESSION_FILE
            if not candidate.is_symlink():
                paths.append(candidate)
    written = 0
    for path in sorted(paths):
        try:
            stat = path.stat()
        except OSError:
            continue
        cursor_key = f'dsh:{path.resolve()}'
        old = None if (replay or reset) else db.get_cursor('token_usage', cursor_key)
        if (old and old.get('mtime') == stat.st_mtime_ns
                and old.get('size') == stat.st_size
                and old.get('skip_magpie_after') == skip_magpie_after):
            continue
        try:
            items, skipped_ids = _parse_dsh_session_usage(
                path, project_of, skip_magpie_after=skip_magpie_after,
            )
            with db.transaction():
                for start in range(0, len(skipped_ids), 500):
                    chunk = skipped_ids[start:start + 500]
                    placeholders = ','.join('?' for _ in chunk)
                    db.connection.execute(
                        f"DELETE FROM token_usage WHERE source='dsh' AND usage_id IN ({placeholders})",
                        chunk,
                    )
                if items:
                    written += db.upsert_token_usage(items)
                if not replay:
                    db.set_cursor('token_usage', cursor_key, {
                        'mtime': stat.st_mtime_ns, 'size': stat.st_size,
                        'skip_magpie_after': skip_magpie_after,
                    })
        except (OSError, subprocess.SubprocessError, sqlite3.Error):
            continue
    return written


def _make_antigravity_parser(skip_byom: bool):
    def parse(record, state, path, line, project_of):
        if record.get('type') != 'PLANNER_RESPONSE':
            return None
        raw_model = record.get('model')
        if not isinstance(raw_model, str) or not raw_model.strip():
            return None
        if raw_model.strip() == 'MODEL_GOOGLE_GEMINI_INTERNAL_BYOM':
            if skip_byom:
                return None
            raw_model = 'antigravity-byom'
        timestamp = record.get('created_at')
        if not isinstance(timestamp, str):
            return None
        uncached = _int(record.get('input_tokens'))
        cache_read = _int(record.get('cache_read_tokens'))
        output = _int(record.get('output_tokens'))
        input_total = uncached + cache_read
        total = input_total + output
        if total <= 0:
            return None
        conv_id = path.parents[2].name if len(path.parents) >= 3 and path.parent.name == 'logs' else path.stem
        step = record.get('step_index')
        suffix = f'step:{step}' if type(step) is int and step >= 0 else f'line:{line}'
        return TokenUsage(
            'antigravity', f'{conv_id}:{suffix}', timestamp, normalize_model(raw_model),
            session_id=conv_id,
            input_tokens=input_total, output_tokens=output,
            cache_read_tokens=cache_read, total_tokens=total,
        )
    return parse


def _antigravity_transcripts(config) -> list[Path]:
    seen_roots = set()
    paths = []
    for raw in config.values['antigravity']['roots']:
        root = Path(raw).expanduser()
        if root.is_symlink() or not root.is_dir():
            continue
        try:
            resolved = root.resolve()
        except OSError:
            continue
        if resolved in seen_roots:
            continue
        seen_roots.add(resolved)
        brain = root / 'brain'
        if brain.is_symlink() or not brain.is_dir():
            continue
        try:
            entries = sorted(brain.iterdir())
        except OSError:
            continue
        for conv_dir in entries:
            if conv_dir.is_symlink() or not conv_dir.is_dir():
                continue
            sys_dir = conv_dir / '.system_generated'
            logs_dir = sys_dir / 'logs'
            transcript = logs_dir / 'transcript.jsonl'
            if (not sys_dir.is_symlink() and not logs_dir.is_symlink()
                    and not transcript.is_symlink() and transcript.is_file()):
                paths.append(transcript)
    return paths


def _sync_antigravity(config, db, project_of, *, replay=False, reset=False):
    magpie_file = config.source_path('magpie', 'usage_file')
    skip_byom = bool(config.values['sources'].get('magpie', False)
                     and not magpie_file.is_symlink() and magpie_file.is_file())
    if skip_byom and not replay:
        has_byom = db.connection.execute(
            "SELECT 1 FROM token_usage WHERE source='antigravity' AND model='antigravity-byom' LIMIT 1"
        ).fetchone()
        if has_byom:
            with db.transaction():
                db.connection.execute(
                    "DELETE FROM token_usage WHERE source='antigravity' AND model='antigravity-byom'"
                )
    parse_fn = _make_antigravity_parser(skip_byom)
    cursor_prefix = 'antigravity:no-byom' if skip_byom else 'antigravity:with-byom'
    written = 0
    for path in _antigravity_transcripts(config):
        try:
            written += _sync_jsonl_file(db, path, cursor_prefix, parse_fn, project_of,
                                        replay=replay, reset=reset)
        except (OSError, sqlite3.Error):
            continue
    return written


def _parse_magpie_record(record, state, path, line, project_of):
    timestamp = record.get('t')
    if not isinstance(timestamp, str):
        return None
    uncached = _int(record.get('in'))
    cache_read = _int(record.get('cache_read'))
    cache_write = _int(record.get('cache_write'))
    output = _int(record.get('out'))
    reasoning = _int(record.get('reasoning'))
    input_total = uncached + cache_read + cache_write
    total = input_total + output
    if total <= 0:
        return None
    agent = record.get('agent').strip().lower() if isinstance(record.get('agent'), str) else ''
    target_source = MAGPIE_AGENT_SOURCES.get(agent, 'magpie')
    rid = record.get('response_id')
    if isinstance(rid, str) and rid.strip():
        prefix = 'msg' if target_source == 'claude_code' else 'resp'
        usage_id = f'{prefix}:{rid.strip()}'
    else:
        usage_id = f'magpie:{path.stem}:line:{line}'
    sid = record.get('session') or record.get('native_session')
    session_id = sid.strip() if isinstance(sid, str) and sid.strip() else None
    ws = record.get('ws') if isinstance(record.get('ws'), str) and record.get('ws').strip() else None
    model = _first_model(record.get('served'), record.get('model'), record.get('req'), default='magpie')
    return TokenUsage(
        target_source, usage_id, timestamp, model,
        session_id=session_id, project=project_of(ws),
        input_tokens=input_total, output_tokens=output,
        cache_read_tokens=cache_read, cache_write_tokens=cache_write,
        reasoning_tokens=reasoning, total_tokens=total,
    )


def _sync_magpie(config, db, project_of, *, replay=False, reset=False):
    path = config.source_path('magpie', 'usage_file')
    if path.is_symlink() or not path.is_file():
        return 0
    try:
        return _sync_jsonl_file(db, path, 'magpie', _parse_magpie_record, project_of,
                                replay=replay, reset=reset)
    except (OSError, sqlite3.Error):
        return 0


def _sync_noesis(config, db, *, replay=False, reset=False):
    written = 0
    briefings = config.root / 'briefings'
    if briefings.is_dir():
        for path in sorted(briefings.glob('*.json')):
            if path.is_symlink():
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            cursor_key = f'briefing:{path.resolve()}'
            old = None if (replay or reset) else db.get_cursor('token_usage', cursor_key)
            if old and old.get('mtime') == stat.st_mtime_ns and old.get('size') == stat.st_size:
                continue
            try:
                record = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            item = None
            if isinstance(record, dict) and record.get('mode') == 'model':
                ts = record.get('generated_at')
                model = record.get('response_model') or record.get('model') or 'deepseek-flash'
                delivery = record.get('delivery_day') or path.stem
                item = make_noesis_usage(f'digest:{delivery}:{ts}', ts, model, record.get('usage') or {})
            try:
                with db.transaction():
                    if item:
                        written += db.upsert_token_usage([item])
                    if not replay:
                        db.set_cursor('token_usage', cursor_key, {'mtime': stat.st_mtime_ns, 'size': stat.st_size})
            except sqlite3.Error:
                continue
    existing_ids = (
        set() if (replay or reset)
        else {row[0] for row in db.connection.execute("SELECT usage_id FROM token_usage WHERE source='noesis'")}
    )
    capture_items = []
    for row in db.connection.execute(
        "SELECT id, ts, project, meta FROM events WHERE source='capture' AND json_extract(meta, '$.ai.status')='done'"
    ):
        try:
            meta = json.loads(row['meta'])
        except ValueError:
            continue
        ai = meta.get('ai') if isinstance(meta, dict) else None
        if not isinstance(ai, dict) or not isinstance(ai.get('usage'), dict):
            continue
        ts = ai.get('generated_at') if isinstance(ai.get('generated_at'), str) else row['ts']
        uid = f"organize:{row['id']}:{ts}"
        if redact(uid) in existing_ids:
            continue
        model = ai.get('response_model') or 'deepseek-flash'
        item = make_noesis_usage(uid, ts, model, ai['usage'],
                                 project=ai.get('project') or row['project'])
        if item:
            capture_items.append(item)
    if capture_items:
        with db.transaction():
            written += db.upsert_token_usage(capture_items)
    return written


def try_sync_usage(config, *, sources=None, replay=False, reset=False) -> tuple[bool, int]:
    if not config.db_path.exists():
        return False, 0
    try:
        with file_lock(config.root / 'run/collection.lock', blocking=False), Database(config.db_path) as owned:
            return True, sync_usage(config, owned, sources=sources, replay=replay, reset=reset)
    except AlreadyRunning:
        return False, 0


def _codex_roots(config) -> list[Path]:
    primary = config.source_path('codex', 'sessions_root')
    roots = [primary]
    if primary.name == 'sessions':
        archived = primary.parent / 'archived_sessions'
        if not archived.is_symlink() and archived.is_dir():
            roots.append(archived)
    return roots


def _codex_state_db(config) -> Path | None:
    primary = config.source_path('codex', 'sessions_root')
    if primary.name != 'sessions' or primary.parent.is_symlink() or not primary.parent.is_dir():
        return None
    candidates = []
    for entry in primary.parent.iterdir():
        if entry.is_symlink() or not entry.is_file() or entry.suffix != '.sqlite':
            continue
        match = CODEX_STATE_RE.fullmatch(entry.stem)
        if match:
            candidates.append((int(match.group(1)), entry))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]


def _read_codex_state_rows(state_path: Path) -> list[dict]:
    try:
        with history_snapshot(state_path) as conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='threads'"
            ).fetchone()
            if not has_table:
                return []
            columns = {row['name'] for row in conn.execute('PRAGMA table_info(threads)')}
            if not {'id', 'tokens_used'}.issubset(columns):
                return []
            selected = [
                col if col in columns else f'NULL AS {col}'
                for col in ('id', 'rollout_path', 'created_at', 'updated_at', 'tokens_used', 'model', 'cwd')
            ]
            rows = conn.execute(f"SELECT {', '.join(selected)} FROM threads").fetchall()
            return [dict(row) for row in rows]
    except (OSError, sqlite3.Error):
        return []


def _sync_codex_zst_file(
    db, path: Path, parse_record, project_of, zstd_bin: str, *,
    replay=False, reset=False,
) -> int:
    stat = path.stat()
    cursor_key = f'codex:{path.resolve()}'
    old = None if (replay or reset) else db.get_cursor('token_usage', cursor_key)
    if (old and old.get('device') == stat.st_dev and old.get('inode') == stat.st_ino
            and old.get('size') == stat.st_size and old.get('mtime') == stat.st_mtime_ns):
        return 0
    state = {}
    records = []
    proc = subprocess.Popen([zstd_bin, '-dc', str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        if proc.stdout is not None:
            for line_number, raw in enumerate(proc.stdout, 1):
                if not any(marker in raw for marker in CODEX_LINE_MARKERS):
                    continue
                try:
                    record = json.loads(raw)
                    if not isinstance(record, dict):
                        continue
                    item = parse_record(record, state, path, line_number, project_of)
                except (ValueError, TypeError, KeyError, OverflowError):
                    continue
                if item is not None:
                    records.append(item)
        proc.wait(timeout=30)
    except (OSError, subprocess.SubprocessError):
        proc.kill()
        proc.wait()
        return 0
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
    if proc.returncode != 0:
        return 0
    written = 0
    with db.transaction():
        if records:
            written += db.upsert_token_usage(records)
        if not replay:
            db.set_cursor('token_usage', cursor_key, {
                'device': stat.st_dev, 'inode': stat.st_ino,
                'size': stat.st_size, 'mtime': stat.st_mtime_ns,
            })
    return written


def _unix_to_utc_ts(value) -> str | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        return None
    seconds = value / 1000.0 if value > 10**12 else float(value)
    try:
        return utc_timestamp(datetime.fromtimestamp(seconds, tz=timezone.utc))
    except (OverflowError, OSError, ValueError):
        return None


def _sync_codex_state_db(
    db, state_path: Path, rollout_ids: set[str], rollout_stems: set[str],
    load_state_rows, project_of, *, replay=False, reset=False,
) -> int:
    try:
        stat = state_path.stat()
    except OSError:
        return 0
    wal_path = state_path.with_name(state_path.name + '-wal')
    try:
        wal_stat = wal_path.stat() if wal_path.exists() else None
    except OSError:
        wal_stat = None
    signature = {
        'device': stat.st_dev, 'inode': stat.st_ino,
        'size': stat.st_size, 'mtime': stat.st_mtime_ns,
        'wal_size': wal_stat.st_size if wal_stat else 0,
        'wal_mtime': wal_stat.st_mtime_ns if wal_stat else 0,
        'rollout_count': len(rollout_stems),
    }
    cursor_key = f'codex:state:{state_path.resolve()}'
    old = None if (replay or reset) else db.get_cursor('token_usage', cursor_key)
    if old == signature:
        return 0
    rows = load_state_rows()
    if not rows:
        return 0
    detailed_sessions = {
        row[0] for row in db.connection.execute(
            "SELECT DISTINCT session_id FROM token_usage "
            "WHERE source='codex' AND session_id IS NOT NULL AND usage_id NOT LIKE 'state:%'"
        )
    }
    batch = []
    for row in rows:
        tid = row.get('id')
        tokens_used = _int(row.get('tokens_used'))
        if not isinstance(tid, str) or not tid.strip() or tokens_used <= 0:
            continue
        tid = tid.strip()
        if tid in rollout_ids or redact(tid) in detailed_sessions:
            continue
        rollout_raw = row.get('rollout_path')
        if isinstance(rollout_raw, str) and rollout_raw.strip():
            clean_rollout = rollout_raw.strip()
            rollout_ref = Path(clean_rollout)
            if _rollout_stem(rollout_ref) in rollout_stems:
                continue
            if rollout_ref.is_absolute() and (rollout_ref.exists() or Path(clean_rollout + '.zst').exists()):
                continue
        ts = _unix_to_utc_ts(row.get('updated_at')) or _unix_to_utc_ts(row.get('created_at'))
        if ts is None:
            continue
        model = _first_model(row.get('model'), default='codex')
        cwd = row.get('cwd') if isinstance(row.get('cwd'), str) and row['cwd'].strip() else None
        try:
            batch.append(TokenUsage(
                'codex', f'state:{tid}', ts, model,
                session_id=tid, project=project_of(cwd),
                total_tokens=tokens_used,
            ))
        except ValueError:
            continue
    written = 0
    with db.transaction():
        if batch:
            written += db.upsert_token_usage(batch)
        if not replay:
            db.set_cursor('token_usage', cursor_key, signature)
    return written


def _sync_codex(config, db, project_of, *, replay=False, reset=False) -> int:
    paths = []
    for root in _codex_roots(config):
        if root.is_symlink() or not root.is_dir():
            continue
        for directory, _, files in os.walk(root):
            for filename in files:
                if filename.endswith('.jsonl') or filename.endswith('.jsonl.zst'):
                    paths.append(Path(directory) / filename)
    paths.sort()

    rollout_ids = set()
    rollout_stems = set()
    for path in paths:
        if path.is_symlink():
            continue
        rollout_stems.add(_rollout_stem(path))
        thread_id = _codex_thread_id(path)
        if thread_id:
            rollout_ids.add(thread_id)

    state_path = _codex_state_db(config)
    state_cache = {'loaded': False, 'rows': [], 'models': {}}

    def load_state_rows() -> list[dict]:
        if not state_cache['loaded']:
            state_cache['loaded'] = True
            if state_path is not None:
                rows = _read_codex_state_rows(state_path)
                state_cache['rows'] = rows
                models = {}
                for row in rows:
                    tid = row.get('id')
                    model = row.get('model')
                    if isinstance(tid, str) and tid.strip() and isinstance(model, str) and model.strip():
                        models[tid.strip()] = model.strip()
                state_cache['models'] = models
        return state_cache['rows']

    def parse_codex_for(path: Path):
        thread_id = _codex_thread_id(path)
        if not thread_id or state_path is None:
            return _parse_codex_record

        def resolve_model():
            load_state_rows()
            return state_cache['models'].get(thread_id)

        return lambda record, state, file_path, line, proj: _parse_codex_record(
            record, state, file_path, line, proj, fallback_model=resolve_model,
        )

    zstd_bin = _find_zstd() if any(path.name.endswith('.jsonl.zst') for path in paths) else None
    written = 0
    for path in paths:
        if path.is_symlink():
            continue
        try:
            parse_fn = parse_codex_for(path)
            if path.name.endswith('.jsonl.zst'):
                if zstd_bin is None:
                    continue
                written += _sync_codex_zst_file(
                    db, path, parse_fn, project_of, zstd_bin,
                    replay=replay, reset=reset,
                )
            else:
                written += _sync_jsonl_file(
                    db, path, 'codex', parse_fn, project_of,
                    replay=replay, reset=reset,
                )
        except (OSError, sqlite3.Error):
            continue

    if state_path is not None:
        try:
            written += _sync_codex_state_db(
                db, state_path, rollout_ids, rollout_stems,
                load_state_rows, project_of, replay=replay, reset=reset,
            )
        except (OSError, sqlite3.Error):
            pass
    return written


def _sync_manual_usage(
    config, db, wanted: set[str], *, full_sync: bool = False, replay: bool = False, reset: bool = False,
) -> int:
    path = config.root / 'manual_usage.jsonl'
    cursor_key = f'manual:{path.resolve()}'
    old = None if (replay or reset) else db.get_cursor('token_usage', cursor_key)
    if path.is_symlink() or not path.is_file():
        if (old and not old.get('absent')) or reset:
            placeholders = ','.join('?' for _ in wanted)
            with db.transaction():
                if wanted:
                    db.connection.execute(
                        f"DELETE FROM token_usage WHERE usage_id LIKE 'manual:%' AND source IN ({placeholders})",
                        tuple(sorted(wanted)),
                    )
                if not replay and full_sync:
                    db.set_cursor('token_usage', cursor_key, {'absent': True})
        return 0
    try:
        stat = path.stat()
    except OSError:
        return 0
    signature = {
        'device': stat.st_dev, 'inode': stat.st_ino,
        'size': stat.st_size, 'mtime': stat.st_mtime_ns,
    }
    if full_sync and old == signature:
        return 0
    try:
        raw_lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return 0
    zone = ZoneInfo(config.timezone) if isinstance(config.timezone, str) else config.timezone
    parsed = []
    for line_number, raw in enumerate(raw_lines, 1):
        line = raw.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        source = record.get('source', 'codex')
        if not isinstance(source, str) or source not in USAGE_SOURCES or source not in wanted:
            continue
        ts_raw = record.get('ts')
        day_raw = record.get('date')
        local_day = None
        if isinstance(ts_raw, str) and ts_raw.strip():
            try:
                ts = utc_timestamp(ts_raw.strip())
                local_day = datetime.fromisoformat(ts).astimezone(zone).date()
            except ValueError:
                continue
        elif isinstance(day_raw, str) and DAY_RE.fullmatch(day_raw.strip()):
            try:
                local_day = date.fromisoformat(day_raw.strip())
            except ValueError:
                continue
            ts = utc_timestamp(datetime(local_day.year, local_day.month, local_day.day, 12, 0, tzinfo=zone))
        else:
            continue
        input_tokens = _int(record.get('input_tokens'))
        output_tokens = _int(record.get('output_tokens'))
        cache_read = _int(record.get('cache_read_tokens'))
        cache_write = _int(record.get('cache_write_tokens'))
        reasoning = _int(record.get('reasoning_tokens'))
        total = _int(record.get('total_tokens')) or (input_tokens + output_tokens)
        if total <= 0:
            continue
        model = _first_model(record.get('model'), default=source)
        custom_uid = record.get('usage_id')
        if isinstance(custom_uid, str) and custom_uid.strip():
            clean_uid = custom_uid.strip()
            uid = clean_uid if clean_uid.startswith('manual:') else f'manual:{clean_uid}'
        else:
            uid = f'manual:{source}:{local_day.isoformat()}:{model}:{line_number}'
        skip_if_present = bool(record.get('skip_if_present', True))
        try:
            item = TokenUsage(
                source, uid, ts, model,
                input_tokens=input_tokens, output_tokens=output_tokens,
                cache_read_tokens=cache_read, cache_write_tokens=cache_write,
                reasoning_tokens=reasoning, total_tokens=total,
            )
        except ValueError:
            continue
        parsed.append((source, local_day, skip_if_present, item))

    existing_days = set()
    guarded_days = [item[1] for item in parsed if item[2]]
    if guarded_days:
        min_utc, _ = day_range(min(guarded_days), zone)
        _, max_utc = day_range(max(guarded_days), zone)
        for row in db.connection.execute(
            "SELECT source, ts FROM token_usage WHERE usage_id NOT LIKE 'manual:%' AND ts >= ? AND ts < ?",
            (utc_timestamp(min_utc), utc_timestamp(max_utc)),
        ):
            existing_days.add((row['source'], datetime.fromisoformat(row['ts']).astimezone(zone).date()))

    batch = [
        item for source, local_day, skip_if_present, item in parsed
        if not (skip_if_present and (source, local_day) in existing_days)
    ]
    written = 0
    placeholders = ','.join('?' for _ in wanted)
    with db.transaction():
        if wanted:
            db.connection.execute(
                f"DELETE FROM token_usage WHERE usage_id LIKE 'manual:%' AND source IN ({placeholders})",
                tuple(sorted(wanted)),
            )
        if batch:
            written += db.upsert_token_usage(batch)
        if not replay and full_sync:
            db.set_cursor('token_usage', cursor_key, signature)
    return written


def sync_usage(config, db: Database | None = None, *, sources=None, replay=False, reset=False) -> int:
    if db is None:
        return try_sync_usage(config, sources=sources, replay=replay, reset=reset)[1]
    wanted = set(USAGE_SOURCES if sources is None else sources)
    repos = queries.get_repos(db.connection, enabled=True)
    resolved_projects = {}

    def project_of(cwd):
        if not cwd:
            return None
        if cwd not in resolved_projects:
            resolved_projects[cwd] = resolve_project(cwd, repos)
        return resolved_projects[cwd]

    written = 0
    if 'claude_code' in wanted and config.values['sources'].get('claude_code', False):
        claude_root = config.source_path('claude_code', 'root')
        if not claude_root.is_symlink() and claude_root.is_dir():
            claude_paths = []
            for directory, _, files in os.walk(claude_root):
                claude_paths.extend(Path(directory) / file for file in files if file.endswith('.jsonl'))
            for path in sorted(claude_paths):
                if path.is_symlink():
                    continue
                try:
                    written += _sync_jsonl_file(db, path, 'claude_code', _parse_claude_record, project_of,
                                                replay=replay, reset=reset)
                except (OSError, sqlite3.Error):
                    continue
    if 'codex' in wanted and config.values['sources'].get('codex', False):
        written += _sync_codex(config, db, project_of, replay=replay, reset=reset)
    if 'dsh' in wanted and config.values['sources'].get('dsh', False):
        written += _sync_dsh(config, db, project_of, replay=replay, reset=reset)
    if 'antigravity' in wanted and config.values['sources'].get('antigravity', False):
        written += _sync_antigravity(config, db, project_of, replay=replay, reset=reset)
    if 'magpie' in wanted and config.values['sources'].get('magpie', False):
        written += _sync_magpie(config, db, project_of, replay=replay, reset=reset)
    if 'noesis' in wanted:
        written += _sync_noesis(config, db, replay=replay, reset=reset)
    written += _sync_manual_usage(config, db, wanted, full_sync=(sources is None), replay=replay, reset=reset)
    return written


def _heatmap_levels(day_totals: dict[str, int], start_day: date, end_day: date) -> tuple[float, float, float]:
    nonzero = sorted(
        total for offset in range((end_day - start_day).days + 1)
        if (total := day_totals.get((start_day + timedelta(days=offset)).isoformat(), 0)) > 0
    )
    if not nonzero:
        return (0.0, 0.0, 0.0)
    if len(nonzero) >= 4:
        def pick(quantile):
            idx = min(len(nonzero) - 1, max(0, int(round((len(nonzero) - 1) * quantile))))
            return float(nonzero[idx])
        q1, q2, q3 = pick(0.25), pick(0.50), pick(0.75)
        if q1 < q3:
            return (q1, max(q1, q2), max(q2, q3))
    peak = float(nonzero[-1])
    return (peak * 0.25, peak * 0.50, peak * 0.75)


def _level_for(total: int, thresholds: tuple[float, float, float]) -> int:
    if total <= 0:
        return 0
    q1, q2, q3 = thresholds
    if total <= q1:
        return 1
    if total <= q2:
        return 2
    if total <= q3:
        return 3
    return 4


def _months_between(start_day: date, end_day: date) -> list[str]:
    months = []
    year, month = start_day.year, start_day.month
    while (year, month) <= (end_day.year, end_day.month):
        months.append(f'{year:04d}-{month:02d}')
        month += 1
        if month > 12:
            year += 1
            month = 1
    return months


def _new_totals(**extra) -> dict:
    base = {key: 0 for key in TOKEN_KEYS}
    base['calls'] = 0
    base.update(extra)
    return base


def _add_usage(target: dict, row) -> None:
    for key in TOKEN_KEYS:
        target[key] += row[key]
    target['calls'] += 1


def read_usage(config, *, period: str = '30d', day: str | None = None,
               source: str | None = None, sync: bool = False) -> dict:
    parse_usage_filter(period, day, source)
    if sync:
        sync_usage(config)
    connection = (sqlite3.connect(config.db_path.as_uri() + '?mode=ro', uri=True)
                  if config.db_path.exists() else sqlite3.connect(':memory:'))
    connection.row_factory = sqlite3.Row
    try:
        return usage_report(connection, tz=config.timezone, period=period, day=day, source=source)
    finally:
        connection.close()


def usage_report(conn, *, tz: ZoneInfo | str, now: datetime | None = None,
                 period: str = '30d', day: str | None = None, source: str | None = None) -> dict:
    zone = ZoneInfo(tz) if isinstance(tz, str) else tz
    period, selected_date, source = parse_usage_filter(period, day, source)

    current = (now or datetime.now(zone)).astimezone(zone)
    today_date = current.date()
    today_iso = today_date.isoformat()

    year_start = today_date - timedelta(days=364)
    grid_start = year_start - timedelta(days=(year_start.weekday() + 1) % 7)
    annual_start = date(today_date.year, 1, 1)

    has_table = bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='token_usage'"
    ).fetchone())
    all_row = None
    all_start_date = None
    if has_table:
        _, today_end_utc = day_range(today_date, zone)
        all_where = 'ts < ?' + (' AND source = ?' if source is not None else '')
        all_params = [utc_timestamp(today_end_utc)] + ([source] if source is not None else [])
        all_row = conn.execute(
            f'''SELECT MIN(ts) AS min_ts, MAX(ts) AS max_ts, COUNT(*) AS calls,
                       COALESCE(SUM(total_tokens), 0) AS total_tokens,
                       COALESCE(SUM(input_tokens), 0) AS input_tokens,
                       COALESCE(SUM(output_tokens), 0) AS output_tokens
                FROM token_usage WHERE {all_where}''',
            all_params,
        ).fetchone()
        if all_row and all_row['min_ts']:
            all_start_date = datetime.fromisoformat(all_row['min_ts']).astimezone(zone).date()

    if selected_date is not None:
        window_start = window_end = selected_date
        granularity = 'hour'
    elif period == 'today':
        window_start = window_end = today_date
        granularity = 'hour'
    elif period == '7d':
        window_start, window_end = today_date - timedelta(days=6), today_date
        granularity = 'day'
    elif period == '30d':
        window_start, window_end = today_date - timedelta(days=29), today_date
        granularity = 'day'
    elif period == 'year':
        window_start, window_end = annual_start, today_date
        granularity = 'month'
    elif period == 'all':
        window_start = min(all_start_date, today_date) if all_start_date is not None else year_start
        window_end = today_date
        granularity = 'month'
    else:
        window_start, window_end = year_start, today_date
        granularity = 'month'

    window_days = (window_end - window_start).days + 1
    query_start = min(grid_start, window_start, annual_start)
    query_end = max(today_date, window_end)
    start_utc, _ = day_range(query_start, zone)
    _, end_utc = day_range(query_end, zone)

    params = [utc_timestamp(start_utc), utc_timestamp(end_utc)]
    where = 'ts >= ? AND ts < ?'
    if source is not None:
        where += ' AND source = ?'
        params.append(source)

    day_stats = defaultdict(lambda: _new_totals(models=defaultdict(int), sources=set()))
    model_stats = defaultdict(lambda: _new_totals(sources=set()))
    source_stats = defaultdict(_new_totals)
    window_totals = _new_totals()
    annual_totals = _new_totals()
    bucket_raw = defaultdict(lambda: {
        'total_tokens': 0, 'input_tokens': 0, 'output_tokens': 0,
        'cache_read_tokens': 0, 'calls': 0, 'models': defaultdict(int),
    })
    today_tokens_all = 0

    rows = conn.execute(
        f'''SELECT source, ts, model, input_tokens, output_tokens,
                   cache_read_tokens, cache_write_tokens, reasoning_tokens, total_tokens
            FROM token_usage WHERE {where}''',
        params,
    ) if has_table else ()

    for row in rows:
        local_dt = datetime.fromisoformat(row['ts']).astimezone(zone)
        local_day = local_dt.date()
        day_iso = local_day.isoformat()
        row_total = row['total_tokens']
        model_name = row['model']
        source_name = row['source']

        if local_day == today_date:
            today_tokens_all += row_total

        day_entry = day_stats[day_iso]
        _add_usage(day_entry, row)
        day_entry['models'][model_name] += row_total
        day_entry['sources'].add(source_name)

        if annual_start <= local_day <= today_date:
            _add_usage(annual_totals, row)

        if window_start <= local_day <= window_end:
            _add_usage(window_totals, row)
            model_entry = model_stats[model_name]
            _add_usage(model_entry, row)
            model_entry['sources'].add(source_name)
            _add_usage(source_stats[source_name], row)

            bucket_key = (f'{local_dt.hour:02d}' if granularity == 'hour'
                          else (day_iso if granularity == 'day' else day_iso[:7]))
            bucket_entry = bucket_raw[bucket_key]
            bucket_entry['total_tokens'] += row_total
            bucket_entry['input_tokens'] += row['input_tokens']
            bucket_entry['output_tokens'] += row['output_tokens']
            bucket_entry['cache_read_tokens'] += row['cache_read_tokens']
            bucket_entry['calls'] += 1
            bucket_entry['models'][model_name] += row_total

    if has_table and source is not None:
        t_start, t_end = day_range(today_date, zone)
        today_tokens_all = conn.execute(
            'SELECT COALESCE(SUM(total_tokens), 0) FROM token_usage WHERE ts >= ? AND ts < ?',
            (utc_timestamp(t_start), utc_timestamp(t_end)),
        ).fetchone()[0]

    total_window_tokens = window_totals['total_tokens']
    total_input = window_totals['input_tokens']
    total_output = window_totals['output_tokens']
    total_cache_read = window_totals['cache_read_tokens']
    total_cache_write = window_totals['cache_write_tokens']
    total_reasoning = window_totals['reasoning_tokens']
    total_calls = window_totals['calls']

    models_out = []
    for name, item in sorted(model_stats.items(), key=lambda kv: (-kv[1]['total_tokens'], kv[0])):
        uncached = max(0, item['input_tokens'] - item['cache_read_tokens'] - item['cache_write_tokens'])
        models_out.append({
            'model': name,
            'sources': sorted(item['sources']),
            'calls': item['calls'],
            'input_tokens': item['input_tokens'],
            'uncached_input_tokens': uncached,
            'cache_read_tokens': item['cache_read_tokens'],
            'cache_write_tokens': item['cache_write_tokens'],
            'output_tokens': item['output_tokens'],
            'reasoning_tokens': item['reasoning_tokens'],
            'total_tokens': item['total_tokens'],
            'share': round(item['total_tokens'] / total_window_tokens, 4) if total_window_tokens else 0.0,
            'cache_hit_rate': round(item['cache_read_tokens'] / item['input_tokens'], 4) if item['input_tokens'] else 0.0,
        })

    sources_out = []
    for src_name, item in sorted(source_stats.items(), key=lambda kv: (-kv[1]['total_tokens'], kv[0])):
        sources_out.append({
            'source': src_name,
            'calls': item['calls'],
            'input_tokens': item['input_tokens'],
            'output_tokens': item['output_tokens'],
            'cache_read_tokens': item['cache_read_tokens'],
            'cache_write_tokens': item['cache_write_tokens'],
            'reasoning_tokens': item['reasoning_tokens'],
            'total_tokens': item['total_tokens'],
            'share': round(item['total_tokens'] / total_window_tokens, 4) if total_window_tokens else 0.0,
        })

    top_models = [item['model'] for item in models_out[:TOP_SERIES_MODELS]]
    has_other = len(models_out) > TOP_SERIES_MODELS
    series_models = [*top_models, '__other__'] if has_other else top_models
    top_set = set(top_models)

    if granularity == 'hour':
        bucket_keys = [(f'{hour:02d}', f'{hour:02d}:00') for hour in range(24)]
    elif granularity == 'day':
        bucket_keys = [
            ((window_start + timedelta(days=offset)).isoformat(),
             (window_start + timedelta(days=offset)).strftime('%m/%d'))
            for offset in range(window_days)
        ]
    else:
        bucket_keys = [(month, month) for month in _months_between(window_start, window_end)]

    buckets_out = []
    peak = {'key': '', 'label': '', 'total_tokens': 0}
    for key, label in bucket_keys:
        raw = bucket_raw.get(key)
        by_model = {}
        if raw:
            other_sum = 0
            for model_name, val in raw['models'].items():
                if model_name in top_set:
                    by_model[model_name] = val
                else:
                    other_sum += val
            if other_sum:
                by_model['__other__'] = other_sum
            tot = raw['total_tokens']
            if tot > peak['total_tokens']:
                peak = {'key': key, 'label': label, 'total_tokens': tot}
            buckets_out.append({
                'key': key, 'label': label,
                'total_tokens': tot, 'input_tokens': raw['input_tokens'],
                'output_tokens': raw['output_tokens'], 'cache_read_tokens': raw['cache_read_tokens'],
                'calls': raw['calls'], 'by_model': by_model,
            })
        else:
            buckets_out.append({
                'key': key, 'label': label,
                'total_tokens': 0, 'input_tokens': 0, 'output_tokens': 0,
                'cache_read_tokens': 0, 'calls': 0, 'by_model': {},
            })

    daily_out = []
    for offset in range(window_days - 1, -1, -1):
        day_iso = (window_start + timedelta(days=offset)).isoformat()
        day_entry = day_stats.get(day_iso)
        if not day_entry or day_entry['total_tokens'] <= 0:
            continue
        ranked_models = sorted(day_entry['models'].items(), key=lambda kv: (-kv[1], kv[0]))
        daily_out.append({
            'date': day_iso,
            'calls': day_entry['calls'],
            'input_tokens': day_entry['input_tokens'],
            'output_tokens': day_entry['output_tokens'],
            'cache_read_tokens': day_entry['cache_read_tokens'],
            'reasoning_tokens': day_entry['reasoning_tokens'],
            'total_tokens': day_entry['total_tokens'],
            'sources': sorted(day_entry['sources']),
            'top_models': [{'model': model_name, 'total_tokens': tokens}
                           for model_name, tokens in ranked_models[:3]],
            'model_count': len(ranked_models),
        })
    active_days = len(daily_out)
    if granularity == 'month' and daily_out:
        best_day = max(daily_out, key=lambda item: item['total_tokens'])
        peak = {'key': best_day['date'], 'label': best_day['date'][5:].replace('-', '/'),
                'total_tokens': best_day['total_tokens']}

    day_totals = {day_key: stats['total_tokens'] for day_key, stats in day_stats.items()}
    thresholds = _heatmap_levels(day_totals, year_start, today_date)
    heatmap_days = []
    grid_total_days = (today_date - grid_start).days + 1
    for offset in range(grid_total_days):
        cur_day = grid_start + timedelta(days=offset)
        day_iso = cur_day.isoformat()
        day_entry = day_stats.get(day_iso)
        tot = day_entry['total_tokens'] if day_entry else 0
        in_year = cur_day >= year_start
        ranked = sorted(day_entry['models'].items(), key=lambda kv: (-kv[1], kv[0]))[:3] if day_entry else []
        heatmap_days.append({
            'date': day_iso,
            'in_year': in_year,
            'total_tokens': tot,
            'input_tokens': day_entry['input_tokens'] if day_entry else 0,
            'output_tokens': day_entry['output_tokens'] if day_entry else 0,
            'cache_read_tokens': day_entry['cache_read_tokens'] if day_entry else 0,
            'calls': day_entry['calls'] if day_entry else 0,
            'level': _level_for(tot, thresholds) if in_year else (1 if tot > 0 else 0),
            'top_models': [{'model': model_name, 'total_tokens': tokens} for model_name, tokens in ranked],
        })

    active_days_year = 0
    total_tokens_year = 0
    longest_streak = 0
    running_streak = 0
    for offset in range(365):
        d_iso = (year_start + timedelta(days=offset)).isoformat()
        tot = day_totals.get(d_iso, 0)
        if tot > 0:
            active_days_year += 1
            total_tokens_year += tot
            running_streak += 1
            if running_streak > longest_streak:
                longest_streak = running_streak
        else:
            running_streak = 0

    current_streak = 0
    cursor_day = today_date if day_totals.get(today_iso, 0) > 0 else (today_date - timedelta(days=1))
    while cursor_day >= year_start and day_totals.get(cursor_day.isoformat(), 0) > 0:
        current_streak += 1
        cursor_day -= timedelta(days=1)

    uncached_total = max(0, total_input - total_cache_read - total_cache_write)
    top_model_entry = (
        {'model': models_out[0]['model'], 'total_tokens': models_out[0]['total_tokens'], 'share': models_out[0]['share']}
        if models_out else None
    )
    annual_days_elapsed = (today_date - annual_start).days + 1
    annual_active_days = sum(
        1 for offset in range(annual_days_elapsed)
        if day_totals.get((annual_start + timedelta(days=offset)).isoformat(), 0) > 0
    )
    all_days_span = ((today_date - all_start_date).days + 1) if all_start_date is not None and all_start_date <= today_date else 0
    all_total_tokens = all_row['total_tokens'] if all_row else 0

    return {
        'period': period,
        'selected_day': selected_date.isoformat() if selected_date else None,
        'window_start': window_start.isoformat(),
        'window_end': window_end.isoformat(),
        'today': today_iso,
        'timezone': str(zone),
        'source_filter': source or 'all',
        'summary': {
            'total_tokens': total_window_tokens,
            'input_tokens': total_input,
            'uncached_input_tokens': uncached_total,
            'cache_read_tokens': total_cache_read,
            'cache_write_tokens': total_cache_write,
            'output_tokens': total_output,
            'reasoning_tokens': total_reasoning,
            'calls': total_calls,
            'active_days': active_days,
            'window_days': window_days,
            'daily_average': round(total_window_tokens / window_days) if window_days else 0,
            'active_day_average': round(total_window_tokens / active_days) if active_days else 0,
            'cache_hit_rate': round(total_cache_read / total_input, 4) if total_input else 0.0,
            'peak': peak if peak['total_tokens'] > 0 else None,
            'top_model': top_model_entry,
            'today_tokens': today_tokens_all,
        },
        'annual': {
            'year': today_date.year,
            'start': annual_start.isoformat(),
            'end': today_iso,
            'total_tokens': annual_totals['total_tokens'],
            'input_tokens': annual_totals['input_tokens'],
            'output_tokens': annual_totals['output_tokens'],
            'calls': annual_totals['calls'],
            'active_days': annual_active_days,
            'days_elapsed': annual_days_elapsed,
            'daily_average': round(annual_totals['total_tokens'] / annual_days_elapsed) if annual_days_elapsed else 0,
        },
        'all_time': {
            'start': all_start_date.isoformat() if all_start_date is not None else None,
            'end': today_iso,
            'total_tokens': all_total_tokens,
            'input_tokens': all_row['input_tokens'] if all_row else 0,
            'output_tokens': all_row['output_tokens'] if all_row else 0,
            'calls': all_row['calls'] if all_row else 0,
            'days_span': all_days_span,
            'daily_average': round(all_total_tokens / all_days_span) if all_days_span else 0,
        },
        'heatmap': {
            'start': grid_start.isoformat(),
            'year_start': year_start.isoformat(),
            'end': today_iso,
            'total_tokens': total_tokens_year,
            'active_days': active_days_year,
            'current_streak': current_streak,
            'longest_streak': longest_streak,
            'days': heatmap_days,
        },
        'series': {
            'granularity': granularity,
            'models': series_models,
            'buckets': buckets_out,
        },
        'models': models_out,
        'sources': sources_out,
        'daily': daily_out[:90],
    }
