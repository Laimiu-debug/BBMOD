"""Shared desktop typography, icons, surfaces and form metrics."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QIcon, QPainter, QPalette, QPixmap, QLinearGradient, QPen
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QFrame, QHeaderView, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QVBoxLayout, QWidget,
)

from core.paths import resource_path
from core.appearance import Appearance, SETTINGS_KEY, normalize_appearance
from core.settings import Settings
from .design_tokens import COLOR, SIZE, SPACE, desktop_stylesheet

_font_families = None

INK, MUTED, RED, GREEN, GOLD = (COLOR[key] for key in ('text', 'muted', 'danger', 'success', 'brass'))
_ICONS = {
    "camp": '<path d="m4 26 12-20 12 20ZM16 6v20m-8 0 8-14 8 14M6 28h20"/><path d="M10 28v-3h12v3"/>',
    "swords": '<path d="m5 4 4 2 14 15-3 3L6 9Zm22 0-4 2-7 8m-3 4-5 5 3 3 5-6M7 20l6 6m7-4 6-5M5 28l3-3m16-1 3 4"/>',
    "shield": '<path d="M16 3c4 3 8 4 12 4l-2 13c-2 5-6 8-10 10C12 28 8 25 6 20L4 7c4 0 8-1 12-4Z"/><path d="M16 8v16m-5-11h10"/>',
    "book": '<path d="M16 8c-4-3-8-4-13-3v21c5-1 9 0 13 3 4-3 8-4 13-3V5c-5-1-9 0-13 3Zm0 0v21M7 11l5 1m-5 5 5 1m8-6 5-1m-5 7 5-1"/>',
    "compass": '<circle cx="16" cy="16" r="12"/><path d="m21 10-3 9-8 3 3-9ZM16 2v3m14 11h-3M16 30v-3M2 16h3"/>',
    "refresh": '<path d="M26 13A11 11 0 0 0 7 7l-3 4m0-8v8h8m-6 8a11 11 0 0 0 19 6l3-4m0 8v-8h-8"/>',
    "folder": '<path d="M3 9V5h10l4 4h12v17H3Zm0 4h26"/>',
    "download": '<path d="M16 3v17m-6-6 6 6 6-6M5 22v6h22v-6"/>',
    "play": '<path d="m10 5 17 11-17 11Z"/>',
    "stop": '<rect x="7" y="7" width="18" height="18" rx="1"/>',
    "check": '<path d="m5 17 7 7L28 7"/>',
    "close": '<path d="m8 8 16 16m0-16L8 24"/>',
    "save": '<path d="M5 3h19l5 5v21H3V3Zm4 0v9h14V3M9 29V18h14v11"/>',
    "warning": '<path d="m16 3 14 25H2Zm0 8v8m0 4v1"/>',
    "copy": '<path d="M11 9h17v20H11ZM5 23H3V3h18v2"/>',
    "layers": '<path d="M8 6c0-3 5-3 5 0v15h15v3c0 3-3 4-5 4H8c-3 0-4-2-4-5h4Zm4-2h11c3 0 4 2 4 5v2h-5m1-7v17M15 12h5m-5 4h5"/>',
    "message": '<path d="M4 5h24v17H14l-8 6v-6H4Z"/><path d="M9 11h14M9 16h10"/>',
    "archive": '<path d="M3 5h26v6H3Zm3 6v16h20V11m-14 5h8"/>',
    "settings": '<path d="m12 3 2 3h4l2-3 5 3-1 4 2 3 4 1v5l-4 1-2 3 1 4-5 2-2-3h-4l-2 3-5-2 1-4-2-3-4-1v-5l4-1 2-3-1-4Z"/><circle cx="16" cy="16" r="5"/>',
}


def crest() -> QIcon:
    return QIcon(str(resource_path("assets/bbmod.ico")))


def icon(name: str, color: str = INK, size: int = 24) -> QIcon:
    body = _ICONS.get(name, _ICONS["shield"])
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
    <g fill="none" stroke="{color}" stroke-width="2.2" stroke-linecap="round"
       stroke-linejoin="round">{body}</g></svg>'''
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def style_button(button: QPushButton, glyph: str, primary: bool = False) -> None:
    button.setIcon(icon(glyph, COLOR['onPrimary'] if primary else INK))
    button.setIconSize(QSize(SIZE['icon'], SIZE['icon']))
    button.setCursor(Qt.PointingHandCursor)
    if primary:
        button.setProperty("primary", True)


def style_table(table: QTableWidget) -> None:
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.verticalHeader().setVisible(False)
    fit_table_font(table)
    table.horizontalHeader().setMinimumSectionSize(64)


def fit_form_controls(root: QWidget) -> None:
    """Keep compact forms readable when minimum layout sizes are used."""
    controls = (QPushButton, QComboBox, QAbstractSpinBox, QLineEdit)
    for widget in root.findChildren(QWidget):
        if not isinstance(widget, controls):
            continue
        if isinstance(widget, QLineEdit) and isinstance(widget.parentWidget(), (QComboBox, QAbstractSpinBox)):
            continue  # Embedded editors use the surrounding control's size.
        widget.ensurePolished()
        minimum = widget.fontMetrics().height() + SPACE['xs']
        widget.setMinimumHeight(max(SIZE['controlTarget'], minimum))


def fit_table_font(table: QTableWidget) -> None:
    table.ensurePolished()
    height = max(SIZE['tableRowMin'], table.fontMetrics().height() + SPACE['lg'],
                 table.iconSize().height() + SPACE['sm'])
    table.verticalHeader().setMinimumSectionSize(height)
    table.verticalHeader().setDefaultSectionSize(height)
    header = table.horizontalHeader()
    label_font = QFont(header.font())
    label_font.setBold(True)
    metrics = QFontMetrics(label_font)
    minimums = {column: metrics.horizontalAdvance(table.horizontalHeaderItem(column).text()) + 24
                for column in range(table.columnCount()) if table.horizontalHeaderItem(column)}
    stretch_minimum = (64 if table.property('compactHeaders') else
                       max([64] + [width for column, width in minimums.items()
                                   if header.sectionResizeMode(column) == QHeaderView.Stretch]))
    header.setMinimumSectionSize(stretch_minimum)
    widths = getattr(table, '_bbmod_font_widths', {})
    for column, minimum in minimums.items():
        if header.sectionResizeMode(column) not in (QHeaderView.Interactive, QHeaderView.Fixed):
            continue
        current = table.columnWidth(column)
        original, last = widths.get(column, (current, current))
        if current != last:
            original = current  # Retain a column width the user dragged manually.
        fitted = max(original, minimum, stretch_minimum)
        table.setColumnWidth(column, fitted)
        widths[column] = (original, fitted)
    table._bbmod_font_widths = widths


class PanelChrome(QFrame):
    """Parchment ledger well used by page sections."""

    def __init__(self, object_name: str = 'paperWell', parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setFrameShape(QFrame.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACE['md'], SPACE['sm'], SPACE['md'], SPACE['sm'])
        layout.setSpacing(SPACE['sm'])

    def body(self) -> QVBoxLayout:
        return self.layout()


class PageHero(QFrame):
    """Compact branded strip for page intros without custom art."""

    def __init__(self, title: str = '', subtitle: str = '', parent=None):
        super().__init__(parent)
        self.setObjectName('pageToolbar')
        self.setFrameShape(QFrame.NoFrame)
        row = QHBoxLayout(self)
        row.setContentsMargins(SPACE['md'], SPACE['sm'], SPACE['md'], SPACE['sm'])
        row.setSpacing(SPACE['sm'])
        text = QVBoxLayout()
        text.setSpacing(SPACE['xxs'])
        self.title = QLabel(title)
        self.title.setObjectName('sectionHeading')
        self.subtitle = QLabel(subtitle)
        self.subtitle.setObjectName('muted')
        self.subtitle.setWordWrap(True)
        text.addWidget(self.title)
        text.addWidget(self.subtitle)
        row.addLayout(text, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(SPACE['sm'])
        row.addLayout(self.actions)


class CampHeader(QWidget):
    """Dashboard hero: full-bleed camp painting with left-hand briefing fade."""

    def __init__(self):
        super().__init__()
        self.setObjectName('campStatus')
        self.setMinimumHeight(SIZE['campHeroMin'])
        self.setMaximumHeight(SIZE['campHeroMax'])
        self.art = QPixmap(str(resource_path('assets/camp-painted.png')))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        base = QColor(COLOR['shellPanel'])
        painter.fillRect(self.rect(), base)
        if not self.art.isNull():
            scene = self.art.scaled(
                max(self.width(), int(self.height() * 2.4)), self.height(),
                Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            x = max(0, self.width() - scene.width())
            painter.drawPixmap(x, 0, scene)
            fade = QLinearGradient(0, 0, self.width() * 0.72, 0)
            left = QColor(COLOR['shellPanel'])
            mid = QColor(COLOR['shellPanel'])
            mid.setAlpha(170)
            right = QColor(COLOR['shellPanel'])
            right.setAlpha(20)
            fade.setColorAt(0, left)
            fade.setColorAt(0.45, mid)
            fade.setColorAt(1, right)
            painter.fillRect(self.rect(), fade)
        rim = QPen(QColor(COLOR['brass']))
        rim.setWidth(1)
        painter.setPen(rim)
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()


def font_families() -> tuple[str, str]:
    global _font_families
    if _font_families is not None:
        return _font_families
    font_id = QFontDatabase.addApplicationFont(str(resource_path("localization/NotoSansSC-Regular.ttf")))
    families = QFontDatabase.applicationFontFamilies(font_id)
    family = families[0] if families else "Microsoft YaHei UI"
    title_id = QFontDatabase.addApplicationFont(str(resource_path("assets/Cinzel.ttf")))
    title_families = QFontDatabase.applicationFontFamilies(title_id)
    title_family = title_families[0] if title_families else family
    _font_families = (family, title_family)
    return _font_families


def resolve_appearance(value) -> Appearance:
    preferences = normalize_appearance(value)
    fallback, _ = font_families()
    available = {name.casefold(): name for name in QFontDatabase.families(QFontDatabase.SimplifiedChinese)}
    return Appearance(available.get(preferences.font_family.casefold(), fallback), preferences.font_size)


def css_family(family: str) -> str:
    return '"' + family.replace('\\', '\\\\').replace('"', '\\"') + '"'


def typography_stylesheet(preferences: Appearance) -> str:
    _, title_family = font_families()
    return desktop_stylesheet(preferences.font_size, css_family(preferences.font_family), css_family(title_family))


def apply_theme(app: QApplication, preferences=None) -> Appearance:
    if preferences is None:
        preferences = Settings().get(SETTINGS_KEY)
    if isinstance(preferences, Appearance):
        preferences = preferences.to_dict()
    preferences = resolve_appearance(preferences)
    if not app.property('bbmodThemeReady'):
        app.setStyle("Fusion")
        app.setProperty('bbmodThemeReady', True)
    app.setFont(QFont(preferences.font_family, preferences.font_size))
    app.setWindowIcon(crest())
    pal = QPalette()
    for role, color in {
        QPalette.Window: COLOR['surface'], QPalette.WindowText: INK,
        QPalette.Base: COLOR['field'], QPalette.AlternateBase: COLOR['alternate'],
        QPalette.Text: INK, QPalette.Button: COLOR['button'], QPalette.ButtonText: INK,
        QPalette.Highlight: COLOR['selection'], QPalette.HighlightedText: COLOR['onSelection'],
        QPalette.ToolTipBase: COLOR['shellPanel'], QPalette.ToolTipText: COLOR['onShell'],
        QPalette.PlaceholderText: MUTED,
    }.items():
        pal.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(COLOR['onDisabled']))
    app.setPalette(pal)
    app.setStyleSheet(typography_stylesheet(preferences))
    app.setProperty('bbmodAppearance', preferences.to_dict())
    for widget in app.allWidgets():
        if isinstance(widget, QTableWidget):
            fit_table_font(widget)
        elif widget.objectName() == 'seedPage':
            fit_form_controls(widget)
    return preferences
