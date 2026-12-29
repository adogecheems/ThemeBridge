// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "workspace.h"

void Workspace::setupDevices()
{
    auto panels = new QSplitter;
    views["devices"] = panels;
    auto list = new QListWidget;
    panels->addWidget(list);
    auto pane = new QWidget;
    auto column = new QVBoxLayout(pane);
    auto card = record.watch("card", new QGroupBox);
    auto rows = new QVBoxLayout(card);
    auto status = new QLabel;
    auto battery = record.watch("battery", new QProgressBar);
    auto expand = record.watch("expand", tool("共享设置"));
    expand->setCheckable(true);
    expand->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
    auto sharing = new QWidget;
    auto line = new QHBoxLayout(sharing);
    auto share = record.watch("share", new QCheckBox("允许文件共享"));
    auto send = record.watch("send", new QPushButton("发送文件"));
    line->addWidget(share);
    line->addStretch();
    line->addWidget(send);
    auto pair = record.watch("pair", new QPushButton("开始配对"));
    auto timeout = record.watch("timeout", new QLabel(data["errors"].toObject()["timeout"].toString()));
    auto retry = record.watch("retry", new QPushButton("重试配对"));
    auto reconnect = record.watch("reconnect", new QPushButton("重新连接"));
    auto sent = new QLabel;
    rows->addWidget(status);
    rows->addWidget(battery);
    rows->addWidget(expand);
    rows->addWidget(sharing);
    rows->addWidget(sent);
    rows->addWidget(pair);
    rows->addWidget(timeout);
    rows->addWidget(retry);
    rows->addWidget(reconnect);
    column->addWidget(card);
    column->addStretch();
    panels->addWidget(scrollable(pane));
    panels->setStretchFactor(1, 1);
    for (auto value : data["devices"].toArray()) {
        const auto device = value.toObject();
        auto item = new QListWidgetItem(icon("computer-symbolic", QStyle::SP_ComputerIcon),
                                        device["name"].toString(), list);
        item->setData(Qt::UserRole, device.toVariantMap());
    }
    auto render = [=] {
        auto device = list->currentItem()->data(Qt::UserRole).toMap();
        auto state = device["status"].toString();
        const QMap<QString, QString> labels{{"paired", "已连接"}, {"new", "未配对"}, {"pairing", "正在配对"},
                                            {"timeout", "未配对"}, {"offline", "离线"}};
        card->setTitle(device["name"].toString());
        status->setText(labels[state]);
        battery->setValue(device["battery"].toInt());
        battery->setFormat("电量 %p%");
        battery->setVisible(state == "paired");
        expand->setVisible(state == "paired");
        expand->setChecked(device["expanded"].toBool());
        expand->setArrowType(expand->isChecked() ? Qt::DownArrow : Qt::RightArrow);
        sharing->setVisible(state == "paired" && expand->isChecked());
        share->setChecked(device["share"].toBool());
        send->setEnabled(share->isChecked() && state == "paired");
        const int count = device["sent"].toInt();
        sent->setText(QString("已发送 %1 个文件").arg(count));
        sent->setVisible(count > 0);
        pair->setVisible(state == "new");
        timeout->setVisible(state == "timeout");
        retry->setVisible(state == "timeout");
        reconnect->setVisible(state == "offline");
    };
    auto change = [=](QListWidgetItem *item, QString field, QVariant value) {
        auto device = item->data(Qt::UserRole).toMap();
        device[field] = value;
        item->setData(Qt::UserRole, device);
        if (list->currentItem() == item) render();
    };
    connect(expand, &QToolButton::clicked, this, [=](bool checked) {
        change(list->currentItem(), "expanded", checked);
    });
    connect(share, &QCheckBox::clicked, this, [=](bool checked) {
        change(list->currentItem(), "share", checked);
    });
    connect(send, &QPushButton::clicked, this, [=] {
        auto item = list->currentItem();
        change(item, "sent", item->data(Qt::UserRole).toMap()["sent"].toInt() + 1);
    });
    connect(pair, &QPushButton::clicked, this, [=] {
        auto item = list->currentItem();
        change(item, "status", "pairing");
        QTimer::singleShot(data["pairTimeoutMs"].toInt(), list, [=] {
            if (item->data(Qt::UserRole).toMap()["status"] == "pairing")
                change(item, "status", "timeout");
        });
    });
    for (auto button : {retry, reconnect})
        connect(button, &QPushButton::clicked, this, [=] { change(list->currentItem(), "status", "paired"); });
    connect(list, &QListWidget::currentRowChanged, this, render);
    list->setCurrentRow(0);
    record.observe([=](Frame &frame) {
        if (record.page != "devices") return;
        for (int i = 0; i < list->count(); ++i) {
            const auto device = list->item(i)->data(Qt::UserRole).toMap();
            frame.item("device." + device["id"].toString(), list, list->model()->index(i, 0));
            if (list->currentRow() == i) {
                frame.values["device"] = device["id"].toString();
                frame.values["deviceStatus"] = device["status"].toString();
                frame.values["sent"] = device["sent"].toInt();
            }
        }
        frame.values["expanded"] = expand->isChecked();
        frame.values["share"] = share->isChecked();
    });
}
