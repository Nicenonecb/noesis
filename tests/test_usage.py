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
from noesis.migrations import SCHEMA_VERSION, v001, v002, v003, v004, v005
from noesis.models import Event
from noesis.runtime import file_lock
from noesis.todo_server import Board
from noesis.usage import normalize_model, read_usage, sync_usage, usage_report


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


def test_v005_to_v006_migration_preserves_noesis_and_resets_usage_cursors(tmp_path):
    db_file = tmp_path / 'v5.sqlite'
    conn = sqlite3.connect(db_file)
    for mig in (v001, v002, v003, v004, v005):
        mig.apply(conn)
    conn.execute('PRAGMA user_version=5')
    conn.execute(
        """INSERT INTO token_usage(id,source,usage_id,ts,model,input_tokens,output_tokens,total_tokens)
           VALUES('id-n','noesis','digest:2026-12-07','2026-12-07T00:35:00.000000Z','deepseek-flash',100,20,120),
                 ('id-c','codex','old-sid:resp-1','2026-12-07T01:00:00.000000Z','agy-cli/gemini-4-carbon',500,50,550)"""
    )
    conn.execute("INSERT INTO cursors(source,key,value) VALUES('token_usage','k1','{}'),('codex','k2','{}')")
    conn.commit()
    conn.close()

    with Database(db_file) as db:
        assert db.connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
        rows = db.connection.execute('SELECT source, usage_id, total_tokens FROM token_usage').fetchall()
        assert [tuple(r) for r in rows] == [('noesis', 'digest:2026-12-07', 120)]
        cursors = db.connection.execute('SELECT source FROM cursors').fetchall()
        assert [r[0] for r in cursors] == ['codex']


