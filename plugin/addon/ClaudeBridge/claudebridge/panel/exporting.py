"""The strip above the text field that shows a running export: what, which step, how long, and a way to stop it."""

from __future__ import annotations

import time
from typing import Any

from PySide import QtCore, QtWidgets

from ..printkit import running
from .activity import _clock


class ExportMixin:
    def _build_export_bar(self) -> Any:
        self.export_bar = QtWidgets.QFrame()
        self.export_bar.setObjectName("card")
        lay = QtWidgets.QVBoxLayout(self.export_bar)
        lay.setContentsMargins(12, 8, 8, 8)
        lay.setSpacing(4)
        self.export_row = row = QtWidgets.QBoxLayout(QtWidgets.QBoxLayout.LeftToRight)
        row.setSpacing(6)
        words = QtWidgets.QVBoxLayout()
        words.setSpacing(1)
        self.export_title, self.export_step = QtWidgets.QLabel(), QtWidgets.QLabel()
        self.export_step.setObjectName("muted")
        for w in (self.export_title, self.export_step):
            w.setTextFormat(QtCore.Qt.PlainText)
            w.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
            words.addWidget(w)
        row.addLayout(words, 1)
        self.export_open = QtWidgets.QPushButton("Open folder")
        self.export_open.clicked.connect(lambda *_: self._export_clicked("open"))
        self.export_end = QtWidgets.QPushButton("Cancel")
        self.export_end.clicked.connect(lambda *_: self._export_clicked("end"))
        buttons = QtWidgets.QHBoxLayout()
        buttons.setSpacing(6)
        for b in (self.export_open, self.export_end):
            b.setObjectName("pill")
            buttons.addWidget(b)
        buttons.addStretch(1)
        row.addLayout(buttons)
        lay.addLayout(row)
        self.export_progress = QtWidgets.QProgressBar()
        self.export_progress.setTextVisible(False)
        self.export_progress.setRange(0, 1000)
        lay.addWidget(self.export_progress)
        self.export_bar.hide()
        self.export_job: running.Job | None = None
        return self.export_bar

    def _show_export(self) -> None:
        """Called twice a second; the strip is there whether Claude works or not."""
        job = self.export_job = running.shown()
        self.export_bar.setVisible(job is not None)
        if job is None:
            return
        busy = job.state == "running"
        self.export_title.setText(job.title)
        took = _clock((time.time() if busy else job.ended) - job.started)
        step = running.read(job.progress) if busy and job.progress else {}
        if busy:
            self.export_step.setText(f"{took} · {running.words(step) if job.progress else 'Working in the background'}")
            # without steps the bar only shows that something runs
            self.export_progress.setRange(0, 1000 if job.progress else 0)
            self.export_progress.setValue(max(15, round(1000 * running.share(step))))
        else:
            word = {"done": "Finished", "failed": "Failed", "stopped": "Stopped"}[job.state]
            self.export_step.setText(f"{word} after {took}" + (f" · {job.text}" if job.text else ""))
        # in a narrow chat the buttons go below the text, which would have no room left
        narrow = self.export_bar.width() < 340
        self.export_row.setDirection(QtWidgets.QBoxLayout.TopToBottom if narrow else QtWidgets.QBoxLayout.LeftToRight)
        self.export_title.setToolTip(self.export_title.text())
        self.export_step.setToolTip(self.export_step.text())
        self.export_progress.setVisible(busy)
        self.export_open.setVisible(job.state == "done" and bool(job.folder))
        self.export_end.setText("Cancel" if busy else "Close")

    def _export_clicked(self, what: str) -> None:
        from .dock import _open_path

        job = self.export_job
        if job is None:
            return
        if what == "open":
            _open_path(job.folder, False)
        elif job.state == "running":
            job.cancel()
        else:
            running.dismiss(job)
        self._show_export()
