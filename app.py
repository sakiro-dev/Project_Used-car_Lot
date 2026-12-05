"""Учебный прототип CRM автосалона."""

import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, QDateTime, QLocale, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDateTimeEdit,
    QBoxLayout, QDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from database import BOOKED, CLOSED_STAGES, Database, STAGES
from schedule import Schedule, visit_caption


FOLDER = Path(__file__).resolve().parent
STAGE_COLORS = ("#4e6378", "#943d10", "#365d8f", "#35694b", "#a54034")


def label(text, style=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(style)
    return widget


def panel():
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 17, 20, 17)
    layout.setSpacing(12)
    return frame, layout


def metric_row(captions):
    layout = QHBoxLayout()
    layout.setSpacing(10)
    amounts = []
    for kind, caption in zip(("dark", "warm", "plain"), captions):
        frame, content = panel()
        frame.setProperty("metricKind", kind)
        content.setContentsMargins(14, 10, 14, 11)
        content.setSpacing(2)
        amount = label("0", "deskMetric")
        content.addWidget(amount)
        caption_label = label(caption, "metricCaption")
        caption_label.setWordWrap(True)
        content.addWidget(caption_label)
        layout.addWidget(frame, 1)
        amounts.append(amount)
    return layout, amounts


def format_date(value):
    return datetime.fromisoformat(value).strftime("%d.%m.%Y, %H:%M") if value else "—"


def percent(part, total):
    return f"{part / total:.0%}" if total else "—"


def clear_cards(layout):
    while layout.count():
        widget = layout.takeAt(0).widget()
        widget.hide()
        widget.deleteLater()


class DealCard(QPushButton):
    """Высота кнопки зависит от переноса текста внутри карточки."""

    def sizeHint(self):
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize()


