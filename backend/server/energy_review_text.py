"""Wording of the automatic review items in Chinese and English.

Every value in a sentence is taken from the item itself, so the interface, the report and the
assistant show the same facts.
"""
from datetime import datetime


def _clock(value):
    return str(value)[:16].replace('T', ' ') if isinstance(value, str) and value else '—'


def _percent(value, digits=1):
    return f'{value * 100:.{digits}f}%' if isinstance(value, (int, float)) else '—'


def _kw(value):
    return f'{value:.2f} kW' if isinstance(value, (int, float)) else '—'


def _kwh(value):
    return f'{value:.2f} kWh' if isinstance(value, (int, float)) else '—'


def _power_balance(state, v, pick):
    where = _clock(v.get('time'))
    if state == 'failed' and v.get('kind') == 'deficit':
        return pick(f'{where} 起的小时出现负荷缺口 {_kw(-v.get("residual_kw"))}。',
                    f'Unserved load of {_kw(-v.get("residual_kw"))} in the hour starting {where}.')
    if state == 'failed':
        return pick(f'{where} 起的小时出现无法解释的多余功率 {_kw(v.get("residual_kw"))}，超过该小时光伏 {_kw(v.get("pv_kw"))}。',
                    f'Unexplained surplus of {_kw(v.get("residual_kw"))} in the hour starting {where}, above that hour\'s PV of {_kw(v.get("pv_kw"))}.')
    if not v.get('curtailed_hours'):
        return pick('所有小时功率均平衡。', 'Power balances in every hour.')
    return pick(f'所有小时功率均平衡；有 {v["curtailed_hours"]} 个小时弃光，共 {_kwh(v["curtailed_kwh"])}（峰值 {_kw(v["peak_curtailed_kw"])}）。',
                f'Power balances in every hour; PV is curtailed in {v["curtailed_hours"]} hour(s), {_kwh(v["curtailed_kwh"])} in total (peak {_kw(v["peak_curtailed_kw"])}).')


def _soc_limits(state, v, pick):
    span = f'{_percent(v.get("minimum"))}–{_percent(v.get("maximum"))}'
    if state == 'failed':
        return pick(f'{_clock(v.get("time"))} 起的小时结束时荷电状态 {_percent(v.get("soc"))}，超出 {span}。',
                    f'Charge of {_percent(v.get("soc"))} at the end of the hour starting {_clock(v.get("time"))} is outside {span}.')
    return pick(f'荷电状态保持在 {span} 之内（最低 {_percent(v.get("lowest"))}，最高 {_percent(v.get("highest"))}）。',
                f'Charge stays within {span} (lowest {_percent(v.get("lowest"))}, highest {_percent(v.get("highest"))}).')


def _soc_evolution(state, v, pick):
    if state == 'failed':
        return pick(f'{_clock(v.get("time"))} 起的小时能量变化与充放电不符，误差 {_kwh(v.get("max_error_kwh"))}（容许 {_kwh(v.get("tolerance_kwh"))}）。',
                    f'Energy change in the hour starting {_clock(v.get("time"))} does not match charging and discharging: error {_kwh(v.get("max_error_kwh"))} (tolerance {_kwh(v.get("tolerance_kwh"))}).')
    return pick(f'每小时能量变化与充放电（计效率）一致，最大误差 {v.get("max_error_kwh"):.2e} kWh。',
                f'Each hour\'s energy change matches charging and discharging after efficiency; largest error {v.get("max_error_kwh"):.2e} kWh.')


def _water_completion(state, v, pick):
    if state == 'failed':
        return pick(f'{v.get("day")} 的水处理电量为 {_kwh(v.get("energy_kwh"))}，要求 {_kwh(v.get("required_kwh"))}。',
                    f'Water treatment on {v.get("day")} is {_kwh(v.get("energy_kwh"))}; {_kwh(v.get("required_kwh"))} required.')
    return pick(f'{v.get("days")}个完整日各完成 {_kwh(v.get("required_kwh"))}（合计 {_kwh(v.get("energy_kwh"))}）。',
                f'{v.get("days")} complete day(s) each deliver {_kwh(v.get("required_kwh"))} ({_kwh(v.get("energy_kwh"))} in total).')


def _terminal_energy(state, v, pick):
    verdict = pick('一致', 'matches') if state == 'passed' else pick('不一致', 'does not match')
    return pick(f'期末荷电状态 {_percent(v.get("end_soc"))}，要求 {_percent(v.get("required_soc"))}：{verdict}。',
                f'End charge {_percent(v.get("end_soc"))}, required {_percent(v.get("required_soc"))}: {verdict}.')


