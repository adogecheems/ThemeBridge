// SPDX-License-Identifier: LGPL-2.1-or-later
// GTK 3 的开关和标签内部节点不会稳定地向样式表提供 :active。
// 只添加独立的样式类，不写控件状态，不截取事件，也不接管点击、拖动或焦点。
#include <gtk/gtk.h>

#define PRESSED "themebridge-pressed"

static void reset_press(GtkWidget *widget, gpointer data G_GNUC_UNUSED)
{
    gtk_style_context_remove_class(gtk_widget_get_style_context(widget), PRESSED);
}

static void grab_changed(GtkWidget *widget, gboolean was_grabbed G_GNUC_UNUSED, gpointer data)
{
    reset_press(widget, data);
}

static void check_sensitive(GtkWidget *widget, GtkStateFlags previous G_GNUC_UNUSED, gpointer data)
{
    if (!gtk_widget_is_sensitive(widget))
        reset_press(widget, data);
}

static void after_event(GtkWidget *widget, GdkEvent *event, gpointer data)
{
    if (event->type == GDK_GRAB_BROKEN || event->type == GDK_TOUCH_CANCEL) {
        reset_press(widget, data);
        return;
    }
    if (event->type != GDK_BUTTON_PRESS && event->type != GDK_BUTTON_RELEASE)
        return;
    if (event->button.button != GDK_BUTTON_PRIMARY)
        return;
    if (event->type == GDK_BUTTON_RELEASE) {
        reset_press(widget, data);
        return;
    }
    // 标签页中的关闭按钮、正文控件等也可能向上冒泡。
    if (gtk_get_event_widget(event) != widget || !gtk_widget_is_sensitive(widget)
            || !gtk_widget_get_mapped(widget))
        return;
    GtkStyleContext *style = gtk_widget_get_style_context(widget);
    GdkRGBA marker;
    if (gtk_style_context_lookup_color(style, "tb_tab_checked_active", &marker))
        gtk_style_context_add_class(style, PRESSED);
}

static gboolean on_realize(GSignalInvocationHint *hint G_GNUC_UNUSED, guint count G_GNUC_UNUSED,
                           const GValue *args, gpointer data G_GNUC_UNUSED)
{
    GtkWidget *widget = g_value_get_object(args);
    if (!GTK_IS_SWITCH(widget) && !GTK_IS_NOTEBOOK(widget))
        return TRUE;
    // 同一控件可多次销毁和重建窗口，信号只接入一次。
    if (g_signal_handler_find(widget, G_SIGNAL_MATCH_FUNC, 0, 0, NULL, after_event, NULL))
        return TRUE;
    g_signal_connect(widget, "event-after", G_CALLBACK(after_event), NULL);
    g_signal_connect(widget, "unmap", G_CALLBACK(reset_press), NULL);
    g_signal_connect(widget, "grab-notify", G_CALLBACK(grab_changed), NULL);
    g_signal_connect(widget, "state-flags-changed", G_CALLBACK(check_sensitive), NULL);
    return TRUE;
}

G_MODULE_EXPORT void gtk_module_init(gint *argc G_GNUC_UNUSED, gchar ***argv G_GNUC_UNUSED)
{
    gpointer klass = g_type_class_ref(GTK_TYPE_WIDGET);
    g_signal_add_emission_hook(g_signal_lookup("realize", GTK_TYPE_WIDGET), 0, on_realize, NULL, NULL);
    g_type_class_unref(klass);
}
