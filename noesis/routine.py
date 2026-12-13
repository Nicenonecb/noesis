"""Daily routine plan (routine.toml) with per-day check-ins (routine-log.json); local only, never sent to a model."""

from datetime import date, datetime, timedelta
import json
import re
import tomllib

from .config import ConfigError
from .files import atomic_write
from .runtime import file_lock

KINDS = ('side', 'work', 'move', 'rest', 'life', 'commute')
DAY_START = 4 * 60  # A routine day runs 04:00 → 28:00, so late nights belong to the day they started.
DAY_END = 28 * 60
TIME = re.compile(r'(\d{1,2}):(\d{2})')
WEEKDAYS = '一二三四五六日'

TEMPLATE = '''# 作息规划：每个 [[day]] 是一类日子，weekdays 用 1–7 表示周一到周日，七天都要覆盖。
# 时间写 HH:MM，凌晨写成 24:30 表示次日 00:30；第一项视为起床，最后一项结束视为熄灯。
# kind 可选：side 副业、work 上班、move 运动、rest 休息、life 生活、commute 通勤。
# check = true 的项目可以在页面上每天打卡。

[[day]]
name = "每天"
weekdays = [1, 2, 3, 4, 5, 6, 7]
note = "起床时间固定，比几点睡更重要。"
blocks = [
  { start = "07:30", end = "08:00", title = "起床", kind = "life", check = true },
  { start = "09:00", end = "18:00", title = "工作", kind = "work" },
  { start = "23:00", end = "23:30", title = "放松准备睡觉", kind = "rest", check = true },
]
'''


def routine_path(config):
    return config.root / 'routine.toml'


def log_path(config):
    return config.root / 'routine-log.json'


def _minutes(value, where):
    match = TIME.fullmatch(value) if isinstance(value, str) else None
    if not match or int(match[2]) >= 60:
        raise ConfigError(f'{where}的时间应写成 HH:MM。')
    minutes = int(match[1]) * 60 + int(match[2])
    if not DAY_START <= minutes <= DAY_END:
        raise ConfigError(f'{where}的时间应在 04:00 到 28:00（次日 04:00）之间。')
    return minutes


def _text(value, where, limit, *, optional=False):
    if value is None and optional:
        return ''
    if not isinstance(value, str) or not value.strip() and not optional or len(value) > limit:
        raise ConfigError(f'{where}应为不超过 {limit} 字的文字。')
    return value.strip()


def _blocks(items, name):
    if not isinstance(items, list) or not items:
        raise ConfigError(f'「{name}」至少需要一项安排。')
    blocks, titles, previous = [], set(), DAY_START
    for number, item in enumerate(items, 1):
        where = f'「{name}」第 {number} 项'
        if not isinstance(item, dict):
            raise ConfigError(f'{where}格式有误。')
        start, end = _minutes(item.get('start'), where), _minutes(item.get('end'), where)
        if end <= start:
            raise ConfigError(f'{where}的结束时间要晚于开始时间。')
        if start < previous:
            raise ConfigError(f'{where}与上一项时间重叠，请按时间先后排列。')
        kind = item.get('kind', 'life')
        if kind not in KINDS:
            raise ConfigError(f'{where}的 kind 只能是 {"、".join(KINDS)}。')
        check = item.get('check', False)
        if type(check) is not bool:
            raise ConfigError(f'{where}的 check 只能是 true 或 false。')
        title = _text(item.get('title'), f'{where}的标题', 40)
        if check and title in titles:
            raise ConfigError(f'{where}：同一天内需要打卡的项目标题不能重复。')
        titles.add(title)
        blocks.append({'start': start, 'end': end, 'title': title, 'kind': kind, 'check': check,
                       'note': _text(item.get('note'), f'{where}的备注', 300, optional=True)})
        previous = end
    return blocks


