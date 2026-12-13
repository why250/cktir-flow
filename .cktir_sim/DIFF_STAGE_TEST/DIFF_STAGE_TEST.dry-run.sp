* CktIR generated SPICE netlist for DIFF_STAGE_TEST

.subckt DIFF_STAGE_TEST VDD VSS INP INN VBIAS OUT
  M1 N1 INP TAIL VSS nmos w=10u l=180n
  M2 OUT INN TAIL VSS nmos w=10u l=180n
  M3 N1 N1 VDD VDD pmos w=10u l=180n
  M4 OUT N1 VDD VDD pmos w=10u l=180n
  M5 TAIL VBIAS VSS VSS nmos w=20u l=360n
.ends DIFF_STAGE_TEST

* Standalone module .subckt (instantiate inside a testbench to simulate)
