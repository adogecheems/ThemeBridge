# SPDX-License-Identifier: GPL-3.0-or-later
"""核对 GTK 登录设置。移除 GTK 适配器后，核心仍能按部署记录撤回登录文件。"""
import os
from pathlib import Path

from .engines import GTK3_MODULE, GTK4_LOADER, GTK4_MODULE

LOGIN_FILE = "99-themebridge-gtk3.conf"
LATE_LOGIN_FILE = "zz-themebridge-gtk3.conf"


def has_gtk4(bundle):
    # 兼容只有 GTK 3 按住模块的旧部署。新包的完整性由构建检查和部署预检核实。
    return any((bundle / name).exists() for name in (GTK4_LOADER, GTK4_MODULE))


def login_environment(bundle, *, clear_theme=False, gtk4=False):
    # GTK3_MODULES 仅由 GTK 3 加载，保留已有的模块列表。
    text = ('# Managed by ThemeBridge\n'
            f'GTK3_MODULES="{bundle / GTK3_MODULE}${{GTK3_MODULES:+:$GTK3_MODULES}}"\n')
    if gtk4:
        folder = (bundle / GTK4_LOADER).parent
        text += f'GIO_EXTRA_MODULES="{folder}${{GIO_EXTRA_MODULES:+:$GIO_EXTRA_MODULES}}"\n'
    # 生成器忽略空赋值。仅在用户确认接管已有强制主题时，令展开结果为空。
    return text + ('GTK_THEME="${GTK_THEME:+}"\n' if clear_theme else "")


def managed_login(config, state):
    """返回唯一受管文件及原始内容。未接管模块的旧记录不拥有同名文件。"""
    if "gtk3_module" not in state:
        if "gtk_login" in state or "gtk_clear_theme" in state or "gtk4_module" in state:
            raise RuntimeError("GTK 登录记录缺少模块归属，已保留原配置")
        return None
    filename = state.get("gtk_login", LOGIN_FILE)
    if (state["gtk3_module"] is not True or "gtk" not in state.get("providers", ("gtk",))
            or ("gtk4_module" in state and ("gtk_login" not in state or state["gtk4_module"] is not True))
            or filename not in (LOGIN_FILE, LATE_LOGIN_FILE)
            or ("gtk_clear_theme" in state and ("gtk_login" not in state or state["gtk_clear_theme"] is not True))):
        raise RuntimeError("GTK 登录文件记录无效，已保留原配置")
    bundle = Path(state["bundle"])
    if not bundle.is_absolute() or any(ch in str(bundle) for ch in '\n\r:"`$%\\'):
        raise RuntimeError("GTK 模块路径无效，已保留原配置")
    path = config / "environment.d" / filename
    if path.parent.is_symlink():
        raise RuntimeError("登录配置目录是符号链接，已保留原配置")
    return path, login_environment(bundle, clear_theme=state.get("gtk_clear_theme", False),
                                   gtk4=state.get("gtk4_module", False))


def _modules(value):
    # 第三方模块可与事件模块共存。同名旧库或同时经 GTK_MODULES 加载须单独排查。
    return [part for part in value.split(os.pathsep)
            if Path(part).name in (Path(GTK3_MODULE).name, "themebridge-gtk3")]


def entry_mismatch(bundle, framework, env):
    if framework not in ("gtk3", "gtk4", "libadwaita"):
        raise ValueError("未知 GTK 框架")
    keys = ["GTK_THEME"] if env.get("GTK_THEME") else []
    if framework == "gtk3":
        if _modules(env.get("GTK3_MODULES", "")) != [str(bundle / GTK3_MODULE)]:
            keys.append("GTK3_MODULES")
        if _modules(env.get("GTK_MODULES", "")):
            keys.append("GTK_MODULES")
    elif has_gtk4(bundle):
        expected = (bundle / GTK4_LOADER).parent
        folders = [Path(value) for value in env.get("GIO_EXTRA_MODULES", "").split(os.pathsep) if value]
        if (not folders or folders[0] != expected or folders.count(expected) != 1
                or any((p / Path(GTK4_LOADER).name).exists() for p in folders[1:])):
            keys.append("GIO_EXTRA_MODULES")
    return tuple(keys)


def entry_evidence(target, env, *, after_login=False):
    """仅核对此入口实际继承的环境。主题名、文件内容和目标控件须另外核实。"""
    if env is None or target.entry == "unknown":
        return target.evidence("entry", "unknown", "未能核实此入口继承的 GTK 设置")
    wrong = entry_mismatch(Path(target.bundle), target.framework, env)
    if not wrong:
        return target.evidence("entry", "match", "此入口的 GTK 环境与接管设置相符")
    if not after_login and wrong == ("GIO_EXTRA_MODULES",) and not env.get("GIO_EXTRA_MODULES"):
        return target.evidence("entry", "relogin", "此入口尚未继承 GTK 4 设置模块")
    if not after_login and wrong == ("GTK3_MODULES",) and not _modules(env.get("GTK3_MODULES", "")):
        return target.evidence("entry", "relogin", "此入口尚未继承 GTK 3 事件模块设置")
    scope = "重新登录后，普通终端的 " if after_login and target.entry == "terminal" else "此入口的 "
    return target.evidence("entry", "conflict", scope + "、".join(wrong) + " 与部署不符")
