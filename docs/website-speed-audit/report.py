from pathlib import Path
from collections import defaultdict
from statistics import median
import csv, html, json
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont
import argparse

parser=argparse.ArgumentParser(description='Render measured results without overwriting the preserved baseline.')
parser.add_argument('--input-root',type=Path,required=True,help='Audit harness folder containing results/measurements.jsonl')
parser.add_argument('--output',type=Path,required=True,help='New report destination, separate from the baseline')
arguments=parser.parse_args()
ROOT = arguments.input_root.resolve()
OUTPUT = arguments.output.resolve()
if OUTPUT==Path(__file__).parent.resolve():
    raise SystemExit('Choose a new output folder; the baseline must remain intact.')
OUTPUT.mkdir(parents=True, exist_ok=True)
raw = [json.loads(line) for line in (ROOT/'results/measurements.jsonl').read_text().splitlines() if line.strip()]
# Keep failed, unavailable, and incomplete observations visible. Missing timing
# values stay missing instead of being replaced with synthetic numbers.
for record in raw:
    record.setdefault('http_errors', [])
    record.setdefault('request_failures', [])
    record.setdefault('status', 'unavailable')
raw = [r for r in raw if r['name'] != 'Sign-in / public entry']
public = ROOT/'results/public-measurements.json'
if public.exists(): raw = json.loads(public.read_text()) + raw
for record in raw:
    # Account/settings forms contain password fields inside the authenticated shell.
    if record['status']=='login required' and record.get('mainPresent'):
        record['status']='loaded with errors' if record.get('http_errors') or record.get('request_failures') else 'loaded'
groups = defaultdict(dict)
for row in raw: groups[(row['name'],row['path'])][(row['site'],row['run'])] = row
rows = []
for (name,route), values in groups.items():
    entry = {'page':name,'route':route}
    for site in ('live','local'):
        samples = sorted([v for (s,_),v in values.items() if s==site],key=lambda r:r['run'])
        if not samples: continue
        result = {'samples':len(samples),'cold_s':round(samples[0]['ready_ms']/1000,3),
          'repeat_median_s':round(median(r['ready_ms'] for r in samples[1:])/1000,3) if len(samples)>1 else None,
          'min_s':round(min(r['ready_ms'] for r in samples)/1000,3),'max_s':round(max(r['ready_ms'] for r in samples)/1000,3),
          'cold_transfer_mb':round(samples[0].get('transfer_bytes',0)/1e6,3),
          'statuses':sorted(set(r['status'] for r in samples)),
          'errors':sorted(set(str(e['status'])+' '+e['path'] for r in samples for e in r.get('http_errors',[]))),
          'iframe_checks':[f for r in samples for f in r.get('iframes',[])],
          'unavailable_runs':sum(1 for r in samples if r.get('status') in ('failed','timeout','login required','unavailable'))}
        for field,key in [('ready_ms','median_s'),('fcp_ms','fcp_s'),('lcp_ms','lcp_s'),('load_ms','load_s'),('ttfb_ms','ttfb_s')]:
            result[key]=round(median(r.get(field,0) or 0 for r in samples)/1000,3)
        entry[site]=result
    rows.append(entry)
