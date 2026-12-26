// SPDX-License-Identifier: GPL-3.0-or-later
#include "profile.h"
#include "profile_rules.h"
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRegularExpression>
#include <QSet>
#include <QStandardPaths>

namespace {
using namespace ThemeBridgeRules;

// QJsonDocument 会合并重复键，也会把 1.0、1e0 转成与整数 1 相同的值。
// 仅在 JSON 解析成功后核对这两类原始记号。版本 1 只允许对象和标量。
QString checkTokens(const QByteArray &data, QString &field)
{
    static const QRegularExpression token(
        R"json(("(?:[^"\\]++|\\.)*+")\s*(:)?|[{}\[]|(-?[0-9][0-9.eE+-]*))json");
    const auto text = QString::fromUtf8(data);
    auto it = token.globalMatch(text);
    QVector<QSet<QString>> seen;
    QStringList path;
    while (it.hasNext()) {
        const auto match = it.next();
        const auto part = match.captured(0);
        if (part == "{") {
            seen.append(QSet<QString>());
            path.append(QString());
        } else if (seen.isEmpty()) {
            return "invalid";
        } else if (part == "}") {
            seen.removeLast();
            path.removeLast();
        } else if (part == "[") {
            field = path.join('.');
            return field == "version" ? "unsupported-version" : "invalid";
        } else if (!match.captured(2).isEmpty()) {
            const auto raw = match.captured(1);
            // 转义写法不同的同名键也算重复。
            const auto key = raw.contains('\\')
                ? QJsonDocument::fromJson("[" + raw.toUtf8() + "]").array().at(0).toString()
                : raw.mid(1, raw.size() - 2);
            path.last() = key.isEmpty() ? QStringLiteral("''") : key;
            if (key.isEmpty() || seen.last().contains(key)) {
                field = path.join('.');
                return "invalid";
            }
            seen.last().insert(key);
        } else if (match.capturedStart(3) >= 0
                   && (part.contains('.') || part.contains('e', Qt::CaseInsensitive))) {
            field = path.join('.');
            return field == "version" ? "unsupported-version" : "invalid";
        }
    }
    return seen.isEmpty() ? QString() : QStringLiteral("invalid");
}

bool validStyle(const QString &style)
{
    if (!style.startsWith("user-") || style.size() > 6 + 2 * idLimit)
        return false;
    static const QRegularExpression id(identifier);
    const auto parts = style.mid(5);
    // 主题和变体自身都可含连字符。
    for (int i = 1; i <= idLimit && i < parts.size(); ++i)
        if (parts[i] == '-' && parts.size() - i - 1 <= idLimit
            && id.match(parts.left(i)).hasMatch() && id.match(parts.mid(i + 1)).hasMatch())
            return true;
    return false;
}

QString validateFields(QJsonObject obj, Style &candidate)
{
    for (auto name : fields)
        if (!obj.contains(name))
            return name;
    const auto palette = obj.take("palette");
    obj.remove("style");
    for (auto group : groups) {
        const auto value = obj.take(group);
        if (!value.isObject())
            return group;
        auto values = value.toObject();
        const QString prefix = QString::fromLatin1(group) + '.';
        for (const auto &rule : numbers) {
            if (QLatin1String(rule.group) != QLatin1String(group))
                continue;
            const int number = values.take(rule.key).toInt(rule.lower - 1);
            if (number < rule.lower || number > rule.upper)
                return prefix + rule.key;
            candidate.*rule.member = number;
        }
        if (!values.isEmpty())
            return prefix + values.constBegin().key();
    }
    if (!obj.isEmpty())
        return obj.constBegin().key();
    for (const auto &bound : bounds)
        if ((candidate.*bound.left) * bound.factor > candidate.*bound.right)
            return QStringLiteral("metrics.") + bound.key;

    if (!palette.isObject())
        return "palette";
    auto schemes = palette.toObject();
    bool independent = false;
    for (auto mode : modes)
        for (auto key : fixedRoles)
            if (schemes.value(mode).toObject().contains(key))
                independent = true;
    static const QRegularExpression color(rgb);
    for (auto mode : modes) {
        const auto scheme = schemes.take(mode);
        const auto prefix = QStringLiteral("palette.") + mode;
        if (!scheme.isObject())
            return prefix;
        auto colors = scheme.toObject();
        for (auto role : roles)
            if (!color.match(colors.take(role).toString()).hasMatch())
                return prefix + '.' + role;
        if (independent)
            for (auto role : fixedRoles)
                if (!color.match(colors.take(role).toString()).hasMatch())
                    return prefix + '.' + role;
        if (!colors.isEmpty())
            return prefix + '.' + colors.constBegin().key();
    }
    return schemes.isEmpty() ? QString() : QStringLiteral("palette.") + schemes.constBegin().key();
}
} // namespace

// Preview and deployment both place the resolved profile beside the GTK files.
// Use only the user's exact theme directory, never an arbitrary search path.
QString ThemeBridgeProfile::load(const QString &gtkTheme, ThemeBridgeTokens::Style &style, ThemeBridgeColors &c)
{
    static const QRegularExpression pattern(
        R"(\AThemeBridge-(user-[a-z0-9]+(?:-[a-z0-9]+)+?)-([a-z]+)(?:-dark)?\z)");
    const auto match = pattern.match(gtkTheme);
    if (!match.hasMatch())
        return "unknown";
    bool known = false;
    for (const auto &preset : ThemeBridgeTokens::presets)
        if (match.captured(2) == QLatin1String(preset.name))
            known = true;
    if (!known)
        return "unknown";
    const auto root = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    if (root.isEmpty())
        return "unreadable";
    QFile file(root + "/themes/" + gtkTheme + "/themebridge.json");
    const QFileInfo info(file);
    constexpr int limit = 16384;
    if (info.isSymLink())
        return "unreadable";
    if (!info.exists())
        return "missing";
    if (!info.isFile() || !file.open(QIODevice::ReadOnly))
        return "unreadable";
    const auto data = file.read(limit + 1);
    if (file.error() != QFileDevice::NoError)
        return "unreadable";
    if (data.size() > limit)
        return "invalid";
    const auto doc = QJsonDocument::fromJson(data);
    if (!doc.isObject())
        return "invalid";
    auto obj = doc.object();
    auto &field = c.validationField;
    const auto error = checkTokens(data, field);
    if (!error.isEmpty())
        return error;
    // 早期的版本 1 配置未写入版本号。
    const auto version = obj.take("version");
    if (!version.isUndefined() && version.toInt() != ThemeBridgeRules::version) {
        field = "version";
        return "unsupported-version";
    }
    const auto id = obj.value("style").toString();
    const bool valid = validStyle(id);
    if (!valid || id != match.captured(1)) {
        field = "style";
        return valid ? "mismatch" : "invalid";
    }
    const auto drawing = obj.take("drawingStyle");
    static const QRegularExpression drawingId(ThemeBridgeRules::identifier);
    if (!drawing.isUndefined() && (drawing.toString().size() > ThemeBridgeRules::idLimit
        || !drawingId.match(drawing.toString()).hasMatch())) {
        field = "drawingStyle";
        return "invalid";
    }
    // 完整验证后才发布，避免回退时混入部分个人主题参数。
    auto candidate = style;
    field = validateFields(obj, candidate);
    if (!field.isEmpty())
        return "invalid";
    c.styleId = id;
    c.requestedDrawingStyle = drawing.toString();
    style = candidate;
    const auto palette = obj.value("palette").toObject();
    const auto colors = palette.value(c.dark ? "dark" : "light").toObject();
    c.window = colors.value("window").toString();
    c.base = colors.value("base").toString();
    c.view = colors.value("view").toString();
    c.text = colors.value("text").toString();
    c.muted = colors.value("muted").toString();
    c.button = colors.value("button").toString();
    c.border = colors.value("border").toString();
    if (colors.contains("accent")) {
        c.accent = colors.value("accent").toString();
        c.ink = colors.value("ink").toString();
    }
    return {};
}
