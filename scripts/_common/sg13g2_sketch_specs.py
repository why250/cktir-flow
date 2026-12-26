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
            RouteSpec("UP", "ortho", a=("x1", "UP"), b=("x2", "UP"), via=((200, 140), (200, 80), (380, 80), (380, 140))),
            RouteSpec("DN", "ortho", a=("x1", "DN"), b=("x2", "DN"), via=((90, 160), (90, 210), (260, 210), (260, 160))),
            RouteSpec("VCP", "corridor", a=("x2", "VCP"), b=("x3", "IN"), side="top"),
            RouteSpec("VCTRL", "ortho", a=("x3", "OUT"), b=("x4", "VCTRL"), via=((590, 140), (590, 160))),
            RouteSpec("CLK_OUT", "ortho", a=("x4", "FOUT"), b=("CLK_OUT", "P"), via=((610, 120), (610, 70), (760, 70), (760, 110))),
            RouteSpec("CLK_OUT", "ortho", a=(610, 120), b=("x5", "freq_in"), via=((610, 240), (430, 240), (430, 290))),
            RouteSpec("CLK_FB", "ortho", a=("x5", "freq_out"), b=("x1", "FDIV"), via=((570, 330), (570, 410), (60, 410), (60, 140))),
            RouteSpec("VBGR", "ortho", a=("x6", "VBGR"), b=("x2", "VBGR"), via=((270, 330), (270, 140))),
            RouteSpec("VBGR", "ortho", a=(270, 230), b=("x4", "VBGR"), via=((620, 230), (620, 140))),
            RouteSpec("SCLK", "direct", a=("SCLK", "P"), b=("x5", "sclk")),
            RouteSpec("SDATA", "direct", a=("SDATA", "P"), b=("x5", "sdata")),
            RouteSpec("RST", "direct", a=("RST", "P"), b=("x5", "rst")),
            RouteSpec("EN", "direct", a=("EN", "P"), b=("x5", "en")),
        ),
        stubs=(
            StubSpec("x6", "GND", "VSS", "right", 20, show_port_circle=False),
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
        PlaceSpec("RR12", "R0", at=(180, 70)),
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
        RouteSpec("NWa", "ortho", a=("MM7", "B"), b=("RR12", "N")),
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




def _spec_bandgap_ref() -> SketchSpec:
    """53-device dual-rail CMOS subthreshold bandgap reference (BANDGAP_REF)."""
    return SketchSpec(
        module_name="BANDGAP_REF",
        places=(
            # Zone 1: Startup
            PlaceSpec("RR9", "R0", at=(70, 90)),
            PlaceSpec("MM6", "MY", at=(120, 90), explicit_bulk=True),
            PlaceSpec("MM8", "R180", at=(120, 320), explicit_bulk=True),
            PlaceSpec("MM7", "R0", at=(190, 90), explicit_bulk=True),
            PlaceSpec("CC1", "R0", at=(200, 320)),
            PlaceSpec("MM9", "R0", at=(270, 90), explicit_bulk=True),
            PlaceSpec("RR26", "R0", at=(320, 90)),
            # Zone 2: Bias + 2-Stage Miller Op-Amp
            PlaceSpec("RR8", "R0", at=(370, 90)),
            PlaceSpec("MM21", "MY", at=(420, 90), explicit_bulk=True),
            PlaceSpec("RR1", "R0", at=(410, 320)),
            PlaceSpec("MM15", "R0", at=(490, 90), explicit_bulk=True),
            PlaceSpec("MM14", "R0", at=(560, 90), explicit_bulk=True),
            PlaceSpec("RR6", "R0", at=(610, 90)),
            PlaceSpec("MM16", "R0", at=(670, 90), explicit_bulk=True),
            PlaceSpec("MM13", "R0", at=(450, 200), explicit_bulk=True),
            PlaceSpec("MM10", "R0", at=(540, 210), explicit_bulk=True),
            PlaceSpec("MM11", "MY", at=(640, 210), explicit_bulk=True),
            PlaceSpec("MM12", "MY", at=(710, 200), explicit_bulk=True),
            PlaceSpec("MM17", "R180", at=(560, 320), explicit_bulk=True),
            PlaceSpec("MM18", "MX", at=(620, 320), explicit_bulk=True),
            PlaceSpec("CC2", "R90", at=(700, 310)),
            PlaceSpec("MM19", "R0", at=(780, 90), explicit_bulk=True),
            PlaceSpec("MM20", "MX", at=(780, 320), explicit_bulk=True),
            # Zone 3: Bandgap Core
            PlaceSpec("MM3", "R0", at=(890, 90), explicit_bulk=True),
            PlaceSpec("MM4", "R0", at=(1010, 90), explicit_bulk=True),
            PlaceSpec("MM5", "R0", at=(1190, 90), explicit_bulk=True),
            PlaceSpec("RR27", "R0", at=(1250, 90)),
            PlaceSpec("VBGR", "MY", at=(1290, 150)),
            PlaceSpec("MM1", "MY", at=(910, 340), explicit_bulk=True),
            # PTAT ladder
            PlaceSpec("RR12", "R0", at=(970, 200)),
            PlaceSpec("RR3", "R0", at=(970, 270)),
            PlaceSpec("RR13", "R0", at=(970, 340)),
            PlaceSpec("RR14", "R180", at=(1020, 340)),
            PlaceSpec("RR15", "R180", at=(1020, 270)),
            PlaceSpec("MM2", "MY", at=(1030, 410), explicit_bulk=True),
            # R2 ladder
            PlaceSpec("RR31", "R0", at=(1090, 200)),
            PlaceSpec("RR16", "R0", at=(1090, 270)),
            PlaceSpec("RR17", "R0", at=(1090, 340)),
            PlaceSpec("RR18", "R180", at=(1140, 340)),
            PlaceSpec("RR19", "R0", at=(1140, 410)),
            # VBGR output ladder
            PlaceSpec("RR2", "R0", at=(1200, 200)),
            PlaceSpec("RR20", "R0", at=(1200, 270)),
            PlaceSpec("RR21", "R0", at=(1200, 340)),
            PlaceSpec("RR22", "R0", at=(1200, 410)),
            PlaceSpec("RR23", "R180", at=(1250, 410)),
            PlaceSpec("RR24", "R180", at=(1250, 340)),
            PlaceSpec("RR25", "R0", at=(1300, 340)),
            # Zone 4: Decap & Bulk/SUB! Tie Bank
            PlaceSpec("CC3", "R0", at=(1350, 260)),
            PlaceSpec("RR4", "R0", at=(1410, 90)),
            PlaceSpec("RR5", "R180", at=(1410, 410)),
            PlaceSpec("RR7", "R180", at=(1460, 410)),
            PlaceSpec("RR10", "R180", at=(1510, 410)),
            PlaceSpec("RR11", "R180", at=(1560, 410)),
            PlaceSpec("RR28", "R180", at=(1610, 410)),
            PlaceSpec("SUB!", "MY", at=(1660, 370)),
        ),
        rails=(
            RailSpec(
                "VDD",
                "power",
                y=20,
                x_span=(50, 1430),
                marker_x=720,
                taps=(
                    ("RR9", "P"), ("MM6", "S"), ("MM7", "S"), ("MM9", "S"), ("RR26", "P"),
                    ("RR8", "P"), ("MM21", "S"), ("MM15", "S"), ("MM14", "S"), ("RR6", "P"),
                    ("MM16", "S"), ("MM19", "S"), ("MM3", "S"), ("MM4", "S"), ("MM5", "S"),
                    ("RR27", "P"), ("CC3", "P"), ("RR4", "P"),
                ),
            ),
            RailSpec(
                "GND",
                "ground",
                y=460,
                x_span=(50, 1630),
                marker_x=720,
                taps=(
                    ("MM8", "D"), ("CC1", "N"), ("RR1", "N"),
                    ("MM17", "D"), ("MM18", "D"), ("MM20", "D"),
                    ("MM1", "S"), ("MM2", "S"), ("RR19", "N"), ("RR25", "N"),
                    ("CC3", "N"), ("RR5", "P"), ("RR7", "P"), ("RR10", "P"), ("RR11", "P"), ("RR28", "P"),
                ),
            ),
        ),
        routes=(
            RouteSpec("bulk6", "ortho", a=("RR9", "N"), b=("MM6", "B"), via=((70, 130), (100, 130))),
            RouteSpec("bulk6", "ortho", a=(100, 130), b=("MM7", "B"), via=((210, 130),)),
            RouteSpec("net1", "diode", diode_ref="MM6"),
            RouteSpec("net1", "direct", a=("MM6", "G"), b=("MM7", "G")),
            RouteSpec("net1", "direct", a=("MM6", "D"), b=("MM8", "S")),
            RouteSpec("net2", "direct", a=("MM7", "D"), b=("CC1", "P")),
            RouteSpec("net2", "ortho", a=("MM7", "D"), b=("MM9", "G"), via=((200, 110), (240, 110))),
            RouteSpec("bulk5", "ortho", a=("MM9", "B"), b=("RR26", "N"), via=((290, 120), (320, 120))),
            RouteSpec("bulk4", "ortho", a=("RR8", "N"), b=("MM21", "B"), via=((370, 130), (400, 130))),
            RouteSpec("bulk4", "ortho", a=(400, 130), b=("MM19", "B"), via=((400, 150), (810, 150), (810, 90))),
            RouteSpec("iout", "diode", diode_ref="MM21"),
            RouteSpec("iout", "direct", a=("MM21", "D"), b=("RR1", "P")),
            RouteSpec("iout", "ortho", a=("MM21", "G"), b=("MM14", "G"), via=((440, 90), (440, 50), (530, 50))),
            RouteSpec("iout", "ortho", a=(530, 50), b=("MM19", "G"), via=((750, 50),)),
            RouteSpec("bulk1", "ortho", a=("MM14", "B"), b=("RR6", "N"), via=((580, 120), (610, 120))),
            RouteSpec("dn2", "trunk", axis="h", coord=170, taps=(("MM15", "D"), ("MM14", "D"), ("MM16", "D"), ("MM10", "S"), ("MM11", "S"))),
            RouteSpec("VDD", "ortho", a=("MM13", "S"), b=("MM13", "G"), via=((430, 180),)),
            RouteSpec("dn3", "trunk", axis="h", coord=260, taps=(("MM13", "D"), ("MM10", "D"), ("MM17", "S"))),
            RouteSpec("dn3", "ortho", a=("MM17", "S"), b=("MM17", "G"), via=((550, 280), (580, 280), (580, 320))),
            RouteSpec("dn3", "direct", a=("MM17", "G"), b=("MM18", "G")),
            RouteSpec("dn4", "trunk", axis="h", coord=260, taps=(("MM11", "D"), ("MM12", "D"), ("MM18", "S"))),
            RouteSpec("dn4", "ortho", a=("MM18", "S"), b=("CC2", "P"), via=((630, 280), (680, 280))),
            RouteSpec("dn4", "ortho", a=(680, 280), b=("MM20", "G"), via=((680, 350), (740, 350), (740, 320))),
            RouteSpec("Vo1", "direct", a=("MM19", "D"), b=("MM20", "S")),
            RouteSpec("Vo1", "ortho", a=("CC2", "N"), b=(790, 260), via=((720, 260),)),
            RouteSpec("Vo1", "trunk", axis="h", coord=140, taps=(("MM19", "D"), ("MM3", "G"), ("MM4", "G"), ("MM5", "G"))),
            RouteSpec("bulk7", "trunk", axis="h", coord=130, taps=(("MM3", "B"), ("MM4", "B"), ("MM5", "B"), ("RR27", "N"))),
            RouteSpec("v-", "direct", a=("MM3", "D"), b=("MM1", "D")),
            RouteSpec("v-", "ortho", a=("MM9", "D"), b=("MM8", "G"), via=((280, 260), (140, 260))),
            RouteSpec("v-", "ortho", a=(280, 240), b=("MM10", "G"), via=((510, 240),)),
            RouteSpec("v-", "ortho", a=(510, 240), b=(900, 160), via=((510, 440), (860, 440), (860, 160))),
            RouteSpec("v+", "trunk", axis="h", coord=160, taps=(("MM4", "D"), ("RR12", "P"), ("RR31", "P"))),
            RouteSpec("v+", "ortho", a=("MM4", "D"), b=("MM1", "G"), via=((940, 160), (940, 340))),
            RouteSpec("v+", "ortho", a=("MM11", "G"), b=(940, 240), via=((670, 210), (670, 240))),
            RouteSpec("net7", "direct", a=("RR12", "N"), b=("RR3", "P")),
            RouteSpec("net6", "direct", a=("RR3", "N"), b=("RR13", "P")),
            RouteSpec("net5", "ortho", a=("RR13", "N"), b=("RR14", "P"), via=((970, 370), (1020, 370))),
            RouteSpec("net4", "direct", a=("RR14", "N"), b=("RR15", "P")),
            RouteSpec("net3", "ortho", a=("RR15", "N"), b=("MM2", "D"), via=((1050, 240), (1050, 390))),
            RouteSpec("net3", "diode", diode_ref="MM2"),
            RouteSpec("net10", "direct", a=("RR31", "N"), b=("RR16", "P")),
            RouteSpec("net9", "direct", a=("RR16", "N"), b=("RR17", "P")),
            RouteSpec("net8", "ortho", a=("RR17", "N"), b=("RR18", "P"), via=((1090, 370), (1140, 370))),
            RouteSpec("net17", "ortho", a=("RR18", "N"), b=("RR19", "P"), via=((1170, 310), (1170, 380))),
            RouteSpec("VBGR", "direct", a=("MM5", "D"), b=("RR2", "P")),
            RouteSpec("VBGR", "direct", a=(1200, 150), b=("VBGR", "P")),
            RouteSpec("net11", "direct", a=("RR2", "N"), b=("RR20", "P")),
            RouteSpec("net12", "direct", a=("RR20", "N"), b=("RR21", "P")),
            RouteSpec("net13", "direct", a=("RR21", "N"), b=("RR22", "P")),
            RouteSpec("net14", "ortho", a=("RR22", "N"), b=("RR23", "P"), via=((1200, 440), (1250, 440))),
            RouteSpec("net15", "direct", a=("RR23", "N"), b=("RR24", "P")),
            RouteSpec("net16", "ortho", a=("RR24", "N"), b=("RR25", "P"), via=((1250, 300), (1300, 300))),
            RouteSpec("SUB!", "trunk", axis="h", coord=370, taps=(("RR5", "N"), ("RR7", "N"), ("RR10", "N"), ("RR11", "N"), ("RR28", "N"), ("SUB!", "P"))),
        ),
        markers=(
            MarkerSpec("MM15", "G", "VDD", "power", "left", 10),
            MarkerSpec("MM16", "G", "VDD", "power", "left", 10),
            MarkerSpec("MM13", "G", "VDD", "power", "left", 10),
            MarkerSpec("MM12", "S", "VDD", "power", "up", 10),
            MarkerSpec("MM12", "G", "VDD", "power", "right", 10),
        ),
        stubs=(
            StubSpec("MM15", "B", "bulk", "right", 10, show_port_circle=False),
            StubSpec("MM16", "B", "bulk", "right", 10, show_port_circle=False),
            StubSpec("MM13", "B", "bulk", "right", 10, show_port_circle=False),
            StubSpec("MM10", "B", "bulk", "right", 10, show_port_circle=False),
            StubSpec("MM11", "B", "bulk", "left", 10, show_port_circle=False),
            StubSpec("MM12", "B", "bulk", "left", 10, show_port_circle=False),
            StubSpec("RR4", "N", "bulk", "down", 10, show_port_circle=False),
            StubSpec("MM8", "B", "SUB!", "left", 10, show_port_circle=False),
            StubSpec("MM17", "B", "SUB!", "left", 10, show_port_circle=False),
            StubSpec("MM18", "B", "SUB!", "right", 10, show_port_circle=False),
            StubSpec("MM20", "B", "SUB!", "right", 10, show_port_circle=False),
            StubSpec("MM1", "B", "SUB!", "left", 10, show_port_circle=False),
            StubSpec("MM2", "B", "SUB!", "left", 10, show_port_circle=False),
            StubSpec("RR5", "N", "SUB!", "left", 10, show_port_circle=False),
        ),
    )


SG13G2_HANDCRAFTED_SPECS: dict[str, SketchSpec] = {
    "BANDGAP_REF": _spec_bandgap_ref(),
    "LOOP_FILTER": _spec_loop_filter(),
    "CHARGE_PUMP": _spec_charge_pump(),
    "PHASE_FREQ_DET": _spec_phase_freq_det(),
    "PFD_CP_LF": _spec_pfd_cp_lf(),
    "LC_VCO_FPLL": _spec_lc_vco_fpll(),
    "LC_VCO_NOIND": _spec_lc_vco_core("LC_VCO_NOIND", with_inductor=False),
    "LC_VCO": _spec_lc_vco_core("LC_VCO", with_inductor=True),
}
