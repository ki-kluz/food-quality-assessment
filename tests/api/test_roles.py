import pytest
from support import scan, user, HISTORY


@pytest.mark.parametrize("role, content", [
    ("подсластитель", "сукралоза"),
    ("подсластитель", "сукралоза, стевиолгликозиды"),
    ("краситель", "e150d"),
    ("консервант", "e211"),
    ("эмульгатор", "лецитин"),
    ("стабилизатор", "пирофосфат натрия e450"),
])
def test_role_is_only_a_heading(client, uid, role, content):
    plain = scan(client, uid, f"вода, {content}, сахар")
    text = f"вода, {role} ({content}), сахар"
    wrapped = scan(client, uid, text)
    assert wrapped["full"] == text
    for key in ("score", "positives", "negatives", "unknown", "unknownShare"):
        assert wrapped[key] == plain[key]
    saved = client.get(f"{HISTORY}/{wrapped['id']}", headers=user(uid)).json()
    assert saved["full"] == text and saved["score"] == plain["score"]


def test_standalone_role(client, uid):
    result = scan(client, uid, "подсластитель")
    assert result["score"] == 94
    assert result["negatives"][0]["name"] == "подсластитель"
