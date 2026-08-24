"""Gmail transport pagination contracts (T05)."""

from typing import Any

from app.providers.gmail_api import GoogleApiTransport


class _Request:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response

    def execute(self) -> dict[str, Any]:
        return self.response


class _HistoryResource:
    def __init__(self, pages: list[dict[str, Any]]) -> None:
        self.pages = pages
        self.page_tokens: list[str | None] = []

    def list(self, **kwargs: Any) -> _Request:
        token = kwargs.get("pageToken")
        self.page_tokens.append(token)
        index = 0 if token is None else int(token)
        return _Request(self.pages[index])


class _MessagesResource:
    def __init__(self, pages: list[dict[str, Any]]) -> None:
        self.pages = pages
        self.page_tokens: list[str | None] = []

    def list(self, **kwargs: Any) -> _Request:
        token = kwargs.get("pageToken")
        self.page_tokens.append(token)
        index = 0 if token is None else int(token)
        return _Request(self.pages[index])


class _UsersResource:
    def __init__(self, history: _HistoryResource, messages: _MessagesResource) -> None:
        self._history = history
        self._messages = messages

    def history(self) -> _HistoryResource:
        return self._history

    def messages(self) -> _MessagesResource:
        return self._messages

    def getProfile(self, **kwargs: Any) -> _Request:  # noqa: N802 - mirrors Google SDK
        return _Request({"historyId": "profile-final"})


class _Service:
    def __init__(self, users: _UsersResource) -> None:
        self._users = users

    def users(self) -> _UsersResource:
        return self._users


def _transport(service: _Service) -> GoogleApiTransport:
    transport = GoogleApiTransport.__new__(GoogleApiTransport)
    transport._svc = service
    return transport


def test_history_pagination_deduplicates_and_returns_final_cursor() -> None:
    history = _HistoryResource(
        [
            {
                "history": [{"messages": [{"id": "m1"}, {"id": "m2"}]}],
                "nextPageToken": "1",
                "historyId": "10",
            },
            {
                "history": [{"messages": [{"id": "m2"}, {"id": "m3"}]}],
                "historyId": "11",
            },
        ]
    )
    service = _Service(_UsersResource(history, _MessagesResource([])))
    transport = _transport(service)

    result = transport.list_history("9")

    assert [message["id"] for message in result["messages"]] == ["m1", "m2", "m3"]
    assert result["historyId"] == "11"
    assert history.page_tokens == [None, "1"]


def test_fallback_pagination_reads_all_pages_before_profile_cursor() -> None:
    messages = _MessagesResource(
        [
            {"messages": [{"id": "m1"}, {"id": "m2"}], "nextPageToken": "1"},
            {"messages": [{"id": "m2"}, {"id": "m3"}]},
        ]
    )
    transport = _transport(_Service(_UsersResource(_HistoryResource([]), messages)))

    ids, cursor = transport.list_messages_since(123)

    assert ids == ["m1", "m2", "m3"]
    assert cursor == "profile-final"
    assert messages.page_tokens == [None, "1"]
