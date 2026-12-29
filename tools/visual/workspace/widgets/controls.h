// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "workspace.h"

void Workspace::setupControls()
{
    auto dataSet = data["controls"].toObject();
    auto content = new QWidget;
    views["controls"] = scrollable(content);
    auto column = new QVBoxLayout(content);
    auto group = new QGroupBox("按钮和菜单");
    auto actions = new QVBoxLayout(group);
    auto line = new QHBoxLayout;
    auto action = record.watch("action", new QPushButton("执行操作"));
    action->setToolTip(dataSet["tooltip"].toString());
    auto disabled = record.watch("disabled", new QPushButton("不可用"));
    disabled->setEnabled(false);
    auto linked = new QToolBar;
    auto exclusive = new QActionGroup(linked);
    for (auto key : {"linkedLeft", "linkedRight"}) {
        auto choice = linked->addAction(exclusive->actions().isEmpty() ? "左侧" : "右侧");
        choice->setCheckable(true);
        exclusive->addAction(choice);
        auto button = record.watch(key, linked->widgetForAction(choice));
        button->setFocusPolicy(Qt::StrongFocus);
    }
    exclusive->actions().first()->setChecked(true);
    line->addWidget(action);
    line->addWidget(disabled);
    line->addWidget(linked);
    line->addStretch();
    actions->addLayout(line);
    auto notice = record.watch("notification", new QLabel(dataSet["notice"].toString()));
    notice->hide();
    auto dismiss = new QTimer(notice);
    dismiss->setSingleShot(true);
    connect(dismiss, &QTimer::timeout, notice, &QWidget::hide);
    connect(action, &QPushButton::clicked, this, [=] {
        action->setProperty("count", action->property("count").toInt() + 1);
        notice->show();
        dismiss->start(2500);
    });
    auto menuButton = record.watch("menuButton", tool("更多操作"));
    auto popup = record.watch("menuPopup", new QMenu(menuButton));
    popup->setWindowTitle("更多操作");
    auto sub = record.watch("submenu", popup->addMenu("视图"));
    sub->setWindowTitle("视图");
    for (auto choice : exclusive->actions()) sub->addAction(choice);
    auto help = popup->addAction("查看说明");
    menuButton->setMenu(popup);
    menuButton->setPopupMode(QToolButton::InstantPopup);
    auto popover = record.watch("popover", new QFrame(content, Qt::Popup));
    popover->setWindowTitle("操作说明");
    auto helpBox = new QVBoxLayout(popover);
    helpBox->addWidget(new QLabel("使用方向键选择项目，按 Enter 确认。"));
    auto dismissHelp = new QPushButton("知道了");
    helpBox->addWidget(dismissHelp);
    connect(help, &QAction::triggered, this, [=] {
        popover->move(menuButton->mapToGlobal(menuButton->rect().bottomLeft()));
        popover->show();
        dismissHelp->setFocus();
    });
    connect(dismissHelp, &QPushButton::clicked, this, [=] {
        popover->hide();
        menuButton->setFocus();
    });
    auto readonly = record.watch("readonly", new QLineEdit(dataSet["readonly"].toString()));
    readonly->setReadOnly(true);
    auto row = new QHBoxLayout;
    row->addWidget(menuButton);
    row->addWidget(readonly);
    actions->addLayout(row);
    actions->addWidget(notice);
    column->addWidget(group);

    auto choices = new QGroupBox("日期和外观");
    auto form = new QFormLayout(choices);
    form->setRowWrapPolicy(QFormLayout::WrapLongRows);
    auto color = record.watch("colorButton", new QPushButton(dataSet["color"].toString()));
    auto font = record.watch("fontButton", new QPushButton(dataSet["font"].toString()));
    auto calendar = record.watch("calendar", new QCalendarWidget);
    calendar->setSelectedDate(QDate::fromString(dataSet["date"].toString(), Qt::ISODate));
    form->addRow("颜色", color);
    form->addRow("字体", font);
    form->addRow("日历", calendar);
    connect(color, &QPushButton::clicked, this, [=] {
        QColorDialog dialog(QColor(color->text()), content);
        dialog.setOption(QColorDialog::DontUseNativeDialog);
        dialog.setWindowTitle("选择颜色");
        record.watch("colorDialog", &dialog);
        if (dialog.exec() == QDialog::Accepted) color->setText(dialog.selectedColor().name());
        activateWindow();
        color->setFocus();
    });
    font->setProperty("choice", QFont(dataSet["font"].toString().section(' ', 0, -2),
                                     dataSet["font"].toString().section(' ', -1).toInt()));
    connect(font, &QPushButton::clicked, this, [=] {
        QFontDialog dialog(font->property("choice").value<QFont>(), content);
        dialog.setOption(QFontDialog::DontUseNativeDialog);
        dialog.setWindowTitle("选择字体");
        record.watch("fontDialog", &dialog);
        if (dialog.exec() == QDialog::Accepted) {
            font->setProperty("choice", dialog.selectedFont());
            font->setText(dialog.selectedFont().family() + " " + QString::number(dialog.selectedFont().pointSize()));
        }
        activateWindow();
        font->setFocus();
    });
    auto load = record.watch("load", new QPushButton("加载内容"));
    auto empty = record.watch("empty", new QLabel(dataSet["empty"].toString()));
    auto spinner = record.watch("spinner", new QProgressBar);
    spinner->setRange(0, 0);
    spinner->hide();
    auto failure = record.watch("failure", new QLabel(data["errors"].toObject()["failed"].toString()));
    failure->hide();
    connect(load, &QPushButton::clicked, this, [=] {
        load->setEnabled(false);
        empty->hide();
        failure->hide();
        spinner->show();
        QTimer::singleShot(1200, content, [=] {
            spinner->hide();
            failure->show();
            load->setEnabled(true);
        });
    });
    auto status = new QHBoxLayout;
    status->addWidget(load);
    status->addWidget(empty);
    status->addWidget(spinner);
    status->addWidget(failure);
    column->addLayout(status);
    column->addWidget(choices);
    column->addStretch();
    record.observe([=](Frame &frame) {
        if (record.page != "controls") return;
        frame.add("submenuTrigger", popup, popup->actionGeometry(sub->menuAction()));
        frame.add("infoTrigger", popup, popup->actionGeometry(help));
        // 日历由子视图填满，父控件的 visibleRegion 可能为空。命中区来自实际日期网格。
        if (auto table = calendar->findChild<QTableView *>())
            frame.add("calendar", table->viewport());
        frame.values["readonlyText"] = readonly->text();
        frame.values["activations"] = action->property("count").toInt();
        frame.values["loading"] = !load->isEnabled();
        frame.values["error"] = failure->isVisible() ? "failed" : "";
        frame.values["color"] = color->text();
        frame.values["font"] = font->text();
        frame.values["date"] = calendar->selectedDate().toString(Qt::ISODate);
        frame.values["linked"] = exclusive->actions().indexOf(exclusive->checkedAction()) == 0 ? "left" : "right";
        if (QToolTip::isVisible()) {
            for (auto window : QApplication::topLevelWidgets()) {
                if (!window->isVisible() || window->windowType() != Qt::ToolTip) continue;
                auto pos = frame.window->mapFromGlobal(window->mapToGlobal(QPoint()));
                frame.objects["tooltip"] = Object{{"rect", Array{pos.x(), pos.y(), window->width(), window->height()}},
                                                   {"states", Array{"normal"}}};
            }
        }
    });
}
