# LLM agent + evolutionary optimizers for analog sizing (SKY130, ngspice)

Small, reproducible experiments on one question: **what does an LLM agent add to a numerical optimizer when sizing an analog circuit, and does the result survive independent verification?**

Everything uses open tools: SKY130, ngspice, pymoo. All results are simulations. The code was written with substantial help from AI coding agents, and the "LLM agent" in the experiments was Claude.

## Results: five-transistor OTA

Minimize worst-corner power, subject to A0 ≥ 43.5 dB, UGB ≥ 20 MHz and PM ≥ 60° at five process corners.

| Method | Power (µW) | Simulations |
|---|---|---|
| LLM agent alone (1 run) | 26.99 | 85 |
| FDDE, random start (5 runs) | 27.70 ± 0.70 | 10,100 per run |
| DE, F = CR = 0.5 (5 runs) | 28.99 ± 2.64 | 10,100 per run |
| DE, F = 0.8, CR = 0.9 (5 runs) | 28.76 ± 4.52 | 10,100 per run |
| LLM agent, then FDDE (5 runs) | 26.62 ± 0.09 | 85 + 10,100 per run |
| LLM agent, then DE 0.8/0.9 (5 runs) | 26.54 ± 0.05 | 85 + 10,100 per run |

± is the standard deviation over the listed runs.

![Convergence](sizing/ket_qua/fdde/hoi_tu_fdde.png)

- **The starting point mattered more than the optimizer.** From the agent's designs, FDDE and DE are nearly equal.
- **Nominal optimization was not enough.** In Monte Carlo (200 simulated chips, five corners), the agent's design passed on 51.5 % of chips and an agent-then-DE design on 46.5 %. With mismatch inside the loop, yield rose to 99.5–100 % at similar power.

## Limits

- The agent ran once, on a simple circuit, after it had seen the solution of an easier version of the problem.
- Five runs per optimizer are too few for strong statistical claims.
- Each simulation is cheap here (about 0.1 s), so DE is still faster in wall-clock time.
- FDDE is my own re-implementation from the paper below. It may differ from the authors' code; choices the paper leaves open are listed in `sizing/fdde.py`.

## Contents

| Folder | What it holds |
|---|---|
| `ngspice_mcp/` | MCP server that lets an AI agent run ngspice, sweep corners, read waveforms and count simulations |
| `sizing/` | DE, FDDE, Monte Carlo and yield-aware sizing, saturation checks; raw logs in `sizing/ket_qua/` |
| `bench_ota5t/` | One task of [Analog Design Bench](https://github.com/Arcadia-1/analog-design-bench), 7/7 public checks, run locally |

Code comments and some file names are in Vietnamese. `sizing/ket_qua/llm/nhat_ky.csv` is the agent's log, with a reason for every design.

## Run

Needs ngspice, the SKY130 PDK under `$PDK_ROOT` and Python with `numpy matplotlib pymoo mcp`.

```bash
export PDK_ROOT=~/eda/pdks NGSPICE=$(which ngspice)
python sizing/tao_lib_gon.py          # reduced SKY130 library, about 160x faster to load
python ngspice_mcp/test_server.py
python sizing/de_ota.py --pop 20 --gen 30 --seed 1
```

## Reference

T. Hoang, G. H. Duong, "Feedback-Driven Differential Evolution Model for Device Sizing Optimization in Analog Circuit Design", *IEEE Access*, vol. 14, 2026. [DOI 10.1109/ACCESS.2026.3676156](https://doi.org/10.1109/ACCESS.2026.3676156)

This project is not affiliated with the authors of the paper or of Analog Design Bench.

## License

MIT for the code in this repository. Analog Design Bench content is not included and keeps its own license.
