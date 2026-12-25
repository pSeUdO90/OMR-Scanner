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
