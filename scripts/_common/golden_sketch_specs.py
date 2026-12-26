"""Textbook-grade 10*Z^2 SketchSpec definitions for the 6 curated Golden Calibration circuits."""
from __future__ import annotations

from cktir_flow.sketch import (
    BranchSpec,
    MirrorSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
)


def _spec_ota_5t() -> SketchSpec:
    """5T OTA with diode-connected tail current mirror (efx8jakksk)."""
    return SketchSpec(
        module_name="ota_5t",
        branches=(
            BranchSpec("left", ("XM3", "XM1"), axis_x=220, top_y=70, gap=40, orients=("MY", "R0")),
        ),
        mirrors=(
            MirrorSpec("right", "left", symmetry_x=290, ref_map=(("XM3", "XM4"), ("XM1", "XM2"))),
        ),
        places=(
            PlaceSpec("XM6", "MY", at=(100, 230)),
            PlaceSpec("XM5", "R0", at=(280, 230)),
            PlaceSpec("ibias", "R0", at=(50, 210)),
            PlaceSpec("vinp", "R0", at=(160, 170)),
            PlaceSpec("vinn", "MY", at=(420, 170)),
            PlaceSpec("vout", "MY", at=(420, 130)),
        ),
        rails=(
            RailSpec("VDD", "power", y=30, x_span=(80, 400), marker_x=290, taps=(("XM3", "S"), ("XM4", "S"))),
            RailSpec("VSS", "ground", y=270, x_span=(80, 400), marker_x=290, taps=(("XM6", "S"), ("XM5", "S"))),
        ),
        routes=(
            RouteSpec("ibias", "direct", a=("ibias", "P"), b=("XM6", "D")),
            RouteSpec("ibias", "diode", diode_ref="XM6"),
            RouteSpec("ibias", "direct", a=("XM6", "G"), b=("XM5", "G")),
            RouteSpec("net0", "diode", diode_ref="XM3"),
            RouteSpec("net0", "direct", a=("XM3", "G"), b=("XM4", "G")),
            RouteSpec("net0", "direct", a=("XM3", "D"), b=("XM1", "D")),
            RouteSpec("vout", "direct", a=("XM4", "D"), b=("XM2", "D")),
            RouteSpec("vout", "direct", a=(360, 130), b=("vout", "P")),
            RouteSpec("net1", "trunk", axis="h", coord=200, taps=(("XM1", "S"), ("XM2", "S"), ("XM5", "D"))),
            RouteSpec("vinp", "direct", a=("vinp", "P"), b=("XM1", "G")),
            RouteSpec("vinn", "direct", a=("vinn", "P"), b=("XM2", "G")),
        ),
    )


def _spec_cascode_lna() -> SketchSpec:
    """Inductively degenerated cascode LNA (s5rbxwx9e9)."""
    return SketchSpec(
        module_name="Main",
        branches=(
            BranchSpec("rf_stack", ("L2", "XM2", "XM1", "L3"), axis_x=280, top_y=60, gap=20, orients=("R0", "R0", "R0", "R0")),
        ),
        places=(
            PlaceSpec("Vin", "R0", at=(40, 200)),
            PlaceSpec("C1", "R270", at=(90, 200)),
            PlaceSpec("L1", "R270", at=(170, 200)),
            PlaceSpec("R1", "R0", at=(220, 240)),
            PlaceSpec("Vb", "R0", at=(220, 280)),
            PlaceSpec("Vcas", "R0", at=(200, 140)),
            PlaceSpec("C2", "R270", at=(350, 110)),
            PlaceSpec("C3", "R180", at=(410, 180)),
            PlaceSpec("Vout", "MY", at=(450, 110)),
        ),
        rails=(
            RailSpec("VDD", "power", y=20, x_span=(240, 320), marker_x=280, taps=(("L2", "P"),)),
            RailSpec("VSS", "ground", y=300, x_span=(240, 440), marker_x=280, taps=(("L3", "N"), ("C3", "P"))),
        ),
        routes=(
            RouteSpec("Vin", "direct", a=("Vin", "P"), b=("C1", "N")),
            RouteSpec("net0", "direct", a=("C1", "P"), b=("L1", "N")),
            RouteSpec("net4", "direct", a=("L1", "P"), b=("XM1", "G")),
            RouteSpec("net4", "direct", a=(220, 200), b=("R1", "P")),
            RouteSpec("Vb", "direct", a=("R1", "N"), b=("Vb", "P")),
            RouteSpec("Vcas", "direct", a=("Vcas", "P"), b=("XM2", "G")),
            RouteSpec("net1", "direct", a=(280, 110), b=("C2", "N")),
            RouteSpec("Vout", "direct", a=("C2", "P"), b=("Vout", "P")),
            RouteSpec("Vout", "direct", a=(410, 110), b=("C3", "N")),
        ),
    )


