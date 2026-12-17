import discord

from render import api_error, balance_lines, build_view, parse_custom_id, role_changes


def test_build_view_buttons_and_link():
    view = build_view(
        [{"label": "Approve", "custom_id": "m:decide:abc:approve", "style": "success"},
         {"label": "Table", "url": "https://example.com/vtt"}],
        "https://marches.example/c/1",
    )
    kinds = [(b.label, b.custom_id, b.url, b.style) for b in view.children]
    assert kinds[0] == ("Approve", "m:decide:abc:approve", None, discord.ButtonStyle.success)
    assert kinds[1][2] == "https://example.com/vtt"
    assert kinds[2][0] == "Open in Marches"
    assert build_view([], None) is None
    assert build_view([], "javascript:alert(1)") is None


def test_parse_custom_id():
    assert parse_custom_id("m:decide:abc:reject") == ("decide", ["abc", "reject"])
    assert parse_custom_id("m:signup:xyz") == ("signup", ["xyz"])
    assert parse_custom_id("other:thing:1") is None
    assert parse_custom_id("m:x") is None


def test_api_error_messages():
    assert api_error(409, {"detail": "This adventure is full"}) == "This adventure is full"
    assert api_error(422, {"detail": [{"msg": "Field required"}]}) == "Field required"
    assert "problem" in api_error(502, None)


def test_role_changes_only_touch_managed_roles():
    add, remove = role_changes({1, 2, 99}, add=["1", "3"], remove=["2", "4"])
    assert add == {3} and remove == {2}  # 99 is not ours, 4 isn't held


def test_balance_lines_order():
    curs = [{"key": "xp", "name": "Experience"}, {"key": "gp", "name": "Gold"}]
    assert balance_lines({"gp": 1500, "xp": 300}, curs) == ["**XP**: 300", "**Gold**: 1,500"]


def test_role_diff():
    from render import role_diff

    assert role_diff({1, 2}, {2, 3}) == (["3"], ["1"])
    assert role_diff({1}, {1}) == ([], [])
