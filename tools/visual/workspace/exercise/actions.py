# SPDX-License-Identifier: GPL-3.0-or-later
"""所有路径都由共享对象标识驱动。没有触发控件的动态对象保留缺项。"""
from .capture import Recorder, Unavailable, outside
from .evidence import flags, proof, visible
from .routes import PICTURES, directory, trigger

POPUPS = {"menu": ("click", "overflow"), "context": ("right-click", "row.t01"), "chooser": ("click", "choose"),
          "protocolMenu": ("click", "protocol"), "pathDialog": ("click", "browse"),
          "menuPopup": ("click", "menuButton"), "colorDialog": ("click", "colorButton"),
          "fontDialog": ("click", "fontButton"), "drawer": ("click", "drawerButton"),
          "settingsDialog": ("click", "preferences"), "unsaved": ("click", "close")}
REVEAL = {
    "spinner": ["load"], "failure": ["load"], "notification": ["action"],
    "pair": ["device.laptop"], "reconnect": ["device.tablet"],
    "timeout": ["device.laptop", "pair"], "retry": ["device.laptop", "pair"],
    "share": ["device.phone", "expand"], "send": ["device.phone", "expand"],
    "resume": ["row.t01", "pause"], "pause": ["row.t01"], "history": ["row.t01"],
    "paper": ["document"], "body": ["text"], "find": ["text"],
    "replacement": ["text"], "replace": ["text"], "preview": ["image"],
    "notify": ["nav.network"], "protocol": ["nav.network"], "connections": ["nav.network"],
    "path": ["nav.general"], "volume": ["nav.general"], "browse": ["nav.general"],
}


