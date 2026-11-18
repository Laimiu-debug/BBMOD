import re
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QLayout, QScrollArea

from core.item_inspector import catalog
from core.paths import resource_path
from core import game as game_mod
from core.seedgen.config_emitter import CommonConfig, SeedGenConfig, render_lair_row, write_configs
from core.seedgen.log_watcher import SeedResult
from core.seedgen.presentation import format_seed
from core.seedgen.weapons import (
    NAMED_WEAPONS, WEAPON_CHOICES, WeaponRequirement, weapon_condition, weapon_filter_condition,
)
from core.settings import Settings
from ui.seedgen_page import SeedGenPage


def test_weapon_names_share_the_reviewed_equipment_catalog():
    items = catalog()
    assert NAMED_WEAPONS == {identifier: item['zh'] for identifier, item in items.items()
                             if item['kind'] == 'weapon'}
    assert len(NAMED_WEAPONS) == 50
    assert NAMED_WEAPONS['weapon.named_greatsword'] == '巨剑'
    assert WEAPON_CHOICES['weapon'] == '任意武器'


def test_weapon_catalog_matches_the_actual_game_scripts():
    directory = resource_path('build/full-l10n/decompiled/scripts/items/weapons/named')
    if not directory.is_dir():
        pytest.skip('Official decompiled scripts unavailable')
    actual = set()
    for path in directory.glob('*.nut'):
        match = re.search(r'this\.m\.ID = "([^"]+)"', path.read_text('utf-8-sig'))
        if match:
            actual.add(match[1])
    assert set(NAMED_WEAPONS) == actual
    assert len(NAMED_WEAPONS) == 50


@pytest.mark.parametrize('args', [
    ('weapon.fake', 1), ('weapon.named_javelin"], print(1)', 1),
    ('weapon', 0), ('weapon', 201), ('weapon', True),
    ('weapon', 1, -1), ('weapon', 1, 101), ('weapon', 1, True), ('weapon', 1, None, 1.5),
])
def test_invalid_weapon_criteria_are_rejected(args):
    with pytest.raises(ValueError):
        weapon_condition(*args)


