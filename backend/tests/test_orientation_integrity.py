import json
import cv2
import numpy as np
import pytest
from PIL import Image
from app.omr.de_skew_engine import align_omr_array
from app.omr.processor import evaluate_image,load_image,parse_layout,save_image
from app.omr.studio_render import generate_studio_sheet


def bottom_grid():
    config={'studio':True,'options':'ABCD','studio_config':{'title':'NEET 180Q OMR'},
        'studio_geometry':{'pageWidthMm':210,'pageHeightMm':297,'cellMm':4.5,'gridCols':42,'gridRows':54,
            'gridOriginXMm':10.7,'gridOriginYMm':41.5,'bubbleDiameterMm':3.5,'fiducialMm':6,'fiducialInsetMm':5.7},
        'studio_blocks':[{'blockType':'GRID_MCQ','blockId':f'q{i}','label':f'Questions {i*45+1}',
            'col0':12+8*i,'row0':7,'cols':5,'rows':45,'options':'ABCD','startQ':i*45+1,'endQ':(i+1)*45} for i in range(4)]}
    layout=parse_layout(json.dumps(config));image=generate_studio_sheet(config)
    h,w=image.shape[:2];answers={str(q):('ABCD'[q%4] if q>=91 else '') for q in range(1,181)}
    for q in layout['questions']:
        for b in q['options']:
            if b['label']==answers[str(q['number'])]:cv2.circle(image,(int(b['x']*w),int(b['y']*h)),int(b['r']*min(w,h)*.8),(90,90,90),-1)
    return layout,image,answers


@pytest.mark.parametrize('flipped',[False,True])
def test_blank_top_dense_bottom_uses_layout_in_both_orientations(flipped):
    layout,image,answers=bottom_grid()
    if flipped:image=cv2.rotate(image,cv2.ROTATE_180)
    result=evaluate_image(image,layout)
    assert result['answers']==answers
    assert result['alignment']['reliable'] is True
    assert result['alignment']['rotated_180'] is flipped
    assert result['alignment']['orientation_confident'] is True
    assert result['alignment']['orientation_method']=='layout_bubble_outlines'
    assert len(result['alignment']['orientation_scores'])==2
    green=(result['overlay'][:,:,1]>160)&(result['overlay'][:,:,0]<30)&(result['overlay'][:,:,2]<30)
    assert int(green.sum())>1000


def test_exif_orientation_applied_once_and_not_reapplied_after_save(tmp_path):
    layout,image,answers=bottom_grid()
    stored=cv2.rotate(image,cv2.ROTATE_180)
    pil=Image.fromarray(cv2.cvtColor(stored,cv2.COLOR_BGR2RGB));exif=pil.getexif();exif[274]=3
    path=tmp_path/'scan.jpeg';pil.save(path,quality=95,exif=exif)
    result=evaluate_image(load_image(path),layout)
    assert result['answers']==answers and result['alignment']['rotated_180'] is False
    aligned=tmp_path/'aligned.png';save_image(aligned,result['aligned'])
    again=evaluate_image(load_image(aligned),layout)
    assert again['answers']==answers and again['alignment']['rotated_180'] is False


def test_symmetric_print_is_not_claimed_as_a_reliable_orientation():
    layout,image,_=bottom_grid()
    # The same print in both orientations contains no direction signal.
    symmetric=np.minimum(image,cv2.rotate(image,cv2.ROTATE_180))
    result=evaluate_image(symmetric,layout)
    assert result['alignment']['corrected'] is True
    assert result['alignment']['orientation_confident'] is False
    assert result['alignment']['reliable'] is False
    assert 'orientation' in result['alignment']['note'].lower()
