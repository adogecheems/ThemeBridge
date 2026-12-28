# SPDX-License-Identifier: GPL-3.0-or-later
"""即使移除 GTK 适配器，也能从上次部署的程序路径核对并撤销登录设置。"""
from .engines import GTK3_MODULE


def login_environment(bundle):
    # GTK3_MODULES 仅由 GTK 3 加载，保留已有的模块列表。
    return ('# Managed by ThemeBridge\n'
            f'GTK3_MODULES="{bundle / GTK3_MODULE}${{GTK3_MODULES:+:$GTK3_MODULES}}"\n')
