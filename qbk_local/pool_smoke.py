"""Read present-day finalized balances for two captured historical benchmark pools."""
import argparse
import json
import time
from pathlib import Path
from pool_reserves import ReserveInspector
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);a=p.parse_args()
    data=json.loads((Path(__file__).resolve().parents[1]/"tests/regression/raw_graduated_markets_from_getaccountinfo.json").read_text())
    rows=[]
    for label,x in data.items():
        r=ReserveInspector().inspect({"mint":x["mint"],"pool":x.get("pool",x.get("cpmm_pool"))})
        rows.append({"benchmark":label,**r});time.sleep(1)
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(rows,indent=2))
    print("QBK POOL LIVE "+json.dumps(rows),flush=True)
    # Missing/deactivated benchmark pools are reported; never substituted with fixture data.
    assert any(r["status"]=="RESERVE_OBSERVED" for r in rows),"no actual pool snapshot available"
if __name__=="__main__":main()
