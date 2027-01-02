# SPDX-License-Identifier: GPL-3.0-or-later
"""框架注册表。构建、打包和运行时均可查询，无需启动桌面。"""
from dataclasses import dataclass
from os.path import lexists
from pathlib import Path

SAMPLES = Path(__file__).resolve().parent / "samples"
GTK3_MODULE = "gtk3/libthemebridge-gtk3.so"
GTK4_MODULE = "gtk4/libthemebridge-gtk4.so"
GTK4_LOADER = "gtk4/modules/libthemebridge-loader.so"
QT_STYLE = "ThemeBridgeQt"
QT_QML = f"qt/qml/{QT_STYLE}"
# Kirigami 复用 Qt 6 插件路径，缺少它不影响常规 Quick 控件。
KIRIGAMI_PLUGIN = f"qt/qt6/kf6/kirigami/platform/{QT_STYLE}.so"
OVERLAY_TEMPLATES = ("profile.css", "surfaces.css", "relaxed.css", "tinted.css")
ACTIONS = {"generate": "生成", "preview": "预览", "deploy": "应用", "refresh": "同步",
           "diagnose": "诊断", "export": "导出"}
STATUS = {"ready": "文件就绪", "missing": "缺少文件", "absent": "未安装"}
_COMMON = ("navigation.text", "navigation.icon", "button.background", "button.gradient",
           "button.outerShadow", "entry.innerShadow", "button.radius",
           "button.hover", "button.pressed", "entry.focus",
           "row.selected", "slider.accent", "switch.accent", "search.translucent")
_QUICK_FILES = tuple(f"{QT_QML}/{file}" for file in
                     ("Theme/libthemebridgeqttheme.so", "qmldir", "Theme/qmldir", "Button.qml",
                      "Frame.qml", "Card.qml"))
_QUICK_EFFECTS = (*_COMMON, "switch.animation")
_GTK_EFFECTS = (*_COMMON, "search.inset", "switch.animation")
_GTK = ("generate", "deploy", "refresh", "diagnose")
_QT = ("deploy", "refresh", "diagnose")


@dataclass(frozen=True)
class ThemeCheck:
    """只有确认主题加载异常时才提示用户，检查未完成时仍保留详情。"""
    details: str
    has_problem: bool = False


@dataclass(frozen=True)
class Framework:
    key: str
    name: str
    engine: str
    provider: str
    actions: tuple[str, ...]
    files: tuple[str, ...] = ()
    preview: str = ""
    sample: str = ""
    effects: tuple[str, ...] = ()
    fallback: str = ""
    optional: bool = False
    # 第一个文件为入口，后续为复用的样例。与编译产物不同，它们随 Python 包分发。
    qml_samples: tuple[str, ...] = ()

    def __post_init__(self):
        if not set(self.actions) <= ACTIONS.keys() or bool(self.preview) != ("preview" in self.actions):
            raise ValueError(f"{self.key} 操作声明无效")

    def require(self, action):
        if action not in self.actions:
            raise RuntimeError(f"{self.name} 不支持{ACTIONS.get(action, action)}")
        return self.provider

    def paths(self, bundle, theme):
        return tuple(Path(bundle) / name.format(theme=theme) for name in self.files)

    def uninstalled(self, bundle):
        # 空文件和断开的链接都是损坏，不能当作未安装跳过。
        return self.optional and not lexists(Path(bundle) / self.files[0])

    def probe(self, bundle, theme):
        """只判定本地文件，运行中的加载情况由适配器诊断。"""
        paths = self.paths(bundle, theme)
        missing = [str(p.relative_to(bundle)) for p in paths if not present(p)]
        state = "ready"
        available = list(self.actions)
        if self.uninstalled(bundle):
            state = "absent"
            available = []
        elif missing:
            state = "missing" if paths[0].parent.is_dir() else "absent"
            available = []
        else:
            if self.sample and not present(Path(bundle) / self.sample):
                missing.append(self.sample)
            missing.extend(f"themebridge/samples/{name}" for name in self.qml_samples if not present(SAMPLES / name))
            if missing:
                state = "missing"
                available.remove("preview")
        return dict(name=self.name, engine=self.engine, status=state, actions=available, missing=missing)


def present(path):
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def registry(*items):
    result = {item.key: item for item in items}
    if len(result) != len(items):
        raise ValueError("重复的框架标识")
    return result


def _gtk(key, name, folder, files, fallback, preview="", *, extras=()):
    return Framework(key, name, "ThemeBridge GTK", "gtk", _GTK + (("preview",) if preview else ()),
                     tuple(f"themes/{{theme}}/{folder}/{file}" for file in files) + extras,
                     preview, effects=_GTK_EFFECTS, fallback=fallback)


