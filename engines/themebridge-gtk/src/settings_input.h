// SPDX-License-Identifier: LGPL-2.1-or-later
// 只在识别出候选分组后读取当前主题。未启用主题和旧版资源保持原生行为。
#pragma once
#include <dlfcn.h>
#include <glib/gstdio.h>

#if GTK_MAJOR_VERSION >= 4
#define TB_FOLDER "gtk-4.0"
#define TB_MARKER "tb_profile_loaded"
#else
#define TB_FOLDER "gtk-3.0"
#define TB_MARKER "tb_tab_checked_active"
#endif

typedef struct {
    gint gap, icon_size, row_gap;
} TbNav;

typedef struct {
    TbNav horizontal, vertical;
    gint action_spacing, button_spacing, indicator_size, control_height, column_spacing;
    gint title_height, combo_width, spin_width, action_height, button_padding_y;
    gboolean spin_steps;
} TbLayout;

typedef struct {
    gchar *name;
    GtkCssProvider *provider;
    TbLayout layout;
    gboolean dark;
} TbTheme;

static GSettings *tb_settings(const gchar *schema_id)
{
    GSettingsSchemaSource *source = g_settings_schema_source_get_default();
    if (!source)
        return NULL;
    g_autoptr(GSettingsSchema) schema = g_settings_schema_source_lookup(source, schema_id, TRUE);
    return schema ? g_settings_new_full(schema, NULL, NULL) : NULL;
}

static gchar *tb_theme_name(GtkWidget *widget, gboolean *dark)
{
    GdkRGBA marker;
    if (!gtk_style_context_lookup_color(gtk_widget_get_style_context(widget), TB_MARKER, &marker))
        return NULL;
    g_autoptr(GSettings) a11y = tb_settings("org.gnome.desktop.a11y.interface");
    if (a11y && g_settings_get_boolean(a11y, "high-contrast"))
        return NULL;
    g_autofree gchar *name = NULL;
    g_object_get(gtk_widget_get_settings(widget), "gtk-theme-name", &name,
                 "gtk-application-prefer-dark-theme", dark, NULL);
    const gchar *forced = g_getenv("GTK_THEME");
    if (forced && *forced) {
        g_auto(GStrv) parts = g_strsplit(forced, ":", 2);
        g_free(g_steal_pointer(&name));
        name = g_strdup(parts[0]);
        *dark |= g_strcmp0(parts[1], "dark") == 0;
    }
#if GTK_MAJOR_VERSION >= 4
    // libadwaita 使用叠加样式时，GTK 的设置名仍可能是 Default。
    else if (!name || g_strcmp0(name, "Default") == 0 || g_strcmp0(name, "Adwaita") == 0 ||
             g_strcmp0(name, "Adwaita-empty") == 0) {
        g_autoptr(GSettings) desktop = tb_settings("org.gnome.desktop.interface");
        if (desktop) {
            g_free(g_steal_pointer(&name));
            name = g_settings_get_string(desktop, "gtk-theme");
        }
    }
#endif
    if (!name || !g_str_has_prefix(name, "ThemeBridge-") || strlen(name) > 180)
        return NULL;
    const char *tail = name + strlen("ThemeBridge-");
    if (!*tail || tail[strspn(tail, "abcdefghijklmnopqrstuvwxyz0123456789-")])
        return NULL;
    *dark |= g_str_has_suffix(name, "-dark");
    return g_steal_pointer(&name);
}

static gchar *tb_find_resource(const gchar *name)
{
    const gchar *user = g_get_user_data_dir();
    if (g_str_has_prefix(name, "ThemeBridge-user-")) {
        g_autofree gchar *personal = g_build_filename(user, "themebridge", "themes", name,
                                                      TB_FOLDER, "navigation.ini", NULL);
        if (g_file_test(personal, G_FILE_TEST_IS_REGULAR))
            return g_steal_pointer(&personal);
        return g_build_filename(user, "themes", name, TB_FOLDER, "navigation.ini", NULL);
    }
    Dl_info info;
    if (!dladdr((void *)&tb_find_resource, &info))
        return NULL;
    g_autofree gchar *folder = g_path_get_dirname(info.dli_fname);
    return g_build_filename(folder, "..", "themes", name, TB_FOLDER, "navigation.ini", NULL);
}

