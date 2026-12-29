# SPDX-License-Identifier: GPL-3.0-or-later
"""隔离用户中的实测顺序。所有部署、检查、重试和撤销均调用实际 CLI。"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import uuid4

from themebridge import core, gtk_state
from themebridge.engines import GTK3_MODULE, KIRIGAMI_PLUGIN, QT_PLUGINS
from ..contract import HOME, ROOT, build_id, digest, write
from ..desktop import config, isolated, login, prepare, run
from ..launch import capture_app, finish, fixture
from . import CASES, MANUAL
from .audit import validate_plan

MISSING = {"kirigami": core.BUNDLE / KIRIGAMI_PLUGIN, "gtk3": core.BUNDLE / GTK3_MODULE}
CSS = HOME / "config/gtk-4.0/gtk.css"
OTHER = HOME / "config/environment.d/zz-original.conf"
SHADOW = HOME / "other-qt/styles" / Path(QT_PLUGINS["qt6"]).name
PRIMARY = core.BUNDLE / QT_PLUGINS["qt6"]


def snapshot():
    return dict(config(), css=CSS.read_text(), other=OTHER.read_text() if OTHER.exists() else None,
                shadow=digest(SHADOW) if SHADOW.exists() else None,
                resources={k: digest(p) if p.exists() else None for k, p in MISSING.items()})


def cli(*args):
    before = snapshot()
    result = subprocess.run([ROOT / "bin/themebridge", *args], env=login(), stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=90)
    body = json.loads(result.stdout) if "--json" in args else result.stdout
    after = snapshot()
    if (args[0] == "status" or "--preflight" in args or result.returncode) and before != after:
        raise RuntimeError("诊断、预检或失败后配置发生变化")
    return dict(code=result.returncode, body=body, stderr=result.stderr, before=before, after=after)


def apply(fault=None):
    args = ["apply", "--style", "soft", "--json"]
    plan = cli(*args, "--preflight")
    if not plan["code"]:
        token = plan["body"].pop("token")
        validate_plan(plan["body"], fault)
        if not re.fullmatch("[0-9a-f]{64}", token):
            raise ValueError("无效的确认摘要")
        args.extend(["--confirm", token])
    elif fault not in ("gtk3", "gtk4-replaced"):
        raise RuntimeError(f"预检意外失败，{plan['body']}")
    result = cli(*args)
    if result["body"].get("status") == "confirmation_required":
        raise RuntimeError("确认范围改变，停止应用")
    return dict(plan=plan, result=result)


def inject(case):
    if not (core.BUNDLE.is_dir() and (HOME / "bundle").is_dir() and core.BUNDLE.samefile(HOME / "bundle")):
        raise RuntimeError("禁止向原构建注入故障")
    if case in MISSING:
        MISSING[case].rename(MISSING[case].with_suffix(".removed"))
    elif case == "qt-path":
        SHADOW.parent.mkdir(parents=True)
        shutil.copyfile(PRIMARY, SHADOW)
        if PRIMARY.samefile(SHADOW):
            raise RuntimeError("测试插件不是独立副本")
        OTHER.write_text(f"QT_PLUGIN_PATH={SHADOW.parent.parent}\n")
    else:
        def sheet(style):
            return gtk_state.overlay_path(core.BUNDLE, HOME / "data/themebridge", core.CATALOG, style)
        text = CSS.read_text()
        if case == "gtk4-import":
            text += f'@import url("{sheet("enhanced").as_uri()}");\n'
        else:
            text = text.replace(sheet("soft").as_uri(), sheet("enhanced").as_uri())
        CSS.write_text(text)


def mapped(process, path):
    if not path.exists():
        return None
    stat = path.stat()
    file_id = (os.major(stat.st_dev), os.minor(stat.st_dev), stat.st_ino)
    for row in (process.path / "maps").read_text().splitlines():
        fields = row.split(None, 5)
        if "x" in fields[1] and (*[int(n, 16) for n in fields[3].split(":")], int(fields[4])) == file_id:
            return dict(path=fields[5], identity=file_id, digest=digest(path))
    return None


def observe(dest, request, session, stage):
    dest.mkdir()
    case = dest.parent.name
    framework, app = CASES[case]
    status = cli("status", "--terminal", "--json")
    write(dest / "diagnosis.json", status)
    if status["code"]:
        raise RuntimeError(f"{stage} 无法诊断")
    if case == "gtk3":
        from .switch import capture
        record = capture(dest, status["after"], mapped)
    else:
        config_status = status["body"]["frameworks"][framework]["config"]["status"]
        step = dict(configured=config_status == "configured", gtkTheme=status["after"]["gtk"].strip("'"))
        report = dict(request=dict(profile="clean", build=request["build"]), steps=[step], entries=[], session=session)
        phase = stage if stage in ("before", "after") else "soft"
        win, starter = capture_app(dest, [phase, app, "terminal", "hold"], report, login())
        try:
            record = report["entries"][0]
            if case in ("qt-path", "kirigami"):
                record["mapped"] = {k: mapped(win.process, path) for k, path in (
                    ("qt6", PRIMARY), ("other", SHADOW), ("kirigami", MISSING["kirigami"]),
                    ("quick", core.BUNDLE / QT_PLUGINS["quick"]))}
            finish(win, app, starter)
            record["exited"] = True
        finally:
            win.x.XCloseDisplay(win.display)
    if status["after"] != snapshot():
        raise RuntimeError(f"{stage} 实窗检查期间设置已变化")
    write(dest / "window.json", record)


def main(folder):
    isolated()
    case = folder.name
    request = json.loads((folder.parent / "request.json").read_text())
    if (not core.BUNDLE.samefile(HOME / "bundle") or build_id(core.BUNDLE) != request["build"]
            or case not in request["cases"] or not folder.is_relative_to(ROOT / "build")):
        raise RuntimeError("没有找到本次隔离构建副本")
    prepare("clean")
    app = CASES[case][1]
    if app:
        fixture([app], run)
    session = uuid4().hex

    def check(stage):
        print(f"核实 {stage}", flush=True)
        observe(folder / stage, request, session, stage)

    check("before")
    write(folder / "apply.json", apply())
    check("normal")
    accepted = CSS.read_text()
    inject(case)
    check("fault")
    write(folder / "retry.json", apply(case))
    if case == "gtk4-replaced":
        write(folder / "refused.json", cli("restore"))
    if case == "kirigami":
        check("partial")
    if case in MANUAL:
        # 仅模拟用户修复本次损坏的测试资源，绝不将此步骤记作产品自动修复。
        prior = snapshot()
        if case in MISSING:
            MISSING[case].with_suffix(".removed").rename(MISSING[case])
        else:
            CSS.write_text(accepted)
        write(folder / "repair.json", dict(before=prior, after=snapshot()))
        write(folder / "reapply.json", apply())
    check("recovered")
    write(folder / "restore.json", cli("restore"))
    check("after")
    write(folder / "complete.json", dict(session=session, build=build_id(core.BUNDLE), case=case))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
