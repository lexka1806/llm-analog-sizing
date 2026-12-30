"""Kiểm tra vùng hoạt động của từng transistor trong OTA 5T, ở 5 góc công nghệ.

Học theo bài báo FDDE của PGS.TS Hoàng Trang: thiết kế chỉ được chấm điểm khi mọi transistor ở đúng vùng
hoạt động (bão hòa). Bộ tối ưu hiện tại chỉ nhìn A0, UGB, PM, công suất; công cụ này soát lại sau.

Với mỗi transistor, ở mỗi góc, in:
  - Vds, Vdsat và biên bão hòa = |Vds| − |Vdsat|. Âm: transistor rơi vào vùng tuyến tính (hỏng).
    Dưới BIEN_AN_TOAN (mặc định 50 mV): sát biên, dễ rơi khỏi bão hòa khi linh kiện lệch hoặc tín hiệu lớn.
  - Vov = Vgs − Vth. Âm: dưới ngưỡng (đảo yếu).
  - gm/Id (1/V): > 20 đảo yếu, 10–20 đảo vừa, < 10 đảo mạnh.

Chạy trong WSL (sau source ~/eda/env.sh):
  python vung_hoat_dong.py                      # các thiết kế tốt nhất đã có
  python vung_hoat_dong.py --them "Tên:Win=..,Lin=..,...,Lm=.."
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAMP = time.strftime("%Y%m%d-%H%M%S")
os.environ["NGSPICE_MCP_WORK"] = str(Path.home() / "eda/ngspice_runs_toiuu" / ("vung_" + STAMP))
sys.path.insert(0, str(HERE.parent / "ngspice_mcp"))
import server as ng  # noqa: E402

GOC = ["tt", "ss", "ff", "sf", "fs"]
KQ = HERE / "ket_qua"
# tên trong netlist -> (loại, vai trò)
TRANSISTOR = {
    "Mb": ("nfet", "gương: nhánh tạo dòng"),
    "Mt": ("nfet", "gương: nguồn dòng đuôi"),
    "M1": ("nfet", "cặp vi sai (+)"),
    "M2": ("nfet", "cặp vi sai (−)"),
    "M3": ("pfet", "tải PMOS (nối diode)"),
    "M4": ("pfet", "tải PMOS (ngõ ra)"),
}
DAI_LUONG = ["vds", "vgs", "vth", "vdsat", "gm", "id"]


def mac_dinh() -> dict[str, dict]:
    tk = {"Tác tử TK17": dict(Win=30, Lin=2, Wload=30, Lload=1.0, Wbias=2.0, Wtail=20, Ibias=0.975, Lm=1),
          "S4 (bản sửa của tác tử)": dict(Win=30, Lin=2, Wload=30, Lload=1, Wbias=8, Wtail=80, Ibias=1.25, Lm=4)}
    f = KQ / "yield/them_mc.txt"
    if f.exists():
        for dong in f.read_text(encoding="utf-8").split():
            ten, p = doc_them(dong)
            tk["yield " + ten] = p
    return tk


def doc_them(s: str) -> tuple[str, dict]:
    ten, ts = s.split(":", 1)
    p = {k: float(v) for k, v in (x.split("=") for x in ts.split(","))}
    p.setdefault("Lm", 1.0)
    return ten, p


def netlist() -> str:
    t = (HERE / "ota5t_mc.sp").read_text(encoding="utf-8")
    dau = t[: t.index(".control")]
    lenh = ["op", "let p_uw = -i(Vdd)*1.8e6", "print p_uw"]
    for ten, (loai, _) in TRANSISTOR.items():
        dev = f"@m.x{ten.lower()}.msky130_fd_pr__{loai}_01v8"
        for d in DAI_LUONG:
            lenh += [f"let {ten.lower()}_{d} = abs({dev}[{d}])", f"print {ten.lower()}_{d}"]
    return dau + ".control\n" + "\n".join(lenh) + "\n.endc\n.end\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--them", action="append", default=[], help='"Tên:Win=..,...,Lm=.."')
    ap.add_argument("--chi-them", action="store_true")
    ap.add_argument("--bien", type=float, default=0.05, help="biên bão hòa an toàn (V), mặc định 50 mV")
    ap.add_argument("--ra", default=str(KQ / "vung_hoat_dong"))
    a = ap.parse_args()

    tk = {} if a.chi_them else mac_dinh()
    tk.update(dict(doc_them(s) for s in a.them))
    tmpl = netlist()
    with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        fut = {(ten, c): pool.submit(ng._run, ng._fill(tmpl, {**p, "lib": c, "seed": 1}), 60)
               for ten, p in tk.items() for c in GOC}
        kq = {k: f.result()["measures"] for k, f in fut.items()}

    bao_cao, dong = {}, []
    dong.append(f"# Vùng hoạt động: biên bão hòa xấu nhất trong 5 góc (|Vds| − |Vdsat|), an toàn ≥ {a.bien * 1000:.0f} mV\n")
    dong.append("| Thiết kế | " + " | ".join(TRANSISTOR) + " | Kết luận |")
    dong.append("|---" * (len(TRANSISTOR) + 2) + "|")
    for ten in tk:
        tung = {}
        for t in TRANSISTOR:
            k = t.lower()
            theo_goc = {}
            for c in GOC:
                m = kq[(ten, c)]
                if f"{k}_vds" not in m:
                    theo_goc[c] = None
                    continue
                theo_goc[c] = {"bien_v": m[f"{k}_vds"] - m[f"{k}_vdsat"], "vov_v": m[f"{k}_vgs"] - m[f"{k}_vth"],
                               "gm_id": m[f"{k}_gm"] / m[f"{k}_id"], "vds": m[f"{k}_vds"], "vdsat": m[f"{k}_vdsat"]}
            hop_le = [v for v in theo_goc.values() if v]
            xau = min(hop_le, key=lambda v: v["bien_v"]) if hop_le else None
            goc_xau = next((c for c, v in theo_goc.items() if v is xau), None)
            tung[t] = {"theo_goc": theo_goc, "bien_xau_nhat_v": xau["bien_v"] if xau else None, "goc_xau": goc_xau,
                       "gm_id_tt": theo_goc["tt"]["gm_id"] if theo_goc.get("tt") else None,
                       "vov_tt": theo_goc["tt"]["vov_v"] if theo_goc.get("tt") else None}
        bien = [v["bien_xau_nhat_v"] for v in tung.values() if v["bien_xau_nhat_v"] is not None]
        if len(bien) < len(TRANSISTOR):
            ket_luan = "lỗi đọc"
        elif min(bien) < 0:
            ket_luan = "**có transistor tuyến tính**"
        elif min(bien) < a.bien:
            ket_luan = "sát biên"
        else:
            ket_luan = "đạt"
        bao_cao[ten] = {"tham_so": tk[ten], "ket_luan": ket_luan, "transistor": tung}
        o = [f"{1000 * v['bien_xau_nhat_v']:.0f} mV ({v['goc_xau']})" if v["bien_xau_nhat_v"] is not None else "?"
             for v in tung.values()]
        dong.append(f"| {ten} | " + " | ".join(o) + f" | {ket_luan} |")

    dong.append("\n# gm/Id ở góc tt (1/V): > 20 đảo yếu, 10–20 đảo vừa, < 10 đảo mạnh\n")
    dong.append("| Thiết kế | " + " | ".join(TRANSISTOR) + " |")
    dong.append("|---" * (len(TRANSISTOR) + 1) + "|")
    for ten, b in bao_cao.items():
        dong.append(f"| {ten} | " + " | ".join(
            f"{v['gm_id_tt']:.1f}" if v["gm_id_tt"] else "?" for v in b["transistor"].values()) + " |")

    out = Path(a.ra)
    out.mkdir(parents=True, exist_ok=True)
    (out / "bao_cao.md").write_text("\n".join(dong) + "\n", encoding="utf-8")
    (out / "chi_tiet.json").write_text(json.dumps(bao_cao, indent=1, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(os.environ["NGSPICE_MCP_WORK"], ignore_errors=True)
    print("\n".join(dong))
    print(f"\nKết quả: {out}")


if __name__ == "__main__":
    main()
