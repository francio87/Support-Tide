"""Groups of agents: saved ONLY in the local database, no calls to Freshdesk."""
import pytest

DEL = {"x-requested-with": "support-tide"}
pytestmark = pytest.mark.usefixtures("no_network")


def test_crud(client):
    r = client.post("/api/groups", json={"name": " VoIP support ", "ids": [1, 2, 2]})
    assert r.status_code == 201
    g = r.json()
    assert g["name"] == "VoIP support" and g["ids"] == [1, 2]
    assert client.get("/api/groups").json() == [g]

    r = client.put(f"/api/groups/{g['id']}", json={"ids": [3]})
    assert r.json()["ids"] == [3] and r.json()["name"] == "VoIP support"
    r = client.put(f"/api/groups/{g['id']}", json={"name": "VoIP"})
    assert r.json()["name"] == "VoIP" and r.json()["ids"] == [3]
    r = client.put(f"/api/groups/{g['id']}", json={"name": "Phones", "ids": [4, 5]})
    assert r.json()["name"] == "Phones" and r.json()["ids"] == [4, 5]

    assert client.delete(f"/api/groups/{g['id']}", headers=DEL).status_code == 204
    assert client.get("/api/groups").json() == []
    assert client.delete(f"/api/groups/{g['id']}", headers=DEL).status_code == 404


def test_duplicate_names_case_insensitive(client):
    client.post("/api/groups", json={"name": "Firewall", "ids": [1]})
    assert client.post("/api/groups", json={"name": "firewall", "ids": [2]}).status_code == 409
    other = client.post("/api/groups", json={"name": "VoIP", "ids": [2]}).json()
    assert client.put(f"/api/groups/{other['id']}", json={"name": "FIREWALL", "ids": [3]}).status_code == 409
    assert client.get("/api/groups").json()[1] == other     # the agents have not changed either


def test_validation(client):
    assert client.post("/api/groups", json={"name": "", "ids": [1]}).status_code == 422
    assert client.post("/api/groups", json={"name": "x", "ids": []}).status_code == 422
    assert client.post("/api/groups", json={"name": "x" * 41, "ids": [1]}).status_code == 422
    assert client.post("/api/groups", json={"name": "x", "ids": list(range(9))}).status_code == 422
    g = client.post("/api/groups", json={"name": "x", "ids": [1]}).json()
    for ids in ([], list(range(9))):
        assert client.put(f"/api/groups/{g['id']}", json={"name": "y", "ids": ids}).status_code == 422
    assert client.get("/api/groups").json() == [g]
    assert client.put("/api/groups/999", json={"name": "y"}).status_code == 404
    # a number too large for the database, or an invalid character, is refused without a server error
    assert client.post("/api/groups", json={"name": "x", "ids": [2**63]}).status_code == 422
    assert client.put(f"/api/groups/{2**63}", json={"name": "y"}).status_code == 422
    assert client.delete(f"/api/groups/{2**63}", headers=DEL).status_code == 422
    r = client.post("/api/groups", content=r'{"name": "\ud800", "ids": [1]}', headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "name"]