static gboolean tb_load(TbTheme *theme)
{
    g_autofree gchar *path = tb_find_resource(theme->name);
    g_autoptr(GKeyFile) ini = g_key_file_new();
    GStatBuf metadata;
    if (!path || g_stat(path, &metadata) || !S_ISREG(metadata.st_mode) || metadata.st_size > 524288 ||
        !g_key_file_load_from_file(ini, path, G_KEY_FILE_NONE, NULL))
        return FALSE;
    const gint version = g_key_file_get_integer(ini, "layout", "version", NULL);
    if (version != 1)
        return FALSE;
    TbLayout *v = &theme->layout;
    const struct { const char *key; gint *slot; gint minimum; } fields[] = {
        {"horizontal-gap", &v->horizontal.gap, 0}, {"vertical-gap", &v->vertical.gap, 0},
        {"horizontal-rowGap", &v->horizontal.row_gap, 0}, {"vertical-rowGap", &v->vertical.row_gap, 0},
        {"horizontal-iconSize", &v->horizontal.icon_size, 1}, {"vertical-iconSize", &v->vertical.icon_size, 1},
        {"actionSpacing", &v->action_spacing, 0},
        {"actionHeight", &v->action_height, 1}, {"controlHeight", &v->control_height, 1},
        {"buttonSpacing", &v->button_spacing, 0}, {"columnSpacing", &v->column_spacing, 0},
        {"groupTitleHeight", &v->title_height, 1}, {"indicatorSize", &v->indicator_size, 1},
        {"comboWidth", &v->combo_width, 1}, {"spinWidth", &v->spin_width, 1}
    };
    for (guint i = 0; i < G_N_ELEMENTS(fields); ++i) {
        g_autoptr(GError) error = NULL;
        gint value = g_key_file_get_integer(ini, "layout", fields[i].key, &error);
        if (error || value < fields[i].minimum || value > 4096)
            return FALSE;
        *fields[i].slot = value;
    }
    // 旧版资源没有纵向按钮内距，继续采用原来的固定下限。
    g_autoptr(GError) padding_error = NULL;
    gint padding = g_key_file_get_integer(ini, "layout", "buttonPaddingY", &padding_error);
    v->button_padding_y = !padding_error && padding >= 0 && padding <= 4096 ? padding : -1;
    gint step = g_key_file_get_integer(ini, "layout", "spinStepWidth", NULL);
    v->spin_steps = step > 0 && step <= (v->spin_width - 1) / 2;
    g_autofree gchar *css = g_key_file_get_string(ini, "layout", theme->dark ? "dark" : "light", NULL);
    if (!css || !g_str_has_prefix(css, ".tb-navigation-horizontal") ||
        !strstr(css, ".tb-navigation-vertical") || !strstr(css, ".tb-settings-row") ||
        strchr(css, '@') || strstr(css, "url(") || v->action_height < v->control_height)
        return FALSE;
    g_autoptr(GtkCssProvider) provider = gtk_css_provider_new();
#if GTK_MAJOR_VERSION >= 4
    gtk_css_provider_load_from_string(provider, css);
#else
    if (!gtk_css_provider_load_from_data(provider, css, -1, NULL))
        return FALSE;
#endif
    theme->provider = g_steal_pointer(&provider);
    return TRUE;
}

static void tb_theme_free(gpointer data)
{
    TbTheme *theme = data;
    g_clear_object(&theme->provider);
    g_free(theme->name);
    g_free(theme);
}

static const TbLayout *tb_layout(GtkWidget *widget)
{
    gboolean dark = FALSE;
    g_autofree gchar *name = tb_theme_name(widget, &dark);
#if GTK_MAJOR_VERSION >= 4
    GdkDisplay *surface = gtk_widget_get_display(widget);
#define TB_PROVIDER(action) gtk_style_context_##action##_provider_for_display
#else
    GdkScreen *surface = gtk_widget_get_screen(widget);
#define TB_PROVIDER(action) gtk_style_context_##action##_provider_for_screen
#endif
    TbTheme *theme = g_object_get_data(G_OBJECT(surface), "themebridge-settings");
    if (theme && (!name || strcmp(theme->name, name) || theme->dark != dark)) {
        if (theme->provider)
            TB_PROVIDER(remove)(surface, GTK_STYLE_PROVIDER(theme->provider));
        g_object_set_data(G_OBJECT(surface), "themebridge-settings", NULL);
        theme = NULL;
    }
    if (!name)
        return NULL;
    if (!theme) {
        theme = g_new0(TbTheme, 1);
        theme->name = g_steal_pointer(&name);
        theme->dark = dark;
        g_object_set_data_full(G_OBJECT(surface), "themebridge-settings", theme, tb_theme_free);
        if (tb_load(theme))
            TB_PROVIDER(add)(surface, GTK_STYLE_PROVIDER(theme->provider), GTK_STYLE_PROVIDER_PRIORITY_USER + 1);
        else
            g_warning("ThemeBridge GTK %d 未找到有效的设置资源，保留原生布局。%s",
                      GTK_MAJOR_VERSION, theme->name);
    }
#undef TB_PROVIDER
    return theme->provider ? &theme->layout : NULL;
}
