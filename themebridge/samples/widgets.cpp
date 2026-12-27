// SPDX-License-Identifier: GPL-3.0-or-later
// All changes to this reading list are in-memory.
#include <QApplication>
#include <QCheckBox>
#include <QFocusEvent>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QListWidget>
#include <QPushButton>
#include <QSlider>
#include <QStylePainter>
#include <QStyledItemDelegate>
#include <QVBoxLayout>

// Qt 5 can round the fallback font's ascent and descent up separately.
// Absorb a single pixel of leading, but let larger labels grow naturally.
static void alignLabel(QLabel *label, int height)
{
    if (label->sizeHint().height() <= height + 1)
        label->setFixedHeight(height);
}

// 控件会裁掉边界外的绘制，外侧焦点框由窗口调用同一套样式绘制。
class ReadingWindow final : public QWidget
{
protected:
    void paintEvent(QPaintEvent *event) override
    {
        QWidget::paintEvent(event);
        auto *button = qobject_cast<QAbstractButton *>(focusWidget());
        const auto *action = qobject_cast<QPushButton *>(button);
        if (!button || !button->hasFocus() || (action && !action->isDefault()))
            return;
        QStyleOptionFocusRect focus;
        focus.initFrom(button);
        if (!(focus.state & QStyle::State_KeyboardFocusChange))
            return;
        if (!action)
            focus.rect.setHeight(style()->pixelMetric(QStyle::PM_IndicatorHeight, nullptr, button));
        focus.rect.moveCenter(button->geometry().center());
        focus.rect.adjust(-3, -3, 3, 3);
        QPainter painter(this);
        style()->drawPrimitive(QStyle::PE_FrameFocusRect, &focus, &painter);
    }
};

template<class Button, QStyle::ControlElement element>
class OutlinedButton final : public Button
{
public:
    using Button::Button;

protected:
    void paintEvent(QPaintEvent *) override
    {
        QStyleOptionButton option;
        this->initStyleOption(&option);
        option.state &= ~QStyle::State_HasFocus;
        QStylePainter painter(this);
        if (this->isEnabled()) {
            painter.drawControl(element, option);
            return;
        }

        // 禁用时按整颗按钮叠加透明度，避免文字与底色分别叠加后发灰。
        QPixmap layer(this->size() * this->devicePixelRatioF());
        layer.setDevicePixelRatio(this->devicePixelRatioF());
        layer.fill(Qt::transparent);
        QPainter group(&layer);
        group.setFont(this->font());
        option.state |= QStyle::State_Enabled;
        option.state &= ~QStyle::State_MouseOver;
        this->style()->drawControl(element, &option, &group, this);
        group.end();
        painter.setOpacity(this->style()->property("themeBridgeFallbackReason") == "high-contrast" ? 0.4 : 0.5);
        painter.drawPixmap(0, 0, layer);
    }
};

// 阅读清单给文本预留 40 像素，普通卡片列表仍由样式决定行高。
// 前两行各留一个透明分隔，选区与键盘焦点只绘制在分隔上方。
class ReadingRow final : public QStyledItemDelegate
{
    static int separator(const QModelIndex &index)
    {
        return index.row() + 1 < index.model()->rowCount();
    }

public:
    using QStyledItemDelegate::QStyledItemDelegate;

    QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const override
    {
        auto size = QStyledItemDelegate::sizeHint(option, index);
        QStyleOptionButton button;
        const int height = QApplication::style()->sizeFromContents(
            QStyle::CT_PushButton, &button, QSize(0, 0)).height();
        const int padding = 4 + qMax(0, height - 34);
        const int label = option.fontMetrics.size(Qt::TextSingleLine, index.data().toString()).height();
        // 有描边时，首尾两行的外侧留白已由列表边框占据。
        const auto *list = qobject_cast<const QListWidget *>(option.widget);
        const int edge = list && (!index.row() || !separator(index)) ? list->frameWidth() : 0;
        size.setHeight(qMax(size.height(), qMax(40, label) + padding) + separator(index) - edge);
        return size;
    }

