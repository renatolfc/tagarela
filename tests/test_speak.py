from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from unittest.mock import patch

from tagarela.client.http_client import ServerUnavailableError
from tagarela.client.speak import run_speak


class FakePlayer:
    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.received: Iterable[bytes] | None = None

    def feed_stream(self, byte_iter: Iterable[bytes]) -> None:
        self.events.append("feed")
        self.received = byte_iter


def test_empty_text_returns_zero_without_player_or_stream(tmp_settings: Any, capsys: Any) -> None:
    player_called = False
    stream_called = False

    def player_factory(_socket_path: str) -> FakePlayer:
        nonlocal player_called
        player_called = True
        return FakePlayer([])

    def stream_fn(*_args: object, **_kwargs: object) -> Iterable[bytes]:
        nonlocal stream_called
        stream_called = True
        return iter(())

    result = run_speak(
        tmp_settings,
        get_text=lambda _source: "  \n\t ",
        player_factory=player_factory,
        stream_fn=stream_fn,
    )

    assert result == 0
    captured = capsys.readouterr()
    assert "nothing to read" in captured.out
    assert not player_called
    assert not stream_called


def test_normal_text_streams_to_player(tmp_settings: Any) -> None:
    events: list[str] = []
    chunks = iter([b"a", b"b"])
    stream_call: dict[str, object] = {}
    players: list[FakePlayer] = []

    def stream_fn(
        settings: object,
        text: str,
        request_id: str,
        *,
        speed: float,
    ) -> Iterable[bytes]:
        stream_call.update(
            settings=settings,
            text=text,
            request_id=request_id,
            speed=speed,
        )
        return chunks

    def player_factory(_socket_path: str) -> FakePlayer:
        player = FakePlayer(events)
        players.append(player)
        return player

    with patch("tagarela.client.speak._stop_prior_playback"):
        result = run_speak(
            tmp_settings,
            get_text=lambda _source: "hello",
            player_factory=player_factory,
            stream_fn=stream_fn,
        )

    assert result == 0
    assert stream_call["settings"] is tmp_settings
    assert stream_call["text"] == "hello"
    assert isinstance(stream_call["request_id"], str)
    assert stream_call["request_id"]
    assert stream_call["speed"] == 1.0
    assert players[0].received is chunks


def test_latest_wins_stops_prior_session_before_feed(tmp_settings: Any) -> None:
    events: list[str] = []
    player = FakePlayer(events)

    def stop_prior(_socket_path: str) -> None:
        events.append("stop")

    with patch("tagarela.client.speak._stop_prior_playback", side_effect=stop_prior):
        result = run_speak(
            tmp_settings,
            get_text=lambda _source: "hello",
            player_factory=lambda _socket_path: player,
            stream_fn=lambda *_args, **_kwargs: iter([b"audio"]),
        )

    assert result == 0
    assert events == ["stop", "feed"]


def test_server_unavailable_prints_friendly_message(tmp_settings: Any, capsys: Any) -> None:
    def stream_fn(*_args: object, **_kwargs: object) -> Iterable[bytes]:
        raise ServerUnavailableError("connection refused")

    with patch("tagarela.client.speak._stop_prior_playback"):
        result = run_speak(
            tmp_settings,
            get_text=lambda _source: "hello",
            player_factory=lambda _socket_path: FakePlayer([]),
            stream_fn=stream_fn,
        )

    assert result == 1
    captured = capsys.readouterr()
    assert "server not running" in captured.err
    assert "tagarela serve" in captured.err
