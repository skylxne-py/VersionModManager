from __future__ import annotations

import sys
import traceback
from typing import Any, Callable

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


class TaskSignals(QObject):
    done = pyqtSignal(object)
    error = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)


class _Runnable(QRunnable):
    def __init__(self, fn, args, kwargs, signals: TaskSignals, wants_progress: bool):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = dict(kwargs)
        self._signals = signals
        if wants_progress:
            self._kwargs["progress"] = signals.progress.emit

    def run(self) -> None:
        try:
            result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # noqa: BLE001
            # no stderr in the windowed build
            if sys.stderr is not None:
                traceback.print_exc()
            message = str(exc) or exc.__class__.__name__
            try:
                self._signals.error.emit(message)
            except RuntimeError:
                pass
        else:
            try:
                self._signals.done.emit(result)
            except RuntimeError:
                pass


# keep signals alive until the task is done
_alive: set[TaskSignals] = set()


def run_task(
    fn: Callable[..., Any],
    *args: Any,
    on_done: Callable[[Any], None] | None = None,
    on_error: Callable[[str], None] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
    **kwargs: Any,
) -> TaskSignals:
    signals = TaskSignals()
    _alive.add(signals)
    if on_done is not None:
        signals.done.connect(on_done)
    if on_error is not None:
        signals.error.connect(on_error)
    if on_progress is not None:
        signals.progress.connect(on_progress)
    signals.done.connect(lambda *_: _alive.discard(signals))
    signals.error.connect(lambda *_: _alive.discard(signals))
    QThreadPool.globalInstance().start(_Runnable(fn, args, kwargs, signals, on_progress is not None))
    return signals


class Latest:
    def __init__(self) -> None:
        self._token = 0

    def next(self) -> int:
        self._token += 1
        return self._token

    def is_current(self, token: int) -> bool:
        return token == self._token
