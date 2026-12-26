"""Textbook-grade 10*Z^2 SketchSpec definitions for IHP SG13G2 2.4GHz LC-VCO FPLL modules."""
from __future__ import annotations

from cktir_flow.sketch import (
    MarkerSpec,
    PlaceSpec,
    RailSpec,
    RouteSpec,
    SketchSpec,
    StubSpec,
)


def _spec_loop_filter() -> SketchSpec:
    """3rd-order passive RC PLL loop filter (LOOP_FILTER, 9 devices)."""
    return SketchSpec(
        module_name="LOOP_FILTER",
        places=(
            PlaceSpec("IN", "R0", at=(40, 80)),
            PlaceSpec("CCP", "R0", at=(100, 140)),
            PlaceSpec("RR1", "R180", at=(180, 120)),
            PlaceSpec("CC1", "R0", at=(180, 180)),
            PlaceSpec("RR2", "R270", at=(250, 80)),
            PlaceSpec("CC2", "R0", at=(320, 140)),
            PlaceSpec("RR5", "R270", at=(390, 80)),
            PlaceSpec("CC3", "R0", at=(460, 140)),
            PlaceSpec("OUT", "MY", at=(510, 80)),
            PlaceSpec("RR3", "R0", at=(540, 150)),
            PlaceSpec("RR4", "R0", at=(590, 150)),
            PlaceSpec("SUB!", "MY", at=(630, 190)),
        ),
        rails=(
            RailSpec("GND", "ground", y=230, x_span=(80, 500), marker_x=290, taps=(("CCP", "N"), ("CC1", "N"), ("CC2", "N"), ("CC3", "N"))),
        ),
        routes=(
            RouteSpec("IN", "trunk", axis="h", coord=80, taps=(("IN", "P"), ("CCP", "P"), ("RR1", "N"), ("RR2", "N"))),
            RouteSpec("net1", "direct", a=("RR1", "P"), b=("CC1", "P")),
            RouteSpec("net2", "trunk", axis="h", coord=80, taps=(("RR2", "P"), ("CC2", "P"), ("RR5", "N"))),
            RouteSpec("OUT", "trunk", axis="h", coord=80, taps=(("RR5", "P"), ("CC3", "P"), ("OUT", "P"))),
            RouteSpec("SUB!", "trunk", axis="h", coord=190, taps=(("RR3", "N"), ("RR4", "N"), ("SUB!", "P"))),
        ),
        markers=(
            MarkerSpec("RR3", "P", "GND", "ground", "up", 10),
            MarkerSpec("RR4", "P", "GND", "ground", "up", 10),
        ),
    )


