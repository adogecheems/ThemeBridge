// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "theme.h"

namespace ThemeBridgeProfile {
QString path();
QString load(ThemeBridgeTokens::Style &style, ThemeBridgeColors &colors, QJsonObject &page);
}
