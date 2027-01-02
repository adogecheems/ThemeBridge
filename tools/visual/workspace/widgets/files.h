// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "workspace.h"

// 仅允许在本次模拟文件列表内拖动。不把真实路径交给外部程序。
class FileList : public QListWidget {
public:
    std::function<void(QString, QString)> moveFile;
    FileList()
    {
        setDragDropMode(DragDrop);
        setEditTriggers(EditKeyPressed);
        setResizeMode(Adjust);
    }
    void startDrag(Qt::DropActions) override
    {
        if (!currentItem()) return;
        auto mime = new QMimeData;
        mime->setData("application/x-themebridge-file", currentItem()->data(Qt::UserRole).toString().toUtf8());
        QDrag drag(this);
        drag.setMimeData(mime);
        drag.exec(Qt::MoveAction);
    }
    void dragEnterEvent(QDragEnterEvent *event) override
    {
        if (event->source() == this) event->acceptProposedAction();
    }
    void dragMoveEvent(QDragMoveEvent *event) override
    {
        if (event->source() == this) event->acceptProposedAction();
    }
    void dropEvent(QDropEvent *event) override
    {
        if (event->source() != this) return;
#if QT_VERSION_MAJOR >= 6
        const auto target = itemAt(event->position().toPoint());
#else
        const auto target = itemAt(event->pos());
#endif
        if (!target || target->data(Qt::UserRole + 1) != "folder") return;
        const QString source = QString::fromUtf8(event->mimeData()->data("application/x-themebridge-file"));
        const QString dest = target->data(Qt::UserRole).toString();
        if (source == dest) return;
        moveFile(source, dest);
        event->acceptProposedAction();
    }
};

// QFileDialog 的目录视图与按钮盒属于对话框。只读取已映射的真实控件。
static Object chooserParts(QFileDialog *dialog)
{
    Object parts;
    auto bounds = [dialog](QWidget *widget, QRect region) {
        const auto p = widget->mapTo(dialog, region.topLeft());
        return Array{p.x(), p.y(), region.width(), region.height()};
    };
    auto observe = [&](QWidget *widget) {
        return Object{{"rect", bounds(widget, widget->rect())}, {"type", widget->metaObject()->className()}};
    };
    auto buttons = dialog->findChild<QDialogButtonBox *>();
    if (buttons && buttons->isVisible() && !buttons->rect().isEmpty()) {
        auto box = observe(buttons);
        Array actions;
        for (auto button : buttons->buttons())
            if (button->isVisible() && !button->rect().isEmpty())
                actions.append(bounds(button, button->rect()));
        box["actions"] = actions;
        parts["buttons"] = box;
    }
    auto view = dialog->findChild<QListView *>("sidebar");
    if (!view || !view->isVisible() || view->rect().isEmpty()) return parts;
    parts["sidebar"] = observe(view);
    if (!view->model()) return parts;
    const auto index = view->model()->index(0, 0, view->rootIndex());
    if (!index.isValid()) return parts;
    const auto row = view->visualRect(index);
    auto viewport = view->viewport();
    const auto visible = row.intersected(viewport->rect());
    if (visible.isEmpty()) return parts;
    Object entry{{"rect", bounds(viewport, row)}, {"clip", bounds(viewport, visible)},
                 {"type", view->metaObject()->className()}};
    // 通过继承访问受保护的查询接口，成员函数仍在实际视图和实际委托上调用。
    struct ViewQuery : QListView {
        static QAbstractItemDelegate *read(QListView *view, QStyleOptionViewItem &option,
                                           const QModelIndex &index)
        {
#if QT_VERSION_MAJOR >= 6
            (view->*&ViewQuery::initViewItemOption)(&option);
            return view->itemDelegateForIndex(index);
#else
            option = (view->*&ViewQuery::viewOptions)();
            return view->itemDelegate(index);
#endif
        }
    };
    struct DelegateQuery : QStyledItemDelegate {
        static void read(QStyledItemDelegate *delegate, QStyleOptionViewItem &option, const QModelIndex &index)
        {
            (delegate->*&DelegateQuery::initStyleOption)(&option, index);
        }
    };
    QStyleOptionViewItem option;
    auto delegate = ViewQuery::read(view, option, index);
    if (delegate) entry["delegate"] = delegate->metaObject()->className();
    const auto styled = qobject_cast<QStyledItemDelegate *>(delegate);
    if (!styled) {
        parts["firstRow"] = entry;
        return parts;
    }
    DelegateQuery::read(styled, option, index);
    option.rect = row;
    if (view->selectionModel()->isSelected(index)) option.state |= QStyle::State_Selected;
    if (view->hasFocus() && view->currentIndex() == index) option.state |= QStyle::State_HasFocus;
    const auto style = view->style();
    const auto icon = style->subElementRect(QStyle::SE_ItemViewItemDecoration, &option, view);
    const auto text = style->subElementRect(QStyle::SE_ItemViewItemText, &option, view);
    if (!icon.isEmpty() && !option.icon.isNull()) entry["icon"] = bounds(viewport, icon);
    if (!text.isEmpty() && !option.text.isEmpty()) entry["text"] = bounds(viewport, text);
    entry["geometrySource"] = "QStyle::subElementRect";
    parts["firstRow"] = entry;
    return parts;
}

