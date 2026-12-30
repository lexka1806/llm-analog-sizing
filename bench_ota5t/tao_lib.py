"""Thư viện SKY130 gọn có LVT, dạng .lib cho bộ chấm Analog Design Bench. Không sửa mô hình, chỉ nạp ít tệp hơn."""
import os,re
from pathlib import Path
NG=Path.home()/"eda/pdks/sky130A/libs.tech/ngspice"; O=Path.home()/"eda/pdks/sky130_gon/bench.lib.spice"
L=[]
for c in ("tt","ss","ff","sf","fs"):
    L+= [f".lib {c}",".option scale=1.0u",".param mc_mm_switch=0",".param mc_pr_switch=0",f'.include "{NG}/parameters/lod.spice"',".param lv_dlc_rotweak=0"]
    L+= [f"+ sky130_fd_pr__{d}__dlc_rotweak=lv_dlc_rotweak" for d in ("nfet_01v8","pfet_01v8","nfet_01v8_lvt","pfet_01v8_lvt")]
    L+= [f'.include "{NG}/corners/{c}/nonfet.spice"']
    for l in (NG/f"corners/{c}.spice").read_text().splitlines():
        m=re.match(r'\s*\.include\s+"([^"]+)"',l)
        if m and re.search(r"__(n|p)fet_01v8(_lvt)?__",m.group(1)): L.append(f'.include "{(NG/"corners"/m.group(1)).resolve()}"')
    L.append(f".endl {c}")
O.write_text("\n".join(L)+"\n"); print(O,len(L)); print("\n".join(L[:18]))
