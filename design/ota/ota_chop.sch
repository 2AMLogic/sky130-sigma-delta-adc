v {xschem version=3.4.7 file_version=1.2}
G {}
K {}
V {}
S {}
E {}
T {Stage 1 | folded-cascode OTA with input and drain commutators} 0 -210 0 0 0.45 0.45 {}
* M1: input pair, inp side -> drives fold node fa (outn)
C {sky130_fd_pr/nfet_01v8.sym} -900 -400 0 0 {name=M1
L=0.5
W=48
nf=1
mult=1
model=nfet_01v8
spiceprefix=X}
N -880 -430 -860 -410 {}
C {devices/lab_pin.sym} -860 -410 0 0 {name=l1 lab=fa}
N -920 -400 -940 -400 {}
C {devices/lab_pin.sym} -940 -400 0 0 {name=l2 lab=gatep}
N -880 -370 -860 -390 {}
C {devices/lab_pin.sym} -860 -390 0 0 {name=l3 lab=tail}
N -880 -400 -860 -400 {}
C {devices/lab_pin.sym} -860 -400 0 0 {name=l4 lab=vssa}

* M2: input pair, inn side -> drives fold node fb (outp)
C {sky130_fd_pr/nfet_01v8.sym} -500 -400 0 0 {name=M2
L=0.5
W=48
nf=1
mult=1
model=nfet_01v8
spiceprefix=X}
N -480 -430 -460 -410 {}
C {devices/lab_pin.sym} -460 -410 0 0 {name=l5 lab=fb}
N -520 -400 -540 -400 {}
C {devices/lab_pin.sym} -540 -400 0 0 {name=l6 lab=gaten}
N -480 -370 -460 -390 {}
C {devices/lab_pin.sym} -460 -390 0 0 {name=l7 lab=tail}
N -480 -400 -460 -400 {}
C {devices/lab_pin.sym} -460 -400 0 0 {name=l8 lab=vssa}

* MT: input-pair tail, 8x MB1 (40 uA from 5 uA ibias)
C {sky130_fd_pr/nfet_01v8.sym} -100 -400 0 0 {name=MT
L=0.5
W=2.0
nf=1
mult=16
model=nfet_01v8
spiceprefix=X}
N -80 -430 -60 -410 {}
C {devices/lab_pin.sym} -60 -410 0 0 {name=l9 lab=tail}
N -120 -400 -140 -400 {}
C {devices/lab_pin.sym} -140 -400 0 0 {name=l10 lab=ibias}
N -80 -370 -60 -390 {}
C {devices/lab_pin.sym} -60 -390 0 0 {name=l11 lab=vssa}
N -80 -400 -60 -400 {}
C {devices/lab_pin.sym} -60 -400 0 0 {name=l12 lab=vssa}

* MP1: top current source, CMFB-controlled gate cr
C {sky130_fd_pr/pfet_01v8.sym} 300 -400 0 0 {name=MP1
L=0.5
W=10.0
nf=1
mult=8
model=pfet_01v8
spiceprefix=X}
N 320 -370 340 -390 {}
C {devices/lab_pin.sym} 340 -390 0 0 {name=l13 lab=fa}
N 280 -400 260 -400 {}
C {devices/lab_pin.sym} 260 -400 0 0 {name=l14 lab=cr}
N 320 -430 340 -410 {}
C {devices/lab_pin.sym} 340 -410 0 0 {name=l15 lab=vdda}
N 320 -400 340 -400 {}
C {devices/lab_pin.sym} 340 -400 0 0 {name=l16 lab=vdda}

* MP2: top current source, CMFB-controlled gate cr
C {sky130_fd_pr/pfet_01v8.sym} 700 -400 0 0 {name=MP2
L=0.5
W=10.0
nf=1
mult=8
model=pfet_01v8
spiceprefix=X}
N 720 -370 740 -390 {}
C {devices/lab_pin.sym} 740 -390 0 0 {name=l17 lab=fb}
N 680 -400 660 -400 {}
C {devices/lab_pin.sym} 660 -400 0 0 {name=l18 lab=cr}
N 720 -430 740 -410 {}
C {devices/lab_pin.sym} 740 -410 0 0 {name=l19 lab=vdda}
N 720 -400 740 -400 {}
C {devices/lab_pin.sym} 740 -400 0 0 {name=l20 lab=vdda}

