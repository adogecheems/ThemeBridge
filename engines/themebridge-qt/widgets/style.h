// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "complex.h"
#include "../common/lighting.h"
#include "../common/navigationglyphs.h"
#include "extensions.h"
#include "navigation.h"
#include <QStackedWidget>
#include <QButtonGroup>
#include <QHeaderView>
#include <QCalendarWidget>
#include <QTreeView>
#include <QTableView>
#include <QStatusBar>
#include <QDialogButtonBox>
#include <QFileSystemModel>
#include <QAbstractProxyModel>
#include <QToolBar>
#include <QRadioButton>
#include "symbols.h"
#include <QApplication>
#include <QMenuBar>
#include <QMdiSubWindow>
#include <QAbstractItemView>
#include <QAbstractSpinBox>
#include <QCheckBox>
#include <cmath>
#include <QComboBox>
#include <QLineEdit>
#include <QListView>
#include <QProgressBar>
#include <QPainter>
#include <QPainterPath>
#include <QScrollArea>
#include <QStyleOption>
#include <QTabBar>
#include <QTabWidget>

namespace Visual = ThemeBridgeVisual;

class ThemeBridgeStyle final : public ComplexStyle
{
    static bool dataRows(const QWidget *w)
    {
        // 保留整格编辑器和日历的网格尺寸。按行选取的表格允许应用自行开关网格线。
        if (!ThemeBridgeExtension::table(w)) return false;
        auto grid = qobject_cast<const QTableView *>(w);
        return !grid || !grid->showGrid() || grid->selectionBehavior() == QAbstractItemView::SelectRows;
    }

    static bool keyboardFocus(const QStyleOption *o)
    {
        return (o->state & State_HasFocus) && (o->state & State_KeyboardFocusChange);
    }

    static QRect flatTab(const QStyleOptionTab &tab)
    {
        switch (tab.shape) {
        case QTabBar::RoundedWest: case QTabBar::TriangularWest:
        case QTabBar::RoundedEast: case QTabBar::TriangularEast:
            return tab.rect.adjusted(0, 8, 0, 0);
        default:
            return visualRect(tab.direction, tab.rect, tab.rect.adjusted(8, 0, 0, 0));
        }
    }

    static void surface(QPainter *p, QRectF r, qreal radius, const QColor &fill,
                        const QColor &line = Qt::transparent, qreal stroke = 0)
    {
        if (stroke)
            r.adjust(stroke / 2, stroke / 2, -stroke / 2, -stroke / 2);
        if (!r.isValid())
            return;
        radius = qMin(radius, qMin(r.width(), r.height()) / 2);
        p->save();
        p->setRenderHint(QPainter::Antialiasing);
        p->setPen(stroke ? QPen(line, stroke) : QPen(Qt::NoPen));
        p->setBrush(fill);
        p->drawRoundedRect(r, radius, radius);
        p->restore();
    }

    void paintButton(const QStyleOptionButton &b, QPainter *p, const QWidget *w,
                     bool label) const
    {
        const auto &c = colors();
        const bool enabled = b.state & State_Enabled;
        const auto paint = WidgetNavigation::controlPaint(w);
        const bool primary = b.features & QStyleOptionButton::DefaultButton;
        const bool checked = b.state & State_On;
        const bool down = enabled && (b.state & State_Sunken);
        const bool hover = enabled && (b.state & State_MouseOver);
        const bool flat = b.features & QStyleOptionButton::Flat;
        const auto *button = qobject_cast<const QAbstractButton *>(w);
        const bool toggle = c.layered && button && (button->isCheckable() || ThemeBridgeExtension::pageStack(w));
        const bool compact = compactControl(w);
        const int radius = paint ? paint->radius : (compact ? c.compactRadius : c.radius);
        QColor bg = b.palette.button().color(), fg = b.palette.buttonText().color();
        bool gradient = false;
        if (paint && !flat && !toggle) {
            bg = paint->background(primary, hover, down);
            fg = primary ? paint->onAccent : paint->text;
            gradient = !primary && enabled && !compact && !b.text.isEmpty()
                    && !(button && button->isCheckable()) && !(b.features & QStyleOptionButton::HasMenu)
                    && c.lighting.contains("gradient") && !ThemeBridgeExtension::pageStack(w);
        } else if (primary) {
            bg = !enabled && !c.highContrast ? c.accent
                : down ? c.primaryPressed : buttonFill(w, c.primary, c.primaryHover, hover);
            fg = c.accentText;
        } else if (checked || toggle) {
            const auto &states = flat ? c.navigation : c.toggles;
            const auto idle = checked ? states.selected : flat ? QColor(Qt::transparent) : bg;
            bg = down ? states.fill(checked, hover, true)
                      : buttonFill(w, idle, states.fill(checked, true, false), hover);
            if (checked) fg = c.controlSelectedText;
        } else {
            const bool ordinary = enabled && !flat && !compact && !b.text.isEmpty()
                               && !(button && button->isCheckable()) && !(b.features & QStyleOptionButton::HasMenu)
                               && bg == c.button;
            if (ordinary) {
                bg = down ? c.pushButtonPressed : buttonFill(w, c.pushButton, c.pushButtonHover, hover);
                gradient = c.lighting.contains("gradient") && !ThemeBridgeExtension::pageStack(w);
            } else
                bg = down ? (flat ? c.pressed : c.buttonPressed)
                          : buttonFill(w, flat ? QColor(Qt::transparent) : bg, flat ? c.hover : c.buttonHover, hover);
            if (down || hover) fg = c.text;
            if (!enabled) fg = b.palette.color(QPalette::Active, QPalette::ButtonText);
        }

        if (!paint && !primary && !checked && fg == c.text)
            fg = c.controlText;

        // 禁用按钮的文字和底色要作为整体淡出，避免底色透过文字。
        QPixmap layer;
        QPainter group;
        auto *target = p;
        if (!enabled && label && c.nativeControls && !b.rect.isEmpty()) {
            const auto scale = p->device()->devicePixelRatioF();
            layer = QPixmap(b.rect.size() * scale);
            layer.setDevicePixelRatio(scale);
            layer.fill(Qt::transparent);
            group.begin(&layer);
            group.translate(-b.rect.topLeft());
            group.setFont(p->font());
            p = &group;
        }
        target->save();
        if (!enabled)
            target->setOpacity(target->opacity() * (c.highContrast ? 0.4 : 0.5));
        const int outline = paint ? (paint->stroke > 1 ? paint->stroke : 0) : int(c.highContrast);
        surface(p, b.rect, radius, bg, paint ? paint->border : c.text, flat ? 0 : outline);
        if (gradient)
            ControlLighting::gradient(p, b.rect, radius, c.lighting, hover, down);
        if (buttonFocusVisible(&b, w) && !externalFocus(w)) {
            const int inset = c.nativeControls && !primary ? 0 : 2;
            surface(p, b.rect.adjusted(inset, inset, -inset, -inset), radius - inset,
                    Qt::transparent, primary || (checked && c.highContrast) ? fg : c.focus, Visual::focusWidth);
        }
        if (label) {
            QStyleOptionButton copy(b);
            copy.palette.setColor(QPalette::ButtonText, fg);
            if (b.features & QStyleOptionButton::HasMenu) {
                QStyleOption arrow(b);
                const auto pad = b.rect.adjusted(8, 0, -8, 0);
                arrow.rect = alignedRect(b.direction, Qt::AlignRight | Qt::AlignVCenter,
                                         QSize(10, 10), pad);
                arrow.palette.setColor(QPalette::ButtonText, fg);
                ComplexStyle::drawPrimitive(PE_IndicatorArrowDown, &arrow, p, w);
                copy.features &= ~QStyleOptionButton::HasMenu;
                copy.rect = visualRect(b.direction, b.rect, b.rect.adjusted(0, 0, -16, 0));
            }
            auto font = p->font();
            const bool formAction = paint && !flat && !toggle;
            if (formAction)
                font.setWeight(WidgetNavigation::formWeight());
            else if (!flat && font.weight() < QFont::DemiBold && b.rect.height() >= c.compactHeight)
                font.setWeight(QFont::DemiBold);
            p->setFont(font);
            if (c.nativeControls && !copy.icon.isNull() && !copy.text.isEmpty()) {
                const int flags = Qt::TextShowMnemonic | (styleHint(SH_UnderlineShortcut, &copy, w)
                                                        ? 0 : Qt::TextHideMnemonic);
                const int gap = Visual::buttonSpacing;
                const int width = copy.iconSize.width() + gap + p->fontMetrics().size(flags, copy.text).width();
                const auto row = alignedRect(copy.direction, Qt::AlignCenter,
                    QSize(qMin(width, copy.rect.width()), copy.rect.height()), copy.rect);
                const auto icon = alignedRect(copy.direction, Qt::AlignLeading | Qt::AlignVCenter, copy.iconSize, row);
                copy.icon.paint(p, icon, Qt::AlignCenter, QIcon::Normal, checked ? QIcon::On : QIcon::Off);
                const auto caption = visualRect(copy.direction, row, row.adjusted(icon.width() + gap, 0, 0, 0));
                p->setPen(fg);
                p->drawText(caption, flags | Qt::AlignCenter, copy.text);
            } else if (!formAction || !copy.icon.isNull() || b.features.testFlag(QStyleOptionButton::HasMenu)
                       || (button && button->isCheckable())
                       || !WidgetNavigation::drawFormLabel(p, w, copy.text, subElementRect(SE_PushButtonContents, &copy, w),
                                                           copy.direction, Qt::AlignCenter, fg)) {
                ComplexStyle::drawControl(CE_PushButtonLabel, &copy, p, w);
            }
        }
        if (group.isActive()) {
            group.end();
            target->drawPixmap(b.rect.topLeft(), layer);
        }
        target->restore();
    }