def _spec_strongarm_comp() -> SketchSpec:
    """Full 15-device StrongARM dynamic comparator with output inverters (jpqq8zh7r4)."""
    return SketchSpec(
        module_name="dut",
        branches=(
            BranchSpec("core_l", ("XM6", "XM4", "XM1"), axis_x=230, top_y=70, gap=30, orients=("MY", "MY", "R0")),
            BranchSpec("inv_p", ("XM12", "XM13"), axis_x=570, top_y=70, gap=100, orients=("R0", "R0")),
            BranchSpec("inv_n", ("XM14", "XM15"), axis_x=680, top_y=70, gap=100, orients=("R0", "R0")),
        ),
        mirrors=(
            MirrorSpec("core_r", "core_l", symmetry_x=310, ref_map=(("XM6", "XM7"), ("XM4", "XM5"), ("XM1", "XM2"))),
        ),
        places=(
            PlaceSpec("XM8", "R0", at=(150, 70)),
            PlaceSpec("XM10", "R0", at=(150, 150)),
            PlaceSpec("XM9", "MY", at=(470, 70)),
            PlaceSpec("XM11", "MY", at=(470, 150)),
            PlaceSpec("XM3", "R0", at=(300, 290)),
            PlaceSpec("Vinp", "R0", at=(150, 230)),
            PlaceSpec("Vinn", "MY", at=(470, 230)),
            PlaceSpec("CLK", "R0", at=(230, 290)),
            PlaceSpec("Vop", "MY", at=(610, 160)),
            PlaceSpec("Von", "MY", at=(720, 160)),
        ),
        rails=(
            RailSpec(
                "VDD",
                "power",
                y=30,
                x_span=(110, 700),
                marker_x=310,
                taps=(("XM8", "S"), ("XM6", "S"), ("XM7", "S"), ("XM9", "S"), ("XM12", "S"), ("XM14", "S")),
            ),
            RailSpec(
                "VSS",
                "ground",
                y=330,
                x_span=(110, 700),
                marker_x=310,
                taps=(("XM3", "S"), ("XM13", "S"), ("XM15", "S")),
            ),
        ),
        routes=(
            RouteSpec("VDD", "ortho", a=("XM10", "S"), b=(120, 30), via=((120, 130),)),
            RouteSpec("VDD", "ortho", a=("XM11", "S"), b=(500, 30), via=((500, 130),)),
            RouteSpec("Vlp", "direct", a=("XM6", "D"), b=("XM4", "D")),
            RouteSpec("Vln", "direct", a=("XM7", "D"), b=("XM5", "D")),
            RouteSpec("Vlp", "ortho", a=("XM8", "D"), b=(230, 120), via=((160, 120),)),
            RouteSpec("Vln", "ortho", a=("XM9", "D"), b=(390, 120), via=((460, 120),)),
            RouteSpec("net0", "ortho", a=("XM10", "D"), b=(230, 190), via=((160, 190),)),
            RouteSpec("net1", "ortho", a=("XM11", "D"), b=(390, 190), via=((460, 190),)),
            RouteSpec("net2", "trunk", axis="h", coord=260, taps=(("XM1", "S"), ("XM2", "S"), ("XM3", "D"))),
            RouteSpec("Vinp", "direct", a=("Vinp", "P"), b=("XM1", "G")),
            RouteSpec("Vinn", "direct", a=("Vinn", "P"), b=("XM2", "G")),
            RouteSpec("CLK", "direct", a=("CLK", "P"), b=("XM3", "G")),
            RouteSpec("Vln", "direct", a=("XM6", "G"), b=("XM4", "G")),
            RouteSpec("Vlp", "direct", a=("XM7", "G"), b=("XM5", "G")),
            RouteSpec("Vlp", "direct", a=("XM12", "G"), b=("XM13", "G")),
            RouteSpec("Vln", "direct", a=("XM14", "G"), b=("XM15", "G")),
            RouteSpec("Vop", "direct", a=("XM12", "D"), b=("XM13", "D")),
            RouteSpec("Von", "direct", a=("XM14", "D"), b=("XM15", "D")),
            RouteSpec("Vop", "direct", a=(570, 160), b=("Vop", "P")),
            RouteSpec("Von", "direct", a=(680, 160), b=("Von", "P")),
        ),
        stubs=(
            StubSpec("XM3", "G", "CLK", "down", 20, show_port_circle=False),
            StubSpec("XM8", "G", "CLK", "left", 20, show_port_circle=False),
            StubSpec("XM10", "G", "CLK", "left", 20, show_port_circle=False),
            StubSpec("XM9", "G", "CLK", "right", 20, show_port_circle=False),
            StubSpec("XM11", "G", "CLK", "right", 20, show_port_circle=False),
            StubSpec("XM6", "G", "Vln", "right", 20, show_port_circle=False),
            StubSpec("XM7", "G", "Vlp", "left", 20, show_port_circle=False),
            StubSpec("XM4", "D", "Vlp", "left", 20),
            StubSpec("XM5", "D", "Vln", "right", 20),
            StubSpec("XM12", "G", "Vlp", "left", 20, show_port_circle=False),
            StubSpec("XM14", "G", "Vln", "left", 20, show_port_circle=False),
        ),
    )


