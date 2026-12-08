"""深色主题样式。"""
from __future__ import annotations

DARK_QSS = """
* {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI";
    font-size: 13px;
    color: #d7e0ea;
    outline: none;
}
QMainWindow, QWidget#Root, QDialog, QScrollArea, QScrollArea > QWidget > QWidget {
    background: #0f141b;
}
QFrame#Sidebar {
    background: #121821;
    border-right: 1px solid #223040;
}
QLabel#Brand {
    color: #eaf2ff;
    font-size: 16px;
    font-weight: 700;
}
QLabel#BrandSub {
    color: #6f8499;
    font-size: 11px;
}
QPushButton#NavButton {
    text-align: left;
    padding: 11px 16px;
    border: none;
    border-left: 3px solid transparent;
    border-radius: 0;
    background: transparent;
    color: #93a6ba;
    font-size: 14px;
}
QPushButton#NavButton:hover {
    background: #16202c;
    color: #eaf2ff;
}
QPushButton#NavButton:checked {
    background: #16202c;
    color: #eaf2ff;
    border-left: 3px solid #3d8bfd;
    font-weight: 600;
}
QFrame#Card {
    background: #131b25;
    border: 1px solid #223040;
    border-radius: 10px;
}
QLabel#CardTitle {
    color: #eaf2ff;
    font-size: 15px;
    font-weight: 700;
}
QLabel#CardSub {
    color: #7d92a8;
    font-size: 12px;
}
QLabel#PageTitle {
    color: #f2f7fd;
    font-size: 22px;
    font-weight: 700;
}
QLabel#PageSub {
    color: #7d92a8;
    font-size: 12px;
}
QLabel#Muted {
    color: #7d92a8;
}
QLabel#WarnText {
    color: #fbbf24;
}
QLabel#SuccessText {
    color: #4ade80;
}
QLabel#ErrorText {
    color: #ff6b6b;
}
QLabel#Chip {
    border-radius: 10px;
    padding: 3px 10px;
    background: #1c2735;
    color: #93a6ba;
    font-size: 11px;
}
QLabel#Chip[state="ok"] {
    background: #123526;
    color: #4ade80;
}
QLabel#Chip[state="warn"] {
    background: #3a2f14;
    color: #fbbf24;
}
QLabel#Chip[state="error"] {
    background: #3a1a1a;
    color: #ff6b6b;
}
QPushButton {
    background: #1b2634;
    border: 1px solid #2b3a4d;
    border-radius: 6px;
    padding: 7px 14px;
    color: #d7e0ea;
}
QPushButton:hover {
    background: #223146;
    border-color: #3d8bfd;
}
QPushButton:pressed {
    background: #182433;
}
QPushButton:disabled {
    color: #5b6b7c;
    border-color: #24303e;
    background: #141c26;
}
QPushButton[primary="true"] {
    background: #2f6fed;
    border-color: #2f6fed;
    color: #ffffff;
    font-weight: 600;
}
QPushButton[primary="true"]:hover {
    background: #3d8bfd;
}
QPushButton[primary="true"]:disabled {
    background: #1c2c4a;
    border-color: #1c2c4a;
    color: #6f8499;
}
QPushButton[danger="true"] {
    background: #6f2424;
    border-color: #a33a3a;
    color: #ffd9d9;
}
QPushButton[ghost="true"] {
    background: transparent;
    border-color: #2b3a4d;
    color: #9fb3c8;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #101822;
    border: 1px solid #2b3a4d;
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: #2f6fed;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #3d8bfd;
}
QLineEdit:disabled, QComboBox:disabled {
    color: #5b6b7c;
    background: #131b25;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #16202c;
    border: 1px solid #2b3a4d;
    selection-background-color: #1e3a5f;
    selection-color: #eaf2ff;
    outline: none;
}
QCheckBox, QRadioButton {
    spacing: 8px;
}
QCheckBox::indicator, QRadioButton::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid #3a4a5e;
    border-radius: 3px;
    background: #101822;
}
QCheckBox::indicator:checked {
    background: #2f6fed;
    border-color: #2f6fed;
}
QTableView {
    background: #111923;
    alternate-background-color: #141e2a;
    gridline-color: #223040;
    border: 1px solid #223040;
    border-radius: 6px;
    selection-background-color: #1e3a5f;
    selection-color: #eaf2ff;
}
QTableView::item {
    padding: 4px 6px;
}
QHeaderView::section {
    background: #172231;
    color: #93a6ba;
    border: none;
    border-right: 1px solid #223040;
    border-bottom: 1px solid #223040;
    padding: 7px 8px;
    font-weight: 600;
}
QTableCornerButton::section {
    background: #172231;
    border: none;
}
QScrollBar:vertical {
    background: #0f141b;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #2e3d4f;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: #3d5064;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    background: #0f141b;
    height: 10px;
}
QScrollBar::handle:horizontal {
    background: #2e3d4f;
    border-radius: 5px;
    min-width: 30px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
QProgressBar {
    background: #141e2a;
    border: 1px solid #223040;
    border-radius: 5px;
    text-align: center;
    color: #cfe0f0;
    height: 16px;
}
QProgressBar::chunk {
    background: #2f6fed;
    border-radius: 4px;
}
QGroupBox {
    border: 1px solid #223040;
    border-radius: 8px;
    margin-top: 14px;
    padding-top: 10px;
    background: #121a24;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: #9fb3c8;
    font-weight: 600;
}
QPlainTextEdit, QTextEdit {
    background: #0d141d;
    border: 1px solid #223040;
    border-radius: 6px;
    padding: 6px;
    color: #c7d5e4;
    selection-background-color: #2f6fed;
}
QToolTip {
    background: #16202c;
    color: #d7e0ea;
    border: 1px solid #2b3a4d;
    padding: 5px 8px;
}
QMessageBox {
    background: #131b25;
}
QStatusBar {
    background: #0d141d;
    border-top: 1px solid #223040;
}
QStatusBar QLabel {
    color: #6f8499;
    font-size: 11px;
}
QStatusBar::item {
    border: none;
}
QSplitter::handle {
    background: #223040;
}
"""
