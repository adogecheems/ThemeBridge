// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigation.h"
#include "symbols.h"
#include "settingslayout.h"
#include "../common/navigation.h"

#include <QApplication>
#include <QCache>
#include <QBoxLayout>
#include <QGroupBox>
#include <QKeyEvent>
#include <QMouseEvent>
#include <QPainter>
#include <QPointer>
#include <QScrollArea>
#include <QStackedWidget>
#include <QSplitter>
#include <QStyledItemDelegate>
#include <QTextLayout>
#include <QtMath>
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
#include <pango/pangocairo.h>
#endif

namespace WidgetNavigation {
namespace {
const char key[] = "_themeBridgeSettingsNavigation";

QLayout *container(QLayout *layout, const QListView *list)
{
    if (!layout || !layout->count()) return nullptr;
    if (layout->itemAt(0)->widget() == list) return layout;
    for (int i = 0; i < layout->count(); ++i)
        if (auto child = container(layout->itemAt(i)->layout(), list)) return child;
    return nullptr;
}

// 标准委托会直接返回模型的 SizeHintRole，绕过 CT_ItemViewItem。
// 只替换这种委托的尺寸请求，沿用原生编辑、信号和绘制入口。
class SettingsDelegate final : public QStyledItemDelegate
{
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const override
    {
        auto item = option;
        initStyleOption(&item, index);
        if (auto nav = lookup(option.widget)) return nav->boxes(item).request;
        return QStyledItemDelegate::sizeHint(option, index);
    }
};

bool settingsList(const QListView *list)
{
    if (!list || !list->model() || list->selectionMode() != QAbstractItemView::SingleSelection
        || list->movement() != QListView::Static || list->gridSize().isValid()
        || !list->itemDelegate() || list->itemDelegate()->metaObject() != &QStyledItemDelegate::staticMetaObject
        || (list->property("themeBridgeSidebar").isValid() && !list->property("themeBridgeSidebar").toBool())
        || list->testAttribute(Qt::WA_StyleSheetTarget)
        || list->viewport()->testAttribute(Qt::WA_StyleSheetTarget))
        return false;
    auto model = list->model();
    int count = model->rowCount(list->rootIndex());
    if (!count) return false;
    for (int row = 0; row < count; ++row) {
        auto index = model->index(row, list->modelColumn(), list->rootIndex());
        if (!index.data(Qt::DecorationRole).isValid() || index.data().toString().isEmpty()
            || index.data(Qt::CheckStateRole).isValid() || index.data(Qt::BackgroundRole).isValid()
            || list->indexWidget(index))
            return false;
    }
    if (list->property("themeBridgeSidebar").toBool()) return true;
    auto parent = list->parentWidget();
    if (auto split = qobject_cast<QSplitter *>(parent))
        return split->orientation() == Qt::Horizontal && split->count() == 2
            && split->widget(0) == list && qobject_cast<QStackedWidget *>(split->widget(1));
    auto layout = parent ? container(parent->layout(), list) : nullptr;
    if (!layout || layout->count() < 2 || layout->itemAt(0)->widget() != list) return false;
    auto body = layout->itemAt(1)->widget();
    if (auto split = qobject_cast<QSplitter *>(body))
        if (split->count() == 2) body = split->widget(1);
    if (!body) return false;
    // 静态的图文选择器与相邻设置内容配对，排除文件网格和可拖动的缩略图。
    if (list->viewMode() == QListView::IconMode)
        return qobject_cast<QVBoxLayout *>(layout) && (qobject_cast<QGroupBox *>(body)
            || qobject_cast<QStackedWidget *>(body));
    if (!qobject_cast<QHBoxLayout *>(layout) || list->isWrapping()) return false;
    if (qobject_cast<QStackedWidget *>(body)) return true;
    auto scroll = qobject_cast<QScrollArea *>(body);
    return scroll && scroll->widget() && scroll->widget()->findChild<QGroupBox *>();
}
}

Settings *lookup(const QWidget *widget)
{
    if (!widget || ThemeBridgeNavigation::profile().isEmpty()) return nullptr;
    return static_cast<Settings *>(widget->property(key).value<QObject *>());
}

void install(QWidget *widget)
{
    if (ThemeBridgeNavigation::profile().isEmpty() || lookup(widget)) return;
    auto list = qobject_cast<QListView *>(widget);
    if (!settingsList(list)) return;
    auto settings = new Settings(list);
    // QFrame 可能在模型、布局和视图模式就绪之前已缓存了默认边框宽度。
    if (list->frameWidth() != settings->frame()) {
        QEvent change(QEvent::StyleChange);
        QApplication::sendEvent(list, &change);
    }
    settings->requestSize();
    list->doItemsLayout();
    list->updateGeometry();
}

void Settings::requestSize()
{
    // AdjustToContents 在图标模式可能沿用固定高度，列宽也可能漏计 spacing。
    int outer = 2 * (frame() + view->spacing());
    if (!horizontal) {
        int height = view->sizeHintForRow(0) + outer;
        view->setMinimumHeight(qBound(originalMinimum.height(), height, view->maximumHeight()));
        return;
    }
    int width = view->sizeHintForColumn(view->modelColumn()) + outer;
    // 单列最大策略按自然宽度申请。Qt 5 会多预留一次隐藏滚动条的宽度。
    if (managedWidth && view->maximumWidth() == managedWidth) view->setMaximumWidth(QWIDGETSIZE_MAX);
    managedWidth = 0;
    view->setMinimumWidth(qBound(originalMinimum.width(), width, view->maximumWidth()));
    if (view->sizePolicy().horizontalPolicy() == QSizePolicy::Maximum
        && view->sizeAdjustPolicy() == QAbstractScrollArea::AdjustToContents
        && view->maximumWidth() == QWIDGETSIZE_MAX && view->minimumWidth() == width) {
        managedWidth = width;
        view->setMaximumWidth(width);
    }
}

Settings::Settings(QListView *list)
    : QObject(list), view(list), horizontal(list->viewMode() == QListView::ListMode),
      originalSpacing(list->spacing()), originalMinimum(list->minimumSize())
{
    const auto row = ThemeBridgeNavigation::profile().value(horizontal ? "horizontal" : "vertical").toObject();
    values = row.value("values").toObject();
    states = row.value("states").toObject();
    view->setProperty(key, QVariant::fromValue<QObject *>(this));
    if (horizontal && metric("rowGap") % 2)
        qWarning("ThemeBridge 列表的原生间隔成对分配，奇数行距暂时少一个逻辑像素");
    if (metric("margin") + metric("inset") < spacing())
        qWarning("ThemeBridge 列表的行距占用超过外距，无法保持原点");
    view->setSpacing(spacing());
    auto index = view->model()->index(0, view->modelColumn(), view->rootIndex());
    if (index.data(Qt::SizeHintRole).isValid()) {
        originalDelegate = view->itemDelegate();
        delegate = new SettingsDelegate(this);
        view->setItemDelegate(delegate);
    }
    if (horizontal && !ThemeBridgeNavigation::settingsLayout().isEmpty()) {
        auto parent = view->parentWidget();
        QWidget *content = nullptr;
        if (auto split = qobject_cast<QSplitter *>(parent)) {
            content = split->widget(1);
            parent = split->parentWidget();
        } else if (auto layout = container(parent ? parent->layout() : nullptr, view)) {
            if (layout->count() > 1) content = layout->itemAt(1)->widget();
        }
        if (content && parent && parent->layout()) form = new SettingsLayout(parent, content);
    }
    connect(view->model(), &QAbstractItemModel::dataChanged, this,
            [this](const QModelIndex &, const QModelIndex &, const QVector<int> &roles) {
                if (roles.isEmpty() || roles.contains(Qt::DisplayRole) || roles.contains(Qt::FontRole))
                    requestSize();
            });
    view->installEventFilter(this);
    // 无按键时也保留真实位置。原生悬停标志经过 QPoint 舍入，双倍下会跨过命中边缘。
    if (!view->viewport()->hasMouseTracking()) {
        view->viewport()->setMouseTracking(true);
        view->viewport()->setProperty("_themeBridgeNavigationTracking", true);
    }
    view->viewport()->installEventFilter(this);
}

void Settings::restore()
{
    if (form) form->restore();
    view->removeEventFilter(this);
    view->viewport()->removeEventFilter(this);
    if (view->viewport()->property("_themeBridgeNavigationTracking").toBool()) {
        view->viewport()->setMouseTracking(false);
        view->viewport()->setProperty("_themeBridgeNavigationTracking", {});
    }
    view->setProperty(key, {});
    if (delegate && view->itemDelegate() == delegate)
        view->setItemDelegate(originalDelegate);
    view->setSpacing(originalSpacing);
    if (managedWidth && view->maximumWidth() == managedWidth)
        view->setMaximumWidth(QWIDGETSIZE_MAX);
    view->setMinimumSize(originalMinimum);
    delete this;
}

int Settings::spacing() const
{
    // 列模式在相邻两项各留一次 spacing，图标模式只计一次。
    return horizontal ? metric("rowGap") / 2 : metric("rowGap");
}

int Settings::frame() const
{
    return qMax(0, metric("margin") + metric("inset") - spacing());
}

static int lineHeight(const QStyleOptionViewItem &item, int fallback)
{
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
    // 用实际文本选出回退字体，避免 Qt 5 分别取整上升和下降高度。
    const auto font = item.font;
    auto context = pango_font_map_create_context(pango_cairo_font_map_get_default());
    // 先合并逻辑行框，最后统一向外取整，避免字库自行对每段度量取整。
    auto options = cairo_font_options_create();
    cairo_font_options_set_hint_metrics(options, CAIRO_HINT_METRICS_OFF);
    pango_cairo_context_set_font_options(context, options);
    cairo_font_options_destroy(options);
    auto layout = pango_layout_new(context);
    auto desc = pango_font_description_new();
    pango_font_description_set_family(desc, font.family().toUtf8().constData());
    pango_font_description_set_weight(desc, font.bold() ? PANGO_WEIGHT_BOLD : PANGO_WEIGHT_NORMAL);
    pango_font_description_set_style(desc, font.italic() ? PANGO_STYLE_ITALIC : PANGO_STYLE_NORMAL);
    qreal pixels = font.pixelSize() > 0 ? font.pixelSize() : font.pointSizeF() * item.fontMetrics.fontDpi() / 72;
    pango_font_description_set_absolute_size(desc, pixels * PANGO_SCALE);
    pango_layout_set_font_description(layout, desc);
    pango_layout_set_text(layout, item.text.toUtf8().constData(), -1);
    int height;
    pango_layout_get_pixel_size(layout, nullptr, &height);
    pango_font_description_free(desc);
    g_object_unref(layout);
    g_object_unref(context);
    if (height > 0) return height;
#endif
    return fallback;
}

static QSize measure(const QStyleOptionViewItem &item)
{
    // 大小请求、子区域查询与绘制复用同一逻辑宽高，不在悬停重绘时重复请求字库。
    static QCache<QString, QSize> cache(64);
    const auto id = item.font.key() + QChar(0) + QString::number(item.fontMetrics.fontDpi())
        + QChar(0) + item.text;
    if (auto request = cache.object(id)) return *request;
    // 字体回退后的实际中文行框可以高于默认拉丁字体。
    QTextLayout layout(item.text, item.font);
    layout.beginLayout();
    auto textLine = layout.createLine();
    textLine.setNumColumns(item.text.size());
    layout.endLayout();
    int width = qCeil(textLine.naturalTextWidth());
    int line = lineHeight(item, qRound(textLine.ascent() + textLine.descent()));
    QSize request(width, line);
    if (id.size() <= 1024) cache.insert(id, new QSize(request));
    return request;
}

Boxes Settings::boxes(const QStyleOptionViewItem &item) const
{
    int focusInset = metric("focusInset");
    int safe = qMax(metric("stroke"), focusInset + metric("focusWidth"));
    int px = qMax(metric("paddingX"), safe);
    int py = qMax(metric("paddingY"), safe);
    int side = metric("iconSize");
    int before = side + metric("gap");
    auto dimensions = measure(item);
    int width = dimensions.width();
    int line = dimensions.height();
    int contentHeight = horizontal ? qMax(side, line) : before + line;
    int contentWidth = horizontal ? before + width : qMax(side, width);
    Boxes b;
    b.request = QSize(qMax(metric("minWidth"), 2 * px + contentWidth),
                      qMax(metric("minHeight"), 2 * py + contentHeight));
    b.row = item.rect;
    b.focus = b.row.adjusted(focusInset, focusInset, -focusInset, -focusInset);
    int x = b.row.x(), y = b.row.y(), w = b.row.width(), h = b.row.height();
    int iconX = horizontal ? px : (w - side) / 2;
    int iconY = (h - (horizontal ? side : contentHeight)) / 2;
    b.icon = QRect(x + iconX, y + iconY, side, side);
    int labelY = horizontal ? (h - line) / 2 : iconY + before;
    int start = horizontal ? before : 0;
    b.label = QRect(x + px + start, y + labelY, w - 2 * px - start, line);
    if (horizontal && item.direction == Qt::RightToLeft) {
        b.icon = QStyle::visualRect(item.direction, b.row, b.icon);
        b.label = QStyle::visualRect(item.direction, b.row, b.label);
    }
    return b;
}

QString Settings::state(const QStyleOptionViewItem &item, bool &focus) const
{
    bool enabled = item.state & QStyle::State_Enabled;
    // State_Active 还随列表焦点变化，同窗其他区域持有焦点时窗口仍处于活动状态。
    bool active = view->window()->isActiveWindow();
    bool selected = item.state & QStyle::State_Selected;
    focus = enabled && active && keyboard && (item.state & QStyle::State_HasFocus);
    QString name;
    if (!enabled || !active) {
        name = enabled ? "inactive" : active ? "disabled" : "disabled+inactive";
    } else {
        bool hover = item.index == hovered;
        if (item.index == keyDown || (item.index == pointerDown && item.index == hovered))
            name = "pressed";
        else if (hover)
            name = "hover";
        if (focus)
            name += name.isEmpty() ? "focus" : "+focus";
    }
    if (selected) return name.isEmpty() ? QStringLiteral("selected") : "selected+" + name;
    return name.isEmpty() ? QStringLiteral("normal") : name;
}

void Settings::paint(const QStyleOptionViewItem &item, QPainter *p) const
{
    const Boxes b = boxes(item);
    bool focus;
    const auto paint = states.value(state(item, focus)).toObject();
    auto color = [&](const char *key) { return QColor(paint.value(key).toString()); };
    p->save();
    p->setClipRect(b.row, Qt::IntersectClip);
    p->setRenderHint(QPainter::Antialiasing);
    auto layer = [&](QRectF rect, int width, int inset, QColor fill, QColor stroke) {
        if (!rect.isValid()) return;
        qreal r = qBound<qreal>(0, metric("radius") - inset, qMin(rect.width(), rect.height()) / 2);
        p->setBrush(fill);
        p->setPen(width ? QPen(stroke, width) : QPen(Qt::NoPen));
        qreal delta = width / 2.0;
        p->drawRoundedRect(rect.adjusted(delta, delta, -delta, -delta), r, r);
    };
    layer(b.row, metric("stroke"), 0, color("fill"), color("border"));
    if (focus)
        layer(b.focus, metric("focusWidth"), metric("focusInset"), Qt::transparent, color("focus"));
    ThemeBridgeSymbols::paintNavigation(item.icon, p, b.icon, color("text"));
    p->setFont(item.font);
    p->setPen(color("text"));
    auto align = horizontal ? QStyle::visualAlignment(item.direction, Qt::AlignLeft) : Qt::AlignHCenter;
    p->drawText(b.label, align | Qt::AlignVCenter | Qt::TextSingleLine, item.text);
    p->restore();
}

bool Settings::eventFilter(QObject *obj, QEvent *event)
{
    if (dispatching) return false;
    if (obj == view) {
        switch (event->type()) {
        case QEvent::FontChange:
            requestSize();
            return false;
        case QEvent::FocusIn: {
            auto reason = static_cast<QFocusEvent *>(event)->reason();
            if (reason != Qt::ActiveWindowFocusReason && reason != Qt::PopupFocusReason)
                keyboard = reason != Qt::MouseFocusReason;
            break;
        }
        case QEvent::FocusOut:
        case QEvent::WindowDeactivate:
        case QEvent::EnabledChange:
            pointerDown = keyDown = QPersistentModelIndex();
            break;
        case QEvent::KeyPress:
        case QEvent::KeyRelease: {
            auto key = static_cast<QKeyEvent *>(event);
            keyboard = true;
            pointerDown = QPersistentModelIndex();
            view->viewport()->update();
            if (key->key() != Qt::Key_Space || key->modifiers() != Qt::NoModifier) return false;
            if (key->isAutoRepeat()) return true;
            if (event->type() == QEvent::KeyPress) {
                keyDown = view->currentIndex();
            } else {
                auto target = keyDown;
                keyDown = QPersistentModelIndex();
                if (target.isValid() && target == view->currentIndex() && (target.flags() & Qt::ItemIsEnabled))
                    view->setCurrentIndex(target);
            }
            return true;
        }
        default: return false;
        }
        view->viewport()->update();
    } else if (event->type() == QEvent::Leave) {
        hovered = QPersistentModelIndex();
        view->viewport()->update();
    } else if (event->type() == QEvent::MouseMove || event->type() == QEvent::MouseButtonPress
               || event->type() == QEvent::MouseButtonDblClick || event->type() == QEvent::MouseButtonRelease) {
        auto mouse = static_cast<QMouseEvent *>(event);
#if QT_VERSION_MAJOR >= 6
        const auto local = mouse->position();
        const auto global = mouse->globalPosition();
#else
        // Qt 5 分发给 QWidget 时会取整 localPos，screenPos 仍保留原始小数。
        const auto global = mouse->screenPos();
        const auto local = global - view->viewport()->mapToGlobal(QPoint());
#endif
        // 每个逻辑矩形对应半开像素区间。物理像素落在相邻整数坐标之间时取所在格。
        const QPoint point(qFloor(local.x()), qFloor(local.y()));
        hovered = view->indexAt(point);
        keyboard = false;
        keyDown = QPersistentModelIndex();
        view->viewport()->update();
        if (event->type() == QEvent::MouseMove) return pointerDown.isValid();
        if (mouse->button() != Qt::LeftButton) return false;
        if (event->type() == QEvent::MouseButtonPress || event->type() == QEvent::MouseButtonDblClick) {
            pointerDown = hovered;
            return true;
        }
        // 原生列表在按下时即改页。等原项目内松开后再交回原生选择、点击和模型信号。
        auto target = pointerDown;
        pointerDown = QPersistentModelIndex();
        if (!target.isValid() || target != hovered || !(target.flags() & Qt::ItemIsEnabled))
            return true;
        QPointer<Settings> alive(this);
        dispatching = true;
        QMouseEvent press(QEvent::MouseButtonPress, point, global,
                          Qt::LeftButton, Qt::LeftButton, mouse->modifiers());
        QApplication::sendEvent(obj, &press);
        if (!alive) return true;
        if (mouse->pos() != point) {
            QMouseEvent release(QEvent::MouseButtonRelease, point, global,
                                Qt::LeftButton, mouse->buttons(), mouse->modifiers());
            QApplication::sendEvent(obj, &release);
            if (!alive) return true;
            dispatching = false;
            return true;
        }
        dispatching = false;
    }
    return false;
}
}
