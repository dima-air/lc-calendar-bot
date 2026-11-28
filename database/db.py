import sqlite3
import asyncio
import json
from contextlib import asynccontextmanager
from config import DB_PATH, ADMIN_IDS

@asynccontextmanager
async def get_connection():
    conn = await asyncio.to_thread(lambda: sqlite3.connect(DB_PATH, check_same_thread=False))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        yield conn
        await asyncio.to_thread(conn.commit)
    except Exception:
        await asyncio.to_thread(conn.rollback)
        raise
    finally:
        await asyncio.to_thread(conn.close)


async def init_db():
    async with get_connection() as conn:
        # Миграция: добавляем недостающие колонки в rsvps
        try:
            await asyncio.to_thread(conn.execute,
                                    "ALTER TABLE rsvps ADD COLUMN full_name TEXT DEFAULT ''")
        except Exception:
            pass  # Колонка уже существует

        try:
            await asyncio.to_thread(conn.execute,
                                    "ALTER TABLE rsvps ADD COLUMN birth_date TEXT DEFAULT ''")
        except Exception:
            pass

        try:
            await asyncio.to_thread(conn.execute,
                                    "ALTER TABLE rsvps ADD COLUMN created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
        except Exception:
            pass

        # Основная схема
        await asyncio.to_thread(conn.executescript, """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tg_id INTEGER NOT NULL UNIQUE,
            username TEXT,
            role TEXT DEFAULT 'user' CHECK(role IN ('user', 'organizer', 'vp', 'teamlead'))
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            event_date TEXT NOT NULL,
            event_time TEXT,
            location TEXT,
            organizer_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS rsvps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
            tg_id INTEGER NOT NULL,
            full_name TEXT NOT NULL DEFAULT '',
            birth_date TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('going', 'not_going')) DEFAULT 'going',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(event_id, tg_id)
        );
        CREATE TABLE IF NOT EXISTS polls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            questions_json TEXT NOT NULL,
            created_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            is_active BOOLEAN DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS poll_answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poll_id INTEGER NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
            question_index INTEGER NOT NULL,
            answer TEXT NOT NULL,
            tg_id INTEGER NOT NULL,
            UNIQUE(poll_id, question_index, tg_id)
        );
        """)


# ========== ПОЛЬЗОВАТЕЛИ ==========

async def get_user(tg_id: int):
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        return await asyncio.to_thread(cursor.fetchone)

async def add_user(tg_id: int, username: str):
    target_role = 'vp' if tg_id in ADMIN_IDS else 'user'
    async with get_connection() as conn:
        await asyncio.to_thread(conn.execute,
            "INSERT OR IGNORE INTO users (tg_id, username, role) VALUES (?, ?, ?)",
            (tg_id, username, target_role))
        await asyncio.to_thread(conn.execute,
            "UPDATE users SET role = ? WHERE tg_id = ?",
            (target_role, tg_id))

async def get_user_role(tg_id: int) -> str:
    user = await get_user(tg_id)
    return user['role'] if user else 'user'

async def set_user_role(tg_id: int, role: str):
    async with get_connection() as conn:
        await asyncio.to_thread(conn.execute,
            "UPDATE users SET role = ? WHERE tg_id = ?", (role, tg_id))

# ========== МЕРОПРИЯТИЯ ==========

async def add_event(title: str, description: str, event_date: str, event_time: str, location: str, organizer_id: int):
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            """INSERT INTO events (title, description, event_date, event_time, location, organizer_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (title, description, event_date, event_time, location, organizer_id))
        await asyncio.to_thread(conn.commit)
        return cursor.lastrowid

async def get_events_by_date(date_str: str):
    parts = date_str.split('-')
    if len(parts) == 3:
        db_date_format = f"{parts[2]}.{parts[1]}.{parts[0]}"
    else:
        db_date_format = date_str
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT * FROM events WHERE event_date = ? ORDER BY event_time",
            (db_date_format,))
        return await asyncio.to_thread(cursor.fetchall)

async def get_events_by_month(year: int, month: int):
    month_str = f".{month:02d}.{year}"
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT DISTINCT event_date FROM events WHERE event_date LIKE ?",
            (f"%{month_str}",))
        rows = await asyncio.to_thread(cursor.fetchall)
        dates = []
        for row in rows:
            parts = row['event_date'].split('.')
            if len(parts) == 3:
                dates.append(f"{parts[2]}-{parts[1]}-{parts[0]}")
        return dates

# ========== ОПРОСЫ ==========

async def create_poll(title: str, created_by: int, questions: list) -> int:
    """questions: [{'question': '...', 'type': 'button', 'options': ['...', ...]}, ...]"""
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "INSERT INTO polls (title, questions_json, created_by) VALUES (?, ?, ?)",
            (title, json.dumps(questions, ensure_ascii=False), created_by))
        await asyncio.to_thread(conn.commit)
        return cursor.lastrowid

async def get_active_polls() -> list:
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT * FROM polls WHERE is_active = 1 ORDER BY created_at DESC")
        polls = await asyncio.to_thread(cursor.fetchall)
        result = []
        for poll in polls:
            questions = json.loads(poll['questions_json'])
            result.append({'poll': poll, 'questions': questions})
        return result

async def get_poll(poll_id: int):
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT * FROM polls WHERE id = ?", (poll_id,))
        poll = await asyncio.to_thread(cursor.fetchone)
        if not poll:
            return None
        questions = json.loads(poll['questions_json'])
        return {'poll': poll, 'questions': questions}

async def save_answer(poll_id: int, question_index: int, answer: str, tg_id: int) -> bool:
    async with get_connection() as conn:
        try:
            await asyncio.to_thread(conn.execute,
                "INSERT INTO poll_answers (poll_id, question_index, answer, tg_id) VALUES (?, ?, ?, ?)",
                (poll_id, question_index, answer, tg_id))
            await asyncio.to_thread(conn.commit)
            return True
        except sqlite3.IntegrityError:
            return False

async def has_user_completed_poll(poll_id: int, tg_id: int) -> bool:
    poll_data = await get_poll(poll_id)
    if not poll_data:
        return False
    questions_count = len(poll_data['questions'])
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT COUNT(DISTINCT question_index) FROM poll_answers WHERE poll_id = ? AND tg_id = ?",
            (poll_id, tg_id))
        answered = (await asyncio.to_thread(cursor.fetchone))[0]
        return answered >= questions_count

async def get_poll_answers(poll_id: int, question_index: int) -> list:
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT answer, COUNT(*) as count FROM poll_answers WHERE poll_id = ? AND question_index = ? GROUP BY answer",
            (poll_id, question_index))
        return await asyncio.to_thread(cursor.fetchall)

async def has_user_answered_question(poll_id: int, question_index: int, tg_id: int) -> bool:
    """Проверяет, ответил ли пользователь на конкретный вопрос опроса"""
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT COUNT(*) FROM poll_answers WHERE poll_id = ? AND question_index = ? AND tg_id = ?",
            (poll_id, question_index, tg_id))
        count = (await asyncio.to_thread(cursor.fetchone))[0]
        return count > 0

# ========== УДАЛЕНИЕ ==========

async def get_all_events() -> list:
    """Возвращает все мероприятия"""
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT * FROM events ORDER BY created_at DESC")
        return await asyncio.to_thread(cursor.fetchall)

async def delete_event(event_id: int) -> bool:
    """Удаляет мероприятие по ID"""
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "DELETE FROM events WHERE id = ?", (event_id,))
        await asyncio.to_thread(conn.commit)
        return cursor.rowcount > 0

async def delete_poll(poll_id: int) -> bool:
    """Удаляет опрос по ID (вместе с ответами благодаря CASCADE)"""
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "DELETE FROM polls WHERE id = ?", (poll_id,))
        await asyncio.to_thread(conn.commit)
        return cursor.rowcount > 0

# ========== РЕГИСТРАЦИЯ НА МЕРОПРИЯТИЯ ==========

async def save_rsvp(event_id: int, tg_id: int, full_name: str, birth_date: str) -> bool:
    """Сохраняет регистрацию на мероприятие"""
    async with get_connection() as conn:
        try:
            await asyncio.to_thread(conn.execute,
                """INSERT INTO rsvps (event_id, tg_id, full_name, birth_date, status)
                   VALUES (?, ?, ?, ?, 'going')""",
                (event_id, tg_id, full_name, birth_date))
            await asyncio.to_thread(conn.commit)
            return True
        except sqlite3.IntegrityError:
            # Пользователь уже зарегистрирован
            return False

async def get_event_rsvps(event_id: int) -> list:
    """Возвращает список участников мероприятия"""
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            """SELECT r.*, u.username 
               FROM rsvps r
               LEFT JOIN users u ON r.tg_id = u.tg_id
               WHERE r.event_id = ?
               ORDER BY r.created_at""",
            (event_id,))
        return await asyncio.to_thread(cursor.fetchall)

async def has_user_rsvped(event_id: int, tg_id: int) -> bool:
    """Проверяет, зарегистрирован ли пользователь на мероприятие"""
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
            "SELECT COUNT(*) FROM rsvps WHERE event_id = ? AND tg_id = ?",
            (event_id, tg_id))
        count = (await asyncio.to_thread(cursor.fetchone))[0]
        return count > 0


# ========== РЕЗУЛЬТАТЫ ОПРОСОВ ==========

async def get_poll_answers_with_users(poll_id: int, question_index: int) -> list:
    """Возвращает ответы на вопрос с информацией о пользователях"""
    async with get_connection() as conn:
        cursor = await asyncio.to_thread(conn.execute,
                                         """SELECT pa.answer, pa.tg_id, u.username
                                            FROM poll_answers pa
                                            LEFT JOIN users u ON pa.tg_id = u.tg_id
                                            WHERE pa.poll_id = ? AND pa.question_index = ?
                                            ORDER BY pa.id""",
                                         (poll_id, question_index))
        return await asyncio.to_thread(cursor.fetchall)


async def get_poll_stats(poll_id: int) -> list:
    """Возвращает полную статистику по опросу: для каждого вопроса — ответы"""
    poll_data = await get_poll(poll_id)
    if not poll_data:
        return []

    questions = poll_data['questions']
    result = []

    for idx, q in enumerate(questions):
        answers = await get_poll_answers(poll_id, idx)
        total = sum(a['count'] for a in answers)

        result.append({
            'question': q['question'],
            'type': q['type'],
            'options': q.get('options', []),
            'answers': answers,
            'total': total
        })

    return result