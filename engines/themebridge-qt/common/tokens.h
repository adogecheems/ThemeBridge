// Generated from tokens.json and built-in .tbtheme files by tools/tokens.py. Do not edit.
#pragma once
#include <QPointF>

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
    const char *theme, *variant;
    Palette light, dark;
    const char *drawingStyle;
};
inline constexpr Style styles[] = {
    {"standard", 9, 12, 34, 46, 0, 7, 25, 32, 0,
        "adwaita", "standard",
        {0xfafafb, 0xffffff, 0xffffff, 0x2e2e32, 0x606066, 0xe6e6e7, 0xdddddd},
        {0x222226, 0x2e2e32, 0x1d1d20, 0xf5f5f6, 0xc2c2c6, 0x38383b, 0x434346},
        "native",
    },
    {"enhanced", 9, 12, 34, 46, 15, 12, 30, 38, 0,
        "adwaita", "enhanced",
        {0xfafafb, 0xffffff, 0xffffff, 0x2e2e32, 0x606066, 0xe6e6e7, 0xdddddd},
        {0x222226, 0x2e2e32, 0x1d1d20, 0xf5f5f6, 0xc2c2c6, 0x38383b, 0x434346},
        "tinted",
    },
    {"soft", 12, 14, 40, 46, 4, 7, 17, 24, 0,
        "adwaita", "soft",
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
inline constexpr int windowMargin = 24;
inline constexpr int contentMargin = 12;
inline constexpr int layoutSpacing = 12;
inline constexpr int smallSpacing = 4;
inline constexpr int mediumSpacing = 6;
inline constexpr int largeSpacing = 8;
inline constexpr int toolbarSpacing = 6;
inline constexpr int buttonSpacing = 6;
inline constexpr int buttonPadding = 16;
inline constexpr int navigationInset = 6;
inline constexpr int navigationPadding = 14;
inline constexpr int navigationSpacing = 8;
inline constexpr int navigationHeight = 36;
inline constexpr int navigationGap = 2;
inline constexpr int iconSize = 16;
inline constexpr int indicatorSize = 20;
inline constexpr int focusWidth = 2;
inline constexpr int actionHeight = 54;
inline constexpr int actionPadding = 14;
inline constexpr int actionSpacing = 12;
inline constexpr int formStrongWeight = 700;
inline constexpr int formCheckRadius = 6;
inline constexpr int formRadioDot = 8;
inline constexpr int formChoiceStroke = 2;
inline constexpr int hover = 7;
inline constexpr int selected = 25;
inline constexpr int selectedHover = 32;
inline constexpr int textSelection = 30;
inline constexpr int retainedSelection = 10;
inline constexpr int formMarkSize = 20;
inline constexpr double formMarkStroke = 2.5;
inline constexpr QPointF formTick[] = {{4.5, 10}, {8.5, 14}, {15.5, 6.5}};
inline constexpr QPointF formDash[] = {{5, 10}, {15, 10}};
inline constexpr int browseShare[] = {38, 40};
inline constexpr int cardShare[] = {25, 33};
inline constexpr int barShare[] = {90, 90};
inline constexpr int sidebarShare[] = {120, 120};
inline constexpr int tabShare[] = {188, 180};
inline constexpr int surfaceWeight(int surface, int share) {
    const int weight = (surface * share + 50) / 100;
    return weight > 100 ? 100 : weight;
}
inline constexpr int pressWeight(int hover, int selected) {
    return (hover + selected + 1) / 2;
}
inline constexpr int buttonHover = 6;
inline constexpr int buttonPress = 22;
inline constexpr int windowShare = 40;
inline constexpr int buttonDuration = 200;
inline constexpr double buttonEasing[] = {0.25, 0.46, 0.45, 0.94};
inline constexpr double primaryLimit = 0.134;
} // namespace ThemeBridgeVisual