    void paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const override
    {
        auto row = option;
        // 分开绘制焦点，避免 Fusion 在鼠标点击和分隔处补画圆角框。
        const bool keyboard = (row.state & QStyle::State_HasFocus) && row.widget
            && row.widget->testAttribute(Qt::WA_KeyboardFocusChange);
        row.state &= ~QStyle::State_HasFocus;
        row.rect.adjust(0, 0, 0, -separator(index));
        QStyledItemDelegate::paint(painter, row, index);
        if (keyboard) {
            QStyleOptionFocusRect focus;
            focus.initFrom(row.widget);
            focus.rect = row.rect;
            row.widget->style()->drawPrimitive(QStyle::PE_FrameFocusRect, &focus, painter);
        }
    }
};

// 切换变体或字号时，列表容器跟随实际行高，避免裁剪末行或留下空白。
class ReadingList final : public QListWidget
{
public:
    void fitRows()
    {
        int height = 2 * frameWidth();
        for (int i = 0; i < count(); ++i)
            height += sizeHintForRow(i);
        setFixedHeight(height);
    }

protected:
    void focusInEvent(QFocusEvent *event) override
    {
        QListWidget::focusInEvent(event);
        setAttribute(Qt::WA_KeyboardFocusChange,
                     event->reason() == Qt::TabFocusReason || event->reason() == Qt::BacktabFocusReason);
    }

    void mousePressEvent(QMouseEvent *event) override
    {
        setAttribute(Qt::WA_KeyboardFocusChange, false);
        QListWidget::mousePressEvent(event);
    }

    void keyPressEvent(QKeyEvent *event) override
    {
        setAttribute(Qt::WA_KeyboardFocusChange);
        QListWidget::keyPressEvent(event);
    }

    void changeEvent(QEvent *event) override
    {
        QListWidget::changeEvent(event);
        if (event->type() == QEvent::StyleChange || event->type() == QEvent::FontChange)
            fitRows();
    }
};

// GTK 的轨道两端比滑块中心多出 2 像素。仅缩进轨道，保留 QSlider 的
// 原始滑块行程与命中区域，让鼠标拖到两端时也能到达 0 和 100。
class ReadingSlider final : public QSlider
{
public:
    using QSlider::QSlider;

protected:
    void paintEvent(QPaintEvent *) override
    {
        QStylePainter painter(this);
        QStyleOptionSlider option;
        initStyleOption(&option);
        option.subControls = QStyle::SC_SliderGroove;
        option.rect.adjust(8, 0, -8, 0);
        painter.drawComplexControl(QStyle::CC_Slider, option);
        option.subControls = QStyle::SC_SliderHandle;
        option.rect = rect();
        painter.drawComplexControl(QStyle::CC_Slider, option);
    }
};

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (app.style()->objectName().compare("ThemeBridgeQt", Qt::CaseInsensitive)) {
        qCritical("无法加载 ThemeBridge Qt 样式，请检查 Qt 插件版本。");
        return 1;
    }
    if (app.arguments().contains("--diagnose")) {
        const auto requested = app.style()->property("themeBridgeRequestedTheme");
        const auto actual = app.style()->property("themeBridgeStyleId");
        const auto reason = app.style()->property("themeBridgeFallbackReason");
        if (!requested.isValid() || !actual.isValid() || !reason.isValid()) {
            qCritical("当前 ThemeBridge Qt 样式未提供主题诊断信息。");
            return 1;
        }
        // 旧版插件仍能报告回退原因，缺少字段路径时返回空字符串。
        const auto field = app.style()->property("themeBridgeValidationField");
        const QJsonObject report{{"requestedTheme", requested.toString()},
                                 {"apiVersion", app.style()->property("themeBridgeApiVersion").toInt()},
                                 {"requestedDrawingStyle", app.style()->property("themeBridgeRequestedDrawingStyle").toString()},
                                 {"drawingStyle", app.style()->property("themeBridgeDrawingStyle").toString()},
                                 {"drawingFallbackReason", app.style()->property("themeBridgeDrawingFallbackReason").toString()},
                                 {"styleId", actual.toString()},
                                 {"fallbackReason", reason.toString()},
                                 {"validationField", field.toString()}};
        std::puts(QJsonDocument(report).toJson(QJsonDocument::Compact).constData());
        return 0;
    }
    ReadingWindow window;
    QObject::connect(&app, &QApplication::focusChanged, &window, [&] { window.update(); });
    // Qt 在布局前将字形大小取整，按原始点数还原 Pango 的分数间距。
    auto font = window.font();
    const qreal em = font.pointSizeF() > 0 ? font.pointSizeF() * 96 / 72 : font.pixelSize();
    font.setLetterSpacing(QFont::PercentageSpacing, 100 * em / QFontInfo(font).pixelSize());
    window.setFont(font);
    window.setWindowTitle(QString("Qt %1 Widgets 主题预览").arg(QT_VERSION_MAJOR));
    auto *column = new QVBoxLayout(&window);
    // Use the existing gaps above and below the 26px track for its shadow.
    constexpr int shadowSpace = 3;
    column->setContentsMargins(24, 22 - shadowSpace, 24, 24);
    column->setSpacing(14);

    auto *top = new QVBoxLayout;
    top->setSpacing(14 - shadowSpace);
    column->addLayout(top);
    auto *header = new QHBoxLayout;
    header->setSpacing(8);
    auto *heading = new QLabel("阅读清单");
    auto titleFont = heading->font();
    titleFont.setBold(true);
    titleFont.setPixelSize(qRound(em * 1.2));
    titleFont.setLetterSpacing(QFont::PercentageSpacing, 100 * em * 1.2 / titleFont.pixelSize());
    heading->setFont(titleFont);
    // 开关上下各占 3 像素的投影不应挤占大字号标题的行高。
    heading->setContentsMargins(0, shadowSpace, 0, shadowSpace);
    alignLabel(heading, 26 + 2 * shadowSpace);
    header->addWidget(heading, 1);
    header->addWidget(new QLabel("显示序号"));
    auto *numbers = new OutlinedButton<QCheckBox, QStyle::CE_CheckBox>;
    numbers->setAccessibleName("显示序号");
    numbers->setProperty("themeBridgeSwitch", true);
    header->addWidget(numbers);
    top->addLayout(header);

    const QStringList titles = {"设计中的留白", "色彩与构图", "版式的节奏"};
    auto *list = new ReadingList;
    list->setProperty("themeBridgeCard", true);
    list->viewport()->setAutoFillBackground(false);
    list->setAccessibleName("阅读清单");
    list->setItemDelegate(new ReadingRow(list));
    list->addItems(titles);
    top->addWidget(list);
    column->addStretch();
    QObject::connect(numbers, &QCheckBox::toggled, [&](bool enabled) {
        for (int i = 0; i < titles.size(); ++i)
            list->item(i)->setText((enabled ? QString("0%1      ").arg(i + 1) : QString()) + titles[i]);
    });
    numbers->setChecked(true);

    auto *line = new QHBoxLayout;
    auto *caption = new QLabel("阅读进度");