def _spec_charge_pump() -> SketchSpec:
    """3-column cascode current-steering charge pump (CHARGE_PUMP, 16 devices)."""
    return SketchSpec(
        module_name="CHARGE_PUMP",
        places=(
            # Col 1 (bias_l, axis_x=140): MM8 (R0), MM11 (MY), MM6 (R0)
            PlaceSpec("MM8", "R0", at=(130, 80), explicit_bulk=True),
            PlaceSpec("MM11", "MY", at=(150, 150), explicit_bulk=True),
            PlaceSpec("MM6", "R0", at=(130, 260), explicit_bulk=True),
            # Col 2 (mir_c, axis_x=310): MM4 (R0), MM3 (R0), MM2 (MY), MM10 (R0)
            PlaceSpec("MM4", "R0", at=(300, 80), explicit_bulk=True),
            PlaceSpec("MM3", "R0", at=(300, 150), explicit_bulk=True),
            PlaceSpec("MM2", "MY", at=(320, 220), explicit_bulk=True),
            PlaceSpec("MM10", "R0", at=(300, 290), explicit_bulk=True),
            # Col 3 (out_r, axis_x=490): MM7 (R0), MM9 (R0), MM5 (R0), MM1 (R0)
            PlaceSpec("MM7", "R0", at=(480, 80), explicit_bulk=True),
            PlaceSpec("MM9", "R0", at=(480, 150), explicit_bulk=True),
            PlaceSpec("MM5", "R0", at=(480, 220), explicit_bulk=True),
            PlaceSpec("MM1", "R0", at=(480, 290), explicit_bulk=True),
            # Ports
            PlaceSpec("VBGR", "R0", at=(60, 260)),
            PlaceSpec("UP", "R0", at=(410, 80)),
            PlaceSpec("DN", "R0", at=(410, 290)),
            PlaceSpec("VCP", "MY", at=(560, 180)),
            # Well / substrate tie resistors
            PlaceSpec("RR1", "R0", at=(610, 100)),
            PlaceSpec("RR2", "R0", at=(660, 100)),
            PlaceSpec("RR3", "R180", at=(610, 280)),
            PlaceSpec("RR4", "R180", at=(660, 280)),
            PlaceSpec("RR5", "R180", at=(710, 280)),
            PlaceSpec("SUB!", "MY", at=(750, 250)),
        ),
        rails=(
            RailSpec("VDD", "power", y=20, x_span=(110, 680), marker_x=310, taps=(("MM8", "S"), ("MM4", "S"), ("MM7", "S"), ("RR1", "P"), ("RR2", "P"))),
            RailSpec("GND", "ground", y=340, x_span=(110, 730), marker_x=310, taps=(("MM6", "S"), ("MM10", "S"), ("MM1", "S"), ("RR3", "P"), ("RR4", "P"), ("RR5", "P"))),
        ),
        routes=(
            RouteSpec("net2", "direct", a=("MM8", "D"), b=("MM11", "S")),
            RouteSpec("Vbp", "direct", a=("MM11", "D"), b=("MM6", "D")),
            RouteSpec("Vbp", "diode", diode_ref="MM11"),
            RouteSpec("Vbp", "direct", a=("MM11", "G"), b=("MM3", "G")),
            RouteSpec("net1", "direct", a=("MM4", "D"), b=("MM3", "S")),
            RouteSpec("Vbn", "direct", a=("MM3", "D"), b=("MM2", "D")),
            RouteSpec("Vbn", "diode", diode_ref="MM2"),
            RouteSpec("Vbn", "direct", a=("MM2", "G"), b=("MM5", "G")),
            RouteSpec("net5", "direct", a=("MM2", "S"), b=("MM10", "D")),
            RouteSpec("net3", "direct", a=("MM7", "D"), b=("MM9", "S")),
            RouteSpec("VCP", "direct", a=("MM9", "D"), b=("MM5", "D")),
            RouteSpec("VCP", "direct", a=(490, 180), b=("VCP", "P")),
            RouteSpec("net4", "direct", a=("MM5", "S"), b=("MM1", "D")),
            RouteSpec("VBGR", "direct", a=("VBGR", "P"), b=("MM6", "G")),
            RouteSpec("UP", "direct", a=("UP", "P"), b=("MM7", "G")),
            RouteSpec("DN", "direct", a=("DN", "P"), b=("MM1", "G")),
            RouteSpec("NW", "direct", a=("RR1", "N"), b=("RR2", "N"), label=True),
            RouteSpec("SUB!", "trunk", axis="h", coord=250, taps=(("RR3", "N"), ("RR4", "N"), ("RR5", "N"), ("SUB!", "P"))),
        ),
        stubs=(
            StubSpec("MM11", "D", "Vbp", "right", 20, show_port_circle=False),
            StubSpec("MM9", "G", "Vbp", "left", 20, show_port_circle=False),
            StubSpec("MM8", "B", "NW", "right", 20, show_port_circle=False),
            StubSpec("MM11", "B", "NW", "left", 20, show_port_circle=False),
            StubSpec("MM4", "B", "NW", "right", 20, show_port_circle=False),
            StubSpec("MM3", "B", "NW", "right", 20, show_port_circle=False),
            StubSpec("MM7", "B", "NW", "right", 20, show_port_circle=False),
            StubSpec("MM9", "B", "NW", "right", 20, show_port_circle=False),
            StubSpec("RR1", "N", "NW", "left", 20, show_port_circle=False),
            StubSpec("MM6", "B", "SUB!", "right", 20, show_port_circle=False),
            StubSpec("MM2", "B", "SUB!", "left", 20, show_port_circle=False),
            StubSpec("MM10", "B", "SUB!", "right", 20, show_port_circle=False),
            StubSpec("MM5", "B", "SUB!", "right", 20, show_port_circle=False),
            StubSpec("MM1", "B", "SUB!", "right", 20, show_port_circle=False),
            StubSpec("RR3", "N", "SUB!", "left", 20, show_port_circle=False),
        ),
        markers=(
            MarkerSpec("MM8", "G", "GND", "ground", "left", 10),
            MarkerSpec("MM4", "G", "GND", "ground", "left", 10),
            MarkerSpec("MM10", "G", "VDD", "power", "left", 10),
        ),
    )


