// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QLabel>
#include <QSplitter>
#include <QStackedWidget>
#include <QTabBar>
#include <QToolBar>
#include <QVBoxLayout>

// 只装配控件。使用原生的分隔手柄、导航选择及标签栏，不在探针中补画色块。
static QToolBar *layerBar(const QString &text, bool footer, bool aboveTabs = false)
{
    auto bar = new QToolBar;
    // 标签占用标题下方 3 像素的留白，三列标题仍然居中对齐。
    bar->setFixedHeight(aboveTabs ? 43 : 46);
    auto spacer = [bar] {
        auto space = new QWidget;
        space->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
        bar->addWidget(space);
    };
    spacer();
    QWidget *title;
    if (footer) {
        auto button = new QPushButton(text);
        button->setFlat(true);
        title = button;
    } else {
        title = new QLabel(text);
        if (aboveTabs) title->setContentsMargins(0, 3, 0, 0);
    }
    auto font = title->font();
    font.setBold(true);
    title->setFont(font);
    bar->addWidget(title);
    spacer();
    return bar;
}

// QTabBar 固定高度只约束容器，标签本身用 tabSizeHint 请求原生内嵌高度。
class LayerTabs final : public QTabBar
{
    QSize tabSizeHint(int index) const override
    {
        auto size = QTabBar::tabSizeHint(index);
        size.setHeight(37);
        return size;
    }
};

static QWidget *layerPage(const QString &title, const QString &action, const QStringList &items = {})
{
    auto pane = new QWidget;
    auto layout = new QVBoxLayout(pane);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(0);
    layout->addWidget(layerBar(title, false, items.isEmpty()));
    if (items.isEmpty()) {
        pane->setBackgroundRole(QPalette::Base);
        pane->setAutoFillBackground(true);
        auto tabs = new LayerTabs;
        tabs->setExpanding(false);
        tabs->addTab("正文");
        tabs->addTab("书签");
        tabs->setFixedHeight(37);
        layout->addWidget(tabs);
        auto pages = new QStackedWidget;
        auto addPage = [pages](const QString &heading, const QString &body) {
            auto page = new QWidget;
            auto text = new QVBoxLayout(page);
            text->setContentsMargins(0, 59, 0, 0);
            text->setSpacing(0);
            auto title = new QLabel(heading);
            auto font = title->font();
            font.setBold(true);
            title->setFont(font);
            for (auto label : {title, new QLabel(body)}) {
                label->setAlignment(Qt::AlignCenter);
                label->setFixedHeight(34);
                text->addWidget(label);
            }
            text->addStretch();
            pages->addWidget(page);
        };
        addPage("城市漫步", "周五下午，沿河步行。");
        addPage("常用书签", "河畔公园");
        QObject::connect(tabs, &QTabBar::currentChanged, pages, &QStackedWidget::setCurrentIndex);
        layout->addWidget(pages);
    } else {
        pane->setFixedWidth(159);
        auto list = new QListWidget;
        list->setFrameShape(QFrame::NoFrame);
        list->addItems(items);
        list->setCurrentRow(0);
        layout->addSpacing(5);
        layout->addWidget(list);
    }
    layout->addWidget(layerBar(action, true));
    return pane;
}

static void widgetLayers(QWidget &window)
{
    auto layout = new QVBoxLayout(&window);
    layout->setContentsMargins(0, 0, 0, 0);
    auto outer = new QSplitter;
    auto inner = new QSplitter;
    outer->setHandleWidth(1);
    inner->setHandleWidth(1);
    outer->addWidget(layerPage("资料库", "添加", {"全部项目", "收藏"}));
    outer->addWidget(inner);
    inner->addWidget(layerPage("文件夹", "整理", {"工作", "生活"}));
    inner->addWidget(layerPage("阅读清单", "导入"));
    layout->addWidget(outer);
    window.setFocus();
    window.show();
}

#if QT_VERSION_MAJOR >= 6
static const char quickLayers[] = R"(
    import QtQuick
    import QtQuick.Controls
    import ThemeBridgeQt.Theme
    ApplicationWindow {
        visible: true
        height: 320
        readonly property QtObject inspectedTheme: ThemeBridge
        function selectSecond() {
            library.currentIndex = folders.currentIndex = tabs.currentIndex = 1
        }
        component ColumnPage: Page {
            id: page
            required property string action
            header: ToolBar {
                height: 46
                Label { anchors.centerIn: parent; font.bold: true; text: page.title }
            }
            footer: ToolBar {
                height: 46
                Button { anchors.centerIn: parent; flat: true; font.bold: true; text: page.action }
            }
        }
        component Navigation: Pane {
            id: pane
            required property string heading
            required property string action
            required property list<string> labels
            property alias currentIndex: list.currentIndex
            padding: 0
            SplitView.preferredWidth: 159
            ColumnPage {
                anchors.fill: parent
                title: pane.heading
                action: pane.action
                ListView {
                    id: list
                    anchors.fill: parent
                    anchors.topMargin: 5
                    model: pane.labels
                    delegate: ItemDelegate {
                        width: ListView.view.width
                        text: modelData
                        highlighted: ListView.isCurrentItem
                    }
                }
            }
        }
        SplitView {
            anchors.fill: parent
            Navigation { id: library; heading: "资料库"; action: "添加"; labels: ["全部项目", "收藏"] }
            SplitView {
                Navigation { id: folders; heading: "文件夹"; action: "整理"; labels: ["工作", "生活"] }
                ColumnPage {
                    title: "阅读清单"; action: "导入"
                    TabBar {
                        id: tabs
                        y: -3; width: parent.width; height: 37
                        TabButton { text: "正文"; width: implicitWidth; implicitHeight: 37 }
                        TabButton { text: "书签"; width: implicitWidth; implicitHeight: 37 }
                    }
                    Label {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 110 - height / 2
                        text: tabs.currentIndex === 0 ? "城市漫步" : "常用书签"
                        font.bold: true
                    }
                    Label {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 144 - height / 2
                        text: tabs.currentIndex === 0 ? "周五下午，沿河步行。" : "河畔公园"
                    }
                }
            }
        }
    }
)";
#endif
