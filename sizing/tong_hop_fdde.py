"""Tổng hợp so sánh FDDE và DE thường (ket_qua/fdde/*).

Chạy bằng Python trên Windows hoặc WSL:
  python tong_hop_fdde.py
Ghi ra ket_qua/fdde/: bang.md, hoi_tu_fdde.png, tham_so_fdde.png
"""
from __future__ import annotations

import csv
import json
import warnings
from pathlib import Path

import numpy as np
from scipy.stats import mannwhitneyu

HERE = Path(__file__).resolve().parent
KQ = HERE / "ket_qua/fdde"
CACH = {"fdde": "FDDE (φ=0,09, δ=0,1, θmax=13)", "de55": "DE F=0,5, CR=0,5 (đối chứng trong bài)",
        "de89": "DE F=0,8, CR=0,9 (các thí nghiệm trước)",
        "laifdde": "Lai: tác tử rồi FDDE", "laide89": "Lai: tác tử rồi DE F=0,8, CR=0,9"}
MOC = [500, 1000, 2000, 5000]


def duong_tot_nhat(lich_su: list[dict], luoi: np.ndarray) -> np.ndarray:
    """Công suất tốt nhất trong các thiết kế đạt, theo số lần mô phỏng (NaN khi chưa có thiết kế đạt)."""
    tot, x, y = np.inf, [], []
    for r in lich_su:
        if r["dat"] == "True":
            tot = min(tot, float(r["xau_nhat_p_uw"]))
        x.append(int(r["so_mo_phong"]))
        y.append(tot)
    x, y = np.array(x), np.array(y)
    i = np.searchsorted(x, luoi, side="right") - 1
    out = np.where(i >= 0, y[np.clip(i, 0, None)], np.inf)
    return np.where(np.isfinite(out), out, np.nan)


