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

from ..matrix import CONDITIONS, attempt_paths, case_key, read_plan, verify_case
from ..replay.session import FRONTENDS, WORKSPACE, fingerprint, write
from ..spec.validate import load_manifest, number, read_json, require
from .redact import check_content, check_targets, compare_pixels, publish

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
LATEST = "latest"
VIEWER = Path(__file__).with_name("viewer.html")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def identifier():
    return secrets.token_hex(12)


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
    # 只核对规程要求的焦点。进入按键页时偶然落在容器上的焦点不代表要取样整个容器。
    expected = {s["id"]: s for s in load_manifest()["scenarios"][opts["scenario"]]["steps"]}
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
        spec = expected.get(name, {})
        targets = {frame["target"], spec.get("expect", {}).get("focus"), *spec.get("sample", ())}
        if name == local:
            targets.add(target)
            frame["crop"] = viewport(step, target, opts["scale"])
            frame["object"] = target
        check_targets(opts, step, targets)
        frames.append(frame)
    return frames


def select_run(root, key, run):
    """与矩阵报告一样只审计所选整次运行，拒绝回退到先前的成功帧。"""
    attempts = attempt_paths(root, key)
    require(attempts, f"{key} 没有运行")
    require(all(re.fullmatch(r"run-[1-9][0-9]*", p.name) for p in attempts),
            f"{key} 运行编号不规范")
    folder = attempts[-1] if run == LATEST else attempts[-1].parent / f"run-{run}"
    require(folder in attempts, f"{key} 指定运行不存在")
    chosen = int(folder.name[4:])
    for marker in folder.parent.glob("run-*-error.json"):
        index = marker.name.removeprefix("run-").removesuffix("-error.json")
        if index.isdigit() and (int(index) == chosen or run == LATEST and int(index) > chosen):
            raise ValueError(f"{key} 所选运行有失败标记")
    return folder


def matrix_sources(cases, scenario, condition, run):
    require(re.fullmatch(r"[a-z0-9-]+", condition) and scenario in PLANS, "筛选条件")
    require(run == LATEST or type(run) is int and run > 0, "运行编号错误")
    require(cases.name == "cases" and not cases.is_symlink(), "请提供同一矩阵的 cases 目录")
    root = cases.parent
    plan = read_plan(root)
    stamp = read_json(root / "build.json")
    require(set(stamp["builds"]) == set(FRONTENDS) and
            all(re.fullmatch("[a-f0-9]{64}", stamp.get(k, "")) for k in ("core", "workspace")),
            "缺少七端构建记录或源码指纹")
    selected = {}
    for layout in LAYOUTS:
        for framework in FRONTENDS:
            key = "/".join((framework, layout, scenario, condition))
            require(key in plan["cases"], f"{key} 未列入矩阵")
            selected[key] = select_run(root, key, run).relative_to(cases).as_posix()
    matrix = dict(plan=digest(root / "plan.json"), build=digest(root / "build.json"),
                  stamp=stamp, selected=selected)
    return matrix, plan["cases"]


def collect(cases, scenario, condition, run):
    matrix, planned = matrix_sources(cases, scenario, condition, run)
    spec = fingerprint(WORKSPACE / "spec")
    data = read_json(WORKSPACE / "spec/data.json")
    check_content(scenario, data)
    samples = []
    for key, source in matrix["selected"].items():
        framework, layout = key.split("/")[:2]
        folder = cases / source
        report = verify_case(folder, planned[key], matrix["stamp"])
        options = report["options"]
        require(options["framework"] == framework and options["layout"] == layout
                and options["scenario"] == scenario and options["page"] is None
                and not options["native"] and not options["high_contrast"], f"{source} 身份不符或有回退")
        require(type(options["scale"]) is int and all(type(options[k]) is bool for k in CONDITIONS)
                and case_key(options) == key, "路径与回放条件不符")
        env, build = report["environment"], report["build"]
        require(build["spec"] == spec, "输入规范版本不符")
        require(env["theme"] == theme_name(options["style"], options["accent"], options["scheme"] == "prefer-dark")
                and env["font"] and env["screenPx"] and env["renderer"], "缺少或错误的环境记录")
        sample = {k: report[k] for k in ("run", "pid", "options", "environment", "build", "start", "end")}
        sample.update(source=str(source), result=digest(folder/"result.json"), frames=selected(report))
        samples.append(sample)
    return dict(version=2, matrix=matrix, scenario=scenario, condition=condition, runNumber=run,
                protocol=digest(WORKSPACE / "spec/manifest.json"),
                data=data, samples=samples)


