"""Расписание одного салона и диалог записи на осмотр."""

import sqlite3

from PySide6.QtCore import QDate, QLocale, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from database import ARRIVED, BOOKED, CANCELLED, SLOTS


def date_picker(value):
    field = QDateEdit(value)
    field.setCalendarPopup(True)
    field.setLocale(QLocale("ru_RU"))
    field.setDisplayFormat("dd.MM.yyyy")
    return field


def visit_caption(visit):
    day = QDate.fromString(visit["day"], "yyyy-MM-dd").toString("dd.MM.yyyy")
    return f"{day} в {visit['slot']}  ·  {visit['advisor']}  ·  {visit['status']}"


class Schedule(QWidget):
    changed = Signal()
    open_client = Signal(int)

    def __init__(self, database):
        super().__init__()
        self.db = database
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)
        title = QHBoxLayout()
        title.addWidget(QLabel("Расписание осмотров", objectName="title"), 1)
        add = QPushButton("+  Записать на осмотр", objectName="primary")
        add.clicked.connect(lambda: self.booking_dialog())
        title.addWidget(add)
        layout.addLayout(title)

        strip = QFrame(objectName="dayStrip")
        controls = QHBoxLayout(strip)
        controls.setContentsMargins(16, 10, 16, 10)
        self.day_name = QLabel(objectName="dayName")
        controls.addWidget(self.day_name, 1)
        self.day = date_picker(QDate.currentDate())
        prev, today, after = QPushButton("‹"), QPushButton("Сегодня"), QPushButton("›")
        prev.setAccessibleName("Предыдущий день")
        after.setAccessibleName("Следующий день")
        prev.clicked.connect(lambda: self.day.setDate(self.day.date().addDays(-1)))
        after.clicked.connect(lambda: self.day.setDate(self.day.date().addDays(1)))
        today.clicked.connect(lambda: self.day.setDate(QDate.currentDate()))
        for control in (prev, self.day, after, today):
            controls.addWidget(control)
        layout.addWidget(strip)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self.scroll, 1)
        self.day.dateChanged.connect(self.refresh)

    def refresh(self):
        day = self.day.date()
        self.day_name.setText(QLocale("ru_RU").toString(day, "dddd, d MMMM").capitalize())
        visits = self.db.visits_on(day.toString("yyyy-MM-dd"))
        occupied = {(v["advisor_id"], v["slot"]): v for v in visits if v["status"] != CANCELLED}
        body = QWidget(objectName="scheduleBody")
        columns = QHBoxLayout(body)
        columns.setContentsMargins(0, 0, 2, 0)
        columns.setSpacing(12)
        left = QVBoxLayout()
        for advisor in self.db.advisors():
            group = QGroupBox(advisor["name"])
            times = QGridLayout(group)
            busy = sum(1 for advisor_id, slot in occupied if advisor_id == advisor["id"])
            times.addWidget(QLabel(f"Свободно {len(SLOTS) - busy} из {len(SLOTS)} интервалов", objectName="muted"), 0, 0, 1, 6)
            for index, slot in enumerate(SLOTS):
                visit = occupied.get((advisor["id"], slot))
                button = QPushButton(slot, objectName="slot")
                button.setProperty("state", visit["status"] if visit else "Свободно")
                caption = f"{visit['car']} · {visit['name']} · {visit['status']}" if visit else "Свободно"
                button.setToolTip(caption)
                button.setAccessibleName(f"{advisor['name']}, {slot}, {caption}")
                button.clicked.connect(lambda checked=False, a=advisor["id"], s=slot, v=visit:
                                       self.open_slot(a, s, v))
                times.addWidget(button, 1 + index // 6, index % 6)
            left.addWidget(group)
        left.addWidget(QLabel("Шаг записи 30 минут  ·  Салон открыт 09:00–18:00", objectName="muted"))
        left.addStretch()
        columns.addLayout(left, 6)

        group = QGroupBox(f"Визиты за день · {len(visits)}")
        agenda = QVBoxLayout(group)
        for status, caption in ((BOOKED, "Ожидаются"), (ARRIVED, "Приехали"), (CANCELLED, "Отменены")):
            rows = [v for v in visits if v["status"] == status]
            heading = QLabel(f"{caption}  ·  {len(rows)}", objectName="visitStatus")
            heading.setProperty("state", status)
            agenda.addWidget(heading)
            for visit in rows:
                text = f"{visit['slot']}   {visit['car']}\n{visit['name']}  ·  {visit['advisor']}"
                button = QPushButton(text.replace("&", "&&"), objectName="clientTile")
                button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                button.setToolTip(text)
                button.clicked.connect(lambda checked=False, v=visit: self.open_slot(v["advisor_id"], v["slot"], v))
                agenda.addWidget(button)
        if not visits:
            empty = QLabel("Выберите свободное время у приёмщика, чтобы записать первого клиента.", objectName="muted")
            empty.setWordWrap(True)
            agenda.addWidget(empty)
        columns.addWidget(group, 5, Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(body)

    def open_slot(self, advisor_id, slot, visit):
        if visit and visit["status"] != BOOKED:
            self.open_client.emit(visit["client_id"])
        else:
            self.booking_dialog(original=visit, advisor_id=advisor_id, slot=slot)

    def booking_dialog(self, client_id=None, original=None, advisor_id=None, slot=None):
        dialog = QDialog(self.window())
        dialog.setWindowTitle("Осмотр автомобиля")
        dialog.setMinimumWidth(440)
        layout = QVBoxLayout(dialog)
        layout.setSpacing(12)
        layout.addWidget(QLabel("Запись на осмотр" if not original else "Управление визитом", objectName="section"))
        clients, advisors, times = QComboBox(), QComboBox(), QComboBox()
        clients.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        clients.setMinimumContentsLength(20)
        for client in self.db.clients():
            clients.addItem(f"{client['car']}  ·  {client['name']}", client["id"])
        if original:
            client_id, advisor_id, slot = original["client_id"], original["advisor_id"], original["slot"]
            layout.addWidget(QLabel(visit_caption(original), objectName="muted"))
        if client_id is not None:
            clients.setCurrentIndex(clients.findData(client_id))
            clients.setEnabled(False)
        for advisor in self.db.advisors():
            advisors.addItem(advisor["name"], advisor["id"])
        if advisor_id is not None:
            advisors.setCurrentIndex(advisors.findData(advisor_id))
        date = date_picker(QDate.fromString(original["day"], "yyyy-MM-dd") if original else self.day.date())
        form = QFormLayout()
        for caption, field in (("Клиент", clients), ("Дата", date), ("Приёмщик", advisors), ("Свободное время", times)):
            form.addRow(caption, field)
        layout.addLayout(form)
        error = QLabel(objectName="bookingError")
        error.setWordWrap(True)
        layout.addWidget(error)
        save = QPushButton("Перенести" if original else "Записать", objectName="primary")

        def update_times():
            day = date.date().toString("yyyy-MM-dd")
            occupied = {v["slot"] for v in self.db.visits_on(day)
                        if v["advisor_id"] == advisors.currentData() and v["status"] != CANCELLED
                        and not (original and v["id"] == original["id"])}
            preferred = times.currentText() or slot
            times.clear()
            times.addItems([s for s in SLOTS if s not in occupied])
            if preferred and times.findText(preferred) >= 0:
                times.setCurrentText(preferred)
            save.setEnabled(bool(times.count() and clients.count()))
            if not clients.count():
                error.setText("Сначала добавьте клиента на рабочем столе.")
            elif not times.count():
                error.setText("Свободного времени нет. Выберите другую дату или приёмщика.")
            else:
                error.clear()
            if original:
                update_actions()

        def submit(status=BOOKED):
            day = date.date().toString("yyyy-MM-dd")
            if status == CANCELLED and QMessageBox.question(dialog, "Отмена визита", "Отменить этот визит и освободить время?") != QMessageBox.StandardButton.Yes:
                return
            try:
                if status == BOOKED:
                    self.db.book(clients.currentData(), advisors.currentData(), day, times.currentText(), original)
                else:
                    self.db.finish_visit(original, status)
            except ValueError as exc:
                update_times()
                error.setText(str(exc))
                return
            except sqlite3.Error:
                error.setText("Не удалось сохранить запись. Проверьте доступ к базе и повторите.")
                return
            self.day.setDate(date.date())
            dialog.accept()
            self.changed.emit()

        if original:
            actions = QHBoxLayout()
            arrived, cancel = QPushButton("Клиент приехал"), QPushButton("Отменить визит")
            arrived.clicked.connect(lambda: submit(ARRIVED))
            cancel.clicked.connect(lambda: submit(CANCELLED))
            actions.addWidget(arrived)
            actions.addWidget(cancel)
            layout.addLayout(actions)

            def update_actions():
                same = (date.date().toString("yyyy-MM-dd"), advisors.currentData(), times.currentText()) == (
                    original["day"], original["advisor_id"], original["slot"])
                arrived.setEnabled(same)
                cancel.setEnabled(same)
                save.setEnabled(bool(times.count()) and not same)

            times.currentIndexChanged.connect(update_actions)
        date.dateChanged.connect(update_times)
        advisors.currentIndexChanged.connect(update_times)
        update_times()
        close = QPushButton("Закрыть")
        close.clicked.connect(dialog.reject)
        save.clicked.connect(lambda: submit())
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(close)
        footer.addWidget(save)
        layout.addLayout(footer)
        return dialog.exec() == QDialog.DialogCode.Accepted