* MPC1: PMOS cascode
C {sky130_fd_pr/pfet_01v8.sym} 1100 -400 0 0 {name=MPC1
L=0.5
W=10.0
nf=1
mult=4
model=pfet_01v8
spiceprefix=X}
N 1120 -370 1140 -390 {}
C {devices/lab_pin.sym} 1140 -390 0 0 {name=l21 lab=rawn}
N 1080 -400 1060 -400 {}
C {devices/lab_pin.sym} 1060 -400 0 0 {name=l22 lab=vcp}
N 1120 -430 1140 -410 {}
C {devices/lab_pin.sym} 1140 -410 0 0 {name=l23 lab=fa}
N 1120 -400 1140 -400 {}
C {devices/lab_pin.sym} 1140 -400 0 0 {name=l24 lab=vdda}

* MPC2: PMOS cascode
C {sky130_fd_pr/pfet_01v8.sym} -900 50 0 0 {name=MPC2
L=0.5
W=10.0
nf=1
mult=4
model=pfet_01v8
spiceprefix=X}
N -880 80 -860 60 {}
C {devices/lab_pin.sym} -860 60 0 0 {name=l25 lab=rawp}
N -920 50 -940 50 {}
C {devices/lab_pin.sym} -940 50 0 0 {name=l26 lab=vcp}
N -880 20 -860 40 {}
C {devices/lab_pin.sym} -860 40 0 0 {name=l27 lab=fb}
N -880 50 -860 50 {}
C {devices/lab_pin.sym} -860 50 0 0 {name=l28 lab=vdda}

* MNC1: NMOS cascode
C {sky130_fd_pr/nfet_01v8.sym} -500 50 0 0 {name=MNC1
L=0.5
W=7.0
nf=1
mult=2
model=nfet_01v8
spiceprefix=X}
N -480 20 -460 40 {}
C {devices/lab_pin.sym} -460 40 0 0 {name=l29 lab=rawn}
N -520 50 -540 50 {}
C {devices/lab_pin.sym} -540 50 0 0 {name=l30 lab=vcn}
N -480 80 -460 60 {}
C {devices/lab_pin.sym} -460 60 0 0 {name=l31 lab=sa}
N -480 50 -460 50 {}
C {devices/lab_pin.sym} -460 50 0 0 {name=l32 lab=vssa}

* MNC2: NMOS cascode
C {sky130_fd_pr/nfet_01v8.sym} -100 50 0 0 {name=MNC2
L=0.5
W=7.0
nf=1
mult=2
model=nfet_01v8
spiceprefix=X}
N -80 20 -60 40 {}
C {devices/lab_pin.sym} -60 40 0 0 {name=l33 lab=rawp}
N -120 50 -140 50 {}
C {devices/lab_pin.sym} -140 50 0 0 {name=l34 lab=vcn}
N -80 80 -60 60 {}
C {devices/lab_pin.sym} -60 60 0 0 {name=l35 lab=sb}
N -80 50 -60 50 {}
C {devices/lab_pin.sym} -60 50 0 0 {name=l36 lab=vssa}

* MN1: bottom sink, 4x MB1 (20 uA)
C {sky130_fd_pr/nfet_01v8.sym} 300 50 0 0 {name=MN1
L=0.5
W=2.0
nf=1
mult=8
model=nfet_01v8
spiceprefix=X}
N 320 20 340 40 {}
C {devices/lab_pin.sym} 340 40 0 0 {name=l37 lab=sa}
N 280 50 260 50 {}
C {devices/lab_pin.sym} 260 50 0 0 {name=l38 lab=ibias}
N 320 80 340 60 {}
C {devices/lab_pin.sym} 340 60 0 0 {name=l39 lab=vssa}
N 320 50 340 50 {}
C {devices/lab_pin.sym} 340 50 0 0 {name=l40 lab=vssa}

* MN2: bottom sink, 4x MB1 (20 uA)
C {sky130_fd_pr/nfet_01v8.sym} 700 50 0 0 {name=MN2
L=0.5
W=2.0
nf=1
mult=8
model=nfet_01v8
spiceprefix=X}
N 720 20 740 40 {}
C {devices/lab_pin.sym} 740 40 0 0 {name=l41 lab=sb}
N 680 50 660 50 {}
C {devices/lab_pin.sym} 660 50 0 0 {name=l42 lab=ibias}
N 720 80 740 60 {}
C {devices/lab_pin.sym} 740 60 0 0 {name=l43 lab=vssa}
N 720 50 740 50 {}
C {devices/lab_pin.sym} 740 50 0 0 {name=l44 lab=vssa}