void Workspace::setupFiles()
{
    auto page = views["files"] = new QWidget;
    auto column = new QVBoxLayout(page);
    auto tools = new QHBoxLayout;
    auto home = record.watch("breadcrumb", tool("主目录", style()->standardIcon(QStyle::SP_DirHomeIcon)));
    auto crumb = new QLabel;
    crumb->setTextFormat(Qt::PlainText);
    auto listButton = record.watch("fileList", tool("列表"));
    auto grid = record.watch("grid", tool("网格"));
    auto choose = record.watch("choose", new QPushButton("选择文件"));
    auto modes = new QButtonGroup(page);
    for (auto button : {listButton, grid}) {
        button->setCheckable(true);
        modes->addButton(button);
    }
    listButton->setChecked(true);
    tools->addWidget(home);
    tools->addWidget(crumb, 1);
    tools->addWidget(listButton);
    tools->addWidget(grid);
    tools->addWidget(choose);
    column->addLayout(tools);
    auto split = new QSplitter;
    auto tree = new QTreeWidget;
    tree->setHeaderHidden(true);
    auto files = new FileList;
    split->addWidget(tree);
    split->addWidget(files);
    split->setStretchFactor(1, 1);
    column->addWidget(split);
    auto message = record.watch("denied", new QLabel(data["errors"].toObject()["denied"].toString()));
    message->hide();
    column->addWidget(message);
    auto footer = new QHBoxLayout;
    auto rename = new QPushButton("重命名");
    auto selected = new QLabel;
    selected->setTextFormat(Qt::PlainText);
    footer->addWidget(selected, 1);
    footer->addWidget(rename);
    column->addLayout(footer);

    // 树为权威数据，图标和列表显示同一批条目。初始的混合勾选产生根节点半选。
    auto root = new QTreeWidgetItem(tree, QStringList{"主目录"});
    root->setData(0, Qt::UserRole, "home");
    root->setFlags(root->flags() | Qt::ItemIsAutoTristate | Qt::ItemIsUserCheckable);
    QMap<QString, QTreeWidgetItem *> nodes{{"home", root}};
    for (auto value : data["files"].toArray()) {
        auto row = value.toObject();
        QString id = row["id"].toString(), kind = row["kind"].toString();
        auto item = new QTreeWidgetItem(QStringList{row["name"].toString()});
        nodes[id] = item;
        item->setData(0, Qt::UserRole, id);
        item->setData(0, Qt::UserRole + 1, kind);
        item->setIcon(0, style()->standardIcon(kind == "folder" || kind == "locked"
                                               ? QStyle::SP_DirIcon : QStyle::SP_FileIcon));
        if (kind == "folder") item->setFlags(item->flags() | Qt::ItemIsAutoTristate);
        item->setCheckState(0, row["checked"].toBool() ? Qt::Checked : Qt::Unchecked);
    }
    for (auto value : data["files"].toArray()) {
        auto item = value.toObject();
        auto parent = nodes.value(item["parent"].toString());
        if (parent) parent->addChild(nodes[item["id"].toString()]);
    }
    tree->expandAll();
    auto open = [=](QString id) {
        auto dir = nodes.value(id);
        if (!dir) return;
        auto kind = dir->data(0, Qt::UserRole + 1);
        message->setVisible(kind == "locked");
        if (kind == "locked") return;
        if (dir != root && kind != "folder") {
            selected->setText(dir->text(0));
            return;
        }
        files->setProperty("folder", id);
        files->clear();
        crumb->setText(dir == root ? "" : " / " + dir->text(0));
        QSignalBlocker block(files);
        for (int i = 0; i < dir->childCount(); ++i) {
            auto node = dir->child(i);
            auto item = new QListWidgetItem(node->icon(0), node->text(0), files);
            item->setData(Qt::UserRole, node->data(0, Qt::UserRole));
            item->setData(Qt::UserRole + 1, node->data(0, Qt::UserRole + 1));
            item->setFlags(item->flags() | Qt::ItemIsEditable);
        }
    };
    files->moveFile = [=](QString id, QString destination) {
        auto item = nodes[id];
        item->parent()->removeChild(item);
        nodes[destination]->addChild(item);
        nodes[destination]->setExpanded(true);
        open(files->property("folder").toString());
    };
    connect(home, &QToolButton::clicked, this, [=] { open("home"); });
    connect(tree, &QTreeWidget::itemActivated, this, [=](QTreeWidgetItem *item) {
        open(item->data(0, Qt::UserRole).toString());
    });
    connect(files, &QListWidget::itemActivated, this, [=](QListWidgetItem *item) {
        open(item->data(Qt::UserRole).toString());
    });
    connect(files, &QListWidget::itemSelectionChanged, this, [=] {
        const auto items = files->selectedItems();
        selected->setText(items.isEmpty() ? QString() : items.first()->text());
    });
    connect(files, &QListWidget::itemChanged, this, [=](QListWidgetItem *item) {
        auto node = nodes[item->data(Qt::UserRole).toString()];
        if (item->text().trimmed().isEmpty()) item->setText(node->text(0));
        else {
            node->setText(0, item->text());
            fileNames[node->data(0, Qt::UserRole).toString()] = item->text();
        }
        if (item->isSelected()) selected->setText(item->text());
    });
    connect(rename, &QPushButton::clicked, this, [=] {
        if (files->currentItem()) files->editItem(files->currentItem());
    });
    for (auto button : {listButton, grid}) {
        connect(button, &QToolButton::clicked, this, [=] {
            files->setViewMode(button == grid ? QListView::IconMode : QListView::ListMode);
            files->setMovement(QListView::Static);
            files->setDragDropMode(QAbstractItemView::DragDrop);
        });
    }
    connect(choose, &QPushButton::clicked, this, [=] {
        if (!sandbox.isValid()) return;
        const QString directory = sandbox.path();
        for (auto node : nodes) {
            if (node == root) continue;
            // 文件名来自可编辑模型，仅在沙箱内创建演示文件。
            QString name = QFileInfo(node->text(0)).fileName();
            if (name.isEmpty() || name == "." || name == "..") continue;
            if (node->childCount()) QDir(directory).mkdir(name);
            else {
                QFile sample(directory + "/" + name);
                if (!sample.exists() && !sample.open(QIODevice::NewOnly | QIODevice::WriteOnly))
                    qWarning() << "无法创建临时样本" << name;
            }
        }
        QFileDialog dialog(page, "选择文件", directory);
        dialog.setOption(QFileDialog::DontUseNativeDialog);
        dialog.setOption(QFileDialog::ReadOnly);
        dialog.setFileMode(QFileDialog::ExistingFile);
        record.watch("chooser", &dialog);
        if (auto box = dialog.findChild<QDialogButtonBox *>())
            record.watch("chooserCancel", box->button(QDialogButtonBox::Cancel));
        if (dialog.exec() == QDialog::Accepted)
            selected->setText(QFileInfo(dialog.selectedFiles().first()).fileName());
        activateWindow();
        choose->setFocus();
    });
    open("home");
    record.observe([=](Frame &frame) {
        if (record.page != "files") return;
        frame.values["view"] = grid->isChecked() ? "grid" : "list";
        auto dialog = qobject_cast<QFileDialog *>(frame.window);
        frame.values["choosing"] = bool(dialog);
        if (dialog && dialog->isVisible()) frame.values["chooserParts"] = chooserParts(dialog);
        frame.values["error"] = message->isVisible() ? "denied" : "";
        frame.values["folder"] = files->property("folder").toString();
        frame.values["partial"] = root->checkState(0) == Qt::PartiallyChecked;
        frame.values["selectedFile"] = selected->text();
        const auto selection = files->selectedItems();
        frame.values["fileSelection"] = selection.isEmpty() ? QString() : selection.first()->data(Qt::UserRole).toString();
        Object names, parents, checks;
        for (auto node : nodes) {
            const auto id = node->data(0, Qt::UserRole).toString();
            const auto checked = node->checkState(0);
            checks[id] = int(checked);
            if (node != root) {
                names[id] = node->text(0);
                parents[id] = node->parent()->data(0, Qt::UserRole).toString();
            }
            const auto rect = tree->visualItemRect(node);
            if (rect.isEmpty()) continue;
            QStyleOptionViewItem option;
            option.initFrom(tree);
            option.rect = rect;
            option.features = QStyleOptionViewItem::HasCheckIndicator;
            const auto indicator = tree->style()->subElementRect(QStyle::SE_ItemViewItemCheckIndicator, &option, tree);
            if (indicator.isEmpty()) continue;
            QStringList states;
            if (checked == Qt::PartiallyChecked) states << "partial";
            frame.add(node == root ? "tree" : "fileCheck." + id, tree->viewport(), indicator,
                      checked == Qt::Checked, tree->hasFocus() && tree->currentItem() == node, states);
        }
        frame.values["fileChecks"] = checks;
        frame.values["fileNames"] = names;
        frame.values["fileParents"] = parents;
        frame.values["names"] = names;
        frame.values["parents"] = parents;
        for (int i = 0; i < files->count(); ++i)
            frame.item("file." + files->item(i)->data(Qt::UserRole).toString(), files, files->model()->index(i, 0));
        frame.add("rename", files->findChild<QLineEdit *>());
        // 文件列表和目录树各有滚动条。只记录列表本身的纵向轨道与原生滑块。
        auto bar = files->verticalScrollBar();
        const int span = bar->maximum() - bar->minimum();
        frame.values["fileScroll"] = span ? double(bar->value() - bar->minimum()) / span : 0;
        if (bar->isVisible() && span > 0) {
            QStyleOptionSlider option;
            option.initFrom(bar);
            option.rect = bar->rect();
            option.orientation = bar->orientation();
            option.minimum = bar->minimum();
            option.maximum = bar->maximum();
            option.pageStep = bar->pageStep();
            option.sliderPosition = option.sliderValue = bar->value();
            const auto thumb = bar->style()->subControlRect(QStyle::CC_ScrollBar, &option, QStyle::SC_ScrollBarSlider, bar);
            if (!thumb.isEmpty()) {
                frame.add("scrollbar", bar);
                frame.values["fileThumb"] = double(thumb.center().y()) / bar->height();
            }
        }
    });
}
