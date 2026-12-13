from datetime import date, datetime, timedelta
import json
import stat

import pytest

from noesis import routine, todo_server
from noesis.config import ConfigError, initialize
from noesis.routine import check_routine, create_routine, log_path, parse_routine, read_routine, routine_path
from noesis.todo_server import Board

PLAN = '''
[[day]]
name = "工作日"
weekdays = [1, 2, 3, 4, 5]
note = "固定起床"
blocks = [
  { start = "07:30", end = "08:50", title = "晨间写作", kind = "side", check = true },
  { start = "10:00", end = "22:45", title = "上班", kind = "work" },
  { start = "23:30", end = "24:30", title = "睡前放松", kind = "rest", check = true },
]

[[day]]
name = "周末"
weekdays = [6, 7]
blocks = [
  { start = "09:00", end = "12:00", title = "爬山", kind = "move", check = true, note = "宝石山" },
  { start = "23:00", end = "23:30", title = "睡前放松", kind = "rest" },
]
'''


@pytest.fixture
def config(tmp_path):
    return initialize(tmp_path / 'data')


def freeze(monkeypatch, config, moment):
    monkeypatch.setattr(routine, 'routine_today', lambda _: (moment - timedelta(hours=4)).date())


def request(board, method, path, body=None):
    headers = {'Host': f'127.0.0.1:{board.port}', 'X-Noesis-Token': board.token}
    status, _, payload = board.dispatch(method, path, headers, b'' if body is None else json.dumps(body).encode())
    return status, json.loads(payload)


def test_parse_converts_times_and_maps_weekdays():
    templates, by_weekday = parse_routine(PLAN)
    assert by_weekday == {1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 1, 7: 1}
    assert templates[0]['blocks'][0] == {'start': 450, 'end': 530, 'title': '晨间写作', 'kind': 'side', 'check': True, 'note': ''}
    assert templates[0]['blocks'][-1]['end'] == 24 * 60 + 30


@pytest.mark.parametrize('broken, message', [
    ('day = 1', '至少需要'),
    ('day = [1]', '至少需要'),
    (PLAN.replace('weekdays = [6, 7]', 'weekdays = [6]'), '周日还没有安排'),
    (PLAN.replace('weekdays = [6, 7]', 'weekdays = [5, 6, 7]'), '周五被安排了两次'),
    (PLAN.replace('"08:50"', '"07:00"'), '结束时间要晚于'),
    (PLAN.replace('"10:00"', '"08:00"'), '重叠'),
    (PLAN.replace('"24:30"', '"29:00"'), '28:00'),
    (PLAN.replace('"07:30"', '"7.30"'), 'HH:MM'),
    (PLAN.replace('kind = "work"', 'kind = "nap"'), 'kind'),
    (PLAN.replace('title = "上班", kind = "work"', 'title = "晨间写作", kind = "work", check = true'), '不能重复'),
    ('[[day', '格式有误'),
])
def test_parse_rejects_invalid_plans(broken, message):
    with pytest.raises(ConfigError, match=message):
        parse_routine(broken)


def test_routine_day_rolls_over_at_four():
    class Fixed(datetime):
        moment = None

        @classmethod
        def now(cls, tz=None):
            return cls.moment

    class Config:
        timezone = None
    original = routine.datetime
    routine.datetime = Fixed
    try:
        Fixed.moment = datetime(2026, 12, 15, 3, 59)
        assert routine.routine_today(Config) == date(2026, 12, 14)
        Fixed.moment = datetime(2026, 12, 15, 4, 0)
        assert routine.routine_today(Config) == date(2026, 12, 15)
    finally:
        routine.datetime = original


def test_week_sleep_and_check_ins(config, monkeypatch):
    assert read_routine(config) == {'exists': False}
    routine_path(config).write_text(PLAN)
    freeze(monkeypatch, config, datetime(2026, 12, 16, 1, 0))  # Wednesday 01:00 still counts as Tuesday.
    week = read_routine(config)
    assert week['today'] == '2026-12-15' and week['today_template'] == 0
    assert [day['date'] for day in week['days']] == [f'2026-12-{n}' for n in range(14, 21)]
    sleeps = [day['sleep'] for day in week['days']]
    assert sleeps == [7 * 60] * 4 + [8 * 60 + 30, 9 * 60 + 30, 8 * 60]  # Fri→Sat 09:00, Sun→Mon 07:30.

    updated = check_routine(config, day='2026-12-15', title='晨间写作', done=True)
    assert updated['days'][1]['checked'] == ['晨间写作']
    assert stat.S_IMODE(log_path(config).stat().st_mode) == 0o600
    assert check_routine(config, day='2026-12-15', title='晨间写作', done=False)['days'][1]['checked'] == []
    assert json.loads(log_path(config).read_text()) == {}
    for bad in ({'day': '2026-12-16', 'title': '晨间写作'}, {'day': '2026-12-15', 'title': '上班'},
                {'day': '2026-12-13', 'title': '睡前放松'}):
        with pytest.raises(ConfigError):
            check_routine(config, done=True, **bad)
    check_routine(config, day='2026-12-13', title='爬山', done=True)
    assert read_routine(config, date(2026, 12, 13))['days'][6]['checked'] == ['爬山']


def test_broken_file_is_reported_not_raised(config):
    routine_path(config).write_text('[[day]]\nname = "x"\n')
    assert read_routine(config)['error'].startswith('「x」的 weekdays')


def test_routine_api_create_check_open_and_pref(config, monkeypatch):
    board = Board(config, 8765)
    assert request(board, 'POST', '/api/routine/open')[0] == 400
    created = request(board, 'POST', '/api/routine/create')[1]
    assert created['exists'] and len(created['days']) == 7
    routine_path(config).write_text(PLAN)
    assert request(board, 'POST', '/api/routine/create')[1]['templates'][0]['name'] == '工作日'
    freeze(monkeypatch, config, datetime(2026, 12, 15, 9, 0))
    status, week = request(board, 'GET', '/api/routine?date=2026-12-01')
    assert status == 200 and week['days'][0]['date'] == '2026-11-30'
    assert request(board, 'GET', '/api/routine?date=bad')[0] == 400
    status, result = request(board, 'POST', '/api/routine/check', {'date': '2026-12-15', 'title': '晨间写作', 'done': True})
    assert status == 200 and result['days'][1]['checked'] == ['晨间写作']
    assert request(board, 'POST', '/api/routine/check', {'date': '2026-12-15', 'title': '晨间写作', 'done': 1})[0] == 400
    opened = []
    monkeypatch.setattr(todo_server.subprocess, 'run', lambda args, **kwargs: opened.append(args))
    assert request(board, 'POST', '/api/routine/open')[1] == {'status': 'opened'}
    assert opened == [['open', '-t', str(routine_path(config))]]
    assert request(board, 'PUT', '/api/prefs', {'view': 'routine'})[0] == 200