def _spec_ff_twostage_ota() -> SketchSpec:
    """16-device Feedforward Two-Stage Telescopic OTA (e2gfbh8ef6)."""
    return SketchSpec(
        module_name="dut",
        branches=(
            BranchSpec("s1_l", ("XM1", "XM3", "XM5", "XM7"), axis_x=170, top_y=60, gap=20, orients=("R0", "R0", "R0", "R0")),
            BranchSpec("s2_l", ("XM11", "XM13"), axis_x=470, top_y=60, gap=140, orients=("R0", "R0")),
        ),
        mirrors=(
            MirrorSpec("s1_r", "s1_l", symmetry_x=250, ref_map=(("XM1", "XM2"), ("XM3", "XM4"), ("XM5", "XM6"), ("XM7", "XM8"))),
            MirrorSpec("s2_r", "s2_l", symmetry_x=570, ref_map=(("XM11", "XM12"), ("XM13", "XM14"))),
        ),
        places=(
            PlaceSpec("I1", "R0", at=(250, 320)),
            PlaceSpec("XM9", "R0", at=(530, 170)),
            PlaceSpec("XM10", "MY", at=(610, 170)),
            PlaceSpec("I2", "R0", at=(570, 260)),
            PlaceSpec("Vinp", "R0", at=(100, 260)),
            PlaceSpec("Vinn", "MY", at=(400, 260)),
            PlaceSpec("Von", "R0", at=(430, 110)),
            PlaceSpec("Vop", "MY", at=(710, 110)),
        ),
        rails=(
            RailSpec("VDD", "power", y=20, x_span=(130, 700), marker_x=410, taps=(("XM1", "S"), ("XM2", "S"), ("XM11", "S"), ("XM12", "S"))),
            RailSpec(
                "VSS",
                "ground",
                y=360,
                x_span=(130, 700),
                marker_x=410,
                taps=(("I1", "N"), ("XM13", "S"), ("I2", "N"), ("XM14", "S")),
            ),
        ),
        routes=(
            RouteSpec("net2", "trunk", axis="h", coord=290, taps=(("XM7", "S"), ("XM8", "S"), ("I1", "P"))),
            RouteSpec("net3", "trunk", axis="h", coord=210, taps=(("XM9", "S"), ("XM10", "S"), ("I2", "P"))),
            RouteSpec("Vinp", "direct", a=("Vinp", "P"), b=("XM7", "G")),
            RouteSpec("Vinn", "direct", a=("Vinn", "P"), b=("XM8", "G")),
            RouteSpec("Von", "ortho", a=("XM9", "D"), b=(470, 110), via=((540, 110),)),
            RouteSpec("Vop", "ortho", a=("XM10", "D"), b=(670, 110), via=((600, 110),)),
            RouteSpec("Von", "direct", a=(470, 110), b=("Von", "P")),
            RouteSpec("Vop", "direct", a=(670, 110), b=("Vop", "P")),
        ),
        stubs=(
            StubSpec("XM1", "G", "VB1", "left", 20),
            StubSpec("XM2", "G", "VB1", "right", 20, show_port_circle=False),
            StubSpec("XM3", "G", "VB2", "left", 20),
            StubSpec("XM4", "G", "VB2", "right", 20, show_port_circle=False),
            StubSpec("XM5", "G", "VB3", "left", 20),
            StubSpec("XM6", "G", "VB3", "right", 20, show_port_circle=False),
            StubSpec("XM11", "G", "VB4", "left", 20),
            StubSpec("XM12", "G", "VB4", "right", 20, show_port_circle=False),
            StubSpec("XM7", "G", "Vinp", "down", 20, show_port_circle=False),
            StubSpec("XM8", "G", "Vinn", "down", 20, show_port_circle=False),
            StubSpec("XM9", "G", "Vinp", "left", 20, show_port_circle=False),
            StubSpec("XM10", "G", "Vinn", "right", 20, show_port_circle=False),
            StubSpec("XM5", "D", "net0", "left", 20, show_port_circle=False),
            StubSpec("XM6", "D", "net1", "right", 20, show_port_circle=False),
            StubSpec("XM13", "G", "net1", "left", 20, show_port_circle=False),
            StubSpec("XM14", "G", "net0", "right", 20, show_port_circle=False),
        ),
    )


