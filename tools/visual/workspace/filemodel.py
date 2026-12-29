# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK 文件页的勾选传播、原生选区和滚动状态。"""


class FileListing:
    listing = None
    dragging = ""

    def observe_drag(self, source, key):
        source.connect("drag-begin", lambda *_: setattr(self, "dragging", key))
        source.connect("drag-end", lambda *_: setattr(self, "dragging", ""))

    def children(self, folder):
        return (row for row in self.files.values() if row["parent"] == folder)

    def check_states(self):
        """未勾选、部分勾选、全部勾选分别为 0、1、2。空目录保留自身状态。"""
        states = {}

        def visit(key):
            children = [visit(item["id"]) for item in self.children(key)]
            if children:
                state = children[0] if len(set(children)) == 1 else 1
            else:
                state = 2 if key != "home" and self.files[key]["checked"] else 0
            states[key] = state
            return state

        visit("home")
        return states

    def toggle_branch(self, key):
        checked = self.check_states()[key] != 2

        def update(parent):
            if parent != "home":
                self.files[parent]["checked"] = checked
            for row in self.children(parent):
                update(row["id"])

        update(key)

    def selected_file(self):
        if not self.listing:
            return ""
        rows = (self.listing.get_selected_children() if hasattr(self.listing, "get_selected_children")
                else self.listing.get_selected_rows())
        return rows[0].file_id if rows else ""

    def restore_selection(self, browser, selected):
        self.listing = browser
        row = self.widgets.get("file." + selected)
        if row:
            if self.view == "grid":
                browser.select_child(row)
            else:
                browser.select_row(row)

    def file_values(self):
        states = self.check_states()
        result = dict(folder=self.folder, fileDragging=self.dragging, fileSelection=self.selected_file(), fileChecks=states,
                      fileNames={key: item["name"] for key, item in self.files.items()},
                      fileParents={key: item["parent"] for key, item in self.files.items()},
                      checked=[key for key in self.files if states[key] == 2])
        adjustment = self.browser.get_vadjustment()
        span = adjustment.get_upper() - adjustment.get_lower() - adjustment.get_page_size()
        result["fileScroll"] = (adjustment.get_value() - adjustment.get_lower()) / span if span > 0 else 0
        bar = self.browser.get_vscrollbar()
        if span > 0 and bar.get_mapped():
            # GTK 3 直接继承 GtkRange，GTK 4 用内部 GtkRange 提供实际滑块坐标。
            track = bar if hasattr(bar, "get_slider_range") else bar.get_first_child()
            if track and hasattr(track, "get_slider_range") and track.get_allocated_height() > 0:
                start, end = track.get_slider_range()
                result["fileThumb"] = (start + end) / (2 * track.get_allocated_height())
        return result
