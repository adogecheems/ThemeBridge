# SPDX-License-Identifier: GPL-3.0-or-later
"""接管判定只使用给定证据，不启动应用或读取桌面设置。"""
from dataclasses import asdict, replace
from datetime import datetime
import json
import unittest

from themebridge.diagnostics import TakeoverTarget, assess_takeover
from themebridge.engines import REGISTRY


RESOURCES = {
    "gtk3": ("gtk3-css", "gtk3-module"),
    "gtk4": ("gtk4-css", "gtk4-module"),
    "libadwaita": ("libadwaita-profile", "gtk4-module"),
    "qt5": ("qt5",),
    "qt6": ("qt6",),
    "quick": ("quick",),
    "kirigami": ("quick", "kirigami"),
}


def complete(target):
    check = target.evidence
    return [
        check("config", "match", "受管配置归属与部署记录一致"),
        check("entry", "match", "日常入口继承本次设置"),
        check("instance", "new", "新启动的目标实例"),
        *(check(key, "match", "目标资源来源一致") for key in RESOURCES[target.framework]),
        check("window", "observed", "实窗采用目标主题", observed=(target.theme, target.variant)),
        check("control", "match", "同一页面的控件表现与切换前后对照一致"),
    ]


class TakeoverTests(unittest.TestCase):
    def setUp(self):
        self.target = TakeoverTarget("kirigami", "menu", "adwaita", "enhanced",
                                     "/test/bundle", "session1", (45, 100))

    def test_seven_frameworks_and_four_normal_entries_need_all_evidence(self):
        self.assertEqual(RESOURCES.keys(), REGISTRY.keys())
        for key in RESOURCES:
            for entry in ("menu", "terminal", "file", "dbus"):
                target = replace(self.target, framework=key, entry=entry)
                evidence = complete(target)
                with self.subTest(key=key, entry=entry):
                    self.assertEqual(assess_takeover(target, evidence).status, "effective")
                    for item in evidence:
                        partial = [part for part in evidence if part != item]
                        self.assertNotEqual(assess_takeover(target, partial).status, "effective", item.stage)

    def test_configuration_and_resource_loading_do_not_prove_display(self):
        target = self.target
        evidence = complete(target)
        self.assertEqual(assess_takeover(target, []).status, "unknown")
        self.assertEqual(assess_takeover(target, evidence[:1]).status, "configured")
        self.assertEqual(assess_takeover(target, evidence[:2]).status, "configured")
        self.assertEqual(assess_takeover(target, evidence[:3]).status, "unknown")
        self.assertEqual(assess_takeover(target, evidence[3:5]).status, "loaded")
        self.assertEqual(assess_takeover(target, evidence[:-1]).status, "loaded")

    def test_menu_fallback_despite_probe_success_and_working_terminal(self):
        menu = self.target
        terminal = replace(menu, entry="terminal", instance=(42, 222))
        checks = [
            menu.evidence("config", "match", "Qt 登录文件正确"),
            menu.evidence("entry", "conflict", "菜单继承了 QtAdwaita"),
            menu.evidence("quick", "conflict", "仅加载旧样式"),
            menu.evidence("probe", "match", "独立探针正常"),
            menu.evidence("run", "match", "专用启动正常"),
        ]
        mixed = checks + complete(terminal)
        result = assess_takeover(menu, mixed)
        self.assertEqual(result.status, "conflict")
        self.assertIn("QtAdwaita", result.reason)
        self.assertEqual(result.evidence, tuple(checks))
        self.assertEqual(assess_takeover(terminal, mixed).status, "effective")

    def test_terminal_after_verified_deployment_differs_from_config_conflict(self):
        target = replace(self.target, entry="terminal")
        config = target.evidence("config", "match", "已核实")
        conflict = target.evidence("entry", "conflict", "终端启动时样式被覆盖")
        for checks in ([config, conflict], [conflict, config], [conflict, *complete(target)]):
            result = assess_takeover(target, checks)
            self.assertEqual((result.status, result.reason), ("conflict", conflict.detail))
            self.assertIn("受管配置已核对", result.next_step)
            self.assertIn("新终端", result.next_step)
            self.assertIn("恢复并移除桌面集成", result.next_step)
            self.assertNotIn("应用主题时", result.next_step)
        broken = target.evidence("config", "conflict", "登录文件已改动")
        for checks in ([broken, conflict], [conflict, config, broken]):
            result = assess_takeover(target, checks)
            self.assertEqual(result.reason, broken.detail)
            self.assertNotIn("新终端", result.next_step)
        unknown = target.evidence("config", "unknown", "未读取")
        other = self.target.evidence("config", "match", "其他入口已核实")
        for checks in ([conflict], [config, unknown, conflict], [other, conflict]):
            self.assertNotIn("受管配置已核对", assess_takeover(target, checks).next_step)
        for entry in ("menu", "file", "dbus"):
            other = replace(target, entry=entry)
            checks = [other.evidence("config", "match", "已核实"), other.evidence("entry", "conflict", "冲突")]
            self.assertNotIn("新终端", assess_takeover(other, checks).next_step)

    def test_special_launch_never_promotes_normal_entry(self):
        for source in ("probe", "preview", "run"):
            with self.subTest(source=source):
                target = replace(self.target, entry=source)
                self.assertEqual(assess_takeover(target, complete(target)).status, "unknown")
                diagnostic = self.target.evidence(source, "match", "定向加载成功")
                self.assertEqual(assess_takeover(self.target, [diagnostic]).status, "unknown")
                failed = self.target.evidence(source, "conflict", "独立检查失败")
                report = assess_takeover(self.target, [failed, *complete(self.target)])
                self.assertEqual(report.status, "effective")
                self.assertIn(failed, report.evidence)

    def test_fallback_after_mapping_and_partial_takeover(self):
        for stage in ("config", "entry", "quick", "kirigami", "window", "control"):
            with self.subTest(stage=stage):
                failed = self.target.evidence(stage, "conflict", "检测到回退")
                for checks in ([failed, *complete(self.target)], [*complete(self.target), failed]):
                    result = assess_takeover(self.target, checks)
                    self.assertEqual(result.status, "conflict")
                    self.assertIn("回退", result.reason)

    def test_same_variant_in_another_theme_and_old_variant_both_fail(self):
        target = replace(self.target, theme="my-theme", variant="my-variant")
        for pair in (("my", "theme-my-variant"), ("my-theme", "soft")):
            with self.subTest(pair=pair):
                observed = target.evidence("window", "observed", "独立对照窗口", observed=pair)
                self.assertEqual(assess_takeover(target, [*complete(target), observed]).status, "conflict")

    def test_old_evidence_never_reused_even_after_switching_back(self):
        target = self.target
        old = complete(target)
        for change in (dict(framework="qt6"), dict(entry="terminal"), dict(theme="harbor"),
                       dict(variant="soft"), dict(bundle="/opt/upgrade"), dict(session="session2"),
                       dict(instance=(45, 101)), dict(instance=(46, 100)), {}):
            with self.subTest(change=change):
                new = replace(target, **change)
                self.assertNotEqual(target.request, new.request)
                report = assess_takeover(new, old)
                self.assertEqual(report.status, "unknown")
                self.assertFalse(report.evidence)
                self.assertEqual(assess_takeover(new, old + complete(new)[:1]).status, "configured")

    def test_quick_and_kirigami_are_independent(self):
        target = self.target
        quick = replace(target, framework="quick")
        checks = [item for item in complete(target) if item.stage != "kirigami"] + complete(quick)
        self.assertEqual(assess_takeover(target, checks).status, "unknown")
        checks.append(target.evidence("kirigami", "conflict", "平台尺寸回退"))
        self.assertEqual(assess_takeover(target, checks).status, "conflict")
        self.assertEqual(assess_takeover(quick, checks).status, "effective")

    def test_standard_libadwaita_has_a_marker_without_visual_overrides(self):
        target = replace(self.target, framework="libadwaita", variant="standard")
        checks = [item for item in complete(target) if item.stage != "libadwaita-profile"]
        self.assertEqual(assess_takeover(target, checks).status, "unknown")
        marker = target.evidence("libadwaita-profile", "match", "已核实标准入口标记，保留官方原生绘制")
        self.assertEqual(assess_takeover(target, checks + [marker]).status, "effective")
        missing = target.evidence("libadwaita-profile", "conflict", "确认标准入口未加载")
        self.assertEqual(assess_takeover(target, checks + [missing]).status, "conflict")

    def test_gtk3_module_and_stylesheet_required_separately(self):
        target = replace(self.target, framework="gtk3")
        checks = [item for item in complete(target) if item.stage != "gtk3-module"]
        checks.append(target.evidence("gtk3-module", "conflict", "缺少 GTK 3 事件模块"))
        self.assertEqual(assess_takeover(target, checks).status, "conflict")
        checks = [item for item in complete(target) if item.stage != "gtk3-css"]
        checks.append(target.evidence("gtk3-css", "unknown", "样式表读取后可能已解除映射"))
        self.assertEqual(assess_takeover(target, checks).status, "unknown")

    def test_missing_context_or_failed_check_cannot_be_success(self):
        for change in (dict(session=None), dict(instance=None)):
            with self.subTest(change=change):
                target = replace(self.target, **change)
                self.assertEqual(assess_takeover(target, complete(target)).status, "unknown")
        unknown_entry = replace(self.target, entry="unknown")
        self.assertEqual(assess_takeover(unknown_entry, complete(unknown_entry)).status, "loaded")
        for stage, detail in (("instance", "实例已退出"), ("window", "没有目标窗口"),
                              ("kirigami", "读取受限"), ("entry", "无法核实入口")):
            with self.subTest(stage=stage):
                checks = [*complete(self.target), self.target.evidence(stage, "unknown", detail)]
                report = assess_takeover(self.target, checks)
                self.assertEqual(report.status, "unknown")
                self.assertEqual(report.reason, detail)

    def test_pending_requires_matching_configuration_and_a_specific_action(self):
        target = self.target
        for stage, outcome, step in (("entry", "relogin", "重新登录"), ("instance", "restart", "完全退出")):
            with self.subTest(stage=stage):
                check = target.evidence(stage, outcome, "旧设置仍在使用")
                self.assertEqual(assess_takeover(target, [check]).status, "unknown")
                report = assess_takeover(target, [complete(target)[0], check])
                self.assertEqual(report.status, "pending")
                self.assertIn("保存工作", report.next_step)
                self.assertIn(step, report.next_step)
                conflict = target.evidence("entry", "conflict", "入口被覆盖")
                self.assertEqual(assess_takeover(target, [*report.evidence, conflict]).status, "conflict")

    def test_old_window_needs_restart_but_reopening_with_old_style_is_a_conflict(self):
        old = self.target
        new = replace(old, instance=(45, 102))
        for target, outcome, status in ((old, "restart", "pending"), (new, "new", "conflict")):
            checks = [
                target.evidence("config", "match", "受管配置正确"),
                target.evidence("instance", outcome, "已核实进程启动时间"),
                target.evidence("window", "observed", "仍在使用柔和", observed=("adwaita", "soft")),
            ]
            self.assertEqual(assess_takeover(target, checks).status, status)

    def test_new_instance_fallback_has_priority_over_pending_actions(self):
        target = self.target
        restart = target.evidence("instance", "restart", "提示重启")
        relogin = target.evidence("entry", "relogin", "提示重登")
        checks = complete(target)
        self.assertEqual(assess_takeover(target, [restart, *checks]).status, "unknown")
        for pending in (restart, relogin):
            for failed in (target.evidence("window", "conflict", "窗口回退"),
                           target.evidence("window", "observed", "窗口回退", observed=("adwaita", "soft")),
                           target.evidence("kirigami", "conflict", "插件回退")):
                with self.subTest(pending=pending.outcome, failed=failed.outcome):
                    result = assess_takeover(target, [pending, *checks, failed])
                    self.assertEqual(result.status, "conflict")
                    self.assertIn("回退", result.reason)

    def test_resident_alone_never_proves_restart_required_or_new_launch(self):
        target = self.target
        resident = target.evidence("instance", "resident", "窗口复用了旧进程")
        self.assertEqual(assess_takeover(target, [resident]).status, "unknown")
        self.assertEqual(assess_takeover(target, [*complete(target), resident]).status, "loaded")

    def test_limits_explain_what_to_do_without_claiming_success(self):
        for reason, step in (("external", "保留当前选择"), ("high-contrast", "高对比度"),
                             ("absent", "组件"), ("sandbox", "沙箱"), ("custom", "跟随桌面")):
            with self.subTest(reason=reason):
                limitation = self.target.evidence("limit", reason, "当前受限")
                report = assess_takeover(self.target, [*complete(self.target), limitation])
                self.assertEqual(report.status, "unknown")
                self.assertEqual(report.reason, limitation.detail)
                self.assertIn(step, report.next_step)

    def test_controls_need_matching_component_effect_and_live_window_on_all_backends(self):
        for backend in REGISTRY:
            target = replace(self.target, framework=backend)
            checks = [e for e in complete(target) if e.stage != "control"]
            key = ("保存", "button.hover")
            test = target.control(*key, "match", "悬停和移出均已实测")
            stale = replace(target, instance=(45, 99)).control(*key, "match", "上次检查")
            with self.subTest(backend=backend):
                self.assertEqual(assess_takeover(target, checks[:1]).component(*key)["status"], "configured")
                self.assertEqual(assess_takeover(target, checks + [stale]).component(*key)["status"], "loaded")
                generic = assess_takeover(target, complete(target))
                self.assertEqual(generic.component(*key)["status"], "loaded")
                report = assess_takeover(target, checks + [test])
                self.assertEqual(report.component(*key)["label"], "实际受控")
                self.assertEqual(report.component("重置", "button.hover")["status"], "loaded")
                self.assertEqual(report.component("保存", "button.pressed")["status"], "loaded")
                self.assertEqual(report.component("保存", "button.future")["status"], "unsupported")
                for issue, status in (("application", "application"), ("unknown", "unknown")):
                    other = target.control("预览", "button.hover", issue, "无法使用主题绘制")
                    partial = assess_takeover(target, checks + [test, other])
                    self.assertEqual(partial.status, "unknown")
                    self.assertEqual(partial.component("预览", "button.hover")["status"], status)
                    self.assertEqual(partial.component(*key)["status"], "effective")
                for excluded in ("instance", "window", RESOURCES[backend][0]):
                    limited = assess_takeover(target, [e for e in checks if e.stage != excluded] + [test])
                    self.assertNotEqual(limited.component(*key)["status"], "effective")

    def test_control_claims_cannot_override_missing_capability_or_stale_instance(self):
        target = self.target
        checks = complete(target)
        unsupported = target.control("选区", "future.gradient", "match", "观察到了相似的颜色")
        report = assess_takeover(target, checks + [unsupported])
        self.assertEqual(report.status, "unknown")
        self.assertEqual(report.component(*unsupported.component)["label"], "能力缺失")
        key = ("标题栏", "button.hover")
        observed = target.control(*key, "match", "实测悬停")
        for stage, outcome, status in (("entry", "conflict", "conflict"), ("instance", "restart", "pending"),
                                       ("entry", "unknown", "unknown")):
            changed = [item for item in checks if item.stage != stage]
            report = assess_takeover(target, changed + [target.evidence(stage, outcome, "需重验"), observed])
            self.assertEqual(report.component(*key)["status"], status)
        for label, effect in (("", "row.selected"), ("选区", None), ("控件", "包含\n换行")):
            with self.assertRaises(ValueError):
                target.control(label, effect, "match", "观察")
        with self.assertRaises(ValueError):
            replace(checks[0], component=key)

    def test_report_records_scope_time_and_recheck_instruction(self):
        record = asdict(assess_takeover(self.target, complete(self.target)))
        json.dumps(record)
        self.assertEqual(record["target"], asdict(self.target))
        self.assertTrue(record["reason"] and record["next_step"])
        for item in (record, *record["evidence"]):
            self.assertIsNotNone(datetime.fromisoformat(item["checked_at"]).utcoffset())

    def test_malformed_evidence_is_rejected(self):
        for change in (dict(framework="qt"), dict(entry="shell"), dict(theme=""), dict(variant="!"),
                       dict(session=[]), dict(variant=3), dict(theme={}), dict(framework=[]),
                       dict(bundle="relative"), dict(session=""), dict(instance=45),
                       dict(instance=(45, True)), dict(instance=(0, 1))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(self.target, **change)
        for stage, outcome, detail, observed in (
                ("unknown", "match", "未知字段", None), ("config", True, "非约定结果", None),
                ("gtk3-css", "match", "错误框架", None), ("config", "match", " ", None),
                ("control", "match", "注入换行\n", None), ("entry", "match", "控制符\x1b", None),
                ("window", "observed", "缺失标识", None), ("window", "observed", "错误标识", ("", 42)),
                ("probe", "match", "冒充实窗", ("adwaita", "enhanced"))):
            with self.subTest(stage=stage, detail=detail), self.assertRaises(ValueError):
                self.target.evidence(stage, outcome, detail, observed=observed)