class Exercise(Recorder):
    def reveal_file(self, name, state):
        action, source = trigger(name, state["framework"])
        if directory(state) != "home":
            # 回到主目录后，等对应入口完成布局。不能沿用上一目录的行或坐标。
            state = self.act("click", "breadcrumb", timeout=6,
                             predicate=lambda s: directory(s) == "home" and visible(s, source))
        if directory(state) != "home":
            raise Unavailable("未确认已返回主目录")
        if not visible(state, source):
            raise Unavailable(f"未找到目录入口 {source}")

        def opened(current):
            if name == "denied":
                return directory(current) == "home" and current["values"].get("error") == "denied"
            return directory(current) == "photos"

        def reached(current):
            return opened(current) and visible(current, name)

        state = self.act(action, source, reveals=name, timeout=2, predicate=reached)
        # 部分原生列表首次双击只选中行。保留双击失败帧，在同一行确实持焦点时再用回车。
        if (not opened(state) and directory(state) == "home" and state["focus"] == source
                and state["active"] and visible(state, source) and not visible(state, name)):
            state = self.act("key", source, reveals=name, key="Return", timeout=2, predicate=reached)
        return state

    def tooltip(self, state):
        action, source = trigger("tooltip", state["framework"])
        if not visible(state, source):
            raise Unavailable(f"未找到工具提示入口 {source}")
        if "hover" in flags(state, source):
            self.act("neutral", source, point=outside(state["objects"][source]["rect"], state["window"]),
                     predicate=lambda s: not visible(s, "tooltip") and "hover" not in flags(s, source))
        return self.act(action, source, reveals="tooltip", predicate=lambda s: visible(s, "tooltip"), timeout=3)

    def reveal(self, name):
        state = self.current()
        if visible(state, name):
            return state
        if name in PICTURES or name == "denied":
            return self.reveal_file(name, state)
        if name.startswith(("row.", "progress.")) and visible(state, "list"):
            # 用真实滚动位置和当前可见行决定方向，不从行号推算坐标。
            for _ in range(16):
                ids = sorted(k for k in state["objects"] if k.startswith("row.") and visible(state, k))
                direction = -1 if ids and name.split(".")[1] < ids[0].split(".")[1] else 1
                prior = state["values"].get("scroll")
                state = self.act("scroll", "list", ticks=direction*2, minimum=.55,
                                 predicate=lambda s: not s["values"].get("scrollMoving"))
                if visible(state, name) or state["values"].get("scroll") == prior:
                    break
        elif name in ("drawer", "drawerButton", "back"):
            state = self.act("small", predicate=lambda s: s["values"].get("narrow"))
            if name == "back" and not visible(state, name) and visible(state, "row.t01"):
                state = self.act("click", "row.t01", predicate=lambda s: visible(s, name))
        elif (name == "failure" and state["values"].get("loading") or
              name in ("timeout", "retry") and state["values"].get("deviceStatus") == "pairing"):
            state = self.act("wait", predicate=lambda s: visible(s, name), timeout=3)
        elif name == "tooltip":
            state = self.tooltip(state)
        elif name == "emptyResult":
            self.act("click", "search", predicate=lambda s: s["focus"] == "search")
            self.act("select-all", "search")
            # 单个 z 会匹配 zip 文件。与连续操作共用空结果查询。
            for text in ("z", "zz", "zzz"):
                state = self.act("key", "search", key="z", predicate=lambda s: s["values"].get("filter") == text
                                 and (text != "zzz" or visible(s, name)))
        elif name == "rename":
            self.act("click", "file.notes", predicate=lambda s: s["focus"] == "file.notes")
            state = self.act("key", "file.notes", key="F2", predicate=lambda s: visible(s, name))
        elif name == "invalid":
            self.reveal("path")
            self.act("click", "path", predicate=lambda s: s["focus"] == "path")
            self.act("select-all", "path", predicate=lambda s: "selection" in flags(s, "path"))
            state = self.act("key", "path", key="BackSpace", predicate=lambda s: s["values"].get("draftPath") == "")
            if state["values"].get("draftPath") == "":
                state = self.act("click", "apply", predicate=lambda s: visible(s, name))
        elif name == "chooserCancel":
            state = self.act("click", "choose", reveals=name, timeout=3,
                             predicate=lambda s: s["active"] and visible(s, "chooser") and visible(s, name))
        elif name in ("discard", "keep"):
            self.unsaved()
            state = self.act("click", "close", predicate=lambda s: s["active"] and visible(s, name))
        elif name == "moveWork":
            state = self.act("right-click", "row.t01", predicate=lambda s: visible(s, name))
        elif name in REVEAL:
            for trigger in REVEAL[name]:
                state = self.act("click", trigger, reveals=name if trigger == REVEAL[name][-1] else None)
                if visible(state, name):
                    break
            if not visible(state, name) and name in ("failure", "timeout", "retry"):
                state = self.act("wait", predicate=lambda s: visible(s, name), timeout=3)
        return state

    def unsaved(self):
        self.reveal("body")
        state = self.act("click", "body", predicate=lambda s: s["focus"] == "body")
        if state["focus"] != "body":
            raise Unavailable("编辑区没有接收焦点")
        self.act("key", "body", key="x", predicate=lambda s: s["values"].get("dirty"))

    def popup(self, name):
        if name == "drawer":
            self.reveal("drawerButton")
        if name == "unsaved":
            self.unsaved()
        action, trigger = POPUPS[name]
        self.reveal(trigger)
        after = self.act(action, trigger, reveals=name, predicate=lambda s: s["active"] and visible(s, name),
                         timeout=3)
        if visible(after, name) and after["active"]:
            self.act("escape", name, predicate=lambda s: s["active"] and name not in s["objects"], timeout=2)
        else:
            raise Unavailable("打开操作后未报告对应弹层")

    def inactive(self):
        try:
            self.act("deactivate", predicate=lambda s: not s["active"])
        finally:
            if self.display.sink:
                self.act("activate", predicate=lambda s: s["active"], timeout=2)

    def pointer(self, name, wanted):
        state = self.current()
        if "disabled" in flags(state, name):
            raise Unavailable("目标已禁用")
        if wanted & {"selected", "selected-hover", "selected-pressed"} and "selected" not in flags(state, name):
            state = self.act("click", name, predicate=lambda s: "selected" in flags(s, name))
        if not visible(state, name):
            raise Unavailable("操作后目标已不可见")
        if wanted & {"hover", "selected-hover"}:
            if "hover" in flags(state, name):
                point = outside(state["objects"][name]["rect"], state["window"])
                self.act("neutral", name, point=point, predicate=lambda s: "hover" not in flags(s, name))
            state = self.act("hover", name, predicate=lambda s: "hover" in flags(s, name))
        if wanted & {"pressed", "selected-pressed", "release-outside", "drag"}:
            rect = state["objects"][name]["rect"]
            win = state["window"]
            point = outside(rect, win)
            try:
                # 这里没有指定取帧时点。等待应用报告按住，再移出，超时仍保留实际状态。
                self.act("press", name, predicate=lambda s: "pressed" in flags(s, name), timeout=.90)
                if "drag" in wanted:
                    x, y, width, height = rect
                    if width >= height:
                        point = [min(win["width"]-1, x+width*.75), y+height/2]
                    else:
                        point = [min(win["width"]-1, x+width/2+win["width"]*.04), y+height/2]
                    self.act("drag", name, point=point)
                else:
                    self.act("outside", name, point=point, minimum=.04, timeout=.16)
            finally:
                if self.display.held:
                    self.act("release", name, predicate=lambda s: "pressed" not in flags(s, name))
        if "selection" in wanted:
            state = self.act("click", name, predicate=lambda s: s["focus"] == name)
            if state["focus"] == name and name == "search" and not state["values"].get("filter"):
                self.act("key", name, key="s", predicate=lambda s: s["values"].get("filter") == "s")
            if "selection" in flags(state, name):
                self.act("key", name, key="Home", predicate=lambda s: "selection" not in flags(s, name))
            self.act("select-all", name, predicate=lambda s: "selection" in flags(s, name))

    def clear_filter(self):
        # 搜索选区和空结果使用临时查询，同批其他行必须从完整列表起步。
        state = self.current()
        if not state["values"].get("filter"):
            return
        if state["focus"] != "search":
            state = self.act("click", "search", predicate=lambda s: s["focus"] == "search")
        if state["focus"] != "search":
            raise RuntimeError("清除筛选前无法聚焦搜索框")
        self.act("select-all", "search")
        state = self.act("key", "search", key="BackSpace", timeout=3,
                         predicate=lambda s: s["values"].get("filter") == "" and visible(s, "list")
                         and "emptyResult" not in s["objects"])
        if state["values"].get("filter") != "" or not visible(state, "list") or "emptyResult" in state["objects"]:
            raise RuntimeError("清除筛选后未恢复任务列表")

    def run_batch(self, targets):
        self.ready()
        reasons = self.report["issues"]
        planned = {r["object"]: set(r["states"]) for r in targets}
        ready = self.frames[0]["state"]
        if any("inactive" in wanted and visible(ready, k) for k, wanted in planned.items()):
            self.inactive()
        keys = {k: w for k, w in planned.items() if w & {"focused", "pointer"} and visible(ready, k)}
        if keys:
            self.keyboard(keys)
        # 弹层子操作可能留在另一窗口，最后再测，避免遮住本页后续目标。
        modal_children = {"chooserCancel", "moveWork", "discard", "keep"}
        # 优先处理主目录，再进入子目录，最后在主目录核对权限提示。
        def priority(key):
            return (key in modal_children, key in POPUPS, key == "tooltip", key == "denied",
                    key in PICTURES, key in REVEAL)

        for name in sorted(planned, key=priority):
            self.report["current"] = name
            wanted = {f for f in planned[name] if not proof(self.frames, name, f)}
            if not wanted:
                continue
            try:
                if name in POPUPS:
                    self.popup(name)
                    continue
                state = self.reveal(name)
                if not visible(state, name):
                    raise Unavailable("对象未出现或有效区域被裁剪")
                if name == "tooltip" and self.frames[-1]["input"].get("reveals") == name:
                    owner = self.frames[-2]["state"]["window"]
                    state = self.act("leave-tooltip", "readonly", predicate=lambda s: not visible(s, name), timeout=2)
                    if "inactive" in wanted and state["window"] == owner and not visible(state, name):
                        state = self.tooltip(state)
                        if visible(state, name):
                            self.display.tip_owner = owner
                            try:
                                self.inactive()
                            finally:
                                self.display.tip_owner = None
                    continue
                # 双击进入子目录后，新出现的第一行可能正好位于原指针下。
                if "normal" in wanted and "hover" in flags(state, name) and "normal" not in flags(state, name):
                    point = outside(state["objects"][name]["rect"], state["window"])
                    self.act("neutral", name, point=point, predicate=lambda s: "hover" not in flags(s, name))
                if "inactive" in wanted and not visible(ready, name):
                    self.inactive()
                if name not in keys and wanted & {"focused", "pointer"}:
                    self.keyboard({name: wanted})
                if wanted & {"hover", "pressed", "release-outside", "selection", "drag",
                             "selected", "selected-hover", "selected-pressed"}:
                    self.pointer(name, wanted)
            except Unavailable as error:
                reasons[name] = str(error)
                self.report.pop("pending", None)
            if self.display.held:
                raise RuntimeError("鼠标未释放")
            if name in ("search", "emptyResult"):
                self.clear_filter()
        self.report.pop("current", None)
