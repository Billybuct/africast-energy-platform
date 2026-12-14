"""The plan layer of the knowledge graph: facts about one saved plan, derived on every read.

Nothing here is stored. The entities and relations come from the owner's plan record, so they can never
disagree with it, and every one of them names the snapshot or the records it was taken from. Individual
observations and plan results are kept apart from the general rules of the general layer by their `kind`.
"""
import re


def slug(name):
    return re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-') or 'unnamed'


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def plan_layer(plan, general_entities):
    """Entities, relations and sources for one plan record; `general_entities` says which general ids exist."""
    pid, packet = plan['id'], plan.get('packet') or {}
    snapshot, records = f'plan-snapshot:{pid}', f'plan-records:{pid}'
    configuration = plan.get('configuration') or {}
    sources = {
        snapshot: {'id': snapshot, 'kind': 'plan_snapshot', 'title': 'Saved numerical snapshot of the plan', 'location': f'/api/energy/plans/{pid}',
                   'version': plan.get('input_hash'), 'sha256': None, 'author': None, 'date': plan.get('created_at'),
                   'scope': 'This plan only; immutable', 'note': None, 'available': True},
        records: {'id': records, 'kind': 'plan_records', 'title': 'Adoption, reviews, site evidence and acceptances recorded for the plan',
                  'location': f'/api/energy/plans/{pid}', 'version': plan.get('input_hash'), 'sha256': None, 'author': None,
                  'date': plan.get('created_at'), 'scope': 'This plan and its owner only', 'note': None, 'available': True}}
    entities, relations = {}, []

    def entity(entity_id, kind, zh, en, source, attributes=None, valid_from=None, valid_to=None):
        entities[entity_id] = {'id': entity_id, 'type': kind, 'name': {'zh': zh, 'en': en}, 'attributes': attributes or {}, 'source': source,
                               'scope': 'plan', 'valid_from': valid_from, 'valid_to': valid_to}

    def relate(subject, predicate, obj, source, kind, attributes=None, valid_from=None, valid_to=None):
        relations.append({'subject': subject, 'predicate': predicate, 'object': obj, 'source': source, 'kind': kind, 'scope': 'plan',
                          'attributes': attributes or {}, 'valid_from': valid_from, 'valid_to': valid_to})

    plan_id = f'plan:{pid}'
    entity(plan_id, 'plan', '能源计划', 'Energy plan', snapshot,
           {'input': packet.get('input'), 'quality': packet.get('quality'), 'feasible': packet.get('feasible'), 'scope': packet.get('scope'),
            'origin': packet.get('origin'), 'input_hash': plan.get('input_hash')}, plan.get('created_at'))
    if configuration.get('recorded'):
        config_id = f'configuration:{configuration["sha256"][:12]}'
        entity(config_id, 'configuration', '设施配置', 'Facility configuration', snapshot,
               {key: configuration.get(key) for key in ('config_id', 'version', 'sha256', 'source_file', 'case_type', 'matches_current')}, configuration.get('recorded_at'))
        relate(plan_id, 'calculated_with', config_id, snapshot, 'plan_result', valid_from=configuration.get('recorded_at'))
        if 'facility:praslin-reference' in general_entities:
            relate(config_id, 'describes', 'facility:praslin-reference', snapshot, 'plan_result')
    method = (packet.get('input') or {}).get('method')
    if method:
        entity(f'method:{method}', 'forecast_method', f'预测方法 {method}', f'Forecast method {method}', snapshot, {'name': method}, plan.get('created_at'))
        relate(plan_id, 'uses_method', f'method:{method}', snapshot, 'plan_result')
    source = packet.get('source') or {}
    fallback = _number((packet.get('forecast') or {}).get('missing_fallback_hours'))
    for general, key in (('source:gfs-open-meteo', 'weather'), ('source:iodc-open-meteo', 'satellite')):
        if general in general_entities and source.get(key):
            relate(plan_id, 'uses_source', general, snapshot, 'plan_result',
                   {'recorded_as': source.get(key), 'run_init_time': source.get('run_init_time') if key == 'weather' else None,
                    'availability_assumed': source.get('run_available_assumed') if key == 'weather' else None, 'missing_fallback_hours': fallback})
    if 'model:forecast-models' in general_entities and source.get('model_sha256'):
        relate(plan_id, 'uses_model', 'model:forecast-models', snapshot, 'plan_result',
               {'recorded_sha256': source.get('model_sha256'), 'matches_frozen_model': source.get('model_sha256') == general_entities['model:forecast-models']['attributes'].get('sha256')})
    trace = source.get('fengyun') if isinstance(source.get('fengyun'), dict) else None
    if 'source:fengyun-fy4b-agri-ssr' in general_entities:
        if trace and trace.get('used') is True and source.get('fengyun_used') is True:
            relate(plan_id, 'uses_source', 'source:fengyun-fy4b-agri-ssr', snapshot, 'plan_result',
                   {'recipe_version': trace.get('recipe_version'), 'experimental': trace.get('experimental'), 'registry_sha256': trace.get('registry_sha256'),
                    'availability_basis': trace.get('availability_basis'), 'latest_age_hours': trace.get('latest_age_hours'), 'clear_sky_index': trace.get('clear_sky_index')})
            for sample in trace.get('used_samples') or []:
                if not isinstance(sample, dict) or not sample.get('sha256'):
                    continue
                digest = str(sample['sha256'])[:12]
                used_id = f'used_sample:{pid}:{digest}'
                entity(used_id, 'used_sample', '本方案使用的风云样本', 'Fengyun sample used by this plan', snapshot,
                       {key: sample.get(key) for key in ('filename', 'sha256', 'observation_start_utc', 'observation_end_utc', 'available_time_assumed', 'ssi_w_m2', 'dqf')},
                       sample.get('observation_start_utc'), sample.get('observation_end_utc'))
                relate(plan_id, 'uses_sample', used_id, snapshot, 'plan_result')
                if f'satellite_sample:{digest}' in general_entities:
                    relate(used_id, 'instance_of', f'satellite_sample:{digest}', snapshot, 'plan_result')
        elif trace:
            relate(plan_id, 'fell_back_from', 'source:fengyun-fy4b-agri-ssr', snapshot, 'plan_result',
                   {'reason': trace.get('fallback_reason'), 'recipe_version': trace.get('recipe_version'), 'experimental': trace.get('experimental')})
        elif source.get('fengyun_used') is False:
            relate(plan_id, 'does_not_use', 'source:fengyun-fy4b-agri-ssr', snapshot, 'plan_result', {'reason': 'fengyun_used is false in the snapshot'})
    plan_values = packet.get('plan') if isinstance(packet.get('plan'), dict) else {}
    indicators = [('cost_usd_48h', '48 小时成本', '48-hour cost', 'USD', 'indicator:objective-cost'),
                  ('min_soc', '最低荷电状态', 'Minimum state of charge', 'fraction', None),
                  ('end_soc', '期末荷电状态', 'Final state of charge', 'fraction', None),
                  ('critical_reserve_hours_at_min_soc', '关键负荷备用时长', 'Critical-load reserve', 'h', 'indicator:critical-reserve'),
                  ('water_kwh', '水处理电量', 'Water-treatment energy', 'kWh', None), ('mip_gap', '求解间隙', 'Solver optimality gap', 'fraction', None),
                  ('max_constraint_residual', '最大约束残差', 'Maximum constraint residual', '', None)]
    for key, zh, en, unit, general in indicators:
        value = _number(plan_values.get(key))
        if value is None:
            continue
        indicator_id = f'indicator:{pid}:{key}'
        entity(indicator_id, 'plan_indicator', zh, en, snapshot, {'value': value, 'unit': unit, 'field': f'plan.{key}'}, plan.get('created_at'))
        relate(plan_id, 'has_indicator', indicator_id, snapshot, 'plan_result')
        if general and general in general_entities:
            relate(indicator_id, 'instance_of', general, snapshot, 'plan_result')

    def person(name, role, target, predicate):
        person_id = f'person:{slug(name)}'
        if person_id not in entities:
            entity(person_id, 'person', str(name), str(name), records, {'name': str(name), 'note': 'name as entered in a record of this plan'})
        relate(person_id, predicate, target, records, 'observation', {'role': role})

    for item in plan.get('review_items') or []:
        item_id = f'review_item:{pid}:{item["id"]}'
        entity(item_id, 'review_item', (item.get('title') or {}).get('zh', item['id']), (item.get('title') or {}).get('en', item['id']),
               records if item.get('layer') == 'site' else snapshot,
               {'item': item['id'], 'layer': item.get('layer'), 'state': item.get('state'), 'mode': item.get('mode'), 'values': item.get('values'),
                'text': item.get('text'), 'accepted': item.get('accepted')}, plan.get('created_at'))
        relate(plan_id, 'has_review_item', item_id, snapshot, 'plan_result')
        if f'rule:review.{item["id"]}' in general_entities:
            relate(item_id, 'evaluated_by', f'rule:review.{item["id"]}', snapshot, 'plan_result')
        reserve_indicator = f'indicator:{pid}:critical_reserve_hours_at_min_soc'
        if item['id'] == 'reserve' and reserve_indicator in entities:
            relate(item_id, 'checks', reserve_indicator, snapshot, 'plan_result')
    def superseded(records, key):
        """When each record was replaced: the time the next record of the same item was saved, or None while it is still current."""
        result = {}
        for record in records:
            newer = [n for n in records if n['item'] == record['item'] and n[key] > record[key]]
            result[record[key]] = min(newer, key=lambda n: n[key])['created_at'] if newer else None
        return result

    evidence_records = plan.get('review_evidence') or []
    replaced = superseded(evidence_records, 'evidence_id')
    for record in evidence_records:
        evidence_id = f'evidence:{pid}:{record["evidence_id"]}'
        end = replaced[record['evidence_id']]
        entity(evidence_id, 'site_evidence', '现场证据', 'Site evidence', records,
               {key: record.get(key) for key in ('item', 'status', 'value', 'unit', 'observed_at', 'supplied_by', 'reference', 'note')}, record.get('observed_at'), end)
        relate(evidence_id, 'supports', f'review_item:{pid}:{record["item"]}', records, 'observation', valid_from=record.get('observed_at'), valid_to=end)
        person(record['supplied_by'], 'supplied the observation', evidence_id, 'supplied')
        for attachment in record.get('attachments') or []:
            attachment_id = f'attachment:{pid}:{attachment["attachment_id"]}'
            entity(attachment_id, 'attachment', '附件', 'Attached file', records,
                   {key: attachment.get(key) for key in ('name', 'content_type', 'size', 'sha256')}, attachment.get('created_at'))
            relate(attachment_id, 'supports', evidence_id, records, 'observation', valid_from=attachment.get('created_at'))
    acceptance_records = plan.get('review_acceptances') or []
    replaced = superseded(acceptance_records, 'acceptance_id')
    for record in acceptance_records:
        acceptance_id = f'acceptance:{pid}:{record["acceptance_id"]}'
        end = replaced[record['acceptance_id']]
        entity(acceptance_id, 'acceptance', '限制接受', 'Accepted limitation', records,
               {'item': record.get('item'), 'accepted_by': record.get('accepted_by'), 'rationale': record.get('rationale')}, record.get('created_at'), end)
        relate(acceptance_id, 'applies_to', f'review_item:{pid}:{record["item"]}', records, 'observation', valid_from=record.get('created_at'), valid_to=end)
        person(record['accepted_by'], 'accepted the limitation', acceptance_id, 'accepted')
    selection = plan.get('selection')
    if selection:
        selection_id = f'selection:{pid}'
        entity(selection_id, 'selection', '采纳记录', 'Plan adoption', records,
               {'rationale': selection.get('rationale'), 'quality': selection.get('quality'), 'mip_gap': selection.get('mip_gap')}, selection.get('created_at'))
        relate(selection_id, 'adopts', plan_id, records, 'observation', valid_from=selection.get('created_at'))
    for index, review in enumerate(plan.get('reviews') or [], start=1):
        review_id = f'review:{pid}:{index}'
        entity(review_id, 'review', '运行人员复核', 'Operator review', records,
               {'status': review.get('status'), 'reviewer': review.get('reviewer'), 'note': review.get('note'), 'checks': review.get('checks')}, review.get('created_at'))
        relate(review_id, 'reviews', plan_id, records, 'observation', valid_from=review.get('created_at'))
        person(review['reviewer'], 'reviewed the plan', review_id, 'reviewed')
    entity(f'report:{pid}', 'report', '交接报告', 'Handover report', records, {'url': f'/api/energy/plans/{pid}/report', 'languages': ['zh', 'en']})
    relate(f'report:{pid}', 'documents', plan_id, records, 'plan_result')
    return {'entities': entities, 'relations': relations, 'sources': sources}