def main():
    runs = {}
    for c in CACH:
        for d in sorted(KQ.glob(f"{c}_seed*")):
            f = d / "tot_nhat.json"
            if not f.exists():
                continue
            runs.setdefault(c, []).append({
                "seed": d.name.split("seed")[1], "tot_nhat": json.loads(f.read_text(encoding="utf-8")),
                "lich_su": list(csv.DictReader(open(d / "lich_su.csv", encoding="utf-8"))),
                "tham_so": list(csv.DictReader(open(d / "tham_so.csv", encoding="utf-8")))})
    n_max = max(int(r["lich_su"][-1]["so_mo_phong"]) for v in runs.values() for r in v)
    luoi = np.unique(np.r_[np.geomspace(5, n_max, 300).astype(int), MOC, n_max])

    dong = ["| Cách | Số lần chạy | Lần đầu đạt sau (trung vị) | " + " | ".join(f"P sau {m}" for m in MOC)
            + " | P cuối: trung bình ± độ lệch | Tốt nhất | Kém nhất |", "|---" * (6 + len(MOC)) + "|"]
    tong = {}
    for c, rs in runs.items():
        cong = np.array([duong_tot_nhat(r["lich_su"], luoi) for r in rs])
        cuoi = np.array([r["tot_nhat"]["tot_nhat"]["xau_nhat_p_uw"] if r["tot_nhat"]["tot_nhat"] else np.nan for r in rs])
        dau = [r["tot_nhat"]["lan_dau_dat_sau"] for r in rs]
        moc = []
        for m in MOC:
            v = cong[:, np.searchsorted(luoi, m)]
            moc.append(f"{np.nanmedian(v):.2f} ({int(np.sum(np.isfinite(v)))}/{len(rs)} đạt)" if np.any(np.isfinite(v)) else "chưa đạt")
        dau_ok = [x for x in dau if x is not None]
        dong.append(f"| {CACH[c]} | {len(rs)} | {int(np.median(dau_ok)) if dau_ok else '–'} | " + " | ".join(moc)
                    + f" | {np.nanmean(cuoi):.2f} ± {np.nanstd(cuoi):.2f} µW | {np.nanmin(cuoi):.2f} | {np.nanmax(cuoi):.2f} |")
        tong[c] = {"cong": cong, "cuoi": cuoi, "seed": [r["seed"] for r in rs], "dau": dau}

    # so từng hạt giống: cùng hạt giống thì quần thể đầu giống nhau
    dong += ["", "| Hạt giống | " + " | ".join(CACH[c].split(" (")[0] for c in tong) + " |", "|---" * (len(tong) + 1) + "|"]
    seeds = sorted({s for v in tong.values() for s in v["seed"]}, key=int)
    for s in seeds:
        o = []
        for c, v in tong.items():
            o.append(f"{v['cuoi'][v['seed'].index(s)]:.2f}" if s in v["seed"] else "–")
        dong.append(f"| {s} | " + " | ".join(o) + " |")
    if True:
        if "fdde" in tong:
            dong.append("")
            for c in tong:
                if c not in ("fdde", "laifdde", "laide89"):
                    p = mannwhitneyu(tong["fdde"]["cuoi"], tong[c]["cuoi"], alternative="less").pvalue
                    dong.append(f"- Kiểm định Mann–Whitney một phía (FDDE cho P cuối thấp hơn {CACH[c].split(' (')[0]}): p = {p:.3f}")
    (KQ / "bang.md").write_text("\n".join(dong) + "\n", encoding="utf-8")
    print("\n".join(dong))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    mau = {"fdde": "tab:green", "de55": "tab:blue", "de89": "tab:orange", "laifdde": "tab:red", "laide89": "tab:purple"}
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for c, v in tong.items():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(v["cong"], axis=0)
            lo, hi = np.nanmin(v["cong"], axis=0), np.nanmax(v["cong"], axis=0)
        ax.plot(luoi, med, color=mau[c], label=CACH[c] + " – trung vị")
        ax.fill_between(luoi, lo, hi, color=mau[c], alpha=0.15)
    ax.set_xscale("log")
    ax.set_xlabel("Số lần mô phỏng ngspice (thang log)")
    ax.set_ylabel("Công suất tốt nhất đạt chỉ tiêu (µW)")
    ax.set_title("FDDE so với DE thường: OTA 5T SKY130, A0≥43,5 dB, UGB≥20 MHz, PM≥60°")
    ax.set_ylim(25, 45)
    ax.grid(alpha=0.3, which="both")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(KQ / "hoi_tu_fdde.png", dpi=130)

    if "laifdde" in tong and "laide89" in tong:
        p = mannwhitneyu(tong["laifdde"]["cuoi"], tong["laide89"]["cuoi"], alternative="two-sided").pvalue
        dong.append(f"- Mann–Whitney hai phía, lai FDDE so với lai DE: p = {p:.3f}")
        (KQ / "bang.md").write_text("\n".join(dong) + "\n", encoding="utf-8")
        print(dong[-1])
    if "fdde" in runs:
        fig, ax = plt.subplots(1, 2, figsize=(9, 3.5), sharey=True)
        for r in runs["fdde"]:
            t = [int(x["the_he"]) for x in r["tham_so"]]
            ax[0].plot(t, [float(x["F_tb"]) for x in r["tham_so"]], alpha=0.7, label=f"hạt {r['seed']}")
            ax[1].plot(t, [float(x["CR_tb"]) for x in r["tham_so"]], alpha=0.7)
        ax[0].set_title("F trung bình của quần thể")
        ax[1].set_title("CR trung bình của quần thể")
        for a in ax:
            a.set_xlabel("Thế hệ")
            a.grid(alpha=0.3)
        ax[0].legend(fontsize=7)
        fig.tight_layout()
        fig.savefig(KQ / "tham_so_fdde.png", dpi=130)
    print("Đã ghi", KQ / "bang.md")


if __name__ == "__main__":
    main()