* MB1: bias diode, ibias in (5 uA)
C {sky130_fd_pr/nfet_01v8.sym} 1100 50 0 0 {name=MB1
L=0.5
W=2.0
nf=1
mult=1
model=nfet_01v8
spiceprefix=X}
N 1120 20 1140 40 {}
C {devices/lab_pin.sym} 1140 40 0 0 {name=l45 lab=ibias}
N 1080 50 1060 50 {}
C {devices/lab_pin.sym} 1060 50 0 0 {name=l46 lab=ibias}
N 1120 80 1140 60 {}
C {devices/lab_pin.sym} 1140 60 0 0 {name=l47 lab=vssa}
N 1120 50 1140 50 {}
C {devices/lab_pin.sym} 1140 50 0 0 {name=l48 lab=vssa}

* MBP1: bias leg B: PMOS diode
C {sky130_fd_pr/pfet_01v8.sym} -900 500 0 0 {name=MBP1
L=0.5
W=5.0
nf=1
mult=1
model=pfet_01v8
spiceprefix=X}
N -880 530 -860 510 {}
C {devices/lab_pin.sym} -860 510 0 0 {name=l49 lab=vbpd}
N -920 500 -940 500 {}
C {devices/lab_pin.sym} -940 500 0 0 {name=l50 lab=vbpd}
N -880 470 -860 490 {}
C {devices/lab_pin.sym} -860 490 0 0 {name=l51 lab=vdda}
N -880 500 -860 500 {}
C {devices/lab_pin.sym} -860 500 0 0 {name=l52 lab=vdda}

* MBN1: bias leg B: sink 5 uA
C {sky130_fd_pr/nfet_01v8.sym} -500 500 0 0 {name=MBN1
L=0.5
W=2.0
nf=1
mult=1
model=nfet_01v8
spiceprefix=X}
N -480 470 -460 490 {}
C {devices/lab_pin.sym} -460 490 0 0 {name=l53 lab=vbpd}
N -520 500 -540 500 {}
C {devices/lab_pin.sym} -540 500 0 0 {name=l54 lab=ibias}
N -480 530 -460 510 {}
C {devices/lab_pin.sym} -460 510 0 0 {name=l55 lab=vssa}
N -480 500 -460 500 {}
C {devices/lab_pin.sym} -460 500 0 0 {name=l56 lab=vssa}

* MBP2: bias leg C: PMOS source 5 uA
C {sky130_fd_pr/pfet_01v8.sym} -100 500 0 0 {name=MBP2
L=0.5
W=5.0
nf=1
mult=1
model=pfet_01v8
spiceprefix=X}
N -80 530 -60 510 {}
C {devices/lab_pin.sym} -60 510 0 0 {name=l57 lab=vcn}
N -120 500 -140 500 {}
C {devices/lab_pin.sym} -140 500 0 0 {name=l58 lab=vbpd}
N -80 470 -60 490 {}
C {devices/lab_pin.sym} -60 490 0 0 {name=l59 lab=vdda}
N -80 500 -60 500 {}
C {devices/lab_pin.sym} -60 500 0 0 {name=l60 lab=vdda}

* MBCN: bias leg C: narrow NMOS diode -> vcn
C {sky130_fd_pr/nfet_01v8.sym} 300 500 0 0 {name=MBCN
L=1.0
W=0.42
nf=1
mult=1
model=nfet_01v8
spiceprefix=X}
N 320 470 340 490 {}
C {devices/lab_pin.sym} 340 490 0 0 {name=l61 lab=vcn}
N 280 500 260 500 {}
C {devices/lab_pin.sym} 260 500 0 0 {name=l62 lab=vcn}
N 320 530 340 510 {}
C {devices/lab_pin.sym} 340 510 0 0 {name=l63 lab=vssa}
N 320 500 340 500 {}
C {devices/lab_pin.sym} 340 500 0 0 {name=l64 lab=vssa}

* MBCP: bias leg D: narrow PMOS diode -> vcp
C {sky130_fd_pr/pfet_01v8.sym} 700 500 0 0 {name=MBCP
L=0.6
W=0.42
nf=1
mult=1
model=pfet_01v8
spiceprefix=X}
N 720 530 740 510 {}
C {devices/lab_pin.sym} 740 510 0 0 {name=l65 lab=vcp}
N 680 500 660 500 {}
C {devices/lab_pin.sym} 660 500 0 0 {name=l66 lab=vcp}
N 720 470 740 490 {}
C {devices/lab_pin.sym} 740 490 0 0 {name=l67 lab=vdda}
N 720 500 740 500 {}
C {devices/lab_pin.sym} 740 500 0 0 {name=l68 lab=vdda}

