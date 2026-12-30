# SPDX-License-Identifier: GPL-3.0-or-later
"""在单个临时用户、总线与 Xvfb 内依次运行首次启动和预热后启动。"""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from ..replay.display import Display, prepare_display
from ..replay.launch import configure, mapped_files, verify_load
from ..replay.session import FRONTENDS, WORKSPACE, write
from ..replay.worker import Driver
from ..spec import validate
from .damage import Monitor
from .paint import SWITCH_HOLD_NS, channel, check
from .stats import derive, touched


def memory(pid):
    rss = {}
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        key = line.split(":")[0]
        if key in ("VmRSS", "VmHWM"):
            _, value, unit = line.split()
            if unit != "kB":
                raise ValueError(f"未知内存单位 {unit}")
            rss[key] = int(value) * 1024
    return dict(rssBytes=rss["VmRSS"], highWaterBytes=rss["VmHWM"], pid=pid, atNs=time.monotonic_ns())


def refresh():
    modes = subprocess.check_output(["xrandr", "--current"], text=True, env=dict(os.environ, LC_ALL="C"))
    active = re.findall(r"\s(\d+(?:\.\d+)?)\*", modes)
    if len(active) != 1 or float(active[0]) <= 0:
        raise RuntimeError(f"无法取得当前 XRandR 刷新率 {modes}")
    return float(active[0]), modes


def geometry(display):
    return [*display.origin, *display.size]


