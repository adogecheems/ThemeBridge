# SPDX-License-Identifier: GPL-3.0-or-later
"""综合样例的独立量尺，期望由调用者从人工标注或独立对照提供。"""
from .geometry import check_edges, check_geometry, check_hits, layout_metrics
from .pixels import check_colors, check_focus
from .performance import assess_performance, summarize_batch

__all__ = [
    "check_edges", "check_geometry", "check_hits", "layout_metrics",
    "check_colors", "check_focus", "assess_performance", "summarize_batch",
]
