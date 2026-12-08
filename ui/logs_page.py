"""操作日志页。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

HEADERS = ["时间", "类型", "对象", "字段", "原值", "新值", "结果", "详情"]


class LogsPage(QWidget):
    def __init__(self, ctx, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("操作日志")
        title.setObjectName("PageTitle")
        subtitle = QLabel("记录平台改名、设备通道名与 OSD 写入结果，可导出 Excel")
        subtitle.setObjectName("PageSub")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Muted")
        header.addWidget(self.count_label)
        root.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索对象、名称或结果…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill_table)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.reload)
        export = QPushButton("导出 Excel")
        export.setProperty("primary", True)
        export.clicked.connect(self._export)
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(refresh)
        toolbar.addWidget(export)
        root.addLayout(toolbar)

        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        header_view = self.table.horizontalHeader()
        widths = [130, 80, 180, 90, 160, 160, 60, 240]
        for idx, width in enumerate(widths):
            header_view.setSectionResizeMode(idx, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(idx, width)
        header_view.setStretchLastSection(True)
        root.addWidget(self.table, 1)

    def reload(self) -> None:
        self._fill_table()

    def _fill_table(self) -> None:
        keyword = self.search.text().strip().lower()
        entries = list(reversed(self.ctx.oplog.entries))
        if keyword:
            entries = [
                e for e in entries
                if keyword in " ".join(str(v) for v in e.values()).lower()
            ]
        self.count_label.setText(f"共 {len(entries)} 条")
        self.table.setRowCount(len(entries))
        for row_idx, entry in enumerate(entries):
            values = [
                entry.get("time", ""), entry.get("kind", ""), entry.get("target", ""),
                entry.get("field", ""), entry.get("old", ""), entry.get("new", ""),
                entry.get("result", ""), entry.get("message", ""),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if col == 6:
                    if value == "成功":
                        item.setForeground(QBrush(QColor("#4ade80")))
                    elif value in ("失败", "部分失败"):
                        item.setForeground(QBrush(QColor("#ff8080")))
                self.table.setItem(row_idx, col, item)

    def _export(self) -> None:
        if not self.ctx.oplog.entries:
            QMessageBox.information(self, "暂无日志", "没有可导出的操作日志。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "导出操作日志", "操作日志.xlsx", "Excel (*.xlsx)"
        )
        if not path:
            return
        try:
            self.ctx.oplog.export_excel(path)
            QMessageBox.information(self, "已导出", path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))
