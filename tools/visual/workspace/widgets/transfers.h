// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "workspace.h"

void Workspace::setupTransfers()
{
    auto page = views["transfers"] = new QWidget;
    auto layout = new QVBoxLayout(page);
    auto search = record.watch("search", new QLineEdit);
    search->setPlaceholderText("搜索传输");
    search->setClearButtonEnabled(true);
    layout->addWidget(search);
    auto split = new QSplitter(classic ? Qt::Vertical : Qt::Horizontal);
    layout->addWidget(split);
    auto list = record.watch("list", new QTableWidget);
    list->setSelectionBehavior(QAbstractItemView::SelectRows);
    list->setSelectionMode(QAbstractItemView::ExtendedSelection);
    list->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    list->setEditTriggers(QAbstractItemView::NoEditTriggers);
    list->setColumnCount(4);
    list->setHorizontalHeaderLabels({"名称", "大小", "进度", "状态"});
    list->setColumnHidden(1, !classic);
    // 单位只属于显示文本，排序仍按 MiB 数值。
    struct TransferSize : QStyledItemDelegate {
        using QStyledItemDelegate::QStyledItemDelegate;
        QString displayText(const QVariant &value, const QLocale &) const override
        {
            return value.toString() + " MiB";
        }
    };
    list->setItemDelegateForColumn(1, new TransferSize(list));
    list->verticalHeader()->hide();
    list->setShowGrid(classic);
    auto header = list->horizontalHeader();
    header->setSectionsMovable(true);
    split->addWidget(list);
    auto empty = record.watch("emptyResult", new QLabel(data["controls"].toObject()["empty"].toString()));
    layout->addWidget(empty);
    auto details = record.watch("details", new QTabWidget);
    auto summary = new QWidget;
    auto body = new QVBoxLayout(summary);
    auto title = new QLabel("选择传输记录");
    title->setWordWrap(true);
    title->setTextFormat(Qt::PlainText);
    body->addWidget(title);
    auto buttons = new QHBoxLayout;
    auto pause = record.watch("pause", new QPushButton("暂停"));
    auto resume = record.watch("resume", new QPushButton("继续"));
    buttons->addWidget(pause);
    buttons->addWidget(resume);
    buttons->addStretch();
    body->addLayout(buttons);
    body->addStretch();
    auto log = new QListWidget;
    details->addTab(summary, "概览");
    details->addTab(log, "历史");
    split->addWidget(details);
    split->setChildrenCollapsible(false);
    split->setStretchFactor(0, 3);
    split->setStretchFactor(1, 1);
    if (classic) record.watch("splitter", split->handle(1));

    // 记录保留在首列的模型数据中。排序和过滤后仍通过条目本身查找其他列。
    QList<QTableWidgetItem *> records;
    auto updateStatus = [list](QTableWidgetItem *item, QString status) {
        const QMap<QString, QString> names{{"running", "传输中"}, {"paused", "已暂停"}, {"done", "已完成"}};
        auto cell = list->item(item->row(), 3);
        cell->setData(Qt::UserRole, status);
        cell->setText(names.value(status));
    };
    for (auto value : data["transfers"].toArray()) {
        auto row = value.toObject();
        int i = list->rowCount();
        list->insertRow(i);
        auto first = new QTableWidgetItem(row["name"].toString());
        first->setData(Qt::UserRole, row["id"].toString());
        first->setData(Qt::UserRole + 1, row["category"].toString());
        records << first;
        list->setItem(i, 0, first);
        for (int col : {1, 2, 3}) list->setItem(i, col, new QTableWidgetItem);
        list->item(i, 1)->setData(Qt::DisplayRole, row["sizeMiB"].toInt());
        list->item(i, 2)->setData(Qt::DisplayRole, row["progress"].toInt());
        auto bar = record.watch("progress." + row["id"].toString(), new QProgressBar);
        bar->setFormat("%v%");
        bar->setValue(row["progress"].toInt());
        bar->setAttribute(Qt::WA_TransparentForMouseEvents);
        list->setCellWidget(i, 2, bar);
        updateStatus(first, row["status"].toString());
    }
    header->setSortIndicator(-1, Qt::AscendingOrder);
    list->setSortingEnabled(true);
    list->resizeColumnsToContents();
    auto refresh = [=] {
        auto current = list->item(list->currentRow(), 0);
        bool selected = current && current->isSelected();
        auto status = selected ? list->item(current->row(), 3)->data(Qt::UserRole).toString() : QString();
        pause->setEnabled(status == "running");
        resume->setEnabled(status == "paused");
        title->setText(selected ? current->text() : "选择传输记录");
        if (classic)
            statusBar()->showMessage(QString("已选择 %1 项").arg(list->selectionModel()->selectedRows().size()));
    };
    connect(list, &QTableWidget::itemSelectionChanged, this, refresh);
    connect(list, &QTableWidget::currentCellChanged, this, refresh);
    updateFilter = [=] {
        int count = 0;
        for (auto item : records) {
            bool show = item->text().contains(search->text(), Qt::CaseInsensitive)
                && (category == "all" || category == item->data(Qt::UserRole + 1).toString());
            list->setRowHidden(item->row(), !show);
            if (show) ++count;
        }
        empty->setVisible(!count);
        refresh();
    };
    connect(search, &QLineEdit::textChanged, this, updateFilter);
    updateFilter();

    auto setStatus = [=](QString status) {
        for (auto item : records) {
            if (!item->isSelected() || list->isRowHidden(item->row())) continue;
            auto old = list->item(item->row(), 3)->data(Qt::UserRole).toString();
            if (old == "done" || old == status) continue;
            updateStatus(item, status);
            log->addItem(item->text() + " " + list->item(item->row(), 3)->text());
        }
        refresh();
    };
    connect(pause, &QPushButton::clicked, this, [=] { setStatus("paused"); });
    connect(resume, &QPushButton::clicked, this, [=] { setStatus("running"); });
    auto menu = record.watch("context", new QMenu(list));
    menu->setWindowTitle("传输操作");
    auto move = menu->addAction("移到工作");
    auto undo = record.watch("undo", new QPushButton("撤销移动"));
    undo->hide();
    layout->addWidget(undo);
    list->setContextMenuPolicy(Qt::CustomContextMenu);
    connect(list, &QTableWidget::customContextMenuRequested, this, [=](QPoint point) {
        if (list->itemAt(point)) menu->popup(list->viewport()->mapToGlobal(point));
    });
    connect(move, &QAction::triggered, this, [=] {
        for (auto item : records) {
            item->setData(Qt::UserRole + 2, QVariant());
            if (!item->isSelected() || list->isRowHidden(item->row())) continue;
            item->setData(Qt::UserRole + 2, item->data(Qt::UserRole + 1));
            item->setData(Qt::UserRole + 1, "work");
            log->addItem(item->text() + " 移到工作");
        }
        undo->show();
        updateFilter();
    });
    connect(undo, &QPushButton::clicked, this, [=] {
        for (auto item : records) {
            const auto old = item->data(Qt::UserRole + 2);
            if (old.isValid()) item->setData(Qt::UserRole + 1, old);
        }
        undo->hide();
        updateFilter();
    });

    updateTransferLayout = [=, position = QPoint()]() mutable {
        if (classic) return;
        const bool showDetailsOnly = narrow && detailOpen;
        const bool returning = !showDetailsOnly && list->isHidden();
        // 分隔器在切换时可能临时压窄表格，导致 Qt 把名称列滚出视口。
        if (showDetailsOnly && !list->isHidden())
            position = {list->horizontalScrollBar()->value(), list->verticalScrollBar()->value()};
        details->setVisible(!narrow || detailOpen);
        list->setVisible(!showDetailsOnly);
        search->setVisible(!showDetailsOnly);
        if (returning) {
            list->horizontalScrollBar()->setValue(position.x());
            list->verticalScrollBar()->setValue(position.y());
        }
    };
    connect(list, &QTableWidget::itemActivated, this, [=] {
        if (narrow && !classic) { detailOpen = true; syncLayout(); }
        details->setCurrentIndex(0);
    });
    record.observe([=](Frame &frame) {
        if (record.page != "transfers") return;
        Array selected;
        for (auto item : records) {
            auto id = item->data(Qt::UserRole).toString();
            if (item->isSelected()) selected.append(id);
            if (list->isVisible() && !list->isRowHidden(item->row()))
                frame.item("row." + id, list, list->model()->index(item->row(), 0));
        }
        if (auto current = list->item(list->currentRow(), 0)) {
            frame.values["category"] = current->data(Qt::UserRole + 1).toString();
            frame.values["transferStatus"] = list->item(current->row(), 3)->data(Qt::UserRole).toString();
        }
        frame.values["filter"] = search->text();
        frame.values["selected"] = selected;
        frame.values["scroll"] = list->verticalScrollBar()->value();
        frame.values["detail"] = details->currentIndex() ? "history" : "summary";
        Array columns;
        for (int i = 0; i < header->count(); ++i) {
            int col = header->logicalIndex(i);
            if (!header->isSectionHidden(col)) columns.append(list->horizontalHeaderItem(col)->text());
        }
        frame.values["transferColumns"] = columns;
        frame.values["nameWidth"] = header->sectionSize(0);
        frame.values["sortColumn"] = header->sortIndicatorSection();
        const int x = header->sectionViewportPosition(0), width = header->sectionSize(0);
        frame.add("sortName", header->viewport(), QRect(x, 0, width, header->height()));
        const auto edge = header->layoutDirection() == Qt::RightToLeft ? x : x + width - 1;
        frame.add("columnGrip", header->viewport(), QRect(edge, 0, 1, header->height()));
        auto tabs = details->tabBar();
        for (int i : {0, 1})
            frame.add(i ? "history" : "summary", tabs, tabs->tabRect(i), tabs->currentIndex() == i,
                      tabs->hasFocus() && tabs->currentIndex() == i);
        frame.add("moveWork", menu, menu->actionGeometry(move));
    });
}
