"""Create the numerical appendix directly from the verified CSVs."""
import sys,os,csv
from pathlib import Path
from functools import lru_cache
root=Path(__file__).resolve().parent
tables=Path(os.environ.get('SLIM_TABLES',root/'tables'))
items=[]
def line(s=''):items.append(s)
def table(h,rows):
    line();line('| '+' | '.join(h)+' |')
    line('|---|'+'---:|'*(len(h)-1))
    for row in rows:
        assert len(row)==len(h)
        line('| '+' | '.join(str(a)for a in row)+' |')
    line()
@lru_cache(None)
def get(file):
    with open(tables/(file+'.csv')) as f:return list(csv.DictReader(f))
def select(file,**kw):
    return [r for r in get(file) if all(r[k]==v for k,v in kw.items())]
def number(r,k,p=2):return format(float(r[k]),f',.{p}f')
def energy(r):return format(float(r['energy_delta_pct']),'+.3f')
def nm(a):return {'ExactPlus':'Exact+','Yao-GE':'Yao（GE）'}.get(a,a)
versions={r['A']:r for r in select('versions',panel='main')}
order='ExactPlus Energy Four Two One Plain Local Init Final Short Twin Quota Lean Lean2 Bare Prefix Direct NoDP'.split()
order=[a for a in order if a in versions]
assert set(versions)==set(order)
lit=['Zhou','Li','CAuWS','Yao-GE']
line('# 完整实验表')
line()
line('[结论](README.md) · [改了哪些机制](METHOD.md) · [改写示例](WRITING.md) · [原始统计表](tables/)')
line()
line('本表用主实验、机制对照和额外复查三个层次呈现结果。能耗的变化量均先逐条计算相对差值，再对共同成功的输入取平均，正值表示能耗上升。CPU 时间取该组所有输入的进程时间均值，含失败。所有能耗均为模型仿真值。')
line()
line('## 一、主实验的修改代价')
line()
line('主样本 1,400 条。增、失与本批 Exact+ 的成功输入逐条比较。末两列给出能耗上升超过 1% 的条数与最大增幅，避免只看均值。Exact+、Repeat、Mirror 使用相同算法，原始时间见[重复计时](tables/repeat.csv)。')
risks={r['A']:r for r in select('risk',panel='main')}
table(['方案','成功','求解率 %','增 / 失','能耗变化 %','CPU ms','CPU 变化 %','超过 1%','最差 %'],
    [[nm(a),v['solved_a'],number(v,'pct_a'),v['gain']+' / '+v['lost'],energy(v),number(v,'cpu_a_ms'),number(v,'cpu_delta_pct',1),r['higher_1pct'],number(r,'worst_pct')]
    for a in order for v,r in [(versions[a],risks[a])]])
line('## 二、同一批输入上比较文献算法')
line()
line('下表以[选版表](tables/shortlist.csv)的共同交集计算平均能耗。每组取同一分母，便于对比。CPU 来自多批测量，适合比较量级。已保留未进入本表的所有方案和对应的[严格共同交集](tables/all_common.csv)、[各自五方交集](tables/five_way.csv)和[与四种方法分别配对的结果](tables/literature_pairs.csv)。')
for g,title in [('main','前三组去重'),('unique1850','五组去重'),('rate','实验一　请求速率'),('deadline','实验二　相对截止时间'),('scenes','实验三　场景数量，同时为实验四的外部比较'),('thermal','实验五　环境温度')]:
    data={r['arm']:r for r in select('shortlist',panel=g)}
    if not data:continue
    base=data['ExactPlus']
    line();line(f"### {title}（共 {int(base['n']):,} 条，共同成功 {int(base['common']):,} 条）")
    table(['算法','求解数','求解率 %','能耗 J','平均 CPU ms','中位 CPU ms','P90 CPU ms'],
      [[nm(a),r['solved'],number(r,'pct'),number(r,'J',3),number(r,'cpu_ms'),number(r,'median_ms'),number(r,'p90_ms')] for a in order+lit if a in data for r in [data[a]]])
if (tables/'ambient_pairs.csv').exists():
    line('### 40 ℃ 的能耗覆盖')
    line()
    line('Yao-GE 在这一档没有返回合格解，所有方法共同成功的交集为空。以下以各版和每种文献算法共同成功的输入比较。空交集没有能耗值。')
    table(['本文方法 / 文献方法','本文成功','文献成功','共同成功','本文 J','文献 J','能耗变化 %'],
      [[nm(a)+' / '+r['B'],r['solved_a'],r['solved_b'],r['common']]+(
       [number(r,'J_a',3),number(r,'J_b',3),energy(r)]if int(r['common'])else ['—']*3)
       for a in order if a in ('ExactPlus','Init','Final','Lean','Bare')for r in select('ambient_pairs',ambient='40',A=a)])
line('## 三、两个机制对照')
line()
line('实验四保持相同的场景内构造，每种联合版都与自己的独立首选拼接比较。实验五仅关闭相应评分和调频代价里的温度修正。两边仍执行实际电热验收。前后两个成功数和两项 CPU 时间均按“本版 / 对照”排列。')
for title,data in [('实验四　联合调度与独立首选，350 条',select('joint',scenes='all')),('实验五　温度修正与参考功耗，600 条',select('heat',rate='all',ambient='all'))]:
    line();line('### '+title)
    d={r['A']:r for r in data}
    table(['方案','求解数','增 / 失','共同成功','能耗变化 %','平均 CPU ms'],
     [[nm(a),r['solved_a']+' / '+r['solved_b'],r['gain']+' / '+r['lost'],r['common'],energy(r),number(r,'cpu_a_ms',1)+' / '+number(r,'cpu_b_ms',1)]for a in order for r in [d[a]]])
line('## 四、复查是否只在原实验上起作用')
line()
line('前三列分别为已用的 300 条复查、已用的 150 条短截止复查、本次新增的 300 条。其余列只针对新增数据。三者均不并入论文主样本。')
d={(r['panel'],r['A']):r for r in get('versions')}
table(['方案','原 300','短截止 150','新 300','增 / 失','能耗变化 %','CPU ms'],
 [[nm(a),d['validation',a]['solved_a'],d['focus',a]['solved_a'],r['solved_a'],r['gain']+' / '+r['lost'],energy(r),number(r,'cpu_a_ms',1)]for a in order for r in [d['new',a]]])
line('## 五、成功率与能耗的比较范围')
line()
line('以下逐一配对，列出本文方法比对应文献方法多解、少解的条数，以及共同成功样本上的能耗。两两比较与上面的共同交集比较分母不同。')
table(['本文方法 / 文献方法','多解','少解','共同成功','本文 J','文献 J','平均能耗变化 %'],
 [[nm(a)+' / '+nm(r['B']),r['gain'],r['lost'],r['common'],number(r,'J_a',3),number(r,'J_b',3),energy(r)]for a in order if a in ('ExactPlus','Four','Init','Final','Lean','Bare')for r in select('literature_pairs',panel='main',A=a)])
line('按速率、期限、场景数和环境温度分档见[各档绝对指标](tables/levels.csv)与[相对 Exact+ 的变化](tables/level_pairs.csv)。每组独立首选的逐档比较见[实验四](tables/joint.csv)。实验五还单列了[速率与温度的组合](tables/heat_rates.csv)、[对应温度修正效果](tables/heat.csv)和[四个温度均成功的配对](tables/matched_heat.csv)。')
Path(os.environ.get('SLIM_REPORT',root/'RESULTS.md')).write_text('\n'.join(items).strip()+'\n')
