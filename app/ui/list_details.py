"""A table with an optional detail pane for the current selection."""
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from .design_tokens import SIZE, SPACE


class ListDetails(QWidget):
    def __init__(self, table, details, label):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE['xs'])
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(SPACE['xs'])
        self.toggle = QPushButton(label)
        self.toggle.setObjectName('listDetailsToggle')
        self.toggle.setCheckable(True)
        bar.addStretch()
        bar.addWidget(self.toggle)
        layout.addLayout(bar)
        self.panes = QBoxLayout(QBoxLayout.TopToBottom)
        self.panes.setSpacing(SPACE['xs'])
        self.panes.addWidget(table, 3)
        self.panes.addWidget(details, 2)
        layout.addLayout(self.panes, 1)
        self.toggle.toggled.connect(details.setVisible)
        details.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        direction = (QBoxLayout.LeftToRight if self.width() >= SIZE['detailColumnsWidth']
                     else QBoxLayout.TopToBottom)
        if self.panes.direction() != direction:
            self.panes.setDirection(direction)
