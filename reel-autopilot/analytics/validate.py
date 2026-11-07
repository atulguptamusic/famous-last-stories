#!/usr/bin/env python3
"""Independently validate a frozen owner capture; no network calls."""
import argparse, hashlib, json, math
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--run',type=Path)
args=parser.parse_args()
run=(args.run or Path(json.loads((ROOT/'latest.json').read_text())['run'])).resolve()
def read(path):return json.loads((run/path).read_text())
summary=read('summary.json');capture=read('capture.json');checks=[]
def check(label,value):checks.append({'check':label,'pass':bool(value)})
check('Capture explicitly read-only',capture['noExternalWrites'] is True)
check('Both owner collections complete',all(s['ok'] for s in capture['services'].values()) and set(capture['services'])=={'facebook','youtube'})
check('Facebook identity',read('raw/facebook/identity.json')['payload']['id']=='106862918927256')
check('YouTube identity',read('raw/youtube/channel.json')['id']=='UCRkGptwmCfQzKp_wDEYHNzQ')
daily=read('raw/youtube/daily.json')['rows']
check('Unique YouTube daily dates',len(daily)==len({v['day'] for v in daily}))
for name,period in summary['youtube']['periods'].items():
    rows=[r for r in daily if period['start']<=r['day']<=period['end']]
    expected=(datetime.fromisoformat(period['end'])-datetime.fromisoformat(period['start'])).days+1
    check(name+' has full daily coverage',len(rows)==expected)
    for metric in ['views','engagedViews','shares','subscribersGained','subscribersLost']:
        check(name+' '+metric+' independently reconciles',sum(r[metric] for r in rows)==period[metric])
    check(name+' net subscribers',period['netSubscribers']==period['subscribersGained']-period['subscribersLost'])
earned=read('raw/facebook/page/monetization_approximate_earnings.json')
if earned.get('ok') and earned.get('payload',{}).get('data'):
    series=earned['payload']['data'][0]
    check('Facebook money explicitly USD','USD' in series.get('description',''))
    goal=summary['facebook']['earningsGoal'];lo,hi=goal['period']
    rows=[]
    for v in series['values']:
        d=(datetime.fromisoformat(v['end_time']).astimezone(ZoneInfo('America/Los_Angeles')).date()-timedelta(days=1)).isoformat()
        if lo<=d<=hi: rows.append(v['value'])
    check('Facebook money seven full dates',len(rows)==7)
    check('Facebook weekly money independently reconciles',len(rows)==7 and math.isclose(sum(rows),goal['actual7dayTotalUSD'],abs_tol=1e-8))
    check('Daily target gap independently reconciles',len(rows)==7 and math.isclose(50-sum(rows)/7,goal['gapToDailyTargetUSD'],abs_tol=1e-8))
check('Eight unique provisional slots',len(summary['timing']['proposedSlots'])==len(set(summary['timing']['proposedSlots']))==8 and summary['timing']['slotsAreExperiment'])
check('No claimed timing/proxy cause',not summary['timing']['postingHourCausalEffectEstablished'] and not summary['timing']['uploadProxyCausalEffectEstablished'])
for label,rows in [('Facebook',read('raw/facebook/videos.json')),('YouTube',read('raw/youtube/videos.json'))]:
    check(label+' unique inventory IDs',len(rows)==len({r['id'] for r in rows}))
for age,values in summary['facebook']['ageAlignedSnapshots'].items():
    check('Facebook '+age+'h actual-age window',all(abs(r['ageHours']-values['targetAgeHours'])<=values['toleranceHours'] for r in values['rows']))
manifest={str(p.relative_to(run)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((run/'raw').rglob('*.json'))}
result={'status':'PASS' if all(c['pass'] for c in checks) else 'FAIL','checks':checks,'sourceFileCount':len(manifest),'sourceSha256':manifest}
(run/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'status':result['status'],'checks':len(checks),'sourceFiles':len(manifest),'path':str(run/'validation.json')}))
raise SystemExit(0 if result['status']=='PASS' else 1)
