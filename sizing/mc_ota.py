"""Monte Carlo lệch linh kiện (mismatch) cho OTA 5T SKY130.

Mỗi "con chip" k dùng hạt giống ngẫu nhiên k, nên cùng một bộ độ lệch transistor được xét ở cả
5 góc công nghệ. Chip đạt khi đạt chỉ tiêu ở CẢ 5 góc. Tỉ lệ chip đạt = hiệu suất (yield).

Testbench: ota5t_mc.sp (có hồi tiếp DC, xem chú thích trong file).

Chạy trong WSL:
  python mc_ota.py --mau 200                         # 3 thiết kế mặc định: tác tử, lai, DE thuần
  python mc_ota.py --mau 200 --them "Tên:Win=30,Lin=2,Wload=30,Lload=1,Wbias=4,Wtail=20,Ibias=1.9"
  python mc_ota.py --chi-them ...                    # chỉ chạy các thiết kế thêm vào
Biến tùy chọn Lm: chiều dài gương dòng đuôi (mặc định 1 µm như bản tối ưu).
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
os.environ["NGSPICE_MCP_WORK"] = str(Path.home() / "eda/ngspice_runs_toiuu" / ("mc_" + STAMP))
sys.path.insert(0, str(HERE.parent / "ngspice_mcp"))
import server as ng  # noqa: E402

TEN = ["Win", "Lin", "Wload", "Lload", "Wbias", "Wtail", "Ibias"]
GOC = ["tt", "ss", "ff", "sf", "fs"]
KQ = HERE / "ket_qua"


def mac_dinh() -> dict[str, dict]:
    """Thiết kế tốt nhất của ba cách ở chỉ tiêu A0 ≥ 43,5 dB, UGB ≥ 20 MHz."""
    tk = {}
    llm = [r for r in csv.DictReader(open(KQ / "llm/nhat_ky.csv", encoding="utf-8")) if r["dat"] == "True"]
    b = min(llm, key=lambda r: float(r["xau_nhat_p_uw"]))
    tk[f"Tác tử LLM (TK{b['stt']})"] = {k: float(b[k]) for k in TEN}
    for ten, thu_muc in [("Lai LLM+DE (hạt 1)", "lai_seed1"), ("DE thuần (hạt 1)", "a435_seed1")]:
        t = json.loads((KQ / thu_muc / "tot_nhat.json").read_text(encoding="utf-8"))["DE"]["tot_nhat"]
        tk[ten] = {k: float(t[k]) for k in TEN}
    return tk


def doc_them(s: str) -> tuple[str, dict]:
    ten, ts = s.split(":", 1)
    p = {k: float(v) for k, v in (x.split("=") for x in ts.split(","))}
    assert set(TEN) <= set(p) <= set(TEN) | {"Lm"}, f"thiếu hoặc thừa biến trong {s}"
    return ten, p


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mau", type=int, default=200, help="số con chip Monte Carlo")
    ap.add_argument("--a0", type=float, default=43.5)
    ap.add_argument("--ugb", type=float, default=20e6)
    ap.add_argument("--pm", type=float, default=60.0)
    ap.add_argument("--them", action="append", default=[], help='"Tên:Win=..,Lin=..,..." thêm một thiết kế')
    ap.add_argument("--chi-them", action="store_true", help="bỏ 3 thiết kế mặc định")
    ap.add_argument("--hat-dau", type=int, default=1, help="hạt giống của chip đầu tiên (đổi để kiểm chứng trên chip mới)")
    ap.add_argument("--luong", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--ra", default=None, help="thư mục kết quả (mặc định ket_qua/monte_carlo/<thời gian>)")
    a = ap.parse_args()

    tk = {} if a.chi_them else mac_dinh()
    tk.update(dict(doc_them(s) for s in a.them))
    for p in tk.values():
        p.setdefault("Lm", 1.0)  # chiều dài gương dòng đuôi; bản tối ưu cố định 1 µm
    tmpl = (HERE / "ota5t_mc.sp").read_text(encoding="utf-8")
    out = Path(a.ra) if a.ra else KQ / "monte_carlo" / STAMP
    out.mkdir(parents=True, exist_ok=True)
    pool = ThreadPoolExecutor(a.luong)

    def chay(p, lib, seed):
        return pool.submit(lambda: ng._run(ng._fill(tmpl, {**p, "lib": lib, "seed": seed}), 60)["measures"])

    dat = lambda m: (all(k in m for k in ("a0_db", "ugb", "pm"))
                     and m["a0_db"] >= a.a0 and m["ugb"] >= a.ugb and m["pm"] >= a.pm)
    tom_tat, hang = {}, []
    t0 = time.time()
    for ten, p in tk.items():
        danh_nghia = {c: chay(p, c, 1) for c in GOC}
        chips = range(a.hat_dau, a.hat_dau + a.mau)
        mc = {(c, k): chay(p, c + "_mm", k) for c in GOC for k in chips}
        danh_nghia = {c: f.result() for c, f in danh_nghia.items()}
        mc = {ck: f.result() for ck, f in mc.items()}
        for (c, k), m in mc.items():
            hang.append({"thiet_ke": ten, "goc": c, "chip": k, **{x: m.get(x) for x in
                         ("p_uw", "vos_mv", "a0_db", "ugb", "pm", "v_x", "v_tail")}, "dat": dat(m)})
        chip_dat = [all(dat(mc[(c, k)]) for c in GOC) for k in chips]
        tg = {}
        for c in GOC:
            ms = [mc[(c, k)] for k in chips]
            arr = lambda x: np.array([m.get(x, np.nan) for m in ms], float)
            ugb = arr("ugb")
            tg[c] = {"danh_nghia": {x: danh_nghia[c].get(x) for x in ("p_uw", "vos_mv", "a0_db", "ugb", "pm")},
                     "yield_goc": float(np.mean([dat(m) for m in ms])),
                     "a0_tb": float(np.nanmean(arr("a0_db"))), "a0_sigma": float(np.nanstd(arr("a0_db"))),
                     "ugb_tb": float(np.nanmean(ugb)), "ugb_sigma_tuong_doi": float(np.nanstd(ugb) / np.nanmean(ugb)),
                     "p_tb": float(np.nanmean(arr("p_uw"))), "p_max": float(np.nanmax(arr("p_uw"))),
                     "p_sigma_tuong_doi": float(np.nanstd(arr("p_uw")) / np.nanmean(arr("p_uw"))),
                     "vos_sigma_mv": float(np.nanstd(arr("vos_mv"))), "pm_min": float(np.nanmin(arr("pm")))}
        tom_tat[ten] = {"tham_so": p, "yield_ca_5_goc": float(np.mean(chip_dat)), "tung_goc": tg,
                        "p_danh_nghia_xau_nhat": max(tg[c]["danh_nghia"]["p_uw"] for c in GOC)}
        print(f"{ten}: yield 5 góc = {100 * np.mean(chip_dat):.1f} %  |  " + "  ".join(
            f"{c}: {100 * tg[c]['yield_goc']:.0f}% σUGB {100 * tg[c]['ugb_sigma_tuong_doi']:.1f}%" for c in GOC),
            flush=True)
    print(f"Xong {len(hang) + 5 * len(tk)} lần mô phỏng trong {time.time() - t0:.0f} s")

    with open(out / "mau.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(hang[0]))
        w.writeheader()
        w.writerows(hang)
    (out / "tom_tat.json").write_text(json.dumps({"chi_tieu": {"a0_db": a.a0, "ugb": a.ugb, "pm": a.pm},
                                                  "so_chip": a.mau, "thiet_ke": tom_tat},
                                                 indent=1, ensure_ascii=False), encoding="utf-8")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 3, figsize=(13, 3.8))
    for i, ten in enumerate(tk):
        r = [h for h in hang if h["thiet_ke"] == ten and h["goc"] == "sf" and h["ugb"]]
        y = tom_tat[ten]["yield_ca_5_goc"] * 100
        kw = dict(bins=30, alpha=0.55, color=f"C{i}", label=f"{ten}: yield {y:.0f} %")
        axs[0].hist([h["ugb"] / 1e6 for h in r], **kw)
        axs[1].hist([h["p_uw"] for h in r], **kw)
        axs[2].hist([h["vos_mv"] for h in r], **kw)
    axs[0].axvline(a.ugb / 1e6, color="k", ls="--", label="chỉ tiêu")
    axs[0].set_xlabel("UGB ở góc sf (MHz)")
    axs[1].set_xlabel("Công suất ở góc sf (µW)")
    axs[2].set_xlabel("Offset ngõ vào ở góc sf (mV)")
    axs[0].set_ylabel(f"Số chip (trên {a.mau})")
    axs[0].legend(fontsize=7)
    fig.suptitle(f"Monte Carlo lệch linh kiện, {a.mau} chip: OTA 5T SKY130 (A0≥{a.a0:g} dB, UGB≥{a.ugb / 1e6:g} MHz)")
    fig.tight_layout()
    fig.savefig(out / "phan_bo.png", dpi=130)
    shutil.rmtree(os.environ["NGSPICE_MCP_WORK"], ignore_errors=True)
    print("Kết quả:", out)


if __name__ == "__main__":
    main()
