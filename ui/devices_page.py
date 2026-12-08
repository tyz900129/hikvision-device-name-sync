"""设备同步页：平台清单、双向对比、名称导入与批量写入。"""
from __future__ import annotations

import json

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from core import excel_io
from core.models import BASIS_CHOICES, BASIS_CUSTOM, BASIS_PLATFORM, DeviceRow
from core.naming import fill_targets, match_import, render_template
from ui.widgets import set_chip
from ui.workers import TaskMixin

COL_CHECK = 0
COL_CAMERA_CODE = 1
COL_PLATFORM_NAME = 2
COL_TARGET = 3
COL_DEVICE_NAME_LIVE = 4
COL_OSD = 5
COL_IP = 6
COL_CHANNEL = 7
COL_BASIS = 8
COL_STATUS = 9
COL_DEVICE_NAME = 10
COL_REGION = 11

HEADERS = [
    "选择", "监控点编码", "平台监控点名称", "目标名称", "设备通道名称", "OSD名称",
    "设备IP", "通道", "基准", "状态", "设备名称", "区域",
]


class DeviceTableModel(QAbstractTableModel):
    def __init__(self, rows: list[DeviceRow] | None = None, parent=None) -> None:
        super().__init__(parent)
        self.rows: list[DeviceRow] = rows or []

    def set_rows(self, rows: list[DeviceRow]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return HEADERS[section]
        return None

    def _row(self, index: QModelIndex) -> DeviceRow:
        return self.rows[index.row()]

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._row(index)
        col = index.column()

        if role == Qt.ItemDataRole.CheckStateRole and col == COL_CHECK:
            return Qt.CheckState.Checked if row.enabled else Qt.CheckState.Unchecked

        if role == Qt.ItemDataRole.DisplayRole:
            return {
                COL_CHECK: "",
                COL_CAMERA_CODE: row.camera_index_code,
                COL_PLATFORM_NAME: row.camera_name,
                COL_DEVICE_NAME: row.device_name,
                COL_REGION: row.display_region(),
                COL_IP: row.device_ip,
                COL_CHANNEL: row.channel_no,
                COL_DEVICE_NAME_LIVE: row.channel_name,
                COL_OSD: row.osd_text,
                COL_BASIS: row.basis,
                COL_TARGET: row.target_name,
                COL_STATUS: row.status or ("待执行" if row.target_name else ""),
            }.get(col, "")

        if role == Qt.ItemDataRole.EditRole:
            if col == COL_IP:
                return row.device_ip
            if col == COL_BASIS:
                return row.basis
            if col == COL_TARGET:
                return row.target_name
            return None

        if role == Qt.ItemDataRole.ToolTipRole:
            if col == COL_STATUS:
                return row.last_error or row.status or ""
            if col == COL_PLATFORM_NAME:
                return f"监控点编码：{row.camera_index_code}"
            if col in (COL_DEVICE_NAME_LIVE, COL_OSD):
                return "点击“拉取设备名/OSD”从设备读取"
            if col == COL_IP:
                return "可手动修改设备 IP"
            return None

        if role == Qt.ItemDataRole.BackgroundRole:
            if row.last_error:
                return QColor("#3a1a1a")
            if row.names_inconsistent() or row.target_differs():
                return QColor("#33290f")
            if row.status.startswith("成功"):
                return QColor("#123024")
            return None

        if role == Qt.ItemDataRole.ForegroundRole:
            if not row.enabled:
                return QColor("#6b7c8f")
            if col == COL_STATUS:
                if row.last_error or row.status.startswith(("失败", "部分")):
                    return QColor("#ff8080")
                if row.status.startswith("成功"):
                    return QColor("#4ade80")
                return QColor("#93a6ba")
            return None
        return None

    def setData(self, index: QModelIndex, value, role=Qt.ItemDataRole.EditRole) -> bool:  # noqa: N802
        if not index.isValid():
            return False
        row = self._row(index)
        col = index.column()
        if role == Qt.ItemDataRole.CheckStateRole and col == COL_CHECK:
            row.enabled = Qt.CheckState(value) == Qt.CheckState.Checked
            self.dataChanged.emit(
                index, self.index(index.row(), COL_STATUS),
                [Qt.ItemDataRole.CheckStateRole, Qt.ItemDataRole.ForegroundRole],
            )
            return True
        if role == Qt.ItemDataRole.EditRole:
            if col == COL_IP:
                row.device_ip = str(value).strip()
                self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole])
                return True
            if col == COL_BASIS:
                row.basis = str(value)
                row.apply_basis()
                target_index = self.index(index.row(), COL_TARGET)
                self.dataChanged.emit(
                    target_index, target_index,
                    [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole,
                     Qt.ItemDataRole.BackgroundRole],
                )
                return True
            if col == COL_TARGET:
                row.target_name = str(value).strip()
                row.status = ""
                row.last_error = ""
                self.dataChanged.emit(
                    self.index(index.row(), COL_TARGET),
                    self.index(index.row(), COL_STATUS),
                    [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.BackgroundRole,
                     Qt.ItemDataRole.ForegroundRole],
                )
                return True
        return False

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        col = index.column()
        if col == COL_CHECK:
            return base | Qt.ItemFlag.ItemIsUserCheckable
        if col in (COL_IP, COL_BASIS, COL_TARGET):
            return base | Qt.ItemFlag.ItemIsEditable
        return base


class BasisDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):  # noqa: N802
        combo = QComboBox(parent)
        combo.addItems(BASIS_CHOICES)
        return combo

    def setEditorData(self, editor, index):  # noqa: N802
        editor.setCurrentText(index.data(Qt.ItemDataRole.EditRole) or BASIS_PLATFORM)

    def setModelData(self, editor, model, index):  # noqa: N802
        model.setData(index, editor.currentText(), Qt.ItemDataRole.EditRole)


class DeviceFilterProxy(QSortFilterProxyModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.search = ""
        self.region = ""
        self.only_diff = False

    def filterAcceptsRow(self, source_row, source_parent):  # noqa: N802
        model: DeviceTableModel = self.sourceModel()
        if source_row >= len(model.rows):
            return False
        row = model.rows[source_row]
        if self.region and row.display_region() != self.region:
            return False
        if self.only_diff and not row.needs_attention():
            return False
        if self.search:
            haystack = " ".join([
                row.camera_index_code, row.camera_name, row.device_name,
                row.device_ip, row.channel_name, row.osd_text, row.target_name,
                row.region_name, row.region_code,
            ]).lower()
            if self.search.lower() not in haystack:
                return False
        return True

    def refresh(self) -> None:
        self.invalidateFilter()


class RuleDialog(QDialog):
    def __init__(self, preview_row: DeviceRow | None, template: str, seq_start: int,
                 seq_step: int, selected: int, total: int, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("按规则生成目标名称")
        self.resize(560, 320)
        self.preview_row = preview_row
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.template = QLineEdit(template)
        self.template.setPlaceholderText("{region}-{device}-{channel}")
        layout.addWidget(QLabel("名称模板"))
        layout.addWidget(self.template)
        hint = QLabel(
            "可用变量：{region} 区域  {region_code} 区域编码  {device} 设备名称  "
            "{device_code} 设备编码  {camera} 平台名称  {channel} 通道号  "
            "{ip} 设备IP  {index} 监控点编码  {seq} 序号  {old} 原名称"
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        row = QHBoxLayout()
        self.seq_start = QSpinBox()
        self.seq_start.setRange(0, 99999)
        self.seq_start.setValue(seq_start)
        self.seq_step = QSpinBox()
        self.seq_step.setRange(1, 999)
        self.seq_step.setValue(seq_step)
        row.addWidget(QLabel("起始序号"))
        row.addWidget(self.seq_start)
        row.addWidget(QLabel("步长"))
        row.addWidget(self.seq_step)
        row.addStretch(1)
        layout.addLayout(row)

        self.scope = QComboBox()
        if selected:
            self.scope.addItem(f"仅已选中的 {selected} 条", "selected")
        self.scope.addItem(f"全部 {total} 条", "all")
        layout.addWidget(QLabel("应用范围"))
        layout.addWidget(self.scope)

        self.preview = QLabel("")
        self.preview.setObjectName("Muted")
        self.preview.setWordWrap(True)
        layout.addWidget(QLabel("预览"))
        layout.addWidget(self.preview)
        layout.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.template.textChanged.connect(self._update_preview)
        self.seq_start.valueChanged.connect(self._update_preview)
        self._update_preview()

    def _update_preview(self) -> None:
        if self.preview_row is None:
            self.preview.setText("（无可用数据）")
            return
        name = render_template(self.template.text(), self.preview_row, self.seq_start.value())
        self.preview.setText(f"示例：{name or '（空）'}")

    def values(self) -> tuple[str, int, int, str]:
        return (
            self.template.text().strip(),
            self.seq_start.value(),
            self.seq_step.value(),
            self.scope.currentData(),
        )


class DevicesPage(QWidget, TaskMixin):
    navigateSettings = Signal()

    def __init__(self, ctx, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.model = DeviceTableModel(ctx.rows)
        self.proxy = DeviceFilterProxy(self)
        self.proxy.setSourceModel(self.model)
        self._busy = False
        self._build_ui()
        has_openapi = bool(self.ctx.cfg["openapi"].get("app_key"))
        self.target_platform.setChecked(has_openapi)
        self.model.dataChanged.connect(lambda *_: self._update_stats())
        self.model.modelReset.connect(self._update_stats)

    # ---------- 界面 ----------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("设备名称同步")
        title.setObjectName("PageTitle")
        subtitle = QLabel("平台监控点名称、设备通道名称与 OSD 双向对比，确认后批量写入")
        subtitle.setObjectName("PageSub")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        self.conn_chip = QLabel("OpenAPI 未配置")
        self.conn_chip.setObjectName("Chip")
        header.addWidget(self.conn_chip)
        root.addLayout(header)

        root.addWidget(self._build_toolbar())
        root.addWidget(self._build_table(), 1)
        root.addWidget(self._build_action_bar())

    def _build_toolbar(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.refresh_btn = QPushButton("刷新平台清单")
        self.refresh_btn.setProperty("primary", True)
        self.refresh_btn.clicked.connect(self._refresh_platform)
        self.import_btn = QPushButton("导入名称/清单")
        self.import_btn.clicked.connect(self._import_names)
        self.template_btn = QPushButton("下载模板")
        self.template_btn.clicked.connect(self._download_template)
        self.rule_btn = QPushButton("规则生成")
        self.rule_btn.clicked.connect(self._apply_rule)
        self.fetch_btn = QPushButton("拉取设备名/OSD")
        self.fetch_btn.clicked.connect(self._fetch_device_names)
        self.export_btn = QPushButton("导出清单")
        self.export_btn.clicked.connect(self._export_rows)
        for btn in (self.refresh_btn, self.import_btn, self.template_btn,
                    self.rule_btn, self.fetch_btn, self.export_btn):
            row1.addWidget(btn)
        row1.addStretch(1)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索名称、编码、IP、区域…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filters)
        self.region_combo = QComboBox()
        self.region_combo.addItem("全部区域", "")
        self.region_combo.currentIndexChanged.connect(self._apply_filters)
        self.diff_only = QCheckBox("仅显示差异")
        self.diff_only.stateChanged.connect(self._apply_filters)
        self.show_extra = QCheckBox("显示设备/区域列")
        self.show_extra.stateChanged.connect(self._toggle_extra_columns)
        select_all = QPushButton("全选")
        select_all.setProperty("ghost", True)
        select_all.clicked.connect(lambda: self._set_all_checked(True))
        select_none = QPushButton("全不选")
        select_none.setProperty("ghost", True)
        select_none.clicked.connect(lambda: self._set_all_checked(False))
        row2.addWidget(self.search, 1)
        row2.addWidget(self.region_combo)
        row2.addWidget(self.diff_only)
        row2.addWidget(self.show_extra)
        row2.addWidget(select_all)
        row2.addWidget(select_none)
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        row3.setSpacing(14)
        row3.addWidget(QLabel("写入目标"))
        self.target_platform = QCheckBox("平台监控点名称")
        self.target_platform.setChecked(True)
        self.target_channel = QCheckBox("设备通道名称")
        self.target_channel.setChecked(True)
        self.target_osd = QCheckBox("OSD 叠加")
        row3.addWidget(self.target_platform)
        row3.addWidget(self.target_channel)
        row3.addWidget(self.target_osd)
        hint = QLabel("三项名称均通过平台账号写入；平台接口不可用时自动尝试 ISAPI 备用通道")
        hint.setObjectName("Muted")
        row3.addWidget(hint)
        row3.addStretch(1)
        layout.addLayout(row3)
        return card

    def _build_table(self) -> QTableView:
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setItemDelegateForColumn(COL_BASIS, BasisDelegate(self.table))
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        widths = {
            COL_CHECK: 42, COL_CAMERA_CODE: 150, COL_PLATFORM_NAME: 180,
            COL_DEVICE_NAME: 130, COL_REGION: 90, COL_IP: 108, COL_CHANNEL: 46,
            COL_DEVICE_NAME_LIVE: 150, COL_OSD: 130, COL_BASIS: 68,
            COL_STATUS: 118,
        }
        for col, width in widths.items():
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(col, width)
        header.setSectionResizeMode(COL_TARGET, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_CHECK, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_CHANNEL, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_BASIS, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnHidden(COL_DEVICE_NAME, True)
        self.table.setColumnHidden(COL_REGION, True)
        return self.table

    def _build_action_bar(self) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(14)
        self.stats_label = QLabel("暂无数据")
        self.stats_label.setObjectName("Muted")
        layout.addWidget(self.stats_label)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(220)
        layout.addWidget(self.progress)
        self.progress_label = QLabel("")
        self.progress_label.setObjectName("Muted")
        layout.addWidget(self.progress_label)
        layout.addStretch(1)
        self.execute_btn = QPushButton("执行同步")
        self.execute_btn.setProperty("primary", True)
        self.execute_btn.setMinimumWidth(130)
        self.execute_btn.clicked.connect(self._execute)
        layout.addWidget(self.execute_btn)
        return card

    # ---------- 数据 ----------
    def set_chip_state(self) -> None:
        cfg = self.ctx.cfg
        if cfg["openapi"].get("app_key") and cfg["openapi"].get("app_secret"):
            set_chip(self.conn_chip, "ok", "OpenAPI 已配置")
        else:
            set_chip(self.conn_chip, "warn", "OpenAPI 未配置")

    def _visible_source_rows(self) -> list[DeviceRow]:
        rows: list[DeviceRow] = []
        for proxy_row in range(self.proxy.rowCount()):
            source_index = self.proxy.mapToSource(self.proxy.index(proxy_row, 0))
            if source_index.isValid():
                rows.append(self.model.rows[source_index.row()])
        return rows

    def _selected_rows(self) -> list[DeviceRow]:
        rows = []
        for index in self.table.selectionModel().selectedRows():
            source = self.proxy.mapToSource(index)
            if source.isValid():
                rows.append(self.model.rows[source.row()])
        return rows

    def _checked_rows(self) -> list[DeviceRow]:
        return [row for row in self.ctx.rows if row.enabled]

    def _set_all_checked(self, checked: bool) -> None:
        for row in self._visible_source_rows():
            row.enabled = checked
        if self.ctx.rows:
            top = self.model.index(0, COL_CHECK)
            bottom = self.model.index(len(self.ctx.rows) - 1, COL_STATUS)
            self.model.dataChanged.emit(top, bottom, [Qt.ItemDataRole.CheckStateRole])
        self._update_stats()

    def _toggle_extra_columns(self) -> None:
        visible = self.show_extra.isChecked()
        self.table.setColumnHidden(COL_DEVICE_NAME, not visible)
        self.table.setColumnHidden(COL_REGION, not visible)

    def _apply_filters(self) -> None:
        self.proxy.search = self.search.text().strip()
        self.proxy.region = self.region_combo.currentData() or ""
        self.proxy.only_diff = self.diff_only.isChecked()
        self.proxy.refresh()
        self._update_stats()

    def _refresh_region_combo(self) -> None:
        current = self.region_combo.currentData()
        regions = sorted({row.display_region() for row in self.ctx.rows if row.display_region()})
        self.region_combo.blockSignals(True)
        self.region_combo.clear()
        self.region_combo.addItem("全部区域", "")
        for region in regions:
            self.region_combo.addItem(region, region)
        index = self.region_combo.findData(current)
        self.region_combo.setCurrentIndex(max(index, 0))
        self.region_combo.blockSignals(False)

    def _update_stats(self) -> None:
        rows = self.ctx.rows
        total = len(rows)
        checked = sum(1 for row in rows if row.enabled)
        diff = sum(1 for row in rows if row.needs_attention())
        missing_ip = sum(1 for row in rows if not row.device_ip)
        self.stats_label.setText(
            f"共 {total} 台　已选 {checked} 台　差异 {diff} 台　无IP {missing_ip} 台"
        )

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for widget in (
            self.refresh_btn, self.import_btn, self.template_btn, self.rule_btn,
            self.fetch_btn, self.export_btn, self.execute_btn,
        ):
            widget.setEnabled(not busy)
        self.progress.setValue(0 if busy else self.progress.value())

    def _on_progress(self, current: int, total: int, text: str) -> None:
        percent = int(current * 100 / total) if total else 0
        self.progress.setValue(percent)
        self.progress_label.setText(text or f"{current}/{total}")

    # ---------- 拉取平台清单 ----------
    def _refresh_platform(self) -> None:
        cfg = self.ctx.cfg
        if not cfg["openapi"].get("app_key") or not cfg["openapi"].get("app_secret"):
            answer = QMessageBox.question(
                self, "未配置 OpenAPI",
                "尚未填写 appKey/appSecret，无法从平台拉取清单。\n是否前往连接配置页？",
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.navigateSettings.emit()
            return
        self._set_busy(True)
        self.progress_label.setText("正在拉取平台清单…")
        existing = {row.camera_index_code: row for row in self.ctx.rows if row.camera_index_code}

        def task(ctx):
            client = self.ctx.openapi()
            return client.load_inventory(self.ctx.cfg)

        def ok(result):
            rows, stats = result
            for row in rows:
                old = existing.get(row.camera_index_code)
                if old is not None:
                    if old.device_ip:
                        row.device_ip = old.device_ip
                    if old.device_user:
                        row.device_user = old.device_user
                    if old.device_password:
                        row.device_password = old.device_password
                    if old.target_name and old.target_name != old.camera_name:
                        row.target_name = old.target_name
                    row.channel_name = old.channel_name
                    row.osd_text = old.osd_text
                    row.fetched = old.fetched
            self.ctx.rows = rows
            self.model.set_rows(rows)
            self._refresh_region_combo()
            self._update_stats()
            self._set_busy(False)
            self.progress_label.setText("拉取完成")
            message = (
                f"监控点 {stats['cameras']} 个，编码设备 {stats['devices']} 台，"
                f"区域 {stats['regions']} 个"
            )
            if stats["missing_ip"]:
                message += f"\n其中 {stats['missing_ip']} 个监控点未获取到设备 IP，可通过 Excel 导入补充。"
            if stats.get("region_error"):
                message += "\n区域名称接口不可用（应用未授权“资源目录”能力），已优先使用设备所属区域名称。"
            QMessageBox.information(self, "拉取完成", message)

        def err(message):
            self._set_busy(False)
            self.progress_label.setText("")
            QMessageBox.warning(self, "拉取失败", message)

        self.start_task(task, ok, err)

    # ---------- 导入 / 模板 / 规则 / 导出 ----------
    def _import_names(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择名称导入文件", "", "Excel/CSV (*.xlsx *.xlsm *.csv);;所有文件 (*)"
        )
        if not path:
            return
        try:
            records = excel_io.read_import(path)
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", str(exc))
            return
        if not records:
            QMessageBox.information(self, "文件为空", "未解析到有效数据，请使用“下载模板”中的表头。")
            return

        if not self.ctx.rows:
            rows: list[DeviceRow] = []
            for rec in records:
                ip = str(rec.get("ip") or "").strip()
                camera_code = str(rec.get("camera_code") or "").strip()
                if not ip and not camera_code:
                    continue
                new_name = str(rec.get("new_name") or "").strip()
                rows.append(DeviceRow(
                    camera_index_code=camera_code,
                    device_ip=ip,
                    channel_no=str(rec.get("channel") or "1").strip() or "1",
                    device_user=str(rec.get("user") or "").strip(),
                    device_password=str(rec.get("password") or ""),
                    target_name=new_name,
                    basis=BASIS_CUSTOM if new_name else BASIS_PLATFORM,
                ))
            if not rows:
                QMessageBox.warning(
                    self, "没有可用记录", "文件中既没有设备 IP，也没有监控点编码，无法建立清单。",
                )
                return
            self.ctx.rows = rows
            self.model.set_rows(rows)
            self._refresh_region_combo()
            self._update_stats()
            QMessageBox.information(
                self, "清单导入完成",
                f"已从文件建立 {len(rows)} 条设备记录。\n"
                "当前为离线清单，平台名称需在配置 OpenAPI 后刷新获取。",
            )
            return

        matched, unmatched = match_import(self.ctx.rows, records)
        self.model.layoutChanged.emit()
        self._update_stats()
        text = f"匹配成功 {matched} 条。"
        if unmatched:
            text += f"\n未匹配 {len(unmatched)} 条。"
            answer = QMessageBox.question(
                self, "导入结果", text + "\n是否导出未匹配记录？",
            )
            if answer == QMessageBox.StandardButton.Yes:
                out, _ = QFileDialog.getSaveFileName(
                    self, "保存未匹配记录", "未匹配记录.xlsx", "Excel (*.xlsx)"
                )
                if out:
                    excel_io.export_unmatched(out, unmatched)
                    QMessageBox.information(self, "已导出", out)
        else:
            QMessageBox.information(self, "导入完成", text)

    def _download_template(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "保存导入模板", "设备名称导入模板.xlsx", "Excel (*.xlsx)"
        )
        if not path:
            return
        try:
            excel_io.write_template(path)
            QMessageBox.information(self, "已保存", f"模板已保存到：\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))

    def _apply_rule(self) -> None:
        if not self.ctx.rows:
            QMessageBox.information(self, "暂无数据", "请先拉取平台清单。")
            return
        selected = self._selected_rows()
        dialog = RuleDialog(
            selected[0] if selected else self.ctx.rows[0],
            self.ctx.cfg["naming"].get("template", "{region}-{device}-{channel}"),
            int(self.ctx.cfg["naming"].get("seq_start") or 1),
            int(self.ctx.cfg["naming"].get("seq_step") or 1),
            len(selected), len(self.ctx.rows), self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        template, seq_start, seq_step, scope = dialog.values()
        if not template:
            QMessageBox.information(self, "模板为空", "请填写名称模板。")
            return
        targets = selected if scope == "selected" else self.ctx.rows
        count = fill_targets(targets, template, seq_start, seq_step)
        self.ctx.cfg["naming"]["template"] = template
        self.ctx.cfg["naming"]["seq_start"] = seq_start
        self.ctx.cfg["naming"]["seq_step"] = seq_step
        self.model.layoutChanged.emit()
        self._update_stats()
        QMessageBox.information(self, "生成完成", f"已为 {count} 条记录生成目标名称。")

    def _export_rows(self) -> None:
        if not self.ctx.rows:
            QMessageBox.information(self, "暂无数据", "没有可导出的记录。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "导出设备清单", "设备名称清单.xlsx", "Excel (*.xlsx)"
        )
        if not path:
            return
        try:
            excel_io.export_rows(path, self.ctx.rows)
            QMessageBox.information(self, "已导出", path)
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    # ---------- 拉取设备名称 / OSD ----------
    def _fetch_device_names(self) -> None:
        selected = self._selected_rows()
        targets = selected or list(self.ctx.rows)
        if not targets:
            QMessageBox.information(self, "暂无数据", "请先刷新平台清单。")
            return
        self._set_busy(True)
        self.progress_label.setText("正在读取设备名称…")
        cfg = self.ctx.cfg
        portal_ready = bool(cfg["portal"].get("username") and cfg["portal"].get("password"))
        scheme = cfg["isapi"].get("scheme", "http")
        timeout = int(cfg["isapi"].get("timeout") or 8)
        auth_mode = cfg["isapi"].get("auth_mode", "digest")
        portal_ready = portal_ready and any(r.camera_index_code for r in targets)

        def task(ctx):
            portal_error = ""
            if portal_ready:
                try:
                    self.ctx.portal.ensure_login()
                except Exception as exc:  # noqa: BLE001
                    portal_error = str(exc)

            if portal_ready and not portal_error:
                ok_count = 0
                fail_count = 0
                done = 0
                total = len(targets)
                chunk_size = 100
                for start in range(0, total, chunk_size):
                    chunk = targets[start:start + chunk_size]
                    codes = [r.camera_index_code for r in chunk if r.camera_index_code]
                    status_map: dict[str, dict] = {}
                    chunk_error = ""
                    try:
                        statuses = self.ctx.portal.fetch_sync_cameras(codes)
                        status_map = {
                            str(s.get("channelIndexCode")): s for s in statuses
                        }
                    except Exception as exc:  # noqa: BLE001
                        chunk_error = f"平台读取失败：{exc}"
                    for row in chunk:
                        done += 1
                        ctx.progress(done, total, f"{done}/{total} {row.summary()}")
                        payload = {
                            "rid": row.rid, "error": "",
                            "channel_name": "", "osd_text": "",
                        }
                        if not row.camera_index_code:
                            payload["error"] = "缺少监控点编码，无法通过平台读取设备名称"
                            fail_count += 1
                        elif chunk_error:
                            payload["error"] = chunk_error
                            fail_count += 1
                        else:
                            status = status_map.get(row.camera_index_code)
                            if status is None:
                                payload["error"] = "平台未返回该监控点的设备名称"
                                fail_count += 1
                            else:
                                real = str(status.get("realChannelName") or "")
                                payload["channel_name"] = real
                                payload["osd_text"] = real
                                payload["osd_enabled"] = bool(real)
                                ok_count += 1
                        ctx.row(payload)
                return ok_count, fail_count, "平台接口"

            from hik.isapi import IsapiClient
            from core.credentials import call_with_credentials

            client = IsapiClient(scheme, timeout, auth_mode)
            resolver = self.ctx.credentials
            resolver.reset_failures()
            ok_count = 0
            fail_count = 0
            for idx, row in enumerate(targets, start=1):
                ctx.progress(idx, len(targets), f"{idx}/{len(targets)} {row.device_ip}")
                payload = {"rid": row.rid, "error": "", "channel_name": "", "osd_text": ""}
                if not row.device_ip:
                    payload["error"] = portal_error or "缺少设备 IP，无法直连读取"
                    fail_count += 1
                    ctx.row(payload)
                    continue
                try:
                    def fetch_channel(user: str, password: str):
                        return client.get_channel_name(
                            row.device_ip, row.device_port, user, password,
                            row.channel_no, row.device_kind,
                        )

                    (kind, channel_id, name), user, password, label = call_with_credentials(
                        client, row, resolver, fetch_channel
                    )
                    payload["channel_name"] = name
                    payload["channel_id"] = channel_id
                    payload["kind"] = kind
                    payload["credential"] = label
                    ok_count += 1
                    try:
                        osd = client.get_osd(
                            row.device_ip, row.device_port, user, password, channel_id
                        )
                        payload["osd_text"] = osd.get("text", "")
                        payload["osd_enabled"] = osd.get("enabled", False)
                    except Exception:
                        pass
                except Exception as exc:  # noqa: BLE001
                    payload["error"] = str(exc)
                    fail_count += 1
                ctx.row(payload)
            return ok_count, fail_count, "ISAPI"

        def on_row(payload):
            row = next((r for r in self.ctx.rows if r.rid == payload["rid"]), None)
            if row is None:
                return
            if payload.get("error"):
                row.last_error = payload["error"]
                row.status = "读取失败"
            else:
                row.last_error = ""
                row.channel_name = payload.get("channel_name", "")
                row.osd_text = (
                    payload.get("channel_name", "")
                    if payload.get("osd_enabled")
                    else ""
                )
                row.channel_id = payload.get("channel_id", row.channel_id)
                row.device_kind = payload.get("kind", row.device_kind)
                row.fetched = True
                row.status = "已读取"
            idx = self.model.index(self.ctx.rows.index(row), COL_STATUS)
            self.model.dataChanged.emit(idx, idx, [
                Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.BackgroundRole,
                Qt.ItemDataRole.ForegroundRole,
            ])
            self.model.dataChanged.emit(
                self.model.index(idx.row(), COL_DEVICE_NAME_LIVE),
                self.model.index(idx.row(), COL_OSD),
            )

        def ok(result):
            ok_count, fail_count, channel_name = result
            self._set_busy(False)
            self.progress_label.setText("")
            self._update_stats()
            QMessageBox.information(
                self, "读取完成",
                f"通过{channel_name}读取：成功 {ok_count} 台，失败 {fail_count} 台。",
            )

        def err(message):
            self._set_busy(False)
            self.progress_label.setText("")
            QMessageBox.warning(self, "读取失败", message)

        self.start_task(task, ok, err, on_progress=self._on_progress, on_row=on_row)

    # ---------- 执行同步 ----------
    def _execute(self) -> None:
        rows = [row for row in self._checked_rows() if row.target_name]
        if not rows:
            QMessageBox.information(self, "没有可执行记录", "请勾选记录并填写目标名称。")
            return
        write_platform = self.target_platform.isChecked()
        write_channel = self.target_channel.isChecked()
        write_osd = self.target_osd.isChecked()
        if not any((write_platform, write_channel, write_osd)):
            QMessageBox.information(self, "未选择写入目标", "请至少勾选一个写入目标。")
            return

        pending_platform = [r for r in rows if r.platform_differs()] if write_platform else []
        pending_channel = [r for r in rows if r.device_differs() or not r.channel_name] if write_channel else []
        pending_osd = rows if write_osd else []
        no_ip = [r for r in rows if not r.device_ip]
        if write_channel or write_osd:
            if no_ip:
                QMessageBox.warning(
                    self, "部分记录缺少设备IP",
                    f"有 {len(no_ip)} 条记录没有设备 IP。平台接口正常时不受影响；"
                    "平台接口失败时将无法切换到 ISAPI 备用通道。",
                )

        lines = [f"即将修改 {len(rows)} 条记录：",
                 f"• 平台监控点名称：{len(pending_platform)} 条"]
        if write_channel:
            lines.append(f"• 设备通道名称：{len(pending_channel)} 条")
        if write_osd:
            lines.append(f"• OSD 叠加：{len(pending_osd)} 条")
        lines.append("")
        lines.append("高风险操作：将直接修改平台与设备配置，执行后不可撤销。")
        if write_platform and not self.ctx.portal.logged_in:
            lines.append("当前平台账号未登录，执行时会尝试自动登录。")
        examples = []
        for row in rows[:5]:
            examples.append(f"  {row.summary()}：{row.camera_name} → {row.target_name}")
        if examples:
            lines.append("")
            lines.append("示例：")
            lines.extend(examples)

        dialog = QMessageBox(self)
        dialog.setWindowTitle("确认执行同步")
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setText("\n".join(lines[:6]))
        dialog.setDetailedText("\n".join(lines[6:]))
        dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        dialog.button(QMessageBox.StandardButton.Yes).setText("确认执行")
        dialog.button(QMessageBox.StandardButton.No).setText("取消")
        if dialog.exec() != QMessageBox.StandardButton.Yes:
            return

        self._set_busy(True)
        self.progress_label.setText("正在执行…")
        cfg_snapshot = json.loads(json.dumps(self.ctx.cfg, ensure_ascii=False))
        osd_overlay = bool(cfg_snapshot["isapi"].get("osd_overlay", True))

        def task(ctx):
            from hik.isapi import IsapiClient
            isapi = IsapiClient(
                cfg_snapshot["isapi"].get("scheme", "http"),
                int(cfg_snapshot["isapi"].get("timeout") or 8),
                cfg_snapshot["isapi"].get("auth_mode", "digest"),
            )
            self.ctx.credentials.reset_failures()
            portal_error = ""
            if write_platform:
                try:
                    self.ctx.portal.ensure_login()
                except Exception as exc:  # noqa: BLE001
                    portal_error = str(exc)
            success = failed = 0
            for index, row in enumerate(rows, start=1):
                ctx.progress(index, len(rows), f"{index}/{len(rows)} {row.summary()}")
                target = row.target_name.strip()
                errors: list[str] = []
                done: list[str] = []
                new_camera = row.camera_name
                new_channel = row.channel_name

                if write_platform:
                    if not row.camera_index_code:
                        errors.append("缺少监控点编码，无法修改平台名称")
                    elif row.camera_name != target:
                        if portal_error:
                            errors.append(f"平台改名失败：{portal_error}")
                        else:
                            try:
                                self.ctx.portal.update_camera_name(row.camera_index_code, target)
                                new_camera = target
                                done.append("平台名称")
                            except Exception as exc:  # noqa: BLE001
                                errors.append(f"平台改名失败：{exc}")

                if write_channel or write_osd:
                    if not row.camera_index_code:
                        errors.append("缺少监控点编码，无法写入设备名称/OSD")
                    else:
                        portal_write_error = portal_error
                        if not portal_write_error:
                            try:
                                self.ctx.portal.set_osd_name(
                                    row.camera_index_code,
                                    target,
                                    True if write_osd else None,
                                )
                                new_channel = target
                                done.append("通道名称")
                                if write_osd:
                                    done.append("OSD")
                            except Exception as exc:  # noqa: BLE001
                                portal_write_error = str(exc)

                        if portal_write_error:
                            # 平台接口失败时，若配置了设备 IP，改用 ISAPI 备用通道
                            if row.device_ip:
                                from core.credentials import call_with_credentials

                                resolver = self.ctx.credentials

                                def do_isapi(user: str, password: str):
                                    isapi.set_channel_name(
                                        row.device_ip, row.device_port, user, password,
                                        row.channel_id or row.channel_no, target, row.device_kind,
                                    )
                                    if write_osd:
                                        isapi.set_osd(
                                            row.device_ip, row.device_port, user, password,
                                            row.channel_id or row.channel_no, None, osd_overlay,
                                        )

                                try:
                                    _, _, _, label = call_with_credentials(
                                        isapi, row, resolver, do_isapi
                                    )
                                    new_channel = target
                                    done.append(f"通道名称(ISAPI:{label})" if label else "通道名称(ISAPI)")
                                    if write_osd:
                                        done.append("OSD(ISAPI)")
                                except Exception as exc:  # noqa: BLE001
                                    errors.append(
                                        f"平台写入失败：{portal_write_error}；"
                                        f"ISAPI 备用也失败：{exc}"
                                    )
                            else:
                                errors.append(f"平台写入失败：{portal_write_error}")

                if errors and done:
                    status = "部分成功：" + "、".join(done)
                elif errors:
                    status = "失败"
                else:
                    status = "成功：" + ("、".join(done) if done else "无变化")
                if not errors:
                    success += 1
                else:
                    failed += 1

                ctx.row({
                    "rid": row.rid,
                    "status": status,
                    "error": "；".join(errors),
                    "camera_name": new_camera,
                    "channel_name": new_channel,
                })
            return success, failed

        def on_row(payload):
            row = next((r for r in self.ctx.rows if r.rid == payload["rid"]), None)
            if row is None:
                return
            operations = []
            if row.camera_name != payload["camera_name"]:
                operations.append(("平台改名", "监控点名称", row.camera_name, payload["camera_name"]))
                row.camera_name = payload["camera_name"]
            if row.channel_name != payload["channel_name"]:
                operations.append(("设备通道名", "通道名称", row.channel_name, payload["channel_name"]))
                row.channel_name = payload["channel_name"]
                row.channel_id = row.channel_id or row.channel_no
                if row.osd_text:
                    row.osd_text = row.channel_name
            for kind, field, old, new in operations:
                self.ctx.oplog.add(kind, row.summary(), field, old, new, "成功")
            if write_osd:
                osd_error = "OSD" in payload["error"]
                old_osd = row.osd_text
                if not osd_error:
                    row.osd_text = row.channel_name
                self.ctx.oplog.add(
                    "OSD叠加", row.summary(), "通道名称 OSD",
                    old_osd or "未知", row.target_name,
                    "失败" if osd_error else "成功",
                    payload["error"] if osd_error else "",
                )
            if payload["error"]:
                self.ctx.oplog.add(
                    "同步", row.summary(), "综合", row.camera_name,
                    row.target_name, "失败", payload["error"],
                )
            row.status = payload["status"]
            row.last_error = payload["error"]
            self.model.dataChanged.emit(
                self.model.index(self.ctx.rows.index(row), 0),
                self.model.index(self.ctx.rows.index(row), COL_STATUS),
            )
            self._update_stats()

        def ok(result):
            success, failed = result
            self._set_busy(False)
            self.progress_label.setText("")
            QMessageBox.information(
                self, "执行完成",
                f"成功 {success} 条，失败 {failed} 条。\n操作记录已写入操作日志。",
            )

        def err(message):
            self._set_busy(False)
            self.progress_label.setText("")
            QMessageBox.warning(self, "执行失败", message)

        self.start_task(task, ok, err, on_progress=self._on_progress, on_row=on_row)
