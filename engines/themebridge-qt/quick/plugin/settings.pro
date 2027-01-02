include(../../common/theme.pri)
TARGET = themebridgeqttheme
QT += qml quick
HEADERS += navigationtext.h ../../common/navigationglyphs.h ../../common/buttonfocus.h ../../common/navigation.h
SOURCES += settings.cpp
packagesExist(pangocairo) {
    PKGCONFIG += pangocairo
    DEFINES += THEMEBRIDGE_NAVIGATION_PANGO
}
