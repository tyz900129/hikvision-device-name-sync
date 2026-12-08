"""后台任务线程。"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QMessageBox


class WorkerContext:
    def __init__(self, worker: "TaskWorker") -> None:
        self._worker = worker

    def progress(self, current: int, total: int, text: str = "") -> None:
        self._worker.progress.emit(current, total, text)

    def row(self, payload: object) -> None:
        self._worker.row_result.emit(payload)


class TaskWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)
    row_result = Signal(object)

    def __init__(self, fn: Callable[[WorkerContext], object], parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401
        try:
            result = self._fn(WorkerContext(self))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc) or exc.__class__.__name__)
            return
        self.succeeded.emit(result)


class TaskMixin:
    """给页面提供统一的后台任务启动入口。"""

    def start_task(
        self,
        fn: Callable[[WorkerContext], object],
        on_ok: Callable[[object], None],
        on_err: Callable[[str], None] | None = None,
        on_progress: Callable[[int, int, str], None] | None = None,
        on_row: Callable[[object], None] | None = None,
    ) -> TaskWorker:
        if not hasattr(self, "_tasks"):
            self._tasks = []
        worker = TaskWorker(fn, self)
        worker.succeeded.connect(on_ok)
        if on_err is not None:
            worker.failed.connect(on_err)
        else:
            worker.failed.connect(lambda msg: QMessageBox.warning(self, "操作失败", msg))
        if on_progress is not None:
            worker.progress.connect(on_progress)
        if on_row is not None:
            worker.row_result.connect(on_row)
        def _cleanup() -> None:
            if worker in self._tasks:
                self._tasks.remove(worker)
            worker.deleteLater()
        worker.finished.connect(_cleanup)
        self._tasks.append(worker)
        worker.start()
        return worker