* MBN2: bias leg D: sink 5 uA
C {sky130_fd_pr/nfet_01v8.sym} 1100 500 0 0 {name=MBN2
L=0.5
W=2.0
nf=1
mult=1
model=nfet_01v8
spiceprefix=X}
N 1120 470 1140 490 {}
C {devices/lab_pin.sym} 1140 490 0 0 {name=l69 lab=vcp}
N 1080 500 1060 500 {}
C {devices/lab_pin.sym} 1060 500 0 0 {name=l70 lab=ibias}
N 1120 530 1140 510 {}
C {devices/lab_pin.sym} 1140 510 0 0 {name=l71 lab=vssa}
N 1120 500 1140 500 {}
C {devices/lab_pin.sym} 1140 500 0 0 {name=l72 lab=vssa}

* MCS: CMFB sense, gate cmx (resistive average of outp/outn); 2x one old sense device
C {sky130_fd_pr/nfet_01v8.sym} -900 950 0 0 {name=MCS
L=0.5
W=2.0
nf=1
mult=2
model=nfet_01v8
spiceprefix=X}
N -880 920 -860 940 {}
C {devices/lab_pin.sym} -860 940 0 0 {name=l73 lab=cs}
N -920 950 -940 950 {}
C {devices/lab_pin.sym} -940 950 0 0 {name=l74 lab=cmx}
N -880 980 -860 960 {}
C {devices/lab_pin.sym} -860 960 0 0 {name=l75 lab=ct}
N -880 950 -860 950 {}
C {devices/lab_pin.sym} -860 950 0 0 {name=l76 lab=vssa}

* Rcm1/Rcm2: CM average of outp/outn onto cmx, ~2 Mohm each (res_xhigh_po_0p35, hand-calc L=350 um; gate-only node, no DC current)
C {sky130_fd_pr/res_xhigh_po_0p35.sym} -500 950 0 0 {name=Rcm1
L=350
model=res_xhigh_po_0p35
spiceprefix=X
mult=1}
N -500 920 -500 900 {}
C {devices/lab_pin.sym} -500 900 0 0 {name=l77 lab=outp}
N -500 980 -500 1000 {}
C {devices/lab_pin.sym} -500 1000 0 0 {name=l78 lab=cmx}
N -520 950 -540 950 {}
C {devices/lab_pin.sym} -540 950 0 0 {name=l79 lab=vssa}

C {sky130_fd_pr/res_xhigh_po_0p35.sym} -300 950 0 0 {name=Rcm2
L=350
model=res_xhigh_po_0p35
spiceprefix=X
mult=1}
N -300 920 -300 900 {}
C {devices/lab_pin.sym} -300 900 0 0 {name=l80 lab=outn}
N -300 980 -300 1000 {}
C {devices/lab_pin.sym} -300 1000 0 0 {name=l100 lab=cmx}
N -320 950 -340 950 {}
C {devices/lab_pin.sym} -340 950 0 0 {name=l99 lab=vssa}

* Cff1/Cff2: ~100 fF across each Rcm so the CM sense stays wideband (Rcm x gate cap would otherwise put a pole inside the CM loop crossover)
C {sky130_fd_pr/cap_mim_m3_1.sym} -420 950 0 0 {name=Cff1
model=cap_mim_m3_1
W=7.07
L=7.07
MF=1
spiceprefix=X}
N -420 920 -420 900 {}
C {devices/lab_pin.sym} -420 900 0 0 {name=l104 lab=outp}
N -420 980 -420 1000 {}
C {devices/lab_pin.sym} -420 1000 0 0 {name=l105 lab=cmx}

C {sky130_fd_pr/cap_mim_m3_1.sym} -220 950 0 0 {name=Cff2
model=cap_mim_m3_1
W=7.07
L=7.07
MF=1
spiceprefix=X}
N -220 920 -220 900 {}
C {devices/lab_pin.sym} -220 900 0 0 {name=l106 lab=outn}
N -220 980 -220 1000 {}
C {devices/lab_pin.sym} -220 1000 0 0 {name=l107 lab=cmx}

* MCR: CMFB reference, gate vcm (2x one sense device)
C {sky130_fd_pr/nfet_01v8.sym} -100 950 0 0 {name=MCR
L=0.5
W=2.0
nf=1
mult=2
model=nfet_01v8
spiceprefix=X}
N -80 920 -60 940 {}
C {devices/lab_pin.sym} -60 940 0 0 {name=l81 lab=cr}
N -120 950 -140 950 {}
C {devices/lab_pin.sym} -140 950 0 0 {name=l82 lab=vcm}
N -80 980 -60 960 {}
C {devices/lab_pin.sym} -60 960 0 0 {name=l83 lab=ct}
N -80 950 -60 950 {}
C {devices/lab_pin.sym} -60 950 0 0 {name=l84 lab=vssa}

