"""Unified AI workbench registry, local tool discovery, ack state and official hook helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess

from .config import ConfigError
from .files import atomic_write
from .runtime import file_lock


@dataclass(frozen=True)
class ToolSpec:
    id: str
    name_zh: str
    name_en: str
    short: str
    shortcut: str
    bundle_ids: tuple[str, ...]
    app_names: tuple[str, ...]
    cli_config_key: str
    cli_candidates: tuple[str, ...]
    accent: str


TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        id='antigravity',
        name_zh='反重力',
        name_en='Antigravity',
        short='AG',
        shortcut='1',
        bundle_ids=('com.google.antigravity',),
        app_names=('Antigravity',),
        cli_config_key='antigravity_cli',
        cli_candidates=('agy',),
        accent='#3370ff',
    ),
    ToolSpec(
        id='codex',
        name_zh='Codex',
        name_en='Codex',
        short='CX',
        shortcut='2',
        bundle_ids=('com.openai.codex',),
        app_names=('ChatGPT', 'Codex'),
        cli_config_key='codex_cli',
        cli_candidates=(
            '/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex',
            'codex',
        ),
        accent='#10a37f',
    ),
    ToolSpec(
        id='claude_code',
        name_zh='CC',
        name_en='Claude Code',
        short='CC',
        shortcut='3',
        bundle_ids=('com.anthropic.claudefordesktop',),
        app_names=('Claude',),
        cli_config_key='claude_cli',
        cli_candidates=('claude',),
        accent='#d97757',
    ),
    ToolSpec(
        id='dsh',
        name_zh='DSH',
        name_en='DSH',
        short='DS',
        shortcut='4',
        bundle_ids=('com.deepseek.dsh',),
        app_names=('DeepSeek Harness',),
        cli_config_key='dsh_cli',
        cli_candidates=('dsh',),
        accent='#4d6bfe',
    ),
)

TOOL_MAP: dict[str, ToolSpec] = {tool.id: tool for tool in TOOLS}
TOOL_IDS: tuple[str, ...] = tuple(tool.id for tool in TOOLS)

_CLI_CACHE: dict[tuple[str, str], str | None] = {}
_APP_CACHE: dict[str, str | None] = {}


def require_tool(tool_id: str) -> ToolSpec:
    tool = TOOL_MAP.get(tool_id)
    if tool is None:
        raise ConfigError(f'未知工作台工具：{tool_id}')
    return tool


def _is_runnable_cli(executable: str) -> bool:
    """Confirm the candidate is executable and does not fail immediately on missing wrapper deps."""
    path = Path(executable)
    if not path.is_file() or not os.access(path, os.X_OK):
        return False
    # Global npm codex wrapper may exist while missing its platform binary; probe --version once.
    if path.name == 'codex' and 'node_modules' in str(path.resolve()):
        try:
            probe = subprocess.run([str(path), '--version'], capture_output=True, timeout=5)
            return probe.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    return True


def resolve_cli(config, tool_id: str, *, use_cache: bool = True) -> str | None:
    """Resolve an official local CLI binary for the given workbench tool."""
    tool = require_tool(tool_id)
    override = (config.values.get('workbench', {}).get(tool.cli_config_key) or '').strip()
    cache_key = (tool_id, override)
    if use_cache and cache_key in _CLI_CACHE:
        return _CLI_CACHE[cache_key]

    candidates: list[str] = []
    if override:
        candidates.append(str(Path(override).expanduser()))
    else:
        for item in tool.cli_candidates:
            if '/' in item:
                candidates.append(item)
            else:
                found = shutil.which(item)
                if found:
                    candidates.append(found)
                for extra_dir in ('~/.local/bin', '~/.npm-global/bin', '/opt/homebrew/bin', '/usr/local/bin'):
                    extra = Path(extra_dir).expanduser() / item
                    if extra.is_file():
                        candidates.append(str(extra))

    resolved = None
    seen: set[str] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if _is_runnable_cli(candidate):
            resolved = candidate
            break
    if use_cache:
        _CLI_CACHE[cache_key] = resolved
    return resolved


def find_installed_app(tool_id: str, *, use_cache: bool = True) -> str | None:
    """Locate the installed macOS .app bundle path for a workbench tool without launching it."""
    tool = require_tool(tool_id)
    if use_cache and tool_id in _APP_CACHE:
        return _APP_CACHE[tool_id]

    found = None
    roots = (Path('/Applications'), Path.home() / 'Applications')
    for root in roots:
        if not root.is_dir():
            continue
        for name in tool.app_names:
            candidate = root / f'{name}.app'
            if candidate.is_dir():
                found = str(candidate)
                break
        if found:
            break
        try:
            for bundle in root.glob('*.app'):
                plist_path = bundle / 'Contents/Info.plist'
                if not plist_path.is_file():
                    continue
                try:
                    info = plistlib.loads(plist_path.read_bytes())
                except (OSError, plistlib.InvalidFileException, ValueError):
                    continue
                if info.get('CFBundleIdentifier') in tool.bundle_ids:
                    found = str(bundle)
                    break
        except OSError:
            continue
        if found:
            break

    if use_cache:
        _APP_CACHE[tool_id] = found
    return found


def ack_path(config) -> Path:
    return config.root / 'run/workbench-ack.json'


def read_acks(config) -> dict[str, str]:
    path = ack_path(config)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in TOOL_MAP and isinstance(v, str)}


def ack_tool(config, tool_id: str, timestamp: str | None = None) -> dict[str, str]:
    """Mark a tool's completed status as read so its tab badge clears."""
    require_tool(tool_id)
    stamp = timestamp or datetime.now(timezone.utc).isoformat(timespec='seconds')
    with file_lock(config.root / 'run/workbench-ack.lock'):
        acks = read_acks(config)
        acks[tool_id] = stamp
        atomic_write(ack_path(config), json.dumps(acks, ensure_ascii=False, indent=2) + '\n')
    return acks


def tool_descriptor(config, tool: ToolSpec) -> dict:
    cli_path = resolve_cli(config, tool.id)
    app_path = find_installed_app(tool.id)
    return {
        'id': tool.id,
        'name_zh': tool.name_zh,
        'name_en': tool.name_en,
        'short': tool.short,
        'shortcut': tool.shortcut,
        'bundle_ids': list(tool.bundle_ids),
        'app_names': list(tool.app_names),
        'accent': tool.accent,
        'app_installed': bool(app_path),
        'app_path': app_path,
        'cli_available': bool(cli_path),
        'cli_path': cli_path,
    }


def hook_snippets(config) -> dict[str, str]:
    """Generate copy-pasteable official hook snippets that write status via the local CLI."""
    exe = str(config.root / 'bin/noesis')
    claude_hooks = {
        'hooks': {
            'UserPromptSubmit': [
                {'hooks': [{'type': 'command', 'command': f'"{exe}" workbench-hook claude_code running'}]}
            ],
            'Notification': [
                {'hooks': [{'type': 'command', 'command': f'"{exe}" workbench-hook claude_code waiting'}]}
            ],
            'Stop': [
                {'hooks': [{'type': 'command', 'command': f'"{exe}" workbench-hook claude_code done'}]}
            ],
        }
    }
    codex_notify = f'notify = ["{exe}", "workbench-hook", "codex", "done"]'
    return {
        'claude_code': json.dumps(claude_hooks, ensure_ascii=False, indent=2),
        'codex': codex_notify,
    }
