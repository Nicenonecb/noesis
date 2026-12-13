import json
import stat

import pytest

from noesis.cli import main
from noesis.config import ConfigError, initialize
from noesis.todo import change_todo, read_todos
from noesis import todo_server
from noesis.todo_server import Board


@pytest.fixture
def config(tmp_path):
    return initialize(tmp_path / 'data')


def test_create_update_done_clock_and_private_storage(config, tmp_path):
    folder = tmp_path / 'project'
    folder.mkdir()
    item = change_todo(config, 'create', title='  写周报 ', tag='urgent_important', folders=[str(folder), str(folder)])
    assert item['title'] == '写周报' and item['folders'] == [str(folder)] and item['status'] == 'todo'
    assert stat.S_IMODE((config.root / 'todos.json').stat().st_mode) == 0o600
    done = change_todo(config, 'update', identity=item['id'], status='done')
    assert done['done_at']
    # Editing other fields keeps the completion time; reopening clears it.
    assert change_todo(config, 'update', identity=item['id'], note='补充')['done_at'] == done['done_at']
    assert change_todo(config, 'update', identity=item['id'], status='doing')['done_at'] is None


@pytest.mark.parametrize('fields', [{'tag': 'later'}, {'status': 'archived'}, {'title': 'x' * 201},
                                    {'folders': ['relative/path']}, {'folders': ['/definitely/missing/noesis']},
                                    {'title': 'a\x00b'}, {'owner': 'me'}])
def test_rejects_invalid_fields(config, fields):
    with pytest.raises(ConfigError):
        change_todo(config, 'create', **fields)
    assert read_todos(config) == []


def test_delete_cascades_to_subtasks(config):
    root = change_todo(config, 'create', title='分享会')['id']
    child = change_todo(config, 'create', title='大纲', parent=root)['id']
    change_todo(config, 'create', title='细节', parent=child)
    keep = change_todo(config, 'create', title='其他')['id']
    with pytest.raises(ConfigError):
        change_todo(config, 'create', title='孤儿', parent='missing')
    assert len(change_todo(config, 'delete', ids=[root])['deleted']) == 3
    assert [item['id'] for item in read_todos(config)] == [keep]


def test_move_reorders_nests_outdents_and_updates_status(config):
    first = change_todo(config, 'create', title='父任务', status='doing')['id']
    child_a = change_todo(config, 'create', title='子任务A', parent=first, status='todo')['id']
    child_b = change_todo(config, 'create', title='子任务B', parent=first, status='done')['id']
    grand = change_todo(config, 'create', title='孙任务', parent=child_a, status='todo')['id']
    second = change_todo(config, 'create', title='独立任务', status='doing')['id']

    # Reorder siblings under the same parent.
    change_todo(config, 'move', identity=child_b, parent=first, before=child_a)
    assert [item['id'] for item in read_todos(config) if item['parent'] == first] == [child_b, child_a]

    # Drag a subtask (with its own child) out to top-level after its former parent.
    moved = change_todo(config, 'move', identity=child_a, parent=None, after=first, status='doing')
    assert moved['parent'] is None and moved['status'] == 'doing' and moved['done_at'] is None
    todos = read_todos(config)
    assert [item['id'] for item in todos if item['parent'] is None] == [first, child_a, second]
    assert next(item for item in todos if item['id'] == grand)['parent'] == child_a

    # Drag a top-level task into another task as a subtask without overwriting its status.
    nested = change_todo(config, 'move', identity=second, parent=child_a, position='end')
    assert nested['parent'] == child_a and nested['status'] == 'doing'
    assert [item['id'] for item in read_todos(config) if item['parent'] == child_a] == [grand, second]

    # Dragging to done sets done_at; reordering within done keeps the original done_at; leaving done clears it.
    done_item = change_todo(config, 'move', identity=child_a, parent=None, position='start', status='done')
    assert done_item['done_at'] is not None
    assert read_todos(config)[0]['id'] == child_a
    reordered = change_todo(config, 'move', identity=child_a, parent=None, position='end', status='done')
    assert reordered['done_at'] == done_item['done_at']
    assert read_todos(config)[-1]['id'] == child_a
    reopened = change_todo(config, 'move', identity=child_a, parent=None, status='todo')
    assert reopened['done_at'] is None


