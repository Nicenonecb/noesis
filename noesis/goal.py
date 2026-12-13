"""Life goal kept as Markdown in the data dir (goal.md) with a revision log; local only, never sent to a model."""

from datetime import date, datetime
from difflib import SequenceMatcher
import hashlib
import json
import os
import re

from .config import ConfigError
from .files import atomic_write
from .render.markdown import render_markdown
from .runtime import file_lock

FRONT = re.compile(r'\A---\n(?P<body>.*?)\n---\n?', re.S)
FIELD = re.compile(r'^(?P<key>[a-z_]+):[ \t]*(?P<value>.*?)[ \t]*$', re.M)
TASK = re.compile(r'^(?P<lead>[ \t>]*(?:[-*+]|\d+[.)])[ \t]+\[)(?P<mark>[ xX])(?=\][ \t])')
FENCE = re.compile(r'^[ \t>]*(```|~~~)')
HEADING = re.compile(r'^##[ \t]+(?P<title>.+?)[ \t#]*$')
CHECKBOX = '<input class="task-list-item-checkbox"'
MAX_CHANGES = 60

TEMPLATE = '''---
title: 我的人生
motto: 一句话提醒自己为什么出发。
stage: 写下当前阶段的目标
start: {today}
deadline: {next_year}-01-01
---

## 人生方向

用几句话写清楚：你想过怎样的一生。

## 阶段检查点

- [ ] 第一个检查点
- [ ] 第二个检查点

## 达成条件

- [ ] 满足这一条才算达成

## 决策记录

每次改计划，在这里新增一条：日期、改了什么、为什么。文件的每次改动另会自动记入修订记录。

### {today} · 立下目标

- **决定**：
- **原因**：
'''


def goal_path(config):
    return config.root / 'goal.md'


def history_path(config):
    return config.root / 'goal-history.jsonl'


def _version(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]


def _date(value):
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _tasks(lines):
    """Map each task-list line outside code fences to its section; the order matches rendered checkboxes."""
    tasks, sections, fenced = [], [], False
    for number, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        heading = HEADING.match(line)
        if heading:
            sections.append({'title': heading['title'], 'done': 0, 'total': 0})
            continue
        task = TASK.match(line)
        if task:
            done = task['mark'] != ' '
            tasks.append({'line': number, 'done': done})
            if sections:
                sections[-1]['total'] += 1
                sections[-1]['done'] += done
    return tasks, [section for section in sections if section['total']]


def read_goal(config):
    """Return front-matter fields, per-section progress, countdown and rendered body for the goal view."""
    path = goal_path(config)
    if not path.is_file():
        return {'exists': False}
    text = path.read_text()
    front = FRONT.match(text)
    fields = {match['key']: match['value'] for match in FIELD.finditer(front['body'])} if front else {}
    offset = front.group(0).count('\n') if front else 0
    body = text[front.end():] if front else text
    tasks, sections = _tasks(body.split('\n'))
    html = render_markdown(body, 'goal')
    # Clicks map checkboxes to source lines by order; if the counts disagree, show the page read-only.
    interactive = html.count(CHECKBOX) == len(tasks)
    today = datetime.now(config.timezone).date()
    start, deadline = _date(fields.get('start')), _date(fields.get('deadline'))
    return {
        'exists': True, 'version': _version(text), 'html': html, 'today': today.isoformat(),
        'title': fields.get('title', ''), 'motto': fields.get('motto', ''), 'stage': fields.get('stage', ''),
        'start': start and start.isoformat(), 'deadline': deadline and deadline.isoformat(),
        'days_left': (deadline - today).days if deadline else None,
        'elapsed': round(min(1, max(0, (today - start).days / (deadline - start).days)), 4)
        if start and deadline and deadline > start else None,
        'done': sum(task['done'] for task in tasks), 'total': len(tasks), 'sections': sections,
        'tasks': [task['line'] + offset for task in tasks] if interactive else [],
    }


def _split_task(line):
    task = TASK.match(line)
    return (task['lead'] + line[task.end():], task['mark'] != ' ', line[task.end() + 1:].strip()) if task else None


def _changes(old, new):
    """Line-level changes; a checkbox flip on an otherwise identical line reads as done/undone."""
    before, after = old.split('\n'), new.split('\n')
    result = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if op == 'equal':
            continue
        removed, added = before[i1:i2], after[j1:j2]
        if op == 'replace' and len(removed) == len(added):
            pairs, removed, added = list(zip(removed, added)), [], []
            for gone, came in pairs:
                old_task, new_task = _split_task(gone), _split_task(came)
                if old_task and new_task and old_task[0] == new_task[0]:
                    result.append({'kind': 'done' if new_task[1] else 'undone', 'text': new_task[2]})
                else:
                    removed.append(gone)
                    added.append(came)
        result += [{'kind': 'del', 'text': line.strip()} for line in removed if line.strip()]
        result += [{'kind': 'add', 'text': line.strip()} for line in added if line.strip()]
    return result


def _history(config):
    path = history_path(config)
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text().splitlines():
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return entries


def _track(config, text, source):
    """Append a revision when goal.md differs from the last one recorded; the caller holds goal.lock."""
    entries = _history(config)
    last = entries[-1] if entries else None
    if last and last.get('version') == _version(text):
        return
    entry = {'ts': datetime.now(config.timezone).isoformat(timespec='seconds'), 'source': source if last else 'first',
             'version': _version(text), 'changes': _changes(last['text'], text) if last else [], 'text': text}
    fd = os.open(history_path(config), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as output:
        output.write(json.dumps(entry, ensure_ascii=False) + '\n')


def read_history(config):
    """Revisions newest first, without snapshots; the full text of each stays in goal-history.jsonl for review."""
    return [{'ts': entry['ts'], 'source': entry['source'], 'changes': entry['changes'][:MAX_CHANGES],
             'more': max(0, len(entry['changes']) - MAX_CHANGES)} for entry in reversed(_history(config))]


def load_goal(config):
    """Record edits made outside the page (Obsidian, editor, agents), then return the goal with its history."""
    with file_lock(config.root / 'run/goal.lock'):
        if goal_path(config).is_file():
            _track(config, goal_path(config).read_text(), 'edit')
    return read_goal(config) | {'history': read_history(config)}


def check_goal(config, *, line, done, version):
    """Tick or untick one checkbox line; refuses if goal.md changed since the page loaded it."""
    if type(line) is not int or type(done) is not bool or not isinstance(version, str):
        raise ConfigError('请求格式无效。')
    with file_lock(config.root / 'run/goal.lock'):
        path = goal_path(config)
        if not path.is_file():
            raise ConfigError('目标文件不存在，请刷新后再试。')
        text = path.read_text()
        if version != _version(text):
            raise ConfigError('目标文件已在别处修改，已为你刷新。')
        lines = text.split('\n')
        if line not in read_goal(config)['tasks']:
            raise ConfigError('这一行不是可勾选的检查项。')
        task = TASK.match(lines[line])
        lines[line] = task['lead'] + ('x' if done else ' ') + lines[line][task.end():]
        atomic_write(path, '\n'.join(lines))
        _track(config, '\n'.join(lines), 'check')
    return read_goal(config) | {'history': read_history(config)}


def create_goal(config):
    """Write a blank template once; never overwrites an existing goal file."""
    with file_lock(config.root / 'run/goal.lock'):
        path = goal_path(config)
        if not path.exists():
            today = datetime.now(config.timezone).date()
            atomic_write(path, TEMPLATE.format(today=today.isoformat(), next_year=today.year + 1))
            _track(config, path.read_text(), 'create')
    return read_goal(config) | {'history': read_history(config)}
