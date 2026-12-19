"""Layer A: CSS theme skins for publication-grade and IDE-native schematic rendering."""
from __future__ import annotations

from dataclasses import dataclass

VALID_THEMES: tuple[str, ...] = ("classic", "paper", "dark", "xschem")


@dataclass(frozen=True)
class SchematicTheme:
    """Immutable color and typography specification for an SVG schematic skin."""

    name: str
    canvas_bg: str
    canvas_border: str
    header_divider: str
    header_title: str
    header_kind: str
    header_subtitle: str
    header_meta: str
    device_stroke: str
    device_fill: str
    device_bulk: str
    device_ref: str
    device_value: str
    subckt_fill: str
    subckt_stroke: str
    subckt_header_fill: str
    subckt_header_line: str
    subckt_module_text: str
    subckt_pin_text: str
    wire_signal: str
    wire_power: str
    wire_ground: str
    wire_clock: str
    wire_bus: str
    junction_fill: str
    port_fill: str
    port_stroke: str
    port_text: str
    dc_op_fill: str
    dc_op_stroke: str
    dc_op_text: str
    font_family: str = "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"

    def to_svg_style_block(self) -> str:
        """Emit an embedded CSS <style> block applying this theme across semantic SVG classes."""
        rules = [
            f"svg[data-theme='{self.name}'] {{ font-family: {self.font_family}; }}",
            f".device line, .device polyline, .device path {{ stroke: {self.device_stroke}; }}",
            f".device rect, .device circle, .device polygon {{ stroke: {self.device_stroke}; fill: {self.device_fill}; }}",
            f".device polygon.arrow, .device circle.arrow {{ fill: {self.device_stroke}; stroke: none; }}",
            f".device line.bulk {{ stroke: {self.device_bulk}; }}",
            f".device text.device-ref {{ fill: {self.device_ref}; }}",
            f".device text.device-value {{ fill: {self.device_value}; }}",
            f".instance.subckt > rect.subckt-body {{ fill: {self.subckt_fill}; stroke: {self.subckt_stroke}; }}",
            f".instance.subckt > rect.subckt-header {{ fill: {self.subckt_header_fill}; }}",
            f".instance.subckt > line.subckt-divider {{ stroke: {self.subckt_header_line}; }}",
            f".instance.subckt > text.instance-name {{ fill: {self.device_ref}; }}",
            f".instance.subckt > text.subckt-module {{ fill: {self.subckt_module_text}; }}",
            f".instance.subckt > text.subckt-pin {{ fill: {self.subckt_pin_text}; }}",
            f".instance.subckt > line.subckt-pin-lead {{ stroke: {self.device_stroke}; }}",
            f".wires path {{ stroke: {self.wire_signal}; }}",
            f".wires path[data-net-class='power'], path[data-net-class='power'] {{ stroke: {self.wire_power}; }}",
            f".wires path[data-net-class='ground'], path[data-net-class='ground'] {{ stroke: {self.wire_ground}; }}",
            f".wires path[data-net-class='clock'], path[data-net-class='clock'] {{ stroke: {self.wire_clock}; }}",
            f".wires path[data-net-class='bus'], path[data-net-class='bus'] {{ stroke: {self.wire_bus}; }}",
            f".wires circle, circle.junction {{ fill: {self.junction_fill}; }}",
            f".rail.power line {{ stroke: {self.wire_power}; }}",
            f".rail.power text {{ fill: {self.wire_power}; }}",
            f".rail.ground line {{ stroke: {self.wire_ground}; }}",
            f".rail.ground text {{ fill: {self.wire_ground}; }}",
            f".port-badge polygon {{ fill: {self.port_fill}; stroke: {self.port_stroke}; }}",
            f".port-badge text {{ fill: {self.port_text}; }}",
            f".dc-op-annotations rect {{ fill: {self.dc_op_fill}; stroke: {self.dc_op_stroke}; }}",
            f".dc-op-annotations text {{ fill: {self.dc_op_text}; }}",
        ]
        body = "\n    ".join(rules)
        return f"  <style>\n    {body}\n  </style>"


