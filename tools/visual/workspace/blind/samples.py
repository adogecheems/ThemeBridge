# SPDX-License-Identifier: GPL-3.0-or-later
"""从统一回放按固定规程取原图，只将匿名图名和视口交给判断页。"""
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory

from themebridge.gtk_state import name as theme_name

from ..replay.audit import audit
from ..replay.session import FRONTENDS, WORKSPACE, fingerprint, write
from ..spec.validate import load_manifest, number, read_json, require

# 整窗、局部、局部目标、连续的操作步骤。两种布局分别抽签。
PLANS = {
    "handoff": ("open", "keyboard", "nav.general", ("pointer", "tab", "edit")),
    "settings": ("ready", "horizontal", "nav.general", ("vertical", "network", "modify")),
    "transfer-actions": ("ready", "select", "row.t01", ("pause", "resume", "history")),
    "file-chooser": ("ready", "grid", "grid", ("list", "choose", "cancel")),
    "device-pair": ("ready", "phone", "device.phone", ("expand", "toggle", "offline")),
    "edit-draft": ("image", "focus", "body", ("write", "prompt", "keep")),
    "button-states": ("ready", "activate", "action", ("hover", "press", "release")),
}
CLASSIC_HANDOFF = ("scroll", "keyboard", "nav.general", ("cancel", "narrow"))
LAYOUTS = ("modern", "classic")
DEFAULT = "soft-blue-default-1x-sizes"
VIEWER = Path(__file__).with_name("viewer.html")
FLAGS = ("native", "high_contrast", "large_text", "rtl", "animations", "sizes")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def identifier():
    return secrets.token_hex(12)


def check_png(data):
    """只接收回放输出的像素和必要块，禁止文本、时间、作者等旁路提示。"""
    require(data.startswith(b"\x89PNG\r\n\x1a\n"), "原图格式")
    pos = 8
    while pos + 12 <= len(data):
        code = data[pos+4:pos+8]
        pos += int.from_bytes(data[pos:pos+4], "big") + 12
        require(code in (b"IHDR", b"IDAT", b"bKGD", b"IEND"), "原图含额外元数据")
        if code == b"IEND" and pos == len(data):
            return
    raise ValueError("原图缺少结束标记或另有附加内容")


def viewport(step, target, scale):
    obj = step["state"]["objects"][target]
    x, y, w, h = obj["rect"]
    width, height = step["sizePx"]
    dx, dy = 320 * scale, 220 * scale
    require(width >= dx and height >= dy and obj.get("visible", True), "局部视口无法覆盖目标")
    left = min(width-dx, max(0, round((x + w/2)*scale - dx/2)))
    top = min(height-dy, max(0, round((y + h/2)*scale - dy/2)))
    require(x*scale < left+dx and (x+w)*scale > left and y*scale < top+dy and (y+h)*scale > top,
            "局部目标离屏")
    return [left, top, dx, dy]


def plan(scenario, layout):
    return CLASSIC_HANDOFF if (scenario, layout) == ("handoff", "classic") else PLANS[scenario]


def selected(result):
    opts = result["options"]
    whole, local, target, clip = plan(opts["scenario"], opts["layout"])
    steps = {s["step"]: s for s in result["steps"]}
    start = list(steps).index(clip[0])
    require(tuple(steps)[start:start+len(clip)] == clip, "操作步骤不连续")
    frames = []
    for name in (whole, local, *clip):
        step = steps[name]
        state = step["state"]
        require(state["pid"] == result["pid"] and step["xid"] == state["window"]["xid"]
                and step["load"]["managed"] is True, "进程、窗口或受管证据不符")
        frame = {k: step[k] for k in ("step", "page", "screenshot", "sha256", "sizePx", "timestamp",
                                      "xid", "load", "elapsedMs", "responseMs", "captureMs")}
        frame["action"] = step["input"].get("action")
        frame["target"] = step["input"].get("target")
        if name == local:
            frame["crop"] = viewport(step, target, opts["scale"])
            frame["object"] = target
        frames.append(frame)
    return frames