def _spec_phase_freq_det() -> SketchSpec:
    """2-DFF + NAND2 Phase-Frequency Detector (PHASE_FREQ_DET, 3 instances)."""
    return SketchSpec(
        module_name="PHASE_FREQ_DET",
        places=(
            PlaceSpec("FREF", "R0", at=(40, 100)),
            PlaceSpec("FDIV", "R0", at=(40, 240)),
            PlaceSpec("x1", "R0", at=(160, 120)),
            PlaceSpec("x2", "R0", at=(160, 260)),
            PlaceSpec("x3", "R0", at=(340, 190)),
            PlaceSpec("UP", "MY", at=(250, 130)),
            PlaceSpec("DN", "MY", at=(430, 250)),
        ),
        rails=(
            RailSpec("VDD", "power", y=40, x_span=(120, 380), marker_x=250, taps=(("x1", "VDD"), ("x3", "VDD"))),
            RailSpec("VSS", "ground", y=340, x_span=(120, 380), marker_x=250, taps=(("x2", "VSS"),)),
        ),
        routes=(
            RouteSpec("FREF", "direct", a=("FREF", "P"), b=("x1", "CLK")),
            RouteSpec("FDIV", "direct", a=("FDIV", "P"), b=("x2", "CLK")),
            RouteSpec("UP", "direct", a=("x1", "Q_N"), b=("UP", "P")),
            RouteSpec("net1", "ortho", a=("x1", "Q"), b=("x3", "A"), via=((270, 110), (270, 180))),
            RouteSpec("DN", "ortho", a=("x2", "Q"), b=("x3", "B"), via=((270, 250), (270, 200))),
            RouteSpec("DN", "direct", a=(270, 250), b=("DN", "P")),
            RouteSpec("nRST", "ortho", a=("x3", "Y"), b=("x1", "RESET_B"), via=((410, 190), (410, 320), (90, 320), (90, 140))),
            RouteSpec("nRST", "direct", a=(90, 280), b=("x2", "RESET_B")),
        ),
        markers=(
            MarkerSpec("x1", "D", "VDD", "power", "left", 10),
            MarkerSpec("x2", "D", "VDD", "power", "left", 10),
            MarkerSpec("x2", "VDD", "VDD", "power", "up", 10),
            MarkerSpec("x1", "VSS", "VSS", "ground", "down", 10),
            MarkerSpec("x3", "VSS", "VSS", "ground", "down", 10),
        ),
        stubs=(
            StubSpec("x2", "Q_N", "net2", "right", 20, show_port_circle=False),
        ),
    )


