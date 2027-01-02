// SPDX-License-Identifier: GPL-3.0-or-later
#include "base.h"
#include "../common/cardshadow.h"
#include "../common/lighting.h"
#include <QGraphicsEffect>
#include <QBoxLayout>
#include <QFormLayout>
#include <QDialogButtonBox>
#include "extensions.h"
#include "navigation.h"
#include <QStackedWidget>
#include <QStyleOption>
#include <QScrollArea>
#include <QScrollBar>
#include <QPainter>
#include "symbols.h"
#include <QAction>
#include <QMenu>
#include <QMdiArea>
#include <QPainterPath>
#include <QApplication>
#include <QAbstractButton>
#include <QCheckBox>
#include <QEvent>
#include <QListView>
#include <QTableView>
#include <QTreeView>
#include <QPushButton>
#include <QToolButton>
#include <QToolBar>
#include <QTabBar>
#include <QMouseEvent>
#include <QVariantAnimation>
#include <QStyleFactory>
#include <QWidget>

ThemeBridgeBase::ThemeBridgeBase() : QProxyStyle(QStyleFactory::create(QStringLiteral("Fusion")))
{
    connect(&buttonFocus, &ButtonFocus::windowChanged, this, [this] {
        if (!mouseFocus) return;
        if (!buttonFocus.window() && externalFocus(mouseFocus))
            focusFrame->setWidget(nullptr);
        if (auto view = qobject_cast<QAbstractItemView *>(mouseFocus.data()))
            view->viewport()->update();
        else
            mouseFocus->update();
    });
    auto publishTheme = [this] {
        setProperty("themeBridgeApiVersion", colors().apiVersion);
        setProperty("themeBridgeRequestedDrawingStyle", colors().requestedDrawingStyle);
        setProperty("themeBridgeDrawingStyle", colors().drawingStyle);
        setProperty("themeBridgeDrawingFallbackReason", colors().drawingFallbackReason);
        setProperty("themeBridgeRequestedTheme", colors().requestedTheme);
        setProperty("themeBridgeStyleId", colors().styleId);
        setProperty("themeBridgeFallbackReason", colors().fallbackReason);
        setProperty("themeBridgeValidationField", colors().validationField);
    };
    publishTheme();
    connect(&desktop, &ThemeBridgeTheme::changed, this, publishTheme);

    // Repaint in place. Replacing the active style can invalidate an open
    // combo popup or discard an application's own proxy style.
    connect(&desktop, &ThemeBridgeTheme::changed, this, [this, previous = colors().styleId,
                                                              contrast = colors().highContrast]() mutable {
        if (QCoreApplication::closingDown())
            return;
        auto active = QApplication::style();
        while (active && active != this) {
            auto outer = qobject_cast<QProxyStyle *>(active);
            active = outer ? outer->baseStyle() : nullptr;
        }
        if (active != this)
            return;
        WidgetNavigation::publish(colors(), true);
        QApplication::setPalette(standardPalette());
        if (previous != colors().styleId || contrast != colors().highContrast) {
            contrast = colors().highContrast;
            previous = colors().styleId;
            // QPushButton and item views cache their size hints. Queue a style
            // change to refresh layouts without replacing the active QStyle.
            for (auto widget : QApplication::allWidgets())
                QCoreApplication::postEvent(widget, new QEvent(QEvent::StyleChange));
        }
        for (auto w : QApplication::topLevelWidgets())
            w->update();
    });
}

void ThemeBridgeBase::polish(QApplication *app)
{
    WidgetNavigation::publish(colors(), false);
    QProxyStyle::polish(app);
    syncPlatformPalette = app->startingUp();
    if (!appliedFont && (appliedFont = desktop.desktopFont())) {
        originalFont = app->font();
        app->setFont(*appliedFont);
    }
}

void ThemeBridgeBase::unpolish(QApplication *app)
{
    if (originalFont && appliedFont && app->font() == *appliedFont)
        app->setFont(*originalFont);
    originalFont.reset();
    appliedFont.reset();
    QProxyStyle::unpolish(app);
}

void ThemeBridgeBase::polish(QPalette &p)
{
    QProxyStyle::polish(p);
    p = standardPalette();
}

