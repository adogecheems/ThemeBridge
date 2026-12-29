// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "../common/theme.h"
#include "../common/buttonfocus.h"
#include <QProxyStyle>
#include <QFocusFrame>
#include <QHash>
#include <QPointer>

class ThemeBridgeBase : public QProxyStyle
{
    ThemeBridgeTheme desktop;
    bool syncPlatformPalette = false;
    std::optional<QFont> originalFont, appliedFont;
    QHash<QWidget *, QMetaObject::Connection> pageUpdates;
    ButtonFocus buttonFocus;
    QPointer<QWidget> mouseFocus;
    QPointer<QWidget> keyboardView;
    QPointer<QWidget> pressedWidget;
    QPoint pressedPoint;
    void polishSurface(QWidget *widget, bool showing = false);
    void restoreSurface(QWidget *widget);
protected:
    QPointer<QFocusFrame> focusFrame;
    bool itemFocusVisible(const QWidget *view) const;
    bool buttonFocusVisible(const QStyleOption *option, const QWidget *widget) const;
    bool externalFocus(const QWidget *w) const { return focusFrame && focusFrame->widget() == w; }
    bool eventFilter(QObject *obj, QEvent *event) override;
    static bool compactControl(const QWidget *widget);
    bool pressed(const QStyleOption *option, const QWidget *widget) const;
    QColor buttonFill(const QWidget *widget, QColor normal, QColor hover, bool hovered) const;
    qreal switchPosition(const QWidget *widget, bool checked) const;
    const ThemeBridgeColors &colors() const { return desktop.colors(); }
public:
    ThemeBridgeBase();
    QPalette standardPalette() const override { return colors().palette(); }
    void polish(QApplication *app) override;
    void unpolish(QApplication *app) override;
    void polish(QPalette &palette) override;
    void polish(QWidget *widget) override;
    void unpolish(QWidget *widget) override;
    int styleHint(StyleHint hint, const QStyleOption *option = nullptr,
                  const QWidget *widget = nullptr, QStyleHintReturn *data = nullptr) const override;
    using QProxyStyle::polish;
    using QProxyStyle::unpolish;
};
