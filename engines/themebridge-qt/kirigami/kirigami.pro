# SPDX-License-Identifier: GPL-3.0-or-later
include(../common/theme.pri)
TARGET = ThemeBridgeQt
CONFIG += no_plugin_name_prefix
QT += quick qml
isEmpty(KF6_INCLUDE_DIR): KF6_INCLUDE_DIR = $$[QT_INSTALL_PREFIX]/include/KF6
isEmpty(KF6_LIB_DIR): KF6_LIB_DIR = $$[QT_INSTALL_LIBS]
INCLUDEPATH += $$KF6_INCLUDE_DIR $$KF6_INCLUDE_DIR/Kirigami/Platform
LIBS += -L$$KF6_LIB_DIR -lKirigamiPlatform -ldl
HEADERS += compatibility.h
SOURCES += platform.cpp
RESOURCES += form.qrc
