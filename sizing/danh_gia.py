"""Công cụ đánh giá một thiết kế OTA 5T, dùng cho tác tử LLM (một thiết kế mỗi lần gọi).

Tác tử đề xuất kích thước, công cụ chạy đủ các góc công nghệ, in kết quả từng góc,
kết quả xấu nhất, có đạt chỉ tiêu không, và GHI vào nhật ký kèm số lần mô phỏng đã dùng.
Nhật ký là bằng chứng cho phép so sánh công bằng với DE (cùng thước đo: số lần mô phỏng).

Chạy trong WSL:
  python danh_gia.py --nhat-ky ket_qua/llm/nhat_ky.csv --a0 45 --ugb 20e6 \
      --ly-do "cặp vi sai rộng để chạy dưới ngưỡng" \
      Win=20 Lin=1 Wload=4 Lload=2 Wbias=2 Wtail=10 Ibias=1
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("NGSPICE_MCP_WORK", str(Path.home() / "eda/ngspice_runs_toiuu/llm"))
sys.path.insert(0, str(HERE.parent / "ngspice_mcp"))
import server as ng  # noqa: E402

TEN = ["Win", "Lin", "Wload", "Lload", "Wbias", "Wtail", "Ibias"]
GIOI_HAN = {"Win": (0.5, 30), "Lin": (0.15, 2), "Wload": (0.5, 30), "Lload": (0.5, 4),
            "Wbias": (0.5, 20), "Wtail": (0.5, 20), "Ibias": (0.2, 20)}  # giống de_ota.py


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tham_so", nargs="+", help="Ten=gia_tri cho đủ 7 biến")
    ap.add_argument("--nhat-ky", required=True)
    ap.add_argument("--a0", type=float, default=40.0)
    ap.add_argument("--ugb", type=float, default=10e6)
    ap.add_argument("--pm", type=float, default=60.0)
    ap.add_argument("--goc", default="tt,ss,ff,sf,fs")
    ap.add_argument("--ly-do", default="", help="vì sao tác tử chọn thiết kế này")
    a = ap.parse_args()

    p = {}
    for s in a.tham_so:
        k, v = s.split("=")
        p[k] = float(v)
    thieu = [k for k in TEN if k not in p]
    if thieu:
        sys.exit(f"Thiếu biến: {thieu}")
    for k, (lo, hi) in GIOI_HAN.items():
        if not lo <= p[k] <= hi:
            sys.exit(f"{k}={p[k]} ngoài giới hạn [{lo}, {hi}] (giống giới hạn của DE)")

    tmpl = (HERE / "ota5t_toi_uu.sp").read_text(encoding="utf-8")
    # In thêm điện áp DC các nút từ CÙNG lần mô phỏng (không tốn thêm lần chạy nào).
    # DE không dùng được thông tin này; tác tử LLM thì đọc được để suy luận.
    tmpl = tmpl.replace("print p_uw", "print p_uw\n" + "\n".join(
        f"let {n}=v({v})\nprint {n}" for n, v in [("v_x", "x"), ("v_out", "out"), ("v_tail", "tail"), ("v_nb", "nb")]))
    goc = a.goc.split(",")
    with ThreadPoolExecutor(len(goc)) as ex:
        ms = list(ex.map(lambda c: ng._run(ng._fill(tmpl, {**p, "corner": c}), 60)["measures"], goc))

    nk = Path(a.nhat_ky)
    nk.parent.mkdir(parents=True, exist_ok=True)
    cu = list(csv.DictReader(open(nk, encoding="utf-8"))) if nk.exists() else []
    so_mp = (int(cu[-1]["so_mo_phong"]) if cu else 0) + len(goc)

    ok = all(all(k in m for k in ("p_uw", "a0_db", "ugb", "pm")) for m in ms)
    nan = float("nan")
    print(f"{'góc':4} {'P µW':>7} {'A0 dB':>7} {'UGB MHz':>8} {'PM °':>6} | {'V(x)':>6} {'V(out)':>6} {'V(tail)':>7} {'V(nb)':>6}")
    for c, m in zip(goc, ms):
        print(f"{c:4} {m.get('p_uw', nan):7.2f} {m.get('a0_db', nan):7.2f} "
              f"{m.get('ugb', nan) / 1e6:8.2f} {m.get('pm', nan):6.1f} | {m.get('v_x', nan):6.3f} "
              f"{m.get('v_out', nan):6.3f} {m.get('v_tail', nan):7.3f} {m.get('v_nb', nan):6.3f}")
    w = {}
    if ok:
        w = {"p_uw": max(m["p_uw"] for m in ms), "a0_db": min(m["a0_db"] for m in ms),
             "ugb": min(m["ugb"] for m in ms), "pm": min(m["pm"] for m in ms)}
    dat = ok and w["a0_db"] >= a.a0 and w["ugb"] >= a.ugb and w["pm"] >= a.pm
    print("xấu nhất:", json.dumps({k: round(v, 3) for k, v in w.items()}), "| ĐẠT" if dat else "| CHƯA ĐẠT",
          f"| tổng số lần mô phỏng: {so_mp}")

    dong = {"stt": len(cu) + 1, "so_mo_phong": so_mp, "thoi_gian": time.strftime("%H:%M:%S"),
            **{k: p[k] for k in TEN}, **{f"xau_nhat_{k}": round(v, 4) for k, v in w.items()},
            "dat": dat, "ly_do": a.ly_do}
    moi = not nk.exists()
    with open(nk, "a", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(dong))
        if moi:
            wr.writeheader()
        wr.writerow(dong)


if __name__ == "__main__":
    main()
