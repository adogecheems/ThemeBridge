# SPDX-License-Identifier: GPL-3.0-or-later
"""打包可信的一次性客体，记录虚拟显示、登录结果和脱机复核所需的原始信息。"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import time

from .activation import NAME, service_file
from .display import Display, device_colors, kde_target, pointed, window_sample
from .protocol import APPS_MODES, GUEST, PREFIX, check, digest, schedule, validate_actions, validate_sessions, write

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUNDLE = ROOT / "build/bundle"


def tree_digest(folder):
    files = hashlib.sha256()
    for entry in sorted(folder.rglob("*")):
        if entry.is_file() and "__pycache__" not in entry.parts:
            files.update(entry.relative_to(folder).as_posix().encode() + b"\0")
            files.update(digest(entry).encode())
    return files.hexdigest()


def executable(fixture, kernel):
    program = fixture / "qemu/usr/bin/qemu-system-x86_64"
    check(program.is_file() and os.access(program, os.X_OK), "镜像中缺少 QEMU 可执行文件")
    check(kernel.is_file() and os.access("/dev/kvm", os.R_OK | os.W_OK), "需要当前内核及用户可用的 KVM")
    return program


def choose_login(config, mode):
    first = schedule(mode)[0][0]
    lines = config.read_text().splitlines()
    check(lines.count("AutomaticLogin=fresh") == 1 and "AutomaticLoginEnable=True" in lines
          and sum(row.startswith("AutomaticLogin=") for row in lines) == 1, "测试镜像未使用默认登录账号")
    lines[lines.index("AutomaticLogin=fresh")] = "AutomaticLogin=" + first
    config.write_text("\n".join(lines) + "\n")


def pack(fixture, dest, mode):
    from tools.takeover.contract import build_id

    sp.run([sys.executable, "tools/build.py", "--check", "--kirigami", "on"], cwd=ROOT, check=True)
    rev = sp.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    paths = ["bin", "builtins", "engines", "themebridge", "tokens.json"]
    if mode in APPS_MODES:
        paths.append("tools/takeover/harbor.tbtheme")
    sp.run(["git", "diff", "--exit-code", "HEAD", "--", *paths], cwd=ROOT, check=True)
    source = fixture / "initram"
    check((source / "init").is_file() and (source / "rootfs/opt/setup").is_file(), "未找到受信任的测试客体")
    image = dest / "guest.cpio"
    inputs = dict(commit=rev, bundle=tree_digest(BUNDLE), build=build_id(BUNDLE),
                  foreground=5, harness=tree_digest(HERE), activationReview=(ROOT / "themebridge/session.py").is_file())
    with TemporaryDirectory(dir=dest, prefix=".pack-") as folder:
        tree = Path(folder) / "initram"
        shutil.copytree(source, tree, symlinks=True)
        opt = tree / "rootfs/opt"
        check(opt.resolve() == opt and opt.is_dir(), "无效的客体文件夹")
        login = tree / "rootfs/etc/gdm/custom.conf"
        check(login.resolve() == login, "登录配置不可指向测试副本之外")
        choose_login(login, mode)
        for user in {account for account, _ in schedule(mode)}:
            data = tree / "rootfs/home" / user / ".local/share"
            services = data / "dbus-1/services"
            check(services.resolve() == services, "总线服务仅可写入客体副本")
            services.mkdir(parents=True, exist_ok=True)
            with (services / f"{NAME}.service").open("x") as handle:
                handle.write(service_file("/opt/session/guest.py"))
            extensions = data / "gnome-shell/extensions"
            check(extensions.resolve() == extensions, "观察器仅可写入客体副本")
            shutil.copytree(HERE / "foreground", extensions / "foreground@themebridge.test")
        for wrapper in ("probe", "supervisor"):
            (opt / wrapper).unlink(missing_ok=True)
            shutil.copyfile(HERE / wrapper, opt / wrapper)
        task = opt / "session"
        task.mkdir()
        for name in ("guest.py", "protocol.py", "supervisor.py", "activation.py",
                     "app_guest.py", "app_plan.py", "app_geometry.py", "app_focus.py"):
            shutil.copyfile(HERE / name, task / name)
        (task / "mode").write_text(mode + "\n")
        write(task / "source.json", inputs)
        project = opt / "tb"
        check(not project.exists() and not project.is_symlink(), "模板应移除旧的 opt/tb，不能叠加源码或产物")
        project.mkdir()
        archive = sp.check_output(["git", "archive", rev, *paths], cwd=ROOT)
        sp.run(["tar", "xf", "-"], input=archive, cwd=project, check=True)
        shutil.copytree(BUNDLE, project / "build/bundle", symlinks=True)
        check(tree_digest(project / "build/bundle") == inputs["bundle"]
              and build_id(project / "build/bundle") == inputs["build"], "打包后的主题资源发生变化")
        check(tree_digest(HERE) == inputs["harness"], "打包期间采集程序已改变")
        entries = sp.check_output(["find", ".", "-print0"], cwd=tree)
        with image.open("xb") as stream:
            sp.run(["cpio", "--quiet", "--null", "--owner=0:0", "-o", "-H", "newc"],
                       cwd=tree, input=entries, stdout=stream, check=True)
    write(dest / "plan.json", dict(mode=mode, order=schedule(mode), **inputs,
                                    kernel=os.uname().release, image=digest(image)))
    return image


def command(program, fixture, image, address, kernel):
    return [program, "-L", fixture / "qemu/usr/share/qemu", "-machine", "q35,accel=kvm", "-cpu", "host",
            "-smp", "2", "-m", "1664", "-nodefaults", "-no-user-config", "-nic", "none",
            "-device", "virtio-vga", "-device", "virtio-tablet-pci", "-device", "virtio-rng-pci", "-display", "none",
            "-monitor", "none", "-serial", "stdio", "-qmp", f"unix:{address},server=on,wait=off",
            "-no-reboot", "-kernel", kernel, "-initrd", image,
            "-append", ("console=ttyS0 loglevel=4 systemd.show_status=error systemd.firstboot=no "
                        "systemd.mask=serial-getty@ttyS0.service panic=-1 " + GUEST),
            "-virtfs", "local,path=/usr,mount_tag=usr,security_model=none,readonly=on"]


def serial(process, dest, display, limit):
    buffer = b""
    images = {}
    deadline = time.monotonic() + limit
    with (dest / "serial.log").open("xb") as log:
        while True:
            check(time.monotonic() < deadline, "超时，未取得完整的注销和登录证据")
            if not select.select([process.stdout], [], [], 2)[0]:
                continue
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:
                break
            log.write(chunk)
            log.flush()
            buffer += chunk
            while b"\n" in buffer:
                row, buffer = buffer.split(b"\n", 1)
                if not row.startswith(PREFIX.encode()):
                    continue
                event = json.loads(row[len(PREFIX):])
                kind = event["kind"]
                print(kind, event.get("index", ""), event.get("phase", ""), event.get("action", ""), flush=True)
                if kind == "request":
                    index, action = event["index"], event["action"]
                    if "app" in event:
                        from .app_display import interact
                        captures = interact(display, index, action, event["app"])
                    else:
                        captures = display.act(index, action)
                    for picture in captures:
                        check(picture["name"] not in images, "同一会话重复取样")
                        images[picture["name"]] = picture["sha256"]
                    write(dest / "images.json", images)
                    message = f"TBOK {index} {action}"
                    if "app" in event:
                        message += " " + json.dumps({r["name"]: r["sha256"] for r in captures})
                    process.stdin.write((message + "\n").encode())
                    process.stdin.flush()
    check(process.wait(timeout=15) == 0, "虚拟机异常退出")


def execute(fixture, dest, mode):
    if mode in APPS_MODES:
        try:
            from .app_images import measure, ready_for_input
        except ImportError as error:
            raise ValueError("多应用模式需要同一工作树中的图像复核工具") from error
    kernel = Path("/usr/lib/modules") / os.uname().release / "vmlinuz"
    program = executable(fixture, kernel)
    image = pack(fixture, dest, mode)
    env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=str(dest),
               LD_LIBRARY_PATH=str(fixture / "qemu/usr/lib"), QEMU_MODULE_DIR=str(fixture / "qemu/usr/lib/qemu"))
    with TemporaryDirectory(prefix="tb-session-", dir="/tmp") as directory:
        address = Path(directory) / "qmp"
        with sp.Popen(command(program, fixture, image, address, kernel), cwd=dest, env=env, stdin=sp.PIPE,
                      stdout=sp.PIPE, stderr=sp.STDOUT) as process:
            try:
                with closing(Display(address, dest)) as display:
                    per_login = 900 if mode in APPS_MODES else 470
                    serial(process, dest, display, per_login * len(schedule(mode)) + 180)
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=8)
                    except sp.TimeoutExpired:
                        process.kill()
                        process.wait()


def validate_source(plan, boot):
    version = plan.get("foreground", 1)
    check(version in (4, 5) or version in (1, 2, 3) and plan["mode"] == "smoke",
          "缺少菜单、Shell 和总线实测版本")
    if version == 5:
        expected = {key: plan[key] for key in ("commit", "bundle", "build", "foreground", "harness", "activationReview")}
        check(boot.get("source") == expected, "串口与计划的源码、构建或工具摘要不符")
    else:
        check("source" not in boot, "串口证据版本与计划不符")
    return version


def verify(dest):
    plan = json.loads((dest / "plan.json").read_text())
    mode = plan["mode"]
    check([list(pair) for pair in schedule(mode)] == plan["order"], "登录计划与模式不符")
    check(digest(dest / "guest.cpio") == plan["image"], "启动镜像与计划不符")
    rows = (dest / "serial.log").read_text(errors="replace").splitlines()
    # 串口可能直接在 systemd 的启动终端转义序列后收到首条记录。
    events = []
    for row in rows:
        left, tag, payload = row.partition(PREFIX)
        if tag and (not left or not events and left.endswith("\x1b" + chr(92))):
            events.append(json.loads(payload))
    check(bool(events) and events[0]["kind"] == "boot" and events[0]["mode"] == mode
          and events[0]["kernel"] == plan["kernel"], "缺少本次系统启动记录")
    for event in events:
        if event["kind"] == "failure":
            raise ValueError(f"客体报告失败，{event['reason'][-320:]}，见 serial.log")
    version = validate_source(plan, events[0])
    if mode in APPS_MODES:
        from .app_review import verify_apps
        return verify_apps(dest, plan, events)
    cursor, records, shots = 1, [], set()
    for i, (user, phase) in enumerate(schedule(mode)):
        expect = ["start"]
        menu = phase != "apply"
        if menu:
            expect += ["request", "request"]
        expect += ["session", "logout"]
        group = events[cursor:cursor + len(expect)]
        cursor += len(expect)
        check([row["kind"] for row in group] == expect and all(row["index"] == i for row in group),
              f"第 {i + 1} 次登录记录不完整")
        check((group[0]["account"], group[0]["phase"]) == (user, phase), "账号顺序有误")
        data, logout = group[-2]["data"], group[-1]
        if version >= 5:
            validate_actions(data, activation=plan["activationReview"])
        records.append(data)
        check(logout["session"] == data["session"]["Id"]
              and logout["retained"] == (mode == "rapid" and phase in ("apply", "active")), "注销记录不符")
        if menu:
            check([row["action"] for row in group[1:3]] == ["menu", "window"], "菜单动作不完整")
            shots.update(f"{i:02}-{name}.png" for name in ("menu", "window"))
            if version >= 2:
                shots.add(f"{i:02}-point.png")
    check(events[cursor:] == [{"kind": "done", "count": len(records)}], "各账号未完成注销")
    images = json.loads((dest / "images.json").read_text())
    check(set(images) == shots, "菜单或应用原图清单不完整")
    colors = {}
    for name, signature in images.items():
        check(digest(dest / name) == signature, "原图已变化 " + name)
        if name.endswith("-menu.png"):
            target = kde_target(dest / name)
            if version >= 2:
                check(pointed(dest / name.replace("-menu", "-point"), target), "缺少正确菜单位置的悬停")
                view = records[int(name[:2])]["menu"]["before"]
                check(view["client"] == 0, "没有取得 Wayland 原生窗口")
                check(all(abs(x - y) <= 3 for x, y in zip(view["pointer"], target, strict=True)),
                      "实际点击位置与搜索结果不符")
        elif name.endswith("-window.png"):
            check(window_sample(dest / name), "没有可核实的分栏窗口 " + name)
    pending = validate_sessions(mode, records, processes=version >= 4)
    for i, record in enumerate(records):
        if "menu" in record:
            name = f"{i:02}-window.png"
            colors[name] = device_colors(dest / name, record["menu"]["before"]["frame"])
            if version >= 3:
                check("env" in record["menu"], "本次采集缺少菜单实例环境")
    failed = assess_windows(records, colors, pending)
    state = "failed" if failed else "pending" if pending else "captured"
    result = dict(mode=mode, commit=plan["commit"], records=records, images=images, colors=colors,
                  status=state, conflicts=pending)
    if version >= 5:
        result.update(events[0]["source"])
    write(dest / "results.json", result)
    check(not failed, "设备页实测分区与预期不符，配置与取色分别见 results.json")
    return result


def assess_windows(records, colors, warnings):
    """按入口给出结论。快速重登的失败保留，不能由完整登录覆盖。"""
    failed = False
    for index, record in enumerate(records):
        if "menu" not in record:
            continue
        phase = record["phase"]
        active = phase in ("active", "quick-apply")
        actual = colors[f"{index:02}-window.png"]
        actual["expectedSoft"] = active
        issues = []
        if record["menu"]["plugins"] != (["kirigami", "quick", "widgets"] if active else []):
            issues.append("plugins")
        if actual["matchesSoft"] != active:
            issues.append("colors")
        if phase == "quick-restore":
            # 同一账号随后完整登录，实际验证恢复到原有配色，避免把其他回退当成恢复。
            reference = colors[f"{index + 1:02}-window.png"]
            if actual["measured"] != reference["measured"]:
                issues.append("restoredColors")
        if issues:
            actual["verdict"] = "conflict"
            warnings.append(dict(account=record["account"], phase=phase, source="menu", keys=issues))
            failed = True
        elif any(w["phase"] == phase and w["source"] in ("menu", "config") for w in warnings):
            actual["verdict"] = "pending"
        elif phase == "smoke":
            actual["verdict"] = "baseline"
        else:
            actual["verdict"] = "effective" if active else "restored"
    return failed
