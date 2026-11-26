import json

from score.drafts import json_text


SCHEMA = '''
CREATE TABLE IF NOT EXISTS piano_retunes (
    lesson TEXT PRIMARY KEY,
    request TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    acceptance INTEGER NOT NULL,
    output_ids TEXT NOT NULL,
    bindings TEXT NOT NULL,
    receipt TEXT NOT NULL
);
'''


def find_retune(db, lesson):
    row = db.execute('''
        SELECT request, fingerprint, acceptance, output_ids, bindings, receipt
        FROM piano_retunes WHERE lesson = ?
    ''', (lesson,)).fetchone()
    if row is None:
        return None
    return {
        'request': row['request'],
        'fingerprint': row['fingerprint'],
        'acceptance': row['acceptance'],
        'output_ids': tuple(json.loads(row['output_ids'])),
        'bindings': json.loads(row['bindings']),
        'receipt': json.loads(row['receipt']),
    }


def record_retune(db, lesson, request, fingerprint, acceptance, output_ids, bindings, receipt):
    db.execute('INSERT INTO piano_retunes VALUES (?, ?, ?, ?, ?, ?, ?)', (
        lesson, request, fingerprint, acceptance, json_text(output_ids),
        json_text(bindings), json_text(receipt),
    ))
