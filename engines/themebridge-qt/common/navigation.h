// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QByteArray>
#include <QDebug>
#include <QFontMetricsF>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>
#include <climits>
#include <cmath>
#include "theme.h"

// 隔离回放显式提供规则。普通窗口从校验后的选择快照读取，随桌面外观变化更新。
namespace ThemeBridgeNavigation {
// 单行正文按逻辑字号的 1.5 倍取整。只补齐布局下限的差额，避免重复叠加变体留白。
inline QJsonObject formLayout(QJsonObject layout, const QFont &font)
{
    const int padding = layout.value("buttonPaddingY").toInt(-1);
    const int control = layout.value("controlHeight").toInt();
    const int action = layout.value("actionHeight").toInt();
    if (layout.value("version").toInt() != 2 || padding < 0 || control <= 0 || action < control)
        return layout;
    const qreal pixels = font.pixelSize() > 0 ? font.pixelSize()
        : font.pointSizeF() * QFontMetricsF(font).fontDpi() / 72;
    if (!std::isfinite(pixels) || pixels <= 0 || pixels >= INT_MAX / 2)
        return layout;
    const int minimum = qRound(1.5 * pixels) + 2 * padding;
    if (minimum > control) {
        layout.insert("controlHeight", minimum);
        layout.insert("actionHeight", action + minimum - control);
    }
    return layout;
}

inline bool validRow(const QJsonObject &row, int version)
{
    const QJsonObject sizes = row.value("values").toObject();
    const QJsonObject states = row.value("states").toObject();
    if (row.size() != 2 || sizes.size() != 13 || states.size() != 18)
        return false;
    for (const char *key : {"inset", "gap", "iconSize", "minHeight", "minWidth", "rowGap",
                            "focusWidth", "focusInset", "stroke", "radius", "margin",
                            "paddingX", "paddingY"}) {
        const int n = sizes.value(key).toInt(-1);
        if (n < 0 || n > 4096)
            return false;
    }
    for (const char *key : {"minHeight", "iconSize", "focusWidth"})
        if (sizes.value(key).toInt() < 1)
            return false;
    static const QRegularExpression color(QStringLiteral("\\A#[a-fA-F0-9]{6}\\z"));
    for (bool selected : {false, true}) {
        for (const char *key : {"", "hover", "pressed", "focus", "hover+focus", "pressed+focus",
                                "disabled", "inactive", "disabled+inactive"}) {
            const QString state = selected ? (*key ? QStringLiteral("selected+") + key
                                                   : QStringLiteral("selected"))
                                           : (*key ? QString::fromLatin1(key) : QStringLiteral("normal"));
            const QJsonObject paint = states.value(state).toObject();
            if (paint.size() != (version == 2 ? 5 : 4)
                || (version == 2 && !color.match(paint.value("icon").toString()).hasMatch()))
                return false;
            for (const char *field : {"fill", "text", "border", "focus"})
                if (!color.match(paint.value(field).toString()).hasMatch())
                    return false;
        }
    }
    return true;
}

inline const QJsonObject &replayProfile()
{
    static const QJsonObject data = []() -> QJsonObject {
        const QByteArray encoded = qgetenv("THEMEBRIDGE_NAVIGATION");
        if (encoded.isEmpty())
            return {};
        const auto obj = encoded.size() <= 65536 ? QJsonDocument::fromJson(encoded).object() : QJsonObject();
        const auto version = obj.value("version").toInt();
        if (obj.size() == 3 && (version == 1 || version == 2)
            && validRow(obj.value("horizontal").toObject(), version)
            && validRow(obj.value("vertical").toObject(), version))
            return obj;
        qWarning("ThemeBridge 导航参数无效或版本不受支持，本次进程停用导航接管");
        return {};
    }();
    return data;
}

inline bool validSurface(const QJsonObject &paint)
{
    static const QRegularExpression color(QStringLiteral("\\A#[a-fA-F0-9]{6}\\z"));
    if (paint.size() != 10)
        return false;
    for (const char *key : {"window", "card", "text", "button", "border", "accent", "onAccent"})
        if (!color.match(paint.value(key).toString()).hasMatch())
            return false;
    const int radius = paint.value("radius").toInt(-1);
    const int card = paint.value("cardRadius").toInt(-1);
    const int stroke = paint.value("stroke").toInt(-1);
    return radius >= 4 && radius <= card && card <= 256 && (stroke == 1 || stroke == 2);
}

inline const QJsonObject &replayLayout()
{
    static const QJsonObject layout = []() -> QJsonObject {
        const QByteArray raw = qgetenv("THEMEBRIDGE_SETTINGS_LAYOUT");
        if (raw.isEmpty() || replayProfile().isEmpty())
            return {};
        const auto obj = raw.size() <= 1024 ? QJsonDocument::fromJson(raw).object() : QJsonObject();
        const int version = obj.value("version").toInt();
        const bool indicator = obj.contains("indicatorSize");
        const bool stepper = obj.contains("spinStepWidth");
        const bool painted = obj.contains("paint");
        bool valid = (obj.size() == 6 && version == 1)
            || (version == 2 && obj.size() == 13 + int(indicator) + int(painted) + int(stepper)
                && (!painted || validSurface(obj.value("paint").toObject()))
                && (!indicator || obj.value("indicatorSize").toInt() == ThemeBridgeVisual::indicatorSize));
        if (version == 2) {
            for (const char *field : {"barHeight", "columnSpacing", "groupTitleHeight", "comboWidth",
                                      "spinWidth", "buttonPadding", "buttonPaddingY"}) {
                const int value = obj.value(field).toInt(-1);
                valid = valid && value >= 0 && value <= 4096;
            }
            valid = valid && obj.value("barHeight").toInt() > 0
                          && obj.value("comboWidth").toInt() > 0 && obj.value("spinWidth").toInt() > 0;
            if (stepper) {
                const int width = obj.value("spinStepWidth").toInt(-1);
                valid = valid && width > 0 && width <= (obj.value("spinWidth").toInt() - 1) / 2;
            }
        }
        for (const char *field : {"actionHeight", "actionPadding", "actionSpacing",
                                  "controlHeight", "buttonSpacing"}) {
            const int value = obj.value(field).toInt(-1);
            valid = valid && value >= 0 && value <= 4096;
        }
        if (valid && obj.value("controlHeight").toInt() > 0
            && obj.value("actionHeight").toInt() >= obj.value("controlHeight").toInt())
            return obj;
        qWarning("ThemeBridge 表单布局参数无效，停用表单接管");
        return {};
    }();
    return layout;
}

struct Page
{
    QJsonObject navigation, layout;
};

inline Page resolve(const ThemeBridgeColors &colors)
{
    if (qEnvironmentVariableIsSet("THEMEBRIDGE_NAVIGATION"))
        return {replayProfile(), replayLayout()};
    return {colors.settingsNavigation, colors.settingsLayout};
}
}
