// Generated from themebridge/rules.py by tools/tokens.py. Do not edit.
#pragma once
#include "tokens.h"

namespace ThemeBridgeRules {
using ThemeBridgeTokens::Style;
inline constexpr int version = 2;
inline constexpr int idLimit = 32;
inline constexpr auto identifier = R"(\A[a-z][a-z0-9]*(?:-[a-z0-9]+)*\z)";
inline constexpr auto rgb = R"(\A#[0-9a-fA-F]{6}\z)";
inline constexpr const char *fields[] = {"style", "metrics", "mix", "palette"};
inline constexpr const char *groups[] = {"metrics", "mix"};
inline constexpr const char *modes[] = {"light", "dark"};
inline constexpr const char *roles[] = {"window", "base", "view", "text", "muted", "button", "border"};
inline constexpr const char *fixedRoles[] = {"accent", "ink"};

struct Number { const char *group, *key; int lower, upper; int Style::*member; };
inline constexpr Number numbers[] = {
    {"metrics", "radius", 4, 256, &Style::radius},
    {"metrics", "cardRadius", 1, 256, &Style::cardRadius},
    {"metrics", "controlHeight", 26, 256, &Style::controlHeight},
    {"metrics", "barHeight", 1, 256, &Style::barHeight},
    {"mix", "surface", 0, 100, &Style::surface},
    {"mix", "hover", 0, 100, &Style::hover},
    {"mix", "selected", 0, 100, &Style::selected},
    {"mix", "selectedHover", 0, 100, &Style::selectedHover},
    {"mix", "selectedText", 0, 100, &Style::selectedText},
};

struct Bound { const char *key; int factor; int Style::*left, Style::*right; };
inline constexpr Bound bounds[] = {
    {"radius", 1, &Style::radius, &Style::cardRadius},
    {"radius", 2, &Style::radius, &Style::controlHeight},
    {"controlHeight", 1, &Style::controlHeight, &Style::barHeight},
};
} // namespace ThemeBridgeRules
