// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../common/theme.h"
#include "../../common/buttonfocus.h"
#include "../../common/choicemark.h"
#include "../../common/navigation.h"
#include "../../common/knobshadow.h"
#include "../../common/cardshadow.h"
#include "../../common/lighting.h"
#include <QTextBoundaryFinder>
#include <QFontMetricsF>
#include <QPainterPath>
#include "navigationtext.h"
#include <QQuickImageProvider>
#include <QQuickPaintedItem>
#include <QGuiApplication>
#include <QQmlExtensionPlugin>
#include <QQmlEngine>

class ChoiceMarkItem : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QColor ink MEMBER ink NOTIFY changed)
    Q_PROPERTY(bool partial MEMBER partial NOTIFY changed)
    QColor ink;
    bool partial = false;
public:
    ChoiceMarkItem()
    {
        connect(this, &ChoiceMarkItem::changed, this, [this] { update(); });
    }
    void paint(QPainter *p) override
    {
        ThemeBridgeVisual::drawChoiceMark(p, boundingRect(), ink, partial);
    }
signals:
    void changed();
};

class ControlLightItem : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(QVariantMap layers MEMBER layers NOTIFY changed)
    Q_PROPERTY(qreal radius MEMBER radius NOTIFY changed)
    Q_PROPERTY(int focusWidth MEMBER focusWidth NOTIFY changed)
    Q_PROPERTY(bool pressed MEMBER pressed NOTIFY changed)
    Q_PROPERTY(bool hovered MEMBER hovered NOTIFY changed)
    Q_PROPERTY(bool entry MEMBER entry NOTIFY changed)
    QVariantMap layers;
    qreal radius = 0;
    int focusWidth = 0;
    bool pressed = false, hovered = false, entry = false;
public:
    ControlLightItem()
    {
        connect(this, &ControlLightItem::changed, this, [this] { update(); });
    }
    void paint(QPainter *p) override
    {
        using namespace ControlLighting;
        const auto cast = layers.value("outerShadow").toMap();
        const int m = entry ? 0 : margin(cast);
        const auto rect = boundingRect().adjusted(m, m, -m, -m);
        if (entry && focusWidth)
            p->setClipPath(shape(rect.adjusted(focusWidth, focusWidth, -focusWidth, -focusWidth),
                                 radius - focusWidth));
        if (entry || !pressed) {
            const auto layer = entry ? layers.value("innerShadow").toMap() : cast;
            if (!layer.isEmpty())
                shadow(p, rect, radius, layer, entry);
        }
        if (!entry && layers.contains("gradient")) {
            if (focusWidth)
                p->setClipPath(shape(rect.adjusted(focusWidth, focusWidth, -focusWidth, -focusWidth),
                                     radius - focusWidth));
            gradient(p, rect, radius, layers, hovered, pressed);
        }
    }
signals:
    void changed();
};

class CardShadowItem : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(qreal radius READ radius WRITE setRadius NOTIFY radiusChanged)
    Q_PROPERTY(QColor contrastWindow READ contrastWindow WRITE setContrastWindow NOTIFY contrastWindowChanged)
    qreal corner = 0;
    QColor windowFill;
public:
    QColor contrastWindow() const { return windowFill; }
    void setContrastWindow(const QColor &value)
    {
        if (value == windowFill) return;
        windowFill = value;
        update();
        emit contrastWindowChanged();
    }
    qreal radius() const { return corner; }
    void setRadius(qreal value)
    {
        if (value == corner) return;
        corner = value;
        update();
        emit radiusChanged();
    }
    void paint(QPainter *p) override
    {
        constexpr int m = CardShadow::margin;
        CardShadow::paint(p, boundingRect().adjusted(m, m, -m, -m), corner, windowFill);
    }
signals:
    void radiusChanged();
    void contrastWindowChanged();
};

class ShadowProvider final : public QQuickImageProvider
{
public:
    ShadowProvider() : QQuickImageProvider(Image) {}

    QImage requestImage(const QString &id, QSize *size, const QSize &requested) override
    {
        if (id != QLatin1String("knob-shadow"))
            return {};
        constexpr int radius = ThemeBridgeColors::indicatorSize / 2;
        constexpr int side = 2 * (radius + KnobShadow::margin + KnobShadow::offset);
        if (size)
            *size = QSize(side, side);
        const int pixels = requested.width() > 0 ? qMin(requested.width(), side * 8) : side;
        const qreal scale = qreal(pixels) / side;
        QImage image(pixels, pixels, QImage::Format_ARGB32_Premultiplied);
        image.fill(Qt::transparent);
        QPainter painter(&image);
        painter.scale(scale, scale);
        KnobShadow::draw(&painter, QPointF(side / 2, side / 2 + KnobShadow::offset), radius, scale);
        painter.end();
        return image;
    }
};

// Quick 会在鼠标移入时保留上一次的键盘焦点原因。只切换焦点线，
// 不夺取应用的按键或指针抓取，也不改写选区。
class NavigationInput final : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QVariantMap profile READ profile NOTIFY profileChanged)
    Q_PROPERTY(QVariantMap layout READ layout NOTIFY profileChanged)
    Q_PROPERTY(bool keyboard READ keyboard NOTIFY keyboardChanged)
    QVariantMap navigation, settings;
    bool keyboardMode = true;