def inspect(batch):
    """校验固定条件，保留尺寸差异与同图的来源，禁止同轮替代运行。"""
    require(batch.get("version") == 2, "旧版未固化身份遮罩，请从原始矩阵重建匿名包")
    check_content(batch["scenario"], batch["data"])
    samples = batch["samples"]
    sizes, hashes = defaultdict(set), defaultdict(list)
    require(len(samples) == len(LAYOUTS)*len(FRONTENDS), "缺少样本或多出样本")
    base = samples[0]
    require(not base["options"].get("large_text"), "大字号标题可能超出固定遮罩，不能分发")
    runs, pairs, builds, sources = set(), set(), {}, {}
    catalog = {}
    if "catalogSource" in base["options"]:
        from ..replay.catalog import manifest
        catalog = manifest(base["options"])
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
        folder = FRONTENDS[framework]
        build = sample["build"]
        require({k: build[k] for k in ("catalogSource", "catalogSelection") if k in build} == catalog,
                "个人主题定义或解析结果不一致")
        fields = ["bundle", "spec", "frontend"]
        if folder in ("widgets", "quick"):
            fields.append("executable")
        for field in fields:
            require(isinstance(build.get(field), str) and re.fullmatch("[a-f0-9]{64}", build[field]),
                    "缺少有效的构建指纹")
        # Qt Widgets 共用源码，各自链接。Quick 两个入口还共用同一个 host。
        code = (build["frontend"], build["executable"] if folder == "quick" else None)
        require(sources.setdefault(folder, code) == code, "共享宿主源码或二进制不同")
        matrix = batch["matrix"]
        require(build == matrix["stamp"]["builds"][framework], "实际构建与固定矩阵不符")
        key = "/".join((framework, layout, batch["scenario"], batch["condition"]))
        source = sample["source"]
        require(source == matrix["selected"][key] and Path(source).parent.as_posix() == key
                and re.fullmatch(r"run-[1-9][0-9]*", Path(source).name), "样本不是所选的完整运行")
        require(batch["runNumber"] == LATEST or source == f'{key}/run-{batch["runNumber"]}', "运行轮次不符")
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
    public = dict(pack=batch["pack"], cards=cards)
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
        (private/"originals").mkdir()
        for sample in ordered:
            sample["id"] = identifier()
            for frame in sample["frames"]:
                data = (cases / sample["source"] / frame["screenshot"]).read_bytes()
                require(sha256(data).hexdigest() == frame["sha256"], "原图在整理期间变化")
                frame["file"] = identifier() + ".png"
                (private / "originals" / frame["file"]).write_bytes(data)
                image = publish(data, sample["options"], frame["sizePx"])
                frame["publicSha256"] = sha256(image).hexdigest()
                (public / frame["file"]).write_bytes(image)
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
    require(re.fullmatch("[a-f0-9]{24}", batch["pack"]), "匿名包编号不符")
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
            original = (private/"originals"/filename).read_bytes()
            image = (public/filename).read_bytes()
            require(sha256(original).hexdigest() == frame["sha256"]
                    and sha256(image).hexdigest() == frame["publicSha256"], "原图或匿名图已变化")
            compare_pixels(original, image, sample["options"], frame["sizePx"])
    require({p.name for p in public.iterdir()} == files and not any(p.is_symlink() for p in public.iterdir()),
            "公开目录含多余文件或链接")
    if cases:
        source = collect(cases, batch["scenario"], batch["condition"], batch["runNumber"])
        originals = {s["run"]: s for s in source["samples"]}
        require(batch["matrix"] == source["matrix"], "原矩阵、构建或所选运行发生变化")
        require(batch["data"] == source["data"] and batch["protocol"] == source["protocol"], "输入不同")
        for sample in batch["samples"]:
            require(sample["run"] in originals, "原始运行已更换")
            original = originals[sample["run"]]
            for old, new in zip(original["frames"], sample["frames"]):
                old.update(file=new["file"], publicSha256=new["publicSha256"])
            require(dict(original, id=sample["id"]) == sample, "与原始回放不符")
    return batch
