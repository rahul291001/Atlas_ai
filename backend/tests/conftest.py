from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session", autouse=True)
def _isolated_env(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    data = tmp_path_factory.mktemp("atlas-data")
    os.environ["ATLAS_DATA_DIR"] = str(data)
    os.environ["ATLAS_CREDS_DIR"] = str(data / "no-creds")
    os.environ["ATLAS_DATABASE_URL"] = f"sqlite:///{(data / 'test.db').as_posix()}"
    os.environ["ATLAS_WORKER_ENABLED"] = "false"
    os.environ["ATLAS_VOICE_WARMUP"] = "false"
    os.environ["ATLAS_OLLAMA_URL"] = "http://127.0.0.1:1"  # never touch a real model in tests
    os.environ["ATLAS_ADZUNA_APP_ID"] = ""
    os.environ["ATLAS_ADZUNA_APP_KEY"] = ""
    from atlas.config import get_settings

    get_settings.cache_clear()
    from atlas.services import notify

    notify.DESKTOP_ENABLED = False
    yield data


@pytest.fixture(scope="session")
def app(_isolated_env):
    from atlas.main import create_app

    return create_app(start_worker=False)


@pytest.fixture(scope="session")
def client(app) -> Iterator[TestClient]:
    with TestClient(app, headers={"x-atlas-client": "atlas-web"}) as c:
        yield c


@pytest.fixture()
def session(client):
    from atlas.db import session_factory

    s = session_factory()()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def settings(client):
    from atlas.config import get_settings

    return get_settings()


@pytest.fixture()
def fake_llm():
    """Install a scripted LLM provider; restore afterwards."""
    from atlas import llm
    from tests.fakes import FakeProvider

    p = FakeProvider()
    llm.set_provider(p)
    yield p
    llm.set_provider(None)
