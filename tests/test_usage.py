from datetime import datetime, timezone
import json
import shutil
import sqlite3
import subprocess

import pytest

from noesis.cli import main
from noesis.collectors import dsh
from noesis.collectors.collect import collect
from noesis.config import ConfigError, initialize
from noesis.db import Database
from noesis.migrations import SCHEMA_VERSION, v001, v002, v003, v004
from noesis.models import Event
from noesis.runtime import file_lock
from noesis.todo_server import Board
from noesis.usage import read_usage, sync_usage, usage_report


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows))


def write_zstd_jsonl(path, rows):
    executable = shutil.which('zstd')
    if executable is None:
        pytest.skip('zstd not installed')
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows).encode('utf-8')
    subprocess.run([executable, '-q', '-f', '-o', str(path)], input=payload, check=True, timeout=30)


def request(board, method, path, body=None, token=True):
    headers = {'Host': f'127.0.0.1:{board.port}'}
    if token:
        headers['X-Noesis-Token'] = board.token
    raw = b'' if body is None else json.dumps(body).encode('utf-8')
    status, _, payload = board.dispatch(method, path, headers, raw)
    return status, json.loads(payload.decode('utf-8')) if payload.startswith(b'{') else payload


def test_v004_to_v005_migration_creates_token_usage(tmp_path):
    db_file = tmp_path / 'v4.sqlite'
    conn = sqlite3.connect(db_file)
    for mig in (v001, v002, v003, v004):
        mig.apply(conn)
    conn.execute('PRAGMA user_version=4')
    conn.execute(
        """INSERT INTO events(id,source,kind,ts,content,meta,raw_ref,importance,created_at,source_id)
           VALUES('e1','codex','user_msg','2026-12-01T00:00:00.000000Z','hi','{}','r','normal','2026-12-01T00:00:00.000000Z','s1')"""
    )
    conn.commit()
    conn.close()

    with Database(db_file) as db:
        assert db.connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
        assert db.connection.execute('SELECT count(*) FROM events').fetchone()[0] == 1
        assert db.connection.execute('SELECT count(*) FROM token_usage').fetchone()[0] == 0