namespace {
// Keep a transition only while a real button changes state. The widget owns
// the animation and may disappear at any point, including during a popup.
QVariantAnimation *transition(const QWidget *w)
{
    return w ? w->findChild<QVariantAnimation *>(QStringLiteral("_themeBridgeTransition"),
                                                Qt::FindDirectChildrenOnly) : nullptr;
}

void fade(QWidget *w, bool to, int duration)
{
    auto animation = transition(w);
    const qreal from = animation ? animation->currentValue().toReal() : !to;
    if (animation)
        delete animation;
    if (!duration || !w->isVisible() || from == to)
        return;
    animation = new QVariantAnimation(w);
    animation->setObjectName(QStringLiteral("_themeBridgeTransition"));
    animation->setStartValue(from);
    animation->setEndValue(qreal(to));
    animation->setDuration(duration);
    const auto &p = ThemeBridgeVisual::buttonEasing;
    QEasingCurve curve(QEasingCurve::BezierSpline);
    curve.addCubicBezierSegment({p[0], p[1]}, {p[2], p[3]}, {1., 1.});
    animation->setEasingCurve(curve);
    QObject::connect(animation, &QVariantAnimation::valueChanged, w, [w] { w->update(); });
    animation->start(QAbstractAnimation::DeleteWhenStopped);
}

using ThemeBridgeExtension::Surface;

// 样式绘制止于控件边缘。用图形效果扩展投影，不改命中范围，应用已有的图形效果优先。
class ButtonShadow final : public QGraphicsEffect
{
    const QPushButton *button;
    const ThemeBridgeTheme *theme;
public:
    ButtonShadow(const QPushButton *widget, const ThemeBridgeTheme *desktop)
        : button(widget), theme(desktop) {}
    QRectF boundingRectFor(const QRectF &rect) const override
    {
        const int m = ControlLighting::margin(theme->colors().lighting.value("outerShadow").toMap());
        return rect.adjusted(-m, -m, m, m);
    }
    void draw(QPainter *p) override
    {
        const auto &c = theme->colors();
        if (button->isEnabled() && !button->isDown() && !button->isDefault() && !button->isFlat()
            && !button->isCheckable() && !button->menu() && !button->text().isEmpty()
            && button->palette().button().color() == c.button && !ThemeBridgeExtension::pageStack(button)) {
            ControlLighting::shadow(p, sourceBoundingRect(), c.radius, c.lighting.value("outerShadow").toMap(), false);
        }
        drawSource(p);
    }
    void refresh() { updateBoundingRect(); update(); }
};

class ListShadow final : public QGraphicsEffect
{
    int radius;
    QColor windowFill;
public:
    explicit ListShadow(int r, QColor window) : radius(r), windowFill(window) {}
    QRectF boundingRectFor(const QRectF &rect) const override
    {
        constexpr int m = CardShadow::margin;
        return rect.adjusted(-m, -m, m, m);
    }
    void draw(QPainter *p) override
    {
        auto bounds = sourceBoundingRect();
        if (windowFill.isValid())
            bounds.adjust(0, 1, 0, -1);
        CardShadow::paint(p, bounds, radius, windowFill);
        drawSource(p);
    }
    void setAppearance(int r, QColor window)
    {
        if (radius != r || windowFill != window) {
            radius = r;
            windowFill = window;
            update();
        }
    }
};

void listShadow(QWidget *w, bool enabled, int radius, QColor window = {})
{
    auto effect = w->graphicsEffect();
    auto shadow = dynamic_cast<ListShadow *>(effect);
    if (enabled && !effect)
        w->setGraphicsEffect(new ListShadow(radius, window));
    else if (shadow && !enabled)
        w->setGraphicsEffect(nullptr);
    else if (shadow)
        shadow->setAppearance(radius, window);
}

// 编辑器可能在样式初始化后才指定一部分画刷。只撤销上次实际接管且仍未改动的项。
QPalette editorOverrides(const QPalette &current, const QPalette &managed)
{
    QPalette result;
    for (auto group : {QPalette::Active, QPalette::Inactive, QPalette::Disabled})
        for (int i = 0; i < QPalette::NColorRoles; ++i) {
            const auto role = static_cast<QPalette::ColorRole>(i);
            if (role != QPalette::NoRole && current.isBrushSet(group, role)
                && (!managed.isBrushSet(group, role) || current.brush(group, role) != managed.brush(group, role)))
                result.setBrush(group, role, current.brush(group, role));
        }
    return result;
}

// Set only the roles the control needs. The application retains ownership
// of the model, signals, custom drawing and the remaining palette.
void adaptSurfaces(QWidget *w, const ThemeBridgeColors &c, Surface role)
{
    auto palette = w->palette();
    if (role == Surface::Status) {
        // A margin-only style sheet can freeze the old foreground colour.
        const auto source = c.palette();
        for (auto color : {QPalette::WindowText, QPalette::ButtonText, QPalette::Text, QPalette::Window})
            for (auto group : {QPalette::Active, QPalette::Inactive, QPalette::Disabled})
                palette.setColor(group, color, source.color(group, color));
    } else if (role == Surface::Card) {
        const auto view = static_cast<QListView *>(w);
        const bool single = c.highContrast && ThemeBridgeExtension::singleCardRow(w);
        listShadow(w, c.nativeControls && (!c.highContrast || single) && !view->viewport()->autoFillBackground(),
                   c.cardRadius, single ? c.window : QColor());
        palette.setColor(QPalette::Base, c.card);
    } else if (role == Surface::Browse) {
        palette.setColor(QPalette::Base, c.browse);
        palette.setColor(QPalette::AlternateBase, c.browseAlternate);
        palette.setColor(QPalette::Highlight, c.cells.selected);
        palette.setColor(QPalette::HighlightedText, c.selectedText);
    } else if (role == Surface::Selection) {
        const auto previous = w->property("_themeBridgeSelection");
        const auto custom = editorOverrides(palette, previous.value<QPalette>());
        QPalette managed;
        for (auto group : {QPalette::Active, QPalette::Inactive, QPalette::Disabled}) {
            if (!custom.isBrushSet(group, QPalette::Highlight)) {
                const auto fill = group == QPalette::Inactive ? c.retainedSelection : c.textSelection;
                managed.setColor(group, QPalette::Highlight, fill);
                palette.setColor(group, QPalette::Highlight, fill);
            }
            if (!custom.isBrushSet(group, QPalette::HighlightedText)) {
                const auto ink = c.highContrast ? QBrush(c.accentText) : palette.brush(group, QPalette::Text);
                managed.setBrush(group, QPalette::HighlightedText, ink);
                palette.setBrush(group, QPalette::HighlightedText, ink);
            }
        }
        w->setProperty("_themeBridgeSelection", managed);
        if (previous.isValid() && palette == w->palette()) return;
    } else if (role == Surface::Track) {
        palette.setColor(QPalette::Base, c.track);
        palette.setColor(QPalette::Dark, c.highContrast ? c.text : c.track);
    } else {
        const auto &fill = ThemeBridgeExtension::secondarySidebar(w) ? c.secondarySidebar : c.sidebar;
        if (role != Surface::SidebarPane)
            palette.setColor(QPalette::Base, fill);
        palette.setColor(QPalette::Window, fill);
    }
    w->setPalette(palette);
}

// A mask on a child widget is quantized to logical pixels, which leaves
// stair steps on HiDPI screens. Paint only the outside of the rounded shape.
// The original widget still handles its full input area and every data column.
class EdgeTrim final : public QWidget
{
    const bool track;
    int cardRadius;
public:
    EdgeTrim(QWidget *host, bool strip, ThemeBridgeTheme *theme)
        : QWidget(host), track(strip), cardRadius(theme->cardRadius())
    {
        connect(theme, &ThemeBridgeTheme::changed, this, [this, theme] {
            cardRadius = theme->cardRadius();
            update();
        });
        setObjectName(QStringLiteral("_themeBridgeEdgeTrim"));
        setAttribute(Qt::WA_TransparentForMouseEvents);
        setAttribute(Qt::WA_NoSystemBackground);
        setFocusPolicy(Qt::NoFocus);
        setGeometry(host->rect());
        host->installEventFilter(this);
        show();
        if (!track) {
            // QAbstractScrollArea raises its scrollbar containers after
            // laying out the viewport. Keep the two outer corners above
            // these containers without changing their hit targets.
            auto area = static_cast<QScrollArea *>(host);
            area->verticalScrollBar()->parentWidget()->installEventFilter(this);
            area->horizontalScrollBar()->parentWidget()->installEventFilter(this);
            raise();
        }
    }
    bool eventFilter(QObject *object, QEvent *event) override
    {
        if (event->type() == QEvent::Resize && object == parentWidget())
            setGeometry(parentWidget()->rect());
        if (!track && object != parentWidget() && event->type() == QEvent::ZOrderChange)
            raise();
        return false;
    }
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        QRectF bounds(rect());
        if (track && height() > 12) {
            bounds.setHeight(10);
            bounds.moveCenter(QRectF(rect()).center());
        }
        const qreal radius = track ? bounds.height()/2 : cardRadius;
        QPainterPath outside;
        outside.addRect(rect());
        outside.addRoundedRect(bounds, radius, radius);
        auto surround = parentWidget()->parentWidget();
        painter.fillPath(outside, surround ? surround->palette().window() : QApplication::palette().window());
    }
};

