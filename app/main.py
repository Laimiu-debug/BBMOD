"""BBMOD 管理器入口。--selftest：无界面自检（打包后验证用）。"""
from __future__ import annotations

import os
import sys
import traceback


def selftest() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from core.l10n_compat import hooks_assets
    from core.seedgen.traits import traits
    from core.seedgen.weapons import NAMED_WEAPONS, WEAPON_CHOICES
    from core.seedgen.mod_origins import AFEI_ORIGIN
    from core.paths import resource_path
    from core.version import VERSION
    from core.site_config import SITE_ORIGIN
    from core.localization_profiles import CURRENT, NONE
    from ui.main_window import MainWindow, apply_dark_palette

    app = QApplication([])
    app.setApplicationVersion(VERSION)
    apply_dark_palette(app)
    w = MainWindow(auto_updates=False)
    w.show()
    QTimer.singleShot(6000, app.quit)
    app.exec()
    offline_controls_ready = (w.seedgen.engine_combo.findData('offline') >= 0)
    errors = w.dashboard.report.error_count if w.dashboard.report else -1
    manager_ready = (w.l10n.sections.count() == 2
                     and all(w.l10n.management.choice.findData(key) >= 0 for key in (CURRENT, NONE)))
    cleanup_ready = (hasattr(w.l10n.management, 'delete_btn')
                     and callable(getattr(w.l10n.management, 'delete_profile', None)))
    guidance_ready = (bool(w.l10n.management.current_name.text())
                      and w.l10n.management.advanced_panel.isHidden())
    hooks_ready = len(hooks_assets()) == 4
    trait_count = len(traits())
    weapon_count = len(NAMED_WEAPONS)
    from ui.seed_weapon_filter import WeaponRequirementDialog
    weapon_filter = w.seedgen.weapon_filter
    editor = WeaponRequirementDialog(weapon_filter.rows[0], 0, False, weapon_filter)
    weapons_ready = (editor.weapon.count() == len(WEAPON_CHOICES)
                     and all(row.weapon in WEAPON_CHOICES for row in weapon_filter.rows))
    editor.deleteLater()
    ports_ready = all(getattr(w.seedgen, name, None) is not None
                      and getattr(w.seedgen, name).objectName() == name
                      for name in ('north_south_ports', 'arena_port'))
    w.seedgen.origin_combo.setCurrentIndex(w.seedgen.origin_combo.findData(AFEI_ORIGIN))
    mod_origin_ready = (w.seedgen.origin_combo.currentData() == AFEI_ORIGIN
                        and w.seedgen.mode_combo.currentText() == '地图 + 红装'
                        and not w.seedgen.filter_tabs.isTabEnabled(0)
                        and all(w.seedgen.filter_tabs.isTabEnabled(i) for i in (1, 2))
                        and resource_path('seedgen/payload/seed_generator/function_mod_origin.nut').is_file())
    updater_ready = hasattr(w, 'updates') and w.updates.reply is None and not w.updates.timer.isActive()
    update_notice_ready = hasattr(w, 'update_notice') and w.update_notice.action.text() in {'查看更新', '重启并更新'}
    crash_reports_ready = (hasattr(w, 'crash_reports') and w.crash_reports.reply is None
                           and not w.crash_reports.timer.isActive()
                           and w.settings_page.auto_crash_upload.objectName() == 'autoCrashUpload')
    settings_ready = w.tabs.count() == 9 and w.settings_page.family.count() > 0
    equipment_ready = (w.inspector.sections.count() == 2 and w.inspector.sections.currentIndex() == 0
                       and w.inspector.catalog_page.table.rowCount() > 94)
    launch_ready = (w.l10n.management.session is w.ctx.game_session
                    and w.ctx.game_session.state in {'idle', 'running'})
    sharing_ready = (hasattr(w.seedgen, 'publish_all_btn') and hasattr(w.seedgen, 'share_progress')
                     and not w.seedgen._share_active and not w.seedgen.cancel_share_btn.isEnabled())
    seed_copy_ready = w.seedgen.copy_codes_btn.objectName() == 'copySeedCodes'
    from core.web_links import parse_link
    profile_sharing_ready = (hasattr(w.mods, 'sharing') and hasattr(w.mods, 'share_profile_btn')
        and hasattr(w.mods, 'import_profile_btn') and w.profiles.sections.count() == 2
        and w.nav_buttons[7].text() == '方案管理' and parse_link(
            'bbmod://profiles/00000000-0000-0000-0000-000000000001')[0] == 'profiles')
    save_sharing_ready = (hasattr(w, 'saves') and w.saves.sections.count() == 2
        and w.nav_buttons[8].text() == '存档分享' and parse_link(
            'bbmod://saves/00000000-0000-0000-0000-000000000001')[0] == 'saves')
    from core.worldmap.engine import MapSolver
    from core.worldmap.atlas import atlas_data
    from core.worldmap.routes import RoutePlanner
    from core.worldmap.loot import item_rating
    world = MapSolver().solve('46U2HMOORH', include_camps=True, use_cache=False).world
    atlas = atlas_data(world)
    offline_ready = (w.seedgen.sections.count() == 3 and w.seedgen.map_preview.canvas.label_size >= 18
        and len(world.settlements) == 19 and len(world.campaign.camps) == 102
        and len(atlas['loot']) == 10 and all(t['name'] != '未收录地名' for t in atlas['towns'])
        and RoutePlanner(world).plan([0, 1]).hours > 0
        and all(item_rating(item) for camp in world.campaign.camps for item in camp.items if item.kind == 'weapon'))
    print(f"offline_atlas: {'ready' if offline_ready else 'missing'} towns={len(world.settlements)} camps={len(world.campaign.camps)} loot={len(atlas['loot'])}")
    from core.seedgen.offline import OfflineSeedSearch, ORIGINS
    from core.seedgen.config_emitter import BroCondition, CampaignConfig, CommonConfig, OriginConfig, SeedGenConfig
    import time
    character_config = SeedGenConfig(common=CommonConfig.preset('bro_only'),
        campaign=CampaignConfig(origin='scenario.militia'),
        origins={'scenario.militia': OriginConfig(conditions=[BroCondition('TeamScore', [-100])])})
    search = OfflineSeedSearch(seeds=['46U2HMOORH'], return_all=True)
    search.prepare(character_config)
    began = time.monotonic()
    try:
        search.launch()
        while not search.stop_reason and time.monotonic()-began < 15:
            search.poll()
            time.sleep(.005)
    finally:
        search.stop_and_restore()
    brother_count = len(search.results[0].brothers) if search.results else 0
    characters_ready = (offline_controls_ready and not search.script_error and brother_count == 12
        and search.results[0].done and search.results[0].dlc_mask == 342
        and search.records[0]['raw'][0]['Attr'] == [64, 35, 105, 55, 42, 1, 0, 104])
    print(f"offline_brothers: {'ready' if characters_ready else 'missing'} origins={len(ORIGINS)} members={brother_count}")
    campaign_config = SeedGenConfig(common=CommonConfig.preset('all'),
        campaign=CampaignConfig('scenario.deserters', 0, 1, 2),
        origins={'scenario.deserters': OriginConfig(conditions=[BroCondition('TeamScore', [-100])])},
        map_conditions=[['SettlementNum', 1]], lair_conditions=[['NamedNumber', 0]])
    campaign_search = OfflineSeedSearch(seeds=['46U2HMOORH'])
    campaign_search.prepare(campaign_config)
    began = time.monotonic()
    try:
        campaign_search.launch()
        while not campaign_search.stop_reason and time.monotonic()-began < 20:
            campaign_search.poll(); time.sleep(.005)
    finally:
        campaign_search.stop_and_restore()
    campaigns_ready = (not campaign_search.script_error and len(campaign_search.results) == 1
        and campaign_search.results[0].done and len(campaign_search.results[0].brothers) == 3
        and campaign_search.results[0].named_items and campaign_search.results[0].map_output_type >= 0
        and campaign_search.results[0].lair_output_type >= 0
        and campaign_search.results[0].combat_difficulty == 0
        and campaign_search.results[0].economic_difficulty == 1
        and campaign_search.results[0].budget_difficulty == 2)
    print(f"offline_campaigns: {'ready' if campaigns_ready else 'missing'} origin=scenario.deserters combat=0 economic=1 budget=2")
    prefilter_config = SeedGenConfig(common=CommonConfig.preset('all'),
        campaign=CampaignConfig(origin='scenario.militia'),
        origins={'scenario.militia': OriginConfig(conditions=[BroCondition('TeamScore', [100])])})
    prefilter_search = OfflineSeedSearch(seeds=['46U2HMOORH', 'ABCDEFGHIJ'])
    prefilter_search.prepare(prefilter_config)
    began = time.monotonic()
    try:
        prefilter_search.launch()
        while not prefilter_search.stop_reason and time.monotonic()-began < 15:
            prefilter_search.poll(); time.sleep(.005)
    finally:
        prefilter_search.stop_and_restore()
    prefilter_ready = (not prefilter_search.script_error and not prefilter_search.results
        and prefilter_search.progress.loop_idx == 2 and prefilter_search.prefilter_rejected == 2
        and prefilter_search.campaign_candidates == 0)
    print(f"offline_prefilter: {'ready' if prefilter_ready else 'missing'} tested={prefilter_search.progress.loop_idx} rejected={prefilter_search.prefilter_rejected} campaigns={prefilter_search.campaign_candidates}")
    print(f"equipment_catalog: {'ready' if equipment_ready else 'missing'} entries={w.inspector.catalog_page.table.rowCount()}")
    print(f"game_launch_feedback: {'ready' if launch_ready else 'missing'} state={w.ctx.game_session.state}")
    print(f"localization_guidance: {'ready' if guidance_ready else 'missing'}")
    print(f"localization_cleanup: {'ready' if cleanup_ready else 'missing'}")
    print(f"seed_share_queue: {'ready' if sharing_ready else 'missing'}")
    print(f"seed_code_copy: {'ready' if seed_copy_ready else 'missing'}")
    print(f"seed_mod_origin: {'ready' if mod_origin_ready else 'missing'}")
    print(f"profile_sharing: {'ready' if profile_sharing_ready else 'missing'}")
    print(f"save_sharing: {'ready' if save_sharing_ready else 'missing'}")
    print(f"update_notice: {'ready' if update_notice_ready else 'missing'}")
    print(f"crash_reports: {'ready' if crash_reports_ready else 'missing'}")
    print(f"official_site: {SITE_ORIGIN}")
    print(f"selftest: installed={w.mods.table.rowCount()} l10n_entries={len(w.l10n.entries)} diag_errors={errors} l10n_manager={'ready' if manager_ready else 'missing'} legacy_hooks={'ready' if hooks_ready else 'missing'} seed_traits={trait_count} seed_weapons={weapon_count if weapons_ready else 0} seed_ports={'ready' if ports_ready else 'missing'} version={VERSION} updater={'ready' if updater_ready else 'missing'} font_settings={'ready' if settings_ready else 'missing'}")
    ok = settings_ready and len(w.l10n.entries) > 0 and not w.windowIcon().isNull() and manager_ready and cleanup_ready and guidance_ready and hooks_ready and trait_count == 58
    if w.ctx.game:
        ok = ok and errors >= 0
    return 0 if ok and updater_ready and update_notice_ready and crash_reports_ready and weapons_ready and weapon_count == 50 and ports_ready and mod_origin_ready and equipment_ready and launch_ready and sharing_ready and seed_copy_ready and profile_sharing_ready and save_sharing_ready and offline_ready and characters_ready and campaigns_ready and prefilter_ready else 1