    static QRect navigationRow(const QStyleOptionViewItem &item, const QWidget *w, bool *clipped = nullptr)
    {
        const auto *view = static_cast<const QAbstractItemView *>(w);
        // 有边框的视口已经留出空隙，嵌套树的缩进只移动内容。
        const int margin = qMax(0, Visual::navigationInset - view->frameWidth());
        QRect row = item.rect;
        if (qobject_cast<const QTreeView *>(w)) {
            row.setLeft(0);
            row.setRight(view->viewport()->width() - 1);
        }
        // 分组标题可能比外层视口更宽。横向不能滚动时，选区和图文都以可见栏宽为准。
        if (w->property("_themeBridgeNavigation").toInt() == 2) {
            for (auto parent = w->parentWidget(); parent; parent = parent->parentWidget()) {
                auto panel = qobject_cast<QScrollArea *>(parent);
                if (!panel) continue;
                if (panel->horizontalScrollBarPolicy() == Qt::ScrollBarAlwaysOff
                    && panel->viewport()->isAncestorOf(view)) {
                    const int offset = view->viewport()->mapTo(panel->viewport(), QPoint()).x();
                    const int width = row.width();
                    row.setLeft(qMax(row.left(), -offset));
                    row.setRight(qMin(row.right(), panel->viewport()->width() - offset - 1));
                    if (clipped) *clipped = row.width() < width;
                }
                break;
            }
        }
        return row.adjusted(margin, 0, -margin, -Visual::navigationGap);
    }

    void paintNavigation(const QStyleOptionViewItem &item, QPainter *p, const QWidget *w) const
    {
        const auto &c = colors();
        const bool selected = item.state & State_Selected;
        const bool hover = item.state & State_MouseOver;
        const bool focus = c.nativeControls ? (item.state & State_HasFocus) && itemFocusVisible(w)
                                            : keyboardFocus(&item);
        const bool down = pressed(&item, w);
        const auto row = c.nativeControls ? navigationRow(item, w) : item.rect.adjusted(3, 1, -3, -1);
        if (selected || hover || focus || down) {
            const QColor fill = c.navigation.fill(selected, hover, down);
            surface(p, row, c.compactRadius, fill);
            if (focus)
                surface(p, row, c.compactRadius, Qt::transparent, selected && c.highContrast ? c.accentText : c.focus, Visual::focusWidth);
        }
        QStyleOptionViewItem copy(item);
        // 大图标由应用提供，保留原色。仅将小型命令图标及 symbolic 图标适配为状态前景。
        if (ThemeBridgeExtension::symbols(w))
            ThemeBridgeSymbols::adapt(copy, p, c, item.decorationSize.width() <= Visual::iconSize);
        if (!c.nativeControls) copy.rect.adjust(9, 0, -9, 0);
        copy.state &= ~(State_HasFocus | State_Selected | State_MouseOver);
        copy.backgroundBrush = QBrush();
        if (selected)
            copy.palette.setColor(QPalette::Text, c.controlSelectedText);
        else if (copy.palette.text().color() == c.text)
            copy.palette.setColor(QPalette::Text, c.controlText);
        ComplexStyle::drawControl(CE_ItemViewItem, &copy, p, w);
    }

    static bool isSwitch(const QWidget *w)
    {
        auto box = qobject_cast<const QCheckBox *>(w);
        return box && !box->isTristate() && box->property("themeBridgeSwitch").toBool();
    }

    void paintSwitch(const QStyleOption *o, QPainter *p, const QWidget *w) const
    {
        const auto &c = colors();
        const bool on = o->state & State_On;
        const bool enabled = o->state & State_Enabled;
        const bool hover = enabled && (o->state & State_MouseOver);
        const bool down = enabled && (o->state & State_Sunken);
        const auto track = QRectF(alignedRect(o->direction, Qt::AlignCenter,
                                               QSize(c.switchWidth, c.switchHeight), o->rect));
        const qreal pos = switchPosition(w, on);
        const qreal inset = (c.switchHeight - c.indicatorSize) / 2.;
        const qreal x = (o->direction == Qt::RightToLeft ? 1 - pos : pos) * (track.width() - track.height());
        const QRectF knob(track.left() + inset + x, track.top() + inset, c.indicatorSize, c.indicatorSize);
        const QColor active = c.highContrast ? c.primary : down ? c.accentPressed : hover ? c.accentHover : c.accent;
        const QColor idle = down ? c.troughPressed : hover ? c.troughHover : c.trough;
        p->save();
        p->setRenderHint(QPainter::Antialiasing);
        if (!enabled)
            p->setOpacity(p->opacity() * (c.highContrast ? 0.4 : 0.5));
        p->save();
        if (!enabled)
            clipTrack(p, track, knob);
        surface(p, track, c.switchHeight/2, on ? active : idle, c.text, c.highContrast ? 1 : 0);
        p->restore();
        drawKnob(p, knob, on || hover || down ? c.accentText : c.knob, enabled && !c.highContrast);
        if (keyboardFocus(o) && !externalFocus(w))
            surface(p, track.adjusted(1, 1, -1, -1), c.switchHeight/2 - 1,
                    Qt::transparent, on ? c.accentText : c.focus, Visual::focusWidth);
        p->restore();
    }