method = 'Desktop Chrome, 1440x1000, three sequential full-navigation runs per screen. First run clears browser cache, then two repeats. No CPU/network throttling. Settled time includes 650 ms request quiet and 450 ms top-page DOM quiet. Frame requests are included; frame visual readiness is separately checked.'
scope = 'Local preview uses the production frontend build at 127.0.0.1:5183 and forwards normal API calls to the existing local service. It does not run a separate backend from the source checkout. Live reports 2026.025; source frontend reports 25; existing local service reports 2026.025. Hosting, relay and versions all affect the comparison.'
summary={'generated_at':datetime.now().isoformat(timespec='seconds'),'method':method,'local_scope':scope,'not_tested':['Student-only portal (owner requested exclusion)','Separate teacher-account permission scope; teacher screens use administrator preview','Saved Studio/PDF editors when no saved example link was available','Bulk scorecard printing and PDF generation (actions not triggered)','Every individual record; representative available records only','Mobile or simulated slow-network performance'],'rows':rows}
(OUTPUT/'page-speed-results.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
fields=['page','route']+[site+'_'+field for site in ('live','local') for field in ('samples','median_s','cold_s','repeat_median_s','fcp_s','lcp_s','load_s','ttfb_s','cold_transfer_mb','statuses','errors')]
with (OUTPUT/'page-speed-results.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
    for row in rows:
        flat={'page':row['page'],'route':row['route']}
        for site in ('live','local'):
            for field,value in row.get(site,{}).items():
                key=site+'_'+field
                if key in fields:flat[key]='; '.join(value) if isinstance(value,list) else value
        writer.writerow(flat)
def fmt(value):return '—' if value is None else format(value,'.2f')
def notes(row):
    out=[]
    for site in ('live','local'):
        result=row.get(site)
        if not result:out.append(site+': untested');continue
        if result['samples']<3:out.append(site+': incomplete')
        if result.get('unavailable_runs'):out.append(site+': '+str(result['unavailable_runs'])+' unavailable run(s)')
        if result['errors']:out.append(site+': '+', '.join(result['errors']))
        if any(s!='loaded' for s in result['statuses']):out.append(site+': '+', '.join(result['statuses']))
        if any(f.get('loading') for f in result['iframe_checks']):out.append(site+': frame needs review')
    return '; '.join(out) or 'Loaded without request errors'
for entry in rows:
    for site in ('live','local'):
        for frame in entry.get(site,{}).get('iframe_checks',[]):
            if 0 < frame.get('body_chars',0) < 250:
                frame['loading']=True
ranked=sorted(rows,key=lambda r:r.get('live',{}).get('median_s',0),reverse=True)
maximum=max(1,max((max(r.get('live',{}).get('median_s',0),r.get('local',{}).get('median_s',0)) for r in rows),default=1))*1.05
table=[];bars=[]
for row in ranked:
    a=row.get('live',{});b=row.get('local',{});note=notes(row)
    table.append('<tr><td>'+html.escape(row['page'])+'<small>'+html.escape(row['route'])+'</small></td>'+''.join('<td>'+fmt(v)+'</td>' for v in [a.get('median_s'),b.get('median_s'),a.get('cold_s'),b.get('cold_s'),a.get('fcp_s'),b.get('fcp_s'),a.get('lcp_s'),b.get('lcp_s')])+'<td>'+html.escape(note)+'</td></tr>')
    bar='<div class="barrow" data-name="'+html.escape(row['page'].lower())+'"><label>'+html.escape(row['page'])+(' †' if note!='Loaded without request errors' else '')+'</label><div class="pair">'
    for site in ('live','local'):
        value=row.get(site,{}).get('median_s')
        if value is not None:bar+='<div class="bar '+site+'" style="width:'+str(value/maximum*90)+'%"><span>'+fmt(value)+' s</span></div>'
    bars.append(bar+'</div></div>')
template='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Website loading-speed chart</title>
<style>*{box-sizing:border-box}body{font:15px system-ui,sans-serif;color:#182c43;background:#f4f7fb;margin:0}header{background:#152c46;color:white;padding:30px}main{max-width:1600px;margin:auto;padding:25px}h1{margin:0 0 10px;font-size:30px}p{line-height:1.65}.cards{display:flex;gap:16px;flex-wrap:wrap}.card{flex:1;background:white;border:1px solid #dce5ef;padding:18px;min-width:200px;border-radius:8px}.card strong{display:block;font-size:28px;color:#166c88}.legend{display:flex;gap:25px}.legend b{padding:4px 12px;color:white;background:#166c88}.legend b.local{background:#b86a10}input{font:inherit;padding:10px;width:330px;max-width:100%;border:1px solid #a5b6c8;border-radius:5px}.chart{background:white;padding:20px;margin-top:20px;border:1px solid #dce5ef}.barrow{display:flex;gap:15px;align-items:center;min-height:51px}.barrow label{width:260px;flex-shrink:0;font-size:13px}.pair{flex:1;min-width:100px}.bar{height:16px;background:#166c88;margin:3px 0;min-width:2px;position:relative}.bar.local{background:#ed9a38}.bar span{position:absolute;left:100%;padding-left:7px;white-space:nowrap;font-size:11px;line-height:16px}.overflow{overflow:auto}table{border-collapse:collapse;width:100%;background:white;font-size:13px}th,td{padding:11px 8px;text-align:right;border-bottom:1px solid #dce5ef;vertical-align:top}th:first-child,td:first-child,th:last-child,td:last-child{text-align:left}thead{background:#e7eef6}td small{display:block;font-size:11px;color:#63778e;max-width:260px;overflow-wrap:anywhere}details{padding:20px;background:white;margin:20px 0}a{color:#166c88}footer{color:#52677d;padding:20px 0}@media(max-width:650px){.barrow label{width:135px;font-size:11px}.chart{padding:10px}}</style>
<header><h1>Whole-website loading-speed chart</h1>Live website vs. local preview · Desktop Chrome · Three runs per page type · Seconds; lower is faster</header><main>
<div class="cards"><div class="card">Page types<strong>COUNT</strong></div><div class="card">Live median across pages<strong>LIVEMED s</strong></div><div class="card">Local median across pages<strong>LOCALMED s</strong></div><div class="card">Pages needing review<strong>ISSUES</strong></div></div>
<p><b>Settled time:</b> requests finish and stay quiet for 0.65 seconds, and the top-page content stops changing briefly. The quiet check is included. <b>FCP:</b> first visible content. <b>LCP:</b> largest visible content observed on the top page. Embedded-frame paint is not included in top-page LCP.</p>
<p class="legend"><b>Live website</b><b class="local">Local frontend preview</b></p><label>Filter pages <input id="filter" placeholder="Page name or route"></label><p>Sorted by slowest live median. † = request error, timeout, access issue, or missing measurement.</p><div class="chart">BARS</div>
<h2>Complete measurement table</h2><p><a href="page-speed-results.csv">Download CSV</a> · <a href="page-speed-results.json">Detailed results</a> · <a href="page-speed-chart.png">Full chart image</a></p><div class="overflow"><table><thead><tr><th>Page / route</th><th>Live median</th><th>Local median</th><th>Live first</th><th>Local first</th><th>Live FCP</th><th>Local FCP</th><th>Live LCP</th><th>Local LCP</th><th>Result / caveat</th></tr></thead><tbody>TABLE</tbody></table></div>
<details open><summary><b>Method and limitations</b></summary><p>METHOD</p><p>SCOPE</p><p>Read-only page navigation. No exam creation, saves, imports, reset actions, sync transfers or PDF-generation actions were triggered. Student-only portal timing requires a separate student login. Record-dependent pages use a representative available record, not every student or exam.</p><p>Desktop lab test on this computer and connection. No mobile/CPU/network throttling. Three runs are not enough for reliable production p95 or field Core Web Vitals. Periodic polling can lengthen the quiet check. Error pages are flagged even when they finish quickly. Timings of the two versions cannot be attributed solely to code changes.</p></details><footer>Generated DATE. No passwords, session tokens or student names are included.</footer></main>
<script>document.getElementById('filter').addEventListener('input',function(){var q=this.value.toLowerCase();document.querySelectorAll('.barrow').forEach(function(x){x.hidden=!x.dataset.name.includes(q);x.style.display=x.hidden?'none':'flex'});document.querySelectorAll('tbody tr').forEach(function(x){x.hidden=!x.textContent.toLowerCase().includes(q)})});</script></html>'''
replacements={'COUNT':str(len(rows)),'LIVEMED':fmt(median(r['live']['median_s'] for r in rows if 'live' in r)),'LOCALMED':fmt(median(r['local']['median_s'] for r in rows if 'local' in r)),'ISSUES':str(sum(notes(r)!='Loaded without request errors' for r in rows)),'BARS':''.join(bars),'TABLE':''.join(table),'METHOD':html.escape(method),'SCOPE':html.escape(scope),'DATE':summary['generated_at']}
for key,value in replacements.items():template=template.replace(key,value)
(OUTPUT/'index.html').write_text(template,encoding='utf-8')
width=1750;top=165;rh=49;height=top+len(ranked)*rh+100
image=Image.new('RGB',(width,height),'white');draw=ImageDraw.Draw(image)
font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',17);small=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',14);bold=ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf',30)
draw.text((35,22),'Website loading speed — live vs. local preview',font=bold,fill='#182c43')
draw.text((35,70),'Median of 3 full-page navigations; seconds; lower is faster. Includes 0.65-second request-quiet check.',font=font,fill='#52677d')
draw.rectangle((35,109,53,125),fill='#166c88');draw.text((61,105),'Live website',font=font,fill='#182c43');draw.rectangle((220,109,238,125),fill='#ed9a38');draw.text((246,105),'Local frontend preview',font=font,fill='#182c43')
draw.text((width-525,109),'† Request/access issue — see complete report',font=small,fill='#a33428')
left=385;cw=width-left-130
for tick in range(6):
    x=left+cw*tick/5;draw.line((x,top-15,x,height-85),fill='#e3eaf1');draw.text((x,top-35),fmt(maximum*tick/5),font=small,fill='#52677d')
for i,row in enumerate(ranked):
    y=top+i*rh;draw.text((35,y+7),row['page']+(' †' if notes(row)!='Loaded without request errors' else ''),font=font,fill='#182c43')
    for j,site in enumerate(('live','local')):
        value=row.get(site,{}).get('median_s')
        if value is None:continue
        length=value/maximum*cw;yy=y+j*19
        draw.rounded_rectangle((left,yy,left+length,yy+15),radius=2,fill='#166c88' if site=='live' else '#ed9a38');draw.text((left+length+7,yy-3),fmt(value),font=small,fill='#182c43')
draw.text((35,height-62),'Local = production frontend + existing local service. Hosting, relay, versions and cache affect the comparison.',font=small,fill='#52677d')
draw.text((35,height-37),'Desktop test on this connection. Not production p95; not every record or student role was tested.',font=small,fill='#52677d')
image.save(OUTPUT/'page-speed-chart.png')
print(json.dumps({'pages':len(rows),'samples':len(raw),'output':str(OUTPUT)}))
