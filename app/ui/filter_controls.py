"""Direct numeric entry for values in scrollable desktop forms."""
from PySide6.QtWidgets import QAbstractSpinBox, QDoubleSpinBox, QSpinBox


class _DirectEntry:
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)

    def wheelEvent(self, event):
        event.ignore()


class FilterSpinBox(_DirectEntry, QSpinBox):
    pass


class FilterDoubleSpinBox(_DirectEntry, QDoubleSpinBox):
    pass
