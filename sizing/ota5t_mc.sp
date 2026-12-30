* OTA 5 transistor SKY130 - testbench Monte Carlo (lệch linh kiện)
* Khác ota5t_toi_uu.sp ở một điểm: có hồi tiếp DC.
*   - DC: cuộn cảm 1 GH nối out về inn, OTA thành bộ đệm, out = vcm + offset (như khi dùng thật).
*   - AC: tụ 1 kF nối inn xuống đất, vòng hồi tiếp bị cắt, đo được độ lợi vòng hở A0, UGB, PM.
* Lý do: khi có lệch linh kiện, offset vài mV nhân độ lợi ~150 lần sẽ đẩy ngõ ra của mạch hở
* lệch hàng trăm mV, làm sai điểm làm việc. Hồi tiếp DC giữ điểm làm việc đúng.
* Tham số: {lib} = tt, tt_mm, sf_mm... ({góc} hoặc {góc}_mm để bật mismatch), {seed} = hạt giống ngẫu nhiên,
* {Lm} = chiều dài gương dòng đuôi (bản tối ưu cố định 1 µm)
.include {SKY130_GON}/{lib}.spice
.option seed={seed}
.param vdd=1.8 vcm=0.9

Vdd vdd 0 {vdd}
Vin inp 0 dc {vcm} ac 1
Ib vdd nb {Ibias}u

* gương dòng đuôi
XMb nb nb 0 0 sky130_fd_pr__nfet_01v8 W={Wbias} L={Lm}
XMt tail nb 0 0 sky130_fd_pr__nfet_01v8 W={Wtail} L={Lm}
* cặp vi sai
XM1 x inp tail 0 sky130_fd_pr__nfet_01v8 W={Win} L={Lin}
XM2 out inn tail 0 sky130_fd_pr__nfet_01v8 W={Win} L={Lin}
* tải gương PMOS
XM3 x x vdd vdd sky130_fd_pr__pfet_01v8 W={Wload} L={Lload}
XM4 out x vdd vdd sky130_fd_pr__pfet_01v8 W={Wload} L={Lload}
CL out 0 1p
* hồi tiếp: nối tắt ở DC, cắt ở AC
Lfb out inn 1G
Cfb inn 0 1k

.control
op
let p_uw = -i(Vdd)*1.8e6
print p_uw
let vos_mv = (v(out)-v(inp))*1000
print vos_mv
let v_x = v(x)
print v_x
let v_tail = v(tail)
print v_tail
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