def _reserve(state, v, pick):
    terms = (f'({_percent(v.get("minimum_soc"))} − {_percent(v.get("physical_floor"))}) × {v.get("capacity_kwh"):g} kWh × '
             f'{v.get("discharge_efficiency"):g} ÷ {v.get("critical_load_kw"):g} kW = {v.get("recomputed_hours"):.2f} h')
    recorded = f'{v.get("recorded_hours"):.2f} h'
    verdict = (pick(f'与计划记录值 {recorded} 一致', f'matches the plan value of {recorded}') if state == 'passed'
               else pick(f'与计划记录值 {recorded} 不一致', f'differs from the plan value of {recorded}'))
    return pick(f'备用时长 = (最低荷电 − 物理下限) × 容量 × 放电效率 ÷ 关键负荷 = {terms}，{verdict}。',
                f'Reserve = (minimum charge − physical floor) × capacity × discharge efficiency ÷ critical load = {terms}; {verdict}.')


def _solver(state, v, pick):
    if v.get('reason') == 'infeasible':
        return pick('求解未得到可行方案。', 'The solve produced no feasible plan.')
    gap = _percent(v.get('mip_gap'), 2)
    if state == 'limitation':
        return pick(f'求解在时间限制处停止，间隙 {gap}；需运行人员接受该限制。',
                    f'The solve stopped at its time limit with a {gap} gap; an operator has to accept this limitation.')
    if state == 'failed':
        return pick(f'约束残差 {v.get("residual"):.2e} 超过 {v.get("residual_limit"):g}。',
                    f'Constraint residual {v.get("residual"):.2e} exceeds {v.get("residual_limit"):g}.')
    return pick(f'已收敛，间隙 {gap}，约束残差 {v.get("residual"):.2e}。',
                f'Converged with a {gap} gap and a constraint residual of {v.get("residual"):.2e}.')


def _validity_interval(state, v, pick):
    if state == 'passed':
        return pick(f'{v.get("rows")}个连续整点行，自 {_clock(v.get("start"))} 至 {_clock(v.get("end"))}（含）。',
                    f'{v.get("rows")} consecutive hourly rows from {_clock(v.get("start"))} to {_clock(v.get("end"))} (inclusive).')
    return pick(f'计划行与自计划起点起的48小时预报时段不一致（共{v.get("rows")}行，首行 {_clock(v.get("start"))}）。',
                f'Plan rows do not match the 48-hour forecast horizon from the plan origin ({v.get("rows")} rows, first {_clock(v.get("start"))}).')


def _missing_data(state, v, pick):
    if state == 'passed':
        return pick('没有预报小时使用晴空回退值。', 'No forecast hour used the clear-sky fallback.')
    return pick(f'{v.get("hours")}个预报小时使用了晴空回退值。', f'{v.get("hours")} forecast hour(s) used a clear-sky fallback value.')


def _parameter_source(state, v, pick):
    if state == 'passed':
        return pick(f'{v.get("checked")}项设施参数均与案例规格一致。', f'All {v.get("checked")} facility parameters equal the case specification.')
    listed = '; '.join(f'{d["name"]}: {d["plan"]} / {d["specification"]}' for d in v.get('differences', []))
    return pick(f'参数与规格不一致（名称：计划值 / 规格值）：{listed}。', f'Parameters differ from the specification (name: plan / specification): {listed}.')


def _input_availability(state, v, pick):
    return pick(f'预报运行 {_clock(v.get("run_init_time"))} 的可得时间按假设为 {_clock(v.get("run_available_assumed"))}；没有接收记录证实。',
                f'Forecast run {_clock(v.get("run_init_time"))} is assumed available at {_clock(v.get("run_available_assumed"))}; no receipt record confirms this.')


def _facility_applicability(state, v, pick):
    facility, scope = v.get('facility') or '—', v.get('scope') or '—'
    return pick(f'参考设施（{facility}），范围“{scope}”；尚未与真实设施核实。',
                f'Reference facility ({facility}), scope "{scope}"; not confirmed against a real site.')


def stamp(value):
    """A time with its UTC offset, so an observation can never be misread as another zone."""
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return '—'
    offset = moment.strftime('%z')
    return f'{moment:%Y-%m-%d %H:%M}' + (f' (UTC{offset[:3]}:{offset[3:]})' if offset else '')


