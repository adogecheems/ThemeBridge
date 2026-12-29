# SPDX-License-Identifier: GPL-3.0-or-later
"""仅在独立构建副本中注入可重现的资源故障。"""

CASES = {"qt-path": ("qt6", "qbittorrent"),
         "kirigami": ("kirigami", "kdeconnect-app"),
         "gtk3": ("gtk3", None),
         "gtk4-import": ("libadwaita", "nautilus"),
         "gtk4-replaced": ("libadwaita", "nautilus")}
MANUAL = {"kirigami", "gtk3", "gtk4-replaced"}
