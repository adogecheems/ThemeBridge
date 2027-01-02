// SPDX-License-Identifier: LGPL-2.1-or-later
// GIO 也服务于非图形程序。入口只检查已加载的 GTK，不能在 GTK 3 中引入 GTK 4。
#define _GNU_SOURCE
#include <dlfcn.h>
#include <gio/gio.h>
#include <gmodule.h>

static gboolean gtk4_linked(void)
{
    // 应用可能先打开文件再创建 GtkApplication，此时还没有 GtkWidget 类型。
    // 在已有进程符号中确认 GTK 主版本，不能主动打开 GTK 动态库。
    if (g_getenv("THEMEBRIDGE_NAVIGATION"))
        return FALSE;
    guint (*global_major)(void) = dlsym(RTLD_DEFAULT, "gtk_get_major_version");
    if (global_major && global_major() != 4)
        return FALSE;

    // 语言绑定可以按 RTLD_LOCAL 引入 GTK。仅查询与控件模块链接的同一份已加载库。
    void *gtk = dlopen("libgtk-4.so.1", RTLD_LAZY | RTLD_LOCAL | RTLD_NOLOAD);
    if (!gtk)
        return FALSE;
    guint (*major)(void) = dlsym(gtk, "gtk_get_major_version");
    gboolean gtk4 = major && major() == 4 && dlsym(gtk, "gtk_widget_get_type");
    dlclose(gtk);
    return gtk4;
}

G_MODULE_EXPORT void g_io_module_load(GIOModule *module G_GNUC_UNUSED)
{
    Dl_info info;
    if (!gtk4_linked() || !dladdr((void *)&gtk4_linked, &info))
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
