"""AI model and token usage extraction, incremental sync and period analytics."""

from collections import defaultdict
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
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
from .timeutils import day_range

PERIODS = ('today', '7d', '30d', '365d')
DAY_RE = re.compile(r'\d{4}-\d{2}-\d{2}')
TOP_SERIES_MODELS = 6
TOKEN_KEYS = (
    'input_tokens', 'output_tokens', 'cache_read_tokens',
    'cache_write_tokens', 'reasoning_tokens', 'total_tokens',
)


def _int(value) -> int:
    return value if type(value) is int and value >= 0 else 0


def _first_model(*candidates, default: str) -> str:
    for item in candidates:
        if isinstance(item, str) and item.strip():
            return item.strip()
    return default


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
    identity = (msg_id if isinstance(msg_id, str) and msg_id
                else (uuid if isinstance(uuid, str) and uuid else f'{path.stem}:line:{line}'))
    sid = state.get('session') or path.stem
    return TokenUsage(
        'claude_code', f'{sid}:{identity}', timestamp, model,
        session_id=sid, project=project_of(state.get('cwd')),
        input_tokens=input_total, output_tokens=output,
        cache_read_tokens=cache_read, cache_write_tokens=cache_write,
        reasoning_tokens=reasoning, total_tokens=total,
    )


def _parse_codex_record(record, state, path, line, project_of):
    kind, payload = record.get('type'), record.get('payload')
    if not isinstance(payload, dict):
        return None
    if kind in {'session_meta', 'turn_context'}:
        if kind == 'session_meta':
            session = payload.get('session_id') or payload.get('id') or path.stem
            if isinstance(session, str) and session:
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
    if kind == 'token_usage_record':
        state['saw_usage_record'] = True
        usage = payload.get('usage')
        rid = payload.get('response_id')
        suffix = rid if isinstance(rid, str) and rid else f'tur:{path.stem}:{line}'
    elif kind == 'event_msg' and payload.get('type') == 'token_count' and not state.get('saw_usage_record'):
        info = payload.get('info')
        if isinstance(info, dict):
            total_obj = info.get('total_token_usage')
            last_obj = info.get('last_token_usage')
            cum_total = _int(total_obj.get('total_tokens')) if isinstance(total_obj, dict) else 0
            if isinstance(last_obj, dict) and cum_total > _int(state.get('last_cum_total')):
                state['last_cum_total'] = cum_total
                usage = last_obj
                suffix = f'tc:{cum_total}'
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
    sid = payload.get('session_id') or payload.get('thread_id') or state.get('session') or path.stem
    if not isinstance(sid, str) or not sid:
        sid = path.stem
    model = _first_model(payload.get('model'), state.get('model'), default='codex')
    return TokenUsage(
        'codex', f'{sid}:{suffix}', timestamp, model,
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


def _parse_dsh_session_usage(path: Path, project_of) -> list[TokenUsage]:
    lines = dsh._zstd(path)
    identity = path.parent.name.removeprefix('session-')
    session = identity
    cwd = None
    state_model = None
    records = []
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
            msg_id = msg.get('id')
            suffix = f"msg:{msg_id}" if isinstance(msg_id, str) and msg_id else f"seq:{record.get('seq', number)}"
        else:
            src = data.get('source') if isinstance(data.get('source'), dict) else {}
            model = _first_model(data.get('model'), src.get('model'), state_model, default='deepseek')
            comp_id = data.get('compactionId')
            suffix = f"compact:{comp_id}" if isinstance(comp_id, str) and comp_id else f"seq:{record.get('seq', number)}"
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
            'dsh', f'{session}:{suffix}', stamp, model,
            session_id=session, project=project_of(cwd),
            input_tokens=input_total, output_tokens=output_total,
            cache_read_tokens=cache_read, cache_write_tokens=cache_write,
            reasoning_tokens=reasoning, total_tokens=total,
        ))
    return records


def _sync_dsh(config, db, project_of, *, replay=False, reset=False):
    root = config.source_path('dsh', 'root')
    if not root.is_dir():
        return 0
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
        if old and old.get('mtime') == stat.st_mtime_ns and old.get('size') == stat.st_size:
            continue
        try:
            items = _parse_dsh_session_usage(path, project_of)
            with db.transaction():
                if items:
                    written += db.upsert_token_usage(items)
                if not replay:
                    db.set_cursor('token_usage', cursor_key, {'mtime': stat.st_mtime_ns, 'size': stat.st_size})
        except (OSError, subprocess.SubprocessError, sqlite3.Error):
            continue
    return written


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
    for name, key, parse_fn in (
        ('claude_code', 'root', _parse_claude_record),
        ('codex', 'sessions_root', _parse_codex_record),
    ):
        if name not in wanted or not config.values['sources'].get(name, False):
            continue
        root = config.source_path(name, key)
        if not root.is_dir():
            continue
        paths = []
        for directory, _, files in os.walk(root):
            paths.extend(Path(directory) / file for file in files if file.endswith('.jsonl'))
        for path in sorted(paths):
            if path.is_symlink():
                continue
            try:
                written += _sync_jsonl_file(db, path, name, parse_fn, project_of,
                                            replay=replay, reset=reset)
            except (OSError, sqlite3.Error):
                continue
    if 'dsh' in wanted and config.values['sources'].get('dsh', False):
        written += _sync_dsh(config, db, project_of, replay=replay, reset=reset)
    if 'noesis' in wanted:
        written += _sync_noesis(config, db, replay=replay, reset=reset)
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
    else:
        window_start, window_end = year_start, today_date
        granularity = 'month'

    window_days = (window_end - window_start).days + 1
    query_start = min(grid_start, window_start)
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
    bucket_raw = defaultdict(lambda: {
        'total_tokens': 0, 'input_tokens': 0, 'output_tokens': 0,
        'cache_read_tokens': 0, 'calls': 0, 'models': defaultdict(int),
    })
    today_tokens_all = 0

    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='token_usage'"
    ).fetchone()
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
