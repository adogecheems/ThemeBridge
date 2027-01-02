// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "snapshot.h"

static QIcon icon(const QString &name, QStyle::StandardPixmap alternative)
{
    return QIcon::fromTheme(name, qApp->style()->standardIcon(alternative));
}

static QToolButton *tool(const QString &label, const QIcon &image = {})
{
    auto button = new QToolButton;
    button->setText(label);
    button->setIcon(image);
    button->setToolButtonStyle(Qt::ToolButtonTextBesideIcon);
    button->setFocusPolicy(Qt::StrongFocus);
    return button;
}

static QScrollArea *scrollable(QWidget *content)
{
    auto scroll = new QScrollArea;
    scroll->setWidgetResizable(true);
    scroll->setWidget(content);
    return scroll;
}

class Workspace : public QMainWindow {
    Object data, preferences;
    QMap<QString, QString> fileNames;
    Recorder record;
    bool classic, narrow = false, detailOpen = false;
    QTreeWidget *sidebar = new QTreeWidget;
    QSplitter *panes = new QSplitter;
    QStackedWidget *pages = new QStackedWidget;
    QMap<QString, QTreeWidgetItem *> links;
    QMap<QString, QWidget *> views;
    QMap<QString, QAction *> actions;
    QDialog *drawer = nullptr;
    QLabel *heading = new QLabel;
    QToolButton *settingsButton = nullptr, *back = nullptr, *toggle = nullptr;
    QAction *toggleAction = nullptr, *backAction = nullptr, *settingsAction = nullptr;
    QDialog *settingsDialog = nullptr;
    QWidget *settingsPage = nullptr;
    QPushButton *cancel = nullptr;
    std::function<void()> resetSettings, updateFilter, updateTransferLayout;
    std::function<bool()> confirmDiscard;
    QString category = "all";
    QTemporaryDir sandbox;

    void setupTransfers();
    void setupSettings();
    void setupFiles();
    void setupDevices();
    void setupEditor();
    void setupControls();

    void syncLayout()
    {
        narrow = width() < data["window"].toObject()["breakpoint"].toInt();
        record.values["narrow"] = narrow;
        if (classic) {
            sidebar->setVisible(!toggle->isChecked());
        } else {
            if (!narrow && drawer->isVisible()) drawer->reject();
            toggleAction->setVisible(narrow && record.page != "preferences");
            if (!drawer->isVisible())
                sidebar->setVisible(!narrow && record.page != "preferences");
            if (!narrow) detailOpen = false;
            backAction->setVisible(narrow && detailOpen && record.page == "transfers");
        }
        if (updateTransferLayout) updateTransferLayout();
    }

    void keyPressEvent(QKeyEvent *event) override
    {
        // 让弹窗和输入控件先处理 Escape。Qt 5 的子控件快捷键会抢在菜单之前触发。
        if (!classic && settingsPage && pages->currentWidget() == settingsPage
                && event->key() == Qt::Key_Escape && event->modifiers() == Qt::NoModifier) {
            event->accept();
            if (!event->isAutoRepeat()) leaveSettings();
            return;
        }
        QMainWindow::keyPressEvent(event);
    }

    void closeEvent(QCloseEvent *event) override
    {
        if (confirmDiscard && !confirmDiscard()) {
            event->ignore();
            return;
        }
        QMainWindow::closeEvent(event);
    }

    void resizeEvent(QResizeEvent *event) override
    {
        QMainWindow::resizeEvent(event);
        const bool small = event->size().width() < data["window"].toObject()["breakpoint"].toInt();
        if (classic && narrow != small) toggle->setChecked(small);
        syncLayout();
    }

    void navigate(const QString &id)
    {
        if (drawer && drawer->isVisible()) drawer->accept();
        if (id == "preferences") {
            if (record.page == id) return;
            if (!settingsPage) setupSettings();
            resetSettings();
            record.page = id;
            if (classic) {
                settingsDialog->open();
                settingsDialog->activateWindow();
            } else {
                pages->setCurrentWidget(settingsPage);
                heading->setText(links[id]->text(0));
                settingsAction->setVisible(false);
            }
            cancel->setFocus(Qt::OtherFocusReason);
        } else {
            if (!views.contains(id)) {
                if (id == "transfers") setupTransfers();
                if (id == "files") setupFiles();
                if (id == "devices") setupDevices();
                if (id == "editor") setupEditor();
                if (id == "controls") setupControls();
                pages->addWidget(views[id]);
            }
            record.page = id;
            pages->setCurrentWidget(views[id]);
            heading->setText(links[id]->text(0));
            settingsAction->setVisible(true);
            QSignalBlocker blocked(sidebar);
            sidebar->setCurrentItem(id == "transfers" ? links["category." + category] : links[id]);
        }
        syncLayout();
    }

    void leaveSettings()
    {
        resetSettings();
        navigate("transfers");
        activateWindow();
        settingsButton->setFocus(Qt::OtherFocusReason);
    }

