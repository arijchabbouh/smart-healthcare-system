"""Données fictives du système CNAM (inspirées de la nomenclature tunisienne).

Les valeurs (tarifs, taux, codes) sont simplifiées pour le projet.
"""
from datetime import date
from decimal import Decimal

# ---------- Lettres-clés : valeur unitaire en dinars (TND, 3 décimales = millimes) ----------
# Prix d'un acte = valeur de la lettre-clé × coefficient (ex. K 20 = 20 × valeur de K)
LETTRES_CLES: dict[str, tuple[str, Decimal]] = {
    "C": ("Consultation médecin généraliste", Decimal("45.000")),
    "CS": ("Consultation médecin spécialiste", Decimal("55.000")),
    "V": ("Visite à domicile", Decimal("60.000")),
    "K": ("Acte technique / chirurgie", Decimal("3.500")),
    "Z": ("Acte de radiologie", Decimal("2.500")),
    "B": ("Analyse de biologie", Decimal("0.300")),
}

# ---------- Médicaments : code vignette → (nom, prix unitaire, taux de remboursement %) ----------
VIGNETTES: dict[str, tuple[str, Decimal, int]] = {
    "VG-110245": ("Bisoprolol 5 mg (boîte 30)", Decimal("8.450"), 80),
    "VG-110387": ("Furosémide 40 mg (boîte 20)", Decimal("3.200"), 80),
    "VG-220518": ("Metformine 850 mg (boîte 30)", Decimal("4.900"), 80),
    "VG-330671": ("Salbutamol spray", Decimal("9.750"), 50),
    "VG-440129": ("Paracétamol 1 g (boîte 8)", Decimal("2.100"), 50),
    "VG-990001": ("Vitamine C 500 mg", Decimal("6.000"), 0),
}

# ---------- Filières de soins : taux de prise en charge des actes et plafond annuel ----------
FILIERES: dict[str, dict] = {
    "PUBLIQUE": {"taux": 80, "plafond": None},             # soins dans les structures publiques
    "PRIVEE": {"taux": 80, "plafond": Decimal("600.000")},  # médecin de famille conventionné
    "REMBOURSEMENT": {"taux": 50, "plafond": Decimal("400.000")},  # le patient avance les frais
}
TAUX_APCI = 100  # Affection Prise en Charge Intégralement (maladie chronique)

# Médicaments qui traitent une APCI : 100 % seulement pour un patient atteint de cette APCI
MEDICAMENTS_APCI: dict[str, set[str]] = {
    "Insuffisance cardiaque": {"VG-110245", "VG-110387"},  # bisoprolol, furosémide
    "Diabète type 2": {"VG-220518"},                        # metformine
}

# ---------- Assurés sociaux (même identifiant patient que les autres services) ----------
ASSURES: dict[str, dict] = {
    "P001": {"nom": "Ben Salah", "prenom": "Ahmed", "numero_assure": "1959031201",
             "regime": "CNRPS", "filiere": "PUBLIQUE", "apci": "Insuffisance cardiaque",
             "fin_droits": date(2027, 12, 31), "consomme": Decimal("0")},
    "P002": {"nom": "Trabelsi", "prenom": "Fatma", "numero_assure": "1972072502",
             "regime": "CNSS", "filiere": "PRIVEE", "apci": None,
             "fin_droits": date(2027, 6, 30), "consomme": Decimal("120.000")},
    "P003": {"nom": "Gharbi", "prenom": "Mohamed", "numero_assure": "1948110203",
             "regime": "CNRPS", "filiere": "REMBOURSEMENT", "apci": "Diabète type 2",
             "fin_droits": date(2027, 3, 31), "consomme": Decimal("0")},
    "P004": {"nom": "Haddad", "prenom": "Leila", "numero_assure": "1991011804",
             "regime": "CNSS", "filiere": "PRIVEE", "apci": None,
             "fin_droits": date(2027, 9, 30), "consomme": Decimal("0")},
    "P005": {"nom": "Jaziri", "prenom": "Youssef", "numero_assure": "1981053005",
             "regime": "CNSS", "filiere": "PUBLIQUE", "apci": None,
             "fin_droits": date(2026, 6, 30), "consomme": Decimal("0")},  # droits expirés
}

ANTECEDENTS: dict[str, list[str]] = {
    "P001": ["Insuffisance cardiaque (2019)", "Hypertension artérielle (2015)"],
    "P002": ["BPCO (2020)"],
    "P003": ["Diabète type 2 (2010)", "Fracture du col du fémur (2023)"],
    "P004": ["Arythmie (2024)"],
    "P005": ["Asthme (2005)"],
}

# Feuilles de soins émises (numéro → feuille), vide au démarrage
FEUILLES: dict[str, object] = {}
