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
| `rest-portail` | REST | Profil patient, créneaux, rendez-vous (CRUD), ordonnances, urgences | OpenAPI (`/docs`) |
| `soap-cnam` | SOAP | Droits CNAM, feuilles de soins certifiées, historique, comparaison des garanties | WSDL (`/dpi?wsdl`) |
| `graphql-dashboard` | GraphQL | Dossier patient sur mesure, filtres, agrégations, fiches d'urgence | SDL (`docs/schema.graphql`) |
| `grpc-telemetrie` | gRPC | Streaming des capteurs IoT, détection et diffusion des alertes | `proto/telemetrie.proto` |
| `orchestrateur` | (client des 4) | Workflow d'urgence | OpenAPI |
| `gateway` | HTTP | Point d'entrée unique | OpenAPI (`/docs`) |
| `web-client` | HTML/JS | Interface patients, médecins, administrateurs | |

## Le workflow d'urgence (orchestration)

1. **gRPC** : le capteur virtuel envoie une valeur critique ; `grpc-telemetrie` lève une alerte
   et la pousse en direct à l'orchestrateur (server streaming `AbonnerAlertes`).
2. **SOAP** : l'orchestrateur consulte le dossier certifié (`consulterHistorique`) et les droits
   (`verifierDroitsCNAM`) avec WS-Security.
3. **REST** : `POST /urgences` envoie une ambulance (tachycardie, bradycardie, détresse
   respiratoire, chute) ou réserve une consultation urgente (autres cas).
4. **GraphQL** : la mutation `creerFicheUrgence` affiche la fiche consolidée sur le tableau de bord.

Règle métier : **la vie du patient d'abord**. Si la CNAM refuse ou est injoignable,
l'intervention a quand même lieu et la fiche indique « prise en charge à régulariser ».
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
  de passe au navigateur ; feuilles de soins signées en HMAC-SHA256.
- **Docker** : une image par service (utilisateur non root, couche des dépendances en cache),
  `docker-compose` avec vérifications de santé et ordre de démarrage.

## Lancer la plateforme

```bash
docker compose up --build
```

- Client web : http://localhost:3000
- Gateway (Swagger) : http://localhost:8080/docs · état des services : http://localhost:8080/health
- REST : http://localhost:8001/docs · SOAP : http://localhost:8002/dpi?wsdl ·
  GraphQL (GraphiQL) : http://localhost:8003/graphql

Comptes de démonstration : `medecin` / `medecin123`, `admin` / `admin123`,
`P001` / `patient123` (patient : accès au portail uniquement).

> Si `docker compose up` échoue avec « ports are not available … 8080 », un autre programme
> utilise déjà ce port (par exemple l'écouteur HTTP d'Oracle Database, `TNSLSNR`). Arrêter ce
> programme, ou publier la gateway sur un autre port de la machine.

### Routes de la gateway

| Route | Rôles | Vers |
|---|---|---|
| `POST /auth/login` | tous | renvoie un JWT (HS256, 2 h) contenant le rôle |
| `GET /health` | tous | état de la gateway et des 5 services |
| `/api/rest/...` | PATIENT (ses données seulement), MEDECIN, ADMIN | rest-portail |
| `POST /api/soap` · `GET /api/soap?wsdl` | MEDECIN, ADMIN | soap-cnam (WS-Security ajouté) |
| `POST /api/graphql` | MEDECIN, ADMIN | graphql-dashboard |
| `/api/orchestrateur/...` | MEDECIN, ADMIN | orchestrateur |
| `GET /api/telemetrie/{patient}/mesures`, `/{patient}/alertes`, `/alertes` | MEDECIN, ADMIN | grpc-telemetrie (pont REST → gRPC) |

Codes d'erreur : 401 sans jeton ou jeton invalide, 403 rôle non autorisé, 503 service arrêté.

Le capteur virtuel déclenche automatiquement une tachycardie de P001 (30 s), une chute de
P003 (60 s) et une détresse respiratoire de P005 (90 s, droits CNAM expirés). On peut aussi
simuler une alerte depuis l'onglet « Workflow d'urgence ».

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

- Tests unitaires de chaque service : `pytest -v` dans son dossier (58 tests au total :
  REST 10, SOAP 12, gRPC 8, GraphQL 9, orchestrateur 9, gateway 10). Chaque service est testé seul :
  les services qu'il appelle sont remplacés par des faux (sauf SOAP et gRPC, qui lancent leur vrai serveur).
- Test de bout en bout (plateforme lancée) : `pip install -r tests/requirements.txt` puis
  `pytest tests/test_e2e.py -v` (7 tests : santé, REST, SOAP via gateway, télémétrie,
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
(lettres-clés C, CS, V, K, Z, B ; taux 80 % / 50 % ; APCI à 100 % ; vignettes des médicaments).
