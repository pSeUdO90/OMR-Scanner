"""One startup pointer keeps program files independent of persistent data."""
import os
from pathlib import Path

PROGRAM_DIR=Path(__file__).resolve().parents[2]
POINTER_FILE=PROGRAM_DIR/'OMR Data Path.txt'


def data_root(program_dir:Path=PROGRAM_DIR)->Path:
    configured=os.environ.get('OMR_STORAGE_ROOT')
    if not configured and os.environ.get('OMR_DATA_DIR'):
        return Path(os.environ['OMR_DATA_DIR']).resolve().parent
    pointer=program_dir/'OMR Data Path.txt'
    if not configured and pointer.exists():
        lines=[line.strip() for line in pointer.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
        if len(lines)!=1:raise RuntimeError('OMR Data Path.txt must contain one data-folder path on one line.')
        configured=lines[0].strip('"')
    if not configured:
        # Explicit test/administrative overrides remain isolated.
        if os.environ.get('OMR_DATA_DIR'):return Path(os.environ['OMR_DATA_DIR']).resolve().parent
        raise RuntimeError('Set the data folder in OMR Data Path.txt before starting OMR.')
    path=Path(configured).expanduser()
    if not path.is_absolute():path=program_dir/path
    return path.resolve()
