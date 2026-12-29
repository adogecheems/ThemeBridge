// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "workspace.h"

// 查询真实列表项和公开样式的子区域，不重写委托的尺寸、绘制与交互。
class Navigation : public QListWidget {
    struct Options : QStyledItemDelegate {
        using QStyledItemDelegate::initStyleOption;
    };
public:
    void inspect(Frame &frame, const QString &prefix)
    {
        for (int i = 0; i < count(); ++i) {
            const QString id = prefix + item(i)->data(Qt::UserRole).toString();
            const auto index = model()->index(i, 0);
            frame.item(id, this, index);
            if (!frame.objects.contains(id)) continue;
            QStyleOptionViewItem option;
#if QT_VERSION_MAJOR >= 6
            initViewItemOption(&option);
#else
            option = viewOptions();
#endif
            Options().initStyleOption(&option, index);
            option.rect = visualRect(index);
            if (selectionModel()->isSelected(index)) option.state |= QStyle::State_Selected;
            if (hasFocus() && currentIndex() == index) option.state |= QStyle::State_HasFocus;
            auto entry = frame.objects[id].toObject();
            auto measure = [&](QString name, QStyle::SubElement part) {
                auto box = style()->subElementRect(part, &option, this);
                if (box.isEmpty()) return;
                auto point = viewport()->mapTo(frame.window, box.topLeft());
                entry[name] = Array{point.x(), point.y(), box.width(), box.height()};
            };
            measure("icon", QStyle::SE_ItemViewItemDecoration);
            measure("text", QStyle::SE_ItemViewItemText);
            entry["geometrySource"] = "QStyle::subElementRect";
            frame.objects[id] = entry;
        }
    }
};