def test_codex_deduplicates_token_count_and_supports_legacy_and_model_switches(tmp_path):
    config = initialize(tmp_path / 'data')
    codex_root = tmp_path / 'codex'
    config.values['codex']['sessions_root'] = str(codex_root)
    config.values['codex']['history_file'] = str(tmp_path / 'history.jsonl')
    for disabled in ('claude_code', 'dsh', 'git', 'browser_history'):
        config.values['sources'][disabled] = False

    modern = codex_root / '2026/12/07/modern.jsonl'
    write_jsonl(modern, [
        {'timestamp': '2026-12-07T02:00:00Z', 'type': 'session_meta',
         'payload': {'id': 'codex-s1', 'cwd': '/synthetic/noesis'}},
        {'timestamp': '2026-12-07T02:00:01Z', 'type': 'turn_context',
         'payload': {'turn_id': 't1', 'cwd': '/synthetic/noesis', 'model': 'agy-cli/gemini-4-carbon'}},
        {'timestamp': '2026-12-07T02:00:05Z', 'type': 'token_usage_record',
         'payload': {
             'session_id': 'codex-s1', 'turn_id': 't1', 'response_id': 'resp-1',
             'usage': {'input_tokens': 10000, 'cached_input_tokens': 8000, 'cache_write_input_tokens': 0,
                       'output_tokens': 500, 'reasoning_output_tokens': 200, 'total_tokens': 10500},
         }},
        {'timestamp': '2026-12-07T02:00:05Z', 'type': 'event_msg',
         'payload': {'type': 'token_count', 'info': {
             'total_token_usage': {'input_tokens': 10000, 'cached_input_tokens': 8000, 'output_tokens': 500, 'total_tokens': 10500},
             'last_token_usage': {'input_tokens': 10000, 'cached_input_tokens': 8000, 'output_tokens': 500, 'total_tokens': 10500},
         }}},
        {'timestamp': '2026-12-07T02:05:00Z', 'type': 'compacted',
         'payload': {'latest_token_usage_record': {'response_id': 'resp-1', 'usage': {'total_tokens': 10500}}}},
        {'timestamp': '2026-12-07T03:00:00Z', 'type': 'turn_context',
         'payload': {'turn_id': 't2', 'model': 'deepseek/deepseek-flash'}},
        {'timestamp': '2026-12-07T03:00:04Z', 'type': 'token_usage_record',
         'payload': {
             'session_id': 'codex-s1', 'turn_id': 't2', 'response_id': 'resp-2',
             'usage': {'input_tokens': 4000, 'cached_input_tokens': 3000, 'output_tokens': 250,
                       'reasoning_output_tokens': 50, 'total_tokens': 4250},
         }},
    ])

    legacy = codex_root / '2026/12/06/legacy.jsonl'
    write_jsonl(legacy, [
        {'timestamp': '2026-12-06T05:00:00Z', 'type': 'session_meta', 'payload': {'id': 'codex-legacy'}},
        {'timestamp': '2026-12-06T05:00:01Z', 'type': 'event_msg',
         'payload': {'type': 'thread_settings_applied', 'thread_settings': {'model': 'gpt-5.6-terra'}}},
        {'timestamp': '2026-12-06T05:00:10Z', 'type': 'event_msg',
         'payload': {'type': 'token_count', 'info': {
             'total_token_usage': {'input_tokens': 2000, 'cached_input_tokens': 500, 'output_tokens': 100, 'total_tokens': 2100},
             'last_token_usage': {'input_tokens': 2000, 'cached_input_tokens': 500, 'output_tokens': 100, 'total_tokens': 2100},
         }}},
        {'timestamp': '2026-12-06T05:00:11Z', 'type': 'event_msg',
         'payload': {'type': 'token_count', 'info': {
             'total_token_usage': {'input_tokens': 2000, 'cached_input_tokens': 500, 'output_tokens': 100, 'total_tokens': 2100},
             'last_token_usage': {'input_tokens': 2000, 'cached_input_tokens': 500, 'output_tokens': 100, 'total_tokens': 2100},
         }}},
    ])

    collect(config, 'codex')
    with modern.open('a') as handle:
        handle.write(json.dumps({
            'timestamp': '2026-12-07T03:10:00Z', 'type': 'token_usage_record',
            'payload': {
                'session_id': 'codex-s1', 'turn_id': 't2', 'response_id': 'resp-3',
                'usage': {'input_tokens': 1000, 'cached_input_tokens': 0, 'output_tokens': 100, 'total_tokens': 1100},
            },
        }) + '\n')
    sync_usage(config)

    with Database(config.db_path) as db:
        rows = [dict(row) for row in db.connection.execute(
            'SELECT model, input_tokens, cache_read_tokens, output_tokens, reasoning_tokens, total_tokens FROM token_usage ORDER BY ts'
        )]
    assert rows == [
        {'model': 'gpt-5.6-terra', 'input_tokens': 2000, 'cache_read_tokens': 500, 'output_tokens': 100, 'reasoning_tokens': 0, 'total_tokens': 2100},
        {'model': 'agy-cli/gemini-4-carbon', 'input_tokens': 10000, 'cache_read_tokens': 8000, 'output_tokens': 500, 'reasoning_tokens': 200, 'total_tokens': 10500},
        {'model': 'deepseek/deepseek-flash', 'input_tokens': 4000, 'cache_read_tokens': 3000, 'output_tokens': 250, 'reasoning_tokens': 50, 'total_tokens': 4250},
        {'model': 'deepseek/deepseek-flash', 'input_tokens': 1000, 'cache_read_tokens': 0, 'output_tokens': 100, 'reasoning_tokens': 0, 'total_tokens': 1100},
    ]


