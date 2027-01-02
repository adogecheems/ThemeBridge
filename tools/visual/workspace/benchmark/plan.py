# SPDX-License-Identifier: GPL-3.0-or-later
"""采集前锁定机器、样例、插件、数据和执行规程。"""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import time

from ..matrix import build_samples
from ..replay.session import ROOT, FRONTENDS, WORKSPACE, fingerprint
from ..spec.validate import LAYOUTS, read_json
from .paint import METHOD


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def machine():
    key = Path("/etc/machine-id").read_text().strip()
    if not key:
        raise RuntimeError("无法取得机器标识")
    return dict(id=sha256(key.encode()).hexdigest(), architecture=platform.machine(), kernel=platform.release(),
                python=platform.python_version(), processors=os.cpu_count(),
                affinity=sorted(os.sched_getaffinity(0)), memoryBytes=os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"),
                monotonicResolution=time.get_clock_info("monotonic").resolution)


def check(config):
    if type(config.get("paint", False)) is not bool:
        raise ValueError("应用绘制采集开关无效")
    if not config["frameworks"] or not set(config["frameworks"]) <= FRONTENDS.keys():
        raise ValueError("框架无效")
    if not config["layouts"] or not set(config["layouts"]) <= LAYOUTS:
        raise ValueError("布局无效")
    for name in ("frameworks", "layouts"):
        if len(config[name]) != len(set(config[name])):
            raise ValueError("采集目标重复")
    if config["batches"] not in (1, 2) or not 1 <= config["runs"] <= 100:
        raise ValueError("批次数应为 1 或 2，运行次数应在 1 至 100 之间")
    if config["count"] not in (6, 12, 18, 24):
        raise ValueError("动作长度必须为 6、12、18 或 24")
    if config["scale"] not in (1, 2):
        raise ValueError("倍率无效")


def builds(config, *, prepare=False):
    """只有首次采集可在计时前重建。续跑和收尾只读核对矩阵构建记录。"""
    bundle = ROOT / "build/bundle"
    if not bundle.is_dir():
        raise ValueError("请先构建 build/bundle")
    if prepare:
        build_samples(config["frameworks"])
    common = dict(bundle=fingerprint(bundle), spec=fingerprint(WORKSPACE / "spec"))
    result = {}
    for key in config["frameworks"]:
        folder = FRONTENDS[key]
        if not os.access(WORKSPACE / folder / "run", os.X_OK):
            raise ValueError(f"缺少 {key} 样例入口")
        entry = dict(common, frontend=fingerprint(WORKSPACE / folder))
        if folder in ("widgets", "quick"):
            host = ROOT / "build/workspace" / folder / ("host" if folder == "quick" else key)
            record = host.with_suffix(".build.json")
            if not os.access(host, os.X_OK) or not record.is_file():
                raise ValueError(f"缺少 {key} 宿主或构建记录 {record}，请另开一轮采集")
            entry["executable"] = sha256(host.read_bytes()).hexdigest()
            expected = dict(source=entry["frontend"], compiler=os.environ.get("CXX", "c++"),
                            executable=entry["executable"])
            if read_json(record) != expected:
                raise ValueError(f"{key} 源码、编译器或可执行文件与 {record} 不符，请另开一轮采集")
        result[key] = entry
    return result


def plan(config, *, prepare=False):
    check(config)
    protocol = {name: fingerprint(WORKSPACE / name) for name in ("benchmark", "measure", "replay")}
    protocol["x11"] = sha256((WORKSPACE.parent / "x11.py").read_bytes()).hexdigest()
    protocol["adapter"] = fingerprint(ROOT / "themebridge")
    if {"gtk4", "libadwaita"}.intersection(config["frameworks"]):
        from ..replay.launch import gtk4_delivery
        protocol["gtk4Delivery"] = gtk4_delivery()
    return dict(schema=1, config=config, machine=machine(), builds=builds(config, prepare=prepare),
                protocol=protocol)


def slots(config):
    check(config)
    for batch in "AB"[:config["batches"]]:
        for index in range(1, config["runs"] + 1):
            for key in config["frameworks"]:
                for layout in config["layouts"]:
                    yield key, layout, batch, index


def request(plan, slot, identifier):
    key, layout, batch, index = slot
    config = plan["config"]
    selected = plan["builds"][key]
    options = dict(framework=key, layout=layout, style=config["style"], scale=config["scale"],
                   accent="blue", scheme="default", rtl=False, animations=False, large_text=False,
                   high_contrast=False, native=False)
    result = dict(id=identifier, build=selected, version=digest(selected), options=options,
                  batch=batch, index=index, count=config["count"], machine=digest(plan["machine"]),
                  plan=digest(plan))
    if config.get("paint"):
        result["paint"] = METHOD[key]
    return result
