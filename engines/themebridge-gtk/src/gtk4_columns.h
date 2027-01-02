// SPDX-License-Identifier: LGPL-2.1-or-later
// GtkColumnView 自己处理抓手命中、限位、排序与列重排。只校正拖动中的整数舍入。
#pragma once
#include <math.h>

typedef struct {
    GtkColumnViewColumn *column;
    GtkWidget *title;
    GtkAdjustment *scroll;
    GtkNative *native;
    double origin, offset;
    int direction, width, saved, last;
    gboolean expand;
} TbResize;

#define TB_RESIZE "themebridge-column-resize"

static void tb_resize_free(gpointer data)
{
    TbResize *resize = data;
    g_object_unref(resize->column);
    g_object_unref(resize->title);
    g_clear_object(&resize->scroll);
    g_free(resize);
}

static gboolean tb_resize_valid(TbResize *resize, GtkWidget *header)
{
    GtkColumnView *view = gtk_column_view_column_get_column_view(resize->column);
    return header && view && gtk_widget_get_parent(header) == GTK_WIDGET(view) &&
           gtk_widget_get_native(header) == resize->native &&
           gtk_widget_get_parent(resize->title) == header && gtk_widget_get_mapped(resize->title) &&
           gtk_column_view_column_get_resizable(resize->column) &&
           gtk_column_view_column_get_visible(resize->column) &&
           gtk_scrollable_get_hadjustment(GTK_SCROLLABLE(view)) == resize->scroll &&
           (!resize->scroll || gtk_adjustment_get_value(resize->scroll) == resize->offset);
}

static void tb_resize_update(GtkGestureDrag *drag, double dx, double dy G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    TbResize *resize = g_object_get_data(G_OBJECT(drag), TB_RESIZE);
    if (!resize)
        return;
    GtkWidget *header = gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(drag));
    graphene_rect_t box;
    if (!isfinite(dx) || !tb_resize_valid(resize, header) ||
        !gtk_widget_compute_bounds(header, GTK_WIDGET(resize->native), &box)) {
        g_object_set_data(G_OBJECT(drag), TB_RESIZE, NULL);
        return;
    }

    // 变换到局部坐标时，410 可能读回 409.99997。右起布局在展开列耗尽后还会
    // 平移整个表头。始终从按下时的实际分配与同一窗口内的相对位移重算。
    int actual = gtk_column_view_column_get_fixed_width(resize->column);
    if (actual < 0 || (actual == resize->saved && resize->last < 0))
        return;
    double requested = resize->width + resize->direction * (dx + box.origin.x - resize->origin);
    int minimum;
    gtk_widget_measure(resize->title, GTK_ORIENTATION_HORIZONTAL, -1, &minimum, NULL, NULL, NULL);
    if (!isfinite(requested) || requested < minimum || requested > G_MAXINT)
        return;
    int logical = (int)(requested + 0.5);
    if (ABS(logical - actual) > 1)
        return;
    resize->last = logical;
    if (logical != actual)
        gtk_column_view_column_set_fixed_width(resize->column, logical);
}

static void tb_resize_end(GtkGestureDrag *drag, double dx G_GNUC_UNUSED, double dy G_GNUC_UNUSED,
                          gpointer data G_GNUC_UNUSED)
{
    g_object_set_data(G_OBJECT(drag), TB_RESIZE, NULL);
}

static void tb_resize_cancel(GtkGesture *drag, GdkEventSequence *sequence G_GNUC_UNUSED,
                             gpointer data G_GNUC_UNUSED)
{
    TbResize *resize = g_object_steal_data(G_OBJECT(drag), TB_RESIZE);
    if (!resize)
        return;
    if (resize->last >= 0 && tb_resize_valid(resize, gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(drag))) &&
        gtk_column_view_column_get_fixed_width(resize->column) == resize->last) {
        gtk_column_view_column_set_fixed_width(resize->column, resize->saved);
        gtk_column_view_column_set_expand(resize->column, resize->expand);
    }
    tb_resize_free(resize);
}

