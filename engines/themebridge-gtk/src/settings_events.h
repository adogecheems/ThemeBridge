// SPDX-License-Identifier: LGPL-2.1-or-later
// 仅在已匹配的窗口记录最后一种输入。按键焦点与鼠标悬停可叠加。
#pragma once
#define TB_STATE "themebridge-nav-state"
#define TB_INPUT "themebridge-nav-input"

typedef struct {
    gboolean known, keyboard;
#if GTK_MAJOR_VERSION >= 4
    gboolean has_pointer;
    double x, y;
    GWeakRef pressed;
#endif
} TbInput;

static void tb_input_free(gpointer data)
{
#if GTK_MAJOR_VERSION >= 4
    g_weak_ref_clear(&((TbInput *)data)->pressed);
#endif
    g_free(data);
}

#if GTK_MAJOR_VERSION >= 4
static gboolean tb_inside(GtkWidget *button, GtkWidget *window, double x, double y)
{
    graphene_rect_t rect;
    return gtk_widget_compute_bounds(button, window, &rect)
        && x >= rect.origin.x && x < rect.origin.x + rect.size.width
        && y >= rect.origin.y && y < rect.origin.y + rect.size.height;
}
#endif

static void tb_refresh(GtkWidget *button)
{
    GtkWidget *window = tb_root(button);
    if (!GTK_IS_WINDOW(window))
        return;
    TbInput *input = g_object_get_data(G_OBJECT(window), TB_INPUT);
    gboolean keyboard = input && input->known ? input->keyboard : gtk_window_get_focus_visible(GTK_WINDOW(window));
    GtkStateFlags flags = gtk_widget_get_state_flags(button);
    gboolean inactive = (flags & GTK_STATE_FLAG_BACKDROP) != 0;
    gboolean disabled = !gtk_widget_is_sensitive(button);
    gboolean selected = gtk_toggle_button_get_active(GTK_TOGGLE_BUTTON(button));
    const char *action = "";
    gboolean focus = FALSE;
    if (disabled || inactive) {
        action = !disabled ? "-inactive" : (inactive ? "-disabled-inactive" : "-disabled");
    } else {
#if GTK_MAJOR_VERSION >= 4
        if (!keyboard && input && input->has_pointer && (flags & GTK_STATE_FLAG_ACTIVE)) {
            GtkWidget *hit = gtk_widget_pick(window, input->x, input->y, GTK_PICK_DEFAULT);
            if (!hit || (hit != button && !gtk_widget_is_ancestor(hit, button))
                    || !tb_inside(button, window, input->x, input->y))
                flags &= ~(GTK_STATE_FLAG_ACTIVE | GTK_STATE_FLAG_PRELIGHT);
        }
#endif
        if (flags & GTK_STATE_FLAG_ACTIVE)
            action = "-pressed";
        else if (flags & GTK_STATE_FLAG_PRELIGHT)
            action = "-hover";
        focus = keyboard && (flags & GTK_STATE_FLAG_FOCUSED);
    }
    char state[48];
    g_snprintf(state, sizeof state, "tb%s%s%s", selected ? "-selected" : "", action,
               focus ? "-focus" : (!selected && !*action ? "-normal" : ""));
    const char *old = g_object_get_data(G_OBJECT(button), TB_STATE);
    if (!g_strcmp0(old, state))
        return;
    if (old)
        tb_class(button, old, FALSE);
    const char *value = g_intern_string(state);
    g_object_set_data(G_OBJECT(button), TB_STATE, (gpointer)value);
    tb_class(button, value, TRUE);
}

static void tb_changed(GtkWidget *widget, GtkStateFlags previous G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    tb_refresh(widget);
}

static void tb_selected(GtkWidget *widget, GParamSpec *spec G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    tb_refresh(widget);
}

static void tb_input(GtkWidget *window, gboolean keyboard)
{
    TbInput *input = g_object_get_data(G_OBJECT(window), TB_INPUT);
    if (!input || (input->known && input->keyboard == keyboard))
        return;
    input->known = TRUE;
    input->keyboard = keyboard;
    GtkWidget *focus = gtk_window_get_focus(GTK_WINDOW(window));
    if (focus && g_object_get_data(G_OBJECT(focus), TB_STATE))
        tb_refresh(focus);
}

// 只在已接管的导航或表单内结束键盘提示，避免焦点线随回焦带回主窗口。
static void tb_pointer_focus(GtkWidget *window, GtkWidget *target)
{
    if (!gtk_window_get_focus_visible(GTK_WINDOW(window)))
        return;
    for (GtkWidget *p = target; p; p = gtk_widget_get_parent(p)) {
        if (g_object_get_data(G_OBJECT(p), "themebridge-nav") ||
            g_object_get_data(G_OBJECT(p), "themebridge-page")) {
#if GTK_MAJOR_VERSION < 4
            // GTK 3 修改属性后不会自行刷新原来的焦点控件。
            GtkWidget *focus = gtk_window_get_focus(GTK_WINDOW(window));
            if (focus)
                gtk_widget_queue_draw(focus);
#endif
            gtk_window_set_focus_visible(GTK_WINDOW(window), FALSE);
            break;
        }
    }
}

