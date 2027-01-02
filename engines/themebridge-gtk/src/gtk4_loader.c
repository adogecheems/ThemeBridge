// SPDX-License-Identifier: LGPL-2.1-or-later
// GIO 也服务于非图形程序。入口只检查已加载的 GTK，不能在 GTK 3 中引入 GTK 4。
#define _GNU_SOURCE
#include <dlfcn.h>
#include <gio/gio.h>
#include <gmodule.h>

static gboolean supports_widget(void)
{
    if (!g_type_from_name("GtkWidget") || g_getenv("THEMEBRIDGE_NAVIGATION"))
        return FALSE;
    GModule *self = g_module_open(NULL, G_MODULE_BIND_LAZY);
    guint (*major)(void) = NULL;
    gboolean gtk4 = self && g_module_symbol(self, "gtk_get_major_version", (gpointer *)&major)
                         && major() == 4;
    if (self)
        g_module_close(self);
    return gtk4;
}

G_MODULE_EXPORT void g_io_module_load(GIOModule *module G_GNUC_UNUSED)
{
    Dl_info info;
    if (!supports_widget() || !dladdr((void *)&supports_widget, &info))
        return;
    g_autofree gchar *folder = g_path_get_dirname(info.dli_fname);
    g_autofree gchar *path = g_canonicalize_filename("../libthemebridge-gtk4.so", folder);
    GModule *backend = g_module_open(path, G_MODULE_BIND_LAZY | G_MODULE_BIND_LOCAL);
    void (*install)(void) = NULL;
    if (!backend || !g_module_symbol(backend, "themebridge_gtk4_init", (gpointer *)&install)) {
        g_warning("ThemeBridge GTK 4 设置模块不可用，保留原生布局。%s", g_module_error());
    } else {
        // GIO 可随时卸下入口。只保留持有 GTK 信号回调的后端。
        g_module_make_resident(backend);
        install();
    }
    if (backend)
        g_module_close(backend);
}

G_MODULE_EXPORT void g_io_module_unload(GIOModule *module G_GNUC_UNUSED)
{
}