def test_codex_deduplicates_token_count_and_supports_legacy_and_model_switches(tmp_path):
    config = initialize(tmp_path / 'data')
    codex_root = tmp_path / 'codex/sessions'
    config.values['codex']['sessions_root'] = str(codex_root)
    config.values['codex']['history_file'] = str(tmp_path / 'history.jsonl')
    for disabled in ('claude_code', 'dsh', 'antigravity', 'magpie', 'git', 'browser_history'):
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

    archived = tmp_path / 'codex/archived_sessions/2026/12/05/archived.jsonl'
    write_jsonl(archived, [
        {'timestamp': '2026-12-05T01:00:00Z', 'type': 'session_meta', 'payload': {'id': 'codex-arch'}},
        {'timestamp': '2026-12-05T01:00:01Z', 'type': 'turn_context', 'payload': {'model': 'agy-cli/gemini-4-neon'}},
        {'timestamp': '2026-12-05T01:00:05Z', 'type': 'token_usage_record',
         'payload': {'session_id': 'codex-arch', 'response_id': 'resp-arch-1',
                     'usage': {'input_tokens': 3000, 'cached_input_tokens': 2000, 'output_tokens': 150, 'total_tokens': 3150}}},
        {'timestamp': '2026-12-07T02:00:05Z', 'type': 'token_usage_record',
         'payload': {'session_id': 'codex-fork', 'response_id': 'resp-1',
                     'usage': {'input_tokens': 10000, 'cached_input_tokens': 8000, 'output_tokens': 500,
                               'reasoning_output_tokens': 200, 'total_tokens': 10500}}},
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
        {'model': 'gemini-4-neon', 'input_tokens': 3000, 'cache_read_tokens': 2000, 'output_tokens': 150, 'reasoning_tokens': 0, 'total_tokens': 3150},
        {'model': 'gpt-5.6-terra', 'input_tokens': 2000, 'cache_read_tokens': 500, 'output_tokens': 100, 'reasoning_tokens': 0, 'total_tokens': 2100},
        {'model': 'gemini-4-carbon', 'input_tokens': 10000, 'cache_read_tokens': 8000, 'output_tokens': 500, 'reasoning_tokens': 200, 'total_tokens': 10500},
        {'model': 'deepseek-flash', 'input_tokens': 4000, 'cache_read_tokens': 3000, 'output_tokens': 250, 'reasoning_tokens': 50, 'total_tokens': 4250},
        {'model': 'deepseek-flash', 'input_tokens': 1000, 'cache_read_tokens': 0, 'output_tokens': 100, 'reasoning_tokens': 0, 'total_tokens': 1100},
    ]


def test_claude_code_deduplicates_fragments_and_includes_subagents(tmp_path):
    config = initialize(tmp_path / 'data')
    cc_root = tmp_path / 'claude'
    config.values['claude_code']['root'] = str(cc_root)
    for disabled in ('codex', 'dsh', 'antigravity', 'magpie', 'git', 'browser_history'):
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
    for disabled in ('claude_code', 'codex', 'antigravity', 'magpie', 'git', 'browser_history'):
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
    for disabled in ('claude_code', 'codex', 'dsh', 'antigravity', 'magpie', 'git', 'browser_history'):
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
    for disabled in ('claude_code', 'dsh', 'antigravity', 'magpie', 'git', 'browser_history'):
        config.values['sources'][disabled] = False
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
    for disabled in ('claude_code', 'codex', 'antigravity', 'magpie', 'git', 'browser_history'):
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


def test_magpie_multi_account_gemini_and_antigravity_desktop_reconciliation(tmp_path):
    assert normalize_model('agy-cli/gemini-4-carbon') == 'gemini-4-carbon'
    assert normalize_model('gemini-4-carbon-high') == 'gemini-4-carbon'
    assert normalize_model('gemini-4-neon-xhigh') == 'gemini-4-neon'
    assert normalize_model('gemini-3.5-flash-lite') == 'gemini-3.5-flash-lite'
    assert normalize_model('gemini-1.5-ultra') == 'gemini-1.5-ultra'

    config = initialize(tmp_path / 'data')
    for disabled in ('git', 'browser_history'):
        config.values['sources'][disabled] = False
    codex_root = tmp_path / 'codex/sessions'
    cc_root = tmp_path / 'claude'
    dsh_root = tmp_path / 'dsh'
    agy_desktop = tmp_path / 'gemini/antigravity'
    agy_cli = tmp_path / 'gemini/antigravity-cli'
    magpie_file = tmp_path / 'magpie/usage.jsonl'
    config.values['codex']['sessions_root'] = str(codex_root)
    config.values['codex']['history_file'] = str(tmp_path / 'history.jsonl')
    config.values['claude_code']['root'] = str(cc_root)
    config.values['dsh']['root'] = str(dsh_root)
    config.values['antigravity']['roots'] = [str(agy_desktop), str(agy_cli), str(agy_desktop)]
    config.values['magpie']['usage_file'] = str(magpie_file)

    # 1. Codex active session has only outer step of resp-bridge-1 (15k) and lacks deleted/title calls.
    write_jsonl(codex_root / '2026/12/07/s1.jsonl', [
        {'timestamp': '2026-12-07T02:00:00Z', 'type': 'session_meta',
         'payload': {'id': 'cx-1', 'cwd': '/synthetic/repo'}},
        {'timestamp': '2026-12-07T02:00:10Z', 'type': 'token_usage_record',
         'payload': {'session_id': 'cx-1', 'response_id': 'resp-bridge-1',
                     'usage': {'input_tokens': 15000, 'cached_input_tokens': 10000,
                               'output_tokens': 500, 'total_tokens': 15500}}},
    ])

    # 2. Claude Code session routed via Magpie shares msg_cc_1 -> must not double count.
    write_jsonl(cc_root / 'proj/s.jsonl', [
        {'type': 'assistant', 'uuid': 'u1', 'sessionId': 'cc-1', 'timestamp': '2026-12-07T03:00:00Z',
         'message': {'role': 'assistant', 'id': 'msg_cc_1', 'model': 'agy-cli/gemini-4-neon',
                     'content': [{'type': 'text', 'text': 'ok'}],
                     'usage': {'input_tokens': 1000, 'cache_read_input_tokens': 4000, 'output_tokens': 200}}},
    ])

    # 3. DSH has one direct DeepSeek call and one Magpie-routed Gemini call.
    t_ms = int(datetime(2026, 12, 7, 4, 0, tzinfo=timezone.utc).timestamp() * 1000)
    write_zstd_jsonl(dsh_root / 'session-d1/session.v4.jsonl.zstd', [
        {'type': 'session', 'id': 'dsh-1', 'createdAt': t_ms},
        {'type': 'assistant/message', 'seq': 1, 'time': t_ms + 1000,
         'data': {'message': {'id': 'd-direct', 'source': {'provider': 'deepseek-official', 'model': 'deepseek-flash'}},
                  'usage': {'inputTokens': 2000, 'cacheReadTokens': 0, 'outputTokens': 100, 'totalTokens': 2100}}},
        {'type': 'assistant/message', 'seq': 2, 'time': t_ms + 2000,
         'data': {'message': {'id': 'd-magpie', 'source': {'provider': 'magpie-anthropic', 'model': 'agy-cli/gemini-4-neon'}},
                  'usage': {'inputTokens': 3000, 'cacheReadTokens': 7000, 'outputTokens': 300, 'totalTokens': 10300}}},
    ])

    # 4. Antigravity Desktop ("反重力") has transcript.jsonl + sibling transcript_full.jsonl (must ignore full).
    write_jsonl(agy_desktop / 'brain/conv-desk-1/.system_generated/logs/transcript.jsonl', [
        {'step_index': 0, 'type': 'USER_INPUT', 'created_at': '2026-12-07T05:00:00Z', 'content': 'synthetic'},
        {'step_index': 1, 'type': 'PLANNER_RESPONSE', 'created_at': '2026-12-07T05:00:05Z',
         'model': 'gemini-4-carbon-high', 'input_tokens': 4000, 'cache_read_tokens': 16000, 'output_tokens': 1000},
        {'step_index': 2, 'type': 'PLANNER_RESPONSE', 'created_at': '2026-12-07T05:01:00Z',
         'model': 'gemini-3.5-flash-lite', 'input_tokens': 1500, 'cache_read_tokens': 0, 'output_tokens': 50},
    ])
    write_jsonl(agy_desktop / 'brain/conv-desk-1/.system_generated/logs/transcript_full.jsonl', [
        {'step_index': 1, 'type': 'PLANNER_RESPONSE', 'created_at': '2026-12-07T05:00:05Z',
         'model': 'gemini-4-carbon-high', 'input_tokens': 999999, 'cache_read_tokens': 0, 'output_tokens': 1},
    ])
    # Antigravity CLI BYOM row forwarded to Magpie (must be skipped in CLI and taken from Magpie with real model).
    write_jsonl(agy_cli / 'brain/conv-cli-1/.system_generated/logs/transcript.jsonl', [
        {'step_index': 1, 'type': 'PLANNER_RESPONSE', 'created_at': '2026-12-07T05:10:00Z',
         'model': 'MODEL_GOOGLE_GEMINI_INTERNAL_BYOM', 'input_tokens': 2000, 'cache_read_tokens': 1000, 'output_tokens': 100},
    ])

    # 5. Magpie gateway usage.jsonl across TWO Gemini accounts + deleted Codex session + DSH + Claude + desktop client.
    write_jsonl(magpie_file, [
        # Overlaps cx-1 resp-bridge-1, with full multi-step inner Gemini tokens (50k > 15k) on account #1
        {'t': '2026-12-07T10:00:09+08:00', 'agent': 'codex', 'provider': 'agy-cli', 'providerAccount': 'acct-alpha',
         'req': 'agy-cli/gemini-4-carbon', 'model': 'gemini-4-carbon', 'served': 'gemini-4-carbon',
         'response_id': 'resp-bridge-1', 'in': 10000, 'cache_read': 40000, 'out': 500, 'reasoning': 200},
        # Deleted Codex session on Gemini account #2
        {'t': '2026-12-07T10:30:00+08:00', 'agent': 'codex', 'provider': 'agy-cli', 'providerAccount': 'acct-beta',
         'req': 'agy-cli/gemini-4-neon', 'model': 'gemini-4-neon', 'served': None, 'kind': 'thread_title',
         'response_id': 'resp-deleted-2', 'session': 'cx-del', 'in': 8000, 'cache_read': 12000, 'out': 400, 'reasoning': 100},
        # Overlaps Claude Code msg_cc_1
        {'t': '2026-12-07T11:00:00+08:00', 'agent': 'claude_code', 'provider': 'agy-cli', 'providerAccount': 'acct-alpha',
         'served': 'gemini-4-neon', 'response_id': 'msg_cc_1', 'in': 1000, 'cache_read': 4000, 'out': 200},
        # Overlaps DSH magpie-anthropic call + 1 extra DSH title call
        {'t': '2026-12-07T12:00:01+08:00', 'agent': 'dsh', 'provider': 'agy-cli', 'providerAccount': 'acct-beta',
         'served': 'gemini-4-neon', 'response_id': 'msg_dsh_1', 'in': 3000, 'cache_read': 7000, 'out': 300},
        {'t': '2026-12-07T12:00:02+08:00', 'agent': 'dsh', 'provider': 'agy-cli', 'providerAccount': 'acct-beta',
         'served': 'gemini-4-neon', 'response_id': 'msg_dsh_title', 'in': 1000, 'cache_read': 0, 'out': 50},
        # Antigravity CLI BYOM call served by gpt-6-luna
        {'t': '2026-12-07T13:10:00+08:00', 'agent': 'agy', 'provider': 'codex',
         'served': 'gpt-6-luna', 'response_id': 'resp_agy_byom', 'in': 2000, 'cache_read': 1000, 'out': 100},
        # Standalone client via Magpie (claude-desktop)
        {'t': '2026-12-07T14:00:00+08:00', 'agent': 'claude-desktop', 'provider': 'agy-cli', 'providerAccount': 'acct-alpha',
         'served': 'gemini-4-neon', 'response_id': 'msg_cd_1', 'in': 2000, 'cache_read': 0, 'out': 100},
        # Zero-token model_list probe (ignored)
        {'t': '2026-12-07T14:05:00+08:00', 'agent': 'magpie', 'provider': 'gemini', 'kind': 'model_list', 'in': 0, 'out': 0},
    ])

    collect(config)
    # Second sync must be idempotent via incremental cursors.
    assert sync_usage(config) == 0

    now = datetime.fromisoformat('2026-12-07T18:00:00+08:00')
    with Database(config.db_path) as db:
        report = usage_report(db.connection, tz=config.timezone, now=now, period='30d')
        by_model = {item['model']: item for item in report['models']}
        by_source = {item['source']: item['total_tokens'] for item in report['sources']}

        # gemini-4-carbon: 50,500 (codex merged max with magpie) + 21,000 (antigravity desktop) = 71,500
        assert by_model['gemini-4-carbon']['total_tokens'] == 71500
        assert by_model['gemini-4-carbon']['calls'] == 2
        assert set(by_model['gemini-4-carbon']['sources']) == {'codex', 'antigravity'}

        # gemini-4-neon: 20,400 (codex acct-beta) + 5,200 (claude_code deduped) + 11,350 (dsh deduped) + 2,100 (magpie) = 39,050
        assert by_model['gemini-4-neon']['total_tokens'] == 39050
        assert by_model['gemini-4-neon']['calls'] == 5
        assert set(by_model['gemini-4-neon']['sources']) == {'codex', 'claude_code', 'dsh', 'magpie'}

        assert by_model['gemini-3.5-flash-lite']['total_tokens'] == 1550
        assert by_model['gpt-6-luna']['total_tokens'] == 3100
        assert by_model['deepseek-flash']['total_tokens'] == 2100

        assert by_source == {
            'codex': 70900,
            'antigravity': 25650,
            'dsh': 13450,
            'claude_code': 5200,
            'magpie': 2100,
        }

        agy_only = usage_report(db.connection, tz=config.timezone, now=now, period='30d', source='antigravity')
        assert agy_only['summary']['total_tokens'] == 25650

    board = Board(config, 8997)
    status, html = request(board, 'GET', f'/?token={board.token}', token=False)
    assert status == 200
    assert b'data-src="antigravity"' in html and b'data-src="magpie"' in html
    assert request(board, 'GET', '/api/usage?period=30d&source=antigravity')[0] == 200
    assert request(board, 'GET', '/api/usage?period=30d&source=magpie')[0] == 200
    assert main(['usage', '--data-dir', str(config.root), '--source', 'antigravity', '--no-sync']) == 0

    # When Magpie source is disabled on a fresh DB, DSH still retains its own magpie-routed session usage
    # and Antigravity CLI retains BYOM rows as antigravity-byom.
    fallback_cfg = initialize(tmp_path / 'fallback-data')
    for disabled in ('claude_code', 'codex', 'magpie', 'git', 'browser_history'):
        fallback_cfg.values['sources'][disabled] = False
    fallback_cfg.values['dsh']['root'] = str(dsh_root)
    fallback_cfg.values['antigravity']['roots'] = [str(agy_cli)]
    sync_usage(fallback_cfg)
    with Database(fallback_cfg.db_path) as db:
        fallback_sources = dict(db.connection.execute(
            'SELECT source, sum(total_tokens) FROM token_usage GROUP BY source'
        ).fetchall())
    assert fallback_sources == {'dsh': 12400, 'antigravity': 3100}

    # Enabling Magpie afterwards must purge DSH/BYOM fallback rows instead of double-counting.
    fallback_cfg.values['sources']['magpie'] = True
    fallback_cfg.values['magpie']['usage_file'] = str(magpie_file)
    sync_usage(fallback_cfg)
    with Database(fallback_cfg.db_path) as db:
        transitioned_sources = dict(db.connection.execute(
            'SELECT source, sum(total_tokens) FROM token_usage GROUP BY source'
        ).fetchall())
    assert transitioned_sources == {
        'codex': 70900,
        'claude_code': 5200,
        'dsh': 13450,
        'antigravity': 3100,
        'magpie': 2100,
    }


def test_codex_zst_rollouts_resets_forks_and_state_db_backfill(tmp_path):
    config = initialize(tmp_path / 'data')
    for disabled in ('claude_code', 'dsh', 'antigravity', 'magpie', 'git', 'browser_history'):
        config.values['sources'][disabled] = False
    codex_home = tmp_path / 'codex'
    sessions_root = codex_home / 'sessions'
    archived_root = codex_home / 'archived_sessions'
    config.values['codex']['sessions_root'] = str(sessions_root)
    config.values['codex']['history_file'] = str(codex_home / 'history.jsonl')

    parent_id = '019f0001-0000-7000-8000-000000000001'
    child_id = '019f0002-0000-7000-8000-000000000002'
    nomodel_id = '019f0003-0000-7000-8000-000000000003'
    pruned_id = '019f0004-0000-7000-8000-000000000004'
    legacy_id = '019f0005-0000-7000-8000-000000000005'

    # 1. Compressed .jsonl.zst with token_count counter reset mid-file (compaction/reload).
    parent_zst = sessions_root / f'2026/07/05/rollout-2026-07-05T10-00-00-{parent_id}.jsonl.zst'
    write_zstd_jsonl(parent_zst, [
        {'timestamp': '2026-07-05T02:00:00Z', 'type': 'session_meta', 'payload': {'id': parent_id}},
        {'timestamp': '2026-07-05T02:00:01Z', 'type': 'turn_context', 'payload': {'model': 'gpt-5.6-sol'}},
        {'timestamp': '2026-07-05T02:00:05Z', 'type': 'response_item', 'payload': {'text': 'ignored noise'}},
        {'timestamp': '2026-07-05T02:00:10Z', 'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {
            'total_token_usage': {'input_tokens': 5000, 'cached_input_tokens': 4000, 'output_tokens': 200, 'total_tokens': 5200},
            'last_token_usage': {'input_tokens': 5000, 'cached_input_tokens': 4000, 'output_tokens': 200, 'total_tokens': 5200},
        }}},
        {'timestamp': '2026-07-05T02:05:00Z', 'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {
            'total_token_usage': {'input_tokens': 1800, 'cached_input_tokens': 1000, 'output_tokens': 100, 'total_tokens': 1900},
            'last_token_usage': {'input_tokens': 1800, 'cached_input_tokens': 1000, 'output_tokens': 100, 'total_tokens': 1900},
        }}},
    ])

    # 2. Archived forked .jsonl.zst whose session_meta has parent as session_id and a copied parent session_meta.
    child_zst = archived_root / f'rollout-2026-07-05T10-10-00-{child_id}.jsonl.zst'
    write_zstd_jsonl(child_zst, [
        {'timestamp': '2026-07-05T02:10:00Z', 'type': 'session_meta',
         'payload': {'id': child_id, 'session_id': parent_id, 'forked_from_id': parent_id}},
        {'timestamp': '2026-07-05T02:10:01Z', 'type': 'session_meta',
         'payload': {'id': parent_id}},
        {'timestamp': '2026-07-05T02:10:02Z', 'type': 'turn_context', 'payload': {'model': 'gpt-5.6-sol'}},
        {'timestamp': '2026-07-05T02:10:10Z', 'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {
            'total_token_usage': {'input_tokens': 5000, 'cached_input_tokens': 3000, 'output_tokens': 200, 'total_tokens': 5200},
            'last_token_usage': {'input_tokens': 5000, 'cached_input_tokens': 3000, 'output_tokens': 200, 'total_tokens': 5200},
        }}},
    ])

    # 3. Rollout without inline model (must resolve from state_5.sqlite) and without response_id,
    #    initially uncompressed .jsonl, then compressed to .jsonl.zst on a later sync without double-counting.
    nomodel_rows = [
        {'timestamp': '2026-07-05T03:00:00Z', 'type': 'session_meta', 'payload': {'id': nomodel_id}},
        {'timestamp': '2026-07-05T03:00:10Z', 'type': 'token_usage_record',
         'payload': {'session_id': nomodel_id, 'usage': {'input_tokens': 2000, 'output_tokens': 300, 'total_tokens': 2300}}},
    ]
    nomodel_jsonl = sessions_root / f'2026/07/05/rollout-2026-07-05T11-00-00-{nomodel_id}.jsonl'
    write_jsonl(nomodel_jsonl, nomodel_rows)

    # 4. Rollout present initially, later deleted from disk (must not be backfilled from state_5.sqlite).
    pruned_jsonl = sessions_root / f'2026/07/05/rollout-2026-07-05T12-00-00-{pruned_id}.jsonl'
    write_jsonl(pruned_jsonl, [
        {'timestamp': '2026-07-05T04:00:00Z', 'type': 'session_meta', 'payload': {'id': pruned_id}},
        {'timestamp': '2026-07-05T04:00:01Z', 'type': 'turn_context', 'payload': {'model': 'gpt-5.5'}},
        {'timestamp': '2026-07-05T04:00:10Z', 'type': 'token_usage_record',
         'payload': {'session_id': pruned_id, 'response_id': 'resp-pruned-1',
                     'usage': {'input_tokens': 3000, 'output_tokens': 500, 'total_tokens': 3500}}},
    ])

    # 5. state_5.sqlite (plus older state_4.sqlite that must be ignored in favor of state_5.sqlite).
    old_state = codex_home / 'state_4.sqlite'
    with sqlite3.connect(old_state) as conn:
        conn.execute('CREATE TABLE threads (id TEXT PRIMARY KEY, tokens_used INTEGER)')
        conn.execute("INSERT INTO threads VALUES ('stale-thread', 999999)")

    state_db = codex_home / 'state_5.sqlite'
    legacy_ts = int(datetime(2026, 5, 10, 8, 30, tzinfo=timezone.utc).timestamp())
    july_ts = int(datetime(2026, 7, 5, 4, 0, tzinfo=timezone.utc).timestamp())
    with sqlite3.connect(state_db) as conn:
        conn.execute('''CREATE TABLE threads (
            id TEXT PRIMARY KEY, rollout_path TEXT, created_at INTEGER, updated_at INTEGER,
            tokens_used INTEGER, model TEXT, cwd TEXT
        )''')
        conn.executemany(
            'INSERT INTO threads VALUES (?,?,?,?,?,?,?)',
            [
                (parent_id, str(parent_zst)[:-4], july_ts, july_ts, 7100, 'gpt-5.6-sol', None),
                (child_id, str(child_zst)[:-4], july_ts, july_ts, 5200, 'gpt-5.6-sol', None),
                (nomodel_id, str(nomodel_jsonl), july_ts, july_ts, 2300, 'agy-cli/gemini-4-neon', None),
                (pruned_id, str(pruned_jsonl), july_ts, july_ts, 3500, 'gpt-5.5', None),
                (legacy_id, str(codex_home / f'archived_sessions/rollout-2026-05-10-{legacy_id}.jsonl'),
                 legacy_ts - 600, legacy_ts, 42000, 'gpt-5.5', None),
                ('019f0006-0000-7000-8000-000000000006', '', legacy_ts, legacy_ts, 0, 'gpt-5.5', None),
            ],
        )

    assert sync_usage(config) == 6
    # Unchanged files + unchanged state_5.sqlite must hit cursor cache and write 0 rows.
    assert sync_usage(config) == 0

    # Simulate Codex compressing nomodel_jsonl -> .jsonl.zst AND deleting pruned_jsonl from disk.
    nomodel_zst = nomodel_jsonl.with_name(nomodel_jsonl.name + '.zst')
    write_zstd_jsonl(nomodel_zst, nomodel_rows)
    nomodel_jsonl.unlink()
    pruned_jsonl.unlink()
    sync_usage(config)

    with Database(config.db_path) as db:
        rows = [dict(row) for row in db.connection.execute(
            'SELECT usage_id, model, session_id, input_tokens, output_tokens, total_tokens FROM token_usage ORDER BY ts, usage_id'
        )]
        report = usage_report(db.connection, tz=config.timezone,
                              now=datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc), period='365d')

    assert len(rows) == 6
    by_uid = {row['usage_id']: row for row in rows}
    assert by_uid[f'state:{legacy_id}'] == {
        'usage_id': f'state:{legacy_id}',
        'model': 'gpt-5.5',
        'session_id': legacy_id,
        'input_tokens': 0,
        'output_tokens': 0,
        'total_tokens': 42000,
    }
    assert f'state:{pruned_id}' not in by_uid
    assert by_uid[f'{parent_id}:tc:5200']['total_tokens'] == 5200
    assert by_uid[f'{parent_id}:tc:1:1900']['total_tokens'] == 1900
    assert by_uid[f'{child_id}:tc:5200']['total_tokens'] == 5200
    assert by_uid[f'{nomodel_id}:tur:rollout-2026-07-05T11-00-00-{nomodel_id}:2']['model'] == 'gemini-4-neon'
    assert by_uid['resp:resp-pruned-1']['total_tokens'] == 3500
    assert report['summary']['total_tokens'] == 42000 + 5200 + 1900 + 5200 + 2300 + 3500