def _spec_pfd_cp_lf() -> SketchSpec:
    """Hierarchical PFD -> Charge Pump -> Loop Filter chain (PFD_CP_LF, 3 instances)."""
    return SketchSpec(
        module_name="PFD_CP_LF",
        places=(
            PlaceSpec("CLK_IN", "R0", at=(40, 130)),
            PlaceSpec("CLK_FB", "R0", at=(40, 150)),
            PlaceSpec("x1", "R0", at=(140, 150)),
            PlaceSpec("x2", "R0", at=(320, 150)),
            PlaceSpec("x3", "R0", at=(500, 150)),
            PlaceSpec("VBGR", "R0", at=(230, 140)),
            PlaceSpec("VCTRL", "MY", at=(590, 150)),
        ),
        rails=(
            RailSpec("VDD", "power", y=50, x_span=(100, 540), marker_x=320, taps=(("x1", "VDD"), ("x2", "VDD"))),
            RailSpec("VSS", "ground", y=250, x_span=(100, 540), marker_x=320, taps=(("x1", "GND"), ("x2", "GND"), ("x3", "GND"))),
        ),
        routes=(
            RouteSpec("CLK_IN", "direct", a=("CLK_IN", "P"), b=("x1", "FREF")),
            RouteSpec("CLK_FB", "direct", a=("CLK_FB", "P"), b=("x1", "FDIV")),
            RouteSpec("UP", "corridor", a=("x1", "UP"), b=("x2", "UP"), side="top"),
            RouteSpec("DN", "corridor", a=("x1", "DN"), b=("x2", "DN"), side="bottom"),
            RouteSpec("VBGR", "direct", a=("VBGR", "P"), b=("x2", "VBGR")),
            RouteSpec("VCP", "corridor", a=("x2", "VCP"), b=("x3", "IN"), side="top"),
            RouteSpec("VCTRL", "direct", a=("x3", "OUT"), b=("VCTRL", "P")),
        ),
        markers=(
            MarkerSpec("x2", "SUB!", "VSS", "ground", "left", 10),
            MarkerSpec("x3", "SUB!", "VSS", "ground", "left", 10),
        ),
    )


