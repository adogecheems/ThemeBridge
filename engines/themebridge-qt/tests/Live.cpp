// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the packaged plugins without linking any of their implementation.
#include <QApplication>
#include <QDebug>
#include <QElapsedTimer>
#include <QListWidget>
#include <QPainter>
#include <QProcess>
#include <QProgressBar>
#include <QPushButton>
#include "../common/tokens.h"
#include <QStyle>
#include <QStyleOptionViewItem>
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

// Raster backends may round the alpha channel before blending.
static bool closeColor(const QColor &a, const QColor &b)
{
    return qAbs(a.red() - b.red()) <= 1 && qAbs(a.green() - b.green()) <= 1
        && qAbs(a.blue() - b.blue()) <= 1 && a.alpha() == b.alpha();
}

static QColor selectedPixel(QListWidget &list, bool hover)
{
    QImage image(120, 50, QImage::Format_ARGB32_Premultiplied);
    image.fill(list.viewport()->palette().base().color());
    QStyleOptionViewItem option;
    option.initFrom(&list);
    option.rect = image.rect();
    option.state = QStyle::State_Enabled | QStyle::State_Selected;
    if (hover) option.state |= QStyle::State_MouseOver;
    QPainter painter(&image);
    list.style()->drawPrimitive(QStyle::PE_PanelItemViewItem, &option, &painter, &list);
    return filledPixel(image);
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
    std::unique_ptr<QListWidget> card;
    std::unique_ptr<QListWidget> reading;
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
        card = std::make_unique<QListWidget>(button.get());
        card->setProperty("themeBridgeCard", true);
        card->addItem("Test");
        card->ensurePolished();
        reading = std::make_unique<QListWidget>(button.get());
        reading->setProperty("themeBridgeCard", true);
        reading->viewport()->setAutoFillBackground(false);
        reading->addItems({"One", "Two", "Three"});
        reading->ensurePolished();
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
            Frame {
                id: card
                visible: false
                ItemDelegate { id: row; highlighted: true; font.pixelSize: 10 }
            }
            SpinBox { id: spin; visible: false; font.pixelSize: 10 }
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
            readonly property color primaryHover: ThemeBridge.primaryHover
            readonly property color primaryPressed: ThemeBridge.primaryPressed
            readonly property color buttonPressed: ThemeBridge.buttonPressed
            readonly property color knob: ThemeBridge.knob
            readonly property color trough: ThemeBridge.trough
            readonly property color troughHover: ThemeBridge.troughHover
            readonly property color troughPressed: ThemeBridge.troughPressed
            readonly property color accentHover: ThemeBridge.accentHover
            readonly property color accentPressed: ThemeBridge.accentPressed
            readonly property color track: ThemeBridge.track
            readonly property color workspace: ThemeBridge.workspace
            readonly property color fieldFocus: ThemeBridge.fieldFocus
            readonly property color selection: ThemeBridge.selected
            readonly property color selectionText: ThemeBridge.selectedText
            readonly property color selectionHover: ThemeBridge.selectedHover
            readonly property color cardSelection: Qt.tint(card.background.color, row.background.color)
            readonly property color sidebarSelection: Qt.tint(ThemeBridge.sidebar, row.background.color)
            readonly property color pressed: ThemeBridge.pressed
            readonly property color buttonHover: ThemeBridge.buttonHover
            readonly property int rowHeight: row.implicitHeight
            readonly property int stepWidth: spin.up.implicitIndicatorWidth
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
        const QColor base = QColor::fromRgb(colors.base);
        const QColor view = QColor::fromRgb(colors.view);
        const QColor sidebar = tint(window, accent, profile.surface);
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
                check("widget card row height", card->sizeHintForRow(0), profile.controlHeight + 10);
                check("widget hover delivery", card->viewport()->testAttribute(Qt::WA_Hover), true);
                // The viewport corner must fall inside the card's one-pixel outline.
                const int distance = qMax(0, profile.cardRadius + 1 - card->frameWidth());
                const int innerRadius = profile.cardRadius - 1;
                check("widget card outline", 2 * distance * distance <= innerRadius * innerRadius, true);
                const int listHeight = reading->sizeHintForRow(0) * reading->count() + 2 * reading->frameWidth();
                check("reading list height", listHeight, 3 * (profile.controlHeight + 10) + 2);
                for (bool hover : {false, true}) {
                    const auto expected = contrast ? p.highlight().color()
                        : tint(base, accent, hover ? profile.selectedHover : profile.selected);
                    check("widget card selection", closeColor(selectedPixel(*card, hover), expected), true);
                }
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
            check("Quick row height", quick->property("rowHeight").toInt(), profile.controlHeight + 4);
            check("Quick stepper width", quick->property("stepWidth").toInt(), profile.controlHeight - 2);
            check("Quick bar height", quick->property("barHeight").toInt(), profile.barHeight);
            check("Quick card radius", quick->property("cardRadius").toInt(), profile.cardRadius);
            check("Quick contrast", quick->property("contrast").toBool(), contrast);
            check("Quick duration", quick->property("duration").toInt(), duration);
            check("Quick window", quick->property("surface").value<QColor>(), window);
            check("Quick text", quick->property("foreground").value<QColor>(), text);
            const auto primary = quick->property("primary").value<QColor>();
            const auto selection = quick->property("selection").value<QColor>();
            const auto selectionText = quick->property("selectionText").value<QColor>();
            const QColor shade(0, 0, 6);
            for (const auto role : {"primary", "primaryHover", "primaryPressed"}) {
                const QColor fill = quick->property(role).value<QColor>();
                check(role, contrastRatio(fill, Qt::white) >= (contrast ? 7.0 : 4.5), true);
            }
            if (!contrast)
                check("primary hover", closeColor(quick->property("primaryHover").value<QColor>(),
                      tint(primary, Qt::white, 10)), true);
            check("switch hover", closeColor(quick->property("accentHover").value<QColor>(),
                  tint(accent, Qt::white, 10)), true);
            check("switch press", closeColor(quick->property("accentPressed").value<QColor>(),
                  tint(accent, shade, 20)), true);
            if (!contrast) {
                check("handle", closeColor(quick->property("knob").value<QColor>(), tint(view, Qt::white, 80)), true);
                auto checkTrack = [&](const char *role, int opacity) {
                    const auto track = quick->property(role).value<QColor>();
                    check(role, track.rgb(), text.rgb());
                    check(role, qRound(track.alphaF() * 100), opacity);
                };
                checkTrack("trough", 15);
                checkTrack("troughHover", 20);
                checkTrack("troughPressed", 25);
            }
            const auto selectedOn = [&](QColor background, int percent) {
                return contrast ? primary : tint(background, accent, percent);
            };
            check("Quick view selection", selection, selectedOn(view, profile.selected));
            check("Quick view hover", quick->property("selectionHover").value<QColor>(),
                  selectedOn(view, profile.selectedHover));
            check("Quick card selection", closeColor(quick->property("cardSelection").value<QColor>(),
                  selectedOn(base, profile.selected)), true);
            check("Quick sidebar selection", closeColor(quick->property("sidebarSelection").value<QColor>(),
                  selectedOn(sidebar, profile.selected)), true);
            check("Quick pressed tint", qRound(quick->property("pressed").value<QColor>().alphaF() * 100),
                  profile.selectedHover);
            const auto normal = QColor::fromRgb(colors.button);
            check("Quick button hover", quick->property("buttonHover").value<QColor>(), tint(normal, text, 6));
            check("Quick button press", quick->property("buttonPressed").value<QColor>(), tint(normal, text, 22));
            for (const auto &background : {view, base, sidebar})
                for (const int percent : {profile.selected, profile.selectedHover})
                    check("selection contrast", contrastRatio(selectedOn(background, percent), selectionText) >= 4.5, true);
            check("workspace contrast", contrastRatio(quick->property("workspace").value<QColor>(), text) >= 7, true);
            if (contrast) {
                check("field outline", quick->property("fieldFocus").value<QColor>(), text);
                check("trough contrast", contrastRatio(primary, quick->property("trough").value<QColor>()) >= 3, true);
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
