# SPDX-License-Identifier: GPL-3.0-or-later
"""在正式采集前后绑定同一次源码、完整构建和应用二进制。"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import ADDITIONAL, EXTRA_APPS, GROUPS, MEDIAWRITER, MEDIA_APPS, MODES, NEGATIVE, application_plan, plan
from .review import read
from ..applications import APPS
from ..contract import PROFILES, ROOT, SYSTEM, build_id, write
from ..faults.audit import require

BUILD = ROOT / "build"
BUNDLE = BUILD / "bundle"


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def records(folder):
    """绑定采集时的计划、记录和串口。原图、探针、启动镜像由原复核器核对摘要。"""
    return {path.relative_to(folder).as_posix(): checksum(path) for path in folder.rglob("*")
            if path.is_file() and (path.suffix == ".json" or path.name == "serial.log")}


def destination(folder):
    path = folder.resolve()
    require(BUILD.resolve() == BUILD and path.is_relative_to(BUILD) and path != BUILD
            and not path.is_relative_to(BUNDLE), "请使用当前工作树 build 下独立的验收目录")
    return path


def harness_path(here):
    require(here.resolve() == ROOT / "tools/desktop_session",
            "桌面采集脚本来自其他工作树，请先在本树合入对应提交")


def additional_signature(mediawriter_root=None):
    directory = ROOT / "tools/takeover/additional"
    if not directory.exists():
        return None
    from tools.desktop_session.host import tree_digest
    from ..additional import plan as extra
    require(Path(extra.__file__).resolve().parent == directory, "附加入口脚本来自其他工作树")
    frozen = dict(harness=tree_digest(directory), sources=extra.sources(list(EXTRA_APPS)))
    if mediawriter_root:
        require("mediawriter" in extra.ROUTES, "普通 Quick 实窗需要先合入 TB-206")
        frozen["mediawriter"] = extra.sources(list(MEDIA_APPS), mediawriter_root=mediawriter_root)
    return frozen


def signature(mediawriter_root=None):
    try:
        from tools.desktop_session.host import HERE, tree_digest
    except ModuleNotFoundError as exc:
        raise ValueError("联合采集需先合入 TB-189 的桌面工具") from exc

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    harness_path(HERE)
    require(not git("status", "--porcelain", "--", "tools", "tests", "themebridge", "bin",
                    "builtins", "engines", "tokens.json"), "请先提交受测程序和验收工具")
    require(BUNDLE.is_dir() and not BUNDLE.is_symlink() and all(
        not f.is_symlink() or f.resolve().is_relative_to(BUNDLE) for f in BUNDLE.rglob("*")),
        "需要当前工作树的完整构建，构建链接不得指向外部")
    subprocess.run([sys.executable, "tools/build.py", "--check", "--kirigami", "on"], cwd=ROOT, check=True)
    paths = [SYSTEM, Path("/usr/share/dbus-1/services/org.gnome.Nautilus.service")]
    for name, app in APPS.items():
        program = shutil.which(name)
        require(program, f"未找到应用 {name}")
        paths.extend((Path(program).resolve(), Path("/usr/share/applications") / (app.desktop + ".desktop")))
    return dict(commit=git("rev-parse", "HEAD"), build=build_id(BUNDLE), bundle=tree_digest(BUNDLE),
                harness=tree_digest(HERE), kernel=os.uname().release,
                additional=additional_signature(mediawriter_root), root=str(ROOT),
                binaries={str(p): checksum(p) for p in paths})


def command(group, dest, legacy, fixture, mediawriter_root=None):
    python = [sys.executable, "-m"]
    if group in PROFILES:
        request = application_plan(group)
        extra = ["--qtadwaita", legacy] if group in NEGATIVE else []
        return [*python, "tools.takeover", "--profile", group, "--apps", *request["apps"],
                "--styles", *request["styles"], "--entries", *request["entries"], *extra, "--output", dest]
    if group in MEDIAWRITER:
        require(mediawriter_root, "普通 Quick 实窗需要 --mediawriter-root")
        return [*python, "tools.takeover.additional", "--profile", MEDIAWRITER[group],
                "--require-activation", "--apps", "mediawriter", "--entries", "menu", "terminal",
                "--mediawriter-root", mediawriter_root, "--output", dest]
    if group in ADDITIONAL:
        return [*python, "tools.takeover.additional", "--profile", ADDITIONAL[group],
                "--require-activation", "--output", dest]
    if group == "faults":
        return [*python, "tools.takeover.faults", "--require-scope", "--output", dest]
    if group in MODES:
        require(fixture is not None, "桌面实测需明确指定本地可信的 --fixture")
        return [*python, "tools.desktop_session", "--fixture", fixture, "--mode", group, "--output", dest]
    require(group == "checks", "未知场景")
    return [*python, "tools.takeover.acceptance.checks", dest]


def environment(home):
    return dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=str(home), TMPDIR=str(home),
                GSETTINGS_BACKEND="memory", DBUS_SESSION_BUS_ADDRESS="disabled:", GTK_A11Y="none",
                PYTHONDONTWRITEBYTECODE="1", XDG_RUNTIME_DIR=str(home),
                **{f"XDG_{k.upper()}_HOME": str(home / k) for k in ("config", "cache", "data", "state")})


def attempts(root, group):
    base = root / group
    if not base.exists():
        return []
    paths = sorted(base.iterdir())
    require(not base.is_symlink() and all(
        p.name == f"{i:04}" and p.is_dir() and not p.is_symlink() for i, p in enumerate(paths, 1)),
        "采集次数或目录不连续")
    return paths


def run(root, groups, legacy, fixture, mediawriter_root=None):
    require(mediawriter_root or not set(groups).intersection(MEDIAWRITER), "普通 Quick 实窗需要 --mediawriter-root")
    expected = plan(mediawriter=bool(mediawriter_root))
    require(groups and len(set(groups)) == len(groups) and set(groups) <= set(expected["groups"]), "场景未知或重复")
    require(fixture or not set(groups).intersection(MODES), "桌面实测需要 --fixture")
    frozen = signature(mediawriter_root)
    if mediawriter_root or set(groups).intersection(ADDITIONAL):
        require(frozen.get("additional"), "附加应用采集需先合入 TB-203")
    if "apps" in groups:
        from tools.desktop_session.protocol import MODES as available
        require("apps" in available, "GNOME 多应用实测需先合入 TB-201 与 TB-202")
    manifest = dict(signature=frozen, plan=expected)
    if not root.exists():
        root.mkdir(parents=True)
        write(root / "manifest.json", manifest)
    else:
        require(read(root / "manifest.json") == manifest, "联合计划、程序或构建已变化，需新建验收目录")
    passed = True
    for group in groups:
        attempt = root / group / f"{len(attempts(root, group)) + 1:04}"
        dest = attempt / "raw"
        print(f"采集 {group}，见 {attempt}", flush=True)
        attempt.mkdir(parents=True)
        if group == "checks":
            dest.mkdir()
        write(attempt / "start.json", dict(group=group, signature=frozen))
        args = command(group, dest, legacy, fixture, mediawriter_root)
        with TemporaryDirectory(prefix=".acceptance-", dir=BUILD) as home, (attempt / "run.log").open("xb") as log:
            result = subprocess.run(args, cwd=ROOT, env=environment(Path(home)), stdout=log, stderr=subprocess.STDOUT)
        sealed = records(dest)
        after = signature(mediawriter_root)
        changed = [key for key, value in frozen.items() if after[key] != value]
        require(not changed, "采集结束时以下项目已变化，" + "、".join(changed))
        write(attempt / "end.json", dict(group=group, signature=frozen, code=result.returncode, records=sealed))
        if result.returncode:
            passed = False
            print(f"{group} 返回 {result.returncode}，原始证据已保留", flush=True)
    return passed
