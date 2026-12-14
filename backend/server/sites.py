"""Objects shown on the Seychelles site and source map, with how well each position is established.

An object is an observation station, the research reference facility or (later, once authorised) a customer facility.
Selecting one shows only records that belong to it: its equipment configuration, the data sources that cover it and the
plans of the caller that relate to it. Positions are labelled by status, never presented as more exact than their source:

- `project_sources`  the same coordinates appear in the research runtime and in the upgrade assignments document;
- `approximate`      read from a public web page for a locality; the sensor or site position is not verified;
- `region`           an island-level point for a case that has no site coordinates.

A Fengyun footprint is drawn only when the gate report exists, and then labelled provisional.
"""
import os

BASEMAP = {'provider': 'OpenStreetMap', 'tiles': 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', 'max_zoom': 19,
           'attribution': '© OpenStreetMap contributors', 'attribution_url': 'https://www.openstreetmap.org/copyright',
           'default': 'schematic', 'note': 'Tiles are loaded by the browser from the provider only when the user switches them on.'}
BOUNDS = {'south': -4.85, 'north': -4.2, 'west': 55.35, 'east': 55.85}
CATEGORIES = [('observation_station', '观测站', 'Observation stations'), ('research_reference_facility', '研究参考设施', 'Research-reference facilities'),
              ('customer_facility', '已授权客户设施', 'Authorised customer facilities')]
EXTERNAL = {
    'geonames-anse-boileau': {'title': 'GeoNames: Anse Boileau', 'url': 'https://www.geonames.org/search.html?q=Anse', 'retrieved': '2026-11-04',
                              'read_as': '4°42′30″ S, 55°29′ E (locality)'},
    'wikipedia-praslin': {'title': 'Wikipedia: Praslin', 'url': 'https://en.wikipedia.org/wiki/Praslin', 'retrieved': '2026-11-04',
                          'read_as': '4°19′48″ S, 55°44′48″ E (island)'},
}


def _dms(degrees, minutes, seconds=0):
    """Degrees, minutes and seconds to decimal degrees; the sign of `degrees` (south or west is negative) applies to the whole value."""
    sign = -1 if degrees < 0 else 1
    return round(sign * (abs(degrees) + minutes / 60 + seconds / 3600), 6)


def objects():
    """The registry. Coordinates are decimal degrees (south and west negative where applicable)."""
    return [
        {'id': 'station:amitie', 'kind': 'observation_station', 'name': {'zh': 'Amitié 观测站（普拉兰）', 'en': 'Amitié station (Praslin)'},
         'latitude': -4.321022, 'longitude': 55.693361, 'position_status': 'project_sources',
         'position_basis': {'zh': '研究运行时对每次预报请求使用该坐标，升级任务文件也给出同一近似值；传感器实际位置尚未向站点运营方核实。',
                            'en': 'The research runtime uses these coordinates for every forecast request and the upgrade assignments document gives the same approximate value; the sensor position has not been checked with the station operator.'},
         'graph_entity': 'source:amitie-station', 'sources': ['source:amitie-station', 'source:gfs-open-meteo', 'source:iodc-open-meteo', 'source:fengyun-fy4b-agri-ssr'],
         'equipment': False, 'plan_link': 'station_windows', 'external': []},
        {'id': 'station:anse-boileau', 'kind': 'observation_station', 'name': {'zh': 'Anse Boileau 观测站（马埃岛）', 'en': 'Anse Boileau station (Mahé)'},
         'latitude': _dms(-4, 42, 30), 'longitude': _dms(55, 29), 'position_status': 'approximate',
         'position_basis': {'zh': '取自公开网页中该地名的位置（约4°42′30″S, 55°29′E），不是传感器位置；使用前应向站点运营方核实。',
                            'en': 'Taken from a public web page for the locality (about 4°42′30″ S, 55°29′ E); it is not the sensor position and must be checked with the station operator before use.'},
         'graph_entity': 'source:anse-boileau-station', 'sources': ['source:anse-boileau-station'], 'equipment': False, 'plan_link': None, 'external': ['geonames-anse-boileau']},
        {'id': 'facility:praslin-reference', 'kind': 'research_reference_facility', 'name': {'zh': '普拉兰参考设施（研究案例）', 'en': 'Praslin reference facility (research case)'},
         'latitude': _dms(-4, 19, 48), 'longitude': _dms(55, 44, 48), 'position_status': 'region',
         'position_basis': {'zh': '案例规格只说明“普拉兰周边”，没有站点坐标；此点为普拉兰岛的大致位置，不是设施位置。',
                            'en': 'The case specification only says “Praslin area” and gives no site coordinates; this point is the approximate position of the island of Praslin, not the position of a facility.'},
         'graph_entity': 'facility:praslin-reference', 'sources': ['source:amitie-station', 'source:gfs-open-meteo', 'source:iodc-open-meteo', 'source:fengyun-fy4b-agri-ssr'],
         'equipment': True, 'plan_link': 'configuration', 'external': ['wikipedia-praslin']},
    ]


