"""Command-line options for unbalanced and partial matching, dithering and per-scene video transfer."""
import numpy as np
import pytest
from PIL import Image

from palette_thief import load_image, palette, posterise
from palette_thief.cli import main
from palette_thief.scenes import SCENES


@pytest.mark.parametrize("extra", [["--match", "unbalanced", "--strictness", "0.2"], ["--match", "partial", "--fraction", "0.5"]])
def test_transfer_with_unbalanced_and_partial_matches(tmp_path, extra):
    out, plain = tmp_path / "out.png", tmp_path / "plain.png"
    assert main(["transfer", "scene:sunset", "scene:forest", "-o", str(out), "--max-size", "120", *extra]) == 0
    assert main(["transfer", "scene:sunset", "scene:forest", "-o", str(plain), "--max-size", "120"]) == 0
    assert not np.array_equal(np.asarray(Image.open(out)), np.asarray(Image.open(plain)))


@pytest.mark.parametrize("bad", [["--strictness", "0"], ["--strictness", "nan"], ["--fraction", "0"], ["--fraction", "1.5"]])
def test_bad_match_options_are_refused(tmp_path, bad):
    with pytest.raises(SystemExit) as e:
        main(["transfer", "scene:sunset", "scene:forest", "-o", str(tmp_path / "x.png"), *bad])
    assert e.value.code == 2


def test_posterise_dither(tmp_path):
    out = tmp_path / "d.png"
    assert main(["posterise", "scene:sunset", "scene:forest", "-o", str(out), "--max-size", "100", "-k", "4",
                 "--dither", "blue-noise"]) == 0
    colours, _ = palette(load_image("scene:sunset", max_side=1024, alpha=True), 4)
    target = load_image("scene:forest", max_side=100)
    want = np.round(posterise(target, colours, dither="blue-noise") * 255)
    np.testing.assert_array_equal(np.asarray(Image.open(out)), want)


def test_video_scenes(tmp_path):
    r = np.random.default_rng(0)   # distinct frames (identical ones would be merged by the WebP writer)
    frames = [np.clip(SCENES[n]()[::4, ::4] + r.normal(0, 0.02, (80, 120, 3)), 0, 1) for n in ["sunset"] * 3 + ["forest"] * 3]
    imgs = [Image.fromarray((f * 255).round().astype(np.uint8)) for f in frames]
    clip = tmp_path / "clip.webp"
    imgs[0].save(clip, save_all=True, append_images=imgs[1:], duration=50, loop=0, lossless=True)
    out = tmp_path / "out.webp"
    assert main(["video", "scene:neon", str(clip), "-o", str(out), "--scenes", "-k", "4", "--match", "partial"]) == 0
    with Image.open(out) as img:
        assert img.n_frames == 6
