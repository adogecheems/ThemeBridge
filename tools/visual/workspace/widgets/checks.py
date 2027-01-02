# SPDX-License-Identifier: GPL-3.0-or-later
"""补充清单中的人工操作。事件来自 XTest，读数来自控件快照。"""
import time


def verify_extra(driver, scenario, layout):
    def click(target, action="click"):
        driver.send(driver.read(), {"action": action, "target": target})
        time.sleep(.12)

    def drag(target, dx=0, dy=0, dest=None):
        state = driver.read()
        driver.move_to(state, target)
        x, y = driver.point(state, target)
        if dest:
            tx, ty = driver.point(state, dest)
            dx, dy = tx - x, ty - y
        else:
            dx *= driver.scale
            dy *= driver.scale
        driver.button(True)
        for step in range(1, 9):
            driver.input.XTestFakeMotionEvent(driver.display, 0, x + dx * step // 8, y + dy * step // 8, 0)
            driver.x.XSync(driver.display, False)
            time.sleep(.04)
        driver.button(False)
        time.sleep(.1)

    def open_close(opener, dialog):
        click(opener)
        driver.until(lambda s: dialog in s["objects"], dialog)
        driver.key("Escape")
        driver.until(lambda s: dialog not in s["objects"] and s["active"] and opener in s["objects"], opener)

    def replace_text(text):
        driver.key("Control_L", True)
        driver.key("a")
        driver.key("Control_L", False)
        driver.key("BackSpace")
        for key in text:
            driver.key(key)

    if scenario == "transfer-actions":
        width = driver.read()["values"]["nameWidth"]
        drag("columnGrip", dx=-50)
        driver.until(lambda s: s["values"]["nameWidth"] < width, "拖动列宽")
        click("sortName")
        driver.until(lambda s: s["values"]["sortColumn"] == 0, "表头排序")
        if layout == "classic":
            start = driver.read()["objects"]["splitter"]["rect"][1]
            drag("splitter", dy=-40)
            driver.until(lambda s: s["objects"]["splitter"]["rect"][1] < start, "移动分隔条")
            click("collapse")
            driver.until(lambda s: "sidebar" not in s["objects"], "折叠")
            click("collapse")
            driver.until(lambda s: "sidebar" in s["objects"], "展开")
            open_close("overflow", "menu")
        else:
            driver.send(driver.read(), {"action": "resize", "size": "small"})
            driver.until(lambda s: "drawerButton" in s["objects"], "切换到抽屉")
            open_close("drawerButton", "drawer")
            visible = next(k for k in driver.read()["objects"] if k.startswith("row."))
            click(visible, "double-click")
            driver.until(lambda s: "back" in s["objects"] and "details" in s["objects"], "进入详情")
            click("back")
            driver.until(lambda s: "list" in s["objects"], "返回列表")
    if scenario == "file-chooser":
        click("file.notes")
        driver.key("F2")
        driver.until(lambda s: "rename" in s["objects"], "编辑文件名")
        replace_text("copy")
        driver.key("Return")
        driver.until(lambda s: s["values"]["names"]["notes"] == "copy", "保存新文件名")
        drag("file.notes", dest="file.photos")
        driver.until(lambda s: s["values"]["parents"]["notes"] == "photos", "拖动到目录")
        click("file.photos", "double-click")
        driver.until(lambda s: "file.notes" in s["objects"] and s["values"]["folder"] == "photos", "进入目录")
        click("breadcrumb")
        driver.until(lambda s: s["values"]["folder"] == "home", "面包屑返回")
    if scenario == "settings":
        click("preferences")
        driver.until(lambda s: "path" in s["objects"], "重新打开设置")
        click("path")
        replace_text("")
        click("apply")
        driver.until(lambda s: "invalid" in s["objects"] and s["focus"] == "path", "空路径校验")
        replace_text("downloads")
        click("apply")
        driver.until(lambda s: s["page"] == "transfers", "修复路径后提交")
        # 在尚未提交的表单上重放协议菜单的八次 Tab，首次 Escape 只能关闭菜单。
        click("preferences")
        original = driver.until(lambda s: s["active"] and s["focus"] == "cancel", "重新打开设置")
        saved = original["values"]["draftNotify"]
        click("notify")
        owner = driver.until(lambda s: s["values"]["draftNotify"] != saved, "修改通知草稿")
        draft = {k: v for k, v in owner["values"].items() if k.startswith("draft")}
        click("protocol")
        driver.until(lambda s: s["active"] and "protocolMenu" in s["objects"], "展开协议列表")
        for _ in range(8):
            driver.tab()
            time.sleep(.12)
            driver.until(lambda s: s["active"] and "protocolMenu" in s["objects"], "遍历后仍显示协议列表")
        driver.key("Escape")
        driver.until(lambda s: s["active"] and s["page"] == "preferences" and s["focus"] == "protocol"
                     and s["window"]["xid"] == owner["window"]["xid"] and "protocolMenu" not in s["objects"]
                     and all(s["values"].get(k) == v for k, v in draft.items()), "关闭协议列表并保留设置草稿")
        driver.key("Escape")
        driver.until(lambda s: s["active"] and s["page"] == "transfers" and s["focus"] == "preferences"
                     and s["values"]["notify"] == saved and s["values"]["draftNotify"] == saved,
                     "再次取消设置并回焦入口")
    if scenario == "edit-draft":
        click("find")
        replace_text("draft")
        click("replacement")
        replace_text("notes")
        click("replace")
        driver.until(lambda s: "draft" not in s["values"]["text"] and "notes" in s["values"]["text"], "查找替换")
        click("close")
        driver.until(lambda s: "discard" in s["objects"], "未保存提示")
        click("discard")
        driver.until(lambda s: s["page"] == "transfers", "放弃修改")
    if scenario == "button-states":
        click("linkedRight")
        driver.until(lambda s: s["values"]["linked"] == "right", "切换连体按钮")
        open_close("colorButton", "colorDialog")
        open_close("fontButton", "fontDialog")
        open_close("menuButton", "menuPopup")
