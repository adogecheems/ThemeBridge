# SPDX-License-Identifier: GPL-3.0-or-later
"""复现整窗及列表残留旧帧，确保允许同图的条件没有扩大。"""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import cairo

from tools.visual.frame_changes import review_changes


# 使用仓库内两个同尺寸、首行相同而中间不同的小画布。只在内存中模拟截图读取。
ASSETS = Path(__file__).resolve().parents[1] / "engines/themebridge-gtk/src/assets"
DASH, BULLET, LARGE = [(ASSETS / f"{name}-symbolic.symbolic.png").read_bytes()
                       for name in ("dash", "bullet", "dash@2")]


def frame(name, raw=DASH):
    size = 28 if raw == LARGE else 14
    objects = {name: dict(rect=[0, 0, size, size]) for name in ("list", "row.t01")}
    state = dict(window=dict(xid=17, width=size, height=size, scale=1), page="preferences",
                 focus="cancel", active=True, values={}, objects=objects)
    return dict(step=name, screenshot=name + ".png", sha256=sha256(raw).hexdigest(), xid=17,
                sizePx=[size, size], state=state,
                input=dict(action="resize", beforeXid=17, dispatched=True, size=[size, size]))


def review(scenario, *steps, raw=None, layout="classic", rtl=False, **options):
    report = dict(complete=True, options=dict(scenario=scenario, layout=layout, sizes=True, rtl=rtl), steps=list(steps))
    original = deepcopy(report)
    with patch.object(Path, "read_bytes", side_effect=raw or [DASH] * len(steps)):
        result = review_changes(Path("."), report, **options)
    assert report == original
    return result


def transfers(*, two=False, clipped=False, row=(0, 1, 0), button=(0, 1, 0), second=True, bad=None):
    """三帧内逐步改动无关区域。首行还模拟轻微悬停变色，按钮可单个切换或并列。"""
    steps, raw = [], []
    for i, name in enumerate(("select", "pause", "resume")):
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 80, 40)
        ctx = cairo.Context(image)
        ctx.set_source_rgb(.02 * i, 0, 0)
        ctx.paint()
        ctx.set_source_rgb(1, 1, 1)
        ctx.rectangle(5 * i, 0, 4, 4)
        for x, y, on in ((63, 10, row[i]), (8, 26, button[i]), (38, 26, two and second and i == 1)):
            if on:
                ctx.rectangle(x, y, 6, 5)
        ctx.fill()
        buffer = BytesIO()
        image.write_to_png(buffer)
        raw.append(buffer.getvalue())
        step = frame(name, raw[-1])
        step["sizePx"] = [80, 40]
        state = step["state"]
        state.update(page="transfers", values=dict(selected=["t01"], transferStatus="paused" if i == 1 else "running"))
        state["window"].update(width=80, height=40)
        state["objects"] = {
            "list": dict(rect=[0, 6, 80, 14]), "row.t01": dict(rect=[0, 6, 28, 14]),
            "progress.t01": dict(rect=[32, 10, 56 if clipped else 20, 5], clip=[32, 10, 48 if clipped else 20, 5]),
        }
        for j, action in enumerate(("pause", "resume")):
            enabled = j == i % 2
            if two or enabled:
                state["objects"][action] = dict(rect=[30 * j if two else 0, 22, 24, 14],
                                                states=["normal" if enabled else "disabled"])
        steps.append(step)
    mid = steps[1]["state"]
    if bad == "xid":
        steps[1]["xid"] += 1
    elif bad == "selected":
        mid["values"]["selected"] = ["t02"]
    elif bad == "progress":
        del mid["objects"]["progress.t01"]
    elif bad == "status":
        mid["values"]["transferStatus"] = "running"
    elif bad == "disabled":
        mid["objects"]["resume"]["states"] = ["disabled"]
    elif bad == "no-states":
        del mid["objects"]["resume"]["states"]
    elif bad == "geometry":
        mid["objects"]["resume"]["rect"][0] += 1
    elif bad == "digest":
        raw[1] = DASH
    return review("transfer-actions", *steps, raw=raw)


