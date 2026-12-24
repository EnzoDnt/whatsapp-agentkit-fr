from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace

import pytest


class ErreurAPI(Exception):
    status_code = 400


class Completions:
    def __init__(self, arret="stop", refuse_effort=False):
        self.appels: list[dict] = []
        self.arret = arret
        self.refuse_effort = refuse_effort
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kw):
        self.appels.append(kw)
        if self.refuse_effort and "reasoning_effort" in kw:
            raise ErreurAPI("Unsupported parameter: reasoning_effort")
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=100),
            choices=[SimpleNamespace(
                finish_reason=self.arret, message=SimpleNamespace(content="Total : 480 EUR"))],
        )


@pytest.fixture()
def medias(env_propre):
    import agent.medias as module

    return importlib.reload(module)


async def _lire(medias, monkeypatch, client, mime="image/jpeg"):
    monkeypatch.setattr(medias, "_client_openai", lambda f: client)
    return await medias._vision(b"octets", mime, "Décris.", "openai", "gpt-5.6-terra")


@pytest.mark.asyncio
async def test_une_photo_part_chez_openai_avec_les_bons_parametres(medias, monkeypatch):
    client = Completions()
    assert await _lire(medias, monkeypatch, client) == "Total : 480 EUR"
    appel = client.appels[0]
    assert "max_tokens" not in appel
    assert appel["max_completion_tokens"] == 8000 and appel["reasoning_effort"] == "low"
    assert appel["messages"][0]["content"][0]["type"] == "image_url"


@pytest.mark.asyncio
async def test_un_pdf_scanne_part_chez_openai_comme_fichier(medias, monkeypatch):
    client = Completions()
    await _lire(medias, monkeypatch, client, "application/pdf")
    piece = client.appels[0]["messages"][0]["content"][0]
    assert piece["type"] == "file"
    assert piece["file"]["file_data"].startswith("data:application/pdf;base64,")


@pytest.mark.asyncio
async def test_un_modele_sans_reglage_d_effort_lit_quand_meme_la_photo(medias, monkeypatch):
    client = Completions(refuse_effort=True)
    assert await _lire(medias, monkeypatch, client) == "Total : 480 EUR"
    assert "reasoning_effort" not in client.appels[1]


@pytest.mark.asyncio
async def test_une_lecture_coupee_n_est_pas_presentee_comme_complete(medias, monkeypatch):
    with pytest.raises(medias.MediaIndisponible, match="coupée"):
        await _lire(medias, monkeypatch, Completions(arret="length"))


@pytest.mark.asyncio
async def test_un_vocal_facture_a_la_minute_compte_dans_le_plafond(medias):
    depenses = sys.modules["agent.securite"].depenses
    avant = depenses._depense
    await medias._compter(
        SimpleNamespace(usage=SimpleNamespace(type="duration", seconds=120.0)), "gpt-transcribe")
    assert depenses._depense - avant == pytest.approx(0.009)


@pytest.mark.asyncio
async def test_une_video_compte_dans_le_plafond(medias, monkeypatch):
    import httpx

    corps = {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "Une fuite."}]}}],
        "usageMetadata": {
            "promptTokenCount": 10_000, "candidatesTokenCount": 100, "thoughtsTokenCount": 900},
    }
    transport = httpx.MockTransport(lambda requete: httpx.Response(200, json=corps))
    vrai = httpx.AsyncClient
    monkeypatch.setattr(medias.httpx, "AsyncClient", lambda **k: vrai(transport=transport))
    monkeypatch.setenv("GOOGLE_API_KEY", "goog-test")

    depenses = sys.modules["agent.securite"].depenses
    avant = depenses._depense
    assert await medias._video(b"octets", "video/mp4", "Décris.", "") == "Une fuite."
    assert depenses._depense - avant == pytest.approx(0.0225)


@pytest.mark.asyncio
async def test_gemini_recoit_un_effort_qu_il_accepte(env_propre, monkeypatch):
    llm = sys.modules["agent.llm"]
    monkeypatch.setenv("GOOGLE_API_KEY", "goog-test")
    appels: list[dict] = []

    async def create(**kw):
        appels.append(kw)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(content="ok", tool_calls=None))])

    c = llm.obtenir_client("google")
    c.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    await c.converser("sys", [], "salut", [], None)
    assert appels[0]["model"] == "gemini-3.8-flash"
    assert appels[0]["reasoning_effort"] == "low"
