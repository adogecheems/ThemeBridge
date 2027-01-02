// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the packaged plugins without linking any of their implementation.
#include <QApplication>
#include <QDebug>
#include <QDir>
#include <QSaveFile>
#include <QStandardPaths>
#include <QElapsedTimer>
#include <QLineEdit>
#include <QListWidget>
#include <QPainter>
#include <QProcess>
#include <QProgressBar>
#include <QPushButton>
#include <QStyleOptionButton>
#include <QStyleOptionTab>
#include "../common/tokens.h"
#include <QStyle>
#include <QStyleOptionViewItem>
#include <QThread>
#include <QTextEdit>
#include <QTreeWidget>
#include <QHeaderView>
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

static QColor rowPixel(QListWidget &list, QStyle::State state)
{
    QImage image(120, 50, QImage::Format_ARGB32_Premultiplied);
    image.fill(list.viewport()->palette().base().color());
    QStyleOptionViewItem option;
    option.initFrom(&list);
    option.rect = image.rect();
    option.state = QStyle::State_Enabled | state;
    QPainter painter(&image);
    list.style()->drawPrimitive(QStyle::PE_PanelItemViewItem, &option, &painter, &list);
    return filledPixel(image);
}

static QColor tablePixel(QTreeWidget &view, bool alternate, QStyle::State state, QColor custom = {})
{
    QStyleOptionViewItem item;
    item.initFrom(&view);
    item.rect = QRect(0, 0, 120, 32);
    item.state = state;
    if (alternate) item.features |= QStyleOptionViewItem::Alternate;
    if (custom.isValid()) item.palette.setColor(QPalette::AlternateBase, custom);
    QImage frame(item.rect.size(), QImage::Format_ARGB32_Premultiplied);
    frame.fill(item.palette.base().color());
    QPainter painter(&frame);
    view.style()->drawPrimitive(QStyle::PE_PanelItemViewItem, &item, &painter, &view);
    return filledPixel(frame);
}

// 查找对话框的未选框叠在卡片上，取上边中点避开圆角和抗锯齿。
static QColor choicePixel(QStyle &style, const QColor &background, bool hover)
{
    QStyleOptionButton option;
    option.state = QStyle::State_Enabled | QStyle::State_Off;
    if (hover)
        option.state |= QStyle::State_MouseOver;
    option.rect = QRect(0, 0, 20, 20);
    const auto factor = qApp->devicePixelRatio();
    QImage image(option.rect.size() * factor, QImage::Format_ARGB32_Premultiplied);
    image.setDevicePixelRatio(factor);
    image.fill(background);
    QPainter painter(&image);
    style.drawPrimitive(QStyle::PE_IndicatorCheckBox, &option, &painter);
    return image.pixelColor(image.width() / 2, qRound(factor));
}

