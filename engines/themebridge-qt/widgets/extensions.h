// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QString>
class QWidget;
class QStackedWidget;
class QHBoxLayout;

// Roles are inferred from Qt's public controls and layout relationships.
// Dynamic properties allow a custom control to opt in or out before polish.
namespace ThemeBridgeExtension {
enum class Surface { None, Navigation, GroupedNavigation, SidebarPane, Panel, Track, Status, Selection, Card, Browse };
Surface surfaceFor(const QWidget *widget);
bool navigation(const QWidget *widget);
bool secondarySidebar(const QWidget *widget);
bool flatBar(const QWidget *widget);
const QWidget *sidebarBefore(const QWidget *handle);
bool groupLabel(const QWidget *widget);
bool sidebarScrollBar(const QWidget *widget);
bool table(const QWidget *widget);
bool heading(const QWidget *widget);
bool editor(const QWidget *widget);
bool card(const QWidget *widget);
bool cardList(const QWidget *widget);
bool singleCardRow(const QWidget *widget);
bool fieldButton(const QWidget *widget);
bool symbols(const QWidget *widget);
QHBoxLayout *pageBar(const QWidget *widget);
QStackedWidget *pageStack(const QWidget *widget);
QString caption(QString text);
} // namespace ThemeBridgeExtension
