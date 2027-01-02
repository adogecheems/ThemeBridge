// SPDX-License-Identifier: LGPL-2.1-or-later
#define _GNU_SOURCE
#include <gtk/gtk.h>
#include "settings_runtime.h"
#include "gtk4_columns.h"

static gboolean on_realize(GSignalInvocationHint *hint G_GNUC_UNUSED, guint count G_GNUC_UNUSED,
                           const GValue *args, gpointer data G_GNUC_UNUSED)
{
    tb_settings_realize(g_value_get_object(args));
    return TRUE;
}

static void attach_existing(GtkWidget *node)
{
    if (!gtk_widget_get_realized(node))
        return;
    tb_settings_realize(node);
    for (GtkWidget *child = gtk_widget_get_first_child(node); child; child = gtk_widget_get_next_sibling(child))
        attach_existing(child);
}

static gboolean install_hook(gpointer deferred);

static gboolean on_display_opened(GSignalInvocationHint *hint G_GNUC_UNUSED, guint count G_GNUC_UNUSED,
                                  const GValue *args G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    // 等 GTK 完成显示初始化后再挂控件信号。本次监听只用一次。
    g_idle_add_full(G_PRIORITY_HIGH, install_hook, GINT_TO_POINTER(1), NULL);
    return FALSE;
}

static gboolean install_hook(gpointer deferred)
{
    if (!gtk_is_initialized()) {
        // 文件管理器可能先处理异步 I/O，首轮主循环并不代表 GTK 已经就绪。
        // 保留一次显示打开通知，避免轮询，也不主动打开或初始化显示。
        gpointer manager = g_type_class_ref(GDK_TYPE_DISPLAY_MANAGER);
        guint opened = g_signal_lookup("display-opened", GDK_TYPE_DISPLAY_MANAGER);
        if (opened)
            g_signal_add_emission_hook(opened, 0, on_display_opened, NULL, NULL);
        g_type_class_unref(manager);
        return G_SOURCE_REMOVE;
    }
    gpointer widget = g_type_class_ref(GTK_TYPE_WIDGET);
    guint signal = g_signal_lookup("realize", GTK_TYPE_WIDGET);
    g_type_class_unref(widget);
    if (!signal) {
        g_warning("ThemeBridge GTK 4.%u 未注册控件信号，保留原生设置布局", gtk_get_minor_version());
        return G_SOURCE_REMOVE;
    }
    tb_columns_install();
    g_signal_add_emission_hook(signal, 0, on_realize, NULL, NULL);
    if (deferred) {
        GListModel *windows = gtk_window_get_toplevels();
        for (guint i = 0; i < g_list_model_get_n_items(windows); ++i) {
            g_autoptr(GtkWidget) window = g_list_model_get_item(windows, i);
            if (window)
                attach_existing(window);
        }
    }
    return G_SOURCE_REMOVE;
}

G_MODULE_EXPORT void themebridge_gtk4_init(void)
{
    static gsize installed;
    if (!g_once_init_enter(&installed))
        return;
    if (gtk_get_major_version() != 4 || gtk_get_minor_version() < 12)
        g_warning("ThemeBridge 不支持 GTK %u.%u 的设置布局，保留原生控件",
                  gtk_get_major_version(), gtk_get_minor_version());
    else if (gtk_is_initialized() && g_type_from_name("GtkWidget") &&
             g_signal_lookup("realize", GTK_TYPE_WIDGET))
        install_hook(NULL);
    else
        // 允许 GIO 早于 GTK 初始化，等主循环开始后再核对已显示的控件。
        g_idle_add_full(G_PRIORITY_HIGH, install_hook, GINT_TO_POINTER(1), NULL);
    g_once_init_leave(&installed, 1);
}
