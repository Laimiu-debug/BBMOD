"""Seed expedition: readable filters, persistent text notes and click-to-copy sharing."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, QSignalBlocker, QItemSelectionModel, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QCheckBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit, QMenu, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem, QProgressBar,
    QTextEdit, QVBoxLayout, QWidget,
)

from .readable_combo import ReadableComboBox as QComboBox
from .filter_controls import FilterDoubleSpinBox, FilterSpinBox
from .design_tokens import SIZE, SPACE
from .readable_label import ReadableLabel
from .active_tabs import ActivePageTabs as SeedWorkspaces, WorkspacePage
from core import game as game_mod
from core.paths import resource_path
from core.seedgen.config_emitter import (
    ATTRIBUTES, CampaignConfig, CommonConfig, OriginConfig, ORIGIN_LABELS, ROLE_LABELS,
    DIFFICULTY_LABELS, BUDGET_LABELS,
    SCORE_EXPLANATION, SeedGenConfig, brother_condition, score_condition,
)
from core.seedgen.log_watcher import SeedResult, import_seed_log
from core.seedgen.orchestrator import SeedGenOrchestrator, StopLimits
from core.seedgen.library import SeedLibrary
from core.seedgen.protocol import seed_key, share_payload
from core.seedgen.sharing import publish_seed, PUBLIC_SITE
from core.seedgen.traits import trait_label, validate_traits
from core.seedgen.brother_rating import rating_rules
from core.seedgen.stars import validate_star_filters
from core.seedgen.presentation import (
    FORMATS, OPENERS, format_collection, format_seed, highlights, note_key, raw_record,
)
from .app_context import AppContext
from .theme import fit_form_controls, style_button, style_table
from .seed_trait_dialog import SeedTraitDialog
from .seed_star_dialog import SeedStarDialog
from .seed_weapon_filter import SeedWeaponFilter
from .workers import Worker, track
from .seed_share_worker import SeedShareWorker
from .seed_poll_worker import SeedPollWorker
from core.seedgen.mod_origins import AFEI_ORIGIN
from core.seedgen.offline import OfflineSeedSearch, ORIGINS as OFFLINE_ORIGINS, supports as offline_supports

PAYLOAD_DIR = resource_path("seedgen/payload")
MODE_LABELS = {
    "人物 + 地图": "bro_map", "只找开局兄弟（快）": "bro_only",
    "只找地图": "map_only", "只找红装": "lair_only",
    "地图 + 红装": "map_lair",
    "人物 + 红装": "bro_lair", "人物 + 地图 + 红装": "all",
}
LIBRARY_PAGE_SIZE = 500


def spin(minimum=0, maximum=200, value=0, unlimited=False):
    widget = FilterSpinBox()
    widget.setRange(minimum, maximum)
    widget.setValue(value)
    if unlimited:
        widget.setSpecialValueText("不限")
    return widget


def labeled_row(layout, label, widget, stretch=1):
    caption = QLabel(label)
    layout.addWidget(caption)
    layout.addWidget(widget, stretch)
    return caption


class SeedGenPage(WorkspacePage):
    error_report_ready = Signal(object)

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.setObjectName("seedPage")
        self.ctx = ctx
        self.orch: SeedGenOrchestrator | None = None
        self._poll_worker: SeedPollWorker | None = None
        self.results: list[SeedResult] = []
        self._automatic_stop_failed = False
        self._error_reported = False
        self._seed_process_seen = False
        self._startup_report_probe_elapsed = -10
        self._stopping = False
        if getattr(ctx, 'game_session', None) is not None:
            ctx.game_session.changed.connect(self._seed_game_state_changed)
        self._import_worker: Worker | None = None
        self._share_worker: SeedShareWorker | None = None
        self._share_active = False
        self._share_report = None
        self._single_share = False
        self.library = None
        self._library_error = ""
        self._trash_mode = False
        self._view_results = []
        self._result_indexes = {}
        self._library_source = self.results
        self._source_indexes = self._result_indexes
        self._filtered_results = self.results
        self._filtered_positions = {}
        self._search_query = ""
        self._library_page = 0
        limits = ctx.settings.get("seed_stop_limits", {})
        try:
            self._limits = StopLimits(**limits) if isinstance(limits, dict) else StopLimits()
        except (TypeError, ValueError):
            self._limits = StopLimits()
        folder = ctx.settings.get("seed_log_directory", "")
        self._log_directory = Path(folder) if isinstance(folder, str) and folder else None
        self.extra_attributes: dict[str, int] = {}
        self.required_traits, self.excluded_traits, self.trait_match = [], [], 'all'
        self.star_min, self.star_max, self.star_ranges = 0, 24, {}
        saved_stars = ctx.settings.get('seed_stars', {})
        if isinstance(saved_stars, dict):
            try:
                low, high = saved_stars.get('minimum', 0), saved_stars.get('maximum', 24)
                ranges = validate_star_filters(low, high, saved_stars.get('attributes', {}))
                self.star_min, self.star_max, self.star_ranges = low, high, ranges
            except ValueError:
                pass
        saved_traits = ctx.settings.get('seed_traits', {})
        if isinstance(saved_traits, dict):
            try:
                required, excluded = validate_traits(saved_traits.get('required', []), saved_traits.get('excluded', []), saved_traits.get('match', 'all'))
                self.required_traits, self.excluded_traits = required, excluded
                self.trait_match = saved_traits.get('match', 'all')
            except ValueError:
                pass
        saved_notes = ctx.settings.get("seed_notes", {})
        self.notes = {str(k): v for k, v in saved_notes.items() if isinstance(v, str)} if isinstance(saved_notes, dict) else {}
        self._loading_note = False
        self._campaign_levels = {key: 1 for key in ("combat_difficulty", "economic_difficulty", "budget_difficulty")}
        saved_campaign = ctx.settings.get("seed_campaign", {})
        if isinstance(saved_campaign, dict):
            for key in self._campaign_levels:
                value = saved_campaign.get(key)
                if type(value) is int and value in (0, 1, 2):
                    self._campaign_levels[key] = value
        root = QVBoxLayout(self)
        root.setSpacing(4)

        self.cfg_box = QWidget()
        self.cfg_box.setObjectName("seedFilters")
        self.cfg_box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.filter_layout = QBoxLayout(QBoxLayout.TopToBottom, self.cfg_box)
        self.filter_layout.setSizeConstraint(QLayout.SetMinimumSize)
        self.filter_layout.setContentsMargins(0, 0, 0, 0)
        self.filter_layout.setSpacing(SPACE['md'])
        setup_panel = QFrame()
        setup_panel.setObjectName('searchSetup')
        setup_layout = QVBoxLayout(setup_panel)
        setup_layout.setContentsMargins(*[SPACE['md']] * 4)
        setup_layout.setSpacing(SPACE['sm'])
        self.filter_layout.addWidget(setup_panel)
        self.setup_fields = QGridLayout()
        self.setup_fields.setHorizontalSpacing(SPACE['md'])
        self.setup_fields.setVerticalSpacing(SPACE['xs'])
        self.setup_labels = []
        self._wide_setup = None
        self._compact_setup = False
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(MODE_LABELS)
        self.mode_combo.setCurrentText("只找开局兄弟（快）")
        self.origin_combo = QComboBox()
        for key, label in ORIGIN_LABELS.items():
            if key != "common":
                self.origin_combo.addItem(label, key)
        self.origin_combo.setCurrentIndex(self.origin_combo.findData("scenario.militia"))
        if isinstance(saved_campaign, dict):
            index = self.origin_combo.findData(saved_campaign.get("origin"))
            if index >= 0:
                self.origin_combo.setCurrentIndex(index)
        self.engine_combo = QComboBox()
        self.engine_combo.addItem("自动选择", "auto")
        self.engine_combo.addItem("独立解算", "offline")
        self.engine_combo.addItem("游戏解算", "game")
        self.engine_combo.setCurrentIndex(max(0, self.engine_combo.findData(ctx.settings.get('seed_engine', 'auto'))))
        for name, widget in (('远征目标', self.mode_combo), ('战役起源', self.origin_combo),
                             ('解算方式', self.engine_combo)):
            caption = QLabel(name)
            caption.setObjectName('fieldCaption')
            caption.setBuddy(widget)
            widget.setAccessibleName(name)
            self.setup_labels.append(caption)
        setup_layout.addLayout(self.setup_fields)
        self.engine_hint = QLabel()
        self.engine_hint.setObjectName('muted')
        self.engine_hint.setWordWrap(True)
        setup_layout.addWidget(self.engine_hint)
        self.origin_hint = QLabel()
        self.origin_hint.setWordWrap(True)
        setup_layout.addWidget(self.origin_hint)
        self.filter_tabs = SeedWorkspaces()
        self.filter_tabs.setObjectName("filterTabs")
        self.filter_layout.addWidget(self.filter_tabs)
        self._arrange_filters(False)

        bro_page = QWidget()
        bro_layout = QVBoxLayout(bro_page)
        bro_layout.setContentsMargins(8, 6, 8, 4)
        bro_layout.setSpacing(4)
        rule_row = QHBoxLayout()
        self.rule_mode = QComboBox()
        for label, key in (("属性、星数与特质", "attributes"), ("沿用起源预设", "preset"), ("高级评分", "score"), ("仅按星数与特质", "traits")):
            self.rule_mode.addItem(label, key)
        rule_row.addWidget(self.rule_mode, 2)
        self.bro_count = spin(1, 27, 1)
        self.count_label = labeled_row(rule_row, "至少满足人数", self.bro_count)
        self.more_btn = QPushButton("其他属性…")
        self.more_btn.clicked.connect(self._edit_extra_attributes)
        self.traits_btn = QPushButton('特质筛选…')
        self.traits_btn.clicked.connect(self._edit_traits)
        bro_layout.addLayout(rule_row)
        self.rule_stack = QStackedWidget()
        bro_layout.addWidget(self.rule_stack)
        attr_page = QWidget()
        attr_layout = QGridLayout(attr_page)
        attr_layout.setContentsMargins(0, 0, 0, 0)
        self.attr_spins = {}
        for key, value in (("MeleeSkill", 90), ("MeleeDefense", 25), ("RangedSkill", 0)):
            widget = spin(0, 200, value, True)
            widget.setToolTip("11级预估值；按每级都提升该属性计算。选不限则不检查这一项。")
            self.attr_spins[key] = widget
            column = len(self.attr_spins) - 1
            caption = QLabel(ATTRIBUTES[key] + '下限')
            caption.setBuddy(widget)
            attr_layout.addWidget(caption, 0, column)
            attr_layout.addWidget(widget, 1, column)
            attr_layout.setColumnStretch(column, 1)
        self.rule_stack.addWidget(attr_page)
        preset_label = QLabel("使用所选起源的原始条件；它可能要求特定特性组合。点击「人物评分说明」查看规则。")
        preset_label.setWordWrap(True)
        self.rule_stack.addWidget(preset_label)
        score_page = QWidget()
        score_layout = QHBoxLayout(score_page)
        score_layout.setContentsMargins(0, 0, 0, 0)
        self.bro_type_combo = QComboBox()
        for label, key in (("队伍平均分", "TeamScore"), ("指定职业分", "RoleScore"), ("不限职业分", "AnyRoleScore")):
            self.bro_type_combo.addItem(label, key)
        score_layout.addWidget(self.bro_type_combo, 2)
        self.bro_score = FilterDoubleSpinBox()
        self.bro_score.setRange(-1.0, 2.0)
        self.bro_score.setSingleStep(0.01)
        self.bro_score.setValue(0.80)
        labeled_row(score_layout, "超过", self.bro_score)
        self.bro_role = QComboBox()
        for key, label in ROLE_LABELS.items():
            self.bro_role.addItem(label, key)
        self.role_label = labeled_row(score_layout, "职业", self.bro_role)
        self.rule_stack.addWidget(score_page)
        trait_only = QLabel('按总星数、星位或特质筛选，不检查能力值。可单独寻找9星兄弟。')
        trait_only.setWordWrap(True)
        self.rule_stack.addWidget(trait_only)
        self.stars_btn = QPushButton('星数与星位…')
        self.stars_btn.clicked.connect(self._edit_stars)
        help_button = QPushButton("人物评分说明")
        help_button.clicked.connect(self._show_score_explanation)
        extras = QHBoxLayout()
        extras.addWidget(self.more_btn)
        extras.addWidget(self.traits_btn)
        extras.addWidget(self.stars_btn)
        extras.addWidget(help_button)
        extras.addStretch()
        bro_layout.addLayout(extras)
        self.attr_hint = ReadableLabel("同一名兄弟须同时满足以上门槛 · 属性均为11级预估 · 不限项不参与筛选")
        self.attr_hint.setObjectName("muted")
        self.attr_hint.setWordWrap(True)
        bro_layout.addWidget(self.attr_hint)
        self.filter_tabs.addTab(bro_page, "开局兄弟")

        map_page = QWidget()
        map_layout = QVBoxLayout(map_page)
        map_layout.setContentsMargins(8, 8, 8, 4)
        map_row = QHBoxLayout()
        self.port_count = spin(0, 30, 7, True)
        self.city_count = spin(0, 40, 0, True)
        self.armorsmith_count = spin(0, 30, 0, True)
        labeled_row(map_row, "港口 ≥", self.port_count)
        labeled_row(map_row, "城镇 ≥", self.city_count)
        labeled_row(map_row, "甲店 ≥", self.armorsmith_count)
        map_layout.addLayout(map_row)
        port_options = QHBoxLayout()
        port_options.setSpacing(24)
        self.north_south_ports = QCheckBox("南北港")
        self.north_south_ports.setObjectName("north_south_ports")
        self.north_south_ports.setToolTip("左上北港、左下南港各至少一座；中间港和东港不计入南北港。")
        self.arena_port = QCheckBox("竞技场港")
        self.arena_port.setObjectName("arena_port")
        self.arena_port.setToolTip("竞技场所在的城邦同时有港口；其他城邦有港口不算。")
        port_options.addWidget(self.north_south_ports)
        port_options.addWidget(self.arena_port)
        port_options.addStretch()
        map_layout.addLayout(port_options)
        saved_map = ctx.settings.get("seed_map_filters", {})
        if isinstance(saved_map, dict):
            for key, widget in (("ports", self.port_count), ("settlements", self.city_count),
                                ("armorsmiths", self.armorsmith_count)):
                value = saved_map.get(key)
                if type(value) is int and widget.minimum() <= value <= widget.maximum():
                    widget.setValue(value)
            self.north_south_ports.setChecked(saved_map.get("north_south_ports") is True)
            self.arena_port.setChecked(saved_map.get("arena_port") is True)
        for widget in (self.port_count, self.city_count, self.armorsmith_count):
            widget.valueChanged.connect(self._save_map_filters)
        for widget in (self.north_south_ports, self.arena_port):
            widget.toggled.connect(self._save_map_filters)
        map_hint = QLabel("南北港：左上北港、左下南港各至少1座。竞技场港：竞技场所在城有港口。\n"
                          "所有已设条件须同时满足；未勾选则不限。例如港口填7，仍须至少7座港口。")
        map_hint.setWordWrap(True)
        map_hint.setObjectName("muted")
        map_layout.addWidget(map_hint)
        self.filter_tabs.addTab(map_page, "地图与港口")

        self.weapon_filter = SeedWeaponFilter(ctx.settings)
        self.named_min = self.weapon_filter.total
        self.filter_tabs.addTab(self.weapon_filter, "营地红装")

        run_row = QHBoxLayout()
        self.start_btn = QPushButton("开始远征")
        style_button(self.start_btn, "play", primary=True)
        self.stop_btn = QPushButton("停止并恢复")
        style_button(self.stop_btn, "stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.setToolTip("可随时停止：结束刷种子的游戏进程，保留结果，并恢复之前的 MOD 和配置。")
        self.options_btn = QPushButton("生成设置…")
        self.options_btn.clicked.connect(self._generation_options)
        self.log_btn = QPushButton("日志")
        log_menu = QMenu(self.log_btn)
        self.import_action = log_menu.addAction("导入已有种子日志（TXT / HTML）…", self.import_log)
        log_menu.addAction("选择游戏日志目录…", self._choose_log_directory)
        log_menu.addAction("恢复自动查找日志目录", lambda: self._set_log_directory(None))
        log_menu.addAction("查看当前读取位置", self._show_log_location)
        self.log_btn.setMenu(log_menu)
        self.lower_check = QCheckBox("包含小写种子（大小写必须原样复制）")
        self.real11_check = QCheckBox("逐级模拟11级成长（关闭后使用星级平均成长）")
        self.real11_check.setChecked(True)
        self.progress_label = QLabel("就绪 · 命中种子将自动保存")
        self.progress_label.setObjectName("runStatus")
        self.progress_label.setWordWrap(True)
        self._update_campaign_hint()
        self.start_btn.clicked.connect(self.start)
        self.stop_btn.clicked.connect(self.stop)
        run_row.addWidget(self.options_btn)
        run_row.addWidget(self.log_btn)
        run_row.addWidget(self.progress_label, 1)
        run_row.addWidget(self.stop_btn)
        run_row.addWidget(self.start_btn)

        library_row = QHBoxLayout()
        self.library_label = QLabel("找到的种子自动保存在本机")
        self.library_label.setObjectName('muted')
        library_row.addWidget(self.library_label, 1)
        self.save_btn = QPushButton("保存所选")
        self.publish_btn = QPushButton("分享所选")
        self.publish_btn.setToolTip(f"无需登录。将所选种子的详情和介绍公开到 {PUBLIC_SITE}，分享成功后复制链接。")
        style_button(self.publish_btn, "copy", primary=True)
        self.gallery_btn = QPushButton("逛种子广场 ↗")
        library_row.addWidget(self.save_btn)
        library_row.addWidget(self.gallery_btn)

        self.table = QTableWidget(0, 4)
        self.table.setProperty('compactHeaders', True)
        style_table(self.table)
        self.table.setMinimumHeight(132)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.table.setHorizontalHeaderLabels(["种子码", "发现的亮点", "起源", "轮次"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setColumnWidth(0, 146)
        self.table.setColumnWidth(2, 105)
        self.table.setColumnWidth(3, 70)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)

        share = QFrame()
        share.setObjectName("sharePanel")
        share_layout = QVBoxLayout(share)
        share_layout.setContentsMargins(9, 7, 9, 7)
        share_layout.setSpacing(5)
        share_row = QHBoxLayout()
        self.format_combo = QComboBox()
        for label, mode in FORMATS.items():
            self.format_combo.addItem(label, mode)
        self.opener_combo = QComboBox()
        self.opener_combo.setEditable(True)
        self.opener_combo.addItems(OPENERS)
        self.opener_combo.lineEdit().setMaxLength(60)
        self.click_copy = QCheckBox("点选即复制")
        self.click_copy.setToolTip("开启后，点击种子行即可复制当前格式；新结果到来不会改动剪贴板。")
        self.copy_btn = QPushButton("复制文案")
        self.copy_btn.setToolTip('复制当前行的档案或弹幕文案，使用左侧所选格式；表格内可按 Ctrl+Shift+C。')
        style_button(self.copy_btn, "copy", primary=True)
        self.export_btn = QPushButton("导出全部 TXT")
        style_button(self.export_btn, "save")
        self.format_combo.setAccessibleName('复制文案格式')
        self.opener_combo.setAccessibleName('弹幕开场白')
        format_row = QHBoxLayout()
        format_row.addWidget(self.format_combo, 3)
        format_row.addWidget(self.opener_combo, 2)
        share_layout.addLayout(format_row)
        self.detail_label = QTextEdit()
        self.detail_label.setReadOnly(True)
        self.detail_label.setMinimumHeight(64)
        self.detail_label.setPlaceholderText("Ⅱ  命中种子后点选一行；在这里预览档案或弹幕，复制后即可粘贴。")
        share_layout.addWidget(self.detail_label, 1)
        self.note_edit = QLineEdit()
        self.note_edit.setMaxLength(1000)
        self.note_edit.setPlaceholderText("补充介绍 / 路线：例如出门金鹅，坐船到北港……（随所选种子保存）")
        self.note_edit.setToolTip("自动文案使用日志中的属性、港口和红装数量；路线由你补充，按种子与起源保存。")
        share_layout.addWidget(self.note_edit)
        share_row.addWidget(self.click_copy)
        share_row.addStretch()
        share_row.addWidget(self.copy_btn)
        share_layout.addLayout(share_row)

        preferences = ctx.settings.get("seed_share", {})
        if not isinstance(preferences, dict):
            preferences = {}
        selected = self.format_combo.findData(preferences.get("format", "danmaku"))
        self.format_combo.setCurrentIndex(max(0, selected))
        opener = preferences.get("opener", "自动开场白")
        self.opener_combo.setCurrentText(opener if isinstance(opener, str) else "自动开场白")
        self.click_copy.setChecked(bool(preferences.get("click_copy", False)))
        self.copy_btn.clicked.connect(self.copy_selected)
        self.save_btn.clicked.connect(self.save_selected)
        self.publish_btn.clicked.connect(self.publish_selected)
        self.gallery_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(PUBLIC_SITE + "/seeds/")))
        self.export_btn.clicked.connect(self.export_txt)
        self.format_combo.currentIndexChanged.connect(self._share_changed)
        self.opener_combo.currentTextChanged.connect(self._share_changed)
        self.click_copy.toggled.connect(self._share_changed)
        self.note_edit.textEdited.connect(self._note_changed)
        self.table.itemSelectionChanged.connect(self._show_detail)
        self.table.cellClicked.connect(self._clicked_result)
        self.table.cellDoubleClicked.connect(self._open_record)
        self.copy_shortcut = QShortcut(QKeySequence.Copy, self.table)
        self.copy_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.copy_shortcut.activated.connect(self.copy_seed_codes)
        self.copy_text_shortcut = QShortcut(QKeySequence('Ctrl+Shift+C'), self.table)
        self.copy_text_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.copy_text_shortcut.activated.connect(self.copy_selected)
        self.rule_mode.currentIndexChanged.connect(self._rule_changed)
        self.bro_type_combo.currentIndexChanged.connect(self._rule_changed)
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        self.engine_combo.currentIndexChanged.connect(self._engine_changed)
        self.origin_combo.currentIndexChanged.connect(self._origin_changed)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._poll)
        self._rule_changed()
        self._mode_changed()
        self._origin_changed()
        self._share_changed(save=False)
        try:
            self.library = SeedLibrary(ctx.settings.path.parent / "seeds.sqlite3")
            self.results = self.library.all()
            self._library_status()
        except Exception as error:
            self._library_error = str(error)
            self.library_label.setText("本地种子库读取失败 · 原文件已保留，可导出 TXT 备份")
            self.library_label.setToolTip(str(error))
        self._show_detail()

        self.run_panel = QFrame()
        self.run_panel.setObjectName('seedRunPanel')
        run_panel_layout = QVBoxLayout(self.run_panel)
        run_panel_layout.setContentsMargins(SPACE['sm'], SPACE['sm'], SPACE['sm'], SPACE['sm'])
        run_panel_layout.addLayout(run_row)
        self.sections = SeedWorkspaces()
        self.sections.setObjectName('seedWorkspaces')
        expedition = QWidget(); expedition_layout = QVBoxLayout(expedition)
        expedition_layout.setContentsMargins(*[SPACE['md']] * 4)
        expedition_layout.setSpacing(SPACE['sm'])
        expedition_layout.addWidget(self.cfg_box)
        expedition_layout.addStretch(1)
        self.expedition_scroll = QScrollArea()
        self.expedition_scroll.setObjectName('expeditionScroll')
        self.expedition_scroll.setFrameShape(QFrame.NoFrame)
        self.expedition_scroll.setWidgetResizable(True)
        self.expedition_scroll.setWidget(expedition)
        self.expedition_scroll.viewport().installEventFilter(self)
        library_page = QWidget(); library_layout = QVBoxLayout(library_page)
        library_layout.setContentsMargins(6, 6, 6, 6)
        library_layout.setSpacing(6)
        library_layout.addLayout(library_row)
        library_row.insertWidget(library_row.indexOf(self.gallery_btn), self.export_btn)
        self.archive_panel = SeedWorkspaces()
        self.archive_panel.setObjectName('seedArchivePanel')
        self.archive_panel.setMinimumWidth(300)
        self.archive_panel.setMaximumWidth(440)
        self.archive_panel.addTab(share, '档案与文案')
        sharing_page = QWidget()
        sharing_layout = QVBoxLayout(sharing_page)
        sharing_layout.setContentsMargins(10, 10, 10, 10)
        sharing_layout.setSpacing(8)
        self.library_label.setWordWrap(True)
        sharing = QHBoxLayout()
        public_hint = QLabel('公开分享至种子广场\n种子详情和补充介绍对所有人可见。')
        public_hint.setWordWrap(True); public_hint.setObjectName('muted')
        sharing_layout.addWidget(public_hint)
        sharing.addWidget(self.publish_btn)
        self.publish_all_btn = QPushButton('一键分享全部')
        self.publish_all_btn.setToolTip('公开分享本机已保存的全部完整种子及各自介绍，包含搜索隐藏的条目；跳过已分享和回收站。仅处理点击时已有的种子。')
        style_button(self.publish_all_btn, 'copy', primary=True)
        library_row.removeWidget(self.save_btn)
        sharing.addWidget(self.save_btn)
        self.cancel_share_btn = QPushButton('停止上传')
        self.cancel_share_btn.setEnabled(False)
        self.cancel_share_btn.setToolTip('停止后续上传；正在发送的这一条可能完成，成功记录会保存。再次点击一键分享可继续剩余种子。')
        sharing_layout.addLayout(sharing)
        batch_sharing = QHBoxLayout()
        batch_sharing.addWidget(self.publish_all_btn)
        batch_sharing.addWidget(self.cancel_share_btn)
        sharing_layout.addLayout(batch_sharing)
        self.share_status = QLabel('全部分享会跳过已分享的种子，包含搜索隐藏的条目；新刷出的种子不会自动上传。')
        self.share_status.setTextFormat(Qt.PlainText)
        self.share_status.setWordWrap(True); self.share_status.setObjectName('muted')
        sharing_layout.addWidget(self.share_status)
        share_progress_row = QHBoxLayout()
        self.share_progress = QProgressBar(); self.share_progress.setRange(0, 1); self.share_progress.setValue(0)
        self.share_progress.hide(); share_progress_row.addWidget(self.share_progress, 1)
        self.share_details_btn = QPushButton('查看分享结果'); self.share_details_btn.hide()
        share_progress_row.addWidget(self.share_details_btn)
        sharing_layout.addLayout(share_progress_row)
        sharing_layout.addStretch()
        self.archive_panel.addTab(sharing_page, '公开分享')
        self.publish_all_btn.clicked.connect(self.publish_all)
        self.cancel_share_btn.clicked.connect(self.cancel_sharing)
        self.share_details_btn.clicked.connect(self.show_share_results)
        QApplication.instance().aboutToQuit.connect(self.shutdown_sharing)
        QApplication.instance().aboutToQuit.connect(self.shutdown_polling)
        tools = QHBoxLayout()
        self.library_search = QLineEdit(); self.library_search.setPlaceholderText('搜索种子码、起源或自己的介绍')
        self.library_search.setClearButtonEnabled(True); tools.addWidget(self.library_search, 1)
        self.copy_codes_btn = QPushButton('复制种子码')
        self.copy_codes_btn.setObjectName('copySeedCodes')
        self.copy_codes_btn.setToolTip('只复制种子码，保留大小写；多选时按列表顺序逐行复制，不含搜索隐藏的条目。表格内可按 Ctrl+C。')
        style_button(self.copy_codes_btn, 'copy', primary=True)
        self.copy_codes_btn.clicked.connect(self.copy_seed_codes)
        tools.addWidget(self.copy_codes_btn)
        self.library_view = QComboBox(); self.library_view.addItems(['已保存', '回收站']); tools.addWidget(self.library_view)
        self.delete_btn = QPushButton('删除所选'); tools.addWidget(self.delete_btn)
        self.restore_btn = QPushButton('恢复所选'); tools.addWidget(self.restore_btn)
        self.preview_btn = QPushButton('档案与分享'); self.preview_btn.setCheckable(True); tools.addWidget(self.preview_btn)
        self.preview_btn.setToolTip('在右侧展开所选种子的档案、补充介绍和公开分享工具。')
        library_layout.addLayout(tools)
        columns = QHBoxLayout()
        columns.addWidget(self.table, 3)
        columns.addWidget(self.archive_panel, 2)
        library_layout.addLayout(columns, 1)
        paging = QHBoxLayout()
        self.library_page_label = QLabel()
        self.library_page_label.setObjectName('muted')
        paging.addWidget(self.library_page_label, 1)
        self.previous_page_btn = QPushButton('上一页')
        self.next_page_btn = QPushButton('下一页')
        self.latest_page_btn = QPushButton('最新页')
        self.previous_page_btn.clicked.connect(lambda: self._go_library_page(self._library_page - 1))
        self.next_page_btn.clicked.connect(lambda: self._go_library_page(self._library_page + 1))
        self.latest_page_btn.clicked.connect(lambda: self._go_library_page(self._last_library_page()))
        for button in (self.previous_page_btn, self.next_page_btn, self.latest_page_btn):
            paging.addWidget(button)
        library_layout.addLayout(paging)
        self.archive_panel.hide()
        self.preview_btn.toggled.connect(self.archive_panel.setVisible)
        self.preview_btn.toggled.connect(lambda active: self.preview_btn.setText('收起侧栏' if active else '档案与分享'))
        self.selection_hint = QLabel('Ctrl / Shift 可多选 · 双击查看完整档案 · 删除后可从回收站恢复')
        self.selection_hint.setObjectName('muted'); self.selection_hint.setWordWrap(True)
        self.selection_hint.setToolTip('Ctrl / Shift 可多选 · 双击查看完整档案 · 删除后可从回收站恢复')
        library_layout.addWidget(self.selection_hint)
        self.sections.addTab(self.expedition_scroll, '寻找新开局')
        self.sections.addTab(library_page, '我的种子')
        from .worldmap_page import WorldMapPage
        self.map_preview = WorldMapPage(ctx.settings)
        self.sections.addTab(self.map_preview, '离线地图与跑商')
        self.sections.currentChanged.connect(self._workspace_changed)
        self.map_preview_button = QPushButton('预览地图')
        self.map_preview_button.setToolTip('预览所选种子的离线地图、跑商路线和营地红装')
        self.map_preview_button.clicked.connect(self._open_selected_map)
        tools.insertWidget(tools.indexOf(self.preview_btn), self.map_preview_button)
        root.addWidget(self.sections, 1)
        root.addWidget(self.run_panel)
        self.library_search.textChanged.connect(self._filter_library)
        self.library_view.currentIndexChanged.connect(self._change_library_view)
        self.delete_btn.clicked.connect(self.delete_selected)
        self.restore_btn.clicked.connect(self.restore_selected)
        self.table.itemSelectionChanged.connect(self._selection_actions)
        if hasattr(self.ctx, 'session_changed'):
            self.ctx.session_changed.connect(self._selection_actions)
        self._rebuild_library()
        if self.results: self.sections.setCurrentIndex(1)
        fit_form_controls(self)

    def _arrange_filters(self, wide):
        if self._wide_setup == wide:
            return
        self._wide_setup = wide
        self.filter_layout.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)
        self.filter_layout.setStretch(0, 1 if wide else 0)
        self.filter_layout.setStretch(1, 3 if wide else 0)
        self.filter_layout.setAlignment(self.filter_layout.itemAt(0).widget(), Qt.AlignTop)
        self.filter_layout.setAlignment(self.filter_tabs, Qt.AlignTop)
        for index, label in enumerate(self.setup_labels):
            row, column = (index * 2, 0) if wide else (0, index)
            self.setup_fields.addWidget(label, row, column)
            self.setup_fields.addWidget(label.buddy(), row + 1, column)
            self.setup_fields.setColumnStretch(index, int(not wide or index == 0))

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize and watched is self.expedition_scroll.viewport():
            line = self.fontMetrics().height()
            wide = event.size().width() >= max(SIZE['expeditionColumnsWidth'], 40 * line)
            self._arrange_filters(wide)
            short = event.size().height() < max(400, 16 * line)
            if self._compact_setup != short:
                self._compact_setup = short
                inset = SPACE['sm' if short else 'md']
                self.expedition_scroll.widget().layout().setContentsMargins(inset, inset, inset, inset)
                self.filter_layout.itemAt(0).widget().layout().setContentsMargins(inset, inset, inset, inset)
                self.engine_hint.setVisible(not short)
            fewer_rows = event.size().height() < (16 if wide else 22) * line
            self.weapon_filter.fit_page(SIZE['requirementsCompactPage' if fewer_rows else 'requirementsPerPage'], short)
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        # Parent-specific styles finish applying when QScrollArea attaches
        # this page to the desktop shell.
        fit_form_controls(self)

    def _workspace_changed(self, index):
        # Map tools have their own solve/cancel actions. Keep expedition Stop
        # available when a search is still running in the background.
        self.run_panel.setVisible(index != 2 or self.orch is not None)
        if index == 2:
            self.map_preview.activate()

    def _open_selected_map(self):
        result = self._selected_result()
        if result is not None:
            self.map_preview.open_seed(result.seed, origin=result.origin,
                combat=result.combat_difficulty, economic=result.economic_difficulty, budget=result.budget_difficulty,
                dlc_mask=result.dlc_mask, mods=result.mods)
            self.sections.setCurrentIndex(2)
    def _library_status(self):
        if self._library_error:
            self.library_label.setText('自动保存失败 · 结果仍在列表中，请导出 TXT 备份')
            self.library_label.setToolTip(self._library_error)
            return
        self.library_label.setText(f"本地已保存 {len(self.results)} 条 · 重新搜索与重启均保留")
        if self.library:
            self.library_label.setToolTip(str(self.library.path))
        if hasattr(self, 'sections'):
            self.sections.setTabText(1, f'我的种子 · {len(self.results)}')

    def _change_library_view(self, index):
        self._trash_mode = index == 1
        self._library_page = 0
        self._rebuild_library()

    def _rebuild_library(self):
        try:
            self._result_indexes = {seed_key(result): index for index, result in enumerate(self.results)}
            self._library_source = self.library.all(deleted=True) if self._trash_mode and self.library else self.results
            self._source_indexes = ({seed_key(result): index for index, result in enumerate(self._library_source)}
                                    if self._trash_mode else self._result_indexes)
        except Exception as error:
            self.library_label.setText('种子库读取失败，原记录已保留：' + str(error)); return
        self._prepare_library_filter()
        self._sync_library_table()
        self._library_status()

    def _matches_library_query(self, result):
        if not self._search_query:
            return True
        haystack = ' '.join([result.seed, ORIGIN_LABELS.get(result.origin, result.origin),
                            ' '.join(highlights(result)), self.notes.get(note_key(result), '')]).casefold()
        return self._search_query in haystack

    def _prepare_library_filter(self):
        self._search_query = self.library_search.text().strip().casefold()
        self._filtered_results = ([result for result in self._library_source if self._matches_library_query(result)]
                                  if self._search_query else self._library_source)
        self._filtered_positions = ({seed_key(result): index for index, result in enumerate(self._filtered_results)}
                                    if self._search_query else {})

    def _update_library_matches(self, changed):
        """Search all history once, then check only records changed by this batch."""
        if not self._search_query:
            return
        removed = set()
        reorder = False
        for identity, result in changed.items():
            position = self._filtered_positions.get(identity)
            if self._matches_library_query(result):
                if position is not None:
                    self._filtered_results[position] = result
                else:
                    if self._filtered_results and self._source_indexes[identity] < self._source_indexes[seed_key(self._filtered_results[-1])]:
                        reorder = True
                    self._filtered_positions[identity] = len(self._filtered_results)
                    self._filtered_results.append(result)
            elif position is not None:
                removed.add(identity)
        if removed:
            self._filtered_results = [result for result in self._filtered_results if seed_key(result) not in removed]
        if reorder:
            self._filtered_results.sort(key=lambda result: self._source_indexes[seed_key(result)])
        if removed or reorder:
            self._filtered_positions = {seed_key(result): index for index, result in enumerate(self._filtered_results)}

    def _last_library_page(self):
        return max(0, (len(self._filtered_results) - 1) // LIBRARY_PAGE_SIZE)

    def _go_library_page(self, page):
        self._library_page = max(0, min(page, self._last_library_page()))
        self._sync_library_table()

    def _sync_library_table(self):
        """Keep Qt items bounded; retain untouched rows and the user's selection."""
        selected_keys = set(self._selected_keys())
        selected = self._selected_result()
        current_key = seed_key(selected) if selected else None
        previous = self._view_results
        self._library_page = min(self._library_page, self._last_library_page())
        start = self._library_page * LIBRARY_PAGE_SIZE
        self._view_results = self._filtered_results[start:start + LIBRARY_PAGE_SIZE]
        changed_order = ([seed_key(result) for result in previous] !=
                         [seed_key(result) for result in self._view_results])
        with QSignalBlocker(self.table):
            if self.table.rowCount() != len(self._view_results):
                self.table.setRowCount(len(self._view_results))
            for row, result in enumerate(self._view_results):
                if row >= len(previous) or previous[row] is not result:
                    self._write_result(row, result)
            if changed_order:
                self.table.clearSelection()
                selected_rows = [row for row, result in enumerate(self._view_results) if seed_key(result) in selected_keys]
                for row in selected_rows or list(range(min(1, len(self._view_results)))):
                    index = self.table.model().index(row, 0)
                    self.table.selectionModel().select(index, QItemSelectionModel.Select | QItemSelectionModel.Rows)
                current = next((row for row, result in enumerate(self._view_results) if seed_key(result) == current_key),
                               (selected_rows or [0])[0])
                if self._view_results:
                    self.table.selectionModel().setCurrentIndex(self.table.model().index(current, 0), QItemSelectionModel.NoUpdate)
                else:
                    self.table.selectionModel().clearCurrentIndex()
        count = len(self._filtered_results)
        pages = self._last_library_page() + 1 if count else 0
        self.library_page_label.setText(f'第 {self._library_page + 1 if count else 0} / {pages} 页 · '
                                       f'全库匹配 {count} 条 · 每页最多 {LIBRARY_PAGE_SIZE} 条')
        self.previous_page_btn.setEnabled(self._library_page > 0)
        self.next_page_btn.setEnabled(self._library_page < self._last_library_page())
        self.latest_page_btn.setEnabled(self._library_page < self._last_library_page())
        self._selection_actions(); self._show_detail()

    def _filter_library(self, *_):
        self._prepare_library_filter()
        self._library_page = 0
        self._sync_library_table()

    def _selected_keys(self):
        return [seed_key(self.table.item(index.row(), 0).data(Qt.UserRole))
                for index in self.table.selectionModel().selectedRows() if not self.table.isRowHidden(index.row())]

    def _selection_actions(self, *_):
        if not hasattr(self, 'delete_btn'): return
        count = len(self._selected_keys())
        self.map_preview_button.setEnabled(count > 0)
        self.copy_codes_btn.setEnabled(count > 0)
        self.copy_codes_btn.setText('复制种子码')
        busy = self.orch is not None or self._share_active
        self.delete_btn.setVisible(not self._trash_mode); self.restore_btn.setVisible(self._trash_mode)
        self.delete_btn.setEnabled(bool(count and self.library and not busy))
        self.restore_btn.setEnabled(bool(count and self.library and not busy))
        visible = sum(not self.table.isRowHidden(row) for row in range(self.table.rowCount()))
        self.selection_hint.setText(f'当前显示 {visible} 条 · 已选 {count} 条 · Ctrl+C 复制种子码 · ' +
            ('任务结束后可删除 / 恢复' if busy else '双击查看档案'))

    def delete_selected(self):
        self._change_deleted(False)

    def restore_selected(self):
        self._change_deleted(True)

    def _change_deleted(self, restore):
        if not self.library or self.orch is not None or self._share_active: return
        keys = self._selected_keys()
        if not keys: return
        try:
            count = self.library.restore(keys) if restore else self.library.delete(keys)
            self.results = self.library.all()
            self._rebuild_library()
            self.library_label.setText(f'已恢复 {count} 条种子。' if restore else f'已将 {count} 条移入本机回收站；已分享的网站记录保留。')
        except Exception as error:
            self.library_label.setText('操作未完成，种子记录已保留：' + str(error))

    def _accept_results(self, results):
        added = 0
        results = list(results)
        if not results:
            return added
        if self.library:
            try:
                saved = self.library.save_many(results)
                self._library_error = ""
            except Exception as error:
                self._library_error = str(error)
                saved = [(result, False) for result in results]
        else:
            saved = [(result, False) for result in results]
        changed = {}
        for result, deleted in saved:
            identity = seed_key(result)
            if deleted:
                if self._trash_mode and identity in self._source_indexes:
                    index = self._source_indexes[identity]
                    old = self._library_source[index]
                    if (result.done and not old.done) or (result.done == old.done and len(result.lines) > len(old.lines)):
                        self._library_source[index] = result
                        changed[identity] = result
                continue
            if identity in self._result_indexes:
                index = self._result_indexes[identity]
                old = self.results[index]
                if (result.done and not old.done) or (result.done == old.done and len(result.lines) > len(old.lines)):
                    self.results[index] = result
                    if not self._trash_mode:
                        changed[identity] = result
                continue
            self._result_indexes[identity] = len(self.results)
            self.results.append(result)
            if not self._trash_mode:
                changed[identity] = result
            added += 1
        self._update_library_matches(changed)
        self._sync_library_table()
        self._library_status()
        return added

    def save_selected(self):
        result = self._selected_result()
        if result:
            try:
                if not self.library:
                    raise RuntimeError(self._library_error or "本地种子库不可用")
                self.library.save(result)
            except Exception as error:
                QMessageBox.warning(self, "保存失败", f"{error}\n可用「导出全部 TXT」另存备份。")
                return
            self.library_label.setText(f"{result.seed} 已保存到本机 · 重启后仍可查看")

    def publish_selected(self):
        result = self._selected_result()
        if not result or self._share_active or self._trash_mode:
            return
        note = self.notes.get(note_key(result), "")
        try:
            share_payload(result, note)
            if not self.library:
                raise RuntimeError(self._library_error or "本地种子库不可用")
            self.library.save(result)
        except Exception as error:
            QMessageBox.warning(self, "暂时无法分享", str(error))
            return
        self._publish_items([(result, note)], single=True)

    def publish_all(self):
        if self._share_active or self._trash_mode or not self.library:
            return
        try:
            # Read durable history, regardless of table filters or selection.
            items = [(result, self.notes.get(note_key(result), '')) for result in self.library.all()]
        except Exception as error:
            self.share_status.setText('无法读取种子库，尚未上传：' + str(error))
            return
        if items:
            self._publish_items(items, single=False)

    def _publish_items(self, items, *, single):
        if self._share_worker:
            self._share_worker.deleteLater()
        self._single_share = single
        self._share_active = True
        self._share_report = None
        self.share_details_btn.hide()
        self.share_progress.setRange(0, len(items)); self.share_progress.setValue(0); self.share_progress.show()
        self.share_status.setText(f'正在准备分享 {len(items)} 条种子…')
        self.cancel_share_btn.setEnabled(True)
        self._share_worker = SeedShareWorker(self.library, items, publish_seed, self)
        self._share_worker.progress.connect(self._share_progress_changed)
        self._share_worker.done.connect(self._sharing_done)
        self._share_worker.failed.connect(self._sharing_failed)
        self._share_worker.finished.connect(self._share_finished)
        self._share_worker.start()
        self._show_detail(); self._selection_actions()

    def _share_progress_changed(self, state):
        self.share_progress.setMaximum(state['total']); self.share_progress.setValue(state['completed'])
        summary = f"已处理 {state['completed']}/{state['total']} · 新分享 {state['created']} · 已存在 {state['existing']} · 跳过 {state['invalid']} · 失败 {state['failed']}"
        self.share_status.setText(('正在停止，等待当前请求结束 · ' if self._share_worker.queue.cancelled.is_set() else '') + state['message'] + '\n' + summary)

    def _sharing_done(self, report):
        self._share_report = report
        label = '已停止' if report.stopped else '已暂停' if report.paused else '已处理完毕'
        self.share_progress.setValue(report.completed)
        self.share_status.setText(f"{label} · 新分享 {report.created} · 已存在 {report.existing} · 跳过 {report.invalid} · 失败 {report.failed} · 未处理 {report.remaining}"
            + ('\n已成功的记录会跳过；再次点击一键分享可继续。' if report.stopped or report.paused or report.failed else ''))
        self.share_details_btn.setVisible(bool(report.links or report.issues))
        if self._single_share and report.links:
            seed, url = report.links[0]
            QApplication.clipboard().setText(url)
            self.library_label.setText(f'{seed} ' + ('已分享' if report.created else '已存在，沿用原分享') + ' · 链接已复制')
            self.library_label.setToolTip(url)

    def _sharing_failed(self, error):
        report = self._share_worker.queue.report
        report.paused = True
        report.issues.append('队列已暂停：' + error)
        self._sharing_done(report)
        self.share_status.setText(self.share_status.text() + '\n' + error)

    def _share_finished(self):
        self._share_active = False
        self.cancel_share_btn.setEnabled(False)
        self._show_detail()
        self._selection_actions()

    def cancel_sharing(self):
        if self._share_worker and self._share_active:
            self._share_worker.cancel()
            self.cancel_share_btn.setEnabled(False)
            self.share_status.setText('正在停止后续上传，等待当前请求结束；已成功的记录会保留。')

    def shutdown_sharing(self):
        if self._share_worker:
            self._share_worker.cancel()
            self._share_worker.wait()

    def show_share_results(self):
        if not self._share_report:
            return
        report = self._share_report
        dialog = QDialog(self); dialog.setWindowTitle('种子分享结果'); dialog.resize(780, 500)
        layout = QVBoxLayout(dialog)
        details = QTextEdit(); details.setReadOnly(True)
        details.setPlainText('\n'.join([
            f'新分享 {report.created} · 已存在 {report.existing} · 跳过 {report.invalid} · 失败 {report.failed} · 未处理 {report.remaining}',
            '重复种子沿用原链接和原介绍。失败或未处理的条目可再次分享；如有本地保存问题，原因列在下方。',
            '', *report.issues, '', *[f'{seed}  {url}' for seed, url in report.links]]))
        layout.addWidget(details)
        copy_links = QPushButton('复制这些分享链接'); copy_links.setEnabled(bool(report.links))
        copy_links.clicked.connect(lambda: QApplication.clipboard().setText('\n'.join(f'{seed}  {url}' for seed, url in report.links)))
        layout.addWidget(copy_links)
        buttons = QDialogButtonBox(QDialogButtonBox.Close); buttons.rejected.connect(dialog.reject); layout.addWidget(buttons)
        dialog.exec()

    def _rule_changed(self, *_args) -> None:
        index = self.rule_mode.currentIndex()
        self.rule_stack.setCurrentIndex(index)
        self.more_btn.setVisible(index == 0)
        self.traits_btn.setVisible(index in (0, 3))
        self.stars_btn.setVisible(index in (0, 3))
        star_summary = []
        if self.star_min == self.star_max:
            star_summary.append(f'总计恰好{self.star_min}星')
        elif self.star_min:
            star_summary.append(f'总计至少{self.star_min}星')
        for key, (low, high) in self.star_ranges.items():
            star_summary.append(f'{ATTRIBUTES[key]}{"恰好" if low == high else "至少"}{low}星')
        self.stars_btn.setText(f'星数与星位（{len(star_summary)}）' if star_summary else '星数与星位…')
        self.stars_btn.setToolTip('同一名兄弟须同时满足星数、星位、属性及特质。' + '；'.join(star_summary))
        selected = len(self.required_traits) + len(self.excluded_traits)
        self.traits_btn.setText(f'特质筛选（{selected}项）' if selected else '特质筛选…')
        team = index == 2 and self.bro_type_combo.currentData() == "TeamScore"
        self.bro_count.setVisible(index != 1 and not team)
        self.count_label.setVisible(index != 1 and not team)
        role_visible = self.bro_type_combo.currentData() == "RoleScore"
        self.bro_role.setVisible(role_visible)
        self.role_label.setVisible(role_visible)
        if index == 0:
            extra = f" · 另设{len(self.extra_attributes)}项（其他属性中查看）" if self.extra_attributes else ""
            text = "11级预估 · 同一名兄弟须满足所有门槛 · 不限项不参与筛选" + extra
        elif index == 1:
            text = "原始起源预设可能较严格。想自己选条件，请切回「属性、星数与特质」。"
        elif index == 2:
            text = "0.8 是综合潜力评分；可能超过1。这里按严格大于筛选，计算方法见「评分说明」。"
        else:
            text = '只筛星数与特质 · 同一名兄弟须满足全部组合 · 达到人数门槛才保留'
        if index in (0, 3):
            def names(items):
                return '、'.join(trait_label(key) for key in items[:3]) + (f'等{len(items)}项' if len(items) > 3 else '')
            summary = []
            if self.required_traits:
                summary.append(('全部具备：' if self.trait_match == 'all' else '任意具备：') + names(self.required_traits))
            if self.excluded_traits:
                summary.append('排除：' + names(self.excluded_traits))
            text += '\n' + ('；'.join(summary) if summary else '特质不限；可选择铁肺、高大（巨人）、酒鬼等')
        self.attr_hint.setText(text)

    def _edit_traits(self):
        dialog = SeedTraitDialog(self.required_traits, self.excluded_traits, self.trait_match, self)
        if dialog.exec() == QDialog.Accepted:
            self.required_traits, self.excluded_traits, self.trait_match = dialog.selection()
            self.ctx.settings.set('seed_traits', {'required':self.required_traits,
                'excluded':self.excluded_traits, 'match':self.trait_match})
            self._rule_changed()

    def _edit_stars(self):
        dialog = SeedStarDialog(self.star_min, self.star_max, self.star_ranges, self)
        if dialog.exec() == QDialog.Accepted:
            self.star_min, self.star_max, self.star_ranges = dialog.selection()
            self.ctx.settings.set('seed_stars', {'minimum': self.star_min,
                'maximum': self.star_max, 'attributes': self.star_ranges})
            self._rule_changed()

    def _show_score_explanation(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('评分、属性与三国分档规则')
        dialog.resize(720, 540)
        layout = QVBoxLayout(dialog)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(SCORE_EXPLANATION + '\n\n' + rating_rules())
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def _save_map_filters(self, *_args) -> None:
        self.ctx.settings.set("seed_map_filters", {
            "ports": self.port_count.value(), "settlements": self.city_count.value(),
            "armorsmiths": self.armorsmith_count.value(),
            "north_south_ports": self.north_south_ports.isChecked(),
            "arena_port": self.arena_port.isChecked(),
        })

    def _mode_changed(self, *_args) -> None:
        mode = MODE_LABELS[self.mode_combo.currentText()]
        enabled = (mode not in ("map_only", "lair_only", "map_lair"), mode in ("map_only", "map_lair", "bro_map", "all"),
                   mode in ("lair_only", "map_lair", "bro_lair", "all"))
        for index, active in enumerate(enabled):
            self.filter_tabs.setTabEnabled(index, active)
        if not enabled[self.filter_tabs.currentIndex()]:
            self.filter_tabs.setCurrentIndex(enabled.index(True))
        for index, active in enumerate(enabled):
            self.filter_tabs.setTabVisible(index, active)
        self._engine_changed()

    def _engine_changed(self, *_args):
        mode = MODE_LABELS[self.mode_combo.currentText()]
        compatible = self.origin_combo.currentData() in OFFLINE_ORIGINS
        selected = self.engine_combo.currentData()
        self.engine_hint.setText(
            ('独立解算 · 无需游戏目录 · 人物快速筛选' if mode == 'bro_only'
             and self.origin_combo.currentData() != 'scenario.deserters' else
             '独立解算 · 先筛人物，通过后再生成地图与红装'
             if mode in {'bro_map', 'bro_lair', 'all'} and self.origin_combo.currentData() != 'scenario.deserters' else
             '独立解算 · 按所选起源与难度生成地图、人物和开局红装')
            if compatible and selected != 'game' else
            '自制起源暂需游戏解算，请切换解算方式'
            if selected == 'offline' else
            '游戏解算 · 需要游戏目录，并会临时切换 MOD')
        self.engine_combo.setToolTip(self.engine_hint.text())
        self.engine_combo.setAccessibleDescription(self.engine_hint.text())
        self.ctx.settings.set('seed_engine', selected)

    def _origin_changed(self, *_args) -> None:
        fixed = self.origin_combo.currentData() == AFEI_ORIGIN
        for index, mode in enumerate(MODE_LABELS.values()):
            self.mode_combo.model().item(index).setEnabled(not fixed or mode in ("map_only", "lair_only", "map_lair"))
        if fixed and MODE_LABELS[self.mode_combo.currentText()] not in ("map_only", "lair_only", "map_lair"):
            self.mode_combo.setCurrentText("地图 + 红装")
        self.origin_hint.setVisible(fixed)
        self.origin_hint.setText("阿飞开局人物固定，可筛地图和开局营地红装。搜索仅加载已启用的阿飞主包及必要框架；复现时使用档案记录的相同版本与组合。")
        self._mode_changed()

    def _edit_extra_attributes(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("其他11级预估属性 · 0表示不限")
        layout = QFormLayout(dialog)
        widgets = {}
        for key, label in ATTRIBUTES.items():
            if key not in self.attr_spins:
                widgets[key] = spin(0, 300, self.extra_attributes.get(key, 0), True)
                layout.addRow(label + " ≥", widgets[key])
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() == QDialog.Accepted:
            self.extra_attributes = {key: widget.value() for key, widget in widgets.items() if widget.value()}
            self._rule_changed()

    def _generation_options(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("种子生成设置")
        dialog.setMinimumWidth(560)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)
        campaign_form = QFormLayout()
        campaign_form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        campaign_form.setHorizontalSpacing(20)
        campaign_form.setVerticalSpacing(12)
        levels = {}
        for key, label, choices in (
            ("combat_difficulty", "战斗难度", DIFFICULTY_LABELS),
            ("economic_difficulty", "经济难度", DIFFICULTY_LABELS),
            ("budget_difficulty", "初始资金", BUDGET_LABELS),
        ):
            widget = QComboBox(dialog)
            widget.setObjectName(key)
            widget.ensurePolished()
            widget.setMinimumWidth(180)
            widget.setMinimumHeight(max(38, widget.fontMetrics().height() + 16))
            for value, caption in choices.items():
                widget.addItem(caption, value)
            widget.setCurrentIndex(widget.findData(self._campaign_levels[key]))
            levels[key] = widget
            campaign_form.addRow(label, widget)
        layout.addLayout(campaign_form)
        stop_form = QFormLayout()
        hits = spin(maximum=1_000_000, value=self._limits.hits, unlimited=True)
        hits.setObjectName("stop_hits")
        hits.setSuffix(" 条")
        minutes = spin(maximum=10080, value=self._limits.minutes, unlimited=True)
        minutes.setObjectName("stop_minutes")
        minutes.setSuffix(" 分钟")
        stop_form.addRow("找到好种子后停止", hits)
        stop_form.addRow("运行时限（含加载）", minutes)
        layout.addLayout(stop_form)
        lower = QCheckBox(self.lower_check.text())
        lower.setChecked(self.lower_check.isChecked())
        real = QCheckBox(self.real11_check.text())
        real.setChecked(self.real11_check.isChecked())
        layout.addWidget(lower)
        layout.addWidget(real)
        description = QLabel("软件会自动按所选起源和以上设置新建战役。复现红装时请保持起源、难度和 DLC 一致。\n"
                             "11级数值假设每级都提升对应属性；慢速起源仍使用星级平均成长。\n"
                             "结果边刷边显示。数量和时限均为不限时持续搜索；两项都设置时，先达到哪项就停止并恢复。")
        description.setWordWrap(True)
        layout.addWidget(description)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(640, layout.totalHeightForWidth(640))
        if dialog.exec() == QDialog.Accepted:
            self._limits = StopLimits(hits.value(), minutes.value())
            self.ctx.settings.set("seed_stop_limits", {"hits": hits.value(), "minutes": minutes.value()})
            self._campaign_levels = {key: widget.currentData() for key, widget in levels.items()}
            self._save_campaign()
            self._update_campaign_hint()
            self.lower_check.setChecked(lower.isChecked())
            self.real11_check.setChecked(real.isChecked())

    def _save_campaign(self) -> None:
        self.ctx.settings.set("seed_campaign", {"origin": self.origin_combo.currentData(), **self._campaign_levels})

    def _update_campaign_hint(self) -> None:
        levels = self._campaign_levels
        self.progress_label.setText(
            f"自动开局 · 战斗{DIFFICULTY_LABELS[levels['combat_difficulty']]} · "
            f"经济{DIFFICULTY_LABELS[levels['economic_difficulty']]} · "
            f"资金{BUDGET_LABELS[levels['budget_difficulty']]}"
            f"\n{self._limits.description}"
        )
        self.options_btn.setToolTip("设置战斗难度、经济难度、初始资金和自动停止条件")

    def _choose_log_directory(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择包含 log.html 或 log.txt 的 Battle Brothers 日志目录",
                                                  str(self._log_directory or ""))
        if folder:
            self._set_log_directory(Path(folder))

    def _set_log_directory(self, folder: Path | None) -> None:
        if self.orch and not getattr(self.orch, 'independent', False):
            if not self.shutdown_polling():
                self.progress_label.setText('日志读取尚未结束，请稍后重试切换目录')
                return
            # Include a batch parsed just before its queued GUI signal was
            # cancelled, then switch readers only after their thread stops.
            self._accept_results(self.orch.results)
            self.orch.set_log_directory(folder)
        self._log_directory = folder
        self.ctx.settings.set("seed_log_directory", str(folder) if folder else "")
        if self.orch and not getattr(self.orch, 'independent', False):
            self.progress_label.setText("正在重新查找本次刷种子的日志…")
            self._start_polling()

    def _show_log_location(self) -> None:
        if self.orch and getattr(self.orch, 'independent', False):
            self.progress_label.setText('独立解算直接接收完整结果，无需读取游戏日志。')
            return
        path = self.orch.log_path if self.orch else None
        directories = game_mod.find_log_write_paths(self._log_directory)
        message = (f"正在读取：\n{path}" if path else "尚未连接本次刷种子日志。")
        message += "\n\n查找目录：\n" + "\n".join(str(folder) for folder in directories)
        message += "\n\n结果会边刷边显示。已有 log.txt 可用「导入已有种子日志」转为中文档案。"
        QMessageBox.information(self, "种子日志位置", message)

    def import_log(self) -> None:
        if self.orch or (self._import_worker and self._import_worker.isRunning()):
            return
        filename, _ = QFileDialog.getOpenFileName(self, "导入已有种子日志", "", "种子日志 (*.txt *.html *.htm)")
        if not filename:
            return
        self.start_btn.setEnabled(False)
        self.import_action.setEnabled(False)
        self.progress_label.setText("正在读取日志并生成中文档案…")
        track(self, '_import_worker', Worker(lambda: import_seed_log(Path(filename)), self))
        self._import_worker.done.connect(self._imported_results)
        self._import_worker.failed.connect(lambda error: self.progress_label.setText(f"导入失败：{error}"))
        self._import_worker.finished.connect(lambda: self.start_btn.setEnabled(True))
        self._import_worker.finished.connect(lambda: self.import_action.setEnabled(True))
        self._import_worker.start()

    def _imported_results(self, results: list[SeedResult]) -> None:
        self.table.setUpdatesEnabled(False)
        try:
            added = self._accept_results(results)
        finally:
            self.table.setUpdatesEnabled(True)
        self.format_combo.setCurrentIndex(self.format_combo.findData("detail"))
        partial = sum(not result.done for result in results)
        self.progress_label.setText((f"已导入 {added} 条 · 重复 {len(results) - added} 条" +
            (f" · 其中 {partial} 条日志未完整" if partial else "")) if results else
            "未找到种子记录，请选择生成器的原始 log.txt 或 log.html")
        self._show_detail()

    def _current_config(self) -> SeedGenConfig:
        mode = MODE_LABELS[self.mode_combo.currentText()]
        cfg = SeedGenConfig(common=CommonConfig.preset(mode))
        cfg.campaign = CampaignConfig(origin=self.origin_combo.currentData(), **self._campaign_levels)
        cfg.campaign.validate()
        cfg.common.EnableLowercaseSeed = self.lower_check.isChecked()
        cfg.common.UseBrotherLevel11RealAttr = self.real11_check.isChecked()
        if cfg.campaign.origin == AFEI_ORIGIN and mode not in ("map_only", "lair_only", "map_lair"):
            raise ValueError("阿飞起源人物固定，请选择地图或营地红装模式")
        if mode not in ("map_only", "lair_only", "map_lair") and self.rule_mode.currentData() != "preset":
            if self.rule_mode.currentData() in ("attributes", "traits"):
                thresholds = {}
                if self.rule_mode.currentData() == "attributes":
                    thresholds = {key: widget.value() for key, widget in self.attr_spins.items() if widget.value()}
                    thresholds.update(self.extra_attributes)
                if self.rule_mode.currentData() == 'traits' and not (self.required_traits or self.excluded_traits
                        or self.star_min or self.star_max != 24 or self.star_ranges):
                    raise ValueError('请至少设置一项星数、星位或特质条件')
                condition = brother_condition(self.bro_count.value(), thresholds,
                    self.required_traits, self.excluded_traits, self.trait_match,
                    total_min=self.star_min, total_max=self.star_max, star_ranges=self.star_ranges)
            else:
                condition = score_condition(self.bro_type_combo.currentData(), round(self.bro_score.value(), 2),
                                            self.bro_count.value(), self.bro_role.currentData())
            cfg.origins = {self.origin_combo.currentData(): OriginConfig(conditions=[condition])}
        if mode in ("map_only", "map_lair", "bro_map", "all"):
            condition = ["PortNum", self.port_count.value(), "SettlementNum", self.city_count.value(),
                         "ArmorsmithNum", self.armorsmith_count.value()]
            if self.north_south_ports.isChecked():
                condition.extend(["UpperLeftPortNum", 1, "LowerLeftPortNum", 1])
            if self.arena_port.isChecked():
                condition.extend(["ArenaPort", 1])
            cfg.map_conditions = [condition]
        if mode in ("lair_only", "map_lair", "bro_lair", "all"):
            cfg.lair_conditions = self.weapon_filter.conditions()
        return cfg

    def start(self) -> None:
        if self.orch or (self._import_worker and self._import_worker.isRunning()):
            return
        try:
            cfg = self._current_config()
            self._save_campaign()
        except ValueError as error:
            QMessageBox.warning(self, "检查筛选条件", str(error))
            return
        independent = offline_supports(cfg) and self.engine_combo.currentData() != 'game'
        if self.engine_combo.currentData() == 'offline' and not independent:
            QMessageBox.warning(self, '当前组合暂不支持独立解算',
                '官方起源支持人物、地图和红装的独立组合搜索；自制起源请使用游戏解算。')
            return
        if independent:
            self.orch = OfflineSeedSearch(limits=self._limits)
        else:
            if not self.ctx.game:
                QMessageBox.warning(self, "未找到游戏", "当前组合需要游戏解算，请先指定游戏目录")
                return
            if getattr(getattr(self.ctx, 'game_session', None), 'state', '') == 'collecting':
                QMessageBox.information(self, '正在保存错误日志', '请等待上次游戏的日志保存完成后再开始刷种子。')
                return
            if game_mod.is_game_running():
                QMessageBox.warning(self, "游戏运行中", "请先关闭游戏再开始")
                return
            self.orch = SeedGenOrchestrator(self.ctx.game, PAYLOAD_DIR,
                log_directory=self._log_directory, limits=self._limits)
        self._automatic_stop_failed = False
        self._error_reported = False
        self._seed_process_seen = False
        self._startup_report_probe_elapsed = -10
        try:
            warnings = self.orch.prepare(cfg)
        except Exception as error:
            QMessageBox.critical(self, "无法开始", str(error))
            self.orch = None
            return
        if warnings:
            QMessageBox.warning(self, "开始前的提示", "\n".join(warnings))
        try:
            if not self.orch.launch():
                raise RuntimeError("未能启动游戏，请检查 Steam 和游戏路径。")
        except Exception as error:
            try:
                self.orch.stop_and_restore()
                self.orch = None
            except Exception as restore_error:
                self.stop_btn.setEnabled(True)
                self.start_btn.setEnabled(False)
                self.ctx.set_seedgen_active(True)
                self.cfg_box.setEnabled(False)
                self.options_btn.setEnabled(False)
                self.import_action.setEnabled(False)
                QMessageBox.critical(self, "启动失败，恢复未完成", f"{error}\n{restore_error}")
                return
            QMessageBox.critical(self, "启动失败", str(error))
            return
        self.progress_label.setToolTip("")
        self._seed_process_seen = getattr(getattr(self.ctx, 'game_session', None), 'state', '') == 'running'
        self.ctx.set_seedgen_active(True)
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.cfg_box.setEnabled(False)
        self.options_btn.setEnabled(False)
        self.import_action.setEnabled(False)
        self.stop_btn.setText('停止搜索' if independent else '停止并恢复')
        self.stop_btn.setToolTip('停止独立解算并保存已命中结果' if independent else '停止游戏解算并恢复原配置')
        self.progress_label.setText(f"独立解算 · 正在筛选「{self.origin_combo.currentText()}」" if independent else
            f"正在启动游戏 · 加载完成后自动以「{self.origin_combo.currentText()}」开始")
        self.timer.start()
        self.ctx.data_changed.emit()
        self._show_detail()
        self._start_polling()

    def _start_polling(self):
        # Test sessions and manual diagnostic callers retain the synchronous
        # _poll entry point; actual file parsing runs outside the GUI thread.
        if self._poll_worker is not None or type(self.orch) not in (SeedGenOrchestrator, OfflineSeedSearch):
            return
        worker = SeedPollWorker(self.orch, self)
        self._poll_worker = worker
        worker.batch_ready.connect(self._receive_poll)
        worker.failed.connect(self._poll_failed)
        worker.start()

    def shutdown_polling(self):
        worker = self._poll_worker
        if worker is not None:
            if not worker.stop():
                return False
            self._poll_worker = None
            worker.deleteLater()
        return True

    def _receive_poll(self, results):
        worker = self.sender()
        if worker is not self._poll_worker:
            return
        try:
            if self.orch is worker.session:
                self._consume_poll(results)
        finally:
            worker.acknowledge()

    def _poll_failed(self, detail):
        if self.sender() is not self._poll_worker:
            return
        self._automatic_stop_failed = True
        self.progress_label.setText('日志读取失败，已保存结果保留 · 请点击「停止并恢复」')
        self.progress_label.setToolTip(detail)
        self._capture_seed_error('log-read-failed ' + detail)

    def _capture_seed_error(self, error="", *, final=False):
        session = self.orch
        if session is None or self._error_reported:
            return
        capture = getattr(session, 'failure_report', None)
        if capture is None or not (final or error or session.startup.stage == 'error'
                                    or getattr(session, 'script_error', '')):
            return
        try:
            snapshot = capture(error)
        except Exception as exc:
            self.progress_label.setToolTip('错误日志快照未完成：' + str(exc))
            return
        if snapshot is not None:
            self._error_reported = True
            self.error_report_ready.emit(snapshot)

    def _seed_game_state_changed(self):
        if self.orch is None or self._stopping or getattr(self.orch, 'independent', False):
            return
        if self.ctx.game_session.state == 'running':
            self._seed_process_seen = True
        elif self.ctx.game_session.state == 'idle' and self._seed_process_seen:
            self._seed_process_seen = False
            # This also catches compile failures before the session marker.
            # A normal shutdown without errors does not create a report.
            self._capture_seed_error(final=True)

    def stop(self, _checked=False, *, reason: str = "") -> None:
        if not self.orch:
            return
        self.timer.stop()
        self._automatic_stop_failed = False
        independent = getattr(self.orch, 'independent', False)
        self.progress_label.setText('正在停止解算并保存结果…' if independent else "正在恢复游戏配置…")
        self._stopping = True
        try:
            if not self.shutdown_polling():
                raise RuntimeError('日志读取尚未结束，备份已保留，请稍后重试停止。')
            self._capture_seed_error()
            restored = self.orch.stop_and_restore()
        except Exception as error:
            self._automatic_stop_failed = True
            self.timer.start()
            QMessageBox.warning(self, "恢复未完成", str(error))
            return
        finally:
            self._stopping = False
        # stop_and_restore drains trailing rows that may not have reached Qt.
        self._capture_seed_error(final=True)
        session_results = list(self.orch.results)
        self._accept_results(session_results)
        preserved = getattr(getattr(self.orch, "files", None), "preserved", [])
        self.orch = None
        self.run_panel.setVisible(self.sections.currentIndex() != 2)
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.cfg_box.setEnabled(True)
        self.options_btn.setEnabled(True)
        self.import_action.setEnabled(True)
        self.ctx.set_seedgen_active(False)
        complete = sum(result.done for result in session_results)
        partial = len(session_results) - complete
        self.progress_label.setText(f"{reason or '已停止'} · 命中 {complete} 条 · " +
                                   ('独立解算' if independent else f'恢复 {restored} 个 MOD') +
                                   (f" · 保留 {partial} 条未完整记录" if partial else ""))
        self.ctx.data_changed.emit()
        self._show_detail()
        if preserved:
            QMessageBox.information(self, "额外文件已保留", "原配置已恢复，额外变化另存到：\n" + "\n".join(str(p) for p in preserved))

    def _poll(self) -> None:
        if not self.orch:
            self.timer.stop()
            return
        if self._poll_worker is not None:
            return
        results, _ = self.orch.poll()
        self._consume_poll(results)

    def _consume_poll(self, results) -> None:
        if not self.orch:
            return
        progress = self.orch.progress
        startup = self.orch.startup
        elapsed = getattr(self.orch, "elapsed_seconds", 0)
        path = getattr(self.orch, "log_path", None)
        self.progress_label.setToolTip((f"实时读取：{path}\n" if path else "尚未连接本次日志\n") + self._limits.description)
        independent = getattr(self.orch, 'independent', False)
        if independent:
            self.progress_label.setToolTip('原版 1.5.2.3 全 DLC 独立解算\n'+self._limits.description)
        if startup.stage == "error":
            code = startup.detail.split(" ", 1)[0]
            message = {
                "origin-unavailable": "所选起源不可用，请检查对应 DLC 或起源 MOD 是否已安装并启用",
                "demo-unavailable": "当前游戏模式不支持新建战役",
                "banners-unavailable": "游戏未提供可用旗帜，请检查游戏文件",
                "settings-mismatch": "游戏开局设置与软件不一致，已阻止继续刷种子",
                "start-failed": "自动开局失败，请停止并恢复，详情见错误报告",
                "generation-failed": "生成脚本出错，请停止并恢复，详情见错误报告",
            }.get(code, "自动开局失败，请停止并恢复后查看营地诊断")
            self.progress_label.setText('独立解算失败，已保留已完成结果' if independent else message)
            self.progress_label.setToolTip(startup.detail)
        elif progress.loop_idx or self.orch.results:
            rounds = max(progress.loop_idx, max((result.loop_idx for result in self.orch.results), default=0))
            phase = {"map": "生成地图", "routes": "分析路线", "camps": "生成营地与红装",
                     "map-skipped": "复杂地图已跳过", "brothers": "筛选兄弟"}.get(getattr(progress, "phase", ""), "搜索中")
            silent = getattr(self.orch, "silent_seconds", 0)
            status = f"日志 {silent} 秒未更新，可停止并保留结果" if silent >= 30 else phase
            if independent:
                speed = self.orch.seeds_per_second
                speed_text = f'{speed:.2f}' if speed < 10 else f'{speed:.0f}'
                status = f'独立解算 · {phase} · {speed_text} 种子/秒'
            self.progress_label.setText(f"第 {rounds} 轮 · 本次命中 {len(self.orch.results)} 条 · {status} · {elapsed // 60:02}:{elapsed % 60:02}")
        elif startup.stage == "generating":
            self.progress_label.setText('独立解算 · 正在生成第一批种子' if independent else
                "已自动开局 · 正在生成第一批种子，地图生成可能需要较长时间")
        elif startup.stage == "requested":
            self.progress_label.setText(f"已选择「{self.origin_combo.currentText()}」· 正在加载战役")
        elif startup.stage == "loaded":
            self.progress_label.setText("生成器已加载 · 等待游戏主菜单准备就绪后自动开始")
        elif elapsed >= 45:
            self.progress_label.setText("尚未读到本次日志 · 游戏仍加载时请等待；已开始刷种子可在「日志」选择目录")
        self._capture_seed_error()
        if (not self._error_reported and startup.stage == 'waiting' and elapsed >= 5
                and elapsed - self._startup_report_probe_elapsed >= 10):
            # Compile errors can happen before the generator prints its marker,
            # leaving the game in the menu. Probe only while awaiting startup.
            self._startup_report_probe_elapsed = elapsed
            self._capture_seed_error(final=True)
        if results:
            self._accept_results(results)
        if results:
            actual = results[-1].origin
            if actual and actual != self.origin_combo.currentData():
                self.progress_label.setText(f"记录起源「{ORIGIN_LABELS.get(actual, actual)}」与所选不符，请停止并检查游戏脚本")
        self.export_btn.setEnabled(bool(self.results))
        if self._automatic_stop_failed:
            self.progress_label.setText("恢复未完成，备份已保留 · 请点击「停止并恢复」重试")
        elif reason := getattr(self.orch, "stop_reason", ""):
            self.stop(reason=reason)

    def _append_result(self, result: SeedResult) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._write_result(row, result)
        self.export_btn.setEnabled(True)
        if row == 0:
            self.table.selectRow(0)
        if self.table.currentRow() >= row - 1:
            self.table.scrollToBottom()

    def _write_result(self, row, result):
        summary = " · ".join(highlights(result)) or "双击查看中文档案"
        if not result.done:
            summary = "记录未完整 · " + summary
        values = [result.seed, summary,
                  ORIGIN_LABELS.get(result.origin, result.origin) or "未记录", str(result.loop_idx)]
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setToolTip(value)
            if column == 0:
                item.setData(Qt.UserRole, result)
            self.table.setItem(row, column, item)

    def _selected_result(self) -> SeedResult | None:
        row = self.table.currentRow()
        if row >= 0 and self.table.isRowHidden(row): return None
        if row not in {index.row() for index in self.table.selectionModel().selectedRows()}: return None
        item = self.table.item(row, 0) if row >= 0 else None
        return item.data(Qt.UserRole) if item else None

    def _show_detail(self) -> None:
        result = self._selected_result()
        self.copy_btn.setEnabled(result is not None)
        self.save_btn.setEnabled(result is not None and not self._trash_mode)
        self.publish_btn.setEnabled(bool(result and result.done and not self._trash_mode and not self._share_active))
        shared = False
        if result and self.library:
            try: shared = bool(self.library.shared_url(result))
            except Exception: pass
        self.publish_btn.setText('复制分享链接' if shared else '分享所选')
        if hasattr(self, 'publish_all_btn'):
            self.publish_all_btn.setEnabled(bool(self.results and self.library and not self._trash_mode and not self._share_active))
        self.note_edit.setEnabled(result is not None)
        self.export_btn.setEnabled(bool(self.results))
        self._loading_note = True
        self.note_edit.setText(self.notes.get(note_key(result), "") if result else "")
        self._loading_note = False
        self._update_preview()

    def _update_preview(self) -> None:
        result = self._selected_result()
        self.detail_label.setPlainText(self._formatted(result) if result else "")

    def _formatted(self, result: SeedResult) -> str:
        return format_seed(result, self.format_combo.currentData(), self.opener_combo.currentText(),
                           self.notes.get(note_key(result), ""))

    def _share_changed(self, *_args, save=True) -> None:
        self.opener_combo.setEnabled(self.format_combo.currentData() == "danmaku")
        self.opener_combo.setVisible(self.format_combo.currentData() == "danmaku")
        if save:
            self.ctx.settings.set("seed_share", {"format": self.format_combo.currentData(),
                "opener": self.opener_combo.currentText(), "click_copy": self.click_copy.isChecked()})
        self._update_preview()

    def _note_changed(self, text: str) -> None:
        result = self._selected_result()
        if not result or self._loading_note:
            return
        key = note_key(result)
        if text.strip():
            self.notes[key] = text.strip()
        else:
            self.notes.pop(key, None)
        self.ctx.settings.set("seed_notes", self.notes)
        self._update_preview()

    def _clicked_result(self, _row, _column) -> None:
        if self.click_copy.isChecked():
            self.copy_selected()

    def copy_selected(self) -> None:
        result = self._selected_result()
        if result:
            QApplication.clipboard().setText(self._formatted(result))
            self.copy_btn.setText("已复制 ✓")
            QTimer.singleShot(1800, self, lambda: self.copy_btn.setText("复制文案"))

    def copy_seed_codes(self) -> None:
        rows = sorted(index.row() for index in self.table.selectionModel().selectedRows()
                      if not self.table.isRowHidden(index.row()))
        if not rows:
            return
        codes = [self.table.item(row, 0).data(Qt.UserRole).seed for row in rows]
        QApplication.clipboard().setText('\n'.join(codes))
        self.copy_codes_btn.setText('已复制 ✓')
        QTimer.singleShot(1800, self, self._selection_actions)

    def _open_record(self, *_args) -> None:
        result = self._selected_result()
        if not result:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(f"种子档案 · {result.seed}")
        dialog.resize(820, 580)
        layout = QVBoxLayout(dialog)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(format_seed(result, "detail", note=self.notes.get(note_key(result), "")))
        layout.addWidget(text)
        raw = QCheckBox("查看英文原始记录（排查用）")
        raw.toggled.connect(lambda checked: text.setPlainText(raw_record(result) if checked else
            format_seed(result, "detail", note=self.notes.get(note_key(result), ""))))
        layout.addWidget(raw)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def export_txt(self) -> None:
        if not self.results:
            QMessageBox.information(self, "导出", "还没有命中结果")
            return
        filename, _ = QFileDialog.getSaveFileName(self, "导出全部好种子", "好种子.txt", "文本文档 (*.txt)")
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".txt":
            path = path.with_suffix(".txt")
        content = format_collection(self.results, self.format_combo.currentData(), self.opener_combo.currentText(), self.notes)
        try:
            path.write_text(content, encoding="utf-8-sig")
        except OSError as error:
            QMessageBox.warning(self, "导出失败", f"无法写入 {path}\n{error}")
            return
        QMessageBox.information(self, "已导出", f"{len(self.results)} 条好种子已保存为 TXT：\n{path}")