def test_claude_code_deduplicates_fragments_and_includes_subagents(tmp_path):
    config = initialize(tmp_path / 'data')
    cc_root = tmp_path / 'claude'
    config.values['claude_code']['root'] = str(cc_root)
    for disabled in ('codex', 'dsh', 'git', 'browser_history'):
        config.values['sources'][disabled] = False

    usage_block = {
        'input_tokens': 10,
        'cache_creation_input_tokens': 3000,
        'cache_read_input_tokens': 7000,
        'output_tokens': 400,
        'output_tokens_details': {'thinking_tokens': 150},
    }
    write_jsonl(cc_root / 'proj/main.jsonl', [
        {'type': 'assistant', 'uuid': 'u1', 'sessionId': 'cc-1', 'cwd': '/synthetic/proj',
         'timestamp': '2026-12-07T04:00:00Z',
         'message': {'role': 'assistant', 'id': 'msg_1', 'model': 'claude-opus-5-5',
                     'content': [{'type': 'text', 'text': '第一段'}], 'usage': usage_block}},
        {'type': 'assistant', 'uuid': 'u2', 'sessionId': 'cc-1', 'cwd': '/synthetic/proj',
         'timestamp': '2026-12-07T04:00:01Z',
         'message': {'role': 'assistant', 'id': 'msg_1', 'model': 'claude-opus-5-5',
                     'content': [{'type': 'tool_use', 'name': 'Read', 'input': {'path': 'a.py'}}], 'usage': usage_block}},
        {'type': 'assistant', 'uuid': 'u3', 'sessionId': 'cc-1', 'cwd': '/synthetic/proj',
         'timestamp': '2026-12-07T04:00:02Z',
         'message': {'role': 'assistant', 'id': 'msg_syn', 'model': '<synthetic>',
                     'content': [{'type': 'text', 'text': 'noop'}], 'usage': {'input_tokens': 0, 'output_tokens': 0}}},
    ])
    write_jsonl(cc_root / 'proj/subagents/agent-1.jsonl', [
        {'type': 'assistant', 'uuid': 'sub1', 'sessionId': 'cc-sub', 'isSidechain': True,
         'cwd': '/synthetic/proj', 'timestamp': '2026-12-07T04:05:00Z',
         'message': {'role': 'assistant', 'id': 'msg_sub_1', 'model': 'claude-sonnet-5-5',
                     'content': [{'type': 'text', 'text': '子代理检查完成'}],
                     'usage': {'input_tokens': 50, 'cache_creation_input_tokens': 450,
                               'cache_read_input_tokens': 500, 'output_tokens': 200}}},
    ])

    collect(config, 'claude_code')
    with Database(config.db_path) as db:
        assert db.connection.execute("SELECT count(*) FROM events WHERE session_id='cc-sub'").fetchone()[0] == 0
        assert db.connection.execute("SELECT count(*) FROM events WHERE session_id='cc-1'").fetchone()[0] == 2
        rows = {
            row['model']: dict(row)
            for row in db.connection.execute('SELECT * FROM token_usage WHERE source="claude_code"')
        }
    assert set(rows) == {'claude-opus-5-5', 'claude-sonnet-5-5'}
    assert rows['claude-opus-5-5']['input_tokens'] == 10010
    assert rows['claude-opus-5-5']['cache_read_tokens'] == 7000
    assert rows['claude-opus-5-5']['cache_write_tokens'] == 3000
    assert rows['claude-opus-5-5']['output_tokens'] == 400
    assert rows['claude-opus-5-5']['reasoning_tokens'] == 150
    assert rows['claude-opus-5-5']['total_tokens'] == 10410
    assert rows['claude-sonnet-5-5']['total_tokens'] == 1200


