// SPDX-License-Identifier: GPL-3.0-or-later
#include "theme.h"
#include <QCoreApplication>
#include <QJsonDocument>
#include <cstdio>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    for (const auto &preset : ThemeBridgeTokens::presets) {
        const auto name = QString::fromLatin1(preset.name);
        for (bool dark : {false, true}) {
            for (bool contrast : {false, true}) {
                const auto colors = ThemeBridgeColors::from(name, dark, contrast, true);
                QJsonObject item{{"accent", name}, {"mode", dark ? "dark" : "light"}, {"contrast", contrast},
                                 {"navigation", colors.settingsNavigation}, {"layout", colors.settingsLayout},
                                 {"reason", colors.fallbackReason}, {"field", colors.validationField}};
                puts(QJsonDocument(item).toJson(QJsonDocument::Compact).constData());
            }
        }
    }
    return 0;
}
