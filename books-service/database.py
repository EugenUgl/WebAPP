"""Строка подключения booksdb.

Свой разбор, без пакета shared-auth: тот тянет Flask-Security.
Сначала DATABASE_URL, затем ConnectionStrings__booksdb.
"""

import os
from urllib.parse import quote_plus

DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres:postgres@postgres:5432/booksdb"


def _normalize_pg_uri(uri: str) -> str:
    """Приводит схему URI PostgreSQL к драйверу psycopg (v3)."""
    if uri.startswith("postgres://"):
        return "postgresql+psycopg://" + uri[len("postgres://") :]
    if uri.startswith("postgresql://"):
        return "postgresql+psycopg://" + uri[len("postgresql://") :]
    return uri


def _parse_adonet_connection_string(conn_str: str) -> dict[str, str]:
    """Разбирает строку подключения формата ADO.NET (Key=Value;...) без учёта регистра ключей."""
    params: dict[str, str] = {}
    i = 0
    length = len(conn_str)

    while i < length:
        while i < length and conn_str[i] in " \t\r\n;":
            i += 1
        if i >= length:
            break

        eq_pos = conn_str.find("=", i)
        if eq_pos == -1:
            break

        key = conn_str[i:eq_pos].strip().lower()
        i = eq_pos + 1

        while i < length and conn_str[i] in " \t":
            i += 1

        if i < length and conn_str[i] in ('"', "'"):
            quote_char = conn_str[i]
            i += 1
            buf: list[str] = []
            while i < length:
                if conn_str[i] == quote_char:
                    if i + 1 < length and conn_str[i + 1] == quote_char:
                        buf.append(quote_char)
                        i += 2
                        continue
                    i += 1
                    break
                buf.append(conn_str[i])
                i += 1
            value = "".join(buf)
            while i < length and conn_str[i] != ";":
                i += 1
        else:
            semi_pos = conn_str.find(";", i)
            if semi_pos == -1:
                value = conn_str[i:].strip()
                i = length
            else:
                value = conn_str[i:semi_pos].strip()
                i = semi_pos + 1

        if key:
            params[key] = value

    return params


def build_database_uri() -> str:
    """Формирует SQLALCHEMY_DATABASE_URI по приоритету окружения.

    Приоритет источников:
      1. DATABASE_URL — явный URI (Docker Compose, локальный запуск, тесты).
      2. ConnectionStrings__booksdb — строка подключения ADO.NET от .NET Aspire
         через WithReference(booksdb).
      3. Значение по умолчанию для Docker Compose.
    """
    explicit_url = os.environ.get("DATABASE_URL")
    if explicit_url:
        return _normalize_pg_uri(explicit_url.strip())

    aspire_conn = os.environ.get("ConnectionStrings__booksdb")
    if aspire_conn:
        aspire_conn = aspire_conn.strip()
        if "://" in aspire_conn and ";" not in aspire_conn.split("://", 1)[0]:
            return _normalize_pg_uri(aspire_conn)

        params = _parse_adonet_connection_string(aspire_conn)
        host = (
            params.get("host")
            or params.get("server")
            or params.get("data source")
            or "postgres"
        )
        port = params.get("port") or "5432"
        user = (
            params.get("username")
            or params.get("user id")
            or params.get("userid")
            or params.get("uid")
            or params.get("user")
            or "postgres"
        )
        password = params.get("password") or params.get("pwd") or ""
        database = (
            params.get("database")
            or params.get("initial catalog")
            or "booksdb"
        )

        if ":" in host and not host.startswith("["):
            host = f"[{host}]"

        return (
            f"postgresql+psycopg://{quote_plus(user)}:{quote_plus(password)}"
            f"@{host}:{port}/{quote_plus(database)}"
        )

    return DEFAULT_DATABASE_URL
