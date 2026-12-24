"""
Sécurité et conformité RGPD.

Ce module existe parce que trois choses manquaient dans le kit d'origine et
qu'elles ne sont pas optionnelles quand l'agent parle à de vrais clients :

1. Les logs contenaient le numéro de téléphone complet et le texte des messages.
   Hébergés sur Railway ou ailleurs, ce sont des données personnelles chez un
   tiers, sans base légale ni durée de conservation. Ici on masque par défaut.
2. Rien ne limitait le nombre de messages par client : un seul importun pouvait
   faire exploser la facture Claude.
3. Rien ne plafonnait la dépense quotidienne globale.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import os
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

logger = logging.getLogger("agentkit")

# ── Masquage des données personnelles ────────────────────────────────────

# Mettre LOG_MESSAGE_CONTENT=true UNIQUEMENT en développement local.
LOGUER_CONTENU = os.getenv("LOG_MESSAGE_CONTENT", "false").strip().lower() == "true"

# Sel de hachage : sans lui, un numéro de téléphone se retrouve par force brute
# en quelques secondes (l'espace des numéros français fait 10^9, c'est trivial).
_SEL = os.getenv("PII_HASH_SALT", "").strip()
if not _SEL:
    # Sel de repli tiré au sort à chaque démarrage, plutôt qu'une constante
    # publiée avec le dépôt. Avec une constante connue, « masquer » un numéro
    # français ne coûtait rien à annuler : 10^9 possibilités se parcourent en
    # quelques secondes, et le masquage ne protégeait plus personne.
    # Contrepartie : l'empreinte d'un même numéro change d'un démarrage à
    # l'autre. C'est pourquoi PII_HASH_SALT doit être renseigné en ligne — la
    # revue de configuration le réclame au démarrage.
    _SEL = secrets.token_hex(16)


def masquer_telephone(telephone: str) -> str:
    """
    Transforme un numéro en identifiant stable et non réversible.

    On garde les 2 derniers chiffres : assez pour suivre une conversation dans
    les logs quand on débogue, pas assez pour réidentifier quelqu'un.

        33612345678  ->  tel_a3f9c1d2…78
    """
    if not telephone:
        return "tel_inconnu"
    empreinte = hashlib.sha256((_SEL + telephone).encode("utf-8")).hexdigest()[:8]
    return f"tel_{empreinte}…{telephone[-2:]}"


def masquer_identifiant(identifiant: str, par_bsuid: bool = False) -> str:
    """
    Masque un identifiant de conversation, numéro OU BSUID.

    Un BSUID est déjà opaque (il n'expose pas le numéro), mais il reste une
    donnée personnelle : il identifie une personne de façon stable. On le
    tronque donc au lieu de le journaliser en entier.
    """
    if not identifiant:
        return "client_inconnu"
    if par_bsuid or len(identifiant) > 20:
        return f"bsuid_{identifiant[-8:]}"
    return masquer_telephone(identifiant)


def masquer_contenu(texte: str, maximum: int = 60) -> str:
    """
    Le contenu d'un message client ne part pas dans les logs par défaut.

    On journalise seulement de quoi diagnostiquer : la longueur du message.
    """
    if not texte:
        return "<vide>"
    if not LOGUER_CONTENU:
        return f"<{len(texte)} caractères, contenu masqué>"
    texte = texte.replace("\n", " ")
    return texte if len(texte) <= maximum else texte[: maximum - 1] + "…"


# ── Liste blanche de test ────────────────────────────────────────────────

# Quand on branche l'agent sur un numéro DÉJÀ EN PRODUCTION, les vrais clients
# continuent d'écrire pendant les essais. Sans garde-fou, ils reçoivent les
# réponses d'un agent à moitié configuré.
#
# Renseignez TEST_ALLOWLIST pendant la phase de test : l'agent ne répond QU'À
# ces numéros et ignore poliment tout le reste. Laissez vide en production.
_brut = os.getenv("TEST_ALLOWLIST", "").strip()
LISTE_BLANCHE: set[str] = {
    n.strip().lstrip("+").replace(" ", "") for n in _brut.split(",") if n.strip()
}

if LISTE_BLANCHE:
    logger.warning(
        f"MODE TEST : l'agent ne répondra qu'à {len(LISTE_BLANCHE)} numéro(s) autorisé(s). "
        "Videz TEST_ALLOWLIST pour repasser en service normal."
    )


def autorise_a_repondre(identifiant: str) -> bool:
    """Vrai si l'agent a le droit de répondre à cet interlocuteur."""
    if not LISTE_BLANCHE:
        return True
    return identifiant.lstrip("+").replace(" ", "") in LISTE_BLANCHE


# ── Limitation de débit par client ───────────────────────────────────────


@dataclass
class LimiteurDebit:
    """
    Fenêtre glissante, en mémoire, par numéro de téléphone.

    En mémoire = remis à zéro au redéploiement et non partagé entre plusieurs
    instances. C'est assez pour un agent mono-instance (le cas de ce kit) et
    ça évite d'imposer Redis. Si vous passez à plusieurs répliques, il faut
    déplacer ce compteur en base.
    """

    max_messages: int = int(os.getenv("RATE_LIMIT_MESSAGES", "20") or "20")
    fenetre_secondes: int = int(os.getenv("RATE_LIMIT_FENETRE_S", "3600") or "3600")
    _historique: dict[str, deque] = field(default_factory=lambda: defaultdict(deque))

    def autoriser(self, telephone: str) -> tuple[bool, int]:
        """Retourne (autorisé, messages_restants)."""
        maintenant = time.monotonic()
        passages = self._historique[telephone]

        while passages and maintenant - passages[0] > self.fenetre_secondes:
            passages.popleft()

        if len(passages) >= self.max_messages:
            return False, 0

        passages.append(maintenant)
        return True, self.max_messages - len(passages)

    def purger(self) -> int:
        """Oublie les numéros inactifs. Sans ça le dictionnaire grossit sans fin."""
        maintenant = time.monotonic()
        morts = [
            tel
            for tel, passages in self._historique.items()
            if not passages or maintenant - passages[-1] > self.fenetre_secondes * 2
        ]
        for tel in morts:
            del self._historique[tel]
        return len(morts)


# ── Plafond de dépense ───────────────────────────────────────────────────

# Les tarifs vivent dans llm.py, qui couvre tous les fournisseurs. Un second
# tableau ici se serait désynchronisé du premier sans que rien ne le signale.


@dataclass
class CompteurDepense:
    """
    Estime la dépense de modèle du jour et coupe au-delà du plafond.

    C'est une estimation locale, pas la facturation réelle du fournisseur :
    elle sert de coupe-circuit, pas de comptabilité.

    Le cumul vit en mémoire pour que `depassement()` réponde sans aller en base
    à chaque message, mais il est **écrit en base après chaque dépense et relu
    au démarrage**. Sans cette persistance, le plafond n'était pas « par jour »
    mais « par période de fonctionnement » : chaque redéploiement — et il y en
    a un à chaque `git push` — le remettait à zéro. Un plafond qu'un
    redémarrage annule ne protège de rien.
    """

    plafond_journalier: float = float(os.getenv("PLAFOND_DEPENSE_JOUR", "5") or "5")
    _depense: float = 0.0
    _jour: str = ""

    @property
    def jour_courant(self) -> str:
        """La journée à laquelle le cumul se rapporte, au format AAAA-MM-JJ."""
        return time.strftime("%Y-%m-%d")

    def restaurer(self, jour: str, montant: float) -> None:
        """Repart du cumul lu en base. Ignoré si la ligne date d'hier."""
        if jour == self.jour_courant:
            self._jour = jour
            self._depense = float(montant)

    def _verifier_jour(self) -> None:
        aujourdhui = self.jour_courant
        if aujourdhui != self._jour:
            self._jour = aujourdhui
            self._depense = 0.0

    def enregistrer(self, modele: str, tokens_entree: int, tokens_sortie: int) -> float:
        self._verifier_jour()
        from agent.llm import tarif

        prix_e, prix_s = tarif(modele)
        cout = (tokens_entree / 1_000_000) * prix_e + (tokens_sortie / 1_000_000) * prix_s
        self._depense += cout
        return cout

    def enregistrer_duree(self, modele: str, secondes: float) -> float:
        self._verifier_jour()
        from agent.llm import tarif_minute

        cout = secondes / 60 * tarif_minute(modele)
        self._depense += cout
        return cout

    def depassement(self) -> bool:
        self._verifier_jour()
        if self.plafond_journalier <= 0:
            return False
        return self._depense >= self.plafond_journalier

    @property
    def depense_du_jour(self) -> float:
        self._verifier_jour()
        return round(self._depense, 4)


limiteur = LimiteurDebit()
depenses = CompteurDepense()


# ── Persistance du plafond ───────────────────────────────────────────────
#
# L'import de `memory` est fait DANS les fonctions, pas en tête de module :
# `memory` importe déjà `securite`, et l'inverse au niveau du module créerait
# un cycle d'imports qui casserait le démarrage.


async def restaurer_depense() -> float:
    """Relit le cumul du jour en base. À appeler une fois, au démarrage."""
    from agent.memory import lire_depense_jour

    jour = depenses.jour_courant
    montant = await lire_depense_jour(jour)
    depenses.restaurer(jour, montant)
    return montant


async def sauvegarder_depense() -> None:
    """
    Écrit le cumul du jour en base, après chaque dépense.

    Une écriture par message : négligeable à côté de l'appel au modèle qui
    vient de l'occasionner, et c'est ce qui fait tenir le plafond au
    redémarrage suivant. Un échec d'écriture ne doit jamais faire échouer la
    réponse au client — le pire cas est de reperdre le cumul du jour.
    """
    from agent.memory import ecrire_depense_jour

    try:
        await ecrire_depense_jour(depenses.jour_courant, depenses.depense_du_jour)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Cumul de dépense non sauvegardé : {e}")
