"""Expand token_usage sources for Antigravity and Magpie and reset v005 usage cursors."""

STATEMENTS = (
    '''CREATE TABLE token_usage_v6 (
        id TEXT PRIMARY KEY NOT NULL,
        source TEXT NOT NULL CHECK(source IN ('claude_code','codex','dsh','antigravity','magpie','noesis')),
        usage_id TEXT NOT NULL,
        ts TEXT NOT NULL,
        model TEXT NOT NULL,
        session_id TEXT,
        project TEXT,
        input_tokens INTEGER NOT NULL DEFAULT 0 CHECK(input_tokens >= 0),
        output_tokens INTEGER NOT NULL DEFAULT 0 CHECK(output_tokens >= 0),
        cache_read_tokens INTEGER NOT NULL DEFAULT 0 CHECK(cache_read_tokens >= 0),
        cache_write_tokens INTEGER NOT NULL DEFAULT 0 CHECK(cache_write_tokens >= 0),
        reasoning_tokens INTEGER NOT NULL DEFAULT 0 CHECK(reasoning_tokens >= 0),
        total_tokens INTEGER NOT NULL DEFAULT 0 CHECK(total_tokens >= 0),
        UNIQUE(source, usage_id)
    )''',
    '''INSERT INTO token_usage_v6
       SELECT id, source, usage_id, ts, model, session_id, project,
              input_tokens, output_tokens, cache_read_tokens,
              cache_write_tokens, reasoning_tokens, total_tokens
       FROM token_usage WHERE source = 'noesis' ''',
    'DROP TABLE token_usage',
    'ALTER TABLE token_usage_v6 RENAME TO token_usage',
    'CREATE INDEX IF NOT EXISTS idx_token_usage_ts ON token_usage(ts)',
    'CREATE INDEX IF NOT EXISTS idx_token_usage_model_ts ON token_usage(model, ts)',
    'CREATE INDEX IF NOT EXISTS idx_token_usage_source_ts ON token_usage(source, ts)',
    "DELETE FROM cursors WHERE source = 'token_usage'",
)


def apply(conn):
    for sql in STATEMENTS:
        conn.execute(sql)
