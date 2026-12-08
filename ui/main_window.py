"""主窗口与导航。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.config import CONFIG_PATH, save_config
from ui.connection_page import ConnectionPage
from ui.devices_page import DevicesPage
from ui.logs_page import LogsPage
from ui.widgets import set_chip


class MainWindow(QMainWindow):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle("海康设备名称同步工具")
        self.resize(1380, 860)
        self.setMinimumSize(1180, 720)
        self._build_ui()
        self._refresh_chips()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 侧边栏
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(212)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(0, 22, 0, 18)
        side_layout.setSpacing(6)

        brand = QLabel("  海康设备名称同步")
        brand.setObjectName("Brand")
        brand_sub = QLabel("  iSecure Center / 综合安防")
        brand_sub.setObjectName("BrandSub")
        side_layout.addWidget(brand)
        side_layout.addWidget(brand_sub)
        side_layout.addSpacing(16)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: list[QPushButton] = []
        for index, text in enumerate(["设备同步", "连接配置", "操作日志"]):
            button = QPushButton(text)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, i=index: self._set_page(i))
            self.nav_group.addButton(button, index)
            self.nav_buttons.append(button)
            side_layout.addWidget(button)
        side_layout.addStretch(1)

        version = QLabel("  v1.0.0 · 本地工具")
        version.setObjectName("BrandSub")
        side_layout.addWidget(version)
        layout.addWidget(sidebar)

        # 页面
        self.stack = QStackedWidget()
        self.devices_page = DevicesPage(self.ctx)
        self.connection_page = ConnectionPage(self.ctx)
        self.logs_page = LogsPage(self.ctx)
        self.stack.addWidget(self.devices_page)
        self.stack.addWidget(self.connection_page)
        self.stack.addWidget(self.logs_page)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        # 状态栏
        status = self.statusBar()
        status.setSizeGripEnabled(False)
        config_label = QLabel(f"配置文件：{CONFIG_PATH}")
        config_label.setObjectName("Muted")
        status.addWidget(config_label)
        self.openapi_chip = QLabel("OpenAPI")
        self.openapi_chip.setObjectName("Chip")
        self.portal_chip = QLabel("平台登录")
        self.portal_chip.setObjectName("Chip")
        self.isapi_chip = QLabel("ISAPI")
        self.isapi_chip.setObjectName("Chip")
        for chip in (self.openapi_chip, self.portal_chip, self.isapi_chip):
            status.addPermanentWidget(chip)

        # 信号
        self.devices_page.navigateSettings.connect(lambda: self._set_page(1))
        self.connection_page.configSaved.connect(self._on_config_saved)
        self.connection_page.loginChanged.connect(self._on_login_changed)

        self._set_page(0)

    def _set_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        if 0 <= index < len(self.nav_buttons):
            self.nav_buttons[index].setChecked(True)
        if index == 2:
            self.logs_page.reload()
        if index == 0:
            self.devices_page.set_chip_state()
        self._refresh_chips()

    def _on_config_saved(self) -> None:
        self.devices_page.set_chip_state()
        self._refresh_chips()

    def _on_login_changed(self, logged: bool) -> None:
        self._refresh_chips()

    def _refresh_chips(self) -> None:
        cfg = self.ctx.cfg
        if cfg["openapi"].get("app_key") and cfg["openapi"].get("app_secret"):
            set_chip(self.openapi_chip, "ok", "OpenAPI 已配置")
        else:
            set_chip(self.openapi_chip, "warn", "OpenAPI 未配置")

        if self.ctx.portal.logged_in:
            set_chip(self.portal_chip, "ok", "平台已登录")
        else:
            set_chip(self.portal_chip, "idle", "平台未登录")

        if cfg["isapi"].get("default_user") and cfg["isapi"].get("default_password"):
            set_chip(self.isapi_chip, "ok", "ISAPI 备用已配置")
        else:
            set_chip(self.isapi_chip, "idle", "ISAPI 备用未配置")

        self.devices_page.set_chip_state()

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            save_config(self.ctx.cfg)
        except Exception:
            pass
        super().closeEvent(event)
