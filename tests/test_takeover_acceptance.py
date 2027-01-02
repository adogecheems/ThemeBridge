# SPDX-License-Identifier: GPL-3.0-or-later
"""联合验收的离线正反例。无需构建、宿主用户设置、显示或 KVM。"""
from copy import deepcopy
import errno
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.takeover.acceptance import (ADDITIONAL, EXTRA_APPS, FRAMEWORKS, GROUPS, MEDIAWRITER, MEDIA_APPS,
                                      APP_PHASES, PHASES, TESTS,
                                      additional_plan, application_plan, plan)
from tools.takeover.acceptance.login import check_entry, check_login, private_restore
from tools.takeover.acceptance.review import (activation_conflicts, additional, additional_rows,
                                              application_rows, applications,
                                              check_deployment, desktop, faults, gnome_apps, private_activation,
                                              rapid_terminal, session_archive, session_verify)
from tools.takeover.acceptance.run import BUNDLE, command, destination, environment, harness_path, records, run
from tools.takeover.acceptance.summary import audit, check_manifest
from tools.takeover.contract import write
from tools.takeover.faults import CASES


def signature():
    return dict(commit="a" * 40, build="b" * 64, bundle="c" * 64, harness="d" * 64,
                kernel="test", binaries={str(i): "e" * 64 for i in range(8)})


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.identity = signature()
        self.manifest = dict(signature=self.identity, plan=plan())
        write(self.root / "manifest.json", self.manifest)

    def attempt(self, group, number=1, code=0):
        folder = self.root / group / f"{number:04}"
        raw = folder / "raw"
        raw.mkdir(parents=True)
        stamp = dict(group=group, signature=self.identity)
        write(folder / "start.json", stamp)
        write(folder / "end.json", stamp | dict(code=code, records={}))
        return raw

    def seal(self, raw):
        path = raw.parent / "end.json"
        write(path, json.loads(path.read_text()) | dict(records=records(raw)))

    def test_replaced_records_after_capture_are_detected(self):
        raw = self.attempt("checks")
        write(raw / "checks.json", dict(count=len(TESTS), passed=list(TESTS)))
        self.seal(raw)
        (raw / "checks.json").write_text(json.dumps(dict(count=len(TESTS), passed=list(TESTS))))
        result = audit(self.root)["results"]["checks"]
        self.assertEqual(result["state"], "failed")
        self.assertIn("原始资料", result["reason"])

    def test_plan_fixes_applicable_entries_and_distinct_profiles(self):
        table = plan()
        self.assertEqual(table["gnome"]["routes"], {
            "kdeconnect-app": ["menu", "terminal"],
            "qbittorrent": ["menu", "terminal", "file"],
            "nautilus": ["menu", "terminal", "file", "dbus"]})
        self.assertEqual(set(table["pendingRoutes"]), {"quick"})
        for key, rows in table["x11"].items():
            negative = key in ("override", "combined")
            self.assertEqual(len(rows), 20 if negative else 55)
            self.assertEqual(sum(r["phase"] == "user-harbor-dawn" for r in rows), 0 if negative else 9)
            self.assertEqual(sum("conflict" in r["expected"] for r in rows), 4 if negative else 0)
            self.assertEqual(sum(r["entry"] == "run" for r in rows), 4 if negative else 0)
            self.assertEqual(sum(r["mode"] == "resident" for r in rows), 0 if negative else 1)
            self.assertTrue(all(r["expected"] == ["unknown"] for r in rows if r["entry"] == "run"))

    def test_scope_and_command_guards(self):
        for directory in (BUNDLE, BUNDLE / "logs", BUNDLE.parent, BUNDLE.parent.parent):
            with self.assertRaises(ValueError):
                destination(directory)
        for group in ("apps", "rapid", "full"):
            with self.assertRaises(ValueError):
                command(group, self.root, None, None)
        for group in ("clean", "existing"):
            argv = command(group, self.root, Path("other"), None)
            self.assertNotIn("--qtadwaita", argv)
            self.assertNotIn("run", argv)
        self.assertIn("--require-scope", command("faults", self.root, None, None))
        env = environment(self.root)
        self.assertEqual(env["GSETTINGS_BACKEND"], "memory")
        self.assertFalse({"DISPLAY", "WAYLAND_DISPLAY", "QT_STYLE_OVERRIDE", "GTK_THEME"}.intersection(env))

    def test_incomplete_or_changed_manifest(self):
        for change in (dict(commit=""), dict(build=None), dict(binaries={}), dict(bundle="x")):
            with self.assertRaises((TypeError, ValueError)):
                check_manifest(self.manifest | dict(signature=self.identity | change))
        with self.assertRaises(ValueError):
            check_manifest(self.manifest | dict(plan=plan() | dict(groups=[])))

    def test_run_declines_drift_and_keeps_interruption(self):
        with patch("tools.takeover.acceptance.run.signature", side_effect=[self.identity,
                   self.identity | dict(commit="f" * 40)]), patch("subprocess.run") as child:
            with self.assertRaisesRegex(ValueError, "变化"):
                run(self.root, ["checks"], None, None)
            child.assert_called_once()
        self.assertEqual(audit(self.root)["results"]["checks"]["state"], "failed")
        with patch("tools.takeover.acceptance.run.signature", return_value=self.identity | dict(build="f" * 64)):
            with self.assertRaisesRegex(ValueError, "变化"):
                run(self.root, ["clean"], None, None)

    def test_partial_results_or_skipped_tests_never_count_as_pass(self):
        self.assertEqual(audit(self.root)["incomplete"], list(GROUPS))
        first = self.attempt("checks")
        write(first / "checks.json", dict(count=len(TESTS), passed=list(TESTS)))
        self.seal(first)
        self.assertEqual(audit(self.root)["results"]["checks"]["state"], "verified")
        second = self.attempt("checks", 2)
        write(second / "checks.json", dict(count=len(TESTS), passed=list(TESTS[:-1])))
        self.seal(second)
        result = audit(self.root)
        self.assertEqual(result["results"]["checks"]["state"], "failed")
        self.assertEqual(result["results"]["checks"]["attempts"], ["0001", "0002"])
        self.assertEqual(result["missingFrameworkWindows"], list(FRAMEWORKS))
        self.assertEqual(result["product"], "待验证")
        self.assertTrue((first / "checks.json").is_file())

    def test_cross_revision_records_and_missing_start_rejected(self):
        raw = self.attempt("checks")
        write(raw / "checks.json", dict(count=len(TESTS), passed=list(TESTS)))
        self.seal(raw)
        end = raw.parent / "end.json"
        stamp = json.loads(end.read_text())
        for key in self.identity:
            with self.subTest(field=key):
                write(end, stamp | dict(signature=self.identity | {key: "other"}))
                self.assertEqual(audit(self.root)["results"]["checks"]["state"], "failed")
        write(end, stamp)
        (raw.parent / "start.json").unlink()
        self.assertEqual(audit(self.root)["results"]["checks"]["state"], "failed")

    def test_old_or_smaller_entry_plans_do_not_count(self):
        expected = application_plan("clean") | dict(build=self.identity["build"])
        for change in (dict(version=1), dict(apps=["nautilus"]), dict(plan=expected["plan"][:-1]),
                       dict(styles=["soft"]), dict(profile="existing"), dict(build=self.identity["bundle"])):
            write(self.root / "request.json", expected | change)
            with self.assertRaisesRegex(ValueError, "计划不同"):
                applications(self.root, "clean", self.identity)

    def test_old_fault_reports_are_rejected_even_with_matching_bundle(self):
        request = dict(version=1, build=self.identity["build"], cases=list(CASES), requireScope=True)
        for change in (dict(cases=["gtk3"]), dict(requireScope=False), dict(build="1"*64)):
            write(self.root / "request.json", request | change)
            with self.assertRaisesRegex(ValueError, "严格模式"):
                faults(self.root, self.identity)

    def test_probe_and_cli_have_distinct_evidence(self):
        probe = dict(loaded=True, styleId="soft", fallbackReason="", drawingFallbackReason="")
        log = self.root / "soft/probe.log"
        log.parent.mkdir()
        log.write_text("qml: ThemeBridge:" + json.dumps(probe))
        step = dict(style="soft", gtkTheme="ThemeBridge-soft-pink",
                    review=dict(issues=[], activation="unavailable", login_changed=False),
                    config=dict(gtk="'ThemeBridge-soft-pink'", files={"third": "old"}),
                    output=dict(configured_frameworks=list(FRAMEWORKS), issues=[], next_step="重新登录",
                                activation="unavailable"))
        check_deployment(self.root, step)
        for update in (dict(issues=["other"]), dict(configured_frameworks=list(FRAMEWORKS[:-1])),
                       dict(next_step=" ")):
            with self.assertRaises(ValueError):
                check_deployment(self.root, step | dict(output=step["output"] | update))
        for update in (dict(loaded=False), dict(styleId="enhanced"), dict(drawingFallbackReason="fallback")):
            log.write_text("qml: ThemeBridge:" + json.dumps(probe | update))
            with self.assertRaises(ValueError):
                check_deployment(self.root, step)

    def test_restore_requires_private_manager_warning(self):
        private_restore("已恢复桌面配置。请完整注销并重新登录。")
        for output in ("已恢复。请重新登录。", "已恢复。请完整注销。", "请完整注销并重新登录。", None):
            with self.subTest(output=output), self.assertRaisesRegex(ValueError, "完整注销"):
                private_restore(output)

    def test_login_matches_frozen_build_and_preserves_original_settings(self):
        prior = dict(QT_STYLE_OVERRIDE="Fusion", QT_QUICK_CONTROLS_STYLE="Basic",
                     QT_PLUGIN_PATH="/tmp/ThemeBridge/other tools:/tmp/ThemeBridge/plugins",
                     QML_IMPORT_PATH="/tmp/ThemeBridge/modules")
        original = "config/environment.d/80-existing.conf"
        before = dict(gtk="'Adwaita'", files={original: "a" * 64, "config/gtk-4.0/gtk.css": "b" * 64},
                      entries=[], generated=prior)
        bundle = "/frozen/build/bundle"
        generated = dict(QT_STYLE_OVERRIDE="ThemeBridgeQt", QT_QUICK_CONTROLS_STYLE="ThemeBridgeQt",
                         QML_IMPORT_PATH=f"{bundle}/qt/qml:" + prior["QML_IMPORT_PATH"],
                         QT_PLUGIN_PATH=f"{bundle}/qt/qt6:{bundle}/qt/qt5:" + prior["QT_PLUGIN_PATH"],
                         GTK3_MODULES=f"{bundle}/gtk3/libthemebridge-gtk3.so", QML2_IMPORT_PATH="",
                         GIO_EXTRA_MODULES=f"{bundle}/gtk4/modules")
        files = before["files"] | {"config/autostart/themebridge-sync.desktop": "c" * 64,
                                    "data/themebridge/.themebridge-integration.json": "d" * 64}
        report = dict(before=before, after=before, restore="已恢复。请完整注销并重新登录。",
                      steps=[dict(style="soft", config=dict(files=files, generated=generated))], entries=[])
        check_login(report, "existing", "/frozen")
        for profile, root in (("clean", "/frozen"), ("existing", "/stale")):
            with self.assertRaises(ValueError):
                check_login(report, profile, root)
        for part in (files, generated, prior):
            for name in list(part):
                with self.subTest(name=name):
                    old = part.pop(name)
                    with self.assertRaises(ValueError):
                        check_login(report, "existing", "/frozen")
                    part[name] = old
        files[original] = "e" * 64
        with self.assertRaises(ValueError):
            check_login(report, "existing", "/frozen")

    def test_private_bus_activation_cannot_impersonate_terminal(self):
        env = dict(QT_STYLE_OVERRIDE="Fusion")
        row = dict(phase="before", app="nautilus", entry="file", environment=env, serviceActivation=True,
                   plugins=dict(old=[]))
        for entry in ("menu", "dbus", "file"):
            check_entry(row | dict(entry=entry), "existing", env)
        check_entry(row | dict(entry="terminal", serviceActivation=False), "existing", env)
        for change in (dict(environment={}), dict(entry="terminal"), dict(serviceActivation=False),
                       dict(serviceActivation=None)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "实际环境|实际激活方式"):
                check_entry(row | change, "existing", env)

    def test_negative_terminal_requires_prior_plugin_after_restore(self):
        env = dict(QT_STYLE_OVERRIDE="QtAdwaita", QT_QUICK_CONTROLS_STYLE="QtAdwaita",
                   QT_PLUGIN_PATH="/tmp/QtAdwaita/qt6:/tmp/QtAdwaita/qt5", QML_IMPORT_PATH="/tmp/QtAdwaita/qml")
        row = dict(phase="after", app="qbittorrent", entry="terminal", environment=env,
                   plugins=dict(old=["libqtadwaita6.so"]))
        check_entry(row, "override", {})
        for change in (dict(environment={}), dict(entry="menu"), dict(plugins=dict(old=[]))):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "旧插件"):
                check_entry(row | change, "override", {})

    def test_resident_pending_needs_a_reason_and_action_for_the_original_entry(self):
        row = dict(app="nautilus", phase="enhanced", entry="dbus", mode="resident", instance=[2, 3],
                   requested="enhanced", observed="soft", status="pending", reason="仍在使用旧实例",
                   nextStep="请完全退出应用后从原入口重开")
        actual, = application_rows("clean", [row])
        self.assertEqual(actual["nextStep"], row["nextStep"])
        for change in (dict(reason=""), dict(nextStep="请关闭窗口"), dict(nextStep=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                application_rows("clean", [row | change])

    def test_legacy_override_is_product_failure_even_when_reproduced(self):
        terminal = dict(app="kdeconnect-app", entry="terminal", phase="soft", requested="soft",
                        mode="fresh", instance=[2, 3], observed=None, status="conflict",
                        reason="入口样式与部署不符", nextStep="处理冲突并从原入口复查")
        diagnostic = terminal | dict(entry="run", instance=[4, 5], observed="soft", status="unknown")
        rows = application_rows("combined", [terminal, diagnostic])
        self.assertEqual([row["role"] for row in rows], ["ordinary", "diagnostic"])
        self.attempt("combined")
        with patch("tools.takeover.acceptance.summary.review",
                   return_value=dict(rows=rows, conflicts=[rows[0]])):
            report = audit(self.root)
        self.assertEqual(report["results"]["combined"]["state"], "reproduced")
        self.assertEqual(report["product"], "未通过")
        self.assertEqual(report["effectiveRoutes"]["kirigami"], [])
        for row in (terminal, diagnostic, terminal | dict(mode="resident")):
            with self.assertRaises(ValueError):
                application_rows("combined", [row | dict(status="effective")])

    def test_foreign_harness_and_host_manager_cannot_satisfy_private_run(self):
        with self.assertRaisesRegex(ValueError, "其他工作树"):
            harness_path(self.root / "tools/desktop_session")
        plan = dict(activation="unavailable", login_changed=True)
        output = dict(activation="unavailable", next_step="请完整注销后重新登录")
        private_activation(plan, output)
        for update in (dict(activation="refresh"), dict(activation="unchanged"), dict(next_step="重新打开")):
            with self.assertRaises(ValueError):
                private_activation(plan, output | update)

    def test_immediate_manager_mismatch_survives_successful_full_login(self):
        active = dict(QT_STYLE_OVERRIDE="ThemeBridgeQt")
        restored = dict(QT_STYLE_OVERRIDE="Fusion")
        records = [dict(account="existing", phase="apply",
                        apply=dict(activation="refresh", review=dict(style="soft"), userManager=active)),
                   dict(account="existing", phase="active", userManager=active,
                        apply=dict(activation="unchanged", review=dict(style="enhanced"), userManager=active),
                        restore=dict(userManager=restored)),
                   dict(account="existing", phase="restored", userManager=restored)]
        self.assertFalse(activation_conflicts(records))
        for index, action, update in [(0, "apply", dict(activation="unavailable")),
                                      (0, "apply", dict(userManager=restored)),
                                      (1, "apply", dict(review=dict(style="soft"))), (1, "restore", dict(userManager=active))]:
            changed = deepcopy(records)
            changed[index][action].update(update)
            self.assertEqual(activation_conflicts(changed)[0]["source"], action + ".userManager")

    def test_full_and_rapid_are_not_interchangeable(self):
        write(self.root / "plan.json", self.identity | dict(mode="full", foreground=4))
        with self.assertRaisesRegex(ValueError, "桌面计划"):
            desktop(self.root, "rapid", self.identity)
        for key in ("commit", "bundle", "kernel", "harness"):
            with self.assertRaisesRegex(ValueError, "桌面计划"):
                desktop(self.root, "full", self.identity | {key: "wrong"})

    def test_v5_boot_and_plan_must_share_both_build_fingerprints(self):
        request = self.identity | dict(mode="full", foreground=5, activationReview=True)
        path = self.root / "plan.json"
        write(path, request | dict(build="e" * 64))
        with self.assertRaisesRegex(ValueError, "普通入口构建"):
            desktop(self.root, "full", self.identity)
        write(path, request)
        with patch("tools.takeover.acceptance.review.session_verify",
                   return_value=request | dict(activationReview=False)):
            with self.assertRaisesRegex(ValueError, "预检确认"):
                desktop(self.root, "full", self.identity)
        for key in ("build", "bundle", "harness"):
            with patch("tools.takeover.acceptance.review.session_verify", return_value=request | {key: "other"}):
                with self.assertRaisesRegex(ValueError, "串口"):
                    desktop(self.root, "full", self.identity)

    def test_probes_do_not_create_app_windows_and_failed_rapid_is_preserved(self):
        dest = self.attempt("rapid", code=1)
        write(dest / "plan.json", self.identity | dict(mode="rapid", foreground=4))
        self.seal(dest)
        checks = [dict(style=style, frameworks=dict.fromkeys(FRAMEWORKS)) for style in ("soft", "enhanced")]
        records = [dict(account="existing", phase="quick-apply", menu=dict(exe="kdeconnect-app", pid=2, ticks=3)),
                   dict(account="existing", phase="active", checks=checks)]
        result = dict(mode="rapid", commit=self.identity["commit"], status="failed", records=records,
                      conflicts=[dict(source="menu")], colors={"00-window.png": dict(verdict="conflict")})
        with patch("tools.takeover.acceptance.review.session_verify", return_value=result):
            report = audit(self.root)
        self.assertEqual(report["results"]["rapid"]["state"], "failed")
        self.assertEqual(len(report["results"]["rapid"]["probes"]), 2)
        self.assertEqual(report["missingFrameworkWindows"], list(FRAMEWORKS))
        self.assertEqual(report["product"], "未通过")

    def test_mediawriter_groups_are_opt_in_and_use_two_ordinary_entries(self):
        default, expanded = plan(), plan(mediawriter=True)
        self.assertEqual(expanded["groups"], [*default["groups"], *MEDIAWRITER])
        self.assertFalse(expanded["pendingRoutes"])
        self.assertIn("quick", default["pendingRoutes"])
        for key, profile in MEDIAWRITER.items():
            self.assertNotIn(key, default["additional"])
            rows = expanded["additional"][key]
            self.assertEqual(len(rows), 8)
            self.assertEqual([(r["phase"], r["entry"]) for r in rows],
                             [(phase, route) for phase in PHASES for route in ("menu", "terminal")])
            self.assertEqual({r["application"] for r in rows}, {"mediawriter"})
            with self.assertRaisesRegex(ValueError, "mediawriter-root"):
                run(self.root, [key], None, None)
            argv = command(key, self.root, None, None, self.root / "program")
            self.assertIn("--require-activation", argv)
            self.assertEqual(argv[argv.index("--profile") + 1], profile)
            self.assertEqual(argv[argv.index("--apps") + 1:argv.index("--output")],
                             ["mediawriter", "--entries", "menu", "terminal",
                              "--mediawriter-root", self.root / "program"])
        for key in ADDITIONAL:
            self.assertNotIn("--mediawriter-root", command(key, self.root, None, None, self.root / "program"))
            self.assertEqual(default["additional"][key], expanded["additional"][key])

    def test_mediawriter_signature_is_bound_without_recording_local_path(self):
        from tools.takeover.additional import plan as protocol
        from tools.takeover.acceptance.run import additional_signature
        source = self.root / "read-only"
        writer = dict(mediawriter="1" * 64)
        with patch.dict(protocol.ROUTES, mediawriter=["menu", "terminal"]), \
                patch.object(protocol, "sources", side_effect=[{"vlc": "a"*64}, writer]) as sources:
            extra = additional_signature(source)
        sources.assert_called_with(["mediawriter"], mediawriter_root=source)
        self.assertNotIn(str(source), json.dumps(extra))
        frozen = self.identity | dict(additional=extra)
        check_manifest(dict(signature=frozen, plan=plan(mediawriter=True)))
        with self.assertRaisesRegex(ValueError, "联合计划"):
            check_manifest(dict(signature=frozen, plan=plan()))
        for change in ({}, dict(mediawriter="bad")):
            with self.assertRaisesRegex(ValueError, "普通 Quick"):
                check_manifest(dict(signature=frozen | dict(additional=extra | dict(mediawriter=change)),
                                    plan=plan(mediawriter=True)))

    def test_quick_coverage_requires_both_accounts_and_excludes_checklist(self):
        self.identity.update(additional=dict(harness="a" * 64, sources=dict(vlc="b" * 64),
                                             mediawriter=dict(mediawriter="c" * 64)))
        write(self.root / "manifest.json", dict(plan=plan(mediawriter=True), signature=self.identity))
        self.assertIn("quick", audit(self.root)["pendingRoutes"])
        reports = {}
        for key, profile in MEDIAWRITER.items():
            self.attempt(key)
            rows = [row | dict(pid=n+1, ticks=n+2, image=f"image-{n}.png", manager=None,
                               verdict=PHASES[row["phase"]][1], observed=row["style"])
                    for n, row in enumerate(additional_plan(profile, MEDIA_APPS))]
            reports[key] = additional_rows(rows, profile, MEDIA_APPS)
            with patch("tools.takeover.acceptance.summary.review", side_effect=lambda f, k, s: reports[k]):
                result = audit(self.root)
            self.assertEqual(bool(result["pendingRoutes"]), key == "mediawriter-clean")
            self.assertFalse(result["exampleWindows"])
        self.assertEqual(result["effectiveRoutes"]["quick"],
                         [[group, "mediawriter", entry] for group in MEDIAWRITER for entry in ("menu", "terminal")])
        reports["mediawriter-existing"]["pending"] = [rows[0]]
        with patch("tools.takeover.acceptance.summary.review", side_effect=lambda f, k, s: reports[k]):
            failed = audit(self.root)
        self.assertIn("mediawriter-existing", failed["incomplete"])
        self.assertIn("quick", failed["pendingRoutes"])
        for change in (dict(application="checklist"), dict(framework="kirigami"), dict(entry="file")):
            with self.assertRaises(ValueError):
                additional_rows([rows[0] | change, *rows[1:]], "existing", MEDIA_APPS)

    def test_mediawriter_uses_frozen_sources_without_local_program_at_audit(self):
        from tools.desktop_session.host import HERE, tree_digest
        from tools.takeover.additional import FRAMEWORKS as frameworks, ROUTES, plan as protocol
        sources = {"mediawriter": "a" * 64}
        frozen = self.identity | dict(root="/frozen", harness=tree_digest(HERE),
                                      additional=dict(sources={"other": "b" * 64}, mediawriter=sources,
                                                      harness=tree_digest(Path(protocol.__file__).parent)))
        request = dict(version=1, profile="clean", apps=["mediawriter"], entries=["menu", "terminal"],
                       plan=additional_plan("clean", MEDIA_APPS), root=frozen["root"], build=frozen["build"],
                       sources=sources)
        rows = [row | dict(pid=n+1, ticks=n+2, image=f"{n}.png", manager=None,
                           verdict=PHASES[row["phase"]][1], observed=row["style"])
                for n, row in enumerate(request["plan"])]
        write(self.root / "result.json", dict(steps=[], restore="已恢复。完整注销并重新登录。"))
        with patch.dict(frameworks, mediawriter="quick"), patch.dict(ROUTES, mediawriter=["menu", "terminal"]), \
                patch("tools.takeover.additional.audit", return_value=rows) as verify:
            for bad in (dict(entries=None), dict(apps=["checklist"]), dict(sources=frozen["additional"]["sources"])):
                write(self.root / "request.json", request | bad)
                with self.assertRaisesRegex(ValueError, "附加应用"):
                    additional(self.root, "clean", frozen, mediawriter=True)
            verify.assert_not_called()
            write(self.root / "request.json", request)
            result = additional(self.root, "clean", frozen, mediawriter=True)
            self.assertEqual(len(result["rows"]), 8)
            self.assertEqual({row["role"] for row in result["rows"]}, {"ordinary"})
            verify.assert_called_once_with(self.root, require_activation=True)

    def test_additional_profiles_require_strict_review(self):
        for group, profile in ADDITIONAL.items():
            argv = command(group, self.root, None, None)
            self.assertIn("--require-activation", argv)
            self.assertEqual(argv[argv.index("--profile") + 1], profile)
            rows = additional_plan(profile)
            self.assertEqual(len(rows), 36)
            self.assertEqual({row["account"] for row in rows}, {"existing" if profile == "existing" else "fresh"})
            self.assertEqual({row["framework"] for row in rows if row["application"] == "vlc"}, {"qt6"})
            self.assertEqual({row["application"] for row in rows if row["framework"] == "qt5"}, {"qmleasing-qt5"})

    def test_additional_matches_frozen_routes_and_both_reviewers(self):
        from tools.desktop_session.host import HERE, tree_digest
        from tools.takeover.additional import plan as protocol
        from tools.takeover.acceptance.run import additional_signature

        with patch.object(protocol, "sources", return_value={"vlc": "e" * 64}):
            frozen = self.identity | dict(root="/frozen", additional=additional_signature(),
                                          harness=tree_digest(HERE))
        for profile in ADDITIONAL.values():
            matrix = protocol.plan(profile, list(EXTRA_APPS), None)
            self.assertEqual(matrix, additional_plan(profile))
        request = dict(version=1, profile="clean", entries=None, root=frozen["root"],
                       apps=list(EXTRA_APPS), plan=additional_plan("clean"),
                       build=frozen["build"], sources=frozen["additional"]["sources"])
        write(self.root / "request.json", request)
        steps = []
        for style, target in (("soft", "ThemeBridge-soft-pink"), ("enhanced", "ThemeBridge-pink")):
            review = dict(operation="apply", style=style, target=target, activation="unavailable",
                          login_changed=not steps, needs_confirmation=False, issues=[])
            steps.append(dict(style=style, review=review))
        write(self.root / "result.json", dict(steps=steps, restore="已恢复。请完整注销并重新登录。"))
        with patch("tools.takeover.additional.audit", return_value=self.extra_records()) as verify:
            for bad in (frozen | dict(harness="a" * 64),
                        frozen | dict(additional=frozen["additional"] | dict(harness="b" * 64))):
                with self.assertRaisesRegex(ValueError, "脚本"):
                    additional(self.root, "clean", bad)
            verify.assert_not_called()
            self.assertEqual(len(additional(self.root, "clean", frozen)["rows"]), 36)
            verify.assert_called_once_with(self.root, require_activation=True)
            steps[0]["review"]["needs_confirmation"] = True
            write(self.root / "result.json", dict(steps=steps, restore="已恢复。请完整注销并重新登录。"))
            with self.assertRaisesRegex(ValueError, "确认范围"):
                additional(self.root, "clean", frozen)

    def test_additional_source_or_subset_mismatch_stops_before_audit(self):
        frozen = self.identity | dict(root="/frozen", additional=dict(sources={"vlc": "e" * 64}))
        request = dict(version=1, profile="clean", entries=None, root=frozen["root"],
                       apps=list(EXTRA_APPS), plan=additional_plan("clean"),
                       build=frozen["build"], sources=frozen["additional"]["sources"])
        for update in (dict(profile="existing"), dict(sources={}), dict(root="/other"),
                       dict(entries=["file"]), dict(plan=request["plan"][:-1]), dict(build="f" * 64)):
            with self.subTest(change=update):
                write(self.root / "request.json", request | update)
                with self.assertRaisesRegex(ValueError, "附加应用"):
                    additional(self.root, "clean", frozen)

    def extra_records(self):
        return [row | dict(image=f"{n}.png", pid=n+2, ticks=n+5, manager=None,
                           verdict=PHASES[row["phase"]][1], observed=row["style"])
                for n, row in enumerate(additional_plan("clean"))]

    def test_quick_example_is_separate_from_ordinary_apps(self):
        self.attempt("additional-clean")
        details = additional_rows(self.extra_records(), "clean")
        with patch("tools.takeover.acceptance.summary.review", return_value=details):
            report = audit(self.root)
        self.assertEqual(len(report["exampleWindows"]), 2)
        self.assertEqual(report["effectiveRoutes"]["quick"], [])
        self.assertIn("quick", report["missingFrameworkWindows"])
        self.assertEqual(len(report["effectiveRoutes"]["gtk3"]), 3)
        self.assertEqual(len(report["effectiveRoutes"]["qt6"]), 3)
        self.assertEqual(report["effectiveRoutes"]["qt5"], [["additional-clean", "qmleasing-qt5", "terminal"]])

    def test_additional_wrong_framework_profile_style_or_verdict(self):
        rows = self.extra_records()
        for entry in (dict(framework="qt5"), dict(account="existing"), dict(manager="host"),
                      dict(observed="enhanced"), dict(verdict="restored")):
            changed = deepcopy(rows)
            changed[9].update(entry)
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                additional_rows(changed, "clean")
        with self.assertRaises(ValueError):
            additional_rows(rows[:-1], "clean")

    def test_additional_conflicts_and_pending_cannot_pass_with_zero_exit(self):
        self.attempt("additional-clean")
        rows = self.extra_records()
        rows[9]["verdict"] = "pending"
        rows[12]["verdict"] = "conflict"
        details = additional_rows(rows, "clean")
        with patch("tools.takeover.acceptance.summary.review", return_value=details):
            report = audit(self.root)
        self.assertEqual(report["results"]["additional-clean"]["state"], "failed")
        self.assertEqual(len(report["conflicts"]), 1)
        self.assertEqual(len(report["results"]["additional-clean"]["pending"]), 1)

    def test_rapid_terminal_requires_all_frameworks_without_claiming_windows(self):
        def record(phase, status):
            frameworks = {name: dict(config=dict(status=status), entries=dict(terminal=dict(status=status)))
                          for name in FRAMEWORKS}
            return dict(phase=phase, status=dict(frameworks=frameworks))

        records = [record("quick-apply", "configured"), record("quick-restore", "unknown")]
        self.assertEqual(len(rapid_terminal(records)), 14)
        self.assertTrue(all(item["matches"] for item in rapid_terminal(records)))
        records[0]["status"]["frameworks"]["gtk3"]["entries"]["terminal"]["status"] = "conflict"
        records[1]["status"]["frameworks"]["qt6"]["config"]["status"] = "configured"
        self.assertEqual([item["framework"] for item in rapid_terminal(records) if not item["matches"]],
                         ["gtk3", "qt6"])
        del records[0]["status"]["frameworks"]["quick"]
        with self.assertRaisesRegex(ValueError, "缺少框架"):
            rapid_terminal(records)

    def test_old_rapid_failure_stays_visible_but_is_never_joint_evidence(self):
        from tools.desktop_session.host import HERE, tree_digest
        request = self.identity | dict(mode="rapid", foreground=5, activationReview=False,
                                       harness=tree_digest(HERE))
        write(self.root / "plan.json", request)
        with self.assertRaisesRegex(ValueError, "尚未完成"):
            session_archive(self.root)
        write(self.root / "results.json", dict(status="captured"))
        checks = [dict(style=s, frameworks=dict.fromkeys(FRAMEWORKS)) for s in ("soft", "enhanced")]
        records = [dict(account="existing", phase="quick-apply", menu=dict(exe="kdeconnect-app", pid=2, ticks=3)),
                   dict(account="existing", phase="active", checks=checks)]
        result = request | dict(status="failed", records=records, conflicts=[dict(source="menu")],
                                colors={"00-window.png": dict(verdict="conflict")})
        with patch("tools.takeover.acceptance.review.session_verify", return_value=result):
            report = session_archive(self.root)
            self.assertEqual(report["scope"], "standalone")
            self.assertFalse(report["activationReview"])
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["conflicts"], result["conflicts"])
            with self.assertRaisesRegex(ValueError, "预检确认"):
                desktop(self.root, "rapid", request)

    def app_records(self):
        result = self.identity | dict(windows=[], images={})
        for account in ("fresh", "existing"):
            for phase, (style, verdict) in APP_PHASES.items():
                for app, routes in plan()["gnome"]["routes"].items():
                    for entry in routes:
                        n = len(result["windows"]) + 1
                        image = f"{n}.png"
                        result["images"][image] = "f" * 64
                        measured = dict(application=app, account=account, phase=phase, entry=entry,
                                        observed=style or ("standard" if app == "nautilus" else "native"),
                                        main=dict(sidebar=23), active=dict(sidebar=23), feedback=True,
                                        dialog=dict(browse=42) if entry == "file" and app == "qbittorrent" else None)
                        result["windows"].append(dict(application=app, exe=app, account=account, phase=phase,
                            style=style, verdict=verdict, entry=entry, pid=n+1, ticks=n, session="1", manager="1",
                            image=image, measured=measured, plugins=[], env={}))
        return result

    def test_app_window_conflict_survives_empty_summary_without_duplicate_counts(self):
        result = self.app_records() | dict(mode="apps", foreground=5, activationReview=True, status="captured",
                                           conflicts=[])
        write(self.root / "plan.json", self.identity | dict(mode="apps", foreground=5, activationReview=True))
        result["windows"][0]["verdict"] = "conflict"
        with patch("tools.takeover.acceptance.review.session_verify", return_value=result):
            issue = desktop(self.root, "apps", self.identity)["conflicts"]
            self.assertEqual(len(issue), 1)
            self.assertEqual(issue[0]["image"], "1.png")
            result["conflicts"] = issue
            self.assertEqual(desktop(self.root, "apps", self.identity)["conflicts"], issue)
        result["images"]["1.png"] = ""
        with self.assertRaisesRegex(ValueError, "证据缺失"):
            gnome_apps(result, self.identity)

    def test_app_recheck_uses_regular_images_and_rejects_original_links(self):
        from tools.desktop_session.host import HERE, tree_digest
        write(self.root / "plan.json", dict(harness=tree_digest(HERE)))
        shot = self.root / "sample.png"
        shot.write_bytes(b"image")

        def verify(root):
            self.assertFalse((root / "sample.png").is_symlink())
            self.assertEqual((root / "sample.png").read_bytes(), b"image")
            return "verified"

        with patch("tools.desktop_session.host.verify", side_effect=verify):
            self.assertEqual(session_verify(self.root, apps=True), "verified")
            with patch.object(Path, "hardlink_to", side_effect=OSError(errno.EXDEV, "cross-device")):
                self.assertEqual(session_verify(self.root, apps=True), "verified")
            (self.root / "linked.png").symlink_to(shot)
            with self.assertRaisesRegex(ValueError, "符号链接"):
                session_verify(self.root, apps=True)

    def test_pending_app_windows_do_not_become_product_conflicts(self):
        result = self.app_records() | dict(mode="apps", foreground=5, activationReview=True, status="pending",
                                           conflicts=[dict(verdict="pending")])
        write(self.root / "plan.json", self.identity | dict(mode="apps", foreground=5, activationReview=True))
        with patch("tools.takeover.acceptance.review.session_verify", return_value=result):
            row = result["windows"][0]
            row.update(verdict="pending")
            row["measured"].update(reason="无法取样", observed=None)
            report = desktop(self.root, "apps", self.identity)
            self.assertEqual(report["conflicts"], [])
            self.assertEqual(report["pending"][0]["reason"], "无法取样")

    def test_image_measurement_must_belong_to_same_window_and_variant(self):
        for change in (dict(entry="terminal"), dict(account="existing"), dict(feedback=False),
                       dict(observed="soft"), dict(main={}), dict(active={}), dict(reason="失败")):
            result = self.app_records()
            result["windows"][0]["measured"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                gnome_apps(result, self.identity)
        result = self.app_records()
        next(r for r in result["windows"] if r["entry"] == "file")["measured"].pop("dialog")
        with self.assertRaisesRegex(ValueError, "文件对话框"):
            gnome_apps(result, self.identity)

    def test_apps_is_a_full_matrix_of_distinct_windows(self):
        from tools.desktop_session.app_plan import PHASES as session_phases
        from tools.takeover.contract import SOURCE, digest
        self.assertEqual(list(APP_PHASES), [step for stages in session_phases.values() for step in stages])
        self.assertEqual(plan()["gnome"]["apps"]["personal"], digest(SOURCE))
        result = self.app_records()
        self.assertEqual(len(gnome_apps(result, self.identity)), 108)
        for change in (dict(entry="run"), dict(pid=3, ticks=2), dict(measured={}), dict(phase="restored"),
                       dict(image="2.png"), dict(verdict="effective"), dict(style="soft"), dict(exe="probe")):
            bad = deepcopy(result)
            bad["windows"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                gnome_apps(bad, self.identity)
        result["windows"].pop()
        with self.assertRaisesRegex(ValueError, "缺少 1 个"):
            gnome_apps(result, self.identity)
