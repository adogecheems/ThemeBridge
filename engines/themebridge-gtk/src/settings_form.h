// SPDX-License-Identifier: LGPL-2.1-or-later
// 仅匹配带操作栏的表单页。自定义行或变动的标题结构使整组回退。
#pragma once

static void tb_minimum(GtkWidget *widget, gint width, gint height)
{
    gint old_w, old_h;
    gtk_widget_get_size_request(widget, &old_w, &old_h);
    gtk_widget_set_size_request(widget, MAX(old_w, width), MAX(old_h, height));
}

typedef struct {
    gint base, host, applied;
} TbFieldHeight;

static void tb_field_minimum(GtkWidget *widget, gint width, gint height)
{
    TbFieldHeight *size = g_new0(TbFieldHeight, 1);
    gtk_widget_get_size_request(widget, NULL, &size->host);
    size->base = height;
    size->applied = MAX(height, size->host);
    g_object_set_data_full(G_OBJECT(widget), "themebridge-field", size, g_free);
    tb_minimum(widget, width, height);
}

static gboolean tb_row(GtkWidget *row, GtkWidget **content, GtkWidget **tail)
{
    *content = GTK_IS_LIST_BOX_ROW(row) ? tb_child(row) : row;
    *tail = NULL;
    if (GTK_IS_CHECK_BUTTON(*content))
        return TRUE;
    if (!tb_box(*content, GTK_ORIENTATION_HORIZONTAL))
        return FALSE;
    g_autoptr(GList) parts = tb_children(*content);
    if (parts && parts->next && !parts->next->next && GTK_IS_LABEL(parts->data)) {
        *tail = parts->next->data;
        return TRUE;
    }
#if GTK_MAJOR_VERSION >= 4
    if (g_str_equal(G_OBJECT_TYPE_NAME(row), "AdwActionRow") && tb_has(*content, "header")) {
        for (GList *p = parts; p; p = p->next) {
            if (!GTK_IS_BOX(p->data) || !tb_has(p->data, "suffixes"))
                continue;
            if (*tail || !gtk_widget_get_first_child(p->data))
                return FALSE;
            *tail = p->data;
        }
        if (*tail)
            return TRUE;
        g_debug("ThemeBridge GTK 4.%u 设置行结构不符，跳过分组", gtk_get_minor_version());
    }
#endif
    return FALSE;
}

static GList *tb_rows(GtkWidget *container)
{
    GtkWidget *column = container;
    if (GTK_IS_FRAME(container)) {
        column = tb_child(container);
        if (!tb_box(column, GTK_ORIENTATION_VERTICAL))
            return NULL;
    } else if (!GTK_IS_LIST_BOX(container) || !tb_has(container, "boxed-list")) {
        return NULL;
    }
    g_autoptr(GList) rows = tb_children(column);
    for (GList *p = rows; p; p = p->next) {
        GtkWidget *content, *tail;
        if (!tb_row(p->data, &content, &tail))
            return NULL;
    }
    return g_steal_pointer(&rows);
}

static gboolean tb_has_form(GtkWidget *parent)
{
    if (!GTK_IS_BOX(parent))
        return FALSE;
    g_autoptr(GList) children = tb_children(parent);
    for (GList *p = children; p; p = p->next) {
        g_autoptr(GList) rows = tb_rows(p->data);
        if (rows)
            return TRUE;
    }
    return FALSE;
}

static void tb_indicator(GtkWidget *widget G_GNUC_UNUSED, const TbLayout *layout G_GNUC_UNUSED)
{
#if GTK_MAJOR_VERSION >= 4
    GtkWidget *icon = NULL;
    g_autoptr(GList) children = tb_children(widget);
    for (GList *p = children; p; p = p->next) {
        const char *role = gtk_widget_get_css_name(p->data);
        if (!g_str_equal(role, "check") && !g_str_equal(role, "radio"))
            continue;
        if (icon)
            return;
        icon = p->data;
    }
    if (icon)
        tb_minimum(icon, layout->indicator_size, layout->indicator_size);
#endif
}

