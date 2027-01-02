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
// 仅在 JSON 解析成功后核对这两类原始记号。仅选择快照内禁止数组，部署清单可以包含数组。
QString checkTokens(const QByteArray &data, QString &field)
{
    static const QRegularExpression token(
        R"json(("(?:[^"\\]++|\\.)*+")\s*(:)?|[{}\[]|(-?[0-9][0-9.eE+-]*))json");
    const auto text = QString::fromUtf8(data);
    auto it = token.globalMatch(text);
    QVector<QSet<QString>> seen;
    QStringList path;
    int profileStart = -1;
    const auto location = [&]() {
        return path.size() > 2 && path[0] == "selection" && path[1] == "profile"
            ? path.mid(2).join('.') : path.join('.');
    };
    while (it.hasNext()) {
        const auto match = it.next();
        const auto part = match.captured(0);
        if (part == "{") {
            if (path.size() == 2 && path[0] == "selection" && path[1] == "profile")
                profileStart = match.capturedStart();
            seen.append(QSet<QString>());
            path.append(QString());
        } else if (seen.isEmpty()) {
            return "invalid";
        } else if (part == "}") {
            if (profileStart >= 0 && path.size() == 3) {
                if (text.mid(profileStart, match.capturedEnd() - profileStart).toUtf8().size() > 16384)
                    return "invalid";
                profileStart = -1;
            }
            seen.removeLast();
            path.removeLast();
        } else if (path.size() > 1 && path[0] != "selection") {
            continue;
        } else if (part == "[" && path[0] == "selection") {
            field = location();
            return field == "version" ? "unsupported-version" : "invalid";
        } else if (!match.captured(2).isEmpty()) {
            const auto raw = match.captured(1);
            // 转义写法不同的同名键也算重复。
            const auto key = raw.contains('\\')
                ? QJsonDocument::fromJson("[" + raw.toUtf8() + "]").array().at(0).toString()
                : raw.mid(1, raw.size() - 2);
            path.last() = key.isEmpty() ? QStringLiteral("''") : key;
            if (key.isEmpty() || seen.last().contains(key)) {
                field = location();
                return "invalid";
            }
            seen.last().insert(key);
        } else if ((path[0] == "selection" || path[0] == "version") && match.capturedStart(3) >= 0
                   && (part.contains('.') || part.contains('e', Qt::CaseInsensitive))) {
            field = location();
            return field == "version" ? "unsupported-version" : "invalid";
        }
    }
    return seen.isEmpty() ? QString() : QStringLiteral("invalid");
}

bool validStyle(const QString &style)
{
    for (const auto &entry : ThemeBridgeTokens::styles)
        if (style == QLatin1String(entry.id))
            return true;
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

QString validateLayer(const QString &effect, QJsonValue value, const QString &path)
{
    if (!value.isObject() || value.toObject().isEmpty())
        return path;
    static const QRegularExpression color(rgb);
    auto layers = value.toObject();
    for (auto mode : modes) {
        const auto layer = layers.take(mode);
        if (layer.isUndefined())
            continue;
        const auto location = path + '.' + mode;
        if (!layer.isObject())
            return location;
        auto data = layer.toObject();
        if (effect == "gradient") {
            for (auto stop : {"from", "to"})
                if (!color.match(data.take(stop).toString()).hasMatch())
                    return location + '.' + stop;
            const auto direction = data.take("direction").toString();
            if (direction != "up" && direction != "down" && direction != "left" && direction != "right")
                return location + ".direction";
        } else {
            if (!color.match(data.take("color").toString()).hasMatch())
                return location + ".color";
            for (auto axis : {"x", "y"}) {
                const int number = data.take(axis).toInt(-9);
                if (number < -8 || number > 8)
                    return location + '.' + axis;
            }
            const int blur = data.take("blur").toInt(-1);
            if (blur < 0 || blur > 12)
                return location + ".blur";
        }
        const int opacity = data.take("opacity").toInt(-1);
        if (opacity < 0 || opacity > 100)
            return location + ".opacity";
        if (!data.isEmpty())
            return location + '.' + data.constBegin().key();
    }
    return layers.isEmpty() ? QString() : path + '.' + layers.constBegin().key();
}

QString validateBackground(QJsonValue value, Style &candidate)
{
    const auto path = QStringLiteral("controls.button.background");
    if (!value.isObject())
        return path;
    static const QRegularExpression color(rgb);
    auto background = value.toObject();
    for (auto mode : modes) {
        const auto entry = background.take(mode);
        if (entry.isUndefined())
            continue;
        const auto text = entry.toString();
        if (!color.match(text).hasMatch())
            return path + '.' + mode;
        auto &scheme = QLatin1String(mode) == QLatin1String("dark") ? candidate.dark : candidate.light;
        scheme.buttonBackground = text.mid(1).toInt(nullptr, 16);
    }
    return background.isEmpty() ? QString() : path + '.' + background.constBegin().key();
}

template<size_t N>
bool member(const QString &key, const char *const (&list)[N])
{
    for (auto item : list)
        if (key == QLatin1String(item)) return true;
    return false;
}

QString validateNavigation(QJsonValue value)
{
    const QString root = QStringLiteral("controls.navigation");
    if (!value.isObject()) return root;
    auto node = value.toObject();
    for (const auto orientation : orientations) {
        const auto path = root + '.' + orientation;
        const auto row = node.take(orientation);
        if (!row.isObject()) return path;
        auto fields = row.toObject();
        for (const auto key : navigationLengths) {
            const auto name = QString::fromLatin1(key);
            const int minimum = (name == "iconSize" || name == "minHeight" || name == "focusWidth");
            const int length = fields.take(name).toInt(-1);
            if (length < minimum || length > 4096) return path + '.' + name;
        }
        if (!fields.isEmpty()) return path + '.' + fields.constBegin().key();
    }
    const auto states = node.take("states");
    if (!states.isObject()) return root + ".states";
    if (!node.isEmpty()) return root + '.' + node.constBegin().key();
    const auto entries = states.toObject();
    static const QRegularExpression color(rgb);
    for (auto it = entries.constBegin(); it != entries.constEnd(); ++it) {
        const auto path = root + ".states." + it.key();
        const auto patch = it.value().toObject();
        if (!member(it.key(), navigationStates) || patch.isEmpty()) return path;
        for (auto ink = patch.constBegin(); ink != patch.constEnd(); ++ink) {
            const auto text = ink.value().toString();
            if (!member(ink.key(), navigationInks) || !(color.match(text).hasMatch()
                || (text.startsWith('@') && (member(text.mid(1), roles) || member(text.mid(1), fixedRoles)))))
                return path + '.' + ink.key();
        }
    }
    return {};
}

QString validateControls(QJsonValue value, Style &candidate)
{
    // 个人主题缺省时使用自己的共享色板，不能沿用内置标准的控件覆盖。
    candidate.light.buttonBackground = candidate.dark.buttonBackground = -1;
    if (value.isUndefined())
        return {};
    if (!value.isObject())
        return "controls";
    auto controls = value.toObject();
    if (controls.isEmpty())
        return "controls.button";
    if (controls.contains("navigation")) {
        auto error = validateNavigation(controls.take("navigation"));
        if (!error.isEmpty()) return error;
    }
    for (const auto &key : {QStringLiteral("button"), QStringLiteral("entry"), QStringLiteral("switch")}) {
        const auto control = controls.take(key);
        if (control.isUndefined())
            continue;
        const auto path = QStringLiteral("controls.") + key;
        if (!control.isObject())
            return path;
        auto group = control.toObject();
        if (key == "button") {
            if (group.isEmpty())
                return path + ".background";
            const auto fill = group.take("background");
            if (!fill.isUndefined()) {
                const auto error = validateBackground(fill, candidate);
                if (!error.isEmpty())
                    return error;
            }
        } else if (key == "switch" && !group.contains("transition")) {
            return path + ".transition";
        } else if (group.isEmpty()) {
            return path;
        }
        if (key != "entry" && group.contains("transition")) {
            const int duration = group.take("transition").toInt(-1);
            if (duration < 0 || duration > 2000)
                return path + ".transition";
        }
        if (key == "switch" && !group.isEmpty())
            return path + '.' + group.constBegin().key();
        for (auto it = group.constBegin(); it != group.constEnd(); ++it) {
            const auto field = path + '.' + it.key();
            if (key == "button" ? (it.key() != "gradient" && it.key() != "outerShadow") : it.key() != "innerShadow")
                return field;
            const auto error = validateLayer(it.key(), it.value(), field);
            if (!error.isEmpty())
                return error;
        }
    }
    return controls.isEmpty() ? QString() : "controls." + controls.constBegin().key();
}

QString validateFields(QJsonObject obj, Style &candidate)
{
    for (auto name : fields)
        if (!obj.contains(name))
            return name;
    const auto controls = validateControls(obj.take("controls"), candidate);
    if (!controls.isEmpty())
        return controls;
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

QString ThemeBridgeProfile::path()
{
    const auto root = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    return root.isEmpty() ? QString() : root + "/themebridge/.themebridge-integration.json";
}

QString ThemeBridgeProfile::load(ThemeBridgeTokens::Style &style, ThemeBridgeColors &c, QJsonObject &page)
{
    QFile file(path());
    const QFileInfo info(file);
    const QFileInfo parent(info.absolutePath());
    if (file.fileName().isEmpty() || info.isSymLink() || parent.isSymLink()
        || (parent.exists() && (!parent.isDir() || !parent.isExecutable())))
        return "unreadable";
    if (!info.exists())
        return c.highContrast ? "high-contrast" : "not-applied";
    if (!info.isFile() || !file.open(QIODevice::ReadOnly))
        return "unreadable";
    // 同一记录还含恢复清单。上面对绘制配置单独保留 16 KiB 上限。
    constexpr int limit = 4 * 1024 * 1024;
    const auto data = file.read(limit + 1);
    if (file.error() != QFileDevice::NoError)
        return "unreadable";
    if (data.size() > limit)
        return "invalid";
    const auto doc = QJsonDocument::fromJson(data);
    if (!doc.isObject())
        return "invalid";
    const auto record = doc.object();
    const auto selection = record.value("selection").toObject();
    c.requestedTheme = selection.value("style").toString();
    auto &field = c.validationField;
    const auto error = checkTokens(data, field);
    if (!error.isEmpty())
        return error;
    if (record.value("version").toInt() != 1) {
        field = "version";
        return "unsupported-version";
    }
    if (!record.contains("selection")) {
        field = "selection";
        return "missing";
    }
    const auto theme = selection.value("theme").toString();
    const auto variant = selection.value("variant").toString();
    static const QRegularExpression identifier(ThemeBridgeRules::identifier);
    const auto validId = [](const QString &id) {
        return id.size() <= ThemeBridgeRules::idLimit && identifier.match(id).hasMatch();
    };
    if (!validId(theme) || !validId(variant) || !validStyle(c.requestedTheme)) {
        field = !validId(theme) ? "selection.theme" : !validId(variant) ? "selection.variant" : "selection.style";
        return "invalid";
    }
    bool matches = c.requestedTheme == "user-" + theme + "-" + variant;
    for (const auto &entry : ThemeBridgeTokens::styles)
        if (c.requestedTheme == QLatin1String(entry.id))
            matches = theme == QLatin1String(entry.theme) && variant == QLatin1String(entry.variant);
    if (!matches) {
        field = "selection.style";
        return "mismatch";
    }
    if (!selection.value("profile").isObject()) {
        field = "selection.profile";
        return selection.contains("profile") ? "invalid" : "missing";
    }
    for (auto it = selection.constBegin(); it != selection.constEnd(); ++it)
        if (it.key() != "theme" && it.key() != "variant" && it.key() != "style" && it.key() != "profile") {
            field = "selection." + it.key();
            return "invalid";
        }
    auto obj = selection.value("profile").toObject();
    if (obj.take("version").toInt() != ThemeBridgeRules::version) {
        field = "version";
        return "unsupported-version";
    }
    const auto id = obj.value("style").toString();
    const bool valid = validStyle(id);
    if (!valid || id != c.requestedTheme) {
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
    if (obj.value("controls").toObject().contains("navigation"))
        page = selection.value("profile").toObject();
    // 保留已验证的导航几何，高对比度不向其余控件发布自定义色板。
    if (c.highContrast) return "high-contrast";
    c.selection = selection;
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
