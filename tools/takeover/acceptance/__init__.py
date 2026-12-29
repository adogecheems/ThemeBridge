# SPDX-License-Identifier: GPL-3.0-or-later
"""同一提交和构建下的主题接管联合验收计划。"""
from ..applications import APPS, ENTRIES, compatible, matrix
from ..contract import PROFILES
from ..faults import CASES, MANUAL

FRAMEWORKS = ("gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick", "kirigami")
MODES = ("full", "rapid", "apps")
PHASES = {"before": (None, "baseline"), "soft": ("soft", "effective"),
          "enhanced": ("enhanced", "effective"), "restored": (None, "restored")}
PENDING_ROUTES = {
    "gtk3": dict(app="xournalpp", entries=["menu", "terminal", "file"], sample=".xopp"),
    "gtk4": dict(app="rygel-preferences", entries=["terminal"], reason="桌面文件排除 GNOME 菜单"),
    "qt5": dict(app="vlc", entries=["menu", "terminal", "file"], sample="静音 .wav"),
    "quick": dict(app=None, reason="需独立 Qt Quick Controls 真实窗口，不能用 QQuickView 或 Kirigami 代替"),
}
NEGATIVE = ("override", "combined")
GROUPS = ("checks", *PROFILES, "faults", *MODES)
TESTS = (
    "test_integration.IntegrationTests.test_takeover_cancel_confirm_reapply_and_restore_current_user_settings",
    "test_integration.IntegrationTests.test_takeover_external_selection_while_writing_is_not_overridden",
    "test_integration.IntegrationTests.test_local_changes_prevent_overwrite_and_restore",
    "test_integration.IntegrationTests.test_high_contrast_suspends_changes",
    "test_integration.IntegrationTests.test_interrupt_after_each_file_write_rolls_back",
    "test_integration.IntegrationTests.test_takeover_login_replacement_failure_and_restore_retry",
    "test_split_package.SplitPackageTests.test_adapter_changes_keep_external_preferences_and_personal_theme",
    "test_split_package.SplitPackageTests.test_optional_kirigami_does_not_gate_qt",
    "test_takeover_diagnostics.TakeoverTests.test_limits_explain_what_to_do_without_claiming_success",
)


def application_plan(profile):
    """先测可辨认的两变体及复用。旧 QtAdwaita 可能与标准同色。"""
    if profile in NEGATIVE:
        styles = ["soft", "enhanced"]
        apps = ["kdeconnect-app", "qbittorrent"]
        entries = ["menu", "terminal"]
    else:
        styles = ["soft", "enhanced", "standard"]
        apps = list(APPS)
        entries = list(ENTRIES)
    return dict(version=2, profile=profile, styles=styles, apps=apps, entries=entries,
                plan=list(matrix(profile, styles, apps, entries)))


def expected_status(phase, entry, mode, profile):
    if phase in ("before", "after"):
        return ["baseline"]
    if entry == "run":
        return ["unknown"]
    if mode == "resident":
        return ["pending", "loaded"]
    if profile in NEGATIVE and entry == "terminal":
        return ["conflict"]
    return ["effective"]


def plan():
    profiles = {}
    for profile in PROFILES:
        request = application_plan(profile)
        profiles[profile] = [
            dict(phase=phase, app=app, entry=entry, mode=mode,
                 expected=expected_status(phase, entry, mode, profile))
            for phase, app, entry, mode in request["plan"]]
    return dict(version=1, installation="七框架完整构建，缺件仅在临时副本中注入",
                frameworks=list(FRAMEWORKS), groups=list(GROUPS), checks=list(TESTS), x11=profiles,
                faults={case: "测试台还原后重试" if case in MANUAL else "产品重试修复" for case in CASES},
                gnome=dict(full="新用户和已有第三方设置分别应用、重登、切换、恢复、重登",
                           rapid="已有设置，应用和恢复后各快速重登再完整重登",
                           apps=dict(accounts=["fresh", "existing"],
                                     phases={k: list(v) for k, v in PHASES.items()}),
                           routes={app: [e for e in ENTRIES if compatible(app, e)] for app in APPS}),
                pendingRoutes=PENDING_ROUTES,
                limits=["沙箱限制和应用自定样式仅有判定测试，真实应用另验",
                        "系统高对比度和组件增减的配置测试不代替实窗",
                        "迭代 12 还需个人主题和连续操作对照"])
