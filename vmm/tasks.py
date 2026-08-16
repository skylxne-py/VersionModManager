"""Tiny helper for running blocking work off the UI thread."""

from __future__ import annotations

import sys
import traceback
from typing import Any, Callable

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


class TaskSignals(QObject):
    done = pyqtSignal(object)
    error = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)   # current, total, message


class _Runnable(QRunnable):
    def __init__(self, fn, args, kwargs, signals: TaskSignals, wants_progress: bool):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = dict(kwargs)
        self._signals = signals
        if wants_progress:
            self._kwargs["progress"] = signals.progress.emit

    def run(self) -> None:  # executed on a pool thread
        try:
            result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI
            # In a windowed frozen build stderr is None, so printing would raise
            # a second exception on top of the one we're reporting.
            if sys.stderr is not None:
                traceback.print_exc()
            message = str(exc) or exc.__class__.__name__
            try:
                self._signals.error.emit(message)
            except RuntimeError:
                pass  # receiver already gone
        else:
            try:
                self._signals.done.emit(result)
            except RuntimeError:
                pass


# Signal carriers must outlive the pool thread, so hold a strong reference.
_alive: set[TaskSignals] = set()


def run_task(
    fn: Callable[..., Any],
    *args: Any,
    on_done: Callable[[Any], None] | None = None,
    on_error: Callable[[str], None] | None = None,
    on_progress: Callable[[int, int, str], None] | None = None,
    **kwargs: Any,
) -> TaskSignals:
    """Run ``fn`` on the global thread pool and deliver results on the UI thread.

    If ``on_progress`` is given, ``fn`` is called with an extra ``progress``
    keyword it can call as ``progress(current, total, message)``.
    """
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
    """Guards against out-of-order async results (e.g. search-as-you-type).

    Callers bump the token before starting work and drop any result whose
    token is no longer current.
    """

    def __init__(self) -> None:
        self._token = 0

    def next(self) -> int:
        self._token += 1
        return self._token

    def is_current(self, token: int) -> bool:
        return token == self._token
