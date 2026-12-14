"""Controlled, read-only tools over the knowledge graph for the assistant.

Each tool returns structured values and, for every fact, the source it comes from and the version of that source.
Tools never calculate a schedule and never change anything. A tool that finds nothing says so in `unresolved`
instead of returning a guess. Arguments are validated against fixed lists.
"""
EQUIPMENT = {'pv': ['equipment:pv'], 'battery': ['equipment:battery'], 'diesel': ['equipment:diesel-1', 'equipment:diesel-2'],
             'fixed-load': ['equipment:fixed-load'], 'critical-load': ['equipment:critical-load'], 'water-task': ['equipment:water-task']}
SOURCES = {'gfs': 'source:gfs-open-meteo', 'iodc': 'source:iodc-open-meteo', 'amitie': 'source:amitie-station',
           'anse-boileau': 'source:anse-boileau-station', 'fengyun': 'source:fengyun-fy4b-agri-ssr'}
TOPICS = {'power': ['power-balance'], 'battery': ['battery-energy', 'soc-window', 'battery-limits', 'no-simultaneous', 'terminal-soc'],
          'soc': ['soc-window', 'terminal-soc'], 'diesel': ['diesel-output', 'diesel-timing'], 'water': ['water-task'],
          'terminal': ['terminal-soc'], 'reserve': ['spec.reserve-requirement'],
          'enforced': ['power-balance', 'battery-energy', 'soc-window', 'battery-limits', 'no-simultaneous', 'terminal-soc', 'diesel-output',
                       'diesel-timing', 'water-task']}
TOOLS = {
    'knowledge_equipment': {'argument': 'equipment', 'values': sorted(EQUIPMENT),
                            'description': 'Read the parameters of the reference facility equipment, with the source of each value'},
    'knowledge_constraints': {'argument': 'topic', 'values': sorted(TOPICS),
                              'description': 'Read the documented operating constraints and the constraints the research model enforces'},
    'knowledge_source_quality': {'argument': 'source', 'values': sorted(SOURCES),
                                 'description': 'Read the quality, status and availability assumptions of the data sources, and what this plan used'},
    'knowledge_review_requirements': {'argument': 'item', 'values': None,
                                      'description': 'Read the review rule, its source, the current state and the outstanding evidence of a review item of this plan'},
    'knowledge_search': {'argument': 'query', 'values': None,
                         'description': 'Search the knowledge graph; no full match means the evidence is missing'},
}
MAX_QUERY = 100
OUTSTANDING = {
    'unconfirmed': 'Record site evidence: the observation with its unit, its time and who or what supplied it.',
    'unverified': 'Accept the limitation with a rationale, or resolve it.',
    'limitation': 'Accept the limitation with a rationale, or resolve it.',
    'failed': 'Resolve the failed check and recalculate; a failed check cannot be accepted.',
    'issue': 'Record newer evidence that replaces the reported issue.',
}


def _cite(entities, sources, ids, plan_version=None):
    """Citations for the given entity ids: entity, name, source, source version and hash."""
    out, seen = [], set()
    for entity_id in ids:
        entity = entities.get(entity_id)
        if entity is None or entity_id in seen:
            continue
        seen.add(entity_id)
        source = sources.get(entity['source'], {})
        out.append({'entity': entity_id, 'name': entity['name'], 'scope': entity.get('scope'), 'source': entity['source'],
                    'source_title': source.get('title'), 'source_kind': source.get('kind'), 'source_version': source.get('version'),
                    'source_sha256': source.get('sha256'), 'source_author': source.get('author'), 'source_date': source.get('date'),
                    'source_scope': source.get('scope'), 'source_available': source.get('available', True)})
    return out


