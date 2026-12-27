import httpx
import pytest

from app.freshdesk import FreshdeskClient, ReadOnlyViolation, make_http_client


def _transport(calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=[])
    return httpx.MockTransport(handler)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_non_get_requests_are_blocked(method):
    calls = []
    client = make_http_client("example", "key", transport=_transport(calls))
    with pytest.raises(ReadOnlyViolation):
        client.request(method, "/tickets/1", json={"status": 5})
    assert calls == [], "no request must reach Freshdesk"


def test_client_exposes_only_read_methods():
    public = {n for n in dir(FreshdeskClient) if not n.startswith("_")}
    assert public == {"close", "get_me", "get_ticket", "list_agents", "list_conversations", "list_tickets_updated_since", "search_agents", "search_tickets"}


def test_tickets_pagination_uses_only_get():
    calls = []
    pages = {1: [{"id": 1, "updated_at": "2026-12-16T08:00:00Z"}], 2: [{"id": 2, "updated_at": "2026-12-16T09:00:00Z"}]}

    def handler(request):
        calls.append(request)
        page = int(request.url.params["page"])
        headers = {"link": '<https://x/api/v2/tickets?page=2>; rel="next"'} if page == 1 else {}
        return httpx.Response(200, json=pages[page], headers=headers)

    from datetime import datetime, timezone
    c = FreshdeskClient("example", "key", transport=httpx.MockTransport(handler))
    ids = [t["id"] for t in c.list_tickets_updated_since(datetime(2026, 12, 16, tzinfo=timezone.utc))]
    assert ids == [1, 2]
    assert {r.method for r in calls} == {"GET"}
    assert calls[0].url.params["updated_since"] == "2026-12-16T00:00:00Z"
