// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "tokens.h"
#include <QObject>
#include <QFont>
#include <optional>
#include <QPalette>

struct _GSettings;

// These roles are also the public API of the QtAdwaita.Theme QML singleton.
struct AdwColors
{
    QString variant, styleId;
    bool dark = false, highContrast = false;
    int duration = 120;
    int radius = 0, cardRadius = 0, controlHeight = 0, barHeight = 0;
    static constexpr int indicatorSize = 20, switchWidth = 46, switchHeight = 26;
    QColor window, workspace, base, view, text, muted, disabled, button, field, border, bar, sidebar;
    QColor hover, pressed, selected, selectedHover, sidebarSelected, selectedText, accent, accentText;
    QColor primary, ink, focus, fieldFocus, thumb, track;

    static AdwColors from(const QString &name, bool dark, bool highContrast, bool animate,
                          const QString &gtkTheme);
    QPalette palette() const;
};

class AdwaitaTheme final : public QObject
{
    Q_OBJECT
    _GSettings *interfaceSettings = nullptr;
    _GSettings *accessibility = nullptr;
    QString appliedIcons;
    AdwColors current;
    void refresh();
public:
    explicit AdwaitaTheme(QObject *parent = nullptr);
    ~AdwaitaTheme() override;
    std::optional<QFont> desktopFont() const;
    const AdwColors &colors() const { return current; }

#define ADW_ROLE(type, role) Q_PROPERTY(type role READ role NOTIFY changed) \
    type role() const { return current.role; }
    ADW_ROLE(QString, variant)
    ADW_ROLE(QString, styleId)
    ADW_ROLE(bool, dark)
    ADW_ROLE(bool, highContrast)
    ADW_ROLE(int, duration)
    ADW_ROLE(int, radius)
    ADW_ROLE(int, cardRadius)
    ADW_ROLE(int, controlHeight)
    ADW_ROLE(int, barHeight)
    ADW_ROLE(int, indicatorSize)
    ADW_ROLE(int, switchWidth)
    ADW_ROLE(int, switchHeight)
    ADW_ROLE(QColor, window)
    ADW_ROLE(QColor, workspace)
    ADW_ROLE(QColor, base)
    ADW_ROLE(QColor, view)
    ADW_ROLE(QColor, sidebarSelected)
    ADW_ROLE(QColor, text)
    ADW_ROLE(QColor, muted)
    ADW_ROLE(QColor, disabled)
    ADW_ROLE(QColor, button)
    ADW_ROLE(QColor, field)
    ADW_ROLE(QColor, border)
    ADW_ROLE(QColor, bar)
    ADW_ROLE(QColor, sidebar)
    ADW_ROLE(QColor, hover)
    ADW_ROLE(QColor, pressed)
    ADW_ROLE(QColor, selected)
    ADW_ROLE(QColor, selectedHover)
    ADW_ROLE(QColor, selectedText)
    ADW_ROLE(QColor, accent)
    ADW_ROLE(QColor, accentText)
    ADW_ROLE(QColor, primary)
    ADW_ROLE(QColor, ink)
    ADW_ROLE(QColor, focus)
    ADW_ROLE(QColor, fieldFocus)
    ADW_ROLE(QColor, thumb)
    ADW_ROLE(QColor, track)
#undef ADW_ROLE
signals:
    void changed();
};
