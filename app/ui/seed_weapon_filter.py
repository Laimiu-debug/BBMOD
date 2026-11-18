"""Named-loot rules. The list displays committed rules; the dialog owns its draft."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QCheckBox, QCompleter, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLayout, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
    QStyle, QVBoxLayout, QWidget,
)

from core.item_inspector import catalog
from core.seedgen.weapon_rating import RATING_EXPLANATION
from core.seedgen.weapons import WEAPON_CHOICES, WeaponRequirement, weapon_filter_condition
from .design_tokens import SIZE, SPACE
from .equipment_art import item_icon
from .filter_controls import FilterSpinBox
from .readable_combo import ReadableComboBox


THRESHOLDS = (
    ('damage', '伤害品质', '%'), ('penetration', '穿甲品质', '%'),
    ('score', '实用评分', '分'), ('quality', '词条平均品质', '%'),
)
RULE_LIMIT = 20
WEAPON_ART = {key: item['source'] for key, item in catalog().items() if key in WEAPON_CHOICES}


class WeaponThumbnail(QLabel):
    def __init__(self, weapon, size):
        super().__init__()
        self.size_px = size
        self.setFixedSize(size + 2 * SPACE['xs'], size + 2 * SPACE['xs'])
        self.setObjectName('inventorySlot')
        self.setAlignment(Qt.AlignCenter)
        self.set_weapon(weapon)

    def set_weapon(self, weapon):
        self.setPixmap(item_icon(WEAPON_ART.get(weapon), 'swords').pixmap(self.size_px, self.size_px))


def stored_rule(value):
    value = value if isinstance(value, dict) else {}
    weapon = value.get('weapon')
    count = value.get('count')
    thresholds = {}
    for key, _, _ in THRESHOLDS:
        number = value.get(key)
        thresholds[key] = number if type(number) is int and 0 <= number <= 100 else None
    return WeaponRequirement(weapon if isinstance(weapon, str) and weapon in WEAPON_CHOICES else 'weapon',
                             count if type(count) is int and 1 <= count <= 200 else 1, **thresholds)


def summary(rule):
    limits = [f'{label} ≥{getattr(rule, key)}{unit}' for key, label, unit in THRESHOLDS
              if getattr(rule, key) is not None]
    return '  ·  '.join(limits) if limits else '属性不限'


class WeaponRequirementDialog(QDialog):
    Removed = 2

    def __init__(self, rule, index, can_remove, parent):
        super().__init__(parent)
        self.setWindowTitle('添加武器条件' if index is None else f'编辑第 {index + 1} 条武器条件')
        self.result_rule = None
        root = QVBoxLayout(self)
        root.setContentsMargins(*[SPACE['lg']] * 4)
        root.setSpacing(SPACE['md'])
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        layout.setSpacing(SPACE['md'])
        self.weapon = ReadableComboBox()
        self.weapon.setEditable(True)
        self.weapon.setInsertPolicy(ReadableComboBox.NoInsert)
        for key, name in WEAPON_CHOICES.items():
            self.weapon.addItem(name, key)
        self.weapon.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.weapon.completer().setFilterMode(Qt.MatchContains)
        self.weapon.completer().setCaseSensitivity(Qt.CaseInsensitive)
        self.weapon.setCurrentIndex(self.weapon.findData(rule.weapon))
        self.weapon.lineEdit().setPlaceholderText('输入名称搜索武器')
        self.weapon.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        header = QFrame()
        header.setObjectName('ruleEditorBanner')
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(SPACE['sm'], SPACE['xs'], SPACE['md'], SPACE['xs'])
        thumbnail = WeaponThumbnail(rule.weapon, SIZE['editorIcon'])
        self.weapon.currentIndexChanged.connect(lambda: thumbnail.set_weapon(self.weapon.currentData()))
        header_layout.addWidget(thumbnail)
        heading = QLabel('新增武器条件' if index is None else f'武器条件 · 第 {index + 1} 条')
        heading.setObjectName('bannerHeading')
        header_layout.addWidget(heading, 1)
        layout.addWidget(header)
        primary = QGridLayout()
        primary.setHorizontalSpacing(SPACE['lg'])
        primary.setVerticalSpacing(SPACE['xs'])
        primary.setColumnStretch(0, 3)
        primary.setColumnStretch(1, 1)
        self.fields = {}
        self.add_field(primary, 0, 0, '武器类型', self.weapon)
        self.add_field(primary, 0, 1, '至少件数', self.numeric('count', rule.count, 1, 200))
        layout.addLayout(primary)
        heading = QLabel('属性下限')
        heading.setObjectName('sectionHeading')
        layout.addWidget(heading)
        secondary = QGridLayout()
        secondary.setHorizontalSpacing(SPACE['lg'])
        secondary.setVerticalSpacing(SPACE['xs'])
        for pos, (key, label, unit) in enumerate(THRESHOLDS):
            field = self.numeric(key, getattr(rule, key), 0, 100)
            self.add_field(secondary, (pos // 2) * 3, pos % 2, f'{label}（{unit}）', field)
        secondary.setRowMinimumHeight(2, SPACE['sm'])
        layout.addLayout(secondary)
        explanation = QLabel('留空表示不限。伤害或穿甲填 0，表示必须带有该词条。')
        explanation.setObjectName('muted')
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        self.error = QLabel()
        self.error.setObjectName('formError')
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        self.scroll = QScrollArea()
        self.scroll.setObjectName('ruleEditorScroll')
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(body)
        root.addWidget(self.scroll, 1)
        actions = QHBoxLayout()
        self.remove = QPushButton('移除此条')
        self.remove.setObjectName('removeRule')
        self.remove.setVisible(can_remove)
        self.remove.setAutoDefault(False)
        self.remove.clicked.connect(lambda: self.done(self.Removed))
        actions.addWidget(self.remove)
        actions.addStretch()
        self.cancel = QPushButton('取消')
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)
        actions.addWidget(self.cancel)
        self.save = QPushButton('添加条件' if index is None else '保存修改')
        self.save.setProperty('primary', True)
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        actions.addWidget(self.save)
        root.addLayout(actions)
        frame = self.style().pixelMetric(QStyle.PM_MdiSubWindowFrameWidth)
        chrome = self.style().pixelMetric(QStyle.PM_TitleBarHeight) + 2 * frame
        available = self.screen().availableGeometry()
        inset = 2 * SPACE['lg']
        width = max(SIZE['editorWidth'], body.minimumSizeHint().width() + inset,
                    actions.minimumSize().width() + inset)
        height = body.sizeHint().height() + actions.sizeHint().height() + inset + root.spacing()
        self.resize(min(width, available.width() - SPACE['sm']), min(height, available.height() - chrome))
        self.weapon.setFocus()

    def numeric(self, key, value, low, high):
        field = QLineEdit('' if value is None else str(value))
        field.setValidator(QIntValidator(low, high, field))
        field.setPlaceholderText('不限' if low == 0 else f'{low}–{high}')
        field.setObjectName(f'rule_{key}')
        self.fields[key] = field
        return field

    @staticmethod
    def add_field(grid, row, column, name, widget):
        label = QLabel(name)
        label.setBuddy(widget)
        widget.setAccessibleName(name)
        grid.addWidget(label, row, column)
        grid.addWidget(widget, row + 1, column)

    def invalid(self, field, message):
        self.error.setText(message)
        self.error.show()
        field.setFocus()
        self.scroll.ensureWidgetVisible(field)

    def accept(self):
        index = self.weapon.findText(self.weapon.currentText().strip(), Qt.MatchFixedString)
        if index < 0:
            self.invalid(self.weapon, '请从搜索结果中选择武器类型。')
            return
        values = {}
        for key, field in self.fields.items():
            if not field.text() and key != 'count':
                values[key] = None
            elif field.hasAcceptableInput():
                values[key] = field.validator().locale().toInt(field.text())[0]
            else:
                limits = '1 至 200' if key == 'count' else '0 至 100'
                self.invalid(field, f'请在「{field.accessibleName()}」输入 {limits} 的整数。')
                return
        self.result_rule = WeaponRequirement(self.weapon.itemData(index), **values)
        super().accept()


class SeedWeaponFilter(QWidget):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.editor = None
        self.page = 0
        self.page_size = SIZE['requirementsPerPage']
        self.compact = False
        self.edit_buttons = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACE['md'], SPACE['sm'], SPACE['md'], SPACE['sm'])
        layout.setSpacing(SPACE['sm'])
        options = QHBoxLayout()
        self.total_enabled = QCheckBox('红装总数至少')
        self.total_enabled.setObjectName('named_total_enabled')
        self.total_enabled.setToolTip('营地里的红甲、红盔、红盾和红武合计。')
        self.total = FilterSpinBox()
        self.total.setObjectName('named_total')
        self.total.setAccessibleName('红装总数下限')
        self.total.setRange(1, 200)
        self.total.setValue(20)
        self.total.setSuffix(' 件')
        options.addWidget(self.total_enabled)
        options.addWidget(self.total)
        options.addSpacing(SPACE['md'])
        self.weapons_enabled = QCheckBox('限定武器')
        self.weapons_enabled.setObjectName('named_weapons_enabled')
        self.match = ReadableComboBox()
        self.match.setObjectName('named_weapons_match')
        self.match.setAccessibleName('武器条件匹配方式')
        self.match.addItem('满足全部条件', 'all')
        self.match.addItem('满足任一条件', 'any')
        options.addWidget(self.weapons_enabled)
        options.addWidget(self.match)
        options.addStretch()
        self.explain = QPushButton('红武评分说明')
        self.explain.clicked.connect(self._explanation)
        layout.addLayout(options)

        self.rules_panel = QWidget()
        panel = QVBoxLayout(self.rules_panel)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.setSpacing(SPACE['xs'])
        bar = QHBoxLayout()
        self.heading = QLabel()
        self.heading.setObjectName('sectionHeading')
        bar.addWidget(self.heading, 1)
        self.add = QPushButton('＋ 添加条件')
        self.add.setObjectName('add_weapon_requirement')
        self.add.clicked.connect(lambda: self.open_editor())
        bar.addWidget(self.explain)
        bar.addWidget(self.add)
        panel.addLayout(bar)
        self.cards = QVBoxLayout()
        self.cards.setSpacing(SPACE['xs'])
        panel.addLayout(self.cards)
        self.pager = QWidget()
        paging = QHBoxLayout(self.pager)
        paging.setContentsMargins(0, 0, 0, 0)
        paging.addStretch()
        self.previous = QPushButton('上一页')
        self.next = QPushButton('下一页')
        self.page_label = QLabel()
        self.previous.clicked.connect(lambda: self.show_page(self.page - 1))
        self.next.clicked.connect(lambda: self.show_page(self.page + 1))
        for widget in (self.previous, self.page_label, self.next):
            paging.addWidget(widget)
        panel.addWidget(self.pager)
        layout.addWidget(self.rules_panel)
        self.hint = QLabel()
        self.hint.setObjectName('muted')
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self._restore(settings.get('seed_lair_filter', {}))
        self.show_page(0)
        for signal in (self.total_enabled.toggled, self.weapons_enabled.toggled,
                       self.total.valueChanged, self.match.currentIndexChanged):
            signal.connect(self._changed)
        self._refresh()

    def _restore(self, values):
        values = values if isinstance(values, dict) else {}
        modern = values.get('version') == 2
        self.total_enabled.setChecked(values.get('total_enabled', True) is True if modern
                                      else values.get('kind') != 'weapon')
        self.weapons_enabled.setChecked(values.get('weapons_enabled') is True if modern
                                        else values.get('kind') == 'weapon')
        total = values.get('total')
        if type(total) is int and 1 <= total <= 200:
            self.total.setValue(total)
        self.match.setCurrentIndex(int(values.get('match') == 'any'))
        rows = values.get('rows') if modern else [values]
        self.rows = [stored_rule(row) for row in rows[:RULE_LIMIT]] if isinstance(rows, list) else []
        if not self.rows:
            self.rows.append(WeaponRequirement())

    def fit_page(self, capacity, compact):
        if self.compact != compact:
            self.compact = compact
            self._refresh()
        if capacity != self.page_size:
            first = self.page * self.page_size
            self.page_size = capacity
            self.show_page(first // capacity)

    def show_page(self, page, focus=None):
        per_page = self.page_size
        last_page = (len(self.rows) - 1) // per_page
        self.page = max(0, min(page, last_page))
        while self.cards.count():
            card = self.cards.takeAt(0).widget()
            card.hide()
            card.deleteLater()
        self.edit_buttons.clear()
        start = self.page * per_page
        for index, rule in enumerate(self.rows[start:start + per_page], start):
            card = QFrame()
            card.setObjectName('ruleCard')
            row = QHBoxLayout(card)
            row.setContentsMargins(SPACE['md'], SPACE['xs'], SPACE['sm'], SPACE['xs'])
            row.setSpacing(SPACE['md'])
            row.addWidget(WeaponThumbnail(rule.weapon, SIZE['ruleIcon']))
            title = QLabel(f'{WEAPON_CHOICES[rule.weapon]}  × {rule.count}')
            title.setObjectName('ruleName')
            title.setWordWrap(True)
            row.addWidget(title, 1)
            limits = QLabel(summary(rule))
            limits.setWordWrap(True)
            limits.setObjectName('ruleLimits')
            row.addWidget(limits, 3)
            edit = QPushButton('编辑')
            edit.setMinimumHeight(SIZE['controlTarget'])
            edit.setAccessibleName(f'编辑第 {index + 1} 条：{title.text()}')
            edit.clicked.connect(lambda checked=False, target=index: self.open_editor(target))
            row.addWidget(edit)
            self.cards.addWidget(card)
            self.edit_buttons.append(edit)
        self.heading.setText(f'武器条件（{len(self.rows)}）')
        self.page_label.setText(f'{self.page + 1} / {last_page + 1}')
        self.pager.setVisible(last_page > 0)
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(self.page < last_page)
        self.add.setEnabled(len(self.rows) < RULE_LIMIT)
        if focus is not None:
            self.edit_buttons[focus - start].setFocus(Qt.OtherFocusReason)

    def open_editor(self, index=None):
        if self.editor is not None or not self.weapons_enabled.isChecked():
            return
        if index is None and len(self.rows) >= RULE_LIMIT:
            return
        rule = self.rows[index] if index is not None else WeaponRequirement()
        dialog = WeaponRequirementDialog(rule, index, index is not None and len(self.rows) > 1, self)
        self.editor = dialog

        def finish(result):
            self.editor = None
            target = index
            if result == QDialog.Accepted:
                if index is None:
                    target = len(self.rows)
                    self.rows.append(dialog.result_rule)
                else:
                    self.rows[index] = dialog.result_rule
            elif result == dialog.Removed and index is not None and len(self.rows) > 1:
                del self.rows[index]
                target = min(index, len(self.rows) - 1)
            else:
                dialog.deleteLater()
                return
            self.show_page(target // self.page_size, focus=target)
            self._changed()
            dialog.deleteLater()

        dialog.finished.connect(finish)
        dialog.open()

    def _refresh(self):
        enabled = self.weapons_enabled.isChecked()
        self.total.setEnabled(self.total_enabled.isChecked())
        self.rules_panel.setVisible(enabled)
        self.match.setEnabled(enabled)
        if enabled:
            text = ('每条条件独立计数，同一件武器只计一次。' if self.match.currentData() == 'all'
                    else '满足其中一条武器条件即可。')
        else:
            text = ('勾选「限定武器」可指定武器种类和属性。' if self.total_enabled.isChecked()
                    else '请启用红装总数或武器条件。')
        self.hint.setText(text)
        self.match.setToolTip(text)
        self.hint.setVisible(not self.compact or not enabled)

    def _changed(self, *_):
        self._refresh()
        keys = ('weapon', 'count', *(key for key, _, _ in THRESHOLDS))
        self.settings.set('seed_lair_filter', {
            'version': 2, 'total_enabled': self.total_enabled.isChecked(),
            'weapons_enabled': self.weapons_enabled.isChecked(), 'total': self.total.value(),
            'match': self.match.currentData(), 'rows': [dict(zip(keys, rule.fields())) for rule in self.rows],
        })

    def conditions(self):
        return [weapon_filter_condition(self.rows if self.weapons_enabled.isChecked() else [],
                                        self.total.value() if self.total_enabled.isChecked() else 0,
                                        self.match.currentData())]

    def _explanation(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('红武评分与组合筛选说明')
        dialog.resize(680, 510)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit(RATING_EXPLANATION)
        text.setReadOnly(True)
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()
