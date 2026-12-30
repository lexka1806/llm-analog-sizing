"""MCP server cho ngspice (chạy trong WSL).

Cho tác tử AI tự chạy mô phỏng mạch với SKY130 / IHP SG13G2 và đọc kết quả:
  - pdk_list, pdk_devices      : xem PDK và tên thiết bị
  - ngspice_run                : chạy một netlist, trả về giá trị .meas và lỗi
  - ngspice_sweep              : chạy một netlist mẫu với nhiều bộ tham số / góc công nghệ
  - ngspice_vectors            : đọc vector (sóng) của lần chạy trước, có rút gọn
  - run_list, run_log          : xem lại các lần chạy

Netlist có thể dùng chỗ thay thế:
  {PDK_ROOT}   -> thư mục PDK
  {SKY130_LIB} -> .../sky130A/libs.tech/ngspice/sky130.lib.spice
  {IHP_LIB}    -> .../ihp-sg13g2/libs.tech/ngspice/models
  {SKY130_GON} -> thư viện SKY130 gọn (chỉ nfet/pfet 1,8 V), nhanh hơn ~160 lần:
                  .include {SKY130_GON}/{corner}.spice   (tạo bằng sizing/tao_lib_gon.py)
  {corner}, {W1}, ... -> tham số do ngspice_sweep truyền vào
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from mcp.server.fastmcp import FastMCP

# ngspice được biên dịch với OpenMP: nếu để luồng chờ "quay vòng", nhiều ngspice chạy song song
# sẽ giành CPU của nhau và chậm đi ~7 lần. Ép mỗi ngspice 1 luồng, chờ thụ động.
for _k, _v in {"OMP_NUM_THREADS": "1", "OMP_WAIT_POLICY": "PASSIVE", "GOMP_SPINCOUNT": "0"}.items():
    os.environ.setdefault(_k, _v)

HOME = Path.home()
NGSPICE = os.environ.get("NGSPICE", str(HOME / "eda/ngspice/bin/ngspice"))
PDK_ROOT = Path(os.environ.get("PDK_ROOT", str(HOME / "eda/pdks")))
WORK = Path(os.environ.get("NGSPICE_MCP_WORK", str(HOME / "eda/ngspice_runs")))
MAX_OUT = int(os.environ.get("MAX_OUTPUT_CHARS", "12000"))
WORK.mkdir(parents=True, exist_ok=True)

SKY130_LIB = PDK_ROOT / "sky130A/libs.tech/ngspice/sky130.lib.spice"
IHP_NG = PDK_ROOT / "ihp-sg13g2/libs.tech/ngspice"
IHP_SPICEINIT = (
    "set ngbehavior=hsa\nset ng_nomodcheck\n"
    f"osdi {IHP_NG}/osdi/psp103.osdi\n"
    f"osdi {IHP_NG}/osdi/r3_cmc.osdi\n"
    f"osdi {IHP_NG}/osdi/mosvar.osdi\n"
)
SKY_SPICEINIT = "set ngbehavior=hsa\nset ng_nomodcheck\n"

mcp = FastMCP("ngspice")


# ---------- tiện ích ----------
def _trunc(s: str, n: int = MAX_OUT) -> str:
    return s if len(s) <= n else s[: n // 2] + f"\n...[cắt {len(s) - n} ký tự]...\n" + s[-n // 2:]


def _fill(netlist: str, params: dict | None = None) -> str:
    rep = {
        "PDK_ROOT": str(PDK_ROOT),
        "SKY130_LIB": str(SKY130_LIB),
        "IHP_LIB": str(IHP_NG / "models"),
        "SKY130_GON": str(PDK_ROOT / "sky130_gon"),
    }
    rep.update({k: str(v) for k, v in (params or {}).items()})
    # chỉ thay {TÊN} có trong bảng, giữ nguyên dấu ngoặc khác của SPICE
    return re.sub(r"\{(\w+)\}", lambda m: rep.get(m.group(1), m.group(0)), netlist)


def _pdk_of(netlist: str) -> str:
    return "ihp" if "ihp-sg13g2" in netlist or "sg13" in netlist else "sky130"


_MEAS = re.compile(r"^\s*([A-Za-z_][\w.]*)\s*=\s*([-+0-9.eE]+)", re.M)
_FAILED = re.compile(r"^\s*(?:Error|.*measure .* failed).*$", re.M | re.I)


def _parse(out: str) -> dict:
    meas = {}
    for name, val in _MEAS.findall(out):
        try:
            meas[name.lower()] = float(val)
        except ValueError:
            pass
    errors = [l.strip() for l in out.splitlines()
              if re.search(r"\berror\b|failed|unknown (device|model)|singular matrix|timestep too small", l, re.I)]
    return {"measures": meas, "errors": errors[:20]}


def _run(netlist: str, timeout: int, save_vectors: list[str] | None = None) -> dict:
    rid = time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    d = WORK / rid
    d.mkdir()
    (d / ".spiceinit").write_text(IHP_SPICEINIT if _pdk_of(netlist) == "ihp" else SKY_SPICEINIT)
    if save_vectors:
        # ghi vector ra csv sau mọi phân tích, chèn trước .endc cuối cùng
        cmd = "wrdata vectors.dat " + " ".join(save_vectors) + "\n"
        if ".endc" in netlist.lower():
            i = netlist.lower().rfind(".endc")
            netlist = netlist[:i] + cmd + netlist[i:]
    (d / "circuit.sp").write_text(netlist)
    t0 = time.time()
    try:
        p = subprocess.run([NGSPICE, "-b", "circuit.sp"], cwd=d, capture_output=True,
                           text=True, timeout=timeout)
        out, rc, to = p.stdout + p.stderr, p.returncode, False
    except subprocess.TimeoutExpired as e:
        parts = [x.decode(errors="replace") if isinstance(x, bytes) else (x or "") for x in (e.stdout, e.stderr)]
        out, rc, to = "".join(parts) + f"\n[timeout sau {timeout} s]", -1, True
    dt = round(time.time() - t0, 3)
    (d / "log.txt").write_text(out)
    res = {"run_id": rid, "exit_code": rc, "timed_out": to, "seconds": dt, **_parse(out)}
    (d / "result.json").write_text(json.dumps(res, indent=1))
    return res


# ---------- công cụ ----------
@mcp.tool()
def pdk_list() -> str:
    """Liệt kê PDK đã cài, cách include trong netlist, và các góc công nghệ."""
    info = {
        "PDK_ROOT": str(PDK_ROOT),
        "sky130": {
            "ok": SKY130_LIB.exists(),
            "include": ".lib {SKY130_LIB} tt",
            "include_nhanh": ".include {SKY130_GON}/tt.spice  (chỉ nfet_01v8/pfet_01v8, ~0,1 s/lần thay vì ~20 s)",
            "gon_ok": (PDK_ROOT / "sky130_gon/tt.spice").exists(),
            "corners": ["tt", "ss", "ff", "sf", "fs"],
            "vdd": 1.8,
            "devices_example": "X1 d g s b sky130_fd_pr__nfet_01v8 W=1 L=0.15 (W, L tính bằng µm)",
        },
        "ihp-sg13g2": {
            "ok": (IHP_NG / "osdi/psp103.osdi").exists(),
            "include": ".lib {IHP_LIB}/cornerMOSlv.lib mos_tt",
            "corners": ["mos_tt", "mos_ss", "mos_ff", "mos_sf", "mos_fs"],
            "vdd": 1.2,
            "devices_example": "X1 d g s b sg13_lv_nmos w=1u l=0.13u",
            "hbt": ".lib {IHP_LIB}/cornerHBT.lib hbt_typ ; ví dụ: XQ1 c b e sub npn13G2 Nx=1 (SiGe HBT, cho RF/mmWave)",
        },
        "ngspice": NGSPICE,
    }
    return json.dumps(info, indent=1, ensure_ascii=False)


@mcp.tool()
def pdk_devices(pdk: str = "sky130", filter: str = "") -> str:
    """Liệt kê tên thiết bị (subckt) trong PDK. pdk = 'sky130' hoặc 'ihp'. filter: chuỗi lọc, ví dụ 'nfet'."""
    if pdk.startswith("sky"):
        root = PDK_ROOT / "sky130A/libs.ref/sky130_fd_pr/spice"
        names = sorted({p.name.split(".")[0] for p in root.glob("*.spice")})
    else:
        names = set()
        for f in (IHP_NG / "models").glob("*.lib"):
            names |= set(re.findall(r"^\s*\.(?:subckt|model)\s+(\S+)", f.read_text(errors="ignore"), re.M | re.I))
        names = sorted(names)
    names = [n for n in names if filter.lower() in n.lower()]
    return "\n".join(names[:300]) + (f"\n... ({len(names)} tên)" if len(names) > 300 else "")


@mcp.tool()
def ngspice_run(netlist: str, timeout: int = 120, save_vectors: str = "") -> str:
    """Chạy một netlist ngspice ở chế độ batch.

    netlist: toàn bộ netlist; nên có khối .control ... .endc với các lệnh phân tích và meas.
             Dùng {SKY130_LIB} hoặc {IHP_LIB} để include PDK.
    save_vectors: tên vector cách nhau bằng dấu cách (ví dụ 'v(out) i(vdd)'), để đọc lại bằng ngspice_vectors.
    Trả về: run_id, giá trị meas (đã chuyển chữ thường), lỗi, thời gian chạy.
    """
    res = _run(_fill(netlist), timeout, save_vectors.split() or None)
    log = (WORK / res["run_id"] / "log.txt").read_text()
    res["log_tail"] = _trunc(log[-3000:], 3000)
    return json.dumps(res, indent=1, ensure_ascii=False)


@mcp.tool()
def ngspice_sweep(netlist_template: str, param_sets: str, timeout: int = 120) -> str:
    """Chạy một netlist mẫu nhiều lần với các bộ tham số khác nhau (góc công nghệ, kích thước...).

    netlist_template: netlist có chỗ thay {tên}, ví dụ '.lib {SKY130_LIB} {corner}' hoặc 'W={W1}'.
    param_sets: JSON danh sách bộ tham số, ví dụ '[{"corner":"tt","W1":2},{"corner":"ss","W1":2}]'.
    Trả về bảng kết quả meas cho từng bộ.
    """
    sets = json.loads(param_sets)
    rows = []
    for ps in sets[:200]:
        r = _run(_fill(netlist_template, ps), timeout)
        rows.append({"params": ps, "run_id": r["run_id"], "measures": r["measures"],
                     "errors": r["errors"][:3], "seconds": r["seconds"]})
    return json.dumps({"n_runs": len(rows), "rows": rows}, indent=1, ensure_ascii=False)


@mcp.tool()
def ngspice_vectors(run_id: str, max_points: int = 200) -> str:
    """Đọc các vector đã lưu (save_vectors) của một lần chạy, rút gọn còn tối đa max_points điểm."""
    f = WORK / run_id / "vectors.dat"
    if not f.exists():
        return "Không có vectors.dat. Hãy chạy ngspice_run với save_vectors."
    rows = [l.split() for l in f.read_text().splitlines() if l.strip()]
    step = max(1, len(rows) // max_points)
    rows = rows[::step]
    return json.dumps({"n_points": len(rows),
                       "note": "mỗi vector ghi thành cặp cột (trục x, giá trị)",
                       "rows": rows}, ensure_ascii=False)


@mcp.tool()
def run_list(limit: int = 20) -> str:
    """Liệt kê các lần chạy gần nhất với meas và lỗi."""
    out = []
    for d in sorted(WORK.iterdir(), reverse=True)[:limit]:
        r = d / "result.json"
        if r.exists():
            j = json.loads(r.read_text())
            out.append({"run_id": j["run_id"], "measures": j["measures"], "n_errors": len(j["errors"])})
    return json.dumps(out, indent=1, ensure_ascii=False)


@mcp.tool()
def run_log(run_id: str, tail_lines: int = 200) -> str:
    """Xem log ngspice và netlist đã chạy của một lần chạy."""
    d = WORK / run_id
    if not d.exists():
        return "Không tìm thấy run_id."
    log = (d / "log.txt").read_text().splitlines()[-tail_lines:]
    return _trunc("=== netlist ===\n" + (d / "circuit.sp").read_text() + "\n=== log ===\n" + "\n".join(log))


@mcp.tool()
def runs_cleanup(keep: int = 200) -> str:
    """Xóa các thư mục chạy cũ, chỉ giữ lại 'keep' lần gần nhất."""
    ds = sorted(WORK.iterdir(), reverse=True)
    for d in ds[keep:]:
        shutil.rmtree(d, ignore_errors=True)
    return f"Giữ {min(keep, len(ds))}, xóa {max(0, len(ds) - keep)}."


if __name__ == "__main__":
    mcp.run()
