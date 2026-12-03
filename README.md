# Smart Healthcare : plateforme d'hôpital connecté et de suivi à domicile

Projet de Service Oriented Computing (3e année ING GINF, 2026-2027).

La plateforme relie **4 microservices**, chacun avec un protocole différent, orchestrés par un
processus métier d'urgence et exposés via une **API Gateway** unique et un **client web**.

## Architecture

```
                        ┌──────────────────────┐
  Navigateur ─────────► │ Client web (nginx)   │ :3000
                        └──────────┬───────────┘
                                   │ /api, /auth
                        ┌──────────▼───────────┐
                        │ API Gateway (FastAPI)│ :8080   JWT, rôles, WS-Security,
                        └──┬──────┬──────┬───┬─┘         pont REST→gRPC, X-Request-ID
             REST/JSON     │ SOAP │ GraphQL  │ gRPC
   ┌───────────────────────▼┐ ┌───▼──────────┐ ┌───▼────────────────┐ ┌──────────────────┐
   │ rest-portail      :8001│ │ soap-cnam    │ │ graphql-dashboard  │ │ grpc-telemetrie  │
   │ Portail patient & RDV  │ │ :8002 DPI &  │ │ :8003 Tableau de   │ │ :50051 Télémétrie│
   │ (FastAPI)              │ │ CNAM (Spyne) │ │ bord (Strawberry)  │ │ & alertes (grpcio)│
   └───────────▲────────────┘ └──────▲───────┘ └─────────▲──────────┘ └──▲───────────┬────┘
               │                     │                   │   gRPC        │ flux      │ flux
               │      ┌──────────────┴───────────────────┴──┐   (constantes)  mesures │ alertes
               └──────┤ orchestrateur :8004                 │◄─────────────────────────┘
                      │ workflow d'urgence                  │          ▲
                      └─────────────────────────────────────┘   capteur-virtuel (script IoT)
```

| Service | Protocole | Rôle | Contrat |
|---|---|---|---|
| `rest-portail` | REST | Profil patient, médecin de famille et orientations, consentements, créneaux, rendez-vous (CRUD), ordonnances, urgences | OpenAPI (`/docs`) |
| `soap-cnam` | SOAP | Droits CNAM, feuilles de soins certifiées, historique, comparaison des garanties | WSDL (`/dpi?wsdl`) |
| `graphql-dashboard` | GraphQL | Dossier patient sur mesure, filtres, agrégations, fiches d'urgence | SDL (`docs/schema.graphql`) |
| `grpc-telemetrie` | gRPC | Streaming des capteurs IoT, détection et diffusion des alertes | `proto/telemetrie.proto` |
| `orchestrateur` | (client des 4) | Workflow d'urgence | OpenAPI |
| `gateway` | HTTP | Point d'entrée unique | OpenAPI (`/docs`) |
| `web-client` | HTML/JS | Interface patients, médecins, administrateurs | |

## Le workflow d'urgence (orchestration)

1. **gRPC** : le capteur virtuel envoie une valeur critique ; `grpc-telemetrie` lève une alerte
   et la pousse en direct à l'orchestrateur (server streaming `AbonnerAlertes`).
2. **Régulation SAMU 190 (simulée)** : un médecin régulateur valide la demande. La validation est
   automatique et tracée (heure, régulateur, décision) ; aucune centrale réelle n'est contactée.
3. **REST** : `POST /urgences` part ensuite, sans attendre la CNAM : demande d'ambulance transmise au
   SAMU 190 (tachycardie, bradycardie, détresse respiratoire, chute) ou consultation urgente (autres cas).
   Une consultation urgente n'est jamais fixée au lendemain : sans créneau « urgences » libre dans les
   4 heures, la régulation oriente le patient vers les urgences le jour même.
4. **SOAP** : l'orchestrateur consulte le dossier certifié (`consulterHistorique`) et les droits
   (`verifierDroitsCNAM`) avec WS-Security. `lieAPCI` vaut vrai seulement si l'APCI du patient
   est liée au type d'alerte (tachycardie et insuffisance cardiaque, par exemple).
5. **GraphQL** : la mutation `creerFicheUrgence` affiche la fiche consolidée sur le tableau de bord.

Règle métier : **la vie du patient d'abord**. Si la CNAM refuse ou est injoignable,
l'intervention a quand même lieu et la fiche indique « prise en charge à régulariser ».
Le médecin des urgences assure une garde : un créneau par heure, 24 h sur 24 (heure de Tunis,
`TZ=Africa/Tunis`). Une seule intervention ouverte par patient, jusqu'à la clôture de sa fiche par le médecin
(au plus 30 min, variable `DUREE_INTERVENTION_S`) : les alertes
suivantes du capteur y sont rattachées, sauf si une consultation doit devenir une ambulance.
Chaque étape est tracée (statut, durée) et consultable dans `GET /workflows`.

