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
#include <QTimer>
#include <QtMath>
#include "../common/navigationglyphs.h"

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

// 一个 QApplication 只有一个正在工作的样式。切换时先归还旧视图，再按新规则安装。
static ThemeBridgeNavigation::Page current;

const QJsonObject &currentLayout()
{
    return current.layout;
}

void publish(const ThemeBridgeColors &colors, bool refresh)
{
    const auto next = ThemeBridgeNavigation::resolve(colors);
    if (next.navigation == current.navigation && next.layout == current.layout) return;
    QList<QPointer<QListView>> views;
    if (refresh) {
        for (auto widget : QApplication::allWidgets())
            if (auto view = qobject_cast<QListView *>(widget)) views.append(view);
        current = {};
        for (const auto &view : views)
            if (auto settings = lookup(view)) settings->restore();
    }
    current = next;
    for (const auto &view : views) {
        if (!view) continue;
        install(view);
        view->updateGeometry();
        view->viewport()->update();
    }
}

Settings *lookup(const QWidget *widget)
{
    if (!widget) return nullptr;
    return static_cast<Settings *>(widget->property(key).value<QObject *>());
}

const QJsonObject *controlLayout(const QWidget *widget)
{
    const auto &layout = current.layout;
    return widget && layout.value("version").toInt() == 2
        && widget->property("_themeBridgeSettingsControl").toBool() ? &layout : nullptr;
}

const Surface *settingsPaint()
{
    const auto &layout = current.layout;
    if (layout.isEmpty()) return nullptr;
    static QJsonObject previous;
    static Surface surface{};
    const auto paint = layout.value("paint").toObject();
    if (paint.isEmpty()) return nullptr;
    if (paint != previous) {
        auto color = [&paint](const char *key) { return QColor(paint.value(key).toString()); };
        surface = {color("window"), color("card"), color("text"), color("button"), color("border"),
                   color("accent"), color("onAccent"), paint.value("radius").toInt(),
                   paint.value("cardRadius").toInt(), paint.value("stroke").toInt()};
        previous = paint;
    }
    return &surface;
}

const Surface *controlPaint(const QWidget *widget)
{
    auto paint = settingsPaint();
    return paint && controlLayout(widget) ? paint : nullptr;
}

QColor Surface::background(bool primary, bool hover, bool pressed) const
{
    auto fill = primary ? accent : button;
    if (!hover && !pressed) return fill;
    const auto target = primary ? onAccent : text;
    const int weight = pressed ? 18 : 8;
    auto mix = [weight](int a, int b) { return (a * (100 - weight) + b * weight + 50) / 100; };
    return QColor(mix(fill.red(), target.red()), mix(fill.green(), target.green()), mix(fill.blue(), target.blue()));
}

void install(QWidget *widget)
{
    if (current.navigation.isEmpty() || lookup(widget)) return;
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
        if (managedHeight && view->maximumHeight() == managedHeight) view->setMaximumHeight(QWIDGETSIZE_MAX);
        managedHeight = 0;
        view->setMinimumHeight(qBound(originalMinimum.height(), height, view->maximumHeight()));
        // 图标模式的视口提示会额外预留滚动条。单行自适应且由内容决定上限时按行框申请。
        if (view->sizePolicy().verticalPolicy() == QSizePolicy::Maximum
            && view->sizeAdjustPolicy() == QAbstractScrollArea::AdjustToContents
            && view->maximumHeight() == QWIDGETSIZE_MAX && view->minimumHeight() == height) {
            managedHeight = height;
            view->setMaximumHeight(height);
        }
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
    const auto row = current.navigation.value(horizontal ? "horizontal" : "vertical").toObject();
    values = row.value("values").toObject();
    states = row.value("states").toObject();
    view->setProperty(key, QVariant::fromValue<QObject *>(this));
    if (const auto paint = settingsPaint()) {
        auto viewport = view->viewport();
        originalPalette = viewport->testAttribute(Qt::WA_SetPalette) ? viewport->palette() : QPalette();
        auto palette = viewport->palette();
        palette.setColor(QPalette::Base, paint->window);
        palette.setColor(QPalette::Window, paint->window);
        viewport->setPalette(palette);
    }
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
    if (horizontal && !current.layout.isEmpty()) installForm();
    connect(view->model(), &QAbstractItemModel::dataChanged, this,
            [this](const QModelIndex &, const QModelIndex &, const QVector<int> &roles) {
                painted.clear();
                if (roles.isEmpty() || roles.contains(Qt::DisplayRole) || roles.contains(Qt::FontRole))
                    requestSize();
            });
    auto invalidate = [this] { painted.clear(); };
    connect(view->model(), &QAbstractItemModel::modelReset, this, invalidate);
    connect(view->model(), &QAbstractItemModel::layoutChanged, this, invalidate);
    connect(view->model(), &QAbstractItemModel::rowsInserted, this, invalidate);
    connect(view->model(), &QAbstractItemModel::rowsRemoved, this, invalidate);
    view->installEventFilter(this);
    // 无按键时也保留真实位置。原生悬停标志经过 QPoint 舍入，双倍下会跨过命中边缘。
    if (!view->viewport()->hasMouseTracking()) {
        view->viewport()->setMouseTracking(true);
        view->viewport()->setProperty("_themeBridgeNavigationTracking", true);
    }
    view->viewport()->installEventFilter(this);
}