def _spec_lc_vco_fpll() -> SketchSpec:
    """Top-level 2.4GHz Fractional-N LC-VCO PLL (LC_VCO_FPLL, 6 instances + 1 cap)."""
    return SketchSpec(
        module_name="LC_VCO_FPLL",
        places=(
            PlaceSpec("CLK_IN", "R0", at=(40, 120)),
            PlaceSpec("x1", "R0", at=(140, 140)),
            PlaceSpec("x2", "R0", at=(320, 140)),
            PlaceSpec("x3", "R0", at=(500, 140)),
            PlaceSpec("x4", "R0", at=(680, 140)),
            PlaceSpec("CLK_OUT", "MY", at=(780, 110)),
            PlaceSpec("x6", "R0", at=(220, 330)),
            PlaceSpec("x5", "R0", at=(500, 330)),
            PlaceSpec("CC1", "R0", at=(840, 240)),
            PlaceSpec("SCLK", "R0", at=(400, 310)),
            PlaceSpec("SDATA", "R0", at=(400, 330)),
            PlaceSpec("RST", "R0", at=(400, 350)),
            PlaceSpec("EN", "R0", at=(400, 370)),
        ),
        rails=(
            RailSpec("VDD", "power", y=40, x_span=(100, 860), marker_x=450, taps=(("x1", "VDD"), ("x2", "VDD"), ("x4", "VDD"), ("CC1", "P"))),
            RailSpec("VSS", "ground", y=430, x_span=(100, 860), marker_x=450, taps=(("x6", "GND"), ("x5", "GND"), ("CC1", "N"))),
        ),
        routes=(
            RouteSpec("CLK_IN", "direct", a=("CLK_IN", "P"), b=("x1", "FREF")),
            RouteSpec("UP", "corridor", a=("x1", "UP"), b=("x2", "UP"), side="top"),
            RouteSpec("DN", "ortho", a=("x1", "DN"), b=("x2", "DN"), via=((90, 160), (90, 210), (260, 210), (260, 150))),
            RouteSpec("VCP", "corridor", a=("x2", "VCP"), b=("x3", "IN"), side="top"),
            RouteSpec("VCTRL", "ortho", a=("x3", "OUT"), b=("x4", "VCTRL"), via=((590, 140), (590, 170))),
            RouteSpec("CLK_OUT", "ortho", a=("x4", "FOUT"), b=("CLK_OUT", "P"), via=((610, 110), (610, 70), (780, 70))),
            RouteSpec("CLK_OUT", "ortho", a=(610, 110), b=("x5", "freq_in"), via=((610, 240), (430, 240), (430, 290))),
            RouteSpec("CLK_FB", "ortho", a=("x5", "freq_out"), b=("x1", "FDIV"), via=((570, 330), (570, 410), (60, 410), (60, 140))),
            RouteSpec("SCLK", "direct", a=("SCLK", "P"), b=("x5", "sclk")),
            RouteSpec("SDATA", "direct", a=("SDATA", "P"), b=("x5", "sdata")),
            RouteSpec("RST", "direct", a=("RST", "P"), b=("x5", "rst")),
            RouteSpec("EN", "direct", a=("EN", "P"), b=("x5", "en")),
        ),
        stubs=(
            StubSpec("x6", "VBGR", "VBGR", "right", 20, show_port_circle=False),
            StubSpec("x6", "GND", "VSS", "right", 20, show_port_circle=False),
            StubSpec("x2", "VBGR", "VBGR", "left", 20, show_port_circle=False),
            StubSpec("x4", "VBGR", "VBGR", "left", 20, show_port_circle=False),
            StubSpec("x1", "GND", "VSS", "down", 10, show_port_circle=False),
            StubSpec("x2", "GND", "VSS", "down", 10, show_port_circle=False),
            StubSpec("x2", "SUB!", "VSS", "left", 10, show_port_circle=False),
            StubSpec("x3", "GND", "VSS", "down", 10, show_port_circle=False),
            StubSpec("x3", "SUB!", "VSS", "left", 10, show_port_circle=False),
            StubSpec("x4", "GND", "VSS", "down", 10, show_port_circle=False),
            StubSpec("x4", "SUB!", "VSS", "left", 10, show_port_circle=False),
            StubSpec("x6", "SUB!", "VSS", "left", 10, show_port_circle=False),
        ),
        markers=(
            MarkerSpec("x6", "VDD", "VDD", "power", "up", 10),
            MarkerSpec("x5", "VDD", "VDD", "power", "up", 10),
        ),
    )


