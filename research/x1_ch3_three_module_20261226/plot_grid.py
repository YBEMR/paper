"""Reproducible 49-by-49 cell map. No graphics libraries required."""
from pathlib import Path
from xml.etree import ElementTree
import csv
root=Path(__file__).resolve().parent
def read(name):
    with (root/'tables'/name).open() as f:return {r['tag']:r for r in csv.DictReader(f)}
def main():
    cases=read('grid2401.csv')
    why=read('loss_detail.csv')
    labels=['三版均求解','三模块版和 Slim 求解','仅 Slim 求解，恢复候选可找回',
            '仅 Slim 求解，用到交界调整','三版均漏解，历史有可行解','松弛检验证明无解']
    colors=['#15538A','#28A39B','#F1AD35','#CB493E','#603792','#E5EBF0']
    groups=[[] for _ in colors]
    def category(tag):
        row=cases[tag]
        ok=tuple(row[a]=='ok' for a in ['Exact','Slim','Three'])
        if ok[0]:assert all(ok);return 0
        if ok[2]:assert ok[1];return 1
        if ok[1]:
            r=why[tag]
            if r['slim_menus_status']=='ok':
                assert r['slim_step']=='screen'
                return 2
            assert r['slim_step'] in ('move_left','move_right')
            return 3
        if row['classification']=='feasible':assert why[tag]['prior_Retry_witness'];return 4
        assert row['classification']=='infeasible_relaxed'
        return 5
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="818" viewBox="0 0 1160 818" role="img">',
         '<title>双场景 2401 种组合的求解结果及漏解分布</title>',
         '<desc>三模块版解出528种，Bridge精简版解出726种，Exact解出400种。横纵坐标分别为第一和第二场景中A类任务数。</desc>',
         '<rect width="1160" height="818" fill="#FFFFFF"/>',
         '<g font-family="Noto Sans CJK SC, Microsoft YaHei, PingFang SC, sans-serif">']
    def text(x,y,label,size=17,style=400,color='#18344C',align='start',extra=''):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{style}" fill="{color}" text-anchor="{align}" {extra}>{label}</text>')
    text(46,52,'双场景网格中，三模块版少解的 198 种组合集中在哪里？',30,700)
    text(47,90,'每个场景 120 个任务，时限 19 ms。每格代表一种组合，横纵坐标为 A 类任务数，B 类任务数为 120 减去对应的 A 类任务数。',16,400,'#456177')
    for a in range(36,85):
        for b in range(36,85):
            label=category(f'B_{a}_{b}')
            x=92+(a-36)*12
            y=138+(84-b)*12
            groups[label].append(f'M{x},{y}h11v11h-11z')
    values=list(map(len,groups))
    assert values==[400,128,173,25,1,1674] and sum(values)==len(cases)
    for color,rects in zip(colors,groups):
        svg.append(f'<path fill="{color}" d="{"".join(rects)}"/>')
    for n in range(36,85,4):
        text(98+(n-36)*12,749,n,15,500,align='middle')
        text(79,149+(84-n)*12,n,15,500,align='end')
    text(386,789,'第一场景的 A 类任务数',18,500,align='middle')
    text(33,432,'第二场景的 A 类任务数',18,500,align='middle',extra='transform="rotate(-90 33 432)"')
    text(731,157,'三版的求解结果',22,700)
    text(1112,157,'组合数',16,500,'#456177','end')
    for i,(name,color,v) in enumerate(zip(labels,colors,values)):
        y=202+46*i
        svg.append(f'<rect x="732" y="{y-15}" width="17" height="17" rx="2" fill="{color}"/>')
        text(761,y,name,16)
        text(1112,y,f'{v:,}',18,700,align='end')
    svg.append('<path d="M731 465H1112" fill="none" stroke="#CCD8E1"/>')
    text(731,510,'197 种在场景内就没有候选',21,700)
    text(731,546,'这些组合至少有一个场景的 A 类任务数',17)
    text(731,574,'为 36、37、38 或 64。另有 1 种组合',17)
    text(731,602,'（39，75）在全程时限检查时失败。',17)
    text(731,657,'黄色与红色合计 198 种。黄色表示仅恢复',16,400,'#456177')
    text(731,685,'Slim 的场景候选生成规则即可找回。诊断',16,400,'#456177')
    text(731,713,'结果未计入三模块版的正式成绩。',16,400,'#456177')
    svg.append('</g></svg>')
    raw='\n'.join(svg)+'\n'
    ElementTree.fromstring(raw)
    (root/'grid.svg').write_text(raw)
    print('PASS grid',values)
if __name__=='__main__':main()
