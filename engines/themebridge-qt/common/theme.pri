TEMPLATE = lib
CONFIG += plugin c++17 release link_pkgconfig
CONFIG -= debug
PKGCONFIG += gio-2.0
packagesExist(pango) {
    PKGCONFIG += pango
    DEFINES += THEMEBRIDGE_PANGO
}
HEADERS += $$PWD/theme.h $$PWD/knobshadow.h $$PWD/cardshadow.h $$PWD/lighting.h $$PWD/tokens.h $$PWD/profile.h $$PWD/profile_rules.h
SOURCES += $$PWD/theme.cpp $$PWD/profile.cpp
HEADERS += $$PWD/choicemark.h
