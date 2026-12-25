"""Print and HTML report from the long-form result tables."""
from pathlib import Path
from html import escape
import statistics as stats,math,collections,datetime,sys,csv,json
from chart50 import bars,lines
P=Path(__file__).resolve().parent;R=P.parent;T=P/'tables'
def rows(f):
    p=T/(f+'.csv')
    return list(csv.DictReader(open(p,encoding='utf8')))if p.exists()else []
def ix(f,keys):return {tuple(r[k]for k in keys.split()):r for r in rows(f)}
C=ix('coverage','group arm');Y=ix('comparison','group reference scope');I=ix('internal','group reference')
U=ix('outcome_totals','group series');V=ix('sensitivity','group reference scope')
M=ix('mechanisms','group method reference');H={r['tag']:r for r in rows('thermal')}
Z=ix('balanced','axis group reference scope');B=rows('matched');sc=rows('scaling')
L={'Zhou':'Zhou','Li':'Li','cauws':'CAuWS','niknafs':'Niknafs','Both':'MixedPrefix','Global':'上一实验版','Exact':'原正式版'}
refs=['Zhou','Li','cauws','niknafs'];algs=['Both']+refs
def fmt(v,d=2):
    if v is None or v=='':return '—'
    return f'{(float(v) or 0.):,.{d}f}'.replace('-','−')
def pc(v,d=3):return fmt(v,d)+('%'if v not in (None,'')else '')
def table(cols,rs,hi=(),style=''):
    cols=cols.split('|')
    a='<table class="'+style+'"><thead><tr>'+''.join('<th>'+c+'</th>'for c in cols)+'</tr></thead><tbody>'
    for i,r in enumerate(rs):
        if isinstance(r,str):r=r.split('|')
        assert len(r)==len(cols),(cols,r)
        a+=('<tr class="selected">'if i in hi else '<tr>')+''.join('<td>'+str(v)+'</td>'for v in r)+'</tr>'
    return a+'</tbody></table>'
def page(i,label,title,body):
    return f'<section class="page p{i}"><nav><b>MixedPrefix　 /　 第三章新样本实验</b><span>{label}</span></nav><h1>{title}</h1>{body}<footer><span>X1 模型仿真　 ·　 2026 年 12 月 25 日　 ·　 每个随机实验点 50 组</span><span>{i:02d}　/　10</span></footer></section>'