class CRM(QWidget):
    def __init__(self, database, demo=False):
        super().__init__()
        self.db = database
        self.setObjectName("window")
        self.setWindowTitle("Учебная CRM автосалона" + (" — демо" if demo else ""))
        self.setMinimumSize(780, 520)
        self.resize(1240, 800)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 12, 22, 16)
        root.setSpacing(10)
        header = QFrame(objectName="appHeader")
        identity = QHBoxLayout(header)
        identity.setContentsMargins(15, 8, 15, 8)
        identity.addWidget(label("CRM", "monogram"))
        identity.addWidget(label("Автосалон", "brand"))
        identity.addStretch()
        identity.addWidget(label("Демо · без сохранения" if demo else "Учебный прототип", "edition"))
        root.addWidget(header)
        menu = QHBoxLayout()
        menu.setSpacing(6)
        self.tabs = []
        for index, title in enumerate(("Рабочий стол", "Воронка продаж", "Осмотры", "Отчёт")):
            button = QPushButton(title)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, page=index: self.show_page(page))
            self.tabs.append(button)
            menu.addWidget(button)
        menu.addStretch()
        root.addLayout(menu)

        self.pages = QStackedWidget()
        self.pages.addWidget(self.build_desk())
        self.pages.addWidget(self.build_funnel())
        self.schedule = Schedule(database)
        self.schedule.open_client.connect(self.edit_client)
        self.schedule.changed.connect(self.refresh)
        self.pages.addWidget(self.schedule)
        self.pages.addWidget(self.build_report())
        root.addWidget(self.pages, 1)
        self.refresh()
        self.show_page(self.pages.indexOf(self.schedule) if demo else 0)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.refresh_desk_callbacks)
        self.clock.start(60_000)

    def show_page(self, index):
        self.pages.setCurrentIndex(index)
        if self.pages.currentWidget() is self.schedule:
            self.schedule.refresh()
        for page, button in enumerate(self.tabs):
            button.setChecked(page == index)

    def build_desk(self):
        self.desk_scroll = QScrollArea()
        self.desk_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.desk_scroll.setWidgetResizable(True)
        page = QWidget()
        page.setObjectName("desk")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 3, 0)
        layout.setSpacing(14)
        title = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(label("Рабочий стол", "title"))
        self.desk_date = label("", "muted")
        heading.addWidget(self.desk_date)
        title.addLayout(heading, 1)
        new_client = QPushButton("+  Новый клиент")
        new_client.setObjectName("primary")
        new_client.clicked.connect(lambda: self.edit_client())
        title.addWidget(new_client)
        layout.addLayout(title)
        metrics, self.desk_totals = metric_row(("Активные клиенты", "Перезвоны сегодня", "Просроченные звонки"))
        layout.addLayout(metrics)

        desk = self.desk_columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        desk.setSpacing(16)
        frame, content = panel()
        self.client_count = label("", "section")
        content.addWidget(self.client_count)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Имя, автомобиль или телефон")
        self.search.setClearButtonEnabled(True)
        self.stage_filter = QComboBox()
        self.stage_filter.setAccessibleName("Фильтр по этапу")
        self.stage_filter.addItems(("Все этапы", *STAGES))
        filters.addWidget(self.search, 1)
        filters.addWidget(self.stage_filter)
        content.addLayout(filters)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(("Клиент", "Автомобиль", "Этап", "Перезвон"))
        for column in range(self.table.columnCount()):
            self.table.horizontalHeaderItem(column).setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(43)
        self.table.itemActivated.connect(lambda item: self.open_selected())
        self.table.itemSelectionChanged.connect(self.show_client_preview)
        content.addWidget(self.table)
        preview = QFrame()
        preview.setObjectName("clientPreview")
        details = QVBoxLayout(preview)
        details.setContentsMargins(14, 12, 14, 12)
        details.setSpacing(5)
        preview_header = QHBoxLayout()
        self.preview_name = label("", "section")
        self.preview_name.setWordWrap(True)
        preview_header.addWidget(self.preview_name, 1)
        self.open_button = QPushButton("Открыть карточку")
        self.open_button.clicked.connect(self.open_selected)
        preview_header.addWidget(self.open_button)
        details.addLayout(preview_header)
        self.preview_contact = label("", "muted")
        self.preview_contact.setWordWrap(True)
        self.preview_note = label("")
        self.preview_note.setWordWrap(True)
        details.addWidget(self.preview_contact)
        details.addWidget(self.preview_note)
        content.addWidget(preview)
        self.search.textChanged.connect(self.filter_clients)
        self.stage_filter.currentIndexChanged.connect(self.filter_clients)
        desk.addWidget(frame, 3, Qt.AlignmentFlag.AlignTop)

        agenda, agenda_content = panel()
        agenda.setObjectName("callbackPanel")
        agenda_content.addWidget(label("План звонков", "section"))
        self.callbacks = QVBoxLayout()
        self.callbacks.setSpacing(8)
        agenda_content.addLayout(self.callbacks)
        desk.addWidget(agenda, 2, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(desk)
        layout.addStretch()
        self.desk_scroll.setWidget(page)
        return self.desk_scroll

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "report_columns"):
            direction = QBoxLayout.Direction
            for columns in (self.desk_columns, self.report_columns):
                columns.setDirection(direction.TopToBottom if self.width() < 900 else direction.LeftToRight)

    def build_funnel(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(14)
        title = QHBoxLayout()
        title.addWidget(label("Воронка продаж", "title"), 1)
        add = QPushButton("+  Новый клиент")
        add.setObjectName("primary")
        add.clicked.connect(lambda: self.edit_client())
        title.addWidget(add)
        layout.addLayout(title)
        toolbar = QHBoxLayout()
        self.board_filter = QButtonGroup(self)
        for index, caption in enumerate(("Все карточки", "Активные", "Завершённые")):
            button = QPushButton(caption)
            button.setObjectName("scope")
            button.setCheckable(True)
            self.board_filter.addButton(button, index)
            toolbar.addWidget(button)
        self.board_filter.button(0).setChecked(True)
        self.board_filter.idClicked.connect(lambda: self.refresh_funnel(self.clients))
        toolbar.addStretch()
        layout.addLayout(toolbar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        board = QWidget()
        board.setObjectName("funnelBoard")
        columns = QHBoxLayout(board)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(10)
        self.funnel = []
        for index, stage in enumerate(STAGES):
            frame = QFrame()
            frame.setObjectName("funnelColumn")
            frame.setProperty("stage", index)
            frame.setMinimumWidth(155)
            column = QVBoxLayout(frame)
            column.setContentsMargins(10, 11, 10, 10)
            header = label(stage, "funnelTitle")
            column.addWidget(header)
            cards = QVBoxLayout()
            cards.setSpacing(7)
            column.addLayout(cards)
            column.addStretch()
            columns.addWidget(frame, 1)
            self.funnel.append((stage, frame, header, cards))
        scroll.setWidget(board)
        layout.addWidget(scroll, 1)
        return page

    def build_report(self):
        page = QWidget()
        page.setObjectName("report")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(label("Отчёт", "title"))
        layout.addWidget(label("Сводка по текущему состоянию клиентской базы", "muted"))
        metrics, self.totals = metric_row(("Всего клиентов", "В салоне", "Постановки"))
        layout.addLayout(metrics)

        self.report_columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.report_columns.setSpacing(12)
        frame, content = panel()
        content.addWidget(label("Клиенты по этапам", "section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(1, 1)
        for col, title in ((0, "Этап"), (2, "Клиенты"), (3, "Доля")):
            grid.addWidget(label(title, "muted"), 0, col)
        self.bars = []
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for index, stage in enumerate(STAGES):
            select = QPushButton(stage)
            select.setObjectName("stageLink")
            select.setToolTip(f"Показать клиентов на этапе «{stage}»")
            select.clicked.connect(lambda checked=False, value=stage: self.open_stage(value))
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setStyleSheet(f"QProgressBar::chunk {{ background: {STAGE_COLORS[index]}; }}")
            amount = label("0", "stageCount")
            share = label("", "muted")
            grid.addWidget(select, index + 1, 0)
            grid.addWidget(bar, index + 1, 1)
            grid.addWidget(amount, index + 1, 2, right)
            grid.addWidget(share, index + 1, 3, right)
            self.bars.append((bar, amount, share))
        content.addLayout(grid)
        self.report_columns.addWidget(frame, 3, Qt.AlignmentFlag.AlignTop)

        frame, content = panel()
        content.addWidget(label("Итоги работы", "section"))
        self.ratio_values = []
        for caption in ("Постановки среди завершённых", "Перезвон у активных клиентов"):
            content.addWidget(label(caption, "metricCaption"))
            amount = label("—", "ratioValue")
            content.addWidget(amount)
            detail = label("", "muted")
            detail.setWordWrap(True)
            content.addWidget(detail)
            self.ratio_values.append((amount, detail))
        self.report_columns.addWidget(frame, 2, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(self.report_columns)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        return scroll

    def open_stage(self, stage):
        self.search.clear()
        self.stage_filter.setCurrentText(stage)
        self.show_page(0)

    def open_selected(self):
        if self.table.selectedItems():
            self.edit_client(self.table.item(self.table.currentRow(), 0).data(Qt.ItemDataRole.UserRole))

    def show_client_preview(self):
        item = self.table.item(self.table.currentRow(), 0)
        client = self.db.client(item.data(Qt.ItemDataRole.UserRole)) if item and item.isSelected() else None
        self.open_button.setEnabled(client is not None)
        if client is None:
            self.preview_name.setText("Клиенты не найдены")
            self.preview_contact.clear()
            self.preview_note.clear()
            self.preview_note.setToolTip("")
            return
        self.preview_name.setText(client["name"])
        self.preview_contact.setText(f"{client['car']}  ·  {client['phone'] or 'Телефон не указан'}")
        notes = self.db.comments(client["id"])
        note = notes[0]["body"] if notes else ""
        excerpt = " ".join(note.split())
        self.preview_note.setText((excerpt[:139] + "…" if len(excerpt) > 140 else excerpt) or "Договорённостей пока нет")
        self.preview_note.setToolTip(note)

    def client_button(self, client, details):
        text = f"{client['name']}\n{details}"
        button = QPushButton(text.replace("&", "&&"))
        button.setObjectName("clientTile")
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        button.setToolTip(text)
        button.clicked.connect(lambda: self.edit_client(client["id"]))
        return button

    def refresh_desk_callbacks(self):
        clear_cards(self.callbacks)
        active = [row for row in self.clients if row["stage"] not in CLOSED_STAGES]
        planned = sorted((row for row in active if row["callback_at"]), key=lambda row: row["callback_at"])
        now = datetime.now().replace(second=0, microsecond=0)
        dates = [datetime.fromisoformat(row["callback_at"]) for row in planned]
        amounts = (len(active), sum(due.date() == now.date() for due in dates), sum(due < now for due in dates))
        for widget, value in zip(self.desk_totals, amounts):
            widget.setText(str(value))
        self.desk_date.setText(QLocale("ru_RU").toString(QDate.currentDate(), "dddd, d MMMM yyyy").capitalize())
        if not planned:
            self.callbacks.addWidget(label("Перезвоны пока не назначены", "muted"))
        previous = None
        for client, due in zip(planned[:5], dates):
            group = "Предстоящие"
            if due < now:
                group = "Просрочены"
            elif due.date() == now.date():
                group = "Сегодня"
            if group != previous:
                self.callbacks.addWidget(label(group, "agendaGroup"))
                previous = group
            time = due.strftime("%H:%M" if due.date() == now.date() else "%d.%m, %H:%M")
            button = self.client_button(client, client["car"])
            button.setText(time + "   ·   " + button.text())
            button.setProperty("overdue", due < now)
            self.callbacks.addWidget(button)

    def refresh_funnel(self, clients):
        scope = self.board_filter.checkedId()
        for stage, frame, header, cards in self.funnel:
            clear_cards(cards)
            closed = stage in CLOSED_STAGES
            visible = scope == 0 or (scope == 1 and not closed) or (scope == 2 and closed)
            frame.setVisible(visible)
            if not visible:
                continue
            group = [row for row in clients if row["stage"] == stage]
            header.setText(f"{stage}  ·  {len(group)}")
            if not group:
                cards.addWidget(label("Нет карточек", "muted"))
            if not closed:
                group.sort(key=lambda row: (not row["callback_at"], row["callback_at"] or ""))
            for client in group:
                cards.addWidget(self.funnel_card(client))

    def funnel_card(self, client):
        button = DealCard()
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        button.setSizePolicy(policy)
        button.setObjectName("dealCard")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(f"{client['car']}, {client['name']}. Открыть карточку")
        button.clicked.connect(lambda: self.edit_client(client["id"]))
        content = QVBoxLayout(button)
        content.setContentsMargins(11, 12, 11, 12)
        content.setSpacing(5)
        lines = [(client["car"], "dealCar"), (client["name"], "muted")]
        note = " ".join((client["last_note"] or "").split())
        if note:
            lines.append((note[:89] + "…" if len(note) > 90 else note, "dealNote"))
            button.setToolTip(note)
        if client["stage"] not in CLOSED_STAGES:
            due = client["callback_at"]
            lines.append(("Звонок " + datetime.fromisoformat(due).strftime("%d.%m · %H:%M")
                          if due else "Перезвон не назначен", "dealCall"))
        for text, style in lines:
            field = label(text, style)
            field.setWordWrap(True)
            field.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            content.addWidget(field)
        return button

    def edit_client(self, client_id=None):
        client = self.db.client(client_id) if client_id is not None else None
        dialog = QDialog(self)
        dialog.setWindowTitle("Карточка клиента")
        dialog.setMinimumWidth(580)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)
        header = QHBoxLayout()
        identity = label(client["name"] if client else "Новая карточка", "title")
        identity.setWordWrap(True)
        header.addWidget(identity, 1)
        if client:
            header.addWidget(label(client["stage"], "visitSummary"))
        layout.addLayout(header)
        visit = self.db.client_visit(client_id) if client else None
        book_after_save = False
        tabs = QTabWidget()
        layout.addWidget(tabs)
        info, notes_page = QWidget(), QWidget()
        tabs.addTab(info, "Карточка")
        notes = self.db.comments(client_id) if client else []
        tabs.addTab(notes_page, f"Комментарии · {len(notes)}")
        info_layout, notes_layout = QVBoxLayout(info), QVBoxLayout(notes_page)

        name = QLineEdit(client["name"] if client else "")
        car = QLineEdit(client["car"] if client else "")
        phone = QLineEdit(client["phone"] if client else "")
        stage = QComboBox()
        stage.addItems(STAGES)
        if client:
            stage.setCurrentText(client["stage"])
        scheduled = QCheckBox("Назначить")
        callback = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        callback.setDisplayFormat("dd.MM.yyyy  HH:mm")
        callback.setCalendarPopup(True)
        if client and client["callback_at"]:
            callback.setDateTime(QDateTime.fromString(client["callback_at"], Qt.DateFormat.ISODate))
            scheduled.setChecked(True)
        callback.setEnabled(scheduled.isChecked())
        scheduled.toggled.connect(callback.setEnabled)
        callback_row = QHBoxLayout()
        callback_row.addWidget(scheduled)
        callback_row.addWidget(callback, 1)

        form = QFormLayout()
        form.setSpacing(9)
        for text, widget in (("Имя клиента", name), ("Автомобиль", car), ("Телефон", phone), ("Этап", stage)):
            form.addRow(text, widget)
        form.addRow("Перезвон", callback_row)
        info_layout.addLayout(form)
        if visit:
            info_layout.addWidget(label("Осмотр  ·  " + visit_caption(visit), "visitSummary"))
        info_layout.addStretch()
        comment = QPlainTextEdit()
        comment.setPlaceholderText("О чём договорились с клиентом?")
        comment.setFixedHeight(68)
        notes_layout.addWidget(label("Новый комментарий"))
        notes_layout.addWidget(comment)
        if client:
            history = QPlainTextEdit()
            history.setReadOnly(True)
            history.setPlainText("\n\n".join(f"{format_date(row['created_at'])}\n{row['body']}" for row in notes)
                                 or "Комментариев пока нет.")
            notes_layout.addWidget(label("Предыдущие комментарии", "muted"))
            notes_layout.addWidget(history)
        else:
            notes_layout.addStretch()

        def save(open_booking=False):
            nonlocal client_id, book_after_save
            try:
                due = callback.dateTime().toPython() if scheduled.isChecked() else None
                client_id = self.db.save(client_id, name.text().strip(), car.text().strip(), phone.text().strip(),
                                         stage.currentText(), due, comment.toPlainText().strip())
            except ValueError as error:
                QMessageBox.warning(dialog, "Проверьте карточку", str(error))
            except sqlite3.Error:
                QMessageBox.critical(dialog, "Ошибка базы", "Не удалось сохранить карточку.")
            else:
                book_after_save = open_booking
                dialog.accept()

        buttons = QHBoxLayout()
        booking = QPushButton("Сохранить и открыть осмотр" if visit and visit["status"] == BOOKED
                              else "Сохранить и записать на осмотр")
        booking.clicked.connect(lambda: save(True))
        buttons.addWidget(booking)
        buttons.addStretch()
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(dialog.reject)
        save_button = QPushButton("Сохранить")
        save_button.setObjectName("primary")
        save_button.clicked.connect(lambda: save())
        buttons.addWidget(cancel)
        buttons.addWidget(save_button)
        layout.addLayout(buttons)
        name.setFocus()
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            if book_after_save:
                visit = self.db.client_visit(client_id)
                pending = visit if visit and visit["status"] == BOOKED else None
                if self.schedule.booking_dialog(client_id, original=pending):
                    self.show_page(self.pages.indexOf(self.schedule))

    def filter_clients(self):
        words = self.search.text().casefold().split()
        stage = self.stage_filter.currentText()
        clients = []
        for row in self.clients:
            fields = " ".join((row["name"], row["car"], row["phone"])).casefold()
            if (stage == "Все этапы" or row["stage"] == stage) and all(word in fields for word in words):
                clients.append(row)
        self.client_count.setText(f"Клиенты · {len(clients)}")
        selected = self.table.item(self.table.currentRow(), 0)
        selected_id = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        self.table.blockSignals(True)
        self.table.setRowCount(len(clients))
        row_height = self.table.verticalHeader().defaultSectionSize()
        self.table.setFixedHeight(self.table.horizontalHeader().sizeHint().height() + min(max(len(clients), 1), 8) * row_height + 4)
        selected_row = 0
        for index, row in enumerate(clients):
            if row["id"] == selected_id:
                selected_row = index
            values = (row["name"], row["car"], row["stage"], format_date(row["callback_at"]))
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row["id"])
                if column == 2:
                    item.setForeground(QColor(STAGE_COLORS[STAGES.index(row["stage"])]))
                item.setToolTip(value)
                self.table.setItem(index, column, item)
        if clients:
            self.table.selectRow(selected_row)
        self.table.blockSignals(False)
        self.show_client_preview()

    def refresh(self):
        self.clients = self.db.clients()
        if self.pages.currentWidget() is self.schedule:
            self.schedule.refresh()
        self.filter_clients()
        self.refresh_desk_callbacks()
        self.refresh_funnel(self.clients)

        counts = dict(self.db.report())
        total = sum(counts.values())
        for widget, count in zip(self.totals, (total, counts["В салоне"], counts["Постановка"])):
            widget.setText(str(count))
        for stage, (bar, amount, share) in zip(STAGES, self.bars):
            bar.setRange(0, max(total, 1))
            bar.setValue(counts[stage])
            amount.setText(str(counts[stage]))
            share.setText(percent(counts[stage], total))

        placed = counts["Постановка"]
        closed = placed + counts["Отказ"]
        amount, detail = self.ratio_values[0]
        amount.setText(percent(placed, closed))
        detail.setText(f"Постановки: {placed}   ·   Отказы: {counts['Отказ']}")

        active = [row for row in self.clients if row["stage"] not in CLOSED_STAGES]
        scheduled = sum(1 for row in active if row["callback_at"])
        amount, detail = self.ratio_values[1]
        amount.setText(percent(scheduled, len(active)))
        detail.setText(f"С перезвоном: {scheduled}   ·   Без перезвона: {len(active) - scheduled}")


def main():
    app = QApplication(sys.argv)
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 11))
    app.setStyleSheet((FOLDER / "style.qss").read_text(encoding="utf-8"))
    demo = "--demo" in sys.argv[1:]
    data_folder = Path(sys.executable).parent if getattr(sys, "frozen", False) else FOLDER
    try:
        database = Database(":memory:" if demo else data_folder / "clients.sqlite3")
    except sqlite3.Error:
        QMessageBox.critical(None, "Ошибка базы", "Не удалось открыть базу. Проверьте права на запись в папку.")
        return 1
    window = CRM(database, demo=demo)
    window.showMaximized()
    try:
        return app.exec()
    finally:
        database.close()


if __name__ == "__main__":
    sys.exit(main())
