# SPDX-License-Identifier: GPL-3.0-or-later
"""分开检验连续操作和初始画面，拒绝只改了截图或单控件的证据。"""
from copy import deepcopy
from unittest import TestCase

from tools.visual.transfer_layout import column_check, column_order, geometry, handoff_check, panel_check, scan_grid
from tools.visual.workspace import matrix, review
from tools.visual.workspace.replay import journeys
from tools.visual.workspace.replay.audit import verify_input
from tools.visual.workspace.replay.worker import reached, scenario_for
from tools.visual.workspace.spec import validate


class JourneyTests(TestCase):
    def setUp(self):
        self.manifest = validate.load_manifest()
        self.case = dict(framework="gtk3", layout="modern", scenario="columns", page=None, sizes=False)

    def test_independent_plan_uses_all_frameworks_and_both_layouts(self):
        plan = matrix.get_plan({"matrix": "journeys"})
        self.assertEqual(len(plan["cases"]), 126)
        self.assertEqual(len(matrix.get_plan({"matrix": "all"})["cases"]), 840)
        covered = set()
        coverage = review.Coverage(self.manifest)
        for case in plan["cases"].values():
            coverage.plan(case)
            script = scenario_for(self.manifest, case)
            self.assertEqual(script["start"], journeys.PAGES[case["scenario"]])
            self.assertEqual(script["before"]["page"], script["start"])
            self.assertEqual(len({s["id"] for s in script["steps"]}), len(script["steps"]))
            for step in script["steps"]:
                self.assertIn(step["expect"]["page"], self.manifest["pages"])
                self.assertTrue(step["sample"] or len(step["expect"]) > 1 or "observe" in step)
            covered.add((case["layout"], case["framework"], case["scenario"]))
        self.assertEqual(len(covered), 126)
        self.assertEqual(len(coverage.planned), 42)

    def test_layout_operations_do_more_than_resize(self):
        modern = journeys.scenario("panels", "modern", "gtk4")["steps"]
        self.assertIn("category.personal", [step.get("target") for step in modern])
        self.assertEqual(next(s for s in modern if s["id"] == "return")["expect"]["values"]["selected"], ["t01"])
        classic = journeys.scenario("panels", "classic", "qt6")["steps"]
        self.assertIn("splitter", [step.get("target") for step in classic])
        self.assertIn("overflow", [step.get("target") for step in classic])

    def test_transfer_columns_verify_visible_order_and_reset(self):
        for layout, names in (("modern", ["名称", "进度", "状态"]),
                              ("classic", ["名称", "大小", "进度", "状态"])):
            steps = [dict(state=dict(values={"transferColumns": names.copy()})) for _ in range(2)]
            self.assertTrue(column_order(steps, layout)["columnsAligned"])
            steps[-1]["state"]["values"]["transferColumns"].reverse()
            self.assertFalse(column_order(steps, layout)["columnsAligned"])
            steps[-1]["state"]["values"].clear()
            self.assertFalse(column_order(steps, layout)["columnsAligned"])

    def test_table_pitch_is_distinct_from_hit_height(self):
        steps = []
        for index, name in enumerate(("ready", "select", "drag", "sort", "reverse", "clear")):
            objects = {"sortName": dict(rect=[0, 0, 300 if index < 2 else 248, 34]),
                       "row.t01": dict(rect=[0, 34, 300, 34]),
                       "row.t02": dict(rect=[0, 69, 300, 34])}
            steps.append(dict(step=name, state=dict(objects=objects)))
        report = geometry(steps)
        self.assertTrue(report["headerAligned"] and report["rowAligned"] and report["resized"])
        self.assertFalse(report["pitchAligned"])
        self.assertEqual(report["pitchOutsideCell"], [1, 1, 1])
        for step in steps:
            step["state"]["objects"]["row.t02"]["rect"][1] -= 1
        self.assertTrue(geometry(steps)["pitchAligned"])
        steps[-1]["state"]["objects"]["sortName"]["rect"] = [0, 0, 300, 33]
        report = geometry(steps)
        self.assertFalse(report["headerAligned"])
        self.assertFalse(report["resized"])
        del steps[2]["state"]["objects"]["row.t02"]
        with self.assertRaises(KeyError):
            geometry(steps)

    def test_detail_return_preserves_both_scroll_axes(self):
        steps = journeys.scenario("panels", "modern", "qt5")["steps"]
        back = next(s for s in steps if s["id"] == "return")
        self.assertEqual(back["observe"], "list-position")
        before = dict(values={"scroll": 0}, objects={"row.t01": dict(rect=[19, 152, 382, 31]),
                                                    "list": dict(rect=[12, 110, 516, 598])})
        state = deepcopy(before)
        history = {"search": before}
        self.assertTrue(journeys.observed(back["observe"], state, history))
        for axis in (0, 1):
            state["objects"]["row.t01"]["rect"][axis] -= 1
            self.assertFalse(journeys.observed(back["observe"], state, history))
            state["objects"]["list"]["rect"][axis] -= 1
            self.assertTrue(journeys.observed(back["observe"], state, history))

    def test_grid_requires_independent_allocation_content_and_edge_hits(self):
        def cell(index):
            y = 34 + index * 34
            return dict(rect=[0, y, 299, 33], gridRow=dict(
                index=index, top=y, height=34, first=index, last=index, next=index + 1))

        steps = [dict(step=name, state=dict(objects={
            "sortName": dict(rect=[0, 0, 300, 34]), "row.t01": cell(0), "row.t02": cell(1)}))
            for name in ("ready", "select", "drag", "sort", "reverse", "clear")]
        report = geometry(steps, grid=True)
        self.assertTrue(report["rowAligned"] and report["pitchAligned"] and report["rowHitsAligned"])
        self.assertEqual(report["cellHeights"], [33] * 3)
        self.assertEqual(report["rowHeights"], [34] * 3)
        self.assertEqual(report["pitchOutsideCell"], [1] * 3)
        self.assertFalse(geometry(steps)["rowAligned"])
        for key, value, check in (("top", 35, "rowAligned"), ("height", 33, "rowAligned"),
                                  ("height", 35, "rowAligned"), ("first", -1, "rowHitsAligned"),
                                  ("last", 1, "rowHitsAligned"), ("next", 0, "rowHitsAligned")):
            with self.subTest(key=key, value=value):
                changed = deepcopy(steps)
                changed[1]["state"]["objects"]["row.t01"]["gridRow"][key] = value
                self.assertFalse(geometry(changed, grid=True)[check])
        second = steps[2]["state"]["objects"]["row.t02"]
        second["rect"][3] = 32
        self.assertFalse(geometry(steps, grid=True)["rowAligned"])
        second["rect"][3] = 33
        del second["gridRow"]
        report = geometry(steps, grid=True)
        self.assertFalse(report["rowAligned"])
        self.assertFalse(report["rowHitsAligned"])

    def test_drag_requires_full_on_target_path(self):
        step = dict(id="drag", action="drag", target="columnGrip", vector=[-52, 0])
        before = dict(seq=10, window=dict(scale=2, width=600, height=400),
                      objects={"sortName": dict(rect=[100, 0, 240, 30]),
                               "columnGrip": dict(rect=[100, 0, 240, 30], hit=[339.5, 15])})
        event = dict(action="drag", target="columnGrip", beforeSeq=10, dispatched=True,
                     originPx=[7, 19], pathPx=[[686-13*i, 49] for i in range(9)])
        item = dict(input=event, state=dict(seq=12))
        verify_input(step, item, before, True)
        for bad in (None, [], [-52], [False, 0]):
            with self.subTest(vector=bad), self.assertRaisesRegex(ValueError, "二维位移"):
                verify_input(dict(step, vector=bad), item, before, True)
        event["pathPx"][4][0] += 1
        with self.assertRaises(ValueError):
            verify_input(step, item, before, True)
        event["pathPx"] = []
        with self.assertRaises(ValueError):
            verify_input(step, item, before, True)

    def test_drag_uses_measured_edge_not_language_or_backend(self):
        step = dict(id="drag", action="drag", target="columnGrip", vector=[-52, 0])
        header = dict(rect=[100, 0, 240, 30])
        state = dict(seq=10, window=dict(scale=2, width=600, height=400), load=dict(direction="rtl"),
                     objects={"sortName": header, "columnGrip": dict(header, hit=[100.5, 15])})
        event = dict(action="drag", target="columnGrip", beforeSeq=10, dispatched=True,
                     originPx=[7, 19], pathPx=[[208 + 13*i, 49] for i in range(9)])
        item = dict(input=event, state=dict(seq=12))
        verify_input(step, item, state, True)
        self.assertEqual(journeys.physical_drag(state, "columnGrip", step["vector"]), [52, 0])
        event["pathPx"] = [[208 - 13*i, 49] for i in range(9)]
        with self.assertRaises(ValueError):
            verify_input(step, item, state, True)
        state["objects"]["columnGrip"]["hit"] = [339.5, 15]
        event["pathPx"] = [[686 - 13*i, 49] for i in range(9)]
        verify_input(step, item, state, True)
        self.assertEqual(journeys.physical_drag(state, "columnGrip", step["vector"]), [-52, 0])
        self.assertEqual(journeys.physical_drag(state, "splitter", [0, -48]), [0, -48])
        state["objects"]["columnGrip"]["hit"] = [220, 15]
        with self.assertRaises(ValueError):
            journeys.physical_drag(state, "columnGrip", step["vector"])
        del state["objects"]["sortName"]
        with self.assertRaises(ValueError):
            journeys.physical_drag(state, "columnGrip", step["vector"])

    def test_splitter_tracks_actual_motion_and_restores_both_panes(self):
        def frame(key, offset, narrow=False):
            objects = {name: dict(rect=rect) for name, rect in {
                "toolbar": [0, 30, 480, 46], "menubar": [0, 0, 480, 30],
                "preferences": [350, 36, 104, 34], "overflow": [48, 36, 70, 34],
                "splitter": [0, 400 + offset, 480, 1], "list": [0, 120, 480, 280 + offset],
                "details": [0, 401 + offset, 480, 200 - offset]}.items()}
            if key not in ("collapse", "small"):
                objects["sidebar"] = dict(rect=[0, 76, 128, 480])
            if key == "menu":
                objects["menu"] = dict(rect=[0, 72, 110, 160])
            return dict(step=key, state=dict(window=dict(width=480 if narrow else 960, height=700, scale=2),
                                             objects=objects, values=dict(detail="history", selected=["t01"])),
                        input=dict(pathPx=[[200, 800], [200, 704]]))

        steps = [frame(k, 0 if i < 2 else -48, k == "small") for i, k in enumerate(
            ("ready", "history", "drag", "collapse", "expand", "small", "menu", "close", "wide"))]
        self.assertTrue(all(v is not False for v in panel_check(steps, "classic").values()))
        steps[2] = frame("drag", -36)
        result = panel_check(steps, "classic")
        self.assertFalse(result["followsPointer"])
        self.assertTrue(result["restoredSize"])
        self.assertFalse(result["splitRestored"])
        steps[2] = frame("drag", -48)
        steps[-1]["state"]["objects"]["list"]["rect"][3] -= 1
        self.assertFalse(panel_check(steps, "classic")["splitRestored"])
        steps[-1]["state"]["objects"]["toolbar"]["rect"][3] -= 2
        self.assertFalse(panel_check(steps, "classic")["barAligned"])

    def test_filter_clear_distinguishes_hidden_selection_and_missing_rows(self):
        steps = [dict(step=name, state=dict(objects={"row.t01": {}}, values=dict(selected=["t01"], filter="")))
                 for name in ("select", "drag", "sort", "reverse", "none", "clear")]
        empty, restored = steps[-2]["state"], steps[-1]["state"]
        empty["objects"] = {}
        empty["values"]["filter"] = "zzz"
        self.assertTrue(column_check(steps)["filterCleared"])
        self.assertTrue(column_check(steps)["selectionRestored"])
        restored["objects"].clear()
        self.assertFalse(column_check(steps)["filterCleared"])
        restored["values"]["selected"] = []
        self.assertFalse(column_check(steps)["selectionRestored"])

    def test_restore_requires_real_common_row_and_selected_items(self):
        steps = [dict(step=label, state=dict(
            values=dict(selected=["t01", "t03"], narrow=label == "narrow", filter="sync", scroll=50),
            objects={"row.t11": dict(rect=[5, 91, 120, 34]), "list": dict(rect=[5, 80, 360, 240])}))
                 for label in ("scroll", "cancel", "narrow", "restore")]
        self.assertTrue(handoff_check(steps)["contentRestored"])
        restored = steps[-1]["state"]
        restored["objects"]["row.t11"]["rect"][1] += 1
        self.assertFalse(handoff_check(steps)["contentRestored"])
        del restored["objects"]["row.t11"]
        self.assertFalse(handoff_check(steps)["contentRestored"])
        restored["values"]["selected"] = ["t01"]
        self.assertFalse(handoff_check(steps)["multiselectKept"])

    def test_grid_gap_without_contrast_is_not_a_measured_line(self):
        import cairo
        from pathlib import Path
        from tempfile import TemporaryDirectory
        steps = [dict(screenshot="sample.png", state=dict(window=dict(scale=1),
                 objects={"row.t01": dict(rect=[0, 0, 60, 33]), "row.t02": dict(rect=[0, 34, 60, 33])}))] * 3
        with TemporaryDirectory() as folder:
            path = Path(folder)
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, 60, 68)
            image.write_to_png(str(path / "sample.png"))
            self.assertFalse(scan_grid(path, steps)["lineConfirmed"])
            brush = cairo.Context(image)
            brush.set_source_rgb(.7, .7, .7)
            brush.rectangle(0, 33, 60, 1)
            brush.fill()
            image.write_to_png(str(path / "sample.png"))
            self.assertTrue(scan_grid(path, steps)["lineConfirmed"])

    def test_splitter_requires_real_panel_resize(self):
        before = dict(objects=dict(splitter=dict(rect=[0, 200, 600, 4]), details=dict(rect=[0, 204, 600, 96])),
                      values={})
        history = dict(history=before)
        state = deepcopy(before)
        state["objects"]["splitter"]["rect"][1] -= 10
        self.assertFalse(journeys.observed("lower-panel", state, history))
        state["objects"]["details"]["rect"][3] += 10
        self.assertTrue(journeys.observed("lower-panel", state, history))

    def test_sort_requires_different_visible_records(self):
        state = dict(values={}, window=dict(width=400, height=100),
                     objects={"row.t01": dict(rect=[0, 0, 300, 28]), "row.t02": dict(rect=[0, 28, 300, 28]),
                              "row.t03": dict(rect=[0, 120, 300, 28])})
        self.assertEqual(journeys.visible_rows(state), ["row.t01", "row.t02"])
        new = deepcopy(state)
        new["objects"]["row.t01"]["rect"][1] = 2
        self.assertFalse(journeys.observed("reordered", new, {"drag": state}))
        new["objects"]["row.t01"]["rect"][1] = 56
        # 虽然首行改变，名称并未按约定排序。
        self.assertFalse(journeys.observed("reordered", new, {"drag": state}))
        new["objects"]["row.t04"] = new["objects"].pop("row.t01")
        self.assertTrue(journeys.observed("reordered", new, {"drag": state}))
        self.assertFalse(journeys.observed("reversed", new, {"sort": state}))
        rev = deepcopy(new)
        rev["objects"]["row.t04"]["rect"][1] = 0
        self.assertTrue(journeys.observed("reversed", rev, {"sort": new}))
        data = validate.read_json(validate.ROOT / "data.json")
        self.assertCountEqual(journeys.NAME_ORDER, ["row." + row["id"] for row in data["transfers"]])

    def test_subaction_requires_effect_and_parent_open(self):
        send = next(s for s in journeys.scenario("device-actions", "modern", "quick")["steps"] if s["id"] == "send")
        values = dict(share=True, expanded=True, sent=0)
        state = dict(page="devices", status="ready", active=True, objects={}, values=values)
        history = {"enable": deepcopy(state)}
        self.assertFalse(reached(send, state, history, {}))
        values["sent"] = 1
        self.assertTrue(reached(send, state, history, {}))
        values["expanded"] = False
        self.assertFalse(reached(send, state, history, {}))

    def test_dialog_dismissal_preserves_each_field(self):
        before = dict(values=dict(date="2026-06-18", color="#002233", font="Sans 11"))
        after = deepcopy(before)
        self.assertTrue(journeys.observed("unchanged", after, dict(ready=before)))
        for name in ("date", "font", "color"):
            changed = deepcopy(before)
            changed["values"][name] = "other"
            self.assertFalse(journeys.observed("unchanged", changed, dict(ready=before)))
            changed["values"].pop(name)
            self.assertFalse(journeys.observed("unchanged", changed, dict(ready=before)))

    def test_form_needs_real_keyboard_target_and_keys(self):
        for action, keys in (("clear", ["Ctrl+a", "BackSpace"]), ("select-all", ["Ctrl+a"])):
            step = dict(id="input", action=action, target="path")
            event = dict(action=action, target="path", keys=keys, beforeSeq=4, dispatched=True)
            before = dict(seq=3, focus="path")
            item = dict(input=event, state=dict(seq=5))
            verify_input(step, item, before, True)
            with self.assertRaises(ValueError):
                verify_input(step, item, dict(before, focus="apply"), True)
            event["keys"] = []
            with self.assertRaises(ValueError):
                verify_input(step, item, before, True)

    def test_journeys_do_not_silently_ignore_sizes(self):
        for filters in (dict(matrix="journeys"), dict(scenario="form-draft")):
            with self.assertRaises(ValueError):
                matrix.get_plan(dict(filters, sizes=True))

    def test_points_use_previous_window_and_real_clip(self):
        state = dict(window=dict(width=400, height=200, scale=2), framework="qt5",
                     objects={"row.t01": dict(rect=[50, 0, 300, 30], clip=[120, 0, 160, 30], states=[])})
        frame = dict(state=state, originPx=[31, 47], xid=44)
        step = dict(action="activate", target="row.t01")
        event = dict(beforeXid=44, pointPx=[431, 77], gesture="double-click")
        journeys.check_action(step, event, frame, {}, {})
        for bad in (dict(pointPx=[400, 30]), dict(pointPx=[201, 77]), dict(gesture="click"), dict(beforeXid=45)):
            with self.assertRaises(ValueError):
                journeys.check_action(step, dict(event, **bad), frame, {}, {})
        state["objects"]["row.t01"]["states"] = ["disabled"]
        with self.assertRaises(ValueError):
            journeys.check_action(step, event, frame, {}, {})

    def test_tooltip_leaves_for_original_owner(self):
        state = dict(objects=dict(tooltip={}))
        tooltip = dict(xid=9, state=state)
        owner = dict(xid=7, originPx=[10, 30], state=dict(window=dict(width=400, height=250, scale=1),
                     objects=dict(readonly=dict(rect=[10, 10, 40, 40], states=[]))))
        step = dict(action="leave-tooltip", target="readonly")
        event = dict(beforeXid=9, owner=7, pointPx=[40, 60])
        journeys.check_action(step, event, tooltip, {"close": owner}, {})
        for bad in (dict(owner=9), dict(beforeXid=7), dict(pointPx=[30, 30])):
            with self.assertRaises(ValueError):
                journeys.check_action(step, dict(event, **bad), tooltip, {"close": owner}, {})

    def test_key_sequence_and_actual_focus(self):
        state = dict(focus="path", window=dict(width=400, height=200, scale=1),
                     objects={"path": dict(rect=[50, 0, 300, 30], states=[])})
        frame = dict(state=state, xid=44)
        step = dict(action="type", target="path", text="cache")
        event = dict(beforeXid=44, keys="cache")
        journeys.check_action(step, event, frame, {}, {})
        with self.assertRaises(ValueError):
            journeys.check_action(step, dict(event, keys="cach"), frame, {}, {})
        state["focus"] = "cancel"
        with self.assertRaises(ValueError):
            journeys.check_action(step, event, frame, {}, {})

    def test_nested_menu_dismiss_requires_both_surfaces_to_close(self):
        for framework in matrix.FRONTENDS:
            steps = journeys.scenario("menus", "classic", framework)["steps"]
            names = [s["id"] for s in steps]
            self.assertEqual("parent" in names, framework != "gtk3")
            step = steps[names.index("dismiss")]
            self.assertEqual(step["key"], "Escape")
            self.assertCountEqual(step["expect"]["absent"], ["menuPopup", "submenu"])
            self.assertEqual(step["expect"]["focus"], "menuButton")

    def test_closing_a_popup_requires_focus_on_its_visible_owner(self):
        for framework in matrix.FRONTENDS:
            info = "infoTrigger" if framework in ("gtk4", "libadwaita") else "menuButton"
            for case, label, owner in (("menus", "close", info), ("dialogs", "close", "menuButton"),
                                       ("dialogs", "cancel-color", "colorButton"),
                                       ("dialogs", "cancel-font", "fontButton")):
                with self.subTest(framework=framework, case=case, step=label):
                    steps = journeys.scenario(case, "modern", framework)["steps"]
                    step = next(entry for entry in steps if entry["id"] == label)
                    self.assertIn(owner, step["sample"])
                    state = dict(status="ready", active=True, page="controls", values=dict(activations=0),
                                 focus=owner, objects={owner: {}, "action": {}})
                    self.assertTrue(validate.matches(state, step["expect"], sample=step["sample"]))
                    for wrong in (None, "action"):
                        self.assertFalse(validate.matches(dict(state, focus=wrong), step["expect"],
                                                          sample=step["sample"]))

    def test_column_does_not_accept_incomplete_motion_or_auto_expand(self):
        def table(width):
            return dict(values={}, objects={"sortName": dict(rect=[120, 55, width, 30])})
        history = {"select": table(571)}
        self.assertTrue(journeys.observed("narrower", table(519), history, [-52, 0]))
        for width in (565, 571, 645):
            self.assertFalse(journeys.observed("narrower", table(width), history, [-52, 0]))

    def test_nested_expander_must_hit_header(self):
        obj = dict(rect=[10, 10, 600, 120], headerRect=[10, 10, 600, 54], hit=[310, 37], states=[])
        state = dict(window=dict(width=800, height=600, scale=1), framework="libadwaita", objects={"expand": obj})
        step = dict(action="click", target="expand")
        previous = dict(state=state, xid=7, originPx=[0, 0])
        event = dict(beforeXid=7, pointPx=[310, 37])
        journeys.check_action(step, event, previous, {}, {})
        obj["hit"] = event["pointPx"] = [310, 70]
        with self.assertRaises(ValueError):
            journeys.check_action(step, event, previous, {}, {})