static QColor controlPixel(QWidget &widget, QStyle::ControlElement element, QStyleOption &option, QColor surface)
{
    QImage image(120, 40, QImage::Format_ARGB32_Premultiplied);
    image.fill(surface);
    option.rect = image.rect();
    QPainter painter(&image);
    widget.style()->drawControl(element, &option, &painter, &widget);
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
    std::unique_ptr<QLineEdit> field;
    std::unique_ptr<QLineEdit> precolored;
    std::unique_ptr<QListWidget> card;
    std::unique_ptr<QListWidget> plainList;
    std::unique_ptr<QListWidget> reading;
    std::unique_ptr<QTreeWidget> records;
    std::unique_ptr<QTextEdit> editor;
    std::unique_ptr<QTextEdit> customized;
    const QColor customText("#345281"), customInk("#1b5853"), customFill("#dce3fc");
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
        field = std::make_unique<QLineEdit>();
        field->resize(120, 40);
        field->ensurePolished();
        auto partial = field->palette();
        partial.setColor(QPalette::Text, customText);
        field->setPalette(partial);
        precolored = std::make_unique<QLineEdit>(button.get());
        QPalette original;
        original.setColor(QPalette::Highlight, customFill);
        precolored->setPalette(original);
        precolored->ensurePolished();
        card = std::make_unique<QListWidget>(button.get());
        card->setProperty("themeBridgeCard", true);
        card->addItem("Test");
        card->ensurePolished();
        plainList = std::make_unique<QListWidget>(button.get());
        plainList->addItem("Test");
        plainList->ensurePolished();
        reading = std::make_unique<QListWidget>(button.get());
        reading->setProperty("themeBridgeCard", true);
        reading->viewport()->setAutoFillBackground(false);
        reading->addItems({"One", "Two", "Three"});
        reading->ensurePolished();
        records = std::make_unique<QTreeWidget>(button.get());
        records->setSelectionMode(QAbstractItemView::ExtendedSelection);
        records->show();
        editor = std::make_unique<QTextEdit>(button.get());
        editor->ensurePolished();
        customized = std::make_unique<QTextEdit>(button.get());
        customized->ensurePolished();
        auto custom = customized->palette();
        custom.setColor(QPalette::Text, customText);
        custom.setColor(QPalette::HighlightedText, customInk);
        custom.setColor(QPalette::Highlight, customFill);
        customized->setPalette(custom);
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
            TextField { id: field; visible: false }
            SearchField { id: search; visible: false }
            TextArea { id: editor; visible: false }
            TextArea { id: tinted; visible: false; color: "#395472" }
            ScrollView {
                id: browser
                visible: false
                ListView { model: 0 }
            }
            CheckBox { id: choice; visible: false }
            readonly property color choiceOutline: choice.indicator.border.color
            readonly property color browserFill: browser.background.color
            readonly property color cellFill: ThemeBridge.cells.fill(true, false, false)
            readonly property color cellHover: Qt.tint(ThemeBridge.browse, ThemeBridge.cells.fill(false, true, false))
            readonly property color cellAlternate: ThemeBridge.browseAlternate
            Frame {
                id: card
                visible: false
                ItemDelegate { id: row; highlighted: true; font.pixelSize: 10 }
            }
            SpinBox { id: spin; visible: false; font.pixelSize: 10 }
            Pane {
                id: pane
                visible: false
                ItemDelegate { id: nav; highlighted: true; font.pixelSize: 10 }
            }
            SplitView {
                width: 500; height: 200; visible: false
                Pane { SplitView.preferredWidth: 100 }
                SplitView {
                    Pane {
                        id: secondary
                        SplitView.preferredWidth: 100
                        Page {
                            id: nested
                            header: ToolBar { id: flat }
                            footer: ToolBar { id: raised; themeBridgeFlat: false }
                            ItemDelegate { id: folder; highlighted: true; font.pixelSize: 10 }
                        }
                    }
                    Page {
                        id: article
                        TabBar { id: inlineTabs; TabButton { text: "正文" } }
                        ToolBar { id: custom; background: Rectangle { color: "#123456" } }
                    }
                }
            }
            readonly property color secondaryFill: secondary.background.color
            readonly property color nestedFill: nested.background.color
            readonly property color articleFill: article.background.color
            readonly property color embeddedTab: inlineTabs.background.color
            readonly property color embeddedTool: flat.background.color
            readonly property color raisedTool: raised.background.color
            readonly property color customTool: custom.background.color
            readonly property int folderHeight: folder.implicitHeight
            TabBar {
                id: tabs
                visible: false
                TabButton { id: tab; checked: true; font.pixelSize: 10 }
            }
            ToolBar {
                id: tools
                visible: false
                ToolButton { id: tool; font.pixelSize: 10 }
            }
            Button { id: toggle; visible: false; checkable: true; checked: true }
            ItemDelegate { id: held; visible: false; down: true; highlighted: true }
            readonly property string drawing: ThemeBridge.drawingStyle
            readonly property color tabFill: Qt.tint(tabs.background.color, tab.background.color)
            readonly property color tabBar: tabs.background.color
            readonly property color toolbar: tools.background.color
            readonly property color sidebar: pane.background.color
            readonly property int toolHeight: tool.implicitHeight
            readonly property int tabHeight: tab.implicitHeight
            readonly property int navHeight: nav.implicitHeight
            readonly property color toggleFill: Qt.tint(ThemeBridge.window, toggle.background.color)
            readonly property color heldFill: Qt.tint(ThemeBridge.window, held.background.color)
            readonly property string variant: ThemeBridge.variant
            readonly property string styleId: ThemeBridge.styleId
            readonly property int buttonHeight: sample.implicitHeight
            readonly property real buttonRadius: sample.background.radius
            readonly property int barHeight: ThemeBridge.barHeight
            readonly property int cardRadius: ThemeBridge.cardRadius
            readonly property bool contrast: ThemeBridge.highContrast
            readonly property int duration: ThemeBridge.duration
            readonly property color surface: meter.palette.window
            readonly property color ordinary: sample.background.color
            readonly property color entry: field.background.color
            readonly property color searchFill: search.background.color
            readonly property color document: editor.background.color
            readonly property color retained: editor.selectionColor
            readonly property color bodyInk: editor.selectedTextColor
            readonly property color fieldInk: field.selectedTextColor
            readonly property color searchInk: search.contentItem.selectedTextColor
            readonly property color plainInk: editor.color
            readonly property color plainField: field.color
            readonly property color plainSearch: search.contentItem.color
            readonly property color tintedInk: tinted.selectedTextColor
            readonly property color cardFill: card.background.color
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
            readonly property color rowText: row.palette.highlightedText
            readonly property color sidebarSelection: Qt.tint(ThemeBridge.sidebar, nav.background.color)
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
        const QColor windowBase = QColor::fromRgb(colors.window);
        const QColor base = QColor::fromRgb(colors.base);
        const QColor view = QColor::fromRgb(colors.view);
        const bool tinted = QLatin1String(source.drawingStyle) == "tinted";
        const bool soft = QLatin1String(source.drawingStyle) == "relaxed";
        const bool layered = tinted || soft;
        const int windowTint = tinted ? 6 : soft ? 2 : 0;
        const int tabWeight = tinted ? (dark ? 27 : 28) : soft ? (dark ? 7 : 8) : 0;
        const int sideWeight = tinted ? 18 : soft ? 5 : 0;
        const int selectedPress = tinted ? 46 : soft ? 31 : 39;
        // 以 GTK 实际绘制的 16 位通道高字节为准。
        const auto nativeFill = [&](const QColor &base, int percent) {
            const auto channel = [=](double a, double b) {
                return qRound((a + (b - a) * percent / 100.0) * 65535) >> 8;
            };
            return QColor(channel(base.redF(), accent.redF()), channel(base.greenF(), accent.greenF()),
                          channel(base.blueF(), accent.blueF()));
        };
        const QColor window = nativeFill(windowBase, windowTint);
        const QColor shade(0, 0, 6);
        // 以原生常态、悬停、按下实测的 8 位预乘值独立核对窗口上的叠色。
        const auto surface = [&](int opacity, int blue = 0) {
            const auto over = [=](int background) {
                return (dark ? opacity : 0) + qRound(background * (255 - opacity) / 255.0);
            };
            return QColor(over(window.red()), over(window.green()), over(window.blue()) + blue);
        };
        const QColor normal = contrast ? QColor::fromRgb(colors.button) : surface(dark ? 25 : 20);
        const auto &original = dark ? styles[0].dark : styles[0].light;
        const int cardTint = tinted ? (dark ? 5 : 4) : soft ? 1 : 0;
        const QColor cardColor = colors.base == original.base
            ? nativeFill(dark ? QColor("#333337") : base, cardTint) : base;
        const QColor browse = colors.view == original.view ? nativeFill(view, windowTint) : view;
        const QColor toolbar = tint(windowBase, accent, tinted ? 14 : soft ? 4 : 0);
        const QColor tabBar = layered ? toolbar : window;
        const QColor text = contrast ? QColor(dark ? Qt::white : Qt::black) : QColor::fromRgb(colors.text);
        const QColor sidebar = nativeFill(QColor(dark ? "#2e2e32" : "#ebebed"), sideWeight);
        const QColor secondary = nativeFill(QColor(dark ? "#28282c" : "#f3f3f5"), sideWeight);
        const QColor feedback = contrast ? text : dark ? QColor(Qt::white) : tint(windowBase, shade, 80);
        // 与同一块底色上的 libadwaita 对照，浅色前景本身为八成不透明。
        const QColor markInk = dark ? QColor(Qt::white) : shade;
        const QColor choice = contrast ? text : tint(cardColor, markInk, dark ? 15 : 12);
        const QColor choiceHover = contrast ? text : tint(cardColor, markInk, dark ? 20 : 16);
        const QColor hovered = contrast ? tint(normal, feedback, 6) : surface(dark ? 38 : 30);
        const QColor pressed = contrast ? tint(normal, feedback, 22) : surface(dark ? 76 : 61, dark ? 0 : 1);
        const int duration = animate ? 200 : 0;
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
            check("palette button", p.button().color(), normal);
            check("palette view", p.base().color(), view);
            check("palette text", p.windowText().color(), text);
            check("dark headings", contrastRatio(p.dark().color(), p.brightText().color()) >= 4.5, true);
            if (!contrast) {
                check("palette highlight", p.highlight().color(), accent);
                check("palette base", p.light().color(), QColor::fromRgb(colors.base));
                check("palette border", p.mid().color(), QColor::fromRgb(colors.border));
                check("palette muted", p.placeholderText().color(), QColor::fromRgb(colors.muted));
                const auto ink = colors.fixed ? colors.ink : (dark ? preset.dark : preset.light);
                check("palette link", p.link().color(), QColor::fromRgb(ink));
                check("selection tint", p.color(QPalette::Disabled, QPalette::Highlight),
                      tint(QColor::fromRgb(colors.view), accent, source.selected));
            }
            if (bar) {
                check("未选框描边", closeColor(choicePixel(*style, cardColor, false), choice), true);
                check("未选框悬停", closeColor(choicePixel(*style, cardColor, true), choiceHover), true);
                check("按钮默认色", button->palette().button().color(), normal);
                check("表头默认字色", records->header()->palette().buttonText().color(), text);
                check("表格浏览区", records->viewport()->palette().base().color(), browse);
                const auto enabled = QStyle::State_Enabled | QStyle::State_Active;
                const auto hover = enabled | QStyle::State_MouseOver;
                const auto selected = enabled | QStyle::State_Selected;
                const auto stripe = tablePixel(*records, true, enabled);
                const auto feedbackFill = tablePixel(*records, false, hover);
                if (QLatin1String(source.drawingStyle) == "native" && !contrast && source.hover == 7)
                    check("表格原生悬停", closeColor(feedbackFill, tint(browse, feedback, 4)), true);
                check("表格普通行悬停", feedbackFill != browse, true);
                check("表格隔行悬停", feedbackFill != stripe, true);
                check("表格隔行悬停色", tablePixel(*records, true, hover), feedbackFill);
                check("表格隔行选中", tablePixel(*records, true, selected), tablePixel(*records, false, selected));
                check("表格失活选中", tablePixel(*records, true, QStyle::State_Selected),
                      tablePixel(*records, false, QStyle::State_Selected));
                check("表格自定隔行", tablePixel(*records, true, enabled, QColor("#c85916")), QColor("#c85916"));
                check("编辑区", editor->viewport()->palette().base().color(), view);
                const auto area = editor->palette();
                const auto selection = area.color(QPalette::Active, QPalette::Highlight);
                check("正文选区", closeColor(selection, contrast ? p.highlight().color() : nativeFill(view, 30)), true);
                check("正文退焦选区", closeColor(area.color(QPalette::Inactive, QPalette::Highlight),
                      contrast ? selection : tint(view, text, 10)), true);
                check("正文保留字色", area.color(QPalette::Active, QPalette::HighlightedText),
                      contrast ? QColor(Qt::white) : area.color(QPalette::Active, QPalette::Text));
                for (auto group : {QPalette::Inactive, QPalette::Disabled})
                    check("退焦和禁用选区字色", area.color(group, QPalette::HighlightedText),
                          contrast ? QColor(Qt::white) : area.color(group, QPalette::Text));
                check("正文选区对比度", contrastRatio(selection,
                      area.color(QPalette::Active, QPalette::HighlightedText)) >= 4.5, true);
                const auto custom = customized->palette();
                check("编辑区自定正文", custom.text().color(), customText);
                check("编辑区自定选区字色", custom.highlightedText().color(), customInk);
                check("编辑区自定选区底色", custom.highlight().color(), customFill);
                check("仅指定正文时保留选区底色", field->palette().highlight().color(), selection);
                check("仅指定正文时更新选区字色", field->palette().highlightedText().color(),
                      contrast ? QColor(Qt::white) : customText);
                check("保留初始化前的选区底色", precolored->palette().highlight().color(), customFill);
                check("初始化前只指定底色时同步字色", precolored->palette().highlightedText().color(),
                      contrast ? QColor(Qt::white) : precolored->palette().text().color());
                check("widget button height", button->sizeHint().height(), source.controlHeight);
                check("widget card row height", card->sizeHintForRow(0), source.controlHeight - 8);
                check("widget hover delivery", card->viewport()->testAttribute(Qt::WA_Hover), true);
                // The viewport corner must fall inside the card's one-pixel outline.
                const int distance = qMax(0, source.cardRadius + 1 - card->frameWidth());
                const int innerRadius = source.cardRadius - 1;
                check("widget card outline", 2 * distance * distance <= innerRadius * innerRadius, true);
                const int listHeight = reading->sizeHintForRow(0) * reading->count() + 2 * reading->frameWidth();
                check("reading list height", listHeight, 3 * (source.controlHeight - 8) + (contrast ? 2 : 0));
                check("reading list shadow", bool(reading->graphicsEffect()), !contrast);
                check("widget drawing", style->property("themeBridgeDrawingStyle").toString(),
                      QString::fromLatin1(source.drawingStyle));
                QStyleOptionButton primary;
                primary.initFrom(button.get());
                primary.text = button->text();
                primary.state = QStyle::State_Enabled;
                check("widget button", controlPixel(*button, QStyle::CE_PushButtonBevel, primary, window), normal);
                for (bool search : {false, true}) {
                    field->setProperty("themeBridgeSearch", search);
                    check(search ? "widget search" : "widget field", filledPixel(field->grab().toImage()), normal);
                }
                primary.state |= QStyle::State_MouseOver;
                check("widget hover", controlPixel(*button, QStyle::CE_PushButtonBevel, primary, window), hovered);
                primary.state |= QStyle::State_Sunken;
                check("widget press", controlPixel(*button, QStyle::CE_PushButtonBevel, primary, window), pressed);
                primary.state = QStyle::State_Enabled;
                primary.features = QStyleOptionButton::DefaultButton;
                check("widget primary", controlPixel(*button, QStyle::CE_PushButtonBevel, primary, window),
                      p.highlight().color());
                for (const QStyle::State state : {QStyle::State_None, QStyle::State_MouseOver, QStyle::State_Sunken}) {
                    const bool down = state & QStyle::State_Sunken;
                    const bool hover = state & QStyle::State_MouseOver;
                    const int percent = down ? selectedPress : hover ? source.selectedHover : source.selected;
                    const auto expected = tint(cardColor, accent, percent);
                    check("widget card selection", closeColor(rowPixel(*card, state | QStyle::State_Selected), expected), true);
                    if (contrast) continue;
                    const auto flat = layered && down ? tint(cardColor, accent, tinted ? 21 : 12)
                                      : tinted ? tint(cardColor, accent, hover ? 12 : 0)
                                      : tint(cardColor, feedback, down ? 8 : hover ? (soft ? 7 : 3) : 0);
                    check("widget row", closeColor(rowPixel(*card, state), flat), true);
                    if (!layered) {
                        const auto background = plainList->viewport()->palette().base().color();
                        const auto plain = tint(background, feedback, down ? 8 : hover ? 4 : 0);
                        check("widget plain row", closeColor(rowPixel(*plainList, state), plain), true);
                    }
                    QStyleOptionTab tab;
                    tab.state = QStyle::State_Enabled | QStyle::State_Selected | state;
                    const auto selectedTab = layered ? tint(tabBar, accent, down || hover ? percent : tabWeight)
                                                    : tint(tabBar, feedback, down ? 16 : hover ? 7 : 0);
                    check("widget tab", closeColor(controlPixel(*button, QStyle::CE_TabBarTabShape, tab, tabBar),
                          selectedTab), true);
                    QStyleOptionButton toggle;
                    toggle.state = QStyle::State_Enabled | QStyle::State_On | state;
                    const auto on = layered ? tint(window, accent, percent)
                                           : tint(window, feedback, down ? 40 : hover ? 35 : 30);
                    check("widget toggle", closeColor(controlPixel(*button, QStyle::CE_PushButtonBevel, toggle,
                          window), on), true);
                }
                check("widget duration", style->styleHint(QStyle::SH_Widget_Animation_Duration), duration);
                check("widget animations", bool(style->styleHint(QStyle::SH_Widget_Animate)), animate);
                const auto image = bar->grab().toImage();
                check("widget fill", filledPixel(image), p.highlight().color());
                check("widget window pixel", image.pixelColor(2, 2), window);
            } else {
                check("explicit link color", p.color(QPalette::LinkVisited), customLink);
            }
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
            check("Quick variant", quick->property("variant").toString(), variant);
            check("Quick style", quick->property("styleId").toString(), QString::fromLatin1(source.id));
            check("Quick drawing", quick->property("drawing").toString(), QString::fromLatin1(source.drawingStyle));
            check("Quick toolbar", quick->property("toolbar").value<QColor>(), toolbar);
            check("Quick sidebar", quick->property("sidebar").value<QColor>(), sidebar);
            check("Quick 次侧栏", quick->property("secondaryFill").value<QColor>(), secondary);
            check("Quick 次侧栏导航", quick->property("folderHeight").toInt(), 38);
            check("Quick 正文", quick->property("articleFill").value<QColor>(), view);
            for (auto key : {"nestedFill", "embeddedTab", "embeddedTool"})
                check(key, quick->property(key).value<QColor>().alpha(), 0);
            check("Quick 独立工具栏", quick->property("raisedTool").value<QColor>(), toolbar);
            check("Quick 自绘工具栏", quick->property("customTool").value<QColor>(), QColor("#123456"));
            check("Quick tab bar", quick->property("tabBar").value<QColor>(), tabBar);
            check("Quick tool height", quick->property("toolHeight").toInt(), 34);
            check("Quick tab height", quick->property("tabHeight").toInt(), 37);
            check("Quick nav height", quick->property("navHeight").toInt(), 38);
            check("Quick button height", quick->property("buttonHeight").toInt(), source.controlHeight);
            check("Quick button radius", quick->property("buttonRadius").toInt(), source.radius);
            check("Quick row height", quick->property("rowHeight").toInt(), source.controlHeight - 8);
            check("Quick stepper width", quick->property("stepWidth").toInt(), source.controlHeight - 2);
            check("Quick bar height", quick->property("barHeight").toInt(), source.barHeight);
            check("Quick card radius", quick->property("cardRadius").toInt(), source.cardRadius);
            check("Quick contrast", quick->property("contrast").toBool(), contrast);
            check("Quick duration", quick->property("duration").toInt(), duration);
            check("Quick window", quick->property("surface").value<QColor>(), window);
            check("Quick button", quick->property("ordinary").value<QColor>(), normal);
            check("Quick field", quick->property("entry").value<QColor>(), normal);
            check("Quick search", quick->property("searchFill").value<QColor>(), normal);
            check("Quick 浏览区", quick->property("browserFill").value<QColor>(),
                  layered ? browse : QColor(Qt::transparent));
            if (contrast)
                check("Quick 高对比度未选框", quick->property("choiceOutline").value<QColor>(), text);
            else
                check("Quick 未选框", qRound(quick->property("choiceOutline").value<QColor>().alphaF() * 100), dark ? 15 : 12);
            check("Quick editor", quick->property("document").value<QColor>(), view);
            for (auto key : {"bodyInk", "fieldInk", "searchInk"})
                check(key, quick->property(key).value<QColor>(),
                      contrast ? QColor(Qt::white) : quick->property("plainInk").value<QColor>());
            for (auto key : {"plainField", "plainSearch"})
                check(key, quick->property(key).value<QColor>(), quick->property("plainInk").value<QColor>());
            check("Quick 自定正文字色", quick->property("tintedInk").value<QColor>(),
                  contrast ? QColor(Qt::white) : QColor("#395472"));
            const auto marked = quick->property("retained").value<QColor>();
            check("Quick 退焦选区", closeColor(marked, contrast ? p.highlight().color() : tint(view, text, 10)), true);
            check("Quick card", quick->property("cardFill").value<QColor>().rgba(), cardColor.rgba());
            check("Quick text", quick->property("foreground").value<QColor>(), text);
            const auto primary = quick->property("primary").value<QColor>();
            const auto selection = quick->property("selection").value<QColor>();
            const auto selectionText = quick->property("selectionText").value<QColor>();
            if (contrast) {
                for (const auto role : {"primary", "primaryHover", "primaryPressed"})
                    check(role, contrastRatio(quick->property(role).value<QColor>(), Qt::white) >= 7, true);
            } else {
                check("primary", primary, accent);
                check("primary hover", closeColor(quick->property("primaryHover").value<QColor>(),
                      tint(primary, Qt::white, 10)), true);
                check("primary press", closeColor(quick->property("primaryPressed").value<QColor>(),
                      tint(primary, shade, 20)), true);
            }
            check("switch hover", closeColor(quick->property("accentHover").value<QColor>(),
                  tint(accent, Qt::white, 10)), true);
            check("switch press", closeColor(quick->property("accentPressed").value<QColor>(),
                  tint(accent, shade, 20)), true);
            if (!contrast) {
                check("handle", closeColor(quick->property("knob").value<QColor>(), tint(view, Qt::white, 80)), true);
                auto checkTrack = [&](const char *role, int opacity) {
                    const auto track = quick->property(role).value<QColor>();
                    check(role, track.rgb(), feedback.rgb());
                    check(role, qRound(track.alphaF() * 100), opacity);
                };
                checkTrack("trough", 15);
                checkTrack("troughHover", 20);
                checkTrack("troughPressed", 25);
            }
            const auto selectedOn = [&](QColor background, int percent) {
                return contrast ? primary : tint(background, accent, percent);
            };
            check("Quick view selection", selection, selectedOn(view, source.selected));
            check("Quick view hover", quick->property("selectionHover").value<QColor>(),
                  selectedOn(view, source.selectedHover));
            if (QLatin1String(source.drawingStyle) == "native" && !contrast && source.hover == 7)
                check("Quick 表格原生悬停", closeColor(quick->property("cellHover").value<QColor>(),
                      tint(browse, feedback, 4)), true);
            check("Quick 隔行悬停", quick->property("cellHover").value<QColor>().rgb()
                  != quick->property("cellAlternate").value<QColor>().rgb(), true);
            check("Quick 表格选中", closeColor(quick->property("cellFill").value<QColor>(),
                  selectedOn(browse, source.selected)), true);
            check("Quick card selection", closeColor(quick->property("cardSelection").value<QColor>(),
                  tint(cardColor, accent, source.selected)), true);
            if (contrast)
                check("Quick 高对比度选中行文字", quick->property("rowText").value<QColor>(),
                      dark ? QColor(Qt::white) : QColor(0, 0, 5, 204));
            check("Quick sidebar selection", closeColor(quick->property("sidebarSelection").value<QColor>(),
                  contrast || layered ? selectedOn(sidebar, source.selected) : tint(sidebar, feedback, 10)), true);
            check("Quick tab selection", closeColor(quick->property("tabFill").value<QColor>(),
                  contrast || layered ? selectedOn(tabBar, tabWeight) : tabBar), true);
            check("Quick toggle", closeColor(quick->property("toggleFill").value<QColor>(),
                  contrast || layered ? selectedOn(window, source.selected) : tint(window, feedback, 30)), true);
            check("Quick held row", closeColor(quick->property("heldFill").value<QColor>(),
                  tint(window, accent, selectedPress)), true);
            check("Quick neutral press", qRound(quick->property("pressed").value<QColor>().alphaF() * 100), 16);
            check("Quick button hover", quick->property("buttonHover").value<QColor>(), hovered);
            check("Quick button press", quick->property("buttonPressed").value<QColor>(), pressed);
            for (const auto &background : {view, base, sidebar, cardColor, browse})
                for (const int percent : {source.selected, source.selectedHover})
                    check("selection contrast", contrastRatio(selectedOn(background, percent), selectionText) >= 4.5, true);
            check("workspace contrast", contrastRatio(quick->property("workspace").value<QColor>(), text) >= 7, true);
            if (contrast) {
                check("field outline", quick->property("fieldFocus").value<QColor>(), text);
                check("trough contrast", contrastRatio(primary, quick->property("trough").value<QColor>()) >= 3, true);
                check("track contrast", contrastRatio(primary, quick->property("track").value<QColor>()) >= 3, true);
            }
            const auto image = quick->grabWindow();
            check("Quick fill", filledPixel(image), contrast ? primary : accent);
            check("Quick window pixel", image.pixelColor(2, 2), window);
#endif
            if (errors.isEmpty())
                return;
            QThread::msleep(10);
        } while (timer.elapsed() < 3000);
        fail(QString::fromLatin1(profile.id) + " " + variant + ": " + errors.join(", "));
    };

    const auto folder = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/themebridge";
    const auto marker = folder + "/.themebridge-integration.json";
    auto publish = [&](const char *id) {
        QFile fixture(QDir::home().filePath(QString::fromLatin1(id) + ".json"));
        QSaveFile file(marker);
        if (!QDir().mkpath(folder) || !fixture.open(QIODevice::ReadOnly) || !file.open(QIODevice::WriteOnly))
            fail("无法打开临时选择记录");
        const auto content = fixture.readAll();
        if (file.write(content) != content.size() || !file.commit())
            fail("无法发布选择记录");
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
                publish(profile.id);
                set("accent-color", presets[i].name);
                verify(presets[i], dark, false, true, profile);
            }
        }
        // 相同标识更新配置，只改变圆角，不能只比较风格名或配色。
        auto modified = styles[1];
        modified.radius = 11;
        publish("updated");
        verify(last, dark, false, true, modified);
        // 在同一模板里明确改写两块底色，不再叠加变体的染色。
        modified.light.base = 0xf7faf6;
        modified.light.view = 0xf7f9ff;
        modified.dark.base = 0x243229;
        modified.dark.view = 0x1d1e29;
        publish("custom");
        verify(last, dark, false, true, modified);
        // 不同时改动任何系统偏好，单独确认恢复后回到标准。
        if (!QFile::remove(marker))
            fail("无法恢复临时选择记录");
        verify(last, dark, false, true);
        set("enable-animations", "false");
        verify(last, dark, false, false);
        set("high-contrast", "true");
        verify(last, dark, true, false);
        for (const auto &profile : styles) {
            publish(profile.id);
            verify(last, dark, true, false, profile);
        }
        if (!QFile::remove(marker))
            fail("无法恢复临时选择记录");
        set("high-contrast", "false");
        verify(last, dark, false, false);
        set("enable-animations", "true");
        verify(last, dark, false, true);
    }
    set("color-scheme", "prefer-light");
    verify(last, false, false, true);
    if (customized) {
        field->style()->unpolish(field.get());
        precolored->style()->unpolish(precolored.get());
        if (field->palette().text().color() != customText
            || field->palette().isBrushSet(QPalette::Active, QPalette::Highlight)
            || precolored->palette().highlight().color() != customFill
            || precolored->palette().isBrushSet(QPalette::Active, QPalette::HighlightedText))
            fail("移除样式时未按画刷恢复单行输入框的配色");
        customized->style()->unpolish(customized.get());
        const auto custom = customized->palette();
        if (custom.text().color() != customText || custom.highlight().color() != customFill
            || custom.highlightedText().color() != customInk)
            fail("移除样式时丢失了应用后来指定的文字或选区颜色");
    }
    qInfo() << "PASS Qt" << qVersion() << (quickOnly ? "QGuiApplication" : "QApplication") << std::size(styles) * std::size(presets) * 2
            << "variants, live style, scheme, animations and high contrast";
}