def collect(cases, scenario, condition, run):
    require(re.fullmatch(r"[a-z0-9-]+", condition) and run > 0 and scenario in PLANS, "筛选条件")
    manifest = load_manifest()
    spec = fingerprint(WORKSPACE / "spec")
    samples = []
    for layout in LAYOUTS:
        for framework in FRONTENDS:
            source = Path(framework, layout, scenario, condition, f"run-{run}")
            folder = cases / source
            report = audit(folder)
            options = report["options"]
            require(options["framework"] == framework and options["layout"] == layout
                    and options["scenario"] == scenario and options["page"] is None
                    and not options["native"] and not options["high_contrast"], f"{source} 身份不符或有回退")
            for key in ("style", "accent", "scheme", "scale"):
                require(options[key] in manifest["environment"][key+"s"], key)
            require(type(options["scale"]) is int and all(type(options.get(k, False)) is bool for k in FLAGS),
                    "回放倍率或开关格式错误")
            flags = [k.replace("_", "-") for k in FLAGS if options.get(k)]
            require(condition == "-".join([options["style"], options["accent"], options["scheme"],
                                            f'{options["scale"]}x', *flags]), "路径与回放条件不符")
            env, build = report["environment"], report["build"]
            require(build["spec"] == spec, "输入规范版本不符")
            required = ["bundle", "frontend"]
            if FRONTENDS[framework] in ("quick", "widgets"):
                required.append("executable")
            require(all(re.fullmatch("[0-9a-f]{64}", build[k]) for k in required), "缺少构建指纹")
            require(env["theme"] == theme_name(options["style"], options["accent"], options["scheme"] == "prefer-dark")
                    and env["font"] and env["screenPx"] and env["renderer"], "缺少或错误的环境记录")
            sample = {k: report[k] for k in ("run", "pid", "options", "environment", "build", "start", "end")}
            sample.update(source=str(source), result=digest(folder/"result.json"), frames=selected(report))
            samples.append(sample)
    return dict(version=1, scenario=scenario, condition=condition, runNumber=run,
                protocol=digest(WORKSPACE / "spec/manifest.json"),
                data=read_json(WORKSPACE / "spec/data.json"), samples=samples)


def inspect(batch):
    """校验固定条件，保留尺寸差异与同图的来源，禁止同轮替代运行。"""
    samples = batch["samples"]
    sizes, hashes = defaultdict(set), defaultdict(list)
    require(len(samples) == len(LAYOUTS)*len(FRONTENDS), "缺少样本或多出样本")
    base = samples[0]
    runs, pairs, builds, sources = set(), set(), {}, {}
    for sample in samples:
        opts, env = sample["options"], sample["environment"]
        layout, framework = opts["layout"], opts["framework"]
        pair = (framework, layout)
        require(pair not in pairs and sample["run"] not in runs and sample["run"], "重复样本或运行")
        pairs.add(pair)
        runs.add(sample["run"])
        require(dict(base["options"], framework=framework, layout=layout) == opts
                and dict(base["environment"], renderer=env["renderer"]) == env, "条件、字体或主题不一致")
        for key in ("bundle", "spec"):
            require(base["build"][key] == sample["build"][key], "构建不一致")
        require(framework in FRONTENDS and layout in LAYOUTS, "未知框架或布局")
        code = sample["build"]["frontend"]
        require(sources.setdefault(FRONTENDS[framework], code) == code, "共享宿主构建不同")
        same = (sample["build"], env["renderer"])
        require(builds.setdefault(framework, same) == same, "同端两布局构建不一致")
        whole, local, _, clip = plan(batch["scenario"], layout)
        require([s["step"] for s in sample["frames"]] == [whole, local, *clip], "缺少画面")
        for frame in sample["frames"]:
            name = f'{layout}/{frame["step"]}'
            sizes[name].add(tuple(frame["sizePx"]))
            hashes[frame["sha256"]].append([sample["run"], frame["step"]])
            for field in ("elapsedMs", "responseMs", "captureMs"):
                require(number(frame[field]) and frame[field] >= 0, "缺少实测时点")
        times = [f["elapsedMs"] for f in sample["frames"][2:]]
        require(all(b > a for a, b in zip(times, times[1:])), "操作时序错误")
    require(pairs == {(f, l) for f in FRONTENDS for l in LAYOUTS}, "缺少布局或框架")
    return dict(sizeDifferences={k: sorted(map(list, v)) for k, v in sizes.items() if len(v) > 1},
                samePixels={k: sorted(v) for k, v in hashes.items() if len(v) > 1})