def _spec_widlar_bandgap() -> SketchSpec:
    """15-device Widlar Bandgap Reference with cascode mirror and startup (y79rxtyrc6)."""
    return SketchSpec(
        module_name="widlar_bandgap",
        branches=(
            BranchSpec("startup", ("RST", "XMS1"), axis_x=100, top_y=70, gap=140, orients=("R0", "R0")),
            BranchSpec("mir_l", ("XMP1", "XMP1C"), axis_x=250, top_y=60, gap=20, orients=("MY", "MY")),
            BranchSpec("mir_r", ("XMP2", "XMP2C"), axis_x=370, top_y=60, gap=20, orients=("R0", "R0")),
            BranchSpec("q2_leg", ("R2", "XQ2", "R3"), axis_x=470, top_y=200, gap=20, orients=("R0", "R0", "R0")),
            BranchSpec("q4_leg", ("XQ4", "R4"), axis_x=640, top_y=260, gap=20, orients=("R0", "R0")),
        ),
        places=(
            PlaceSpec("XMS2", "R0", at=(170, 270)),
            PlaceSpec("R1", "R0", at=(370, 220)),
            PlaceSpec("XQ1", "MY", at=(380, 300)),
            PlaceSpec("XQ3", "R0", at=(550, 300)),
            PlaceSpec("vout", "MY", at=(680, 170)),
        ),
        rails=(
            RailSpec("VCC", "power", y=20, x_span=(70, 660), marker_x=370, taps=(("RST", "P"), ("XMP1", "S"), ("XMP2", "S"))),
            RailSpec(
                "VSS",
                "ground",
                y=380,
                x_span=(70, 660),
                marker_x=370,
                taps=(("XMS1", "S"), ("XMS2", "S"), ("XQ1", "E"), ("R3", "N"), ("XQ3", "E"), ("R4", "N")),
            ),
        ),
        routes=(
            RouteSpec("net5", "ortho", a=(100, 150), b=("XMS2", "G"), via=((130, 150), (130, 270))),
            RouteSpec("net7", "diode", diode_ref="XMP1"),
            RouteSpec("net7", "direct", a=("XMP1", "G"), b=("XMP2", "G")),
            RouteSpec("net3", "diode", diode_ref="XMP1C"),
            RouteSpec("net3", "direct", a=("XMP1C", "G"), b=("XMP2C", "G")),
            RouteSpec("net3", "ortho", a=("XMS2", "D"), b=(250, 180), via=((180, 180),)),
            RouteSpec("net3", "ortho", a=(250, 160), b=("XQ4", "C"), via=((250, 190), (640, 190))),
            RouteSpec("vout", "trunk", axis="h", coord=170, taps=(("XMP2C", "D"), ("R1", "P"), ("R2", "P"), ("vout", "P"))),
            RouteSpec("vout", "ortho", a=(560, 170), b=("XQ3", "C")),
            RouteSpec("net1", "direct", a=("R1", "N"), b=("XQ1", "C")),
            RouteSpec("net1", "ortho", a=("XQ1", "B"), b=("XQ1", "C"), via=((400, 280),)),
            RouteSpec("net1", "ortho", a=("XQ1", "B"), b=("XQ2", "B"), via=((420, 300), (420, 280))),
            RouteSpec("net0", "ortho", a=(470, 250), b=("XQ3", "B"), via=((510, 250), (510, 300))),
        ),
        stubs=(
            StubSpec("XMP2C", "D", "vout", "right", 20, show_port_circle=False),
            StubSpec("XMS1", "G", "vout", "left", 20, show_port_circle=False),
            StubSpec("XQ4", "B", "vout", "left", 20, show_port_circle=False),
        ),
    )


