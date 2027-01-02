// SPDX-License-Identifier: GPL-3.0-or-later
#include <QApplication>
#include <QDialog>
#include <QAccessible>
#include <QInputMethodEvent>
#include <QLabel>
#include <QLineEdit>
#include <QCheckBox>
#include <QComboBox>
#include <QSpinBox>
#include <QSlider>
#include <QPushButton>
#include <QDialogButtonBox>
#include <QBoxLayout>
#include <QGroupBox>
#include <QJsonDocument>
#include <QIconEngine>
#include <QPainter>
#include <QJsonObject>
#include <QJsonArray>
#include <QListWidget>
#include <QScrollArea>
#include <QStyledItemDelegate>
#include <QStyleOptionViewItem>
#include <QTest>
#include "widgets_heading.h"

// 同一命名协议下使用可着色、半透明和多色三个区域，独立检查屏幕像素。
class Glyph final : public QIconEngine
{
    bool multicolor;
public:
    explicit Glyph(bool multi) : multicolor(multi) {}
    QIconEngine *clone() const override { return new Glyph(multicolor); }
#if QT_VERSION_MAJOR >= 6
    QString iconName() override
#else
    QString iconName() const override
#endif
    {
        return QStringLiteral("test-symbolic");
    }
    void paint(QPainter *p, const QRect &rect, QIcon::Mode, QIcon::State) override
    {
        p->fillRect(rect.adjusted(2, 2, -8, -2), QColor(46, 52, 54));
        p->fillRect(rect.adjusted(8, 2, -2, -2), multicolor ? QColor(240, 128, 64)
                                                            : QColor(46, 52, 54, 128));
    }
};

class List : public QListWidget
{
public:
    QSize viewportSizeHint() const override
    {
        auto hint = QListWidget::viewportSizeHint();
        if (viewMode() == ListMode && count()) hint.setWidth(sizeHintForColumn(0));
        return hint;
    }
    QStyleOptionViewItem option() const
    {
        struct Delegate : QStyledItemDelegate { using QStyledItemDelegate::initStyleOption; };
        QStyleOptionViewItem option;
#if QT_VERSION_MAJOR >= 6
        initViewItemOption(&option);
#else
        option = viewOptions();
#endif
        Delegate().initStyleOption(&option, model()->index(0, 0));
        option.rect = visualItemRect(item(0));
        return option;
    }
};

QJsonObject measure(List *list)
{
    auto option = list->option();
    auto port = list->viewport();
    auto style = list->style();
    auto box = [&](QRect rect) {
        auto pos = port->mapTo(list, rect.topLeft());
        return QJsonArray{pos.x(), pos.y(), rect.width(), rect.height()};
    };
    auto sub = [&](QStyle::SubElement part) {
        return box(style->subElementRect(part, &option, list));
    };
    auto row = option.rect;
    auto second = list->visualItemRect(list->item(1));
    auto hit = [&](QPoint pt) { return list->indexAt(pt).row(); };
    auto sample = [&]() {
        QApplication::processEvents();
        auto image = port->grab().toImage();
        auto point = QPoint(row.center().x(), row.top());
        return image.pixelColor(point * image.devicePixelRatio()).name();
    };
    list->setCurrentRow(0);
    list->setFocus(Qt::TabFocusReason);
    QTest::keyClick(list, Qt::Key_Down);
    QTest::keyClick(list, Qt::Key_Up);
    auto focus = sample();
    auto icon = style->subElementRect(QStyle::SE_ItemViewItemDecoration, &option, list);
    auto image = port->grab().toImage();
    auto pixels = [&](QRect area) {
        auto read = [&](int offset) {
            QPoint point = area.topLeft() + QPoint(offset, 8);
            return image.pixelColor(point * image.devicePixelRatio()).name();
        };
        return QJsonArray{read(0), read(4), read(11)};
    };
    auto firstGlyph = pixels(icon);
    auto secondOption = option;
    secondOption.rect = second;
    auto nextGlyph = pixels(style->subElementRect(QStyle::SE_ItemViewItemDecoration, &secondOption, list));
    QTest::mousePress(port, Qt::LeftButton, Qt::NoModifier, second.center());
    int held = list->currentRow();
    QTest::mouseRelease(port, Qt::LeftButton, Qt::NoModifier, QPoint(-3, -3));
    int canceled = list->currentRow();
    QTest::mouseClick(port, Qt::LeftButton, Qt::NoModifier, second.center());
    int clicked = list->currentRow();
    QTest::mouseClick(port, Qt::LeftButton, Qt::NoModifier, row.center());
    auto pointer = sample();
    auto adapter = list->property("_themeBridgeSettingsNavigation").value<QObject *>();
    double baseline = -1;
    if (adapter && adapter->parent() == list)
        QMetaObject::invokeMethod(adapter, "paintedBaseline", Qt::DirectConnection,
                                  Q_RETURN_ARG(double, baseline), Q_ARG(int, 0));
    return {{"baseline", baseline}, {"glyph", firstGlyph}, {"art", nextGlyph}, {"scale", image.devicePixelRatio()},
            {"row", box(row)}, {"second", box(second)}, {"icon", sub(QStyle::SE_ItemViewItemDecoration)},
            {"text", sub(QStyle::SE_ItemViewItemText)}, {"focus", sub(QStyle::SE_ItemViewItemFocusRect)},
            {"pixels", QJsonArray{focus, pointer}}, {"held", held}, {"canceled", canceled},
            {"clicked", clicked}, {"spacing", list->spacing()}, {"frame", list->frameWidth()},
            {"hits", QJsonArray{hit(row.topLeft()), hit(row.bottomRight()),
                                hit(row.topLeft() - QPoint(1, 0)), hit(row.bottomRight() + QPoint(0, 1))}}};
}

