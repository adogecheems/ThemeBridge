# SPDX-License-Identifier: GPL-3.0-or-later
"""普通 GTK 和 Qt 应用入口。客体只需复制本目录。"""
from .routes import FRAMEWORKS, ROUTES

__all__ = ("FRAMEWORKS", "ROUTES", "audit")


def audit(root, *, require_activation=False):
    """与独立客体共用入口表，主机离线复核时才加载实测依赖。"""
    from .review import audit as read_records
    return read_records(root, require_activation=require_activation)
