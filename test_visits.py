"""Проверки правил записи. Запуск из папки проекта: python -m unittest."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from database import ARRIVED, BOOKED, CANCELLED, Database


class VisitTests(unittest.TestCase):
    day = "2030-01-15"

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.sqlite3"
        self.db = Database(self.path)
        self.addCleanup(self.db.close)
        self.a = self.db.save(None, "Первый", "Kia", "", "Новый", None, "")
        self.b = self.db.save(None, "Второй", "Lada", "", "В работе", None, "")

    def test_two_windows_cannot_take_one_slot(self):
        ready = Barrier(2)

        def book_from_window(client_id):
            db = Database(self.path)
            try:
                ready.wait(timeout=5)
                db.book(client_id, 1, self.day, "10:00")
                return "сохранено"
            except ValueError as error:
                return str(error)
            finally:
                db.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(book_from_window, (self.a, self.b)))
        self.assertCountEqual(results, ["сохранено", "Это время уже занято. Выберите другой интервал."])
        self.assertEqual(len(self.db.visits_on(self.day)), 1)

    def test_move_is_atomic_and_stale_changes_are_rejected(self):
        self.db.book(self.a, 1, self.day, "11:00")
        self.db.book(self.b, 2, self.day, "11:00")
        old = self.db.client_visit(self.a)
        with self.assertRaisesRegex(ValueError, "время уже занято"):
            self.db.book(self.a, 2, self.day, "11:00", old)
        self.assertEqual(dict(self.db.client_visit(self.a)), dict(old))
        self.db.book(self.a, 2, self.day, "11:30", old)
        with self.assertRaisesRegex(ValueError, "изменилась"):
            self.db.finish_visit(old, CANCELLED)
        self.assertEqual(self.db.client_visit(self.a)["slot"], "11:30")

    def test_cancel_frees_slot_and_arrival_updates_client(self):
        self.db.book(self.a, 1, self.day, "09:00")
        with self.assertRaisesRegex(ValueError, "У клиента уже есть"):
            self.db.book(self.a, 2, self.day, "09:30")
        self.assertEqual(self.db.client(self.a)["stage"], "Новый")
        self.db.finish_visit(self.db.client_visit(self.a), CANCELLED)
        self.db.book(self.b, 1, self.day, "09:00")
        self.db.finish_visit(self.db.client_visit(self.b), ARRIVED)
        with self.assertRaisesRegex(ValueError, "время уже занято"):
            self.db.book(self.a, 1, self.day, "09:00")
        self.db.book(self.a, 1, self.day, "09:30")
        self.assertEqual(self.db.client(self.b)["stage"], "В салоне")
        self.assertCountEqual([v["status"] for v in self.db.visits_on(self.day)], [BOOKED, CANCELLED, ARRIVED])


if __name__ == "__main__":
    unittest.main()