void updateFieldIcon(QToolButton *button, const ThemeBridgeColors &c)
{
    auto action = button->defaultAction();
    if (action && !action->icon().isNull())
        button->setIcon(ThemeBridgeSymbols::fieldIcon(action->icon(), c));
}

bool managedGrid(const QTableView *table, const QStyle *style)
{
    return table && table->viewport() && table->showGrid() && table->gridStyle() == Qt::SolidLine
        && table->style() == style && table->viewport()->style() == style
        && ThemeBridgeExtension::table(table);
}

#if QT_VERSION < QT_VERSION_CHECK(6, 0, 0)
// Qt 5 的原生网格画笔宽为 0，放大后仍只画一个物理像素。视口铺底后先填满
// 已分配的一逻辑像素分隔带，委托与原生画笔随后照常绘制。Qt 6 已按逻辑像素绘制。
void paintGridBands(QTableView *table, const QRect &dirty, const QColor &line)
{
    if (!table->model() || !table->itemDelegate() || dirty.isEmpty()) return;
    const bool rtl = table->isRightToLeft();
    const int direction = rtl ? -1 : 1;
    QPainter painter(table->viewport());
    for (int y = dirty.top(); y <= dirty.bottom();) {
        const int row = table->rowAt(y);
        if (row < 0) break;
        const int top = table->rowViewportPosition(row);
        const int height = table->rowHeight(row);
        const int bottom = top + height - 1;
        if (bottom < y) break;
        for (int x = rtl ? dirty.right() : dirty.left(); x >= dirty.left() && x <= dirty.right();) {
            const int column = table->columnAt(x);
            if (column < 0) break;
            const int left = table->columnViewportPosition(column);
            const int width = table->columnWidth(column);
            const int edge = rtl ? left : left + width - 1;
            if (rtl ? edge > x : edge < x) break;
            // 合并区域内部没有网格。用分界两侧的真实索引判定，兼容隐藏列和滚动偏移。
            if (bottom <= dirty.bottom() && (table->rowSpan(row, column) == 1
                || table->indexAt({x, bottom}) != table->indexAt({x, bottom + 1})))
                painter.fillRect(left, bottom, width, 1, line);
            if (edge >= dirty.left() && edge <= dirty.right() && (table->columnSpan(row, column) == 1
                || table->indexAt({edge, y}) != table->indexAt({edge + direction, y})))
                painter.fillRect(edge, top, 1, height, line);
            x = edge + direction;
        }
        y = bottom + 1;
    }
}
#endif
} // namespace

