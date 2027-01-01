include(../common/theme.pri)
TARGET = themebridgeqt$$QT_MAJOR_VERSION
QT += widgets
SOURCES += plugin.cpp base.cpp complex.cpp extensions.cpp navigation.cpp
HEADERS += ../common/buttonfocus.h base.h complex.h style.h extensions.h navigation.h settingslayout.h ../common/navigation.h ../common/navigationglyphs.h symbols.h
OTHER_FILES += style.json
packagesExist(pangocairo) {
    PKGCONFIG += pangocairo
    DEFINES += THEMEBRIDGE_NAVIGATION_PANGO
}
