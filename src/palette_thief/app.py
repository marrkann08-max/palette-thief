"""Palette Thief window. Drop a photo on the left (the palette) and one on the right (to repaint).

    palette-thief app

Needs the optional window extra: pip install "palette-thief[app]"

The window offers the same settings as the command line and the browser demo, with the same
defaults, so a result looks the same whichever one made it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image

if TYPE_CHECKING:
    import pygame
else:
    try:
        import pygame
    except ImportError:  # pragma: no cover - depends on the optional extra
        pygame = None

from .core import palette, posterise, transfer
from .imageio import load_image, save_image, to_uint8
from .scenes import SCENES

PANE = 480, 320
W, H = PANE[0] * 3 + 40, PANE[1] + 220
LEVELS = (0.0, 0.25, 0.5, 0.75, 1.0)


@dataclass(frozen=True)
class Settings:
    """Everything the window lets you change. Defaults match the command line and the browser demo."""
    k: int = 6
    mode: str = "transfer"        # or "posterise"
    strength: float = 1.0
    lightness: float = 0.5
    match: str = "transport"      # or "rank"
    vivid: float = 0.0
    smooth: bool = True

    def describe(self) -> str:
        if self.mode == "posterise":
            return f"{self.k} colours   vivid {self.vivid:.0%}   posterise"
        return (f"{self.k} colours   vivid {self.vivid:.0%}   strength {self.strength:.0%}   lightness {self.lightness:.0%}   "
                f"{'optimal transport' if self.match == 'transport' else 'rank (0.1)'}   {'smooth' if self.smooth else 'not smoothed'}")


def _nearest(levels, value) -> int:
    return min(range(len(levels)), key=lambda j: abs(levels[j] - value))


def _next(levels, value, step):
    """The level ``step`` places from ``value``, stopping at the ends."""
    return levels[max(0, min(len(levels) - 1, _nearest(levels, value) + step))]


def _cycle(levels, value):
    """The level after ``value``, wrapping round from the last to the first."""
    return levels[(_nearest(levels, value) + 1) % len(levels)]


def step(s: Settings, key: str) -> Settings:
    """The settings after pressing ``key`` (a pygame key name such as "up" or "v"). Unknown keys change nothing."""
    if key in ("up", "="):
        return replace(s, k=min(16, s.k + 1))
    if key in ("down", "-"):
        return replace(s, k=max(2, s.k - 1))
    if key == "m":
        return replace(s, mode="posterise" if s.mode == "transfer" else "transfer")
    if key == "right":
        return replace(s, strength=_next(LEVELS, s.strength, 1))
    if key == "left":
        return replace(s, strength=_next(LEVELS, s.strength, -1))
    if key == "l":
        return replace(s, lightness=_cycle(LEVELS, s.lightness))
    if key == "v":
        return replace(s, vivid=_cycle((0.0, 0.5, 1.0), s.vivid))
    if key == "r":
        return replace(s, match="rank" if s.match == "transport" else "transport")
    if key == "g":
        return replace(s, smooth=not s.smooth)
    return s


def compute(source: np.ndarray, target: np.ndarray, s: Settings):
    """The palette of ``source`` and ``target`` repainted with it: what the window shows."""
    colours, shares = palette(source, s.k, vivid=s.vivid)
    if s.mode == "posterise":
        result = posterise(target, colours)
    else:
        result = transfer(target, colours, source_shares=shares, strength=s.strength, lightness=s.lightness,
                          match=s.match, smooth=s.smooth)
    return colours, shares, result


def free_name(stem: str = "palette_thief", folder: str = ".") -> str:
    """The first of stem.png, stem-2.png, ... that doesn't exist yet, so saving never overwrites."""
    name, n = f"{stem}.png", 1
    while (Path(folder) / name).exists():
        n += 1
        name = f"{stem}-{n}.png"
    return str(Path(folder) / name)


def to_surface(img):
    small = Image.fromarray(to_uint8(img[..., :3]))
    small.thumbnail(PANE)
    return pygame.surfarray.make_surface(np.asarray(small).swapaxes(0, 1))


class App:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Palette Thief")
        self.screen = pygame.display.set_mode((W, H))
        self.font = pygame.font.SysFont("consolas", 17)
        names = list(SCENES)
        self.scene_i = 0
        self.source = SCENES[names[0]]()
        self.target = SCENES[names[1]]()
        self.settings = Settings()
        self.message = ""
        self.recompute()

    def recompute(self):
        self.colours, self.share, self.result = compute(self.source, self.target, self.settings)
        self.surfs = [to_surface(self.source), to_surface(self.target), to_surface(self.result)]

    def run(self):
        clock = pygame.time.Clock()
        while True:
            clock.tick(30)
            for e in pygame.event.get():
                if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                    pygame.quit()
                    return
                self.handle(e)
            self.render()

    def handle(self, e):
        if e.type == pygame.DROPFILE:
            x = pygame.mouse.get_pos()[0]
            try:
                img = load_image(e.file, max_side=PANE[0] * 2, alpha=True)
            except (OSError, ValueError) as err:
                self.message = f"Couldn't open that file: {err}"
                return
            if x < PANE[0] + 20:
                self.source = img
            else:
                self.target = img
            self.message = ""
        elif e.type == pygame.KEYDOWN:
            key = pygame.key.name(e.key)
            if key == "x":
                self.source, self.target = self.target, self.source
            elif key == "tab":
                names = list(SCENES)
                self.scene_i = (self.scene_i + 1) % len(names)
                self.source = SCENES[names[self.scene_i]]()
                self.target = SCENES[names[(self.scene_i + 1) % len(names)]]()
            elif key == "s":
                name = free_name()
                save_image(self.result, name)
                self.message = f"Saved {name}"
                return
            else:
                new = step(self.settings, key)
                if new == self.settings:
                    return
                self.settings = new
        else:
            return
        try:
            self.recompute()
        except ValueError as err:
            self.message = str(err)

    def render(self):
        s = self.screen
        s.fill((16, 18, 24))
        labels = ["palette from (drop a photo here)", "repaint this (drop a photo here)",
                  "result: " + ("colour transfer" if self.settings.mode == "transfer" else "posterised")]
        for i, (surf, label) in enumerate(zip(self.surfs, labels)):
            x = 10 + i * (PANE[0] + 10)
            s.blit(surf, (x, 36))
            s.blit(self.font.render(label, True, (180, 190, 210)), (x, 10))
        y = PANE[1] + 50
        x = 10
        for c, share in zip(self.colours, self.share):
            w = max(8, int(share * (PANE[0] * 3)))
            pygame.draw.rect(s, tuple(int(v * 255) for v in c), (x, y, w, 50))
            x += w
        s.blit(self.font.render(self.settings.describe(), True, (180, 190, 210)), (10, y + 58))
        if self.message:
            s.blit(self.font.render(self.message, True, (249, 217, 138)), (10, y + 82))
        help_ = ("up/down colours   v vivid   left/right strength   l lightness   r matching   g smoothing   "
                 "m transfer/posterise   x swap   tab demo scenes   s save")
        s.blit(self.font.render(help_, True, (120, 130, 150)), (10, H - 30))
        pygame.display.flip()


def main() -> int:
    if pygame is None:
        raise SystemExit('The window needs pygame-ce. Install it with:  pip install "palette-thief[app]"')
    App().run()
    return 0


if __name__ == "__main__":
    main()
