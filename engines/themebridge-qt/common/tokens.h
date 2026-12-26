// Generated from tokens.json and styles.json by tools/tokens.py. Do not edit.
#pragma once

namespace ThemeBridgeTokens {
struct Accent { const char *name; unsigned int fill, light, dark; };
inline constexpr Accent presets[] = {
    {"blue", 0x3584e4, 0x0461be, 0x81d0ff},
    {"teal", 0x2190a4, 0x007184, 0x7bdff4},
    {"green", 0x3a944a, 0x15772e, 0x8de698},
    {"yellow", 0xc88800, 0x905300, 0xffc057},
    {"orange", 0xed5b00, 0xb62200, 0xff9c5b},
    {"red", 0xe62d42, 0xc00023, 0xff888c},
    {"pink", 0xd56199, 0xa2326c, 0xffa0d8},
    {"purple", 0x9141ac, 0x8939a4, 0xfba7ff},
    {"slate", 0x6f8396, 0x526678, 0xbbd1e5},
};

struct Style {
    const char *id;
    int radius, cardRadius, controlHeight, barHeight;
    int surface, hover, selected, selectedHover, selectedText;
    const char *themes[18];
};
inline constexpr Style styles[] = {
    {"enhanced", 9, 12, 34, 46, 6, 12, 22, 28, 58, {
        "ThemeBridge-blue", "ThemeBridge-blue-dark",
        "ThemeBridge-teal", "ThemeBridge-teal-dark",
        "ThemeBridge-green", "ThemeBridge-green-dark",
        "ThemeBridge-yellow", "ThemeBridge-yellow-dark",
        "ThemeBridge-orange", "ThemeBridge-orange-dark",
        "ThemeBridge-red", "ThemeBridge-red-dark",
        "ThemeBridge-pink", "ThemeBridge-pink-dark",
        "ThemeBridge-purple", "ThemeBridge-purple-dark",
        "ThemeBridge-slate", "ThemeBridge-slate-dark",
    }},
    {"soft", 14, 18, 40, 52, 13, 9, 17, 23, 50, {
        "ThemeBridge-soft-blue", "ThemeBridge-soft-blue-dark",
        "ThemeBridge-soft-teal", "ThemeBridge-soft-teal-dark",
        "ThemeBridge-soft-green", "ThemeBridge-soft-green-dark",
        "ThemeBridge-soft-yellow", "ThemeBridge-soft-yellow-dark",
        "ThemeBridge-soft-orange", "ThemeBridge-soft-orange-dark",
        "ThemeBridge-soft-red", "ThemeBridge-soft-red-dark",
        "ThemeBridge-soft-pink", "ThemeBridge-soft-pink-dark",
        "ThemeBridge-soft-purple", "ThemeBridge-soft-purple-dark",
        "ThemeBridge-soft-slate", "ThemeBridge-soft-slate-dark",
    }},
    {"standard", 9, 12, 34, 46, 0, 7, 14, 19, 0, {
        "ThemeBridge-standard-blue", "ThemeBridge-standard-blue-dark",
        "ThemeBridge-standard-teal", "ThemeBridge-standard-teal-dark",
        "ThemeBridge-standard-green", "ThemeBridge-standard-green-dark",
        "ThemeBridge-standard-yellow", "ThemeBridge-standard-yellow-dark",
        "ThemeBridge-standard-orange", "ThemeBridge-standard-orange-dark",
        "ThemeBridge-standard-red", "ThemeBridge-standard-red-dark",
        "ThemeBridge-standard-pink", "ThemeBridge-standard-pink-dark",
        "ThemeBridge-standard-purple", "ThemeBridge-standard-purple-dark",
        "ThemeBridge-standard-slate", "ThemeBridge-standard-slate-dark",
    }},
};
} // namespace ThemeBridgeTokens
