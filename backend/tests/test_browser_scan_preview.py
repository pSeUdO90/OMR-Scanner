from PIL import Image
from app.image_previews import browser_image


def test_tiff_with_jpg_name_has_full_resolution_png_and_stable_cache(tmp_path):
    source = tmp_path / 'scan.jpg'
    Image.new('RGB', (413, 587), 'white').save(source, format='TIFF')
    original = source.read_bytes()
    output = browser_image(source, tmp_path / 'cache')
    with Image.open(output) as image:
        assert image.format == 'PNG'
        assert image.size == (413, 587)
    timestamp = output.stat().st_mtime_ns
    assert browser_image(source, tmp_path / 'cache') == output
    assert output.stat().st_mtime_ns == timestamp
    assert source.read_bytes() == original
    Image.new('RGB', (414, 588), 'black').save(source, format='TIFF')
    assert browser_image(source, tmp_path / 'cache') != output


def test_browser_native_jpeg_is_unchanged(tmp_path):
    source = tmp_path / 'scan.jpg'
    Image.new('RGB', (41, 58), 'white').save(source)
    assert browser_image(source, tmp_path / 'cache') == source


def test_sync_keeps_overlay_colours(tmp_path):
    from app.academic_sync import bw_media_transform
    source = tmp_path / 'overlay.png'
    Image.new('RGB', (41, 58), (0, 200, 0)).save(source)
    assert bw_media_transform(None)('overlay_path', source, {}) == source
    with Image.open(source) as image:
        assert image.getpixel((0, 0)) == (0, 200, 0)


def test_legacy_overlay_preview_does_not_change_scores(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import numpy as np
    from app.routers import exams
    source = tmp_path / 'source.png'
    overlay = tmp_path / 'old.tif'
    Image.new('RGB', (41, 58), 'white').save(source)
    Image.new('1', (41, 58), 1).save(overlay)
    sheet = SimpleNamespace(stored_path=str(source), overlay_path=str(overlay), score=17)
    monkeypatch.setattr(exams, '_get_sheet', lambda *args: sheet)
    monkeypatch.setattr(exams, '_load_exam', lambda *args: SimpleNamespace(layout=SimpleNamespace(config_json='{}')))
    monkeypatch.setattr(exams, 'rules_for', lambda exam: {})
    monkeypatch.setattr(exams, 'parse_layout', lambda config: {})
    monkeypatch.setattr(exams, 'evaluate_image', lambda *args, **kwargs: {'overlay': np.full((58, 41, 3), (0, 200, 0), dtype=np.uint8)})
    monkeypatch.setattr(exams, 'UPLOAD_DIR', tmp_path)
    response = exams.sheet_image(1, 2, db=None, original=False)
    with Image.open(response.path) as image:
        assert image.format == 'PNG'
        assert image.getpixel((0, 0)) == (0, 200, 0)
    assert sheet.score == 17
    assert sheet.overlay_path == str(overlay)
