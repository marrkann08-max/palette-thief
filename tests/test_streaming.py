"""Long animations, one frame in memory at a time: iter_frames, frame_info, save_frames from an iterator, and
transfer_animation, which must give exactly what the in-memory path gives."""
import tracemalloc

import numpy as np
import pytest
from PIL import Image

from palette_thief import frame_info, iter_frames, load_frames, palette, save_frames, transfer_animation, transfer_frames
from palette_thief.scenes import SCENES


def animation(path, n=12, w=64, h=48, durations=None):
    """A short clip: a sunset scene panning sideways, with each frame's timing recorded."""
    base = (SCENES["sunset"]() * 255).astype(np.uint8)
    frames = [Image.fromarray(np.ascontiguousarray(base[:h, i * 4:i * 4 + w])) for i in range(n)]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations or [40 + i for i in range(n)], loop=0,
                   **({"lossless": True} if str(path).endswith(".webp") else {}))
    return path


@pytest.fixture
def colours():
    return palette(SCENES["forest"](), 5)


@pytest.mark.parametrize("ext", [".gif", ".webp", ".png"])
def test_iter_frames_and_frame_info_agree_with_load_frames(tmp_path, ext):
    path = animation(tmp_path / f"clip{ext}")
    frames, info = load_frames(path)
    streamed = list(iter_frames(path))
    assert len(streamed) == len(frames) == frame_info(path)["count"] == 12
    for a, b in zip(streamed, frames):
        np.testing.assert_array_equal(a, b)
    assert frame_info(path)["duration"] == info["duration"]
    assert frame_info(path)["loop"] == info["loop"]


@pytest.mark.parametrize("ext", [".gif", ".webp", ".png", ""])
def test_streamed_transfer_equals_the_in_memory_one(tmp_path, colours, ext):
    cols, shares = colours
    path = animation(tmp_path / "clip.webp")
    frames, info = load_frames(path)
    want = list(transfer_frames(frames, cols, source_shares=shares, seed=3))
    out = tmp_path / f"out{ext}" if ext else tmp_path / "out-folder"
    seen = []
    assert transfer_animation(path, out, cols, source_shares=shares, seed=3, progress=lambda i, n: seen.append((i, n))) == 12
    assert seen[-1] == (12, 12)
    got, got_info = load_frames(out)
    assert len(got) == 12
    if ext in (".webp", ".png", ""):   # lossless formats: equal to the 8-bit rounding of the in-memory result
        for g, w in zip(got, want):
            np.testing.assert_allclose(g, np.round(np.clip(w, 0, 1) * 255) / 255, atol=1e-12)
    if ext == ".gif":   # GIF stores times in 10 ms steps; Pillow 11 rounds each, newer Pillow carries the remainder
        assert all(abs(g - w) < 10 for g, w in zip(got_info["duration"], info["duration"]))
    elif ext:
        assert got_info["duration"] == info["duration"]


def test_save_frames_takes_an_iterator(tmp_path):
    frames = (np.full((8, 8, 3), i / 10) for i in range(10))
    save_frames(frames, tmp_path / "it.png", {"count": 10, "duration": [50] * 10, "loop": 0})
    back, info = load_frames(tmp_path / "it.png")
    assert len(back) == 10 and info["duration"] == [50] * 10
    with pytest.raises(ValueError, match="no frames"):
        save_frames(iter([]), tmp_path / "empty.gif")


def test_streaming_holds_about_one_frame(tmp_path, colours):
    """60 frames of 240 x 180: the in-memory path holds every frame as floats (60 x 1 MiB, and again for the
    result); streaming holds one frame plus the file writer's 8-bit copy."""
    cols, shares = colours
    path = animation(tmp_path / "long.webp", n=60, w=240, h=180)
    one_frame = 240 * 180 * 3 * 8 / 2**20

    tracemalloc.start()
    frames, _ = load_frames(path)
    list(transfer_frames(frames, cols, source_shares=shares))
    in_memory = tracemalloc.get_traced_memory()[1] / 2**20
    tracemalloc.stop()
    del frames

    tracemalloc.start()
    transfer_animation(path, tmp_path / "out.webp", cols, source_shares=shares)
    streamed = tracemalloc.get_traced_memory()[1] / 2**20
    tracemalloc.stop()
    assert in_memory > 60 * one_frame
    assert streamed < 25 * one_frame, (streamed, in_memory)
    assert streamed < in_memory / 4


def test_iterator_plans_need_the_count(colours):
    from palette_thief import plan_transfer

    cols, shares = colours
    frames = [SCENES[n]()[::4, ::4] for n in ("sunset", "forest", "neon")]
    from_list = plan_transfer(frames, cols, source_shares=shares)
    from_iterator = plan_transfer(iter(frames), cols, source_shares=shares, count=3)
    np.testing.assert_array_equal(from_list.centres, from_iterator.centres)
    np.testing.assert_array_equal(from_list.shifts, from_iterator.shifts)


def test_a_folder_of_frames_is_left_as_it_was_when_writing_fails_part_way(tmp_path):
    from palette_thief import save_frames
    out = tmp_path / "frames"
    save_frames([np.full((4, 4, 3), 0.2)] * 3, out)          # an earlier run's frames
    before = {p.name: p.read_bytes() for p in out.iterdir()}

    def frames():
        yield np.full((4, 4, 3), 0.9)
        yield np.full((4, 4, 3), 0.9)
        raise OSError("the disk is full")                    # the third frame never arrives

    with pytest.raises(OSError, match="disk is full"):
        save_frames(frames(), out, {"count": 3})
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before   # not half-replaced
    assert sorted(p.name for p in tmp_path.iterdir()) == ["frames"]    # and no staging folder left behind
    save_frames(frames_ok := [np.full((4, 4, 3), 0.9)] * 3, out)
    assert len(list(out.iterdir())) == len(frames_ok)