static void tb_control(GtkWidget *widget, GtkWidget *content, const TbLayout *layout)
{
    if (GTK_IS_BOX(widget)) {
        g_autoptr(GList) children = tb_children(widget);
        for (GList *p = children; p; p = p->next)
            tb_control(p->data, content, layout);
        return;
    }
#if GTK_MAJOR_VERSION >= 4
    gboolean combo = GTK_IS_DROP_DOWN(widget);
#else
    gboolean combo = GTK_IS_COMBO_BOX(widget);
#endif
    gboolean choice = GTK_IS_CHECK_BUTTON(widget);
    if (!(choice || combo || GTK_IS_SCALE(widget) || GTK_IS_ENTRY(widget) || GTK_IS_SPIN_BUTTON(widget) ||
          (GTK_IS_BUTTON(widget) && !GTK_IS_TOGGLE_BUTTON(widget))))
        return;
    GtkWidget *parent = gtk_widget_get_parent(widget);
    if (GTK_IS_BOX(parent) && parent != content) {
        tb_class(parent, "tb-settings-spacing", TRUE);
        gtk_box_set_spacing(GTK_BOX(parent), layout->button_spacing);
    }
    gint width = -1;
    if (choice) {
        tb_class(widget, "tb-settings-choice", TRUE);
        tb_indicator(widget, layout);
#if GTK_MAJOR_VERSION >= 4
        g_autoptr(GList) children = tb_children(widget);
        for (GList *p = children; p; p = p->next)
            tb_round_text(p->data);
#endif
    } else if (!GTK_IS_SCALE(widget)) {
        tb_class(widget, "tb-settings-button", TRUE);
        if (GTK_IS_SPIN_BUTTON(widget)) {
            width = layout->spin_width;
#if GTK_MAJOR_VERSION < 4
            // GTK 3 默认把步进框固定为从左向右。恢复默认方向以同步按钮位置和命中区。
            if (layout->spin_steps && gtk_orientable_get_orientation(GTK_ORIENTABLE(widget)) == GTK_ORIENTATION_HORIZONTAL
                && gtk_widget_get_direction(widget) == GTK_TEXT_DIR_LTR)
                gtk_widget_set_direction(widget, GTK_TEXT_DIR_NONE);
#endif
        } else if (combo)
            width = layout->combo_width;
#if GTK_MAJOR_VERSION >= 4
        else if (GTK_IS_BUTTON(widget))
            tb_round_text(tb_child(widget));
#endif
        gtk_widget_set_valign(widget, GTK_ALIGN_CENTER);
    }
    tb_field_minimum(widget, width, layout->control_height);
}

static void tb_footer(GtkWidget *widget, const TbLayout *layout)
{
    if (GTK_IS_BUTTON(widget)) {
        if (!GTK_IS_TOGGLE_BUTTON(widget) && gtk_button_get_label(GTK_BUTTON(widget)))
            tb_control(widget, NULL, layout);
        return;
    }
    if (!(GTK_IS_ACTION_BAR(widget) || GTK_IS_BOX(widget) || GTK_IS_REVEALER(widget)
#if GTK_MAJOR_VERSION >= 4
        || GTK_IS_CENTER_BOX(widget)
#endif
        ))
        return;
    g_autoptr(GList) children = tb_children(widget);
    for (GList *p = children; p; p = p->next)
        tb_footer(p->data, layout);
}

#if GTK_MAJOR_VERSION >= 4
static void tb_labels(GtkWidget *box, GtkWidget *tail, guint depth)
{
    if (GTK_IS_LABEL(box)) {
        tb_round_text(box);
        return;
    }
    if (!GTK_IS_BOX(box) || !depth)
        return;
    if (tb_has(box, "title") && gtk_widget_compute_expand(tail, GTK_ORIENTATION_HORIZONTAL))
        gtk_widget_set_hexpand(box, FALSE);
    g_autoptr(GList) children = tb_children(box);
    for (GList *p = children; p; p = p->next)
        tb_labels(p->data, tail, depth - 1);
}
#endif

