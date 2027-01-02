// SPDX-License-Identifier: LGPL-2.1-or-later
// GTK 3 的开关和标签内部节点不会稳定地向样式表提供 :active。
// 补齐按住样式、焦点线和文件名间距，不截取事件或移动输入焦点。
#define _GNU_SOURCE
#include <gtk/gtk.h>
#include "settings_runtime.h"

#define FILE_WIDTH "themebridge-file-width"
#define FILE_PADDING "themebridge-file-padding"
#define PRESSED "themebridge-pressed"
#define LAST_KEY "themebridge-last-key"
#define FOCUS_TIMEOUT "themebridge-focus-timeout"
#define FOCUS_DURATION_MS 3000
#define TREE_REMEASURE "themebridge-tree-remeasure"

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

// 文件选择器的模板子项只在 GTK 3.24 核过。入口缺失时，模块的其他功能仍可载入。
extern __typeof__(gtk_widget_get_template_child) gtk_widget_get_template_child __attribute__((weak));

static const char *file_template_error(void)
{
    if (gtk_get_major_version() != 3 || gtk_get_minor_version() != 24)
        return "文件选择器模板版本未经验证";
    if (!gtk_widget_get_template_child)
        return "文件选择器缺少 gtk_widget_get_template_child";
    return NULL;
}

static void file_fallback(GtkWidget *chooser, const char *key, const char *reason)
{
    if (g_object_get_data(G_OBJECT(chooser), key) || !uses_themebridge(chooser))
        return;
    g_object_set_data(G_OBJECT(chooser), key, GINT_TO_POINTER(1));
    g_message("ThemeBridge GTK %u.%u.%u %s，保留原生布局",
              gtk_get_major_version(), gtk_get_minor_version(), gtk_get_micro_version(), reason);
}

