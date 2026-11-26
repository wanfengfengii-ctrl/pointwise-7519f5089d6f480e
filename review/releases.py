import json
from dataclasses import asdict, dataclass

from piano.outputs import OutputEvent
from review.pairing import NotePair, pair_notes
from review.timeline import order_outputs
from score.drafts import json_text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS lesson_records (
    record INTEGER PRIMARY KEY,
    lesson TEXT NOT NULL UNIQUE REFERENCES lesson_sessions(lesson),
    request TEXT NOT NULL,
    timeline TEXT NOT NULL,
    pairs TEXT NOT NULL,
    retune TEXT
);
'''


@dataclass(frozen=True)
class LessonRecord:
    record: int
    lesson: str
    request: str
    timeline: tuple[OutputEvent, ...]
    pairs: tuple[NotePair, ...]
    retune: dict | None = None

    def public(self):
        body = asdict(self)
        if self.retune is None:
            del body['retune']
        return body


def seal_record(db, lesson, request, outputs, retune=None):
    timeline = order_outputs(lesson, outputs)
    pairs = pair_notes(timeline)
    cursor = db.execute('''
        INSERT INTO lesson_records (lesson, request, timeline, pairs, retune)
        VALUES (?, ?, ?, ?, ?)
    ''', (lesson, request, json_text([asdict(event) for event in timeline]),
          json_text([asdict(pair) for pair in pairs]),
          None if retune is None else json_text(retune)))
    return LessonRecord(cursor.lastrowid, lesson, request, timeline, pairs, retune)


def find_close_receipt(db, lesson, request):
    row = db.execute('SELECT record FROM lesson_records WHERE lesson = ? AND request = ?', (lesson, request)).fetchone()
    return row['record'] if row else None


def read_record(db, record_id):
    row = db.execute('SELECT * FROM lesson_records WHERE record = ?', (record_id,)).fetchone()
    if row is None:
        return None
    timeline = tuple(OutputEvent(**event) for event in json.loads(row['timeline']))
    pairs = tuple(NotePair(**pair) for pair in json.loads(row['pairs']))
    retune = None if row['retune'] is None else json.loads(row['retune'])
    return LessonRecord(record_id, row['lesson'], row['request'], timeline, pairs, retune)