def test_dsh_tool_only_steps_compaction_and_noesis_internal_usage(tmp_path):
    config = initialize(tmp_path / 'data')
    dsh_root = tmp_path / 'dsh'
    config.values['dsh']['root'] = str(dsh_root)
    for disabled in ('claude_code', 'codex', 'git', 'browser_history'):
        config.values['sources'][disabled] = False

    session_file = dsh_root / '--Users-demo--' / 'session-abc' / 'session.v4.jsonl.zstd'
    t_base = int(datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc).timestamp() * 1000)
    write_zstd_jsonl(session_file, [
        {'type': 'session', 'id': 'dsh-1', 'cwd': '/synthetic/demo', 'createdAt': t_base},
        {'type': 'model/selection', 'seq': 1, 'time': t_base + 1000,
         'data': {'provider': 'deepseek-official', 'model': 'deepseek-flash'}},
        {'type': 'assistant/message', 'seq': 2, 'time': t_base + 2000,
         'data': {
             'turn': 1, 'step': 1,
             'message': {'role': 'assistant', 'id': 'step-tool', 'content': [{'type': 'reasoning', 'text': '思考'}]},
             'usage': {'inputTokens': 500, 'cacheReadTokens': 4500, 'cacheWriteTokens': 0, 'outputTokens': 100, 'totalTokens': 5100},
         }},
        {'type': 'compaction/summary', 'seq': 3, 'time': t_base + 3000,
         'data': {
             'compactionId': 'cmp-1', 'model': 'deepseek-v4.1-flash',
             'usage': {'inputTokens': 1000, 'cacheReadTokens': 2000, 'outputTokens': 300,
                       'reasoningTokens': 200, 'totalTokens': 3500},
         }},
    ])

    briefings = config.root / 'briefings'
    briefings.mkdir(parents=True, exist_ok=True)
    (briefings / '2026-12-07.json').write_text(json.dumps({
        'mode': 'model', 'delivery_day': '2026-12-07',
        'generated_at': '2026-12-07T00:35:00+08:00',
        'model': 'deepseek-flash', 'response_model': 'deepseek-flash',
        'usage': {'prompt_tokens': 6000, 'completion_tokens': 800, 'total_tokens': 6800},
    }))
    with Database(config.db_path) as db, db.transaction():
        db.insert_event(Event(
            source='capture', source_id='cap-1', kind='capture', ts='2026-12-07T07:00:00Z',
            content='ocr', raw_ref='cap:1',
            meta={'ai': {'status': 'done', 'response_model': 'deepseek-flash',
                         'generated_at': '2026-12-07T07:01:00Z',
                         'usage': {'prompt': 1200, 'completion': 150, 'total': 1350}}},
        ))

    sync_usage(config)
    assert sync_usage(config) == 0
    with Database(config.db_path) as db:
        by_source = dict(db.connection.execute(
            'SELECT source, sum(total_tokens) FROM token_usage GROUP BY source'
        ).fetchall())
        comp = db.connection.execute(
            "SELECT input_tokens, output_tokens, reasoning_tokens, total_tokens FROM token_usage WHERE usage_id='dsh-1:compact:cmp-1'"
        ).fetchone()
    assert by_source == {'dsh': 8600, 'noesis': 8150}
    assert tuple(comp) == (3000, 500, 200, 3500)


