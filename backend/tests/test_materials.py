from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from marketbench import materials, storage
from marketbench.api import app


def test_image_extraction_preserves_source_and_model_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "materials.sqlite3")
    image = Image.new("RGB", (40, 30), "white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    content = buffer.getvalue()

    async def fake_model(data, mime, base_url, model, api_key):
        assert (data, mime, base_url, model, api_key) == (content, "image/png", "http://localhost:1235/v1", "vision-test", "")
        extraction = materials.ImageExtraction.model_validate({"items": [{"field_name": "price", "value": "899 元", "evidence_text": "到手价 899 元", "region": "图片中部", "source_kind": "visible_text"}]})
        return extraction, {"choices": [{"message": {"content": "test"}, "finish_reason": "stop"}]}, 0

    monkeypatch.setattr(materials, "call_model", fake_model)
    client = TestClient(app)
    response = client.post("/api/materials/images", files={"file": ("poster.png", content, "image/png")}, data={"base_url": "http://localhost:1235/v1", "model": "vision-test"})
    assert response.status_code == 200
    record = response.json()
    assert record["verification_status"] == "model_generated_unverified"
    assert record["omitted_empty_items"] == 0
    assert record["extraction"]["items"][0]["evidence_text"] == "到手价 899 元"
    assert [item["id"] for item in client.get("/api/materials/images").json()] == [record["id"]]
    assert client.get(f"/api/materials/images/{record['id']}").json() == record
    assert client.get(f"/api/materials/images/{record['id']}/raw").content == content
    assert client.get("/api/materials/images/not-found").status_code == 404


def test_image_upload_rejects_non_image(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "materials.sqlite3")
    client = TestClient(app)
    response = client.post("/api/materials/images", files={"file": ("bad.png", b"not a picture", "image/png")}, data={"base_url": "http://localhost:1235/v1", "model": "vision-test"})
    assert response.status_code == 422


def test_model_empty_item_is_counted_and_omitted():
    extracted, omitted = materials.parse_extraction('{"items":[{"field_name":"price","value":"899 元","evidence_text":"899 元","region":"中部","source_kind":"visible_text"},{"field_name":"trust","value":"","evidence_text":"","region":"底部","source_kind":"visual_inference"}]}')
    assert omitted == 1
    assert [item.field_name for item in extracted.items] == ["price"]
