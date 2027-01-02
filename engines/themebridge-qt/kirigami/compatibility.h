// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <Kirigami/Platform/PlatformTheme>
#include <QColor>
#include <QFile>
#include <QFileInfo>
#include <QMetaProperty>
#include <QQuickItem>
#include <QResource>
#include <QSet>
#include <QUrl>
#include <dlfcn.h>

namespace KirigamiCompatibility {

// Addons 的模板编入插件资源。由实际资源地址反查宿主库，避免误读其他导入目录。
inline QString moduleVersion(const QUrl &url)
{
    QString path = url.toLocalFile();
    if (url.scheme() == "qrc") {
        const QResource resource(":" + url.path());
        Dl_info info{};
        if (!resource.data() || !dladdr(resource.data(), &info) || !info.dli_fname)
            return "未知";
        path = QFileInfo(QString::fromLocal8Bit(info.dli_fname)).canonicalFilePath();
        if (!path.endsWith("/org/kde/kirigamiaddons/formcard/libformcardplugin.so"))
            return "未知";
    }
    if (path.isEmpty())
        return "未知";
    QFile file(QFileInfo(path).path() + "/kde-qmlmodule.version");
    if (!file.open(QIODevice::ReadOnly))
        return "未知";
    const auto version = file.read(32).trimmed();
    return version.isEmpty() ? QStringLiteral("未知") : QString::fromLatin1(version);
}

inline QString platformVersion()
{
    Dl_info info{};
    if (!dladdr(&Kirigami::Platform::PlatformTheme::staticMetaObject, &info) || !info.dli_fname)
        return "未知";
    const auto name = QFileInfo(QString::fromLocal8Bit(info.dli_fname)).canonicalFilePath();
    const auto prefix = QStringLiteral("/libKirigamiPlatform.so.");
    return name.contains(prefix) ? name.section(prefix, -1) : QStringLiteral("未知");
}

inline bool property(QObject *object, const char *key, QMetaType expected, bool writable = false)
{
    if (!object)
        return false;
    const auto *meta = object->metaObject();
    const auto field = meta->property(meta->indexOfProperty(key));
    return field.isReadable() && field.metaType() == expected && (!writable || field.isWritable());
}

inline QString mismatch(QQuickItem *background, const QString &component)
{
    const auto number = QMetaType::fromType<qreal>();
    const auto color = QMetaType::fromType<QColor>();
    const auto item = QMetaType::fromType<QQuickItem *>();
    auto *owner = background->parentItem();
    auto *shadow = background->property("shadow").value<QObject *>();
    auto *corners = background->property("corners").value<QObject *>();
    if (!shadow || !shadow->inherits("ShadowGroup") || !corners || !corners->inherits("CornersGroup"))
        return "shadow 或 corners 缺失或类型不符";
    if (!owner || !property(owner, "background", item) || owner->property("background").value<QObject *>() != background)
        return "宿主 background 已变化";
    if (!property(background, "radius", number))
        return "radius 不可读或类型不符";
    if (component == "CardSurface") {
        if (!property(background, "clickFeedback", QMetaType::fromType<bool>())
            || !property(background, "borderWidth", QMetaType::fromType<int>())
            || !property(background, "color", color))
            return "clickFeedback、borderWidth 或 color 缺失或类型不符";
        return {};
    }
    if (component == "FormSurface") {
        auto *card = owner->parentItem();
        if (!property(background, "_shadowSize", number)
            || !property(background, "rounded", QMetaType::fromType<bool>()))
            return "_shadowSize 或 rounded 缺失或类型不符";
        if (!property(card, "_background", item) || card->property("_background").value<QObject *>() != background)
            return "祖父项 _background 未指向表单背景";
        if (!property(card, "_borderWidth", number, true))
            return "祖父项 _borderWidth 缺失、只读或类型不符";
        if (!property(shadow, "size", number, true))
            return "shadow.size 缺失、只读或类型不符";
        auto *border = background->property("border").value<QObject *>();
        if (!property(border, "color", color, true) || !border->inherits("BorderGroup"))
            return "border.color 缺失、只读或类型不符";
        return {};
    }
    if (!owner->inherits("QQuickItemDelegate") || background->property("control").value<QObject *>() != owner)
        return "control 未指向当前 ItemDelegate";
    if (!property(background, "_colorOpacity", number) || !property(background, "_topRadius", number)
        || !property(background, "_bottomRadius", number) || !property(background, "color", color, true))
        return "_colorOpacity、_topRadius、_bottomRadius 或可写 color 不符";
    if (!property(owner, "leading", item) || !property(owner, "trailing", item))
        return "leading 或 trailing 缺失或类型不符";
    if (!property(owner, "horizontalPadding", number, true) || !property(owner, "verticalPadding", number))
        return "horizontalPadding 或 verticalPadding 类型或读写能力不符";
    auto *content = owner->property("contentItem").value<QObject *>();
    if (!content || (!content->inherits("QQuickRowLayout") && !content->inherits("QQuickColumnLayout")))
        return "contentItem 不是可识别的行列布局";
    return {};
}

} // namespace KirigamiCompatibility
