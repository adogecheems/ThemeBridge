# SPDX-License-Identifier: GPL-3.0-or-later
"""Engine names and artifact paths shared by the builder and installed manager."""

ENGINES = {
    "ThemeBridge GTK": {"gtk3": "GTK 3", "gtk4": "GTK 4"},
    "ThemeBridge Qt": {"qt5": "Qt 5 Widgets", "qt6": "Qt 6 Widgets", "quick": "Qt Quick 6"},
}
QT_STYLE = "ThemeBridgeQt"
QT_QML = f"qt/qml/{QT_STYLE}"
QT_PLUGINS = {
    "qt5": "qt/qt5/styles/libthemebridgeqt5.so",
    "qt6": "qt/qt6/styles/libthemebridgeqt6.so",
    "quick": f"{QT_QML}/Theme/libthemebridgeqttheme.so",
}
