"""Insert reproducible cold medians and independent audit results, then hash tracked evidence."""
from pathlib import Path
import sys,collections,re
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tables import *
def f(a,k):return float(a[k])
def t(a,k='elapsed_s'):return f(a,k)
def time_text():
    src=readcsv(ROOT/'timing.csv');a=readcsv(ROOT/'timing_summary.csv')
    assert len(a)==16 and all(int(x['n']) in (3,5) for x in a)
    lookup={(x['tag'],x['variant']):x for x in a}
    assert len(src)==sum(int(x['n'])for x in a)
    s=[f"同一台 Windows 11 主机、单线程数学库，16 个输入与版本组合共 {len(src)} 次独立进程，按轮次轮换顺序。每组先做 3 次，前三次极差超过中位数的 25% 或中位数距任一观察线不超过 0.5 秒再做 2 次。实际有 {sum(x['n']=='5' for x in a)} 组加测。计时从输入就绪后开始，包含入口、预检、首次编译、求解与选优，排除解释器启动、导入、附加核验及归档。该表只比较同一驱动下的串行冷计时。", '',
       '| 输入 | 版本 | 次数 | 总时间中位数 [最小, 最大] s | 首次安全中位 s | 超 15 / 18 / 20 s 次数 | 能耗 J | 实测非支配 |',
       '| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |']
    for r in a:
        s.append(f"| {r['tag']} | {r['variant']} | {r['n']} | {t(r):.2f} [{t(r,'min_elapsed_s'):.2f}, {t(r,'max_elapsed_s'):.2f}] | {t(r,'first_safe_s'):.2f} | {r['over_15']} / {r['over_18']} / {r['over_20']} | {f(r,'J'):.6f} | {'是' if r['pareto_observed']=='True' else '否'} |")
    s+=['','![时间范围与能耗](figures/energy_time.svg)','',
        '非支配按同输入的时间中位数和最终整机能耗计算，至少一个维度严格改善且另一维不变差才算支配。它没有计入波动、推导复杂度和跨工况交付。采样点仅限实际冷测的版本，不能把其他阶段的缓存时间加进来求前沿。','',
        '### 6.1　C0 各阶段中位数（秒）','',
        '| 输入 | 入口及预检 | 配额 | 菜单其余 | 组合 | 回放 | 初始认证 | 提名 | 重取轨迹 | 调频 DP | 最终认证 |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for r in a:
        if r['variant']!='C0':continue
        q=[t(r,'setup_s')+t(r,'lower_s')]+[t(r,k+'_s') for k in ('quota','menu','combine','replay','initial_cert','nomination','trace','dp','final_cert')]
        s.append('| '+r['tag']+' | '+' | '.join(f'{v:.3f}'for v in q)+' |')
    s+=['','每项分别取中位数，首列为两项中位数之和，各列相加不要求等于总时间中位数。首次调用的编译时间落在实际触发编译的阶段。§timing_summary.csv§ 同时提供首次安全、总时间及各阶段的最小与最大值。'.replace('§',chr(96)),'']
    def med(x,v,k='elapsed_s'):return t(lookup[x,v],k)
    def span(x,vs):return '、'.join(f"{med(x,v):.2f}" for v in vs)
    h='heavy_8';u='four_mix_8';p='PMMI';l='PLLI'
    s+=[f"- 同预算比较。four_mix_8 的 C0 与无联选 L1 分别为 {span(u,['C0','L1'])} 秒，L1 多耗 {f(lookup[u,'L1'],'J')-f(lookup[u,'C0'],'J'):.6f} J。放宽后的 L2 与 L3 分别为 {span(u,['L2','L3'])} 秒，L3 多耗 {f(lookup[u,'L3'],'J')-f(lookup[u,'L2'],'J'):.6f} J。由此可见在实测成本下关闭联选的能耗代价。"]
    for x in [l,p,h,u]:
        base=lookup[x,'C0'];v=min((r for r in a if r['tag']==x and r['variant']!='C0'),key=lambda r:abs(t(r)-t(base)))
        s.append(f"- {x} 与 C0 时间中位数最接近的已测对照为 {v['variant']}，用时相差 {abs(t(v)-t(base)):.2f} 秒，相对能耗 {float(v['delta_pct']):+.5f}%。")
    s+=[f"- 对 PMMI，4、6、8 个潜力名额分别为 {span(p,['C0','P6','P8'])} 秒，8 个名额降低 0.492245%。对 heavy_8，对应用时为 {span(h,['C0','P6','P8'])} 秒，后两项都只降低 0.003236%。",
        f"- four_mix_8 的 C0 提名阶段为 {med(u,'C0','nomination_s'):.4f} 秒，在 P8 和 J8 下 DP 分别为 {med(u,'P8','dp_s'):.3f} 和 {med(u,'J8','dp_s'):.3f} 秒。增加 DP 名额不能靠省去提名计算抵消。双场景 PLLI 直接配对与堆的组合阶段分别为 {med(l,'C0','combine_s'):.4f} 和 {med(l,'U','combine_s'):.4f} 秒。"]
    return '\n'.join(s)
def verify():
    rows=readcsv(ROOT/'independent_replay.csv')
    assert all(a['status']=='safe' and f(a,'upper_C')<=f(a,'limit_C')-1e-7 for a in rows)
    v={k:max(f(a,k)for a in rows) for k in ('abs_error_J','abs_event_error_C','abs_upper_error_C')}
    assert max(v.values())<1e-6
    return (f"新试验按完整输入与最终排程哈希去重，共 {len(rows)} 对获选结果，独立电热复核全部通过。相对求解器回执，能耗最大绝对差为 {v['abs_error_J']:.3g} J，原事件端点峰温最大差为 {v['abs_event_error_C']:.3g} ℃，连续上界最大差为 {v['abs_upper_error_C']:.3g} ℃。有 {sum(int(a['splits'])>0 for a in rows)} 份排程需要自适应细分。见 [independent_replay.csv](independent_replay.csv)。\n\n"
        "以 PHLI@48.32 为例，原事件峰温 48.305990℃，连续上界 48.317499℃，可证余量约 0.002501℃。C3 上界为 48.308122℃，能耗却高 4.704%。上界衡量能否认证，不能直接当作真实峰温或能耗的近似。PHHI@49.6 的调频恢复获选，49.55℃ 下没有安全赢家可复核，仍按未交付计。",v,len(rows))
def outputs():
    fixed()
    a=readcsv(ROOT/'panel_summary.csv');cold=readcsv(ROOT/'timing_summary.csv')
    arrivals=readcsv(ROOT/'holdout.csv');reg=readcsv(ROOT/'regression.csv')
    assert len(reg)==127 and len(set(q['full_input_hash']for q in reg))==115
    distinct={q['full_input_hash']:q for q in reg}
    assert len(arrivals)==4 and all(q['status']=='safe'for q in arrivals)
    gates={}
    for stage,arms in [('unified',['C1','C2','C2wide','C3','C4']),('nomination',['J4','J6','J8','P6','P8'])]:
        for k in arms:
            r=next(x for x in a if x['stage']==stage and x['variant']==k and x['panel']=='all')
            bad=[]
            if int(r['lost']):bad.append('lost_delivery')
            if float(r['max_pct'])>.25:bad.append('case_pct')
            if float(r['mean_pct'])>.05:bad.append('mean_pct')
            if k in ('P6','P8'):bad.append('budget_only')
            assert bad
            gates[k]=dict(n=int(r['n']),common=int(r['common']),lost=json.loads(r['lost_cases']),max_pct=float(r['max_pct']),
                  mean_pct=float(r['mean_pct']),worst=r['worst_case'],reasons=bad,stage='screen_only')
    pairs=readcsv(ROOT/'pair_prefix.csv')
    assert len(pairs)==86 and all(x['same_order']=='True' and float(x['max_score_error_J'])==0 for x in pairs)
    replay,errors,num=verify()
    report=ROOT/'REPORT_zh.md'
    b=report.read_text(encoding='utf8')
    for k,y in [('TIME',time_text()),('REPLAY',replay)]:
        left='<!-- AUTO_'+k+' -->';right='<!-- END_'+k+' -->'
        assert b.count(left)==b.count(right)==1
        b=b.split(left)[0]+left+'\n'+y+'\n'+right+b.split(right)[1]
    report.write_bytes(b.encode())
    r=readcsv(ROOT/'winning_paths.csv')
    assert len(r)==436 and len(readcsv(ROOT/'original_reproduction.csv'))==17
    save(ROOT/'decision.json',dict(reference=design['fixed'],adopt_for_review='unchanged Core C0',
           frozen=False,registration_changed=False,scope='research_only',
           budget=dict(checks=384,pool=128,seeds=20,dvfs=4,unique_certificates=24,seconds=600),
           criteria=design['margins'],rejections=gates,
           U=dict(decision='mathematical special case; optional implementation only',prefix_pairs=len(pairs),
             end_to_end=6,adopt_new_entry=False,reason='point-equivalent in the inspected prefix; no optimization gain; speed evidence limited to PLLI'),
           G=dict(decision='keep single representative only in current repeated-mix branch',
             rescue_observations=len(readcsv(ROOT/'mapping_rescue.csv')),global_quotas_changed=False),
           quality_cells=len(r),blind_safe=4,cold_runs=sum(int(x['n'])for x in cold),
           time_guides=design['observation_s'],core_cold=[{k:x[k]for k in ('tag','n','elapsed_s','min_elapsed_s','max_elapsed_s','over_15','over_18','over_20')} for x in cold if x['variant']=='C0'],
           baseline_reuse=dict(rows=127,distinct=115,distinct_status=dict(collections.Counter(x['adopted_status']for x in distinct.values())),
              current_crosscheck=dict(collections.Counter(x['current_crosscheck']for x in reg)),new_full_solver_runs_for_eliminated_arms=0),
           replay=dict(verified=num,errors=errors),notes=['negative controls retained','no new registration','no manuscript or chapter four edits','no baseline reruns']))
    files={}
    for folder in ('','algorithm','tools','figures','protocols','evidence'):
        for p in sorted((ROOT/folder).glob('*')):
            if not p.is_file() or p.name=='manifest.json' or p.suffix not in ('.md','.py','.csv','.svg','.json','.xz'):continue
            files[p.relative_to(ROOT).as_posix()]={'sha256':digest(p.read_bytes()),'bytes':p.stat().st_size}
    save(ROOT/'manifest.json',dict(reference=design['fixed'],design_commit='ce14b0b79788222ccf5a140dbdce2a50fa9e8576',
        holdout_gate_commit='efe5176a1e5b7159882fdbd6b755144024833ca5',files=files,
        runtime=unbox(next((ROOT/'evidence/cold').glob('*/*.gz')))['platform'],scope='all published research files except manifest; unpacked observations indexed inside evidence/*.index.json'))
    print(len(files),'files',num,'verified schedules, abs errors',errors)
if __name__=='__main__':outputs()