def cards(items):return '<div class="cards">'+''.join(f'<div><strong>{x}</strong>{y}</div>'for x,y in items)+'</div>'
def intro(s):return '<p class="lede">'+s+'</p>'
def note(s):return '<p class="note">'+s+'</p>'
def box(s,warning=False):return '<div class="info'+(' warm' if warning else '')+'">'+s+'</div>'
def cnt(g,a):return int(C[g,a]['ok'])
def signum(x):return (f'{int(x):+d}'if int(x) else '0').replace('-','−')
def first():
    t='total';n=cnt(t,'Both');o=U[t,'cauws']
    def inrow(a):
        v=I[t,a]
        return [L[a],v['ref_ok'],v['only_method']+' / '+v['only_ref'],v['paired'],pc(v['mean'],4),pc(v['median'],4),pc(v['cpu_delta'],3)]
    def exrow(a):
        v=Y[t,a,'pair'];h=Y[t,a,'five']
        return [L[a],v['ref_ok'],v['only_method']+' / '+v['only_ref'],v['paired'],pc(v['mean']),pc(h['mean']),h['better']+' / '+h['equal']+' / '+h['worse']]
    return page(1,'结果摘要　 /　 五算法对比','新任务流上的可行排程与节能表现',f'''
{intro('两类和四类任务各抽取 50 对未在旧实验中相邻出现的场景比例。每对比例在五种负载与期限条件下运行。对照算法使用相同的请求、初始状态、功耗模型和温度认证。')}
{cards([(f'{n} / 500','本文算法成功求解'),(signum(n-cnt(t,'Exact')),'相对原正式版净增解数'),(o['all'],'五种算法共同可解数')])}
<h2>相同输入上，本文算法与四种对照各自解出多少</h2>
{table('对照|对照可解|仅本文 / 仅对照|配对数|配对节能率|共同节能率|共同胜 / 平 / 负',[exrow(a)for a in refs],style='dense')}
{note('配对节能率使用本文与该对照都成功的输入。共同节能率和胜平负固定在五种方法都成功的 '+o['all']+' 条上。对照采用文献算法在 X1 上的独立适配，CAuWS 此处报告主轮结果，限时敏感性见第 10 页。')}
<p>四种对照解出的任务流，本文方法全部解出，另有 <b>{o['unique']} 条</b>只有本文解出。五种方法均未解出的 46 条都属于两类任务。求解时已有 {o['proof']} 条容量不足的证明，事后通过更宽松的时序检查，又确认其余 {o['unsolved']} 条也无解，推导见第 4 页。</p>
<h2>与原正式版、上轮实验版做同样的配对比较</h2>
{table('参照版本|可解数|新增 / 丢失|配对数|平均节能率|中位数|CPU 变化',[inrow(a)for a in ('Exact','Global')],style='dense')}
{note('原正式版为 MixedPrefixExact。上一实验版 Global 已有局部调频评价、修订的两类任务配额与交织规则。本文测试版将五档负载上限减至四档，并按原有交织条件保留 2 或 3 个配置。CPU 变化使用 500 条输入的进程时间之和，正值表示耗时增加。')}
<p><b>改善出现在哪里。</b> 在两类任务下，19 ms 时本文算法解出 {cnt('F2_120_19','Both')} 条，原正式版解出 {cnt('F2_120_19','Exact')} 条。每秒 160 个请求、35 ms 时，两者分别解出 {cnt('F2_160_35','Both')} 条和 {cnt('F2_160_35','Exact')} 条。上轮算法在这两个点分别解出 {cnt('F2_120_19','Global')} 条和 {cnt('F2_160_35','Global')} 条。</p>
<p><b>简化的代价。</b> 和上一实验版相比，59 条节能、323 条持平、72 条增耗。额外节能很小，CPU 时间几乎不变。去掉 98% 负载档与减少配置保留数对单条任务流影响不同，见第 8 页。</p>
{box('<b>怎样理解总结果。</b> 这些数值描述新场景组合上的样本表现。100 个比例对生成 500 条不同输入。实验一和实验二重叠的 100 条只计一次。样本经过历史排重，不能当成 500 条独立的随机部署记录。')}
''')
def methods():
    return page(2,'实验设计　 /　 样本与控制变量','每个实验点如何得到 50 组任务流',f'''
{intro('先抽取相邻场景的任务比例，再按不同实验点换算每秒请求数。改变负载时保留比例，改变截止时间时连请求到达时刻也保持一致。算法评分和筛选规则在生成新结果前已经固定。')}
<h2>哪些条件固定，哪些由随机抽样决定</h2>
{table('条件|两类任务|四类任务',[
'网络类型|VGG19、Inception-ResNet-v2|在前两类上增加 GoogLeNet、ResNet-50',
'类别占比|第一类 30%～70%，步长 2.5 个百分点，另一类取余量|每类 10%～40%，步长 10 个百分点，四类合计 100%',
'待抽取比例对|272 对中剩 59 对，抽 50 对|1,892 对中剩 1,573 对，抽 50 对',
'固定条件|GPU 8 档、DLA 4 档，单场景 1 秒，尾窗 40 ms|同一设备与功耗模型，四类使用 central 参数集',
'初始状态|环境 35 ℃，温限 80 ℃，历史周期 260 ms|与两类一致，初始频率及温度按同一模型计算'],style='read')}
<p>两类任务原来每隔 5 个百分点取值，形成 72 个前后不同的有序对，这些组合在旧实验中都已出现。步长改为 2.5 个百分点后，三个到达强度下每类请求数仍为整数。排除历史相邻比例对后，按固定种子无放回抽样。单个场景的比例可以在历史数据中出现。</p>
<h2>五组实验分别回答什么问题</h2>
{table('实验|固定与变化|用于分析的输入',[
'一　到达强度|35 ms，改变总到达强度|两种任务类别数 × 三档速率 × 50 组',
'二　截止时间|120 个/s，改变截止时间|两种任务类别数 × 三档期限 × 50 组，与实验一共用 100 条',
'三　热条件|固定高负载流，分开改变环境、历史及温限|重跑 22 个既有固定条件，另列，不计入新样本',
'四　机制贡献|同一任务流，逐项改变算法步骤|从实验一原样取 3 个点，共 150 条',
'五　场景规模|两类、120 个/s、35 ms，延长至 8 个场景|每档 50 条，共用相同前缀。含 50 条双场景复测和 300 条延长输入'],style='read')}
{box('<b>评价方法。</b> 可解数按完整输入组计。双方都可解时，逐条计算 100% × (1 − 本文能耗 / 参照能耗)，再求算术平均。正值表示省电，失败不填零。只有检测到时限、设备、切频及连续温度全部合规的排程，才计入成功。')}
''')
def heatpage():
    def get(t,k):return float(H[t][k])
    ts=[25,30,35,40]
    first=[[get(f'A{p}_{q}','J')for q in ts]for p in (0,2600)]
    last=['A0_35','B3500','B2800','A2600_35','B2350']
    fig=lines('E3-temperature','环境温度（℃）与总能耗（J）','历史周期（ms）与总能耗（J）',[ts,['空闲',350,280,260,235]],[first,[[get(t,'J')for t in last]]],[(120,144),(124,142)],[[120,126,132,138,144],[124,130,136,142]],[lambda x:fmt(x,1),lambda x:fmt(x,1)],[['空闲热平衡','260 ms 历史'],['环境 35 ℃']])
    return page(5,'实验三　 /　 温度与热历史','热历史会改变能耗，也会限制哪些输入有效',f'''
{intro('两段场景各每秒释放 88 个第一类请求和 72 个第二类请求，截止时间 35 ms。环境和热历史扫描时每段 5 秒，温度上限扫描另外加入每段 10 秒。历史阶段只用于初始化和合规性检查，能耗不计入当前任务流。')}
{fig}
<p>从 25 ℃ 升至 40 ℃，空闲起始条件下能耗从 122.783 J 增至 129.826 J，有 260 ms 周期热历史时从 132.963 J 增至 140.436 J。右图各点代表不同初始条件，按历史负载由低到高排列。</p>
<h2>环境固定为 35 ℃，不同历史条件下的初温和能耗</h2>
{table('初始条件|入口最高温度 / ℃|当前峰温 / ℃|认证上界 / ℃|能耗 / J',[[n]+[fmt(H[t][k],3)for k in ('inlet','peak','upper','J')]for n,t in zip(['空闲热平衡','350 ms','280 ms','260 ms','235 ms'],last)],[3],'dense')}
<h2>再固定 260 ms 历史，只改变温度上限</h2>
{table('每段时长|70、72 ℃|74、76、78、80 ℃|峰温 / ℃|认证上界 / ℃',[
'5 秒|历史已超限|每档 137.937 J|72.292|72.303',
'10 秒|历史已超限|每档 276.154 J|72.565|72.595'],style='dense')}
{box('<b>为什么入口只有 70.796 ℃，72 ℃ 仍会失败。</b> 历史末周期最高温度已达到 72.408 ℃。即使历史结束时降到 72 ℃ 以下，整段历史仍然不符合约束。74 ℃ 以上各档能耗相同，这组结果没有显示调低温限会促使算法主动改变排程。',True)}
{note('本页复跑原定 22 个热条件，部分条件在多个扫描中共用。图表数值均为 X1 仿真结果，温限仅代表实验参数。')}
''')
def mechanism():
    def row(a,b,name):
        z=M['all',a,b];return [name,z['ok']+' / '+z['ref_ok'],z['paired'],pc(z['mean']),pc(z['median']),z['better']+' / '+z['equal']+' / '+z['worse']]
    def line(g,title):
        return [title,M[g,'Both','Before']['ok']]+[pc(M[g,'Both',b]['mean'])for b in ('Before','NoLocal','First','OneLevel')]
    return page(6,'实验四　 /　 机制消融','局部调频评价和全流调频各贡献多少',f'''
{intro('使用实验一的两类 120、两类 160、四类 120 三个点，每点 50 条。逐项替换步骤后重新比较，并核对完整算法与独立主轮的获选排程。每项只在对应两种方法都成功时计算能耗差。')}
<h2>以完整算法为起点，逐项对照</h2>
{table('对照方式|可解数¹|配对数|平均节能率|中位数|胜 / 平 / 负',[
row('Both','Before','只用调频前的全流排程'),row('Both','NoLocal','按局部初始分数排序'),row('Both','First','只调第一条可行路径'),row('Both','OneLevel','仅留 100% 负载档'),row('Both','Sequential','逐场景固定后全流调频')],[1],'dense')}
{note('¹ 每行先列完整算法的可解数，再列对应对照的可解数。调频前对照从相同初始路径里取能耗最低的安全排程。局部初始分数对照仍保留每场景最多 8 种映射和至多 4 条全流调频路径。')}
<h2>分开看三个实验点</h2>
{table('任务与到达强度|解出|全流调频|局部评价|四条与一条|四档与一档',[
line('F2_120_35','两类 120 个/s'),line('F2_160_35','两类 160 个/s'),line('F4_120_35','四类 120 个/s')],style='dense')}
<p><b>全流调频在三组中都起作用。</b> 133 条共同解全部节能，平均节省 2.984%。在已经做全流调频的基础上，用局部试算后的能耗排列组合，66 条进一步改善，其余持平。四类 120 个/s 的平均改善最大，为 0.735%。</p>
<h2>单独观察联合搜索和多路径的作用</h2>
<p>逐场景方法按相同局部调频评分，固定当前场景第一个与前缀时序相容的映射，后续不回改。联合搜索允许同时比较不同组合。两者都只调频一条路径时，联合搜索解出 133 条，逐场景方法解出 131 条。新增 2 条集中在两类高负载，131 条共同解平均节省 0.011%，其中 5 条增耗。</p>
<p>允许联合搜索进一步调频至多 4 条路径，相对只调第一条，43 条节能、90 条持平，未在本组新增可行解。与全流调频自身的收益相比，多路径贡献较小。</p>
<p><b>独立计时。</b> 三轮轮换调用，每条取 CPU 时间中位数再汇总。完整、使用初始分数和只调第一条的单条平均时间分别为 0.331、0.227、0.224 秒。三组均包含失败输入。路径上限的补测见第 9 页。</p>
{box('<b>解释范围。</b> 这些差值的参照版本和可解交集不同，不能直接相加。150 条均为 35 ms 条件，未覆盖 19 ms 紧时限和临界温度，不能据此断言可以安全删除多路径调频。')}
''')
def experimental(axis):
    f=axis=='rate'
    levels=[(80,35),(120,35),(160,35)]if f else [(120,19),(120,25),(120,35)]
    marks=([2,5]if f else [0,3])
    line='速率 / (个/s)'if f else '截止时间 / ms'
    pairs=[(k,r,d,f'F{k}_{r}_{d}')for k in (2,4)for r,d in levels]
    g2,g4=[pairs[j][-1]for j in marks]
    fig=bars([L[a]for a in algs],[[cnt(g,a)for a in algs]for g in (g2,g4)],'可解数 / 50','E1-rate'if f else 'E2-deadline')
    counts=table('任务类别|'+line+'|本文|Zhou|Li|CAuWS|Niknafs|共同可解',[[k,r if f else d]+[cnt(g,a)for a in algs]+[Y[g,'Li','five']['n']]for k,r,d,g in pairs],marks,'dense')
    energy=table('任务类别|'+line+'|共同样本|对 Zhou|对 Li|对 CAuWS|对 Niknafs',[[k,r if f else d,Y[g,'Li','five']['n']]+[pc(Y[g,a,'five']['mean'],2)for a in refs]for k,r,d,g in pairs],marks,'dense')
    if f:
        return page(3,'实验一　 /　 到达强度','高负载下，额外解出的任务流集中在两类任务',f'''
{intro('截止时间固定为 35 ms。每类实验保持同一批场景比例，逐级提高总请求数。在每秒 160 个请求时，两类任务中有 12 条只有本文方法解出，四类任务中五种方法均全部通过。')}
{fig}
{note('图中仅展示每秒 160 个请求的结果。每个实验点共有 50 条完整任务流。')}
{counts}
<h2>同一实验点内，固定五种方法共同可解的任务流</h2>
{energy}
<p><b>四类任务可直接比较三个速率。</b> 这 50 个比例对在三档均成功。相对 CAuWS 的平均节能率由 2.19% 升至 6.39%，相对 Niknafs 则由 14.14% 降至 8.10%。节能率随负载变化的方向取决于参照算法。</p>
{box('<b>两类高负载的节能率只有 6 个样本。</b> 若把三个速率都限定到相同的 6 个比例对，相对 CAuWS 的节能率依次是 1.84%、0.63%、2.61%。此处证据更充分的结果是解出 33 条，优于四种对照中最高的 20 条。',True)}
''')
    return page(4,'实验二　 /　 截止时间','时限收紧后，先看有多少输入还能完成',f'''
{intro('固定每秒 120 个请求。两类任务在 19 ms 下，原正式版解出 11 条，本文方法解出 21 条，四种对照最多解出 15 条。其余 29 条即使放宽设备约束也无法按时完成。')}
{fig}
{note('图中展示 19 ms 的结果。表中 35 ms 的两行与实验一共用同一批输入和运行记录。')}
{counts}
<h2>共同样本上的平均节能率</h2>
{energy}
<p>两类 19 ms 的共同解只有 12 条，相对 CAuWS 平均节省 0.03%。固定这 12 对比例再放宽至 25、35 ms，对应节能率为 0.13%、0.74%。四类任务在 19 ms 下仍有 43 条共同解。</p>
{box('<b>如何确认无解。</b> 事后让两台设备全速运行，取消切频开销、温度限制和后处理互斥。相对时限相同，同设备请求可按释放顺序执行。逐请求尝试两台设备，保留完工时间互不支配的状态。19 ms 的 29 条和高负载的 17 条，均在任务结束前就已无可行状态。')}
''')
def scaling():
    x=[int(q['scenes']) for q in sc]
    series=lambda field:[float(v[field])for v in sc]
    fig=lines('E5-scale','场景数与求解 CPU 时间（秒）','场景数与平均单请求能耗（mJ）',[x,x],[[series('q50')],[series('mean_mJ')]],[(0,2.4),(80,82.5)],[[0,0.6,1.2,1.8,2.4],[80,80.5,81,81.5,82,82.5]],[lambda x:fmt(x,2),lambda x:fmt(x,2)],[['中位数，竖线为四分位区间'],['可解任务流的平均值']],band=[list(zip(series('q25'),series('q75'))),None])
    def dat(q):
        return [q['scenes'],q['requests'],q['ok']+' / 50',fmt(q['mean_J'],3),fmt(q['mean_mJ'],2),fmt(q['q50'],3),fmt(q['checks'],2),fmt(q['tuned'],2)]
    return page(7,'实验五　 /　 场景规模','从两段延长至八段，哪一步先遇到限制',f'''
{intro('每段持续 1 秒，包含两类共 120 个请求，截止时间 35 ms。沿用主实验的 50 条起始输入，依次追加一个场景。相同编号的较短任务流是较长任务流的前缀。两段复跑的 50 个获选排程与主轮完全相同。')}
{fig}
{table('场景|请求数|可解数|总能耗 / J|mJ / 请求|CPU / s|时序检查|调频路径',[dat(q)for q in sc],[6],'dense')}
{note('能耗只计可解输入，CPU 时间取 50 条的中位数，检查与调频取均值。右图纵轴从 80 mJ 开始。')}
<p><b>请求数增长至 4 倍，求解 CPU 时间中位数约为原来的 3.30 倍。</b> 各组的平均单请求能耗为 80.65～82.15 mJ。延长任务流也会改变请求比例和历史热状态，不能把单请求能耗的全部变化归因于规模。</p>
<h2>第 02 组在加入第八个场景后为何失败</h2>
{table('场景数|5|6|7|8',['时序检查次数|122|235|384|384','全流调频路径数|4|4|1|0','获选能耗 / J|50.650|63.474|72.745|未解'],style='dense')}
{box('<b>第 668 个组合通过了复核。</b> 八段任务的原运行用满 384 次检查，未进入全流调频。事后只把检查范围扩至 1,024，确认前 384 个组合完全相同。第 668 个组合首次满足时序，调频前能耗 83.113 J，温度认证上界 72.623 ℃。这条漏解来自组合检查上限。主结果仍为 49 / 50。',True)}
''')
def reliability():
    g='total'
    old,new=C[g,'cauws'],C[g,'CArepeat']
    ret=rows('recheck')
    assert len(ret)==int(old['sensitive'])
    assert set(q['tag']for q in ret)==set(json.load(open(T/'late.json')))
    gain=sum(bool(v['repeat'])and not v['initial']for v in ret)
    loss=sum(bool(v['initial'])and not v['repeat']for v in ret)
    change=sum(bool(v['initial'] and v['repeat'])and abs(float(v['initial'])-float(v['repeat']))>1e-7 for v in ret)
    def lin(title,a,z,tab):
        r=tab[g,a,'pair'];w=tab[g,a,'five']
        return [title,z['ok'],z['sensitive'],z['rejected'],pc(r['mean']),w['paired'],pc(w['mean'])]
    def stat(title,t,s='five'):
        aa=refs if t is Y else ['Zhou','Li','CArepeat','niknafs']
        return [title,t[g,'Li',s]['n']]+[pc(t[g,a,s]['mean'])for a in aa]
    both_rounds=[v for v in B if v['common']=='1' and v['CArepeat']]
    restricted=stats.mean(100*(1-float(v['Both'])/float(v['CArepeat']))for v in both_rounds)
    cert=rows('audit')
    num=sum(v['result']=='verified'for v in cert)
    emax=max(float(v[a]or 0)for v in cert for a in v if a.startswith('err_'))
    assert emax<1e-6
    return page(10,'方法核查　 /　 适用范围','更换复测口径后，节能结论是否稳定',f'''
{intro('每条输入使用同一 X1 时序与温度模型。四种对照各自生成排程。重点检查 CAuWS 的局部规划限时和本文提前使用下一场景信息对结果的影响。')}
<h2>限时敏感性与 CAuWS 复测</h2>
{table('计算口径|可解数|受影响输入|剔除候选|配对节能率|共同样本|共同节能率',[lin('主轮','cauws',old,Y),lin('复测替换','CArepeat',new,V)],style='dense')}
{note('局部整数规划限时 2 秒，四套参数各限 150 秒。触及时限或使用未证最优局部解的输入计为受影响。剔除候选指有设备或切频冲突的候选数，其他参数仍可能交付合规排程。')}
<p>对受影响的 {len(ret)} 条按原参数单进程复测，全部采用复测值，其余沿用主轮。复测新增 {gain} 条，丢失 {loss} 条，另有 {change} 条两轮都可解且能耗不同。固定在两轮都成功的 {len(both_rounds)} 条五方共同解上，复测后本文相对 CAuWS 节能 {pc(restricted)}。两轮的缓存命中和处理器负载可能不同。</p>
{note('复测第 125 条 F4_160_35_41 时，整数规划器返回无效模式分配，程序中止。原参数续跑未完成的 21 条，保留所有已完成结果。该输入两轮结果均可在 recheck.csv 核对。')}
<h2>限定五方共同解，再检查提前切频的影响</h2>
{table('统计范围|样本数|对 Zhou|对 Li|对 CAuWS|对 Niknafs',[stat('主轮',Y),stat('主轮，排除提前切频',Y,'five_no_advance'),stat('复测替换',V),stat('复测替换，排除提前切频',V,'five_no_advance')],style='dense')}
<p>本文允许在场景边界前为下一段切频。主轮中 20 条共同解有此行为，排除后平均节能率仍为正。此项检查会改变样本构成，无法消除其他未来信息差异，也不能量化提前切频自身的因果贡献。</p>
<h2>如何核查结果和计算开销</h2>
<p>五组实验与复测合计 {len(cert):,} 条方法记录，其中 {num:,} 条交付完整排程。按请求、执行设备、切频和后处理重构事件，再独立计算能耗与温度。能耗、峰温及上界等指标与原记录的最大绝对差小于 0.000001。事后规则对照的 1,000 条记录及路径上限补测的 3,288 条记录另外复核。</p>
<p>内部计时为预热后、单线程数值库的进程 CPU 时间。三个版本轮换调用顺序，均复用当前求解内的热轨迹。外部实现的缓存、求解器和提前信息不同，故未作跨算法等耗时比较。设备参数部分源于模型估计，结果不等同于实机实测。</p>
{box('<b>复查入口。</b> 压缩包中的 matched.csv 保留 500 条原始配对，records.csv 与 audit.csv 可按输入编号和方法对应。postcase.csv、relaxed.csv 和 witness8.json 单独记录事后诊断。')}
''')
def render():
    entries=[first,methods,lambda:experimental('rate'),lambda:experimental('deadline'),heatpage,mechanism,scaling,lambda:postpage(),lambda:pathpage(),reliability]
    requested=list(map(int,sys.argv[1:])) or list(range(1,11))
    full=len(sys.argv)==1
    (P/'charts').mkdir(exist_ok=True)
    html='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>MixedPrefix 新样本实验 · 第三章</title><style>'+(P/'fresh.css').read_text()+'</style></head><body>'+''.join(entries[i-1]()for i in requested)+'</body></html>'
    (P/('report.html'if full else 'render/preview.html')).write_text(html)
    sys.path.insert(0,str(R/'printdeps'))
    from weasyprint import HTML
    doc=HTML(string=html,base_url=str(P)).render()
    print('pages',len(doc.pages),flush=True)
    for i,pg in enumerate(doc.pages):
        sec=next(v for v in pg._page_box.descendants() if v.element_tag=='section')
        items=[v for v in sec.children if v.element_tag!='footer']
        top=next((v.position_y for v in sec.children if v.element_tag=='footer'),1057)
        bottom=max(v.position_y+v.margin_height() for v in items)
        print(i+1,round(bottom,1),round(top,1),'gap',round(top-bottom,1),flush=True)
        if full:assert bottom<=top-4
    assert len(doc.pages)==len(requested)
    doc.write_pdf(R/'MixedPrefix-fresh50.pdf'if full else P/'render/preview.pdf')