def test_codex_zst_degrades_gracefully_when_zstd_missing_or_corrupt(tmp_path, monkeypatch):
    import noesis.usage as usage_mod

    config = initialize(tmp_path / 'data')
    for disabled in ('claude_code', 'dsh', 'antigravity', 'magpie', 'git', 'browser_history'):
        config.values['sources'][disabled] = False
    sessions_root = tmp_path / 'codex/sessions'
    config.values['codex']['sessions_root'] = str(sessions_root)
    config.values['codex']['history_file'] = str(tmp_path / 'codex/history.jsonl')

    corrupt_zst = sessions_root / '2026/07/05/rollout-2026-07-05T10-00-00-019f0010-0000-7000-8000-000000000010.jsonl.zst'
    corrupt_zst.parent.mkdir(parents=True, exist_ok=True)
    corrupt_zst.write_bytes(b'not-a-valid-zstd-stream')

    plain = sessions_root / '2026/07/05/rollout-2026-07-05T10-01-00-019f0011-0000-7000-8000-000000000011.jsonl'
    write_jsonl(plain, [
        {'timestamp': '2026-07-05T02:01:00Z', 'type': 'session_meta', 'payload': {'id': 'plain-s1'}},
        {'timestamp': '2026-07-05T02:01:01Z', 'type': 'turn_context', 'payload': {'model': 'gpt-5.6-sol'}},
        {'timestamp': '2026-07-05T02:01:05Z', 'type': 'token_usage_record',
         'payload': {'session_id': 'plain-s1', 'response_id': 'resp-plain-1',
                     'usage': {'input_tokens': 1000, 'output_tokens': 200, 'total_tokens': 1200}}},
    ])

    # Corrupt zstd stream must not block plain .jsonl ingestion or record a cursor for the corrupt file.
    sync_usage(config)
    with Database(config.db_path) as db:
        assert db.connection.execute('SELECT sum(total_tokens) FROM token_usage').fetchone()[0] == 1200
        assert db.get_cursor('token_usage', f'codex:{corrupt_zst.resolve()}') is None

    # Missing zstd binary must also skip .jsonl.zst cleanly without failing sync.
    monkeypatch.setattr(usage_mod, '_find_zstd', lambda: None)
    assert sync_usage(config) == 0


