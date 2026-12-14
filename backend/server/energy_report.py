"""Printable, escaped handover reports for owner-scoped dispatch plans."""
from html import escape
import json
import math

from .energy_events import CHECK_LABELS, describe_action, describe_event, outstanding_actions, plan_events
from .energy_review_text import describe_review_item, stamp


LABELS = {
    'id': ('方案编号', 'Plan ID'), 'created_at': ('生成时间', 'Created'),
    'input_hash': ('输入指纹', 'Input fingerprint'), 'case_id': ('历史窗口', 'Historical window'),
    'method': ('预测方法', 'Forecast method'), 'load_factor': ('负荷倍率', 'Load multiplier'),
    'initial_soc': ('初始荷电状态', 'Initial state of charge'),
    'cost_usd_48h': ('预计总成本（美元）', 'Estimated total cost (USD)'),
    'min_soc': ('最低荷电状态', 'Minimum state of charge'),
    'end_soc': ('期末荷电状态', 'Final state of charge'),
    'critical_reserve_hours_at_min_soc': ('最低关键负荷储备（小时）', 'Minimum critical-load reserve (h)'),
    'mip_gap': ('求解最优性差距', 'Solver optimality gap'),
    'max_constraint_residual': ('最大约束残差', 'Maximum constraint residual'),
    'solver_seconds': ('求解时间（秒）', 'Solve time (s)'),
    'water_kwh': ('供水用电量（千瓦时）', 'Water energy (kWh)'),
    'time': ('当地时间', 'Local time'), 'pv_kw': ('光伏（千瓦）', 'PV (kW)'),
    'fixed_load_kw': ('固定负荷（千瓦）', 'Fixed load (kW)'),
    'water_kw': ('供水（千瓦）', 'Water (kW)'), 'diesel_kw': ('柴油机（千瓦）', 'Diesel (kW)'),
    'charge_kw': ('充电（千瓦）', 'Charge (kW)'), 'discharge_kw': ('放电（千瓦）', 'Discharge (kW)'),
    'soc': ('电池荷电状态', 'Battery state of charge'),
    'status': ('复核状态', 'Review status'), 'reviewer': ('复核人', 'Reviewer'),
    'note': ('复核意见', 'Review note'), 'plan_id': ('方案编号', 'Plan ID'),
    'station': ('观测站', 'Observation station'), 'weather': ('天气资料', 'Weather source'),
    'satellite': ('卫星资料', 'Satellite source'), 'run_init_time': ('气象起报', 'Weather initialization'),
    'run_available_assumed': ('假设可用时间', 'Assumed available time'),
    'model_sha256': ('模型SHA256', 'Model SHA256'),
    'fengyun_used': ('风云实际使用', 'Fengyun used'),
    'fengyun_summary': ('风云输入与实验状态', 'Fengyun inputs and experimental status'),
    'rationale': ('采纳理由', 'Selection rationale'), 'selected_at': ('采纳时间', 'Adopted at'),
    'quality': ('求解质量', 'Solver quality'), 'checks': ('现场核对', 'Site checks'),
}
PERCENT_FIELDS = {'initial_soc', 'min_soc', 'end_soc', 'soc', 'mip_gap'}