// 只接管普通包装行。GtkListBox 自动生成的行即使没有整行操作也会带 activatable。
static gboolean tb_passive_row(GtkWidget *container, GtkWidget *row)
{
    if (!container || G_OBJECT_TYPE(container) != GTK_TYPE_LIST_BOX || G_OBJECT_TYPE(row) != GTK_TYPE_LIST_BOX_ROW)
        return FALSE;
    GtkListBoxRow *item = GTK_LIST_BOX_ROW(row);
    if (gtk_list_box_get_selection_mode(GTK_LIST_BOX(container)) != GTK_SELECTION_NONE
        && gtk_list_box_row_get_selectable(item))
        return FALSE;
    if (!gtk_list_box_row_get_activatable(item))
        return TRUE;
    return GTK_IS_ACTIONABLE(row) && !gtk_actionable_get_action_name(GTK_ACTIONABLE(row))
        && !g_signal_has_handler_pending(row, g_signal_lookup("activate", GTK_TYPE_LIST_BOX_ROW), 0, TRUE)
        && !g_signal_has_handler_pending(container, g_signal_lookup("row-activated", GTK_TYPE_LIST_BOX), 0, TRUE);
}

static void tb_row_feedback(GtkWidget *row, GtkStateFlags previous G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    // 在新的悬停或按下状态复查延迟连接的激活处理器。
    tb_class(row, "tb-settings-passive", tb_passive_row(gtk_widget_get_parent(row), row));
}

static void tb_row_action(GtkWidget *row, GParamSpec *spec G_GNUC_UNUSED, gpointer data)
{
    tb_row_feedback(row, 0, data);
}

static void tb_group(GtkWidget *container, GList *rows, const TbLayout *layout)
{
    GtkWidget *title = NULL;
    if (GTK_IS_FRAME(container)) {
        tb_class(container, "tb-settings-frame", TRUE);
        title = gtk_frame_get_label_widget(GTK_FRAME(container));
        gtk_box_set_spacing(GTK_BOX(tb_child(container)), 0);
    } else {
        tb_class(container, "tb-settings-list", TRUE);
#if GTK_MAJOR_VERSION >= 4
        GtkWidget *previous = gtk_widget_get_prev_sibling(container);
        if (previous && tb_has(previous, "heading"))
            title = previous;
#endif
    }
    if (GTK_IS_LABEL(title)) {
        tb_class(title, "tb-settings-title", TRUE);
        tb_class(GTK_IS_FRAME(container) ? tb_child(container) : container, "tb-settings-card", TRUE);
        tb_minimum(title, -1, layout->title_height);
    }
    for (GList *p = rows; p; p = p->next) {
        GtkWidget *row = p->data, *content, *tail;
        if (!tb_row(row, &content, &tail))
            return;
        tb_class(row, "tb-settings-row", TRUE);
        if (G_OBJECT_TYPE(row) == GTK_TYPE_LIST_BOX_ROW && !g_signal_handler_find(
                row, G_SIGNAL_MATCH_FUNC, 0, 0, NULL, G_CALLBACK(tb_row_feedback), NULL)) {
            g_signal_connect(row, "state-flags-changed", G_CALLBACK(tb_row_feedback), NULL);
            g_signal_connect(row, "notify::action-name", G_CALLBACK(tb_row_action), NULL);
            tb_row_feedback(row, 0, NULL);
        }
        tb_field_minimum(row, -1, layout->action_height);
        if (GTK_IS_CHECK_BUTTON(content)) {
            tb_indicator(content, layout);
            if (row != content) {
                tb_class(row, "tb-settings-check-row", TRUE);
                tb_class(content, "tb-settings-row", TRUE);
            }
        }
        if (tail) {
            if (row != content)
                tb_class(content, "tb-settings-content", TRUE);
            gtk_box_set_spacing(GTK_BOX(content), layout->action_spacing);
#if GTK_MAJOR_VERSION >= 4
            tb_labels(content, tail, 3);
#endif
            gtk_widget_set_valign(tail, GTK_ALIGN_CENTER);
            tb_control(tail, content, layout);
        }
    }
}

