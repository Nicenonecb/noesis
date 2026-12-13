from datetime import datetime
import json
import stat

import pytest

from noesis import todo_server
from noesis.config import ConfigError, initialize
from noesis.goal import check_goal, create_goal, goal_path, history_path, load_goal, read_goal
from noesis.todo_server import Board

GOAL = '''---
title: 示例目标
stage: 示例阶段
start: 2026-01-01
deadline: 2026-12-31
motto: 达标再出发
---

## 检查点

- [x] 第一项
- [ ] 第二项 <b>粗</b>

```md
- [ ] 代码块里的不算
```

## 条件

1. [ ] 存款

## 说明

普通段落，没有检查项。
'''


@pytest.fixture
def config(tmp_path):
    return initialize(tmp_path / 'data')


def request(board, method, path, body=None):
    headers = {'Host': f'127.0.0.1:{board.port}', 'X-Noesis-Token': board.token}
    status, _, payload = board.dispatch(method, path, headers, b'' if body is None else json.dumps(body).encode())
    return status, json.loads(payload)


def test_missing_goal_then_template_is_created_once(config):
    assert read_goal(config) == {'exists': False}
    created = create_goal(config)
    assert created['exists'] and created['total'] == 3 and created['done'] == 0
    assert [entry['source'] for entry in created['history']] == ['first']
    assert stat.S_IMODE(goal_path(config).stat().st_mode) == 0o600
    goal_path(config).write_text('# 我的\n')
    assert create_goal(config)['total'] == 0  # Never overwrites an existing file.


def test_read_goal_counts_sections_and_maps_checkboxes_to_lines(config):
    goal_path(config).write_text(GOAL)
    goal = read_goal(config)
    today = datetime.now(config.timezone).date()
    assert goal['title'] == '示例目标' and goal['motto'] == '达标再出发' and goal['stage'] == '示例阶段'
    assert goal['days_left'] == (datetime(2026, 12, 31).date() - today).days
    assert 0 <= goal['elapsed'] <= 1
    assert (goal['done'], goal['total']) == (1, 3)
    assert goal['sections'] == [{'title': '检查点', 'done': 1, 'total': 2}, {'title': '条件', 'done': 0, 'total': 1}]
    lines = GOAL.split('\n')
    assert [lines[number] for number in goal['tasks']] == ['- [x] 第一项', '- [ ] 第二项 <b>粗</b>', '1. [ ] 存款']
    assert goal['html'].count('task-list-item-checkbox') == 3 and '<b>' not in goal['html']


def test_check_goal_toggles_only_task_lines_and_rejects_stale_versions(config):
    goal_path(config).write_text(GOAL)
    goal = read_goal(config)
    second = goal['tasks'][1]
    updated = check_goal(config, line=second, done=True, version=goal['version'])
    assert updated['done'] == 2 and goal_path(config).read_text().split('\n')[second] == '- [x] 第二项 <b>粗</b>'
    with pytest.raises(ConfigError, match='别处修改'):
        check_goal(config, line=second, done=False, version=goal['version'])
    code_line = GOAL.split('\n').index('- [ ] 代码块里的不算')
    for bad in ({'line': code_line, 'done': True}, {'line': 0, 'done': True}, {'line': second, 'done': 'yes'}):
        with pytest.raises(ConfigError):
            check_goal(config, version=updated['version'], **bad)
    assert goal_path(config).read_text().count('[x]') == 2


def test_goal_api_routes_and_view_pref(config, monkeypatch):
    board = Board(config, 8765)
    assert request(board, 'POST', '/api/goal/open')[0] == 400
    assert request(board, 'POST', '/api/goal/create')[1]['exists'] is True
    goal = request(board, 'GET', '/api/goal')[1]
    status, result = request(board, 'POST', '/api/goal/check', {'line': goal['tasks'][0], 'done': True,
                                                                 'version': goal['version']})
    assert status == 200 and result['done'] == 1
    assert request(board, 'POST', '/api/goal/check', {'line': 'x', 'done': True, 'version': ''})[0] == 400
    opened = []
    monkeypatch.setattr(todo_server.subprocess, 'run', lambda args, **kwargs: opened.append(args))
    assert request(board, 'POST', '/api/goal/open')[1] == {'status': 'opened'}
    assert opened == [['open', '-t', str(goal_path(config))]]
    assert request(board, 'PUT', '/api/prefs', {'view': 'goal'})[0] == 200


def test_history_records_ticks_and_outside_edits_with_snapshots(config):
    goal_path(config).write_text(GOAL)
    goal = load_goal(config)
    assert [entry['source'] for entry in goal['history']] == ['first']
    assert load_goal(config)['history'] == goal['history']  # Unchanged file adds nothing.
    second = goal['tasks'][1]
    ticked = check_goal(config, line=second, done=True, version=goal['version'])
    assert ticked['history'][0] == {'ts': ticked['history'][0]['ts'], 'source': 'check',
                                    'changes': [{'kind': 'done', 'text': '第二项 <b>粗</b>'}], 'more': 0}
    edited = goal_path(config).read_text().replace('- [x] 第一项', '- [ ] 第一项').replace('普通段落，没有检查项。', '改了说明。')
    goal_path(config).write_text(edited)
    history = load_goal(config)['history']
    assert [entry['source'] for entry in history] == ['edit', 'check', 'first']
    assert history[0]['changes'] == [{'kind': 'undone', 'text': '第一项'},
                                     {'kind': 'del', 'text': '普通段落，没有检查项。'}, {'kind': 'add', 'text': '改了说明。'}]
    snapshots = [json.loads(line)['text'] for line in history_path(config).read_text().splitlines()]
    assert snapshots[0] == GOAL and snapshots[-1] == edited
    assert stat.S_IMODE(history_path(config).stat().st_mode) == 0o600
