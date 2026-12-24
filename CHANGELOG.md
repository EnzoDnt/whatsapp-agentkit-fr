# Journal des versions

Toutes les évolutions notables d'AgentKit FR.

Le format suit [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), et les
numéros de version suivent le [versionnage sémantique](https://semver.org/lang/fr/).

Ce dépôt est cloné par des personnes qui l'installeront des mois après sa
publication. Ce fichier existe pour qu'elles sachent ce qu'elles récupèrent, et
pour qu'une mise à jour ne soit jamais une découverte.

## [Non publié]

### Sécurité

- **`pypdf` relevé à `>=7.2.0,<8.0.0`** dans `requirements.txt` pour corriger
  `GHSA-vxwm-8m4v-3m2w` (`CVE-2026-150312`), une consommation mémoire excessive
  lors de la lecture d'entrées CMap dans un PDF forgé. Le plancher Python 3.10
  du dépôt reste inchangé.

### Modifié

- **Tarifs relevés le 24 décembre 2026** sur les pages officielles d'Anthropic,
  d'OpenAI et de Google. Claude Sonnet 5 était compté 50 % trop cher, Gemini
  quatre fois trop bas par rapport à son prix du 1er janvier 2027.
- **Un modèle absent du tableau est compté au tarif le plus haut**, avec un
  avertissement dans les journaux. Si vous utilisez un modèle OpenRouter non
  listé, le plafond coupera plus tôt : ajustez `PLAFOND_DEPENSE_JOUR` ou ajoutez
  son tarif dans `agent/llm.py`.
- **Google passe à `gemini-3.8-flash`**, vers lequel `gemini-3.7-flash` était
  déjà redirigé. Les modèles par défaut d'Anthropic et d'OpenAI ne changent pas.
- **Photos et PDF scannés avec OpenAI** : la demande suit la documentation
  actuelle (`max_completion_tokens`, PDF envoyé comme fichier), l'ancienne forme
  n'étant plus acceptée par ces modèles. Quel que soit le fournisseur, une
  lecture coupée avant la fin part chez un humain au lieu de passer pour complète.
- **Vocaux transcrits par OpenAI et vidéos** : enfin comptés dans
  `PLAFOND_DEPENSE_JOUR`.
- **`config/medias.yaml` n'impose plus Claude Opus 5** pour les images : elles
  suivent le fournisseur principal, sauf choix fait dans la console.

### Ajouté

- **Mention de non-affiliation à Meta** en pied de chaque page `/legal`. Les
  règles de marque de WhatsApp interdisent de laisser croire à un partenariat
  ou à une approbation, et ces pages parlent de WhatsApp à chaque section, sur
  un domaine que Meta examine.
- **`FUSEAU`** (Europe/Paris par défaut) : l'heure annoncée au client, les délais
  minimum et les dates des consignes suivent l'heure de l'entreprise. En ligne,
  l'agent vivait en UTC : 1 h de retard en hiver, 2 h en été. **Hors de l'heure
  de Paris, réglez cette variable.** Les consignes datées déjà enregistrées
  gardent leur ancien décalage : ressaisissez-les si l'heure compte.
- **`verifier_delai` refuse un type de prestation inconnu** et donne au modèle la
  liste des clés valides. Une clé mal écrite supprimait le délai minimum.
- **`python -m agent.juridique --site`** et la rubrique « À mettre sur votre
  site » de la console : les textes que l'entreprise place sur son propre site
  (liens vers les documents, mention de non-affiliation, libellé de
  consentement), tirés de la même configuration que les documents.
- **`traitement.formulaire_whatsapp`** : quand un formulaire du site recueille
  le numéro et que l'entreprise écrit la première, la politique de
  confidentialité décrit ce consentement, et `--verifier` exige
  `entreprise.site_web`. L'assistant d'installation pose la question
  (`AGENTS.md`, Q5 bis).

### Corrigé

- **Plus aucun message de client perdu.** Il est enregistré dès sa réception,
  avant l'appel au modèle : une panne d'envoi, une erreur ou la limite de débit
  ne l'effacent plus. Quand la réponse n'est pas partie, une escalade
  « À valider » la propose à l'équipe.
- **Fichiers reçus pendant une reprise humaine** : photos, vocaux et PDF sont
  gardés et consultables dans la console, comme ceux que l'agent ne sait pas
  convertir. Ils apparaissaient comme une bulle vide.
- **Un message vide déjà en base ne bloque plus l'agent** à la reprise de la
  conversation : il n'est plus transmis au modèle.

## [1.0.0] — 2026-08-28

Première version stable. L'agent tourne en production chez un premier client
depuis le 22 août 2026.

### Ce que fait l'agent

- Répond aux messages WhatsApp via la **Cloud API de Meta**, webhook signé en
  HMAC-SHA256, déduplication des événements rejoués (Meta réessaie 7 fois).
- Réponse HTTP immédiate puis traitement en tâche de fond : le fournisseur
  attend un `2xx` en 5 secondes, un appel au modèle prend plus longtemps.
- **Quatre outils réellement exécutés** — recherche dans les documents du
  métier, vérification de délai en code, enregistrement d'une demande,
  transfert à un humain.
- **Réception des fichiers** : notes vocales transcrites, photos et vidéos
  analysées, PDF extraits — avec OCR par le modèle de vision quand le PDF est
  un scan. Fournisseur et modèle réglables par type de fichier.
- **Escalade vers un humain** quand l'agent ne sait pas, quand la conversion
  d'un fichier échoue, ou quand aucun fournisseur n'est configuré pour ce type.
- **Multi-fournisseurs de modèle** : Anthropic et tous les compatibles OpenAI,
  Gemini et OpenRouter compris.

### Console d'administration

- Comptes nommés, mot de passe haché en scrypt, session signée, limitation des
  tentatives de connexion, récupération d'accès en ligne de commande.
- Conversations qui se rafraîchissent seules, fichiers reçus écoutables et
  visibles sur place avec leur transcription.
- Édition du prompt, des documents métier, des consignes ponctuelles et des
  messages types sans toucher au code.
- Reprise de la main sur une conversation : l'agent se tait, l'humain répond.

### Conformité

- **Six documents juridiques** générés depuis la configuration de l'entreprise :
  politique de confidentialité, CGU, mentions légales, suppression des données,
  transparence IA, annexe de sous-traitance. Servis par l'agent lui-même.
- Information de l'utilisateur qu'il parle à une IA (**AI Act, article 50**).
- Purge automatique de l'historique selon la durée de conservation choisie,
  téléphone masqué dans les journaux, contenu des messages jamais journalisé
  par défaut.

### Garde-fous

- **Plafond de dépense journalier**, persistant en base : il survit aux
  redéploiements.
- Limitation de débit par numéro, liste blanche pour la phase de test,
  plafond de tours d'outils.
- Revue de configuration au démarrage : ce qui manque ou ce qui est dangereux
  est dit explicitement dans les journaux et dans la console.

### Mise en ligne

- `Dockerfile` et `docker-compose.yaml` prêts pour Railway, Coolify ou un VPS.
- PostgreSQL en production, SQLite en local, migration de schéma automatique.
- L'agent n'annonce pas sa pile technique dans ses en-têtes HTTP.

### Vérification

326 tests, dont un parcours complet du webhook jusqu'à l'écran de la console,
une campagne adversariale, et une suite exécutée contre un vrai PostgreSQL.