def _spec_ahuja_ota() -> SketchSpec:
    """24-device Ahuja Folded-Cascode Op-Amp (9gywtcdpjz)."""
    return SketchSpec(
        module_name="ahuja_ota",
        branches=(
            BranchSpec("bias_l", ("XMBC", "RCP", "XMS1"), axis_x=170, top_y=60, gap=40, orients=("MY", "R0", "R0")),
            BranchSpec("bias_r", ("XMS2", "RCN", "XMBN"), axis_x=270, top_y=60, gap=40, orients=("R0", "R0", "MY")),
            BranchSpec("fc_l", ("XM3", "XM3C", "XM5C", "XM5"), axis_x=440, top_y=60, gap=20, orients=("MY", "R0", "R0", "R0")),
            BranchSpec("out_col", ("XM9", "XM8"), axis_x=870, top_y=60, gap=140, orients=("R0", "R0")),
        ),
        mirrors=(
            MirrorSpec("fc_r", "fc_l", symmetry_x=580, ref_map=(("XM3", "XM4"), ("XM3C", "XM4C"), ("XM5C", "XM6C"), ("XM5", "XM6"))),
        ),
        places=(
            PlaceSpec("XMB1", "MY", at=(100, 240)),
            PlaceSpec("CBB", "R270", at=(130, 110)),
            PlaceSpec("CBP", "R270", at=(130, 190)),
            PlaceSpec("CBN", "R0", at=(320, 160)),
            PlaceSpec("XM1", "R0", at=(530, 200)),
            PlaceSpec("XM2", "MY", at=(630, 200)),
            PlaceSpec("XMT", "R0", at=(570, 260)),
            PlaceSpec("CC", "R270", at=(800, 110)),
            PlaceSpec("iref", "R0", at=(50, 220)),
            PlaceSpec("vinn", "R0", at=(490, 200)),
            PlaceSpec("vinp", "MY", at=(670, 200)),
            PlaceSpec("vout", "MY", at=(910, 190)),
        ),
        rails=(
            RailSpec("VDD", "power", y=40, x_span=(80, 890), marker_x=880, taps=(("XMBC", "S"), ("XMS2", "S"), ("XM3", "S"), ("XM4", "S"), ("XM9", "S"))),
            RailSpec(
                "VSS",
                "ground",
                y=290,
                x_span=(80, 890),
                marker_x=880,
                taps=(("XMB1", "S"), ("XMS1", "S"), ("XMBN", "S"), ("CBN", "N"), ("XM5", "S"), ("XMT", "S"), ("XM6", "S"), ("XM8", "S")),
            ),
        ),
        routes=(
            RouteSpec("iref", "direct", a=("iref", "P"), b=("XMB1", "D")),
            RouteSpec("iref", "diode", diode_ref="XMB1"),
            RouteSpec("iref", "direct", a=("XMB1", "G"), b=("XMS1", "G")),
            RouteSpec("vbp", "diode", diode_ref="XMBC"),
            RouteSpec("vbp", "direct", a=("XMBC", "G"), b=("XMS2", "G")),
            RouteSpec("vbp", "direct", a=("CBB", "P"), b=(170, 110)),
            RouteSpec("VDD", "ortho", a=("CBB", "N"), b=(110, 40)),
            RouteSpec("VDD", "ortho", a=("CBP", "N"), b=(80, 40), via=((80, 190),)),
            RouteSpec("vcp", "direct", a=("CBP", "P"), b=(170, 190)),
            RouteSpec("vcn", "ortho", a=(270, 120), b=("CBN", "P")),
            RouteSpec("net1", "diode", diode_ref="XMBN"),
            RouteSpec("vbp", "direct", a=("XM3", "G"), b=("XM4", "G")),
            RouteSpec("net0", "ortho", a=(440, 110), b=("XM1", "D"), via=((540, 110),)),
            RouteSpec("net3", "ortho", a=(720, 110), b=("XM2", "D"), via=((620, 110),)),
            RouteSpec("net2", "trunk", axis="h", coord=230, taps=(("XM1", "S"), ("XM2", "S"), ("XMT", "D"))),
            RouteSpec("vinn", "direct", a=("vinn", "P"), b=("XM1", "G")),
            RouteSpec("vinp", "direct", a=("vinp", "P"), b=("XM2", "G")),
            RouteSpec("net3", "direct", a=(720, 110), b=("CC", "N")),
            RouteSpec("vout", "direct", a=("CC", "P"), b=(870, 110)),
            RouteSpec("vout", "direct", a=(870, 190), b=("vout", "P")),
            RouteSpec("net6", "ortho", a=(720, 170), b=("XM8", "G"), via=((810, 170), (810, 260))),
        ),
        stubs=(
            StubSpec("XMT", "G", "iref", "left", 20, show_port_circle=False),
            StubSpec("XMB1", "G", "iref", "down", 20, show_port_circle=False),
            StubSpec("XMBC", "D", "vbp", "right", 20),
            StubSpec("XM3", "G", "vbp", "down", 20),
            StubSpec("XM9", "G", "vbp", "left", 20),
            StubSpec("XMS1", "D", "vcp", "right", 20),
            StubSpec("XM3C", "G", "vcp", "left", 20),
            StubSpec("XM4C", "G", "vcp", "right", 20),
            StubSpec("XMS2", "D", "vcn", "right", 20),
            StubSpec("XM5C", "G", "vcn", "left", 20),
            StubSpec("XM6C", "G", "vcn", "right", 20),
            StubSpec("XM3C", "D", "g1", "right", 20),
            StubSpec("XM5", "G", "g1", "left", 20),
            StubSpec("XM6", "G", "g1", "right", 20),
        ),
    )


