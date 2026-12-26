// SPDX-License-Identifier: GPL-3.0-or-later
#include <QStylePlugin>
#include "style.h"

class ThemeBridgePlugin final : public QStylePlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QStyleFactoryInterface_iid FILE "style.json")
public:
    QStyle *create(const QString &key) override
    {
        return key.compare(QStringLiteral("ThemeBridgeQt"), Qt::CaseInsensitive) == 0
            ? new ThemeBridgeStyle : nullptr;
    }
};
#include "plugin.moc"
