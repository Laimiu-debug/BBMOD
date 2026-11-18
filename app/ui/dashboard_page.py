"""仪表盘页：营地 Hero 简报 + 行军步骤 + 诊断纸面井。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import game as game_mod
from core.diagnostics import DiagnosisReport, diagnose
from core.gamelog import load_log
from core.modinfo import analyze_zip
from .app_context import AppContext
from .design_tokens import COLOR, SPACE
from .workers import Worker, track
from .theme import CampHeader, MUTED, PanelChrome, RED, style_button, style_table
from PySide6.QtGui import QColor

SEVERITY_TEXT = {"error": "错误", "warning": "警告", "info": "提示"}


class DashboardPage(QWidget):
    choose_game = Signal()
    localization = Signal()
    browse_mods = Signal(str)
    support_requested = Signal()

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.report: DiagnosisReport | None = None

        root = QVBoxLayout(self)
        root.setSpacing(SPACE['sm'])

        status = CampHeader()
        status_layout = QVBoxLayout(status)
        status_layout.setContentsMargins(SPACE['xl'], SPACE['md'], SPACE['xl'], SPACE['md'])
        status_layout.setSpacing(SPACE['xs'])
        self.overview_label = QLabel('正在检查营地状态…')
        self.overview_label.setObjectName('campOverview')
        self.overview_label.setWordWrap(True)
        self.overview_label.setTextFormat(Qt.PlainText)
        status_layout.addWidget(self.overview_label)
        self.info_label = QLabel('检测中…')
        self.info_label.setWordWrap(True)
        self.info_label.setTextFormat(Qt.PlainText)
        self.info_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info_label.hide()
        status_row = QHBoxLayout()
        status_row.setSpacing(SPACE['sm'])
        details_btn = QPushButton('目录与技术详情')
        details_btn.setCheckable(True)
        details_btn.toggled.connect(self.info_label.setVisible)
        self.refresh_btn = QPushButton('重新检测')
        style_button(self.refresh_btn, 'refresh')
        self.refresh_btn.clicked.connect(self.refresh)
        status_row.addWidget(details_btn)
        status_row.addWidget(self.refresh_btn)
        status_row.addStretch()
        status_layout.addLayout(status_row)
        status_layout.addWidget(self.info_label)
        root.addWidget(status)

        steps = QFrame()
        steps.setObjectName('marchSteps')
        steps_layout = QHBoxLayout(steps)
        steps_layout.setContentsMargins(SPACE['md'], SPACE['sm'], SPACE['md'], SPACE['sm'])
        steps_layout.setSpacing(SPACE['sm'])
        caption = QLabel('行军步骤')
        caption.setObjectName('fieldCaption')
        steps_layout.addWidget(caption)
        for title, glyph, action in (
                ('选择游戏目录', 'folder', self.choose_game.emit),
                ('检查当前汉化', 'book', self.localization.emit),
                ('浏览在线 MOD', 'shield', lambda: self.browse_mods.emit(''))):
            button = QPushButton(title)
            style_button(button, glyph)
            button.clicked.connect(lambda checked=False, callback=action: callback())
            steps_layout.addWidget(button)
        steps_layout.addStretch(1)
        root.addWidget(steps)

        well = PanelChrome('diagnosisWell')
        diag_layout = well.body()
        heading = QLabel('健康诊断')
        heading.setObjectName('sectionHeading')
        diag_layout.addWidget(heading)
        self.summary_label = QLabel('等待选择游戏')
        self.summary_label.setObjectName('diagnosisSummary')
        self.summary_label.setWordWrap(True)
        self.show_info = QPushButton('显示普通提示')
        self.show_info.setCheckable(True)
        self.show_info.toggled.connect(lambda: self._show_report(self.report) if self.report else None)
        self.support_btn = QPushButton('提交错误报告…')
        self.support_btn.setToolTip('预览诊断结果和近期日志，确认后提交到官网；也可导出 TXT。')
        self.support_btn.clicked.connect(lambda: self.support_requested.emit())
        tools = QHBoxLayout()
        tools.setSpacing(SPACE['sm'])
        tools.addWidget(self.summary_label, 1)
        tools.addWidget(self.show_info)
        tools.addWidget(self.support_btn)
        diag_layout.addLayout(tools)
        self.table = QTableWidget(0, 4)
        style_table(self.table)
        self.table.setColumnWidth(0, 68)
        self.table.setColumnWidth(1, 180)
        self.table.setHorizontalHeaderLabels(['级别', '对象', '问题', '修复建议'])
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        diag_layout.addWidget(self.table, 1)
        self.empty_label = QLabel('选择游戏目录后，这里会显示诊断结果。')
        self.empty_label.setObjectName('diagnosisEmpty')
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.setWordWrap(True)
        diag_layout.addWidget(self.empty_label, 1)
        self.table.hide()
        root.addWidget(well, 1)

    def refresh(self) -> None:
        if getattr(self, '_worker', None) and self._worker.isRunning():
            self._refresh_pending = True
            return
        g = self.ctx.game
        if not g:
            self.info_label.setText('未找到游戏，请点击上方「更换目录」指定安装目录。')
            return
        base = game_mod.check_base_archive(g.data_dir)
        dlcs = game_mod.installed_dlcs(g.data_dir)
        base_txt = base.summary if base else '未找到 data_001.dat'
        lines = [
            f'安装目录：{g.root}',
            f'游戏版本：{g.version}（本软件按 1.5.2.3 校准）   基座档案：{base_txt}',
            f'DLC：{sum(dlcs.values())}/{len(dlcs)}',
            f'日志目录：{self.ctx.log_dir() or "未找到"}',
        ]
        self.info_label.setText('\n'.join(lines))

        self.summary_label.setText('正在检测…')
        self.refresh_btn.setEnabled(False)
        track(self, '_worker', Worker(self._run_diagnosis, self))
        self._worker.done.connect(self._show_report)
        self._worker.failed.connect(lambda e: (self.summary_label.setText(f'诊断失败：{e}'),
                                               self.refresh_btn.setEnabled(True)))
        self._worker.finished.connect(self._finish_refresh)
        self._worker.start()

    def _finish_refresh(self) -> None:
        if getattr(self, '_refresh_pending', False):
            self._refresh_pending = False
            self.refresh()

    def _run_diagnosis(self) -> DiagnosisReport:
        g = self.ctx.game
        analyze = self.ctx.mm.analyze if self.ctx.mm else analyze_zip
        installed = [analyze(z) for z in sorted(g.data_dir.glob('*.zip'))]
        log_dir = self.ctx.log_dir()
        rows = load_log(log_dir / 'log.html') if log_dir else []
        return diagnose(g, installed, rows)

    def _show_report(self, report: DiagnosisReport) -> None:
        self.report = report
        issues = [issue for issue in report.sorted() if issue.severity != 'info' or self.show_info.isChecked()]
        self.table.setVisible(bool(issues))
        self.empty_label.setVisible(not issues)
        self.empty_label.setText(
            '未发现错误或警告，可以继续整备。\n点击「显示普通提示」查看检查说明。'
            if report.issues else '未发现需要处理的问题。\n更换 MOD 后可重新检测。')
        self.summary_label.setText(
            f'共 {len(report.issues)} 条 —— 错误 {report.error_count} · 警告 {report.warning_count} · 提示 '
            f'{len(report.issues) - report.error_count - report.warning_count}'
        )
        self.table.setRowCount(0)
        self.table.setRowCount(len(issues))
        for i, issue in enumerate(issues):
            level = QTableWidgetItem(SEVERITY_TEXT[issue.severity])
            if issue.severity == 'error':
                level.setForeground(QColor(RED))
            elif issue.severity == 'warning':
                level.setForeground(QColor(COLOR['warning']))
            else:
                level.setForeground(QColor(MUTED))
            self.table.setItem(i, 0, level)
            self.table.setItem(i, 1, QTableWidgetItem(issue.source))
            self.table.setItem(i, 2, QTableWidgetItem(issue.title + (f'\n{issue.detail[:200]}' if issue.detail else '')))
            self.table.setItem(i, 3, QTableWidgetItem(issue.fix or ''))
            if issue.dependency:
                button = QPushButton('查找前置：' + issue.dependency)
                button.setToolTip(issue.fix or '在官网军械库中查找前置')
                button.clicked.connect(lambda checked=False, target=issue.dependency: self.browse_mods.emit(target))
                self.table.setCellWidget(i, 3, button)
        self.table.resizeRowsToContents()
        self.refresh_btn.setEnabled(True)
