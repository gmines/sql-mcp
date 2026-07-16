import os
from pathlib import Path
import pyodbc
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

CONN_STR = os.environ["MSSQL_CONN"]
MAX_ROWS = 500
QUERY_TIMEOUT = 30  # seconds

SCHEMA_CONTEXT_PATH = Path(__file__).parent / "schema-context.md"

mcp = FastMCP(
    "sql",
    instructions=(
        "Before writing any SQL query, read the resource at schema://context. "
        "It describes the key tables, column meanings, date formats, and common join patterns. "
        "Use list_tables and describe_table only for tables not covered there."
    ),
)


def _connect() -> pyodbc.Connection:
    conn = pyodbc.connect(CONN_STR, timeout=QUERY_TIMEOUT)
    conn.timeout = QUERY_TIMEOUT
    return conn


def _rows_to_markdown(columns: list[str], rows: list[tuple]) -> str:
    header = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    body = "\n".join(
        "| " + " | ".join(str(v) if v is not None else "NULL" for v in row) + " |"
        for row in rows
    )
    return "\n".join([header, sep, body]) if body else "\n".join([header, sep])


@mcp.resource("schema://context")
def schema_context() -> str:
    """
    Database schema overview: table descriptions, key columns, date formats, and
    common join patterns. Read this before generating any SQL query.
    """
    if not SCHEMA_CONTEXT_PATH.exists():
        return "No schema-context.md found. Use list_tables and describe_table to explore the schema."
    return SCHEMA_CONTEXT_PATH.read_text()


@mcp.tool()
def list_tables() -> str:
    """List all user tables in the database, grouped by schema."""
    sql = """
        SELECT TABLE_SCHEMA, TABLE_NAME
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_TYPE = 'BASE TABLE'
        ORDER BY TABLE_SCHEMA, TABLE_NAME
    """
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(sql)
        rows = cursor.fetchall()

    if not rows:
        return "No tables found."

    grouped: dict[str, list[str]] = {}
    for schema, table in rows:
        grouped.setdefault(schema, []).append(table)

    lines = []
    for schema, tables in grouped.items():
        lines.append(f"**{schema}**")
        lines.extend(f"  - {t}" for t in tables)
    return "\n".join(lines)


@mcp.tool()
def describe_table(schema: str, table: str) -> str:
    """
    Return column definitions and a few sample rows for a table.

    Args:
        schema: The schema name (e.g. 'dbo').
        table:  The table name.
    """
    col_sql = """
        SELECT COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH,
               IS_NULLABLE, COLUMN_DEFAULT
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?
        ORDER BY ORDINAL_POSITION
    """
    sample_sql = f"SELECT TOP 3 * FROM [{schema}].[{table}]"

    with _connect() as conn:
        cursor = conn.cursor()

        cursor.execute(col_sql, schema, table)
        col_rows = cursor.fetchall()
        if not col_rows:
            return f"Table [{schema}].[{table}] not found or has no columns."

        col_lines = ["**Columns:**", "| Column | Type | Nullable | Default |", "| --- | --- | --- | --- |"]
        for name, dtype, max_len, nullable, default in col_rows:
            type_str = f"{dtype}({max_len})" if max_len else dtype
            col_lines.append(f"| {name} | {type_str} | {nullable} | {default or ''} |")

        cursor.execute(sample_sql)
        sample_cols = [d[0] for d in cursor.description]
        sample_rows = cursor.fetchall()

    sample_section = "\n**Sample rows (up to 3):**\n" + _rows_to_markdown(sample_cols, sample_rows)
    return "\n".join(col_lines) + sample_section


@mcp.tool()
def run_query(sql: str) -> str:
    """
    Execute a read-only SQL query and return results as a Markdown table.
    Results are capped at 500 rows.

    Args:
        sql: A SELECT statement to execute.
    """
    normalized = sql.strip().upper()
    if not normalized.startswith("SELECT"):
        return "Error: only SELECT statements are permitted."

    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(sql)
        columns = [d[0] for d in cursor.description]
        rows = cursor.fetchmany(MAX_ROWS + 1)

    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]

    result = _rows_to_markdown(columns, rows)
    if truncated:
        result += f"\n\n_Results truncated to {MAX_ROWS} rows._"
    return result


if __name__ == "__main__":
    mcp.run()