def test_actual_squirrel_checker_filters_types_quantities_and_same_item_affixes(tmp_path):
    sq = resource_path('build/full-l10n/tools/bin/sq.exe')
    if not sq.is_file():
        pytest.skip('Offline Squirrel interpreter unavailable')
    payload = resource_path('seedgen/payload')
    cfg = SeedGenConfig(common=CommonConfig.preset('lair_only'),
                        lair_conditions=[weapon_condition('weapon.named_javelin', 2, 75, 75)])
    write_configs(payload, tmp_path, cfg)
    rows = {
        'plain': weapon_condition('weapon.named_javelin'),
        'damage': weapon_condition('weapon.named_javelin', 1, 75),
        'zero': weapon_condition('weapon.named_javelin', 1, 0),
        'range': weapon_condition('range', 2),
        'allWeapons': weapon_condition('weapon', 2),
        'twoHanded': weapon_condition('two_hand', 1),
        'penetration': weapon_condition('weapon.named_javelin', 1, None, 75),
    }
    source = r'''
::SeedGenerator <- {};
::include <- function(path) { dofile(path + ".nut"); };
include("seed_generator/config_common");
include("seed_generator/config_lair_condition");
include("seed_generator/function_lair_output_check");
local S = ::SeedGenerator;
local LairOutput = S.LairOutput; local NamedAttr = S.NamedAttr;
assert(S.CommonConfig.GenerateSettlementMode && !S.CommonConfig.GenerateBrotherMode);
assert(S.CommonConfig.PrintLairInfo && S.CommonConfig.PrintLairNamedDetail && S.CommonConfig.OnlyPrintMatchingLair);
assert(!S.CommonConfig.OnlyPrintMatchingSettlement);
S.Const <- {Items={ItemType={Helmet=1,Armor=2,Shield=4,MeleeWeapon=8,TwoHanded=16,OneHanded=32,RangedWeapon=64}}};
S.Math <- {round=function(n){return floor(n+0.5);}};
S.NamedIndexDict <- {};
S.named_total_num <- 0;
S.lair_info_list <- [];
S.logError <- function(e){throw e;};
local cases=0;
function item(id, first, roll1, second, roll2, flags=64) {
    local index=::SeedGenerator.NamedIndexDict.len();
    ::SeedGenerator.NamedIndexDict[index] <- [first,roll1,0,100,second,roll2,0,100];
    return {m={ID=id,NamedInitIndex=index},Flags=flags,
        isItemType=function(flag){return (this.Flags & flag)!=0;}};
}
function run(rule, items, expected) {
    local S=::SeedGenerator;
    local lair=array(S.LairInfoEntryNum,0);
    lair[S.LairInfoEntry.NamedItemsList]=items;
    S.LairOutputConditionArray=[rule]; S.lair_info_list=[lair]; S.named_total_num=items.len();
    assert(S.lairOutoutCheck()==expected); cases++;
}
local configured=S.LairOutputConditionArray[0];
local D=S.NamedAttr.RegularDamage; local P=S.NamedAttr.DirectDamageAdd; local A=S.NamedAttr.AmmoMax;
local good=item("weapon.named_javelin",D,75,P,75);
local best=item("weapon.named_javelin",P,100,D,100);
local weak=item("weapon.named_javelin",D,74,P,100);
local damageOnly=item("weapon.named_javelin",D,100,A,100);
local penetrationOnly=item("weapon.named_javelin",P,100,A,100);
local axe=item("weapon.named_throwing_axe",D,100,P,100);
run(configured,[good,best],0);
run(configured,[good],-1);
run(configured,[good,weak],-1);
run(configured,[damageOnly,penetrationOnly],-1);
run(configured,[good,axe],-1);
run(configured,[],-1);
'''
    source += '\n'.join(f'local {key}={render_lair_row(row).rstrip(",")};' for key, row in rows.items())
    source += r'''
run(plain,[penetrationOnly],0);
run(plain,[axe],-1);
run(damage,[damageOnly],0);
run(damage,[penetrationOnly],-1);
run(zero,[penetrationOnly],-1);
run(zero,[item("weapon.named_javelin",D,0,A,0)],0);
run(penetration,[penetrationOnly],0);
run(penetration,[damageOnly],-1);
run(range,[good,axe],0);
local sword=item("weapon.named_greatsword",D,100,P,100,8|16);
run(range,[good,sword],-1);
run(allWeapons,[good,sword],0);
run(twoHanded,[sword],0);
run(twoHanded,[good],-1);
run([S.LairOutput.NamedNumber,2],[good,axe],0);
print("WEAPON_FILTER_PASS cases="+cases+"\n");
'''
    script = tmp_path / 'weapons.nut'
    script.write_text(source, encoding='utf-8')
    result = subprocess.run([str(sq), str(script)], cwd=tmp_path, capture_output=True, timeout=15)
    assert result.returncode == 0 and not result.stderr and b'WEAPON_FILTER_PASS cases=20' in result.stdout, (result.stdout + result.stderr).decode(errors='replace')


