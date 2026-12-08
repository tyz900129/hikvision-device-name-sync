"""操作日志：内存列表 + 本地 JSONL 追加 + Excel 导出。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from .config import LOG_DIR, ensure_dirs


class OpLog:
    def __init__(self) -> None:
        ensure_dirs()
        self.entries: list[dict] = []
        self._load_recent()

    @property
    def _file(self) -> Path:
        return LOG_DIR / f"ops-{datetime.now():%Y%m}.jsonl"

    def _load_recent(self, limit: int = 500) -> None:
        files = sorted(LOG_DIR.glob("ops-*.jsonl"))
        if not files:
            return
        try:
            lines = files[-1].read_text(encoding="utf-8").splitlines()[-limit:]
        except Exception:
            return
        for line in lines:
            try:
                self.entries.append(json.loads(line))
            except Exception:
                continue

    def add(
        self,
        kind: str,
        target: str,
        field: str,
        old: str,
        new: str,
        result: str,
        message: str = "",
    ) -> dict:
        entry = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "kind": kind,
            "target": target,
            "field": field,
            "old": old,
            "new": new,
            "result": result,
            "message": message,
        }
        self.entries.append(entry)
        try:
            with self._file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass
        return entry

    def export_excel(self, path: str | Path) -> None:
        wb = Workbook()
        ws = wb.active
        ws.title = "操作日志"
        headers = ["时间", "类型", "对象", "字段", "原值", "新值", "结果", "详情"]
        ws.append(headers)
        head_fill = PatternFill("solid", fgColor="1F3A5F")
        thin = Side(style="thin", color="334155")
        for cell in ws[1]:
            cell.font = Font(color="FFFFFF", bold=True)
            cell.fill = head_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for entry in self.entries:
            ws.append([
                entry.get("time", ""),
                entry.get("kind", ""),
                entry.get("target", ""),
                entry.get("field", ""),
                entry.get("old", ""),
                entry.get("new", ""),
                entry.get("result", ""),
                entry.get("message", ""),
            ])
        for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=8):
            for cell in row:
                cell.border = Border(bottom=thin)
                cell.alignment = Alignment(vertical="center", wrap_text=False)
        widths = [20, 12, 34, 14, 30, 30, 10, 40]
        for idx, width in enumerate(widths, start=1):
            ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width
        ws.freeze_panes = "A2"
        wb.save(path)
