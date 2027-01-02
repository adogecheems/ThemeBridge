// SPDX-License-Identifier: GPL-3.0-or-later
#include "../common/theme.h"

#include <Kirigami/Platform/PlatformPluginFactory>
#include <Kirigami/Platform/PlatformTheme>
#include <Kirigami/Platform/Units>
#include <QGuiApplication>
#include <QPointer>
#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlEngine>
#include <QScopedValueRollback>
#include "compatibility.h"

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
        // OverlayDrawer 让抽屉、本身的背景和内容容器分别选择 Window 或 View。
        // 只让侧抽屉沿用导航底色，上下抽屉仍是普通面板。
        for (auto *owner : {parent, parent->parent()}) {
            if (owner && owner->inherits("QQuickDrawer")) {
                drawer = owner;
                connect(owner, SIGNAL(edgeChanged()), this, SLOT(sync()));
                break;
            }
        }
        if (const auto *context = QQmlEngine::contextForObject(parent)) {
            const auto path = context->baseUrl().path();
            // FormCardPage 在 Window 和一个辅助 View 间混色。二者都用窗底，
            // 避免浏览页被第二次叠加卡片色。
            formPage = path.endsWith("/org/kde/kirigamiaddons/formcard/FormCardPage.qml");
        }
        const auto *type = parent->metaObject();
        // 在排队前仅筛选候选项。一对分组属性同时消失时仍可凭模板标记报告具体原因。
        if (type->indexOfProperty("shadow") >= 0 || type->indexOfProperty("corners") >= 0
            || type->indexOfProperty("_shadowSize") >= 0 || type->indexOfProperty("_colorOpacity") >= 0
            || type->indexOfProperty("clickFeedback") >= 0)
            QMetaObject::invokeMethod(this, &ThemeBridgePlatformTheme::attach, Qt::QueuedConnection);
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
    bool formPage = false;
    QPointer<QObject> drawer;

    // 只接管 Kirigami 和 Addons 提供的默认背景，应用自绘背景沿用原布局。
    void attach()
    {
        auto *background = qobject_cast<QQuickItem *>(parent());
        auto *context = background ? qmlContext(background) : nullptr;
        if (!context || !context->engine() || QCoreApplication::closingDown())
            return;
        const auto path = context->baseUrl().path();
        const bool form = path.contains("/org/kde/kirigamiaddons/formcard/");
        const bool card = path.endsWith("/org/kde/kirigami/controls/AbstractCard.qml");
        if (!form && !card)
            return;
        QString component;
        if (card)
            component = "CardSurface";
        else if (path.endsWith("Delegate.qml"))
            component = "FormRow";
        else if (path.endsWith("/FormCard.qml"))
            component = "FormSurface";
        else
            return;

        using namespace KirigamiCompatibility;
        const auto module = moduleVersion(context->baseUrl());
        static const auto platform = platformVersion();
        auto fallback = [&](const QString &reason) {
            static thread_local QSet<QString> reported;
            const auto key = component + ' ' + module + ' ' + reason;
            if (reported.contains(key))
                return;
            reported.insert(key);
            qWarning().noquote() << "ThemeBridge Kirigami" << component << "沿用原生背景，"
                << (card ? "Controls" : "Addons") << module << "Platform 运行库" << platform
                << "编译版本" << KIRIGAMIPLATFORM_VERSION_STRING << "Qt 运行库" << qVersion()
                << "Qt 编译版本" << QT_VERSION_STR
                << "原因" << reason;
        };
        if (module != (card ? "6.33.0" : "1.16.2") || platform != "6.33.0"
            || KIRIGAMIPLATFORM_VERSION != QT_VERSION_CHECK(6, 33, 0)
            || QT_VERSION != QT_VERSION_CHECK(6, 12, 1) || QLatin1String(qVersion()) != "6.12.1") {
            fallback("版本未知或超出已验证范围");
            return;
        }
        const auto reason = mismatch(background, component);
        if (!reason.isEmpty()) {
            fallback(reason);
            return;
        }

        QQmlComponent style(context->engine(), QUrl("qrc:/themebridge/kirigami/" + component + ".qml"));
        auto *surface = style.createWithInitialProperties({
            {"original", QVariant::fromValue(background)},
            {"theme", QVariant::fromValue(source)}
        });
        if (surface)
            surface->setParent(background);
        else
            fallback(style.errorString());
    }

private Q_SLOTS:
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
        case Window:
        case View:
            if (drawer) {
                const int edge = drawer->property("edge").toInt();
                if (edge == Qt::LeftEdge || edge == Qt::RightEdge) {
                    background = c.sidebar;
                    break;
                }
            }
            if (colorSet() == Window || formPage)
                break;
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
        // 卡片留白由模板控制。柔和按内容行的高度增量平分到两侧。
        setLargeSpacing(ThemeBridgeVisual::largeSpacing);
        auto sync = [this, theme] {
            const auto &c = theme->colors();
            setcornerRadius(c.cardRadius);
            const int padding = ThemeBridgeVisual::smallSpacing + (c.controlHeight - c.compactHeight) / 2;
            setSmallSpacing(qBound(1, padding, ThemeBridgeVisual::largeSpacing));
            setMediumSpacing(qMax(ThemeBridgeVisual::mediumSpacing, smallSpacing()));
            setVeryShortDuration(c.duration / 2);
            setShortDuration(c.duration);
            setLongDuration(c.duration * 2);
            setVeryLongDuration(c.duration * 3);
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