void ThemeBridgeBase::polishSurface(QWidget *w, bool showing)
{
    if (w->property("_themeBridgePalette").isValid()) return;
    // 设置导航的视口与外框共用页面底色，滚动时也要避免宿主卡片透出。
    if (WidgetNavigation::settingsPaint() && WidgetNavigation::lookup(w)) return;
    const auto role = ThemeBridgeExtension::surfaceFor(w);
    // 列表在构造时可能还未放进侧栏，显示时再为普通浏览区指定底色。
    if (role == Surface::Browse && !showing) return;
    if (role != Surface::None) {
        // 表单常在插入分栏前就查询尺寸，导致外层容器先于列表完成 polish。
        if (role == Surface::Navigation && ThemeBridgeExtension::surfaceFor(w->parentWidget()) == Surface::SidebarPane)
            polishSurface(w->parentWidget());
        if (role == Surface::SidebarPane) {
            w->setProperty("_themeBridgeSidebarPane", w->autoFillBackground());
            w->setAutoFillBackground(true);
        }
        // 应用可能在卸载样式前保存实际分栏宽度。保留布局约束和用户拖动的结果。
        if (role == Surface::Panel)
            w->setProperty("_themeBridgePanel", true);
        // 让树视图在绘完全部单元格后请求整行焦点，避免后续列覆盖描边。
        if (auto tree = qobject_cast<QTreeView *>(w); tree && role == Surface::Browse
            && tree->selectionBehavior() == QAbstractItemView::SelectRows && !tree->allColumnsShowFocus()) {
            tree->setProperty("_themeBridgeRowFocus", true);
            tree->setAllColumnsShowFocus(true);
        }
        if (role == Surface::Navigation || role == Surface::GroupedNavigation) {
            w->setProperty("_themeBridgeNavigation", role == Surface::Navigation ? 1 : 2);
            auto viewport = static_cast<QAbstractItemView *>(w)->viewport();
            if (role == Surface::Navigation && !viewport->autoFillBackground()) {
                viewport->setProperty("_themeBridgeFill", true);
                viewport->setAutoFillBackground(true);
            }
        }
        w->setProperty("_themeBridgePalette", w->testAttribute(Qt::WA_SetPalette) ? w->palette() : QPalette());
        adaptSurfaces(w, colors(), role);
        if (role == Surface::Selection)
            w->installEventFilter(this);
        connect(&desktop, &ThemeBridgeTheme::changed, w, [this, w, role] { adaptSurfaces(w, colors(), role); });
        if ((role == Surface::Panel || role == Surface::Track)
            && !w->findChild<QWidget *>(QStringLiteral("_themeBridgeEdgeTrim"), Qt::FindDirectChildrenOnly))
            new EdgeTrim(w, role == Surface::Track, &desktop);
    }
}