* MCT: CMFB tail 2x MB1 (10 uA)
C {sky130_fd_pr/nfet_01v8.sym} 300 950 0 0 {name=MCT
L=0.5
W=2.0
nf=1
mult=2
model=nfet_01v8
spiceprefix=X}
N 320 920 340 940 {}
C {devices/lab_pin.sym} 340 940 0 0 {name=l85 lab=ct}
N 280 950 260 950 {}
C {devices/lab_pin.sym} 260 950 0 0 {name=l86 lab=ibias}
N 320 980 340 960 {}
C {devices/lab_pin.sym} 340 960 0 0 {name=l87 lab=vssa}
N 320 950 340 950 {}
C {devices/lab_pin.sym} 340 950 0 0 {name=l88 lab=vssa}

* MCPS: CMFB load, diode on sense side
C {sky130_fd_pr/pfet_01v8.sym} 700 950 0 0 {name=MCPS
L=0.5
W=5.0
nf=1
mult=1
model=pfet_01v8
spiceprefix=X}
N 720 980 740 960 {}
C {devices/lab_pin.sym} 740 960 0 0 {name=l89 lab=cs}
N 680 950 660 950 {}
C {devices/lab_pin.sym} 660 950 0 0 {name=l90 lab=cs}
N 720 920 740 940 {}
C {devices/lab_pin.sym} 740 940 0 0 {name=l91 lab=vdda}
N 720 950 740 950 {}
C {devices/lab_pin.sym} 740 950 0 0 {name=l92 lab=vdda}

* MCPR: CMFB load, mirror -> control node cr
C {sky130_fd_pr/pfet_01v8.sym} 1100 950 0 0 {name=MCPR
L=0.5
W=5.0
nf=1
mult=1
model=pfet_01v8
spiceprefix=X}
N 1120 980 1140 960 {}
C {devices/lab_pin.sym} 1140 960 0 0 {name=l93 lab=cr}
N 1080 950 1060 950 {}
C {devices/lab_pin.sym} 1060 950 0 0 {name=l94 lab=cs}
N 1120 920 1140 940 {}
C {devices/lab_pin.sym} 1140 940 0 0 {name=l95 lab=vdda}
N 1120 950 1140 950 {}
C {devices/lab_pin.sym} 1140 950 0 0 {name=l96 lab=vdda}

* Ccm: CMFB control-node (cr) capacitor to vdda, 0.50 pF (hand-calc, not simulated)
C {sky130_fd_pr/cap_mim_m3_1.sym} -900 1400 0 0 {name=Ccm
model=cap_mim_m3_1
W=44.2
L=44.2
MF=1
spiceprefix=X}
N -900 1370 -900 1350 {}
C {devices/lab_pin.sym} -900 1350 0 0 {name=l97 lab=nz}
N -900 1430 -900 1450 {}
C {devices/lab_pin.sym} -900 1450 0 0 {name=l98 lab=vdda}

* Rz: series zero resistor with Ccm (cr -> Ccm), ~5.5 kohm (res_high_po_0p35, hand-calc L=4.5 um); CM-loop phase margin, see SIZING.md
C {sky130_fd_pr/res_high_po_0p35.sym} -700 1400 0 0 {name=Rz
L=4.5
model=res_high_po_0p35
spiceprefix=X
mult=1}
N -700 1370 -700 1350 {}
C {devices/lab_pin.sym} -700 1350 0 0 {name=l101 lab=cr}
N -700 1430 -700 1450 {}
C {devices/lab_pin.sym} -700 1450 0 0 {name=l102 lab=nz}
N -720 1400 -740 1400 {}
C {devices/lab_pin.sym} -740 1400 0 0 {name=l103 lab=vssa}

