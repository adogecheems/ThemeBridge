#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""在独立用户目录中采集主题迁移耗时，并调用现有视觉检查。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
BUNDLE = BUILD / "bundle"
LIBRARIES = ("gtk+-3.0", "gtk4", "libadwaita-1", "Qt5Widgets", "Qt6Widgets", "Qt6QuickControls2")


def new_output(path):
    path = path.absolute()
    if (path == BUILD or not path.is_relative_to(BUILD) or path.is_relative_to(BUNDLE)
            or path.resolve() != path):
        raise ValueError("请在本项目 build/ 下选择新目录，不能使用 bundle、上级路径或符号链接")
    path.mkdir(parents=True)
    return path


def isolated_env(home):
    env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=str(home), TMPDIR=str(home),
               XDG_RUNTIME_DIR=str(home), GSETTINGS_BACKEND="keyfile", DBUS_SESSION_BUS_ADDRESS="disabled:")
    for key in ("CONFIG", "DATA", "CACHE", "STATE"):
        env[f"XDG_{key}_HOME"] = str(home / key.lower())
    return env


def measure(source, style, accent, scheme):
    # core 在导入时就加载个人目录，GLib 也会缓存设置后端。只允许在全新的子进程中导入。
    home = Path.home()
    if (home.parent != BUILD or not home.name.startswith(".tb54-") or home.resolve() != home
            or not isolated_env(home).items() <= os.environ.items() or any(home.iterdir())):
        raise RuntimeError("计时必须使用工具创建的独立临时环境")
    sys.path.insert(0, str(ROOT))
    from themebridge import core
    from themebridge.integration import DesktopIntegration

    times = {}

    def timed(key, operation, *args, **kwargs):
        start = perf_counter_ns()
        result = operation(*args, **kwargs)
        times[key] = (perf_counter_ns() - start) / 1_000_000
        return result

    app = DesktopIntegration(core.Desktop())
    mode = f"prefer-{scheme}"
    app.desktop.write({"accent-color": accent, "color-scheme": mode})
    before = app.desktop.explicit()
    if source:
        timed("import", core.import_theme, source)
        if not core.is_imported(style):
            raise RuntimeError(f"导入后找不到 {style}")
    dark = scheme == "dark"
    expected = core.theme_name(accent, dark, style)
    core.check_engine(BUNDLE, style)
    preview = timed("prepare_theme", core.prepare_theme, BUNDLE, home / "preview", accent, dark, style)
    if preview.name != expected or app.desktop.explicit() != before or app.integrated:
        raise RuntimeError("预览主题不符或更改了桌面集成")

    name = timed("apply", app.apply, style=style)
    try:
        link = app.data / "themes" / expected
        settings = {"gtk-theme": expected, "accent-color": accent, "color-scheme": mode}
        if (name != expected or app.desktop.current() != settings or not link.is_symlink()
                or not app.integrated or not app.autostart.is_file()
                or not app.environment.is_file() or not app.css.is_file()):
            raise RuntimeError(f"{style} 隔离应用或配置同步失败")
        files = ["gtk-3.0/gtk.css", "gtk-4.0/gtk.css", "gtk-4.0/tokens.css"]
        if source:
            files.append("themebridge.json")
        deployed = link
        if app.state().get("gtk_entry"):
            deployed = BUNDLE / "themes" / expected
            for version in ("gtk-3.0", "gtk-4.0"):
                for sheet in ("gtk.css", "gtk-dark.css"):
                    uri = (deployed / version / sheet).as_uri()
                    if (link / version / sheet).read_text() != f'@import url("{uri}");\n':
                        raise RuntimeError(f"{style} 入口没有指向本次构建")
        for file in files:
            if (preview / file).read_bytes() != (deployed / file).read_bytes():
                raise RuntimeError(f"{style} 的预览与隔离应用资源不一致，{file}")
    finally:
        restored = timed("restore", app.restore)
    if (not restored or app.desktop.explicit() != before or any((app.data / "themes").glob("*"))
            or any(p.exists() for p in (app.runtime, app.environment, app.autostart, app.css))):
        raise RuntimeError(f"{style} 未完整恢复")
    if source:
        saved = core.theme_folder() / Path(source).name
        if json.loads(saved.read_text()) != json.loads(Path(source).read_text()):
            raise RuntimeError(f"{style} 恢复后导入文件发生变化")
    return {"gtkTheme": expected, "ms": times}


def sample(source, style, accent, scheme):
    with tempfile.TemporaryDirectory(dir=BUILD, prefix=".tb54-") as tmp:
        result = subprocess.check_output(
            [sys.executable, "-I", "-B", __file__, "--sample", str(source or ""), style, accent, scheme],
            cwd=ROOT, env=isolated_env(Path(tmp)), text=True, timeout=90)
    return json.loads(result)


def timings(source, style, accent, scheme, repeat):
    runs = [sample(source, style, accent, scheme) for _ in range(repeat)]
    rows = [run["ms"] for run in runs]
    return dict(style=style, accent=accent, scheme=scheme, gtkTheme=runs[0]["gtkTheme"],
                samplesMs=rows, medianMs={k: median(row[k] for row in rows) for k in rows[0]})


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digest(folder, files=None):
    result = hashlib.sha256()
    for file in sorted(folder.rglob("*") if files is None else files):
        if file.is_symlink():
            # 仅允许构建器生成的包内链接。目标目录本身仍按普通文件逐项核对。
            relative = file.relative_to(folder)
            if (files is None and len(relative.parts) == 3 and relative.match("themes/ThemeBridge-*/shared")
                    and file.readlink() == Path("../../gtk-shared") and file.is_dir()):
                result.update(os.fsencode(relative) + b"\0link:" + os.fsencode(file.readlink()))
                continue
            raise ValueError(f"采集输入含符号链接，{file}")
        if file.is_file():
            result.update(os.fsencode(file.relative_to(folder)) + b"\0" + digest(file).encode())
    return result.hexdigest()


