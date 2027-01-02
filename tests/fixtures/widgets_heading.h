// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QMainWindow>
#include <QStackedWidget>
#include <QToolBar>

// 同一个顶栏在设置与普通页面之间切换。表单有颜色定义时才接管标题。
static bool headingRestored()
{
    QMainWindow window;
    auto bar = window.addToolBar("Top");
    bar->setMovable(false);
    auto heading = new QLabel("Preferences");
    heading->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
    bar->addWidget(heading);
    const auto old = heading->alignment();
    const auto original = heading->font();
    auto stack = new QStackedWidget;
    window.setCentralWidget(stack);
    auto page = new QWidget;
    stack->addWidget(page);
    stack->addWidget(new QWidget);
    auto split = new QHBoxLayout(page);
    auto nav = new QListWidget;
    split->addWidget(nav);
    split->addWidget(new QStackedWidget);
    auto icon = window.style()->standardIcon(QStyle::SP_DirIcon);
    new QListWidgetItem(icon, "General", nav);
    new QListWidgetItem(icon, "Network", nav);
    window.show();
    QTest::qWait(30);
    if (!heading->font().bold() || heading->alignment() != Qt::AlignCenter) return false;
    stack->setCurrentIndex(1);
    if (heading->font() != original || heading->alignment() != old
            || heading->testAttribute(Qt::WA_SetFont)) return false;
    stack->setCurrentIndex(0);
    if (!heading->font().bold()) return false;
    QFont custom = original;
    custom.setItalic(true);
    heading->setFont(custom);
    stack->setCurrentIndex(1);
    return heading->font() == custom;
}
