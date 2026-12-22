import json, re, unicodedata
from datetime import datetime, timezone
from urllib.request import urlopen, Request
import xml.etree.ElementTree as ET
from pathlib import Path

URL = "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-greece"
def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s.lower()) if not unicodedata.combining(c))
def local(e): return e.tag.split('}')[-1]
def val(e, name):
    return next((x.text.strip() for x in e if local(x)==name and x.text), '')
def dt(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: raise ValueError('Missing timezone')
    return d
def region(s):
    s=norm(s)
    return bool(re.search(r'ιεραπετρ|ierapetra|λασιθ|lasithi|lassithi|κρητ|crete|kriti',s)) and not bool(re.search(r'δυτικ|western|west crete|χανι|chania|ρεθυμ|rethym',s))
def parse(root, now):
    if local(root)!='feed': raise ValueError('Unexpected feed format')
    out=[]
    for e in root:
        if local(e)!='entry': continue
        area=val(e,'areaDesc')
        if not area: raise ValueError('Missing areaDesc')
        if not region(area): continue
        if val(e,'status').lower() not in ('','actual'): continue
        if val(e,'msgType').lower() in ('cancel','ack','error'): continue
        start=val(e,'onset') or val(e,'effective')
        end=val(e,'expires')
        if not start or not end: raise ValueError('Missing warning validity')
        if dt(end)<=now: continue
        awareness=val(e,'awareness_level')
        level=awareness.split(';')[0].strip()
        if level=='1': continue
        if level not in ('2','3','4'):
            level={'moderate':'2','severe':'3','extreme':'4'}.get(val(e,'severity').lower(),'')
        if not level: raise ValueError('Unknown warning level')
        out.append(dict(id=val(e,'id'),area=area,level=int(level),start=start,end=end,title=val(e,'event') or val(e,'title'),description=val(e,'description')))
    return sorted(out,key=lambda a:(-a['level'],a['start']))
if __name__=='__main__':
    now=datetime.now(timezone.utc)
    with urlopen(Request(URL,headers={'User-Agent':'IerapetraWeather/1.0'}),timeout=30) as r:
        root=ET.fromstring(r.read())
    alerts=parse(root,now)
    Path('alerts.json').write_text(json.dumps({'updated':now.isoformat(),'alerts':alerts},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'{len(alerts)} relevant warnings')
