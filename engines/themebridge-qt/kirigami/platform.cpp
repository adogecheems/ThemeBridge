// SPDX-License-Identifier: GPL-3.0-or-later
#include "../common/theme.h"

#include <Kirigami/Platform/PlatformPluginFactory>
#include <Kirigami/Platform/PlatformTheme>
#include <Kirigami/Platform/Units>
#include <QGuiApplication>
#include <QScopedValueRollback>

using namespace Kirigami::Platform;

class ThemeBridgePlatformTheme final : public PlatformTheme
{
    Q_OBJECT
    Q_PROPERTY(QObject *themeBridge READ themeBridge CONSTANT)

public:
    ThemeBridgePlatformTheme(QObject *parent, ThemeBridgeTheme *theme)
        : PlatformTheme(parent), source(theme)
    {
#if KIRIGAMIPLATFORM_VERSION >= QT_VERSION_CHECK(6, 19, 0)
        setConstructing(true);
#endif
        connect(source, &ThemeBridgeTheme::changed, this, &ThemeBridgePlatformTheme::sync);
        // 恢复应用自定颜色时，Kirigami 先置透明。原值恰好是透明时只发信号，
        // 没有单独的颜色事件。跳过本次同步引发的通知。
        connect(this, &PlatformTheme::colorsChanged, this, [this] {
            if (!updating)
                sync();
        });
        if (auto item = qobject_cast<QQuickItem *>(parent))
            connect(item, &QQuickItem::enabledChanged, this, &ThemeBridgePlatformTheme::sync);
        sync();
#if KIRIGAMIPLATFORM_VERSION >= QT_VERSION_CHECK(6, 19, 0)
        setConstructing(false);
#endif
    }

    QObject *themeBridge() const { return source; }

protected:
    bool event(QEvent *event) override
    {
        using namespace PlatformThemeEvents;
        // Kirigami 在更改继承关系时会替换共享色板。
        const auto type = event->type();
        if (type == DataChangedEvent::type || type == ColorSetChangedEvent::type
            || type == ColorGroupChangedEvent::type)
            sync();
        return PlatformTheme::event(event);
    }

private:
    ThemeBridgeTheme *const source;
    bool updating = false;

    void sync()
    {
        if (QCoreApplication::closingDown())
            return;
        QScopedValueRollback guard(updating, true);
        const auto &c = source->colors();
        const auto item = qobject_cast<QQuickItem *>(parent());
        const auto group = item && !item->isEnabled() ? QPalette::Disabled : QPalette::ColorGroup(colorGroup());
        auto palette = c.palette();
        palette.setCurrentColorGroup(group);
        auto background = c.window;
        auto foreground = palette.windowText().color();
        switch (colorSet()) {
        case View:
            // Kirigami 的表单卡片使用 View，Qt Quick 的编辑控件仍用自己的底色。
            background = c.card;
            break;
        case Button:
            background = c.button;
            break;
        case Selection:
            background = c.selected;
            foreground = group == QPalette::Disabled ? c.disabled : c.selectedText;
            break;
        case Tooltip:
            background = palette.toolTipBase().color();
            foreground = palette.toolTipText().color();
            break;
        case Complementary:
            background = c.sidebar;
            break;
        case Header:
            background = c.bar;
            break;
        default:
            break;
        }

        // 平台默认值由 Kirigami 合并到色板，应用显式设置的颜色优先。
        PlatformThemeChangeTracker changes(this);
        setDefaultFont(QGuiApplication::font());
        setBackgroundColor(background);
        setAlternateBackgroundColor(c.browseAlternate);
        setTextColor(foreground);
        setDisabledTextColor(c.disabled);
        setHighlightColor(palette.highlight().color());
        setHighlightedTextColor(palette.highlightedText().color());
        setActiveTextColor(c.ink);
        setActiveBackgroundColor(c.selected);
        setLinkColor(palette.link().color());
        setVisitedLinkColor(palette.linkVisited().color());
        setLinkBackgroundColor(c.selected);
        setVisitedLinkBackgroundColor(c.selected);
        setHoverColor(c.rows.hover);
        setFocusColor(c.focus);

        // 与 GTK 的成功、警告、错误文字对应，语义色不跟随强调色。
        setPositiveTextColor(QColor(c.dark ? "#78e9ab" : "#007c3d"));
        setNeutralTextColor(QColor(c.dark ? "#ffc252" : "#905400"));
        setNegativeTextColor(QColor(c.dark ? "#ff938c" : "#c30000"));
        setPositiveBackgroundColor(QColor(c.dark ? "#143627" : "#d9f5e7"));
        setNeutralBackgroundColor(QColor(c.dark ? "#403019" : "#fef0d9"));
        setNegativeBackgroundColor(QColor(c.dark ? "#441f23" : "#ffe5e4"));
    }
};

class ThemeBridgeUnits final : public Units
{
    Q_OBJECT
    Q_PROPERTY(bool themeBridgeUnits READ themeBridgeUnits CONSTANT)

public:
    ThemeBridgeUnits(QObject *parent, ThemeBridgeTheme *theme) : Units(parent)
    {
        // 一侧表单内边距是 smallSpacing + largeSpacing。部分 KF6 版本无法修改
        // 已初始化的 largeSpacing，因此从小间距补齐行高差，保持三个间距有序。
        auto sync = [this, theme, small = smallSpacing(), medium = mediumSpacing(), veryShort = veryShortDuration(),
                     shortTime = shortDuration(), longTime = longDuration(), veryLong = veryLongDuration()] {
            const auto &c = theme->colors();
            setcornerRadius(c.cardRadius);
            setSmallSpacing(qBound(1, small + (c.controlHeight - c.compactHeight) / 2, largeSpacing()));
            setMediumSpacing(qMax(medium, smallSpacing()));
            setVeryShortDuration(c.duration ? veryShort : 0);
            setShortDuration(c.duration ? shortTime : 0);
            setLongDuration(c.duration ? longTime : 0);
            setVeryLongDuration(c.duration ? veryLong : 0);
        };
        connect(theme, &ThemeBridgeTheme::changed, this, sync);
        sync();
    }

    bool themeBridgeUnits() const { return true; }
};

class ThemeBridgePlatformPlugin final : public PlatformPluginFactory
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID PlatformPluginFactory_iid)
    Q_INTERFACES(Kirigami::Platform::PlatformPluginFactory)

public:
    PlatformTheme *createPlatformTheme(QObject *parent) override
    {
        return new ThemeBridgePlatformTheme(parent, &source);
    }

    Units *createUnits(QObject *parent) override
    {
        return new ThemeBridgeUnits(parent, &source);
    }

private:
    // 整个插件共用一个配置监听器，控件只订阅主题变化。
    ThemeBridgeTheme source;
};

#include "platform.moc"
