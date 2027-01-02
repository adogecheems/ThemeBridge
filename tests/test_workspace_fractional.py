# SPDX-License-Identifier: GPL-3.0-or-later
"""独立桌面、实际输出缩放、窗口定位与混合输入判定的正反例。"""
import unittest

import cairo

from tools.visual.workspace.fractional import review
from tools.visual.workspace.fractional.__main__ import cases, name


class FractionalTests(unittest.TestCase):
    def setUp(self):
        self.screen = dict(api=51, owner=4, compositor=4, monitor="Meta-0",
                           scale=1.5, output=[2160, 1440], logical=[0, 0, 1440, 960])
        self.surface = dict(buffer=[149, 70, 1142, 820], frame=[159, 80, 1122, 800],
                            content=[159, 80, 1122, 800])
        self.window = dict(width=1120, height=760, frameMargins=[11, 49, 11, 11])
        self.obj = dict(rect=[12, 101, 112, 38], icon=[32, 112, 16, 16], text=[56, 109, 30, 22])
        self.before = dict(state=dict(window=self.window, seq=2, focus="cancel", values=dict(section="general"),
                                      objects={"nav.network": self.obj}), surface=self.surface)
        self.pointer = dict(action="pointer", before=2, sent=True,
                            point=review.projected(self.before, "nav.network", self.screen))
        self.after = dict(state=dict(window=self.window, seq=3, focus="nav.network", values=dict(section="network"),
                                     objects={"nav.network": dict(self.obj, states=["selected"])}),
                          surface=self.surface, event=self.pointer)

    def test_plan_is_independent_and_complete(self):
        self.assertEqual(len(set(map(name, cases()))), 28)
        self.assertEqual(len(cases(layout="classic", scale=1.25)), 7)
        self.assertEqual(len(cases(framework="qt6")), 4)
        self.assertFalse(cases(framework="unknown"))
        self.assertFalse(cases(scale=2))

    def test_environment(self):
        env = dict(HOME="/tmp/tb-workspace-test", XDG_RUNTIME_DIR="/tmp/tb-workspace-test/run",
                   GSETTINGS_BACKEND="keyfile", DBUS_SYSTEM_BUS_ADDRESS="disabled:",
                   DBUS_SESSION_BUS_ADDRESS="unix:path=/tmp/test", XDG_SESSION_TYPE="wayland")
        review.validate_environment(env, "tb-scale")
        for key, value in (("WAYLAND_DISPLAY", "wayland-0"), ("DISPLAY", ":1"), ("WAYLAND_SOCKET", "3"),
                           ("XDG_RUNTIME_DIR", "/run/user/1000"), ("DBUS_SYSTEM_BUS_ADDRESS", "system"),
                           ("GSETTINGS_BACKEND", "dconf")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.validate_environment(dict(env, **{key: value}), "tb-scale")
        with self.assertRaises(ValueError):
            review.validate_environment(env, "host")

    def test_output_is_independent_of_buffer_scale(self):
        review.check_screen(self.screen, 1.5)
        for changes in (dict(owner=8), dict(monitor="HDMI-0"), dict(output=[1440, 960]),
                        dict(scale=2), dict(logical=[0, 0, 2160, 1440]), dict(api=50)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review.check_screen(dict(self.screen, **changes), 1.5)
        with self.assertRaises(ValueError):
            review.check_screen(self.screen, 1.25)

    def test_client_origin_includes_real_decoration(self):
        self.assertEqual(review.origin(self.window, self.surface), [160, 119])
        self.assertEqual(self.pointer["point"]["stage"], [228, 239])
        self.assertEqual(self.pointer["point"]["pixels"], [342, 358])
        with self.assertRaises(ValueError):
            review.origin(dict(self.window, frameMargins=[1, 1, 1, 1]), self.surface)
        with self.assertRaises(ValueError):
            review.origin(self.window, dict(self.surface, frame=[152, 100, 1142, 820]))

    def test_gtk_buffer_origin_includes_shadow(self):
        surface = dict(self.surface, buffer=[135, 75, 1170, 810])
        self.assertEqual(review.origin(dict(width=1170, height=810), surface), [135, 75])

    def test_clip_and_screen(self):
        for changes in (dict(hit=[2, 5]), dict(clip=[1, 1, 1, 1])):
            self.before["state"]["objects"]["nav.network"] = dict(self.obj, **changes)
            with self.assertRaises(ValueError):
                review.projected(self.before, "nav.network", self.screen)
        self.before["state"]["objects"]["nav.network"] = self.obj
        self.surface["buffer"][0] = 1410
        with self.assertRaises(ValueError):
            review.projected(self.before, "nav.network", self.screen)

    def test_new_event_and_changed_selection(self):
        review.check_action("pointer", self.after, self.before, self.screen)
        for fields in (dict(sent=False), dict(before=3), dict(point=dict(self.pointer["point"], pixels=[0, 0]))):
            with self.assertRaises(ValueError):
                review.check_action("pointer", dict(self.after, event=dict(self.pointer, **fields)),
                                    self.before, self.screen)
        for fields in (dict(seq=2), dict(focus="cancel"), dict(values=dict(section="general"))):
            with self.assertRaises(ValueError):
                review.check_action("pointer", dict(self.after, state=dict(self.after["state"], **fields)),
                                    self.before, self.screen)

    def test_dialog_requires_real_launch_from_transfers(self):
        start = dict(state=dict(window=self.window, seq=1, page="transfers", objects={"preferences": self.obj}),
                     surface=self.surface, event=None)
        review.check_action("workspace", start, None, self.screen)
        step = dict(self.before, state=dict(self.before["state"], page="preferences"),
                    event=dict(action="ready", sent=True, before=1,
                               point=review.projected(start, "preferences", self.screen)))
        review.check_action("ready", step, start, self.screen)
        step["event"]["point"]["target"] = "nav.network"
        with self.assertRaises(ValueError):
            review.check_action("ready", step, start, self.screen)

    def test_keyboard_needs_real_destination(self):
        step = dict(state=dict(seq=4, focus="notify", values=dict(section="network")),
                    event=dict(action="keyboard", key="Tab", before=3, sent=True))
        review.check_action("keyboard", step, self.after, self.screen)
        step["state"]["focus"] = "apply"
        with self.assertRaises(ValueError):
            review.check_action("keyboard", step, self.after, self.screen)

    def test_geometry_preserves_measured_values_and_unknown_baseline(self):
        self.before["state"]["objects"]["stacked.general"] = dict(
            rect=[50, 25, 50, 70], icon=[68, 32, 16, 16], text=[60, 52, 30, 22], baseline=69.5)
        layout = review.geometry(self.before)
        self.assertEqual(layout["nav.network"]["gap"], 8)
        self.assertIsNone(layout["nav.network"]["baseline"])
        self.assertEqual(layout["stacked.general"]["gap"], 4)
        self.assertEqual(layout["stacked.general"]["baseline"], 69.5)

    def test_changes_outside_target_are_insufficient(self):
        a, b = (cairo.ImageSurface(cairo.FORMAT_RGB24, 100, 100) for _ in range(2))
        context = cairo.Context(b)
        self.after["origin"] = [5, 5]
        self.after["state"]["objects"]["nav.network"]["rect"] = [10, 10, 20, 20]
        context.rectangle(0, 0, 12, 12)
        context.fill()
        self.assertFalse(review.changed(a, b, self.after, 1.25))
        context.rectangle(24, 24, 12, 12)
        context.fill()
        self.assertTrue(review.changed(a, b, self.after, 1.25))
        self.after["origin"] = [80, 80]
        with self.assertRaises(ValueError):
            review.changed(a, b, self.after, 1.25)


if __name__ == "__main__":
    unittest.main()
