// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.ApplicationWindow {
    // Native Basic fallbacks and application content inherit this palette.
    palette.window: Adw.window
    palette.base: Adw.view
    palette.alternateBase: Qt.tint(Adw.view, Qt.rgba(Adw.text.r, Adw.text.g, Adw.text.b, 0.04))
    palette.windowText: Adw.text
    palette.text: Adw.text
    palette.placeholderText: Adw.muted
    palette.button: Adw.button
    palette.buttonText: Adw.text
    palette.highlight: Adw.primary
    palette.highlightedText: Adw.accentText
    palette.accent: Adw.accent
    palette.brightText: Adw.accentText
    palette.link: Adw.ink
    palette.mid: Adw.border
    palette.dark: Adw.workspace
    palette.light: Adw.base
    palette.disabled.windowText: Adw.disabled
    palette.disabled.buttonText: Adw.disabled
    palette.disabled.text: Adw.disabled
}
