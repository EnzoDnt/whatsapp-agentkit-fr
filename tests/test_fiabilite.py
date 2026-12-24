from __future__ import annotations

import sys

import pytest

from tests.test_integration import payload_meta, poster
from tests.test_medias import payload_media

CLIENT = "33600000000"


def _messages(connecte) -> list[dict]:
    return connecte.get(f"/admin/conversations/{CLIENT}").json()["messages"]


@pytest.fixture()
def telechargement(env_propre, monkeypatch):
    import agent.medias as medias

    async def faux(media_id, url_webhook=""):
        return b"octets-de-la-photo", "image/jpeg"

    monkeypatch.setattr(medias, "telecharger", faux)
    return medias


def test_au_dela_de_la_limite_de_debit_le_message_reste_visible(
    connecte, cerveau_simule, monkeypatch
):
    monkeypatch.setattr(sys.modules["agent.main"].limiteur, "max_messages", 1)
    poster(connecte, payload_meta("un", mid="wamid.1"))
    assert poster(connecte, payload_meta("deux", mid="wamid.2")).json()["empiles"] == 0
    assert [m["contenu"] for m in _messages(connecte) if m["auteur"] == "client"] == ["un", "deux"]


def test_un_traitement_qui_plante_garde_le_message_et_previent_l_equipe(connecte, monkeypatch):
    async def plante(message, historique, telephone=""):
        raise RuntimeError("panne")

    monkeypatch.setattr(sys.modules["agent.main"], "generer_reponse", plante)
    poster(connecte, payload_meta("Bonjour"))
    assert [m["contenu"] for m in _messages(connecte)] == ["Bonjour"]
    assert len(connecte.get("/admin/escalades").json()["escalades"]) == 1


def test_une_base_en_panne_fait_renvoyer_le_message_par_meta(
    connecte, cerveau_simule, monkeypatch
):
    async def en_panne(*a, **k):
        raise RuntimeError("base injoignable")

    with monkeypatch.context() as m:
        m.setattr(sys.modules["agent.main"], "marquer_evenement_traite", en_panne)
        assert poster(connecte, payload_meta("Bonjour", mid="wamid.X")).status_code == 503
    assert poster(connecte, payload_meta("Bonjour", mid="wamid.X")).json()["empiles"] == 1


def test_une_photo_recue_pendant_une_reprise_humaine_est_consultable(connecte, telechargement):
    connecte.post(f"/admin/conversations/{CLIENT}/pause", json={"en_pause": True})
    poster(connecte, payload_media("image", mime="image/jpeg", legende="le document fuit"))

    (message,) = _messages(connecte)
    assert message["contenu"] == "[image reçue] le document fuit"
    assert message["media"]["genre"] == "image"
    assert connecte.get(message["media"]["url"]).content == b"octets-de-la-photo"


def test_un_fichier_que_l_agent_ne_lit_pas_reste_consultable(connecte, telechargement):
    telechargement.enregistrer_routage({"video": "escalade"})
    poster(connecte, payload_media("video", mime="video/mp4"))
    (message,) = _messages(connecte)
    assert message["media"]["genre"] == "video"


@pytest.mark.asyncio
async def test_l_historique_ecarte_les_messages_vides_et_ceux_a_venir(env_propre):
    memoire = sys.modules["agent.memory"]
    await memoire.initialiser_base()
    ids = []
    for role, contenu in (("user", "A"), ("user", ""), ("user", "B"), ("assistant", "réponse A")):
        m = memoire.Message(telephone=CLIENT, role=role, contenu=contenu)
        await memoire.marquer_evenement_traite("", m)
        ids.append(m.id)

    pour_a = await memoire.obtenir_historique(CLIENT, ids[0])
    pour_b = await memoire.obtenir_historique(CLIENT, ids[2])
    assert [m["content"] for m in pour_a] == ["réponse A"]
    assert [m["content"] for m in pour_b] == ["A", "réponse A"]
