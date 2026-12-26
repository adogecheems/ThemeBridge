TEMPLATE = lib
CONFIG += plugin c++17 release link_pkgconfig
CONFIG -= debug
PKGCONFIG += gio-2.0
packagesExist(pango) {
    PKGCONFIG += pango
    DEFINES += THEMEBRIDGE_PANGO
}
HEADERS += $$PWD/theme.h $$PWD/knobshadow.h $$PWD/tokens.h
SOURCES += $$PWD/theme.cpp
