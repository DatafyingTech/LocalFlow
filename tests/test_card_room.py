"""The AI model leaves the graphics card when something else needs the room."""
import pytest

pytest.importorskip("requests")

from localflow import llm  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    timers = []

    class Timer:
        def __init__(self, seconds, call):
            self.call = call

        def start(self):
            timers.append(self.call)

    monkeypatch.setattr(llm.threading, "Timer", Timer)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    c = llm.OllamaClient({})
    c.free, c.timers, c.unloads = 2000, timers, 0
    c.card_free = lambda: c.free

    def unload():
        c.unloads += 1
        c.last_ok = 0.0
        c.free = None if c.free is None else c.free + 3800
        return True

    c.unload = unload
    c.look = lambda: timers.pop()()
    return c


def test_five_idle_minutes_are_the_default():
    assert llm.OllamaClient({}).keep_alive_s() == 300


def test_it_is_unloaded_when_a_game_takes_the_memory_and_waits_until_there_is_room(client):
    client._answered()
    client.look()
    assert not client.unloads and len(client.timers) == 1
    client.free = 120
    client.look()
    assert client.unloads == 1 and client.timers == []
    assert client.no_room() and client.warm_now() is False
    client.free = 9000  # the game has closed
    assert not client.no_room()


def test_a_small_card_that_is_always_nearly_full_keeps_its_model(client):
    client.free = 250
    client._answered()
    for free in (250, 240, 200, 245):
        client.free = free
        client.look()
    assert not client.unloads
    client.free = 20  # now something else really takes the rest
    client.look()
    assert client.unloads == 1


def test_looking_stops_when_the_model_is_gone_and_without_a_card(client):
    client._answered()
    client.last_ok -= 400  # idle for longer than keep_alive
    client.look()
    assert client.timers == [] and not client.unloads
    client.free = None  # no NVIDIA card
    client._answered()
    client.look()
    assert client.timers == [] and not client.unloads


def test_the_polish_hotkey_may_load_it_on_a_full_card(client, monkeypatch):
    client._room_needed, client.free = 5000, 100
    warmed = []
    client.warmup = lambda level: warmed.append(level) or 1.0
    monkeypatch.setattr(llm.threading, "Thread", lambda target, **k: type("T", (), {"start": lambda s: target()})())
    assert client.warm_now("high") is False
    assert client.warm_now("high", asked=True) and warmed == ["high"]
