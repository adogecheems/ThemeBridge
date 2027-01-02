// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "workspace.h"

void Workspace::setupEditor()
{
    auto page = views["editor"] = new QWidget;
    auto column = new QVBoxLayout(page);
    auto bar = new QHBoxLayout;
    auto modes = new QButtonGroup(page);
    auto stack = new QStackedWidget;
    auto editor = data["editor"].toObject();
    auto source = editor["image"].toArray();
    QImage image(source.at(0).toArray().size(), source.size(), QImage::Format_RGB32);
    for (int y = 0; y < image.height(); ++y) {
        auto line = source.at(y).toArray();
        for (int x = 0; x < image.width(); ++x) image.setPixelColor(x, y, QColor(line.at(x).toString()));
    }
    auto preview = record.watch("preview", new QLabel);
    preview->setAlignment(Qt::AlignCenter);
    auto zoomIn = record.watch("zoomIn", tool("放大"));
    auto zoomOut = record.watch("zoomOut", tool("缩小"));
    auto ratio = new QLabel;
    ratio->setTextFormat(Qt::PlainText);
    auto updateCaption = [=] {
        ratio->setText(fileNames.value("lake") + "  " + preview->property("percent").toString() + "%");
    };
    connect(pages, &QStackedWidget::currentChanged, page, updateCaption);
    auto zoom = [=](int percent) {
        percent = qBound(25, percent, 400);
        preview->setProperty("percent", percent);
        updateCaption();
        // 输入是原色像素矩阵。只缩放内容，不修改工具区或控件的尺寸。
        preview->setPixmap(QPixmap::fromImage(image.scaledToWidth(percent * image.width(), Qt::FastTransformation)));
    };
    zoom(editor["zoom"].toInt());
    connect(zoomIn, &QToolButton::clicked, this, [=] { zoom(preview->property("percent").toInt() + 25); });
    connect(zoomOut, &QToolButton::clicked, this, [=] { zoom(preview->property("percent").toInt() - 25); });
    stack->addWidget(scrollable(preview));
    auto paper = record.watch("paper", new QTextBrowser);
    paper->setPlainText(editor["paper"].toString());
    // 纸张为文档内容，白底黑字不随工具区配色切换。
    QPalette paperColors = paper->palette();
    paperColors.setColor(QPalette::Base, Qt::white);
    paperColors.setColor(QPalette::Text, Qt::black);
    paper->setPalette(paperColors);
    stack->addWidget(paper);
    auto textPage = new QWidget;
    auto body = record.watch("body", new QPlainTextEdit(editor["text"].toString()));
    auto textLayout = new QVBoxLayout(textPage);
    auto search = new QHBoxLayout;
    auto find = record.watch("find", new QLineEdit);
    find->setPlaceholderText("查找");
    auto replacement = record.watch("replacement", new QLineEdit);
    replacement->setPlaceholderText("替换为");
    auto replace = record.watch("replace", new QPushButton("替换"));
    search->addWidget(find);
    search->addWidget(replacement);
    search->addWidget(replace);
    textLayout->addLayout(search);
    textLayout->addWidget(body);
    stack->addWidget(textPage);
    auto match = [=] {
        if (find->text().isEmpty()) return false;
        if (body->find(find->text(), QTextDocument::FindCaseSensitively)) return true;
        auto start = body->textCursor();
        start.movePosition(QTextCursor::Start);
        body->setTextCursor(start);
        return body->find(find->text(), QTextDocument::FindCaseSensitively);
    };
    connect(find, &QLineEdit::returnPressed, this, match);
    connect(replace, &QPushButton::clicked, this, [=] {
        if (find->text().isEmpty()) return;
        if (body->textCursor().selectedText() == find->text() || match())
            body->insertPlainText(replacement->text());
    });
    auto select = [=](int index) {
        stack->setCurrentIndex(index);
        zoomIn->setVisible(!index);
        zoomOut->setVisible(!index);
        ratio->setVisible(!index);
    };
    QStringList ids{"image", "document", "text"}, labels{"图片", "文档", "文本"};
    for (int i = 0; i < ids.size(); ++i) {
        auto button = record.watch(ids[i], tool(labels[i]));
        button->setCheckable(true);
        modes->addButton(button, i);
        bar->addWidget(button);
        connect(button, &QToolButton::clicked, this, [=] { select(i); });
    }
    modes->button(2)->setChecked(true);
    select(2);
    bar->addStretch();
    bar->addWidget(zoomOut);
    bar->addWidget(ratio);
    bar->addWidget(zoomIn);
    auto close = record.watch("close", new QPushButton("关闭"));
    bar->addWidget(close);
    column->addLayout(bar);
    column->addWidget(stack);
    confirmDiscard = [=] {
        if (body->document()->isModified()) {
            if (record.page != "editor") navigate("editor");
            QMessageBox prompt(QMessageBox::Question, "未保存的修改", data["errors"].toObject()["dirty"].toString(),
                               QMessageBox::NoButton, page);
            prompt.setTextFormat(Qt::PlainText);
            prompt.setInformativeText(fileNames.value("notes"));
            record.watch("unsaved", &prompt);
            auto discard = record.watch("discard", prompt.addButton("放弃修改", QMessageBox::DestructiveRole));
            auto keep = record.watch("keep", prompt.addButton("继续编辑", QMessageBox::RejectRole));
            prompt.setDefaultButton(keep);
            prompt.exec();
            activateWindow();
            if (prompt.clickedButton() != discard) { body->setFocus(); return false; }
            body->setPlainText(editor["text"].toString());
        }
        return true;
    };
    connect(close, &QPushButton::clicked, this, [this] {
        if (confirmDiscard()) navigate("transfers");
    });
    record.observe([=](Frame &frame) {
        if (frame.window == this && sidebar->isVisible()) {
            Object bounds;
            auto viewport = sidebar->viewport();
            for (auto value : data["pages"].toArray()) {
                auto id = value.toObject()["id"].toString();
                auto rect = sidebar->visualItemRect(links[id]).intersected(viewport->rect());
                if (rect.isEmpty()) continue;
                auto corner = viewport->mapTo(this, rect.topLeft());
                bounds[id] = Array{corner.x(), corner.y(), rect.width(), rect.height()};
            }
            frame.values["pageLinks"] = bounds;
        }
        if (record.page != "editor") return;
        frame.values["mode"] = ids[stack->currentIndex()];
        frame.values["zoom"] = preview->property("percent").toInt();
        frame.values["previewCaption"] = ratio->text();
        auto prompt = qobject_cast<QMessageBox *>(frame.window);
        frame.values["promptFile"] = prompt ? prompt->informativeText() : QStringLiteral("");
        frame.values["dirty"] = body->document()->isModified();
        const QString text = body->toPlainText();
        const auto cursor = body->textCursor();
        const auto preedit = cursor.block().layout()->preeditAreaText();
        frame.values["text"] = text;
        frame.values["findText"] = find->text();
        frame.values["replacementText"] = replacement->text();
        frame.values["paperText"] = paper->toPlainText();
        frame.values["composing"] = !preedit.isEmpty();
        frame.values["preedit"] = preedit;
        // Qt 的位置是 UTF-16 偏移，统一按 Unicode 码点报告半开区间。
        frame.values["selection"] = Array{int(text.left(cursor.selectionStart()).toUcs4().size()),
                                          int(text.left(cursor.selectionEnd()).toUcs4().size())};
    });
}
