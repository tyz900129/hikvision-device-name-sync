"""连接配置页：OpenAPI、平台账号、设备 ISAPI 与高级接口。"""
from __future__ import annotations

import json

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.config import save_config
from core.credentials import CredentialResolver
from hik.isapi import IsapiAuthError, IsapiClient
from hik.portal import PortalClient
from ui.widgets import Card, field_row, paragraph, set_chip
from ui.workers import TaskMixin


class PasswordDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):  # noqa: N802
        editor = QLineEdit(parent)
        editor.setEchoMode(QLineEdit.EchoMode.Password)
        return editor


class ConnectionPage(QWidget, TaskMixin):
    configSaved = Signal()
    loginChanged = Signal(bool)

    def __init__(self, ctx, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._build_ui()
        self._load_from_config()

    # ---------- 界面 ----------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("连接配置")
        title.setObjectName("PageTitle")
        subtitle = QLabel("配置平台 OpenAPI、平台登录账号与设备 ISAPI 默认凭据")
        subtitle.setObjectName("PageSub")
        root.addWidget(title)
        root.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 6, 6, 12)
        layout.setSpacing(14)

        layout.addWidget(self._build_openapi_card())
        layout.addWidget(self._build_portal_card())
        layout.addWidget(self._build_isapi_card())
        layout.addWidget(self._build_advanced_card())
        layout.addStretch(1)

        scroll.setWidget(container)
        root.addWidget(scroll, 1)

    def _build_openapi_card(self) -> Card:
        card = Card(
            "OpenAPI 接入（读取清单）",
            "appKey/appSecret 用于拉取监控点、编码设备与区域。平台 OpenAPI 只读，"
            "改名与 OSD 写入使用下方平台账号通道，ISAPI 仅作备用。",
        )
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("https://192.66.0.2")
        self.verify_tls = QCheckBox("校验 HTTPS 证书（自签名证书请取消勾选）")
        self.app_key = QLineEdit()
        self.app_key.setPlaceholderText("平台开放平台应用中获取")
        self.app_secret = QLineEdit()
        self.app_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.page_size = QSpinBox()
        self.page_size.setRange(1, 1000)
        self.page_size.setValue(500)

        card.body.addWidget(field_row("平台地址", self.base_url))
        card.body.addWidget(field_row("证书校验", self.verify_tls))
        card.body.addWidget(field_row("appKey", self.app_key))
        card.body.addWidget(field_row("appSecret", self.app_secret))
        card.body.addWidget(field_row("分页大小", self.page_size, "1-1000"))

        test_btn = QPushButton("测试连接")
        test_btn.clicked.connect(self._test_openapi)
        guide_btn = QPushButton("如何申请 appKey/appSecret")
        guide_btn.setProperty("ghost", True)
        guide_btn.clicked.connect(self._show_guide)
        save_btn = QPushButton("保存配置")
        save_btn.setProperty("primary", True)
        save_btn.clicked.connect(lambda: self._save(notify=True))

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(test_btn)
        row.addWidget(guide_btn)
        row.addStretch(1)
        row.addWidget(save_btn)
        card.body.addLayout(row)

        self.openapi_chip = QLabel("未测试")
        self.openapi_chip.setObjectName("Chip")
        self.openapi_msg = QLabel("")
        self.openapi_msg.setObjectName("Muted")
        self.openapi_msg.setWordWrap(True)
        line = QHBoxLayout()
        line.setSpacing(10)
        line.addWidget(self.openapi_chip)
        line.addWidget(self.openapi_msg, 1)
        card.body.addLayout(line)
        return card

    def _build_portal_card(self) -> Card:
        card = Card(
            "平台账号（修改平台监控点名称）",
            "OpenAPI 不提供改名接口，平台侧改名通过本账号登录门户后调用内部接口完成。"
            "凭据仅保存在本机 data/config.json。",
        )
        self.portal_user = QLineEdit()
        self.portal_user.setPlaceholderText("平台管理员账号")
        self.portal_pass = QLineEdit()
        self.portal_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.portal_code = QLineEdit()
        self.portal_code.setPlaceholderText("平台未开启验证码时留空")

        card.body.addWidget(field_row("账号", self.portal_user))
        card.body.addWidget(field_row("密码", self.portal_pass))
        card.body.addWidget(field_row("验证码", self.portal_code, "可选"))

        login_btn = QPushButton("登录平台")
        login_btn.setProperty("primary", True)
        login_btn.clicked.connect(self._login_portal)
        check_btn = QPushButton("检测登录态")
        check_btn.clicked.connect(self._check_portal)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(login_btn)
        row.addWidget(check_btn)
        row.addStretch(1)
        card.body.addLayout(row)

        self.portal_chip = QLabel("未登录")
        self.portal_chip.setObjectName("Chip")
        self.portal_msg = QLabel("")
        self.portal_msg.setObjectName("Muted")
        self.portal_msg.setWordWrap(True)
        line = QHBoxLayout()
        line.setSpacing(10)
        line.addWidget(self.portal_chip)
        line.addWidget(self.portal_msg, 1)
        card.body.addLayout(line)
        card.body.addWidget(paragraph(
            "平台改名与 OSD 已使用当前平台版本的 sdmc 接口并实测通过。"
            "若平台升级导致接口变化，可展开下方“高级接口配置”调整路径。"
        ))
        return card

    def _build_isapi_card(self) -> Card:
        card = Card(
            "设备 ISAPI 备用通道（可选）",
            "平台设备管理接口不可用时，可直连设备修改通道名称与 OSD。"
            "每台设备可在设备清单或 Excel 中单独覆盖账号密码。",
        )
        self.isapi_scheme = QComboBox()
        self.isapi_scheme.addItems(["http", "https"])
        self.isapi_auth = QComboBox()
        self.isapi_auth.addItem("Digest（海康标准）", "digest")
        self.isapi_auth.addItem("Basic", "basic")
        self.isapi_auth.addItem("自动（先 Digest 后 Basic）", "auto")
        self.isapi_port = QSpinBox()
        self.isapi_port.setRange(1, 65535)
        self.isapi_port.setValue(80)
        self.isapi_timeout = QSpinBox()
        self.isapi_timeout.setRange(2, 60)
        self.isapi_timeout.setValue(8)
        self.isapi_osd = QCheckBox("写入时同时启用通道名称 OSD 叠加")

        card.body.addWidget(field_row("协议", self.isapi_scheme))
        card.body.addWidget(field_row("认证方式", self.isapi_auth))
        card.body.addWidget(field_row("默认端口", self.isapi_port, "海康 ISAPI 通常为 80"))
        card.body.addWidget(field_row("超时(秒)", self.isapi_timeout))
        card.body.addWidget(field_row("OSD 叠加", self.isapi_osd))

        card.body.addWidget(QLabel("设备凭据组（按顺序尝试，认证失败自动换下一套）"))
        self.cred_table = QTableWidget(0, 3)
        self.cred_table.setHorizontalHeaderLabels(["账号", "密码", "备注"])
        self.cred_table.verticalHeader().setVisible(False)
        self.cred_table.verticalHeader().setDefaultSectionSize(28)
        self.cred_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.cred_table.setItemDelegateForColumn(1, PasswordDelegate(self.cred_table))
        cred_header = self.cred_table.horizontalHeader()
        cred_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        cred_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        cred_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.cred_table.setColumnWidth(0, 150)
        self.cred_table.setColumnWidth(1, 150)
        self.cred_table.setMinimumHeight(96)
        self.cred_table.setMaximumHeight(150)
        card.body.addWidget(self.cred_table)

        cred_buttons = QHBoxLayout()
        cred_buttons.setSpacing(8)
        add_btn = QPushButton("添加凭据")
        add_btn.clicked.connect(lambda: self._add_credential_row("", "", ""))
        del_btn = QPushButton("删除选中")
        del_btn.clicked.connect(self._remove_credential_rows)
        up_btn = QPushButton("上移")
        up_btn.clicked.connect(lambda: self._move_credential(-1))
        down_btn = QPushButton("下移")
        down_btn.clicked.connect(lambda: self._move_credential(1))
        for btn in (add_btn, del_btn, up_btn, down_btn):
            cred_buttons.addWidget(btn)
        cred_buttons.addStretch(1)
        card.body.addLayout(cred_buttons)
        card.body.addWidget(paragraph(
            "两种密码的场景：把两套账号密码都加进来，工具会按顺序尝试并记住每台设备成功的凭据；"
            "同一台 NVR 的多个通道共用 IP，只尝试一次。Excel 中填了账号密码的设备优先使用该设备的凭据。"
        ))

        self.isapi_test_ip = QLineEdit()
        self.isapi_test_ip.setPlaceholderText("例如 192.66.0.11")
        test_btn = QPushButton("测试设备")
        test_btn.clicked.connect(self._test_isapi)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel("设备IP"))
        row.addWidget(self.isapi_test_ip, 1)
        row.addWidget(test_btn)
        card.body.addLayout(row)

        self.isapi_chip = QLabel("未测试")
        self.isapi_chip.setObjectName("Chip")
        self.isapi_msg = QLabel("")
        self.isapi_msg.setObjectName("Muted")
        self.isapi_msg.setWordWrap(True)
        line = QHBoxLayout()
        line.setSpacing(10)
        line.addWidget(self.isapi_chip)
        line.addWidget(self.isapi_msg, 1)
        card.body.addLayout(line)
        return card

    def _build_advanced_card(self) -> QGroupBox:
        group = QGroupBox("高级接口配置（平台版本不同时在此调整）")
        group.setCheckable(True)
        group.setChecked(False)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(16, 18, 16, 16)
        layout.setSpacing(10)

        self.path_fields: dict[str, QLineEdit] = {}
        path_rows = [
            ("camera_v1", "监控点 v1"),
            ("camera_v2", "监控点 v2"),
            ("encode_v1", "编码设备 v1"),
            ("encode_v2", "编码设备 v2"),
            ("region_v2", "区域列表 v2"),
        ]
        for key, label in path_rows:
            edit = QLineEdit()
            self.path_fields[key] = edit
            layout.addWidget(field_row(label, edit, label_width=150))

        self.portal_path_fields: dict[str, QLineEdit] = {}
        portal_rows = [
            ("login", "登录接口"),
            ("jwt", "JWT 接口"),
            ("transparent", "门户代理"),
            ("vms_prefix", "VMS 前缀"),
            ("camera_update", "平台改名接口"),
            ("osd_read", "OSD 读取接口"),
            ("osd_update", "OSD 写入接口"),
            ("sync_list", "名称对比接口"),
        ]
        for key, label in portal_rows:
            edit = QLineEdit()
            self.portal_path_fields[key] = edit
            layout.addWidget(field_row(label, edit, label_width=150))

        self.write_mode = QComboBox()
        self.write_mode.addItem("平台设备管理接口 (sdmc)", "sdmc")
        self.write_mode.addItem("门户代理（旧）", "transparent")
        self.write_mode.addItem("直连 VMS API（旧）", "vms")
        self.component_id = QLineEdit()
        self.service_type = QLineEdit()
        self.token_header = QLineEdit()
        layout.addWidget(field_row("写入方式", self.write_mode, label_width=150))
        layout.addWidget(field_row("代理组件 ID", self.component_id, label_width=150))
        layout.addWidget(field_row("代理服务类型", self.service_type, label_width=150))
        layout.addWidget(field_row("令牌请求头", self.token_header, label_width=150))

        save_btn = QPushButton("保存高级配置")
        save_btn.clicked.connect(lambda: self._save(notify=True))
        layout.addWidget(save_btn)

        hint = paragraph(
            "平台改名与 OSD 使用设备管理模块（sdmc）接口，已按当前平台版本配置好。"
            "如需排查，可在下方直接调试：先用 fetchPageQuery 确认登录态，再验证其他接口。"
        )
        layout.addWidget(hint)

        self.probe_path = QLineEdit("/sdmc/ui/vms/camera/fetchPageQuery")
        self.probe_path.setPlaceholderText("内部接口路径，例如 /sdmc/ui/vms/camera/fetchPageQuery")
        self.probe_method = QComboBox()
        self.probe_method.addItems(["post", "get"])
        self.probe_payload = QPlainTextEdit()
        self.probe_payload.setPlaceholderText('请求体 JSON，例如 {"pageNo": 1, "pageSize": 1}')
        self.probe_payload.setFixedHeight(80)
        self.probe_result = QPlainTextEdit()
        self.probe_result.setReadOnly(True)
        self.probe_result.setFixedHeight(120)

        self.probe_candidate = QComboBox()
        self.probe_candidate.addItem("选择候选接口…", "")
        for path in [
            "/sdmc/ui/vms/camera/fetchPageQuery",
            "/sdmc/ui/vms/camera/fetchSingleCamera",
            "/sdmc/ui/vms/camera/fetchPicPara",
            "/sdmc/ui/vms/camera/fetchSyncCameraList",
            "/sdmc/ui/vms/camera/modifySingleCameraName",
            "/sdmc/ui/vms/camera/modifyPicPara",
        ]:
            self.probe_candidate.addItem(path, path)
        self.probe_candidate.currentIndexChanged.connect(
            lambda: self.probe_path.setText(self.probe_candidate.currentData() or self.probe_path.text())
        )

        layout.addWidget(field_row("候选接口", self.probe_candidate, label_width=150))
        layout.addWidget(field_row("调试路径", self.probe_path, label_width=150))
        layout.addWidget(field_row("请求方法", self.probe_method, label_width=150))
        layout.addWidget(QLabel("请求体"))
        layout.addWidget(self.probe_payload)
        send_btn = QPushButton("发送调试请求")
        send_btn.clicked.connect(self._probe)
        layout.addWidget(send_btn)
        layout.addWidget(QLabel("返回结果"))
        layout.addWidget(self.probe_result)
        group.toggled.connect(lambda checked: group.setMaximumHeight(16777215 if checked else 32))
        group.setMaximumHeight(32)
        return group

    # ---------- 凭据组 ----------
    def _add_credential_row(self, user: str = "", password: str = "", note: str = "") -> None:
        row = self.cred_table.rowCount()
        self.cred_table.insertRow(row)
        for col, value in enumerate((user, password, note)):
            self.cred_table.setItem(row, col, QTableWidgetItem(value))

    def _remove_credential_rows(self) -> None:
        rows = sorted({i.row() for i in self.cred_table.selectedIndexes()}, reverse=True)
        for row in rows:
            self.cred_table.removeRow(row)

    def _move_credential(self, delta: int) -> None:
        indexes = sorted({i.row() for i in self.cred_table.selectedIndexes()})
        if len(indexes) != 1:
            return
        row = indexes[0]
        target = row + delta
        if target < 0 or target >= self.cred_table.rowCount():
            return
        values_row = [self._cell_text(row, col) for col in range(3)]
        values_target = [self._cell_text(target, col) for col in range(3)]
        for col in range(3):
            self.cred_table.setItem(row, col, QTableWidgetItem(values_target[col]))
            self.cred_table.setItem(target, col, QTableWidgetItem(values_row[col]))
        self.cred_table.selectRow(target)

    def _cell_text(self, row: int, col: int) -> str:
        item = self.cred_table.item(row, col)
        return item.text() if item else ""

    def _credential_rows(self) -> list[dict]:
        result: list[dict] = []
        for row in range(self.cred_table.rowCount()):
            user = self._cell_text(row, 0).strip()
            password = self._cell_text(row, 1)
            note = self._cell_text(row, 2).strip()
            if not user and not password:
                continue
            result.append({"user": user, "password": password, "note": note})
        return result

    # ---------- 配置读写 ----------
    def _load_from_config(self) -> None:
        cfg = self.ctx.cfg
        platform = cfg["platform"]
        openapi = cfg["openapi"]
        portal = cfg["portal"]
        isapi = cfg["isapi"]

        self.base_url.setText(platform.get("base_url", ""))
        self.verify_tls.setChecked(bool(platform.get("verify_tls", False)))
        self.app_key.setText(openapi.get("app_key", ""))
        self.app_secret.setText(openapi.get("app_secret", ""))
        self.page_size.setValue(int(openapi.get("page_size") or 500))

        self.portal_user.setText(portal.get("username", ""))
        self.portal_pass.setText(portal.get("password", ""))
        self.portal_code.setText(portal.get("verify_code", ""))

        self.isapi_scheme.setCurrentText(isapi.get("scheme", "http"))
        auth_index = self.isapi_auth.findData(isapi.get("auth_mode", "digest"))
        self.isapi_auth.setCurrentIndex(max(auth_index, 0))
        self.isapi_port.setValue(int(isapi.get("default_port") or 80))
        self.isapi_timeout.setValue(int(isapi.get("timeout") or 8))
        self.isapi_osd.setChecked(bool(isapi.get("osd_overlay", True)))

        credentials = isapi.get("credentials") or []
        if not credentials and isapi.get("default_user"):
            credentials = [{
                "user": isapi.get("default_user", ""),
                "password": isapi.get("default_password", ""),
                "note": "原有默认凭据",
            }]
        self.cred_table.setRowCount(0)
        for item in credentials:
            self._add_credential_row(
                str(item.get("user") or ""),
                str(item.get("password") or ""),
                str(item.get("note") or ""),
            )

        for key, edit in self.path_fields.items():
            edit.setText(openapi["paths"].get(key, ""))
        for key, edit in self.portal_path_fields.items():
            edit.setText(portal["paths"].get(key, ""))
        mode = portal.get("write_mode", "transparent")
        index = self.write_mode.findData(mode)
        self.write_mode.setCurrentIndex(max(index, 0))
        self.component_id.setText(portal.get("component_id", "vms"))
        self.service_type.setText(portal.get("service_type", "vmsweb"))
        self.token_header.setText(portal.get("token_header", "Token"))

        if portal.get("username"):
            set_chip(self.portal_chip, "warn", "未登录")
        if openapi.get("app_key"):
            set_chip(self.openapi_chip, "idle", "待测试")

    def _save(self, notify: bool = False) -> None:
        cfg = self.ctx.cfg
        cfg["platform"]["base_url"] = self.base_url.text().strip().rstrip("/")
        cfg["platform"]["verify_tls"] = self.verify_tls.isChecked()
        cfg["openapi"]["app_key"] = self.app_key.text().strip()
        cfg["openapi"]["app_secret"] = self.app_secret.text().strip()
        cfg["openapi"]["page_size"] = self.page_size.value()

        cfg["portal"]["username"] = self.portal_user.text().strip()
        cfg["portal"]["password"] = self.portal_pass.text()
        cfg["portal"]["verify_code"] = self.portal_code.text().strip()

        cfg["isapi"]["scheme"] = self.isapi_scheme.currentText()
        cfg["isapi"]["auth_mode"] = self.isapi_auth.currentData() or "digest"
        cfg["isapi"]["default_port"] = self.isapi_port.value()
        cfg["isapi"]["credentials"] = self._credential_rows()
        if cfg["isapi"]["credentials"]:
            cfg["isapi"]["default_user"] = cfg["isapi"]["credentials"][0]["user"]
            cfg["isapi"]["default_password"] = cfg["isapi"]["credentials"][0]["password"]
        else:
            cfg["isapi"]["default_user"] = ""
            cfg["isapi"]["default_password"] = ""
        cfg["isapi"]["timeout"] = self.isapi_timeout.value()
        cfg["isapi"]["osd_overlay"] = self.isapi_osd.isChecked()

        for key, edit in self.path_fields.items():
            cfg["openapi"]["paths"][key] = edit.text().strip()
        for key, edit in self.portal_path_fields.items():
            cfg["portal"]["paths"][key] = edit.text().strip()
        cfg["portal"]["write_mode"] = self.write_mode.currentData()
        cfg["portal"]["component_id"] = self.component_id.text().strip() or "vms"
        cfg["portal"]["service_type"] = self.service_type.text().strip() or "vmsweb"
        cfg["portal"]["token_header"] = self.token_header.text().strip() or "Token"

        save_config(cfg)
        self.ctx.reload_clients()
        self.configSaved.emit()
        if notify:
            self.openapi_msg.setText("配置已保存")
            set_chip(self.openapi_chip, "ok", "已保存")

    # ---------- 测试动作 ----------
    def _test_openapi(self) -> None:
        self._save()
        if not self.app_key.text().strip() or not self.app_secret.text().strip():
            QMessageBox.information(self, "缺少凭据", "请先填写 appKey 与 appSecret。\n可点击“如何申请 appKey/appSecret”查看步骤。")
            return
        set_chip(self.openapi_chip, "warn", "测试中…")
        self.openapi_msg.setText("")
        self.start_task(
            lambda ctx: self.ctx.openapi().test(),
            on_ok=lambda msg: (set_chip(self.openapi_chip, "ok", "连接正常"), self.openapi_msg.setText(str(msg))),
            on_err=lambda msg: (set_chip(self.openapi_chip, "error", "连接失败"), self.openapi_msg.setText(msg)),
        )

    def _login_portal(self) -> None:
        self._save()
        username = self.portal_user.text().strip()
        password = self.portal_pass.text()
        if not username or not password:
            QMessageBox.information(self, "缺少账号", "请先填写平台账号和密码。")
            return
        set_chip(self.portal_chip, "warn", "登录中…")
        self.portal_msg.setText("")

        def task(ctx):
            client = PortalClient(self.ctx.cfg)
            jwt = client.login(username, password, self.portal_code.text().strip())
            return client, jwt

        def ok(result):
            client, jwt = result
            self.ctx.portal = client
            set_chip(self.portal_chip, "ok", "已登录")
            if jwt:
                self.portal_msg.setText(f"登录成功，账号 {username}，JWT 长度 {len(jwt)}")
            else:
                self.portal_msg.setText(
                    f"登录成功，账号 {username}；未获取 JWT，请使用门户代理方式写入"
                )
            self.loginChanged.emit(True)

        def err(msg):
            set_chip(self.portal_chip, "error", "登录失败")
            self.portal_msg.setText(msg)
            self.loginChanged.emit(False)

        self.start_task(task, ok, err)

    def _check_portal(self) -> None:
        self._save()
        set_chip(self.portal_chip, "warn", "检测中…")
        def ok(result):
            logged = bool(result)
            if logged:
                set_chip(self.portal_chip, "ok", "已登录")
                self.portal_msg.setText("当前登录态有效")
            else:
                set_chip(self.portal_chip, "warn", "登录态失效")
                self.portal_msg.setText("请重新登录平台")
            self.loginChanged.emit(logged)
        def err(msg):
            set_chip(self.portal_chip, "error", "检测失败")
            self.portal_msg.setText(msg)
        self.start_task(lambda ctx: self.ctx.portal.is_logged_in(), ok, err)

    def _test_isapi(self) -> None:
        self._save()
        ip = self.isapi_test_ip.text().strip()
        if not ip:
            QMessageBox.information(self, "缺少设备IP", "请先填写要测试的设备 IP。")
            return
        profiles = CredentialResolver(self.ctx.cfg).profiles()
        if not profiles:
            QMessageBox.information(self, "缺少凭据", "请先在凭据组中添加至少一套账号密码。")
            return
        set_chip(self.isapi_chip, "warn", "测试中…")
        self.isapi_msg.setText("")
        scheme = self.isapi_scheme.currentText()
        port = self.isapi_port.value()
        timeout = self.isapi_timeout.value()
        auth_mode = self.isapi_auth.currentData() or "digest"

        def task(ctx):
            client = IsapiClient(scheme, timeout, auth_mode)
            failures: list[str] = []
            for user, password, label in profiles:
                try:
                    message = client.test(ip, port, user, password)
                    return message, label or user, user, password
                except IsapiAuthError:
                    failures.append(label or user)
                    continue
            raise IsapiAuthError("所有凭据均认证失败：" + "、".join(failures))

        def ok(result):
            message, label, user, password = result
            self.ctx.credentials.remember(ip, port, user, password, label)
            set_chip(self.isapi_chip, "ok", "连接正常")
            self.isapi_msg.setText(f"{message}（凭据：{label}）")

        def err(message):
            set_chip(self.isapi_chip, "error", "连接失败")
            self.isapi_msg.setText(message)

        self.start_task(task, ok, err)

    def _probe(self) -> None:
        self._save()
        path = self.probe_path.text().strip()
        if not path.startswith("/"):
            QMessageBox.information(self, "路径无效", "内部接口路径需以 / 开头，例如 /api/v1/camera/list")
            return
        try:
            payload = json.loads(self.probe_payload.toPlainText() or "{}")
        except json.JSONDecodeError as exc:
            QMessageBox.warning(self, "JSON 格式错误", str(exc))
            return
        method = self.probe_method.currentText()
        self.probe_result.setPlainText("请求中…")
        self.start_task(
            lambda ctx: self.ctx.portal.probe(path, payload, method),
            on_ok=lambda data: self.probe_result.setPlainText(
                json.dumps(data, ensure_ascii=False, indent=2)
            ),
            on_err=lambda msg: self.probe_result.setPlainText("请求失败：" + msg),
        )

    def _show_guide(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("申请 OpenAPI appKey / appSecret")
        dialog.resize(560, 420)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(
            "1. 使用管理员账号登录平台：\n"
            f"   {self.base_url.text().strip()}/portal/ui/\n\n"
            "2. 进入「系统管理 / 系统配置」中的开放平台或应用管理。\n\n"
            "3. 新建应用，填写应用名称，勾选需要的能力：\n"
            "   - 视频资源：查询监控点、编码设备\n"
            "   - 资源目录：查询区域\n"
            "   - 设备网络管理：监控点在线状态（可选）\n\n"
            "4. 设置监控点/设备授权范围，建议按区域或全选。\n\n"
            "5. 保存后复制 appKey 与 appSecret，填入连接配置页。\n\n"
            "6. 若平台启用 IP 白名单，请把本机 IP 加入白名单。\n\n"
            "说明：OpenAPI 仅能读取资源，改名与 OSD 写入需要平台账号登录通道和 ISAPI。\n\n"
            "常见错误：\n"
            "  0x02401000 AppKey is null / 签名错误 → 检查 appKey、appSecret 及服务器时间。\n"
            "  0x02401002 无权限 → 在开放平台为应用授权监控点。"
        )
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()
