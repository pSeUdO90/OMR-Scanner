from pathlib import Path
import json,csv,statistics,html
from PIL import Image,ImageDraw,ImageFont
root=Path('E:/OMR Software/omr-scanner/docs/website-speed-audit/implementation')
source=Path('E:/OMR Software/website-speed-audit-tools/after-20261222')
baseline=json.loads((root.parent/'page-speed-results.json').read_text())
raw=[json.loads(x) for x in (source/'measurements.jsonl').read_text().splitlines() if x]
nav=[json.loads(x) for x in (source/'navigation.jsonl').read_text().splitlines() if x] if (source/'navigation.jsonl').exists() else []
def median(values):
 values=[v for v in values if isinstance(v,(int,float))]
 return round(statistics.median(values),3) if values else None
rows=[]
for original in baseline['rows']:
 row={'page':original['page'],'route':original['route'],'before':{k:original[k] for k in ('live','local')},'after':{}}
 for site in ('live','local'):
  samples=[r for r in raw if r['site']==site and r['name']==row['page']]
  times=[r.get('ready_ms')/1000 for r in samples if r.get('ready_ms') is not None and r['status'] not in ('failed','excluded_feature_scope')]
  flags=set(r['status'] for r in samples if r['status'] not in ('loaded','public_signin'))
  if any(r.get('http_errors') for r in samples):flags.add('http_errors')
  if any(r.get('request_failures') for r in samples):flags.add('request_failures')
  if any(r.get('empty_state') for r in samples):flags.add('empty_state')
  if any(r.get('permission_blocked') for r in samples):flags.add('permission_blocked')
  if len(samples)!=3:flags.add('incomplete_sample_count')
  frames=[f for r in samples for f in r.get('iframes',[])]
  if any(f.get('loading') or f.get('unavailable') for f in frames):flags.add('frame_incomplete')
  if frames and any(f.get('body_chars',9999)<300 for f in frames):flags.add('empty_or_selection_frame')
  if row['page']=='Teacher dashboard preview':flags.add('not_populated_teacher_dashboard')
  after={'samples':len(samples),'median_s':median(times),'cold_s':samples[0].get('ready_ms')/1000 if samples and samples[0].get('ready_ms') is not None else None,'repeat_median_s':median([r.get('ready_ms')/1000 for r in samples[1:] if r.get('ready_ms') is not None and r['status']!='failed']),'fcp_s':median([r.get('fcp_ms')/1000 for r in samples if r.get('fcp_ms') is not None]),'lcp_s':median([r.get('lcp_ms')/1000 for r in samples if r.get('lcp_ms') is not None]),'requests':median([r.get('requests') for r in samples]),'cold_transfer_bytes':samples[0].get('transfer_bytes') if samples else None,'statuses':sorted(set(r['status'] for r in samples)),'flags':sorted(flags),'errors':sorted(set(str(e['status'])+' '+e['path'] for r in samples for e in r.get('http_errors',[]))),'useful_content_s':None,'navigation':[r for r in nav if r['site']==site and r['name']==row['page']],'raw':samples}
  after['ttfb_s']=median([r.get('ttfb_ms')/1000 for r in samples if r.get('ttfb_ms') is not None])
  after['transfer_bytes']=median([r.get('transfer_bytes') for r in samples])
  after['repeat_transfer_bytes']=median([r.get('transfer_bytes') for r in samples[1:]])
  after['clean_load']=len(samples)==3 and not flags
  row['after'][site]=after
 rows.append(row)