* Block pins. Order sets the .subckt terminal order.
C {devices/iopin.sym} -1400 -300 0 0 {name=p_vdda lab=vdda}
C {devices/iopin.sym} -1400 -200 0 0 {name=p_vssa lab=vssa}
C {devices/ipin.sym} -1400 -100 0 0 {name=p_inp lab=inp}
C {devices/ipin.sym} -1400 0 0 0 {name=p_inn lab=inn}
C {devices/opin.sym} -1400 100 0 0 {name=p_outp lab=outp}
C {devices/opin.sym} -1400 200 0 0 {name=p_outn lab=outn}
C {devices/ipin.sym} -1400 300 0 0 {name=p_vcm lab=vcm}
C {devices/ipin.sym} -1400 400 0 0 {name=p_ibias lab=ibias}
C {devices/ipin.sym} -1400 500 0 0 {name=p_phi1 lab=phi1}
C {devices/ipin.sym} -1400 580 0 0 {name=p_phi1b lab=phi1b}
C {devices/ipin.sym} -1400 660 0 0 {name=p_phi2 lab=phi2}
C {devices/ipin.sym} -1400 740 0 0 {name=p_phi2b lab=phi2b}
C {ota/chop_clock.sym} -900 2100 0 0 {name=xch}
N -750 2000 -700 2000 {}
C {devices/lab_pin.sym} -700 2000 0 0 {name=l_xch_0 lab=vdda}
N -750 2020 -700 2020 {}
C {devices/lab_pin.sym} -700 2020 0 0 {name=l_xch_1 lab=vssa}
N -750 2040 -700 2040 {}
C {devices/lab_pin.sym} -700 2040 0 0 {name=l_xch_2 lab=phi1}
N -750 2060 -700 2060 {}
C {devices/lab_pin.sym} -700 2060 0 0 {name=l_xch_3 lab=phi1b}
N -750 2080 -700 2080 {}
C {devices/lab_pin.sym} -700 2080 0 0 {name=l_xch_4 lab=phi2}
N -750 2100 -700 2100 {}
C {devices/lab_pin.sym} -700 2100 0 0 {name=l_xch_5 lab=phi2b}
N -750 2120 -700 2120 {}
C {devices/lab_pin.sym} -700 2120 0 0 {name=l_xch_6 lab=ibias}
N -750 2140 -700 2140 {}
C {devices/lab_pin.sym} -700 2140 0 0 {name=l_xch_7 lab=pos}
N -750 2160 -700 2160 {}
C {devices/lab_pin.sym} -700 2160 0 0 {name=l_xch_8 lab=posb}
N -750 2180 -700 2180 {}
C {devices/lab_pin.sym} -700 2180 0 0 {name=l_xch_9 lab=neg}
N -750 2200 -700 2200 {}
C {devices/lab_pin.sym} -700 2200 0 0 {name=l_xch_10 lab=negb}
T {Input commutator} -900 2500 0 0 0.45 0.45 {}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -900 2600 0 0 {name=I0P L=0.35 W=8 nf=1 mult=1 model=pfet_01v8_lvt spiceprefix=X}
N -880 2570 -830 2550 {}
C {devices/lab_pin.sym} -830 2550 0 0 {name=l_I0P_hi lab=inp}
N -880 2630 -830 2650 {}
C {devices/lab_pin.sym} -830 2650 0 0 {name=l_I0P_lo lab=gatep}
N -920 2600 -965 2600 {}
C {devices/lab_pin.sym} -965 2600 0 0 {name=l_I0P_gate lab=posb}
N -880 2600 -825 2600 {}
C {devices/lab_pin.sym} -825 2600 0 0 {name=l_I0P_body lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} -900 2760 0 0 {name=I0N L=0.15 W=4 nf=1 mult=1 model=nfet_01v8_lvt spiceprefix=X}
N -880 2730 -830 2710 {}
C {devices/lab_pin.sym} -830 2710 0 0 {name=l_I0N_hi lab=gatep}
N -880 2790 -830 2810 {}
C {devices/lab_pin.sym} -830 2810 0 0 {name=l_I0N_lo lab=inp}
N -920 2760 -965 2760 {}
C {devices/lab_pin.sym} -965 2760 0 0 {name=l_I0N_gate lab=pos}
N -880 2760 -825 2760 {}
C {devices/lab_pin.sym} -825 2760 0 0 {name=l_I0N_body lab=vssa}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -460 2600 0 0 {name=I1P L=0.35 W=8 nf=1 mult=1 model=pfet_01v8_lvt spiceprefix=X}
N -440 2570 -390 2550 {}
C {devices/lab_pin.sym} -390 2550 0 0 {name=l_I1P_hi lab=inn}
N -440 2630 -390 2650 {}
C {devices/lab_pin.sym} -390 2650 0 0 {name=l_I1P_lo lab=gaten}
N -480 2600 -525 2600 {}
C {devices/lab_pin.sym} -525 2600 0 0 {name=l_I1P_gate lab=posb}
N -440 2600 -385 2600 {}
C {devices/lab_pin.sym} -385 2600 0 0 {name=l_I1P_body lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} -460 2760 0 0 {name=I1N L=0.15 W=4 nf=1 mult=1 model=nfet_01v8_lvt spiceprefix=X}
N -440 2730 -390 2710 {}
C {devices/lab_pin.sym} -390 2710 0 0 {name=l_I1N_hi lab=gaten}
N -440 2790 -390 2810 {}
C {devices/lab_pin.sym} -390 2810 0 0 {name=l_I1N_lo lab=inn}
N -480 2760 -525 2760 {}
C {devices/lab_pin.sym} -525 2760 0 0 {name=l_I1N_gate lab=pos}
N -440 2760 -385 2760 {}
C {devices/lab_pin.sym} -385 2760 0 0 {name=l_I1N_body lab=vssa}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -20 2600 0 0 {name=I2P L=0.35 W=8 nf=1 mult=1 model=pfet_01v8_lvt spiceprefix=X}
N 0 2570 50 2550 {}
C {devices/lab_pin.sym} 50 2550 0 0 {name=l_I2P_hi lab=inp}
N 0 2630 50 2650 {}
C {devices/lab_pin.sym} 50 2650 0 0 {name=l_I2P_lo lab=gaten}
N -40 2600 -85 2600 {}
C {devices/lab_pin.sym} -85 2600 0 0 {name=l_I2P_gate lab=negb}
N 0 2600 55 2600 {}
C {devices/lab_pin.sym} 55 2600 0 0 {name=l_I2P_body lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} -20 2760 0 0 {name=I2N L=0.15 W=4 nf=1 mult=1 model=nfet_01v8_lvt spiceprefix=X}
N 0 2730 50 2710 {}
C {devices/lab_pin.sym} 50 2710 0 0 {name=l_I2N_hi lab=gaten}
N 0 2790 50 2810 {}
C {devices/lab_pin.sym} 50 2810 0 0 {name=l_I2N_lo lab=inp}
N -40 2760 -85 2760 {}
C {devices/lab_pin.sym} -85 2760 0 0 {name=l_I2N_gate lab=neg}
N 0 2760 55 2760 {}
C {devices/lab_pin.sym} 55 2760 0 0 {name=l_I2N_body lab=vssa}
C {sky130_fd_pr/pfet_01v8_lvt.sym} 420 2600 0 0 {name=I3P L=0.35 W=8 nf=1 mult=1 model=pfet_01v8_lvt spiceprefix=X}
N 440 2570 490 2550 {}
C {devices/lab_pin.sym} 490 2550 0 0 {name=l_I3P_hi lab=inn}
N 440 2630 490 2650 {}
C {devices/lab_pin.sym} 490 2650 0 0 {name=l_I3P_lo lab=gatep}
N 400 2600 355 2600 {}
C {devices/lab_pin.sym} 355 2600 0 0 {name=l_I3P_gate lab=negb}
N 440 2600 495 2600 {}
C {devices/lab_pin.sym} 495 2600 0 0 {name=l_I3P_body lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 420 2760 0 0 {name=I3N L=0.15 W=4 nf=1 mult=1 model=nfet_01v8_lvt spiceprefix=X}
N 440 2730 490 2710 {}
C {devices/lab_pin.sym} 490 2710 0 0 {name=l_I3N_hi lab=gatep}
N 440 2790 490 2810 {}
C {devices/lab_pin.sym} 490 2810 0 0 {name=l_I3N_lo lab=inn}
N 400 2760 355 2760 {}
C {devices/lab_pin.sym} 355 2760 0 0 {name=l_I3N_gate lab=neg}
N 440 2760 495 2760 {}
C {devices/lab_pin.sym} 495 2760 0 0 {name=l_I3N_body lab=vssa}
T {Output commutator (CMFB senses the held outputs)} -900 2960 0 0 0.45 0.45 {}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -900 3060 0 0 {name=O0P L=0.35 W=8 nf=1 mult=1 model=pfet_01v8_lvt spiceprefix=X}
N -880 3030 -830 3010 {}
C {devices/lab_pin.sym} -830 3010 0 0 {name=l_O0P_hi lab=rawp}
N -880 3090 -830 3110 {}
C {devices/lab_pin.sym} -830 3110 0 0 {name=l_O0P_lo lab=outp}
N -920 3060 -965 3060 {}
C {devices/lab_pin.sym} -965 3060 0 0 {name=l_O0P_gate lab=posb}
N -880 3060 -825 3060 {}
C {devices/lab_pin.sym} -825 3060 0 0 {name=l_O0P_body lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} -900 3220 0 0 {name=O0N L=0.15 W=4 nf=1 mult=1 model=nfet_01v8_lvt spiceprefix=X}
N -880 3190 -830 3170 {}
C {devices/lab_pin.sym} -830 3170 0 0 {name=l_O0N_hi lab=outp}
N -880 3250 -830 3270 {}
C {devices/lab_pin.sym} -830 3270 0 0 {name=l_O0N_lo lab=rawp}
N -920 3220 -965 3220 {}
C {devices/lab_pin.sym} -965 3220 0 0 {name=l_O0N_gate lab=pos}
N -880 3220 -825 3220 {}
C {devices/lab_pin.sym} -825 3220 0 0 {name=l_O0N_body lab=vssa}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -460 3060 0 0 {name=O1P L=0.35 W=8 nf=1 mult=1 model=pfet_01v8_lvt spiceprefix=X}
N -440 3030 -390 3010 {}
C {devices/lab_pin.sym} -390 3010 0 0 {name=l_O1P_hi lab=rawn}
N -440 3090 -390 3110 {}
C {devices/lab_pin.sym} -390 3110 0 0 {name=l_O1P_lo lab=outn}
N -480 3060 -525 3060 {}
C {devices/lab_pin.sym} -525 3060 0 0 {name=l_O1P_gate lab=posb}
N -440 3060 -385 3060 {}
C {devices/lab_pin.sym} -385 3060 0 0 {name=l_O1P_body lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} -460 3220 0 0 {name=O1N L=0.15 W=4 nf=1 mult=1 model=nfet_01v8_lvt spiceprefix=X}
N -440 3190 -390 3170 {}
C {devices/lab_pin.sym} -390 3170 0 0 {name=l_O1N_hi lab=outn}
N -440 3250 -390 3270 {}
C {devices/lab_pin.sym} -390 3270 0 0 {name=l_O1N_lo lab=rawn}
N -480 3220 -525 3220 {}
C {devices/lab_pin.sym} -525 3220 0 0 {name=l_O1N_gate lab=pos}
N -440 3220 -385 3220 {}
C {devices/lab_pin.sym} -385 3220 0 0 {name=l_O1N_body lab=vssa}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -20 3060 0 0 {name=O2P L=0.35 W=8 nf=1 mult=1 model=pfet_01v8_lvt spiceprefix=X}
N 0 3030 50 3010 {}
C {devices/lab_pin.sym} 50 3010 0 0 {name=l_O2P_hi lab=rawp}
N 0 3090 50 3110 {}
C {devices/lab_pin.sym} 50 3110 0 0 {name=l_O2P_lo lab=outn}
N -40 3060 -85 3060 {}
C {devices/lab_pin.sym} -85 3060 0 0 {name=l_O2P_gate lab=negb}
N 0 3060 55 3060 {}
C {devices/lab_pin.sym} 55 3060 0 0 {name=l_O2P_body lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} -20 3220 0 0 {name=O2N L=0.15 W=4 nf=1 mult=1 model=nfet_01v8_lvt spiceprefix=X}
N 0 3190 50 3170 {}
C {devices/lab_pin.sym} 50 3170 0 0 {name=l_O2N_hi lab=outn}
N 0 3250 50 3270 {}
C {devices/lab_pin.sym} 50 3270 0 0 {name=l_O2N_lo lab=rawp}
N -40 3220 -85 3220 {}
C {devices/lab_pin.sym} -85 3220 0 0 {name=l_O2N_gate lab=neg}
N 0 3220 55 3220 {}
C {devices/lab_pin.sym} 55 3220 0 0 {name=l_O2N_body lab=vssa}
C {sky130_fd_pr/pfet_01v8_lvt.sym} 420 3060 0 0 {name=O3P L=0.35 W=8 nf=1 mult=1 model=pfet_01v8_lvt spiceprefix=X}
N 440 3030 490 3010 {}
C {devices/lab_pin.sym} 490 3010 0 0 {name=l_O3P_hi lab=rawn}
N 440 3090 490 3110 {}
C {devices/lab_pin.sym} 490 3110 0 0 {name=l_O3P_lo lab=outp}
N 400 3060 355 3060 {}
C {devices/lab_pin.sym} 355 3060 0 0 {name=l_O3P_gate lab=negb}
N 440 3060 495 3060 {}
C {devices/lab_pin.sym} 495 3060 0 0 {name=l_O3P_body lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 420 3220 0 0 {name=O3N L=0.15 W=4 nf=1 mult=1 model=nfet_01v8_lvt spiceprefix=X}
N 440 3190 490 3170 {}
C {devices/lab_pin.sym} 490 3170 0 0 {name=l_O3N_hi lab=outp}
N 440 3250 490 3270 {}
C {devices/lab_pin.sym} 490 3270 0 0 {name=l_O3N_lo lab=rawn}
N 400 3220 355 3220 {}
C {devices/lab_pin.sym} 355 3220 0 0 {name=l_O3N_gate lab=neg}
N 440 3220 495 3220 {}
C {devices/lab_pin.sym} 495 3220 0 0 {name=l_O3N_body lab=vssa}
