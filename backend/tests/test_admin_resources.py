import pytest

from app.models import ContentItem, KnowledgePoint, Word
from tests.test_admin_library import OWNER, ROOT, STUDENT, audits, batch, item, seed


def get(client, resource, suffix="", **params):
    response = client.get(f"{ROOT}/{resource}{suffix}", headers=OWNER, params=params)
    assert response.status_code == 200, response.text
    return response


def upload(client, resource, items, **options):
    return client.post(f"{ROOT}/{resource}/import", headers=OWNER, json={"items": items, **options})


@pytest.mark.parametrize("resource", ["words", "knowledge-points"])
def test_resources_require_owner(client, resource):
    for method, suffix, body in [("GET", "", None), ("GET", "/1", None), ("GET", "/export", None),
                                 ("PATCH", "/1", {}), ("POST", "/import", {"items": []})]:
        response = client.request(method, f"{ROOT}/{resource}{suffix}", headers=STUDENT, json=body)
        assert response.status_code == 403


def test_content_export_is_complete_and_round_trips_legacy_rows(client):
    seed(*(ContentItem(subject="math", kind="exercise", stem={"text": str(i)}, knowledge_point_ids=[2]) for i in range(105)),
         ContentItem(subject="english", kind="writing_prompt"))
    assert client.get(f"{ROOT}/library/export", headers=STUDENT).status_code == 403
    response = get(client, "library", "/export")
    assert response.headers["content-disposition"] == 'attachment; filename="library.json"'
    [log] = audits(client, action="library.export")["items"]
    assert log["after"] == {"count": 106, "filtered": False}
    rows = response.json()["items"]
    assert len(rows) == 106 and len({row["sourceKey"] for row in rows}) == 106
    assert rows[0]["version"] == 1 and rows[0]["knowledgePointIds"] == [2] and "answer" in rows[0]
    assert len(get(client, "library", "/export", subject="math", q="100").json()["items"]) == 1
    assert batch(client, *rows, dry_run=True).json()["updated"] == 106
    assert batch(client, *rows).json()["updated"] == 106
    assert batch(client, *rows).json()["skipped"] == 106
    assert len(get(client, "library", "/export").json()["items"]) == 106


def test_word_management_and_round_trip(client):
    ids = seed(*(Word(headword=f"Sample{i:03}", level="L1") for i in range(104)), Word(headword="extra", level="L2"))
    first = get(client, "words", level="L1", q="sample", limit=2).json()
    second = get(client, "words", level="L1", q="sample", limit=2, cursor=first["nextCursor"]).json()
    assert [row["id"] for row in first["items"] + second["items"]] == ids[-5:-1][::-1]
    path = f"{ROOT}/words/{ids[-1]}"
    response = client.patch(path, headers=OWNER, json={"headword": "extra", "phonetic": "/ek/", "definitions": [{"meaning": "额外"}]})
    assert response.status_code == 200, response.text
    assert get(client, "words", f"/{ids[-1]}").json() == response.json()
    assert client.patch(path, headers=OWNER, json={"headword": "Sample000"}).status_code == 409
    imported = {"headword": "example", "level": "L2", "collocations": ["for example"]}
    assert upload(client, "words", [imported]).json()["created"] == 1
    assert [row["headword"] for row in get(client, "words", level="L2").json()["items"]] == ["extra"]
    assert upload(client, "words", [imported, {"headword": "bad", "definitions": "bad"}], dryRun=False).status_code == 422
    assert upload(client, "words", [imported, imported], dryRun=False).status_code == 409
    assert not audits(client, action="word.import")["items"]
    assert upload(client, "words", [imported], dryRun=False).json()["created"] == 1
    exported = get(client, "words", "/export")
    rows = exported.json()["items"]
    assert len(rows) == 106
    assert upload(client, "words", rows, dryRun=False).json()["skipped"] == 106
    assert {row["action"] for row in audits(client, targetType="word")["items"]} == {"word.patch", "word.import", "word.export"}


def test_knowledge_management_graph_rollback_and_round_trip(client):
    root_id, other_id = seed(KnowledgePoint(subject="math", code="root", name="函数"),
                             KnowledgePoint(subject="chinese", code="another", name="古诗"))
    child = {"subject": "math", "code": "child", "name": "函数子级", "parentCode": "parent"}
    parent = {"subject": "math", "code": "parent", "name": "函数父级", "parentCode": "root"}
    assert upload(client, "knowledge-points", [child, parent]).json()["created"] == 2
    assert len(get(client, "knowledge-points").json()["items"]) == 2
    bad = upload(client, "knowledge-points", [child, {**parent, "parentCode": "missing"}], dryRun=False)
    assert bad.status_code == 409
    assert {error["code"] for error in bad.json()["errors"]} == {"knowledge_parent_not_found"}
    assert upload(client, "knowledge-points", [child, {**parent, "parentCode": "child"}], dryRun=False).status_code == 409
    assert not audits(client, action="knowledge_point.import")["items"]
    assert upload(client, "knowledge-points", [child, parent], dryRun=False).json()["created"] == 2
    page = get(client, "knowledge-points", subject="math", q="函数", limit=1).json()
    rest = get(client, "knowledge-points", subject="math", q="函数", cursor=page["nextCursor"]).json()
    assert [row["code"] for row in page["items"] + rest["items"]] == ["parent", "child", "root"]
    node = rest["items"][0]
    assert get(client, "knowledge-points", f"/{node['id']}").json()["parentCode"] == "parent"
    root_path = f"{ROOT}/knowledge-points/{root_id}"
    for link in ["root", "child", "absent"]:
        assert client.patch(root_path, headers=OWNER, json={"parentCode": link}).status_code == 409
    response = client.patch(root_path, headers=OWNER, json={"description": "基础"})
    assert response.status_code == 200 and response.json()["description"] == "基础"
    rows = get(client, "knowledge-points", "/export").json()["items"]
    assert len(rows) == 4 and other_id in {row["id"] for row in rows}
    assert upload(client, "knowledge-points", rows, dryRun=False).json()["skipped"] == 4
    assert {row["action"] for row in audits(client, targetType="knowledge_point")["items"]} == {
        "knowledge_point.patch", "knowledge_point.import", "knowledge_point.export",
    }