def test_move_rejects_cycles_and_invalid_arguments(config):
    root = change_todo(config, 'create', title='根任务')['id']
    child = change_todo(config, 'create', title='子任务', parent=root)['id']
    grand = change_todo(config, 'create', title='孙任务', parent=child)['id']
    before_snapshot = read_todos(config)

    for kwargs in [
        {'identity': root, 'parent': root},
        {'identity': root, 'parent': child},
        {'identity': root, 'parent': grand},
        {'identity': root, 'parent': 'missing'},
        {'identity': root, 'before': 'missing'},
        {'identity': root, 'after': 'missing'},
        {'identity': root, 'before': child, 'after': grand},
        {'identity': root, 'before': child, 'position': 'start'},
        {'identity': root, 'position': 'middle'},
        {'identity': root, 'title': '不允许'},
        {'identity': 'missing', 'parent': None},
    ]:
        with pytest.raises(ConfigError):
            change_todo(config, 'move', **kwargs)
    with pytest.raises(ConfigError):
        change_todo(config, 'update', identity=child, parent=None)
    with pytest.raises(ConfigError):
        change_todo(config, 'create', title='非法', position='start')
    assert read_todos(config) == before_snapshot


def test_titles_are_redacted(config):
    item = change_todo(config, 'create', title='key sk-' + 'a' * 30)
    assert 'aaaa' not in item['title']


def request(board, method, path, body=None, token=True, host=None):
    headers = {'Host': host or f'127.0.0.1:{board.port}'}
    if token:
        headers['X-Noesis-Token'] = board.token
    status, _, payload = board.dispatch(method, path, headers, json.dumps(body).encode() if body is not None else b'')
    return status, payload


def test_board_requires_token_and_loopback_host(config):
    board = Board(config, 8765)
    assert request(board, 'GET', '/')[0] == 403
    status, page = request(board, 'GET', f'/?token={board.token}')
    assert status == 200 and board.token.encode() in page and b'__TOKEN__' not in page
    assert request(board, 'GET', '/api/todos', token=False)[0] == 403
    assert request(board, 'GET', '/api/todos', host='evil.test:8765')[0] == 403
    assert request(board, 'GET', '/api/todos')[0] == 200


def test_board_crud_and_folder_actions(config, tmp_path, monkeypatch):
    folder = tmp_path / 'linked'
    folder.mkdir()
    board = Board(config, 8765)
    status, payload = request(board, 'POST', '/api/todos', {'title': '部署'})
    identity = json.loads(payload)['id']
    status, payload = request(board, 'PATCH', f'/api/todos/{identity}', {'folders': [str(folder)]})
    assert status == 200
    snapshot = json.loads(request(board, 'GET', '/api/todos')[1])
    assert snapshot['todos'][0]['folders'] == [str(folder)]
    assert snapshot['folders'][str(folder)]['project'] == 'linked'
    opened = []
    monkeypatch.setattr(todo_server.subprocess, 'run', lambda args, **kwargs: opened.append(args))
    assert request(board, 'POST', '/api/open-folder', {'id': identity, 'index': 0})[0] == 200
    assert opened == [['open', str(folder)]]
    # Only folders already linked to a task can be opened.
    assert request(board, 'POST', '/api/open-folder', {'id': identity, 'index': 1})[0] == 400
    status, payload = request(board, 'PATCH', f'/api/todos/{identity}', {'tag': 'nope'})
    assert status == 400 and '任务标签' in json.loads(payload)['error']
    assert request(board, 'POST', '/api/todos', ['not', 'object'])[0] == 400
    assert request(board, 'POST', '/api/delete', {'ids': [identity]})[0] == 200
    assert read_todos(config) == []


def test_board_move_api(config):
    board = Board(config, 8765)
    parent_id = json.loads(request(board, 'POST', '/api/todos', {'title': '父任务', 'status': 'doing'})[1])['id']
    child_id = json.loads(request(board, 'POST', '/api/todos', {'title': '子任务', 'parent': parent_id, 'status': 'todo'})[1])['id']
    sibling_id = json.loads(request(board, 'POST', '/api/todos', {'title': '其他任务', 'status': 'doing'})[1])['id']

    status, payload = request(board, 'POST', '/api/move', {'id': child_id, 'parent': None, 'before': sibling_id, 'status': 'doing'})
    assert status == 200
    moved = json.loads(payload)
    assert moved['parent'] is None and moved['status'] == 'doing'

    status, _ = request(board, 'POST', '/api/move', {'id': parent_id, 'parent': child_id})
    assert status == 200
    # Moving a parent under its own child must be rejected.
    assert request(board, 'POST', '/api/move', {'id': child_id, 'parent': parent_id})[0] == 400
    assert request(board, 'PATCH', f'/api/todos/{parent_id}', {'parent': None})[0] == 400


