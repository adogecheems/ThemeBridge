// SPDX-License-Identifier: GPL-3.0-or-later
#include "navigationglyphs.h"

#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    using namespace ThemeBridgeGlyphs;
    // 普通单行继承桌面字重。控件自设的字族、字号、字重和字距应交还原生委托。
    const auto inherited = app.font();
    const QString title = QStringLiteral("示例标题");
    if (!inheritedRow(inherited, title) || inheritedRow(inherited, QStringLiteral("带\t制表"))) return 13;
    QFont explicitFont = inherited;
    explicitFont.setWeight(QFont::DemiBold);
    if (inheritedRow(explicitFont, title)) return 14;
    explicitFont = inherited;
    explicitFont.setFamily(QStringLiteral("ApplicationBrand"));
    if (inheritedRow(explicitFont, title)) return 15;
    explicitFont = inherited;
    explicitFont.setPointSizeF(inherited.pointSizeF() + 4);
    if (inheritedRow(explicitFont, title)) return 16;
    explicitFont = inherited;
    explicitFont.setLetterSpacing(QFont::AbsoluteSpacing, 3);
    if (inheritedRow(explicitFont, title)) return 17;
    QJsonArray result;
    for (int size : {11, 16}) {
        QFont font("Adwaita Sans", size, QFont::Bold);
        if (weight(font) != PANGO_WEIGHT_BOLD) return 1;
        auto run = shape(font, 96, QStringLiteral("常规"));
        if (!run.layout || run.width <= 0 || run.baseline <= 0 || run.baseline > run.height) return 2;
        result.append(QJsonArray{run.width, run.height, run.baseline});
        for (auto scale : {1., 1.25, 1.5, 2.}) {
            const auto pixels = raster(run, scale, QColor("#942741"));
            if (pixels.width() != qCeil(run.width * scale) || pixels.height() != qCeil(run.height * scale)
                || pixels.devicePixelRatio() != scale) return 3;
            bool visible = false;
            for (int y = 0; y < pixels.height(); ++y)
                for (int x = 0; x < pixels.width(); ++x)
                    if (qAlpha(pixels.pixel(x,y))) visible = true;
            if (!visible) return 4;
        }
        if (shape(font, 96, "").layout || shape(font, 96, "x\ny").layout
            || shape(font, 96, QString(1025, 'x')).layout || !raster(run, 0, Qt::red).isNull()
            || !raster(run, 100000, Qt::black).isNull()) return 5;
        if (!shape(font, 96, QString(1024, 'x')).layout) return 8;
        QFont custom = font;
        custom.setFamilies({QStringLiteral("Adwaita Sans"), QStringLiteral("Sans Serif")});
        if (shape(custom, 96, "Ab").layout) return 9;
        custom = font;
        custom.setKerning(false);
        if (shape(custom, 96, "AV").layout) return 10;
        custom = font;
        custom.setStyleStrategy(QFont::NoFontMerging);
        if (shape(custom, 96, QStringLiteral("常规")).layout) return 11;
        custom = font;
        custom.setFamily(QStringLiteral("ThemeBridgeMissingFamily"));
        auto replacement = shape(custom, 96, QStringLiteral("Mixed 常规"));
        if (!replacement.layout || raster(replacement, 1.5, Qt::blue).isNull()) return 12;
        font.setUnderline(true);
        if (shape(font, 96, "A").layout) return 6;
        font.setUnderline(false);
        font.setLetterSpacing(QFont::AbsoluteSpacing, 3);
        if (shape(font, 96, "A").layout) return 7;
    }
    puts(QJsonDocument(result).toJson(QJsonDocument::Compact).constData());
    return 0;
}
