import json

import numpy as np
import pytest
from PIL import Image

from palette_thief.cli import main


@pytest.fixture
def two_colour_png(tmp_path):
    img = np.zeros((40, 40, 3), np.uint8)
    img[:, :10] = [255, 0, 0]
    img[:, 10:] = [0, 0, 255]
    path = tmp_path / "two.png"
    Image.fromarray(img).save(path)
    return path


def test_extract_prints_swatches(two_colour_png, capsys):
    assert main(["extract", str(two_colour_png), "-k", "2"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("#0000ff") and "75.0%" in out[0]
    assert out[1].startswith("#ff0000")


def test_extract_format_to_stdout(two_colour_png, capsys):
    main(["extract", str(two_colour_png), "-k", "2", "-f", "hex"])
    assert capsys.readouterr().out == "#0000ff\n#ff0000\n"


def test_extract_picks_format_from_extension(two_colour_png, tmp_path):
    out = tmp_path / "pal.json"
    main(["extract", str(two_colour_png), "-k", "2", "-o", str(out), "--name", "flag"])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["name"] == "flag" and len(data["colours"]) == 2


def test_extract_demo_scene(capsys):
    main(["extract", "scene:sunset", "-k", "4", "-f", "hex"])
    assert len(capsys.readouterr().out.split()) == 4


@pytest.mark.parametrize("command", ["transfer", "posterise"])
def test_repaint_writes_an_image(command, tmp_path):
    out = tmp_path / "out.png"
    assert main([command, "scene:sunset", "scene:forest", "-o", str(out), "--max-size", "200"]) == 0
    with Image.open(out) as img:
        assert max(img.size) == 200


def test_missing_file_is_a_clean_error(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        main(["extract", str(tmp_path / "nope.jpg")])
    assert e.value.code == 1
    assert "palette-thief: error:" in capsys.readouterr().err


def test_unknown_scene(capsys):
    with pytest.raises(SystemExit):
        main(["extract", "scene:moon"])
    assert "unknown scene" in capsys.readouterr().err


def test_bad_colour_count(capsys):
    with pytest.raises(SystemExit):
        main(["extract", "scene:neon", "-k", "0"])


def test_transfer_no_smooth_flag(tmp_path):
    out = tmp_path / "raw.png"
    assert main(["transfer", "scene:neon", "scene:sunset", "-o", str(out), "--no-smooth", "-k", "4"]) == 0
    assert out.exists()


def test_transfer_strength_flag(tmp_path):
    out = tmp_path / "half.png"
    assert main(["transfer", "scene:neon", "scene:sunset", "-o", str(out), "--strength", "0.5", "-k", "4"]) == 0
    with pytest.raises(SystemExit):
        main(["transfer", "scene:neon", "scene:sunset", "--strength", "2"])


@pytest.mark.parametrize("match", ["transport", "rank"])
def test_transfer_match_flag(tmp_path, match):
    out = tmp_path / f"{match}.png"
    assert main(["transfer", "scene:neon", "scene:sunset", "-o", str(out), "--match", match, "--lightness", "1", "-k", "4"]) == 0
    assert Image.open(out).size == (480, 320)


@pytest.mark.parametrize("gamut", ["map", "clip"])
def test_transfer_gamut_flag(tmp_path, gamut):
    out = tmp_path / f"{gamut}.png"
    assert main(["transfer", "scene:neon", "scene:sunset", "-o", str(out), "--gamut", gamut, "--lightness", "1", "-k", "4"]) == 0
    assert out.exists()


def test_transfer_match_flag_rejects_unknown(capsys):
    with pytest.raises(SystemExit):
        main(["transfer", "scene:neon", "scene:sunset", "--match", "closest"])
    assert "invalid choice" in capsys.readouterr().err


def test_batch_transfer_into_a_folder(tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["transfer", "scene:sunset", "scene:forest", "scene:neon", "-d", str(out), "-k", "4"]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["forest.png", "neon.png"]
    assert "2 of 2 pictures done" in capsys.readouterr().err


def test_batch_keeps_going_past_a_bad_file(tmp_path, capsys):
    bad = tmp_path / "broken.jpg"
    bad.write_text("not a picture")
    out = tmp_path / "out"
    assert main(["posterise", "scene:sunset", str(bad), "scene:neon", "-d", str(out), "-k", "4"]) == 1
    assert [p.name for p in out.iterdir()] == ["neon.png"]
    err = capsys.readouterr().err
    assert "broken.jpg: error" in err and "1 of 2 pictures done, 1 failed" in err


def test_several_targets_need_an_out_dir():
    with pytest.raises(SystemExit):
        main(["transfer", "scene:sunset", "scene:forest", "scene:neon"])


def test_batch_extract(tmp_path, capsys):
    out = tmp_path / "pal"
    assert main(["extract", "scene:sunset", "scene:forest", "-d", str(out), "-f", "css", "-k", "3"]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["forest.css", "sunset.css"]
    assert (out / "forest.css").read_text().startswith(":root {")
    assert main(["extract", "scene:sunset", "scene:neon", "-k", "2", "-f", "hex"]) == 0
    assert len(capsys.readouterr().out.split()) == 4


def test_batch_gives_same_named_pictures_different_files(tmp_path, capsys):
    # a/photo.png and b/Photo.png would both be photo.png; the second becomes Photo-2.png.
    for folder, name, colour in [("a", "photo.png", (255, 0, 0)), ("b", "Photo.png", (0, 0, 255))]:
        (tmp_path / folder).mkdir()
        Image.new("RGB", (16, 16), colour).save(tmp_path / folder / name)
    out = tmp_path / "out"
    a, b = str(tmp_path / "a" / "photo.png"), str(tmp_path / "b" / "Photo.png")
    assert main(["posterise", "scene:sunset", a, b, "-d", str(out), "-k", "3"]) == 0
    assert sorted(p.name.lower() for p in out.iterdir()) == ["photo-2.png", "photo.png"]
    assert main(["extract", a, b, "-d", str(out / "palettes")]) == 0
    assert len(list((out / "palettes").iterdir())) == 2


def test_existing_output_is_not_overwritten(tmp_path, capsys):
    out = tmp_path / "out.png"
    out.write_bytes(b"keep me")
    with pytest.raises(SystemExit):
        main(["transfer", "scene:neon", "scene:sunset", "-o", str(out), "-k", "3"])
    assert out.read_bytes() == b"keep me"
    assert "--force" in capsys.readouterr().err
    assert main(["transfer", "scene:neon", "scene:sunset", "-o", str(out), "-k", "3", "--force"]) == 0
    assert out.read_bytes() != b"keep me"


def test_existing_palette_file_is_not_overwritten(tmp_path):
    out = tmp_path / "p.css"
    out.write_text("old")
    with pytest.raises(SystemExit):
        main(["extract", "scene:neon", "-o", str(out)])
    assert out.read_text() == "old"


def test_output_never_replaces_an_input(tmp_path, capsys):
    from palette_thief import save_image
    from palette_thief.scenes import SCENES
    pic = tmp_path / "pic.png"
    save_image(SCENES["forest"](), pic)
    before = pic.read_bytes()
    with pytest.raises(SystemExit):
        main(["transfer", "scene:neon", str(pic), "-o", str(pic), "--force", "-k", "3"])
    assert pic.read_bytes() == before
    assert "input" in capsys.readouterr().err


def test_batch_skips_existing_outputs(tmp_path, capsys):
    (tmp_path / "sunset.png").write_bytes(b"keep")
    code = main(["transfer", "scene:neon", "scene:sunset", "scene:forest", "-d", str(tmp_path), "-k", "3"])
    assert code == 1
    assert (tmp_path / "sunset.png").read_bytes() == b"keep"
    assert (tmp_path / "forest.png").exists()


def test_auto_colours(capsys):
    assert main(["extract", "scene:neon", "-k", "auto", "-f", "hex"]) == 0
    assert 2 <= len(capsys.readouterr().out.split()) <= 6


def test_rejects_words_other_than_auto(capsys):
    with pytest.raises(SystemExit):
        main(["extract", "scene:neon", "-k", "many"])
    assert "auto" in capsys.readouterr().err


def test_together_makes_one_palette(tmp_path):
    out = tmp_path / "set.json"
    assert main(["extract", "scene:neon", "scene:forest", "--together", "-k", "4", "-o", str(out)]) == 0
    assert len(json.loads(out.read_text())["colours"]) == 4


def test_ase_and_tokens_files(tmp_path):
    ase, tokens = tmp_path / "p.ase", tmp_path / "p.tokens.json"
    assert main(["extract", "scene:neon", "-k", "3", "-o", str(ase)]) == 0
    assert ase.read_bytes()[:4] == b"ASEF"
    assert main(["extract", "scene:neon", "-k", "3", "-o", str(tokens), "--name", "brand"]) == 0
    assert json.loads(tokens.read_text())["brand"]["$type"] == "color"


def test_ase_needs_a_file(capsys):
    with pytest.raises(SystemExit):
        main(["extract", "scene:neon", "-f", "ase"])
    assert "binary" in capsys.readouterr().err


def test_only_repaints_the_picked_colour(tmp_path):
    from palette_thief import load_image
    out = tmp_path / "only.png"
    assert main(["transfer", "scene:neon", "scene:sunset", "-o", str(out), "--only", "#f9d98a", "--tolerance", "10"]) == 0
    before, after = load_image("scene:sunset"), load_image(out)
    changed = np.abs(after - before).max(-1) > 0.02
    assert 0 < changed.mean() < 0.3


def test_contrast_command(capsys):
    assert main(["contrast", "scene:sunset", "-k", "4"]) == 0
    out = capsys.readouterr().out
    assert "AA" in out and "on #" in out


def test_video_from_an_animated_gif(tmp_path):
    from PIL import Image

    from palette_thief.scenes import SCENES
    base = (SCENES["sunset"]()[::4, ::4] * 255).astype(np.uint8)
    frames = [Image.fromarray(np.roll(base, 4 * i, axis=1)) for i in range(4)]
    clip = tmp_path / "clip.gif"
    frames[0].save(clip, save_all=True, append_images=frames[1:], duration=80, loop=0)
    out = tmp_path / "out.gif"
    assert main(["video", "scene:neon", str(clip), "-o", str(out), "-k", "4"]) == 0
    with Image.open(out) as img:
        assert img.n_frames == 4
    folder = tmp_path / "frames"
    assert main(["video", "scene:neon", str(clip), "-o", str(folder), "-k", "4"]) == 0
    assert len(list(folder.glob("frame-*.png"))) == 4


@pytest.mark.parametrize("where", ["source in the output folder", "output folder is the input folder"])
def test_video_never_writes_a_frame_over_an_input_picture_even_with_force(tmp_path, where):
    frames, out = tmp_path / "frames", tmp_path / "out"
    frames.mkdir()
    out.mkdir()
    for i in range(3):
        Image.new("RGB", (8, 8), (40 * i, 90, 200)).save(frames / f"{i}.png")
    if where == "source in the output folder":
        source = out / "frame-0001.png"   # the name the first repainted frame would get
        Image.new("RGB", (8, 8), (250, 10, 10)).save(source)
        target = out
    else:
        source = frames / "0.png"
        target = frames
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.png")}
    with pytest.raises(SystemExit):
        main(["video", str(source), str(frames), "-o", str(target), "--force", "-k", "2"])
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.png")} == before
