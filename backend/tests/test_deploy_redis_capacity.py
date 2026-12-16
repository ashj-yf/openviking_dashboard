from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_compose_redis_sets_maxmemory_and_noeviction() -> None:
    text = (ROOT / "deploy/docker-compose.yml").read_text(encoding="utf-8")
    assert '"--maxmemory"' in text
    assert '"${REDIS_MAXMEMORY:-512mb}"' in text
    assert '"--maxmemory-policy", "noeviction"' in text
    assert '"--appendonly", "yes"' in text
    assert "allkeys-" not in text.split("services:", 1)[1].split("openviking:", 1)[0]


def test_env_template_documents_redis_capacity() -> None:
    text = (ROOT / "deploy/.env.production.example").read_text(encoding="utf-8")
    assert "REDIS_MAXMEMORY=512mb" in text
    assert "used_memory" in text and "maxmemory" in text
    assert "75%" in text and "85%" in text
    assert "evicted_keys" in text
