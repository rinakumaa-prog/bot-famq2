"""Модуль работы с SQLite базой данных."""
import asyncio
import sqlite3
import traceback
import logging
from typing import Any, Optional

logger = logging.getLogger("PawBot")
DB_PATH = "treasury_system.db"


def _db_query(
    query: str,
    params: tuple = (),
    fetchone: bool = False,
    fetchall: bool = False,
    commit: bool = False,
) -> Any:
    """Синхронный запрос к БД (выполняется в потоке)."""
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15.0)
        cursor = conn.cursor()
        cursor.execute(query, params)
        result = None
        if fetchone:
            result = cursor.fetchone()
        elif fetchall:
            result = cursor.fetchall()
        if commit:
            conn.commit()
        return result
    except sqlite3.Error:
        logger.error(f"DB Error: {traceback.format_exc()}")
        return [] if fetchall else None
    finally:
        if conn:
            conn.close()


async def db_exec(
    query: str,
    params: tuple = (),
    fetchone: bool = False,
    fetchall: bool = False,
    commit: bool = False,
) -> Any:
    """Асинхронная обёртка над _db_query."""
    return await asyncio.to_thread(_db_query, query, params, fetchone, fetchall, commit)


def init_db() -> None:
    """Инициализация таблиц БД."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15.0)
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        tables = [
            "CREATE TABLE IF NOT EXISTS treasury (id INTEGER PRIMARY KEY, total_balance REAL DEFAULT 0.0)",
            "CREATE TABLE IF NOT EXISTS treasury_users (user_id INTEGER PRIMARY KEY, username TEXT, balance REAL DEFAULT 0.0)",
            "CREATE TABLE IF NOT EXISTS savings_goals (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, target_amount REAL, current_amount REAL DEFAULT 0.0, created_by INTEGER)",
            "CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT, type TEXT, amount REAL, description TEXT, created_at TEXT)",
            "CREATE TABLE IF NOT EXISTS paw_family (user_id INTEGER PRIMARY KEY, username TEXT, rank TEXT DEFAULT 'Cutie', dept TEXT DEFAULT 'Farm', points INTEGER DEFAULT 0)",
            "CREATE TABLE IF NOT EXISTS application_cooldowns (user_id INTEGER PRIMARY KEY, cooldown_until TEXT)",
            "CREATE TABLE IF NOT EXISTS system_config (key TEXT PRIMARY KEY, value TEXT)",
            "CREATE TABLE IF NOT EXISTS scheduled_notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, notify_at TEXT, duration_hours REAL)",
            "CREATE TABLE IF NOT EXISTS birthdays (user_id INTEGER PRIMARY KEY, birth_date TEXT)",
            "CREATE TABLE IF NOT EXISTS giveaways (id INTEGER PRIMARY KEY AUTOINCREMENT, prize TEXT, end_time TEXT, created_by INTEGER, message_id INTEGER)",
        ]
        for table in tables:
            cursor.execute(table)
        cursor.execute("INSERT OR IGNORE INTO treasury (id, total_balance) VALUES (1, 0.0)")
        conn.commit()
        conn.close()
        logger.info("База данных инициализирована.")
    except sqlite3.Error:
        logger.error(f"DB Init Error: {traceback.format_exc()}")


async def get_config(key: str) -> Optional[str]:
    row = await db_exec("SELECT value FROM system_config WHERE key = ?", (key,), fetchone=True)
    return row[0] if row else None


async def set_config(key: str, value: str) -> None:
    await db_exec(
        "INSERT OR REPLACE INTO system_config (key, value) VALUES (?, ?)",
        (key, str(value)),
        commit=True,
    )