# SPDX-License-Identifier: GPL-3.0-or-later
"""在手工构造的整屏 PNG 上核对判据。真正的应用身份另查客体串口。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import cairo

from tools.desktop_session.app_display import interact
from tools.desktop_session.app_images import measure, ready_for_input
from tools.desktop_session.app_review import verify_apps
from tools.desktop_session.protocol import digest


def window(app="kdeconnect-app", phase="soft", entry="menu"):
    index = {"before": 0, "soft": 1, "enhanced": 1, "standard": 1, "user-harbor-dawn": 1, "restored": 2}[phase]
    name = f"{index:02}-{phase}-{app}-{entry}-"
    bounds = {"kdeconnect-app": [144, 36, 992, 760], "nautilus": [195, 141, 890, 550],
              "qbittorrent": [182, 115, 916, 603]}
    return dict(account="fresh", application=app, phase=phase, entry=entry, frame=bounds[app],
                style=phase if index == 1 else None, image=name + "main.png", active=name + "active.png")


class Sample:
    def __init__(self, bounds):
        self.screen = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 800)
        self.cr = cairo.Context(self.screen)
        self.cr.translate(*bounds[:2])

    def fill(self, x, y, width, height, rgb):
        self.cr.set_source_rgb(*[(rgb >> shift & 255) / 255 for shift in (16, 8, 0)])
        self.cr.rectangle(x, y, width, height)
        self.cr.fill()

    def text(self, x, y, width, text):
        cr = self.cr
        cr.save()
        cr.set_source_rgb(.15, .15, .15)
        cr.set_font_size(15)
        cr.move_to(0, 0)
        cr.text_path(text)
        outline = cr.copy_path()
        x1, _, x2, _ = cr.path_extents()
        cr.new_path()
        cr.translate(x, y)
        cr.scale(width / (x2 - x1), 1)
        cr.translate(-x1, 0)
        cr.append_path(outline)
        cr.fill()
        cr.restore()

    def devices(self, style, hover):
        side, bar, background, card, over = {
            "soft": (0xeae4e9, 0xf9f4f7, 0xfaf7fa, 0xfffefe, 0xf0eff0),
            "enhanced": (0xe7d2de, 0xf5e5ed, 0xf8f1f6, 0xfef9fb, 0xf9e7ee),
            "standard": (0xebebed, 0xfafafb, 0xfafafb, 0xffffff, 0xf8f8f9),
            "user-harbor-dawn": (0xe6f1f9, 0xe6f1f9, 0xe6f1f9, 0xf6fbff, 0xeff4f9),
            None: (0xeff0f1, 0xdee0e2, 0xf7f7f8, 0xffffff, 0xeff0f0),
        }[style]
        self.fill(0, 0, 992, 760, background)
        self.fill(0, 39, 289, 721, side)
        self.fill(289, 39, 703, 45, bar)
        self.fill(370, 280, 536, 44, over if hover else card)
        self.fill(370, 324, 536, 44, card)
        self.text(453, 24, 108, "KDE Connect")
        self.text(62, 300, 166, "No devices found")
        self.text(549, 193, 181, "No Device Selected")
        self.text(376, 274, 192, "KDE Connect Android App")
        self.text(386, 307, 51, "F-Droid")
        self.text(386, 351, 69, "Play Store")

    def transfers(self, hover):
        self.fill(0, 0, 916, 603, 0xfffcfd)
        self.fill(8, 130, 180, 437, 0xeae4e9)
        self.fill(1, 39, 914, 83, 0xf9f4f7)
        self.text(308, 26, 321, "qBittorrent Enhanced Edition v5.3.1.10")
        self.text(14, 64, 324, "File    Edit    View    Tools    Plugins    Help")
        if hover:
            self.fill(7, 83, 34, 34, 0xeae6ea)
        self.fill(16, 93, 14, 14, 0x2e2e32)
        self.text(220, 157, 626, "Name       Size      Progress      Status      Seeds      Peers      Download")
        self.text(223, 557, 514, "General       Trackers      Peers      HTTP Sources      Content")

    def files(self, hover):
        self.fill(0, 0, 890, 550, 0xfffcfd)
        self.fill(0, 0, 180, 550, 0xeae4e9)
        self.text(74, 28, 32, "Files")
        self.text(377, 28, 53, "archive")
        for i in range(7):
            if i < 3 and hover:
                self.fill(204, 92 + i * 52, 661, 44, 0xf8e2ec if i < 2 else 0xf1eeef)
            self.text(249, 120 + i * 52, 83, f"{i} sample.txt")


class ImageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)

    def images(self, row, edit=None):
        for key in ("image", "active"):
            sample = Sample(row["frame"])
            if row["application"] == "qbittorrent":
                sample.transfers(key == "active")
            elif row["application"] == "nautilus":
                sample.files(key == "active")
            else:
                sample.devices(row["style"], key == "active")
            if edit:
                edit(sample, key)
            sample.screen.write_to_png(str(self.dest / row[key]))

    def expect(self, row, verdict, baseline=None):
        result = measure(self.dest, row, baseline)
        self.assertEqual(result["verdict"], verdict, result["measured"].get("reason"))
        if verdict in ("conflict", "pending"):
            self.assertTrue(result["measured"]["reason"])
        return result["measured"]

    def paired(self, entry, dx, *, edit=None, panel=None, app="kdeconnect-app"):
        row = window(app, entry=entry)
        device = app == "kdeconnect-app"
        x, y, width, text = ((453, 24, 108, "KDE Connect") if device else
                            (308, 26, 321, "qBittorrent Enhanced Edition v5.3.1.10"))
        number = 1 if entry == "menu" else 2
        view = dict(appId=("org.kde.kdeconnect.app" if device else "org.qbittorrent.qBittorrent") + ".desktop",
                    title=text, frame=row["frame"], pid=20 + number, sequence=number, focused=True, hidden=False,
                    overview=False, client=0, windows=[[number, text]])
        row.update(pid=view["pid"], before=view, middle=dict(view), after=dict(view), ticks=10 * number,
                   start=number * 1000, exited=number * 1000 + 900, issues=[], manager="manager", session="5")

        def decorate(s, key):
            w = row["frame"][2]
            s.fill(0, 6 - row["frame"][1], 80, 10, 0xffffff if (panel or number) == 2 else 0x444444)
            s.fill(0, 0, w, 39, 0xffffff)
            s.text(x + dx, y, width, text)
            for j in range(8):
                for i in range(8):
                    if abs(i - j) <= 1 or abs(i + j - 7) <= 1:
                        s.fill(w - 28 + i, j + 16, 1, 1, 0x222222)
            if edit:
                edit(s, key)

        self.images(row, decorate)
        return row

    def test_pair_confirms_theme_but_retains_failed_geometry_and_old_verdict(self):
        for app in ("kdeconnect-app", "qbittorrent"):
            with self.subTest(app=app):
                shifted = self.paired("menu", 8, app=app)
                other = self.paired("terminal", 0, app=app)
                old = self.expect(shifted, "pending")
                self.expect(other, "effective")
                result = measure(self.dest, shifted, None, reference=other)
                self.assertEqual(result["verdict"], "effective", result)
                geometry = result["measured"]["geometry"]
                self.assertFalse(geometry["passed"])
                self.assertGreater(geometry["offset"], 14)
                self.assertEqual(geometry["limit"], 14)
                self.assertEqual(geometry["reason"], old["reason"])
                self.assertEqual(geometry["singleVerdict"], "pending")
                self.assertEqual(geometry["main"]["dx"], 8)
                self.assertEqual(geometry["active"]["dx"], 8)

    def test_pair_needs_independent_foreground_and_same_account_stage_and_frame(self):
        row, peer = self.paired("menu", 8), self.paired("terminal", 0)
        for change in (dict(account="existing"), dict(phase="enhanced"), dict(style="enhanced"),
                       dict(entry="menu"), dict(session="6"), dict(manager="other"),
                       dict(frame=[143, 36, 992, 760]), dict(pid=row["pid"]), dict(ticks=row["ticks"]),
                       dict(start=row["exited"]), dict(issues=["environment"]),
                       dict(before=dict(peer["before"], sequence=row["before"]["sequence"])),
                       dict(middle=dict(peer["middle"], focused=False)), dict(after=dict(peer["after"], hidden=True)),
                       dict(after=dict(peer["after"], title="wrong"))):
            with self.subTest(change=change):
                result = measure(self.dest, row, None, reference=dict(peer, **change))
                self.assertEqual(result["verdict"], "pending")

    def test_single_frame_limit_remains_fourteen_even_for_managed_windows(self):
        for dx, verdict in ((3, "effective"), (4, "pending"), (-25, "effective"), (-26, "pending")):
            with self.subTest(dx=dx):
                self.expect(self.paired("menu", dx), verdict)

    def test_pair_rejects_pending_reference_wrong_content_stale_frame_or_feedback(self):
        row = self.paired("menu", 8)
        for options in (dict(dx=8), dict(dx=0, panel=1),
                        dict(dx=0, edit=lambda s, _: s.fill(955, 5, 36, 31, 0xffffff)),
                        dict(dx=0, edit=lambda s, _: s.fill(485, 17, 1, 2, 0xfcfeff)),
                        dict(dx=0, edit=lambda s, _: s.fill(682, 148, 16, 8, 0x555555)),
                        dict(dx=0, edit=lambda s, _: s.fill(622, 236, 2, 2, 0xfaf7f9)),
                        dict(dx=0, edit=lambda s, key: s.fill(370, 280, 536, 44, 0xfffefe)),
                        dict(dx=0, edit=lambda s, _: s.fill(0, 330, 289, 401, 0xebebed))):
            with self.subTest(options=options):
                peer = self.paired("terminal", **options)
                result = measure(self.dest, row, None, reference=peer)
                self.assertEqual(result["verdict"], "pending", result)

    def test_pair_rejects_shifted_image_with_changed_decoration_content_or_hover(self):
        other = self.paired("terminal", 0)
        for rect in ((956, 5, 35, 31, 0xffffff), (439, 212, 11, 9, 0x454546),
                     (465, 13, 4, 6, 0xffffff), (370, 280, 536, 44, 0xfffefe)):
            with self.subTest(rect=rect):
                row = self.paired("menu", 8, edit=lambda s, key: s.fill(*rect) if key == "active" else None)
                self.assertEqual(measure(self.dest, row, None, reference=other)["verdict"], "pending")

    def test_joint_review_rejects_duplicates_even_after_resigning_both_frames(self):
        for copied in (False, True):
            with self.subTest(copied=copied):
                row, peer = self.paired("menu", 8), self.paired("terminal", 0)
                if copied:
                    for key in ("image", "active"):
                        (self.dest / row[key]).write_bytes((self.dest / peer[key]).read_bytes())
                images = {w[k]: digest(self.dest / w[k]) for w in (row, peer) for k in ("image", "active")}
                plan = dict(mode="apps", foreground=5, activationReview=True)
                with patch("tools.desktop_session.app_review.raw_windows", return_value=([], images, [row, peer], [])):
                    if copied:
                        with self.assertRaisesRegex(ValueError, "实际入口"):
                            verify_apps(self.dest, plan, [dict(source={})])
                        self.assertIn("reused-frame", row["issues"])
                    else:
                        result = verify_apps(self.dest, plan, [dict(source={})])
                        self.assertEqual(result["status"], "captured")
                        self.assertFalse(row["measured"]["geometry"]["passed"])

    def test_four_device_variants_and_native(self):
        for phase in ("before", "soft", "enhanced", "standard", "user-harbor-dawn"):
            row = window(phase=phase)
            self.images(row)
            result = self.expect(row, "baseline" if phase == "before" else "effective")
            self.assertEqual(result["observed"], row["style"] or "native")

    def test_restore_requires_valid_matching_baseline(self):
        row = window(phase="before")
        self.images(row)
        initial = self.expect(row, "baseline")
        row = window(phase="restored")
        self.images(row)
        self.expect(row, "restored", initial)
        for bad in (None, {}, dict(initial, entry="terminal"), dict(initial, account="existing"),
                    dict(initial, feedback=False), dict(initial, reason="遮挡"), dict(initial, phase="restored")):
            with self.subTest(bad=bad):
                self.expect(row, "pending", bad)
        self.expect(row, "conflict", dict(initial, active=dict(initial["active"], card=0xffffff)))
        moved = initial["labels"]["store"].copy()
        moved[0] += 12
        self.expect(row, "conflict", dict(initial, labels=dict(initial["labels"], store=moved)))

    def test_variant_substituted_and_hash_list_rewritten(self):
        row = window()
        self.images(dict(row, style="enhanced"))
        hashes = {row[k]: digest(self.dest / row[k]) for k in ("image", "active")}
        (self.dest / "images.json").write_text(json.dumps(hashes))
        self.assertEqual(self.expect(dict(row, verdict="effective", measured={"observed": "soft"}),
                                     "conflict")["observed"], "enhanced")

    def test_wrong_application_even_with_expected_filenames(self):
        row = window()
        self.images(dict(window("nautilus"), image=row["image"], active=row["active"]))
        self.expect(row, "pending")

    def test_desktop_blank_or_obscured_in_either_image(self):
        for rect in ((0, 0, 992, 760, 0xffffff), (0, 0, 992, 760, 0x1a2074),
                     (395, 0, 231, 34, 0xffffff), (361, 280, 212, 48, 0xffffff),
                     (643, 420, 187, 74, 0x262626)):
            with self.subTest(rect=rect):
                row = window()
                self.images(row, lambda sample, key: sample.fill(*rect) if key == "active" else None)
                self.expect(row, "pending")

    def test_no_hover_or_hover_in_unrelated_area(self):
        row = window()
        self.images(row)
        (self.dest / row["active"]).write_bytes((self.dest / row["image"]).read_bytes())
        self.expect(row, "pending")
        self.images(row, lambda s, key: s.fill(15, 180, 190, 40, 0xffffff) if key == "active" else None)
        self.expect(row, "pending")

    def test_pressed_or_wrong_variant_color_cannot_replace_hover(self):
        row = window()
        for color in (0xfaebf1, 0xf9e7ee):
            with self.subTest(rgb=color):
                self.images(row, lambda s, key: s.fill(470, 280, 435, 44, color) if key == "active" else None)
                self.assertFalse(self.expect(row, "pending")["feedback"])

    def test_sidebar_must_also_match_below_content(self):
        row = window()
        self.images(row, lambda s, _: s.fill(0, 330, 289, 406, 0xebebed))
        self.expect(row, "conflict")

    def test_selection_and_hover_in_archive(self):
        row = window("nautilus", entry="dbus")
        self.images(row)
        self.expect(row, "effective")
        for i in range(3):
            with self.subTest(row=i):
                self.images(row, lambda s, _: s.fill(348, 96 + i * 52, 274, 41, 0xfffcfd))
                self.expect(row, "pending")

    def test_light_overlay_in_both_images_outside_sampling_points(self):
        row = window()
        self.images(row, lambda s, _: s.fill(641, 104, 56, 65, 0xf4f4f4))
        self.expect(row, "pending")

    def test_downloads_toolbar_and_feedback(self):
        row = window("qbittorrent")
        self.images(row)
        self.expect(row, "effective")
        self.images(row, lambda s, _: s.fill(7, 88, 28, 25, 0xf9f4f7))
        self.expect(row, "pending")

    def test_file_dialog_cannot_be_main_or_similar_width_title(self):
        row = window("qbittorrent", entry="file")
        self.images(row)
        self.expect(row, "pending")
        row.update(dialog=row["image"].replace("-main.", "-dialog."), dialogFrame=[189, 56, 902, 720])
        path = self.dest / row["dialog"]
        path.write_bytes((self.dest / row["image"]).read_bytes())
        self.expect(row, "pending")
        dialog = Sample(row["dialogFrame"])
        dialog.fill(0, 0, 902, 720, 0xfffcfd)
        dialog.text(426, 25, 72, "Text.pdf")
        dialog.screen.write_to_png(str(path))
        result = self.expect(row, "pending")
        self.assertIn("标题字形", result["reason"])

    def test_foreground_metadata_must_match_all_views(self):
        row = window()
        self.images(row)
        view = dict(appId="org.kde.kdeconnect.app.desktop", title="KDE Connect", frame=row["frame"])
        row.update(before=view, middle=view, after=view)
        self.expect(row, "effective")
        for key in ("before", "middle", "after"):
            with self.subTest(key=key):
                self.expect(dict(row, **{key: dict(view, title="Another app")}), "pending")

    def test_transfer_title_must_match_the_same_version_in_all_views(self):
        row = window("qbittorrent")
        self.images(row)
        title = "qBittorrent Enhanced Edition v5.3.2.10"
        view = dict(appId="org.qbittorrent.qBittorrent.desktop", title=title, frame=row["frame"])
        row.update(before=view, middle=view, after=view)
        self.expect(row, "effective")
        for value in ("qBittorrent", "Test.pdf", title + " settings", title[:-3], title.replace(".", "x"), None):
            with self.subTest(title=value):
                other = dict(view, title=value)
                self.expect(dict(row, before=other, middle=other, after=other), "pending")
        for key in ("before", "middle", "after"):
            with self.subTest(key=key):
                other = dict(view, title="qBittorrent Enhanced Edition v5.3.1.10")
                self.expect(dict(row, **{key: other}), "pending")

    def test_one_collection_cannot_mix_two_transfer_versions(self):
        first = self.paired("menu", 0, app="qbittorrent")
        second = self.paired("terminal", 0, app="qbittorrent")
        for key in ("before", "middle", "after"):
            second[key]["title"] = "qBittorrent Enhanced Edition v5.3.2.10"
        with patch("tools.desktop_session.app_review.raw_windows", return_value=([], {}, [first, second], [])):
            with self.assertRaisesRegex(ValueError, "版本标题"):
                verify_apps(self.dest, dict(mode="apps", foreground=5, activationReview=True), [dict(source={})])

    def test_seven_files_and_correct_directory_required(self):
        row = window("nautilus", entry="file")
        for rect in ((365, 1, 121, 35), (241, 405, 137, 48)):
            with self.subTest(rect=rect):
                self.images(row, lambda s, _: s.fill(*rect, 0xffffff))
                self.expect(row, "pending")

    def test_input_is_bound_to_phase_entry_and_bounds(self):
        row = window()
        self.images(row)
        for change in (dict(active=row["image"]), dict(phase="enhanced"), dict(style=None), dict(application=[]),
                       dict(entry="file"), dict(account="existing"), dict(frame=[1, 2, 3, 4]),
                       dict(frame=[144, 36, 992, 767]), dict(frame=[144.5, 36, 992, 760]),
                       dict(dialog=row["image"]), dict(image="../missing.png")):
            with self.subTest(change=change):
                self.expect(dict(row, **change), "pending")

    def test_wait_for_content_is_independent_of_theme_and_feedback(self):
        row = window("nautilus")
        path = self.dest / row["image"]
        self.assertFalse(ready_for_input(path, "nautilus", row["frame"]))
        self.images(row)
        self.assertTrue(ready_for_input(path, "nautilus", row["frame"]))
        self.assertFalse(ready_for_input(path, "unknown", row["frame"]))
        self.images(row, lambda s, _: s.fill(201, 93, 544, 410, 0xffffff))
        self.assertFalse(ready_for_input(path, "nautilus", row["frame"]))
        row = window()
        self.images(row, lambda s, _: s.fill(0, 330, 289, 406, 0xffffff))
        self.assertTrue(ready_for_input(self.dest / row["image"], row["application"], row["frame"]))
        self.expect(row, "conflict")

    def test_notification_covering_only_the_title_delays_both_shots(self):
        row = window("qbittorrent", entry="terminal")
        display = Mock(dest=self.dest)
        data = dict(application=row["application"], entry=row["entry"], phase=row["phase"],
                    view=dict(frame=row["frame"]))
        for operation, key in (("main", "image"), ("active", "active")):
            with self.subTest(operation=operation):
                path = self.dest / row[key]
                calls = []

                def shot(index, action):
                    self.assertFalse(path.exists())
                    sample = Sample(row["frame"])
                    sample.transfers(operation == "active")
                    if not calls:
                        sample.fill(201, 0, 513, 23, 0x54545b)
                    sample.screen.write_to_png(str(path))
                    calls.append(digest(path))
                    return dict(name=path.name, sha256=calls[-1])

                display.shot.side_effect = shot
                action = path.stem.removeprefix("01-")
                with patch("tools.desktop_session.app_display.time.sleep"):
                    captured, = interact(display, 1, action, dict(data, operation=operation))
                self.assertEqual(len(calls), 2)
                self.assertEqual(captured["sha256"], digest(path))
                suffix = "loading" if operation == "main" else "wait"
                rejected = path.with_name(f"{path.stem}-{suffix}-0.png")
                self.assertEqual(digest(rejected), calls[0])
                self.assertFalse(ready_for_input(rejected, row["application"], row["frame"]))
                self.assertTrue(ready_for_input(path, row["application"], row["frame"]))
        self.expect(row, "effective")

    def test_title_strokes_at_five_pixel_intervals_are_not_a_banner(self):
        row = window("qbittorrent", entry="terminal")

        def strokes(sample, key):
            for x in range(400, 460, 5):
                sample.fill(x, 18, 1, 1, 0x212121)

        self.images(row, strokes)
        self.assertTrue(ready_for_input(self.dest / row["image"], row["application"], row["frame"]))

    def test_persistent_banner_keeps_the_last_hover_unverified(self):
        row = window("qbittorrent", entry="terminal")
        self.images(row, lambda s, key: s.fill(201, 0, 513, 23, 0x54545b) if key == "active" else None)
        path = self.dest / row["active"]
        raw = path.read_bytes()
        path.unlink()

        def shot(index, action):
            path.write_bytes(raw)
            return dict(name=path.name, sha256=digest(path))

        display = Mock(dest=self.dest)
        display.shot.side_effect = shot
        with patch("tools.desktop_session.app_display.time.sleep"):
            interact(display, 1, path.stem.removeprefix("01-"), dict(application="qbittorrent",
                     phase="soft", entry="terminal", operation="active", view=dict(frame=row["frame"])))
        self.assertEqual(display.shot.call_count, 5)
        self.assertEqual(len(list(self.dest.glob("*-wait-*.png"))), 4)
        self.expect(row, "pending")

    def test_symbolic_link_and_truncated_png_rejected(self):
        row = window()
        self.images(row)
        path = self.dest / row["active"]
        source = path.rename(self.dest / "source.png")
        path.symlink_to(source)
        self.expect(row, "pending")
        path.unlink()
        path.write_bytes(source.read_bytes()[:-5])
        self.expect(row, "pending")
        raw = source.read_bytes()
        path.write_bytes(raw[:33] + b"corrupt" + raw[-12:])
        self.expect(row, "pending")

    def test_missing_broken_and_wrong_size_are_inconclusive(self):
        row = window()
        self.images(row)
        active = self.dest / row["active"]
        active.unlink()
        self.expect(row, "pending")
        active.write_bytes(b"broken")
        self.expect(row, "pending")
        cairo.ImageSurface(cairo.FORMAT_RGB24, 640, 400).write_to_png(str(active))
        self.expect(row, "pending")
