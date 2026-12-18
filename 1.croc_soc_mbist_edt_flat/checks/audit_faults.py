"""Cross-check Tessent fault representatives and their EQ members against full statistics."""
import re, sys, gzip, csv, json
from pathlib import Path
from collections import Counter
root = Path(sys.argv[1])
for kind, step in [('stuck','step5a'), ('transition','step5b')]:
    log = (root/'flow_logs'/(step+'.log')).read_text(errors='replace')
    src, = (root/'tsdb_outdir'/'logic_test_cores').glob('*/*/*_'+kind+'.faults.gz')
    counts, reps, groups = Counter(), Counter(), Counter()
    code = None
    with gzip.open(str(src),'rt') as f, open(kind+'_faults.tsv','w',newline='') as out:
        table = csv.writer(out,delimiter='\t',lineterminator='\n')
        table.writerow(['class','role','identifier','location','rep_id','rep_location'])
        for line in f:
            match = re.match(r'^\s*([01]),\s*([A-Z.0-9_]+),\s+"(.+)";',line)
            if not match:
                continue
            value, typ, pin = match.groups()
            if typ != 'EQ':
                code = typ
                ident = value
                loc = pin
                reps[code] += 1
            if not code:
                raise ValueError('EQ before representative')
            counts[code] += 1
            if code.startswith(('UC','UO','AU','PU')):
                table.writerow([code, 'EQ' if typ=='EQ' else 'REP',value,pin,ident,loc])
                if code.endswith(('.EAB','.AAB')) or code == 'AU':
                    group = '/'.join(pin.strip('/').split('/')[:5])
                    groups[code+' '+group] += 1
    total = sum(counts.values())
    expected = int(re.search(r'FU \(full\)\s+(\d+)',log)[1])
    if total != expected:
        raise ValueError((kind,total,expected))
    main = Counter()
    for k,v in counts.items():
        main[k.split('.')[0]] += v
    for k,v in main.items():
        value = int(re.search(r'^  '+k+r' \([a-z_]+\)\s+(\d+)',log,re.M)[1])
        if v != value:
            raise ValueError((kind,k,v,value))
    for tail in ['.AAB','.EAB']:
        value = int(re.search(r'^    '+tail[1:]+r'\s+\([a-z_]+\)\s+(\d+)',log,re.M)[1])
        if sum(v for k,v in counts.items() if k.endswith(tail)) != value:
            raise ValueError((kind,tail))
    result = dict(total=total,full=counts,representatives=reps,locations=groups)
    Path(kind+'_faults.json').write_text(json.dumps(result,indent=2,sort_keys=True))
    print(kind,total,main)
    print(groups.most_common(3))