THEMES: dict[str, SchematicTheme] = {
    "classic": SchematicTheme(
        name="classic",
        canvas_bg="#ffffff",
        canvas_border="#e2e8f0",
        header_divider="#f1f5f9",
        header_title="#0f172a",
        header_kind="#64748b",
        header_subtitle="#475569",
        header_meta="#64748b",
        device_stroke="#0f172a",
        device_fill="#ffffff",
        device_bulk="#64748b",
        device_ref="#0f172a",
        device_value="#2563eb",
        subckt_fill="#f8fafc",
        subckt_stroke="#1d4ed8",
        subckt_header_fill="#dbeafe",
        subckt_header_line="#93c5fd",
        subckt_module_text="#1e40af",
        subckt_pin_text="#334155",
        wire_signal="#1e293b",
        wire_power="#dc2626",
        wire_ground="#334155",
        wire_clock="#7c3aed",
        wire_bus="#0369a1",
        junction_fill="#0f172a",
        port_fill="#f0f9ff",
        port_stroke="#0284c7",
        port_text="#0369a1",
        dc_op_fill="#fefce8",
        dc_op_stroke="#ca8a04",
        dc_op_text="#854d0e",
    ),
    "paper": SchematicTheme(
        name="paper",
        canvas_bg="#ffffff",
        canvas_border="#111827",
        header_divider="#d1d5db",
        header_title="#000000",
        header_kind="#374151",
        header_subtitle="#374151",
        header_meta="#4b5563",
        device_stroke="#000000",
        device_fill="#ffffff",
        device_bulk="#4b5563",
        device_ref="#000000",
        device_value="#1f2937",
        subckt_fill="#ffffff",
        subckt_stroke="#000000",
        subckt_header_fill="#f3f4f6",
        subckt_header_line="#9ca3af",
        subckt_module_text="#000000",
        subckt_pin_text="#1f2937",
        wire_signal="#000000",
        wire_power="#111827",
        wire_ground="#111827",
        wire_clock="#111827",
        wire_bus="#000000",
        junction_fill="#000000",
        port_fill="#ffffff",
        port_stroke="#111827",
        port_text="#000000",
        dc_op_fill="#f9fafb",
        dc_op_stroke="#374151",
        dc_op_text="#111827",
        font_family="Georgia, 'Times New Roman', Times, serif",
    ),
    "dark": SchematicTheme(
        name="dark",
        canvas_bg="#0b1120",
        canvas_border="#1e293b",
        header_divider="#1e293b",
        header_title="#f8fafc",
        header_kind="#94a3b8",
        header_subtitle="#cbd5e1",
        header_meta="#94a3b8",
        device_stroke="#e2e8f0",
        device_fill="#0f172a",
        device_bulk="#64748b",
        device_ref="#f8fafc",
        device_value="#60a5fa",
        subckt_fill="#111827",
        subckt_stroke="#38bdf8",
        subckt_header_fill="#1e293b",
        subckt_header_line="#334155",
        subckt_module_text="#7dd3fc",
        subckt_pin_text="#cbd5e1",
        wire_signal="#93c5fd",
        wire_power="#f87171",
        wire_ground="#94a3b8",
        wire_clock="#c084fc",
        wire_bus="#38bdf8",
        junction_fill="#f8fafc",
        port_fill="#0f172a",
        port_stroke="#38bdf8",
        port_text="#7dd3fc",
        dc_op_fill="#422006",
        dc_op_stroke="#f59e0b",
        dc_op_text="#fde68a",
    ),
    "xschem": SchematicTheme(
        name="xschem",
        canvas_bg="#ffffff",
        canvas_border="#cbd5e1",
        header_divider="#e2e8f0",
        header_title="#111827",
        header_kind="#475569",
        header_subtitle="#334155",
        header_meta="#475569",
        device_stroke="#0044cc",
        device_fill="#ffffff",
        device_bulk="#64748b",
        device_ref="#111827",
        device_value="#0044cc",
        subckt_fill="#f8fafc",
        subckt_stroke="#0044cc",
        subckt_header_fill="#e0ecff",
        subckt_header_line="#93c5fd",
        subckt_module_text="#003399",
        subckt_pin_text="#1f2937",
        wire_signal="#007a00",
        wire_power="#cc0000",
        wire_ground="#333333",
        wire_clock="#8b008b",
        wire_bus="#005f87",
        junction_fill="#007a00",
        port_fill="#fff5f5",
        port_stroke="#cc0000",
        port_text="#990000",
        dc_op_fill="#fefce8",
        dc_op_stroke="#b45309",
        dc_op_text="#78350f",
    ),
}


def get_theme(name: str) -> SchematicTheme:
    """Resolve a built-in schematic theme by name (case-insensitive)."""
    key = (name or "classic").strip().lower()
    if key not in THEMES:
        supported = ", ".join(VALID_THEMES)
        raise ValueError(f"Unknown schematic theme {name!r}. Supported themes: {supported}")
    return THEMES[key]
