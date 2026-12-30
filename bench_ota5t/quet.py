"""Quét kích thước OTA 5T trên đủ 27 điểm PVT bằng testbench gốc. Ghi mọi lần thử vào nhat_ky.csv."""
import sys,csv,itertools,os,tempfile,time
from pathlib import Path
from multiprocessing import Pool
H=Path(__file__).resolve().parent; sys.path.insert(0,str(H/"repo/tasks/sky130-ota-5t-gain40-pm60-noise50uv-pvt/tests"))
import verify
verify.MODEL=str(Path.home()/"eda/pdks/sky130_gon/bench.lib.spice")
DIEM=[('tt',1.8,27),('ss',1.62,-40),('ss',1.62,125),('ff',1.98,125)]  # sàng lọc; bản nộp chấm đủ 27 điểm
def nl(p):
    k,Lt,Wn,Ln,Wp,Lp,pt=p; nf=lambda w:max(1,int(-(-w//5)))
    d=f"""* OTA 5 transistor
.subckt ota_5t vss ibias vdd vinn vinp vout
XB  ibias ibias vss vss sky130_fd_pr__nfet_01v8_lvt l={Lt} w=20 nf=4
XT  s     ibias vss vss sky130_fd_pr__nfet_01v8_lvt l={Lt} w={20*k:g} nf={nf(20*k)}
X1  x     vinp  s   vss sky130_fd_pr__nfet_01v8_lvt l={Ln} w={Wn} nf={nf(Wn)}
X2  vout  vinn  s   vss sky130_fd_pr__nfet_01v8_lvt l={Ln} w={Wn} nf={nf(Wn)}
X3  x     x     vdd vdd sky130_fd_pr__pfet_01v8{pt} l={Lp} w={Wp} nf={nf(Wp)}
X4  vout  x     vdd vdd sky130_fd_pr__pfet_01v8{pt} l={Lp} w={Wp} nf={nf(Wp)}
.ends ota_5t
"""
    if pt.startswith("sc"):   # self-cascode: PMOS thuong (phia VDD) + PMOS LVT, chung cuc cong
        Lc,Wc=map(float,pt[2:].split("/")); i=d.index("X3 ")
        d=d[:i]+"".join(f"""X{n}A m{n} x vdd vdd sky130_fd_pr__pfet_01v8 l={Lp} w={Wp} nf={nf(Wp)}
X{n}B {o} x m{n} vdd sky130_fd_pr__pfet_01v8_lvt l={Lc} w={Wc:g} nf={nf(Wc)}
""" for n,o in ((3,"x"),(4,"vout")))+".ends ota_5t\n"
    return d
def ev(p):
    f=tempfile.NamedTemporaryFile("w",suffix=".spi",delete=False); f.write(nl(p)); f.close(); verify.DESIGN=f.name
    try: r=verify.run_pvt(DIEM)
    finally: os.unlink(f.name)
    try: return p,[min(x["dc_gain_db"] for x in r),min(x["ugb_hz"] for x in r)/1e6,min(x["phase_margin_deg"] for x in r),max(x["power_w"] for x in r)*1e3,max(x["input_noise_vrms"] for x in r)*1e6,min(r,key=lambda x:x["dc_gain_db"])["name"],min(r,key=lambda x:x["ugb_hz"])["name"]]
    except Exception: return p,None
def chay(G):
    t=time.time(); 
    with Pool(8) as P: R=P.map(ev,G,chunksize=1)
    with open(H/"nhat_ky.csv","a",newline="") as f:
        w=csv.writer(f); [w.writerow([*p,*(m or ["loi"])]) for p,m in R]
    R=[r for r in R if r[1]]; R.sort(key=lambda r:-(min(0,r[1][0]-40.3)*3+min(0,r[1][1]-103)/5+min(0,r[1][2]-61)+min(0,.49-r[1][3])*100))
    print(len(G),"mach,",round(time.time()-t),"s"); [print(p,[round(x,2) if isinstance(x,float) else x for x in m]) for p,m in R[:10]]
    return R
if __name__=="__main__":
    G=[eval(a) for a in sys.argv[1:]]; chay(list(itertools.product(*G)))
