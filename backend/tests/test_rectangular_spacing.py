import copy
import json
from pathlib import Path

import pytest

from app.omr.studio_render import _geo, _cell_center, apply_studio_eval_layout, generate_studio_sheet
from app.omr.studio_validation import studio_layout_problems
from app.omr.studio_json import studio_payload_from_json

CASES=json.loads((Path(__file__).resolve().parents[2]/'frontend/tests/layout-cases.json').read_text(encoding='utf8'))

def configuration():
    return {'studio':True,'total_questions':2,'studio_geometry':{'cellWidthMm':5.8,'cellHeightMm':6.9,'gridRows':40},'studio_blocks':copy.deepcopy(CASES[0]['blocks'])}

def test_rectangular_spacing_matches_printed_and_evaluation_coordinates():
    cfg=configuration();g=_geo(cfg)
    a,b=_cell_center(4,15,g),_cell_center(5,16,g)
    assert b[0]-a[0]==pytest.approx(5.8)
    assert b[1]-a[1]==pytest.approx(6.9)
    assert studio_layout_problems(cfg,2)==[]
    apply_studio_eval_layout(cfg)
    first=cfg['questions'][0]['options'][0]
    assert first['x']*g['pageWidthMm']==pytest.approx(a[0])
    image=generate_studio_sheet(cfg)
    x,y=round(a[0]*200/25.4),round(a[1]*200/25.4)
    assert image[y-22:y+23,x-22:x+23].min()<100
    old=_geo({'studio_geometry':{'cellMm':6.2}})
    assert old['cellWidthMm']==old['cellHeightMm']==6.2

@pytest.mark.parametrize('axis,value',[('cellWidthMm',3),('cellHeightMm',3),('cellWidthMm',float('nan')),('cellHeightMm','wrong')])
def test_invalid_axis_or_overlarge_bubble_is_rejected(axis,value):
    cfg=configuration();cfg['studio_geometry'][axis]=value
    assert studio_layout_problems(cfg,2)