void ThemeBridgeBase::polish(QWidget *w)
{
    // Qt 的平台主题在应用 polish 完成后才装载按钮、表头和列表的独立色板。
    // 等第一个控件初始化时同步一次，不替换应用已经切换的样式或色板。
    if (syncPlatformPalette && !QApplication::startingUp()) {
        syncPlatformPalette = false;
        if (QApplication::style() == this && QApplication::palette() == standardPalette())
            QApplication::setPalette(standardPalette());
    }
    QProxyStyle::polish(w);
    WidgetNavigation::install(w);
    polishSurface(w);
    // Item views set State_MouseOver only when their viewport receives hover events.
    if (auto view = qobject_cast<QAbstractItemView *>(w); view && !view->viewport()->testAttribute(Qt::WA_Hover)) {
        view->viewport()->setAttribute(Qt::WA_Hover);
        view->viewport()->setProperty("_themeBridgeHover", true);
    }
    if (auto view = qobject_cast<QAbstractItemView *>(w))
        view->viewport()->installEventFilter(this);
#if QT_VERSION < QT_VERSION_CHECK(6, 0, 0)
    // 运行中替换视口时，表格本身不再触发 polish。
    if (auto table = qobject_cast<QTableView *>(w->parentWidget()); table && table->viewport() == w)
        w->installEventFilter(this);
#endif
    if (qobject_cast<QTabBar *>(w))
        w->installEventFilter(this);
    // QMdiArea normally uses the Dark brush as its desktop. Keep explicit
    // brushes (including textures) and any later application overrides intact.
    if (auto area = qobject_cast<QMdiArea *>(w); area && !area->testAttribute(Qt::WA_SetPalette)
        && !area->testAttribute(Qt::WA_StyleSheetTarget) && area->background() == area->palette().dark()
        && !area->property("_themeBridgeOriginalWorkspace").isValid()) {
        area->setProperty("_themeBridgeOriginalWorkspace", area->background());
        const auto sync = [this, area] {
            auto prior = area->property("_themeBridgeWorkspace");
            if (prior.isValid() && area->background() != prior.value<QBrush>()) return;
            const QBrush brush(colors().workspace);
            area->setProperty("_themeBridgeWorkspace", brush);
            area->setBackground(brush);
        };
        sync();
        connect(&desktop, &ThemeBridgeTheme::changed, area, sync);
    }
    // A view may be polished while the form is still being constructed,
    // before its model and sibling panes have been attached.
    if (qobject_cast<QAbstractItemView *>(w) || qobject_cast<QScrollArea *>(w))
        w->installEventFilter(this);
    if (auto stack = ThemeBridgeExtension::pageStack(w)) {
        auto host = w->parentWidget();
        host->setProperty("_themeBridgePageBar", true);
        host->installEventFilter(this);
        // Repaint both buttons on keyboard page changes, without changing
        // the button group's checked state or connecting any page actions.
        pageUpdates.insert(w, connect(stack, &QStackedWidget::currentChanged, w, [w](int) { w->update(); }));
        connect(w, &QObject::destroyed, this, [this, w] { pageUpdates.remove(w); });
    }
    if (ThemeBridgeExtension::fieldButton(w) && ThemeBridgeExtension::symbols(w->parentWidget())) {
        auto button = static_cast<QToolButton *>(w);
        if (button->defaultAction()) {
            updateFieldIcon(button, colors());
            connect(&desktop, &ThemeBridgeTheme::changed, button,
                    [this, button] { updateFieldIcon(button, colors()); });
        }
    }
    if (qobject_cast<QPushButton *>(w) || qobject_cast<QToolButton *>(w))
        w->installEventFilter(this);
    if (auto button = qobject_cast<QPushButton *>(w)) {
        const auto sync = [this, button] {
            auto current = dynamic_cast<ButtonShadow *>(button->graphicsEffect());
            const bool cast = colors().lighting.contains("outerShadow") && !compactControl(button);
            if (!cast && current)
                button->setGraphicsEffect(nullptr);
            else if (current)
                current->refresh();
            else if (cast && !button->graphicsEffect())
                button->setGraphicsEffect(new ButtonShadow(button, &desktop));
        };
        sync();
        connect(&desktop, &ThemeBridgeTheme::changed, button, sync);
    }
    if (auto box = qobject_cast<QCheckBox *>(w); box && box->property("themeBridgeSwitch").toBool()) {
        box->installEventFilter(this);
        connect(box, &QCheckBox::toggled, this, [this, box](bool on) { fade(box, on, colors().switchTransition); });
    }
}

void ThemeBridgeBase::restoreSurface(QWidget *w)
{
    if (auto saved = w->property("_themeBridgePalette"); saved.isValid()) {
        listShadow(w, false, 0);
        disconnect(&desktop, nullptr, w, nullptr);
        if (auto edge = w->findChild<QWidget *>(QStringLiteral("_themeBridgeEdgeTrim"), Qt::FindDirectChildrenOnly)) {
            w->removeEventFilter(edge);
            edge->hide();
            edge->setObjectName(QString());
            edge->deleteLater();
        }
        if (auto view = qobject_cast<QAbstractItemView *>(w); view && view->viewport()->property("_themeBridgeFill").toBool()) {
            view->viewport()->setAutoFillBackground(false);
            view->viewport()->setProperty("_themeBridgeFill", {});
        }
        if (w->property("_themeBridgeRowFocus").toBool()) {
            static_cast<QTreeView *>(w)->setAllColumnsShowFocus(false);
            w->setProperty("_themeBridgeRowFocus", {});
        }
        if (auto fill = w->property("_themeBridgeSidebarPane"); fill.isValid()) {
            w->setAutoFillBackground(fill.toBool());
            w->setProperty("_themeBridgeSidebarPane", {});
        }
        if (auto managed = w->property("_themeBridgeSelection"); managed.isValid())
            saved = editorOverrides(w->palette(), managed.value<QPalette>());
        for (auto key : {"_themeBridgeNavigation", "_themeBridgePanel", "_themeBridgePalette", "_themeBridgeSelection"})
            w->setProperty(key, {});
        w->setPalette(saved.value<QPalette>());
    }
}

