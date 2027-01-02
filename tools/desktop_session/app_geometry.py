# SPDX-License-Identifier: GPL-3.0-or-later
"""只核对临时账号内 qBittorrent 自行保存的主窗口几何。"""
from configparser import RawConfigParser
import re
import struct

SOURCE = dict(path=".config/qBittorrent/qBittorrent.conf", section="MainWindow", key="geometry",
              sidebarKey=r"GUI/MainWindow\FiltersSidebarWidth", splitterKey="TorrentProperties/SplitterSizes")
GEOMETRY = struct.Struct(">IHH4i4iiBBi4i")
ESCAPES = {ord(k): v for k, v in zip('0abtnvfr"\\', b'\0\a\b\t\n\v\f\r"\\', strict=True)}


def read_layout(home):
    """不改配置，不回传其他字段。首次打开前应只有测试账号预置的偏好。"""
    path = home / SOURCE["path"]
    if path.resolve() != path:
        raise ValueError("应用设置不能指向临时账号之外")
    config = RawConfigParser(delimiters=("=",))
    config.optionxform = str
    config.read_string(path.read_text())
    recorded = dict(geometry=config.get(SOURCE["section"], SOURCE["key"], fallback=None),
                    sidebar=config.get(*SOURCE["sidebarKey"].split("/", 1), fallback=None),
                    splitter=config.get(*SOURCE["splitterKey"].split("/", 1), fallback=None))
    return recorded if any(value is not None for value in recorded.values()) else None


def _decode(raw):
    # Qt 的 ini 格式用一至两位十六进制数，也会为含逗号的值加双引号。
    if not isinstance(raw, str) or len(raw) > 512:
        raise ValueError("缺少有效的窗口保存值")
    value = raw[1:-1] if raw.startswith('"') and raw.endswith('"') else raw
    if not value.startswith("@ByteArray(") or not value.endswith(")"):
        raise ValueError("应用未保存 Qt 窗口几何")
    chars = value[11:-1].encode("ascii")
    data = bytearray()
    index = 0
    while index < len(chars):
        c = chars[index]
        index += 1
        if c == 92:
            if chars[index:index + 1] == b"x":
                match = re.match(rb"x([0-9a-fA-F]{1,2})", chars[index:])
                if not match:
                    raise ValueError("无效的窗口几何字节")
                c = int(match[1], 16)
                index += match.end()
            elif index < len(chars) and chars[index] in ESCAPES:
                c = ESCAPES[chars[index]]
                index += 1
            else:
                raise ValueError("不支持的窗口几何转义")
        data.append(c)
    if len(data) != GEOMETRY.size:
        raise ValueError("窗口几何长度不符")
    return GEOMETRY.unpack(data)


def decode_geometry(raw):
    fields = _decode(raw)
    if fields[:3] != (0x1D9D0CB, 3, 0) or fields[11:15] != (0, 0, 0, 1280):
        raise ValueError("非预期的 Qt 保存版本、屏幕或窗口状态")

    def rect(start):
        x, y, right, bottom = fields[start:start + 4]
        w, h = right - x + 1, bottom - y + 1
        if not (0 < w <= 1280 and 0 < h <= 800):
            raise ValueError("保存的窗口尺寸超出桌面")
        return [x, y, w, h]

    return dict(raw=raw, frame=rect(3), normal=rect(7), client=rect(15), screenWidth=fields[14])


def decode_layout(value):
    data = decode_geometry(value["geometry"])
    sidebar, splitter = value["sidebar"], value["splitter"]
    if sidebar is not None and not re.fullmatch(r"[0-9]{1,4}", sidebar):
        raise ValueError("侧栏设置不符合已核实的格式")
    sizes = None
    if splitter is not None:
        text = splitter[1:-1] if splitter.startswith('"') and splitter.endswith('"') else splitter
        if not re.fullmatch(r"[0-9]{1,4},[0-9]{1,4}", text):
            raise ValueError("上下分栏设置不符合已核实的格式")
        sizes = [int(size) for size in text.split(",")]
    return dict(data, sidebarRaw=sidebar, sidebarWidth=int(sidebar) if sidebar is not None else None,
                splitterRaw=splitter, splitterSizes=sizes)


def review_geometry(row, account, history):
    """将正常退出后的设置与下个入口启动前的值串联，不据此推断视觉结果。"""
    raw = row["geometry"]
    prior = raw["prior"]
    previous, stamp = history.get(account, (None, 0))
    if (any(raw[key] != value for key, value in SOURCE.items())
            or prior != previous
            or not stamp < raw["priorAt"] <= row["start"] < row["exited"] <= raw["savedAt"]):
        raise ValueError("主窗尺寸来源或跨入口保存顺序不符")
    if raw["saved"] is None:
        raise ValueError("未取得正常退出后的应用保存值")
    saved = decode_layout(raw["saved"])
    history[account] = raw["saved"], raw["savedAt"]
    return dict(raw, saved=saved, prior=decode_layout(prior) if prior is not None else None)
