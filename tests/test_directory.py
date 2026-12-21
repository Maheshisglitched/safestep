"""Practice directory is coordinator-controlled, temporary, and explicitly simulated."""

from backend import db


def test_resource_lifecycle(client, public_client):
    api = "/api/coordinator/practice-resources"
    directory = "/api/citizen/practice-resources?location="
    item = {
        "location": "mumbai",
        "kind": "Water",
        "name": "Training A",
        "description": "Practice only",
    }
    assert public_client.post(api, json=item).status_code == 401
    first = client.post(api, json=item).json()
    assert first["is_simulated"] is True
    assert public_client.get(directory + "pune").json()["resources"] == []
    assert public_client.get(directory + "mumbai").json()["resources"][0]["id"] == first["id"]
    assert client.post(f"{api}/{first['id']}/withdraw").status_code == 200
    assert not public_client.get(directory + "mumbai").json()["resources"]
    assert client.post(api, json=item).status_code == 201
    with db.get_conn() as conn:
        conn.execute("UPDATE practice_resources SET expires_at='2000-01-01T00:00:00Z'")
    assert not public_client.get(directory + "mumbai").json()["resources"]