void ThemeBridgeBase::unpolish(QWidget *w)
{
    if (mouseFocus == w) mouseFocus.clear();
    if (keyboardView == w) keyboardView.clear();
    if (externalFocus(w))
        focusFrame->setWidget(nullptr);
    if (auto nav = WidgetNavigation::lookup(w)) nav->restore();
    restoreSurface(w);
    w->setProperty("_themeBridgePageBar", {});
    if (auto view = qobject_cast<QAbstractItemView *>(w))
        view->viewport()->removeEventFilter(this);
    if (auto view = qobject_cast<QAbstractItemView *>(w); view && view->viewport()->property("_themeBridgeHover").toBool()) {
        view->viewport()->setAttribute(Qt::WA_Hover, false);
        view->viewport()->setProperty("_themeBridgeHover", {});
    }
    if (auto area = qobject_cast<QMdiArea *>(w); area && area->property("_themeBridgeOriginalWorkspace").isValid()) {
        if (area->background() == area->property("_themeBridgeWorkspace").value<QBrush>())
            area->setBackground(area->property("_themeBridgeOriginalWorkspace").value<QBrush>());
        area->setProperty("_themeBridgeWorkspace", {});
        area->setProperty("_themeBridgeOriginalWorkspace", {});
    }
    if (auto connection = pageUpdates.take(w)) disconnect(connection);
    disconnect(&desktop, nullptr, w, nullptr);
    if (dynamic_cast<ButtonShadow *>(w->graphicsEffect()))
        w->setGraphicsEffect(nullptr);
    w->removeEventFilter(this);
    if (ThemeBridgeExtension::fieldButton(w) && ThemeBridgeExtension::symbols(w->parentWidget())) {
        auto button = static_cast<QToolButton *>(w);
        if (button->defaultAction())
            button->setIcon(button->defaultAction()->icon());
    }
    if (auto box = qobject_cast<QCheckBox *>(w); box && box->property("themeBridgeSwitch").toBool())
        disconnect(box, &QCheckBox::toggled, this, nullptr);
    QProxyStyle::unpolish(w);
}

int ThemeBridgeBase::styleHint(StyleHint hint, const QStyleOption *o, const QWidget *w, QStyleHintReturn *data) const
{
    switch (hint) {
    case SH_Table_GridLineColor:
        if (managedGrid(qobject_cast<const QTableView *>(w), this)) return colors().border.rgba();
        break;
    case SH_ComboBox_Popup:
        // 原生列表弹层在字段下方展开，底部空间不足时由 Qt 改向上方。
        // 保留选择器自己的模型、委托、键盘输入和屏幕边界处理。
        if (WidgetNavigation::controlPaint(w)) return false;
        break;
    case SH_FormLayoutWrapPolicy: return QFormLayout::WrapLongRows;
    case SH_FormLayoutFieldGrowthPolicy: return QFormLayout::AllNonFixedFieldsGrow;
    case SH_FormLayoutFormAlignment: return Qt::AlignLeading | Qt::AlignTop;
    case SH_FormLayoutLabelAlignment: return Qt::AlignLeading | Qt::AlignVCenter;
    case SH_DialogButtonLayout: return QDialogButtonBox::GnomeLayout;
    default: break;
    }
    // 系统焦点框的矩形遮罩会裁掉开关上下两侧的圆弧。
    if (hint == SH_FocusFrame_Mask && focusFrame && w == focusFrame)
        return 0;
    if (hint == SH_Menu_Mask && o && qobject_cast<const QMenu *>(w)
        && !w->testAttribute(Qt::WA_StyleSheetTarget)) {
        if (auto mask = qstyleoption_cast<QStyleHintReturnMask *>(data)) {
            QPainterPath path;
            path.addRoundedRect(QRectF(o->rect), colors().cardRadius, colors().cardRadius);
            mask->region = QRegion(path.toFillPolygon().toPolygon());
        }
        return 1;
    }
    if (hint == SH_Widget_Animation_Duration)
        return colors().duration;
    if (hint == SH_Widget_Animate)
        return colors().duration != 0;
    return QProxyStyle::styleHint(hint, o, w, data);
}