void Settings::installForm()
{
    auto page = view->parentWidget();
    QWidget *content = nullptr;
    QLayout *columns = nullptr;
    if (auto split = qobject_cast<QSplitter *>(page)) {
        content = split->widget(1);
        page = split->parentWidget();
    } else if (auto layout = container(page ? page->layout() : nullptr, view)) {
        columns = layout;
        if (layout->count() > 1) content = layout->itemAt(1)->widget();
    }
    if (!content || !page || !page->layout()) return;
    form = new SettingsLayout(page, content, columns);
    page->installEventFilter(this);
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
    if (const auto paint = settingsPaint()) {
        auto viewport = view->viewport();
        if (viewport->palette().base().color() == paint->window)
            viewport->setPalette(originalPalette);
    }
    if (delegate && view->itemDelegate() == delegate)
        view->setItemDelegate(originalDelegate);
    view->setSpacing(originalSpacing);
    if (managedWidth && view->maximumWidth() == managedWidth)
        view->setMaximumWidth(QWIDGETSIZE_MAX);
    if (managedHeight && view->maximumHeight() == managedHeight)
        view->setMaximumHeight(QWIDGETSIZE_MAX);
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

using TextSize = ThemeBridgeGlyphs::Line;

static TextSize textSize(const QFont &font, int dpi, const QString &text, bool roundPositions)
{
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
    auto shaped = ThemeBridgeGlyphs::shape(font, dpi, text, roundPositions);
    if (shaped.layout) return shaped;
#else
    Q_UNUSED(dpi)
    Q_UNUSED(roundPositions)
#endif
    QTextLayout fallback(text, font);
    fallback.beginLayout();
    auto line = fallback.createLine();
    if (line.isValid()) line.setNumColumns(text.size());
    fallback.endLayout();
    if (!line.isValid()) return {};
    return {qCeil(line.naturalTextWidth()), qCeil(line.ascent() + line.descent()), line.ascent()};
}

static TextSize measure(const QFont &font, int dpi, const QString &text, bool roundPositions = true)
{
    // 大小请求、子区域查询与绘制复用同一逻辑行框。
    static QCache<QString, TextSize> cache(64);
    const auto id = font.key() + QChar(0) + QString::number(dpi) + QChar(roundPositions ? 1 : 0) + text;
    if (auto request = cache.object(id)) return *request;
    auto request = textSize(font, dpi, text, roundPositions);
    if (id.size() <= 1024) cache.insert(id, new TextSize(request));
    return request;
}

static QFont labelFont(const QStyleOptionViewItem &item)
{
    auto font = item.font;
    // 导航标签沿用设置按钮的强调字重。模型显式指定字体时优先尊重其选择。
    if (font.weight() == QFont::Normal && !item.index.data(Qt::FontRole).isValid())
        font.setBold(true);
    return font;
}

static bool inheritedFormLabel(const QWidget *widget, const QString &text)
{
    return widget && !widget->testAttribute(Qt::WA_SetFont) && !widget->testAttribute(Qt::WA_SetPalette)
        && !widget->testAttribute(Qt::WA_SetStyle) && !widget->testAttribute(Qt::WA_StyleSheetTarget)
        && ThemeBridgeGlyphs::inheritedRow(widget->font(), text) && !text.contains('&');
}

QSize textRequest(const QFont &font, int dpi, const QString &text, const QWidget *formAction)
{
    const auto box = measure(font, dpi, text, !inheritedFormLabel(formAction, text));
    return {box.width, box.height};
}

bool drawFormLabel(QPainter *p, const QWidget *widget, const QString &text, const QRect &rect,
                   Qt::LayoutDirection direction, Qt::Alignment alignment, const QColor &ink)
{
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
    // Qt 可能对已匹配的可变粗体再次合成加粗。整行交给统一排版，保留混排回退。
    if (!inheritedFormLabel(widget, text)) return false;
    const auto line = measure(p->font(), p->fontMetrics().fontDpi(), text, false);
    if (!line.layout || line.width > rect.width() || line.height > rect.height()) return false;
    PangoRectangle bounds;
    pango_layout_get_pixel_extents(line.layout.data(), &bounds, nullptr);
    if (bounds.x < 0 || bounds.y < 0 || bounds.x + bounds.width > line.width
        || bounds.y + bounds.height > line.height) return false;
    const auto image = ThemeBridgeGlyphs::raster(line, p->device()->devicePixelRatioF(), ink);
    if (image.isNull()) return false;
    const auto box = QStyle::alignedRect(direction, alignment, QSize(line.width, line.height), rect);
    p->save();
    p->setClipRect(rect, Qt::IntersectClip);
    p->drawImage(box.topLeft(), image);
    p->restore();
    return true;
#else
    Q_UNUSED(p)
    Q_UNUSED(widget)
    Q_UNUSED(text)
    Q_UNUSED(rect)
    Q_UNUSED(direction)
    Q_UNUSED(alignment)
    Q_UNUSED(ink)
    return false;
#endif
}

// 字形和基线由同一份排版结果提供。Qt 5 与 Qt 6 原生文字图集会先取整字号与装饰线位置。
static void drawLabel(QPainter *p, const Boxes &box, const QStyleOptionViewItem &item, bool horizontal)
{
    p->setClipRect(box.label, Qt::IntersectClip);
    auto line = measure(labelFont(item), item.fontMetrics.fontDpi(), item.text);
    auto origin = [&](qreal advance) {
        const qreal spare = box.label.width() - advance;
        const qreal offset = horizontal ? (item.direction == Qt::RightToLeft ? spare : 0) : spare / 2;
        return box.label.x() + offset;
    };
#ifdef THEMEBRIDGE_NAVIGATION_PANGO
    auto raster = ThemeBridgeGlyphs::raster(line, p->device()->devicePixelRatioF(), p->pen().color());
    if (!raster.isNull()) {
        p->drawImage(QPointF(origin(line.width), box.label.y()), raster);
        return;
    }
#endif
    p->drawText(QPointF(origin(QFontMetricsF(p->font()).horizontalAdvance(item.text)), box.baseline), item.text);
}

Boxes Settings::boxes(const QStyleOptionViewItem &item) const
{
    int focusInset = metric("focusInset");
    int safe = qMax(metric("stroke"), focusInset + metric("focusWidth"));
    int px = qMax(metric("paddingX"), safe);
    int py = qMax(metric("paddingY"), safe);
    int side = metric("iconSize");
    int before = side + metric("gap");
    auto dimensions = measure(labelFont(item), item.fontMetrics.fontDpi(), item.text);
    int width = dimensions.width;
    int line = dimensions.height;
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
    b.baseline = b.label.y() + dimensions.baseline;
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
    ThemeBridgeSymbols::paintNavigation(item.icon, p, b.icon, color(paint.contains("icon") ? "icon" : "text"));
    p->setFont(labelFont(item));
    p->setPen(color("text"));
    drawLabel(p, b, item, horizontal);
    if (p->device() == view->viewport() && item.index.isValid()
        && item.rect.intersects(view->viewport()->rect()) && !b.label.isEmpty())
        painted.insert(item.index.row(), {item.rect, b.baseline});
    p->restore();
}

// 只读取视口上一次绘制的基线。滚动后未重绘的项目、离屏测量和过期行框均不作证据。
double Settings::paintedBaseline(int row) const
{
    auto it = painted.constFind(row);
    if (it == painted.cend() || !view->model() || !view->isVisible()) return -1;
    auto index = view->model()->index(row, view->modelColumn(), view->rootIndex());
    return index.isValid() && view->visualRect(index) == it->rect ? it->baseline : -1;
}

bool Settings::eventFilter(QObject *obj, QEvent *event)
{
    if (form && obj == form->parent()) {
        // 整页字体传播结束后，先撤回旧下限，再读取新的控件自然请求。
        if (event->type() == QEvent::FontChange)
            QTimer::singleShot(0, this, [this] {
                if (!form) return;
                form->restore();
                installForm();
            });
        return false;
    }
    if (event->type() == QEvent::Resize || event->type() == QEvent::Hide
        || event->type() == QEvent::FontChange || event->type() == QEvent::LayoutDirectionChange)
        painted.clear();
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