def parse_routine(text):
    """Validate routine.toml; returns day templates and a map from ISO weekday (1–7) to template index."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f'routine.toml 格式有误：{exc}') from None
    days = data.get('day')
    if not isinstance(days, list) or not days or not all(isinstance(day, dict) for day in days):
        raise ConfigError('routine.toml 至少需要一个 [[day]]。')
    templates, by_weekday = [], {}
    for day in days:
        name = _text(day.get('name'), '[[day]] 的 name ', 20)
        weekdays = day.get('weekdays')
        if not isinstance(weekdays, list) or not weekdays or any(type(w) is not int or not 1 <= w <= 7 for w in weekdays):
            raise ConfigError(f'「{name}」的 weekdays 应是 1–7 的列表。')
        for weekday in weekdays:
            if weekday in by_weekday:
                raise ConfigError(f'周{WEEKDAYS[weekday - 1]}被安排了两次。')
            by_weekday[weekday] = len(templates)
        templates.append({'name': name, 'note': _text(day.get('note'), f'「{name}」的 note ', 300, optional=True),
                          'blocks': _blocks(day.get('blocks'), name)})
    missing = [f'周{WEEKDAYS[w - 1]}' for w in range(1, 8) if w not in by_weekday]
    if missing:
        raise ConfigError(f'{"、".join(missing)}还没有安排。')
    return templates, by_weekday


def routine_today(config):
    """Before 04:00 still counts as the previous day."""
    return (datetime.now(config.timezone) - timedelta(minutes=DAY_START)).date()


def _log(config):
    path = log_path(config)
    return json.loads(path.read_text()) if path.is_file() else {}


def read_routine(config, anchor=None):
    """Templates plus the Monday-to-Sunday week around `anchor` with planned sleep and check-ins per day."""
    path = routine_path(config)
    if not path.is_file():
        return {'exists': False}
    today = routine_today(config)
    try:
        templates, by_weekday = parse_routine(path.read_text())
    except ConfigError as exc:
        return {'exists': True, 'error': str(exc)}
    monday = (anchor or today) - timedelta(days=(anchor or today).weekday())
    log = _log(config)
    days = []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        template = templates[by_weekday[day.isoweekday()]]
        following = templates[by_weekday[(day + timedelta(days=1)).isoweekday()]]
        checkable = {block['title'] for block in template['blocks'] if block['check']}
        days.append({'date': day.isoformat(), 'template': by_weekday[day.isoweekday()],
                     'sleep': 24 * 60 + following['blocks'][0]['start'] - template['blocks'][-1]['end'],
                     'checked': [title for title in log.get(day.isoformat(), []) if title in checkable]})
    return {'exists': True, 'today': today.isoformat(), 'today_template': by_weekday[today.isoweekday()],
            'day_start': DAY_START, 'templates': templates, 'days': days}


def check_routine(config, *, day, title, done):
    """Record or clear one check-in; only checkable blocks on days up to today."""
    if not isinstance(day, str) or not isinstance(title, str) or type(done) is not bool:
        raise ConfigError('请求格式无效。')
    target = date.fromisoformat(day)
    with file_lock(config.root / 'run/routine.lock'):
        if not routine_path(config).is_file():
            raise ConfigError('作息文件不存在，请先创建。')
        templates, by_weekday = parse_routine(routine_path(config).read_text())
        if target > routine_today(config):
            raise ConfigError('还没到这一天，不能打卡。')
        if title not in {block['title'] for block in templates[by_weekday[target.isoweekday()]]['blocks'] if block['check']}:
            raise ConfigError('这一项不需要打卡，请刷新后再试。')
        log = _log(config)
        items = [item for item in log.get(day, []) if item != title] + ([title] if done else [])
        if items:
            log[day] = items
        else:
            log.pop(day, None)
        atomic_write(log_path(config), json.dumps(log, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
    return read_routine(config, target)


def create_routine(config):
    """Write a starter plan once; never overwrites an existing routine."""
    with file_lock(config.root / 'run/routine.lock'):
        if not routine_path(config).exists():
            atomic_write(routine_path(config), TEMPLATE)
    return read_routine(config)
