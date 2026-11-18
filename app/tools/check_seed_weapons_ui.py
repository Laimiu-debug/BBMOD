"""Render the real weapon-filter page in an isolated profile; no game launch."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QSlider, QSplitter
from core.seedgen.log_watcher import SeedResult
from ui.main_window import MainWindow, apply_dark_palette
from core.seedgen.weapons import WeaponRequirement
from ui.design_tokens import SIZE
from ui.workers import Worker


def main():
    output = Path(os.environ.get('BBMOD_UI_QA_DIR', ROOT / 'build/review/seed-weapons'))
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='bbmod-weapons-ui-') as temporary, \
            patch('core.game.locate_game', return_value=None), patch('core.game.probe_game_running', return_value=False):
        os.environ['APPDATA'] = temporary
        app = QApplication([])
        apply_dark_palette(app)
        window = MainWindow(auto_updates=False)
        window.setAttribute(Qt.WA_DontShowOnScreen)
        app.setProperty('bbmodReduceMotion', True)
        window.show()
        deadline = time.monotonic() + 30
        while any(worker.isRunning() for worker in window.findChildren(Worker)):
            assert time.monotonic() < deadline, 'UI worker did not finish'
            QTest.qWait(25)
        window.select_page(3)
        page = window.seedgen
        page.mode_combo.setCurrentText('只找红装')
        filt = page.weapon_filter
        filt.weapons_enabled.click()
        filt.edit_buttons[0].click()
        editor = filt.editor
        editor.weapon.setCurrentIndex(editor.weapon.findData('weapon.named_greatsword'))
        editor.save.click()
        filt.add.click()
        editor = filt.editor
        editor.weapon.setCurrentIndex(editor.weapon.findData('weapon.named_javelin'))
        for key, number in dict(count=2, damage=75, penetration=50, quality=49).items():
            editor.fields[key].setText(str(number))
        editor.save.click()
        # A clearly marked fixture exercises result layout, not game acceptance.
        record = SeedResult('UI_FIXTURE', 1, done=True, lines=[
            'ItemInfo(RangedWeapon): weapon.named_javelin(RegularDamage:75%|DirectDamageAdd:100%) MinDamage:40 MaxDamage:60 DirectDamage:0.45 AmmoMax:5'])
        page._accept_results([record])
        page.format_combo.setCurrentIndex(page.format_combo.findData('detail'))
        page.table.selectRow(0)
        report = []
        assert not window.findChildren(QSlider) and not window.findChildren(QSplitter)
        assert all(spin.buttonSymbols() == QAbstractSpinBox.NoButtons for spin in window.findChildren(QAbstractSpinBox))
        for width, height in ((1360, 880), (1080, 720), (960, 600)):
            window.resize(width, height)
            page.sections.setCurrentIndex(0)
            QTest.qWait(100)
            assert (window.width(), window.height()) == (width, height)
            assert not window.page_scrolls[3].horizontalScrollBar().maximum()
            outer = window.page_scrolls[3]
            assert not outer.verticalScrollBar().maximum(), (width, height, outer.viewport().size().toTuple(),
                page.size().toTuple(), page.minimumSizeHint().toTuple(), page.sections.minimumSizeHint().toTuple(),
                page.run_panel.minimumSizeHint().toTuple(), outer.verticalScrollBar().maximum())
            assert page.expedition_scroll.horizontalScrollBar().maximum() == 0
            assert page.expedition_scroll.verticalScrollBar().maximum() == 0
            assert window.rect().contains(page.start_btn.mapTo(window, page.start_btn.rect().bottomRight()))
            for widget in (filt.edit_buttons[0], filt.edit_buttons[1], filt.add, page.start_btn):
                assert widget.visibleRegion().contains(widget.rect().adjusted(2, 2, -2, -2)), widget.text()
            button = filt.edit_buttons[1]
            assert button.height() >= SIZE['controlTarget']
            target_size = button.size().toTuple()
            # Dispatch to the window, so another widget intercepting a click fails the check.
            click = button.mapTo(window, button.rect().center())
            assert window.childAt(click) is button
            assert window.grab().save(str(output / f'weapons-{width}.png'))
            QTest.mouseClick(window.windowHandle(), Qt.LeftButton, pos=click)
            QTest.qWait(50)
            editor = filt.editor
            assert editor is not None and editor.weapon.currentData() == 'weapon.named_javelin'
            field = editor.fields['score']
            assert editor.childAt(field.mapTo(editor, field.rect().center())) is field
            field.setFocus()
            field.selectAll()
            QTest.keyClicks(field, '85')
            assert editor.grab().save(str(output / f'weapon-editor-{width}.png'))
            QTest.wheelEvent(editor.windowHandle(), field.mapTo(editor, field.rect().center()), QPoint(0, -120))
            assert field.text() == '85'
            before = list(filt.rows)
            QTest.keyClick(editor, Qt.Key_Escape)
            assert filt.editor is None and filt.rows == before
            QTest.mouseClick(window.windowHandle(), Qt.LeftButton, pos=click)
            editor = filt.editor
            count = editor.fields['count']
            count.setFocus()
            count.selectAll()
            QTest.keyClicks(count, '3')
            QTest.keyClick(count, Qt.Key_Return)
            assert filt.rows == [WeaponRequirement('weapon.named_greatsword'),
                                 WeaponRequirement('weapon.named_javelin', 3, 75, 50, None, 49)]
            filt.edit_buttons[1].click()
            filt.editor.fields['count'].setText('2')
            filt.editor.save.click()
            report.append({'size': [width, height], 'edit_target': target_size,
                           'second_rule_isolated': True, 'cancel_and_save': True})
            page.sections.setCurrentIndex(1)
            assert page.export_btn.isVisible()
            assert '伤害品质 75%' in page.detail_label.toPlainText()
        window.close()
        result = {'game_started':False, 'fixture_data_used':True, 'layouts':report, 'weapon_types':50,
                  'config': page._current_config().lair_conditions}
        (output / 'validation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
