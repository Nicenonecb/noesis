"""Offline tests for NOESIS unified AI workbench: registry, live status, hooks, parallel dispatch and Git Worktrees."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time

import pytest

from noesis.cli import main
from noesis.config import ConfigError, initialize, load_config
from noesis.todo_server import Board
from noesis.workbench import ack_tool, hook_snippets, read_acks, resolve_cli
from noesis.workbench_dispatch import (
    DispatchManager,
    build_cli_command,
    cleanup_worktrees,
    list_runs,
    worktree_diff,
)
from noesis.workbench_status import collect_statuses, record_hook_event


def _make_config(tmp_path: Path):
    data_dir = tmp_path / 'data'
    codex_dir = tmp_path / 'codex_sessions'
    claude_dir = tmp_path / 'claude_projects'
    dsh_dir = tmp_path / 'dsh_sessions'
    ag_dir = tmp_path / 'ag_root'
    for d in (codex_dir, claude_dir, dsh_dir, ag_dir):
        d.mkdir(parents=True, exist_ok=True)
    cfg = initialize(data_dir)
    text = (data_dir / 'config.toml').read_text(encoding='utf-8')
    text = text.replace('sessions_root = "~/.codex/sessions"', f'sessions_root = {json.dumps(str(codex_dir))}')
    text = text.replace('root = "~/.claude/projects"', f'root = {json.dumps(str(claude_dir))}')
    text = text.replace('root = "~/.dsh/sessions"', f'root = {json.dumps(str(dsh_dir))}')
    text = text.replace(
        'roots = ["~/.gemini/antigravity", "~/.gemini/antigravity-cli"]',
        f'roots = [{json.dumps(str(ag_dir))}]',
    )
    (data_dir / 'config.toml').write_text(text, encoding='utf-8')
    return load_config(data_dir), {'codex': codex_dir, 'claude': claude_dir, 'dsh': dsh_dir, 'ag': ag_dir}


def _touch_mtime(path: Path, ts: float) -> None:
    os.utime(path, (ts, ts))


def _init_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        'GIT_AUTHOR_NAME': 'Tester',
        'GIT_AUTHOR_EMAIL': 'tester@example.com',
        'GIT_COMMITTER_NAME': 'Tester',
        'GIT_COMMITTER_EMAIL': 'tester@example.com',
    }
    subprocess.run(['git', 'init', '-q', str(repo)], check=True, env=env)
    (repo / 'README.md').write_text('hello\n', encoding='utf-8')
    subprocess.run(['git', '-C', str(repo), 'add', 'README.md'], check=True, env=env)
    subprocess.run(['git', '-C', str(repo), 'commit', '-q', '-m', 'init'], check=True, env=env)


def test_workbench_config_validation_and_hooks(tmp_path):
    cfg, _ = _make_config(tmp_path)
    assert cfg.values['workbench']['cli_timeout'] == 600

    snippets = hook_snippets(cfg)
    parsed = json.loads(snippets['claude_code'])
    assert 'UserPromptSubmit' in parsed['hooks']
    assert 'Stop' in parsed['hooks']
    assert 'workbench-hook' in snippets['codex']

    # Invalid timeout rejected.
    bad = (cfg.root / 'config.toml').read_text(encoding='utf-8').replace('cli_timeout = 600', 'cli_timeout = 5')
    (cfg.root / 'config.toml').write_text(bad, encoding='utf-8')
    with pytest.raises(ConfigError):
        load_config(cfg.root)


def test_resolve_cli_override_and_ack_permissions(tmp_path):
    cfg, _ = _make_config(tmp_path)
    fake_cli = tmp_path / 'fake-agy'
    fake_cli.write_text('#!/bin/sh\necho ok\n', encoding='utf-8')
    fake_cli.chmod(0o755)
    text = (cfg.root / 'config.toml').read_text(encoding='utf-8').replace(
        'antigravity_cli = ""', f'antigravity_cli = {json.dumps(str(fake_cli))}'
    )
    (cfg.root / 'config.toml').write_text(text, encoding='utf-8')
    cfg = load_config(cfg.root)
    assert resolve_cli(cfg, 'antigravity', use_cache=False) == str(fake_cli)

    acks = ack_tool(cfg, 'codex', '2026-12-14T00:00:00+00:00')
    assert acks['codex'] == '2026-12-14T00:00:00+00:00'
    assert read_acks(cfg)['codex'] == '2026-12-14T00:00:00+00:00'
    mode = stat.S_IMODE((cfg.root / 'run/workbench-ack.json').stat().st_mode)
    assert mode == 0o600


def test_status_detection_across_tools_and_unread_ack(tmp_path):
    cfg, dirs = _make_config(tmp_path)
    now = 1_800_000_000.0

    # Codex: completed turn 10s ago -> done & unread_done=True.
    codex_file = dirs['codex'] / '2026/12/14/rollout-1.jsonl'
    codex_file.parent.mkdir(parents=True)
    codex_file.write_text(
        json.dumps({'type': 'event_msg', 'payload': {'type': 'task_started'}}) + '\n'
        + json.dumps({'type': 'event_msg', 'payload': {'type': 'task_complete'}}) + '\n',
        encoding='utf-8',
    )
    _touch_mtime(codex_file, now - 10)

    # Claude Code: tool_use 30s ago -> waiting.
    cc_file = dirs['claude'] / 'proj/session-1.jsonl'
    cc_file.parent.mkdir(parents=True)
    cc_file.write_text(
        json.dumps({
            'type': 'assistant',
            'message': {'role': 'assistant', 'stop_reason': 'tool_use', 'content': [{'type': 'tool_use', 'name': 'Bash'}]},
        }) + '\n',
        encoding='utf-8',
    )
    _touch_mtime(cc_file, now - 30)

    # Antigravity: PLANNER_RESPONSE with tool_calls 5s ago -> running.
    ag_file = dirs['ag'] / 'brain/conv-1/.system_generated/logs/transcript.jsonl'
    ag_file.parent.mkdir(parents=True)
    ag_file.write_text(
        json.dumps({'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': [{'name': 'run_command'}]}) + '\n',
        encoding='utf-8',
    )
    _touch_mtime(ag_file, now - 5)

    statuses = collect_statuses(cfg, now=now)
    assert statuses['codex']['state'] == 'done'
    assert statuses['codex']['unread_done'] is True
    assert statuses['claude_code']['state'] == 'waiting'
    assert statuses['antigravity']['state'] == 'running'
    assert statuses['dsh']['state'] == 'idle'

    # Acknowledging Codex clears unread_done.
    ack_tool(cfg, 'codex', datetime.fromtimestamp(now, timezone.utc).isoformat(timespec='seconds'))
    statuses2 = collect_statuses(cfg, now=now)
    assert statuses2['codex']['state'] == 'done'
    assert statuses2['codex']['unread_done'] is False

    # Antigravity finishes (no tool_calls) -> done & unread.
    ag_file.write_text(
        json.dumps({'type': 'PLANNER_RESPONSE', 'status': 'DONE', 'tool_calls': []}) + '\n',
        encoding='utf-8',
    )
    _touch_mtime(ag_file, now - 4)
    statuses3 = collect_statuses(cfg, now=now)
    assert statuses3['antigravity']['state'] == 'done'
    assert statuses3['antigravity']['unread_done'] is True


def test_dsh_status_detection_zstd(tmp_path):
    cfg, dirs = _make_config(tmp_path)
    now = 1_800_000_000.0
    sess_dir = dirs['dsh'] / 'ws/session-abc'
    sess_dir.mkdir(parents=True)
    zstd_file = sess_dir / 'session.v4.jsonl.zstd'
    zstd_bin = shutil.which('zstd')
    if zstd_bin:
        payload = json.dumps({
            'type': 'assistant/message',
            'time': int((now - 20) * 1000),
            'data': {'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'all done'}]}},
        }) + '\n'
        subprocess.run([zstd_bin, '-q', '-o', str(zstd_file)], input=payload.encode(), check=True)
        _touch_mtime(zstd_file, now - 20)
        statuses = collect_statuses(cfg, now=now)
        assert statuses['dsh']['state'] == 'done'
        assert statuses['dsh']['unread_done'] is True
    else:
        zstd_file.write_bytes(b'placeholder')
        _touch_mtime(zstd_file, now - 2)
        statuses = collect_statuses(cfg, now=now)
        assert statuses['dsh']['state'] == 'running'


def test_hook_cli_and_stale_expiration(tmp_path):
    cfg, _ = _make_config(tmp_path)
    # Simulate Codex notify appending a trailing JSON payload argument.
    rc = main([
        '--data-dir', str(cfg.root),
        'workbench-hook', '--summary', 'turn finished',
        'codex', 'done',
        '{"type":"agent-turn-complete"}',
    ])
    assert rc == 0
    statuses = collect_statuses(cfg)
    assert statuses['codex']['state'] == 'done'
    assert statuses['codex']['signal'] == 'hook'
    assert statuses['codex']['summary'] == 'turn finished'
    assert statuses['codex']['unread_done'] is True
    # Bare invocation with trailing JSON (exact default Codex notify snippet).
    assert main(['--data-dir', str(cfg.root), 'workbench-hook', 'codex', 'done', '{"type":"agent-turn-complete"}']) == 0

    # Stale running hook expires cleanly to idle.
    now = 1_800_000_000.0
    record_hook_event(cfg, 'claude_code', 'running', now=now - 500)
    statuses2 = collect_statuses(cfg, now=now)
    assert statuses2['claude_code']['state'] == 'idle'


def test_parallel_dispatch_worktree_diff_and_cleanup(tmp_path):
    cfg, _ = _make_config(tmp_path)
    repo = tmp_path / 'sample_repo'
    _init_git_repo(repo)

    # Create mock official CLI script that reads prompt from stdin and writes a tool-specific file.
    worker = tmp_path / 'mock_agent.py'
    worker.write_text(
        'import os, pathlib, sys\n'
        'tool = sys.argv[1]\n'
        'prompt = sys.stdin.read().strip()\n'
        'pathlib.Path(f"out_{tool}.txt").write_text(f"by {tool}: {prompt}\\n", encoding="utf-8")\n'
        'print(f"[{tool}] done for {os.getcwd()} key=sk-secret12345678901234567890")\n',
        encoding='utf-8',
    )
    fake_bin = tmp_path / 'fake_cli'
    fake_bin.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    fake_bin.chmod(0o755)
    text = (cfg.root / 'config.toml').read_text(encoding='utf-8')
    text = text.replace('codex_cli = ""', f'codex_cli = {json.dumps(str(fake_bin))}')
    text = text.replace('antigravity_cli = ""', f'antigravity_cli = {json.dumps(str(fake_bin))}')
    (cfg.root / 'config.toml').write_text(text, encoding='utf-8')
    cfg = load_config(cfg.root)

    def mock_builder(tool_id, executable, workdir, *, read_only):
        return [sys.executable, str(worker), tool_id]

    mgr = DispatchManager(cfg, command_builder=mock_builder)
    run = mgr.start_run(
        prompt='implement feature X',
        cwd=str(repo),
        tools=['codex', 'antigravity'],
        isolate_worktree=True,
        read_only=False,
    )
    assert run['mode'] == 'worktree'

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        latest = mgr.get_run(run['id'])
        if all(t['state'] == 'done' for t in latest['targets'].values()):
            break
        time.sleep(0.05)

    final = mgr.get_run(run['id'])
    assert final['targets']['codex']['state'] == 'done'
    assert final['targets']['antigravity']['state'] == 'done'
    # Secret-like tokens in CLI output are redacted before persistence.
    assert 'sk-secret12345678901234567890' not in final['targets']['codex']['output']
    # Primary working tree stays clean (isolation prevented overwriting).
    assert not (repo / 'out_codex.txt').exists()
    assert not (repo / 'out_antigravity.txt').exists()

    diff_codex = worktree_diff(cfg, run['id'], 'codex')
    assert 'out_codex.txt' in diff_codex['status']
    assert diff_codex['branch'].endswith('/codex')

    selected = mgr.select_winner(run['id'], 'codex')
    assert selected['winner'] == 'codex'

    runs = list_runs(cfg)
    assert runs and runs[0]['id'] == run['id']
    assert runs[0]['winner'] == 'codex'

    cleaned = cleanup_worktrees(cfg, run['id'])
    assert set(cleaned['cleaned']) == {'codex', 'antigravity'}
    assert not Path(final['targets']['codex']['worktree_path']).exists()


def test_dispatch_stop_timeout_and_gui_handoff(tmp_path):
    cfg, _ = _make_config(tmp_path)
    workdir = tmp_path / 'plain_dir'
    workdir.mkdir()

    fake_bin = tmp_path / 'fake_cli'
    fake_bin.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    fake_bin.chmod(0o755)
    text = (cfg.root / 'config.toml').read_text(encoding='utf-8')
    text = text.replace('codex_cli = ""', f'codex_cli = {json.dumps(str(fake_bin))}')
    (cfg.root / 'config.toml').write_text(text, encoding='utf-8')
    cfg = load_config(cfg.root)

    # Stop a running process cleanly.
    mgr = DispatchManager(
        cfg,
        command_builder=lambda tid, exe, wd, *, read_only: [sys.executable, '-c', 'import time; time.sleep(30)'],
    )
    run = mgr.start_run(prompt='wait forever', cwd=str(workdir), tools=['codex'], channels={'codex': 'cli'})
    time.sleep(0.15)
    stopped = mgr.stop_run(run['id'], 'codex')
    assert stopped['targets']['codex']['state'] == 'stopped'

    # GUI handoff mode works without any CLI.
    gui_run = mgr.start_run(
        prompt='review UI',
        cwd=str(workdir),
        tools=['claude_code'],
        channels={'claude_code': 'gui'},
        auto_submit=False,
    )
    assert gui_run['targets']['claude_code']['state'] == 'dispatched_gui'
    assert len(gui_run['gui_dispatches']) == 1
    assert gui_run['gui_dispatches'][0]['auto_submit'] is False

    # Silent hang times out reliably via timer.
    fast_cfg_text = (cfg.root / 'config.toml').read_text(encoding='utf-8').replace('cli_timeout = 600', 'cli_timeout = 10')
    (cfg.root / 'config.toml').write_text(fast_cfg_text, encoding='utf-8')
    fast_cfg = load_config(cfg.root)
    fast_cfg.values['workbench']['cli_timeout'] = 1  # In-memory short timeout for fast test.
    mgr_to = DispatchManager(
        fast_cfg,
        command_builder=lambda tid, exe, wd, *, read_only: [sys.executable, '-c', 'import time; time.sleep(20)'],
    )
    to_run = mgr_to.start_run(prompt='hang silently', cwd=str(workdir), tools=['codex'], channels={'codex': 'cli'})
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        cur = mgr_to.get_run(to_run['id'])
        if cur['targets']['codex']['state'] != 'running':
            break
        time.sleep(0.05)
    ended = mgr_to.get_run(to_run['id'])
    assert ended['targets']['codex']['state'] == 'error'
    assert '超时' in ended['targets']['codex']['error']
    mgr.shutdown()
    mgr_to.shutdown()


def test_workbench_server_routes_and_security(tmp_path):
    cfg, _ = _make_config(tmp_path)
    board = Board(cfg, 8765)
    headers = {'Host': '127.0.0.1:8765', 'X-Noesis-Token': board.token}

    # Unauthorized request blocked.
    code, _, _ = board.dispatch('GET', '/api/workbench', {'Host': '127.0.0.1:8765'})
    assert code == 403

    code, _, body = board.dispatch('GET', '/api/workbench', headers)
    assert code == 200
    payload = json.loads(body)
    assert [t['id'] for t in payload['tools']] == ['antigravity', 'codex', 'claude_code', 'dsh']

    # Hook + status + ack flow.
    code, _, _ = board.dispatch(
        'POST', '/api/workbench/hook', headers,
        json.dumps({'tool': 'codex', 'state': 'done', 'summary': 'ok'}).encode(),
    )
    assert code == 200
    code, _, body = board.dispatch('GET', '/api/workbench/status', headers)
    assert code == 200
    assert json.loads(body)['statuses']['codex']['unread_done'] is True

    code, _, _ = board.dispatch('POST', '/api/workbench/ack', headers, json.dumps({'tool': 'codex'}).encode())
    assert code == 200
    code, _, body = board.dispatch('GET', '/api/workbench/status', headers)
    assert json.loads(body)['statuses']['codex']['unread_done'] is False

    # Prefs accept workbench views and toggles.
    code, _, body = board.dispatch(
        'PUT', '/api/prefs', headers,
        json.dumps({'view': 'tool:codex', 'workbench_notify': False, 'workbench_auto_submit': True}).encode(),
    )
    assert code == 200
    saved = json.loads(body)
    assert saved['view'] == 'tool:codex'
    assert saved['workbench_notify'] is False
    assert saved['workbench_auto_submit'] is True

    # Invalid run ID and path traversal are rejected.
    code, _, _ = board.dispatch('GET', '/api/workbench/runs/../../etc', headers)
    assert code == 404
    code, _, _ = board.dispatch('GET', '/api/workbench/runs/not-a-valid-id', headers)
    assert code == 400

    # CLI command builders never put prompt in argv.
    cmd = build_cli_command('codex', '/usr/local/bin/codex', '/tmp/work', read_only=True)
    assert cmd[-1] == '-' and 'read-only' in cmd
    cmd_ag = build_cli_command('antigravity', '/usr/local/bin/agy', '/tmp/work', read_only=True)
    assert '--mode' in cmd_ag and 'plan' in cmd_ag
    board.dispatcher.shutdown()
