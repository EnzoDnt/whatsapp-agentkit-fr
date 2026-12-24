from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone


def _horloge(module, monkeypatch, instant: datetime) -> None:
    class Horloge(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(module, "datetime", Horloge)


def test_l_heure_annoncee_est_celle_de_paris(env_propre, monkeypatch):
    cerveau = sys.modules["agent.brain"]
    _horloge(cerveau, monkeypatch, datetime(2026, 7, 14, 22, 30, tzinfo=timezone.utc))
    assert "mercredi 15 juillet 2026, il est 00h30" in cerveau.horodatage()


def test_l_heure_annoncee_suit_le_fuseau_regle(env_propre, monkeypatch):
    monkeypatch.setenv("FUSEAU", "America/Montreal")
    cerveau = sys.modules["agent.brain"]
    _horloge(cerveau, monkeypatch, datetime(2026, 7, 14, 22, 30, tzinfo=timezone.utc))
    assert "mardi 14 juillet 2026, il est 18h30" in cerveau.horodatage()


def test_un_delai_de_72_h_n_en_vaut_pas_71(env_propre, monkeypatch):
    outils = sys.modules["agent.tools"]
    _horloge(outils, monkeypatch, datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc))
    assert outils.verifier_delai("ceremonie", "2026-12-04 09:30").startswith("REFUSÉ")
    assert outils.verifier_delai("ceremonie", "2026-12-04 10:00").startswith("ACCEPTÉ")


def test_une_consigne_commence_a_l_heure_saisie(connecte):
    from agent.environnement import fuseau

    maintenant = datetime.now(timezone.utc)
    saisie = (maintenant - timedelta(minutes=30)).astimezone(fuseau())
    connecte.post("/admin/consignes", json={
        "texte": "Promo", "debut": saisie.strftime("%Y-%m-%dT%H:%M")})
    consigne = connecte.get("/admin/consignes").json()["consignes"][0]
    assert consigne["statut"] == "active"
    assert datetime.fromisoformat(consigne["debut"]) == saisie.replace(second=0, microsecond=0)


def test_un_fuseau_invalide_est_signale_et_remplace(env_propre, monkeypatch):
    from agent.environnement import audit_configuration, fuseau

    monkeypatch.setenv("FUSEAU", "Paris")
    assert str(fuseau()) == "Europe/Paris"
    assert "FUSEAU" in [p["sujet"] for p in audit_configuration()]