#if GTK_MAJOR_VERSION >= 4
static GtkWidget *tb_boundary(GtkWidget *window, double x, double y, GtkGesture *gesture)
{
    GtkWidget *hit = gtk_widget_pick(window, x, y, GTK_PICK_DEFAULT);
    GtkWidget *button = hit ? gtk_widget_get_ancestor(hit, GTK_TYPE_TOGGLE_BUTTON) : NULL;
    if (!button || !g_object_get_data(G_OBJECT(button), TB_STATE))
        return NULL;
    gboolean inside = tb_inside(button, window, x, y);
    if (!inside && gesture)
        gtk_gesture_set_state(gesture, GTK_EVENT_SEQUENCE_CLAIMED);
    if (inside)
        gtk_widget_set_state_flags(button, GTK_STATE_FLAG_PRELIGHT, FALSE);
    else
        gtk_widget_unset_state_flags(button, GTK_STATE_FLAG_PRELIGHT);
    return inside ? button : NULL;
}

static gboolean tb_key(GtkEventController *controller, guint key G_GNUC_UNUSED, guint code G_GNUC_UNUSED,
                       GdkModifierType mods G_GNUC_UNUSED, gpointer data G_GNUC_UNUSED)
{
    tb_input(gtk_event_controller_get_widget(controller), TRUE);
    return FALSE;
}

static void tb_motion(GtkEventController *controller, double x, double y, TbInput *input)
{
    if (input->has_pointer && input->x == x && input->y == y)
        return;
    GtkWidget *window = gtk_event_controller_get_widget(controller);
    input->x = x;
    input->y = y;
    input->has_pointer = TRUE;
    tb_boundary(window, x, y, NULL);
    GtkWidget *focus = gtk_window_get_focus(GTK_WINDOW(window));
    if (focus && g_object_get_data(G_OBJECT(focus), TB_STATE)
        && (gtk_widget_get_state_flags(focus) & GTK_STATE_FLAG_ACTIVE))
        tb_refresh(focus);
    tb_input(window, FALSE);
}

static void tb_pressed(GtkGesture *gesture, gint count G_GNUC_UNUSED, double x, double y, TbInput *input)
{
    GtkWidget *window = gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(gesture));
    tb_pointer_focus(window, gtk_widget_pick(window, x, y, GTK_PICK_DEFAULT));
    input->x = x;
    input->y = y;
    input->has_pointer = TRUE;
    g_weak_ref_set(&input->pressed, tb_boundary(window, x, y, gesture));
    tb_input(window, FALSE);
}

static void tb_released(GtkGesture *gesture, gint count G_GNUC_UNUSED, double x, double y, TbInput *input)
{
    g_autoptr(GtkWidget) button = g_weak_ref_get(&input->pressed);
    g_weak_ref_set(&input->pressed, NULL);
    if (!button)
        return;
    GtkWidget *window = gtk_event_controller_get_widget(GTK_EVENT_CONTROLLER(gesture));
    input->x = x;
    input->y = y;
    gboolean inside = tb_boundary(window, x, y, NULL) == button;
    // 使用半开区间处理右边和下边。只允许仍在同一按钮内的释放触发原生点击。
    if (gtk_gesture_set_state(gesture, GTK_EVENT_SEQUENCE_CLAIMED)
        && inside && gtk_widget_is_sensitive(button))
        g_signal_emit_by_name(button, "clicked");
}

static void tb_controller(GtkWidget *window, GtkEventController *controller, const gchar *signal,
                          GCallback handler, TbInput *input)
{
    gtk_event_controller_set_propagation_phase(controller, GTK_PHASE_CAPTURE);
    g_signal_connect(controller, signal, handler, input);
    gtk_widget_add_controller(window, controller);
}
#else
static gboolean tb_event(GSignalInvocationHint *hint G_GNUC_UNUSED, guint count G_GNUC_UNUSED,
                         const GValue *args, gpointer data G_GNUC_UNUSED)
{
    GtkWidget *window = tb_root(g_value_get_object(args));
    GdkEvent *event = g_value_get_boxed(args + 1);
    if (!GTK_IS_WINDOW(window) || !event || !g_object_get_data(G_OBJECT(window), TB_INPUT))
        return TRUE;
    if (event->type == GDK_BUTTON_PRESS && event->button.button == GDK_BUTTON_PRIMARY)
        tb_pointer_focus(window, gtk_get_event_widget(event));
    if (event->type == GDK_KEY_PRESS)
        tb_input(window, TRUE);
    else if (event->type == GDK_BUTTON_PRESS || event->type == GDK_MOTION_NOTIFY ||
             event->type == GDK_ENTER_NOTIFY || event->type == GDK_TOUCH_BEGIN)
        tb_input(window, FALSE);
    return TRUE;
}
#endif

static void tb_watch(GtkWidget *window)
{
    if (g_object_get_data(G_OBJECT(window), TB_INPUT))
        return;
    TbInput *input = g_new0(TbInput, 1);
    g_object_set_data_full(G_OBJECT(window), TB_INPUT, input, tb_input_free);
#if GTK_MAJOR_VERSION >= 4
    g_weak_ref_init(&input->pressed, NULL);
    tb_controller(window, gtk_event_controller_key_new(), "key-pressed", G_CALLBACK(tb_key), input);
    tb_controller(window, gtk_event_controller_motion_new(), "motion", G_CALLBACK(tb_motion), input);
    GtkGesture *click = gtk_gesture_click_new();
    gtk_gesture_single_set_button(GTK_GESTURE_SINGLE(click), GDK_BUTTON_PRIMARY);
    g_signal_connect(click, "released", G_CALLBACK(tb_released), input);
    tb_controller(window, GTK_EVENT_CONTROLLER(click), "pressed", G_CALLBACK(tb_pressed), input);
#else
    static gulong hook;
    if (!hook)
        hook = g_signal_add_emission_hook(g_signal_lookup("event", GTK_TYPE_WIDGET), 0, tb_event, NULL, NULL);
#endif
}
