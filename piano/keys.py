SCHEMA = '''
CREATE TABLE IF NOT EXISTS active_presses (
    lesson TEXT NOT NULL,
    press TEXT NOT NULL,
    seat TEXT NOT NULL,
    input_key INTEGER NOT NULL,
    pitch INTEGER NOT NULL,
    PRIMARY KEY (lesson, press)
);
CREATE INDEX IF NOT EXISTS active_pitches ON active_presses(lesson, pitch);
'''


def apply_press(db, lesson, press, seat, key, pitch):
    db.execute('INSERT INTO active_presses VALUES (?, ?, ?, ?, ?)', (lesson, press, seat, key, pitch))


def locate_press(db, lesson, press, seat, key):
    row = db.execute('''
        SELECT pitch FROM active_presses
        WHERE lesson = ? AND press = ? AND seat = ? AND input_key = ?
    ''', (lesson, press, seat, key)).fetchone()
    return None if row is None else row['pitch']


def release_press(db, lesson, press, seat, key):
    pitch = locate_press(db, lesson, press, seat, key)
    if pitch is None:
        return None
    db.execute('''
        DELETE FROM active_presses
        WHERE lesson = ? AND press = ? AND seat = ? AND input_key = ?
    ''', (lesson, press, seat, key))
    return pitch


def retune_press(db, lesson, press, pitch):
    updated = db.execute('''
        UPDATE active_presses SET pitch = ? WHERE lesson = ? AND press = ?
    ''', (pitch, lesson, press)).rowcount
    return updated == 1


def active_press_rows(db, lesson):
    return db.execute('''
        SELECT press, seat, input_key, pitch FROM active_presses WHERE lesson = ?
    ''', (lesson,)).fetchall()


def has_key_holders(db, lesson, pitch):
    return db.execute('''
        SELECT 1 FROM active_presses WHERE lesson = ? AND pitch = ? LIMIT 1
    ''', (lesson, pitch)).fetchone() is not None


def has_active_presses(db, lesson):
    return db.execute('SELECT 1 FROM active_presses WHERE lesson = ? LIMIT 1', (lesson,)).fetchone() is not None
