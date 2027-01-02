// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "tokens.h"
#include <QObject>
#include <QFileSystemWatcher>
#include <QJsonObject>
#include <QVariantList>
#include <QFont>
#include <optional>
#include <QPalette>

struct _GSettings;

// Widgets 和 Quick 在实际背景上叠加同一层颜色，按下优先于悬停。
struct ThemeBridgeStates
{
    Q_GADGET
public:
    QColor hover, pressed, selected, selectedHover, selectedPressed;

    Q_INVOKABLE QColor fill(bool active, bool hovered, bool down) const
    {
        if (active)
            return down ? selectedPressed : hovered ? selectedHover : selected;
        return down ? pressed : hovered ? hover : QColor(Qt::transparent);
    }
};

// These roles are also the public API of the ThemeBridgeQt.Theme QML singleton.
struct ThemeBridgeColors
{
    static constexpr int apiVersion = ThemeBridgeTokens::apiVersion;
    QString requestedDrawingStyle, drawingStyle, drawingFallbackReason;
    QJsonObject selection;
    QJsonObject settingsNavigation, settingsLayout;
    QVariantMap lighting;
    QString variant, requestedTheme, styleId, fallbackReason, validationField;
    bool dark = false, highContrast = false, nativeControls = false, tinted = false, layered = false;
    int duration = ThemeBridgeVisual::buttonDuration;
    int buttonTransition = duration, switchTransition = duration;
    int radius = 0, cardRadius = 0, controlHeight = 0, barHeight = 0;
    int compactHeight = 0, compactRadius = 0;
    static constexpr int indicatorSize = ThemeBridgeVisual::indicatorSize, switchWidth = 46, switchHeight = 26;
    QColor windowBase, search, card, header, tabBar, controlText, controlSelectedText, rowSelectedText;
    ThemeBridgeStates rows, navigation, tabs, toggles, cells;
    QColor browse, browseAlternate, listHover, choiceBorder, choiceHover, choicePressed;
    QColor window, workspace, base, view, text, muted, disabled, button, field, border, bar, sidebar;
    QColor secondarySidebar, sidebarBorder, secondarySidebarBorder;
    QColor hover, pressed, selectionOverlay, selected, selectedHover, sidebarSelected, selectedText;
    QColor textSelection, retainedSelection;
    QColor buttonHover, buttonPressed, accent, accentText, accentHover, accentPressed;
    QColor pushButton, pushButtonHover, pushButtonPressed;
    QColor primary, primaryHover, primaryPressed, ink, focus, fieldFocus;
    QColor thumb, track, trough, troughHover, troughPressed, knob;

    static ThemeBridgeColors from(const QString &name, bool dark, bool highContrast, bool animate);
    QPalette palette() const;
};

class ThemeBridgeTheme final : public QObject
{
    Q_OBJECT
    _GSettings *interfaceSettings = nullptr;
    _GSettings *accessibility = nullptr;
    QString appliedIcons;
    ThemeBridgeColors current;
    QFileSystemWatcher watcher;
    void refresh();
public:
    explicit ThemeBridgeTheme(QObject *parent = nullptr);
    ~ThemeBridgeTheme() override;
    std::optional<QFont> desktopFont() const;
    const ThemeBridgeColors &colors() const { return current; }

    // 与 Widgets 使用相同的模板参数。切换主题时，变体的行高增量另由 controlHeight 决定。
#define THEMEBRIDGE_DIMENSION(name) Q_PROPERTY(int name READ name CONSTANT) \
    int name() const { return ThemeBridgeVisual::name; }
    THEMEBRIDGE_DIMENSION(windowMargin)
    THEMEBRIDGE_DIMENSION(contentMargin)
    THEMEBRIDGE_DIMENSION(layoutSpacing)
    THEMEBRIDGE_DIMENSION(smallSpacing)
    THEMEBRIDGE_DIMENSION(mediumSpacing)
    THEMEBRIDGE_DIMENSION(largeSpacing)
    THEMEBRIDGE_DIMENSION(toolbarSpacing)
    THEMEBRIDGE_DIMENSION(buttonSpacing)
    THEMEBRIDGE_DIMENSION(buttonPadding)
    THEMEBRIDGE_DIMENSION(navigationInset)
    THEMEBRIDGE_DIMENSION(navigationPadding)
    THEMEBRIDGE_DIMENSION(navigationSpacing)
    THEMEBRIDGE_DIMENSION(navigationHeight)
    THEMEBRIDGE_DIMENSION(navigationGap)
    THEMEBRIDGE_DIMENSION(iconSize)
    THEMEBRIDGE_DIMENSION(indicatorSize)
    THEMEBRIDGE_DIMENSION(formStrongWeight)
    THEMEBRIDGE_DIMENSION(formCheckRadius)
    THEMEBRIDGE_DIMENSION(formRadioDot)
    THEMEBRIDGE_DIMENSION(formChoiceStroke)
    THEMEBRIDGE_DIMENSION(formMarkSize)
    THEMEBRIDGE_DIMENSION(focusWidth)
    THEMEBRIDGE_DIMENSION(actionHeight)
    THEMEBRIDGE_DIMENSION(actionPadding)
    THEMEBRIDGE_DIMENSION(actionSpacing)
#undef THEMEBRIDGE_DIMENSION