static gboolean tb_groups(GtkWidget *node, const TbLayout *layout)
{
    if (GTK_IS_FRAME(node) || GTK_IS_LIST_BOX(node)) {
        g_autoptr(GList) rows = tb_rows(node);
        if (rows && layout)
            tb_group(node, rows, layout);
        return rows != NULL;
    }
    if (!(GTK_IS_BOX(node) || GTK_IS_SCROLLED_WINDOW(node) || GTK_IS_VIEWPORT(node) || GTK_IS_GRID(node)))
        return FALSE;
    gboolean found = FALSE;
    g_autoptr(GList) children = tb_children(node);
    for (GList *p = children; p; p = p->next)
        found |= tb_groups(p->data, layout);
    return found;
}

static void tb_page_visible(GtkWidget *page, gpointer data)
{
    const gboolean active = GPOINTER_TO_INT(data);
    GtkWidget *outer = gtk_widget_get_parent(page);
    if (GTK_IS_STACK(outer))
        outer = gtk_widget_get_parent(outer);
    if (outer) {
        gboolean toolbar = g_str_equal(G_OBJECT_TYPE_NAME(outer), "AdwToolbarView");
        g_autoptr(GList) children = tb_children(outer);
        for (GList *p = children; p; p = p->next) {
            if (tb_box(outer, GTK_ORIENTATION_VERTICAL) && GTK_IS_HEADER_BAR(p->data)) {
#if GTK_MAJOR_VERSION >= 4
                GtkWidget *title = gtk_header_bar_get_title_widget(GTK_HEADER_BAR(p->data));
#else
                GtkWidget *title = gtk_header_bar_get_custom_title(GTK_HEADER_BAR(p->data));
#endif
                if (GTK_IS_LABEL(title))
                    tb_class(title, "tb-settings-heading", active);
                tb_class(p->data, "tb-settings-bar", active);
            } else if (toolbar && GTK_IS_REVEALER(p->data) && tb_has(p->data, "top-bar")) {
                tb_class(p->data, "tb-settings-bar", active);
            }
        }
    }
    GtkWidget *window = tb_root(page);
    if (window && (g_str_equal(G_OBJECT_TYPE_NAME(window), "AdwWindow") ||
                   g_str_equal(G_OBJECT_TYPE_NAME(window), "AdwApplicationWindow")))
        tb_class(window, "tb-settings-window", active);
}

#if GTK_MAJOR_VERSION < 4
static void tb_dialog(GtkWidget *page)
{
    GtkWidget *content = gtk_widget_get_parent(page);
    GtkWidget *dialog = content ? gtk_widget_get_parent(content) : NULL;
    if (!GTK_IS_DIALOG(dialog) || gtk_dialog_get_content_area(GTK_DIALOG(dialog)) != content)
        return;
    g_autoptr(GList) children = tb_children(content);
    if (!children || children->data != page)
        return;
    for (GList *p = children->next; p; p = p->next) {
        if (!tb_has(p->data, "dialog-action-box"))
            return;
        g_autoptr(GList) boxes = tb_children(p->data);
        for (GList *q = boxes; q; q = q->next) {
            g_autoptr(GList) items = tb_children(q->data);
            if (!GTK_IS_BUTTON_BOX(q->data) || items)
                return;
        }
    }
    gint border = -1;
    gtk_widget_style_get(dialog, "content-area-border", &border, NULL);
    if (border >= 0 && gtk_container_get_border_width(GTK_CONTAINER(content)) == (guint)border)
        gtk_container_set_border_width(GTK_CONTAINER(content), 0);
}
#endif

static gint tb_form_extra(GtkWidget *page, const TbLayout *layout)
{
    if (layout->button_padding_y < 0)
        return 0;
    PangoContext *context = gtk_widget_get_pango_context(page);
    const PangoFontDescription *font = pango_context_get_font_description(context);
    if (!font || !(pango_font_description_get_set_fields(font) & PANGO_FONT_MASK_SIZE))
        return 0;
    // GTK 可返回点数或已换算的逻辑像素。窗口缓冲倍率不参与字号计算。
    double pixels = pango_font_description_get_size(font) / (double)PANGO_SCALE;
    if (!pango_font_description_get_size_is_absolute(font))
        pixels *= pango_cairo_context_get_resolution(context) / 72.0;
    if (!(pixels > 0 && pixels < G_MAXINT / 2))
        return 0;
    gint line = (gint)(pixels * 1.5 + 0.5) + 2 * layout->button_padding_y;
    return MAX(0, line - layout->control_height);
}

