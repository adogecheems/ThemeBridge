# SPDX-License-Identifier: GPL-3.0-or-later
"""补充清单以外的人工复核动作。只操作真实窗口，保留独立快照。"""
import time


def leading_rows(state, previous=None):
    rows = sorted((obj["rect"][1], name[4:]) for name, obj in state["objects"].items()
                  if name.startswith("row."))
    if len(rows) >= 2 and rows[0][0] < rows[1][0]:
        pair = rows[0][1], rows[1][1]
        if pair != previous:
            return pair


def probe(scenario, layout, read, record, window, button, key, wait):
    def point(name):
        now = read()
        x, y = now["objects"][name]["hit"]
        return round(now["window"]["x"] + x), round(now["window"]["y"] + y)

    def click(name):
        window.move(*point(name))
        button(1)
        time.sleep(.15)

    def drag(name, dx, dy):
        x, y = point(name)
        window.move(x, y)
        button(1, True)
        for i in range(1, 11):
            window.move(x + round(dx * i / 10), y + round(dy * i / 10))
            time.sleep(.03)
        button(1, False)
        time.sleep(.25)

    def capture(step, *names, **values):
        now = wait({"page": page, "values": values}, names)
        record("extra-" + step, now)
        return now

    def navigation(step, target, **values):
        def active(state):
            return ("focused" in state["objects"][target]["states"]
                    and "selected" in state["objects"][target]["states"])

        expect = {"page": page, "focus": target, "values": values}
        now = wait(expect, [target], condition=active)
        record("extra-" + step, now)
        window.move(*point(target))
        now = wait(expect, [target], condition=lambda s: active(s) and "hover" in s["objects"][target]["states"])
        record("extra-" + step + "-hover", now)

    page = read()["page"]
    if scenario == "handoff":
        # 继续使用原筛选。前两项在原始模型里不相邻。
        def check_row(step, target, selected):
            name = "row." + target
            state = wait({"page": page, "focus": name, "values": {"selected": selected}}, [name])
            focused = [k for k, obj in state["objects"].items()
                       if k.startswith("row.") and "focused" in obj["states"]]
            if focused != [name]:
                raise RuntimeError("没有唯一的活动传输行")
            record("extra-" + step, state)
            return state

        window.move(*point("list"))
        for _ in range(8):
            button(4)
        wait({"page": page, "values": {"scroll": 0}}, ["row.t01", "row.t03"], .25)
        click("row.t01")
        check_row("first", "t01", ["t01"])
        key(0xff54)  # Down
        check_row("down", "t03", ["t03"])
        key(0xff52)  # Up
        check_row("up", "t01", ["t01"])
        key(0xffe3, True)
        click("row.t03")
        key(0xff52)
        key(0xffe3, False)
        before = leading_rows(check_row("multi", "t01", ["t01", "t03"]))
        if before != ("t01", "t03"):
            raise RuntimeError(f"排序前的传输行不符，读到 {before}")
        click("sortName")
        # 排序前后选区相同，先等视口中实际出现新的行顺序。
        sorted_rows = wait({"page": page, "values": {"selected": ["t01", "t03"], "scroll": 0}}, ["list"],
                           condition=lambda state: leading_rows(state, before))
        first, second = leading_rows(sorted_rows)
        click("row." + first)
        active = check_row("sorted-first", first, [first])
        if leading_rows(active) != (first, second):
            raise RuntimeError("选中首行时列表顺序又发生变化")
        key(0xff54)
        check_row("sorted", second, [second])
    elif scenario == "transfer-actions":
        before = point("columnGrip")
        drag("columnGrip", 65, 0)
        if point("columnGrip")[0] <= before[0]:
            raise RuntimeError("拖动后列宽未增加")
        capture("column", "columnGrip")
        if layout == "classic":
            before = point("splitter")
            drag("splitter", 0, -65)
            if point("splitter")[1] >= before[1]:
                raise RuntimeError("分隔条没有移动")
            capture("split", "splitter")
            click("collapse")
            wait({"page": page, "absent": ["sidebar"]})
            click("collapse")
            capture("restore", "sidebar")
            click("overflow")
            capture("menu", "menu")
            key(0xff1b)
        else:
            window.resize(540, 720)
            wait({"page": page, "values": {"narrow": True}}, ["drawerButton"])
            click("drawerButton")
            capture("drawer", "drawer", "category.personal")
            key(0xff1b)
            wait({"page": page, "absent": ["drawer"]})
            click("row.t01")
            capture("details", "back", "details")
            click("back")
            capture("list", "list", selected=["t01"])
    elif scenario == "file-chooser":
        click("file.photos")
        before = {"same": "locked"}
        key(0xff54)
        navigation("list-down", "file.notes", fileSelection="notes", fileChecks=before, folder="home")
        click("grid")
        click("file.photos")
        key(0xff53 if read()["load"]["direction"] == "ltr" else 0xff51)
        navigation("grid-next", "file.notes", fileSelection="notes", fileChecks=before, folder="home")
        click("fileList")
        click("file.notes")
        key(0xffbf)  # F2
        capture("rename", "rename")
        for char in "readme":
            key(ord(char))
        key(0xff0d)
        time.sleep(.25)
        notes = next(r for r in read()["values"]["files"] if r["id"] == "notes")
        if notes["name"] != "readme":
            raise RuntimeError("行内重命名未提交")
        x, y = point("file.notes")
        tx, ty = point("file.photos")
        drag("file.notes", tx - x, ty - y)
        wait({"page": page, "absent": ["file.notes"]})
        click("file.photos")
        click("file.photos")
        capture("folder", "file.notes", folder="photos")
        click("breadcrumb")
        capture("home", "tree", folder="home")
    elif scenario == "button-states":
        for name in ("color", "font"):
            click(name + "Button")
            capture(name, name + "Dialog")
            key(0xff1b)
            wait({"page": page, "absent": [name + "Dialog"]})
        click("menuButton")
        capture("menu", "menuPopup")
        key(0xff1b)
        wait({"page": page, "absent": ["menuPopup"]})
        window.move(*point("action"))
        capture("tip", "tooltip")
    elif scenario == "settings":
        click("preferences")
        page = "preferences"
        capture("form", "path", "browse")
        click("path")
        key(0xffe3, True)
        key(ord("a"))
        key(0xffe3, False)
        key(0xff08)
        click("apply")
        capture("invalid", "invalid", draftPath="")
        click("browse")
        capture("browse", "pathDialog")
        key(0xff1b)
        wait({"page": page, "focus": "browse", "absent": ["pathDialog"]})
    elif scenario == "device-pair":
        click("device.phone")
        key(0xff54)
        navigation("tablet", "device.tablet", device="tablet", deviceStatus="paired", expanded=False)
        key(0xff52)
        navigation("phone", "device.phone", device="phone", deviceStatus="paired", expanded=False)
        click("expand")
        click("share")
        capture("sharing", "send", expanded=True, share=True)
        click("send")
        capture("sent", "send", expanded=True)
    elif scenario == "edit-draft":
        click("close")
        capture("unsaved", "discard")
        click("discard")
        page = "transfers"
        capture("discard", "list")
    else:
        raise ValueError("该场景没有额外手动操作")