def test_usage_report_periods_heatmap_streaks_api_and_cli(tmp_path):
    config = initialize(tmp_path / 'data')
    for disabled in ('claude_code', 'codex', 'dsh', 'git', 'browser_history'):
        config.values['sources'][disabled] = False

    from noesis.models import TokenUsage
    now = datetime.fromisoformat('2026-12-07T16:00:00+08:00')
    secret_model = 'custom sk-' + 'A' * 28
    samples = [
        TokenUsage('codex', 'u1', '2026-12-06T17:30:00Z', 'agy-cli/gemini-4-carbon',
                   input_tokens=50000, cache_read_tokens=40000, output_tokens=2000, reasoning_tokens=800, total_tokens=52000),
        TokenUsage('claude_code', 'u2', '2026-12-07T06:00:00Z', 'claude-opus-5-5',
                   input_tokens=30000, cache_read_tokens=25000, output_tokens=1500, reasoning_tokens=500, total_tokens=31500),
        TokenUsage('codex', 'u3', '2026-12-06T04:00:00Z', 'agy-cli/gemini-4-carbon',
                   input_tokens=20000, cache_read_tokens=10000, output_tokens=1000, total_tokens=21000),
        TokenUsage('dsh', 'u4', '2026-12-05T04:00:00Z', 'deepseek-v4.1-flash',
                   input_tokens=15000, cache_read_tokens=12000, output_tokens=500, total_tokens=15500),
        TokenUsage('codex', 'u5', '2026-11-22T04:00:00Z', 'deepseek/deepseek-flash',
                   input_tokens=40000, cache_read_tokens=35000, output_tokens=1000, total_tokens=41000),
        TokenUsage('codex', 'u6', '2026-08-09T04:00:00Z', secret_model,
                   input_tokens=10000, cache_read_tokens=0, output_tokens=500, total_tokens=10500),
    ]
    with Database(config.db_path) as db:
        with db.transaction():
            db.upsert_token_usage(samples)
        dump = '\n'.join(db.connection.iterdump())
        assert secret_model not in dump

        rep_today = usage_report(db.connection, tz=config.timezone, now=now, period='today')
        assert rep_today['summary']['total_tokens'] == 83500
        assert rep_today['summary']['calls'] == 2
        assert rep_today['series']['granularity'] == 'hour'
        assert len(rep_today['series']['buckets']) == 24
        hour_map = {bucket['key']: bucket['total_tokens'] for bucket in rep_today['series']['buckets']}
        assert hour_map['01'] == 52000 and hour_map['14'] == 31500

        rep_7d = usage_report(db.connection, tz=config.timezone, now=now, period='7d')
        assert rep_7d['summary']['total_tokens'] == 120000
        assert rep_7d['summary']['active_days'] == 3
        assert len(rep_7d['series']['buckets']) == 7

        rep_30d = usage_report(db.connection, tz=config.timezone, now=now, period='30d')
        assert rep_30d['summary']['total_tokens'] == 161000
        assert len(rep_30d['series']['buckets']) == 30

        rep_365d = usage_report(db.connection, tz=config.timezone, now=now, period='365d')
        assert rep_365d['summary']['total_tokens'] == 171500
        assert rep_365d['series']['granularity'] == 'month'
        assert rep_365d['heatmap']['active_days'] == 5
        assert rep_365d['heatmap']['current_streak'] == 3
        assert rep_365d['heatmap']['longest_streak'] == 3
        assert rep_365d['heatmap']['total_tokens'] == 171500

        rep_day = usage_report(db.connection, tz=config.timezone, now=now, period='30d', day='2026-11-22')
        assert rep_day['selected_day'] == '2026-11-22'
        assert rep_day['summary']['total_tokens'] == 41000
        assert rep_day['series']['granularity'] == 'hour'

        rep_src = usage_report(db.connection, tz=config.timezone, now=now, period='7d', source='claude_code')
        assert rep_src['summary']['total_tokens'] == 31500
        assert rep_src['summary']['today_tokens'] == 83500
        assert [item['model'] for item in rep_src['models']] == ['claude-opus-5-5']

    board = Board(config, 8999)
    assert request(board, 'GET', '/api/usage', token=False)[0] == 403
    status, data = request(board, 'GET', '/api/usage?period=365d')
    assert status == 200 and 'heatmap' in data and 'models' in data
    status, _ = request(board, 'PUT', '/api/prefs', {'view': 'usage', 'usage_period': '7d'})
    assert status == 200
    assert request(board, 'GET', '/api/usage?period=bad')[0] == 400
    assert request(board, 'GET', '/api/usage?day=2026-99-99')[0] == 400
    assert request(board, 'POST', '/api/usage/sync?period=7d', {})[0] == 200

    code = main(['usage', '--data-dir', str(config.root), '--period', '365d', '--no-sync'])
    assert code == 0


