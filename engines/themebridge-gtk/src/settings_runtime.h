// SPDX-License-Identifier: LGPL-2.1-or-later
// 两个 GTK 主版本共用结构匹配与布局规则。先校验整个按钮组，再接管任何一项。
#pragma once
#include <pango/pangocairo.h>
#include "settings_input.h"

static GtkWidget *tb_root(GtkWidget *widget)
{
#if GTK_MAJOR_VERSION >= 4
    return GTK_WIDGET(gtk_widget_get_root(widget));
#else
    return gtk_widget_get_toplevel(widget);
#endif
}

static GList *tb_children(GtkWidget *widget)
{
#if GTK_MAJOR_VERSION >= 4
    GList *children = NULL;
    for (GtkWidget *child = gtk_widget_get_first_child(widget); child; child = gtk_widget_get_next_sibling(child))
        children = g_list_prepend(children, child);
    return g_list_reverse(children);
#else
    return GTK_IS_CONTAINER(widget) ? gtk_container_get_children(GTK_CONTAINER(widget)) : NULL;
#endif
}

static GtkWidget *tb_child(GtkWidget *widget)
{
#if GTK_MAJOR_VERSION >= 4
    if (GTK_IS_FRAME(widget))
        return gtk_frame_get_child(GTK_FRAME(widget));
    if (GTK_IS_LIST_BOX_ROW(widget))
        return gtk_list_box_row_get_child(GTK_LIST_BOX_ROW(widget));
    if (GTK_IS_BUTTON(widget))
        return gtk_button_get_child(GTK_BUTTON(widget));
    return NULL;
#else
    return GTK_IS_BIN(widget) ? gtk_bin_get_child(GTK_BIN(widget)) : NULL;
#endif
}

static gboolean tb_has(GtkWidget *widget, const char *name)
{
#if GTK_MAJOR_VERSION >= 4
    return gtk_widget_has_css_class(widget, name);
#else
    return gtk_style_context_has_class(gtk_widget_get_style_context(widget), name);
#endif
}

static void tb_class(GtkWidget *widget, const char *name, gboolean enabled)
{
#if GTK_MAJOR_VERSION >= 4
    if (enabled)
        gtk_widget_add_css_class(widget, name);
    else
        gtk_widget_remove_css_class(widget, name);
#else
    GtkStyleContext *style = gtk_widget_get_style_context(widget);
    if (enabled)
        gtk_style_context_add_class(style, name);
    else
        gtk_style_context_remove_class(style, name);
#endif
}

static gboolean tb_box(GtkWidget *widget, GtkOrientation direction)
{
    return GTK_IS_BOX(widget) && gtk_orientable_get_orientation(GTK_ORIENTABLE(widget)) == direction;
}

#if GTK_MAJOR_VERSION >= 4
static void tb_round_frame(GdkFrameClock *clock G_GNUC_UNUSED, GtkWidget *label)
{
    PangoContext *context = gtk_widget_get_pango_context(label);
    if (!pango_context_get_round_glyph_positions(context)) {
        pango_context_set_round_glyph_positions(context, TRUE);
        pango_layout_context_changed(gtk_label_get_layout(GTK_LABEL(label)));
        gtk_widget_queue_resize(label);
    }
}

static void tb_round_map(GtkWidget *label, gpointer data G_GNUC_UNUSED)
{
    GdkFrameClock *clock = gtk_widget_get_frame_clock(label);
    if (!clock)
        return;
    g_signal_connect_object(clock, "after-paint", G_CALLBACK(tb_round_frame), label, 0);
    tb_round_frame(clock, label);
}

static void tb_round_unmap(GtkWidget *label, gpointer data G_GNUC_UNUSED)
{
    GdkFrameClock *clock = gtk_widget_get_frame_clock(label);
    if (clock)
        g_signal_handlers_disconnect_by_func(clock, tb_round_frame, label);
}

static void tb_round_text(GtkWidget *label)
{
    if (!GTK_IS_LABEL(label) || g_object_get_data(G_OBJECT(label), "themebridge-round"))
        return;
    g_object_set_data(G_OBJECT(label), "themebridge-round", GINT_TO_POINTER(1));
    g_signal_connect(label, "map", G_CALLBACK(tb_round_map), NULL);
    g_signal_connect(label, "unmap", G_CALLBACK(tb_round_unmap), NULL);
    if (gtk_widget_get_mapped(label))
        tb_round_map(label, NULL);
}
#endif

#include "settings_events.h"
#include "settings_form.h"

