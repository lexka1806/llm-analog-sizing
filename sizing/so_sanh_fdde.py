"""So sánh FDDE (bài báo của PGS.TS Hoàng Trang) với DE thường trên bài OTA 5T SKY130.

Bài toán giống phần so sánh tác tử LLM (ket_qua/llm): OTA 5T, 5 góc, A0 ≥ 43,5 dB, UGB ≥ 20 MHz, PM ≥ 60°,
tối thiểu công suất góc xấu nhất. Cùng bộ đánh giá với de_ota.py (BoDanhGia), cùng luật chọn lọc.

Chạy trong WSL:
  python so_sanh_fdde.py --che-do fdde --seed 1 --ra ket_qua/fdde/fdde_seed1
  python so_sanh_fdde.py --che-do de --F 0.5 --CR 0.5 --seed 1 --ra ket_qua/fdde/de55_seed1
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import time
from pathlib import Path

import numpy as np

import de_ota  # đặt NGSPICE_MCP_WORK và nạp MCP ngspice
from fdde import toi_uu

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--che-do", choices=["fdde", "de"], required=True)
    ap.add_argument("--F", type=float, default=0.5)
    ap.add_argument("--CR", type=float, default=0.5)
    ap.add_argument("--pop", type=int, default=20)
    ap.add_argument("--gen", type=int, default=100)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--a0", type=float, default=43.5)
    ap.add_argument("--ugb", type=float, default=20e6)
    ap.add_argument("--pm", type=float, default=60.0)
    ap.add_argument("--luong", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--khoi-dau", help="CSV thiết kế có sẵn (ví dụ ket_qua/llm/nhat_ky.csv) làm quần thể đầu, "
                    "giữ các dòng cuối; thiếu thì bù ngẫu nhiên")
    ap.add_argument("--ra", required=True)
    a = ap.parse_args()

    out = Path(a.ra)
    out.mkdir(parents=True, exist_ok=True)
    tmpl = (HERE / "ota5t_toi_uu.sp").read_text(encoding="utf-8")
    bdg = de_ota.BoDanhGia(tmpl, ["tt", "ss", "ff", "sf", "fs"], {"a0_db": a.a0, "ugb": a.ugb, "pm": a.pm}, a.luong)
    nhan = "FDDE" if a.che_do == "fdde" else f"DE(F={a.F},CR={a.CR})"
    tham_so = []

    def ghi(t, Fi, CRi, F_rate, CR_rate):
        tham_so.append({"the_he": t, "F_tb": float(Fi.mean()), "CR_tb": float(CRi.mean()),
                        "F_rate": F_rate, "CR_rate": CR_rate})

    X0 = None
    if a.khoi_dau:
        ten = [b[0] for b in de_ota.BIEN]
        rows = list(csv.DictReader(open(a.khoi_dau, encoding="utf-8")))
        X0 = np.array([[(np.log10(float(r[n])) - lo) / (hi - lo) for n, lo, hi in zip(ten, de_ota.LO, de_ota.HI)]
                       for r in rows])
        nhan += "+khởi đầu tác tử"
    t0 = time.time()
    toi_uu(lambda U: bdg.danh_gia(U, nhan), D=len(de_ota.BIEN), pop=a.pop, gen=a.gen, seed=a.seed,
           che_do=a.che_do, F=a.F, CR=a.CR, ghi_tham_so=ghi, X0=X0)
    best = de_ota.tot_nhat(bdg.lich_su)
    dat = [r for r in bdg.lich_su if r["dat"]]
    kq = {"che_do": nhan, "khoi_dau": a.khoi_dau, "seed": a.seed, "pop": a.pop, "gen": a.gen, "so_mo_phong": bdg.so_mo_phong,
          "giay": round(time.time() - t0, 1), "lan_dau_dat_sau": dat[0]["so_mo_phong"] if dat else None,
          "tot_nhat": best}
    (out / "tot_nhat.json").write_text(json.dumps(kq, indent=1, ensure_ascii=False), encoding="utf-8")
    keys = list(dict.fromkeys(k for r in bdg.lich_su for k in r))
    with open(out / "lich_su.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(bdg.lich_su)
    with open(out / "tham_so.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(tham_so[0]))
        w.writeheader()
        w.writerows(tham_so)
    shutil.rmtree(os.environ["NGSPICE_MCP_WORK"], ignore_errors=True)
    print(nhan, "seed", a.seed, json.dumps({k: kq[k] for k in ("so_mo_phong", "giay", "lan_dau_dat_sau")}),
          "| P tốt nhất:", round(best["xau_nhat_p_uw"], 3) if best else None, flush=True)


if __name__ == "__main__":
    main()