def _widgets(key, name):
    return Framework(key, name, "ThemeBridge Qt", "qt", (*_QT, "preview"),
                     (f"qt/{key}/styles/libthemebridge{key}.so",), "widgets", f"samples/{key}",
                     _COMMON, "保留 Widgets 样式的默认效果")


REGISTRY = registry(
    _gtk("gtk3", "GTK 3", "gtk-3.0", ("gtk.css", "gtk-dark.css", "navigation.ini"), "保留 GTK 3 模板的默认效果", "gtk3",
         extras=(GTK3_MODULE,)),
    _gtk("gtk4", "GTK 4", "gtk-4.0", ("gtk.css", "gtk-dark.css", "navigation.ini", "accent-widgets.css",
         "libadwaita-tweaks.css", "tokens.css", *OVERLAY_TEMPLATES), "保留 GTK 4 模板的默认效果", "gtk4",
         extras=(GTK4_MODULE, GTK4_LOADER)),
    _gtk("libadwaita", "libadwaita", "gtk-4.0", ("libadwaita.css", "libadwaita-tweaks.css",
         "tokens.css", "navigation.ini", *OVERLAY_TEMPLATES), "保留 libadwaita 原生效果",
         extras=(GTK4_MODULE, GTK4_LOADER)),
    _widgets("qt5", "Qt 5 Widgets"),
    _widgets("qt6", "Qt 6 Widgets"),
    Framework("quick", "Qt Quick 6", "ThemeBridge Qt", "qt", (*_QT, "preview"),
              _QUICK_FILES, "quick", qml_samples=("Reading.qml",),
              effects=_QUICK_EFFECTS, fallback="保留 Quick 样式的默认效果"),
    Framework("kirigami", "Qt 6 Kirigami", "ThemeBridge Qt", "qt", (*_QT, "preview"),
              (KIRIGAMI_PLUGIN, *_QUICK_FILES), "quick", optional=True,
              qml_samples=("ReadingKirigami.qml", "Reading.qml"),
              effects=(*_QUICK_EFFECTS, "card.background", "card.radius", "card.spacing", "header.background"),
              fallback="沿用 Kirigami 的默认效果，保留应用自定外观"),
)
# 模块归相应适配器包所有。已安装的适配器缺少单个文件时仍须报错。
PROVIDERS = tuple(dict.fromkeys(item.provider for item in REGISTRY.values() if "deploy" in item.actions))
INSTALLED = tuple(key for key in PROVIDERS if Path(__file__).with_name(f"{key}_adapter.py").is_file())
ENGINES = tuple(dict.fromkeys(item.engine for item in REGISTRY.values() if item.provider in INSTALLED))
QT_PLUGINS = {item.key: item.files[0] for item in REGISTRY.values() if item.provider == "qt"}


def available_frameworks(bundle):
    """回归默认覆盖全部框架，仅跳过未安装的可选扩展。"""
    return tuple(key for key, item in REGISTRY.items() if not item.uninstalled(bundle))


def plan(action, frameworks=None):
    """同一适配器只调用一次，按声明顺序提供本次操作的目标框架。"""
    selected = {}
    for item in (REGISTRY if frameworks is None else frameworks).values():
        if action in item.actions:
            selected.setdefault(item.provider, []).append(item.key)
    return selected


def artifacts(themes, *, gtk=None, qt=None, providers=PROVIDERS):
    """应用检查必需文件。构建和打包另取预览程序、主题索引、图片及声明式控件。"""
    files = set()
    for item in REGISTRY.values():
        if item.optional or item.provider not in providers:
            continue
        for name in item.files:
            if "{theme}" in name:
                files.update(name.format(theme=theme) for theme in themes)
            else:
                files.add(name)
        if qt and item.sample:
            files.add(item.sample)
    if gtk and "gtk" in providers:
        extra = {"index.theme", "gtk-3.0/thumbnail.png"}
        for asset in (gtk / "src/assets").iterdir():
            if asset.suffix in (".png", ".svg"):
                files.add(f"gtk-shared/assets/{asset.name}")
        files.update(f"themes/{theme}/{name}" for theme in themes for name in extra)
    if qt and "qt" in providers:
        for source in (qt / "quick/qml").rglob("*"):
            if source.name == "qmldir" or source.suffix in (".qml", ".qmltypes"):
                files.add(f"qt/{source.relative_to(qt / 'quick')}")
    return sorted(files)
