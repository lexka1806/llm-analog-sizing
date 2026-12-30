"""Tối ưu OTA 5T SKY130 có xét yield (lệch linh kiện), bằng DE.

Khác de_ota.py ở ba điểm:
  1. Thêm biến Lm: chiều dài gương dòng đuôi (bản cũ cố định 1 µm). Nới giới hạn Wbias, Wtail
     để gương dài vẫn giữ được tỉ lệ.
  2. Dùng testbench ota5t_mc.sp (khép vòng DC), giống lúc kiểm chứng Monte Carlo.
  3. Mỗi thiết kế đạt chỉ tiêu danh nghĩa được chạy thêm N chip Monte Carlo ở góc sf (góc UGB
     thấp nhất), luôn dùng cùng các hạt giống 1..N để hàm mục tiêu không bị nhiễu. Ràng buộc UGB:
         UGB_danh_nghĩa_xấu_nhất × (1 − k·σ_tương_đối) ≥ 20 MHz        (mặc định k = 3)
     Thiết kế chưa đạt danh nghĩa thì không cần chạy Monte Carlo (tiết kiệm mô phỏng).

Mục tiêu: công suất danh nghĩa ở góc xấu nhất nhỏ nhất.

Chạy trong WSL:
  python de_yield.py --seed 1 --ra ket_qua/yield/de_seed1
  python de_yield.py --seed 1 --khoi-dau ket_qua/yield/khoi_dau_tac_tu.csv --ra ket_qua/yield/lai_seed1
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
STAMP = time.strftime("%Y%m%d-%H%M%S")
os.environ["NGSPICE_MCP_WORK"] = str(Path.home() / "eda/ngspice_runs_toiuu" / ("y_" + STAMP))
sys.path.insert(0, str(HERE.parent / "ngspice_mcp"))
import server as ng  # noqa: E402

from pymoo.algorithms.soo.nonconvex.de import DE  # noqa: E402
from pymoo.core.problem import Problem  # noqa: E402
from pymoo.optimize import minimize  # noqa: E402

BIEN = [
    ("Win", 0.5, 30.0), ("Lin", 0.15, 2.0), ("Wload", 0.5, 30.0), ("Lload", 0.5, 4.0),
    ("Wbias", 0.5, 40.0),   # nới từ 20 lên 40 µm
    ("Wtail", 0.5, 100.0),  # nới từ 20 lên 100 µm
    ("Ibias", 0.2, 20.0),
    ("Lm", 0.5, 4.0),       # biến mới
]
TEN = [b[0] for b in BIEN]
LO = np.log10([b[1] for b in BIEN])
HI = np.log10([b[2] for b in BIEN])
GOC = ["tt", "ss", "ff", "sf", "fs"]


def ra_vat_ly(u):
    v = 10 ** (LO + np.clip(u, 0, 1) * (HI - LO))
    return {n: float(f"{x:.4g}") for n, x in zip(TEN, v)}


def ve_chuan_hoa(p):
    return np.clip([(np.log10(p[n]) - lo) / (hi - lo) for n, lo, hi in zip(TEN, LO, HI)], 0, 1)


class DanhGia:
    def __init__(self, ct, n_mc, k, luong):
        self.tmpl = (HERE / "ota5t_mc.sp").read_text(encoding="utf-8")
        self.ct, self.n_mc, self.k = ct, n_mc, k
        self.pool = ThreadPoolExecutor(luong)
        self.so_mo_phong = 0
        self.lich_su = []

    def _sim(self, p, lib, seed):
        return self.pool.submit(lambda: ng._run(ng._fill(self.tmpl, {**p, "lib": lib, "seed": seed}), 60)["measures"])

    def danh_gia(self, U, nhan):
        P = [ra_vat_ly(u) for u in U]
        dn = [[self._sim(p, c, 1) for c in GOC] for p in P]
        dn = [[f.result() for f in fs] for fs in dn]
        self.so_mo_phong += 5 * len(P)
        ok = [all(all(x in m for x in ("p_uw", "a0_db", "ugb", "pm")) for m in ms) for ms in dn]
        w = [{"p_uw": max(m["p_uw"] for m in ms), "a0_db": min(m["a0_db"] for m in ms),
              "ugb": min(m["ugb"] for m in ms), "pm": min(m["pm"] for m in ms)} if o else None
             for ms, o in zip(dn, ok)]
        dat_dn = [x is not None and x["a0_db"] >= self.ct["a0_db"] and x["ugb"] >= self.ct["ugb"]
                  and x["pm"] >= self.ct["pm"] for x in w]
        # Monte Carlo nhỏ chỉ cho thiết kế đạt danh nghĩa
        mc = {i: [self._sim(P[i], "sf_mm", s) for s in range(1, self.n_mc + 1)] for i, d in enumerate(dat_dn) if d}
        F, G = [], []
        for i, p in enumerate(P):
            sig = np.nan
            if i in mc:
                u = np.array([f.result().get("ugb", np.nan) for f in mc[i]])
                self.so_mo_phong += self.n_mc
                sig = float(np.std(u) / np.mean(u)) if np.all(np.isfinite(u)) else 1.0
            if w[i] is None:
                f, g = 1e4, [10.0, 10.0, 10.0]
            else:
                ugb_hd = w[i]["ugb"] * (1 - self.k * (0.0 if np.isnan(sig) else sig))  # UGB "hiệu dụng"
                g = [(self.ct["a0_db"] - w[i]["a0_db"]) / 10,
                     float(np.log10(self.ct["ugb"] / max(ugb_hd, 1.0))),
                     (self.ct["pm"] - w[i]["pm"]) / 30]
                f = w[i]["p_uw"]
            dat = all(x <= 0 for x in g) and i in mc
            self.lich_su.append({"stt": len(self.lich_su) + 1, "nhan": nhan, "so_mo_phong": self.so_mo_phong, **p,
                                 **({f"xau_nhat_{a}": b for a, b in w[i].items()} if w[i] else {}),
                                 "sigma_ugb_sf": sig, "dat": dat})
            F.append(f)
            G.append(g)
        return np.array(F), np.array(G)


class BaiToan(Problem):
    def __init__(self, dg):
        super().__init__(n_var=len(BIEN), n_obj=1, n_ieq_constr=3, xl=0.0, xu=1.0)
        self.dg = dg

    def _evaluate(self, X, out, *a, **kw):
        out["F"], out["G"] = self.dg.danh_gia(X, "DE")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pop", type=int, default=20)
    ap.add_argument("--gen", type=int, default=40)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--a0", type=float, default=43.5)
    ap.add_argument("--ugb", type=float, default=20e6)
    ap.add_argument("--pm", type=float, default=60.0)
    ap.add_argument("--mc", type=int, default=16, help="số chip Monte Carlo cho mỗi thiết kế đạt danh nghĩa")
    ap.add_argument("--k", type=float, default=3.0, help="biên tính theo số sigma")
    ap.add_argument("--khoi-dau", help="CSV các thiết kế khởi đầu (cột theo tên biến; thiếu Lm thì lấy 1)")
    ap.add_argument("--luong", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--ra", required=True)
    a = ap.parse_args()

    out = Path(a.ra)
    out.mkdir(parents=True, exist_ok=True)
    ct = {"a0_db": a.a0, "ugb": a.ugb, "pm": a.pm}
    dg = DanhGia(ct, a.mc, a.k, a.luong)
    kw = {}
    if a.khoi_dau:
        rows = list(csv.DictReader(open(a.khoi_dau, encoding="utf-8")))[-a.pop:]
        U = np.array([ve_chuan_hoa({n: float(r.get(n) or 1.0) for n in TEN}) for r in rows])
        bu = np.random.default_rng(a.seed).random((a.pop - len(U), len(BIEN)))
        kw["sampling"] = np.vstack([U, bu])
    t0 = time.time()
    minimize(BaiToan(dg), DE(pop_size=a.pop, variant="DE/rand/1/bin", CR=0.9, F=0.8, **kw),
             ("n_gen", a.gen), seed=a.seed, verbose=False)
    dat = [r for r in dg.lich_su if r["dat"]]
    best = min(dat, key=lambda r: r["xau_nhat_p_uw"]) if dat else None
    kq = {"chi_tieu": ct, "k_sigma": a.k, "n_mc": a.mc, "seed": a.seed, "khoi_dau": a.khoi_dau,
          "so_thiet_ke": len(dg.lich_su), "so_mo_phong": dg.so_mo_phong, "giay": round(time.time() - t0, 1),
          "lan_dau_dat_sau": dat[0]["so_mo_phong"] if dat else None, "tot_nhat": best}
    (out / "tot_nhat.json").write_text(json.dumps(kq, indent=1, ensure_ascii=False), encoding="utf-8")
    keys = list(dict.fromkeys(k for r in dg.lich_su for k in r))
    with open(out / "lich_su.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=keys)
        wr.writeheader()
        wr.writerows(dg.lich_su)
    shutil.rmtree(os.environ["NGSPICE_MCP_WORK"], ignore_errors=True)
    print(json.dumps({k: kq[k] for k in ("so_mo_phong", "giay", "lan_dau_dat_sau")}, ensure_ascii=False),
          "| tốt nhất:", json.dumps(best, ensure_ascii=False) if best else None)


if __name__ == "__main__":
    main()
