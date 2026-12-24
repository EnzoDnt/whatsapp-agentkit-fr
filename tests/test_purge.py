from __future__ import annotations

import sys
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from tests.test_postgres import executer, memoire_pg, pytestmark as postgres_requis  # noqa: F401

VIEUX = datetime.now(timezone.utc) - timedelta(days=200)


async def _purger_puis_relire(m) -> dict:
    async with m.Session() as s:
        s.add_all([
            m.Escalade(identifiant="parti", motif="x", statut="repondue", cree_le=VIEUX),
            m.Escalade(identifiant="oublie", motif="x", statut="en_attente", cree_le=VIEUX),
            m.Escalade(identifiant="actif", motif="x", statut="repondue"),
            m.Demande(identifiant="parti", nom_client="A", details="x", statut="traitee", cree_le=VIEUX),
            m.Demande(identifiant="en_cours", nom_client="B", details="x", cree_le=VIEUX),
            m.Message(telephone="parti", role="user", contenu="x", cree_le=VIEUX),
            m.Message(telephone="actif", role="user", contenu="x"),
            *[m.Contact(identifiant=i, dernier_contact=VIEUX)
              for i in ("parti", "oublie", "en_cours", "actif")],
        ])
        await s.commit()
    await m.purger_donnees_expirees()
    async with m.Session() as s:
        return {
            table: set((await s.execute(select(table.identifiant))).scalars())
            for table in (m.Escalade, m.Demande, m.Contact)
        }


def _verifier(m, restants: dict) -> None:
    assert restants[m.Escalade] == {"oublie", "actif"}
    assert restants[m.Demande] == {"en_cours"}
    assert restants[m.Contact] == {"oublie", "en_cours", "actif"}


@pytest.mark.asyncio
async def test_la_purge_couvre_escalades_demandes_et_contacts(env_propre):
    m = sys.modules["agent.memory"]
    await m.initialiser_base()
    _verifier(m, await _purger_puis_relire(m))


@postgres_requis
def test_la_purge_couvre_les_memes_tables_sur_postgres(memoire_pg):  # noqa: F811
    _verifier(memoire_pg, executer(memoire_pg, lambda: _purger_puis_relire(memoire_pg)))


def test_la_purge_repasse_sans_redemarrage_meme_apres_un_echec(app, monkeypatch):
    from fastapi.testclient import TestClient

    principal = sys.modules["agent.main"]
    passages = []

    async def purge():
        passages.append(1)
        if len(passages) == 2:
            raise RuntimeError("base injoignable")
        return 0

    monkeypatch.setattr(principal, "purger_donnees_expirees", purge)
    monkeypatch.setattr(principal, "INTERVALLE_ENTRETIEN_S", 0.02)
    with TestClient(app):
        limite = time.monotonic() + 5
        while len(passages) < 3 and time.monotonic() < limite:
            time.sleep(0.02)
    assert len(passages) >= 3