def main() -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import QTimer
    from core.settings import Settings
    from core.web_links import parse_link
    from ui.single_instance import SingleInstance
    from ui.main_window import MainWindow, apply_dark_palette
    from core.version import VERSION

    app = QApplication([sys.argv[0]])
    link = ''
    if '--open-url' in sys.argv:
        try:
            if len(sys.argv) != 3 or sys.argv[1] != '--open-url':
                raise ValueError('网页链接参数无效')
            link = sys.argv[sys.argv.index('--open-url') + 1]
            parse_link(link)
        except (ValueError, IndexError):
            QMessageBox.warning(None, '链接无效', '无法打开此 BBMOD 网页链接。')
            return 1
    instance = SingleInstance(Settings().path.parent)
    try:
        if not instance.start(link):
            return 0
    except OSError as exc:
        QMessageBox.warning(None, 'BBMOD', str(exc))
        return 1
    app.setApplicationVersion(VERSION)
    apply_dark_palette(app)
    window = MainWindow()
    instance.received.connect(window.open_web_link)
    window.show()
    if link:
        QTimer.singleShot(0, lambda: window.open_web_link(link))
    return app.exec()


def check_updates_selftest() -> int:
    """Verify frozen Qt networking without a window, game access or user settings."""
    import json
    import tempfile
    from PySide6.QtCore import QCoreApplication, QTimer
    from PySide6.QtNetwork import QSslSocket
    from core.settings import Settings
    from ui.update_service import UpdateService
    with tempfile.TemporaryDirectory(prefix='bbmod-frozen-update-') as temporary:
        os.environ['APPDATA'] = temporary
        app = QCoreApplication([])
        service = UpdateService(Settings(), automatic=False)
        result = {'success': False, 'game_started': False}
        def finished():
            if not service.busy:
                result.update(success=bool(service.preferences.get('last_check')),
                              releases=len(service.releases), status=service.status,
                              source=service._source, attempts_errors=service._check_errors,
                              tls_backend=QSslSocket.activeBackend())
                app.quit()
        service.changed.connect(finished)
        QTimer.singleShot(65000, app.quit)
        QTimer.singleShot(0, service.check)
        app.exec()
        service.changed.disconnect(finished)
        service.shutdown()
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result['success'] else 1


if __name__ == "__main__":
    sys.excepthook = lambda t, v, tb: traceback.print_exception(t, v, tb)
    if '--open-url' in sys.argv:
        raise SystemExit(main())
    if '--apply-update' in sys.argv:
        from pathlib import Path
        from core.app_updates import install_request
        result = install_request(Path(sys.argv[sys.argv.index('--apply-update') + 1]), verify_mode='--verify-update' in sys.argv)
        raise SystemExit(0 if result['status'] == 'installed' else 1)
    if '--check-updates-selftest' in sys.argv:
        raise SystemExit(check_updates_selftest())
    if "--selftest" in sys.argv:
        try:
            code = selftest()
        except Exception:
            traceback.print_exc()
            code = 1
        raise SystemExit(code)
    raise SystemExit(main())