## Choix techniques

- **Python 3.10 partout** : un seul langage, plus simple à maintenir et à expliquer.
  (Spyne, la librairie SOAP, ne fonctionne pas avec Python 3.12+.)
- **FastAPI** (REST, orchestrateur, gateway) : validation par Pydantic, OpenAPI générée automatiquement.
- **Spyne** (serveur SOAP, approche *code first* : le WSDL est généré) et **Zeep** (client SOAP).
- **Strawberry** (GraphQL) : les classes Python typées produisent le schéma SDL.
- **grpcio** : un contrat unique `proto/telemetrie.proto` ; chaque service génère son code
  avec `scripts/generer_grpc.py`.
- **Données en mémoire** (une « base » par service) : choix de prototype ; seul le fichier
  `data.py` de chaque service changerait pour une vraie base.
- **Sécurité** : JWT et contrôle d'accès par rôle dans la gateway (PATIENT, MEDECIN, ADMIN) ;
  WS-Security (UsernameToken) pour SOAP, ajouté par la gateway pour ne jamais exposer le mot
  de passe au navigateur ; feuilles de soins signées en HMAC-SHA256 ;
  mots de passe hachés en bcrypt, secrets dans `.env`, limite des essais de connexion.
- **Docker** : une image par service (utilisateur non root, couche des dépendances en cache),
  `docker-compose` avec vérifications de santé et ordre de démarrage.

## Lancer la plateforme

Une seule fois : copier `.env.example` en `.env` (non versionné) et remplir `JWT_SECRET`,
`SOAP_PASSWORD` et `CNAM_SECRET`. Sans eux, les services refusent de démarrer.

```bash
docker compose up --build
```

- Client web : http://localhost:3000
- Gateway (Swagger) : http://localhost:8080/docs · état des services : http://localhost:8080/health
- Les microservices (8001-8004, 50051) ne sont **pas publiés** : on passe forcément par la gateway.
  Pour le développement seulement (Swagger de chaque service, WSDL, GraphiQL) :
  `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build`

Comptes de démonstration : `medecin` / `medecin123`, `admin` / `admin123`,
`P001` / `patient123` (patient : accès au portail uniquement).

> Si `docker compose up` échoue avec « ports are not available … 8080 », un autre programme
> utilise déjà ce port (par exemple l'écouteur HTTP d'Oracle Database, `TNSLSNR`). Arrêter ce
> programme, ou mettre `GATEWAY_PORT=8081` dans `.env` (e2e : `GATEWAY_URL=http://localhost:8081`).

### Routes de la gateway

| Route | Rôles | Vers |
|---|---|---|
| `POST /auth/login` | tous | renvoie un JWT (HS256, 2 h) contenant le rôle |
| `GET /health` | tous | état de la gateway et des 5 services |
| `/api/rest/...` | PATIENT (ses données seulement ; ne peut ni annuler ni déplacer un RDV d'urgence), MEDECIN, ADMIN (gestion des médecins, lecture des créneaux) | rest-portail |
| `POST /api/soap` · `GET /api/soap?wsdl` | MEDECIN | soap-cnam (WS-Security ajouté) |
| `POST /api/graphql` | MEDECIN | graphql-dashboard |
| `/api/orchestrateur/...` | MEDECIN | orchestrateur |
| `GET /api/telemetrie/{patient}/mesures`, `/{patient}/alertes`, `/alertes` | MEDECIN | grpc-telemetrie (pont REST → gRPC) |
| `GET /api/admin/statistiques` | ADMIN | des nombres seulement, aucun nom (agrégés par la gateway) |
| `GET /api/admin/journal` | ADMIN | journal d'accès (filtres `patient_id`, `identifiant`, `limite`), lecture seule |

**Journal d'accès** : chaque requête vers des données de santé (réussie ou refusée) est ajoutée à un fichier
JSON Lines du volume Docker `journal-acces` : date, identifiant, rôle, méthode, chemin, patients, code,
X-Request-ID. Jamais de corps, de paramètre, de jeton ni de mot de passe. Si le journal ne peut pas être
écrit, la gateway répond 503 sans donner les données. La consultation du journal est elle-même
journalisée. Au-delà de 5 Mo, le fichier est archivé (`acces-AAAAMMJJ.jsonl`) et reste lisible par l'admin.
(`docker compose down -v` efface le volume.)

Codes d'erreur : 400 chemin invalide (`..`), 401 sans jeton ou jeton invalide, 403 rôle non autorisé,
429 après 5 échecs de connexion en 5 minutes pour un identifiant (bloqué 5 minutes), 503 service arrêté.

Le capteur virtuel déclenche automatiquement une tachycardie de P001 (30 s), une chute de
P003 (60 s) et une détresse respiratoire de P005 (90 s, droits CNAM expirés). On peut aussi
simuler une alerte depuis l'onglet « Workflow d'urgence » : une simulation n'a aucun effet réel (ni
ambulance, ni créneau, ni historique de soins, ni statistiques).

