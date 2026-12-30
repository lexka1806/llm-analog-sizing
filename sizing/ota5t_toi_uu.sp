* OTA 5 transistor SKY130 - mạch mẫu cho bộ tối ưu
* Tham số: {corner} {Win} {Lin} {Wload} {Lload} {Wbias} {Wtail} {Ibias}
* W, L tính bằng µm; Ibias tính bằng µA
* Dòng đuôi = Ibias * Wtail / Wbias (gương dòng), nên bộ tối ưu tự chọn được tỉ lệ gương.
.include {SKY130_GON}/{corner}.spice
.param vdd=1.8 vcm=0.9

Vdd vdd 0 {vdd}
Vcm cm 0 {vcm}
Vin inp cm dc 0 ac 0.5
Ein inn cm inp cm -1
Ib vdd nb {Ibias}u

* gương dòng đuôi
XMb nb nb 0 0 sky130_fd_pr__nfet_01v8 W={Wbias} L=1
XMt tail nb 0 0 sky130_fd_pr__nfet_01v8 W={Wtail} L=1
* cặp vi sai
XM1 x inp tail 0 sky130_fd_pr__nfet_01v8 W={Win} L={Lin}
XM2 out inn tail 0 sky130_fd_pr__nfet_01v8 W={Win} L={Lin}
* tải gương PMOS
XM3 x x vdd vdd sky130_fd_pr__pfet_01v8 W={Wload} L={Lload}
XM4 out x vdd vdd sky130_fd_pr__pfet_01v8 W={Wload} L={Lload}
CL out 0 1p

.control
op
let p_uw = -i(Vdd)*1.8e6
print p_uw
ac dec 20 1 1G
let gain = db(v(out))
let ph = 180/PI*cph(v(out))
meas ac a0_db find gain at=1
meas ac ugb when gain=0
meas ac ph_ugb find ph when gain=0
let pm = 180 + ph_ugb
print pm
.endc
.end