method={'viewport':'1440x1000','browser':'Chrome; after headless, original baseline included visible browser runs','full_navigation':'First run clears browser cache; two repeat full navigations. 650 ms request quiet and 450 ms top-page DOM quiet.','environment':'Local updated frontend serves dist on 5183 and forwards existing 2026.025 backend on 5185. Live remains 2026.025. Source v26 backend changes are not deployed.','limitations':['Local signed-in visits have branding metadata 404; Students also has workspace-preview 404; signed-out local branding returns 401. None are clean successes.','Question Bank was excluded in this measurement pass (six excluded observations); authorized source feature work remains preserved. Student portal excluded.','Teacher dashboard short frame is selection/empty state, not populated teacher scope.','Useful-content full-navigation metric not collected by baseline harness; remains null. Navigation useful_ms is early-visible heuristic and may include prior route content; not validated readiness.','Frame bytes omitted by parent Performance API; top-page LCP excludes frame paint.','No claims of causal frontend/backend improvements from temporal comparisons.','Initial local connection-refused attempts retained externally in measurements.jsonl.first-attempt and excluded from replacement local timing statistics.']}
payload={'methodology':method,'page_types':52,'full_rows':len(raw),'navigation_rows':len(nav),'rows':rows}
(root/'before-after.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
fields=['page','route','site','before_median_s','after_median_s','cold_s','repeat_median_s','fcp_s','lcp_s','ttfb_s','requests','cold_transfer_bytes','transfer_bytes','repeat_transfer_bytes','clean_load','flags','errors','navigation_status','navigation_s']
with (root/'before-after.csv').open('w',encoding='utf-8-sig',newline='') as stream:
 writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
 for row in rows:
  for site in ('live','local'):
   a=row['after'][site];n=a['navigation'];writer.writerow({'page':row['page'],'route':row['route'],'site':site,'before_median_s':row['before'][site].get('median_s'),'after_median_s':a['median_s'],**{k:a.get(k) for k in ['cold_s','repeat_median_s','fcp_s','lcp_s','ttfb_s','requests','cold_transfer_bytes','transfer_bytes','repeat_transfer_bytes','clean_load']},'flags':'; '.join(a['flags']),'errors':'; '.join(a['errors']),'navigation_status':n[0]['status'] if n else 'not_measured','navigation_s':n[0].get('ready_ms',0)/1000 if n and n[0].get('ready_ms') is not None else None})
body=[]
for row in rows:
 cells=['<td>'+html.escape(row['page'])+'<small>'+html.escape(row['route'])+'</small></td>']
 for site in ('live','local'):
  a=row['after'][site];cells.append('<td>'+str(row['before'][site].get('median_s'))+'</td><td>'+str(a['median_s'])+'<small>'+html.escape('; '.join(a['flags']) or 'clean')+'</small></td>')
 body.append('<tr>'+''.join(cells)+'</tr>')
(root/'index.html').write_text('<!doctype html><meta charset="utf-8"><title>Measured speed comparison</title><style>body{font:14px system-ui;max-width:1500px;margin:30px auto;padding:20px;color:#182c43}table{border-collapse:collapse;width:100%}td,th{padding:9px;border-bottom:1px solid #ddd;text-align:left}small{display:block;color:#a04c13}img{max-width:100%}</style><h1>Measured loading-speed comparison</h1><p>52 page types;312 full-navigation rows. Flagged times are observations, not successful-load gains. Local branding returns 401/404; Students also has endpoint 404. Backend is unchanged. Live 503 reproduced before the separate bridge fix.</p><p><a href="before-after.csv">CSV</a> · <a href="before-after.json">Detailed JSON</a> · <a href="before-after.png">Chart</a></p><ul>'+''.join('<li>'+html.escape(x)+'</li>' for x in method['limitations'])+'</ul><table><tr><th>Page</th><th>Before live</th><th>After live</th><th>Before local</th><th>After local</th></tr>'+''.join(body)+'</table><img src="before-after.png">',encoding='utf-8')
font=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',13);small=ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf',11)
image=Image.new('RGB',(1600,120+52*65),'white');draw=ImageDraw.Draw(image)
draw.text((20,15),'Measured before / after loading:52 page types — seconds; flagged observations are not clean successes',font=font,fill='#182c43')
draw.text((20,42),'Blue:before live | Cyan:after live | Orange:before local | Brown:after local. Local branding404; live503 reproduced.',font=small,fill='#a04c13')
maximum=max([r['after'][s]['median_s'] or 0 for r in rows for s in ('live','local')]+[r['before'][s].get('median_s') or 0 for r in rows for s in ('live','local')])
for index,row in enumerate(rows):
 y=90+index*65;draw.text((15,y),row['page'],font=font,fill='#182c43')
 for j,(phase,site,color) in enumerate([('before','live','#1b4c80'),('after','live','#25a4b5'),('before','local','#e6972b'),('after','local','#985420')]):
  val=row[phase][site].get('median_s'); yy=y+j*14
  if val is None:draw.text((390,yy),'excluded/unavailable',font=small,fill='#a04c13');continue
  end=390+int(850*val/maximum);draw.rectangle((390,yy,end,yy+9),fill=color);flag=phase=='after' and bool(row['after'][site]['flags']);draw.text((1260,yy-3),f'{val:.3f}'+(' FLAGGED' if flag else ''),font=small,fill='#a04c13' if flag else '#182c43')
image.save(root/'before-after.png')
print(json.dumps({'rows':len(rows),'full_samples':len(raw),'navigation_rows':len(nav)}))

svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="3500"><rect width="100%" height="100%" fill="white"/><text x="20" y="25">Measured before/after: flagged observations are not clean successes</text>']
for index,row in enumerate(rows):
 y=90+index*65
 svg.append('<text x="15" y="%s" font-size="13">%s</text>'%(y+10,html.escape(row['page'])))
 for j,(phase,site,color) in enumerate([('before','live','#1b4c80'),('after','live','#25a4b5'),('before','local','#e6972b'),('after','local','#985420')]):
  val=row[phase][site].get('median_s');yy=y+j*14;flag=bool(row[phase][site].get('flags') or row[phase][site].get('errors'))
  if val is None:continue
  svg.append('<rect x="390" y="%s" width="%.2f" height="9" fill="%s"/><text x="1260" y="%s" font-size="11">%.3f%s</text>'%(yy,850*val/maximum,color,yy+10,val,' FLAGGED' if flag else ''))
svg.append('</svg>')
(root/'before-after.svg').write_text(''.join(svg),encoding='utf-8')