class KnowledgeTools:
    def __init__(self, knowledge):
        self.knowledge = knowledge

    @staticmethod
    def definitions():
        """Tool descriptions for a language model: names, one optional string argument, nothing else."""
        return TOOLS

    def run(self, name, args, plan):
        """Run one tool for a plan record. Unknown tools or arguments raise ValueError."""
        if name not in TOOLS:
            raise ValueError('Tool not allowed')
        spec = TOOLS[name]
        if not isinstance(args, dict) or set(args) - {spec['argument']}:
            raise ValueError('Unexpected tool argument')
        value = args.get(spec['argument'])
        if value is not None:
            if not isinstance(value, str) or not value.strip() or len(value) > MAX_QUERY:
                raise ValueError('Invalid tool argument')
            value = value.strip()
        if name == 'knowledge_search' and value is None:
            raise ValueError('Search needs a query')
        version, sources, entities, relations, context = self.knowledge._merged(plan)
        body = getattr(self, '_' + name)(value, plan, entities, relations, sources)
        return {'tool': name, 'args': {k: v for k, v in args.items() if v is not None}, 'graph_version': version, 'context': context, **body}

    def _knowledge_equipment(self, value, plan, entities, relations, sources):
        if value is not None and value not in EQUIPMENT:
            raise ValueError('Unknown equipment')
        ids = EQUIPMENT[value] if value else [i for group in EQUIPMENT.values() for i in group]
        ids = [i for n, i in enumerate(ids) if i in entities and i not in ids[:n]]
        gaps = [r['subject'] for r in relations if r['predicate'] == 'needed_for' and r['object'] in ids and entities.get(r['subject'], {}).get('type') == 'documentation_gap']
        unresolved = [{'entity': g, 'status': entities[g]['attributes'].get('status')} for g in dict.fromkeys(gaps)]
        if not ids:
            unresolved.append({'entity': None, 'status': 'The case specification could not be read, so no equipment parameters are available.'})
        return {'equipment': [{'id': i, 'name': entities[i]['name'], 'parameters': entities[i]['attributes'].get('parameters', []),
                               'attributes': {k: v for k, v in entities[i]['attributes'].items() if k != 'parameters'}} for i in ids],
                'citations': _cite(entities, sources, ids + list(dict.fromkeys(gaps))), 'unresolved': unresolved}

    def _knowledge_constraints(self, value, plan, entities, relations, sources):
        if value is not None and value not in TOPICS:
            raise ValueError('Unknown constraint topic')
        wanted = TOPICS[value] if value else None
        ids = [i for i, e in entities.items() if e['type'] == 'constraint' and i.startswith(('constraint:code.', 'constraint:spec.'))
               and (wanted is None or i.split(':', 1)[1].replace('code.', '', 1) in wanted or i.split(':', 1)[1] in wanted)]
        applies = {i: [r['object'] for r in relations if r['subject'] == i and r['predicate'] == 'applies_to'] for i in ids}
        unresolved = [] if ids else [{'entity': None, 'status': 'No documented constraint matches this topic in the knowledge graph.'}]
        return {'constraints': [{'id': i, 'name': entities[i]['name'], 'attributes': entities[i]['attributes'], 'applies_to': applies[i],
                                 'origin': 'documented rule' if i.startswith('constraint:spec.') else 'enforced by the research model'} for i in ids],
                'citations': _cite(entities, sources, ids), 'unresolved': unresolved,
                'limit': 'These are the constraints the model enforces. Which one determined a given hour needs solver sensitivity evidence, which is not recorded.'}

    def _knowledge_source_quality(self, value, plan, entities, relations, sources):
        if value is not None and value not in SOURCES:
            raise ValueError('Unknown source')
        ids = [SOURCES[value]] if value else list(SOURCES.values())
        ids = [i for i in ids if i in entities]
        used = {r['object']: r['attributes'] for r in relations if plan and r['subject'] == f'plan:{plan["id"]}' and r['predicate'] == 'uses_source'}
        unresolved = []
        for i in ids:
            attributes = entities[i]['attributes']
            if i in used and used[i].get('availability_assumed'):
                unresolved.append({'entity': i, 'status': 'Availability is an assumption; no receipt records exist.'})
            if i == 'source:fengyun-fy4b-agri-ssr':
                unresolved.append({'entity': i, 'status': attributes.get('status')})
            if i in ('source:amitie-station', 'source:anse-boileau-station') and attributes.get('status'):
                unresolved.append({'entity': i, 'status': attributes['status']})
        return {'sources': [{'id': i, 'name': entities[i]['name'], 'attributes': entities[i]['attributes'], 'used_by_this_plan': i in used,
                             'plan_usage': used.get(i)} for i in ids],
                'fengyun_used_by_this_plan': any(r['predicate'] == 'uses_source' and r['object'] == SOURCES['fengyun'] for r in relations if plan and r['subject'] == f'plan:{plan["id"]}'),
                'citations': _cite(entities, sources, ids), 'unresolved': unresolved}

    def _knowledge_review_requirements(self, value, plan, entities, relations, sources):
        items = (plan or {}).get('review_items') or []
        if value is not None and not any(item['id'] == value for item in items):
            raise ValueError('Unknown review item')
        chosen = [item for item in items if value is None or item['id'] == value]
        out, unresolved, ids = [], [], []
        for item in chosen:
            rule_id = f'rule:review.{item["id"]}'
            rule = entities.get(rule_id)
            ids += [rule_id, f'review_item:{plan["id"]}:{item["id"]}']
            need = OUTSTANDING.get(item['state']) if not item.get('accepted') else None
            if need:
                unresolved.append({'entity': f'review_item:{plan["id"]}:{item["id"]}', 'status': need, 'item': item['id'], 'state': item['state']})
            out.append({'item': item['id'], 'layer': item['layer'], 'mode': item['mode'], 'responsible': item['responsible'], 'state': item['state'],
                        'accepted': item.get('accepted'), 'acceptance': item.get('acceptance'), 'values': item.get('values'), 'text': item.get('text'),
                        'why': item.get('why'), 'criterion': item.get('criterion'),
                        'rule': {'id': rule_id, 'thresholds': rule['attributes'].get('thresholds'), 'source': rule['source']} if rule else None,
                        'outstanding': need})
        readiness = (plan or {}).get('review_readiness')
        for item in chosen:
            for r in relations:
                if r['subject'] == f'rule:review.{item["id"]}' and r['predicate'] == 'checks':
                    ids.append(r['object'])
        return {'items': out, 'readiness': readiness, 'citations': _cite(entities, sources, ids), 'unresolved': unresolved}

    def _knowledge_search(self, value, plan, entities, relations, sources):
        result = self.knowledge.search(value, plan)
        ids = [e['id'] for e in result['matches']]
        unresolved = [{'entity': g['id'], 'status': g['attributes'].get('status')} for g in result['documentation_gaps']]
        if not result['matches']:
            unresolved.append({'entity': None, 'status': 'The knowledge graph holds no record for this query; treat it as missing evidence.'})
        return {'query': result['query'], 'matches': [{'id': e['id'], 'type': e['type'], 'name': e['name']} for e in result['matches']],
                'partial': [{'id': e['id'], 'type': e['type'], 'name': e['name']} for e in result['partial'][:8]], 'missing': result['missing'],
                'citations': _cite(entities, sources, ids), 'unresolved': unresolved}
