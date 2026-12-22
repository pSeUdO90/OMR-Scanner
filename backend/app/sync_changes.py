"""Compare portable sync snapshots without exposing record contents to the UI."""

from .database import Base

SAMPLE_LIMIT = 12


def _indexed(table, rows):
    keys = [column.name for column in Base.metadata.tables[table].primary_key]
    return {tuple(row[key] for key in keys): row for row in rows}


def _compare(table, local, website, *, samples=True):
    a, b = _indexed(table, local), _indexed(table, website)
    local_only, website_only = a.keys() - b.keys(), b.keys() - a.keys()
    modified = [key for key in a.keys() & b.keys() if a[key] != b[key]]
    if not (local_only or website_only or modified):
        return None
    result = {
        'table': table, 'local_only': len(local_only), 'website_only': len(website_only),
        'modified': len(modified),
    }
    if samples:
        # These sync tables have numeric primary keys. Do not expose text IDs if a
        # future schema introduces them, or any of the changed field values.
        def ids(keys):
            return [list(key) for key in sorted(keys, key=repr)[:SAMPLE_LIMIT]
                    if all(type(part) is int for part in key)]

        result['examples'] = dict(local_only=ids(local_only), website_only=ids(website_only), modified=ids(modified))
        result['fields'] = sorted({
            field for key in modified for field in a[key].keys() | b[key].keys()
            if a[key].get(field) != b[key].get(field)
        })
    return result


def compare(local, website):
    rows = []
    related = []
    for section, target in [('tables', rows), ('identities', related)]:
        a, b = local[section], website[section]
        for table in sorted(a.keys() | b.keys()):
            difference = _compare(table, a.get(table, []), b.get(table, []), samples=section == 'tables')
            if difference:
                target.append(difference)
    a, b = local['files'], website['files']
    return {
        'tables': rows, 'related': related,
        'files': {'local_only': len(a.keys() - b.keys()), 'website_only': len(b.keys() - a.keys())},
    }
