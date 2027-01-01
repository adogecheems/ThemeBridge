include(../common/theme.pri)
TARGET = themebridgeqt$$QT_MAJOR_VERSION
QT += widgets
SOURCES += plugin.cpp base.cpp complex.cpp extensions.cpp navigation.cpp
HEADERS += ../common/buttonfocus.h base.h complex.h style.h extensions.h navigation.h ../common/navigation.h symbols.h
OTHER_FILES += style.json