def text(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    return escape(str(value), quote=True)


def label(key, lang):
    return LABELS.get(key, (key, key))[lang == 'en']


def display(value, key='', lang='zh'):
    if value is None:
        return '—'
    if isinstance(value, (float, int)) and not isinstance(value, bool):
        if not math.isfinite(value):
            return '—'
        if key in PERCENT_FIELDS:
            return f'{value * 100:.1f}%'
        return f'{value:,.2f}'
    translations = {'reviewed': ('已复核', 'Reviewed'), 'needs_data': ('待补充数据', 'Needs data'),
                    'nwp_corrected': ('数值天气预报校正', 'Corrected NWP'),
                    'smart_persistence': ('智能持续性', 'Smart persistence'), 'nwp_raw': ('原始数值天气预报', 'Raw NWP'),
                    'converged': ('已达求解目标', 'Gap target met'), 'limited': ('求解受限', 'Solver limited')}
    if isinstance(value, str) and value in translations:
        return text(translations[value][lang == 'en'])
    return text(value)


def fields(values, lang):
    return '<dl>' + ''.join(f'<dt>{text(label(key, lang))}</dt><dd>{display(value, key, lang)}</dd>' for key, value in values.items()) + '</dl>'


def bullet_list(items, empty):
    """Escaped bullet list; `empty` is plain text shown when there is nothing to list."""
    if not items:
        return f'<p>{text(empty)}</p>'
    return '<ul>' + ''.join(f'<li>{text(item)}</li>' for item in items) + '</ul>'


def checks_summary(checks, lang):
    """One readable line for the structured site checks, in the review form's order."""
    index = lang == 'en'
    answer = ('Yes', 'No') if index else ('是', '否')
    return '; '.join(f'{CHECK_LABELS[key][index]}: {answer[0] if checks.get(key) else answer[1]}' for key in CHECK_LABELS)


def review_view(review, lang):
    """A review as displayed: structured checks become text, reviews without checks omit the row."""
    view = dict(review)
    checks = view.pop('checks', None)
    if checks:
        view['checks'] = checks_summary(checks, lang)
    return view


STATE_LABELS = {'passed': ('通过', 'Passed'), 'failed': ('失败', 'Failed'), 'unverified': ('未核实', 'Unverified'),
                'limitation': ('有限制', 'Limitation'), 'confirmed': ('已确认', 'Confirmed'),
                'unconfirmed': ('未确认', 'Unconfirmed'), 'issue': ('有问题', 'Issue')}
LAYER_LABELS = {'input': ('输入复核', 'Input review'), 'numerical': ('数值方案复核', 'Numerical-plan review'),
                'site': ('现场确认', 'Site confirmation')}
MODE_LABELS = {'automatic': ('自动检查', 'Automatic check'), 'operator': ('运行人员确认', 'Operator confirmation')}
RESPONSIBLE_LABELS = {'system': ('系统', 'System'), 'site_operator': ('现场运行人员', 'Site operator')}


def review_item_html(item, lang):
    """One review item: state, wording, how it is checked, who is responsible and any accepted limitation."""
    index = lang == 'en'
    sentence = (item.get('text') or {}).get(lang) or describe_review_item(item, lang)
    mode, owner = MODE_LABELS.get(item.get('mode'), ('', ''))[index], RESPONSIBLE_LABELS.get(item.get('responsible'), ('', ''))[index]
    criterion = (item.get('criterion') or {}).get(lang, '')
    detail = f'{mode} · {owner} · ' + ('完成标准：' if not index else 'Completion criterion: ') + criterion
    accepted = ''
    record = item.get('acceptance')
    if record and item.get('accepted'):
        accepted = '<br>' + text(('已接受：' if not index else 'Accepted: ') + f'{record.get("accepted_by")} · {stamp(record.get("created_at"))} · {record.get("rationale")}')
    elif record:
        accepted = '<br>' + text('先前的接受已失效，因为该项内容已变化。' if not index else 'An earlier acceptance no longer applies because the item changed.')
    title = (item.get('title') or {}).get(lang, item.get('id', ''))
    return (f'<li><strong>[{text(STATE_LABELS.get(item.get("state"), (item.get("state"), item.get("state")))[index])}] {text(title)}</strong> — '
            f'{text(sentence)}<br><small>{text(detail)}</small>{accepted}</li>')


def review_sections(record, lang):
    """Readiness, the three review layers and the site evidence history, exactly as derived for the interface."""
    items = record.get('review_items') or []
    if not items:
        return ''
    zh, index = lang == 'zh', lang == 'en'
    state = record.get('review_readiness') or {}
    sentence = (state.get('text') or {}).get(lang, '')
    source = record.get('review_source')
    origin = ''
    if source:
        origin = '<p><small>' + text(('参数来源：' if zh else 'Parameter source: ') + f'{source.get("file")} {source.get("version")} (SHA256 {source.get("sha256")})') + '</small></p>'
    layers = ''
    for layer in ('input', 'numerical', 'site'):
        members = [item for item in items if item.get('layer') == layer]
        if members:
            layers += f'<h3>{text(LAYER_LABELS[layer][index])}</h3><ul>' + ''.join(review_item_html(item, lang) for item in members) + '</ul>'
    titles = {item['id']: (item.get('title') or {}).get(lang, item['id']) for item in items}
    evidence = record.get('review_evidence') or []
    if evidence:
        heads = ['事项', '状态', '观测值', '观测时间', '提供者', '依据', '说明', '记录时间'] if zh else             ['Item', 'Status', 'Observation', 'Observed at', 'Supplied by', 'Reference', 'Note', 'Recorded at']
        rows = ''
        for entry in evidence:
            observed = f'{entry["value"]:g} {entry.get("unit") or ""}'.strip() if isinstance(entry.get('value'), (int, float)) else '—'
            cells = [titles.get(entry.get('item'), entry.get('item')), STATE_LABELS.get(entry.get('status'), ('', ''))[index], observed,
                     stamp(entry.get('observed_at')), entry.get('supplied_by'), entry.get('reference') or '—', entry.get('note') or '—',
                     stamp(entry.get('created_at'))]
            rows += '<tr>' + ''.join(f'<td>{text(cell)}</td>' for cell in cells) + '</tr>'
        table = '<table><thead><tr>' + ''.join(f'<th>{text(head)}</th>' for head in heads) + f'</tr></thead><tbody>{rows}</tbody></table>'
    else:
        table = '<p>' + text('尚未记录现场证据。' if zh else 'No site evidence recorded.') + '</p>'
    files = record.get('review_attachments') or []
    if files:
        item_of = {entry.get('evidence_id'): entry.get('item') for entry in evidence}
        entries = ''
        for f in files:
            title = titles.get(item_of.get(f.get('evidence_id')), '')
            entries += (f'<li>{text(title + " · " if title else "")}<a href="/api/energy/attachments/{int(f["attachment_id"])}">{text(f.get("name"))}</a>'
                        f'{text(" · " + str(f.get("size")) + " B · SHA256 " + str(f.get("sha256"))[:16] + "…")}</li>')
        note = '附件须登录后下载；SHA256 用于核对文件未被更改。' if zh else 'Files download only after sign-in; the SHA256 shows that a file has not been changed.'
        table += f'<h3>{"附件" if zh else "Attached files"}</h3><ul>{entries}</ul><p><small>{text(note)}</small></p>'
    return (f'<section><h2>{"复核就绪状态" if zh else "Review readiness"}</h2><p><strong>{text(sentence)}</strong></p>{origin}</section>'
            f'<section><h2>{"复核项目" if zh else "Review items"}</h2>{layers}</section>'
            f'<section><h2>{"现场证据记录" if zh else "Site evidence records"}</h2>{table}</section>')


def chart(hourly, series, title, lang, percent=False):
    valid = [float(row[key]) for row in hourly for key, _, _ in series
             if isinstance(row.get(key), (int, float)) and math.isfinite(row[key])]
    if not valid:
        return '<p>' + ('暂无曲线数据' if lang == 'zh' else 'No series available') + '</p>'
    maximum = 1 if percent else max(max(valid), 1)
    elements = []
    for key, name, color in series:
        points = []
        for index, row in enumerate(hourly):
            value = row.get(key)
            if isinstance(value, (float, int)) and math.isfinite(value):
                points.append(f'{48 + index / max(len(hourly) - 1, 1) * 720:.2f},{180 - value / maximum * 145:.2f}')
            elif points:
                elements.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{" ".join(points)}"/>')
                points = []
        if points:
            elements.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{" ".join(points)}"/>')
    legend = ''.join(f'<span><i style="background:{color}"></i>{text(name)}</span>' for _, name, color in series)
    top = '100%' if percent else f'{maximum:.0f} kW'
    start = text(hourly[0].get('time', ''))
    end = text(hourly[-1].get('time', ''))
    return f'<figure><figcaption>{text(title)}</figcaption><div class="legend">{legend}</div><svg viewBox="0 0 800 224" role="img" aria-label="{text(title)}"><title>{text(title)}</title><path d="M48 30V180H768" fill="none" stroke="#bbcdd0"/><path d="M48 108H768" stroke="#e3ecee"/><text x="3" y="35">{top}</text><text x="24" y="184">0</text>{"".join(elements)}<text x="48" y="211">{start}</text><text x="768" y="211" text-anchor="end">{end}</text></svg></figure>'


SOURCE_STATE = {'used': ('已使用', 'Used'), 'pending': ('待核验，未使用', 'Pending, not used'), 'fallback': ('已选择但回退到校正GFS', 'Chosen but fell back to corrected GFS'), 'available_not_used': ('可用，本方案未使用', 'Available, not used by this plan')}


def provenance_section(record, lang):
    """Facility configuration, the sources the plan actually used and the version of the knowledge graph behind its explanations."""
    zh, index = lang == 'zh', lang == 'en'
    configuration = record.get('configuration') or {}
    usage = record.get('source_usage') or []
    if not configuration and not usage:
        return ''
    facts = {}
    if configuration.get('recorded'):
        facts['config'] = f'{configuration.get("config_id")} · {configuration.get("version")} · SHA256 {str(configuration.get("sha256"))[:16]}…'
    elif configuration:
        facts['config'] = '未记录（旧记录）' if zh else 'Not recorded (older record)'
    rows = []
    for row in usage:
        state = SOURCE_STATE.get(row.get('state'), ('已使用', 'Used') if row.get('used') else ('未使用', 'Not used'))[index]
        rows.append(f'{(row.get("name") or {}).get(lang, row.get("source"))}: {state}' + (f' ({row["recorded_as"]})' if row.get('recorded_as') else ''))
    graph = str(record.get('graph_version') or '')[:12]
    labels = ('设施配置', 'Facility configuration')[index]
    body = f'<dl><dt>{text(labels)}</dt><dd>{text(facts.get("config", "—"))}</dd><dt>{text(("知识图谱版本", "Knowledge graph version")[index])}</dt><dd>{text(graph or "—")}</dd></dl>'
    return f'<section><h2>{"配置与数据来源使用" if zh else "Configuration and source usage"}</h2>{body}{bullet_list(rows, "—")}</section>'


def answers_section(answers, lang):
    """The assistant answers recorded for the plan with their citations; empty when no answers were asked for."""
    if answers is None:
        return ''
    zh, index = lang == 'zh', lang == 'en'
    heading = '助手回答与引用' if zh else 'Assistant answers and their citations'
    if not answers:
        return f'<section><h2>{heading}</h2><p>{text("尚无助手回答。" if zh else "No assistant answers were recorded for this plan.")}</p></section>'
    articles = ''
    for answer in answers:
        current = answer.get('citations_current')
        status = ('引用仍然有效' if current else '引用对应较早版本，需重新提问') if current is not None and zh else (
            'Citations are current' if current else 'Citations refer to an earlier version; ask again for current ones') if current is not None else (
            '未记录引用版本' if zh else 'No citation version was recorded')
        mode = (answer.get('mode_description') or {}).get(lang, '')
        cites = []
        for c in answer.get('citations') or []:
            name = (c.get('name') or {}).get(lang) or c.get('entity') or ''
            version = str(c.get('source_sha256') or c.get('source_version') or '—')[:12]
            who = c.get('source_author') or ('未记录作者' if zh else 'author not recorded')
            when = c.get('source_date') or ('未记录日期' if zh else 'date not recorded')
            cites.append(f'{name} · {c.get("source_title") or c.get("source") or "—"} · {"版本" if zh else "version"} {version} · {who} · {when}')
        articles += (f'<article class="review"><p><strong>{"问题" if zh else "Question"}:</strong> {text(str(answer.get("question"))[:500])}</p>'
                     f'<p>{text(str(answer.get("answer"))[:2000])}</p><p><small>{text(mode)} · {text(status)} · {text(str(answer.get("created_at") or ""))}</small></p>'
                     f'{bullet_list(cites, "—") if cites else ""}</article>')
    return f'<section><h2>{heading}</h2>{articles}</section>'


def render_report(record, lang, answers=None):
    zh = lang == 'zh'
    title = '48 小时能源调度交接报告' if zh else '48-hour energy dispatch handover'
    packet = record.get('packet') or {}
    plan = packet.get('plan') or {}
    hourly = plan.get('hourly') or []
    forecast = packet.get('forecast') or {}
    kpis = [('预计总成本', 'Estimated total cost', plan.get('cost_usd_48h'), 'USD', ''),
            ('光伏预测电量', 'Forecast PV energy', forecast.get('pv_kwh_48h'), 'kWh', ''),
            ('最低荷电状态', 'Minimum state of charge', plan.get('min_soc'), '', 'min_soc'),
            ('最低关键负荷储备', 'Minimum critical-load reserve', plan.get('critical_reserve_hours_at_min_soc'), 'h', '')]
    cards = ''.join(f'<article class="kpi"><span>{text(item[0] if zh else item[1])}</span><strong>{display(item[2], item[4], lang)} <small>{item[3]}</small></strong></article>' for item in kpis)
    metadata = {key: record.get(key) for key in ('id', 'created_at', 'input_hash')}
    metadata.update(packet.get('input') or {})
    indicators = {key: value for key, value in plan.items() if key in LABELS and key != 'hourly'}
    columns = ['time', 'pv_kw', 'fixed_load_kw', 'water_kw', 'diesel_kw', 'charge_kw', 'discharge_kw', 'soc']
    table = '<table><thead><tr>' + ''.join('<th>' + text(label(key, lang)) + '</th>' for key in columns) + '</tr></thead><tbody>'
    table += ''.join('<tr>' + ''.join('<td>' + display(row.get(key), key, lang) + '</td>' for key in columns) + '</tr>' for row in hourly) + '</tbody></table>'
    power_series = [('pv_kw', '光伏' if zh else 'PV', '#16a085'), ('fixed_load_kw', '固定负荷' if zh else 'Fixed load', '#183d59'), ('diesel_kw', '柴油机' if zh else 'Diesel', '#c48b24')]
    charts = chart(hourly, power_series, '功率调度概览' if zh else 'Power dispatch overview', lang)
    charts += chart(hourly, [('soc', '电池荷电状态' if zh else 'Battery state of charge', '#147b79')], '电池荷电状态' if zh else 'Battery state of charge', lang, percent=True)
    reviews = ''.join('<article class="review">' + fields(review_view(review, lang), lang) + '</article>' for review in record.get('reviews', [])) or ('<p>暂无复核记录</p>' if zh else '<p>No reviews recorded</p>')
    selection = record.get('selection')
    selection_section = ''
    if selection:
        shown = {'rationale': selection.get('rationale'), 'selected_at': selection.get('created_at'),
                 'quality': selection.get('quality'), 'mip_gap': selection.get('mip_gap')}
        selection_section = f'<section><h2>{"采纳方案与理由" if zh else "Plan selection"}</h2>{fields(shown, lang)}</section>'
    windows = bullet_list([describe_event(event, lang) for event in plan_events(packet)], '—')
    actions = bullet_list([describe_action(action, lang) for action in outstanding_actions(packet, record.get('reviews', []), selection)],
                          '没有待办事项。' if zh else 'No outstanding actions.')
    technical = {key: packet.get(key) for key in ('scope', 'origin', 'timezone', 'feasible', 'quality', 'source', 'assumptions', 'attempts')}
    sources = {key: value for key, value in (packet.get('source') or {}).items()
               if key in {'station', 'weather', 'satellite', 'run_init_time', 'run_available_assumed', 'model_sha256', 'fengyun_used'}}
    fy = (packet.get('source') or {}).get('fengyun')
    if fy:
        sources['fengyun_summary'] = {key: fy.get(key) for key in ('experimental', 'recipe_version', 'registry_sha256', 'availability_basis', 'fallback_reason', 'used_samples')}
    scope = '历史参考场景 · 48 小时规划 · 当地时间 Indian/Mahe' if zh else 'Historical reference scenario · 48-hour planning · Indian/Mahe local time'
    return f'''<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<style>body{{font:14px system-ui,sans-serif;color:#213e46;max-width:1100px;margin:32px auto;padding:0 24px}}header{{border-bottom:3px solid #147b79;padding-bottom:22px}}h1{{font-size:28px;margin-bottom:12px}}h2{{font-size:19px;color:#135e61}}.scope{{color:#58747b}}section{{margin:28px 0}}.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:24px 0}}.kpi{{background:#eff6f5;border:1px solid #cfdfdf;border-radius:9px;padding:17px}}.kpi span{{display:block;font-size:12px;color:#506d75}}.kpi strong{{display:block;font-size:25px;margin-top:10px}}small{{font-size:12px}}dl{{display:grid;grid-template-columns:minmax(180px,1fr) 3fr;gap:10px}}dt{{color:#58747b}}dd{{margin:0;overflow-wrap:anywhere}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}table{{border-collapse:collapse;width:100%;font-size:11px}}th,td{{text-align:left;padding:8px 5px;border-bottom:1px solid #dce6e7}}th{{background:#eff5f5}}figure{{margin:20px 0;border:1px solid #dce6e7;padding:16px;border-radius:8px}}figcaption{{font-weight:600}}svg{{width:100%;height:auto}}svg text{{font:11px system-ui;fill:#627882}}.legend{{display:flex;gap:20px;font-size:12px;margin-top:10px}}i{{display:inline-block;width:10px;height:10px;margin-right:6px}}button{{float:right;background:#147b79;color:white;border:0;border-radius:5px;padding:10px 18px;cursor:pointer}}details{{border-top:1px solid #dce6e7;padding:18px 0}}summary{{cursor:pointer;font-weight:600}}.review{{border-bottom:1px solid #dce6e7}}@media(max-width:700px){{.kpis{{grid-template-columns:repeat(2,1fr)}}dl{{grid-template-columns:1fr}}}}@media print{{button{{display:none}}body{{margin:0;max-width:none;padding:0}}.kpi,figure{{break-inside:avoid}}thead{{display:table-header-group}}tr{{break-inside:avoid}}}}</style></head><body>
<header><button onclick="window.print()">{'打印 / 保存 PDF' if zh else 'Print / Save PDF'}</button><h1>{title}</h1><p class="scope">{scope}</p></header>
<div class="kpis">{cards}</div>
<section><h2>{'方案条件与输入指纹' if zh else 'Scenario and input fingerprint'}</h2>{fields(metadata, lang)}</section>
{selection_section}
<section><h2>{'调度概览' if zh else 'Dispatch overview'}</h2>{charts}</section>
<section><h2>{'关键时段' if zh else 'Important windows'}</h2>{windows}</section>
<section><h2>{'规划指标' if zh else 'Plan indicators'}</h2>{fields(indicators, lang)}</section>
<section><h2>{'资料来源与版本' if zh else 'Sources and version'}</h2>{fields(sources, lang)}</section>
<section><h2>{'逐小时调度明细' if zh else 'Hourly dispatch details'}</h2>{table}</section>
{review_sections(record, lang)}
{provenance_section(record, lang)}
{answers_section(answers, lang)}
<section><h2>{'复核记录' if zh else 'Reviews'}</h2>{reviews}</section>
<section><h2>{'待办事项' if zh else 'Outstanding actions'}</h2>{actions}</section>
<details><summary>{'数据来源、质量与技术详情' if zh else 'Provenance, quality and technical details'}</summary><pre>{text(technical)}</pre></details>
</body></html>'''