#include <X11/extensions/XTest.h>

QJsonArray edges(List *list)
{
    auto display = XOpenDisplay(nullptr);
    if (!display) return {};
    QJsonArray readings;
    auto port = list->viewport();
    const auto row = list->visualItemRect(list->item(0));
    const int scale = qRound(port->devicePixelRatioF());
    const int start = port->mapToGlobal(row.topLeft()).x() * scale;
    const int end = start + row.width() * scale;
    const int y = port->mapToGlobal(row.center()).y() * scale;
    // 输入和取色都在物理像素网格上，分别记录左右两端边内及边外的第一格。
    for (int x : {start - 1, start, end, end - 1}) {
        list->setCurrentRow(1);
        XTestFakeMotionEvent(display, -1, x, y, CurrentTime);
        XSync(display, False);
        QTest::qWait(40);
        auto image = port->grab().toImage();
        auto point = QPoint(row.center().x(), row.top() + 4);
        auto color = image.pixelColor(point * scale).name();
        XTestFakeButtonEvent(display, 1, True, CurrentTime);
        XTestFakeButtonEvent(display, 1, False, CurrentTime);
        XSync(display, False);
        QTest::qWait(40);
        readings.append(QJsonArray{x, color, list->currentRow()});
    }
    XCloseDisplay(display);
    return readings;
}

// 按实际列表窗口和输入控件核对开合、焦点与提交，查询沿用 Qt 公共接口。
QJsonObject interact(QScrollArea *area, QComboBox *combo, QLineEdit *field, QPushButton *apply)
{
    area->ensureWidgetVisible(combo);
    combo->setFocus(Qt::TabFocusReason);
    QTest::qWait(30);
    const QRect source(combo->mapToGlobal(QPoint()), combo->size());
    int accepts = 0;
    const auto activation = QObject::connect(apply, &QPushButton::clicked, [&] { ++accepts; });
    QTest::keyClick(combo, Qt::Key_Down, Qt::AltModifier);
    QTest::qWait(50);
    auto view = combo->view();
    const QRect panel(view->viewport()->mapToGlobal(QPoint()), view->viewport()->size());
    const int row = view->sizeHintForRow(0);
    const bool open = view->isVisible() && QApplication::activePopupWidget() == view->window();
    QTest::keyClick(view, Qt::Key_End);
    QTest::keyClick(view, Qt::Key_Escape);
    QTest::qWait(30);
    const bool canceled = !view->isVisible() && combo->hasFocus() && combo->currentIndex() == 0;
    auto accessible = QAccessible::queryAccessibleInterface(combo);
    const bool semantic = accessible && accessible->role() == QAccessible::ComboBox
        && !accessible->text(QAccessible::Name).isEmpty();
    QTest::keyClick(combo, Qt::Key_Down, Qt::AltModifier);
    QTest::qWait(30);
    QTest::keyClick(view, Qt::Key_End);
    QTest::keyClick(view, Qt::Key_Return);
    QTest::qWait(30);
    const bool chosen = !view->isVisible() && combo->hasFocus() && combo->currentIndex() == 1;

    area->ensureWidgetVisible(field);
    field->setFocus(Qt::TabFocusReason);
    const auto old = field->text();
    QInputMethodEvent composition(QStringLiteral("ce"), {});
    QApplication::sendEvent(field, &composition);
    const bool pending = field->text() == old;
    QInputMethodEvent confirm;
    confirm.setCommitString(QStringLiteral("测"));
    QApplication::sendEvent(field, &confirm);
    const bool committed = field->hasFocus() && field->text() == old + QStringLiteral("测");
    const bool withinPopup = accepts == 0;
    QTest::keyClick(field, Qt::Key_Return);
    QObject::disconnect(activation);
    combo->insertSeparator(2);
    combo->addItem("Other");
    combo->setItemData(3, QSize(64, 18), Qt::SizeHintRole);
    return {{"default", withinPopup && accepts == 1}, {"open", open}, {"canceled", canceled},
            {"chosen", chosen}, {"buddy", semantic}, {"pending", pending}, {"commit", committed},
            {"width", view->window()->width()}, {"height", row}, {"total", panel.height()},
            {"overlap", panel.intersected(source).height()},
            {"hints", view->sizeHintForRow(2) < row && view->sizeHintForRow(3) == 18}};
}

