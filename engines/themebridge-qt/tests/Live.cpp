// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the packaged plugins without linking any of their implementation.
#include <QApplication>
#include <QDebug>
#include <QElapsedTimer>
#include <QProcess>
#include <QProgressBar>
#include <QPushButton>
#include "../common/tokens.h"
#include <QStyle>
#include <QThread>
#include <cstdlib>
#include <cmath>
#include <iterator>
#include <memory>
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
#include <QQmlApplicationEngine>
#include <QQuickStyle>
#include <QQuickWindow>
#endif

using ThemeBridgeTokens::presets;
using ThemeBridgeTokens::styles;

static QColor tint(QColor base, QColor accent, int percent)
{
    const auto mix = [=](int a, int b) { return qRound(a + (b - a) * (percent / 100.0)); };
    return QColor(mix(base.red(), accent.red()), mix(base.green(), accent.green()),
                  mix(base.blue(), accent.blue()));
}

[[noreturn]] static void fail(const QString &message)
{
    qCritical().noquote() << message;
    std::exit(1);
}

static void set(const QString &key, const QString &value)
{
    const auto schema = key == "high-contrast" ? "org.gnome.desktop.a11y.interface"
                                                : "org.gnome.desktop.interface";
    if (QProcess::execute("gsettings", {"set", schema, key, value}) != 0)
        fail(QString("Cannot set %1 to %2").arg(key, value));
}

static double luminance(const QColor &color)
{
    const auto channel = [](double v) {
        return v <= .04045 ? v / 12.92 : std::pow((v + .055) / 1.055, 2.4);
    };
    return .2126 * channel(color.redF()) + .7152 * channel(color.greenF()) + .0722 * channel(color.blueF());
}

static double contrastRatio(QColor a, QColor b)
{
    const double x = luminance(a), y = luminance(b);
    return (qMax(x,y) + .05) / (qMin(x,y) + .05);
}

static QColor filledPixel(const QImage &image)
{
    return image.isNull() ? QColor() : image.pixelColor(image.width() / 4, image.height() / 2);
}

