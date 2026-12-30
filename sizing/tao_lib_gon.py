"""Tạo thư viện SKY130 gọn: chỉ nfet_01v8 và pfet_01v8 cho từng góc công nghệ.

Thư viện đầy đủ (sky130.lib.spice) nạp mọi linh kiện nên mỗi lần mô phỏng mất ~20 s.
Bản gọn chỉ nạp hai transistor 1,8 V, dùng cho vòng tối ưu cần hàng trăm lần mô phỏng.
Kết quả ghi vào $PDK_ROOT/sky130_gon/<góc>.spice. Dùng trong netlist:
    .include {SKY130_GON}/{corner}.spice
Bản <góc>_mm.spice bật lệch linh kiện (mismatch, mc_mm_switch=1) cho Monte Carlo:
mỗi transistor nhận một độ lệch Vth, tox, voff ngẫu nhiên (AGAUSS) theo luật Pelgrom ~1/sqrt(W*L).
Đổi hạt giống ngẫu nhiên bằng `.option seed=<số>` trong netlist.
"""
import os
import re
from pathlib import Path

PDK = Path(os.environ.get("PDK_ROOT", Path.home() / "eda/pdks"))
NG = PDK / "sky130A/libs.tech/ngspice"
OUT = PDK / "sky130_gon"
OUT.mkdir(exist_ok=True)

for c, mm in [(g, m) for g in ["tt", "ss", "ff", "sf", "fs"] for m in (0, 1)]:
    ten = f"{c}_mm" if mm else c
    lines = ["* SKY130 gon - goc " + c + (" - BAT mismatch" if mm else ""), ".option scale=1.0u",
             f".param mc_mm_switch={mm}", ".param mc_pr_switch=0",
             f'.include "{NG}/parameters/lod.spice"',
             ".param lv_dlc_rotweak=0",
             "+ sky130_fd_pr__nfet_01v8__dlc_rotweak=lv_dlc_rotweak",
             "+ sky130_fd_pr__pfet_01v8__dlc_rotweak=lv_dlc_rotweak",
             f'.include "{NG}/corners/{c}/nonfet.spice"']
    for l in (NG / f"corners/{c}.spice").read_text().splitlines():
        m = re.match(r'\s*\.include\s+"([^"]+)"', l)
        if m and re.search(r"__(n|p)fet_01v8__", m.group(1)):
            lines.append(f'.include "{(NG / "corners" / m.group(1)).resolve()}"')
    (OUT / f"{ten}.spice").write_text("\n".join(lines) + "\n")
    print(ten, "->", OUT / f"{ten}.spice")