    Q_PROPERTY(double formMarkStroke READ formMarkStroke CONSTANT)
    double formMarkStroke() const { return ThemeBridgeVisual::formMarkStroke; }
    Q_PROPERTY(QVariantList formTick READ formTick CONSTANT)
    QVariantList formTick() const
    {
        const auto &p = ThemeBridgeVisual::formTick;
        return {p[0], p[1], p[2]};
    }
    Q_PROPERTY(QVariantList formDash READ formDash CONSTANT)
    QVariantList formDash() const
    {
        const auto &p = ThemeBridgeVisual::formDash;
        return {p[0], p[1]};
    }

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
    THEMEBRIDGE_ROLE(bool, nativeControls)
    THEMEBRIDGE_ROLE(bool, tinted)
    THEMEBRIDGE_ROLE(bool, layered)
    THEMEBRIDGE_ROLE(QColor, browse)
    THEMEBRIDGE_ROLE(QColor, browseAlternate)
    THEMEBRIDGE_ROLE(QColor, listHover)
    THEMEBRIDGE_ROLE(QColor, choiceBorder)
    THEMEBRIDGE_ROLE(QColor, choiceHover)
    THEMEBRIDGE_ROLE(QColor, choicePressed)
    THEMEBRIDGE_ROLE(ThemeBridgeStates, cells)
    THEMEBRIDGE_ROLE(int, compactHeight)
    THEMEBRIDGE_ROLE(int, compactRadius)
    THEMEBRIDGE_ROLE(ThemeBridgeStates, rows)
    THEMEBRIDGE_ROLE(ThemeBridgeStates, navigation)
    THEMEBRIDGE_ROLE(ThemeBridgeStates, tabs)
    THEMEBRIDGE_ROLE(ThemeBridgeStates, toggles)
    THEMEBRIDGE_ROLE(QColor, card)
    THEMEBRIDGE_ROLE(QColor, tabBar)
    THEMEBRIDGE_ROLE(int, duration)
    THEMEBRIDGE_ROLE(int, buttonTransition)
    THEMEBRIDGE_ROLE(int, switchTransition)
    Q_PROPERTY(QVariantList buttonEasing READ buttonEasing CONSTANT)
    QVariantList buttonEasing() const
    {
        const auto &p = ThemeBridgeVisual::buttonEasing;
        return {p[0], p[1], p[2], p[3], 1., 1.};
    }
    THEMEBRIDGE_ROLE(int, radius)
    THEMEBRIDGE_ROLE(int, cardRadius)
    THEMEBRIDGE_ROLE(int, controlHeight)
    THEMEBRIDGE_ROLE(int, barHeight)
    THEMEBRIDGE_ROLE(int, switchWidth)
    THEMEBRIDGE_ROLE(int, switchHeight)
    THEMEBRIDGE_ROLE(QColor, window)
    THEMEBRIDGE_ROLE(QColor, workspace)
    THEMEBRIDGE_ROLE(QColor, base)
    THEMEBRIDGE_ROLE(QColor, view)
    THEMEBRIDGE_ROLE(QColor, sidebarSelected)
    THEMEBRIDGE_ROLE(QColor, text)
    THEMEBRIDGE_ROLE(QColor, controlText)
    THEMEBRIDGE_ROLE(QColor, controlSelectedText)
    THEMEBRIDGE_ROLE(QColor, rowSelectedText)
    THEMEBRIDGE_ROLE(QColor, muted)
    THEMEBRIDGE_ROLE(QColor, disabled)
    THEMEBRIDGE_ROLE(QColor, button)
    THEMEBRIDGE_ROLE(QColor, field)
    THEMEBRIDGE_ROLE(QColor, search)
    THEMEBRIDGE_ROLE(QColor, border)
    THEMEBRIDGE_ROLE(QColor, bar)
    THEMEBRIDGE_ROLE(QColor, sidebar)
    THEMEBRIDGE_ROLE(QColor, secondarySidebar)
    THEMEBRIDGE_ROLE(QColor, sidebarBorder)
    THEMEBRIDGE_ROLE(QColor, secondarySidebarBorder)
    THEMEBRIDGE_ROLE(QColor, hover)
    THEMEBRIDGE_ROLE(QColor, buttonHover)
    THEMEBRIDGE_ROLE(QColor, buttonPressed)
    THEMEBRIDGE_ROLE(QVariantMap, lighting)
    THEMEBRIDGE_ROLE(QColor, pushButton)
    THEMEBRIDGE_ROLE(QColor, pushButtonHover)
    THEMEBRIDGE_ROLE(QColor, pushButtonPressed)
    THEMEBRIDGE_ROLE(QColor, pressed)
    THEMEBRIDGE_ROLE(QColor, selectionOverlay)
    THEMEBRIDGE_ROLE(QColor, selected)
    THEMEBRIDGE_ROLE(QColor, selectedHover)
    THEMEBRIDGE_ROLE(QColor, selectedText)
    THEMEBRIDGE_ROLE(QColor, textSelection)
    THEMEBRIDGE_ROLE(QColor, retainedSelection)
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
