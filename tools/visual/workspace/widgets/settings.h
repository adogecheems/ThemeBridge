// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "workspace.h"
#include <cmath>

// 查询真实列表项和公开样式的子区域，不重写委托的尺寸、绘制与交互。
class Navigation : public QListWidget {
    struct Options : QStyledItemDelegate {
        using QStyledItemDelegate::initStyleOption;
    };
public:
    QWidget *networkForm = nullptr;
    QSize viewportSizeHint() const override
    {
        auto hint = QListWidget::viewportSizeHint();
        // 单列导航按原生委托的内容宽度申请视口，边框和滚动条由列表自己计算。
        if (viewMode() == QListView::ListMode && count()) hint.setWidth(sizeHintForColumn(0));
        return hint;
    }

    bool focusNextPrevChild(bool next) override
    {
        if (next && networkForm && currentItem() && currentItem()->data(Qt::UserRole).toString() == "network") {
            networkForm->setFocus(Qt::TabFocusReason);
            return true;
        }
        return QListWidget::focusNextPrevChild(next);
    }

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
            // 只向当前视图的适配器询问已绘制的基线。未接管、未绘制或旧插件不提供读数。
            auto adapter = property("_themeBridgeSettingsNavigation").value<QObject *>();
            if (adapter && adapter->parent() == this
                    && adapter->metaObject()->indexOfMethod("paintedBaseline(int)") >= 0) {
                double offset = -1;
                if (QMetaObject::invokeMethod(adapter, "paintedBaseline", Qt::DirectConnection,
                        Q_RETURN_ARG(double, offset), Q_ARG(int, i)) && std::isfinite(offset) && offset >= 0) {
                    entry["baseline"] = viewport()->mapTo(frame.window, QPoint()).y() + offset;
                    entry["baselineSource"] = "paintedBaseline";
                }
            }
            frame.objects[id] = entry;
        }
    }
};

