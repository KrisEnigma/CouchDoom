"""A tap counts when the finger lifts, a drag moves the list, and a tilted stick goes one way."""
from types import SimpleNamespace

import pygame
import pytest

from couch_doom import ui
from couch_doom.gamepad import Action, Input
from test_ui_features import make_app

FRAME = 1 / 60


@pytest.fixture
def app():
    app = make_app()
    app.log = []
    app.rows = [SimpleNamespace(kind="preset") for _ in range(40)]
    app._sel_row = lambda: 0
    app._launch_selected = lambda: app.log.append("launch")
    app._select_row = lambda row: app.log.append(f"select {row}")
    app.dpi, app.s, app.w, app.h = 1.0, 1, 1920, 1080
    app.screen = SimpleNamespace(get_size=lambda: (1920, 1080))
    app.mouse_on, app.mouse_travel, app.drag, app.file_browser = True, 0, None, None
    app.scroll = 0.0
    app.list_rect = pygame.Rect(100, 100, 600, 480)
    app.scrollbars = {}
    app.hits = [ui.Hit(pygame.Rect(72, 100 + 48 * i, 600, 48), lambda i=i: app._click_row(i)) for i in range(10)]
    app._scrollbar("list", pygame.Rect(720, 100, 4, 480), 60, 1440)
    return app


def send(app, kind, y, x=200, button=1, held=True):
    app._on_mouse(SimpleNamespace(type=kind, pos=(x, y), rel=(0, 0), button=button, buttons=(held, 0, 0)), 0.0)


def drag(app, start, end, frames=10, x=200):
    send(app, pygame.MOUSEBUTTONDOWN, start, x)
    app._tick_swipe(FRAME)
    for n in range(1, frames + 1):
        send(app, pygame.MOUSEMOTION, start + (end - start) * n // frames, x)
        app._tick_swipe(FRAME)


def test_a_tap_counts_when_the_finger_lifts(app):
    send(app, pygame.MOUSEBUTTONDOWN, 120)
    assert app.log == []
    send(app, pygame.MOUSEMOTION, 125)  # fingers are never quite still
    send(app, pygame.MOUSEBUTTONUP, 125)
    assert app.log == ["launch"]
    send(app, pygame.MOUSEBUTTONDOWN, 170)
    send(app, pygame.MOUSEBUTTONUP, 170)
    assert app.log == ["launch", "select 1"]


def test_a_drag_on_the_selected_preset_scrolls_and_never_plays_it(app):
    drag(app, 120, 20)
    assert 85 <= app.scroll <= 100 and app.free_scroll == app.scroll
    send(app, pygame.MOUSEBUTTONUP, 20)
    assert app.log == []


def test_a_drag_back_to_where_it_began_is_still_a_drag(app):
    drag(app, 120, 60)
    drag_up = app.scroll
    send(app, pygame.MOUSEMOTION, 120)
    send(app, pygame.MOUSEBUTTONUP, 120)
    assert drag_up > app.scroll and app.log == []


def test_a_flick_glides_and_a_touch_only_stops_it(app):
    drag(app, 400, 200)
    send(app, pygame.MOUSEBUTTONUP, 200)
    left_at = app.scroll
    for _ in range(10):
        app._tick_swipe(FRAME)
    assert app.scroll > left_at + 50
    send(app, pygame.MOUSEBUTTONDOWN, 120)
    send(app, pygame.MOUSEBUTTONUP, 120)
    stopped = app.scroll
    app._tick_swipe(FRAME)
    assert app.scroll == stopped and app.log == []


@pytest.mark.parametrize("hz", (30, 60, 144))
def test_a_glide_goes_as_far_on_every_display(app, hz):
    app.glide = ("list", 0.0, 1000.0)
    for _ in range(hz * 5):
        app._tick_swipe(1 / hz)
    assert app.glide is None and 330 < app.scroll < 460


def test_a_finger_held_still_before_lifting_leaves_the_list_there(app):
    drag(app, 400, 200)
    for _ in range(30):
        app._tick_swipe(FRAME)
    send(app, pygame.MOUSEBUTTONUP, 200)
    assert app.glide is None


def test_the_list_stops_at_its_ends(app):
    drag(app, 120, 400)
    assert app.scroll == 0
    app.glide = ("list", 1430.0, 3000.0)
    for _ in range(5):
        app._tick_swipe(FRAME)
    assert app.scroll == 1440 and app.glide is None


def test_a_drag_over_the_art_scrolls_nothing(app):
    drag(app, 400, 200, x=1200)
    assert app.scroll == 0


def test_the_scrollbar_still_answers_the_press(app):
    send(app, pygame.MOUSEBUTTONDOWN, 400, x=721)
    assert app.drag and app.scroll > 0 and app.press is None


def test_a_release_over_another_screen_does_nothing(app):
    send(app, pygame.MOUSEBUTTONDOWN, 120)
    app.mode = "menu"
    send(app, pygame.MOUSEBUTTONUP, 120)
    assert app.log == []


def test_a_release_outside_the_window_is_forgotten(app):
    send(app, pygame.MOUSEBUTTONDOWN, 120)
    send(app, pygame.MOUSEMOTION, 300, held=False)
    send(app, pygame.MOUSEBUTTONUP, 300)
    assert app.log == [] and app.press is None


def test_the_file_browser_scrolls_by_rows_and_the_shade_does_not(app):
    app.mode, app.browser_scroll = "browse", 0
    app.file_browser = SimpleNamespace(entries=list(range(40)), selected=0)
    shade = ui.Hit(pygame.Rect(0, 0, 1920, 1080), lambda: app.log.append("close"), hand=False)
    app.hits = [shade, ui.Hit(pygame.Rect(400, 100, 1100, 900), lambda: None, hand=False)]
    app._scrollbar("browser", pygame.Rect(1450, 200, 4, 700), 60, 24)
    drag(app, 700, 400, x=100)
    assert app.browser_scroll == 0
    app.press = None
    drag(app, 700, 400, x=600)
    assert app.browser_scroll == 6  # 300 pixels, 54 to a row
    send(app, pygame.MOUSEBUTTONUP, 400, x=600)
    assert app.log == []


def stick(inp, x=None, y=None):
    out = []
    for axis, value in ((pygame.CONTROLLER_AXIS_LEFTY, y), (pygame.CONTROLLER_AXIS_LEFTX, x)):
        if value is not None:
            event = pygame.event.Event(pygame.CONTROLLERAXISMOTION, instance_id=0, axis=axis, value=int(value * 32767))
            out += inp.handle(event, 0.0)
    return out


def test_a_tilted_stick_keeps_the_direction_it_took_first():
    inp = Input()
    assert stick(inp, x=-0.7, y=0.7) == [Action.DOWN]
    assert set(inp.update(1.0)) == {Action.DOWN}
    assert stick(inp, x=0.0, y=0.0) == []
    assert stick(inp, x=-0.7) == [Action.LEFT]
    assert stick(inp, y=0.7) == []


def test_a_stick_rolled_to_the_side_turns_without_going_through_the_middle():
    inp = Input()
    assert stick(inp, x=0.0, y=1.0) == [Action.DOWN]
    assert stick(inp, x=0.7, y=0.7) == []
    assert stick(inp, x=1.0, y=0.1) == [Action.RIGHT]
