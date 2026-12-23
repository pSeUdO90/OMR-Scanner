"""Role-specific navigation preferences; resource authorization remains in permissions.py."""
import json
from pathlib import Path
from .academic_models import AcademicDocument

DOCUMENT = 'navigation-roles'
ROLES = ('admin', 'user', 'teacher', 'student')
GROUPS = json.loads(Path(__file__).with_name('academic_menu_catalog.json').read_text(encoding='utf-8'))
PATHS = {item['to'] for group in GROUPS for item in group['items']}
PROTECTED = {'/settings', '/settings/user-roles', '/users'}

def navigation_state(db):
    row = db.get(AcademicDocument, DOCUMENT)
    raw = json.loads(row.body) if row else {}
    return {'revision': row.revision if row else 0, 'hidden': {role: [path for path in raw.get(role, []) if path in PATHS] for role in ROLES}}

def hidden_menus(user, db):
    hidden = navigation_state(db)['hidden'].get(user.role, [])
    return [path for path in hidden if path in PATHS and not (user.role == 'admin' and path in PROTECTED)]
