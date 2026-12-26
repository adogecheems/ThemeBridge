// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "tokens.h"
#include <QObject>
#include <QFont>
#include <optional>
#include <QPalette>

struct _GSettings;

// These roles are also the public API of the ThemeBridgeQt.Theme QML singleton.
struct ThemeBridgeColors
{
    static constexpr int apiVersion = ThemeBridgeTokens::apiVersion;
    QString requestedDrawingStyle, drawingStyle, drawingFallbackReason;
    QString variant, requestedTheme, styleId, fallbackReason, validationField;
    bool dark = false, highContrast = false;
    int duration = 120;
    int radius = 0, cardRadius = 0, controlHeight = 0, barHeight = 0;
    static constexpr int indicatorSize = 20, switchWidth = 46, switchHeight = 26;
    QColor search;
    QColor window, workspace, base, view, text, muted, disabled, button, field, border, bar, sidebar;
    QColor hover, pressed, selectionOverlay, selected, selectedHover, sidebarSelected, selectedText;
    QColor buttonHover, buttonPressed, accent, accentText, accentHover, accentPressed;
    QColor primary, primaryHover, primaryPressed, ink, focus, fieldFocus;
    QColor thumb, track, trough, troughHover, troughPressed, knob;

    static ThemeBridgeColors from(const QString &name, bool dark, bool highContrast, bool animate,
                          const QString &gtkTheme);
    QPalette palette() const;
};

class ThemeBridgeTheme final : public QObject
{
    Q_OBJECT
    _GSettings *interfaceSettings = nullptr;
    _GSettings *accessibility = nullptr;
    QString appliedIcons;
    ThemeBridgeColors current;
    void refresh();
public:
    explicit ThemeBridgeTheme(QObject *parent = nullptr);
    ~ThemeBridgeTheme() override;
    std::optional<QFont> desktopFont() const;
    const ThemeBridgeColors &colors() const { return current; }

#define THEMEBRIDGE_ROLE(type, role) Q_PROPERTY(type role READ role NOTIFY changed) \
    type role() const { return current.role; }
    THEMEBRIDGE_ROLE(int, apiVersion)
    THEMEBRIDGE_ROLE(QString, requestedDrawingStyle)
    THEMEBRIDGE_ROLE(QString, drawingStyle)
    THEMEBRIDGE_ROLE(QString, drawingFallbackReason)
    THEMEBRIDGE_ROLE(QString, variant)
    THEMEBRIDGE_ROLE(QString, requestedTheme)
    THEMEBRIDGE_ROLE(QString, styleId)
    THEMEBRIDGE_ROLE(QString, fallbackReason)
    THEMEBRIDGE_ROLE(QString, validationField)
    THEMEBRIDGE_ROLE(bool, dark)
    THEMEBRIDGE_ROLE(bool, highContrast)
    THEMEBRIDGE_ROLE(int, duration)
    THEMEBRIDGE_ROLE(int, radius)
    THEMEBRIDGE_ROLE(int, cardRadius)
    THEMEBRIDGE_ROLE(int, controlHeight)
    THEMEBRIDGE_ROLE(int, barHeight)
    THEMEBRIDGE_ROLE(int, indicatorSize)
    THEMEBRIDGE_ROLE(int, switchWidth)
    THEMEBRIDGE_ROLE(int, switchHeight)
    THEMEBRIDGE_ROLE(QColor, window)
    THEMEBRIDGE_ROLE(QColor, workspace)
    THEMEBRIDGE_ROLE(QColor, base)
    THEMEBRIDGE_ROLE(QColor, view)
    THEMEBRIDGE_ROLE(QColor, sidebarSelected)
    THEMEBRIDGE_ROLE(QColor, text)
    THEMEBRIDGE_ROLE(QColor, muted)
    THEMEBRIDGE_ROLE(QColor, disabled)
    THEMEBRIDGE_ROLE(QColor, button)
    THEMEBRIDGE_ROLE(QColor, field)
    THEMEBRIDGE_ROLE(QColor, search)
    THEMEBRIDGE_ROLE(QColor, border)
    THEMEBRIDGE_ROLE(QColor, bar)
    THEMEBRIDGE_ROLE(QColor, sidebar)
    THEMEBRIDGE_ROLE(QColor, hover)
    THEMEBRIDGE_ROLE(QColor, buttonHover)
    THEMEBRIDGE_ROLE(QColor, buttonPressed)
    THEMEBRIDGE_ROLE(QColor, pressed)
    THEMEBRIDGE_ROLE(QColor, selectionOverlay)
    THEMEBRIDGE_ROLE(QColor, selected)
    THEMEBRIDGE_ROLE(QColor, selectedHover)
    THEMEBRIDGE_ROLE(QColor, selectedText)
    THEMEBRIDGE_ROLE(QColor, accent)
    THEMEBRIDGE_ROLE(QColor, accentHover)
    THEMEBRIDGE_ROLE(QColor, accentPressed)
    THEMEBRIDGE_ROLE(QColor, accentText)
    THEMEBRIDGE_ROLE(QColor, primary)
    THEMEBRIDGE_ROLE(QColor, primaryHover)
    THEMEBRIDGE_ROLE(QColor, primaryPressed)
    THEMEBRIDGE_ROLE(QColor, ink)
    THEMEBRIDGE_ROLE(QColor, focus)
    THEMEBRIDGE_ROLE(QColor, fieldFocus)
    THEMEBRIDGE_ROLE(QColor, thumb)
    THEMEBRIDGE_ROLE(QColor, track)
    THEMEBRIDGE_ROLE(QColor, trough)
    THEMEBRIDGE_ROLE(QColor, troughHover)
    THEMEBRIDGE_ROLE(QColor, troughPressed)
    THEMEBRIDGE_ROLE(QColor, knob)
#undef THEMEBRIDGE_ROLE
signals:
    void changed();
};