def postpage():
    w=ix('poststats','group method reference');p=rows('postcase')
    def arm(a,b,desc):
        v=w['total',a,b];w2=w['K2',a,b];w4=w['K4',a,b]
        return [desc,v['ok'],pc(w2['mean'],4),pc(w4['mean'],4),pc(v['mean'],4),v['better']+' / '+v['equal']+' / '+v['worse'],v['over_01']]
    loss=[r for r in p if r['change']=='loss']
    assert len(loss)==72 and all(r['tag'].startswith('F4')for r in loss)
    return page(8,'事后拆分　 /　 配额与保留规则','四类任务的 72 条增耗，主要受哪项简化影响',f'''
{intro('将上一实验版 Global 当作起点，它已采用局部调频后评分。完成主轮后，另外对全部 500 条输入各跑两种单项改动，检查去掉 98% 负载档和减少每个频率对的保留数分别影响哪些排程。')}
<h2>四种组合都解出了相同的 454 条任务流</h2>
{table('相对上一实验版|可解数|两类节能率|四类节能率|合计节能率|胜 / 平 / 负|增耗超 0.1%',[
arm('Drop98','Global','只去掉 98% 档'),arm('KeepNew','Global','只改配置保留'),arm('Both','Global','两项都改')],[2],'dense')}
{note('负载档由 85%、90%、95%、98%、100% 改为 85%、90%、95%、100%，原尾窗扩展不变。配置保留沿用既有交织条件，第一类只能在 GPU 上执行时保留 3 项，其他情形按不同的实际分配保留 2 项。四类任务原先按不同分配保留 3 项。')}
<p><b>两类的变化由极少数输入主导。</b> 204 条中 9 条节能，195 条持平。第 F2_120_25_50 条的两段请求数分别为 (48, 72) 和 (75, 45)，全流调频路径从 1 条变为 4 条，能耗从 22.789 J 降至 21.261 J，节能 6.706%。这条的收益来自配置保留方式变化。</p>
<h2>固定在两项都改后增耗的 72 条，再分别撤销一项</h2>
{table('仅去掉 98% 档时|仅改变保留数时|条数|含义',[
'持平|增耗|53|只减少保留数就会增耗',
'增耗|增耗|11|两项单独改都会增耗',
'增耗|节能或持平|6|单改保留数没有增加能耗',
'节能|增耗|2|只改保留数已有损失'],[0],'dense')}
<p>四类任务整体而言，去掉 98% 档以后，再把保留数从 3 项降到 2 项，31 条节能、154 条持平、65 条增耗，平均再省 0.0035%。其中有 9 条增耗超过 0.1%。表中 72 条仅用于解释损失，不能当作新的成功率样本。</p>
<h2>结果能支持怎样的简化判断</h2>
<p>去掉 98% 档后两类和四类都没有丢解，四类仍有 19 条增耗。保留 2 项的版本平均能耗略低，逐条回退更多。若重视四类任务的稳定性，可以优先检查保留 3 项的已有方案，无需引入新的评分或补救流程。</p>
{box('<b>平均差异的量级。</b> 两项都改相对上一版节能 0.0244%。做敏感性检查时，只去掉绝对变化最大的 1 条，平均节能就降至 0.0097%，去掉前 3 条后为 0.0053%。主表保留全部样本。本文不据此调整已冻结的实验版本。',True)}
''')

