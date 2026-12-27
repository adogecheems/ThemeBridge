// Generated from tokens.json and built-in .tbtheme files by tools/tokens.py. Do not edit.
#pragma once

namespace ThemeBridgeTokens {
inline constexpr int apiVersion = 2;
inline constexpr auto defaultDrawing = "enhanced";
inline constexpr const char *drawingStyles[] = {"standard", "enhanced", "soft", "native", "relaxed", "tinted"};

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

struct Palette {
    unsigned int window, base, view, text, muted, button, border;
    bool fixed = false;
    unsigned int accent = 0, ink = 0;
    int buttonBackground = -1;
};

struct Style {
    const char *id;
    int radius, cardRadius, controlHeight, barHeight;
    int surface, hover, selected, selectedHover, selectedText;
    const char *themes[18];
    Palette light, dark;
    const char *drawingStyle;
};
inline constexpr Style styles[] = {
    {"standard", 9, 12, 34, 46, 0, 7, 25, 32, 0, {
        "ThemeBridge-standard-blue", "ThemeBridge-standard-blue-dark",
        "ThemeBridge-standard-teal", "ThemeBridge-standard-teal-dark",
        "ThemeBridge-standard-green", "ThemeBridge-standard-green-dark",
        "ThemeBridge-standard-yellow", "ThemeBridge-standard-yellow-dark",
        "ThemeBridge-standard-orange", "ThemeBridge-standard-orange-dark",
        "ThemeBridge-standard-red", "ThemeBridge-standard-red-dark",
        "ThemeBridge-standard-pink", "ThemeBridge-standard-pink-dark",
        "ThemeBridge-standard-purple", "ThemeBridge-standard-purple-dark",
        "ThemeBridge-standard-slate", "ThemeBridge-standard-slate-dark",
    },
        {0xfafafb, 0xffffff, 0xffffff, 0x2e2e32, 0x606066, 0xe6e6e7, 0xdddddd},
        {0x222226, 0x2e2e32, 0x1d1d20, 0xf5f5f6, 0xc2c2c6, 0x38383b, 0x434346},
        "native",
    },
    {"enhanced", 9, 12, 34, 46, 15, 12, 30, 38, 0, {
        "ThemeBridge-blue", "ThemeBridge-blue-dark",
        "ThemeBridge-teal", "ThemeBridge-teal-dark",
        "ThemeBridge-green", "ThemeBridge-green-dark",
        "ThemeBridge-yellow", "ThemeBridge-yellow-dark",
        "ThemeBridge-orange", "ThemeBridge-orange-dark",
        "ThemeBridge-red", "ThemeBridge-red-dark",
        "ThemeBridge-pink", "ThemeBridge-pink-dark",
        "ThemeBridge-purple", "ThemeBridge-purple-dark",
        "ThemeBridge-slate", "ThemeBridge-slate-dark",
    },
        {0xfafafb, 0xffffff, 0xffffff, 0x2e2e32, 0x606066, 0xe6e6e7, 0xdddddd},
        {0x222226, 0x2e2e32, 0x1d1d20, 0xf5f5f6, 0xc2c2c6, 0x38383b, 0x434346},
        "tinted",
    },
    {"soft", 12, 12, 40, 46, 4, 7, 25, 32, 0, {
        "ThemeBridge-soft-blue", "ThemeBridge-soft-blue-dark",
        "ThemeBridge-soft-teal", "ThemeBridge-soft-teal-dark",
        "ThemeBridge-soft-green", "ThemeBridge-soft-green-dark",
        "ThemeBridge-soft-yellow", "ThemeBridge-soft-yellow-dark",
        "ThemeBridge-soft-orange", "ThemeBridge-soft-orange-dark",
        "ThemeBridge-soft-red", "ThemeBridge-soft-red-dark",
        "ThemeBridge-soft-pink", "ThemeBridge-soft-pink-dark",
        "ThemeBridge-soft-purple", "ThemeBridge-soft-purple-dark",
        "ThemeBridge-soft-slate", "ThemeBridge-soft-slate-dark",
    },
        {0xfafafb, 0xffffff, 0xffffff, 0x2e2e32, 0x606066, 0xe6e6e7, 0xdddddd},
        {0x222226, 0x2e2e32, 0x1d1d20, 0xf5f5f6, 0xc2c2c6, 0x38383b, 0x434346},
        "relaxed",
    },
};
} // namespace ThemeBridgeTokens

namespace ThemeBridgeVisual {
using ThemeBridgeTokens::Palette;
inline constexpr Palette nativePalette[] = {
    {0xfafafb, 0xffffff, 0xffffff, 0x2e2e32, 0x606066, 0xe6e6e7, 0xdddddd},
    {0x222226, 0x2e2e32, 0x1d1d20, 0xf5f5f6, 0xc2c2c6, 0x38383b, 0x434346},
};
inline constexpr unsigned int sidebars[][2] = {
    {0xebebed, 0xf3f3f5},
    {0x2e2e32, 0x28282c},
};
inline constexpr unsigned int darkCard = 0x333337;
inline constexpr int radius = 9;
inline constexpr int cardRadius = 12;
inline constexpr int controlHeight = 34;
inline constexpr int barHeight = 46;
inline constexpr int hover = 7;
inline constexpr int selected = 25;
inline constexpr int selectedHover = 32;
inline constexpr int buttonHover = 6;
inline constexpr int buttonPress = 22;
inline constexpr int windowShare = 40;
inline constexpr int buttonDuration = 200;
inline constexpr double buttonEasing[] = {0.25, 0.46, 0.45, 0.94};
inline constexpr double primaryLimit = 0.134;
} // namespace ThemeBridgeVisual