bool ThemeBridgeBase::compactControl(const QWidget *w)
{
    if (const auto button = qobject_cast<const QAbstractButton *>(w); button && button->group())
        return true;
    for (; w && !w->isWindow(); w = w->parentWidget())
        if (qobject_cast<const QToolBar *>(w) || qobject_cast<const QAbstractItemView *>(w))
            return true;
    return false;
}

bool ThemeBridgeBase::pressed(const QStyleOption *o, const QWidget *w) const
{
    if (!(o->state & State_Enabled)) return false;
    if (o->state & State_Sunken) return true;
    if (const auto view = qobject_cast<const QAbstractItemView *>(w))
        w = view->viewport();
    return w && pressedWidget == w && o->rect.contains(pressedPoint);
}

bool ThemeBridgeBase::itemFocusVisible(const QWidget *view) const
{
    if (view == mouseFocus)
        return buttonFocus.window() && buttonFocus.window() == view->window()->windowHandle();
    return view == keyboardView || view->testAttribute(Qt::WA_KeyboardFocusChange);
}

bool ThemeBridgeBase::buttonFocusVisible(const QStyleOption *option, const QWidget *widget) const
{
    if (!(option->state & State_HasFocus)) return false;
    // Qt 5 在鼠标重新选中按钮后仍可能报告键盘焦点，Qt 6 会立即清除。
    if (widget && widget == mouseFocus)
        return buttonFocus.window() && buttonFocus.window() == widget->window()->windowHandle();
    return option->state & State_KeyboardFocusChange;
}