void Workspace::setupSettings()
{
    if (classic) {
        settingsDialog = record.watch("settingsDialog", new QDialog(this));
        settingsDialog->setWindowTitle(links["preferences"]->text(0));
        const auto size = data["window"].toObject()["small"].toArray();
        settingsDialog->resize(size.at(0).toInt(), size.at(1).toInt());
        settingsPage = settingsDialog;
        connect(settingsDialog, &QDialog::finished, this, [this] { leaveSettings(); });
    } else {
        settingsPage = new QWidget;
        pages->addWidget(settingsPage);
    }
    auto layout = new QVBoxLayout(settingsPage);
    auto columns = new QHBoxLayout;
    layout->addLayout(columns, 1);
    auto nav = new Navigation;
    nav->setSizeAdjustPolicy(QAbstractScrollArea::AdjustToContents);
    nav->setSizePolicy(QSizePolicy::Maximum, QSizePolicy::Expanding);
    columns->addWidget(nav);
    auto content = new QWidget;
    auto body = new QVBoxLayout(content);
    columns->addWidget(scrollable(content), 1);
    auto stacked = new Navigation;
    stacked->setViewMode(QListView::IconMode);
    stacked->setMovement(QListView::Static);
    stacked->setResizeMode(QListView::Adjust);
    stacked->setSizeAdjustPolicy(QAbstractScrollArea::AdjustToContents);
    stacked->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Maximum);
    body->addWidget(stacked);
    for (auto value : data["navigation"].toArray()) {
        const auto item = value.toObject();
        const auto image = icon(item["icon"].toString(), QStyle::SP_ComputerIcon);
        for (auto list : {nav, stacked}) {
            auto row = new QListWidgetItem(image, item["name"].toString(), list);
            row->setData(Qt::UserRole, item["id"].toString());
        }
    }
    // 两种排列导航到同一个分组，不拆开表单或重新创建草稿。
    auto group = record.watch("group", new QGroupBox);
    body->addWidget(group);
    body->addStretch();
    auto form = new QVBoxLayout(group);
    auto notify = record.watch("notify", new QCheckBox("传输完成后通知"));
    form->addWidget(notify);
    auto row = [form](const QString &title, QWidget *field, QWidget *tail = nullptr) {
        auto line = new QHBoxLayout;
        auto label = new QLabel(title);
        label->setBuddy(field);
        line->addWidget(label);
        if (!field->sizePolicy().expandingDirections().testFlag(Qt::Horizontal)) line->addStretch();
        line->addWidget(field);
        if (tail) line->addWidget(tail);
        form->addLayout(line);
    };
    auto automatic = record.watch("auto", new QRadioButton("自动"));
    auto manual = record.watch("manual", new QRadioButton("手动"));
    row("传输模式", automatic, manual);
    auto protocol = record.watch("protocol", new QComboBox);
    for (auto value : preferences["protocols"].toArray()) protocol->addItem(value.toString());
    row("传输协议", protocol);
    auto connections = record.watch("connections", new QSpinBox);
    connections->setRange(1, 64);
    row("并发连接", connections);
    auto volume = record.watch("volume", new QSlider(Qt::Horizontal));
    volume->setRange(0, 100);
    auto percent = new QLabel("0%");
    connect(volume, &QSlider::valueChanged, percent, [percent](int value) {
        percent->setText(QString::number(value) + "%");
    });
    row("通知音量", volume, percent);
    auto path = record.watch("path", new QLineEdit);
    auto browse = record.watch("browse", new QPushButton("浏览"));
    row("保存路径", path, browse);
    auto invalid = record.watch("invalid", new QLabel(data["errors"].toObject()["invalid"].toString()));
    form->addWidget(invalid);

    auto footer = record.watch("footer", new QDialogButtonBox);
    auto apply = record.watch("apply", footer->addButton("应用", QDialogButtonBox::AcceptRole));
    cancel = record.watch("cancel", footer->addButton("取消", QDialogButtonBox::RejectRole));
    layout->addWidget(footer);
    cancel->setAutoDefault(false);
    apply->setDefault(true);
    auto select = [=](int index) {
        if (index < 0) return;
        QSignalBlocker a(nav), b(stacked);
        nav->setCurrentRow(index);
        stacked->setCurrentRow(index);
        group->setTitle(nav->item(index)->text() + "设置");
    };
    connect(nav, &QListWidget::currentRowChanged, this, select);
    connect(stacked, &QListWidget::currentRowChanged, this, select);
    nav->networkForm = notify;
    QWidget::setTabOrder(cancel, apply);
    QWidget::setTabOrder(apply, nav);
    QWidget::setTabOrder(nav, stacked);
    QWidget::setTabOrder(stacked, notify);
    QWidget::setTabOrder(notify, automatic);
    QWidget::setTabOrder(automatic, manual);
    QWidget::setTabOrder(manual, protocol);
    QWidget::setTabOrder(protocol, connections);
    QWidget::setTabOrder(connections, volume);
    QWidget::setTabOrder(volume, path);
    QWidget::setTabOrder(path, browse);
    connect(path, &QLineEdit::textChanged, this, [=] { invalid->hide(); });
    connect(browse, &QPushButton::clicked, this, [=] {
        if (!sandbox.isValid()) return;
        // 首次从设置打开也应有相同的可选样本目录，不能依赖先打开文件页。
        for (auto value : data["files"].toArray()) {
            const auto entry = value.toObject();
            const auto kind = entry["kind"].toString();
            if (kind != "folder" && kind != "locked") continue;
            const auto name = QFileInfo(entry["name"].toString()).fileName();
            if (!name.isEmpty() && name != "." && name != "..") QDir(sandbox.path()).mkdir(name);
        }
        QFileDialog dialog(settingsPage, "选择保存路径", sandbox.path());
        dialog.setOption(QFileDialog::DontUseNativeDialog);
        dialog.setFileMode(QFileDialog::Directory);
        dialog.setOption(QFileDialog::ReadOnly);
        record.watch("pathDialog", &dialog);
        if (dialog.exec() == QDialog::Accepted) {
            const QFileInfo selected(dialog.selectedFiles().first());
            if (selected.canonicalFilePath() == sandbox.path()
                    || selected.canonicalFilePath().startsWith(sandbox.path() + '/'))
                path->setText(selected.fileName());
        }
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
            invalid->show();
            path->setFocus();
            return;
        }
        preferences["notify"] = notify->isChecked();
        preferences["mode"] = automatic->isChecked() ? "auto" : "manual";
        preferences["protocol"] = protocol->currentText();
        preferences["connections"] = connections->value();
        preferences["volume"] = volume->value();
        preferences["path"] = path->text().trimmed();
        if (classic) settingsDialog->accept();
        else leaveSettings();
    });
    record.observe([=](Frame &frame) {
        if (record.page != "preferences") return;
        nav->inspect(frame, "nav.");
        stacked->inspect(frame, "stacked.");
        if (protocol->view()->isVisible()) frame.add("protocolMenu", protocol->view()->viewport());
        frame.values["section"] = nav->currentItem()->data(Qt::UserRole).toString();
        frame.values["draftNotify"] = notify->isChecked();
        frame.values["draftMode"] = automatic->isChecked() ? "auto" : "manual";
        frame.values["draftPath"] = path->text();
        frame.values["draftVolume"] = volume->value();
        frame.values["draftConnections"] = connections->value();
        frame.values["draftProtocol"] = protocol->currentText();
        frame.values["path"] = path->text();
        frame.values["volume"] = volume->value();
        frame.values["connections"] = connections->value();
        frame.values["protocol"] = protocol->currentText();
    });
}
