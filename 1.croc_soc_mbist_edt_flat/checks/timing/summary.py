"""仅核对本示例的 DC 报告，不代替物理签核。"""
import os, sys, re
from pathlib import Path
root = Path(sys.argv[1])
failed = False
rows = ['view\tmissing_input_delay\tunconstrained_max\tworst_setup_ns\tworst_hold_ns']
for view in ('before','synth','scan','shift_reference','shift','stuck_shift','slow'):
    d = root / view
    report = (d/'check.rpt').read_text()
    def count(pattern):
        m = re.search(pattern,report)
        return int(m[1]) if m else 0
    inp = count(r'(\d+) input ports? have no clock_relative delay')
    ends = count(r'(\d+) end-points? which are not constrained')
    if 'Checking no_input_delay' not in report or 'Checking unconstrained_endpoints' not in report:
        raise SystemExit('报告不完整 '+view)
    if ends:
        ports = report.split('End point\n',1)[1].split('\n\n')[0].splitlines()[1:]
        if len(ports) != ends:
            raise SystemExit('端点计数不符 '+view)
        if view != 'before' and any('/' in p or p in ('unused4_o','unused5_o','unused6_o') for p in ports):
            raise SystemExit('检查遗漏了内部端点或 EDT 输出 '+view)
    def worst(kind):
        s = (d/(kind+'.rpt')).read_text()
        return min(map(float,re.findall(r'slack \((?:VIOLATED|MET)\)\s+(-?[\d.]+)',s)))
    setup, hold = worst('setup'),worst('hold')
    if "shift" in view:
        worst("pair")
    rows.append('\t'.join(map(str,(view,inp,ends,setup,hold))))
    if view not in ('before','shift_reference') and (ends or inp or setup < 0 or hold < 0):
        failed = True
text = '\n'.join(rows)+'\n'
(root/'summary.tsv').write_text(text)
print(text)
if failed:
    print('TIMING_OPEN: 未收敛或端口约束不完整')
    if os.environ.get('STRICT_TIMING') == '1':
        sys.exit(2)
