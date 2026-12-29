import numpy as np
import pytest

from palette_thief import palette, posterise, transfer
from palette_thief.app import Settings, compute, step
from palette_thief.scenes import SCENES


def test_defaults_match_the_command_line_and_browser():
    s = Settings()
    assert (s.k, s.mode, s.strength, s.lightness, s.match, s.vivid, s.smooth) == (6, "transfer", 1.0, 0.5, "transport", 0.0, True)


def test_keys_change_one_setting_each_and_stay_in_range():
    s = Settings()
    assert step(s, "up").k == 7 and step(s, "down").k == 5
    assert step(Settings(k=16), "up").k == 16 and step(Settings(k=2), "down").k == 2
    assert step(s, "left").strength == 0.75 and step(s, "right").strength == 1.0
    assert step(Settings(strength=0.0), "left").strength == 0.0
    lightness = [s.lightness]
    for _ in range(5):
        s = step(s, "l")
        lightness.append(s.lightness)
    assert lightness == [0.5, 0.75, 1.0, 0.0, 0.25, 0.5]
    assert [step(Settings(vivid=v), "v").vivid for v in (0.0, 0.5, 1.0)] == [0.5, 1.0, 0.0]
    assert step(Settings(), "r").match == "rank" and step(Settings(match="rank"), "r").match == "transport"
    assert step(Settings(), "m").mode == "posterise" and step(Settings(), "g").smooth is False
    assert step(Settings(), "q") == Settings()


def test_window_results_equal_the_library_with_the_same_settings():
    source, target = SCENES["sunset"](), SCENES["forest"]()
    s = Settings(k=5, strength=0.75, lightness=1.0, match="rank", vivid=0.5, smooth=False)
    colours, shares, result = compute(source, target, s)
    c, sh = palette(source, 5, vivid=0.5)
    np.testing.assert_array_equal(colours, c)
    np.testing.assert_array_equal(result, transfer(target, c, source_shares=sh, strength=0.75, lightness=1.0, match="rank", smooth=False))
    _, _, poster = compute(source, target, Settings(mode="posterise"))
    np.testing.assert_array_equal(poster, posterise(target, palette(source, 6)[0]))


def test_window_opens_and_handles_keys(monkeypatch, tmp_path):
    pygame = pytest.importorskip("pygame")
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.chdir(tmp_path)
    from palette_thief.app import App
    app = App()
    try:
        for key in (pygame.K_UP, pygame.K_v, pygame.K_LEFT, pygame.K_l, pygame.K_r, pygame.K_m, pygame.K_x, pygame.K_s):
            app.handle(pygame.event.Event(pygame.KEYDOWN, key=key))
            app.render()
        assert app.settings.k == 7 and app.settings.mode == "posterise"
        assert (tmp_path / "palette_thief.png").exists() and app.message.startswith("Saved")
        app.handle(pygame.event.Event(pygame.DROPFILE, file=str(tmp_path / "missing.png")))
        assert app.message.startswith("Couldn't open")
    finally:
        pygame.quit()


def test_saving_never_overwrites(tmp_path):
    from palette_thief.app import free_name
    assert free_name(folder=str(tmp_path)).endswith("palette_thief.png")
    (tmp_path / "palette_thief.png").write_bytes(b"x")
    (tmp_path / "palette_thief-2.png").write_bytes(b"x")
    assert free_name(folder=str(tmp_path)).endswith("palette_thief-3.png")