def _spec_lc_vco_core(module_name: str, with_inductor: bool) -> SketchSpec:
    """Complementary cross-coupled 2.4GHz LC-VCO core + output buffers (LC_VCO_NOIND / LC_VCO)."""
    places = [
        # Bias column (x=130)
        PlaceSpec("VBGR", "R0", at=(40, 90)),
        PlaceSpec("MM7", "R0", at=(120, 90), explicit_bulk=True),
        PlaceSpec("MM6", "MY", at=(140, 290), explicit_bulk=True),
        # Cross-coupled VCO core (left x=240, right x=440, symmetry x=340)
        PlaceSpec("MM3", "R0", at=(230, 90), explicit_bulk=True),
        PlaceSpec("MM1", "R0", at=(230, 240), explicit_bulk=True),
        PlaceSpec("MM4", "MY", at=(450, 90), explicit_bulk=True),
        PlaceSpec("MM2", "MY", at=(450, 240), explicit_bulk=True),
        PlaceSpec("MM5", "R0", at=(330, 310), explicit_bulk=True),
        # Tank capacitors (between x=240 and x=440, y=130..190)
        PlaceSpec("CC1", "R90", at=(340, 130)),
        PlaceSpec("CC2", "R270", at=(340, 160)),
        PlaceSpec("CC3", "R270", at=(340, 190)),
        # Output buffers (buf_p x=570, buf_n x=700)
        PlaceSpec("MM8", "R0", at=(560, 90), explicit_bulk=True),
        PlaceSpec("MM9", "R0", at=(560, 240), explicit_bulk=True),
        PlaceSpec("FOUT", "MY", at=(620, 160)),
        PlaceSpec("MM10", "R0", at=(690, 90), explicit_bulk=True),
        PlaceSpec("MM11", "R0", at=(690, 240), explicit_bulk=True),
        # Well / substrate tie bank on the right
        PlaceSpec("RR1", "R0", at=(790, 90)),
        PlaceSpec("RR2", "R0", at=(830, 90)),
        PlaceSpec("RR6", "R0", at=(870, 90)),
        PlaceSpec("RR7", "R0", at=(910, 90)),
        PlaceSpec("RR12", "R0", at=(950, 90)),
        PlaceSpec("RR3", "R180", at=(790, 290)),
        PlaceSpec("RR4", "R180", at=(830, 290)),
        PlaceSpec("RR5", "R180", at=(870, 290)),
        PlaceSpec("RR8", "R180", at=(910, 290)),
        PlaceSpec("RR9", "R180", at=(950, 290)),
        PlaceSpec("RR10", "R180", at=(990, 290)),
        PlaceSpec("RR11", "R180", at=(1030, 290)),
    ]
    routes = [
        RouteSpec("VBGR", "direct", a=("VBGR", "P"), b=("MM7", "G")),
        RouteSpec("Vgs", "direct", a=("MM7", "D"), b=("MM6", "D")),
        RouteSpec("Vgs", "diode", diode_ref="MM6"),
        RouteSpec("Vgs", "ortho", a=("MM6", "G"), b=("MM5", "G"), via=((190, 290), (190, 310))),
        RouteSpec("Vx", "trunk", axis="h", coord=270, taps=(("MM1", "S"), ("MM2", "S"), ("MM5", "D"))),
        RouteSpec("OUTn", "direct", a=("MM3", "D"), b=("MM1", "D")),
        RouteSpec("OUTp", "direct", a=("MM4", "D"), b=("MM2", "D")),
        RouteSpec("OUTn", "direct", a=(240, 130), b=("CC1", "P")),
        RouteSpec("OUTp", "direct", a=(440, 130), b=("CC1", "N")),
        RouteSpec("OUTp", "direct", a=(440, 160), b=("CC2", "P")),
        RouteSpec("OUTn", "direct", a=(240, 160), b=("CC2", "N")),
        RouteSpec("OUTp", "direct", a=(440, 190), b=("CC3", "P")),
        RouteSpec("OUTn", "direct", a=(240, 190), b=("CC3", "N")),
        RouteSpec("OUTp", "direct", a=("MM8", "G"), b=("MM9", "G")),
        RouteSpec("FOUT", "direct", a=("MM8", "D"), b=("MM9", "D")),
        RouteSpec("FOUT", "direct", a=(570, 160), b=("FOUT", "P")),
        RouteSpec("OUTn", "direct", a=("MM10", "G"), b=("MM11", "G")),
        RouteSpec("net1", "direct", a=("MM10", "D"), b=("MM11", "D")),
        RouteSpec("NW", "trunk", axis="h", coord=130, taps=(("RR1", "N"), ("RR2", "N"), ("RR6", "N"), ("RR7", "N"))),
        RouteSpec("SUB!", "trunk", axis="h", coord=250, taps=(("RR4", "N"), ("RR5", "N"), ("RR8", "N"), ("RR9", "N"), ("RR10", "N"), ("RR11", "N"))),
    ]
    stubs = [
        StubSpec("MM3", "G", "OUTp", "left", 20, show_port_circle=False),
        StubSpec("MM1", "G", "OUTp", "left", 20, show_port_circle=False),
        StubSpec("MM4", "G", "OUTn", "right", 20, show_port_circle=False),
        StubSpec("MM2", "G", "OUTn", "right", 20, show_port_circle=False),
        StubSpec("MM8", "G", "OUTp", "left", 20, show_port_circle=False),
        StubSpec("MM10", "G", "OUTn", "left", 20, show_port_circle=False),
        StubSpec("MM1", "D", "OUTn", "left", 20, show_port_circle=not with_inductor),
        StubSpec("MM2", "D", "OUTp", "right", 20, show_port_circle=not with_inductor),
        # Explicit bulk stubs for SG13G2 NW / NWa / SUB!
        StubSpec("MM7", "B", "NWa", "right", 20, show_port_circle=False),
        StubSpec("RR12", "N", "NWa", "down", 20, show_port_circle=False),
        StubSpec("MM3", "B", "NW", "right", 20, show_port_circle=False),
        StubSpec("MM4", "B", "NW", "left", 20, show_port_circle=False),
        StubSpec("MM8", "B", "NW", "right", 20, show_port_circle=False),
        StubSpec("MM10", "B", "NW", "right", 20, show_port_circle=False),
        StubSpec("RR1", "N", "NW", "left", 20, show_port_circle=False),
        StubSpec("MM6", "B", "SUB!", "left", 20, show_port_circle=False),
        StubSpec("MM1", "B", "SUB!", "right", 20, show_port_circle=False),
        StubSpec("MM2", "B", "SUB!", "left", 20, show_port_circle=False),
        StubSpec("MM5", "B", "SUB!", "right", 20, show_port_circle=False),
        StubSpec("MM9", "B", "SUB!", "right", 20, show_port_circle=False),
        StubSpec("MM11", "B", "SUB!", "right", 20, show_port_circle=False),
        StubSpec("RR4", "N", "SUB!", "left", 20, show_port_circle=False),
            ]
    if with_inductor:
        places.append(PlaceSpec("x1", "R0", at=(340, 70)))
        routes.append(RouteSpec("OUTn", "ortho", a=(240, 120), b=("x1", "1"), via=((280, 120), (280, 70))))
        routes.append(RouteSpec("OUTp", "ortho", a=(440, 120), b=("x1", "2"), via=((400, 120), (400, 70))))
    return SketchSpec(
        module_name=module_name,
        places=tuple(places),
        rails=(
            RailSpec(
                "VDD",
                "power",
                y=20,
                x_span=(100, 970),
                marker_x=340,
                taps=(("MM7", "S"), ("MM3", "S"), ("MM4", "S"), ("MM8", "S"), ("MM10", "S"), ("RR1", "P"), ("RR2", "P"), ("RR6", "P"), ("RR7", "P"), ("RR12", "P")),
            ),
            RailSpec(
                "GND",
                "ground",
                y=350,
                x_span=(100, 1050),
                marker_x=340,
                taps=(("MM6", "S"), ("MM5", "S"), ("MM9", "S"), ("MM11", "S"), ("RR3", "P"), ("RR4", "P"), ("RR5", "P"), ("RR8", "P"), ("RR9", "P"), ("RR10", "P"), ("RR11", "P")),
            ),
        ),
        routes=tuple(routes),
        stubs=tuple(stubs),
        markers=(MarkerSpec("RR3", "N", "sub!", "ground", "up", 10),),
    )


SG13G2_HANDCRAFTED_SPECS: dict[str, SketchSpec] = {
    "LOOP_FILTER": _spec_loop_filter(),
    "CHARGE_PUMP": _spec_charge_pump(),
    "PHASE_FREQ_DET": _spec_phase_freq_det(),
    "PFD_CP_LF": _spec_pfd_cp_lf(),
    "LC_VCO_FPLL": _spec_lc_vco_fpll(),
    "LC_VCO_NOIND": _spec_lc_vco_core("LC_VCO_NOIND", with_inductor=False),
    "LC_VCO": _spec_lc_vco_core("LC_VCO", with_inductor=True),
}