def pathpage():
    lookup=ix('pathstats','group reference')
    def z(g,q):return lookup[g,'Limit'+str(q)]
    def entry(g,q):
        r=z(g,q)
        return [q,r['ref_ok']+' / '+r['n'],r['paired'],pc(r['mean'],4),pc(r['max_extra'],3),r['extra01'],fmt(r['cpu'],3),pc(r['cpu_saved'],1)]
    cols='上限|可解数|配对数|四条节能率|最大增耗|增耗超 0.1%|CPU / s|节时率'
    small=table(cols,[entry('total',q)for q in range(1,5)],[3],'dense')
    large=table(cols,[entry('long',q)for q in range(1,5)],[3],'dense')
    heatn=[z('heat',q)['ref_ok']for q in range(1,5)]
    return page(9,'事后补测　 /　 全流调频路径上限','调频路径减少后，时间和能耗如何变化',f'''
{intro('第 6 页的三个点都在 35 ms 下，本页补测全部双场景、3 至 8 个场景及原有温度扫描。每个上限均独立求解，保持局部评价、交织、每场景最多 8 个映射和 384 次组合检查不变。')}
<h2>500 条双场景任务流，含 19 ms 与 25 ms 两个较紧期限</h2>
{small}
<h2>300 条延长任务流，每个长度 50 条</h2>
{large}
{note('“四条节能率”以该行方案为参照，在共同解上计算最多 4 条路径可再省多少电。“最大增耗”及增耗条数反过来以 4 条路径版为分母。CPU 时间取全部输入的平均值，节时率相对同一轮 4 条路径版计算。每个上限在本页单独跑一轮，顺序轮换。')}
<h2>增加一条路径能带来多少额外收益</h2>
{table('路径变化|双场景节能率|双场景新增解|长任务流节能率|长任务流新增解',[[str(q-1)+' → '+str(q),pc(z('total',q)['step_mean'],4),z('total',q)['step_added'],pc(z('long',q)['step_mean'],4),z('long',q)['step_added']]for q in range(2,5)],style='dense')}
<p>热条件组的 4 个超温历史在各上限下都无效，其余 18 条均通过，能耗相同。这里沿用既有热条件，尚不能说明所有临界温度输入的表现。</p>
<p><b>读数时保留最差案例。</b> 只调第一条时，双场景相对 4 条的最大增耗出现在 {z('total',1)['max_id']}，长任务流出现在 {z('long',1)['max_id']}。各档都从原有组合顺序取前若干条通过时序检查的路径。</p>
{box('<b>只调整一个上限时，优先考虑 2 条。</b> 双场景有 433 / 454 条能耗不变，长任务流有 215 / 299 条不变，两组都省下约 22% 的求解 CPU 时间，未丢解。若优先逐条降低能耗，保留 4 条更好。此处与实验四有样本重合，属于事后比较。所有主表仍采用 4 条。')}
''')
if __name__=='__main__':render()
