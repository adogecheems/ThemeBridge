// SPDX-License-Identifier: GPL-3.0-or-later
#include <QApplication>
#include <QLabel>
#include <QLineEdit>
#include <QCheckBox>
#include <QPushButton>
#include <QDialogButtonBox>
#include <QBoxLayout>
#include <QGroupBox>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QListWidget>
#include <QScrollArea>
#include <QStyledItemDelegate>
#include <QStyleOptionViewItem>
#include <QTest>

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
    QTest::mousePress(port, Qt::LeftButton, Qt::NoModifier, second.center());
    int held = list->currentRow();
    QTest::mouseRelease(port, Qt::LeftButton, Qt::NoModifier, QPoint(-3, -3));
    int canceled = list->currentRow();
    QTest::mouseClick(port, Qt::LeftButton, Qt::NoModifier, second.center());
    int clicked = list->currentRow();
    QTest::mouseClick(port, Qt::LeftButton, Qt::NoModifier, row.center());
    auto pointer = sample();
    return {{"row", box(row)}, {"second", box(second)}, {"icon", sub(QStyle::SE_ItemViewItemDecoration)},
            {"text", sub(QStyle::SE_ItemViewItemText)}, {"focus", sub(QStyle::SE_ItemViewItemFocusRect)},
            {"pixels", QJsonArray{focus, pointer}}, {"held", held}, {"canceled", canceled},
            {"clicked", clicked}, {"spacing", list->spacing()}, {"frame", list->frameWidth()},
            {"hits", QJsonArray{hit(row.topLeft()), hit(row.bottomRight()),
                                hit(row.topLeft() - QPoint(1, 0)), hit(row.bottomRight() + QPoint(0, 1))}}};
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (app.style()->objectName().toLower() != "themebridgeqt") return 2;
    QWidget window;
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
    rows->addLayout(row);
    form->addStretch();
    area->setWidget(body);
    area->setWidgetResizable(true);
    layout->addWidget(area, 1);
    int host = qEnvironmentVariableIntValue("HOST_SPACING");
    auto buttons = new QDialogButtonBox;
    auto apply = buttons->addButton("Apply", QDialogButtonBox::AcceptRole);
    auto cancel = buttons->addButton("Cancel", QDialogButtonBox::RejectRole);
    outer->addWidget(buttons);
    outer->setContentsMargins(host, host, host, host);
    buttons->layout()->setSpacing(host);
    rows->setSpacing(host);
    QPixmap glyph(32, 32);
    glyph.fill(Qt::red);
    for (auto list : {side, top}) {
        list->setSpacing(host);
        list->setSizeAdjustPolicy(QAbstractScrollArea::AdjustToContents);
        for (auto name : {"General", "Network", "About"})
            new QListWidgetItem(QIcon(glyph), name, list);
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
    auto natural = side->sizeHintForColumn(0);
    output["column"] = QJsonArray{side->visualItemRect(side->item(0)).width(), natural};
    output["form"] = QJsonArray{check->height(), field->height(),
        field->geometry().center().y() - check->geometry().center().y(), row->spacing(),
        buttons->layout()->spacing(), qMax(apply->x() - cancel->geometry().right(),
                                                cancel->x() - apply->geometry().right()) - 1,
        buttons->x(), window.height() - buttons->geometry().bottom() - 1};
    puts(QJsonDocument(output).toJson(QJsonDocument::Compact).constData());
}