def test_validation_precedes_sync_and_lock_contention_does_not_poison_throttle(tmp_path, monkeypatch):
    config = initialize(tmp_path / 'data')
    codex_root = tmp_path / 'codex'
    config.values['codex']['sessions_root'] = str(codex_root)
    for disabled in ('claude_code', 'dsh', 'git', 'browser_history'):
        config.values['sources'][disabled] = False

    write_jsonl(codex_root / 'rollout.jsonl', [
        {'timestamp': '2026-12-07T02:00:00Z', 'type': 'session_meta', 'payload': {'id': 's-lock'}},
        {'timestamp': '2026-12-07T02:00:02Z', 'type': 'token_usage_record',
         'payload': {'session_id': 's-lock', 'response_id': 'r1', 'model': 'gpt-5.6-terra',
                     'usage': {'input_tokens': 1000, 'output_tokens': 200, 'total_tokens': 1200}}},
    ])

    sync_calls = []
    orig_sync = sync_usage

    def tracked_sync(*args, **kwargs):
        sync_calls.append(1)
        return orig_sync(*args, **kwargs)

    monkeypatch.setattr('noesis.usage.sync_usage', tracked_sync)
    with pytest.raises(ConfigError):
        read_usage(config, period='bad', sync=True)
    assert sync_calls == []

    board = Board(config, 8998)
    assert request(board, 'GET', '/api/usage?period=bad')[0] == 400
    assert request(board, 'GET', '/api/usage?source=bad')[0] == 400
    assert board._last_usage_sync == 0.0
    assert sync_calls == []

    with file_lock(config.root / 'run/collection.lock', blocking=False):
        status, locked_data = request(board, 'GET', '/api/usage?period=365d')
        assert status == 200
        assert locked_data['heatmap']['total_tokens'] == 0
        assert board._last_usage_sync == 0.0

    status, synced_data = request(board, 'GET', '/api/usage?period=365d')
    assert status == 200
    assert synced_data['heatmap']['total_tokens'] == 1200
    assert board._last_usage_sync > 0.0


def test_dsh_sync_isolates_subprocess_timeout(tmp_path, monkeypatch):
    config = initialize(tmp_path / 'data')
    dsh_root = tmp_path / 'dsh'
    config.values['dsh']['root'] = str(dsh_root)
    for disabled in ('claude_code', 'codex', 'git', 'browser_history'):
        config.values['sources'][disabled] = False

    bad_file = dsh_root / 'session-a-bad' / 'session.v4.jsonl.zstd'
    good_file = dsh_root / 'session-b-good' / 'session.v4.jsonl.zstd'
    bad_file.parent.mkdir(parents=True)
    bad_file.write_bytes(b'corrupt')
    good_file.parent.mkdir(parents=True)
    good_file.write_bytes(b'placeholder')
    t_ms = int(datetime(2026, 12, 7, 5, 0, tzinfo=timezone.utc).timestamp() * 1000)
    good_lines = [json.dumps({
        'type': 'assistant/message', 'seq': 1, 'time': t_ms,
        'data': {'message': {'id': 'm1'}, 'usage': {'inputTokens': 400, 'outputTokens': 100, 'totalTokens': 500}},
    })]

    def fake_zstd(path):
        if path == bad_file:
            raise subprocess.TimeoutExpired(['zstd'], 60)
        return good_lines

    monkeypatch.setattr(dsh, '_zstd', fake_zstd)
    assert sync_usage(config) == 1
    with Database(config.db_path) as db:
        tot = db.connection.execute('SELECT sum(total_tokens) FROM token_usage').fetchone()[0]
    assert tot == 500
