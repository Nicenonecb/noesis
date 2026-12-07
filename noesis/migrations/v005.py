"""Per-call AI model and token usage ledger."""

STATEMENTS = (
    '''CREATE TABLE IF NOT EXISTS token_usage (
        id TEXT PRIMARY KEY NOT NULL,
        source TEXT NOT NULL CHECK(source IN ('claude_code','codex','dsh','noesis')),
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
    'CREATE INDEX IF NOT EXISTS idx_token_usage_ts ON token_usage(ts)',
    'CREATE INDEX IF NOT EXISTS idx_token_usage_model_ts ON token_usage(model, ts)',
    'CREATE INDEX IF NOT EXISTS idx_token_usage_source_ts ON token_usage(source, ts)',
)


def apply(conn):
    for sql in STATEMENTS:
        conn.execute(sql)
