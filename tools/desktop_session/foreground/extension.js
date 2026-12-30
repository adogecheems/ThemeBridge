// SPDX-License-Identifier: GPL-3.0-or-later
// 只在已标记的临时客体内观察前台。既不激活窗口，也不干预应用。
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export default class Observer extends Extension {
    enable() {
        const [, raw] = GLib.file_get_contents('/proc/cmdline');
        if (!new TextDecoder().decode(raw).split(/\s+/).includes('themebridge.test=disposable') ||
            !['fresh', 'existing'].includes(GLib.get_user_name()))
            return;
        const path = GLib.get_user_runtime_dir() + '/tb-foreground.json';
        const [, mode] = GLib.file_get_contents('/opt/session/mode');
        const apps = ['apps', 'apps-smoke'].includes(new TextDecoder().decode(mode).trim());
        let previous = '';
        let since = 0;
        let pointer = null;
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 200, () => {
            // GNOME 51 的用户服务先于桌面启动动画完成，期间不发送键盘指令。
            if (Main.layoutManager._startingUp)
                return GLib.SOURCE_CONTINUE;
            const w = global.display.get_focus_window();
            if (Main.overview.visible)
                pointer = global.get_pointer().slice(0, 2);
            const target = {overview: Main.overview.visible, pointer};
            if (w) {
                const r = w.get_frame_rect();
                const app = Shell.WindowTracker.get_default().get_window_app(w);
                Object.assign(target, {pid: w.get_pid(), sequence: w.get_stable_sequence(), client: w.get_client_type(),
                    appId: app?.get_id(), wmClass: w.get_wm_class(), hidden: w.is_hidden(),
                    focused: w.has_focus(), frame: [r.x, r.y, r.width, r.height]});
                if (apps)
                    target.title = w.get_title();
            }
            const current = JSON.stringify(target);
            const stamp = GLib.get_monotonic_time();
            if (current !== previous) {
                since = stamp;
                previous = current;
            }
            if (apps) {
                // 同进程的悬浮提示也可能有独立窗口，单列观察，前台身份仍只取实际焦点窗。
                if (w)
                    target.windows = global.get_window_actors().map(actor => actor.meta_window)
                        .filter(other => other.get_pid() === w.get_pid() && !other.is_hidden())
                        .map(other => [other.get_stable_sequence(), other.get_title()]);
                target.cursor = global.get_pointer().slice(0, 2);
            }
            GLib.file_set_contents(path, JSON.stringify({...target, stamp, since}));
            return GLib.SOURCE_CONTINUE;
        });
    }

    disable() {
        if (this._timer)
            GLib.Source.remove(this._timer);
        this._timer = null;
    }
}
