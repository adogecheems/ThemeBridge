// SPDX-License-Identifier: GPL-3.0-or-later
#include "../../common/theme.h"
#include <QGuiApplication>
#include <QQmlExtensionPlugin>
#include <QQmlEngine>

class SettingsPlugin final : public QQmlExtensionPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void registerTypes(const char *uri) override
    {
        qmlRegisterSingletonType<ThemeBridgeTheme>(uri, 1, 0, "ThemeBridge", [](QQmlEngine *, QJSEngine *) -> QObject * {
            auto theme = new ThemeBridgeTheme;
            // A pure QGuiApplication has no QStyle. Keep SystemPalette and
            // inherited roles on Basic fallbacks in sync with the styled window.
            // Preserve explicit palette roles and leave mixed apps to QStyle.
            if (qGuiApp && !qGuiApp->inherits("QApplication")
                && qEnvironmentVariable("QT_QUICK_CONTROLS_STYLE") == "ThemeBridgeQt") {
                if (auto font = theme->desktopFont())
                    QGuiApplication::setFont(*font);
                auto initial = QGuiApplication::palette();
                auto sync = [theme, initial] {
                    const auto base = theme->colors().palette();
                    auto palette = initial.resolve(base);
                    palette.setResolveMask(initial.resolveMask() | base.resolveMask());
                    QGuiApplication::setPalette(palette);
                };
                connect(theme, &ThemeBridgeTheme::changed, theme, sync);
                sync();
            }
            return theme;
        });
    }
};
#include "settings.moc"
