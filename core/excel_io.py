"""Excel/CSV 导入导出。"""
from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import DeviceRow

TEMPLATE_HEADERS = ["监控点编码", "设备编码", "设备IP", "通道号", "账号", "密码", "新名称", "备注"]

HEADER_ALIASES = {
    "camera_code": ["监控点编码", "监控点编号", "cameraIndexCode", "cameraindexcode", "编码"],
    "device_code": ["设备编码", "设备编号", "encodeDevIndexCode", "encodedevindexcode"],
    "ip": ["设备ip", "ip地址", "ip", "设备地址"],
    "channel": ["通道号", "通道", "channelNo", "channelno"],
    "user": ["账号", "用户名", "userName", "username"],
    "password": ["密码", "password", "pwd"],
    "new_name": ["新名称", "新监控点名称", "目标名称", "名称", "cameraName", "cameraname"],
    "note": ["备注", "说明", "note"],
}

_HEAD_FILL = PatternFill("solid", fgColor="1F3A5F")
_THIN = Side(style="thin", color="334155")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _style_header(ws, headers: list[str]) -> None:
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = _HEAD_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _BORDER
    ws.freeze_panes = "A2"


def write_template(path: str | Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "设备名称导入"
    _style_header(ws, TEMPLATE_HEADERS)
    widths = [26, 26, 16, 10, 14, 14, 30, 30]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width

    guide = wb.create_sheet("填写说明")
    instructions = [
        ["列名", "说明"],
        ["监控点编码", "平台监控点唯一编码，优先级最高；有值时按此匹配"],
        ["设备编码", "监控点所属编码设备编码，与通道号组合匹配"],
        ["设备IP", "设备 ISAPI 访问地址；平台未返回 IP 时必须填写"],
        ["通道号", "设备通道号，缺省为 1"],
        ["账号", "设备 ISAPI 账号，留空则使用工具中的默认账号"],
        ["密码", "设备 ISAPI 密码，留空则使用工具中的默认密码"],
        ["新名称", "要同步到的目标名称，必填"],
        ["备注", "可选，仅作记录"],
        ["匹配顺序", "监控点编码 → 设备编码+通道号 → 设备IP+通道号"],
    ]
    for row in instructions:
        guide.append(row)
    for cell in guide[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = _HEAD_FILL
    guide.column_dimensions["A"].width = 18
    guide.column_dimensions["B"].width = 70
    for row in guide.iter_rows(min_row=2, max_row=guide.max_row, max_col=2):
        row[1].alignment = Alignment(wrap_text=True, vertical="center")
    wb.save(path)


def _map_headers(raw_headers: list[str]) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for idx, header in enumerate(raw_headers):
        name = str(header or "").strip()
        if not name:
            continue
        lowered = name.lower()
        for field, aliases in HEADER_ALIASES.items():
            if any(lowered == str(alias).lower() for alias in aliases):
                mapping[idx] = field
                break
    return mapping


def _open_workbook(path: Path):
    if path.suffix.lower() in (".csv", ".txt"):
        return None
    return load_workbook(path, read_only=True, data_only=True)


def read_import(path: str | Path) -> list[dict]:
    file_path = Path(path)
    records: list[dict] = []
    wb = _open_workbook(file_path)
    if wb is None:
        raw = file_path.read_bytes()
        text = None
        for encoding in ("utf-8-sig", "gbk", "utf-8"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("无法识别 CSV 文件编码")
        rows = list(csv.reader(text.splitlines()))
        if not rows:
            return records
        mapping = _map_headers(rows[0])
        for values in rows[1:]:
            records.append(_record_from_row(values, mapping))
        return [r for r in records if any(r.values())]

    try:
        ws = wb.active
        iterator = ws.iter_rows(values_only=True)
        try:
            header_row = next(iterator)
        except StopIteration:
            return records
        mapping = _map_headers([str(h) if h is not None else "" for h in header_row])
        for values in iterator:
            records.append(_record_from_row(list(values), mapping))
    finally:
        wb.close()
    return [r for r in records if any(r.values())]


def _record_from_row(values: list, mapping: dict[int, str]) -> dict:
    record: dict = {}
    for idx, field in mapping.items():
        if idx >= len(values):
            continue
        value = values[idx]
        if value is None:
            continue
        record[field] = str(value).strip()
    return record


def export_rows(path: str | Path, rows: list[DeviceRow], title: str = "设备清单") -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:30]
    headers = [
        "监控点编码", "平台监控点名称", "设备编码", "设备名称", "区域",
        "设备IP", "通道号", "设备通道名称", "OSD名称", "基准",
        "目标名称", "设备账号", "执行状态", "错误信息",
    ]
    _style_header(ws, headers)
    for row in rows:
        ws.append([
            row.camera_index_code,
            row.camera_name,
            row.encode_dev_index_code,
            row.device_name,
            row.display_region(),
            row.device_ip,
            row.channel_no,
            row.channel_name,
            row.osd_text,
            row.basis,
            row.target_name,
            row.device_user,
            row.status,
            row.last_error,
        ])
    widths = [24, 30, 24, 24, 18, 16, 10, 26, 26, 10, 30, 14, 14, 40]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(headers)):
        for cell in row:
            cell.border = _BORDER
            cell.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"
    wb.save(path)


def export_unmatched(path: str | Path, records: list[dict]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "未匹配记录"
    headers = ["监控点编码", "设备编码", "设备IP", "通道号", "新名称", "原因"]
    _style_header(ws, headers)
    for rec in records:
        ws.append([
            rec.get("camera_code", ""),
            rec.get("device_code", ""),
            rec.get("ip", ""),
            rec.get("channel", ""),
            rec.get("new_name", ""),
            rec.get("reason", ""),
        ])
    widths = [26, 26, 16, 10, 30, 30]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    wb.save(path)