void Workspace::setupSettings()
{
    if (classic) {
        settingsDialog = record.watch("settingsDialog", new QDialog(this));
        settingsDialog->setWindowTitle(links["preferences"]->text(0));
        settingsPage = settingsDialog;
        connect(settingsDialog, &QDialog::finished, this, [this] { leaveSettings(); });
    } else {
        settingsPage = new QWidget;
        pages->addWidget(settingsPage);
    }
    auto layout = new QVBoxLayout(settingsPage);
    auto stacked = new Navigation;
    stacked->setViewMode(QListView::IconMode);
    stacked->setMovement(QListView::Static);
    stacked->setResizeMode(QListView::Adjust);
    stacked->setSizeAdjustPolicy(QAbstractScrollArea::AdjustToContents);
    stacked->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
    layout->addWidget(stacked);
    auto split = new QSplitter;
    layout->addWidget(split, 1);
    auto nav = new Navigation;
    split->addWidget(nav);
    for (auto value : data["navigation"].toArray()) {
        const auto item = value.toObject();
        const auto image = icon(item["icon"].toString(), QStyle::SP_ComputerIcon);
        for (auto list : {nav, stacked}) {
            auto row = new QListWidgetItem(image, item["name"].toString(), list);
            row->setData(Qt::UserRole, item["id"].toString());
        }
    }
    auto groups = record.watch("group", new QStackedWidget);
    split->addWidget(groups);
    split->setStretchFactor(1, 1);
    split->setChildrenCollapsible(false);

    auto general = new QGroupBox("常规");
    auto form = new QFormLayout(general);
    form->setRowWrapPolicy(QFormLayout::WrapLongRows);
    auto automatic = record.watch("auto", new QRadioButton("自动"));
    auto manual = record.watch("manual", new QRadioButton("手动"));
    auto volume = record.watch("volume", new QSlider(Qt::Horizontal));
    volume->setRange(0, 100);
    auto path = record.watch("path", new QLineEdit);
    auto browse = record.watch("browse", new QPushButton("浏览"));
    auto invalid = record.watch("invalid", new QLabel(data["errors"].toObject()["invalid"].toString()));
    form->addRow("传输模式", automatic);
    form->addRow("", manual);
    form->addRow("提示音量", volume);
    form->addRow("保存路径", path);
    form->addRow(browse);
    form->addRow(invalid);
    groups->addWidget(scrollable(general));
    auto network = new QGroupBox("网络");
    form = new QFormLayout(network);
    auto notify = record.watch("notify", new QCheckBox("完成后通知"));
    auto protocol = record.watch("protocol", new QComboBox);
    for (auto value : preferences["protocols"].toArray()) protocol->addItem(value.toString());
    auto connections = record.watch("connections", new QSpinBox);
    connections->setRange(1, 64);
    form->addRow(notify);
    form->addRow("传输协议", protocol);
    form->addRow("并发连接", connections);
    groups->addWidget(scrollable(network));

    auto footer = record.watch("footer", new QDialogButtonBox);
    auto apply = record.watch("apply", footer->addButton("应用", QDialogButtonBox::AcceptRole));
    cancel = record.watch("cancel", footer->addButton("取消", QDialogButtonBox::RejectRole));
    layout->addWidget(footer);
    auto select = [=](int index) {
        if (index < 0) return;
        QSignalBlocker a(nav), b(stacked);
        nav->setCurrentRow(index);
        stacked->setCurrentRow(index);
        groups->setCurrentIndex(index);
    };
    connect(nav, &QListWidget::currentRowChanged, this, select);
    connect(stacked, &QListWidget::currentRowChanged, this, select);
    QWidget::setTabOrder(cancel, nav);
    QWidget::setTabOrder(nav, notify);
    QWidget::setTabOrder(notify, protocol);
    QWidget::setTabOrder(protocol, connections);
    QWidget::setTabOrder(connections, stacked);
    connect(path, &QLineEdit::textChanged, this, [=] { invalid->hide(); });
    connect(browse, &QPushButton::clicked, this, [=] {
        if (!sandbox.isValid()) return;
        QFileDialog dialog(settingsPage, "选择保存目录", sandbox.path());
        dialog.setOption(QFileDialog::DontUseNativeDialog);
        dialog.setFileMode(QFileDialog::Directory);
        dialog.setOption(QFileDialog::ReadOnly);
        record.watch("pathDialog", &dialog);
        if (dialog.exec() == QDialog::Accepted)
            path->setText(dialog.selectedFiles().first());
        settingsPage->window()->activateWindow();
        browse->setFocus();
    });
    resetSettings = [=] {
        select(0);
        notify->setChecked(preferences["notify"].toBool());
        automatic->setChecked(preferences["mode"].toString() == "auto");
        manual->setChecked(!automatic->isChecked());
        protocol->setCurrentText(preferences["protocol"].toString());
        connections->setValue(preferences["connections"].toInt());
        volume->setValue(preferences["volume"].toInt());
        path->setText(preferences["path"].toString());
        invalid->hide();
        record.values["notify"] = preferences["notify"];
        record.values["draftNotify"] = notify->isChecked();
    };
    connect(cancel, &QPushButton::clicked, this, [=] {
        if (classic) settingsDialog->reject();
        else leaveSettings();
    });
    connect(apply, &QPushButton::clicked, this, [=] {
        if (path->text().trimmed().isEmpty()) {
            select(0);
            invalid->show();
            path->setFocus();
            return;
        }
        preferences["notify"] = notify->isChecked();
        preferences["mode"] = automatic->isChecked() ? "auto" : "manual";
        preferences["protocol"] = protocol->currentText();
        preferences["connections"] = connections->value();
        preferences["volume"] = volume->value();
        preferences["path"] = path->text();
        if (classic) settingsDialog->accept();
        else leaveSettings();
    });
    record.observe([=](Frame &frame) {
        if (record.page != "preferences") return;
        nav->inspect(frame, "nav.");
        stacked->inspect(frame, "stacked.");
        if (protocol->view()->isVisible()) frame.add("protocolMenu", protocol->view());
        frame.values["section"] = nav->currentItem()->data(Qt::UserRole).toString();
        frame.values["draftNotify"] = notify->isChecked();
        frame.values["path"] = path->text();
        frame.values["volume"] = volume->value();
        frame.values["connections"] = connections->value();
        frame.values["protocol"] = protocol->currentText();
    });
}
