"""Queryable domain knowledge graph: general layer in SQLite, plan layer derived from the owner's plan record.

The visual graph, the knowledge search and the assistant's read-only tools all go through `KnowledgeBase`, so they
read the same records. The general layer is rebuilt from its sources at start-up and stored only when its content
changed; `graph_version` is the SHA256 of that content, so any change to a source, a rule or a mapping gives a new
version, and an answer that cites an older version can be recognised.
"""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .knowledge_facts import build_general
from .knowledge_plan import plan_layer

MAX_DEPTH = 3
MAX_RESULTS = 25
TOKEN = re.compile(r'[a-z0-9_.\-]+|[一-鿿]+')


def _canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


class KnowledgeBase:
    def __init__(self, path, root, app_dir, fengyun=None):
        self.path, self.root, self.app_dir, self.fengyun = Path(path), Path(root), Path(app_dir), fengyun
        self._stamp = None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript('CREATE TABLE IF NOT EXISTS kg_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL); '
                             'CREATE TABLE IF NOT EXISTS kg_sources(id TEXT PRIMARY KEY, body TEXT NOT NULL); '
                             'CREATE TABLE IF NOT EXISTS kg_entities(id TEXT PRIMARY KEY, type TEXT NOT NULL, body TEXT NOT NULL); '
                             'CREATE TABLE IF NOT EXISTS kg_relations(id INTEGER PRIMARY KEY, subject TEXT NOT NULL, predicate TEXT NOT NULL, '
                             'object TEXT NOT NULL, body TEXT NOT NULL); '
                             'CREATE INDEX IF NOT EXISTS kg_relations_subject ON kg_relations(subject); '
                             'CREATE INDEX IF NOT EXISTS kg_relations_object ON kg_relations(object);')
            db.commit()
        self.refresh()

    def refresh(self):
        """Rebuild the general layer from its sources; rewrite the stored copy only when the content changed."""
        self._stamp = self.fengyun.registry_stamp() if self.fengyun else None
        built = build_general(self.root, self.app_dir, self.fengyun.registry_summary() if self.fengyun else None)
        content = {'sources': built.sources, 'entities': built.entities, 'relations': built.relations}
        version = hashlib.sha256(_canonical(content).encode('utf-8')).hexdigest()
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT value FROM kg_meta WHERE key='graph_version'").fetchone()
            if row and row[0] == version:
                return version
            db.execute('DELETE FROM kg_sources')
            db.execute('DELETE FROM kg_entities')
            db.execute('DELETE FROM kg_relations')
            db.executemany('INSERT INTO kg_sources VALUES (?,?)', [(key, _canonical(value)) for key, value in built.sources.items()])
            db.executemany('INSERT INTO kg_entities VALUES (?,?,?)', [(key, value['type'], _canonical(value)) for key, value in built.entities.items()])
            db.executemany('INSERT INTO kg_relations(subject,predicate,object,body) VALUES (?,?,?,?)',
                           [(r['subject'], r['predicate'], r['object'], _canonical(r)) for r in built.relations])
            db.execute("INSERT OR REPLACE INTO kg_meta VALUES ('graph_version', ?)", (version,))
            db.execute("INSERT OR REPLACE INTO kg_meta VALUES ('built_at', ?)", (datetime.now(timezone.utc).isoformat(),))
            db.commit()
        return version

    def _fresh(self):
        """Rebuild the general layer when the Fengyun registry file changed since it was last read (a cheap stat, no hashing)."""
        if self.fengyun and self.fengyun.registry_stamp() != self._stamp:
            self.refresh()

    def _general(self):
        self._fresh()
        with closing(sqlite3.connect(self.path)) as db:
            version = db.execute("SELECT value FROM kg_meta WHERE key='graph_version'").fetchone()[0]
            sources = {row[0]: json.loads(row[1]) for row in db.execute('SELECT id, body FROM kg_sources')}
            entities = {row[0]: json.loads(row[2]) for row in db.execute('SELECT id, type, body FROM kg_entities')}
            relations = [json.loads(row[0]) for row in db.execute('SELECT body FROM kg_relations ORDER BY id')]
        return version, sources, entities, relations

    @property
    def graph_version(self):
        self._fresh()
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT value FROM kg_meta WHERE key='graph_version'").fetchone()[0]

    def _merged(self, plan=None):
        """General layer plus, when a plan record is given, the facts derived from it."""
        version, sources, entities, relations = self._general()
        context = None
        if plan is not None:
            layer = plan_layer(plan, entities)
            sources, entities, relations = {**sources, **layer['sources']}, {**entities, **layer['entities']}, relations + layer['relations']
            configuration = plan.get('configuration') or {}
            context = {'plan_id': plan['id'], 'input_hash': plan.get('input_hash'),
                       'configuration_sha256': configuration.get('sha256') if configuration.get('recorded') else None}
        return version, sources, entities, relations, context

    def sources(self):
        version, sources, *_ = self._merged()
        return {'graph_version': version, 'sources': list(sources.values())}

    def entity(self, entity_id, plan=None):
        """One entity with its relations in both directions and the sources it rests on; None when unknown."""
        version, sources, entities, relations, context = self._merged(plan)
        found = entities.get(entity_id)
        if found is None:
            return None
        links = [r for r in relations if entity_id in (r['subject'], r['object'])]
        used = {found['source']} | {r['source'] for r in links}
        return {'graph_version': version, 'context': context, 'entity': found, 'relations': links,
                'neighbors': {end: entities[end] for r in links for end in (r['subject'], r['object']) if end != entity_id and end in entities},
                'sources': [sources[key] for key in sorted(used) if key in sources]}

    def graph(self, center=None, depth=1, plan=None, types=None):
        """The entities within `depth` relations of `center`, the relations among them and the sources they cite."""
        version, sources, entities, relations, context = self._merged(plan)
        center = center or (f'plan:{plan["id"]}' if plan else 'facility:praslin-reference')
        if center not in entities:
            return None
        depth = max(0, min(int(depth), MAX_DEPTH))
        allowed = set(types) if types else None
        reached, frontier = {center}, {center}
        for _ in range(depth):
            frontier = {end for r in relations for end in (r['subject'], r['object'])
                        if (r['subject'] in frontier or r['object'] in frontier) and end in entities and end not in reached
                        and (allowed is None or entities[end]['type'] in allowed)}
            reached |= frontier
        shown = [r for r in relations if r['subject'] in reached and r['object'] in reached]
        cited = {entities[key]['source'] for key in reached} | {r['source'] for r in shown}
        return {'graph_version': version, 'context': context, 'center': center, 'depth': depth,
                'entities': [entities[key] for key in sorted(reached)], 'relations': shown,
                'sources': [sources[key] for key in sorted(cited) if key in sources]}

    def search(self, query, plan=None):
        """Entities containing every word of the query. No full match is reported as missing evidence, never guessed."""
        version, sources, entities, relations, context = self._merged(plan)
        words = [w for w in TOKEN.findall(str(query).lower()) if len(w) > 1 or re.match(r'[一-鿿]', w)][:8]
        texts = {key: (key + ' ' + _canonical(value['name']) + ' ' + _canonical(value['attributes'])).lower() for key, value in entities.items()}
        full = [key for key, text in texts.items() if words and all(w in text for w in words)]
        partial = [key for key, text in texts.items() if words and key not in full and any(w in text for w in words)]
        gaps = [key for key in full if entities[key]['type'] == 'documentation_gap']
        return {'graph_version': version, 'context': context, 'query': str(query), 'words': words,
                'matches': [entities[key] for key in full[:MAX_RESULTS]], 'partial': [entities[key] for key in partial[:MAX_RESULTS]],
                'missing': not full or bool(gaps), 'documentation_gaps': [entities[key] for key in gaps],
                'sources': [sources[s] for s in sorted({entities[k]['source'] for k in full[:MAX_RESULTS]}) if s in sources]}
