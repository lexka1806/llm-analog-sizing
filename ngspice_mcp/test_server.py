"""Chạy thử các công cụ của MCP ngspice mà không cần Claude.

Chạy trong WSL:  python test_server.py
"""
import json
from pathlib import Path

import server

here = Path(__file__).parent
print(server.pdk_list())
print(server.pdk_devices("sky130", "nfet_01v8")[:300])

ota = (here / "examples/ota5t_sky130.sp").read_text()
base = {"corner": "tt", "Win": 4, "Lin": 0.5, "Wload": 4, "Wtail": 2, "Ibias": "10u"}
r = json.loads(server.ngspice_run(server._fill(ota, base), save_vectors="v(out)"))
print("run:", r["run_id"], r["measures"], r["errors"])

sets = [dict(base, corner=c) for c in ("tt", "ss", "ff", "sf", "fs")]
s = json.loads(server.ngspice_sweep(ota, json.dumps(sets)))
for row in s["rows"]:
    m = row["measures"]
    print(f'{row["params"]["corner"]}: A0={m.get("a0_db", float("nan")):.1f} dB  '
          f'UGB={m.get("ugb", float("nan"))/1e6:.2f} MHz  PM={m.get("pm", float("nan")):.1f} deg  '
          f'P={m.get("p_uw", float("nan")):.1f} uW  err={row["errors"]}')

v = json.loads(server.ngspice_vectors(r["run_id"], 5))
print("vectors:", v["n_points"], v["rows"][:2])