class ChangesTests(TestCase):
    def test_clear_still_shows_empty_search(self):
        none, clear = frame("none"), frame("clear")
        none["state"]["values"]["filter"] = "zzz"
        clear["state"]["values"]["filter"] = ""
        result = review("columns", none, clear)
        self.assertEqual(result["status"], "difference")
        self.assertTrue(result["pairs"][0]["same"])
        self.assertEqual(result["pairs"][0]["images"], ["none.png", "clear.png"])

    def test_different_file_hashes_can_show_identical_pixels(self):
        second = DASH + b"\n"
        pair, = review("columns", frame("none"), frame("clear", second), raw=[DASH, second])["pairs"]
        self.assertTrue(pair["same"])
        self.assertEqual(pair["status"], "difference")

    def test_caret_or_header_may_change_above_old_rows(self):
        for before, after in (("sort", "reverse"), ("none", "clear")):
            a, b = frame(before), frame(after, BULLET)
            a["state"]["objects"]["list"]["clip"] = [0, 0, 7, .5]
            a["state"]["window"]["scale"] = b["state"]["window"]["scale"] = 2
            pair, = review("columns", a, b, raw=[DASH, BULLET])["pairs"]
            self.assertFalse(pair["same"])
            self.assertEqual(pair["region"]["edgesPx"], [0, 0, 14, 1])
            self.assertTrue(pair["region"]["same"])
            self.assertEqual(pair["status"], "difference")

    def test_clear_requires_visible_rows_in_the_captured_state(self):
        for bad in (None, dict(rect=[0, 14, 10, 3]), dict(rect=[0, 0, 10, 3], hit=[1, 5]),
                    dict(rect=[0, 0, 10, 3], clip=[0, 0, 0, 3])):
            a, b = frame("none"), frame("clear", BULLET)
            del b["state"]["objects"]["row.t01"]
            if bad:
                b["state"]["objects"]["row.t02"] = bad
            item, = review("columns", a, b, raw=[DASH, BULLET])["pairs"]
            self.assertEqual(item["status"], "difference")
            self.assertEqual(item["region"]["visibleRows"], 0)
            self.assertFalse(item["region"]["same"])

    def test_clear_counts_rows_in_the_new_viewport(self):
        a, b = frame("none"), frame("clear", BULLET)
        a["state"]["objects"]["list"]["rect"] = [0, 0, 14, 8]
        b["state"]["objects"]["row.t01"]["rect"] = [0, 9, 14, 4]
        item, = review("columns", a, b, raw=[DASH, BULLET])["pairs"]
        self.assertEqual(item["region"]["visibleRows"], 1)
        self.assertEqual(item["status"], "pass")

    def test_new_error_label_with_stale_geometry_is_inconclusive(self):
        a, b = frame("clear"), frame("invalid", BULLET)
        b["state"]["objects"]["invalid"] = dict(rect=[0, 0, 14, 1])
        item, = review("form-draft", a, b, raw=[DASH, BULLET])["pairs"]
        self.assertTrue(item["region"]["same"])
        self.assertEqual(item["status"], "review")
        b["state"]["objects"]["invalid"]["rect"] = [0, 0, 14, 12]
        self.assertEqual(review("form-draft", a, b, raw=[DASH, BULLET])["status"], "pass")

    def test_list_change(self):
        result = review("columns", frame("drag"), frame("sort", BULLET), raw=[DASH, BULLET])
        self.assertEqual(result["status"], "pass")
        self.assertFalse(result["pairs"][0]["region"]["same"])

    def test_unknown_list_or_different_window_is_inconclusive(self):
        for kind in ("missing", "window", "clip"):
            a, b = frame("query"), frame("none", BULLET)
            if kind == "missing":
                a["state"]["objects"].clear()
            elif kind == "window":
                b["xid"] = 9
            else:
                a["state"]["objects"]["list"]["clip"] = [0, 14, 14, 14]
            self.assertEqual(review("columns", a, b, raw=[DASH, BULLET])["status"], "missing")

    def test_required_pairs_do_not_leak_to_other_scenarios(self):
        for scenario, before, after in (("handoff", "search-focus", "filter"), ("settings", "modify", "apply"),
                                        ("edit-draft", "focus", "write"), ("menus", "info", "close"),
                                        ("form-fields", "cancel", "rollback"), ("device-actions", "enable", "send")):
            self.assertEqual(review(scenario, frame(before), frame(after))["status"], "difference")
            self.assertEqual(review("other", frame(before), frame(after))["status"], "review")

    def test_filter_rejects_stale_list_when_search_changes(self):
        a, b = frame("search-focus"), frame("filter", BULLET)
        for step in (a, b):
            step["state"]["objects"].update(list=dict(rect=[0, 0, 14, 1]), search=dict(rect=[0, 1, 14, 13]))
        pair, = review("handoff", a, b, raw=[DASH, BULLET])["pairs"]
        self.assertTrue(pair["region"]["same"])
        self.assertFalse(pair["region"]["search"]["same"])
        self.assertEqual(pair["status"], "difference")

    def test_filter_aligns_wider_search_field_from_reading_edge(self):
        for rtl in (False, True):
            a, b = frame("search-focus"), frame("filter", BULLET)
            a["state"]["objects"]["search"] = dict(rect=[2 if rtl else 0, 0, 12, 14])
            b["state"]["objects"]["search"] = dict(rect=[0, 0, 14, 14])
            pair, = review("handoff", a, b, rtl=rtl, raw=[DASH, BULLET])["pairs"]
            field = pair["region"]["search"]
            self.assertTrue(field["moved"])
            self.assertEqual(field["beforeEdgesPx"], field["edgesPx"])
            self.assertEqual(pair["status"], "pass")

    def test_translated_list_with_unchanged_content_is_still_stale(self):
        a, b = frame("search-focus"), frame("filter", BULLET)
        for step, offset in ((a, 0), (b, 4)):
            step["state"]["objects"].update(list=dict(rect=[offset, 0, 8, 1]), search=dict(rect=[0, 1, 14, 13]))
        pair, = review("handoff", a, b, raw=[DASH, BULLET])["pairs"]
        self.assertEqual(pair["region"]["edgesPx"], [4, 0, 12, 1])
        self.assertEqual(pair["status"], "difference")

    def test_filter_without_visible_list_or_changed_search_cannot_pass(self):
        a, b = frame("search-focus"), frame("filter", BULLET)
        for step in (a, b):
            step["state"]["objects"]["search"] = dict(rect=[0, 0, 14, 1])
        self.assertEqual(review("handoff", a, b, raw=[DASH, BULLET])["status"], "review")
        b["state"]["objects"]["list"]["clip"] = [0, 0, 0, 0]
        self.assertEqual(review("handoff", a, b, raw=[DASH, BULLET])["status"], "missing")

    def test_transfer_requires_all_three_frames(self):
        a, b = frame("pause"), frame("resume", BULLET)
        result = review("transfer-actions", a, b, raw=[DASH, BULLET])
        self.assertEqual(result["status"], "review")
        self.assertIsNone(result["pairs"][0]["region"])
        self.assertEqual(review("transfer-actions", a, frame("resume"),
                                allowed=[("pause", "resume")])["status"], "difference")

    def test_transfer_requires_a_reversible_row_and_button(self):
        for two in (True, False):
            result = transfers(two=two)
            self.assertEqual(result["status"], "pass")
            for pair in result["pairs"]:
                self.assertEqual(pair["region"]["row"]["restored"], 30)
                self.assertEqual(len(pair["region"]["buttons"]), 2 if two else 1)
            self.assertEqual(transfers(two=two, row=(0, 0, 0))["status"], "review")
            self.assertEqual(transfers(two=two, button=(0, 0, 1))["status"], "review")
            self.assertEqual(transfers(two=two, button=(0, 1, 1))["status"], "review")

    def test_late_pause_is_not_a_successful_resume(self):
        for two in (True, False):
            for button in ((0, 0, 1), (0, 1, 0)):
                result = transfers(two=two, row=(0, 0, 1), button=button)
                for pair in result["pairs"]:
                    self.assertEqual(pair["status"], "difference")
                    row = pair["region"]["row"]
                    self.assertEqual((row["pauseStrong"], row["resumeStrong"], row["restored"]), (0, 30, 0))

    def test_clipped_progress_only_allows_both_buttons_as_evidence(self):
        options = dict(row=(0, 0, 0), clipped=True, two=True)
        result = transfers(**options)
        self.assertEqual(result["status"], "pass")
        self.assertTrue(result["pairs"][0]["region"]["progressClipped"])
        self.assertEqual(transfers(**options, second=False)["status"], "review")
        self.assertEqual(transfers(**options, button=(0, 0, 1))["status"], "review")
        self.assertEqual(transfers(row=(0, 0, 0), clipped=True)["status"], "review")
        self.assertEqual(transfers(row=(0, 0, 1), clipped=True, two=True)["status"], "review")

    def test_transfer_missing_evidence_never_passes(self):
        for what in ("xid", "selected", "progress", "status", "disabled", "no-states", "geometry"):
            self.assertEqual(transfers(bad=what)["status"], "review", what)
        self.assertEqual(transfers(bad="digest")["status"], "missing")

    def test_overrides_cannot_relax_known_failure(self):
        pair = [("modify", "apply")]
        a, b = frame("modify"), frame("apply")
        self.assertEqual(review("other", a, b, allowed=pair)["status"], "pass")
        self.assertEqual(review("other", a, b, required=pair)["status"], "difference")
        self.assertEqual(review("settings", a, b, allowed=pair)["status"], "difference")

    def test_readonly_rejects_input(self):
        a, b = frame("select"), frame("type")
        a["state"]["objects"]["readonly"] = dict(states=["readonly"])
        b["input"]["target"] = "readonly"
        for step in (a, b):
            step["state"]["values"]["readonlyText"] = "TB"
        self.assertEqual(review("calendar", a, b)["pairs"][0]["rule"], "allowed")
        b["state"]["values"]["readonlyText"] = "z"
        self.assertEqual(review("calendar", a, b)["status"], "review")

    def test_phone_is_already_selected(self):
        a, b = frame("window-wide"), frame("phone")
        for step in (a, b):
            step["state"]["values"]["device"] = "phone"
        result = review("device-pair", a, b)
        self.assertEqual(result["status"], "review")
        self.assertIn("已选中手机", result["pairs"][0]["reason"])

    def test_small_dialog_is_already_at_requested_size(self):
        steps = frame("ready"), frame("window-small"), frame("window-wide", LARGE)
        raw = [DASH, DASH, LARGE]
        self.assertEqual(review("settings", *steps, raw=raw)["pairs"][0]["rule"], "allowed")
        self.assertEqual(review("settings", *steps, layout="modern", raw=raw)["status"], "review")
        self.assertEqual(review("settings", *steps[:2])["status"], "review")
        for kind in ("xid", "same-size", "values", "input", "page", "dispatch", "focus"):
            a, b, c = deepcopy(steps)
            if kind == "xid":
                c["xid"] += 1
            elif kind == "same-size":
                c["state"]["window"]["width"] = 14
            elif kind == "values":
                b["state"]["values"]["notify"] = False
            elif kind == "input":
                b["input"]["size"][0] -= 1
            elif kind == "page":
                a["state"]["page"] = "transfers"
            elif kind == "dispatch":
                c["input"]["dispatched"] = False
            else:
                b["state"]["focus"] = "apply"
            self.assertEqual(review("settings", a, b, c, raw=raw)["status"], "review", kind)

    def test_missing_or_damaged_original_cannot_look_like_change(self):
        for raw in (FileNotFoundError(), b"bad", BULLET):
            step = frame("filter", raw if raw == b"bad" else DASH)
            item, = review("handoff", frame("search-focus"), step, raw=[DASH, raw])["pairs"]
            self.assertEqual(item["status"], "missing")
            self.assertIsNone(item["same"])
            self.assertIn("filter", item["reason"])

    def test_missing_middle_frame_affects_both_neighbors_and_keeps_failures(self):
        steps = [frame(name) for name in ("ready", "menu", "child", "parent", "dismiss")]
        result = review("menus", *steps, raw=[DASH, FileNotFoundError(), DASH, DASH, DASH])
        self.assertEqual([p["status"] for p in result["pairs"]], ["missing", "missing", "difference", "difference"])
        self.assertEqual(result["status"], "difference")

    def test_single_frame_and_incomplete_run(self):
        self.assertEqual(review("other", frame("ready"))["status"], "pass")
        self.assertEqual(review_changes(Path("."), {"complete": False})["status"], "missing")
        self.assertEqual(review("other")["status"], "missing")
