"""Bộ tối ưu tiến hóa vi phân (DE) cho OTA 5 transistor SKY130.

Bài toán: chọn 7 kích thước (Win, Lin, Wload, Lload, Wbias, Wtail, Ibias) sao cho
  - công suất ở góc xấu nhất là NHỎ NHẤT,
  - và ở MỌI góc công nghệ (tt, ss, ff, sf, fs):  A0 >= 40 dB, UGB >= 10 MHz, PM >= 60°.

Mỗi thiết kế = 5 lần mô phỏng ngspice (5 góc). Chương trình đếm tổng số lần mô phỏng,
vì đó là thước đo chính để so với tác tử LLM.

So sánh hai cách với cùng số lần mô phỏng:
  - DE  (tiến hóa vi phân, DE/rand/1/bin, qua thư viện pymoo)
  - Tìm ngẫu nhiên (mốc thấp nhất: thuật toán nào cũng phải hơn cách này)

Chạy trong WSL:
  python de_ota.py --pop 20 --gen 30 --seed 1
  python de_ota.py --khoi-dau ket_qua/llm/nhat_ky.csv ...   # lai LLM + DE
Kết quả ghi vào ket_qua/<thời gian>/ : lich_su.csv, tot_nhat.json, hoi_tu.png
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
# thư mục chạy ngspice tạm, tách khỏi các lần chạy của MCP
os.environ["NGSPICE_MCP_WORK"] = str(Path.home() / "eda/ngspice_runs_toiuu" / STAMP)
sys.path.insert(0, str(HERE.parent / "ngspice_mcp"))
import server as ng  # noqa: E402  (dùng lại _run và _fill của MCP ngspice)

from pymoo.algorithms.soo.nonconvex.de import DE  # noqa: E402
from pymoo.core.problem import Problem  # noqa: E402
from pymoo.optimize import minimize  # noqa: E402

# ---------- biến thiết kế ----------
# (tên, nhỏ nhất, lớn nhất). Tìm theo thang log, vì kích thước và dòng trải nhiều bậc.
BIEN = [
    ("Win", 0.5, 30.0),    # µm, cặp vi sai
    ("Lin", 0.15, 2.0),    # µm
    ("Wload", 0.5, 30.0),  # µm, tải gương PMOS
    ("Lload", 0.5, 4.0),   # µm
    ("Wbias", 0.5, 20.0),  # µm, transistor nhận dòng Ibias
    ("Wtail", 0.5, 20.0),  # µm, transistor đuôi; dòng đuôi = Ibias * Wtail / Wbias
    ("Ibias", 0.2, 20.0),  # µA
]
LO = np.log10([b[1] for b in BIEN])
HI = np.log10([b[2] for b in BIEN])


def ra_vat_ly(u: np.ndarray) -> dict:
    """Đổi vector chuẩn hóa u ∈ [0,1]^7 thành kích thước thật."""
    v = 10 ** (LO + u * (HI - LO))
    return {n: float(f"{x:.4g}") for (n, _, _), x in zip(BIEN, v)}


class BoDanhGia:
    """Chạy mô phỏng song song, ghi lịch sử, đếm số lần mô phỏng."""

    def __init__(self, tmpl: str, goc: list[str], chi_tieu: dict, luong: int):
        self.tmpl, self.goc, self.ct = tmpl, goc, chi_tieu
        self.pool = ThreadPoolExecutor(luong)
        self.so_mo_phong = 0
        self.lich_su: list[dict] = []

    def _mo_phong(self, p: dict, c: str) -> dict:
        r = ng._run(ng._fill(self.tmpl, {**p, "corner": c}), 60)
        return r["measures"]

    def danh_gia(self, U: np.ndarray, phuong_phap: str) -> tuple[np.ndarray, np.ndarray]:
        P = [ra_vat_ly(u) for u in U]
        jobs = [[self.pool.submit(self._mo_phong, p, c) for c in self.goc] for p in P]
        F, G = [], []
        for p, js in zip(P, jobs):
            ms = [j.result() for j in js]
            self.so_mo_phong += len(ms)
            ok = all(all(k in m for k in ("p_uw", "a0_db", "ugb", "pm")) for m in ms)
            if ok:
                w = {"p_uw": max(m["p_uw"] for m in ms), "a0_db": min(m["a0_db"] for m in ms),
                     "ugb": min(m["ugb"] for m in ms), "pm": min(m["pm"] for m in ms)}
                g = [(self.ct["a0_db"] - w["a0_db"]) / 10,
                     np.log10(self.ct["ugb"] / max(w["ugb"], 1.0)),
                     (self.ct["pm"] - w["pm"]) / 30]
                f = w["p_uw"]
            else:  # mô phỏng hỏng hoặc không đo được: phạt nặng
                w, g, f = {}, [10.0, 10.0, 10.0], 1e4
            dat = all(x <= 0 for x in g)
            self.lich_su.append({"stt": len(self.lich_su) + 1, "phuong_phap": phuong_phap,
                                 "so_mo_phong": self.so_mo_phong, **p,
                                 **{f"xau_nhat_{k}": v for k, v in w.items()}, "dat": dat})
            F.append(f)
            G.append(g)
        return np.array(F), np.array(G)


class BaiToanOTA(Problem):
    def __init__(self, bdg: BoDanhGia):
        super().__init__(n_var=len(BIEN), n_obj=1, n_ieq_constr=3, xl=0.0, xu=1.0)
        self.bdg = bdg

    def _evaluate(self, X, out, *args, **kwargs):
        F, G = self.bdg.danh_gia(X, "DE")
        out["F"], out["G"] = F, G


def tot_nhat(ls: list[dict]) -> dict | None:
    dat = [r for r in ls if r["dat"]]
    return min(dat, key=lambda r: r["xau_nhat_p_uw"]) if dat else None


def duong_hoi_tu(ls: list[dict]) -> tuple[list[int], list[float]]:
    """Công suất tốt nhất (đã đạt chỉ tiêu) theo số lần mô phỏng."""
    xs, ys, best = [], [], np.inf
    for r in ls:
        if r["dat"]:
            best = min(best, r["xau_nhat_p_uw"])
        xs.append(r["so_mo_phong"])
        ys.append(best)
    return xs, ys


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pop", type=int, default=20, help="số cá thể mỗi thế hệ")
    ap.add_argument("--gen", type=int, default=30, help="số thế hệ")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--goc", default="tt,ss,ff,sf,fs", help="các góc công nghệ")
    ap.add_argument("--a0", type=float, default=40.0, help="độ lợi DC tối thiểu (dB)")
    ap.add_argument("--ugb", type=float, default=10e6, help="băng thông độ lợi đơn vị tối thiểu (Hz)")
    ap.add_argument("--pm", type=float, default=60.0, help="độ dự trữ pha tối thiểu (độ)")
    ap.add_argument("--luong", type=int, default=os.cpu_count() or 4, help="số mô phỏng chạy song song")
    ap.add_argument("--bo-ngau-nhien", action="store_true", help="không chạy mốc tìm ngẫu nhiên")
    ap.add_argument("--khoi-dau", help="CSV nhật ký của tác tử LLM: dùng các thiết kế trong đó làm quần thể "
                    "khởi đầu cho DE (cách lai LLM + DE); thiếu bao nhiêu thì bù bằng ngẫu nhiên")
    ap.add_argument("--giu-thu-muc-chay", action="store_true", help="giữ lại thư mục chạy ngspice")
    a = ap.parse_args()

    tmpl = (HERE / "ota5t_toi_uu.sp").read_text(encoding="utf-8")
    goc = a.goc.split(",")
    ct = {"a0_db": a.a0, "ugb": a.ugb, "pm": a.pm}
    out = HERE / "ket_qua" / STAMP
    out.mkdir(parents=True)
    ket_qua = {"chi_tieu": ct, "goc": goc, "pop": a.pop, "gen": a.gen, "seed": a.seed}

    # ---- 1. DE ----
    de = BoDanhGia(tmpl, goc, ct, a.luong)
    t0 = time.time()
    kw = {}
    if a.khoi_dau:
        rows = list(csv.DictReader(open(a.khoi_dau, encoding="utf-8")))
        U = np.array([[(np.log10(float(r[n])) - lo) / (hi - lo) for n, lo, hi in zip([b[0] for b in BIEN], LO, HI)]
                      for r in rows])
        U = np.clip(U, 0, 1)
        if len(U) > a.pop:  # giữ các thiết kế cuối (tác tử đã tinh chỉnh)
            U = U[-a.pop:]
        bu = np.random.default_rng(a.seed).random((a.pop - len(U), len(BIEN)))
        kw["sampling"] = np.vstack([U, bu])
        ket_qua["khoi_dau"] = {"file": a.khoi_dau, "so_thiet_ke_llm": len(U), "so_ngau_nhien": len(bu)}
    algo = DE(pop_size=a.pop, variant="DE/rand/1/bin", CR=0.9, F=0.8, **kw)
    minimize(BaiToanOTA(de), algo, ("n_gen", a.gen), seed=a.seed, verbose=False)
    ket_qua["DE"] = {"so_thiet_ke": len(de.lich_su), "so_mo_phong": de.so_mo_phong,
                     "giay": round(time.time() - t0, 1), "tot_nhat": tot_nhat(de.lich_su)}
    print("DE:", json.dumps(ket_qua["DE"], ensure_ascii=False))

    # ---- 2. Tìm ngẫu nhiên, cùng số thiết kế ----
    rd = None
    if not a.bo_ngau_nhien:
        rd = BoDanhGia(tmpl, goc, ct, a.luong)
        rng = np.random.default_rng(a.seed)
        t0 = time.time()
        n = len(de.lich_su)
        for i in range(0, n, a.pop):
            rd.danh_gia(rng.random((min(a.pop, n - i), len(BIEN))), "ngau_nhien")
        ket_qua["ngau_nhien"] = {"so_thiet_ke": len(rd.lich_su), "so_mo_phong": rd.so_mo_phong,
                                 "giay": round(time.time() - t0, 1), "tot_nhat": tot_nhat(rd.lich_su)}
        print("Ngẫu nhiên:", json.dumps(ket_qua["ngau_nhien"], ensure_ascii=False))

    # ---- 3. Kiểm tra lại thiết kế tốt nhất ở từng góc ----
    b = ket_qua["DE"]["tot_nhat"]
    if b:
        p = {n: b[n] for n, _, _ in BIEN}
        ket_qua["DE"]["tung_goc"] = {c: de._mo_phong(p, c) for c in goc}

    # ---- ghi kết quả ----
    ls = de.lich_su + (rd.lich_su if rd else [])
    keys = sorted({k for r in ls for k in r}, key=lambda k: list(ls[0]).index(k) if k in ls[0] else 99)
    with open(out / "lich_su.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(ls)
    (out / "tot_nhat.json").write_text(json.dumps(ket_qua, indent=1, ensure_ascii=False), encoding="utf-8")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 4))
    for bdg, ten, mau in [(de, "DE", "C0"), (rd, "Tìm ngẫu nhiên", "C1")]:
        if bdg:
            xs, ys = duong_hoi_tu(bdg.lich_su)
            ax.plot(xs, ys, color=mau, label=ten)
    ax.set_xlabel("Số lần mô phỏng ngspice")
    ax.set_ylabel("Công suất tốt nhất đã đạt chỉ tiêu (µW)")
    ax.set_title(f"OTA 5T SKY130, {len(goc)} góc: A0≥{a.a0:g} dB, UGB≥{a.ugb/1e6:g} MHz, PM≥{a.pm:g}°")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / "hoi_tu.png", dpi=130)

    if not a.giu_thu_muc_chay:
        shutil.rmtree(os.environ["NGSPICE_MCP_WORK"], ignore_errors=True)
    print("Kết quả:", out)


if __name__ == "__main__":
    main()