def test_cli_add_and_list(config, tmp_path, capsys):
    folder = tmp_path / 'repo'
    folder.mkdir()
    assert main(['--data-dir', str(config.root), 'todo', 'add', '整理文稿', '--tag', 'important',
                 '--folder', str(folder)]) == 0
    capsys.readouterr()
    assert main(['--data-dir', str(config.root), 'todo', 'list']) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed[0]['title'] == '整理文稿' and listed[0]['folders'] == [str(folder.resolve())]


def test_server_exits_when_app_closes_stdin(config, monkeypatch, capsys):
    import io
    monkeypatch.setattr(todo_server.sys, 'stdin', io.StringIO(''))
    assert todo_server.serve(config, open_browser=False, exit_on_stdin_eof=True) == 0
    assert 'http://127.0.0.1:' in capsys.readouterr().out


def test_daily_list_and_render_are_escaped_and_confined(config):
    daily = config.root / 'daily'
    daily.mkdir(exist_ok=True)
    (daily / '2026-11-08.md').write_text('---\ndate: 2026-11-08\n---\n# 日志\n\n- 09:10 [[captures/a.md|参考资料]]\n'
                                         '  备注：保留\n\n<script>alert(1)</script>\n\n[外链](https://example.invalid)\n')
    (daily / '2026-11-09.md').write_text('# 今天\n')
    (daily / 'notes.md').write_text('# 不是日报\n')
    board = Board(config, 8765)
    assert json.loads(request(board, 'GET', '/api/daily')[1]) == {'days': ['2026-11-09', '2026-11-08']}
    status, payload = request(board, 'GET', '/api/daily/2026-11-08')
    html = json.loads(payload)['html']
    assert status == 200 and 'date:' not in html and '📎 参考资料' in html and '[[' not in html
    assert '<br>' in html and '<script>' not in html and 'href="https://example.invalid"' in html
    for bad in ('notes', '..%2Fconfig', '2026-11-07'):
        assert request(board, 'GET', f'/api/daily/{bad}')[0] == 400


def test_daily_restores_flattened_message_markdown():
    from noesis.todo_server import render_daily
    html = render_daily('#### Codex · 09:00 · 《请实现 ⏎ 日志》\n\n'
                        '- 👤 11:47 帮我规划 ⏎ 谢谢\n'
                        '- 🤖 ## 方案 ⏎ ⏎ **先去**。 ⏎ ⏎ | 时间 | 安排 | ⏎ |---|---| ⏎ | 12:30 | 出发 | ⏎ ⏎ - 一 ⏎ - 二\n'
                        '- 🤖 截断 ⏎ ʼʼʼ ⏎ x = 1…\n'
                        '- 👤 11:48 下一条\n')
    assert '⏎' not in html and 'ʼʼʼ' not in html
    assert '<h4>Codex · 09:00 · 《请实现 日志》</h4>' in html
    assert '<h2>方案</h2>' in html and '<strong>先去</strong>' in html and '<td>12:30</td>' in html
    assert '<li>一</li>' in html and '<pre><code>x = 1…' in html
    # A truncated code fence stays inside its own item instead of swallowing the next message.
    assert '<p>👤 11:48 下一条</p>' in html


def test_prefs_persist_in_data_dir_and_reject_unknown_values(config):
    board = Board(config, 8765)
    assert json.loads(request(board, 'GET', '/api/prefs')[1]) == {
        'lang': 'zh', 'view': 'todo', 'folded': ['done'], 'expanded': [], 'widths': {}, 'usage_period': '30d',
        'workbench_notify': True, 'workbench_sound': False, 'workbench_auto_submit': False,
    }
    assert request(board, 'PUT', '/api/prefs', {'lang': 'en', 'folded': [], 'widths': {'title': 320}})[0] == 200
    # A new board (new port after an app restart) still sees the saved choices.
    again = Board(config, 9999)
    saved = json.loads(request(again, 'GET', '/api/prefs')[1])
    assert saved['lang'] == 'en' and saved['widths'] == {'title': 320}
    assert request(board, 'PUT', '/api/prefs', {'folded': ['done', 'done_today']})[0] == 200
    assert json.loads(request(again, 'GET', '/api/prefs')[1])['folded'] == ['done', 'done_today']
    for bad in ({'lang': 'fr'}, {'view': 'admin'}, {'folded': ['archived']}, {'expanded': ['x' * 40]}, {'theme': 'dark'},
                {'widths': {'title': 20}}, {'widths': {'id': 100}}, {'widths': {'tag': 100.5}}, {'widths': []},
                {'usage_period': '90d'}):
        assert request(board, 'PUT', '/api/prefs', bad)[0] == 400
    assert stat.S_IMODE((config.root / 'ui.json').stat().st_mode) == 0o600
