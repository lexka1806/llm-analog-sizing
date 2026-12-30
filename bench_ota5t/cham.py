"""Chạy đúng bộ chấm gốc của một bài, chỉ đổi đường dẫn mạch, thư viện và nơi ghi kết quả.
python cham.py <tên bài> <circuit.spi> [đường dẫn thư viện]"""
import sys,shutil
from pathlib import Path
B=Path(__file__).resolve().parent; t,c=sys.argv[1],Path(sys.argv[2]).resolve()
T=B/"repo/tasks"/t/"tests"; sys.path.insert(0,str(T)); import verify,utils
# đường dẫn có dấu cách và dấu tiếng Việt: chép mạch sang /tmp
import tempfile; w=Path(tempfile.mkdtemp()); shutil.copy(c,w/"circuit.spi")
verify.DESIGN=str(w/"circuit.spi"); verify.MODEL=sys.argv[3] if len(sys.argv)>3 else str(Path.home()/"eda/pdks/sky130_gon/bench.lib.spice")
g=utils.write_results; verify.write_results=lambda ch,**k: g(ch,output=c.parent/"cham",**k)
verify.main()
