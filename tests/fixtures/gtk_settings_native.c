// SPDX-License-Identifier: GPL-3.0-or-later
// 独立 C 宿主通过常规 GtkApplication 启动，既不链接引擎也不调用接管函数。
#include <gtk/gtk.h>

static GtkWidget *group, *item, *icon, *content, *other;
static int result = 1;
static gboolean want_managed;

#if GTK_MAJOR_VERSION >= 4
#define append(parent, child) gtk_box_append(GTK_BOX(parent), child)
#define set_class(w, name) gtk_widget_add_css_class(w, name)
#define has_class(w, name) gtk_widget_has_css_class(w, name)
#else
#define append(parent, child) gtk_container_add(GTK_CONTAINER(parent), child)
#define set_class(w, name) gtk_style_context_add_class(gtk_widget_get_style_context(w), name)
#define has_class(w, name) gtk_style_context_has_class(gtk_widget_get_style_context(w), name)
#endif

static gboolean verify(gpointer data)
{
    gboolean managed = has_class(group, "tb-navigation-horizontal");
    gboolean unrelated = has_class(other, "tb-navigation-horizontal");
    gtk_toggle_button_set_active(GTK_TOGGLE_BUTTON(item), TRUE);
    gtk_widget_set_sensitive(item, FALSE);
    gboolean disabled = has_class(item, "tb-selected-disabled") ||
                        has_class(item, "tb-selected-disabled-inactive");
    gint gap = gtk_box_get_spacing(GTK_BOX(content));
    gint image = gtk_image_get_pixel_size(GTK_IMAGE(icon));
    gint rows = gtk_box_get_spacing(GTK_BOX(group));
    g_print("GTK %u.%u 受管=%d 旁组=%d 禁用=%d 图文=%d 图标=%d 行距=%d\n",
            gtk_get_major_version(), gtk_get_minor_version(), managed, unrelated, disabled, gap, image, rows);
    result = (managed != want_managed || unrelated || disabled != managed
              || gap != (managed ? 8 : 29) || image != (managed ? 16 : 27)
              || rows != (managed ? 2 : 23));
    g_application_quit(G_APPLICATION(data));
    return G_SOURCE_REMOVE;
}

static void activate(GtkApplication *app, gpointer unused G_GNUC_UNUSED)
{
    GtkWidget *window = gtk_application_window_new(app);
    GtkWidget *page = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 9);
    group = gtk_box_new(GTK_ORIENTATION_VERTICAL, 23);
    other = gtk_box_new(GTK_ORIENTATION_VERTICAL, 23);
    set_class(group, "navigation-sidebar");
    set_class(other, "navigation-sidebar");
    item = gtk_toggle_button_new();
    content = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 29);
#if GTK_MAJOR_VERSION >= 4
    icon = gtk_image_new_from_icon_name("folder-symbolic");
    gtk_window_set_child(GTK_WINDOW(window), page);
    gtk_button_set_child(GTK_BUTTON(item), content);
#else
    icon = gtk_image_new_from_icon_name("folder-symbolic", GTK_ICON_SIZE_BUTTON);
    gtk_container_add(GTK_CONTAINER(window), page);
    gtk_container_add(GTK_CONTAINER(item), content);
#endif
    gtk_image_set_pixel_size(GTK_IMAGE(icon), 27);
    append(content, icon);
    append(content, gtk_label_new("偏好"));
    append(group, item);
    append(other, gtk_toggle_button_new_with_label("不含图标"));
    append(page, group);
    append(page, other);
#if GTK_MAJOR_VERSION < 4
    gtk_widget_show_all(window);
#endif
    gtk_window_present(GTK_WINDOW(window));
    g_timeout_add(100, verify, app);
}

int main(int argc, char **argv)
{
    want_managed = argc == 2 && g_str_equal(argv[1], "managed");
    if (g_getenv("TB_TEST_EARLY_GIO")) {
        g_vfs_get_default();
        if (g_str_equal(g_getenv("TB_TEST_EARLY_GIO"), "dispatch"))
            g_main_context_iteration(NULL, FALSE);
        if (g_type_from_name("GtkWidget") || gtk_get_major_version() != GTK_MAJOR_VERSION)
            return 3;
    }
    GtkApplication *app = gtk_application_new(NULL, G_APPLICATION_NON_UNIQUE);
    g_signal_connect(app, "activate", G_CALLBACK(activate), NULL);
    int code = g_application_run(G_APPLICATION(app), 1, argv);
    g_object_unref(app);
    return code ? code : result;
}