## Lancer un service seul (développement)

```bash
cd services/rest-portail
python -m venv venv && venv\Scripts\activate      # Linux/Mac : source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001
```

Les services qui parlent gRPC (`grpc-telemetrie`, `graphql-dashboard`, `orchestrateur`, `gateway`)
ont besoin du code généré avant leur premier lancement. Depuis la racine, venv du service activé :
`python scripts/generer_grpc.py services/grpc-telemetrie/app/generated` (adapter le dossier).
Le dossier `generated/` n'est pas versionné : les Dockerfiles le génèrent aussi.

`gateway`, `orchestrateur` et `soap-cnam` lisent leurs secrets dans l'environnement : les définir avant
(PowerShell : `$env:SOAP_PASSWORD = "..."`, etc.).

| Service | Commande (depuis son dossier) |
|---|---|
| rest-portail | `uvicorn app.main:app --reload --port 8001` |
| soap-cnam | `python -m app.main` |
| grpc-telemetrie | `python -m app.server` puis `python capteur_virtuel.py` |
| graphql-dashboard | `uvicorn app.main:app --reload --port 8003` |
| orchestrateur | `uvicorn app.main:app --reload --port 8004` |
| gateway | `uvicorn app.main:app --reload --port 8080` |

Si le fichier `.proto` change : relancer `python scripts/generer_grpc.py <service>/app/generated` pour chacun de ces services.

## Tests

- Tests unitaires de chaque service : `pytest -v` dans son dossier (224 tests au total :
  REST 39, SOAP 49, gRPC 8, GraphQL 15, orchestrateur 34, gateway 79). Chaque service est testé seul :
  les services qu'il appelle sont remplacés par des faux (sauf SOAP et gRPC, qui lancent leur vrai serveur).
- Test de bout en bout (plateforme lancée) : `pip install -r tests/requirements.txt` puis
  `pytest tests/test_e2e.py -v` (21 tests : santé, REST, SOAP via gateway, télémétrie,
  contrôle d'accès, workflow complet, alerte réelle du capteur).

## Documentation technique (`docs/`)

| Fichier | Contenu |
|---|---|
| `openapi-rest-portail.json` | OpenAPI du service REST |
| `openapi-gateway.json`, `openapi-orchestrateur.json` | OpenAPI de la gateway et de l'orchestrateur |
| `dpi-cnam.wsdl` | WSDL du service SOAP |
| `schema.graphql` | SDL du service GraphQL |
| `telemetrie.proto` | Contrat gRPC |

Les tarifs, taux et codes CNAM sont fictifs et simplifiés, inspirés de la nomenclature tunisienne
(source : CLEISS, 2025) : consultations 70 %, actes 80 %, radiologie et biologie 75 % ; médicaments
vitaux 100 %, essentiels 85 %, intermédiaires 40 % ; plafond annuel des filières privée et remboursement
de 450 DT + 225 DT par personne à charge (au plus 1 350 DT), pas de plafond en filière publique
(simplification) ; APCI à 100 % hors plafond pour les seuls soins liés à l'affection ; dépassements
d'honoraires jamais remboursés ; accord préalable (simulé) pour la chirurgie à partir de K 50.

## Parcours patient et données personnelles

- **Médecin de famille** (Dr. Nadia Belhaj, M05, médecine générale) déclaré pour chaque patient. En
  **filière privée** (parcours coordonné : P002, P004), prendre rendez-vous chez un spécialiste exige une
  orientation du médecin de famille datant de moins de 90 jours (`POST /orientations`) ; accès direct :
  médecine générale, urgences, gynécologie, ophtalmologie, pédiatrie, dentaire.
- **Dossier** : adresse complète, gouvernorat, personne à prévenir (transmise avec la demande
  d'ambulance), allergies et groupe sanguin (GraphQL).
- **Consentement** (loi 2004-63, art. 27 et 62 ; décret 2022-318) : télésurveillance et partage du
  dossier, accordés ou retirés par le patient ; chaque décision est datée et gardée (`/patients/{id}/consentements`).
- **Information et droit d'accès** (art. 31 et 32) : notice dans l'onglet « Mes droits et consentements »,
  copie des données en JSON (`/patients/{id}/export`).
