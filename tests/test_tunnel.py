from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
import pytest

from bot.config import load_settings
from bot.main import main
from bot.panel.server import start_panel
from bot.panel.tunnel import ADDRESS, Tunnel


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123456:test")
    monkeypatch.setenv("ADMIN_IDS", "77")
    monkeypatch.setenv("TELEGRAM_PROXY", "")
    monkeypatch.setenv("IT_COURSES_TUNNEL", "1")
    monkeypatch.setenv("PANEL_URL", "")
    monkeypatch.setenv("DATABASE_PATH", "demo.sqlite3")
    monkeypatch.setenv("UPLOADS_DIR", "uploads")
    return load_settings(tmp_path)


@pytest.mark.asyncio
async def test_public_server_with_no_credentials(sessions, settings):
    server = await start_panel(sessions, settings, AsyncMock(), temporary=True)
    host, port = server.addresses[0]
    try:
        async with httpx.AsyncClient(base_url=f"http://{host}:{port}", trust_env=False) as client:
            response = await client.get("/health")
            assert response.json() == {"instance": server.config.app.state.instance}
            assert (await client.get("/student")).status_code == 200
            assert (await client.get("/api/student/state")).status_code == 403
            assert (await client.get("/api/state")).status_code == 403
    finally:
        await server.cleanup()


@pytest.mark.asyncio
async def test_tunnel_checks_instance_and_stops(settings, monkeypatch):
    url = "https://quiet-river-example.trycloudflare.com"
    assert ADDRESS.search(url + ".example.org") is None
    process = Mock(stdout=iter([f"| {url}    |\n"]))
    process.poll.return_value = None
    session = AsyncMock()
    session.get.side_effect = [httpx.Response(200, json={"instance": "wrong"}),
                               httpx.Response(200, json={"instance": "ours"})]
    client = AsyncMock()
    client.__aenter__.return_value = session
    monkeypatch.setattr("bot.panel.tunnel.executable", lambda: "cloudflared")
    monkeypatch.setattr("bot.panel.tunnel.httpx.AsyncClient", Mock(return_value=client))
    start = Mock(return_value=process)
    monkeypatch.setattr("bot.panel.tunnel.subprocess.Popen", start)
    tunnel = Tunnel()
    settings.panel_url = await tunnel.open(48201, "ours")
    assert settings.panel_url == url and session.get.await_count == 2
    assert start.call_args.args[0][-1] == "http://127.0.0.1:48201"
    assert "BOT_TOKEN" not in start.call_args.kwargs["env"]
    tunnel.close()
    process.terminate.assert_called_once()
    process.poll.return_value = 1
    await tunnel.watch(settings)
    assert settings.panel_url == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("connected", [True, False])
async def test_chat_survives_tunnel_failure(settings, connected):
    url = "https://example.trycloudflare.com"
    panel = SimpleNamespace(addresses=[("127.0.0.1", 45678)], cleanup=AsyncMock(),
                            config=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(instance="ours"))))
    tunnel = Mock(open=AsyncMock(return_value=url), watch=AsyncMock())
    if not connected:
        tunnel.open.side_effect = TimeoutError()

    async def polling(*args, **kwargs):
        assert settings.panel_url == (url if connected else "")

    with (patch("bot.main.connect", AsyncMock()), patch("bot.main.Tunnel", return_value=tunnel),
          patch("bot.main.start_panel", AsyncMock(return_value=panel)),
          patch("bot.main.Dispatcher.start_polling", AsyncMock(side_effect=polling)) as poll):
        await main(settings)
    poll.assert_awaited_once()
    panel.cleanup.assert_awaited_once()
    assert tunnel.close.called and not settings.panel_url
