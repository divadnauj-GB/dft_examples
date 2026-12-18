"""校验 Croc 示例 1 的 Tessent STIL 1.0 子集。仅作结构与计数检查，不转换为机台程序。"""
from pathlib import Path
from collections import Counter
import re, hashlib, json, sys

def require(test, what):
    if not test:
        raise ValueError(what)

def decode(value):
    # Tessent 将重复的字符压成反斜杠 r + 次数 + 字符。
    def expand(m):
        n = int(m[1])
        require(0 < n <= 1024, '重复次数不在本示例范围内')
        return m[2] * n
    value = re.sub(r'\\r(\d+)\s+([HLXT01Z])', expand, value)
    value = ''.join(value.split())
    require(re.fullmatch(r'[01HLXTZ]+', value), '发现不支持的波形字符')
    return value

def audit(path, log):
    data = path.read_bytes()
    s = data.decode()
    require(s.startswith('STIL 1.0;'), 'STIL 版本未知')
    pins = re.findall(r'"([^"]+)"\s+(InOut|In|Out);',s.split('Signals {',1)[1].split('}',1)[0])
    rtl = path.parents[2]/'croc/rtl/croc_chip.sv'
    actual = dict(pins)
    # 两种模式的信号表不同。以芯片接口为基准，显式列出本模式未声明的端口。
    expected = {k:{'input':'In','output':'Out','inout':'InOut'}[d] for d,k in re.findall(r'^\s*(input|output|inout)\s+(?:(?:wire|logic)\s+)?(\w+)\s*[,\n)]',rtl.read_text(),re.M)}
    require(len(expected)==63 and len(actual)==len(pins) and all(expected.get(k)==v for k,v in pins),'端口方向或名称异常')
    omitted = set(expected)-set(actual)
    require(omitted == (set() if path.stem.endswith('_stuck') else {'clk_i','jtag_tck_i','jtag_tdo_o','uart_tx_o','status_o','unused0_o','unused1_o','unused2_o','unused3_o','unused7_o'}),'端口差异未复核')
    groups = {}
    for g,body in re.findall(r"""(_pi_|_po_|_bidi_)\s*=\s*'([^']+)'""",s):
        groups[g] = re.findall('"([^"]+)"',body)
    for g,direction in [('_pi_','In'),('_po_','Out'),('_bidi_','InOut')]:
        require(sorted(groups[g])==sorted(k for k,v in pins if v==direction), '端口组异常 '+g)
    channels = re.findall(r'ScanLength\s+(\d+);\s+ScanInversion\s+0;\s+ScanIn "([^"]+)";\s+ScanOut "([^"]+)";\s+ScanMasterClock "([^"]+)";',s)
    require(channels==[('102','unused%d_i'%i,'unused%d_o'%(i+1),'unused2_i') for i in (3,4,5)],'EDT通道定义已变化')
    gsize = {name:int(n) for name,n in re.findall(r'"([^"]+)"\s*=\s*[^;{}]+\{Scan(?:In|Out) (\d+);',s)}
    require(len(gsize)==6,'EDT组数不是6')
    body=s.split('Pattern scan_test',1)[1]
    require(not re.search(r'^\s*(?:Call |Loop |MatchLoop |Repeat |Goto )',body,re.M),'发现本校验器未展开的控制流')
    for key,vals in re.findall(r'(_pi_|_po_|_bidi_)\s*=\s*([^;]+);',body):
        require(len(decode(vals))==len(groups[key]),'向量位宽异常 '+key)
    macros=re.findall(r'Macro\s+"scan_edt_grp1"\s*\{([^}]+)\}',body)
    require(len(macros)==len(re.findall(r'^\s*Macro ',body,re.M))>0,'宏格式变化')
    for i,m in enumerate(macros):
        pairs=re.findall(r'"([^"]+)"\s*=\s*([^;]+);',m)
        require(len(pairs)==6 and set(dict(pairs))==set(gsize),'宏字段缺失 '+str(i))
        for g,v in pairs:
            require(len(decode(v))==gsize[g],'扫描位宽异常 '+str(i)+g)
    n=int(re.findall(r'^#test_patterns\s+(\d+)',log.read_text(errors='replace'),re.M)[-1])
    labels=[int(x) for x in re.findall(r'^\s*"pattern (\d+)":',body,re.M)]
    chains=[int(x) for x in re.findall(r'^\s*"chain_pattern (\d+)":',body,re.M)]
    require(labels==list(range(n)) and n>0,'ATPG 数量或数据向量编号不一致')
    require(chains==list(range(len(chains))) and chains,'链测试编号异常')
    nv=len(re.findall(r'^\s*V\s*\{',body,re.M))
    stats=tuple(map(int,re.search(r'Total count Patterns:(\d+)\s+Vectors:(\d+)\s+TesterCycles:(\d+)',body).groups()))
    require(stats==(n,nv+len(macros),nv+len(macros)*102),'展开周期数或总数不符 '+str(stats))
    return dict(file=path.name,sha256=hashlib.sha256(data).hexdigest(),ports=dict(Counter(dict(pins).values())),omitted=sorted(omitted),channels=channels,patterns=n,chain_tests=len(chains),vectors=stats[1],simple_V=nv,macros=len(macros),tester_cycles=stats[2],periods=re.findall(r"Period\s+'([^']+)'",s))

if __name__=='__main__':
    ex=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]
    for kind,step in [('stuck','step5a'),('transition','step5b')]:
        print(json.dumps(audit(ex/'5.generate_atpg_patterns'/'patterns'/('croc_chip_'+kind+'.stil'),ex/'flow_logs'/(step+'.log')),ensure_ascii=False))
