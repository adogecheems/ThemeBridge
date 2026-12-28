// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../common/theme.h"
#include "../../common/buttonfocus.h"
#include "../../common/knobshadow.h"
#include "../../common/cardshadow.h"
#include <QQuickImageProvider>
#include <QQuickPaintedItem>
#include <QGuiApplication>
#include <QQmlExtensionPlugin>
#include <QQmlEngine>

class CardShadowItem : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(qreal radius READ radius WRITE setRadius NOTIFY radiusChanged)
    qreal corner = 0;
public:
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
        CardShadow::paint(p, boundingRect().adjusted(m, m, -m, -m), corner);
    }
signals:
    void radiusChanged();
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
        qmlRegisterSingletonType<ButtonFocus>(uri, 1, 0, "ButtonFocus", [](QQmlEngine *, QJSEngine *) -> QObject * {
            return new ButtonFocus;
        });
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