public:
    explicit NavigationInput(ThemeBridgeTheme *theme)
    {
        const auto sync = [this, theme] {
            const auto page = ThemeBridgeNavigation::resolve(theme->colors());
            auto profile = page.navigation.toVariantMap();
            auto layout = page.layout.toVariantMap();
            if (profile == navigation && layout == settings) return;
            if (profile.isEmpty() != navigation.isEmpty()) {
                if (profile.isEmpty()) qGuiApp->removeEventFilter(this);
                else qGuiApp->installEventFilter(this);
                if (!keyboardMode) {
                    keyboardMode = true;
                    emit keyboardChanged();
                }
            }
            navigation = profile;
            settings = layout;
            emit profileChanged();
        };
        connect(theme, &ThemeBridgeTheme::changed, this, sync);
        sync();
    }

    const QVariantMap &profile() const { return navigation; }
    const QVariantMap &layout() const { return settings; }
    Q_INVOKABLE QVariantMap formLayout(const QVariantMap &sizes, const QFont &font) const
    {
        return ThemeBridgeNavigation::formLayout(QJsonObject::fromVariantMap(sizes), font).toVariantMap();
    }
    bool keyboard() const { return keyboardMode; }
    Q_INVOKABLE qreal suffixWidth(const QString &text, const QFont &font) const
    {
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
        const auto line = ThemeBridgeGlyphs::shape(font, QFontMetricsF(font).fontDpi(), text);
        if (line.layout) {
            QPainterPath glyphs;
            glyphs.addText(QPointF(), font, text);
            const auto ink = glyphs.boundingRect();
            if (!ink.isEmpty() && ink.left() >= 0 && ink.right() <= line.width)
                return line.width;
        }
#else
        Q_UNUSED(text)
        Q_UNUSED(font)
#endif
        return -1;
    }
    Q_INVOKABLE qreal minimumAdvance(const QString &text, const QFont &font) const
    {
        // 与 Text.WordWrap 使用相同的 Unicode 断行边界。字体最大字形可能来自无关字符。
        QTextBoundaryFinder breaks(QTextBoundaryFinder::Line, text);
        const QFontMetricsF metrics(font);
        qreal width = 0;
        int start = 0;
        for (int end = breaks.toNextBoundary(); end >= 0; end = breaks.toNextBoundary()) {
            width = qMax(width, metrics.horizontalAdvance(text.mid(start, end - start).trimmed()));
            start = end;
        }
        return width;
    }
signals:
    void keyboardChanged();
    void profileChanged();
protected:
    bool eventFilter(QObject *target, QEvent *event) override
    {
        const auto type = event->type();
        if ((type == QEvent::KeyPress || type == QEvent::MouseMove
             || type == QEvent::MouseButtonPress || type == QEvent::TouchBegin)
            && target == qGuiApp->focusWindow() && keyboardMode != (type == QEvent::KeyPress)) {
            keyboardMode = type == QEvent::KeyPress;
            emit keyboardChanged();
        }
        return false;
    }
};

class SettingsPlugin final : public QQmlExtensionPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void initializeEngine(QQmlEngine *engine, const char *) override
    {
        engine->addImageProvider("themebridgeqt", new ShadowProvider);
    }

    void registerTypes(const char *uri) override
    {
        qmlRegisterSingletonType<NavigationInput>(uri, 1, 0, "NavigationInput", [](QQmlEngine *engine, QJSEngine *) -> QObject * {
            const int id = qmlTypeId("ThemeBridgeQt.Theme", 1, 0, "ThemeBridge");
            auto theme = engine->singletonInstance<ThemeBridgeTheme *>(id);
            if (!theme) {
                qWarning("ThemeBridge 无法加载导航所需的主题对象");
                return nullptr;
            }
            return new NavigationInput(theme);
        });
        qmlRegisterSingletonType<ButtonFocus>(uri, 1, 0, "ButtonFocus", [](QQmlEngine *, QJSEngine *) -> QObject * {
            return new ButtonFocus;
        });
        qmlRegisterType<NavigationText>(uri, 1, 0, "NavigationText");
        qmlRegisterType<ChoiceMarkItem>(uri, 1, 0, "ChoiceMarkItem");
        qmlRegisterType<ControlLightItem>(uri, 1, 0, "ControlLightItem");
        qmlRegisterType<CardShadowItem>(uri, 1, 0, "CardShadowItem");
        qmlRegisterSingletonType<ThemeBridgeTheme>(uri, 1, 0, "ThemeBridge", [](QQmlEngine *, QJSEngine *) -> QObject * {
            auto theme = new ThemeBridgeTheme;
            // A pure QGuiApplication has no QStyle. Keep SystemPalette and
            // inherited roles on Basic fallbacks in sync with the styled window.
            // Preserve explicit palette roles and leave mixed apps to QStyle.
            if (qGuiApp && !qGuiApp->inherits("QApplication")
                && qEnvironmentVariable("QT_QUICK_CONTROLS_STYLE") == "ThemeBridgeQt") {
                if (auto font = theme->desktopFont())
                    QGuiApplication::setFont(*font);
                auto initial = QGuiApplication::palette();
                auto sync = [theme, initial] {
                    const auto base = theme->colors().palette();
                    auto palette = initial.resolve(base);
                    palette.setResolveMask(initial.resolveMask() | base.resolveMask());
                    QGuiApplication::setPalette(palette);
                };
                connect(theme, &ThemeBridgeTheme::changed, theme, sync);
                sync();
            }
            return theme;
        });
    }
};
#include "settings.moc"
