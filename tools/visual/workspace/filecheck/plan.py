# SPDX-License-Identifier: GPL-3.0-or-later
"""在原始数据副本中制造纵向溢出。样例只读取数据，不读取动作与预期。"""
from ..spec import validate

LAST = "probe32"


def sample():
    data = validate.read_json(validate.ROOT / "data.json")
    data["files"].extend(dict(id=f"probe{i}", name=f"记录 {i:02}.txt", parent="home",
                              kind="text", checked=False) for i in range(1, 33))
    validate.validate_data(data)
    return data


def scenario():
    steps = []

    def step(name, target, action="click", *, sample=(), focus=None, absent=(), **extra):
        expect = {"page": "files", "absent": list(absent)}
        if focus:
            expect["focus"] = focus
        steps.append(dict(id=name, target=target, action=action, expect=expect, sample=list(sample), **extra))

    step("all", "tree", sample=["tree", "fileCheck.photos"])
    step("branch", "fileCheck.photos", sample=["tree", "fileCheck.photos"])
    step("folder", "file.photos", focus="file.photos")
    step("open", "file.photos", "key", key="Return", sample=["file.lake", "fileCheck.lake"])
    step("child", "fileCheck.lake", sample=["fileCheck.lake", "tree"])
    step("home", "breadcrumb", sample=["file.notes"])
    step("check", "fileCheck.notes", sample=["file.notes"])
    step("select", "file.notes", sample=["file.notes"])
    step("grid", "grid", sample=["file.notes"])
    step("list", "fileList", sample=["file.notes"])
    step("focus", "file.notes", focus="file.notes")
    step("edit", "file.notes", "key", key="F2", focus="rename", sample=["rename"])
    step("rename", "rename", "replace", text="draft", focus="rename")
    step("commit", "rename", "key", key="Return", absent=["rename"], sample=["file.notes"])
    step("move", "file.notes", "drag", dest="file.photos", absent=["file.notes"])
    step("destination", "file.photos", focus="file.photos")
    step("inspect", "file.photos", "key", key="Return", sample=["file.notes", "fileCheck.notes", "file.lake"])
    step("propagate", "fileCheck.notes", sample=["tree", "fileCheck.notes"])
    step("return", "breadcrumb", sample=["file.photos"], absent=["file.notes"])
    step("narrow", None, "resize", size="small", sample=["scrollbar"], absent=["file." + LAST])
    step("scroll", "scrollbar", "drag", sample=["file." + LAST])
    step("last", "file." + LAST, sample=["file." + LAST])
    step("choose", "choose", sample=["chooserCancel"])
    step("cancel", "chooserCancel", focus="choose", absent=["chooser"])
    return dict(start="files", before={"page": "files"}, steps=steps)


def expected():
    """按操作推导整棵目录的预期。0、1、2 表示未选、半选、全选。"""
    records = sample()["files"]
    names = {r["id"]: r["name"] for r in records}
    parents = {r["id"]: r["parent"] for r in records}
    checks = {r["id"]: int(r["checked"]) * 2 for r in records}
    checks["home"] = 1
    results = {}
    for name in ["ready", *(s["id"] for s in scenario()["steps"])]:
        if name == "all":
            checks = dict.fromkeys(checks, 2)
        if name == "branch":
            checks.update(home=1, photos=0, lake=0)
        if name == "child":
            checks.update(home=2, photos=2, lake=2)
        if name == "check":
            checks.update(home=1, notes=0)
        if name == "commit":
            names["notes"] = "draft"
        if name == "move":
            parents["notes"] = "photos"
            checks["photos"] = 1
        if name == "propagate":
            checks.update(home=2, photos=2, notes=2)
        folder = "photos" if name in ("open", "child", "inspect", "propagate") else "home"
        values = dict(fileNames=names.copy(), fileParents=parents.copy(), fileChecks=checks.copy(),
                      folder=folder, view="grid" if name == "grid" else "list", choosing=name == "choose")
        if name in ("folder", "destination"):
            values["fileSelection"] = "photos"
        if name in ("select", "grid", "list", "focus"):
            values["fileSelection"] = "notes"
        if name in ("last", "cancel"):
            values["fileSelection"] = LAST
        results[name] = values
    return results


def arrived(name, state, wanted):
    values = state["values"]
    if values.get("fileDragging") or any(values.get(k) != v for k, v in wanted[name].items()):
        return False
    if name == "narrow" and not (values.get("fileScroll") == 0 and 0 < values.get("fileThumb", 0) < 1):
        return False
    if name in ("scroll", "last") and not .99 <= values.get("fileScroll", 0) <= 1.01:
        return False
    if name in ("ready", "all", "branch", "child", "check", "move", "propagate"):
        for key, obj in (("home", "tree"), ("photos", "fileCheck.photos")):
            flags = state["objects"].get(obj, {}).get("states")
            status = wanted[name]["fileChecks"][key]
            if not flags or ("partial" in flags) != (status == 1) or ("selected" in flags) != (status == 2):
                return False
    if "fileSelection" in wanted[name]:
        row = "file." + wanted[name]["fileSelection"]
        if "selected" not in state["objects"].get(row, {}).get("states", []):
            return False
    return True


def drag_path(start, end, file_move):
    """相邻两行很近。先在原行内横向起拖，越过拖动阈值后移向目标行。"""
    def segment(a, b, count):
        for i in range(1, count + 1):
            yield [round(x + (y - x) * i / count) for x, y in zip(a, b)]

    if file_move:
        turn = [start[0] + 32, start[1]]
        yield from segment(start, turn, 4)
        yield from segment(turn, end, 12)
    else:
        yield from segment(start, end, 16)
