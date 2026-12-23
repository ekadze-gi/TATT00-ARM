"""Главное окно с семью пунктами навигации."""

from __future__ import annotations

from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from arm_salon.services.catalog_service import CatalogService
from arm_salon.services.record_service import RecordService
from arm_salon.services.report_service import ReportService
from arm_salon.ui.navigation import NavigationList
from arm_salon.ui.pages.clients_page import ClientsPage
from arm_salon.ui.pages.masters_page import MastersPage
from arm_salon.ui.pages.materials_page import MaterialsPage
from arm_salon.ui.pages.records_page import RecordsPage
from arm_salon.ui.pages.reports_page import ReportsPage
from arm_salon.ui.pages.services_page import ServicesPage
from arm_salon.ui.pages.sketches_page import SketchesPage
from arm_salon.ui.theme import apply_theme


class MainWindow(QMainWindow):
    def __init__(
        self,
        catalog: CatalogService,
        records: RecordService,
        parent=None,
    ) -> None:
        super().__init__(parent)
        app = QApplication.instance()
        if app is not None and not app.styleSheet():
            apply_theme(app)
        self.setObjectName("mainWindow")
        self.setWindowTitle("АРМ тату-салона")
        self.catalog = catalog
        self.records = records
        self.reports = ReportService(records.db_path, records.clock)
        self.resize(1280, 720)
        self.setMinimumSize(1100, 680)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.navigation = NavigationList()
        reports_button = self.navigation.buttons[-1]
        reports_button.setEnabled(True)
        reports_button.setToolTip("")
        reports_button.setProperty("disabledText", False)
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)
        sidebar_layout = QHBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.addWidget(self.navigation)
        layout.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.stack.setObjectName("mainStack")
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.records_page = RecordsPage(catalog, records)
        self.clients_page = ClientsPage(catalog)
        self.masters_page = MastersPage(catalog)
        self.services_page = ServicesPage(catalog)
        self.materials_page = MaterialsPage(catalog)
        self.sketches_page = SketchesPage(catalog)
        self.reports_page = ReportsPage(self.reports, records, catalog)
        for page in (
            self.records_page,
            self.clients_page,
            self.masters_page,
            self.services_page,
            self.materials_page,
            self.sketches_page,
            self.reports_page,
        ):
            self.stack.addWidget(page)

        self.navigation.navigate.connect(self.select_page)
        self.sketches_page.open_clients_requested.connect(lambda: self.select_page(1))

        self.refresh_shortcut = QShortcut(QKeySequence("F5"), self)
        self.refresh_shortcut.activated.connect(self.refresh_current)
        self.select_page(0)

    def select_page(self, index: int) -> None:
        if index < 0 or index >= self.stack.count():
            return
        self.navigation.set_current(index)
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()

    def refresh_current(self) -> None:
        page = self.stack.currentWidget()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()