def anonymous(batch):
    # 白名单。严禁在网页内嵌入答案、原图路径、校验值、运行号或真实计时。
    cards = []
    for sample in batch["samples"]:
        frames = sample["frames"]
        cards.append(dict(id=sample["id"], group=LAYOUTS.index(sample["options"]["layout"]),
                          images=[f["file"] for f in frames], crop=frames[1]["crop"]))
    opts = batch["samples"][0]["options"]
    public = dict(pack=batch["pack"], cards=cards, scale=opts["scale"], rtl=opts["rtl"])
    payload = json.dumps(public, allow_nan=False).replace("<", r"\u003c")
    return VIEWER.read_text(encoding="utf-8").replace("__DECK__", payload)


def prepare(cases, output, scenario="handoff", condition=DEFAULT, run=1, previous=None):
    if output.exists():
        raise ValueError("请使用新目录，保留已有样本和记录")
    batch = collect(cases, scenario, condition, run)
    batch.update(pack=identifier(), findings=inspect(batch), previous=None)
    rng = secrets.SystemRandom()
    earlier = verify(previous) if previous else None
    ordered = []
    for layout in LAYOUTS:
        group = [r for r in batch["samples"] if r["options"]["layout"] == layout]
        rng.shuffle(group)
        if earlier:
            prior = [r["options"]["framework"] for r in earlier["samples"] if r["options"]["layout"] == layout]
            if prior == [r["options"]["framework"] for r in group]:
                group.reverse()
        ordered.extend(group)
    batch["samples"] = ordered
    if earlier:
        from .judge import check_retest
        batch["previous"] = earlier["pack"]
        check_retest(earlier, batch)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)
        public, private = root/"public", root/"private"
        public.mkdir()
        private.mkdir(mode=0o700)
        for sample in ordered:
            sample["id"] = identifier()
            for frame in sample["frames"]:
                data = (cases / sample["source"] / frame["screenshot"]).read_bytes()
                require(sha256(data).hexdigest() == frame["sha256"], "原图在整理期间变化")
                check_png(data)
                frame["file"] = identifier() + ".png"
                (public / frame["file"]).write_bytes(data)
        (public/"index.html").write_text(anonymous(batch), encoding="utf-8")
        for path in public.iterdir():
            os.utime(path, (0, 0))
        write(private/"answers.json", batch)
        (private/"answers.sha256").write_text(digest(private/"answers.json") + "\n")
        verify(root)
        root.rename(output)
    return batch


def verify(root, cases=None):
    private, public = root/"private", root/"public"
    require(not public.is_symlink(), "公开目录不能是链接")
    require(digest(private/"answers.json") == (private/"answers.sha256").read_text().strip(), "答案表已变化")
    batch = read_json(private/"answers.json")
    require(batch["version"] == 1 and re.fullmatch("[a-f0-9]{24}", batch["pack"]), "匿名包版本或编号不符")
    require(inspect(batch) == batch["findings"], "检查记录不符")
    ids, files = set(), {"index.html"}
    require((public/"index.html").read_text(encoding="utf-8") == anonymous(batch), "判断页与清单不符")
    for sample in batch["samples"]:
        name = sample["id"]
        require(name not in ids and re.fullmatch("[a-f0-9]{24}", name), "匿名编号错误")
        ids.add(name)
        for frame in sample["frames"]:
            filename = frame["file"]
            require(filename not in files and re.fullmatch(r"[a-f0-9]{24}\.png", filename), "图名错误")
            files.add(filename)
            require(digest(public/filename) == frame["sha256"], "匿名图与原图不符")
    require({p.name for p in public.iterdir()} == files and not any(p.is_symlink() for p in public.iterdir()),
            "公开目录含多余文件或链接")
    if cases:
        source = collect(cases, batch["scenario"], batch["condition"], batch["runNumber"])
        originals = {s["run"]: s for s in source["samples"]}
        require(batch["data"] == source["data"] and batch["protocol"] == source["protocol"], "输入不同")
        for sample in batch["samples"]:
            original = originals[sample["run"]]
            for old, new in zip(original["frames"], sample["frames"]):
                old["file"] = new["file"]
            require(dict(original, id=sample["id"]) == sample, "与原始回放不符")
    return batch