static gboolean tb_parts(GtkWidget *button, gboolean horizontal, GtkWidget **content,
                         GtkWidget **image, GtkWidget **label)
{
    if (!GTK_IS_TOGGLE_BUTTON(button) || GTK_IS_CHECK_BUTTON(button))
        return FALSE;
    *content = tb_child(button);
    if (!tb_box(*content, horizontal ? GTK_ORIENTATION_HORIZONTAL : GTK_ORIENTATION_VERTICAL))
        return FALSE;
    g_autoptr(GList) pair = tb_children(*content);
    if (!pair || !pair->next || pair->next->next ||
        !GTK_IS_IMAGE(pair->data) || !GTK_IS_LABEL(pair->next->data))
        return FALSE;
    *image = pair->data;
    *label = pair->next->data;
    return TRUE;
}

static void tb_apply_item(GtkWidget *button, const TbNav *nav, gboolean horizontal)
{
    GtkWidget *content, *image, *label;
    if (!tb_parts(button, horizontal, &content, &image, &label))
        return;
    tb_class(button, "tb-navigation-item", TRUE);
    gtk_box_set_spacing(GTK_BOX(content), nav->gap);
    gtk_widget_set_hexpand(content, FALSE);
    gtk_widget_set_halign(content, GTK_ALIGN_FILL);
    gtk_widget_set_valign(content, horizontal ? GTK_ALIGN_FILL : GTK_ALIGN_CENTER);
    gtk_image_set_pixel_size(GTK_IMAGE(image), nav->icon_size);
    gtk_widget_set_halign(image, GTK_ALIGN_CENTER);
    gtk_widget_set_valign(image, GTK_ALIGN_CENTER);
    gtk_widget_set_hexpand(label, TRUE);
    gtk_label_set_xalign(GTK_LABEL(label), horizontal ? 0.0 : 0.5);
    gtk_widget_set_valign(label, GTK_ALIGN_CENTER);
#if GTK_MAJOR_VERSION >= 4
    tb_round_text(label);
    gtk_label_set_wrap(GTK_LABEL(label), TRUE);
    gtk_label_set_wrap_mode(GTK_LABEL(label), PANGO_WRAP_WORD_CHAR);
#else
    PangoContext *context = gtk_widget_get_pango_context(label);
    const cairo_font_options_t *old = pango_cairo_context_get_font_options(context);
    cairo_font_options_t *options = old ? cairo_font_options_copy(old) : cairo_font_options_create();
    cairo_font_options_set_hint_metrics(options, CAIRO_HINT_METRICS_OFF);
    pango_cairo_context_set_font_options(context, options);
    cairo_font_options_destroy(options);
    gtk_label_set_line_wrap(GTK_LABEL(label), TRUE);
    gtk_label_set_line_wrap_mode(GTK_LABEL(label), PANGO_WRAP_WORD_CHAR);
    gtk_widget_add_events(button, GDK_POINTER_MOTION_MASK);
#endif
    g_signal_connect(button, "state-flags-changed", G_CALLBACK(tb_changed), NULL);
    g_signal_connect(button, "notify::active", G_CALLBACK(tb_selected), NULL);
    tb_refresh(button);
}

static void tb_settings_realize(GtkWidget *group)
{
    if (!GTK_IS_BOX(group) || g_getenv("THEMEBRIDGE_NAVIGATION")
        || g_object_get_data(G_OBJECT(group), "themebridge-nav"))
        return;
    gboolean horizontal = tb_box(group, GTK_ORIENTATION_VERTICAL);
    if (horizontal) {
        if (!tb_has(group, "sidebar") && !tb_has(group, "navigation-sidebar"))
            return;
    } else if (!tb_has(group, "linked") || !tb_has_form(gtk_widget_get_parent(group))) {
        return;
    }
    GtkWidget *window = tb_root(group);
    if (!GTK_IS_WINDOW(window))
        return;
    g_autoptr(GList) buttons = tb_children(group);
    if (!buttons)
        return;
    for (GList *p = buttons; p; p = p->next) {
        GtkWidget *content, *image, *label;
        if (!tb_parts(p->data, horizontal, &content, &image, &label)) {
            if (GTK_IS_TOGGLE_BUTTON(p->data))
                g_debug("ThemeBridge GTK %u.%u 导航结构不符，保留整组原生行为",
                        gtk_get_major_version(), gtk_get_minor_version());
            return;
        }
    }
    const TbLayout *layout = tb_layout(group);
    if (!layout)
        return;
    g_object_set_data(G_OBJECT(group), "themebridge-nav", GINT_TO_POINTER(1));
    const TbNav *nav = horizontal ? &layout->horizontal : &layout->vertical;
    tb_class(group, horizontal ? "tb-navigation-horizontal" : "tb-navigation-vertical", TRUE);
    gtk_box_set_spacing(GTK_BOX(group), nav->row_gap);
    tb_watch(window);
    for (GList *p = buttons; p; p = p->next)
        tb_apply_item(p->data, nav, horizontal);
    tb_form(group, layout);
}
