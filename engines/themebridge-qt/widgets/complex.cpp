// SPDX-License-Identifier: GPL-3.0-or-later
#include "complex.h"
#include "navigation.h"
#include "../common/knobshadow.h"
#include <QAbstractItemView>
#include <QToolButton>
#include <QPainter>
#include <QPainterPath>
#include <QMdiSubWindow>
#include <QStyleOption>

namespace {
constexpr int knobSize = ThemeBridgeColors::indicatorSize;
constexpr int splitWidth = 22;

bool inView(const QWidget *w)
{
    return w && w->parentWidget() && qobject_cast<const QAbstractItemView *>(w->parentWidget()->parentWidget());
}

bool splitButton(const QStyleOptionToolButton *tool)
{
    return tool->features.testFlag(QStyleOptionToolButton::MenuButtonPopup);
}

int spinStepWidth(const QWidget *widget, int fallback)
{
    const auto layout = WidgetNavigation::controlLayout(widget);
    return layout ? layout->value("spinStepWidth").toInt(fallback) : fallback;
}

int groupTitleHeight(const QStyleOptionGroupBox *group, int indicator)
{
    const bool checkable = group->subControls.testFlag(QStyle::SC_GroupBoxCheckBox);
    return !checkable && group->text.isEmpty() ? 0
        : qMax(group->fontMetrics.height(), checkable ? indicator : 0) + 8;
}

void surface(QPainter *p, QRectF rect, qreal radius, QColor fill,
             QColor outline = Qt::transparent, int stroke = 0)
{
    const qreal margin = stroke / 2.0;
    rect.adjust(margin, margin, -margin, -margin);
    if (rect.isEmpty())
        return;
    radius = qBound(0.0, radius - margin, qMin(rect.width(), rect.height()) / 2);
    p->setPen(stroke ? QPen(outline, stroke) : QPen(Qt::NoPen));
    p->setBrush(fill);
    p->drawRoundedRect(rect, radius, radius);
}

void chevron(QPainter *p, const QRect &rect, QColor color, bool up = false)
{
    const QPointF c = QRectF(rect).center();
    const qreal h = up ? -2 : 2;
    p->setBrush(Qt::NoBrush);
    p->setPen(QPen(color, 1.8, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
    p->drawPolyline(QPolygonF() << c + QPointF(-4,-h) << c + QPointF(0,h) << c + QPointF(4,-h));
}
} // namespace

void ComplexStyle::drawKnob(QPainter *p, const QRectF &bounds, const QColor &color,
                            bool shadow, const QColor &rim)
{
    p->setPen(Qt::NoPen);
    if (shadow)
        KnobShadow::draw(p, bounds.center() + QPointF(0, KnobShadow::offset),
                         bounds.width() / 2, p->device()->devicePixelRatioF());
    // Fill under the opaque disc so the inner edge is antialiased only once.
    if (rim.isValid()) {
        p->setBrush(rim);
        p->drawEllipse(bounds.adjusted(-1, -1, 1, 1));
    }
    p->setBrush(color);
    p->drawEllipse(bounds);
}

void ComplexStyle::clipTrack(QPainter *p, const QRectF &track, const QRectF &knob)
{
    // Disabled controls fade as a group. Do not let the track show through
    // the translucent knob when the two shapes are painted separately.
    QPainterPath mask;
    mask.addRect(track);
    mask.addEllipse(knob);
    p->setClipPath(mask, Qt::IntersectClip);
}

int ComplexStyle::pixelMetric(PixelMetric metric, const QStyleOption *o, const QWidget *w) const
{
    switch (metric) {
    case PM_TitleBarHeight:
        if (qobject_cast<const QMdiSubWindow *>(w)) return qMax(colors().nativeControls ? colors().barHeight : 32, w->fontMetrics().height() + 10);
        break;
    case PM_ScrollBarExtent: return 14;
    case PM_ScrollBarSliderMin: return 36;
    case PM_ScrollView_ScrollBarOverlap: return 0;
    case PM_SliderLength:
    case PM_SliderControlThickness: return knobSize;
    case PM_SliderThickness: return knobSize + 14;
    case PM_ComboBoxFrameWidth:
    case PM_SpinBoxFrameWidth: return 2;
    case PM_MenuButtonIndicator:
        if (qstyleoption_cast<const QStyleOptionToolButton *>(o))
            return splitWidth;
        break;
    default: break;
    }
    return ThemeBridgeBase::pixelMetric(metric, o, w);
}

QSize ComplexStyle::sizeFromContents(ContentsType type, const QStyleOption *o,
                                     const QSize &content, const QWidget *w) const
{
    const auto &c = colors();
    const int minHeight = inView(w) ? 22
        : type == CT_ToolButton || compactControl(w) ? c.compactHeight : c.controlHeight;
    if (type == CT_ComboBox)
        return QSize(content.width() + 42, qMax(minHeight, content.height() + 8));
    if (type == CT_SpinBox) {
        if (const auto *spin = qstyleoption_cast<const QStyleOptionSpinBox *>(o)) {
            const int buttons = spin->buttonSymbols == QAbstractSpinBox::NoButtons
                ? 0 : 2 * spinStepWidth(w, minHeight - 2);
            // Qt passes the full child editor height here, including its padding.
            return QSize(content.width() + buttons + 14, qMax(minHeight, content.height()));
        }
    }
    if (type == CT_ToolButton) {
        if (const auto *tool = qstyleoption_cast<const QStyleOptionToolButton *>(o)) {
            const bool split = splitButton(tool);
            const int menu = tool->features.testFlag(QStyleOptionToolButton::HasMenu) ? 14 : 0;
            // QToolButton itself includes PM_MenuButtonIndicator for split buttons.
            const int extra = split ? 0 : menu;
            const int padding = tool->toolButtonStyle == Qt::ToolButtonIconOnly ? 8 : 16;
            const int height = qMax(minHeight, content.height() + 6);
            const int minWidth = minHeight + (split ? splitWidth : extra);
            return QSize(qMax(minWidth, content.width() + padding + extra), height);
        }
    }
    if (type == CT_GroupBox) {
        if (const auto *group = qstyleoption_cast<const QStyleOptionGroupBox *>(o)) {
            const int check = group->subControls.testFlag(SC_GroupBoxCheckBox) ? c.indicatorSize + 6 : 0;
            const int width = group->fontMetrics.size(Qt::TextShowMnemonic, group->text).width();
            return content.expandedTo(QSize(width + width / 8 + check + 20,
                                              groupTitleHeight(group, c.indicatorSize) + 12));
        }
    }
    return ThemeBridgeBase::sizeFromContents(type, o, content, w);
}

QRect ComplexStyle::subControlRect(ComplexControl cc, const QStyleOptionComplex *o,
                                    SubControl sc, const QWidget *w) const
{
    const QRect r = o->rect;
    const auto visual = [&](const QRect &part) { return visualRect(o->direction, r, part); };
    const int height = compactControl(w) ? colors().compactHeight : colors().controlHeight;
    const auto paint = WidgetNavigation::controlPaint(w);
    const int side = paint && (cc == CC_SpinBox || cc == CC_ComboBox)
        ? qMin(r.height(), 2 * WidgetNavigation::controlLayout(w)->value("buttonPadding").toInt())
        : qBound(0, r.height() - 2, cc == CC_SpinBox ? height - 2 : 32);
    if (cc == CC_ComboBox) {
        const int arrow = qMin(side, r.width() / 2);
        if (sc == SC_ComboBoxArrow)
            return visual(QRect(r.right() - arrow + 1, r.y(), arrow, r.height()));
        if (sc == SC_ComboBoxEditField)
            return visual(r.adjusted(qMin(10, r.width() / 5), 2, -arrow, -2));
        if (sc == SC_ComboBoxFrame || sc == SC_ComboBoxListBoxPopup)
            return r;
    } else if (cc == CC_SpinBox) {
        if (const auto *spin = qstyleoption_cast<const QStyleOptionSpinBox *>(o)) {
            const int width = spin->buttonSymbols == QAbstractSpinBox::NoButtons ? 0
                : qMin(qMax(0, (r.width() - 20) / 2), spinStepWidth(w, side));
            if (sc == SC_SpinBoxUp || sc == SC_SpinBoxDown)
                return visual(QRect(r.right() + 1 - width * (sc == SC_SpinBoxUp ? 1 : 2),
                                    r.y(), width, r.height()));
            if (sc == SC_SpinBoxEditField)
                return visual(r.adjusted(6, 2, -6 - width * 2, -2));
            if (sc == SC_SpinBoxFrame)
                return r;
        }
    } else if (cc == CC_ToolButton) {
        if (const auto *tool = qstyleoption_cast<const QStyleOptionToolButton *>(o)) {
            const int extra = splitButton(tool) ? qMin(splitWidth, r.width() / 2) : 0;
            if (sc == SC_ToolButton)
                return visual(r.adjusted(0, 0, -extra, 0));
            if (sc == SC_ToolButtonMenu)
                return visual(QRect(r.right() + 1 - extra, r.y(), extra, r.height()));
        }
    } else if (cc == CC_Slider && (sc == SC_SliderHandle || sc == SC_SliderGroove)) {
        const auto *slider = qstyleoption_cast<const QStyleOptionSlider *>(o);
        if (!slider)
            return ThemeBridgeBase::subControlRect(cc, o, sc, w);
        QStyleOptionSlider adjusted(*slider);
        const bool horizontal = slider->orientation == Qt::Horizontal;
        const bool plain = slider->tickPosition == QSlider::NoTicks;
        if (plain && paint) {
            const int length = horizontal ? r.width() : r.height();
            // 表单定义的是轨道端点到外缘的距离。原生拖动区还需容纳两端各半个手柄。
            const int spacing = WidgetNavigation::controlLayout(w)->value("actionSpacing").toInt();
            const int inset = qBound(0, (length - knobSize) / 4, qMax(0, spacing - knobSize / 2));
            adjusted.rect = horizontal ? r.adjusted(inset, 0, -inset, 0)
                                       : r.adjusted(0, inset, 0, -inset);
        } else if (plain) {
            // QSlider uses both rectangles to convert drag positions to values.
            // Keep at least half the travel on unusually short sliders.
            const int length = horizontal ? r.width() : r.height();
            const int shadow = KnobShadow::margin + (horizontal ? 0 : KnobShadow::offset);
            const int inset = qBound(0, (length - knobSize) / 4, shadow);
            adjusted.rect = horizontal ? r.adjusted(inset, 0, -inset, 0)
                                       : r.adjusted(0, inset, 0, -inset);
        }
        const QRect handle = ThemeBridgeBase::subControlRect(cc, &adjusted, sc, w);
        if (sc == SC_SliderGroove)
            return handle;
        // Fusion pads the cross axis for its own handle. A circular knob
        // should keep its aspect ratio for both ticked and plain sliders.
        const int side = qMin(handle.width(), handle.height());
        QRect knob(handle.x() + (handle.width() - side) / 2,
                   handle.y() + (handle.height() - side) / 2, side, side);
        if (plain) {
            if (horizontal)
                knob.moveTop(r.y() + (r.height() - side) / 2);
            else
                knob.moveLeft(r.x() + (r.width() - side) / 2);
        }
        return knob;
    } else if (cc == CC_ScrollBar) {
        if (const auto *s = qstyleoption_cast<const QStyleOptionSlider *>(o)) {
            const bool horizontal = s->orientation == Qt::Horizontal;
            const int length = horizontal ? r.width() : r.height();
            const qint64 range = qint64(s->maximum) - s->minimum;
            const int minimum = qMin(length, pixelMetric(PM_ScrollBarSliderMin, s, w));
            const int thumb = range <= 0 ? length : qBound(minimum,
                int(qint64(length) * s->pageStep / (range + s->pageStep)), length);
            const int pos = sliderPositionFromValue(s->minimum, s->maximum, s->sliderPosition,
                                                    length - thumb, s->upsideDown);
            const auto segment = [&](int start, int span) {
                return horizontal ? visual(QRect(r.x() + start, r.y(), span, r.height()))
                                  : QRect(r.x(), r.y() + start, r.width(), span);
            };
            switch (sc) {
            case SC_ScrollBarGroove: return r;
            case SC_ScrollBarSlider: return segment(pos, thumb);
            case SC_ScrollBarSubPage: return segment(0, pos);
            case SC_ScrollBarAddPage: return segment(pos + thumb, length - pos - thumb);
            default: return {};
            }
        }
    } else if (cc == CC_GroupBox) {
        if (const auto *g = qstyleoption_cast<const QStyleOptionGroupBox *>(o)) {
            const int indicator = colors().indicatorSize;
            int title = groupTitleHeight(g, indicator);
            if (auto layout = WidgetNavigation::controlLayout(w)) {
                if (title) title = qMax(title, layout->value("groupTitleHeight").toInt());
                if (sc == SC_GroupBoxContents) return r.adjusted(0, title, 0, 0);
                if (paint && sc == SC_GroupBoxLabel && !g->subControls.testFlag(SC_GroupBoxCheckBox))
                    return QRect(r.x(), r.y(), r.width(), title);
            }
            const int inset = g->features.testFlag(QStyleOptionFrame::Flat) ? 0 : 6;
            if (sc == SC_GroupBoxFrame)
                return r.adjusted(0, title, 0, 0);
            if (sc == SC_GroupBoxContents)
                return r.adjusted(inset, title + inset, -inset, -inset);
            if (!title)
                return {};
            const int check = g->subControls.testFlag(SC_GroupBoxCheckBox) ? indicator + 6 : 0;
            const int text = g->fontMetrics.size(Qt::TextShowMnemonic, g->text).width();
            const int width = qMin(r.width() - 8, text + text / 8 + check + 2);
            const QRect row = alignedRect(o->direction, g->textAlignment | Qt::AlignVCenter,
                QSize(width, title), QRect(r.x() + 4, r.y(), r.width() - 8, title));
            const QRect mark(row.left(), row.y() + (title - indicator) / 2, indicator, indicator);
            if (sc == SC_GroupBoxCheckBox)
                return check ? visualRect(g->direction, row, mark) : QRect();
            if (sc == SC_GroupBoxLabel)
                return visualRect(g->direction, row, row.adjusted(check, 0, 0, 0));
        }
    }
    // Fusion computes slider tick offsets and direction from the same metrics
    // that QSlider uses for converting pointer coordinates to values.
    return ThemeBridgeBase::subControlRect(cc, o, sc, w);
}

QStyle::SubControl ComplexStyle::hitTestComplexControl(ComplexControl cc,
        const QStyleOptionComplex *o, const QPoint &point, const QWidget *w) const
{
    if (cc == CC_ScrollBar || cc == CC_SpinBox || cc == CC_ComboBox || cc == CC_ToolButton) {
        if (!o->rect.contains(point))
            return SC_None;
        const auto inside = [&](SubControl sc) { return subControlRect(cc, o, sc, w).contains(point); };
        if (cc == CC_ScrollBar) {
            if (inside(SC_ScrollBarSlider)) return SC_ScrollBarSlider;
            return inside(SC_ScrollBarSubPage) ? SC_ScrollBarSubPage : SC_ScrollBarAddPage;
        }
        if (cc == CC_SpinBox) {
            if (inside(SC_SpinBoxUp)) return SC_SpinBoxUp;
            if (inside(SC_SpinBoxDown)) return SC_SpinBoxDown;
            return SC_SpinBoxEditField;
        }
        if (cc == CC_ComboBox)
            return inside(SC_ComboBoxArrow) ? SC_ComboBoxArrow : SC_ComboBoxEditField;
        return inside(SC_ToolButtonMenu) ? SC_ToolButtonMenu : SC_ToolButton;
    }
    return ThemeBridgeBase::hitTestComplexControl(cc, o, point, w);
}

void ComplexStyle::drawComplexControl(ComplexControl cc, const QStyleOptionComplex *o,
                                       QPainter *p, const QWidget *w) const
{
    const auto &c = colors();
    const bool enabled = o->state.testFlag(State_Enabled);
    const bool hovered = enabled && o->state.testFlag(State_MouseOver);
    const bool down = enabled && o->state.testFlag(State_Sunken);
    const bool focus = enabled && o->state.testFlag(State_HasFocus);
    const bool keyboard = focus && o->state.testFlag(State_KeyboardFocusChange);
    const QColor ink = enabled ? c.text : c.disabled;
    const auto part = [&](SubControl sc) { return subControlRect(cc, o, sc, w); };
    const auto show = [&](SubControl sc) { return o->subControls.testFlag(sc); };
    const auto active = [&](SubControl sc) { return o->activeSubControls.testFlag(sc); };
    const auto paint = WidgetNavigation::controlPaint(w);
    const int fieldRadius = paint ? paint->radius : (compactControl(w) ? c.compactRadius : c.radius);
    const auto ring = [&](const QRect &rect, int radius, bool focused) {
        if (paint) {
            if (focused || paint->stroke > 1)
                surface(p, rect, radius, Qt::transparent, focused ? paint->accent : paint->border,
                        focused ? qMax(2, paint->stroke) : paint->stroke);
            return;
        }
        const auto outline = cc == CC_ComboBox || cc == CC_SpinBox ? c.fieldFocus : c.focus;
        if (focused || c.highContrast)
            surface(p, rect, radius, Qt::transparent, focused ? outline : ink, focused ? 2 : 1);
    };
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    if (const auto *title = cc == CC_TitleBar && qobject_cast<const QMdiSubWindow *>(w)
                                ? qstyleoption_cast<const QStyleOptionTitleBar *>(o) : nullptr) {
        // Qt retains its title-bar geometry, flags, RTL ordering and hit tests.
        // This is only the in-process MDI caption, never a desktop decoration.
        const bool current = title->titleBarState & Qt::WindowActive;
        const auto rect = title->rect;
        p->setClipRect(rect, Qt::IntersectClip);
        surface(p, rect.adjusted(0, 0, 0, c.compactRadius), c.compactRadius, current ? c.header : c.windowBase);
        p->fillRect(rect.left(), rect.bottom(), rect.width(), 1, c.border);
        if (show(SC_TitleBarLabel)) {
            auto font = p->font();
            font.setWeight(QFont::DemiBold);
            p->setFont(font);
            p->setPen(current ? c.text : c.muted);
            const auto label = part(SC_TitleBarLabel).adjusted(4, 0, -4, 0);
            if (label.isValid())
                p->drawText(label, Qt::AlignCenter | Qt::TextSingleLine,
                            p->fontMetrics().elidedText(title->text, Qt::ElideMiddle, label.width()));
        }
        if (show(SC_TitleBarSysMenu) && !title->icon.isNull())
            title->icon.paint(p, part(SC_TitleBarSysMenu), Qt::AlignCenter);
        for (const auto sc : {SC_TitleBarMinButton, SC_TitleBarMaxButton, SC_TitleBarNormalButton,
                              SC_TitleBarCloseButton, SC_TitleBarShadeButton,
                              SC_TitleBarUnshadeButton, SC_TitleBarContextHelpButton}) {
            if (!show(sc)) continue;
            // Some hosts pass SC_All. Fusion can return overlapping rectangles
            // for unavailable caption controls, so check the window hints too.
            const auto flags = title->titleBarFlags;
            const bool minimized = title->titleBarState & Qt::WindowMinimized;
            const bool maximized = title->titleBarState & Qt::WindowMaximized;
            if ((sc == SC_TitleBarMinButton && (minimized || !(flags & Qt::WindowMinimizeButtonHint)))
                || (sc == SC_TitleBarMaxButton && (maximized || !(flags & Qt::WindowMaximizeButtonHint)))
                || (sc == SC_TitleBarNormalButton && !minimized && !maximized)
                || (sc == SC_TitleBarShadeButton && (minimized || !(flags & Qt::WindowShadeButtonHint)))
                || (sc == SC_TitleBarUnshadeButton && (!minimized || !(flags & Qt::WindowShadeButtonHint)))
                || (sc == SC_TitleBarContextHelpButton && !(flags & Qt::WindowContextHelpButtonHint)))
                continue;
            const auto box = part(sc);
            if (!box.isValid()) continue;
            const int d = qMin(c.nativeControls ? 24 : 22, qMin(box.height(), box.width()));
            const auto circle = alignedRect(o->direction, Qt::AlignCenter, QSize(d,d), box);
            const auto fg = current ? c.text : c.muted;
            const bool hot = active(sc) && (hovered || down);
            auto fill = hot ? (down ? c.pressed : c.hover) : c.button;
            if (c.nativeControls) {
                fill = c.thumb;
                fill.setAlphaF(hot ? (down ? .30 : .15) : .10);
            }
            surface(p, circle, d / 2., fill, fg, c.highContrast ? 1 : 0);
            p->save();
            p->translate(QRectF(circle).center());
            p->setPen(QPen(fg, 1.6, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
            p->setBrush(Qt::NoBrush);
            switch (sc) {
            case SC_TitleBarMinButton: p->drawLine(-3, 3, 3, 3); break;
            case SC_TitleBarMaxButton: p->drawRect(QRectF(-3,-3,6,6)); break;
            case SC_TitleBarNormalButton:
                p->drawRect(QRectF(-4,-2,6,6));
                p->drawPolyline(QPolygonF() << QPointF(-2,-4) << QPointF(4,-4) << QPointF(4,2));
                break;
            case SC_TitleBarCloseButton:
                p->drawLine(-3,-3,3,3);
                p->drawLine(-3,3,3,-3);
                break;
            case SC_TitleBarContextHelpButton: p->drawText(QRect(-9,-9,18,18), Qt::AlignCenter, "?"); break;
            default: chevron(p, QRect(-5,-5,10,10), fg, sc == SC_TitleBarShadeButton); break;
            }
            p->restore();
        }
    } else if (const auto *combo = cc == CC_ComboBox ? qstyleoption_cast<const QStyleOptionComboBox *>(o) : nullptr) {
        if (combo->frame && show(SC_ComboBoxFrame)) {
            const QColor normal = combo->editable ? c.field : c.button;
            const auto fill = paint ? paint->background(false, hovered, down)
                                    : down ? c.buttonPressed : hovered ? c.buttonHover : normal;
            surface(p, o->rect, fieldRadius, fill);
            ring(o->rect, fieldRadius, focus);
        }
        if (show(SC_ComboBoxArrow))
            chevron(p, part(SC_ComboBoxArrow), !c.nativeControls && enabled && (hovered || focus) ? c.ink : ink);
    } else if (const auto *spin = cc == CC_SpinBox ? qstyleoption_cast<const QStyleOptionSpinBox *>(o) : nullptr) {
        if (spin->frame && show(SC_SpinBoxFrame))
            surface(p, o->rect, fieldRadius, paint ? paint->button : c.field);
        for (const auto sc : {SC_SpinBoxDown, SC_SpinBoxUp}) {
            const QRect rect = part(sc);
            if (!show(sc) || rect.isEmpty()) continue;
            const bool up = sc == SC_SpinBoxUp;
            const bool allowed = enabled && spin->stepEnabled.testFlag(up ? QAbstractSpinBox::StepUpEnabled
                                                                           : QAbstractSpinBox::StepDownEnabled);
            const bool hot = allowed && active(sc);
            if (hot && (hovered || down))
                surface(p, rect.adjusted(2, 2, -2, -2), fieldRadius - 2, down ? c.pressed : c.hover);
            const int edge = o->direction == Qt::LeftToRight ? rect.left() : rect.right();
            if (paint)
                p->fillRect(o->direction == Qt::LeftToRight ? edge : edge - paint->stroke + 1,
                            rect.top(), paint->stroke, rect.height(), paint->border);
            else
                p->fillRect(QRect(edge, rect.top() + 5, 1, rect.height() - 10), c.border);
            const QColor glyph = allowed ? (paint ? paint->text : hot && !c.nativeControls ? c.ink : c.text) : c.disabled;
            if (paint || spin->buttonSymbols == QAbstractSpinBox::PlusMinus) {
                const auto center = QRectF(rect).center();
                p->setPen(QPen(glyph, 1.8, Qt::SolidLine, Qt::RoundCap));
                p->drawLine(center + QPointF(-5, 0), center + QPointF(5, 0));
                if (up) p->drawLine(center + QPointF(0, -5), center + QPointF(0, 5));
            } else {
                chevron(p, rect, glyph, up);
            }
        }
        if (spin->frame)
            ring(o->rect, fieldRadius, focus);
    } else if (const auto *tool = cc == CC_ToolButton ? qstyleoption_cast<const QStyleOptionToolButton *>(o) : nullptr) {
        const bool checked = o->state.testFlag(State_On);
        const bool split = splitButton(tool);
        const bool menu = split || tool->features.testFlag(QStyleOptionToolButton::HasMenu);
        const bool flat = o->state.testFlag(State_AutoRaise);
        const auto *button = qobject_cast<const QToolButton *>(w);
        const auto &states = flat ? c.navigation : c.toggles;
        const bool toggle = checked || (c.layered && button && button->isCheckable());
        const QColor idle = checked ? states.selected : flat ? QColor(Qt::transparent) : c.button;
        const QColor hot = toggle ? states.fill(checked, true, false) : flat ? c.hover : c.buttonHover;
        const QColor held = toggle ? states.fill(checked, hovered, true) : flat ? c.pressed : c.buttonPressed;
        const QColor fill = down ? held : buttonFill(w, idle, hot, hovered);
        if (split && (down || hovered)) {
            surface(p, o->rect, c.compactRadius, idle);
            p->save();
            p->setClipRect(part(active(SC_ToolButtonMenu) ? SC_ToolButtonMenu : SC_ToolButton),
                           Qt::IntersectClip);
            surface(p, o->rect, c.compactRadius, fill);
            p->restore();
        } else {
            surface(p, o->rect, c.compactRadius, fill);
        }
        QStyleOptionToolButton label(*tool);
        label.rect = part(SC_ToolButton);
        const QColor fg = checked && enabled ? c.selectedText : ink;
        label.palette.setColor(QPalette::ButtonText, fg);
        if (menu) {
            QRect arrow = part(SC_ToolButtonMenu);
            if (!split) {
                arrow = visualRect(o->direction, o->rect, o->rect.adjusted(o->rect.width() - 16, 0, -2, 0));
                label.rect = visualRect(o->direction, o->rect, o->rect.adjusted(0, 0, -14, 0));
            } else {
                const int edge = o->direction == Qt::LeftToRight ? arrow.left() : arrow.right();
                const int inset = qMin(8, arrow.height() / 4);
                p->fillRect(QRect(edge, arrow.top() + inset, 1, arrow.height() - 2 * inset),
                            c.highContrast ? fg : c.border);
            }
            if (arrow.width() >= 10 && arrow.height() >= 6)
                chevron(p, arrow, fg);
        }
        if (show(SC_ToolButton)) {
            p->save();
            p->setClipRect(label.rect, Qt::IntersectClip);
            if (tool->toolButtonStyle == Qt::ToolButtonTextBesideIcon && !tool->icon.isNull()
                && !tool->text.isEmpty() && !tool->features.testFlag(QStyleOptionToolButton::Arrow)) {
                const int flags = Qt::TextShowMnemonic | (proxy()->styleHint(SH_UnderlineShortcut, o, w)
                                                          ? 0 : Qt::TextHideMnemonic);
                const int gap = 6;
                const int text = tool->fontMetrics.size(flags, tool->text).width();
                const int icon = tool->iconSize.width();
                const int width = qMin(label.rect.width(), icon + gap + text);
                const QRect row = alignedRect(o->direction, Qt::AlignCenter,
                    QSize(width, label.rect.height()), label.rect);
                const QRect target = alignedRect(o->direction, Qt::AlignLeading | Qt::AlignVCenter,
                                                 tool->iconSize.boundedTo(row.size()), row);
                tool->icon.paint(p, target, Qt::AlignCenter, enabled ? QIcon::Normal : QIcon::Disabled,
                                 checked ? QIcon::On : QIcon::Off);
                const QRect caption = visualRect(o->direction, row, row.adjusted(icon + gap, 0, 0, 0));
                p->setPen(fg);
                p->setFont(tool->font);
                p->drawText(caption, flags | Qt::AlignCenter, tool->text);
            } else {
                proxy()->drawControl(CE_ToolButtonLabel, &label, p, w);
            }
            p->restore();
        }
        ring(o->rect, c.compactRadius, keyboard);
    } else if (const auto *s = (cc == CC_Slider || cc == CC_ScrollBar)
                              ? qstyleoption_cast<const QStyleOptionSlider *>(o) : nullptr) {
        const bool horizontal = s->orientation == Qt::Horizontal;
        if (cc == CC_ScrollBar) {
            if (show(SC_ScrollBarSlider) && s->minimum < s->maximum) {
                const bool drag = down && active(SC_ScrollBarSlider);
                // Only the paint width changes. Keep the whole scrollbar lane
                // available for grabbing the thumb, including its outer edge.
                const QRect hit = part(SC_ScrollBarSlider);
                const int thickness = c.nativeControls ? 8 : drag ? 10 : hovered || keyboard || c.highContrast ? 8 : 4;
                const QSize size = horizontal
                    ? QSize(qMax(1, hit.width() - 4), qMin(hit.height(), thickness))
                    : QSize(qMin(hit.width(), thickness), qMax(1, hit.height() - 4));
                const QRect rect = alignedRect(o->direction, Qt::AlignCenter, size, hit);
                QColor fill = c.text;
                if (c.highContrast)
                    fill = ink;
                else if (c.nativeControls) {
                    fill = c.thumb;
                    fill.setAlphaF(drag || keyboard ? .60 : hovered ? .40 : .20);
                } else if (hovered || drag || keyboard) {
                    fill = c.thumb;
                    fill.setAlphaF(drag || keyboard ? 1 : 0.8);
                } else {
                    fill.setAlphaF(enabled ? 0.42 : 0.2);
                }
                surface(p, rect, thickness / 2, fill);
                if (keyboard)
                    ring(rect.adjusted(-2, -2, 2, 2), thickness / 2 + 2, true);
            }
        } else {
            if (show(SC_SliderTickmarks) && s->tickPosition != QSlider::NoTicks) {
                QStyleOptionSlider tick(*s);
                tick.subControls = SC_SliderTickmarks;
                ThemeBridgeBase::drawComplexControl(CC_Slider, &tick, p, w);
            }
            const QRectF handle = part(SC_SliderHandle);
            const QPointF center = handle.center();
            const bool hot = hovered || down;
            if (!enabled)
                p->setOpacity(p->opacity() * (c.highContrast ? 0.4 : 0.5));
            if (show(SC_SliderGroove)) {
                QRectF track(part(SC_SliderGroove));
                if (paint && s->tickPosition == QSlider::NoTicks) {
                    const qreal radius = (horizontal ? handle.width() : handle.height()) / 2;
                    if (horizontal) track.adjust(radius, 0, -radius, 0);
                    else track.adjust(0, radius, 0, -radius);
                }
                if (horizontal) {
                    track.setHeight(4);
                    track.moveTop(center.y() - 2);
                } else {
                    track.setWidth(4);
                    track.moveLeft(center.x() - 2);
                }
                // Paint disjoint halves so disabled fills do not blend with the trough.
                QRectF start = track, end = track;
                if (horizontal) {
                    start.setRight(center.x());
                    end.setLeft(center.x());
                } else {
                    start.setBottom(center.y());
                    end.setTop(center.y());
                }
                p->save();
                if (!enabled && show(SC_SliderHandle))
                    clipTrack(p, track, handle);
                surface(p, s->upsideDown ? start : end, 2, paint ? paint->border : hot ? c.troughHover : c.trough);
                surface(p, s->upsideDown ? end : start, 2,
                        c.highContrast ? (paint ? paint->accent : c.primary) : hot ? c.accentHover : c.accent);
                p->restore();
            }
            if (show(SC_SliderHandle)) {
                // 隔离预览的对比度可能与桌面不同，按受管表单的描边判断。
                const bool formContrast = enabled && paint && paint->stroke == 2 && horizontal
                    && s->tickPosition == QSlider::NoTicks;
                const bool shadow = enabled && !c.highContrast && !formContrast;
                const bool filledRim = shadow && !keyboard;
                const auto edge = keyboard ? c.focus : formContrast ? paint->border
                    : c.highContrast ? c.border : QColor(0, 0, 6, 26);
                const auto fill = formContrast ? paint->onAccent : hot ? c.accentText : c.knob;
                drawKnob(p, handle, fill, shadow, filledRim ? edge : QColor());
                if (!filledRim) {
                    const qreal stroke = keyboard ? 2 : 1;
                    p->setPen(QPen(edge, stroke));
                    p->setBrush(Qt::NoBrush);
                    const qreal offset = stroke / 2;
                    p->drawEllipse(handle.adjusted(-offset, -offset, offset, offset));
                }
            }
        }
    } else if (const auto *group = cc == CC_GroupBox ? qstyleoption_cast<const QStyleOptionGroupBox *>(o) : nullptr) {
        if (show(SC_GroupBoxFrame) && !group->features.testFlag(QStyleOptionFrame::Flat)) {
            if (paint)
                surface(p, part(SC_GroupBoxFrame), paint->cardRadius, paint->card, paint->border, paint->stroke);
            else
                surface(p, part(SC_GroupBoxFrame), c.cardRadius, c.card, c.highContrast ? ink : c.border, 1);
        }
        if (show(SC_GroupBoxCheckBox)) {
            QStyleOptionButton mark;
            static_cast<QStyleOption &>(mark) = *o;
            mark.type = QStyleOptionButton::Type;
            mark.version = QStyleOptionButton::Version;
            mark.rect = part(SC_GroupBoxCheckBox);
            if (!active(SC_GroupBoxCheckBox) && !active(SC_GroupBoxLabel))
                mark.state &= ~(State_MouseOver | State_Sunken);
            proxy()->drawPrimitive(PE_IndicatorCheckBox, &mark, p, w);
        }
        if (show(SC_GroupBoxLabel) && !group->text.isEmpty()) {
            QFont font = p->font();
            font.setWeight(paint ? WidgetNavigation::formWeight() : QFont::DemiBold);
            p->setFont(font);
            const QRect rect = part(SC_GroupBoxLabel);
            int flags = Qt::AlignVCenter | Qt::AlignLeading | Qt::TextShowMnemonic;
            if (!proxy()->styleHint(SH_UnderlineShortcut, o, w))
                flags |= Qt::TextHideMnemonic;
            p->setPen(enabled ? (paint ? paint->text : c.nativeControls ? c.text : c.ink) : c.disabled);
            if (!paint || group->subControls.testFlag(SC_GroupBoxCheckBox)
                || !WidgetNavigation::drawFormLabel(p, w, group->text, rect, group->direction,
                                                    Qt::AlignLeading | Qt::AlignVCenter, p->pen().color()))
                p->drawText(rect, flags, p->fontMetrics().elidedText(group->text, Qt::ElideRight, rect.width(), flags));
        }
        const QRect title = part(SC_GroupBoxLabel).united(part(SC_GroupBoxCheckBox));
        if (keyboard && !title.isEmpty())
            ring(title.adjusted(-3, 0, 3, 0), 6, true);
    } else {
        p->restore();
        ThemeBridgeBase::drawComplexControl(cc, o, p, w);
        return;
    }
    p->restore();
}
