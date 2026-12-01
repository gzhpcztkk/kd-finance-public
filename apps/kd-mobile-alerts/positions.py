"""Manage local tracked lots; an entry never sends an order to a broker."""
from datetime import date
import json,os,re
from pathlib import Path
from engine import TZ
from datetime import datetime

def manage(home):
    path=home/'holdings.json'
    held=json.loads(path.read_text()) if path.exists() else []
    print('本机持仓跟踪；请在实际买入、卖出或修改计划时更新。')
    for h in held:
        print(h['code'],h['entry_day'],h['available'],'股','止损',h['stop'],'目标',h['target'])
    code=input('股票全码（如 600000.SH；留空退出）：').strip().upper()
    if not code:return
    if not re.fullmatch(r'(?:6\d{5}\.SH|[03]\d{5}\.SZ|[489]\d{5}\.BJ)',code):raise ValueError('股票代码无效')
    day=date.fromisoformat(input('该批买入日 YYYY-MM-DD：').strip())
    if day>datetime.now(TZ).date():raise ValueError('买入日不能在未来')
    qty=int(input('仍持有的股数（填 0 移除此批）：'))
    if qty<0:raise ValueError('股数不能为负')
    result=[h for h in held if (h['code'],h['entry_day'])!=(code,day.isoformat())]
    if qty:
        stop=float(input('结构止损价：'));target=float(input('第一目标价：'))
        if not 0<stop<target<1e8:raise ValueError('应满足 0 < 止损 < 目标')
        result.append(dict(code=code,entry_day=day.isoformat(),available=qty,tracking='manual_lot',stop=stop,target=target))
    temp=path.with_suffix('.new');temp.write_text(json.dumps(result,indent=2));temp.chmod(0o600);os.replace(temp,path)
    print('已更新本机跟踪。')
