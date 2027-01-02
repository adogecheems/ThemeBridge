// SPDX-License-Identifier: GPL-3.0-or-later
#include "extensions.h"
#include <QBoxLayout>
#include <QButtonGroup>
#include <QCheckBox>
#include <QComboBox>
#include <QDockWidget>
#include <QGridLayout>
#include <QHeaderView>
#include <QLabel>
#include <QLineEdit>
#include <QListView>
#include <QMenu>
#include <QMainWindow>
#include <QMenuBar>
#include <QTabBar>
#include <QToolBar>
#include <QPushButton>
#include <QScrollArea>
#include <QScrollBar>
#include <QSplitter>
#include <QStackedWidget>
#include <QStatusBar>
#include <QTableView>
#include <QTextEdit>
#include <QPlainTextEdit>
#include <QTabWidget>
#include <QToolButton>
#include <QTreeView>
#include <QVariant>

namespace ThemeBridgeExtension {
namespace {
bool styled(const QWidget *w)
{
    return w->testAttribute(Qt::WA_StyleSheetTarget) || !w->styleSheet().isEmpty();
}

bool listMode(const QListView *v)
{
    return v && v->viewMode() == QListView::ListMode && !v->gridSize().isValid()
           && !v->isWrapping() && v->flow() == QListView::TopToBottom;
}

// 单列图标也可用作页面选择器。只识别与相邻页面一一对应的导航，
// 保留普通缩略图、可换行的图标网格和多选内容列表。
bool pageIcons(const QListView *list)
{
    if (!list || list->viewMode() != QListView::IconMode || list->isWrapping()
        || list->flow() != QListView::TopToBottom || list->gridSize().isValid()
        || !list->model()) return false;
    auto split = qobject_cast<QSplitter *>(list->parentWidget());
    if (!split || split->orientation() != Qt::Horizontal || split->count() != 2
        || split->widget(0) != list) return false;
    auto pages = qobject_cast<QStackedWidget *>(split->widget(1));
    return pages && pages->count() > 1 && pages->count() == list->model()->rowCount(list->rootIndex());
}

bool navigationList(const QWidget *w)
{
    auto view = qobject_cast<const QAbstractItemView *>(w);
    if (!view || styled(view) || styled(view->viewport())) return false;
    if (auto role = view->property("themeBridgeSidebar"); role.isValid()) return role.toBool();
    if (navigation(view)) return true;
    if (view->testAttribute(Qt::WA_SetPalette) || view->viewport()->testAttribute(Qt::WA_SetPalette)
        || view->selectionMode() != QAbstractItemView::SingleSelection || cardList(view)) return false;
    auto tree = qobject_cast<const QTreeView *>(w);
    auto list = qobject_cast<const QListView *>(w);
    return listMode(list) || pageIcons(list)
        || (tree && tree->isHeaderHidden() && tree->header()->count() == 1);
}

// 只把装有单列导航及其辅助控件的纵向布局视为侧栏。不要给同位置的
// 编辑器、卡片、应用指定背景的面板或多选文件列表铺上侧栏底色。
const QWidget *paneList(const QWidget *w)
{
    auto layout = w ? qobject_cast<QVBoxLayout *>(w->layout()) : nullptr;
    if (!layout || styled(w) || (w->testAttribute(Qt::WA_SetPalette)
        && !w->property("_themeBridgeSidebarPane").isValid())) return nullptr;
    const QWidget *list = nullptr;
    for (int i = 0; i < layout->count(); ++i) {
        auto item = layout->itemAt(i);
        auto child = item->widget();
        if (item->spacerItem() || qobject_cast<QLabel *>(child) || qobject_cast<QToolBar *>(child)
            || qobject_cast<QMenuBar *>(child) || qobject_cast<QStatusBar *>(child)
            || qobject_cast<QTabBar *>(child) || qobject_cast<QLineEdit *>(child)) continue;
        if (list || !navigationList(child)) return nullptr;
        list = child;
    }
    return list;
}

bool sidebarPane(const QWidget *w)
{
    return navigationList(w) || paneList(w) || (w && w->property("_themeBridgePanel").toBool());
}

bool leadingPane(const QWidget *w)
{
    const auto parent = w->parentWidget();
    if (auto split = qobject_cast<QSplitter *>(parent)) {
        const int i = split->indexOf(const_cast<QWidget *>(w));
        if (split->count() < 2 || i < 0) return false;
        // 水平分栏的导航区可以再纵向分成导航树和预览图。
        if (split->orientation() == Qt::Vertical)
            return i == 0 && leadingPane(split);
        if (i == 0) return true;
        // 三列分栏以及外层侧栏本身再分栏的情况。
        return sidebarPane(split->widget(i - 1)) && (i < split->count() - 1 || leadingPane(split));
    }
    if (auto dock = qobject_cast<QDockWidget *>(parent)) {
        const auto main = qobject_cast<QMainWindow *>(dock->parentWidget());
        if (!main || dock->widget() != w) return false;
        const auto area = main->dockWidgetArea(dock);
        return area == Qt::LeftDockWidgetArea || area == Qt::RightDockWidgetArea;
    }
    auto row = parent ? qobject_cast<QHBoxLayout *>(parent->layout()) : nullptr;
    if (!row || !row->count() || row->itemAt(0)->widget() != w) return false;
    for (int i = 1; i < row->count(); ++i) {
        auto sibling = row->itemAt(i)->widget();
        if (qobject_cast<QStackedWidget *>(sibling) || qobject_cast<QTabWidget *>(sibling))
            return true;
    }
    return false;
}

// A collapsible navigation section is a toggle followed by one unframed
// list. A group of these sections may share a single outer scrollbar.
const QAbstractItemView *sectionView(const QWidget *section)
{
    auto layout = section ? qobject_cast<QVBoxLayout *>(section->layout()) : nullptr;
    if (!layout || layout->count() != 2 || !qobject_cast<QCheckBox *>(layout->itemAt(0)->widget()))
        return nullptr;
    auto view = qobject_cast<QAbstractItemView *>(layout->itemAt(1)->widget());
    if (!view || view->frameShape() != QFrame::NoFrame
        || view->selectionMode() != QAbstractItemView::SingleSelection) return nullptr;
    return listMode(qobject_cast<QListView *>(view)) || qobject_cast<QTreeView *>(view) ? view : nullptr;
}

bool panel(const QScrollArea *area)
{
    if (!area || !area->widget() || area->frameShape() != QFrame::NoFrame || styled(area))
        return false;
    auto layout = qobject_cast<QVBoxLayout *>(area->widget()->layout());
    if (!layout) return false;
    int sections = 0;
    for (int i = 0; i < layout->count(); ++i) {
        auto item = layout->itemAt(i);
        if (item->spacerItem()) continue;
        if (!sectionView(item->widget())) return false;
        ++sections;
    }
    return sections > 1;
}

bool grouped(const QWidget *view)
{
    auto section = view->parentWidget();
    if (sectionView(section) != view) return false;
    auto content = section->parentWidget();
    auto viewport = content ? content->parentWidget() : nullptr;
    return viewport && panel(qobject_cast<QScrollArea *>(viewport->parentWidget()));
}

// Only infer a custom progress track for repeated, passive, thin indicators
// replacing a placeholder between two labels. Do not mask sliders, text,
// arbitrary canvases, focusable controls or application-defined palettes.
bool passiveStrip(const QWidget *w)
{
    return w && w->focusPolicy() == Qt::NoFocus && !w->layout()
        && w->minimumHeight() >= 8 && w->maximumHeight() <= 24
        && w->minimumHeight() == w->maximumHeight()
        && w->sizePolicy().horizontalPolicy() == QSizePolicy::Expanding
        && w->sizePolicy().controlType() == QSizePolicy::DefaultType
        && !qobject_cast<const QFrame *>(w) && !qobject_cast<const QAbstractButton *>(w)
        && !qobject_cast<const QAbstractSlider *>(w) && !w->testAttribute(Qt::WA_SetPalette)
        && !w->findChild<QWidget *>(QString(), Qt::FindDirectChildrenOnly);
}

bool track(const QWidget *w)
{
    if (auto role = w->property("themeBridgeProgressTrack"); role.isValid()) return role.toBool();
    if (!passiveStrip(w)) return false;
    auto grid = qobject_cast<QGridLayout *>(w->parentWidget()->layout());
    if (!grid || grid->rowCount() < 2) return false;
    const int index = grid->indexOf(const_cast<QWidget *>(w)); // Qt 5 lacks the const overload.
    if (index < 0) return false;
    int row, col, rows, cols;
    grid->getItemPosition(index, &row, &col, &rows, &cols);
    if (col < 1 || cols != 1 || rows != 1 || col+1 >= grid->columnCount()) return false;
    for (int i : {col-1, col, col+1}) {
        auto cell = grid->itemAtPosition(row, i);
        auto label = cell ? qobject_cast<QLabel *>(cell->widget()) : nullptr;
        if (!label || (i == col && !label->isHidden())) return false;
    }
    return true;
}

bool needsTextRefresh(const QWidget *w)
{
    auto bar = qobject_cast<const QStatusBar *>(w);
    if (!bar) bar = qobject_cast<const QStatusBar *>(w->parentWidget());
    if (!bar || (bar->styleSheet().isEmpty() && w->styleSheet().isEmpty())) return false;
    for (auto widget : {w, static_cast<const QWidget *>(bar)})
        if (widget->styleSheet().contains(QStringLiteral("color"), Qt::CaseInsensitive)
            || widget->styleSheet().contains(QStringLiteral("background"), Qt::CaseInsensitive))
            return false;
    return !w->testAttribute(Qt::WA_SetPalette);
}
} // namespace

bool secondarySidebar(const QWidget *w)
{
    for (; w && !w->isWindow(); w = w->parentWidget()) {
        auto split = qobject_cast<QSplitter *>(w->parentWidget());
        if (!split || split->orientation() != Qt::Horizontal) continue;
        const int i = split->indexOf(const_cast<QWidget *>(w));
        if (i > 0 && sidebarPane(split->widget(i - 1))) return true;
    }
    return false;
}

const QWidget *sidebarBefore(const QWidget *w)
{
    auto handle = qobject_cast<const QSplitterHandle *>(w);
    if (!handle || handle->orientation() != Qt::Horizontal) return nullptr;
    auto split = handle->splitter();
    const int i = split->indexOf(const_cast<QSplitterHandle *>(handle));
    auto pane = i > 0 ? split->widget(i - 1) : nullptr;
    while (auto inner = qobject_cast<QSplitter *>(pane)) {
        if (inner->orientation() != Qt::Horizontal || !inner->count()) return nullptr;
        pane = inner->widget(inner->count() - 1);
    }
    return sidebarPane(pane) ? pane : nullptr;
}

bool flatBar(const QWidget *w)
{
    if (!w || w->isWindow()) return false;
    if (auto role = w->property("themeBridgeFlat"); role.isValid()) return role.toBool();
    for (auto parent = w->parentWidget(); parent; parent = parent->parentWidget()) {
        if (qobject_cast<QMainWindow *>(parent)) return false;
        if (qobject_cast<QToolBar *>(parent) || qobject_cast<QStatusBar *>(parent)
            || parent->property("_themeBridgeSidebarPane").isValid()
            || parent->backgroundRole() == QPalette::Base) return true;
        if (auto split = qobject_cast<QSplitter *>(parent); split && split->orientation() == Qt::Horizontal)
            return true;
        if (parent->isWindow()) break;
    }
    return false;
}

Surface surfaceFor(const QWidget *w)
{
    // 独立编辑窗也需要选区。应用可在初始化前后只指定部分画刷。
    if ((qobject_cast<const QLineEdit *>(w) || editor(w)) && !styled(w))
        return Surface::Selection;
    if (!w->parentWidget() || w->isWindow()) return Surface::None;
    if (needsTextRefresh(w)) return Surface::Status;
    if (styled(w)) return Surface::None;
    if (auto view = qobject_cast<const QAbstractItemView *>(w)) {
        auto sidebar = w->property("themeBridgeSidebar");
        if (sidebar.isValid()) return sidebar.toBool() ? Surface::Navigation : Surface::None;
        if (view->testAttribute(Qt::WA_SetPalette) || view->viewport()->testAttribute(Qt::WA_SetPalette))
            return Surface::None;
        if (cardList(view))
            return Surface::Card;
        if (grouped(view)) return Surface::GroupedNavigation;
        auto parent = view->parentWidget();
        if (navigationList(view) && (leadingPane(view) || (paneList(parent) == view && leadingPane(parent))))
            return Surface::Navigation;
        if ((table(view) || qobject_cast<const QListView *>(view)) && !styled(view->viewport())
            && view->window()->windowType() != Qt::Popup && !qobject_cast<QComboBox *>(parent))
            return Surface::Browse;
    } else if (paneList(w) && leadingPane(w)) {
        return Surface::SidebarPane;
    } else if (panel(qobject_cast<const QScrollArea *>(w))) {
        return Surface::Panel;
    } else if (track(w)) {
        return Surface::Track;
    }
    return Surface::None;
}

bool navigation(const QWidget *w)
{
    return w && w->property("_themeBridgeNavigation").toBool();
}

bool groupLabel(const QWidget *w)
{
    if (!qobject_cast<const QCheckBox *>(w)) return false;
    auto view = sectionView(w->parentWidget());
    return view && !styled(view);
}

bool sidebarScrollBar(const QWidget *w)
{
    if (!qobject_cast<const QScrollBar *>(w) || !w->parentWidget()) return false;
    auto area = w->parentWidget()->parentWidget();
    return area && (navigation(area) || area->property("_themeBridgePanel").toBool());
}

bool table(const QWidget *w)
{
    return (qobject_cast<const QTreeView *>(w) || qobject_cast<const QTableView *>(w))
        && !styled(w) && !navigation(w);
}

bool heading(const QWidget *w)
{
    auto header = qobject_cast<const QHeaderView *>(w);
    return header && header->orientation() == Qt::Horizontal && !styled(header)
        && table(header->parentWidget());
}

bool editor(const QWidget *w)
{
    return qobject_cast<const QTextEdit *>(w) || qobject_cast<const QPlainTextEdit *>(w);
}

bool card(const QWidget *w)
{
    auto area = qobject_cast<const QAbstractScrollArea *>(w);
    if (!area || area->isWindow() || area->frameShape() != QFrame::StyledPanel
        || styled(area) || qobject_cast<const QHeaderView *>(w)) return false;
    if (auto role = w->property("themeBridgeCard"); role.isValid()) return role.toBool();
    // Popups, calendars and grid editors need all of their allocated space.
    if (auto scroll = qobject_cast<const QScrollArea *>(w)) return scroll->widgetResizable();
    if (w->window()->windowType() == Qt::Popup || qobject_cast<QComboBox *>(w->parentWidget())) return false;
    if (editor(w)) return true;
    if (auto grid = qobject_cast<const QTableView *>(w)) return !grid->showGrid();
    return navigation(w) || qobject_cast<const QTreeView *>(w) || listMode(qobject_cast<const QListView *>(w));
}

bool cardList(const QWidget *w)
{
    return listMode(qobject_cast<const QListView *>(w)) && w->property("themeBridgeCard").toBool() && card(w);
}

bool singleCardRow(const QWidget *w)
{
    if (!cardList(w)) return false;
    const auto list = static_cast<const QListView *>(w);
    return !list->viewport()->autoFillBackground() && list->model()
        && list->model()->rowCount(list->rootIndex()) == 1;
}

bool fieldButton(const QWidget *w)
{
    return qobject_cast<const QToolButton *>(w) && qobject_cast<QLineEdit *>(w->parentWidget())
        && !styled(w) && !styled(w->parentWidget());
}

bool symbols(const QWidget *w)
{
    if (!w) return true;
    auto role = w->property("themeBridgeSymbolic");
    return role.isValid() ? role.toBool() : !styled(w);
}

QStackedWidget *pageStack(const QWidget *w)
{
    auto button = qobject_cast<const QPushButton *>(w);
    if (!button || !button->group() || !button->parentWidget() || styled(button)) return nullptr;
    auto stacks = button->parentWidget()->findChildren<QStackedWidget *>(QString(), Qt::FindDirectChildrenOnly);
    if (stacks.size() != 1) return nullptr;
    auto stack = stacks.first();
    auto group = button->group();
    if (stack->count() < 2 || group->buttons().size() != stack->count()) return nullptr;
    // Only a one-to-one mapping of sibling page IDs is unambiguous.
    for (int i = 0; i < stack->count(); ++i) {
        auto member = qobject_cast<QPushButton *>(group->button(i));
        if (!member || member->parentWidget() != stack->parentWidget() || member->isDefault()
            || member->menu()) return nullptr;
    }
    return stack;
}

// 有些程序用一排页面按钮和中间的伸缩空白代替标签栏。只铺这一行，
// 避免底色传给页面栈、编辑区域或单独设置过颜色的控件。
QHBoxLayout *pageBar(const QWidget *host)
{
    auto layout = qobject_cast<QVBoxLayout *>(host->layout());
    if (!layout || layout->count() != 2 || styled(host) || host->testAttribute(Qt::WA_SetPalette))
        return nullptr;
    for (int i : {0, 1}) {
        auto row = qobject_cast<QHBoxLayout *>(layout->itemAt(i)->layout());
        auto stack = qobject_cast<QStackedWidget *>(layout->itemAt(1 - i)->widget());
        if (!row || !stack) continue;
        int buttons = 0;
        for (int j = 0; j < row->count(); ++j) {
            auto item = row->itemAt(j);
            if (item->spacerItem()) continue;
            if (!item->widget() || pageStack(item->widget()) != stack) return nullptr;
            ++buttons;
        }
        if (buttons == stack->count()) return row;
    }
    return nullptr;
}

QString caption(QString text)
{
    const int suffix = text.lastIndexOf(QLatin1String("(&"));
    if (suffix <= 0 || suffix + 3 >= text.size() || text.at(suffix + 3) != ')'
        || !text.at(suffix + 2).isLetterOrNumber()) return text;
    const auto tail = text.mid(suffix + 4).section('\t', 0, 0).trimmed();
    if (tail.isEmpty() || tail == "..." || tail == QStringLiteral("…")) text.remove(suffix, 4);
    return text;
}
} // namespace ThemeBridgeExtension
