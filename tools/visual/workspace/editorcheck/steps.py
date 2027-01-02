# SPDX-License-Identifier: GPL-3.0-or-later
"""给回放端的独立断言。样例只读取共享初值。"""
from ..spec.validate import require


def complete_preedit(value):
    # 控件中有的显示首选转换，有的显示完整音节。只核对固定输入 nihao。
    return value in ("你好", "nihao", "ni hao", "ni'hao")


def scenario(data, options):
    original = data["editor"]["text"]
    files = {item["id"]: item["name"] for item in data["files"]}
    draft = "draft" + original
    term, replacement = "for", "sync"
    start = draft.index(term)
    changed = draft.replace(term, replacement, 1)
    steps = []

    def step(name, action, target=None, *, page="editor", focus=None, sample=(), absent=(), **values):
        expect = dict(page=page, values=values, absent=list(absent))
        if focus:
            expect["focus"] = focus
        if "selection" in values and values["selection"][0] != values["selection"][1]:
            expect["states"] = {"body": ["selection"]}
        item = dict(id=name, action=action, expect=expect, sample=list(sample))
        if target:
            item["target"] = target
        steps.append(item)
        return item

    def focus_start(prefix):
        step(prefix+"focus", "click", "body", focus="body", sample=["body"])
        step(prefix+"start", "chord", "body", focus="body", selection=[0, 0])["keys"] = ["Control_L", "Home"]

    def typing(name, target, literal, **values):
        step(name, "type", target, focus=target, **values)["text"] = literal

    initial = dict(mode="text", text=original, dirty=False, composing=False)
    if options["check"] == "rename":
        # 先创建编辑器，再从文件页改名，避免只核对第一次构造时的显示值。
        step("files", "navigate", "files", page="files", sample=["file.notes"])
        step("choose-note", "click", "file.notes", page="files", focus="file.notes")
        step("edit-name", "key", "file.notes", page="files", focus="rename", sample=["rename"])["key"] = "F2"
        step("select-name", "chord", "rename", page="files", focus="rename")["keys"] = ["Control_L", "a"]
        step("write-name", "type", "rename", page="files", focus="rename")["text"] = "draft"
        step("commit-name", "key", "rename", page="files", absent=["rename"], sample=["file.notes"])["key"] = "Return"
        step("return-editor", "navigate", "editor", sample=["body"], **initial)
        files["notes"] = "draft"
    if options["check"] != "ime":
        focus_start("")
        typing("draft", "body", "draft", dirty=True, text=draft, selection=[5, 5], composing=False)
        selected = dict(dirty=True, mode="text", text=draft, selection=[0, 5])
        step("select", "chord", "body", focus="body", sample=["body"], **selected)["keys"] = ["Shift_L", "Home"]
        for size in ("small", "wide"):
            step(size, "resize", sample=["body"], narrow=size == "small", **selected)["size"] = size
        step("away", "navigate", "controls", page="controls", sample=["action"])
        step("back", "navigate", "editor", sample=["body"], **selected)
        for name, target, zoom in (("image", "image", 100), ("larger", "zoomIn", 125), ("restore", "zoomOut", 100)):
            step(name, "click", target, mode="image", zoom=zoom, sample=["preview"], dirty=True, text=draft,
                 previewCaption=f'{files["lake"]}  {zoom}%')
        step("document", "click", "document", mode="document", sample=["paper"], dirty=True, text=draft,
             paperText=data["editor"]["paper"])
        step("text", "click", "text", sample=["body"], **selected)
        step("find", "click", "find", focus="find")
        typing("query", "find", term, findText=term, text=draft)
        step("match", "key", "find", text=draft, selection=[start, start+len(term)],
             sample=["body"], findText=term)["key"] = "Return"
        step("replacement", "click", "replacement", focus="replacement")
        typing("insert", "replacement", replacement, replacementText=replacement, text=draft)
        step("replace", "click", "replace", text=changed, dirty=True, sample=["body"])
        step("prompt", "click", "close", dirty=True, text=changed, promptFile=files["notes"],
             sample=["unsaved", "keep", "discard"])
        step("keep", "click", "keep", dirty=True, text=changed, absent=["unsaved"], focus="body", sample=["body"])
        step("end", "chord", "body", focus="body", selection=[len(changed)]*2)["keys"] = ["Control_L", "End"]
        typing("continue", "body", "x", dirty=True, text=changed+"x")
        step("prompt-again", "click", "close", dirty=True, text=changed+"x", promptFile=files["notes"],
             sample=["unsaved", "discard"])
        destination = "files" if options["framework"] in ("gtk3", "gtk4", "libadwaita") else "transfers"
        step("discard", "click", "discard", page=destination, absent=["unsaved"], sample=["sidebar"])
        step("reopen", "navigate", "editor", sample=["body"], **initial)
    if options["check"] in ("ime", "both"):
        focus_start("ime-")
        step("compose", "compose", "body", composing=True, text=original, dirty=False, selection=[0, 0],
             sample=["body"], focus="body")["text"] = "nihao"
        step("commit", "commit", "body", composing=False, preedit="", text="你好"+original,
             dirty=True, selection=[2, 2], focus="body", sample=["body"])["key"] = "space"
    require(steps, "没有操作")
    return dict(start="editor", before=dict(page="editor", values=initial), steps=steps)
