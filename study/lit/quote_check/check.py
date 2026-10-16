import csv, re, subprocess, hashlib, html, json, sys, os
SKIP={'kim2019functionbench','vswarm2026github','jonas2019cloud','meng2026talaria','google2026functions','google2026sandboxes','vhive2026github','aws2026microvms','microsoft2026sessions'}
rows=[r for r in csv.DictReader(open('/home/bita/Master/Misfit/study/lit/serverless_practice.csv'))
      if r['kind']!='trace' and r['bibkey'] not in SKIP and r['isolation']!='none-or-unspecified']
def norm(t):
    t=html.unescape(t)
    t=t.replace('­','').replace('ﬁ','fi').replace('ﬂ','fl').replace('ﬀ','ff').replace('ﬃ','ffi')
    t=re.sub(r'[‘’‛′`]',"'",t); t=re.sub(r'[“”„″]','"',t)
    t=re.sub(r'[‐-―−]','-',t)
    t=re.sub(r'-\s*\n\s*','',t)               # de-hyphenate line breaks
    t=re.sub(r'\s+',' ',t).lower()
    return t
def text_of(url):
    f='cache_'+hashlib.md5(url.encode()).hexdigest()
    if not os.path.exists(f):
        subprocess.run(['curl','-sL','--max-time','60','-A','Mozilla/5.0','-o',f,url])
    raw=open(f,'rb').read()
    if raw[:5]==b'%PDF-':
        return subprocess.run(['pdftotext','-q',f,'-'],capture_output=True).stdout.decode('utf8','ignore')
    s=raw.decode('utf8','ignore'); s=re.sub(r'(?is)<(script|style).*?</\1>',' ',s); return re.sub(r'<[^>]+>',' ',s)
out=[]
for r in rows:
    try: page=norm(text_of(r['evidence_url']))
    except Exception as e: page=''
    segs=[norm(s).strip(' .,;"\'') for s in re.split(r'\.\.\.|…|\[\.\.\.\]',r['evidence_quote'])]
    segs=[s for s in segs if len(s)>=12]
    found=[s in page for s in segs]
    out.append({'key':r['bibkey'],'ok':bool(segs) and all(found),'n':len(segs),'hit':sum(found),'pagelen':len(page),'url':r['evidence_url']})
json.dump(out,open('result.json','w'),indent=1)
print('rows',len(out),'all segments found',sum(o['ok'] for o in out))
for o in out:
    if not o['ok']: print('  MISS',o['key'],f"{o['hit']}/{o['n']}",'pagelen',o['pagelen'],o['url'][:90])
