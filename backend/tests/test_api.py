from __future__ import annotations

from tests.conftest import png_bytes


def test_health_and_presets(client):
    assert client.get("/api/health").json()["mock"] is True
    presets = client.get("/api/presets").json()
    assert [p["id"] for p in presets] == ["key-art", "restyle", "storyboard-frame"]


def test_key_art_job_end_to_end(client, mock_comfy):
    r = client.post(
        "/api/jobs",
        json={"preset_id": "key-art", "params": {"subject": "a red fox in snow", "seed": 100}, "variations": 3},
    )
    assert r.status_code == 201, r.text
    job = r.json()
    assert [v["seed"] for v in job["variations"]] == [100, 101, 102]
    assert job["params"]["seed"] == 100

    # every variation was submitted with the preset applied and its own seed
    graphs = list(mock_comfy.submitted.values())
    assert sorted(g["3"]["inputs"]["seed"] for g in graphs) == [100, 101, 102]
    assert all("a red fox in snow" in g["6"]["inputs"]["text"] for g in graphs)

    done = client.get(f"/api/jobs/{job['id']}").json()
    assert done["status"] == "done"
    url = done["variations"][0]["images"][0]
    img = client.get(url)
    assert img.status_code == 200 and img.content[:8] == b"\x89PNG\r\n\x1a\n"

    history = client.get("/api/jobs").json()
    assert history[0]["id"] == job["id"]


def test_random_seed_is_reported_back(client):
    job = client.post("/api/jobs", json={"preset_id": "key-art", "params": {"subject": "x"}}).json()
    assert isinstance(job["params"]["seed"], int)
    assert job["variations"][0]["seed"] == job["params"]["seed"]


def test_restyle_with_upload(client, mock_comfy):
    up = client.post("/api/uploads", files={"file": ("../../evil name.png", png_bytes(), "image/png")})
    assert up.status_code == 200, up.text
    name = up.json()["name"]
    assert name.startswith("studio_") and "/" not in name

    job = client.post(
        "/api/jobs", json={"preset_id": "restyle", "params": {"reference": name, "look": "claymation", "strength": 0.4}}
    ).json()
    graph = next(iter(mock_comfy.submitted.values()))
    assert graph["1"]["inputs"]["image"] == name
    assert graph["3"]["inputs"]["denoise"] == 0.4
    assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "done"


def test_upload_rejects_non_images(client):
    r = client.post("/api/uploads", files={"file": ("x.png", b"not an image", "image/png")})
    assert r.status_code == 422
    r = client.post("/api/uploads", files={"file": ("x.gif", png_bytes(fmt="GIF"), "image/gif")})
    assert r.status_code == 422


def test_validation_errors_are_friendly(client):
    r = client.post("/api/jobs", json={"preset_id": "key-art", "params": {"look": "noir"}})
    assert r.status_code == 422
    assert r.json()["detail"] == {"field": "subject", "message": "What's in the shot? is required"}

    r = client.post("/api/jobs", json={"preset_id": "key-art", "params": {"subject": "x"}, "variations": 9})
    assert r.status_code == 422 and r.json()["detail"]["field"] == "variations"

    assert client.post("/api/jobs", json={"preset_id": "nope"}).status_code == 404


def test_guardrails_block_before_gpu(client, mock_comfy):
    r = client.post(
        "/api/jobs",
        json={"preset_id": "key-art", "params": {"subject": "a castle In The Style Of someone famous"}},
    )
    assert r.status_code == 422
    assert r.json()["detail"]["field"] == "subject"
    assert mock_comfy.submitted == {}


def test_file_route_rejects_traversal(client):
    assert client.get("/api/files/../secrets.png").status_code == 404
    assert client.get("/api/files/nope/0_0.png").status_code == 404
