v {xschem version=3.4.7 file_version=1.2
* integrator_chop -- fully-differential switched-capacitor integrator with 1-bit
* feedback DAC (issue #40). Stage 1, with a commutated OTA.
* Cs_in = Cs_ref = 1 pF (spec 5.3 planning value), Ci = 2 pF (Cs/Ci = 0.5,
* model B, sim/bmodel/model.py:41-42). Sizing trace: design/integrator/SIZING.md.
*
* Charge transfer polarity: the OTA drives outp inverting from inn and outn
* inverting from inp, so the p-side sampling caps sum at the OTA inn node
* (net sump, feedback Ci_p to outp) and the n-side caps at inp (net sumn,
* Ci_n to outn). Then outp-outn steps by +0.5*(vin_diff + rsel_p - rsel_n).
*
* Phases (generated outside this block): phi1 sample / phi1b its complement /
* phi1e early phi1 (top plates open first: bottom-plate sampling) / phi2
* integrate. Decision dp (y = +1) and its complement dn: dp = 1 samples VREFN
* on the p-side reference cap and VREFP on the n-side (feedback -VREF),
* dn = 1 the opposite. VREFP/VREFN/vcm/ibias are boundary ports (DR-005).
*
* Pins: vdda vssa vinp vinn voutp voutn vrefp vrefn vcm ibias phi1 phi1b phi1e
* phi2 dp dn.
}
G {}
K {}
V {}
S {}
E {}
* p-side input path: Cs_in, TG sample switch, bottom-plate and top-plate switches
C {sky130_fd_pr/nfet_01v8_lvt.sym} -800 0 0 0 {name=Sin_p_n
L=0.15
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N -780 -30 -760 -40 {}
C {devices/lab_pin.sym} -760 -40 0 0 {name=l1 lab=vinp}
N -780 30 -760 40 {}
C {devices/lab_pin.sym} -760 40 0 0 {name=l2 lab=bpi_p}
N -820 0 -840 0 {}
C {devices/lab_pin.sym} -840 0 0 0 {name=l3 lab=phi1}
N -780 0 -750 0 {}
C {devices/lab_pin.sym} -750 0 0 0 {name=l4 lab=vssa}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -600 0 0 0 {name=Sin_p_p
L=0.35
W=8
nf=1
mult=1
ad=2.32
as=2.32
pd=16.58
ps=16.58
nrd=0.03625
nrs=0.03625
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N -580 30 -560 40 {}
C {devices/lab_pin.sym} -560 40 0 0 {name=l5 lab=vinp}
N -580 -30 -560 -40 {}
C {devices/lab_pin.sym} -560 -40 0 0 {name=l6 lab=bpi_p}
N -620 0 -640 0 {}
C {devices/lab_pin.sym} -640 0 0 0 {name=l7 lab=phi1b}
N -580 0 -550 0 {}
C {devices/lab_pin.sym} -550 0 0 0 {name=l8 lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 100 0 0 0 {name=Sbi_p
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 120 -30 140 -40 {}
C {devices/lab_pin.sym} 140 -40 0 0 {name=l9 lab=bpi_p}
N 120 30 140 40 {}
C {devices/lab_pin.sym} 140 40 0 0 {name=l10 lab=vcm}
N 80 0 60 0 {}
C {devices/lab_pin.sym} 60 0 0 0 {name=l11 lab=phi2}
N 120 0 150 0 {}
C {devices/lab_pin.sym} 150 0 0 0 {name=l12 lab=vssa}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 550 0 0 0 {name=Sci_p
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 570 -30 590 -40 {}
C {devices/lab_pin.sym} 590 -40 0 0 {name=l13 lab=tpi_p}
N 570 30 590 40 {}
C {devices/lab_pin.sym} 590 40 0 0 {name=l14 lab=vcm}
N 530 0 510 0 {}
C {devices/lab_pin.sym} 510 0 0 0 {name=l15 lab=phi1e}
N 570 0 600 0 {}
C {devices/lab_pin.sym} 600 0 0 0 {name=l16 lab=vssa}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 1000 0 0 0 {name=Sti_p
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 1020 -30 1040 -40 {}
C {devices/lab_pin.sym} 1040 -40 0 0 {name=l17 lab=tpi_p}
N 1020 30 1040 40 {}
C {devices/lab_pin.sym} 1040 40 0 0 {name=l18 lab=sump}
N 980 0 960 0 {}
C {devices/lab_pin.sym} 960 0 0 0 {name=l19 lab=phi2}
N 1020 0 1050 0 {}
C {devices/lab_pin.sym} 1050 0 0 0 {name=l20 lab=vssa}
C {sky130_fd_pr/cap_mim_m3_1.sym} 1450 0 0 0 {name=Csi_p
model=cap_mim_m3_1
W=22.17
L=22.17
MF=1
spiceprefix=X}
N 1450 -30 1450 -50 {}
C {devices/lab_pin.sym} 1450 -50 0 0 {name=l21 lab=tpi_p}
N 1450 30 1450 50 {}
C {devices/lab_pin.sym} 1450 50 0 0 {name=l22 lab=bpi_p}
* p-side 1-bit DAC: reference mux (dp/dn) -> rsel_p, TG sample switch, Cs_ref
C {sky130_fd_pr/nfet_01v8.sym} -800 500 0 0 {name=Mra_p_n
L=0.15
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=nfet_01v8
spiceprefix=X}
N -780 470 -760 460 {}
C {devices/lab_pin.sym} -760 460 0 0 {name=l23 lab=vrefp}
N -780 530 -760 540 {}
C {devices/lab_pin.sym} -760 540 0 0 {name=l24 lab=rsel_p}
N -820 500 -840 500 {}
C {devices/lab_pin.sym} -840 500 0 0 {name=l25 lab=dn}
N -780 500 -750 500 {}
C {devices/lab_pin.sym} -750 500 0 0 {name=l26 lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} -600 500 0 0 {name=Mra_p_p
L=0.15
W=8
nf=1
mult=1
ad=2.32
as=2.32
pd=16.58
ps=16.58
nrd=0.03625
nrs=0.03625
sa=0
sb=0
sd=0
model=pfet_01v8
spiceprefix=X}
N -580 530 -560 540 {}
C {devices/lab_pin.sym} -560 540 0 0 {name=l27 lab=vrefp}
N -580 470 -560 460 {}
C {devices/lab_pin.sym} -560 460 0 0 {name=l28 lab=rsel_p}
N -620 500 -640 500 {}
C {devices/lab_pin.sym} -640 500 0 0 {name=l29 lab=dp}
N -580 500 -550 500 {}
C {devices/lab_pin.sym} -550 500 0 0 {name=l30 lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} -800 750 0 0 {name=Mrb_p_n
L=0.15
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=nfet_01v8
spiceprefix=X}
N -780 720 -760 710 {}
C {devices/lab_pin.sym} -760 710 0 0 {name=l31 lab=vrefn}
N -780 780 -760 790 {}
C {devices/lab_pin.sym} -760 790 0 0 {name=l32 lab=rsel_p}
N -820 750 -840 750 {}
C {devices/lab_pin.sym} -840 750 0 0 {name=l33 lab=dp}
N -780 750 -750 750 {}
C {devices/lab_pin.sym} -750 750 0 0 {name=l34 lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} -600 750 0 0 {name=Mrb_p_p
L=0.15
W=8
nf=1
mult=1
ad=2.32
as=2.32
pd=16.58
ps=16.58
nrd=0.03625
nrs=0.03625
sa=0
sb=0
sd=0
model=pfet_01v8
spiceprefix=X}
N -580 780 -560 790 {}
C {devices/lab_pin.sym} -560 790 0 0 {name=l35 lab=vrefn}
N -580 720 -560 710 {}
C {devices/lab_pin.sym} -560 710 0 0 {name=l36 lab=rsel_p}
N -620 750 -640 750 {}
C {devices/lab_pin.sym} -640 750 0 0 {name=l37 lab=dn}
N -580 750 -550 750 {}
C {devices/lab_pin.sym} -550 750 0 0 {name=l38 lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 0 500 0 0 {name=Sr_p_n
L=0.15
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=nfet_01v8
spiceprefix=X}
N 20 470 40 460 {}
C {devices/lab_pin.sym} 40 460 0 0 {name=l39 lab=rsel_p}
N 20 530 40 540 {}
C {devices/lab_pin.sym} 40 540 0 0 {name=l40 lab=bpr_p}
N -20 500 -40 500 {}
C {devices/lab_pin.sym} -40 500 0 0 {name=l41 lab=phi1}
N 20 500 50 500 {}
C {devices/lab_pin.sym} 50 500 0 0 {name=l42 lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 200 500 0 0 {name=Sr_p_p
L=0.15
W=8
nf=1
mult=1
ad=2.32
as=2.32
pd=16.58
ps=16.58
nrd=0.03625
nrs=0.03625
sa=0
sb=0
sd=0
model=pfet_01v8
spiceprefix=X}
N 220 530 240 540 {}
C {devices/lab_pin.sym} 240 540 0 0 {name=l43 lab=rsel_p}
N 220 470 240 460 {}
C {devices/lab_pin.sym} 240 460 0 0 {name=l44 lab=bpr_p}
N 180 500 160 500 {}
C {devices/lab_pin.sym} 160 500 0 0 {name=l45 lab=phi1b}
N 220 500 250 500 {}
C {devices/lab_pin.sym} 250 500 0 0 {name=l46 lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 650 500 0 0 {name=Sbr_p
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 670 470 690 460 {}
C {devices/lab_pin.sym} 690 460 0 0 {name=l47 lab=bpr_p}
N 670 530 690 540 {}
C {devices/lab_pin.sym} 690 540 0 0 {name=l48 lab=vcm}
N 630 500 610 500 {}
C {devices/lab_pin.sym} 610 500 0 0 {name=l49 lab=phi2}
N 670 500 700 500 {}
C {devices/lab_pin.sym} 700 500 0 0 {name=l50 lab=vssa}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 1100 500 0 0 {name=Scr_p
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 1120 470 1140 460 {}
C {devices/lab_pin.sym} 1140 460 0 0 {name=l51 lab=tpr_p}
N 1120 530 1140 540 {}
C {devices/lab_pin.sym} 1140 540 0 0 {name=l52 lab=vcm}
N 1080 500 1060 500 {}
C {devices/lab_pin.sym} 1060 500 0 0 {name=l53 lab=phi1e}
N 1120 500 1150 500 {}
C {devices/lab_pin.sym} 1150 500 0 0 {name=l54 lab=vssa}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 1550 500 0 0 {name=Str_p
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 1570 470 1590 460 {}
C {devices/lab_pin.sym} 1590 460 0 0 {name=l55 lab=tpr_p}
N 1570 530 1590 540 {}
C {devices/lab_pin.sym} 1590 540 0 0 {name=l56 lab=sump}
N 1530 500 1510 500 {}
C {devices/lab_pin.sym} 1510 500 0 0 {name=l57 lab=phi2}
N 1570 500 1600 500 {}
C {devices/lab_pin.sym} 1600 500 0 0 {name=l58 lab=vssa}
C {sky130_fd_pr/cap_mim_m3_1.sym} 2000 500 0 0 {name=Csr_p
model=cap_mim_m3_1
W=22.17
L=22.17
MF=1
spiceprefix=X}
N 2000 470 2000 450 {}
C {devices/lab_pin.sym} 2000 450 0 0 {name=l59 lab=tpr_p}
N 2000 530 2000 550 {}
C {devices/lab_pin.sym} 2000 550 0 0 {name=l60 lab=bpr_p}
* p-side integrating cap Ci between the summing node and the output
C {sky130_fd_pr/cap_mim_m3_1.sym} 2550 0 0 0 {name=Ci_p
model=cap_mim_m3_1
W=31.43
L=31.43
MF=1
spiceprefix=X}
N 2550 -30 2550 -50 {}
C {devices/lab_pin.sym} 2550 -50 0 0 {name=l61 lab=sump}
N 2550 30 2550 50 {}
C {devices/lab_pin.sym} 2550 50 0 0 {name=l62 lab=voutp}
* n-side input path: Cs_in, TG sample switch, bottom-plate and top-plate switches
C {sky130_fd_pr/nfet_01v8_lvt.sym} -800 1500 0 0 {name=Sin_n_n
L=0.15
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N -780 1470 -760 1460 {}
C {devices/lab_pin.sym} -760 1460 0 0 {name=l63 lab=vinn}
N -780 1530 -760 1540 {}
C {devices/lab_pin.sym} -760 1540 0 0 {name=l64 lab=bpi_n}
N -820 1500 -840 1500 {}
C {devices/lab_pin.sym} -840 1500 0 0 {name=l65 lab=phi1}
N -780 1500 -750 1500 {}
C {devices/lab_pin.sym} -750 1500 0 0 {name=l66 lab=vssa}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -600 1500 0 0 {name=Sin_n_p
L=0.35
W=8
nf=1
mult=1
ad=2.32
as=2.32
pd=16.58
ps=16.58
nrd=0.03625
nrs=0.03625
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N -580 1530 -560 1540 {}
C {devices/lab_pin.sym} -560 1540 0 0 {name=l67 lab=vinn}
N -580 1470 -560 1460 {}
C {devices/lab_pin.sym} -560 1460 0 0 {name=l68 lab=bpi_n}
N -620 1500 -640 1500 {}
C {devices/lab_pin.sym} -640 1500 0 0 {name=l69 lab=phi1b}
N -580 1500 -550 1500 {}
C {devices/lab_pin.sym} -550 1500 0 0 {name=l70 lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 100 1500 0 0 {name=Sbi_n
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 120 1470 140 1460 {}
C {devices/lab_pin.sym} 140 1460 0 0 {name=l71 lab=bpi_n}
N 120 1530 140 1540 {}
C {devices/lab_pin.sym} 140 1540 0 0 {name=l72 lab=vcm}
N 80 1500 60 1500 {}
C {devices/lab_pin.sym} 60 1500 0 0 {name=l73 lab=phi2}
N 120 1500 150 1500 {}
C {devices/lab_pin.sym} 150 1500 0 0 {name=l74 lab=vssa}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 550 1500 0 0 {name=Sci_n
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 570 1470 590 1460 {}
C {devices/lab_pin.sym} 590 1460 0 0 {name=l75 lab=tpi_n}
N 570 1530 590 1540 {}
C {devices/lab_pin.sym} 590 1540 0 0 {name=l76 lab=vcm}
N 530 1500 510 1500 {}
C {devices/lab_pin.sym} 510 1500 0 0 {name=l77 lab=phi1e}
N 570 1500 600 1500 {}
C {devices/lab_pin.sym} 600 1500 0 0 {name=l78 lab=vssa}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 1000 1500 0 0 {name=Sti_n
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 1020 1470 1040 1460 {}
C {devices/lab_pin.sym} 1040 1460 0 0 {name=l79 lab=tpi_n}
N 1020 1530 1040 1540 {}
C {devices/lab_pin.sym} 1040 1540 0 0 {name=l80 lab=sumn}
N 980 1500 960 1500 {}
C {devices/lab_pin.sym} 960 1500 0 0 {name=l81 lab=phi2}
N 1020 1500 1050 1500 {}
C {devices/lab_pin.sym} 1050 1500 0 0 {name=l82 lab=vssa}
C {sky130_fd_pr/cap_mim_m3_1.sym} 1450 1500 0 0 {name=Csi_n
model=cap_mim_m3_1
W=22.17
L=22.17
MF=1
spiceprefix=X}
N 1450 1470 1450 1450 {}
C {devices/lab_pin.sym} 1450 1450 0 0 {name=l83 lab=tpi_n}
N 1450 1530 1450 1550 {}
C {devices/lab_pin.sym} 1450 1550 0 0 {name=l84 lab=bpi_n}
* n-side 1-bit DAC: reference mux (dp/dn) -> rsel_n, TG sample switch, Cs_ref
C {sky130_fd_pr/nfet_01v8.sym} -800 2000 0 0 {name=Mra_n_n
L=0.15
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=nfet_01v8
spiceprefix=X}
N -780 1970 -760 1960 {}
C {devices/lab_pin.sym} -760 1960 0 0 {name=l85 lab=vrefn}
N -780 2030 -760 2040 {}
C {devices/lab_pin.sym} -760 2040 0 0 {name=l86 lab=rsel_n}
N -820 2000 -840 2000 {}
C {devices/lab_pin.sym} -840 2000 0 0 {name=l87 lab=dn}
N -780 2000 -750 2000 {}
C {devices/lab_pin.sym} -750 2000 0 0 {name=l88 lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} -600 2000 0 0 {name=Mra_n_p
L=0.15
W=8
nf=1
mult=1
ad=2.32
as=2.32
pd=16.58
ps=16.58
nrd=0.03625
nrs=0.03625
sa=0
sb=0
sd=0
model=pfet_01v8
spiceprefix=X}
N -580 2030 -560 2040 {}
C {devices/lab_pin.sym} -560 2040 0 0 {name=l89 lab=vrefn}
N -580 1970 -560 1960 {}
C {devices/lab_pin.sym} -560 1960 0 0 {name=l90 lab=rsel_n}
N -620 2000 -640 2000 {}
C {devices/lab_pin.sym} -640 2000 0 0 {name=l91 lab=dp}
N -580 2000 -550 2000 {}
C {devices/lab_pin.sym} -550 2000 0 0 {name=l92 lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} -800 2250 0 0 {name=Mrb_n_n
L=0.15
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=nfet_01v8
spiceprefix=X}
N -780 2220 -760 2210 {}
C {devices/lab_pin.sym} -760 2210 0 0 {name=l93 lab=vrefp}
N -780 2280 -760 2290 {}
C {devices/lab_pin.sym} -760 2290 0 0 {name=l94 lab=rsel_n}
N -820 2250 -840 2250 {}
C {devices/lab_pin.sym} -840 2250 0 0 {name=l95 lab=dp}
N -780 2250 -750 2250 {}
C {devices/lab_pin.sym} -750 2250 0 0 {name=l96 lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} -600 2250 0 0 {name=Mrb_n_p
L=0.15
W=8
nf=1
mult=1
ad=2.32
as=2.32
pd=16.58
ps=16.58
nrd=0.03625
nrs=0.03625
sa=0
sb=0
sd=0
model=pfet_01v8
spiceprefix=X}
N -580 2280 -560 2290 {}
C {devices/lab_pin.sym} -560 2290 0 0 {name=l97 lab=vrefp}
N -580 2220 -560 2210 {}
C {devices/lab_pin.sym} -560 2210 0 0 {name=l98 lab=rsel_n}
N -620 2250 -640 2250 {}
C {devices/lab_pin.sym} -640 2250 0 0 {name=l99 lab=dn}
N -580 2250 -550 2250 {}
C {devices/lab_pin.sym} -550 2250 0 0 {name=l100 lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 0 2000 0 0 {name=Sr_n_n
L=0.15
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=nfet_01v8
spiceprefix=X}
N 20 1970 40 1960 {}
C {devices/lab_pin.sym} 40 1960 0 0 {name=l101 lab=rsel_n}
N 20 2030 40 2040 {}
C {devices/lab_pin.sym} 40 2040 0 0 {name=l102 lab=bpr_n}
N -20 2000 -40 2000 {}
C {devices/lab_pin.sym} -40 2000 0 0 {name=l103 lab=phi1}
N 20 2000 50 2000 {}
C {devices/lab_pin.sym} 50 2000 0 0 {name=l104 lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 200 2000 0 0 {name=Sr_n_p
L=0.15
W=8
nf=1
mult=1
ad=2.32
as=2.32
pd=16.58
ps=16.58
nrd=0.03625
nrs=0.03625
sa=0
sb=0
sd=0
model=pfet_01v8
spiceprefix=X}
N 220 2030 240 2040 {}
C {devices/lab_pin.sym} 240 2040 0 0 {name=l105 lab=rsel_n}
N 220 1970 240 1960 {}
C {devices/lab_pin.sym} 240 1960 0 0 {name=l106 lab=bpr_n}
N 180 2000 160 2000 {}
C {devices/lab_pin.sym} 160 2000 0 0 {name=l107 lab=phi1b}
N 220 2000 250 2000 {}
C {devices/lab_pin.sym} 250 2000 0 0 {name=l108 lab=vdda}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 650 2000 0 0 {name=Sbr_n
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 670 1970 690 1960 {}
C {devices/lab_pin.sym} 690 1960 0 0 {name=l109 lab=bpr_n}
N 670 2030 690 2040 {}
C {devices/lab_pin.sym} 690 2040 0 0 {name=l110 lab=vcm}
N 630 2000 610 2000 {}
C {devices/lab_pin.sym} 610 2000 0 0 {name=l111 lab=phi2}
N 670 2000 700 2000 {}
C {devices/lab_pin.sym} 700 2000 0 0 {name=l112 lab=vssa}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 1100 2000 0 0 {name=Scr_n
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 1120 1970 1140 1960 {}
C {devices/lab_pin.sym} 1140 1960 0 0 {name=l113 lab=tpr_n}
N 1120 2030 1140 2040 {}
C {devices/lab_pin.sym} 1140 2040 0 0 {name=l114 lab=vcm}
N 1080 2000 1060 2000 {}
C {devices/lab_pin.sym} 1060 2000 0 0 {name=l115 lab=phi1e}
N 1120 2000 1150 2000 {}
C {devices/lab_pin.sym} 1150 2000 0 0 {name=l116 lab=vssa}
C {sky130_fd_pr/nfet_01v8_lvt.sym} 1550 2000 0 0 {name=Str_n
L=0.15
W=12
nf=1
mult=1
ad=3.48
as=3.48
pd=24.58
ps=24.58
nrd=0.02416667
nrs=0.02416667
sa=0
sb=0
sd=0
model=nfet_01v8_lvt
spiceprefix=X}
N 1570 1970 1590 1960 {}
C {devices/lab_pin.sym} 1590 1960 0 0 {name=l117 lab=tpr_n}
N 1570 2030 1590 2040 {}
C {devices/lab_pin.sym} 1590 2040 0 0 {name=l118 lab=sumn}
N 1530 2000 1510 2000 {}
C {devices/lab_pin.sym} 1510 2000 0 0 {name=l119 lab=phi2}
N 1570 2000 1600 2000 {}
C {devices/lab_pin.sym} 1600 2000 0 0 {name=l120 lab=vssa}
C {sky130_fd_pr/cap_mim_m3_1.sym} 2000 2000 0 0 {name=Csr_n
model=cap_mim_m3_1
W=22.17
L=22.17
MF=1
spiceprefix=X}
N 2000 1970 2000 1950 {}
C {devices/lab_pin.sym} 2000 1950 0 0 {name=l121 lab=tpr_n}
N 2000 2030 2000 2050 {}
C {devices/lab_pin.sym} 2000 2050 0 0 {name=l122 lab=bpr_n}
* n-side integrating cap Ci between the summing node and the output
C {sky130_fd_pr/cap_mim_m3_1.sym} 2550 1500 0 0 {name=Ci_n
model=cap_mim_m3_1
W=31.43
L=31.43
MF=1
spiceprefix=X}
N 2550 1470 2550 1450 {}
C {devices/lab_pin.sym} 2550 1450 0 0 {name=l123 lab=sumn}
N 2550 1530 2550 1550 {}
C {devices/lab_pin.sym} 2550 1550 0 0 {name=l124 lab=voutn}
C {ota/ota_chop.sym} 3600 700 0 0 {name=xota}
N 3750 590 3800 590 {}
C {devices/lab_pin.sym} 3800 590 0 0 {name=l_xota_0 lab=vdda}
N 3750 610 3800 610 {}
C {devices/lab_pin.sym} 3800 610 0 0 {name=l_xota_1 lab=vssa}
N 3750 630 3800 630 {}
C {devices/lab_pin.sym} 3800 630 0 0 {name=l_xota_2 lab=sumn}
N 3750 650 3800 650 {}
C {devices/lab_pin.sym} 3800 650 0 0 {name=l_xota_3 lab=sump}
N 3750 670 3800 670 {}
C {devices/lab_pin.sym} 3800 670 0 0 {name=l_xota_4 lab=voutp}
N 3750 690 3800 690 {}
C {devices/lab_pin.sym} 3800 690 0 0 {name=l_xota_5 lab=voutn}
N 3750 710 3800 710 {}
C {devices/lab_pin.sym} 3800 710 0 0 {name=l_xota_6 lab=vcm}
N 3750 730 3800 730 {}
C {devices/lab_pin.sym} 3800 730 0 0 {name=l_xota_7 lab=ibias}
N 3750 750 3800 750 {}
C {devices/lab_pin.sym} 3800 750 0 0 {name=l_xota_8 lab=phi1}
N 3750 770 3800 770 {}
C {devices/lab_pin.sym} 3800 770 0 0 {name=l_xota_9 lab=phi1b}
N 3750 790 3800 790 {}
C {devices/lab_pin.sym} 3800 790 0 0 {name=l_xota_10 lab=phi2}
N 3750 810 3800 810 {}
C {devices/lab_pin.sym} 3800 810 0 0 {name=l_xota_11 lab=phi2b}
* issue #92: low-Vth PMOS half of each phi2-gated vcm / summing-node switch.
* The NMOS half loses its overdrive at Vdda = 1.620 V -- its Vgs is
* Vdda - vcm = 0.72 V against a body-effected Vth of about 0.92 V, so it sits
* in subthreshold and the charge transfer collapses (sim/integrator-settling/
* diag-i92.json). The PMOS half is driven Vsg = vcm = 0.9 V against its gate at
* vssa, which does NOT shrink with Vdda, so it carries the transfer at the low
* rail; the low-Vth flavour is needed because the standard pfet is also
* subthreshold at 0.9 V (pfet_01v8_lvt has no model bin below L = 0.35 um).
* Sizes are per family, and small on purpose: the summing-node devices
* (Sti/Str) and the bottom-plate devices (Sbi/Sbr) add junction capacitance
* that lowers beta and costs more settling at 1.980 V than the Ron it buys.
* Sci/Scr carry a PMOS half (issue #147): the as-built NMOS alone collapses
* above vcm at the 1.620 V rail -- sim/integrator-ci/record-i106.json pins
* 78.9 mV of top-plate hold error at fs/1.620 V/-40 C, and
* sim/switch-probe/probe-i147.json measures the subthreshold Ron at 88 kohm
* by 0.95 V and open past 1.5 V. The half is the Sti-precedent
* pfet_01v8_lvt W 4/L 0.35 (probe-i147.json: ~2 kohm flat across the half
* the NMOS loses, ~nothing below vcm), gated on phi1eb, the local complement
* of phi1e, so the port list and design/clkgen stay unchanged. See SIZING.md.
C {sky130_fd_pr/pfet_01v8_lvt.sym} -800 2600 0 0 {name=Sbi_p_p
L=0.35
W=24
nf=1
mult=1
ad=6.96
as=6.96
pd=48.58
ps=48.58
nrd=0.012083333
nrs=0.012083333
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N -780 2570 -780 2560 {}
C {devices/lab_pin.sym} -780 2560 0 0 {name=l133 lab=vcm}
N -780 2630 -780 2640 {}
C {devices/lab_pin.sym} -780 2640 0 0 {name=l134 lab=bpi_p}
N -820 2600 -840 2600 {}
C {devices/lab_pin.sym} -840 2600 0 0 {name=l135 lab=phi2b}
N -780 2600 -750 2600 {}
C {devices/lab_pin.sym} -750 2600 0 0 {name=l136 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -350 2600 0 0 {name=Sbi_n_p
L=0.35
W=24
nf=1
mult=1
ad=6.96
as=6.96
pd=48.58
ps=48.58
nrd=0.012083333
nrs=0.012083333
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N -330 2570 -330 2560 {}
C {devices/lab_pin.sym} -330 2560 0 0 {name=l137 lab=vcm}
N -330 2630 -330 2640 {}
C {devices/lab_pin.sym} -330 2640 0 0 {name=l138 lab=bpi_n}
N -370 2600 -390 2600 {}
C {devices/lab_pin.sym} -390 2600 0 0 {name=l139 lab=phi2b}
N -330 2600 -300 2600 {}
C {devices/lab_pin.sym} -300 2600 0 0 {name=l140 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} 100 2600 0 0 {name=Sbr_p_p
L=0.35
W=24
nf=1
mult=1
ad=6.96
as=6.96
pd=48.58
ps=48.58
nrd=0.012083333
nrs=0.012083333
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N 120 2570 120 2560 {}
C {devices/lab_pin.sym} 120 2560 0 0 {name=l141 lab=vcm}
N 120 2630 120 2640 {}
C {devices/lab_pin.sym} 120 2640 0 0 {name=l142 lab=bpr_p}
N 80 2600 60 2600 {}
C {devices/lab_pin.sym} 60 2600 0 0 {name=l143 lab=phi2b}
N 120 2600 150 2600 {}
C {devices/lab_pin.sym} 150 2600 0 0 {name=l144 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} 550 2600 0 0 {name=Sbr_n_p
L=0.35
W=24
nf=1
mult=1
ad=6.96
as=6.96
pd=48.58
ps=48.58
nrd=0.012083333
nrs=0.012083333
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N 570 2570 570 2560 {}
C {devices/lab_pin.sym} 570 2560 0 0 {name=l145 lab=vcm}
N 570 2630 570 2640 {}
C {devices/lab_pin.sym} 570 2640 0 0 {name=l146 lab=bpr_n}
N 530 2600 510 2600 {}
C {devices/lab_pin.sym} 510 2600 0 0 {name=l147 lab=phi2b}
N 570 2600 600 2600 {}
C {devices/lab_pin.sym} 600 2600 0 0 {name=l148 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -800 3050 0 0 {name=Sti_p_p
L=0.35
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N -780 3020 -780 3010 {}
C {devices/lab_pin.sym} -780 3010 0 0 {name=l149 lab=sump}
N -780 3080 -780 3090 {}
C {devices/lab_pin.sym} -780 3090 0 0 {name=l150 lab=tpi_p}
N -820 3050 -840 3050 {}
C {devices/lab_pin.sym} -840 3050 0 0 {name=l151 lab=phi2b}
N -780 3050 -750 3050 {}
C {devices/lab_pin.sym} -750 3050 0 0 {name=l152 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -350 3050 0 0 {name=Sti_n_p
L=0.35
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N -330 3020 -330 3010 {}
C {devices/lab_pin.sym} -330 3010 0 0 {name=l153 lab=sumn}
N -330 3080 -330 3090 {}
C {devices/lab_pin.sym} -330 3090 0 0 {name=l154 lab=tpi_n}
N -370 3050 -390 3050 {}
C {devices/lab_pin.sym} -390 3050 0 0 {name=l155 lab=phi2b}
N -330 3050 -300 3050 {}
C {devices/lab_pin.sym} -300 3050 0 0 {name=l156 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} 100 3050 0 0 {name=Str_p_p
L=0.35
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N 120 3020 120 3010 {}
C {devices/lab_pin.sym} 120 3010 0 0 {name=l157 lab=sump}
N 120 3080 120 3090 {}
C {devices/lab_pin.sym} 120 3090 0 0 {name=l158 lab=tpr_p}
N 80 3050 60 3050 {}
C {devices/lab_pin.sym} 60 3050 0 0 {name=l159 lab=phi2b}
N 120 3050 150 3050 {}
C {devices/lab_pin.sym} 150 3050 0 0 {name=l160 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} 550 3050 0 0 {name=Str_n_p
L=0.35
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N 570 3020 570 3010 {}
C {devices/lab_pin.sym} 570 3010 0 0 {name=l161 lab=sumn}
N 570 3080 570 3090 {}
C {devices/lab_pin.sym} 570 3090 0 0 {name=l162 lab=tpr_n}
N 530 3050 510 3050 {}
C {devices/lab_pin.sym} 510 3050 0 0 {name=l163 lab=phi2b}
N 570 3050 600 3050 {}
C {devices/lab_pin.sym} 600 3050 0 0 {name=l164 lab=vdda}
* issue #92: local complement of phi2 for the PMOS halves above. Generated
* in-cell so the block's port list and design/clkgen are both unchanged.
C {sky130_fd_pr/nfet_01v8.sym} -800 3600 0 0 {name=Iphi2b_n
L=0.15
W=2
nf=1
mult=4
ad=0.58
as=0.58
pd=4.58
ps=4.58
nrd=0.145
nrs=0.145
sa=0
sb=0
sd=0
model=nfet_01v8
spiceprefix=X}
N -780 3570 -780 3560 {}
C {devices/lab_pin.sym} -780 3560 0 0 {name=l165 lab=phi2b}
N -780 3630 -780 3640 {}
C {devices/lab_pin.sym} -780 3640 0 0 {name=l166 lab=vssa}
N -820 3600 -840 3600 {}
C {devices/lab_pin.sym} -840 3600 0 0 {name=l167 lab=phi2}
N -780 3600 -750 3600 {}
C {devices/lab_pin.sym} -750 3600 0 0 {name=l168 lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} -350 3600 0 0 {name=Iphi2b_p
L=0.15
W=4
nf=1
mult=4
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8
spiceprefix=X}
N -330 3570 -330 3560 {}
C {devices/lab_pin.sym} -330 3560 0 0 {name=l169 lab=phi2b}
N -330 3630 -330 3640 {}
C {devices/lab_pin.sym} -330 3640 0 0 {name=l170 lab=vdda}
N -370 3600 -390 3600 {}
C {devices/lab_pin.sym} -390 3600 0 0 {name=l171 lab=phi2}
N -330 3600 -300 3600 {}
C {devices/lab_pin.sym} -300 3600 0 0 {name=l172 lab=vdda}
* issue #147: local complement of phi1e for the Sci/Scr PMOS halves below,
* by the same pattern as the phi2b pair above: generated in-cell so the
* block's port list and design/clkgen are both unchanged.
C {sky130_fd_pr/nfet_01v8.sym} -800 3900 0 0 {name=Iphi1eb_n
L=0.15
W=2
nf=1
mult=4
ad=0.58
as=0.58
pd=4.58
ps=4.58
nrd=0.145
nrs=0.145
sa=0
sb=0
sd=0
model=nfet_01v8
spiceprefix=X}
N -780 3870 -780 3860 {}
C {devices/lab_pin.sym} -780 3860 0 0 {name=l173 lab=phi1eb}
N -780 3930 -780 3940 {}
C {devices/lab_pin.sym} -780 3940 0 0 {name=l174 lab=vssa}
N -820 3900 -840 3900 {}
C {devices/lab_pin.sym} -840 3900 0 0 {name=l175 lab=phi1e}
N -780 3900 -750 3900 {}
C {devices/lab_pin.sym} -750 3900 0 0 {name=l176 lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} -350 3900 0 0 {name=Iphi1eb_p
L=0.15
W=4
nf=1
mult=4
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8
spiceprefix=X}
N -330 3870 -330 3860 {}
C {devices/lab_pin.sym} -330 3860 0 0 {name=l177 lab=phi1eb}
N -330 3930 -330 3940 {}
C {devices/lab_pin.sym} -330 3940 0 0 {name=l178 lab=vdda}
N -370 3900 -390 3900 {}
C {devices/lab_pin.sym} -390 3900 0 0 {name=l179 lab=phi1e}
N -330 3900 -300 3900 {}
C {devices/lab_pin.sym} -300 3900 0 0 {name=l180 lab=vdda}
* issue #147: the Sci/Scr PMOS halves, at the Sti-precedent size (W 4,
* L 0.35 pfet_01v8_lvt) that sim/switch-probe/probe-i147.json measured
* against the as-built NMOS-only switch. Source on vcm, drain on the top
* plate, gate on the local phi1eb, n-well at vdda -- the static rails the
* cell ties its other PMOS halves to.
C {sky130_fd_pr/pfet_01v8_lvt.sym} -800 4200 0 0 {name=Sci_p_p
L=0.35
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N -780 4170 -780 4160 {}
C {devices/lab_pin.sym} -780 4160 0 0 {name=l181 lab=vcm}
N -780 4230 -780 4240 {}
C {devices/lab_pin.sym} -780 4240 0 0 {name=l182 lab=tpi_p}
N -820 4200 -840 4200 {}
C {devices/lab_pin.sym} -840 4200 0 0 {name=l183 lab=phi1eb}
N -780 4200 -750 4200 {}
C {devices/lab_pin.sym} -750 4200 0 0 {name=l184 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} -350 4200 0 0 {name=Sci_n_p
L=0.35
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N -330 4170 -330 4160 {}
C {devices/lab_pin.sym} -330 4160 0 0 {name=l185 lab=vcm}
N -330 4230 -330 4240 {}
C {devices/lab_pin.sym} -330 4240 0 0 {name=l186 lab=tpi_n}
N -370 4200 -390 4200 {}
C {devices/lab_pin.sym} -390 4200 0 0 {name=l187 lab=phi1eb}
N -330 4200 -300 4200 {}
C {devices/lab_pin.sym} -300 4200 0 0 {name=l188 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} 100 4200 0 0 {name=Scr_p_p
L=0.35
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N 120 4170 120 4160 {}
C {devices/lab_pin.sym} 120 4160 0 0 {name=l189 lab=vcm}
N 120 4230 120 4240 {}
C {devices/lab_pin.sym} 120 4240 0 0 {name=l190 lab=tpr_p}
N 80 4200 60 4200 {}
C {devices/lab_pin.sym} 60 4200 0 0 {name=l191 lab=phi1eb}
N 120 4200 150 4200 {}
C {devices/lab_pin.sym} 150 4200 0 0 {name=l192 lab=vdda}
C {sky130_fd_pr/pfet_01v8_lvt.sym} 550 4200 0 0 {name=Scr_n_p
L=0.35
W=4
nf=1
mult=1
ad=1.16
as=1.16
pd=8.58
ps=8.58
nrd=0.0725
nrs=0.0725
sa=0
sb=0
sd=0
model=pfet_01v8_lvt
spiceprefix=X}
N 570 4170 570 4160 {}
C {devices/lab_pin.sym} 570 4160 0 0 {name=l193 lab=vcm}
N 570 4230 570 4240 {}
C {devices/lab_pin.sym} 570 4240 0 0 {name=l194 lab=tpr_n}
N 530 4200 510 4200 {}
C {devices/lab_pin.sym} 510 4200 0 0 {name=l195 lab=phi1eb}
N 570 4200 600 4200 {}
C {devices/lab_pin.sym} 600 4200 0 0 {name=l196 lab=vdda}
* Block pins. Order sets the .subckt terminal order.
C {devices/iopin.sym} -1400 -300 0 0 {name=p_vdda lab=vdda}
C {devices/iopin.sym} -1400 -200 0 0 {name=p_vssa lab=vssa}
C {devices/ipin.sym} -1400 -100 0 0 {name=p_vinp lab=vinp}
C {devices/ipin.sym} -1400 0 0 0 {name=p_vinn lab=vinn}
C {devices/opin.sym} -1400 100 0 0 {name=p_voutp lab=voutp}
C {devices/opin.sym} -1400 200 0 0 {name=p_voutn lab=voutn}
C {devices/ipin.sym} -1400 300 0 0 {name=p_vrefp lab=vrefp}
C {devices/ipin.sym} -1400 400 0 0 {name=p_vrefn lab=vrefn}
C {devices/ipin.sym} -1400 500 0 0 {name=p_vcm lab=vcm}
C {devices/ipin.sym} -1400 600 0 0 {name=p_ibias lab=ibias}
C {devices/ipin.sym} -1400 700 0 0 {name=p_phi1 lab=phi1}
C {devices/ipin.sym} -1400 800 0 0 {name=p_phi1b lab=phi1b}
C {devices/ipin.sym} -1400 900 0 0 {name=p_phi1e lab=phi1e}
C {devices/ipin.sym} -1400 1000 0 0 {name=p_phi2 lab=phi2}
C {devices/ipin.sym} -1400 1100 0 0 {name=p_dp lab=dp}
C {devices/ipin.sym} -1400 1200 0 0 {name=p_dn lab=dn}
