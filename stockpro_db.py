"""PostgreSQL storage for one StockPro deployment. No password or URL logging."""
from contextlib import contextmanager
import threading

import certifi
import psycopg
from psycopg.types.json import Jsonb


class StorageUnavailable(Exception):
    pass


class Conflict(Exception):
    pass


class Portfolio(dict):
    def __init__(self, values, revision):
        super().__init__(values)
        self.revision = revision


class AccountStore:
    def __init__(self, url):
        self._url = url
        self._slots = threading.BoundedSemaphore(4)
        with self.connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS stockpro_accounts (
                    email TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    portfolio JSONB NOT NULL DEFAULT
                        '{"trades":{},"watchlist":{},"notes":{}}'::jsonb,
                    revision BIGINT NOT NULL DEFAULT 0
                )
            """)

    @contextmanager
    def connection(self):
        try:
            with self._slots, psycopg.connect(
                self._url, sslmode="verify-full", sslrootcert=certifi.where(),
                channel_binding="require", connect_timeout=12, prepare_threshold=None
            ) as conn:
                yield conn
        except (psycopg.Error, ValueError):
            raise StorageUnavailable("Account database unavailable") from None

    def register(self, email, name, password_hash):
        with self.connection() as db:
            return db.execute("""
                INSERT INTO stockpro_accounts (email, display_name, password_hash)
                VALUES (%s, %s, %s) ON CONFLICT (email) DO NOTHING
            """, (email, name, password_hash)).rowcount == 1

    def account(self, email):
        with self.connection() as db:
            row = db.execute("""
                SELECT display_name, password_hash FROM stockpro_accounts WHERE email=%s
            """, (email,)).fetchone()
        return dict(name=row[0], password=row[1]) if row else None

    def load(self, email):
        with self.connection() as db:
            row = db.execute("""
                SELECT portfolio, revision FROM stockpro_accounts WHERE email=%s
            """, (email,)).fetchone()
        if not row:
            raise StorageUnavailable("Account unavailable")
        return Portfolio(*row)

    def save(self, email, data):
        with self.connection() as db:
            saved = db.execute("""
                UPDATE stockpro_accounts SET portfolio=%s, revision=revision+1
                WHERE email=%s AND revision=%s
            """, (Jsonb(dict(data)), email, data.revision))
            if saved.rowcount != 1:
                raise Conflict()
        data.revision += 1

    def alert_owners(self):
        with self.connection() as db:
            return [r[0] for r in db.execute("""
                SELECT email FROM stockpro_accounts
                WHERE jsonb_path_exists(portfolio, '$.trade_alerts[*] ? (@.triggered != true || !(exists(@.triggered)))')
            """)]
