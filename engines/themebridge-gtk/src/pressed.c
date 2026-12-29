// SPDX-License-Identifier: LGPL-2.1-or-later
// GTK 3 的开关和标签内部节点不会稳定地向样式表提供 :active。
// 补齐按住样式、焦点线和文件名间距，不截取事件或移动输入焦点。
#include <gtk/gtk.h>

#define FILE_PADDING "themebridge-file-padding"
#define PRESSED "themebridge-pressed"
#define LAST_KEY "themebridge-last-key"
#define FOCUS_TIMEOUT "themebridge-focus-timeout"
#define FOCUS_DURATION_MS 3000

static gboolean uses_themebridge(GtkWidget *widget)
{
    GdkRGBA marker;
    return gtk_style_context_lookup_color(gtk_widget_get_style_context(widget),
                                          "tb_tab_checked_active", &marker);
}

static void cancel_timeout(gpointer id)
{
    g_source_remove(GPOINTER_TO_UINT(id));
}

static void focus_changed(GtkWindow *window, GtkWidget *focus G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    g_object_set_data(G_OBJECT(window), FOCUS_TIMEOUT, NULL);
}

static gboolean hide_mouse_focus(gpointer data)
{
    GtkWindow *window = data;
    GtkWidget *focus = gtk_window_get_focus(window);
    g_object_steal_data(G_OBJECT(window), FOCUS_TIMEOUT);
    if (GTK_IS_BUTTON(focus) && gtk_window_get_focus_visible(window) && uses_themebridge(focus)) {
        // GTK 3 的属性通知不会主动刷新按钮。
        gtk_widget_queue_draw(focus);
        gtk_window_set_focus_visible(window, FALSE);
    }
    return G_SOURCE_REMOVE;
}

// GTK 4 默认从最近一次按键算起保留约三秒。GTK 3 的焦点线会一直保留。
// 仅在键盘导航后改用鼠标点按钮时补上剩余时长，再次按键或改选控件会取消计时。
static void focus_event(GtkWidget *widget, GdkEvent *event, gpointer data G_GNUC_UNUSED)
{
    if (GTK_IS_WINDOW(widget)) {
        if (event->type == GDK_KEY_PRESS || event->type == GDK_KEY_RELEASE) {
            g_object_set_data(G_OBJECT(widget), FOCUS_TIMEOUT, NULL);
            g_object_set_data(G_OBJECT(widget), LAST_KEY, GUINT_TO_POINTER(event->key.time));
        }
        return;
    }
    if (event->type != GDK_BUTTON_PRESS || event->button.button != GDK_BUTTON_PRIMARY
            || gtk_get_event_widget(event) != widget || !gtk_widget_has_visible_focus(widget)
            || !gtk_widget_get_focus_on_click(widget) || !uses_themebridge(widget))
        return;

    GObject *window = G_OBJECT(gtk_widget_get_toplevel(widget));
    guint32 key = GPOINTER_TO_UINT(g_object_get_data(window, LAST_KEY));
    if (!key || g_object_get_data(window, FOCUS_TIMEOUT))
        return;
    guint32 elapsed = event->button.time - key;
    if (elapsed >= FOCUS_DURATION_MS) {
        hide_mouse_focus(window);
        return;
    }
    guint id = g_timeout_add(FOCUS_DURATION_MS - elapsed, hide_mouse_focus, window);
    g_object_set_data_full(window, FOCUS_TIMEOUT, GUINT_TO_POINTER(id), cancel_timeout);
}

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
    if (uses_themebridge(widget))
        gtk_style_context_add_class(gtk_widget_get_style_context(widget), PRESSED);
}

// GtkCellRenderer 不接受 CSS 内边距。文件图标已留出 6px 间距，文件名
// 再加 2px 会挤开图文，也会让中日韩文字回退时整行额外增高 4px。
static void file_padding(GtkWidget *chooser, gpointer data G_GNUC_UNUSED)
{
    GObject *name = gtk_widget_get_template_child(chooser, GTK_TYPE_FILE_CHOOSER_WIDGET,
                                                  "list_name_renderer");
    GObject *column = gtk_widget_get_template_child(chooser, GTK_TYPE_FILE_CHOOSER_WIDGET,
                                                    "list_name_column");
    if (!GTK_IS_CELL_RENDERER_TEXT(name) || !GTK_IS_TREE_VIEW_COLUMN(column))
        return;

    gboolean managed = g_object_get_data(name, FILE_PADDING) != NULL;
    gboolean enabled = uses_themebridge(chooser);
    if (managed == enabled)
        return;

    // 只接管 GTK 3 模板的原值。切回系统主题或高对比度时保留应用另行设置的值。
    int x, y;
    gtk_cell_renderer_get_padding(GTK_CELL_RENDERER(name), &x, &y);
    if (x != y || x != (managed ? 0 : 2)) {
        g_object_set_data(name, FILE_PADDING, NULL);
        return;
    }
    int padding = enabled ? 0 : 2;
    g_object_set_data(name, FILE_PADDING, GINT_TO_POINTER(enabled));
    gtk_cell_renderer_set_padding(GTK_CELL_RENDERER(name), padding, padding);
    gtk_tree_view_column_queue_resize(GTK_TREE_VIEW_COLUMN(column));
}

static gboolean on_realize(GSignalInvocationHint *hint G_GNUC_UNUSED, guint count G_GNUC_UNUSED,
                           const GValue *args, gpointer data G_GNUC_UNUSED)
{
    GtkWidget *widget = g_value_get_object(args);
    if (GTK_IS_FILE_CHOOSER_WIDGET(widget)) {
        if (!g_signal_handler_find(widget, G_SIGNAL_MATCH_FUNC, 0, 0, NULL, file_padding, NULL))
            g_signal_connect(widget, "style-updated", G_CALLBACK(file_padding), NULL);
        file_padding(widget, NULL);
        return TRUE;
    }
    if (GTK_IS_WINDOW(widget) || GTK_IS_BUTTON(widget)) {
        if (!g_signal_handler_find(widget, G_SIGNAL_MATCH_FUNC, 0, 0, NULL, focus_event, NULL)) {
            g_signal_connect(widget, "event-after", G_CALLBACK(focus_event), NULL);
            if (GTK_IS_WINDOW(widget))
                g_signal_connect(widget, "set-focus", G_CALLBACK(focus_changed), NULL);
        }
        return TRUE;
    }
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
