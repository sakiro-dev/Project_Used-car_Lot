"""Хранение клиентов, сроков перезвона и комментариев в SQLite."""

import sqlite3
from datetime import date, datetime, timedelta


START_STAGE = "Новый"
STAGES = (START_STAGE, "В работе", "В салоне", "Постановка", "Отказ")
CLOSED_STAGES = ("Постановка", "Отказ")
SLOTS = tuple(f"{hour:02}:{minute:02}" for hour in range(9, 18) for minute in (0, 30))
BOOKED, ARRIVED, CANCELLED = "Назначен", "Приехал", "Отменён"
VISITS = """SELECT v.*, c.name, c.car, a.name AS advisor
            FROM visits v JOIN clients c ON c.id = v.client_id
            JOIN advisors a ON a.id = v.advisor_id"""


class Database:
    def __init__(self, path):
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                car TEXT NOT NULL,
                phone TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL,
                callback_at TEXT
            );
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY,
                client_id INTEGER NOT NULL REFERENCES clients(id),
                body TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS advisors (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL
            );
            INSERT OR IGNORE INTO advisors VALUES (1, 'Анна Белова'), (2, 'Илья Серов');
            CREATE TABLE IF NOT EXISTS visits (
                id INTEGER PRIMARY KEY,
                client_id INTEGER NOT NULL REFERENCES clients(id),
                advisor_id INTEGER NOT NULL REFERENCES advisors(id),
                day TEXT NOT NULL,
                slot TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Назначен' CHECK(status IN ('Назначен','Приехал','Отменён')),
                revision INTEGER NOT NULL DEFAULT 1
            );
            CREATE UNIQUE INDEX IF NOT EXISTS occupied_slot ON visits(advisor_id, day, slot)
                WHERE status != 'Отменён';
            CREATE UNIQUE INDEX IF NOT EXISTS pending_client ON visits(client_id) WHERE status = 'Назначен';
        """)
        self.seed()

    def seed(self):
        now = datetime.now().replace(second=0, microsecond=0)
        tomorrow = (now + timedelta(days=1)).replace(hour=11, minute=0)
        soon = (now + timedelta(minutes=45)).isoformat(timespec="minutes")
        overdue = (now - timedelta(hours=2)).isoformat(timespec="minutes")
        with self.connection:
            self.connection.execute("BEGIN IMMEDIATE")
            if self.connection.execute("SELECT 1 FROM clients LIMIT 1").fetchone():
                return
            self.connection.executemany("""
                INSERT INTO clients (name, car, stage, callback_at) VALUES (?, ?, ?, ?)
            """, [
                ("Анна Демо", "Kia K5", "В работе", tomorrow.isoformat(timespec="minutes")),
                ("Илья Демо", "Lada Vesta", "В салоне", soon),
                ("Мария Демо", "Toyota Camry", "Постановка", None),
                ("Олег Демо", "Hyundai Solaris", START_STAGE, overdue),
                ("Нина Демо", "Skoda Octavia", "В работе", None),
                ("Роман Демо", "Renault Duster", "Отказ", None),
                ("Лев Демо", "Mazda 6", "Постановка", None),
            ])
            for name, note in (
                ("Анна Демо", "Попросила перезвонить после 11:00."),
                ("Нина Демо", "Хочет обсудить оценку после осмотра."),
                ("Роман Демо", "Решил продавать автомобиль самостоятельно."),
                ("Лев Демо", "Автомобиль принят, документы оформлены."),
            ):
                self.connection.execute("""
                    INSERT INTO comments (client_id, body, created_at)
                    SELECT id, ?, ? FROM clients WHERE name = ?
                """, (note, now.isoformat(timespec="seconds"), name))
            for name, advisor, slot, status in (
                ("Анна Демо", 1, "14:00", BOOKED), ("Нина Демо", 2, "14:30", BOOKED),
                ("Илья Демо", 2, "10:00", ARRIVED), ("Роман Демо", 1, "11:00", CANCELLED),
            ):
                self.connection.execute("""
                    INSERT INTO visits (client_id, advisor_id, day, slot, status)
                    SELECT id, ?, ?, ?, ? FROM clients WHERE name = ?
                """, (advisor, now.date().isoformat(), slot, status, name))

    def clients(self):
        return self.connection.execute("""
            SELECT clients.*, (SELECT body FROM comments WHERE client_id = clients.id
                               ORDER BY id DESC LIMIT 1) AS last_note
            FROM clients ORDER BY id DESC
        """).fetchall()

    def client(self, client_id):
        return self.connection.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()

    def comments(self, client_id):
        return self.connection.execute("""
            SELECT body, created_at FROM comments WHERE client_id = ? ORDER BY id DESC
        """, (client_id,)).fetchall()

    def save(self, client_id, name, car, phone, stage, callback, comment):
        if not name or not car or stage not in STAGES:
            raise ValueError("Укажите имя клиента, автомобиль и этап.")
        callback_at = callback.isoformat(timespec="minutes") if callback else None
        fields = (name, car, phone, stage, callback_at)
        # Карточка и новый комментарий сохраняются одной транзакцией.
        with self.connection:
            if client_id is None:
                cursor = self.connection.execute("""
                    INSERT INTO clients (name, car, phone, stage, callback_at) VALUES (?, ?, ?, ?, ?)
                """, fields)
                client_id = cursor.lastrowid
            else:
                self.connection.execute("""
                    UPDATE clients SET name = ?, car = ?, phone = ?, stage = ?, callback_at = ? WHERE id = ?
                """, (*fields, client_id))
            if comment:
                self.connection.execute("""
                    INSERT INTO comments (client_id, body, created_at) VALUES (?, ?, ?)
                """, (client_id, comment, datetime.now().isoformat(timespec="seconds")))
        return client_id

    def report(self):
        rows = self.connection.execute("SELECT stage, COUNT(*) FROM clients GROUP BY stage")
        counts = dict(rows)
        return [(stage, counts.get(stage, 0)) for stage in STAGES]

    def advisors(self):
        return self.connection.execute("SELECT id, name FROM advisors ORDER BY id").fetchall()

    def visits_on(self, day):
        return self.connection.execute(VISITS + " WHERE v.day = ? ORDER BY v.slot, a.id, v.id", (day,)).fetchall()

    def client_visit(self, client_id):
        return self.connection.execute(VISITS + """
            WHERE v.client_id = ? ORDER BY (v.status = 'Назначен') DESC, v.day DESC, v.slot DESC, v.id DESC LIMIT 1
        """, (client_id,)).fetchone()

    def book(self, client_id, advisor_id, day, slot, original=None):
        if slot not in SLOTS or date.fromisoformat(day).isoformat() != day:
            raise ValueError("Выберите дату и время работы салона.")
        try:
            with self.connection:
                if original is None:
                    self.connection.execute("""
                        INSERT INTO visits (client_id, advisor_id, day, slot) VALUES (?, ?, ?, ?)
                    """, (client_id, advisor_id, day, slot))
                else:
                    updated = self.connection.execute("""
                        UPDATE visits SET advisor_id=?, day=?, slot=?, revision=revision+1
                        WHERE id=? AND client_id=? AND status='Назначен' AND revision=?
                    """, (advisor_id, day, slot, original["id"], client_id, original["revision"]))
                    if not updated.rowcount:
                        raise ValueError("Запись уже изменилась. Откройте её заново.")
        except sqlite3.IntegrityError as error:
            if "visits.client_id" in str(error):
                raise ValueError("У клиента уже есть осмотр. Откройте его для переноса.") from error
            if "visits.advisor_id" in str(error):
                raise ValueError("Это время уже занято. Выберите другой интервал.") from error
            raise

    def finish_visit(self, visit, status):
        if status not in (ARRIVED, CANCELLED):
            raise ValueError("Выберите результат визита.")
        with self.connection:
            updated = self.connection.execute("""
                UPDATE visits SET status=?, revision=revision+1 WHERE id=? AND revision=? AND status='Назначен'
            """, (status, visit["id"], visit["revision"]))
            if not updated.rowcount:
                raise ValueError("Запись уже изменилась. Откройте её заново.")
            if status == ARRIVED:
                self.connection.execute("""
                    UPDATE clients SET stage='В салоне' WHERE id=? AND stage IN ('Новый','В работе')
                """, (visit["client_id"],))

    def close(self):
        self.connection.close()
