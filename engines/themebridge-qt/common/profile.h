// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "theme.h"

namespace ThemeBridgeProfile {
QString load(const QString &gtkTheme, ThemeBridgeTokens::Style &style, ThemeBridgeColors &colors);
}