// 由样式提供实际命中区，分别检查行程两端、反向和普通进度。
static QJsonObject formControls(QCheckBox *check, QSlider *slider)
{
    QStyleOptionButton mark;
    mark.initFrom(check);
    mark.state = QStyle::State_Enabled | QStyle::State_On;
    mark.rect = QRect(0, 0, 20, 20);
    QImage image(220, 40, QImage::Format_ARGB32_Premultiplied);
    QPainter painter(&image);
    QJsonArray fills, centers;
    for (auto type : {QStyle::PE_IndicatorCheckBox, QStyle::PE_IndicatorRadioButton}) {
        check->style()->drawPrimitive(type, &mark, &painter, check);
        fills.append(image.pixelColor(10, 4).name());
    }
    QStyleOptionSlider scale;
    scale.initFrom(slider);
    scale.state = QStyle::State_Enabled | QStyle::State_Horizontal;
    scale.orientation = Qt::Horizontal;
    scale.rect = image.rect();
    scale.maximum = 100;
    for (bool reverse : {false, true}) {
        scale.upsideDown = reverse;
        for (int value : {0, 25, 100}) {
            scale.sliderPosition = scale.sliderValue = value;
            const auto handle = slider->style()->subControlRect(
                QStyle::CC_Slider, &scale, QStyle::SC_SliderHandle, slider);
            centers.append(handle.x() + handle.width() / 2);
        }
    }
    slider->style()->drawComplexControl(QStyle::CC_Slider, &scale, &painter, slider);
    fills.append(image.pixelColor(image.rect().center()).name());
    return {{"fills", fills}, {"centers", centers}, {"width", image.width()},
            {"accent", QApplication::palette().color(QPalette::Highlight).name()}};
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (app.style()->objectName().toLower() != "themebridgeqt") return 2;
    QDialog window;
    auto outer = new QVBoxLayout(&window);
    auto layout = new QHBoxLayout;
    outer->addLayout(layout, 1);
    auto side = new List;
    layout->addWidget(side);
    auto area = new QScrollArea;
    auto body = new QWidget;
    auto form = new QVBoxLayout(body);
    auto top = new List;
    top->setViewMode(QListView::IconMode);
    top->setMovement(QListView::Static);
    top->setResizeMode(QListView::Adjust);
    form->addWidget(top);
    auto group = new QGroupBox;
    form->addWidget(group);
    auto rows = new QVBoxLayout(group);
    auto check = new QCheckBox("Notify");
    rows->addWidget(check);
    auto field = new QLineEdit;
    auto label = new QLabel("Destination");
    label->setBuddy(field);
    auto row = new QHBoxLayout;
    row->addWidget(label);
    row->addWidget(field);
    auto trailing = new QPushButton("Browse");
    row->addWidget(trailing);
    rows->addLayout(row);
    auto controls = new QHBoxLayout;
    auto combo = new QComboBox;
    combo->addItems({"FTP", "SFTP"});
    auto spin = new QSpinBox;
    auto title = new QLabel("Server");
    title->setBuddy(combo);
    controls->addWidget(title);
    controls->addStretch();
    controls->addWidget(combo);
    controls->addWidget(spin);
    rows->addLayout(controls);
    auto scaling = new QHBoxLayout;
    auto slider = new QSlider(Qt::Horizontal);
    auto caption = new QLabel("Size");
    caption->setBuddy(slider);
    auto feedback = new QLabel("9%");
    scaling->addWidget(caption);
    scaling->addWidget(slider);
    scaling->addWidget(feedback);
    rows->addLayout(scaling);
    form->addStretch();
    area->setWidget(body);
    area->setWidgetResizable(true);
    layout->addWidget(area, 1);
    int host = qEnvironmentVariableIntValue("HOST_SPACING");
    auto buttons = new QDialogButtonBox;
    auto apply = buttons->addButton("Apply", QDialogButtonBox::AcceptRole);
    auto cancel = buttons->addButton("Cancel", QDialogButtonBox::RejectRole);
    // 固定对话框的默认动作，防止焦点经过其他按钮时临时更换。
    for (auto button : {trailing, cancel, apply}) button->setAutoDefault(false);
    apply->setDefault(true);
    outer->addWidget(buttons);
    if (host) trailing->setMinimumHeight(41);
    outer->setContentsMargins(host, host, host, host);
    buttons->layout()->setSpacing(host);
    rows->setSpacing(host);
    for (auto list : {side, top}) {
        list->setSpacing(host);
        list->setSizeAdjustPolicy(QAbstractScrollArea::AdjustToContents);
        new QListWidgetItem(QIcon(new Glyph(false)), "General", list);
        new QListWidgetItem(QIcon(new Glyph(true)), "Network", list);
        new QListWidgetItem(QIcon(new Glyph(false)), "About", list);
    }
    if (host)
        side->setSizePolicy(QSizePolicy::Maximum, QSizePolicy::Expanding);
    else
        side->setFixedWidth(240);
    top->setFixedHeight(150);
    window.resize(820, 380);
    window.show();
    window.activateWindow();
    QTest::qWait(50);
    QJsonObject output{{"qt", qVersion()}, {"horizontal", measure(side)}, {"vertical", measure(top)}};
    output["edge"] = edges(side);
    if (qEnvironmentVariableIsSet("SAMPLE_PAINT")) {
        output["controls"] = formControls(check, slider);
        auto sample = [](QWidget *widget, int x, int y) {
            const auto image = widget->grab().toImage();
            return image.pixelColor(QPoint(x, y) * image.devicePixelRatio()).name();
        };
        output["surfaces"] = QJsonArray{
            sample(side, 0, 0), sample(top->viewport(), top->viewport()->width() - 3, 3),
            sample(group, group->width() - 28, check->geometry().center().y()),
            sample(group, group->width() / 2, 0), sample(buttons, 2, 0), sample(buttons, 2, 8),
            sample(apply, 8, apply->height() / 2), sample(cancel, 8, cancel->height() / 2),
            sample(field, field->width() / 2, field->height() / 2),
            sample(combo, combo->width() / 2, combo->height() / 2)
        };
    }
    output["layout"] = QJsonArray{side->x(), side->y(), layout->spacing(), group->x(),
                                   area->frameWidth(), top->height(), apply->sizeHint().width(),
                                   apply->fontMetrics().horizontalAdvance(apply->text())};
    auto natural = side->sizeHintForColumn(0);
    output["column"] = QJsonArray{side->visualItemRect(side->item(0)).width(), natural};
    output["form"] = QJsonArray{check->height(), field->height(),
        field->geometry().center().y() - check->geometry().center().y(),
        field->x() - label->geometry().right() - 1,
        buttons->layout()->spacing(), qMax(apply->x() - cancel->geometry().right(),
                                                cancel->x() - apply->geometry().right()) - 1,
        buttons->x(), window.height() - buttons->y() - buttons->height(),
        window.height() - apply->mapTo(&window, QPoint(0, apply->height())).y()};
    output["fields"] = QJsonArray{combo->width(), spin->width(), combo->height(), spin->height(),
                                      spin->x() - combo->geometry().right() - 1,
                                      check->x(), group->width() - check->width()};
    const int initial = feedback->width();
    feedback->setText("100%");
    QTest::qWait(20);
    const auto bounds = feedback->fontMetrics().tightBoundingRect(feedback->text());
    output["feedback"] = QJsonArray{initial, feedback->width(), bounds.width(),
                                       feedback->x() - slider->geometry().right() - 1};
    // 应用在接管后调整过的属性应当保留；其余请求和布局能够恢复。
    field->setMinimumHeight(45);
    if (qEnvironmentVariableIsSet("SAMPLE_PAINT"))
        output["popup"] = interact(area, combo, field, apply);
    side->style()->unpolish(side);
    output["restored"] = QJsonArray{outer->contentsMargins().left(), area->frameWidth() > 0,
                                    field->minimumHeight(), buttons->layout()->spacing(),
                                    buttons->layout()->contentsMargins().bottom(), row->count()};
    if (qEnvironmentVariableIsSet("SAMPLE_PAINT") && !headingRestored()) {
        qWarning("设置页标题样式或离开后的恢复不符");
        return 3;
    }
    puts(QJsonDocument(output).toJson(QJsonDocument::Compact).constData());
}