static TbResize *tb_resize_target(GtkWidget *header, GtkColumnView *view, double x)
{
    GListModel *columns = gtk_column_view_get_columns(view);
    GtkWidget *title = gtk_widget_get_first_child(header);
    gboolean rtl = gtk_widget_get_direction(header) == GTK_TEXT_DIR_RTL;
    GtkWidget *target = NULL;
    GtkColumnViewColumn *field = NULL;
    int threshold;
    g_object_get(gtk_widget_get_settings(header), "gtk-dnd-drag-threshold", &threshold, NULL);
    double nearest = G_MAXDOUBLE;
    int width = 0;
    for (guint i = 0; i < g_list_model_get_n_items(columns); ++i) {
        g_autoptr(GtkColumnViewColumn) column = g_list_model_get_item(columns, i);
        if (!gtk_column_view_column_get_visible(column))
            continue;
        while (title && !gtk_widget_get_mapped(title))
            title = gtk_widget_get_next_sibling(title);
        if (!title)
            return NULL;
        graphene_rect_t box;
        if (gtk_column_view_column_get_resizable(column) &&
            gtk_widget_compute_bounds(title, header, &box) && box.size.width > 0) {
            double distance = fabs(x - box.origin.x - (rtl ? 0 : box.size.width));
            if (distance < nearest) {
                nearest = distance;
                field = column;
                target = title;
                width = (int)(box.size.width + 0.5);
            }
        }
        title = gtk_widget_get_next_sibling(title);
    }
    for (; title; title = gtk_widget_get_next_sibling(title))
        if (gtk_widget_get_mapped(title))
            return NULL;

    GtkNative *native = gtk_widget_get_native(header);
    graphene_rect_t origin;
    if (!target || nearest > threshold || !native ||
        !gtk_widget_compute_bounds(header, GTK_WIDGET(native), &origin) || !tb_layout(GTK_WIDGET(view)))
        return NULL;
    TbResize *resize = g_new0(TbResize, 1);
    resize->column = g_object_ref(field);
    resize->title = g_object_ref(target);
    resize->scroll = gtk_scrollable_get_hadjustment(GTK_SCROLLABLE(view));
    if (resize->scroll) {
        g_object_ref(resize->scroll);
        resize->offset = gtk_adjustment_get_value(resize->scroll);
    }
    resize->native = native;
    resize->origin = origin.origin.x;
    resize->direction = rtl ? -1 : 1;
    resize->width = width;
    resize->saved = gtk_column_view_column_get_fixed_width(field);
    resize->expand = gtk_column_view_column_get_expand(field);
    resize->last = -1;
    return resize;
}

static gboolean tb_drag_begin(GSignalInvocationHint *hint G_GNUC_UNUSED, guint count G_GNUC_UNUSED,
                              const GValue *args, gpointer data G_GNUC_UNUSED)
{
    GtkGestureDrag *drag = g_value_get_object(args);
    GtkWidget *header = gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(drag));
    double x = g_value_get_double(args + 1);
    if (!header || !GTK_IS_COLUMN_VIEW(gtk_widget_get_parent(header)) ||
        g_strcmp0(gtk_widget_get_css_name(header), "header") || !isfinite(x))
        return TRUE;
    TbResize *resize = tb_resize_target(header, GTK_COLUMN_VIEW(gtk_widget_get_parent(header)), x);
    if (resize) {
        if (!g_object_get_data(G_OBJECT(drag), "themebridge-column-watch")) {
            g_signal_connect_after(drag, "drag-update", G_CALLBACK(tb_resize_update), NULL);
            g_signal_connect_after(drag, "drag-end", G_CALLBACK(tb_resize_end), NULL);
            g_signal_connect(drag, "cancel", G_CALLBACK(tb_resize_cancel), NULL);
            g_object_set_data(G_OBJECT(drag), "themebridge-column-watch", GINT_TO_POINTER(1));
        }
        g_object_set_data_full(G_OBJECT(drag), TB_RESIZE, resize, tb_resize_free);
    }
    return TRUE;
}

static void tb_columns_install(void)
{
    g_autoptr(GTypeClass) type = g_type_class_ref(GTK_TYPE_GESTURE_DRAG);
    guint signal = g_signal_lookup("drag-begin", GTK_TYPE_GESTURE_DRAG);
    if (signal)
        g_signal_add_emission_hook(signal, 0, tb_drag_begin, NULL, NULL);
}