bool ThemeBridgeBase::eventFilter(QObject *obj, QEvent *event)
{
#if QT_VERSION < QT_VERSION_CHECK(6, 0, 0)
    if (event->type() == QEvent::Paint) {
        auto table = qobject_cast<QTableView *>(obj->parent());
        if (table && obj == table->viewport() && table->viewport()->devicePixelRatioF() > 1
            && managedGrid(table, this))
            paintGridBands(table, static_cast<QPaintEvent *>(event)->rect(), colors().border);
    }
#endif
    // Qt 6 混合应用可能在样式初始化后才把父级色板传给编辑区。
    if (event->type() == QEvent::PaletteChange && obj->property("_themeBridgeSelection").isValid())
        adaptSurfaces(static_cast<QWidget *>(obj), colors(), Surface::Selection);
    if (event->type() == QEvent::Paint && colors().layered && obj->property("_themeBridgePageBar").toBool()) {
        auto host = static_cast<QWidget *>(obj);
        if (auto strip = ThemeBridgeExtension::pageBar(host)) {
            QPainter painter(host);
            painter.fillRect(strip->geometry(), colors().bar);
        }
    }
    const bool click = event->type() == QEvent::MouseButtonPress
        && static_cast<QMouseEvent *>(event)->button() == Qt::LeftButton;
    // Qt 的项目委托会给鼠标选中的项目补上键盘标志。侦听实际视图和
    // 视口的输入，只在最近一次键盘导航的提示期内保留鼠标焦点线。
    if (colors().nativeControls && (event->type() == QEvent::FocusIn || click
        || event->type() == QEvent::KeyPress)) {
        auto view = qobject_cast<QAbstractItemView *>(obj);
        if (!view && click) {
            view = qobject_cast<QAbstractItemView *>(obj->parent());
            if (view && obj != view->viewport()) view = nullptr;
        }
        if (view) {
            const auto reason = event->type() == QEvent::FocusIn
                ? static_cast<QFocusEvent *>(event)->reason() : Qt::OtherFocusReason;
            if (click || reason == Qt::MouseFocusReason) {
                mouseFocus = view;
                keyboardView.clear();
            } else if (reason == Qt::TabFocusReason || reason == Qt::BacktabFocusReason
                       || reason == Qt::ShortcutFocusReason || event->type() == QEvent::KeyPress) {
                mouseFocus.clear();
                keyboardView = view;
                buttonFocus.navigate(view->window()->windowHandle());
                view->viewport()->update();
            }
            // 视口会裁剪卡片边线。让焦点框覆盖边线，避免两条黑白线叠成粗边。
            if (colors().nativeControls && colors().highContrast && ThemeBridgeExtension::cardList(view)
                && !view->viewport()->autoFillBackground() && !view->isWindow()) {
                if (itemFocusVisible(view)) {
                    if (!focusFrame)
                        focusFrame = new QFocusFrame(view->parentWidget());
                    focusFrame->setWidget(view);
                    focusFrame->raise();
                } else if (externalFocus(view)) {
                    focusFrame->setWidget(nullptr);
                }
            }
        }
    }
    if (event->type() == QEvent::FocusIn || click) {
        auto *button = qobject_cast<QAbstractButton *>(obj);
        const auto *action = qobject_cast<QPushButton *>(button);
        const auto *box = qobject_cast<QCheckBox *>(button);
        const auto reason = click ? Qt::MouseFocusReason : static_cast<QFocusEvent *>(event)->reason();
        // 点击后原控件变为禁用时，Qt 也会以 Tab 为由转移焦点。
        const bool tab = button && (reason == Qt::TabFocusReason || reason == Qt::BacktabFocusReason)
            && button->window()->testAttribute(Qt::WA_KeyboardFocusChange);
        if (action) {
            mouseFocus = reason == Qt::MouseFocusReason && button->hasFocus() ? button : nullptr;
            if (tab) buttonFocus.navigate(button->window()->windowHandle());
        }

        // QWidget 会裁剪边界外的绘制。主按钮和开关仍由 QFocusFrame 绘制外圈。
        const bool useFrame = (action && action->isDefault())
            || (box && !box->isTristate() && box->property("themeBridgeSwitch").toBool());
        if (useFrame && colors().nativeControls && !button->isWindow()) {
            if (tab || reason == Qt::ShortcutFocusReason || (mouseFocus == button
                && buttonFocus.window() && buttonFocus.window() == button->window()->windowHandle())) {
                if (!focusFrame)
                    focusFrame = new QFocusFrame(button->parentWidget());
                focusFrame->setWidget(button);
            } else if (externalFocus(button)) {
                focusFrame->setWidget(nullptr);
            }
        }
    } else if (event->type() == QEvent::FocusOut) {
        if (mouseFocus == obj) mouseFocus.clear();
        if (keyboardView == obj) keyboardView.clear();
        if (focusFrame && focusFrame->widget() == obj) focusFrame->setWidget(nullptr);
    }
    // 列表和部分 QTabBar 不会传 State_Sunken。保留命中位置，
    // 让按下与松开在选中项不变时也能触发重绘。
    if (event->type() == QEvent::MouseButtonPress || event->type() == QEvent::MouseButtonDblClick) {
        auto mouse = static_cast<QMouseEvent *>(event);
        auto widget = qobject_cast<QWidget *>(obj);
        if (widget && mouse->button() == Qt::LeftButton && colors().nativeControls
            && (qobject_cast<QTabBar *>(widget) || qobject_cast<QAbstractItemView *>(widget->parentWidget()))) {
            pressedWidget = widget;
            pressedPoint = mouse->pos();
            widget->update();
        }
    } else if (pressedWidget == obj && (event->type() == QEvent::MouseButtonRelease
               || event->type() == QEvent::Hide || event->type() == QEvent::UngrabMouse
               || event->type() == QEvent::Leave)) {
        pressedWidget->update();
        pressedWidget.clear();
    }
    if (event->type() == QEvent::Show || event->type() == QEvent::ParentChange) {
        if (auto area = qobject_cast<QAbstractScrollArea *>(obj)) {
            if (event->type() == QEvent::ParentChange)
                restoreSurface(area);
            else {
                WidgetNavigation::install(area);
                if (area->property("_themeBridgePalette").isValid())
                    return QProxyStyle::eventFilter(obj, event);
                polishSurface(area, true);
                if (ThemeBridgeExtension::navigation(area)) {
                    auto view = static_cast<QAbstractItemView *>(area);
                    view->doItemsLayout();
                    view->updateGeometry();
                }
            }
        }
    }
    if (event->type() == QEvent::Enter || event->type() == QEvent::Leave)
        if (auto w = qobject_cast<QAbstractButton *>(obj); w && w->isEnabled() && !qobject_cast<QCheckBox *>(w)) {
            const auto push = qobject_cast<QPushButton *>(w);
            const bool ordinary = push && !push->isDefault() && !push->isFlat() && !push->isCheckable()
                && !push->text().isEmpty() && !push->menu() && !compactControl(w)
                && !ThemeBridgeExtension::pageStack(w) && w->palette().button().color() == colors().button;
            fade(w, event->type() == QEvent::Enter, ordinary ? colors().buttonTransition : colors().duration);
        }
    return QProxyStyle::eventFilter(obj, event);
}

QColor ThemeBridgeBase::buttonFill(const QWidget *w, QColor normal, QColor hover, bool hovered) const
{
    if (const auto a = transition(w); colors().duration && a) {
        const qreal t = a->currentValue().toReal();
        if (normal.alpha() == 0) {
            hover.setAlphaF(t * hover.alphaF());
            return hover;
        }
        auto blend = [t](int x, int y) { return qRound(x * (1 - t) + y * t); };
        return QColor(blend(normal.red(), hover.red()), blend(normal.green(), hover.green()),
                      blend(normal.blue(), hover.blue()), blend(normal.alpha(), hover.alpha()));
    }
    return hovered ? hover : normal;
}

qreal ThemeBridgeBase::switchPosition(const QWidget *w, bool checked) const
{
    if (const auto a = transition(w); colors().switchTransition && a)
        return a->currentValue().toReal();
    return checked;
}
