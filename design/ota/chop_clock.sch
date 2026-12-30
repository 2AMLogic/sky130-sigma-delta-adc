v {xschem version=3.4.7 file_version=1.2}
G {}
K {}
V {}
S {}
E {}
T {Half-rate commutator | sample the complement in phi2, transfer in phi1} 0 -210 0 0 0.45 0.45 {}
T {Master latch} 0 -110 0 0 0.45 0.45 {}
C {sky130_fd_pr/pfet_01v8.sym} 0 0 0 0 {name=MIP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 20 -30 70 -50 {}
C {devices/lab_pin.sym} 70 -50 0 0 {name=l_MIP_hi lab=qb}
N 20 30 70 50 {}
C {devices/lab_pin.sym} 70 50 0 0 {name=l_MIP_lo lab=mh}
N -20 0 -65 0 {}
C {devices/lab_pin.sym} -65 0 0 0 {name=l_MIP_gate lab=phi2b}
N 20 0 75 0 {}
C {devices/lab_pin.sym} 75 0 0 0 {name=l_MIP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 0 160 0 0 {name=MIN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 20 130 70 110 {}
C {devices/lab_pin.sym} 70 110 0 0 {name=l_MIN_hi lab=mh}
N 20 190 70 210 {}
C {devices/lab_pin.sym} 70 210 0 0 {name=l_MIN_lo lab=qb}
N -20 160 -65 160 {}
C {devices/lab_pin.sym} -65 160 0 0 {name=l_MIN_gate lab=phi2}
N 20 160 75 160 {}
C {devices/lab_pin.sym} 75 160 0 0 {name=l_MIN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 340 0 0 0 {name=MAP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 360 -30 410 -50 {}
C {devices/lab_pin.sym} 410 -50 0 0 {name=l_MAP_hi lab=vdda}
N 360 30 410 50 {}
C {devices/lab_pin.sym} 410 50 0 0 {name=l_MAP_lo lab=mb}
N 320 0 275 0 {}
C {devices/lab_pin.sym} 275 0 0 0 {name=l_MAP_gate lab=mh}
N 360 0 415 0 {}
C {devices/lab_pin.sym} 415 0 0 0 {name=l_MAP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 340 160 0 0 {name=MAN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 360 130 410 110 {}
C {devices/lab_pin.sym} 410 110 0 0 {name=l_MAN_hi lab=mb}
N 360 190 410 210 {}
C {devices/lab_pin.sym} 410 210 0 0 {name=l_MAN_lo lab=vssa}
N 320 160 275 160 {}
C {devices/lab_pin.sym} 275 160 0 0 {name=l_MAN_gate lab=mh}
N 360 160 415 160 {}
C {devices/lab_pin.sym} 415 160 0 0 {name=l_MAN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 680 0 0 0 {name=MBP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 700 -30 750 -50 {}
C {devices/lab_pin.sym} 750 -50 0 0 {name=l_MBP_hi lab=vdda}
N 700 30 750 50 {}
C {devices/lab_pin.sym} 750 50 0 0 {name=l_MBP_lo lab=m}
N 660 0 615 0 {}
C {devices/lab_pin.sym} 615 0 0 0 {name=l_MBP_gate lab=mb}
N 700 0 755 0 {}
C {devices/lab_pin.sym} 755 0 0 0 {name=l_MBP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 680 160 0 0 {name=MBN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 700 130 750 110 {}
C {devices/lab_pin.sym} 750 110 0 0 {name=l_MBN_hi lab=m}
N 700 190 750 210 {}
C {devices/lab_pin.sym} 750 210 0 0 {name=l_MBN_lo lab=vssa}
N 660 160 615 160 {}
C {devices/lab_pin.sym} 615 160 0 0 {name=l_MBN_gate lab=mb}
N 700 160 755 160 {}
C {devices/lab_pin.sym} 755 160 0 0 {name=l_MBN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 1020 0 0 0 {name=MFP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 1040 -30 1090 -50 {}
C {devices/lab_pin.sym} 1090 -50 0 0 {name=l_MFP_hi lab=m}
N 1040 30 1090 50 {}
C {devices/lab_pin.sym} 1090 50 0 0 {name=l_MFP_lo lab=mh}
N 1000 0 955 0 {}
C {devices/lab_pin.sym} 955 0 0 0 {name=l_MFP_gate lab=phi1b}
N 1040 0 1095 0 {}
C {devices/lab_pin.sym} 1095 0 0 0 {name=l_MFP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 1020 160 0 0 {name=MFN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 1040 130 1090 110 {}
C {devices/lab_pin.sym} 1090 110 0 0 {name=l_MFN_hi lab=mh}
N 1040 190 1090 210 {}
C {devices/lab_pin.sym} 1090 210 0 0 {name=l_MFN_lo lab=m}
N 1000 160 955 160 {}
C {devices/lab_pin.sym} 955 160 0 0 {name=l_MFN_gate lab=phi1}
N 1040 160 1095 160 {}
C {devices/lab_pin.sym} 1095 160 0 0 {name=l_MFN_body lab=vssa}
T {Isolated slave drive} 1360 -110 0 0 0.45 0.45 {}
C {sky130_fd_pr/pfet_01v8.sym} 1360 0 0 0 {name=MDP L=0.15 W=4 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 1380 -30 1430 -50 {}
C {devices/lab_pin.sym} 1430 -50 0 0 {name=l_MDP_hi lab=vdda}
N 1380 30 1430 50 {}
C {devices/lab_pin.sym} 1430 50 0 0 {name=l_MDP_lo lab=mdrive}
N 1340 0 1295 0 {}
C {devices/lab_pin.sym} 1295 0 0 0 {name=l_MDP_gate lab=mb}
N 1380 0 1435 0 {}
C {devices/lab_pin.sym} 1435 0 0 0 {name=l_MDP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 1360 160 0 0 {name=MDN L=0.15 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 1380 130 1430 110 {}
C {devices/lab_pin.sym} 1430 110 0 0 {name=l_MDN_hi lab=mdrive}
N 1380 190 1430 210 {}
C {devices/lab_pin.sym} 1430 210 0 0 {name=l_MDN_lo lab=vssa}
N 1340 160 1295 160 {}
C {devices/lab_pin.sym} 1295 160 0 0 {name=l_MDN_gate lab=mb}
N 1380 160 1435 160 {}
C {devices/lab_pin.sym} 1435 160 0 0 {name=l_MDN_body lab=vssa}
T {Slave latch} 0 350 0 0 0.45 0.45 {}
C {sky130_fd_pr/pfet_01v8.sym} 0 470 0 0 {name=SIP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 20 440 70 420 {}
C {devices/lab_pin.sym} 70 420 0 0 {name=l_SIP_hi lab=mdrive}
N 20 500 70 520 {}
C {devices/lab_pin.sym} 70 520 0 0 {name=l_SIP_lo lab=sh}
N -20 470 -65 470 {}
C {devices/lab_pin.sym} -65 470 0 0 {name=l_SIP_gate lab=phi1_lateb}
N 20 470 75 470 {}
C {devices/lab_pin.sym} 75 470 0 0 {name=l_SIP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 0 630 0 0 {name=SIN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 20 600 70 580 {}
C {devices/lab_pin.sym} 70 580 0 0 {name=l_SIN_hi lab=sh}
N 20 660 70 680 {}
C {devices/lab_pin.sym} 70 680 0 0 {name=l_SIN_lo lab=mdrive}
N -20 630 -65 630 {}
C {devices/lab_pin.sym} -65 630 0 0 {name=l_SIN_gate lab=phi1_late}
N 20 630 75 630 {}
C {devices/lab_pin.sym} 75 630 0 0 {name=l_SIN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 340 470 0 0 {name=SAP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 360 440 410 420 {}
C {devices/lab_pin.sym} 410 420 0 0 {name=l_SAP_hi lab=vdda}
N 360 500 410 520 {}
C {devices/lab_pin.sym} 410 520 0 0 {name=l_SAP_lo lab=qb}
N 320 470 275 470 {}
C {devices/lab_pin.sym} 275 470 0 0 {name=l_SAP_gate lab=sh}
N 360 470 415 470 {}
C {devices/lab_pin.sym} 415 470 0 0 {name=l_SAP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 340 630 0 0 {name=SAN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 360 600 410 580 {}
C {devices/lab_pin.sym} 410 580 0 0 {name=l_SAN_hi lab=qb}
N 360 660 410 680 {}
C {devices/lab_pin.sym} 410 680 0 0 {name=l_SAN_lo lab=vssa}
N 320 630 275 630 {}
C {devices/lab_pin.sym} 275 630 0 0 {name=l_SAN_gate lab=sh}
N 360 630 415 630 {}
C {devices/lab_pin.sym} 415 630 0 0 {name=l_SAN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 680 470 0 0 {name=SBP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 700 440 750 420 {}
C {devices/lab_pin.sym} 750 420 0 0 {name=l_SBP_hi lab=vdda}
N 700 500 750 520 {}
C {devices/lab_pin.sym} 750 520 0 0 {name=l_SBP_lo lab=q}
N 660 470 615 470 {}
C {devices/lab_pin.sym} 615 470 0 0 {name=l_SBP_gate lab=qb}
N 700 470 755 470 {}
C {devices/lab_pin.sym} 755 470 0 0 {name=l_SBP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 680 630 0 0 {name=SBN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 700 600 750 580 {}
C {devices/lab_pin.sym} 750 580 0 0 {name=l_SBN_hi lab=q}
N 700 660 750 680 {}
C {devices/lab_pin.sym} 750 680 0 0 {name=l_SBN_lo lab=vssa}
N 660 630 615 630 {}
C {devices/lab_pin.sym} 615 630 0 0 {name=l_SBN_gate lab=qb}
N 700 630 755 630 {}
C {devices/lab_pin.sym} 755 630 0 0 {name=l_SBN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 1020 470 0 0 {name=SFP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 1040 440 1090 420 {}
C {devices/lab_pin.sym} 1090 420 0 0 {name=l_SFP_hi lab=q}
N 1040 500 1090 520 {}
C {devices/lab_pin.sym} 1090 520 0 0 {name=l_SFP_lo lab=sh}
N 1000 470 955 470 {}
C {devices/lab_pin.sym} 955 470 0 0 {name=l_SFP_gate lab=phi2b}
N 1040 470 1095 470 {}
C {devices/lab_pin.sym} 1095 470 0 0 {name=l_SFP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 1020 630 0 0 {name=SFN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 1040 600 1090 580 {}
C {devices/lab_pin.sym} 1090 580 0 0 {name=l_SFN_hi lab=sh}
N 1040 660 1090 680 {}
C {devices/lab_pin.sym} 1090 680 0 0 {name=l_SFN_lo lab=q}
N 1000 630 955 630 {}
C {devices/lab_pin.sym} 955 630 0 0 {name=l_SFN_gate lab=phi2}
N 1040 630 1095 630 {}
C {devices/lab_pin.sym} 1095 630 0 0 {name=l_SFN_body lab=vssa}
T {Mutual exclusion; each path waits for the other pass gates to turn off} 0 830 0 0 0.45 0.45 {}
C {sky130_fd_pr/pfet_01v8.sym} 0 950 0 0 {name=POSPA L=0.15 W=8 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 20 920 70 900 {}
C {devices/lab_pin.sym} 70 900 0 0 {name=l_POSPA_hi lab=vdda}
N 20 980 70 1000 {}
C {devices/lab_pin.sym} 70 1000 0 0 {name=l_POSPA_lo lab=POS_mid}
N -20 950 -65 950 {}
C {devices/lab_pin.sym} -65 950 0 0 {name=l_POSPA_gate lab=qb}
N 20 950 75 950 {}
C {devices/lab_pin.sym} 75 950 0 0 {name=l_POSPA_body lab=vdda}
C {sky130_fd_pr/pfet_01v8.sym} 320 950 0 0 {name=POSPB L=0.15 W=8 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 340 920 390 900 {}
C {devices/lab_pin.sym} 390 900 0 0 {name=l_POSPB_hi lab=POS_mid}
N 340 980 390 1000 {}
C {devices/lab_pin.sym} 390 1000 0 0 {name=l_POSPB_lo lab=pos}
N 300 950 255 950 {}
C {devices/lab_pin.sym} 255 950 0 0 {name=l_POSPB_gate lab=neg_off_delay}
N 340 950 395 950 {}
C {devices/lab_pin.sym} 395 950 0 0 {name=l_POSPB_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 0 1110 0 0 {name=POSNA L=0.15 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 20 1080 70 1060 {}
C {devices/lab_pin.sym} 70 1060 0 0 {name=l_POSNA_hi lab=pos}
N 20 1140 70 1160 {}
C {devices/lab_pin.sym} 70 1160 0 0 {name=l_POSNA_lo lab=vssa}
N -20 1110 -65 1110 {}
C {devices/lab_pin.sym} -65 1110 0 0 {name=l_POSNA_gate lab=qb}
N 20 1110 75 1110 {}
C {devices/lab_pin.sym} 75 1110 0 0 {name=l_POSNA_body lab=vssa}
C {sky130_fd_pr/nfet_01v8.sym} 320 1110 0 0 {name=POSNB L=0.15 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 340 1080 390 1060 {}
C {devices/lab_pin.sym} 390 1060 0 0 {name=l_POSNB_hi lab=pos}
N 340 1140 390 1160 {}
C {devices/lab_pin.sym} 390 1160 0 0 {name=l_POSNB_lo lab=vssa}
N 300 1110 255 1110 {}
C {devices/lab_pin.sym} 255 1110 0 0 {name=l_POSNB_gate lab=neg_off_delay}
N 340 1110 395 1110 {}
C {devices/lab_pin.sym} 395 1110 0 0 {name=l_POSNB_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 680 950 0 0 {name=POSBP L=0.15 W=8 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 700 920 750 900 {}
C {devices/lab_pin.sym} 750 900 0 0 {name=l_POSBP_hi lab=vdda}
N 700 980 750 1000 {}
C {devices/lab_pin.sym} 750 1000 0 0 {name=l_POSBP_lo lab=posb}
N 660 950 615 950 {}
C {devices/lab_pin.sym} 615 950 0 0 {name=l_POSBP_gate lab=pos}
N 700 950 755 950 {}
C {devices/lab_pin.sym} 755 950 0 0 {name=l_POSBP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 680 1110 0 0 {name=POSBN L=0.15 W=4 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 700 1080 750 1060 {}
C {devices/lab_pin.sym} 750 1060 0 0 {name=l_POSBN_hi lab=posb}
N 700 1140 750 1160 {}
C {devices/lab_pin.sym} 750 1160 0 0 {name=l_POSBN_lo lab=vssa}
N 660 1110 615 1110 {}
C {devices/lab_pin.sym} 615 1110 0 0 {name=l_POSBN_gate lab=pos}
N 700 1110 755 1110 {}
C {devices/lab_pin.sym} 755 1110 0 0 {name=l_POSBN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 1020 950 0 0 {name=POSDP L=0.15 W=4 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 1040 920 1090 900 {}
C {devices/lab_pin.sym} 1090 900 0 0 {name=l_POSDP_hi lab=vdda}
N 1040 980 1090 1000 {}
C {devices/lab_pin.sym} 1090 1000 0 0 {name=l_POSDP_lo lab=pos_off_delay}
N 1000 950 955 950 {}
C {devices/lab_pin.sym} 955 950 0 0 {name=l_POSDP_gate lab=posb}
N 1040 950 1095 950 {}
C {devices/lab_pin.sym} 1095 950 0 0 {name=l_POSDP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 1020 1110 0 0 {name=POSDN L=0.15 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 1040 1080 1090 1060 {}
C {devices/lab_pin.sym} 1090 1060 0 0 {name=l_POSDN_hi lab=pos_off_delay}
N 1040 1140 1090 1160 {}
C {devices/lab_pin.sym} 1090 1160 0 0 {name=l_POSDN_lo lab=vssa}
N 1000 1110 955 1110 {}
C {devices/lab_pin.sym} 955 1110 0 0 {name=l_POSDN_gate lab=posb}
N 1040 1110 1095 1110 {}
C {devices/lab_pin.sym} 1095 1110 0 0 {name=l_POSDN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 0 1400 0 0 {name=NEGPA L=0.15 W=8 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 20 1370 70 1350 {}
C {devices/lab_pin.sym} 70 1350 0 0 {name=l_NEGPA_hi lab=vdda}
N 20 1430 70 1450 {}
C {devices/lab_pin.sym} 70 1450 0 0 {name=l_NEGPA_lo lab=NEG_mid}
N -20 1400 -65 1400 {}
C {devices/lab_pin.sym} -65 1400 0 0 {name=l_NEGPA_gate lab=q}
N 20 1400 75 1400 {}
C {devices/lab_pin.sym} 75 1400 0 0 {name=l_NEGPA_body lab=vdda}
C {sky130_fd_pr/pfet_01v8.sym} 320 1400 0 0 {name=NEGPB L=0.15 W=8 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 340 1370 390 1350 {}
C {devices/lab_pin.sym} 390 1350 0 0 {name=l_NEGPB_hi lab=NEG_mid}
N 340 1430 390 1450 {}
C {devices/lab_pin.sym} 390 1450 0 0 {name=l_NEGPB_lo lab=neg}
N 300 1400 255 1400 {}
C {devices/lab_pin.sym} 255 1400 0 0 {name=l_NEGPB_gate lab=pos_off_delay}
N 340 1400 395 1400 {}
C {devices/lab_pin.sym} 395 1400 0 0 {name=l_NEGPB_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 0 1560 0 0 {name=NEGNA L=0.15 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 20 1530 70 1510 {}
C {devices/lab_pin.sym} 70 1510 0 0 {name=l_NEGNA_hi lab=neg}
N 20 1590 70 1610 {}
C {devices/lab_pin.sym} 70 1610 0 0 {name=l_NEGNA_lo lab=vssa}
N -20 1560 -65 1560 {}
C {devices/lab_pin.sym} -65 1560 0 0 {name=l_NEGNA_gate lab=q}
N 20 1560 75 1560 {}
C {devices/lab_pin.sym} 75 1560 0 0 {name=l_NEGNA_body lab=vssa}
C {sky130_fd_pr/nfet_01v8.sym} 320 1560 0 0 {name=NEGNB L=0.15 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 340 1530 390 1510 {}
C {devices/lab_pin.sym} 390 1510 0 0 {name=l_NEGNB_hi lab=neg}
N 340 1590 390 1610 {}
C {devices/lab_pin.sym} 390 1610 0 0 {name=l_NEGNB_lo lab=vssa}
N 300 1560 255 1560 {}
C {devices/lab_pin.sym} 255 1560 0 0 {name=l_NEGNB_gate lab=pos_off_delay}
N 340 1560 395 1560 {}
C {devices/lab_pin.sym} 395 1560 0 0 {name=l_NEGNB_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 680 1400 0 0 {name=NEGBP L=0.15 W=8 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 700 1370 750 1350 {}
C {devices/lab_pin.sym} 750 1350 0 0 {name=l_NEGBP_hi lab=vdda}
N 700 1430 750 1450 {}
C {devices/lab_pin.sym} 750 1450 0 0 {name=l_NEGBP_lo lab=negb}
N 660 1400 615 1400 {}
C {devices/lab_pin.sym} 615 1400 0 0 {name=l_NEGBP_gate lab=neg}
N 700 1400 755 1400 {}
C {devices/lab_pin.sym} 755 1400 0 0 {name=l_NEGBP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 680 1560 0 0 {name=NEGBN L=0.15 W=4 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 700 1530 750 1510 {}
C {devices/lab_pin.sym} 750 1510 0 0 {name=l_NEGBN_hi lab=negb}
N 700 1590 750 1610 {}
C {devices/lab_pin.sym} 750 1610 0 0 {name=l_NEGBN_lo lab=vssa}
N 660 1560 615 1560 {}
C {devices/lab_pin.sym} 615 1560 0 0 {name=l_NEGBN_gate lab=neg}
N 700 1560 755 1560 {}
C {devices/lab_pin.sym} 755 1560 0 0 {name=l_NEGBN_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 1020 1400 0 0 {name=NEGDP L=0.15 W=4 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 1040 1370 1090 1350 {}
C {devices/lab_pin.sym} 1090 1350 0 0 {name=l_NEGDP_hi lab=vdda}
N 1040 1430 1090 1450 {}
C {devices/lab_pin.sym} 1090 1450 0 0 {name=l_NEGDP_lo lab=neg_off_delay}
N 1000 1400 955 1400 {}
C {devices/lab_pin.sym} 955 1400 0 0 {name=l_NEGDP_gate lab=negb}
N 1040 1400 1095 1400 {}
C {devices/lab_pin.sym} 1095 1400 0 0 {name=l_NEGDP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 1020 1560 0 0 {name=NEGDN L=0.15 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 1040 1530 1090 1510 {}
C {devices/lab_pin.sym} 1090 1510 0 0 {name=l_NEGDN_hi lab=neg_off_delay}
N 1040 1590 1090 1610 {}
C {devices/lab_pin.sym} 1090 1610 0 0 {name=l_NEGDN_lo lab=vssa}
N 1000 1560 955 1560 {}
C {devices/lab_pin.sym} 955 1560 0 0 {name=l_NEGDN_gate lab=negb}
N 1040 1560 1095 1560 {}
C {devices/lab_pin.sym} 1095 1560 0 0 {name=l_NEGDN_body lab=vssa}
T {Delay the polarity transition until stage 2 has acquired its input} 0 1800 0 0 0.45 0.45 {}
C {sky130_fd_pr/pfet_01v8.sym} 0 1950 0 0 {name=Reset L=0.15 W=3 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 20 1920 70 1900 {}
C {devices/lab_pin.sym} 70 1900 0 0 {name=l_Reset_hi lab=vdda}
N 20 1980 70 2000 {}
C {devices/lab_pin.sym} 70 2000 0 0 {name=l_Reset_lo lab=delb}
N -20 1950 -65 1950 {}
C {devices/lab_pin.sym} -65 1950 0 0 {name=l_Reset_gate lab=phi1}
N 20 1950 75 1950 {}
C {devices/lab_pin.sym} 75 1950 0 0 {name=l_Reset_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 0 2110 0 0 {name=Enable L=0.15 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 20 2080 70 2060 {}
C {devices/lab_pin.sym} 70 2060 0 0 {name=l_Enable_hi lab=delb}
N 20 2140 70 2160 {}
C {devices/lab_pin.sym} 70 2160 0 0 {name=l_Enable_lo lab=del_sink}
N -20 2110 -65 2110 {}
C {devices/lab_pin.sym} -65 2110 0 0 {name=l_Enable_gate lab=phi1}
N 20 2110 75 2110 {}
C {devices/lab_pin.sym} 75 2110 0 0 {name=l_Enable_body lab=vssa}
C {sky130_fd_pr/nfet_01v8.sym} 0 2270 0 0 {name=DelayBias L=0.5 W=2 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 20 2240 70 2220 {}
C {devices/lab_pin.sym} 70 2220 0 0 {name=l_DelayBias_hi lab=del_sink}
N 20 2300 70 2320 {}
C {devices/lab_pin.sym} 70 2320 0 0 {name=l_DelayBias_lo lab=vssa}
N -20 2270 -65 2270 {}
C {devices/lab_pin.sym} -65 2270 0 0 {name=l_DelayBias_gate lab=ibias}
N 20 2270 75 2270 {}
C {devices/lab_pin.sym} 75 2270 0 0 {name=l_DelayBias_body lab=vssa}
C {sky130_fd_pr/cap_mim_m3_1.sym} 320 2010 0 0 {name=Delay W=10.8 L=10.8 MF=1 spiceprefix=X}
C {devices/lab_pin.sym} 320 1980 0 0 {name=l_delaycap_a lab=delb}
C {devices/lab_pin.sym} 320 2040 0 0 {name=l_delaycap_b lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 680 1950 0 0 {name=ReadyPA L=0.15 W=4 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 700 1920 750 1900 {}
C {devices/lab_pin.sym} 750 1900 0 0 {name=l_ReadyPA_hi lab=vdda}
N 700 1980 750 2000 {}
C {devices/lab_pin.sym} 750 2000 0 0 {name=l_ReadyPA_lo lab=Ready_mid}
N 660 1950 615 1950 {}
C {devices/lab_pin.sym} 615 1950 0 0 {name=l_ReadyPA_gate lab=phi1b}
N 700 1950 755 1950 {}
C {devices/lab_pin.sym} 755 1950 0 0 {name=l_ReadyPA_body lab=vdda}
C {sky130_fd_pr/pfet_01v8.sym} 1000 1950 0 0 {name=ReadyPB L=0.15 W=4 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 1020 1920 1070 1900 {}
C {devices/lab_pin.sym} 1070 1900 0 0 {name=l_ReadyPB_hi lab=Ready_mid}
N 1020 1980 1070 2000 {}
C {devices/lab_pin.sym} 1070 2000 0 0 {name=l_ReadyPB_lo lab=phi1_late}
N 980 1950 935 1950 {}
C {devices/lab_pin.sym} 935 1950 0 0 {name=l_ReadyPB_gate lab=delb}
N 1020 1950 1075 1950 {}
C {devices/lab_pin.sym} 1075 1950 0 0 {name=l_ReadyPB_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 680 2110 0 0 {name=ReadyNA L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 700 2080 750 2060 {}
C {devices/lab_pin.sym} 750 2060 0 0 {name=l_ReadyNA_hi lab=phi1_late}
N 700 2140 750 2160 {}
C {devices/lab_pin.sym} 750 2160 0 0 {name=l_ReadyNA_lo lab=vssa}
N 660 2110 615 2110 {}
C {devices/lab_pin.sym} 615 2110 0 0 {name=l_ReadyNA_gate lab=phi1b}
N 700 2110 755 2110 {}
C {devices/lab_pin.sym} 755 2110 0 0 {name=l_ReadyNA_body lab=vssa}
C {sky130_fd_pr/nfet_01v8.sym} 1000 2110 0 0 {name=ReadyNB L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 1020 2080 1070 2060 {}
C {devices/lab_pin.sym} 1070 2060 0 0 {name=l_ReadyNB_hi lab=phi1_late}
N 1020 2140 1070 2160 {}
C {devices/lab_pin.sym} 1070 2160 0 0 {name=l_ReadyNB_lo lab=vssa}
N 980 2110 935 2110 {}
C {devices/lab_pin.sym} 935 2110 0 0 {name=l_ReadyNB_gate lab=delb}
N 1020 2110 1075 2110 {}
C {devices/lab_pin.sym} 1075 2110 0 0 {name=l_ReadyNB_body lab=vssa}
C {sky130_fd_pr/pfet_01v8.sym} 1350 1950 0 0 {name=ReadyBP L=0.15 W=2 nf=1 mult=1 model=pfet_01v8 spiceprefix=X}
N 1370 1920 1420 1900 {}
C {devices/lab_pin.sym} 1420 1900 0 0 {name=l_ReadyBP_hi lab=vdda}
N 1370 1980 1420 2000 {}
C {devices/lab_pin.sym} 1420 2000 0 0 {name=l_ReadyBP_lo lab=phi1_lateb}
N 1330 1950 1285 1950 {}
C {devices/lab_pin.sym} 1285 1950 0 0 {name=l_ReadyBP_gate lab=phi1_late}
N 1370 1950 1425 1950 {}
C {devices/lab_pin.sym} 1425 1950 0 0 {name=l_ReadyBP_body lab=vdda}
C {sky130_fd_pr/nfet_01v8.sym} 1350 2110 0 0 {name=ReadyBN L=0.15 W=1 nf=1 mult=1 model=nfet_01v8 spiceprefix=X}
N 1370 2080 1420 2060 {}
C {devices/lab_pin.sym} 1420 2060 0 0 {name=l_ReadyBN_hi lab=phi1_lateb}
N 1370 2140 1420 2160 {}
C {devices/lab_pin.sym} 1420 2160 0 0 {name=l_ReadyBN_lo lab=vssa}
N 1330 2110 1285 2110 {}
C {devices/lab_pin.sym} 1285 2110 0 0 {name=l_ReadyBN_gate lab=phi1_late}
N 1370 2110 1425 2110 {}
C {devices/lab_pin.sym} 1425 2110 0 0 {name=l_ReadyBN_body lab=vssa}
C {devices/iopin.sym} -580 0 0 0 {name=p_vdda lab=vdda}
C {devices/iopin.sym} -580 80 0 0 {name=p_vssa lab=vssa}
C {devices/ipin.sym} -580 160 0 0 {name=p_phi1 lab=phi1}
C {devices/ipin.sym} -580 240 0 0 {name=p_phi1b lab=phi1b}
C {devices/ipin.sym} -580 320 0 0 {name=p_phi2 lab=phi2}
C {devices/ipin.sym} -580 400 0 0 {name=p_phi2b lab=phi2b}
C {devices/ipin.sym} -580 480 0 0 {name=p_ibias lab=ibias}
C {devices/opin.sym} -580 560 0 0 {name=p_pos lab=pos}
C {devices/opin.sym} -580 640 0 0 {name=p_posb lab=posb}
C {devices/opin.sym} -580 720 0 0 {name=p_neg lab=neg}
C {devices/opin.sym} -580 800 0 0 {name=p_negb lab=negb}