class Sample:
    def __init__(self, output, request):
        self.out, self.request = output, request
        self.options = request["options"]
        self.key = self.options["framework"]
        self.layout = self.options["layout"]
        self.count = request["count"]
        self.spec = validate.load_manifest()
        self.env, self.build, self.config = configure(self.options)
        if self.build != request["build"]:
            raise ValueError("隔离会话中的实际构建与采集计划不符")
        self.config["screenPx"] = prepare_display()
        self.rate, self.config["xrandr"] = refresh()
        self.period = round(1e9 / self.rate)
        self.data = self.out / "data.json"
        shutil.copyfile(WORKSPACE / "spec/data.json", self.data)
        self.sizes = validate.read_json(self.data)["window"]
        self.raw = dict(phases={}, memory={}, display=self.config, loadStart=os.getloadavg())

    def verify(self, state):
        return verify_load(self.options, self.config["theme"], state, mapped_files(self.proc.pid))

    def wait(self, predicate, *, timeout=8, quiet_ms=0):
        monitor = self.monitor
        end = monitor.now() + int(timeout * 1e9)
        matched = None
        while monitor.now() < end:
            monitor.drain()
            state = self.driver.read()
            now = monitor.now()
            if state and state["active"] and predicate(state):
                if not matched:
                    matched = now
                if not quiet_ms:
                    return state, matched, True
                last = monitor.events[-1]["lastNs"] if monitor.events else 0
                if now - max(matched, last) >= quiet_ms * 1e6:
                    return state, matched, True
                if now - matched > 2e9:
                    return state, matched, False
            else:
                matched = None
            monitor.until(now + 4_000_000)
        raise TimeoutError(f"等待操作结果超时，末次快照见 {self.driver.state_path}")

    @contextmanager
    def launch(self, name):
        folder = self.out / name
        folder.mkdir()
        args = [WORKSPACE / FRONTENDS[self.key] / "run", "--framework", self.key, "--layout", self.layout,
                "--page", "transfers", "--data", self.data, "--state", folder / "state.json"]
        monitor = self.monitor
        monitor.begin()
        method = self.request.get("paint") if name == "warm" else None
        with (channel(self.env, method, self.raw) as (env, fds),
              subprocess.Popen(args, env=env, pass_fds=fds) as process):
            self.proc = process
            display = None
            try:
                display = self.display = Display(process, self.options["scale"])
                self.driver = Driver(process, display, folder, dict(options=self.options), self.spec, self.sizes)
                before = self.spec["scenarios"]["handoff"]["before"]
                required = ["search", "preferences", "list", "row.t01", "row.t03"]

                def operable(state):
                    return (validate.matches(state, before, {}, required)
                            and any(touched(event, geometry(display)) for event in monitor.events))

                state, ready, _ = self.wait(operable, timeout=30)
                monitor.drain()
                phase = dict(originNs=monitor.origin, readyNs=ready, damage=monitor.events.copy(),
                             windowPx=geometry(display), state=state, load=self.verify(state))
                self.raw["phases"][name] = phase
                self.state = state
                yield
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                if display:
                    display.close()

    def phase(self, name, inputs, predicate, quiet_ms=180):
        d, monitor = self.display, self.monitor
        before = geometry(d)
        monitor.begin()
        events = []
        for index, operation in enumerate(inputs):
            scheduled = index * self.period
            monitor.until(scheduled)
            event = dict(operation, scheduledNs=scheduled, sentNs=monitor.now())
            if "size" in operation:
                d.resize(*operation["size"])
            elif "wheel" in operation:
                d.mouse(operation["wheel"], True)
                d.mouse(operation["wheel"], False)
            else:
                if name == "selection":
                    event["pointPx"] = d.move_to(self.state["objects"][operation["target"]], self.state["window"])
                d.mouse(1, True)
                if name in ("switch", "cancel"):
                    monitor.until(event["sentNs"] + SWITCH_HOLD_NS)
                    event["releaseSentNs"] = monitor.now()
                d.mouse(1, False)
            event["releasedNs"] = monitor.now()
            events.append(event)
        state, ready, settled = self.wait(predicate, quiet_ms=quiet_ms)
        monitor.drain()
        phase = dict(originNs=monitor.origin, inputs=events, beforePx=before, windowPx=geometry(d),
                     state=state, damage=monitor.events, matchedNs=ready, settled=settled, endNs=monitor.now(),
                     load=self.verify(state))
        self.raw["phases"][name] = phase
        self.state = state

    def switch(self, name, key, page, required):
        position = self.display.move_to(self.state["objects"][key], self.state["window"])
        self.monitor.begin()
        self.monitor.until(120_000_000)
        self.phase(name, [dict(target=key, pointPx=position)],
                   lambda s: s["page"] == page and all(k in s["objects"] for k in required))

    def actions(self):
        self.monitor.begin()
        self.state, _, quiet = self.wait(lambda s: s["page"] == "transfers", quiet_ms=250)
        if not quiet:
            raise RuntimeError("启动后窗口持续更新，无法测量空闲内存")
        self.raw["memory"]["idle"] = memory(self.proc.pid)
        select = [dict(target=("row.t01", "row.t03")[i % 2]) for i in range(self.count)]
        self.phase("selection", select, lambda s: s["values"]["selected"] == [select[-1]["target"][4:]])
        width, height = self.sizes["wide"]
        sizes = [dict(size=[width + (i + 1) * 8, height]) for i in range(self.count)]
        self.phase("resize", sizes, lambda s: [s["window"][k] for k in ("width", "height")] == sizes[-1]["size"])
        self.phase("restore", [dict(size=[width, height])],
                   lambda s: s["window"]["width"] == width and s["window"]["height"] == height)
        self.display.move_to(self.state["objects"]["list"], self.state["window"])
        self.monitor.begin()
        self.monitor.until(100_000_000)
        previous = self.state["values"]["scroll"]
        wheels = [dict(wheel=(5, 5, 5, 4, 4, 5)[i % 6]) for i in range(self.count)]
        self.phase("scroll", wheels, lambda s: s["values"]["scroll"] > previous
                   and not s["values"].get("scrollMoving"), quiet_ms=300)
        self.switch("switch", "preferences", "preferences", ["nav.general", "nav.network", "cancel"])
        self.switch("cancel", "cancel", "transfers", ["preferences", "list"])
        self.raw["memory"]["end"] = memory(self.proc.pid)

    def run(self):
        with Monitor() as monitor:
            self.monitor = monitor
            self.config["xDamage"] = monitor.version
            with self.launch("cold"):
                pass
            with self.launch("warm"):
                self.actions()
        self.raw["loadEnd"] = os.getloadavg()
        environment = dict(machine=self.request["machine"], framework=self.key, layout=self.layout,
                           scenario="transfers-preferences-v1", renderer=self.config["renderer"],
                           refreshHz=self.rate, font=self.config["font"], scale=self.options["scale"],
                           data=self.build["spec"], actionCount=self.count, theme=self.config["theme"],
                           screenPx=self.config["screenPx"], xDamage=self.config["xDamage"],
                           toolkit={k: self.raw["phases"]["warm"]["load"][k]
                                    for k in ("gtkVersion", "adwVersion", "qtVersion")
                                    if k in self.raw["phases"]["warm"]["load"]})
        check(self.raw, self.request.get("paint"))
        if "paint" in self.request:
            environment["paint"] = self.request["paint"]
        return dict(id=self.request["id"], version=self.request["version"], environment=environment,
                    load=self.raw["loadStart"][0], raw=self.raw, **derive(self.raw))


def main(output):
    request = validate.read_json(output / "request.json")
    sample = Sample(output, request)
    try:
        result = sample.run()
    except Exception:
        write(output / "partial.json", sample.raw)
        raise
    write(output / "run.json", result)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