def _site(state, v, pick):
    if state == 'unconfirmed':
        return pick('尚无现场证据；请记录观测值、观测时间和提供者。',
                    'No site evidence recorded yet; record the observation, its time and who supplied it.')
    observed = f'{v["value"]:g} {v["unit"]}' if isinstance(v.get('value'), (int, float)) else ''
    who, when = v.get('supplied_by') or '—', stamp(v.get('observed_at'))
    if state == 'issue':
        return pick(f'已报告问题（{when}，{who}）：{v.get("note")}', f'Issue reported ({when}, {who}): {v.get("note")}')
    if v.get('reason') == 'differs_from_plan':
        return pick(f'实测 {observed} 与计划假设 {v.get("plan_value"):g} kW 不同（{when}，{who}）；请说明理由后接受，或更正证据。',
                    f'Observed {observed} differs from the plan assumption of {v.get("plan_value"):g} kW ({when}, {who}); accept the difference with a rationale or correct the evidence.')
    detail_zh = ''.join(part for part in (f'，{observed}' if observed else '', f'，依据：{v["reference"]}' if v.get('reference') else '',
                                          f'，说明：{v["note"]}' if v.get('note') else ''))
    detail_en = ''.join(part for part in (f', {observed}' if observed else '', f', reference: {v["reference"]}' if v.get('reference') else '',
                                          f', note: {v["note"]}' if v.get('note') else ''))
    return pick(f'已确认（{when}，{who}）{detail_zh}。', f'Confirmed ({when}, {who}){detail_en}.')


def _fengyun_inputs(state, v, pick):
    files = ', '.join(v.get('used_samples') or []) or '—'
    if state == 'limitation':
        return pick(f'风云实验方法回退到校正后的GFS，记录原因：{v.get("fallback_reason")}。', f'The Fengyun experimental method fell back to the corrected GFS forecast; recorded reason: {v.get("fallback_reason")}.')
    return pick(f'风云实验方法使用了样本：{files}。可得时间按产品生成后30分钟假设，没有接收记录；方法 {v.get("recipe_version")} 的预测效果尚待多日验证。',
                f'The Fengyun experimental method used the samples: {files}. Availability is assumed (creation plus 30 minutes) with no receipt record; the skill of recipe {v.get("recipe_version")} is not yet validated over several days.')


WORDING = {
    'fengyun_inputs': _fengyun_inputs, 'input_availability': _input_availability, 'validity_interval': _validity_interval, 'missing_data': _missing_data,
    'parameter_source': _parameter_source, 'facility_applicability': _facility_applicability,
    'power_balance': _power_balance, 'soc_limits': _soc_limits, 'soc_evolution': _soc_evolution,
    'water_completion': _water_completion, 'terminal_energy': _terminal_energy, 'reserve': _reserve, 'solver': _solver,
    **{name: _site for name in ('equipment', 'fuel', 'critical_load', 'temporary_load', 'maintenance', 'water_requirement')},
}


def describe_review_item(item, lang):
    """One sentence for an item's result, with every value taken from the item itself."""
    def pick(zh_text, en_text):
        return zh_text if lang == 'zh' else en_text

    state, values = item.get('state'), item.get('values') or {}
    if state == 'unverified' and values.get('reason') == 'missing_data':
        return pick('无法检查：快照或案例规格缺少所需数值。',
                    'Cannot be checked: the snapshot or the case specification lacks the required values.')
    wording = WORDING.get(item.get('id'))
    return wording(state, values, pick) if wording else ''


def describe_readiness(state, items, lang):
    """One sentence for the readiness of a plan's review; items are the full list the state was derived from."""
    zh = lang == 'zh'
    titles = {item['id']: item['title'][lang] for item in items}
    names = lambda ids: ('、' if zh else ', ').join(titles.get(i, i) for i in ids)
    parts = []
    if state['blocking']:
        parts.append(f'存在失败项或已报告的问题：{names(state["blocking"])}。' if zh else f'Failed checks or reported issues: {names(state["blocking"])}.')
    if state['open']:
        parts.append(f'未决项：{names(state["open"])}。' if zh else f'Open items: {names(state["open"])}.')
    if state['accepted']:
        parts.append(f'已接受的限制：{names(state["accepted"])}。' if zh else f'Accepted limitations: {names(state["accepted"])}.')
    head = {'ready': ('就绪：', 'Ready: '), 'incomplete': ('未完成：', 'Incomplete: '), 'blocked': ('受阻：', 'Blocked: ')}[state['state']]
    body = ' '.join(parts) or ('没有未决或失败的复核项。' if zh else 'no open or failed review items.')
    return head[0 if zh else 1] + body
