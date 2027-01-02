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

static gboolean install_hook(gpointer deferred)
{
    guint signal = g_signal_lookup("realize", GTK_TYPE_WIDGET);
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
    else if (g_signal_lookup("realize", GTK_TYPE_WIDGET))
        install_hook(NULL);
    else
        // 在 GtkWidget 的类初始化期间，GIO 可能先于 realize 信号加载。
        g_idle_add_full(G_PRIORITY_HIGH, install_hook, GINT_TO_POINTER(1), NULL);
    g_once_init_leave(&installed, 1);
}
