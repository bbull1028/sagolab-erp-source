"""Export one student's attendance from a read-only SQLite snapshot."""
import argparse
import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path


def export(database, name, through):
    date.fromisoformat(through)
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True)) as conn:
        conn.row_factory=sqlite3.Row
        conn.execute('BEGIN')
        students=conn.execute('SELECT id,name,school,grade FROM students WHERE name=?',(name,)).fetchall()
        if len(students)!=1:
            raise ValueError(f'Expected one student, found {len(students)}')
        student=dict(students[0])
        records=[dict(row) for row in conn.execute(
            'SELECT a.id,a.day,a.status,a.memo,a.class_id,COALESCE(c.name,\'개별\') AS class_name '
            'FROM attendance a LEFT JOIN classes c ON c.id=a.class_id '
            'WHERE a.student_id=? AND a.day<=? ORDER BY a.day,a.class_id,a.id',
            (student['id'],through))]
    present={'출석','지각','조퇴','보강','클리닉'}
    first=min((r['day'] for r in records if r['status'] in present),default=None)
    if not first:
        raise ValueError('No recorded attendance through the requested date')
    return {'student':student,'first_attendance':first,'through':through,
            'records':[r for r in records if r['day']>=first]}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database')
    parser.add_argument('name')
    parser.add_argument('through')
    args=parser.parse_args()
    print(json.dumps(export(args.database,args.name,args.through),ensure_ascii=False,indent=2))
