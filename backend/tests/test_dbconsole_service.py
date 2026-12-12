"""Redis 连接串特殊字符转义。"""

from app.config.db_url import build_redis_url


def test_redis_url_escapes_special_chars() -> None:
    url = build_redis_url(username="", password="p@ss!中文", host="redis", port=6379, db=1)
    assert "%40" in url and "%21" in url
    assert "p@ss!" not in url