int main(int argc, char **argv)
{
    if (qgetenv("GSETTINGS_BACKEND") != "keyfile" || qgetenv("HOME").isEmpty()
        || qgetenv("XDG_CONFIG_HOME") != qgetenv("HOME") + "/config")
        fail("Use test-live.sh with an isolated settings directory.");

    const bool quickOnly = argc > 1 && QByteArray(argv[1]) == "quick";
    std::unique_ptr<QGuiApplication> app;
    std::unique_ptr<QProgressBar> bar;
    std::unique_ptr<QPushButton> button;
    QStyle *style = nullptr;
    const QColor customLink("#5871a1");
    if (quickOnly) {
        app = std::make_unique<QGuiApplication>(argc, argv);
        auto initial = app->palette();
        initial.setColor(QPalette::LinkVisited, customLink);
        app->setPalette(initial);
    } else {
        app = std::make_unique<QApplication>(argc, argv);
        style = QApplication::style();
        if (style->objectName().compare("ThemeBridgeQt", Qt::CaseInsensitive))
            fail("Wrong widget style: " + style->objectName());
        bar = std::make_unique<QProgressBar>();
        bar->resize(200, 40);
        bar->setValue(50);
        bar->setTextVisible(false);
        bar->show();
        button = std::make_unique<QPushButton>("OK");
        auto small = button->font();
        small.setPixelSize(10);
        button->setFont(small);
        button->show();
    }

#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
    QQmlApplicationEngine engine;
    engine.loadData(R"(
        import QtQuick
        import QtQuick.Controls
        import ThemeBridgeQt.Theme
        ApplicationWindow {
            visible: true
            width: 200
            height: 40
            Button { id: sample; visible: false; text: "OK"; font.pixelSize: 10 }
            readonly property string variant: ThemeBridge.variant
            readonly property string styleId: ThemeBridge.styleId
            readonly property int buttonHeight: sample.implicitHeight
            readonly property real buttonRadius: sample.background.radius
            readonly property int barHeight: ThemeBridge.barHeight
            readonly property int cardRadius: ThemeBridge.cardRadius
            readonly property bool contrast: ThemeBridge.highContrast
            readonly property int duration: ThemeBridge.duration
            readonly property color surface: meter.palette.window
            readonly property color primary: ThemeBridge.primary
            readonly property color track: ThemeBridge.track
            readonly property color workspace: ThemeBridge.workspace
            readonly property color fieldFocus: ThemeBridge.fieldFocus
            readonly property color selection: ThemeBridge.selected
            readonly property color selectionText: ThemeBridge.selectedText
            readonly property color foreground: meter.palette.windowText
            ProgressBar { id: meter; anchors.fill: parent; value: 0.5 }
        }
    )");
    auto *quick = qobject_cast<QQuickWindow *>(engine.rootObjects().value(0));
    if (!quick || QQuickStyle::name() != "ThemeBridgeQt")
        fail("Cannot load ThemeBridgeQt Quick window, style " + QQuickStyle::name());
#endif

    // Keep both windows alive. Each external write must reach all existing
    // controls through the event loop, including the colors actually painted.
    auto verify = [&](ThemeBridgeTokens::Accent preset, bool dark, bool contrast, bool animate,
                      const ThemeBridgeTokens::Style &profile = styles[0]) {
        const QString variant = QString(preset.name) + (dark ? "-dark" : "-light");
        const auto &source = contrast ? styles[0] : profile;
        const auto &colors = dark ? source.dark : source.light;
        const QColor accent = QColor::fromRgb(colors.fixed && !contrast ? colors.accent : preset.fill);
        const QColor window = QColor::fromRgb(colors.window);
        const QColor text = contrast ? QColor(dark ? Qt::white : Qt::black) : QColor::fromRgb(colors.text);
        const int duration = animate ? 120 : 0;
        QElapsedTimer timer;
        timer.start();
        QStringList errors;
        do {
            app->processEvents();
            errors.clear();
            auto check = [&](const char *role, const auto &actual, const auto &expected) {
                if (actual != expected)
                    errors << QString("%1: got %2, expected %3").arg(role, QVariant(actual).toString(),
                                                                   QVariant(expected).toString());
            };
            const auto p = bar ? bar->palette() : app->palette();
            check("palette window", p.window().color(), window);
            check("palette text", p.windowText().color(), text);
            check("dark headings", contrastRatio(p.dark().color(), p.brightText().color()) >= 4.5, true);
            if (!contrast) {
                check("palette highlight", p.highlight().color(), accent);
                check("palette view", p.base().color(), QColor::fromRgb(colors.view));
                check("palette base", p.light().color(), QColor::fromRgb(colors.base));
                check("palette button", p.button().color(), QColor::fromRgb(colors.button));
                check("palette border", p.mid().color(), QColor::fromRgb(colors.border));
                check("palette muted", p.placeholderText().color(), QColor::fromRgb(colors.muted));
                const auto ink = colors.fixed ? colors.ink : (dark ? preset.dark : preset.light);
                check("palette link", p.link().color(), QColor::fromRgb(ink));
                check("selection tint", p.color(QPalette::Disabled, QPalette::Highlight),
                      tint(QColor::fromRgb(colors.view), accent, profile.selected));
            }
            if (bar) {
                check("widget button height", button->sizeHint().height(), profile.controlHeight);
                check("widget duration", style->styleHint(QStyle::SH_Widget_Animation_Duration), duration);
                check("widget animations", bool(style->styleHint(QStyle::SH_Widget_Animate)), animate);
                check("widget fill", filledPixel(bar->grab().toImage()), p.highlight().color());
            } else {
                check("explicit link color", p.color(QPalette::LinkVisited), customLink);
            }
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
            check("Quick variant", quick->property("variant").toString(), variant);
            check("Quick style", quick->property("styleId").toString(), QString::fromLatin1(profile.id));
            check("Quick button height", quick->property("buttonHeight").toInt(), profile.controlHeight);
            check("Quick button radius", quick->property("buttonRadius").toInt(), profile.radius);
            check("Quick bar height", quick->property("barHeight").toInt(), profile.barHeight);
            check("Quick card radius", quick->property("cardRadius").toInt(), profile.cardRadius);
            check("Quick contrast", quick->property("contrast").toBool(), contrast);
            check("Quick duration", quick->property("duration").toInt(), duration);
            check("Quick window", quick->property("surface").value<QColor>(), window);
            check("Quick text", quick->property("foreground").value<QColor>(), text);
            const auto primary = quick->property("primary").value<QColor>();
            const auto selection = quick->property("selection").value<QColor>();
            const auto selectionText = quick->property("selectionText").value<QColor>();
            check("primary contrast", contrastRatio(primary, Qt::white) >= (contrast ? 7.0 : 4.5), true);
            check("selection contrast", contrastRatio(selection, selectionText) >= 4.5, true);
            check("workspace contrast", contrastRatio(quick->property("workspace").value<QColor>(), text) >= 7, true);
            if (contrast) {
                check("field outline", quick->property("fieldFocus").value<QColor>(), text);
                check("track contrast", contrastRatio(primary, quick->property("track").value<QColor>()) >= 3, true);
            }
            check("Quick fill", filledPixel(quick->grabWindow()), contrast ? primary : accent);
#endif
            if (errors.isEmpty())
                return;
            QThread::msleep(10);
        } while (timer.elapsed() < 3000);
        fail(QString::fromLatin1(profile.id) + " " + variant + ": " + errors.join(", "));
    };

    constexpr auto last = presets[std::size(presets) - 1];
    for (auto preset : presets)
        if (QLatin1String(preset.name) == "pink")
            verify(preset, false, false, true);
    for (bool dark : {false, true}) {
        if (dark) {
            set("color-scheme", "prefer-dark");
            verify(last, true, false, true);
        }
        for (const auto &profile : styles) {
            for (size_t i = 0; i < std::size(presets); ++i) {
                set("gtk-theme", profile.themes[i * 2 + dark]);
                set("accent-color", presets[i].name);
                verify(presets[i], dark, false, true, profile);
            }
        }
        // Return to the fallback without a simultaneous palette or scheme change.
        set("gtk-theme", QString::fromLatin1(styles[0].themes[0]) + "-unknown");
        verify(last, dark, false, true);
        set("enable-animations", "false");
        verify(last, dark, false, false);
        set("high-contrast", "true");
        verify(last, dark, true, false);
        set("high-contrast", "false");
        verify(last, dark, false, false);
        set("enable-animations", "true");
        verify(last, dark, false, true);
    }
    set("color-scheme", "prefer-light");
    verify(last, false, false, true);
    qInfo() << "PASS Qt" << qVersion() << (quickOnly ? "QGuiApplication" : "QApplication") << std::size(styles) * std::size(presets) * 2
            << "variants, live style, scheme, animations and high contrast";
}