#if QT_VERSION < QT_VERSION_CHECK(6, 0, 0)
    // Qt 5 会把回退字体的上下两侧分别向上取整。
    caption->setFixedHeight(qMax(22, caption->sizeHint().height() - 1));
#else
    alignLabel(caption, 22);
#endif
    line->addWidget(caption, 1);
    auto *value = new QLabel;
    line->addWidget(value);
    column->addLayout(line);
    auto *slider = new ReadingSlider(Qt::Horizontal);
    slider->setMinimumHeight(34);
    slider->setAccessibleName("阅读进度");
    slider->setRange(0, 100);
    column->addWidget(slider);

    auto *actions = new QHBoxLayout;
    actions->setSpacing(10);
    auto *reset = new QPushButton("重置");
    auto *finish = new OutlinedButton<QPushButton, QStyle::CE_PushButton>("标为已读");
    finish->setDefault(true);
    actions->addStretch();
    actions->addWidget(reset);
    actions->addWidget(finish);
    column->addLayout(actions);

    const QVector<int> initial = {24, 68, 45};
    auto progress = initial;
    QObject::connect(slider, &QSlider::valueChanged, [&](int n) {
        value->setText(QString::number(n) + "%");
        finish->setEnabled(n != 100);
        if (list->currentRow() >= 0)
            progress[list->currentRow()] = n;
    });
    QObject::connect(list, &QListWidget::currentRowChanged, [&](int i) {
        if (i >= 0)
            slider->setValue(progress[i]);
    });
    QObject::connect(reset, &QPushButton::clicked, [&] {
        progress = initial;
        list->setCurrentRow(1);
        slider->setValue(progress[1]);
        numbers->setChecked(true);
    });
    QObject::connect(finish, &QPushButton::clicked, [=] { slider->setValue(100); });
    list->setCurrentRow(1);
    // Let the style size the rows after their titles and font are available.
    list->ensurePolished();
    list->fitRows();
    window.resize(480, 384);
    window.show();
    return app.exec();
}