    void paintIndicator(const QStyleOption *o, QPainter *p, bool radio, const QWidget *w) const
    {
        const auto &c = colors();
        const bool filled = o->state & (State_On | State_NoChange);
        const bool enabled = o->state & State_Enabled;
        const bool hover = enabled && (o->state & State_MouseOver);
        const int size = qMin(c.indicatorSize, qMin(o->rect.width(), o->rect.height()));
        const QRectF r(alignedRect(o->direction, Qt::AlignCenter, QSize(size, size), o->rect));
        p->save();
        if (!enabled)
            p->setOpacity(p->opacity() * 0.48);
        const bool down = enabled && (o->state & State_Sunken);
        const auto paint = WidgetNavigation::controlPaint(w);
        const auto mark = paint ? paint->onAccent : c.accentText;
        const auto bg = filled ? (c.highContrast ? (paint ? paint->accent : c.primary) : c.accent)
                              : down ? c.choicePressed : QColor(Qt::transparent);
        const qreal radius = paint ? size * qreal(Visual::formCheckRadius) / Visual::indicatorSize : size * 0.30;
        const int stroke = paint ? Visual::formChoiceStroke : 2;
        surface(p, r, radio ? size / 2.0 : radius, bg,
                hover ? c.choiceHover : paint ? paint->border : c.choiceBorder,
                filled || (down && !c.highContrast) ? 0 : stroke);
        if (filled) {
            p->setRenderHint(QPainter::Antialiasing);
            p->translate(r.topLeft());
            constexpr double side = Visual::formMarkSize;
            p->scale(size / side, size / side);
            p->setPen(QPen(mark, Visual::formMarkStroke, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
            if (radio) {
                p->setPen(Qt::NoPen);
                p->setBrush(mark);
                const auto dot = paint ? Visual::formRadioDot / 2.0 : 4.5;
                p->drawEllipse(QPointF(side / 2, side / 2), dot, dot);
            } else if (o->state & State_NoChange) {
                p->drawLine(Visual::formDash[0], Visual::formDash[1]);
            } else {
                p->drawPolyline(Visual::formTick, 3);
            }
        }
        p->restore();
    }

    // A transparent list viewport lets the frame paint the entire card.
    // Opaque viewports still need room to clear the rounded corners.
    static bool flushList(const QWidget *w)
    {
        return ThemeBridgeExtension::cardList(w)
            && !static_cast<const QListView *>(w)->viewport()->autoFillBackground();
    }

    // 只有整行占满卡片时才可借用外框。滚动、分行及自绘视口仍在项目内绘制。
    bool cardFocus(const QAbstractItemView *view) const
    {
        return colors().nativeControls && colors().highContrast && externalFocus(view)
            && ThemeBridgeExtension::singleCardRow(view) && view->currentIndex().isValid()
            && view->visualRect(view->currentIndex()) == view->viewport()->rect();
    }

#ifdef THEMEBRIDGE_NAVIGATION_PANGO
    // 样式委托另加焦点留白。普通卡片按视口边框和主题内容边距求正文起点，
    // 换行、图标、编辑中、文字裁切或模型自定字体时交还原有委托。
    bool cardLabel(QPainter *p, const QStyleOptionViewItem &item, const QWidget *w) const
    {
        if (!colors().nativeControls || !flushList(w) || !item.index.isValid()
            || !(item.state & State_Enabled)
            || !(item.features & QStyleOptionViewItem::HasDisplay)
            || (item.features & (QStyleOptionViewItem::HasDecoration | QStyleOptionViewItem::HasCheckIndicator))
            || item.displayAlignment != (Qt::AlignLeading | Qt::AlignVCenter)
            || item.index.data(Qt::FontRole).isValid() || w->testAttribute(Qt::WA_SetFont)
            || !ThemeBridgeGlyphs::inheritedRow(item.font, item.text)) return false;
        const auto view = static_cast<const QListView *>(w);
        const auto bounds = view->viewport()->geometry();
        const int left = qMax(0, Visual::buttonPadding - bounds.left());
        const int right = qMax(0, Visual::buttonPadding - (view->width() - bounds.right() - 1));
        const auto rect = item.rect.adjusted(left, 0, -right, 0);
        const auto line = ThemeBridgeGlyphs::shape(item.font, item.fontMetrics.fontDpi(), item.text, false);
        if (!line.layout || line.width > rect.width() || line.height > rect.height()) return false;
        const auto role = item.state & State_Selected ? QPalette::HighlightedText : QPalette::Text;
        const auto ink = item.palette.color(item.state & State_Active ? QPalette::Active : QPalette::Inactive, role);
        auto image = ThemeBridgeGlyphs::raster(line, p->device()->devicePixelRatioF(), ink);
        if (image.isNull()) return false;
        auto frame = item;
        frame.text.clear();
        ComplexStyle::drawControl(CE_ItemViewItem, &frame, p, w);
        const auto box = alignedRect(item.direction, item.displayAlignment, QSize(line.width, line.height), rect);
        p->save();
        p->setClipRect(rect, Qt::IntersectClip);
        p->drawImage(box.topLeft(), image);
        p->restore();
        return true;
    }
#endif

    void paintCard(const QStyleOption *o, QPainter *p, const QWidget *w) const
    {
        const auto &c = colors();
        auto *view = static_cast<const QAbstractScrollArea *>(w);
        auto *scroll = qobject_cast<const QScrollArea *>(w);
        const auto fill = scroll && scroll->widget()
            ? scroll->widget()->palette().color(scroll->widget()->backgroundRole())
            : view->viewport()->palette().base().color();
        if (ThemeBridgeExtension::editor(w)) {
            const bool focused = o->state & State_HasFocus;
            surface(p, o->rect, c.radius, fill, focused ? c.fieldFocus : c.border, focused ? 2 : 1);
            return;
        }
        // The sidebar already contrasts with the window. Reserve the
        // outline for content cards, editors and high contrast navigation.
        const bool navigation = ThemeBridgeExtension::navigation(w);
        const auto bounds = flushList(w) ? o->rect : o->rect.adjusted(1, 1, -1, -1);
        if (c.nativeControls && c.highContrast && ThemeBridgeExtension::singleCardRow(w))
            return surface(p, bounds.adjusted(0, 1, 0, -1), c.cardRadius - 1, fill);
        const bool borderless = navigation || (flushList(w) && c.nativeControls);
        surface(p, bounds, c.cardRadius, fill, c.border, borderless && !c.highContrast ? 0 : 1);
    }

    static const QAbstractItemView *paintedTable(const QWidget *w, const QPainter *p)
    {
        // Some delegates draw through the application style without passing
        // the view. The painter still targets the view's actual viewport.
        if (ThemeBridgeExtension::table(w)) return static_cast<const QAbstractItemView *>(w);
        if (auto viewport = dynamic_cast<const QWidget *>(p->device())) {
            auto view = qobject_cast<QAbstractItemView *>(viewport->parentWidget());
            if (view && view->viewport() == viewport && ThemeBridgeExtension::table(view)) return view;
        }
        return nullptr;
    }

    void paintProgress(const QStyleOptionProgressBar &bar, QPainter *p, const QWidget *w) const
    {
        const auto &c = colors();
#if QT_VERSION < QT_VERSION_CHECK(6, 0, 0)
        const bool horizontal = bar.orientation == Qt::Horizontal;
#else
        const bool horizontal = bar.state & State_Horizontal;
#endif
        const bool busy = bar.maximum == 0 && bar.minimum == 0;
        const bool label = !busy && bar.textVisible && !bar.text.isEmpty();
        const auto size = bar.rect.size();
        const int breadth = horizontal ? size.height() : size.width();
        // Leave breathing room between a delegate's meter and the row
        // outline. A standalone labelled progress bar uses its full height.
        const bool compact = label && horizontal && breadth >= bar.fontMetrics.height()+6
            && paintedTable(w, p);
        const int thickness = label ? breadth - (compact ? 6 : 0) : qMin(breadth, 8);
        const QRectF track(alignedRect(bar.direction, Qt::AlignCenter,
                          horizontal ? QSize(size.width(), thickness) : QSize(thickness, size.height()), bar.rect));
        const qreal span = qreal(bar.maximum) - bar.minimum;
        const qreal fraction = span > 0 ? qBound(0.0, (qreal(bar.progress) - bar.minimum) / span, 1.0)
                                        : (bar.progress >= bar.maximum ? 1.0 : 0.0);
        QRectF portion = track;
        if (horizontal) {
            portion.setWidth(fraction * track.width());
            if ((bar.direction == Qt::RightToLeft) != bar.invertedAppearance)
                portion.moveRight(track.right());
        } else {
            portion.setHeight(fraction * track.height());
            if (!bar.invertedAppearance)
                portion.moveBottom(track.bottom());
        }
        p->save();
        if (!(bar.state & State_Enabled))
            p->setOpacity(p->opacity() * 0.55);
        p->setRenderHint(QPainter::Antialiasing);
        const int radius = qMin(c.radius, thickness / 2);
        QPainterPath shape;
        shape.addRoundedRect(track, radius, radius);
        p->fillPath(shape, c.track);
        p->setClipPath(shape, Qt::IntersectClip);
        if (busy) {
            // Keep Fusion's progress animation timer, constrained to our groove.
            QStyleOptionProgressBar copy(bar);
            copy.rect = track.toAlignedRect();
            ComplexStyle::drawControl(CE_ProgressBarContents, &copy, p, w);
            p->restore();
            return;
        }
        QPainterPath fill;
        if (portion.isValid()) {
            const auto curve = qMin(qreal(radius), qMin(portion.width(), portion.height()) / 2);
            fill.addRoundedRect(portion, curve, curve);
            p->fillPath(fill, label || c.highContrast ? c.primary : c.accent);
        }
        if (label) {
            const auto drawLabel = [&](QColor ink) {
                p->save();
                p->setPen(ink);
                p->translate(track.center());
                if (!horizontal)
                    p->rotate(bar.bottomToTop ? -90 : 90);
                auto area = horizontal ? track.size() : track.size().transposed();
                p->drawText(QRectF(-area.width()/2, -area.height()/2, area.width(), area.height()),
                            Qt::AlignCenter, bar.text);
                p->restore();
            };
            drawLabel(c.text);
            if (!fill.isEmpty()) {
                p->setClipPath(fill, Qt::IntersectClip);
                drawLabel(c.accentText);
            }
        }
        p->restore();
    }

    bool fileColors(const QWidget *w) const
    {
        const auto &c = colors();
        if (!c.nativeControls || c.layered || c.highContrast
            || qRound(c.rows.selected.alphaF() * 100) != Visual::selected) return false;
        auto view = qobject_cast<const QAbstractItemView *>(w);
        auto model = view ? view->model() : nullptr;
        while (auto proxy = qobject_cast<QAbstractProxyModel *>(model)) model = proxy->sourceModel();
        return qobject_cast<QFileSystemModel *>(model);
    }

    // 文件浏览区使用原生文件选择器的局部中性强调色。普通任务表保留系统
    // 强调色。表格的树缩进和单元格可能重复绘制，先合成一次不透明底色。
    QColor itemFill(const QWidget *w, bool selected, bool hover, bool down, bool table) const
    {
        const auto &c = colors();
        if (!c.nativeControls || c.layered || c.highContrast)
            return (table ? c.cells : c.rows).fill(selected, hover, down);
        if (!selected && hover && !down) {
            if (table) return c.cells.hover;
            if (!ThemeBridgeExtension::cardList(w)) return c.listHover;
        }
        auto tint = c.rows.fill(selected, hover, down);
        if (selected && fileColors(w)) {
            tint.setRgb(149, 149, 149, tint.alpha());
        }
        if (!table) return tint;
        const auto mix = [&](int base, int ink) {
            return qRound(base + (ink - base) * tint.alphaF());
        };
        return QColor(mix(c.browse.red(), tint.red()), mix(c.browse.green(), tint.green()),
                      mix(c.browse.blue(), tint.blue()));
    }

    void paintItem(const QStyleOptionViewItem &item, QPainter *p, const QWidget *w) const
    {
        const auto &c = colors();
        const bool selected = item.state & State_Selected;
        const bool hover = item.state & State_MouseOver;
        const bool alternate = item.features & QStyleOptionViewItem::Alternate;
        const bool down = c.nativeControls && pressed(&item, w);
        if (!selected && !hover && !down && (!alternate || item.backgroundBrush.style() != Qt::NoBrush))
            return ComplexStyle::drawPrimitive(PE_PanelItemViewItem, &item, p, w);
        const QColor idle = hover ? c.hover : item.palette.alternateBase().color();
        if (auto list = qobject_cast<const QListView *>(w)) {
            const QColor fill = selected || hover || down ? itemFill(w, selected, hover, down, false) : idle;
            if (!flushList(w))
                return surface(p, item.rect, c.radius, fill);
            p->save();
            p->setRenderHint(QPainter::Antialiasing);
            QPainterPath inner;
            const int innerRadius = qMax(0, c.cardRadius - list->frameWidth());
            inner.addRoundedRect(list->viewport()->rect(), innerRadius, innerRadius);
            p->setClipPath(inner, Qt::IntersectClip);
            surface(p, item.rect, c.nativeControls ? 0 : c.radius, fill);
            p->restore();
            return;
        }
        const QColor fill = selected || hover || down ? itemFill(w, selected, hover, down, true) : idle;
        if (ThemeBridgeExtension::table(w)) {
            // Paint a continuous selection across columns. Clip the rounded
            // ends at the viewport too, even with hidden or reordered columns.
            const auto view = static_cast<const QAbstractItemView *>(w);
            const QRect cell = item.rect;
            QRect row = cell;
            if (view->selectionBehavior() == QAbstractItemView::SelectRows) {
                row.setLeft(0);
                row.setRight(view->viewport()->width() - 1);
                if (auto tree = qobject_cast<const QTreeView *>(w)) {
                    const auto header = tree->header();
                    const int span = qMin(row.width(), header->length() - header->offset());
                    if (item.direction == Qt::RightToLeft) row.setLeft(row.right() - span + 1);
                    else row.setWidth(span);
                }
            }
            p->save();
            p->setClipRect(cell, Qt::IntersectClip);
            surface(p, row.adjusted(0, 1, 0, -1), c.compactRadius, fill);
            p->restore();
        } else {
            p->fillRect(item.rect, fill);
        }
    }

public:
    using ComplexStyle::ComplexStyle;

    void drawItemText(QPainter *p, const QRect &rect, int flags, const QPalette &palette,
                      bool enabled, const QString &text, QPalette::ColorRole role) const override
    {
        // 标签依实际背景叠色，保留应用指定的文字颜色以及调色板对外提供的角色。
        const auto &c = colors();
        if (enabled && role == QPalette::WindowText && c.controlText != c.text
            && palette.color(role) == c.text) {
            auto labels = palette;
            labels.setColor(role, c.controlText);
            ComplexStyle::drawItemText(p, rect, flags, labels, enabled, text, role);
            return;
        }
        ComplexStyle::drawItemText(p, rect, flags, palette, enabled, text, role);
    }

    int pixelMetric(PixelMetric metric, const QStyleOption *o = nullptr,
                    const QWidget *w = nullptr) const override
    {
        switch (metric) {
        case PM_FocusFrameHMargin: case PM_FocusFrameVMargin:
            // Qt 5 和 Qt 6 查询留白时可能省略控件，或传焦点框的目标控件。
            if (focusFrame && focusFrame->widget() && (!w || focusFrame == w || externalFocus(w)))
                return Visual::focusWidth + 1;
            return Visual::focusWidth;
        case PM_IndicatorHeight: case PM_IndicatorWidth:
            if (isSwitch(w))
                return metric == PM_IndicatorWidth ? colors().switchWidth : colors().switchHeight;
            return qobject_cast<const QAbstractItemView *>(w) ? 16 : colors().indicatorSize;
        case PM_ExclusiveIndicatorHeight: case PM_ExclusiveIndicatorWidth:
            return qobject_cast<const QAbstractItemView *>(w) ? 16 : colors().indicatorSize;
        case PM_CheckBoxLabelSpacing: case PM_RadioButtonLabelSpacing: return Visual::smallSpacing;
        case PM_ListViewIconSize: case PM_SmallIconSize: case PM_TabBarIconSize:
        case PM_ButtonIconSize: case PM_ToolBarIconSize: case PM_TitleBarButtonIconSize:
            return Visual::iconSize;
        case PM_LargeIconSize: case PM_IconViewIconSize: return 2 * Visual::iconSize;
        case PM_MessageBoxIconSize: return 3 * Visual::iconSize;
        case PM_ButtonMargin: return Visual::buttonPadding;
        case PM_ButtonDefaultIndicator: return 0;
        case PM_HeaderDefaultSectionSizeVertical:
            // QTableView 构造纵表头时就读取默认行高，此时还没有应用设置的
            // 选取方式和网格线。仅提供缺省值，保留指定节高和按内容扩展的委托。
            if (auto header = qobject_cast<const QHeaderView *>(w);
                header && ThemeBridgeExtension::table(header->parentWidget())
                && !qobject_cast<const QCalendarWidget *>(header->parentWidget()->parentWidget()))
                return qMax(colors().compactHeight, ComplexStyle::pixelMetric(metric, o, w));
            break;
        case PM_HeaderMargin:
            return ThemeBridgeExtension::heading(w) ? Visual::smallSpacing : Visual::mediumSpacing;
        case PM_HeaderMarkSize: return Visual::iconSize;
        case PM_HeaderGripMargin: return Visual::smallSpacing;
        case PM_TreeViewIndentation: return Visual::iconSize + Visual::smallSpacing;
        case PM_SplitterWidth: return Visual::smallSpacing;
        case PM_TabBarTabHSpace: return 2 * Visual::contentMargin;
        case PM_TabBarTabVSpace: return Visual::mediumSpacing;
        case PM_TabBarTabShiftHorizontal: case PM_TabBarBaseHeight: return 0;
        case PM_TabBarBaseOverlap: return 1;
        case PM_TabBarScrollButtonWidth: return colors().compactHeight;
        case PM_MenuBarPanelWidth: case PM_MenuBarItemSpacing: case PM_MenuBarHMargin: return 0;
        case PM_ToolBarFrameWidth: return 0;
        case PM_ToolBarExtensionExtent: return colors().compactHeight;
        case PM_ScrollView_ScrollBarSpacing: return 0;
#if QT_VERSION >= QT_VERSION_CHECK(6, 3, 0)
        case PM_LineEditIconSize: return Visual::iconSize;
        case PM_LineEditIconMargin: return Visual::smallSpacing;
#endif
        case PM_MenuPanelWidth: return 1;
        case PM_MenuHMargin: case PM_MenuVMargin: return 5;
        case PM_MenuBarVMargin: return 2;
        case PM_TabBarTabOverlap: case PM_TabBarTabShiftVertical:
        case PM_ButtonShiftVertical: case PM_ButtonShiftHorizontal: return 0;
        case PM_ToolBarItemSpacing: case PM_ToolBarItemMargin: return Visual::toolbarSpacing;
        case PM_DockWidgetTitleMargin: return 5;
        case PM_ToolBarHandleExtent: return 10;
        case PM_ToolBarSeparatorExtent: return 8;
        case PM_LayoutLeftMargin: case PM_LayoutRightMargin:
        case PM_LayoutTopMargin: case PM_LayoutBottomMargin:
            if (qobject_cast<const QDialogButtonBox *>(w)) return 0;
            if (qobject_cast<const QToolBar *>(w)) return Visual::toolbarSpacing;
            return w && w->isWindow() ? Visual::windowMargin : Visual::contentMargin;
        case PM_LayoutHorizontalSpacing: case PM_LayoutVerticalSpacing:
            if (qobject_cast<const QDialogButtonBox *>(w)) return Visual::buttonSpacing;
            if (qobject_cast<const QToolBar *>(w) || qobject_cast<const QStatusBar *>(w))
                return Visual::toolbarSpacing;
            return Visual::layoutSpacing;
        case PM_DefaultFrameWidth:
            if (auto nav = WidgetNavigation::lookup(w)) return nav->frame();
            if (colors().nativeControls && ThemeBridgeExtension::navigation(w)) return Visual::navigationInset;
            if (flushList(w)) return colors().nativeControls && !colors().highContrast ? 0 : 1;
            if (ThemeBridgeExtension::card(w)) {
                // The square viewport must clear the inner edge of the arc at 45 degrees.
                // Keep extreme imported radii from consuming the whole editing area.
                const bool editor = ThemeBridgeExtension::editor(w);
                const int radius = editor ? colors().radius : colors().cardRadius;
                const int inset = int(std::ceil(radius * (1 - std::sqrt(.5)))) + (editor ? 1 : 2);
                return qBound(editor ? 4 : 7, inset, 12);
            }
            if (qobject_cast<const QLineEdit *>(w)) return Visual::focusWidth;
            return 1;
        default: break;
        }
        return ComplexStyle::pixelMetric(metric, o, w);
    }

    QSize sizeFromContents(ContentsType type, const QStyleOption *o, const QSize &contents,
                           const QWidget *w = nullptr) const override
    {
        if (type == CT_ItemViewItem) {
            if (auto nav = WidgetNavigation::lookup(w))
                if (auto item = qstyleoption_cast<const QStyleOptionViewItem *>(o))
                    return nav->boxes(*item).request;
        }
        QSize s = ComplexStyle::sizeFromContents(type, o, contents, w);
        const auto &c = colors();
        const int height = compactControl(w) ? c.compactHeight : c.controlHeight;
        switch (type) {
        case CT_PushButton:
            if (auto *b = qstyleoption_cast<const QStyleOptionButton *>(o)) {
                if (b->features & QStyleOptionButton::CommandLinkButton)
                    break;
                const int extra = b->features & QStyleOptionButton::HasMenu ? 16 : 0;
                // 与页面栈一一对应的按钮按标签栏留白，避免整排独立按钮的外距挤压分栏。
                const int padding = b->text.isEmpty() ? Visual::mediumSpacing
                                  : ThemeBridgeExtension::pageStack(w) ? Visual::contentMargin
                                  : Visual::buttonPadding + 1;
                // QPushButton 在对话框按钮组内会预先按一段占位文字扩宽。
                // 独立文字按钮按真实助记标签申请空间，图文、菜单仍使用原生内容请求。
                if (auto layout = WidgetNavigation::controlLayout(w);
                    layout && !b->text.isEmpty() && b->icon.isNull() && !extra) {
                    auto font = w->font();
                    const auto *button = qobject_cast<const QAbstractButton *>(w);
                    const bool strong = WidgetNavigation::controlPaint(w) && !(b->features & QStyleOptionButton::Flat);
                    if (strong)
                        font.setWeight(WidgetNavigation::formWeight());
                    const bool plain = strong && !(button && button->isCheckable());
                    const auto text = b->text.contains('&')
                        ? QFontMetrics(font, w).size(Qt::TextShowMnemonic, b->text)
                        : WidgetNavigation::textRequest(font, b->fontMetrics.fontDpi(), b->text, plain ? w : nullptr);
                    const int minimum = layout->value("controlHeight").toInt();
                    s.setWidth(qMax(minimum, text.width() + 2 * layout->value("buttonPadding").toInt()));
                    s.setHeight(qMax(minimum, text.height() + 2 * layout->value("buttonPaddingY").toInt()));
                    break;
                }
                int label = contents.width();
                if (c.nativeControls && !b->icon.isNull() && !b->text.isEmpty())
                    label = b->iconSize.width() + Visual::buttonSpacing
                          + b->fontMetrics.size(Qt::TextShowMnemonic, b->text).width();
                s.setWidth(qMax(height, label + 2 * padding + extra));
                s.setHeight(qMax(height, contents.height() + 10));
            }
            break;
        case CT_ProgressBar:
            if (auto *bar = qobject_cast<const QProgressBar *>(w); bar && !bar->isTextVisible()) {
                if (bar->orientation() == Qt::Horizontal) s.setHeight(8);
                else s.setWidth(8);
            }
            break;
        case CT_ComboBox: case CT_SpinBox:
            if (auto layout = WidgetNavigation::controlLayout(w)) {
                const auto key = type == CT_ComboBox ? "comboWidth" : "spinWidth";
                s.setWidth(qMax(s.width(), layout->value(key).toInt()));
                s.setHeight(qMax(s.height(), layout->value("controlHeight").toInt()));
            }
            break;
        case CT_LineEdit:
            if (auto layout = WidgetNavigation::controlLayout(w))
                s.setHeight(qMax(layout->value("controlHeight").toInt(),
                                 contents.height() + 2 * layout->value("buttonPaddingY").toInt()));
            else
                s.setHeight(qMax(height, contents.height() + 10));
            s.setWidth(contents.width() + 2 * (Visual::mediumSpacing + Visual::focusWidth));
            break;
        case CT_TabBarTab:
            if (auto *tab = qstyleoption_cast<const QStyleOptionTab *>(o)) {
                const bool vertical = tab->shape == QTabBar::RoundedWest || tab->shape == QTabBar::RoundedEast
                                   || tab->shape == QTabBar::TriangularWest || tab->shape == QTabBar::TriangularEast;
                s = contents;
                if (vertical) s.transpose();
                const int width = tab->fontMetrics.size(Qt::TextShowMnemonic, tab->text).width()
                    + (tab->icon.isNull() ? 0 : tab->iconSize.width() + Visual::buttonSpacing)
                    + qMax(0, tab->leftButtonSize.width()) + qMax(0, tab->rightButtonSize.width());
                const int gap = c.nativeControls && ThemeBridgeExtension::flatBar(w) ? Visual::largeSpacing : 0;
                s.setWidth(qMax(s.width(), qMax(30, width) + 2 * Visual::contentMargin + gap));
                s.setHeight(qMax(c.compactHeight + (c.nativeControls ? 3 : 6),
                                 qMax(s.height(), tab->fontMetrics.height() + Visual::mediumSpacing)));
                if (vertical) s.transpose();
            }
            break;
        case CT_MenuItem:
            if (auto *item = qstyleoption_cast<const QStyleOptionMenuItem *>(o)) {
                if (item->menuItemType != QStyleOptionMenuItem::Separator) {
                    s.setHeight(qMax(c.compactHeight - 2, s.height() + 6));
                    s.rwidth() += 12;
                }
            }
            break;
        case CT_MenuBarItem:
            s = QSize(contents.width() + 2 * Visual::contentMargin, qMax(c.compactHeight, contents.height() + Visual::mediumSpacing));
            break;
        case CT_CheckBox: case CT_RadioButton: {
            if (isSwitch(w)) {
                s = QSize(c.switchWidth + (contents.width() > 0 ? contents.width() + Visual::smallSpacing : 0),
                          qMax(c.switchHeight + Visual::mediumSpacing, contents.height()));
                break;
            }
            const int gap = contents.width() > 0 ? Visual::smallSpacing : 0;
            QSize label = contents;
            if (auto layout = WidgetNavigation::controlLayout(w)) {
                auto button = qstyleoption_cast<const QStyleOptionButton *>(o);
                if (button && button->icon.isNull() && !button->text.contains('&'))
                    label = WidgetNavigation::textRequest(w->font(), button->fontMetrics.fontDpi(), button->text);
                int padding = type == CT_CheckBox ? layout->value("actionPadding").toInt() : 0;
                int gap = label.width() ? layout->value("buttonSpacing").toInt() : 0;
                s = QSize(label.width() + c.indicatorSize + gap + 2 * padding,
                          qMax(c.indicatorSize, label.height()) + 2 * layout->value("buttonPaddingY").toInt());
                break;
            }
            s = QSize(label.width() + c.indicatorSize + gap + 2 * Visual::smallSpacing,
                      qMax(c.indicatorSize, label.height()) + 2 * Visual::smallSpacing);
            if (ThemeBridgeExtension::groupLabel(w)) s.setHeight(qMax(29, s.height()));
            break;
        }
        case CT_HeaderSection:
            if (ThemeBridgeExtension::heading(w))
                s.setHeight(qMax(c.compactHeight, s.height()));
            break;
        case CT_ItemViewItem:
            if (ThemeBridgeExtension::navigation(w)) {
                const bool grouped = w->property("_themeBridgeNavigation").toInt() == 2;
                if (auto *item = qstyleoption_cast<const QStyleOptionViewItem *>(o); c.nativeControls && item) {
                    const auto icon = item->icon.isNull() ? QSize(0, 0) : item->decorationSize;
                    const bool stacked = item->decorationPosition == QStyleOptionViewItem::Top
                                         || item->decorationPosition == QStyleOptionViewItem::Bottom;
                    const auto text = item->fontMetrics.size(Qt::TextSingleLine, item->text);
                    const int inset = 2 * (Visual::navigationInset + Visual::navigationPadding);
                    if (stacked)
                        return QSize(qMax(text.width(), icon.width()) + 2 * Visual::navigationPadding,
                                     qMax(Visual::navigationHeight, text.height() + icon.height()
                                          + Visual::largeSpacing + Visual::mediumSpacing) + Visual::navigationGap);
                    return QSize(text.width() + icon.width() + inset + Visual::navigationSpacing,
                                 qMax(Visual::navigationHeight, qMax(text.height(), icon.height())
                                     + Visual::mediumSpacing) + Visual::navigationGap);
                }
                s.setHeight(qMax(c.compactHeight + (grouped ? -5 : 4), s.height() + 8));
                s.rwidth() += 18;
            } else if (dataRows(w)) {
                s.setHeight(qMax(c.compactHeight, s.height()));
                if (ThemeBridgeExtension::card(w)) s.rwidth() += 8;
            } else if (ThemeBridgeExtension::cardList(w)) {
                s.setHeight(qMax(s.height(), c.controlHeight + (c.nativeControls ? -8 : 10)));
                s.rwidth() += 24;
            } else if (ThemeBridgeExtension::card(w)) {
                auto *list = qobject_cast<const QListView *>(w);
                if (list && !list->gridSize().isValid() && !list->isWrapping() && list->maximumHeight() >= 150)
                    s.setHeight(qMax(s.height(), c.controlHeight + 2));
            }
            break;
        default: break;
        }
        return s;
    }

    QRect subElementRect(SubElement element, const QStyleOption *o,
                         const QWidget *w = nullptr) const override
    {
        if (element == SE_ShapedFrameContents && o && colors().nativeControls && colors().highContrast
            && ThemeBridgeExtension::singleCardRow(w))
            return o->rect.adjusted(0, 1, 0, -1);
        if (element == SE_ItemViewItemText || element == SE_ItemViewItemDecoration
            || element == SE_ItemViewItemFocusRect) {
            if (auto nav = WidgetNavigation::lookup(w)) {
                if (auto item = qstyleoption_cast<const QStyleOptionViewItem *>(o)) {
                    auto boxes = nav->boxes(*item);
                    if (element == SE_ItemViewItemText) return boxes.label;
                    if (element == SE_ItemViewItemDecoration) return boxes.icon;
                    return boxes.focus;
                }
            }
        }
        if (o && isSwitch(w) && element == SE_CheckBoxIndicator) {
            return alignedRect(o->direction, Qt::AlignLeading | Qt::AlignVCenter,
                               QSize(colors().switchWidth, colors().switchHeight), o->rect);
        }
        if (o && !isSwitch(w)) {
            if (auto layout = WidgetNavigation::controlLayout(w)) {
                const int side = colors().indicatorSize;
                const int inset = qobject_cast<const QCheckBox *>(w) ? layout->value("actionPadding").toInt() : 0;
                const auto frame = o->rect.adjusted(inset, 0, -inset, 0);
                switch (element) {
                case SE_CheckBoxIndicator: case SE_RadioButtonIndicator:
                    return alignedRect(o->direction, Qt::AlignLeading | Qt::AlignVCenter, QSize(side, side), frame);
                case SE_CheckBoxContents: case SE_RadioButtonContents:
                    return visualRect(o->direction, frame, frame.adjusted(side + layout->value("buttonSpacing").toInt(), 0, 0, 0));
                case SE_CheckBoxClickRect: case SE_RadioButtonClickRect:
                    return o->rect;
                default: break;
                }
            }
            switch (element) {
            case SE_CheckBoxIndicator: case SE_RadioButtonIndicator: {
                const int size = colors().indicatorSize;
                return alignedRect(o->direction, Qt::AlignLeading | Qt::AlignVCenter, QSize(size, size),
                                   o->rect.adjusted(Visual::smallSpacing, 0, -Visual::smallSpacing, 0));
            }
            case SE_CheckBoxContents: case SE_RadioButtonContents:
                return visualRect(o->direction, o->rect, o->rect.adjusted(colors().indicatorSize
                                  + 2 * Visual::smallSpacing, 0, -Visual::smallSpacing, 0));
            case SE_CheckBoxFocusRect: case SE_RadioButtonFocusRect:
                return o->rect;
            default: break;
            }
        }
        if (colors().nativeControls && o && (element == SE_ItemViewItemText
            || element == SE_ItemViewItemDecoration || element == SE_ItemViewItemFocusRect)) {
            if (auto item = qstyleoption_cast<const QStyleOptionViewItem *>(o)) {
                if (element == SE_ItemViewItemFocusRect) return item->rect;
                if (ThemeBridgeExtension::navigation(w) && !(item->features & QStyleOptionViewItem::HasCheckIndicator)
                    && item->backgroundBrush.style() == Qt::NoBrush) {
                    bool clipped = false;
                    auto row = navigationRow(*item, w, &clipped);
                    const auto icon = item->decorationSize;
                    if (item->decorationPosition == QStyleOptionViewItem::Top
                        || item->decorationPosition == QStyleOptionViewItem::Bottom) {
                        const int height = item->fontMetrics.height();
                        const int gap = qBound(0, row.height() - height - icon.height(), Visual::mediumSpacing);
                        const bool above = item->decorationPosition == QStyleOptionViewItem::Top;
                        const int top = row.top() + (row.height() - height - gap - icon.height()) / 2;
                        if (element == SE_ItemViewItemDecoration)
                            return QRect(row.left() + (row.width() - icon.width()) / 2,
                                         above ? top : top + height + gap, icon.width(), icon.height());
                        return QRect(row.left(), above ? top + icon.height() + gap : top, row.width(), height);
                    }
                    const bool decorated = item->features & QStyleOptionViewItem::HasDecoration;
                    const int padding = clipped ? Visual::smallSpacing : Visual::navigationPadding;
                    const int spacing = clipped ? Visual::smallSpacing : Visual::navigationSpacing;
                    if (element == SE_ItemViewItemDecoration) {
                        if (!decorated) return {};
                        return alignedRect(item->direction, Qt::AlignLeading | Qt::AlignVCenter,
                                           icon, row.adjusted(padding, 0, -padding, 0));
                    }
                    // 文字由标准委托绘制时还会额外内缩，行内控件直接使用返回的矩形。
                    const int text = padding + (decorated ? icon.width() + spacing : Visual::navigationGap);
                    const int extra = item->features & QStyleOptionViewItem::HasDisplay ? Visual::focusWidth + 1 : 0;
                    const int trailing = clipped ? Visual::smallSpacing : Visual::largeSpacing;
                    return visualRect(item->direction, row, row.adjusted(text - extra, 0, -trailing, 0));
                }
            }
        }
        // Use the same padded content rectangle for label layout, inline
        // editors and checkbox hit tests. Never move the cell background.
        if ((element == SE_ItemViewItemText || element == SE_ItemViewItemDecoration
             || element == SE_ItemViewItemCheckIndicator)
            && o && o->rect.width() > 32) {
            const int inset = ThemeBridgeExtension::cardList(w) ? 12
                            : ThemeBridgeExtension::table(w) && ThemeBridgeExtension::card(w) ? 4 : 0;
            if (auto item = qstyleoption_cast<const QStyleOptionViewItem *>(o); inset && item) {
                QStyleOptionViewItem padded(*item);
                padded.rect.adjust(inset, 0, -inset, 0);
                return ComplexStyle::subElementRect(element, &padded, w);
            }
        }
        QRect r = ComplexStyle::subElementRect(element, o, w);
        if (element == SE_TabWidgetTabBar && o && r.isValid()) {
            auto tabs = qobject_cast<const QTabWidget *>(w);
            if (tabs && !tabs->documentMode() && !tabs->cornerWidget(Qt::TopLeftCorner)
                && !tabs->cornerWidget(Qt::TopRightCorner)) {
                const auto pos = tabs->tabPosition();
                const bool vertical = pos == QTabWidget::West || pos == QTabWidget::East;
                const auto shifted = r.translated(vertical ? 0 : o->direction == Qt::RightToLeft ? -5 : 5,
                                                  vertical ? 5 : 0);
                if (o->rect.contains(shifted)) return shifted;
            }
        }
        if (element == SE_LineEditContents && r.width() > 36 && qobject_cast<const QLineEdit *>(w)) {
            const auto *field = static_cast<const QLineEdit *>(w);
            if (field->hasFrame()) r.adjust(6, 0, -6, 0);
        }
        return r;
    }

    void drawComplexControl(ComplexControl control, const QStyleOptionComplex *o,
                            QPainter *p, const QWidget *w = nullptr) const override
    {
        if (control == CC_ScrollBar && ThemeBridgeExtension::sidebarScrollBar(w))
            p->fillRect(o->rect, w->palette().window());
        if (control == CC_ToolButton && ThemeBridgeExtension::symbols(w)) {
            if (auto b = qstyleoption_cast<const QStyleOptionToolButton *>(o)) {
                QStyleOptionToolButton copy(*b);
                ThemeBridgeSymbols::adapt(copy, p, colors());
                return ComplexStyle::drawComplexControl(control, &copy, p, w);
            }
        }
        ComplexStyle::drawComplexControl(control, o, p, w);
    }

    void drawPrimitive(PrimitiveElement pe, const QStyleOption *o, QPainter *p,
                       const QWidget *w = nullptr) const override
    {
        const auto &c = colors();
        const auto r = o->rect;
        switch (pe) {
        case PE_Widget:
            if (auto paint = WidgetNavigation::controlPaint(w); paint && qobject_cast<const QDialogButtonBox *>(w)) {
                p->fillRect(r, paint->card);
                p->fillRect(r.left(), r.top(), r.width(), paint->stroke, paint->border);
                return;
            }
            break;
        case PE_IndicatorCheckBox:
            if (isSwitch(w)) return paintSwitch(o, p, w);
            return paintIndicator(o, p, false, w);
        case PE_IndicatorRadioButton: case PE_IndicatorItemViewItemCheck:
            return paintIndicator(o, p, pe == PE_IndicatorRadioButton, w);
        case PE_PanelLineEdit:
        case PE_FrameLineEdit: {
            if (auto *field = qobject_cast<const QLineEdit *>(w); field && !field->hasFrame()) {
                // Editable combo and spin boxes draw a single field behind their editor.
                if (qobject_cast<const QComboBox *>(w->parentWidget())
                    || qobject_cast<const QAbstractSpinBox *>(w->parentWidget()))
                    return;
                break;
            }
            const bool focus = o->state & State_HasFocus;
            if (const auto paint = WidgetNavigation::controlPaint(w)) {
                const int line = focus ? Visual::focusWidth : paint->stroke > 1 ? paint->stroke : 0;
                surface(p, r, paint->radius, pe == PE_PanelLineEdit ? paint->button : QColor(Qt::transparent),
                        focus ? paint->accent : paint->border, line);
                return;
            }
            const bool search = w && w->property("themeBridgeSearch").toBool() && (o->state & State_Enabled);
            const auto fill = pe == PE_PanelLineEdit ? (search ? c.search : c.field) : QColor(Qt::transparent);
            const auto radius = compactControl(w) ? c.compactRadius : c.radius;
            const auto outline = focus ? Visual::focusWidth : c.highContrast ? 1 : 0;
            const bool inset = pe == PE_PanelLineEdit && c.lighting.contains("innerShadow")
                && !search && (o->state & State_Enabled) && qobject_cast<const QLineEdit *>(w)
                && !qobject_cast<const QComboBox *>(w->parentWidget())
                && !qobject_cast<const QAbstractSpinBox *>(w->parentWidget());
            surface(p, r, radius, fill, focus ? c.fieldFocus : c.border, inset ? 0 : outline);
            if (inset) {
                ControlLighting::shadow(p, r, radius, c.lighting.value("innerShadow").toMap(), true);
                if (focus)
                    surface(p, r, radius, Qt::transparent, c.fieldFocus, outline);
            }
            return;
        }
        case PE_FrameFocusRect:
            if (isSwitch(w)) return;
            if (c.nativeControls) {
                if (qobject_cast<const QCheckBox *>(w) || qobject_cast<const QRadioButton *>(w)) {
                    if (o->state & State_KeyboardFocusChange)
                        surface(p, r, c.compactRadius, Qt::transparent, c.focus, Visual::focusWidth);
                    return;
                }
                auto view = qobject_cast<const QAbstractItemView *>(w ? w : o->styleObject);
                if (view && (w || paintedTable(nullptr, p))) {
                    if (!itemFocusVisible(view)) return;
                    const bool table = ThemeBridgeExtension::table(view);
                    const auto rect = (table ? r.adjusted(0, 1, 0, -1) : r).intersected(view->viewport()->rect());
                    const bool selected = (o->state & State_Selected)
                        || (view->selectionModel() && view->selectionModel()->isSelected(view->currentIndex()));
                    const auto outline = fileColors(view) ? (c.dark ? QColor(206, 206, 206, 128) : QColor(99, 99, 99, 128))
                        : c.highContrast && selected && !qobject_cast<const QListView *>(view) ? c.accentText : c.focus;
                    if (cardFocus(view)) return;
                    return surface(p, rect, table ? c.compactRadius : c.radius,
                                   Qt::transparent, outline, Visual::focusWidth);
                }
            }
            if ((o->state & State_KeyboardFocusChange) || c.highContrast) {
                // 容器或委托单独请求焦点框时，按原控件的轮廓绘制。
                // 控件自己绘制的内部焦点和普通列表仍走原有路径。
                if (!w && c.nativeControls) {
                    const auto *target = qobject_cast<const QWidget *>(o->styleObject);
                    if (isSwitch(target))
                        return surface(p, r, r.height() / 2, Qt::transparent, c.focus, 2);
                    if (target && flushList(target)) {
                        const auto *list = static_cast<const QListView *>(target);
                        const int radius = qMax(0, c.cardRadius - list->frameWidth() - 1);
                        QPainterPath card, row;
                        card.addRoundedRect(list->viewport()->rect().adjusted(1, 1, -1, -1), radius, radius);
                        row.addRect(r.adjusted(1, 1, -1, -1));
                        // 求交只保证填充区域，描边前须闭合末行的上沿。
                        auto outline = card.intersected(row);
                        outline.closeSubpath();
                        p->save();
                        p->setRenderHint(QPainter::Antialiasing);
                        p->strokePath(outline, QPen(c.focus, 2));
                        p->restore();
                        return;
                    }
                }
                auto rect = r;
                const auto view = paintedTable(w, p);
                if (view) rect = rect.intersected(view->viewport()->rect());
                surface(p, rect, c.radius, Qt::transparent, c.focus, 2);
            }
            return;
        case PE_FrameTabWidget:
            if (auto *tabs = qobject_cast<const QTabWidget *>(w)) {
                const auto *bar = tabs->tabBar();
                if (tabs->documentMode() || !bar || !bar->isVisible() || !tabs->count()) return;
                // The frame option only covers the pane. Paint the entire notebook
                // behind the children so the outer corners remain continuous.
                const QRect frame = tabs->rect();
                // A full-page item view already paints its own card.
                const bool nested = ThemeBridgeExtension::card(tabs->currentWidget());
                if (!nested) surface(p, frame, c.cardRadius, c.view, c.border, 1);
                if (ThemeBridgeExtension::flatBar(bar)) return;
                QRect strip = frame;
                switch (tabs->tabPosition()) {
                case QTabWidget::North: strip.setBottom(bar->geometry().bottom()); break;
                case QTabWidget::South: strip.setTop(bar->y()); break;
                case QTabWidget::West: strip.setRight(bar->geometry().right()); break;
                case QTabWidget::East: strip.setLeft(bar->x()); break;
                }
                p->save();
                p->setClipRect(strip, Qt::IntersectClip);
                surface(p, nested ? strip : frame, c.cardRadius, c.tabBar, c.border, nested ? 0 : 1);
                p->restore();
                return;
            }
            break;
        case PE_FrameTabBarBase:
            // Standalone tab bars have no QTabWidget to paint the strip.
            if (auto bar = qobject_cast<const QTabBar *>(w); bar && !bar->documentMode()
                && !qobject_cast<QTabWidget *>(bar->parentWidget())
                && !bar->testAttribute(Qt::WA_StyleSheetTarget)) {
                if (!ThemeBridgeExtension::flatBar(bar))
                    surface(p, bar->rect(), c.cardRadius, c.tabBar, c.border, 1);
                else if (bar->shape() == QTabBar::RoundedNorth || bar->shape() == QTabBar::TriangularNorth)
                    p->fillRect(0, bar->height() - 1, bar->width(), 1, c.border);
            }
            return;
        case PE_FrameWindow:
            if (qobject_cast<const QMdiSubWindow *>(w)) {
                surface(p, r, c.radius, Qt::transparent, c.border, 1);
                return;
            }
            break;
        case PE_IndicatorToolBarHandle: {
            const bool horizontal = o->state & State_Horizontal;
            p->save();
            p->setRenderHint(QPainter::Antialiasing);
            p->setPen(Qt::NoPen);
            p->setBrush(c.highContrast ? c.text : (o->state & State_MouseOver) ? c.ink : c.border);
            for (int i : {-4, 0, 4})
                p->drawEllipse(QRectF(r).center() + QPointF(horizontal ? 0 : i, horizontal ? i : 0), 1, 1);
            p->restore();
            return;
        }
        case PE_IndicatorToolBarSeparator:
            if (o->state & State_Horizontal)
                p->fillRect(r.center().x(), r.top() + 7, 1, qMax(0, r.height() - 14), c.border);
            else
                p->fillRect(r.left() + 7, r.center().y(), qMax(0, r.width() - 14), 1, c.border);
            return;
        case PE_PanelItemViewRow:
            if (WidgetNavigation::lookup(w)) return;
            if (ThemeBridgeExtension::navigation(w)) return;
            if (auto item = qstyleoption_cast<const QStyleOptionViewItem *>(o);
                item && ThemeBridgeExtension::table(w) && ((item->state & (State_Selected | State_MouseOver))
                    || (item->features & QStyleOptionViewItem::Alternate))) {
                // QTreeView paints the indentation separately from its first cell.
                return paintItem(*item, p, w);
            }
            break;
        case PE_PanelMenuBar: case PE_PanelToolBar:
            if (w && w->property("_themeBridgeSettingsHeader").toBool()) return;
            if (!ThemeBridgeExtension::flatBar(w)) p->fillRect(r, c.bar);
            return;
        case PE_PanelStatusBar:
            if (ThemeBridgeExtension::flatBar(w)) return;
            p->fillRect(r, c.layered ? c.bar : c.windowBase);
            p->fillRect(r.left(), r.top(), r.width(), 1, c.border);
            return;
        case PE_FrameStatusBarItem:
            return;
        case PE_PanelMenu:
            p->fillRect(r, c.base);
            return;
        case PE_FrameMenu:
            surface(p, r, c.cardRadius, Qt::transparent, c.border, 1);
            return;
        case PE_PanelItemViewItem:
            if (auto *item = qstyleoption_cast<const QStyleOptionViewItem *>(o))
                return paintItem(*item, p, w);
            break;
        case PE_Frame:
            if (WidgetNavigation::lookup(w)) return;
            if (ThemeBridgeExtension::card(w)) return paintCard(o, p, w);
            break;
        default: break;
        }
        ComplexStyle::drawPrimitive(pe, o, p, w);
    }

    void drawControl(ControlElement ce, const QStyleOption *o, QPainter *p,
                     const QWidget *w = nullptr) const override
    {
        const auto &c = colors();
        const auto r = o->rect;
        switch (ce) {
        case CE_FocusFrame:
            if (focusFrame && focusFrame == w && focusFrame->widget()) {
                auto *button = focusFrame->widget();
                if (auto view = qobject_cast<const QListView *>(button)) {
                    if (cardFocus(view) && itemFocusVisible(view)) {
                        // 高对比度卡片在行上下各留一像素，左右焦点跨过卡片边线。
                        const int frame = Visual::focusWidth + 1;
                        const auto bounds = r.adjusted(frame - 1, frame, 1 - frame, -frame);
                        auto ring = c.ink;
                        ring.setAlphaF(.8);
                        surface(p, bounds, c.cardRadius, Qt::transparent, ring, Visual::focusWidth);
                    }
                    return;
                }
                auto rect = r;
                int radius = c.radius + 2;
                if (isSwitch(button)) {
                    QStyleOptionButton option;
                    option.initFrom(button);
                    const auto indicator = subElementRect(SE_CheckBoxIndicator, &option, button);
                    rect = indicator.translated(button->pos() - w->pos()).adjusted(-3, -3, 3, 3);
                    radius = rect.height() / 2;
                }
                surface(p, rect, radius, Qt::transparent, c.focus, 2);
                return;
            }
            break;
        case CE_CheckBox: case CE_RadioButton: {
            const auto paint = WidgetNavigation::controlPaint(w);
            const auto *button = qstyleoption_cast<const QStyleOptionButton *>(o);
            if (!paint || !button || isSwitch(w)) break;
            // Fusion 会另算文字与标记的位置。两者都取自当前样式，同时保留整行的点击区域。
            const bool radio = ce == CE_RadioButton;
            auto record = *button;
            record.rect = subElementRect(radio ? SE_RadioButtonIndicator : SE_CheckBoxIndicator, o, w);
            paintIndicator(&record, p, radio, w);
            record.rect = subElementRect(radio ? SE_RadioButtonContents : SE_CheckBoxContents, o, w);
            record.palette.setColor(QPalette::WindowText, paint->text);
            ComplexStyle::drawControl(radio ? CE_RadioButtonLabel : CE_CheckBoxLabel, &record, p, w);
            if (keyboardFocus(o)) {
                QStyleOptionFocusRect ring;
                ring.initFrom(w);
                ring.state = o->state;
                ring.rect = subElementRect(radio ? SE_RadioButtonFocusRect : SE_CheckBoxFocusRect, o, w);
                drawPrimitive(PE_FrameFocusRect, &ring, p, w);
            }
            return;
        }
        case CE_ComboBoxLabel:
            if (auto paint = WidgetNavigation::controlPaint(w)) {
                if (auto combo = qstyleoption_cast<const QStyleOptionComboBox *>(o);
                    combo && !combo->editable) {
                    auto label = *combo;
                    if (o->state & State_Enabled)
                        label.palette.setColor(QPalette::ButtonText, paint->text);
                    p->save();
                    auto font = p->font();
                    font.setWeight(WidgetNavigation::formWeight());
                    p->setFont(font);
                    label.fontMetrics = p->fontMetrics();
                    if (!label.currentIcon.isNull() || !(o->state & State_Enabled)
                        || !WidgetNavigation::drawFormLabel(p, w, label.currentText,
                            subControlRect(CC_ComboBox, combo, SC_ComboBoxEditField, w),
                            label.direction, Qt::AlignLeading | Qt::AlignVCenter, paint->text))
                        ComplexStyle::drawControl(ce, &label, p, w);
                    p->restore();
                    return;
                }
            }
            break;
        case CE_PushButton: case CE_PushButtonBevel:
            if (auto *b = qstyleoption_cast<const QStyleOptionButton *>(o);
                b && !(b->features & QStyleOptionButton::CommandLinkButton)) {
                if (ThemeBridgeExtension::symbols(w)) {
                    QStyleOptionButton copy(*b);
                    if (auto stack = ThemeBridgeExtension::pageStack(w)) {
                        // The page group uses button IDs, not a checked state.
                        const auto *button = static_cast<const QAbstractButton *>(w);
                        const bool active = stack->isVisible() &&
                                            button->group()->button(stack->currentIndex()) == button;
                        copy.features |= QStyleOptionButton::Flat;
                        if (active) {
                            copy.state |= State_On;
                            copy.state &= ~State_Sunken;
                        }
                    }
                    ThemeBridgeSymbols::adapt(copy, p, c);
                    return paintButton(copy, p, w, ce == CE_PushButton);
                }
                return paintButton(*b, p, w, ce == CE_PushButton);
            }
            break;
        case CE_ProgressBar:
            if (auto *bar = qstyleoption_cast<const QStyleOptionProgressBar *>(o))
                return paintProgress(*bar, p, w);
            break;
        case CE_HeaderLabel:
            if (ThemeBridgeExtension::heading(w)) {
                p->save();
                auto font = p->font();
                font.setWeight(QFont::DemiBold);
                p->setFont(font);
                ComplexStyle::drawControl(ce, o, p, w);
                p->restore();
                return;
            }
            break;
        case CE_HeaderSection: case CE_HeaderEmptyArea:
            if (ThemeBridgeExtension::heading(w)) {
                const bool hover = o->state & State_MouseOver;
                const bool pressed = o->state & State_Sunken;
                p->fillRect(r, c.browse);
                if (hover || pressed)
                    surface(p, r.adjusted(1, 2, -1, -3), c.compactRadius - 2, pressed ? c.pressed : c.hover);
                p->fillRect(r.left(), r.bottom(), r.width(), 1, c.border);
                // Expose the resize boundary only during interaction.
                if (ce == CE_HeaderSection && (hover || pressed || c.highContrast)) {
                    const int edge = o->direction == Qt::LeftToRight ? r.right() : r.left();
                    p->fillRect(edge, r.top() + 8, 1, qMax(0, r.height() - 16), c.border);
                }
                return;
            }
            p->fillRect(r, (o->state & State_Sunken) ? c.pressed : (o->state & State_MouseOver) ? c.hover : c.bar);
            p->fillRect(r.left(), r.bottom(), r.width(), 1, c.border);
            if (ce == CE_HeaderSection)
                p->fillRect(r.right(), r.top(), 1, r.height(), c.border);
            return;
        case CE_SizeGrip:
            if (w && qobject_cast<QStatusBar *>(w->parentWidget()) && !c.highContrast
                && !(o->state & State_MouseOver)) return;
            break;
        case CE_Splitter:
            // QSplitter 作为样式参数传入，实际绘制设备才是对应的手柄。
            if (auto pane = ThemeBridgeExtension::sidebarBefore(dynamic_cast<const QWidget *>(p->device()))) {
                const bool secondary = ThemeBridgeExtension::secondarySidebar(pane);
                const auto &border = secondary ? c.secondarySidebarBorder : c.sidebarBorder;
                p->fillRect(r, secondary ? c.secondarySidebar : c.sidebar);
                const bool active = o->state & (State_MouseOver | State_Sunken);
                const int edge = o->direction == Qt::RightToLeft ? r.left() : r.right();
                p->fillRect(edge, r.top(), 1, r.height(), active ? c.thumb : border);
                return;
            }
            p->fillRect(r, c.window);
            if (o->state & (State_MouseOver | State_Sunken) || c.highContrast)
                surface(p, r, 3, c.thumb);
            return;
        case CE_ToolBar: case CE_MenuBarEmptyArea:
            if (ce == CE_ToolBar && w && w->property("_themeBridgeSettingsHeader").toBool())
                if (auto paint = WidgetNavigation::settingsPaint()) {
                    p->fillRect(r, paint->window);
                    return;
                }
            if (ThemeBridgeExtension::flatBar(w)) return;
            p->fillRect(r, c.bar);
            if (ce == CE_ToolBar) p->fillRect(r.left(), r.bottom(), r.width(), 1, c.border);
            return;
        case CE_TabBarTabShape: {
            const bool selected = o->state & State_Selected;
            const bool hover = o->state & State_MouseOver;
            const bool down = pressed(o, w);
            const auto tab = qstyleoption_cast<const QStyleOptionTab *>(o);
            const bool flat = c.nativeControls && tab && ThemeBridgeExtension::flatBar(w);
            const QRect inset = flat ? flatTab(*tab) : c.nativeControls ? r : r.adjusted(2, 4, -2, -4);
            if (selected || hover || down || keyboardFocus(o))
                surface(p, inset, c.nativeControls ? 0 : c.compactRadius, c.tabs.fill(selected, hover, down),
                        selected && c.highContrast ? c.accentText : c.focus, keyboardFocus(o) ? 2 : 0);
            if (c.nativeControls && selected && !c.highContrast) {
                auto line = inset;
                switch (tab ? tab->shape : QTabBar::RoundedNorth) {
                case QTabBar::RoundedWest: case QTabBar::TriangularWest: line.setLeft(r.right() - 3); break;
                case QTabBar::RoundedEast: case QTabBar::TriangularEast: line.setWidth(4); break;
                case QTabBar::RoundedSouth: case QTabBar::TriangularSouth: line.setHeight(4); break;
                default: line.setTop(r.bottom() - 3); break;
                }
                p->fillRect(line, c.accent);
            }
            return;
        }
        case CE_TabBarTabLabel:
            if (auto *tab = qstyleoption_cast<const QStyleOptionTab *>(o)) {
                QStyleOptionTab copy(*tab);
                if (c.nativeControls && ThemeBridgeExtension::flatBar(w)) copy.rect = flatTab(*tab);
                copy.state &= ~State_HasFocus;
                if (ThemeBridgeExtension::symbols(w))
                    ThemeBridgeSymbols::recolor(copy.icon, copy.iconSize, p, c, copy.state);
                if (o->state & State_Selected)
                    copy.palette.setColor(QPalette::WindowText, c.selectedText);
                return ComplexStyle::drawControl(ce, &copy, p, w);
            }
            break;
        case CE_ShapedFrame:
            if (auto paint = WidgetNavigation::settingsPaint(); paint && WidgetNavigation::lookup(w)) {
                p->fillRect(r, paint->window);
                return;
            }
            if (auto *frame = qobject_cast<const QFrame *>(w);
                frame && (frame->frameShape() == QFrame::VLine || frame->frameShape() == QFrame::HLine)) {
                if (frame->frameShape() == QFrame::VLine)
                    p->fillRect(r.center().x(), r.top(), 1, r.height(), c.border);
                else
                    p->fillRect(r.left(), r.center().y(), r.width(), 1, c.border);
                return;
            }
            if (ThemeBridgeExtension::card(w)) return paintCard(o, p, w);
            break;
        case CE_ItemViewItem:
            if (auto nav = WidgetNavigation::lookup(w))
                if (auto item = qstyleoption_cast<const QStyleOptionViewItem *>(o))
                    return nav->paint(*item, p);
            if (auto *item = qstyleoption_cast<const QStyleOptionViewItem *>(o)) {
                if (ThemeBridgeExtension::navigation(w) && !(item->features & QStyleOptionViewItem::HasCheckIndicator)
                    && item->backgroundBrush.style() == Qt::NoBrush)
                    return paintNavigation(*item, p, w);
                QStyleOptionViewItem copy(*item);
                // 委托可能将按下时的鼠标焦点也标记为键盘焦点。
                if (c.nativeControls && !c.highContrast && pressed(item, w))
                    copy.state &= ~State_HasFocus;
                const bool contrastRow = c.highContrast && qobject_cast<const QListView *>(w);
                if (!copy.icon.isNull() && ThemeBridgeExtension::symbols(w)) {
                    const auto state = copy.state;
                    if (contrastRow) copy.state &= ~(State_Selected | State_On);
                    ThemeBridgeSymbols::adapt(copy, p, c);
                    copy.state = state;
                }
                copy.palette.setColor(QPalette::Highlight, contrastRow ? c.rows.selected : c.selected);
                const auto listText = copy.state & State_Enabled ? c.rowSelectedText : c.text;
                copy.palette.setColor(QPalette::HighlightedText, contrastRow ? listText : c.controlSelectedText);
                if (copy.palette.text().color() == c.text)
                    copy.palette.setColor(QPalette::Text, c.controlText);
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
                if (cardLabel(p, copy, w)) return;
#endif
                return ComplexStyle::drawControl(ce, &copy, p, w);
            }
            break;
        case CE_MenuBarItem:
            if (auto *menu = qstyleoption_cast<const QStyleOptionMenuItem *>(o)) {
                const bool active = o->state & (State_Selected | State_Sunken);
                const bool enabled = o->state & State_Enabled;
                if (!ThemeBridgeExtension::flatBar(w)) p->fillRect(r, c.bar);
                if (active && enabled)
                    surface(p, r, c.compactRadius, c.tinted ? c.rows.fill(false, true, o->state & State_Sunken)
                                : c.nativeControls && !c.highContrast ? c.hover : c.selectionOverlay);
                if (!menu->icon.isNull()) {
                    const int size = pixelMetric(PM_SmallIconSize, o, w);
                    menu->icon.paint(p, alignedRect(o->direction, Qt::AlignCenter, QSize(size, size), r),
                                     Qt::AlignCenter, enabled ? QIcon::Normal : QIcon::Disabled);
                } else {
                    int flags = Qt::AlignCenter | Qt::TextShowMnemonic;
                    if (!styleHint(SH_UnderlineShortcut, o, w))
                        flags |= Qt::TextHideMnemonic;
                    p->save();
                    p->setPen(!enabled ? c.disabled : active ? c.selectedText : c.text);
                    auto title = menu->text;
                    // Hide the translated (&F) suffix at rest. The QAction
                    // and keyboard accelerators stay intact and Alt reveals them.
                    if (!(QApplication::keyboardModifiers() & Qt::AltModifier)
                        && !(o->state & State_KeyboardFocusChange)) {
                        flags |= Qt::TextHideMnemonic;
                        title = ThemeBridgeExtension::caption(title);
                    }
                    p->drawText(r, flags, title);
                    p->restore();
                }
                return;
            }
            break;
        case CE_MenuItem:
            if (auto *menu = qstyleoption_cast<const QStyleOptionMenuItem *>(o)) {
                // Fusion still lays out mnemonic labels, shortcuts and submenus.
                QStyleOptionMenuItem copy(*menu);
                if (copy.menuItemType == QStyleOptionMenuItem::Separator && copy.text.isEmpty()) {
                    p->fillRect(r.left()+6, r.center().y(), qMax(0,r.width()-12), 1, c.border);
                    return;
                }
                if (!(QApplication::keyboardModifiers() & Qt::AltModifier)
                    && !(o->state & State_KeyboardFocusChange))
                    copy.text = ThemeBridgeExtension::caption(copy.text);
                if (ThemeBridgeExtension::symbols(w)) ThemeBridgeSymbols::adapt(copy, p, c);
                const bool selected = (o->state & State_Selected) && (o->state & State_Enabled);
                copy.palette.setColor(QPalette::Window, c.base);
                copy.palette.setColor(QPalette::Button, c.base);
                if (selected) {
                    surface(p, r, c.compactRadius, c.tinted ? c.rows.fill(false, true, o->state & State_Sunken)
                                : c.nativeControls && !c.highContrast ? c.hover : c.selectionOverlay);
                    copy.state &= ~(State_Selected | State_Sunken);
                    copy.palette.setColor(QPalette::Window, Qt::transparent);
                    copy.palette.setColor(QPalette::Button, Qt::transparent);
                    copy.palette.setColor(QPalette::Text, c.selectedText);
                    copy.palette.setColor(QPalette::ButtonText, c.selectedText);
                }
                return ComplexStyle::drawControl(ce, &copy, p, w);
            }
            break;
        default: break;
        }
        ComplexStyle::drawControl(ce, o, p, w);
    }
};