GOLDEN_SKETCH_SPECS: dict[str, SketchSpec] = {
    "efx8jakksk": _spec_ota_5t(),
    "s5rbxwx9e9": _spec_cascode_lna(),
    "jpqq8zh7r4": _spec_strongarm_comp(),
    "e2gfbh8ef6": _spec_ff_twostage_ota(),
    "y79rxtyrc6": _spec_widlar_bandgap(),
    "9gywtcdpjz": _spec_ahuja_ota(),
}


def compile_golden_sketch_themes(
    circuit_id: str,
    mod: object,
    themes: tuple[str, ...],
) -> tuple[dict[str, str], bool] | None:
    """Compile a curated golden circuit with its 10*Z^2 SketchSpec across all themes."""
    spec = GOLDEN_SKETCH_SPECS.get(circuit_id)
    if spec is None:
        return None
    from cktir.schematic import audit_svg_connectivity

    from cktir_flow.sketch import render_sketch_svg, synthesize_sketch_loop

    lock, compiled, viols = synthesize_sketch_loop(
        mod, lambda _p, _s=spec: _s, max_repairs=0, check_port_terminals=True,
    )
    audit = audit_svg_connectivity(compiled, mod)
    if viols or not audit.passed:
        return None
    svgs = {theme: render_sketch_svg(mod, lock, theme=theme).svg for theme in themes}
    return svgs, True