def test_ui_selection_reaches_all_red_loot_modes_and_survives_reopen(tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = Settings.__new__(Settings)
    settings.path, settings.data = tmp_path / 'settings.json', {}
    context = SimpleNamespace(game=None, settings=settings)
    page = SeedGenPage(context)
    page.resize(840, 620)
    page.show()
    page.mode_combo.setCurrentText('只找红装')
    page.rule_mode.setCurrentIndex(page.rule_mode.findData('traits'))  # Empty inactive trait rule must not block loot.
    assert not page.filter_tabs.isTabEnabled(0) and not page.filter_tabs.isTabEnabled(1)
    filt = page.weapon_filter
    filt.weapons_enabled.setFocus()
    QTest.keyClick(filt.weapons_enabled, Qt.Key_Space)
    assert filt.weapons_enabled.isChecked() and filt.rules_panel.isVisible()
    filt.edit_buttons[0].click()
    editor = filt.editor
    for identifier, label in NAMED_WEAPONS.items():
        assert editor.weapon.itemText(editor.weapon.findData(identifier)) == label
    editor.weapon.setCurrentIndex(editor.weapon.findData('weapon.named_javelin'))
    for key, value in dict(count=2, damage=75, penetration=75, score=90, quality=80).items():
        editor.fields[key].setText(str(value))
    editor.save.click()
    filt.add.click()
    editor = filt.editor
    editor.weapon.setCurrentIndex(editor.weapon.findData('weapon.named_greatsword'))
    editor.save.click()
    requirements = [WeaponRequirement('weapon.named_javelin', 2, 75, 75, 90, 80),
                    WeaponRequirement('weapon.named_greatsword')]
    cfg = page._current_config()
    assert cfg.lair_conditions == [weapon_filter_condition(requirements, 20)]
    assert cfg.origins == {} and cfg.map_conditions is None
    page.rule_mode.setCurrentIndex(page.rule_mode.findData('attributes'))
    for label in ('人物 + 红装', '人物 + 地图 + 红装'):
        page.mode_combo.setCurrentText(label)
        assert page._current_config().lair_conditions == cfg.lair_conditions
        assert page._current_config().origins
    for label in ('只找地图', '人物 + 地图', '只找开局兄弟（快）'):
        page.mode_combo.setCurrentText(label)
        assert page._current_config().lair_conditions is None
    reopened = SeedGenPage(context)
    reopened.mode_combo.setCurrentText('只找红装')
    assert reopened._current_config().lair_conditions == cfg.lair_conditions
    reopened.weapon_filter.weapons_enabled.setChecked(False)
    reopened.named_min.setValue(28)
    assert reopened._current_config().lair_conditions == [['NamedNumber', 28]]
    reopened.weapon_filter.weapons_enabled.setChecked(True)
    assert reopened._current_config().lair_conditions == [weapon_filter_condition(requirements, 28)]
    reopened.weapon_filter.total_enabled.setChecked(False)
    reopened.weapon_filter.match.setCurrentIndex(1)
    assert reopened._current_config().lair_conditions == [weapon_filter_condition(requirements, match='any')]
    reopened.weapon_filter.edit_buttons[1].click()
    reopened.weapon_filter.editor.remove.click()
    assert len(reopened.weapon_filter.rows) == 1
    assert reopened._current_config().lair_conditions == [weapon_filter_condition(requirements[:1], match='any')]
    reopened.close()
    page.close()
    app.processEvents()


def test_unknown_saved_values_fall_back_without_emitting_custom_script(tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = Settings.__new__(Settings)
    settings.path = tmp_path / 'settings.json'
    settings.data = {'seed_lair_filter': {'kind':'weapon','weapon':'unknown','count':-5,'damage':'bad','penetration':True}}
    page = SeedGenPage(SimpleNamespace(game=None, settings=settings))
    page.mode_combo.setCurrentText('只找红装')
    assert page._current_config().lair_conditions == [weapon_filter_condition([WeaponRequirement()])]
    page.close()


@pytest.fixture
def weapon_ui(tmp_path):
    from ui.theme import apply_theme
    app = QApplication.instance() or QApplication([])
    apply_theme(app, {'font_size': 12})
    settings = Settings.__new__(Settings)
    settings.path = tmp_path / 'settings.json'
    choices = list(NAMED_WEAPONS)[:8]
    settings.data = {'seed_lair_filter': {'version': 2, 'weapons_enabled': True,
        'rows': [dict(weapon=weapon, count=n + 1) for n, weapon in enumerate(choices)]}}
    page = SeedGenPage(SimpleNamespace(game=None, settings=settings))
    page.mode_combo.setCurrentText('只找红装')
    page.layout().setContentsMargins(0, 0, 0, 0)
    page.layout().setSizeConstraint(QLayout.SetMinimumSize)
    scroll = QScrollArea()
    scroll.setObjectName('pageScroll')
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setWidget(page)
    yield app, page, scroll
    page.map_preview.shutdown()
    scroll.close()
    app.processEvents()


def click_at_window(widget):
    """Send the click to the window, so clipped/overlapping controls fail."""
    window = widget.window()
    point = widget.mapTo(window, widget.rect().center())
    assert window.childAt(point) is widget
    QTest.mouseClick(window.windowHandle(), Qt.LeftButton, pos=point)
    QApplication.processEvents()


@pytest.mark.parametrize('width,height,font_size', [(1280, 840, 12), (840, 620, 12), (840, 620, 18)])
def test_second_and_eighth_rules_have_reachable_independent_editors(weapon_ui, width, height, font_size):
    from ui.theme import apply_theme
    from ui.design_tokens import SIZE
    from ui.seed_weapon_filter import SeedWeaponFilter
    app, page, scroll = weapon_ui
    filt = page.weapon_filter
    apply_theme(app, {'font_size': font_size})
    scroll.resize(width, height)
    scroll.show()
    QTest.qWait(60)
    assert scroll.horizontalScrollBar().maximum() == 0
    assert not filt.previous.isEnabled() and filt.next.isEnabled()
    for index in (1, 7):
        while filt.page < index // filt.page_size:
            page.expedition_scroll.ensureWidgetVisible(filt.next)
            click_at_window(filt.next)
        if index == 7:
            assert not filt.next.isEnabled()
        edit = filt.edit_buttons[index % filt.page_size]
        page.expedition_scroll.ensureWidgetVisible(edit)
        assert edit.height() >= SIZE['controlTarget']
        before = list(filt.rows)
        click_at_window(edit)
        dialog = filt.editor
        assert dialog.weapon.currentData() == before[index].weapon
        for key, value in dict(count=12, damage=0, penetration=100, score=76, quality=83).items():
            field = dialog.fields[key]
            click_at_window(field)
            field.selectAll()
            QTest.keyClicks(field, str(value))
        assert before == filt.rows
        click_at_window(dialog.save)
        expected = WeaponRequirement(before[index].weapon, 12, 0, 100, 76, 83)
        assert filt.rows == [expected if n == index else rule for n, rule in enumerate(before)]
        assert filt.conditions() == [weapon_filter_condition(filt.rows, 20)]
        persisted = Settings.__new__(Settings)
        persisted.path = page.ctx.settings.path
        persisted.load()
        assert SeedWeaponFilter(persisted).rows == filt.rows


@pytest.mark.parametrize('focused', [False, True])
def test_ui_wheel_never_changes_committed_conditions_or_draft(weapon_ui, focused):
    app, page, scroll = weapon_ui
    filt = page.weapon_filter
    scroll.resize(840, 420)
    scroll.show()
    QTest.qWait(60)
    expected = list(filt.rows)
    saved = json.dumps(page.ctx.settings.get('seed_lair_filter'), sort_keys=True)
    for field in (filt.total, filt.match, filt.edit_buttons[0]):
        scroll.ensureWidgetVisible(field)
        if focused:
            field.setFocus()
        else:
            filt.weapons_enabled.setFocus()
        app.processEvents()
        for modifier in (Qt.NoModifier, Qt.ControlModifier):
            QTest.wheelEvent(scroll.windowHandle(), field.mapTo(scroll, field.rect().center()),
                             QPoint(0, -120), stateKey=modifier)
            app.processEvents()
    filt.edit_buttons[0].click()
    dialog = filt.editor
    for widget in (dialog.weapon, *dialog.fields.values()):
        if focused:
            widget.setFocus()
        else:
            dialog.cancel.setFocus()
        for modifier in (Qt.NoModifier, Qt.ControlModifier):
            QTest.wheelEvent(dialog.windowHandle(), widget.mapTo(dialog, widget.rect().center()),
                             QPoint(0, -120), stateKey=modifier)
    assert dialog.weapon.currentData() == expected[0].weapon
    assert dialog.fields['count'].text() == '1' and not dialog.fields['damage'].text()
    dialog.cancel.click()
    assert filt.rows == expected and filt.total.value() == 20 and filt.match.currentData() == 'all'
    assert json.dumps(page.ctx.settings.get('seed_lair_filter'), sort_keys=True) == saved


def test_popup_keyboard_cancel_and_invalid_count(weapon_ui):
    app, page, scroll = weapon_ui
    filt = page.weapon_filter
    scroll.resize(840, 620)
    scroll.show()
    app.processEvents()
    before = list(filt.rows)
    filt.add.click()
    dialog = filt.editor
    combo = dialog.weapon
    combo.showPopup()
    assert combo.view().isVisible()
    QTest.keyClick(combo.view(), Qt.Key_End)
    QTest.keyClick(combo.view(), Qt.Key_Return)
    assert combo.currentIndex() == combo.count() - 1
    dialog.fields['count'].clear()
    dialog.save.click()
    assert dialog.isVisible() and dialog.error.isVisible() and filt.rows == before
    QTest.keyClick(dialog, Qt.Key_Escape)
    assert filt.editor is None and filt.rows == before
    filt.edit_buttons[1].click()
    filt.editor.fields['quality'].setText('65')
    filt.editor.cancel.click()
    assert filt.rows == before
    filt.add.click()
    dialog = filt.editor
    dialog.fields['count'].setText('200')
    dialog.resize(dialog.width(), 320)
    app.processEvents()
    dialog.scroll.ensureWidgetVisible(dialog.fields['quality'])
    assert dialog.scroll.verticalScrollBar().maximum() > 0
    assert dialog.childAt(dialog.save.mapTo(dialog, dialog.save.rect().center())) is dialog.save
    click_at_window(dialog.save)
    assert filt.rows[-1] == WeaponRequirement(count=200) and len(filt.rows) == len(before) + 1
    last_page = (len(filt.rows) - 1) // filt.page_size + 1
    assert filt.page_label.text() == f'{last_page} / {last_page}'


def test_result_names_and_affix_rolls_are_kept_separate_from_final_weapon_stats():
    seed = SeedResult('REDJAVELIN', 1, done=True, lines=[
        'ItemInfo(RangedWeapon): weapon.named_javelin(RegularDamage:75%|DirectDamageAdd:100%) MinDamage:40 MaxDamage:60 DirectDamage:0.45 AmmoMax:5',
        'ItemInfo(Armor): armor.named_coat(StaminaModifier:50%|Condition:75%) Armor:250',
        'ItemInfo(OneHanded): weapon.unknown MinDamage:30',
    ])
    text = format_seed(seed)
    assert NAMED_WEAPONS['weapon.named_javelin'] + '（红装）：伤害品质 75%；穿甲品质 100%' in text
    assert '最低伤害 40' in text and '无视护甲比例 45%' in text
    assert '护甲（红装）：' in text and '护甲 250' in text
    assert '单手武器（红装）：最低伤害 30' in text


def test_seed_launch_uses_normal_desktop_path_and_keeps_copy_guard(tmp_path):
    root = tmp_path / 'game'
    game = SimpleNamespace(root=root, exe=root / 'win32/BattleBrothers.exe')
    with patch('core.game.find_steam_root', return_value=None), \
         patch('core.game.os.startfile', create=True) as desktop, \
         patch('core.game.subprocess.Popen') as child:
        assert game_mod.launch_game(game, via_steam=False)
        desktop.assert_called_once_with(str(game.exe), cwd=str(game.exe.parent))
        child.assert_not_called()
        desktop.side_effect = OSError('launch unavailable')
        assert not game_mod.launch_game(game, via_steam=False)
    steam = tmp_path / 'steam'
    (steam / 'steamapps/common/Battle Brothers').mkdir(parents=True)
    (steam / 'steamapps/appmanifest_365360.acf').write_text('"installdir" "Battle Brothers"')
    with patch('core.game.find_steam_root', return_value=steam), \
         patch('core.game.list_steam_libraries', return_value=[steam]), \
         patch('core.game.os.startfile', create=True) as desktop:
        with pytest.raises(RuntimeError, match='隔离测试'):
            game_mod.launch_game(game, via_steam=False)
        desktop.assert_not_called()


def test_actual_main_loop_loot_only_ignores_map_and_character_filters(tmp_path):
    sq = resource_path('build/full-l10n/tools/bin/sq.exe')
    if not sq.is_file():
        pytest.skip('Offline Squirrel interpreter unavailable')
    source = r'''
::Time <- {clearEvents=function(){},setVirtualTime=function(n){},getExactTime=function(){return 0.0;}};
::Math <- {seedRandomString=function(s){},rand=function(a,b){return a;}};
::outputs <- 0; ::aligned <- 0; ::named <- 0;
::logInfo <- function(s) {};
::SeedGenerator <- {LowestScore=0,Attr={},AttrNum=0,Role={},RoleName=["Melee"],RoleNum=1,
BroOutput={},BroOutputConditionArray=[],MaxRoleArray={},BroSortEntry={},BroScoreEntry={},BroSortEntryNum=0,BroEntryNum=0,
LoopPrintInterval=10000,DebugConfig={DebugMode=false},EndlessLoopFlag=false,lair_info_list=[],
CommonConfig={GenerateSettlementMode=true,GenerateBrotherMode=false,PrintLairInfo=true,
PrintLairNamedDetail=true,OnlyPrintMatchingLair=true,OnlyPrintMatchingSettlement=false,EnableLowercaseSeed=false},
generateSettlement=function(seed,world){if(this.CurrentLoop==6) throw "finished"; return -1;},
generateBrother=function(seed,world,align){assert(align);::aligned++;},
generateLairInfo=function(){return this.CurrentLoop%2==0?0:-1;},
printLairInfo=function(){::named++;},printSettlementInfo=function(){::outputs++;}};
::World <- {getPlayerRoster=function(){return {clear=function(){}};},
Assets={getStash=function(){return {clear=function(){},resize=function(n){}};}},
clearScene=function(){},EntityManager={clear=function(){}},FactionManager={clear=function(){},runSimulation=function(){}}};
::world <- {setAutoPause=function(n){},setPause=function(n){},Time=::Time,Math=::Math,World=::World,logInfo=::logInfo,
m={IsRunningUpdatesWhilePaused=false,CampaignSettings={Seed="AAAAAAAAAA",StartingScenario={getID=function(){return "scenario.cultists";},onSpawnPlayer=function(){}}}}};
::mods_hookClass <- function(path, callback){callback(::world);};
::mods_override <- function(o, name, fn){o[name] <- fn;};
'''
    source += f'dofile("{resource_path("seedgen/payload/seed_generator/function_main_loop.nut").as_posix()}");\n'
    source += r'''
local ended=false;
try { ::world.startNewCampaign(); } catch(error) {if(error!="finished") throw error; ended=true;}
assert(ended && ::aligned==6 && ::outputs==3 && ::named==3);
print("LOOT_ONLY_LOOP_PASS\n");
'''
    path = tmp_path / 'loot_loop.nut'
    path.write_text(source, encoding='utf-8')
    result = subprocess.run([str(sq), str(path)], capture_output=True, timeout=15)
    assert result.returncode == 0 and not result.stderr and b'LOOT_ONLY_LOOP_PASS' in result.stdout, (result.stdout + result.stderr).decode(errors='replace')
