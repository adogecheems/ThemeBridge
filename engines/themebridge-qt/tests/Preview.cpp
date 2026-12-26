// SPDX-License-Identifier: GPL-3.0-or-later
// Layout and screenshots only. No files are accessed by the simulated sync UI.
#include <QtWidgets>
#include <cstdio>

static QLabel *heading(const QString &text) {
    auto *label = new QLabel(text);
    QFont f = label->font();
    f.setWeight(QFont::Bold);
    label->setFont(f);
    return label;
}
static QLabel *dimLabel(const QString &text) {
    auto *label = new QLabel(text);
    auto *effect = new QGraphicsOpacityEffect(label);
    effect->setOpacity(0.7);
    label->setGraphicsEffect(effect);
    return label;
}
static QIcon icon(const char *name) {
    const auto fullName = QString::fromLatin1(name);
    const auto symbolicName = fullName == "application-menu" ? QStringLiteral("open-menu-symbolic")
                                                           : fullName + "-symbolic";
    QIcon value = QIcon::fromTheme(symbolicName, QIcon::fromTheme(fullName));
    if (value.isNull()) qFatal("Missing icon: %s", name);
    QPixmap pixels = value.pixmap(16, 16);
    QPainter paint(&pixels);
    paint.setCompositionMode(QPainter::CompositionMode_SourceIn);
    paint.fillRect(pixels.rect(), QApplication::palette().windowText().color());
    paint.end();
    return QIcon(pixels);
}
static QWidget *spacer() {
    auto *value = new QWidget;
    value->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Minimum);
    return value;
}
static QCheckBox *check(bool checked, bool asSwitch = false) {
    auto *value = new QCheckBox;
    value->setProperty("themeBridgeSwitch", asSwitch);
    value->setChecked(checked);
    return value;
}
int main(int argc, char **argv) {
    QApplication a(argc, argv);
    if (a.platformName() != "offscreen" || argc != 2) return 1;
    auto palette = a.palette();
    const QString style = a.style()->objectName();
    const QString highlight = palette.highlight().color().name();
    const QString surface = palette.window().color().name();
    std::fprintf(stderr, "%s %s %s %s\n", argv[1], qPrintable(style), qPrintable(surface), qPrintable(highlight));
    if (style.compare("ThemeBridgeQt", Qt::CaseInsensitive) != 0) return 2;
    QFont font("Noto Sans CJK SC");
    font.setPixelSize(14);
    a.setFont(font);
    QMainWindow w;
    w.setWindowTitle("文件同步");
    w.resize(792,558);
    auto *bar = w.addToolBar("工具栏");
    bar->setMovable(false);
    bar->setFixedHeight(50);
    bar->setIconSize(QSize(16,16));
    bar->addAction(icon("application-menu"), "菜单");
    bar->addAction(icon("view-refresh"), "刷新");
    bar->addWidget(spacer());
    auto *title = heading("文件同步");
    title->setAlignment(Qt::AlignCenter);
    bar->addWidget(title);
    bar->addWidget(spacer());
    auto *apply = new QPushButton("应用");
    apply->setDefault(true);
    bar->addWidget(apply);

    auto *body = new QWidget;
    w.setCentralWidget(body);
    auto *layout = new QHBoxLayout(body);
    layout->setContentsMargins(0,0,0,0);
    layout->setSpacing(0);
    auto *side = new QListWidget;
    side->setProperty("themeBridgeSidebar", true);
    side->setFixedWidth(174);
    side->setFrameShape(QFrame::NoFrame);
    side->setSpacing(3);
    side->setSelectionBehavior(QAbstractItemView::SelectRows);
    for (const char *name : {"常规","同步","通知","网络","高级"}) {
        auto *item = new QListWidgetItem(QString("  ") + name,side);
        item->setSizeHint(QSize(135,38));
    }
    side->setCurrentRow(1);
    layout->addWidget(side);
    auto *line = new QFrame;
    line->setFrameShape(QFrame::VLine);
    layout->addWidget(line);

    auto *page = new QVBoxLayout;
    page->setContentsMargins(24,8,24,14);
    page->setSpacing(7);
    layout->addLayout(page,1);
    auto *tabs = new QTabBar;
    tabs->setDrawBase(false);
    tabs->setExpanding(false);
    for (const char *name : {"同步设置","同步记录","高级选项"}) tabs->addTab(name);
    page->addWidget(tabs);

    auto *prefs = new QScrollArea;
    prefs->setWidgetResizable(true);
    prefs->setFixedHeight(136);
    auto *panel = new QWidget;
    panel->setBackgroundRole(QPalette::Base);
    prefs->setWidget(panel);
    auto *grid = new QGridLayout(panel);
    grid->setContentsMargins(10,0,10,0);
    grid->setSpacing(0);
    grid->setColumnStretch(0,1);
    auto *interval = new QSpinBox;
    interval->setButtonSymbols(QAbstractSpinBox::PlusMinus);
    interval->setRange(1,120);
    interval->setValue(15);
    interval->setFixedWidth(120);
    grid->addWidget(new QLabel("自动同步"),0,0);
    grid->addWidget(check(true, true),0,1,Qt::AlignRight);
    grid->addWidget(new QLabel("同步间隔（分钟）"),1,0);
    grid->addWidget(interval,1,1,Qt::AlignRight);
    grid->addWidget(new QLabel("仅在连接电源时同步"),2,0);
    grid->addWidget(check(false, true),2,1,Qt::AlignRight);
    page->addWidget(prefs);
    page->addSpacing(2);
    page->addWidget(heading("文件夹"));

    auto *tools = new QHBoxLayout;
    tools->setSpacing(6);
    auto *find = new QLineEdit;
    find->addAction(icon("edit-find"), QLineEdit::LeadingPosition);
    find->setPlaceholderText("搜索文件夹");
    tools->addWidget(find);
    auto *list = new QToolButton;
    list->setIcon(icon("view-list"));
    list->setCheckable(true);
    list->setChecked(true);
    tools->addWidget(list);
    auto *add = new QToolButton;
    add->setIcon(icon("list-add"));
    tools->addWidget(add);
    auto *remove = new QToolButton;
    remove->setIcon(icon("list-remove"));
    tools->addWidget(remove);
    page->addLayout(tools);

    auto *folders = new QListWidget;
    folders->setSelectionBehavior(QAbstractItemView::SelectRows);
    folders->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOn);
    folders->setIconSize(QSize(22,22));
    for (const auto &info : QStringList{"documents 文档 4.2","pictures 照片 2.8","music 音乐 1.5",
            "videos 视频 6.2","download 下载 1.8","publicshare 共享 1.7","templates 模板 0.9"}) {
        auto parts = info.split(' ');
        auto *item = new QListWidgetItem(folders);
        item->setSizeHint(QSize(320,40));
        auto *row = new QWidget;
        auto *r = new QHBoxLayout(row);
        r->setContentsMargins(10,0,10,0);
        auto *symbol = new QLabel;
        auto folderIcon = icon(qPrintable("folder-" + parts.at(0)));
        symbol->setPixmap(folderIcon.pixmap(QSize(16,16)));
        r->addWidget(symbol);
        r->addWidget(new QLabel(parts.at(1)),1);
        r->addWidget(dimLabel(parts.at(2)+" GB"));
        folders->setItemWidget(item,row);
    }
    folders->setCurrentRow(1);
    folders->setFixedHeight(134);
    page->addWidget(folders);

    auto *status = new QHBoxLayout;
    status->setSpacing(12);
    status->addWidget(dimLabel("同步进度"));
    auto *progress = new QProgressBar;
    progress->setTextVisible(false);
    progress->setValue(64);
    status->addWidget(progress,1);
    status->addWidget(new QLabel("64%"));
    page->addLayout(status);
    page->addStretch(1);
    auto *actions = new QHBoxLayout;
    actions->setSpacing(8);
    auto *show = check(true);
    show->setText("显示隐藏文件");
    actions->addWidget(show);
    actions->addStretch();
    actions->addWidget(new QPushButton("取消"));
    auto *save = new QPushButton("立即同步");
    save->setDefault(true);
    actions->addWidget(save);
    page->addLayout(actions);
    w.show();
    w.activateWindow();
    if (auto *focus = a.focusWidget()) focus->clearFocus();
    QTimer::singleShot(40, [&] {
        const QPoint pos = add->rect().center();
        QCursor::setPos(add->mapToGlobal(pos));
        add->setAttribute(Qt::WA_UnderMouse,true);
        add->update();
    });
    QTimer::singleShot(490, [&] {
        if (w.size() != QSize(792,558)) std::fprintf(stderr,"size %dx%d\n", w.width(),w.height());
        const auto pixmap = w.grab();
        a.exit(pixmap.save(argv[1]) ? 0 : 3);
    });
    return a.exec();
}
