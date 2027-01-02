# SPDX-License-Identifier: GPL-3.0-or-later
"""同一提交和构建下的主题接管联合验收计划。"""
from ..applications import APPS, ENTRIES, compatible, matrix
from ..contract import PERSONAL, PROFILES, personal_plan
from ..faults import CASES, MANUAL

FRAMEWORKS = ("gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick", "kirigami")
MODES = ("full", "rapid", "apps")
PHASES = {"before": (None, "baseline"), "soft": ("soft", "effective"),
          "enhanced": ("enhanced", "effective"), "restored": (None, "restored")}
APP_PHASES = {"before": PHASES["before"], "soft": PHASES["soft"], "enhanced": PHASES["enhanced"],
              "standard": ("standard", "effective"), PERSONAL: (PERSONAL, "effective"),
              "restored": PHASES["restored"]}
ADDITIONAL = {"additional-clean": "clean", "additional-existing": "existing"}
MEDIAWRITER = {"mediawriter-clean": "clean", "mediawriter-existing": "existing"}
MEDIA_APPS = {"mediawriter": ("quick", ["menu", "terminal"])}
EXTRA_APPS = {
    "xournalpp": ("gtk3", ["menu", "terminal", "file"]),
    "rygel-preferences": ("gtk4", ["terminal"]),
    "vlc": ("qt6", ["menu", "terminal", "file"]),
    "qmleasing-qt5": ("qt5", ["terminal"]),
    "checklist": ("quick", ["terminal"]),
}
PENDING_ROUTES = {
    "quick": dict(app=None, reason="尚缺第三方普通 Qt Quick Controls 应用，独立清单只作为项目样例"),
}
NEGATIVE = ("override", "combined")
GROUPS = ("checks", *PROFILES, "faults", *ADDITIONAL, *MODES)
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


def additional_plan(profile, apps=EXTRA_APPS):
    return [dict(application=app, framework=framework, entry=entry, phase=phase, style=style,
                 account="fresh" if profile == "clean" else "existing")
            for phase, (style, _) in PHASES.items()
            for app, (framework, routes) in apps.items() for entry in routes]


def application_plan(profile):
    """先测可辨认的两变体及复用。旧 QtAdwaita 可能与标准同色。"""
    if profile in NEGATIVE:
        styles = ["soft", "enhanced"]
        apps = ["kdeconnect-app", "qbittorrent"]
        entries = ["menu", "terminal"]
    else:
        styles = ["soft", "enhanced", "standard", PERSONAL]
        apps = list(APPS)
        entries = list(ENTRIES)
    return dict(version=2, profile=profile, styles=styles, apps=apps, entries=entries, **personal_plan(styles),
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


def plan(*, mediawriter=False):
    profiles = {}
    for profile in PROFILES:
        request = application_plan(profile)
        profiles[profile] = [
            dict(phase=phase, app=app, entry=entry, mode=mode,
                 expected=expected_status(phase, entry, mode, profile))
            for phase, app, entry, mode in request["plan"]]
    groups = [*GROUPS, *MEDIAWRITER] if mediawriter else list(GROUPS)
    extra = ADDITIONAL | MEDIAWRITER if mediawriter else ADDITIONAL
    return dict(version=2, installation="七框架完整构建，缺件仅在临时副本中注入",
                frameworks=list(FRAMEWORKS), groups=groups, checks=list(TESTS), x11=profiles,
                additional={key: [row | dict(expected=PHASES[row["phase"]][1])
                                  for row in additional_plan(profile, MEDIA_APPS if key in MEDIAWRITER else EXTRA_APPS)]
                            for key, profile in extra.items()},
                faults={case: "测试台还原后重试" if case in MANUAL else "产品重试修复" for case in CASES},
                gnome=dict(full="新用户和已有第三方设置分别应用、重登、切换、恢复、重登",
                           rapid="已有设置，应用和恢复后各快速重登再完整重登",
                           apps=dict(accounts=["fresh", "existing"],
                                     phases={k: list(v) for k, v in APP_PHASES.items()},
                                     **personal_plan([PERSONAL])),
                           routes={app: [e for e in ENTRIES if compatible(app, e)] for app in APPS}),
                pendingRoutes={} if mediawriter else PENDING_ROUTES,
                limits=["沙箱限制和应用自定样式仅有判定测试，真实应用另验",
                        "系统高对比度和组件增减的配置测试不代替实窗",
                        "个人主题实窗只覆盖海港清晨，连续操作与其他个人主题另验"])