def source_state():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT)

    # 同为未提交状态时，文件内容仍可能发生变化。覆盖已跟踪文件和未忽略的新文件。
    paths = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split(b"\0")
    files = (ROOT / os.fsdecode(path) for path in paths if path)
    return dict(commit=git("rev-parse", "HEAD").decode().strip(),
                dirty=bool(git("status", "--porcelain")), sourceSha256=tree_digest(ROOT, files))


def snapshot_themes(folder):
    folder.mkdir()
    for path in (ROOT / "builtins/adwaita.tbtheme", ROOT / "examples/harbor.tbtheme",
                 ROOT / "examples/paper.tbtheme"):
        shutil.copyfile(path, folder / path.name)
    original = json.loads((folder / "adwaita.tbtheme").read_text())
    copy = original | {"id": "copy", "name": "Adwaita 副本"}
    (folder / "copy.tbtheme").write_text(json.dumps(copy, ensure_ascii=False, indent=2))
    themes = {}
    for path in sorted(folder.glob("*.tbtheme")):
        data = json.loads(path.read_text())
        prefix = "" if data["id"] == "adwaita" else f"user-{data['id']}-"
        themes[path.name] = dict(id=data["id"], version=data["version"], sha256=digest(path),
                                 styles=[prefix + key for key in data["variants"]])
    return themes


def environment():
    versions = {}
    if shutil.which("pkg-config"):
        for name in LIBRARIES:
            info = subprocess.run(["pkg-config", "--modversion", name], text=True, capture_output=True)
            if info.returncode == 0:
                versions[name] = info.stdout.strip()
    return dict(platform=platform.platform(), python=platform.python_version(), pkgConfig=versions,
                locale="C.UTF-8", gsettings="keyfile", sessionBus=False, watcherRunning=False)


def visual_command(output, accent, matrix, baseline):
    cases = ["copies", "contrast", "examples", "examples-contrast", "fallback"] if matrix else ["standard"]
    schemes = ["light", "dark"] if matrix else ["light"]
    scales = ["1", "2"] if matrix else ["1"]
    command = ["tools/check-visual.sh", "--output", str(output / "visual"), "--accent", accent,
               "--case", *cases, "--scheme", *schemes, "--scale", *scales]
    if matrix:
        command.extend(["--apply", "--tolerance", "0"])
    if baseline:
        previous = json.loads((baseline / "report.json").read_text())
        if previous.get("status") != "ok" or not previous.get("visual"):
            raise ValueError("历史采集失败或没有截图，请检查原报告")
        command.extend(["--baseline", str(baseline.absolute() / "visual")])
    return command


def capture(args):
    output = new_output(args.output)
    print(f"本次采集目录 {output}", flush=True)
    source_before = source_state()
    report = dict(scope="matrix" if args.matrix else "smoke", created=datetime.now(timezone.utc).isoformat(),
                  **source_before, environment=environment(), bundleSha256=tree_digest(BUNDLE),
                  repeat=args.repeat, timings=[], visual=None, status="failed")
    try:
        if not args.skip_visual:
            command = visual_command(output, args.accent, args.matrix, args.baseline)
            report["visual"] = dict(command=command, results="visual/results.json")
        subprocess.run([sys.executable, "-B", "tools/build.py", "--check"], cwd=ROOT, check=True)
        report["themes"] = snapshot_themes(output / "themes")
        if args.matrix:
            shutil.copytree(BUNDLE, output / "bundle", symlinks=True)
            if tree_digest(output / "bundle") != report["bundleSha256"]:
                raise RuntimeError("构建副本与原件不一致")
        for filename, theme in report["themes"].items():
            source = None if theme["id"] == "adwaita" else output / "themes" / filename
            for style in theme["styles"]:
                if not args.matrix and style not in ("standard", "user-copy-standard"):
                    continue
                for scheme in (("light", "dark") if args.matrix else ("light",)):
                    print(f"计时 {style} {args.accent} {scheme}，重复 {args.repeat} 次", flush=True)
                    row = timings(source, style, args.accent, scheme, args.repeat)
                    report["timings"].append(row)
        if report["visual"]:
            subprocess.run(report["visual"]["command"], cwd=ROOT, check=True)
            visual = json.loads((output / "visual/results.json").read_text())
            if visual.get("commit") != report["commit"] or visual.get("dirty") != report["dirty"]:
                raise RuntimeError("截图与计时使用了不同的源码状态，请重新采集")
        if tree_digest(BUNDLE) != report["bundleSha256"] or source_state() != source_before:
            raise RuntimeError("采集过程中提交、源码或构建发生变化，请重新采集")
        report["status"] = "ok"
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="本项目 build/ 下未使用的目录")
    parser.add_argument("--repeat", type=int, default=3, help="每组独立计时次数，默认 3")
    accents = json.loads((ROOT / "tokens.json").read_text())["accents"]
    parser.add_argument("--accent", choices=accents, default="teal", help="系统强调色，默认青色")
    parser.add_argument("--matrix", action="store_true", help="扩展至全部样例计时、明暗双缩放截图，保存构建副本")
    visual = parser.add_mutually_exclusive_group()
    visual.add_argument("--skip-visual", action="store_true", help="只计时，不采集截图")
    visual.add_argument("--baseline", type=Path, help="上次成功采集且有截图的输出目录")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("重复次数须为正整数")
    try:
        capture(args)
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--sample"]:
        print(json.dumps(measure(*sys.argv[2:])))
    else:
        main()