// GtkCellRenderer 不接受 CSS 内边距。文件图标已留出 6px 间距，文件名
// 再加 2px 会挤开图文，也会让中日韩文字回退时整行额外增高 4px。
static void file_padding(GtkWidget *chooser, gpointer data G_GNUC_UNUSED)
{
    const char *reason = file_template_error();
    if (reason) {
        file_fallback(chooser, "themebridge-template-unavailable", reason);
        return;
    }
    GObject *name = gtk_widget_get_template_child(chooser, GTK_TYPE_FILE_CHOOSER_WIDGET,
                                                  "list_name_renderer");
    GObject *column = gtk_widget_get_template_child(chooser, GTK_TYPE_FILE_CHOOSER_WIDGET,
                                                    "list_name_column");
    g_autoptr(GList) cells = GTK_IS_TREE_VIEW_COLUMN(column)
        ? gtk_cell_layout_get_cells(GTK_CELL_LAYOUT(column)) : NULL;
    if (!GTK_IS_CELL_RENDERER_TEXT(name) || !g_list_find(cells, name)) {
        file_fallback(chooser, "themebridge-name-unavailable", "文件选择器的文件名列与文字渲染器不匹配");
        return;
    }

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

// GTK 3 在映射时把设置架构的缺省位置写回分隔条。仅在缺省位置使用侧栏
// 自然宽度。记住原位置，用户拖动分隔条后不再恢复旧值。
typedef struct {
    int original;
    int applied;
} SidebarWidth;

static void reset_sidebar(GtkWidget *chooser)
{
    SidebarWidth *width = g_object_steal_data(G_OBJECT(chooser), FILE_WIDTH);
    if (!width)
        return;
    GObject *split = gtk_widget_get_template_child(chooser, GTK_TYPE_FILE_CHOOSER_WIDGET,
                                                  "browse_widgets_hpaned");
    if (GTK_IS_PANED(split) && gtk_paned_get_position(GTK_PANED(split)) == width->applied)
        gtk_paned_set_position(GTK_PANED(split), width->original);
    g_free(width);
}

static void file_sidebar(GtkWidget *chooser, gpointer data G_GNUC_UNUSED)
{
    if (!gtk_widget_get_mapped(chooser) || file_template_error())
        return;
    if (!uses_themebridge(chooser)) {
        reset_sidebar(chooser);
        return;
    }
    if (g_object_get_data(G_OBJECT(chooser), FILE_WIDTH))
        return;
    GObject *split = gtk_widget_get_template_child(chooser, GTK_TYPE_FILE_CHOOSER_WIDGET,
                                                  "browse_widgets_hpaned");
    GtkWidget *sidebar = GTK_IS_PANED(split) ? gtk_paned_get_child1(GTK_PANED(split)) : NULL;
    if (!GTK_IS_PLACES_SIDEBAR(sidebar)) {
        file_fallback(chooser, "themebridge-sidebar-unavailable", "文件选择器的侧栏结构不匹配");
        return;
    }
    GSettingsSchemaSource *source = g_settings_schema_source_get_default();
    g_autoptr(GSettingsSchema) schema = source
        ? g_settings_schema_source_lookup(source, "org.gtk.Settings.FileChooser", TRUE) : NULL;
    if (!schema || !g_settings_schema_has_key(schema, "sidebar-width")) {
        file_fallback(chooser, "themebridge-sidebar-unavailable", "文件选择器缺少侧栏宽度设置");
        return;
    }
    g_autoptr(GSettingsSchemaKey) key = g_settings_schema_get_key(schema, "sidebar-width");
    g_autoptr(GVariant) value = g_settings_schema_key_get_default_value(key);
    int position = gtk_paned_get_position(GTK_PANED(split));
    if (!g_variant_is_of_type(value, G_VARIANT_TYPE_INT32)) {
        file_fallback(chooser, "themebridge-sidebar-unavailable", "文件选择器的侧栏宽度设置类型不符");
        return;
    }
    if (position != g_variant_get_int32(value))
        return;

    int natural;
    gtk_widget_get_preferred_width(sidebar, NULL, &natural);
    if (natural <= 0 || natural >= position)
        return;
    SidebarWidth *width = g_new(SidebarWidth, 1);
    *width = (SidebarWidth){position, natural};
    g_object_set_data_full(G_OBJECT(chooser), FILE_WIDTH, width, g_free);
    gtk_paned_set_position(GTK_PANED(split), natural);
}

// unmap 的默认处理先保存分隔条位置，普通信号回调已太迟。只在文件选择器的
// 类处理器入口撤回仍由引擎设置的位置，随后交回 GTK 继续保存用户偏好。
static void file_unmap(GtkWidget *chooser)
{
    reset_sidebar(chooser);
    g_signal_chain_from_overridden_handler(chooser);
}

// GTK 3 把水平网格线额外计入行高。把行分隔状态暴露给主题，保留应用的网格线属性。
static void tree_grid(GtkTreeView *tree, GParamSpec *property G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    GtkStyleContext *context = gtk_widget_get_style_context(GTK_WIDGET(tree));
    GtkTreeViewGridLines lines = gtk_tree_view_get_grid_lines(tree);
    gboolean horizontal = lines == GTK_TREE_VIEW_GRID_LINES_HORIZONTAL || lines == GTK_TREE_VIEW_GRID_LINES_BOTH;
    if (horizontal == gtk_style_context_has_class(context, "themebridge-row-lines"))
        return;
    if (horizontal)
        gtk_style_context_add_class(context, "themebridge-row-lines");
    else
        gtk_style_context_remove_class(context, "themebridge-row-lines");
    // 窗口实现之前列可能已经缓存过行的尺寸请求。
    g_autoptr(GList) columns = gtk_tree_view_get_columns(tree);
    for (GList *it = columns; it; it = it->next)
        gtk_tree_view_column_queue_resize(GTK_TREE_VIEW_COLUMN(it->data));
}

// 首次显示时，GTK 可能在表头和单元格完成测量前分掉剩余宽度。
// GROW_ONLY 会把这部分多余宽度保留到再次显示，单独请求整表布局也不会清掉它。
static gboolean tree_remeasure(GtkWidget *widget, GdkFrameClock *clock G_GNUC_UNUSED,
                               gpointer data G_GNUC_UNUSED)
{
    GtkTreeView *tree = GTK_TREE_VIEW(widget);
    GtkAdjustment *scroll = gtk_scrollable_get_hadjustment(GTK_SCROLLABLE(tree));
    int width = gtk_widget_get_allocated_width(widget);
    if (!gtk_widget_get_mapped(widget) || !scroll || gtk_adjustment_get_page_size(scroll) != width
            || gtk_adjustment_get_upper(scroll) <= width || !uses_themebridge(widget))
        return G_SOURCE_REMOVE;

    // 真实内容或应用约束需要滚动时，保留 GTK 的分配和滚动位置。
    int natural;
    gtk_widget_get_preferred_width(widget, NULL, &natural);
    if (natural > width)
        return G_SOURCE_REMOVE;
    g_autoptr(GList) columns = gtk_tree_view_get_columns(tree);
    for (GList *it = columns; it; it = it->next) {
        GtkTreeViewColumn *column = it->data;
        if (gtk_tree_view_column_get_visible(column) && gtk_tree_view_column_get_expand(column)
                && gtk_tree_view_column_get_sizing(column) == GTK_TREE_VIEW_COLUMN_GROW_ONLY
                && gtk_tree_view_column_get_fixed_width(column) < 0)
            gtk_tree_view_column_queue_resize(column);
    }
    return G_SOURCE_REMOVE;
}

static void tree_check(GtkWidget *widget, GtkAllocation *allocation G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    GtkAdjustment *scroll = gtk_scrollable_get_hadjustment(GTK_SCROLLABLE(widget));
    if (!scroll || !gtk_widget_get_mapped(widget))
        return;
    if (gtk_adjustment_get_upper(scroll) <= gtk_adjustment_get_page_size(scroll)) {
        g_object_set_data(G_OBJECT(widget), TREE_REMEASURE, NULL);
        return;
    }
    // 同一次溢出最多触发一次列测量，避开 size-allocate 内部的递归布局。
    if (!g_object_get_data(G_OBJECT(widget), TREE_REMEASURE)) {
        g_object_set_data(G_OBJECT(widget), TREE_REMEASURE, GINT_TO_POINTER(1));
        gtk_widget_add_tick_callback(widget, tree_remeasure, NULL, NULL);
    }
}

static void tree_mapped(GtkWidget *widget, gpointer data)
{
    tree_check(widget, NULL, data);
}

static gboolean on_realize(GSignalInvocationHint *hint G_GNUC_UNUSED, guint count G_GNUC_UNUSED,
                           const GValue *args, gpointer data G_GNUC_UNUSED)
{
    GtkWidget *widget = g_value_get_object(args);
    tb_settings_realize(widget);
    if (GTK_IS_TREE_VIEW(widget)) {
        if (!g_signal_handler_find(widget, G_SIGNAL_MATCH_FUNC, 0, 0, NULL, tree_grid, NULL)) {
            g_signal_connect(widget, "notify::enable-grid-lines", G_CALLBACK(tree_grid), NULL);
            g_signal_connect_after(widget, "map", G_CALLBACK(tree_mapped), NULL);
            g_signal_connect_after(widget, "size-allocate", G_CALLBACK(tree_check), NULL);
        }
        tree_grid(GTK_TREE_VIEW(widget), NULL, NULL);
        return TRUE;
    }
    if (GTK_IS_FILE_CHOOSER_WIDGET(widget)) {
        if (!g_signal_handler_find(widget, G_SIGNAL_MATCH_FUNC, 0, 0, NULL, file_padding, NULL)) {
            g_signal_connect(widget, "style-updated", G_CALLBACK(file_padding), NULL);
            g_signal_connect(widget, "style-updated", G_CALLBACK(file_sidebar), NULL);
            g_signal_connect(widget, "map", G_CALLBACK(file_sidebar), NULL);
        }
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
    GQuark installed = g_quark_from_static_string("themebridge-gtk3-realize");
    if (g_type_get_qdata(GTK_TYPE_WIDGET, installed)) {
        g_type_class_unref(klass);
        return;
    }
    g_type_set_qdata(GTK_TYPE_WIDGET, installed, GINT_TO_POINTER(1));
    if (!file_template_error())
        g_signal_override_class_handler("unmap", GTK_TYPE_FILE_CHOOSER_WIDGET, G_CALLBACK(file_unmap));
    g_signal_add_emission_hook(g_signal_lookup("realize", GTK_TYPE_WIDGET), 0, on_realize, NULL, NULL);
    g_type_class_unref(klass);
}