def test_manual_usage_backfill_and_annual_period(tmp_path):
    config = initialize(tmp_path / 'data')
    for disabled in ('claude_code', 'dsh', 'antigravity', 'magpie', 'git', 'browser_history'):
        config.values['sources'][disabled] = False
    sessions_root = tmp_path / 'codex/sessions'
    config.values['codex']['sessions_root'] = str(sessions_root)
    config.values['codex']['history_file'] = str(tmp_path / 'codex/history.jsonl')

    # Native Codex record on 2026-05-10 (must take precedence over manual skip_if_present row for same day).
    native_file = sessions_root / '2026/05/10/rollout-2026-05-10T10-00-00-019f0020-0000-7000-8000-000000000020.jsonl'
    write_jsonl(native_file, [
        {'timestamp': '2026-05-10T02:00:00Z', 'type': 'session_meta', 'payload': {'id': 'native-may10'}},
        {'timestamp': '2026-05-10T02:00:01Z', 'type': 'turn_context', 'payload': {'model': 'gpt-5.5'}},
        {'timestamp': '2026-05-10T02:00:05Z', 'type': 'token_usage_record',
         'payload': {'session_id': 'native-may10', 'response_id': 'resp-may10',
                     'usage': {'input_tokens': 4000, 'output_tokens': 1000, 'total_tokens': 5000}}},
    ])

    manual_file = config.root / 'manual_usage.jsonl'
    write_jsonl(manual_file, [
        {'date': '2025-05-15', 'source': 'claude_code', 'model': 'claude-opus-4-5', 'total_tokens': 80000},
        {'date': '2025-12-20', 'source': 'codex', 'model': 'codex', 'total_tokens': 12000},
        {'date': '2026-01-15', 'source': 'codex', 'model': 'codex', 'total_tokens': 45000},
        {'date': '2026-03-08', 'source': 'codex', 'model': 'codex', 'total_tokens': 105000},
        {'date': '2026-05-10', 'source': 'codex', 'model': 'codex', 'total_tokens': 999999},
    ])

    sync_usage(config)
    assert sync_usage(config) == 0

    now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
    with Database(config.db_path) as db:
        rep_year = usage_report(db.connection, tz=config.timezone, now=now, period='year')
        rep_365 = usage_report(db.connection, tz=config.timezone, now=now, period='365d')
        rep_all = usage_report(db.connection, tz=config.timezone, now=now, period='all')

    # 2025-12-20 is in rolling 365d / heatmap, but excluded from 2026 calendar year;
    # 2025-05-15 is beyond 365d and included only in period='all' / all_time;
    # 2026-05-10 uses native 5,000 rather than manual 999,999.
    assert rep_year['window_start'] == '2026-01-01'
    assert rep_year['window_end'] == '2026-12-07'
    assert rep_year['series']['granularity'] == 'month'
    assert rep_year['summary']['total_tokens'] == 45000 + 105000 + 5000
    assert rep_year['annual'] == {
        'year': 2026,
        'start': '2026-01-01',
        'end': '2026-12-07',
        'total_tokens': 155000,
        'input_tokens': 4000,
        'output_tokens': 1000,
        'calls': 3,
        'active_days': 3,
        'days_elapsed': 341,
        'daily_average': round(155000 / 341),
    }
    assert rep_365['summary']['total_tokens'] == 12000 + 155000
    assert rep_365['annual']['total_tokens'] == 155000
    assert rep_all['window_start'] == '2025-05-15'
    assert rep_all['series']['granularity'] == 'month'
    assert rep_all['summary']['total_tokens'] == 80000 + 12000 + 155000
    assert rep_all['all_time']['start'] == '2025-05-15'
    assert rep_all['all_time']['total_tokens'] == 80000 + 12000 + 155000
    assert rep_365['all_time']['total_tokens'] == 80000 + 12000 + 155000

    board = Board(config, 8996)
    status, html = request(board, 'GET', f'/?token={board.token}', token=False)
    assert status == 200 and b'data-period="year"' in html and b'data-period="all"' in html
    status, api_year = request(board, 'GET', '/api/usage?period=year')
    assert status == 200 and api_year['period'] == 'year' and api_year['annual']['year'] >= 2026
    status, api_all = request(board, 'GET', '/api/usage?period=all')
    assert status == 200 and api_all['period'] == 'all' and api_all['all_time']['total_tokens'] == 247000
    assert request(board, 'PUT', '/api/prefs', {'usage_period': 'year'})[0] == 200
    assert request(board, 'PUT', '/api/prefs', {'usage_period': 'all'})[0] == 200
    assert main(['usage', '--data-dir', str(config.root), '--period', 'year', '--no-sync']) == 0
    assert main(['usage', '--data-dir', str(config.root), '--period', 'all', '--no-sync']) == 0

    # Editing manual_usage.jsonl replaces old manual rows cleanly; deleting it removes them.
    write_jsonl(manual_file, [
        {'date': '2026-02-01', 'source': 'codex', 'model': 'codex', 'total_tokens': 20000},
    ])
    sync_usage(config)
    with Database(config.db_path) as db:
        assert db.connection.execute('SELECT sum(total_tokens) FROM token_usage').fetchone()[0] == 25000

    manual_file.unlink()
    sync_usage(config)
    with Database(config.db_path) as db:
        assert db.connection.execute('SELECT sum(total_tokens) FROM token_usage').fetchone()[0] == 5000