static void tb_resize_fields(GtkWidget *node, gint extra)
{
    TbFieldHeight *size = g_object_get_data(G_OBJECT(node), "themebridge-field");
    if (size) {
        gint width, height;
        gtk_widget_get_size_request(node, &width, &height);
        if (height != size->applied)
            size->host = height;
        size->applied = MAX(size->host, size->base + extra);
        if (height != size->applied)
            gtk_widget_set_size_request(node, width, size->applied);
    }
    g_autoptr(GList) children = tb_children(node);
    for (GList *p = children; p; p = p->next)
        if (!g_object_get_data(G_OBJECT(p->data), "themebridge-page"))
            tb_resize_fields(p->data, extra);
}

static gboolean tb_update_height(GtkWidget *page, GdkFrameClock *clock G_GNUC_UNUSED,
                                 gpointer user_data G_GNUC_UNUSED)
{
    g_object_set_data(G_OBJECT(page), "themebridge-font-pending", NULL);
    const TbLayout *layout = g_object_get_data(G_OBJECT(page), "themebridge-page");
    tb_resize_fields(page, tb_form_extra(page, layout));
    return G_SOURCE_REMOVE;
}

static void tb_queue_form(GtkWidget *page)
{
    if (!g_object_get_data(G_OBJECT(page), "themebridge-font-pending")) {
        g_object_set_data(G_OBJECT(page), "themebridge-font-pending", GINT_TO_POINTER(1));
        gtk_widget_add_tick_callback(page, tb_update_height, NULL, NULL);
    }
}

static void tb_form(GtkWidget *group, const TbLayout *layout)
{
    for (GtkWidget *page = gtk_widget_get_parent(group); page && !GTK_IS_WINDOW(page);
         page = gtk_widget_get_parent(page)) {
        if (!tb_box(page, GTK_ORIENTATION_VERTICAL))
            continue;
        if (g_object_get_data(G_OBJECT(page), "themebridge-page"))
            return;
        g_autoptr(GList) children = tb_children(page);
        gboolean bar = FALSE;
        for (GList *p = children; p; p = p->next)
            bar |= GTK_IS_ACTION_BAR(p->data);
        if (!bar || !tb_groups(page, NULL))
            continue;
        g_object_set_data_full(G_OBJECT(page), "themebridge-page", g_memdup2(layout, sizeof(*layout)), g_free);
        tb_class(page, "tb-settings-page", TRUE);
#if GTK_MAJOR_VERSION < 4
        tb_dialog(page);
#endif
        tb_groups(page, layout);
        for (GList *p = children; p; p = p->next) {
            if (GTK_IS_ACTION_BAR(p->data)) {
                tb_class(p->data, "tb-settings-footer", TRUE);
                tb_footer(p->data, layout);
            } else if (tb_box(p->data, GTK_ORIENTATION_HORIZONTAL) && tb_groups(p->data, NULL)) {
                gtk_box_set_spacing(GTK_BOX(p->data), layout->column_spacing);
            }
        }
        if (layout->button_padding_y >= 0) {
            tb_resize_fields(page, tb_form_extra(page, layout));
#if GTK_MAJOR_VERSION >= 4
            GtkSettings *settings = gtk_widget_get_settings(page);
            g_signal_connect_object(settings, "notify::gtk-font-name", G_CALLBACK(tb_queue_form), page, G_CONNECT_SWAPPED);
            g_signal_connect_object(settings, "notify::gtk-xft-dpi", G_CALLBACK(tb_queue_form), page, G_CONNECT_SWAPPED);
#else
            // GTK 3 在首帧更新后才会把新字号应用到页面。
            g_signal_connect_after(page, "style-updated", G_CALLBACK(tb_queue_form), NULL);
#endif
        }
        g_signal_connect(page, "map", G_CALLBACK(tb_page_visible), GINT_TO_POINTER(1));
        g_signal_connect(page, "unmap", G_CALLBACK(tb_page_visible), NULL);
        if (gtk_widget_get_mapped(page))
            tb_page_visible(page, GINT_TO_POINTER(1));
        return;
    }
}