    void setupSidebar()
    {
        record.watch("sidebar", sidebar);
        sidebar->setHeaderHidden(true);
        sidebar->setRootIsDecorated(classic);
        sidebar->setSizePolicy(QSizePolicy::Preferred, QSizePolicy::Expanding);
        for (auto value : data["pages"].toArray()) {
            Object item = value.toObject();
            const QString id = item["id"].toString();
            auto link = new QTreeWidgetItem(sidebar, QStringList{item["name"].toString()});
            link->setIcon(0, icon(item["icon"].toString(), QStyle::SP_DirIcon));
            link->setData(0, Qt::UserRole, id);
            links[id] = link;
            auto action = new QAction(link->icon(0), link->text(0), this);
            actions[id] = action;
            connect(action, &QAction::triggered, this, [this, id] { navigate(id); });
            if (id != "transfers") continue;
            for (auto value : data["categories"].toArray()) {
                Object entry = value.toObject();
                auto child = new QTreeWidgetItem(link, QStringList{entry["name"].toString()});
                QString key = "category." + entry["id"].toString();
                child->setData(0, Qt::UserRole, key);
                links[key] = child;
            }
            link->setExpanded(true);
        }
        auto open = [this](QTreeWidgetItem *item) {
            if (!item) return;
            QString id = item->data(0, Qt::UserRole).toString();
            if (id.startsWith("category.")) {
                category = id.mid(9);
                navigate("transfers");
                updateFilter();
            } else {
                navigate(id);
            }
        };
        connect(sidebar, &QTreeWidget::itemClicked, this, open);
        connect(sidebar, &QTreeWidget::itemActivated, this, open);
        record.observe([this](Frame &frame) {
            if (record.page != "transfers" || !sidebar->isVisible()) return;
            for (auto it = links.cbegin(); it != links.cend(); ++it) {
                if (!it.key().startsWith("category.")) continue;
                auto item = it.value();
                auto box = sidebar->visualItemRect(item);
                if (!box.isEmpty())
                    frame.add(it.key(), sidebar->viewport(), box, item->isSelected(),
                              sidebar->hasFocus() && sidebar->currentItem() == item);
            }
        });
    }

    void setupBars()
    {
        auto bar = record.watch(classic ? "toolbar" : "header", addToolBar("工作区"));
        bar->setMovable(false);
        toggle = record.watch(classic ? "collapse" : "drawerButton", tool("导航"));
        toggleAction = bar->addWidget(toggle);
        if (classic) {
            toggle->setCheckable(true);
            connect(toggle, &QToolButton::toggled, this, [this] { syncLayout(); });
            auto menu = record.watch("menubar", menuBar())->addMenu("工作区(&W)");
            menu->setWindowTitle("工作区");
            record.watch("menu", menu);
            auto overflow = record.watch("overflow", tool("更多"));
            overflow->setPopupMode(QToolButton::InstantPopup);
            overflow->setMenu(menu);
            bar->addWidget(overflow);
            for (auto value : data["pages"].toArray())
                menu->addAction(actions[value.toObject()["id"].toString()]);
            menu->addSeparator();
            menu->addAction("关闭", this, &QWidget::close)->setShortcut(QKeySequence::Quit);
            record.watch("statusbar", statusBar())->addPermanentWidget(new QLabel(data["clock"].toString()));
        } else {
            back = record.watch("back", tool("返回", style()->standardIcon(QStyle::SP_ArrowBack)));
            backAction = bar->addWidget(back);
            connect(back, &QToolButton::clicked, this, [this] { detailOpen = false; syncLayout(); });
            drawer = record.watch("drawer", new QDialog(this));
            drawer->setWindowTitle("导航");
            auto column = new QVBoxLayout(drawer);
            connect(toggle, &QToolButton::clicked, this, [this, column] {
                column->addWidget(sidebar);
                sidebar->show();
                drawer->open();
                drawer->activateWindow();
                sidebar->setFocus();
            });
            connect(drawer, &QDialog::finished, this, [this] {
                panes->insertWidget(0, sidebar);
                sidebar->setVisible(!narrow);
                activateWindow();
                toggle->setFocus();
            });
        }
        heading->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
        bar->addWidget(heading);
        settingsButton = record.watch("preferences", tool("首选项"), "transfers");
        settingsButton->setDefaultAction(actions["preferences"]);
        settingsAction = bar->addWidget(settingsButton);
    }

public:
    Workspace(Object source, QString framework, QString layout, QString state)
        : data(source), preferences(data["preferences"].toObject()), record(state, framework, layout),
          classic(layout == "classic")
    {
        setWindowTitle(data["title"].toString());
        for (const auto &value : data["files"].toArray()) {
            const auto file = value.toObject();
            fileNames.insert(file["id"].toString(), file["name"].toString());
        }
        setupSidebar();
        setupBars();
        setCentralWidget(panes);
        panes->addWidget(sidebar);
        panes->addWidget(pages);
        panes->setStretchFactor(1, 1);
        panes->setChildrenCollapsible(false);
        record.values["notify"] = preferences["notify"];
        record.values["draftNotify"] = preferences["notify"];
        const auto wide = data["window"].toObject()["wide"].toArray();
        resize(wide.at(0).toInt(), wide.at(1).toInt());
    }

    void start(const QString &page)
    {
        navigate(page == "preferences" ? "transfers" : page);
        show();
        activateWindow();
        if (page == "preferences") navigate(page);
        record.start(this);
    }
};
