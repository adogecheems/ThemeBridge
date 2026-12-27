// SPDX-License-Identifier: GPL-3.0-or-later
// All changes to this reading list are in-memory.
#include <QtWidgets>

// Qt 5 can round the fallback font's ascent and descent up separately.
// Absorb a single pixel of leading, but let larger labels grow naturally.
static void alignLabel(QLabel *label, int height)
{
    if (label->sizeHint().height() <= height + 1)
        label->setFixedHeight(height);
}

// 切换变体或字号时，列表容器跟随实际行高，避免裁剪末行或留下空白。
class ReadingList final : public QListWidget
{
public:
    void fitRows()
    {
        if (count())
            setFixedHeight(sizeHintForRow(0) * count() + 2 * frameWidth());
    }

protected:
    void changeEvent(QEvent *event) override
    {
        QListWidget::changeEvent(event);
        if (event->type() == QEvent::StyleChange || event->type() == QEvent::FontChange)
            fitRows();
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
    QWidget window;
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
    titleFont.setPixelSize(qRound(QFontInfo(titleFont).pixelSize() * 1.2));
    heading->setFont(titleFont);
    alignLabel(heading, 26);
    header->addWidget(heading, 1);
    header->addWidget(new QLabel("显示序号"));
    auto *numbers = new QCheckBox;
    numbers->setAccessibleName("显示序号");
    numbers->setProperty("themeBridgeSwitch", true);
    header->addWidget(numbers);
    top->addLayout(header);

    const QStringList titles = {"设计中的留白", "色彩与构图", "版式的节奏"};
    auto *list = new ReadingList;
    list->setProperty("themeBridgeCard", true);
    list->viewport()->setAutoFillBackground(false);
    list->setAccessibleName("阅读清单");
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
    alignLabel(caption, 22);
    line->addWidget(caption, 1);
    auto *value = new QLabel;
    line->addWidget(value);
    column->addLayout(line);
    auto *slider = new QSlider(Qt::Horizontal);
    slider->setMinimumHeight(34);
    slider->setAccessibleName("阅读进度");
    slider->setRange(0, 100);
    auto *track = new QHBoxLayout;
    // The style now reserves 4px inside the slider at each end.
    track->setContentsMargins(8, 0, 8, 0);
    track->addWidget(slider);
    column->addLayout(track);

    auto *actions = new QHBoxLayout;
    actions->setSpacing(10);
    auto *reset = new QPushButton("重置");
    auto *finish = new QPushButton("标为已读");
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