def registry():
    return {item['id']: item for item in objects()}


def tile_settings():
    """Basemap settings; AFRICAST_MAP_TILES=off removes the provider so no page can ask the browser to contact it."""
    if (os.environ.get('AFRICAST_MAP_TILES') or '').lower() == 'off':
        return {**BASEMAP, 'tiles': None, 'note': 'Online tiles are disabled on this installation; the schematic frame is used.'}
    return dict(BASEMAP)


def _public(item):
    return {key: item[key] for key in ('id', 'kind', 'name', 'latitude', 'longitude', 'position_status', 'position_basis', 'equipment')}


def fengyun_footprint(service):
    """The provisional Fengyun pixel footprint once a gate report exists; otherwise an explicit pending state and no geometry."""
    state = service.fengyun.quick_state()
    if state == 'pending_samples':
        return {'state': 'pending', 'footprint': None, 'note': {'zh': '尚无风云样本，不绘制像元范围。', 'en': 'No Fengyun sample is available, so no pixel footprint is drawn.'}}
    report = service.fengyun.report(service.fengyun_reader)
    if report['state'] != 'reported' or not report['results']:
        return {'state': report['state'], 'footprint': None, 'note': {'zh': '样本已到达，但定位报告尚未生成：' + report['reason'],
                                                                      'en': 'Samples are present but the positioning report is not available: ' + report['reason']}}
    first = report['results'][0]
    return {'state': 'provisional', 'footprint': first['footprint'], 'pixel': first['pixel'], 'distance_km': first['distance_km'],
            'observation': {'start': report['files'][0]['start'], 'end': report['files'][0]['end']},
            'note': {'zh': '临时几何：按标称像元大小绘制，待产品几何与负责人核验。',
                     'en': 'Provisional geometry: drawn at the nominal pixel size until the product geometry is confirmed and the owner has verified the report.'}}


def overview(service, actor):
    """What the map draws: objects with position status, categories (an empty one says it is pending), basemap and the footprint."""
    items = [_public(item) for item in objects()]
    counts = {kind: sum(1 for item in items if item['kind'] == kind) for kind, _, _ in CATEGORIES}
    categories = [{'kind': kind, 'name': {'zh': zh, 'en': en}, 'count': counts[kind], 'state': None if counts[kind] else 'pending external authorization'}
                  for kind, zh, en in CATEGORIES]
    return {'graph_version': service.knowledge.graph_version, 'objects': items, 'categories': categories, 'basemap': tile_settings(), 'bounds': BOUNDS,
            'fengyun': fengyun_footprint(service)}


def _plan_row(summary):
    return {key: summary[key] for key in ('id', 'created_at', 'case_id', 'method', 'quality', 'adopted', 'configuration_version')}


def detail(service, actor, object_id, plan_id=None):
    """Everything that belongs to one object and nothing that belongs to another; None for an unknown object."""
    item = registry().get(object_id)
    if item is None:
        return None
    graph = service.knowledge
    plan = service.get_plan(actor, plan_id) if plan_id else None
    found = graph.entity(item['graph_entity'], plan)
    sources = []
    for entity_id in item['sources']:
        entity = graph.entity(entity_id, plan)
        if entity:
            source = next((x for x in entity['sources'] if x['id'] == entity['entity']['source']), None)
            sources.append({'id': entity_id, 'name': entity['entity']['name'], 'attributes': entity['entity']['attributes'], 'source': source})
    equipment = []
    if item['equipment']:
        near = graph.graph(item['graph_entity'], 1, None, ['equipment', 'load']) or {'entities': []}
        equipment = [{'id': e['id'], 'name': e['name'], 'parameters': e['attributes'].get('parameters', []), 'source': e['source']}
                     for e in near['entities'] if e['type'] in ('equipment', 'load')]
    plans = []
    if item['plan_link']:
        for summary in service.list_plans(actor):
            if item['plan_link'] == 'configuration' or (item['plan_link'] == 'station_windows' and str(summary['case_id']).startswith('amitie_')):
                plans.append(_plan_row(summary))
    external = [{**EXTERNAL[key], 'id': key} for key in item['external']]
    return {'graph_version': graph.graph_version, 'object': _public(item), 'external_references': external, 'equipment': equipment,
            'equipment_note': None if item['equipment'] else {'zh': '观测站没有设备配置。', 'en': 'An observation station has no equipment configuration.'},
            'sources': sources, 'plans': plans, 'current_plan_linked': bool(plan_id and any(row['id'] == plan_id for row in plans)),
            'graph_entity': found['entity']['id'] if found else None,
            'fengyun': fengyun_footprint(service) if 'source:fengyun-fy4b-agri-ssr' in item['sources'] else None}
