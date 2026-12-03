"""Données fictives du système CNAM, inspirées des règles tunisiennes (source : CLEISS, 2025).

Tarifs et codes simplifiés pour le projet ; à vérifier sur cnam.nat.tn pour un usage réel.
"""
from datetime import date
from decimal import Decimal

# ---------- Lettres-clés : (libellé, valeur unitaire en dinars, taux de remboursement %) ----------
# Prix d'un acte = valeur de la lettre-clé × coefficient (ex. K 20 = 20 × valeur de K)
# Taux : consultations et visites 70 %, actes médicaux 80 %, radiologie et biologie 75 %
LETTRES_CLES: dict[str, tuple[str, Decimal, int]] = {
    "C": ("Consultation médecin généraliste", Decimal("45.000"), 70),
    "CS": ("Consultation médecin spécialiste", Decimal("55.000"), 70),
    "V": ("Visite à domicile", Decimal("60.000"), 70),
    "K": ("Acte technique / chirurgie", Decimal("3.500"), 80),
    "Z": ("Acte de radiologie", Decimal("2.500"), 75),
    "B": ("Analyse de biologie", Decimal("0.300"), 75),
}

# Actes soumis à l'accord préalable de la CNAM (simplifié : chirurgie à partir de K 50)
ACCORD_PREALABLE_COEF_MIN: dict[str, int] = {"K": 50}
DUREE_ACCORD_JOURS = 30

# ---------- Médicaments : catégorie → taux de remboursement ----------
TAUX_MEDICAMENTS: dict[str, int] = {"VITAL": 100, "ESSENTIEL": 85, "INTERMEDIAIRE": 40,
                                    "NON_REMBOURSABLE": 0}

# code vignette → (nom, prix unitaire, catégorie)
VIGNETTES: dict[str, tuple[str, Decimal, str]] = {
    "VG-110245": ("Bisoprolol 5 mg (boîte 30)", Decimal("8.450"), "ESSENTIEL"),
    "VG-110387": ("Furosémide 40 mg (boîte 20)", Decimal("3.200"), "ESSENTIEL"),
    "VG-220518": ("Metformine 850 mg (boîte 30)", Decimal("4.900"), "ESSENTIEL"),
    "VG-550310": ("Insuline glargine (stylo)", Decimal("38.600"), "VITAL"),
    "VG-330671": ("Salbutamol spray", Decimal("9.750"), "ESSENTIEL"),
    "VG-440129": ("Paracétamol 1 g (boîte 8)", Decimal("2.100"), "INTERMEDIAIRE"),
    "VG-990001": ("Vitamine C 500 mg", Decimal("6.000"), "NON_REMBOURSABLE"),
}

# ---------- Filières de soins ----------
# PUBLIQUE : structures publiques, sans plafond annuel (simplification : en réalité, ticket
#            modérateur plafonné sur l'année) ; PRIVEE : médecin de famille, tiers payant ;
# REMBOURSEMENT : le patient avance les frais. PRIVEE et REMBOURSEMENT ont les mêmes taux et plafond.
FILIERES: dict[str, dict] = {
    "PUBLIQUE": {"plafond": False, "tiers_payant": True},
    "PRIVEE": {"plafond": True, "tiers_payant": True},
    "REMBOURSEMENT": {"plafond": True, "tiers_payant": False},
}
# Plafond annuel (soins ordinaires) : 450 DT pour l'assuré seul, + 225 DT par personne à charge,
# jusqu'à 4 personnes (1 350 DT)
PLAFOND_ASSURE = Decimal("450.000")
PLAFOND_PAR_PERSONNE = Decimal("225.000")
PERSONNES_A_CHARGE_MAX = 4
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
             "fin_droits": date(2027, 12, 31), "consomme": Decimal("0"), "personnes_a_charge": 2},
    "P002": {"nom": "Trabelsi", "prenom": "Fatma", "numero_assure": "1972072502",
             "regime": "CNSS", "filiere": "PRIVEE", "apci": None,
             "fin_droits": date(2027, 6, 30), "consomme": Decimal("120.000"), "personnes_a_charge": 1},
    "P003": {"nom": "Gharbi", "prenom": "Mohamed", "numero_assure": "1948110203",
             "regime": "CNRPS", "filiere": "REMBOURSEMENT", "apci": "Diabète type 2",
             "fin_droits": date(2027, 3, 31), "consomme": Decimal("0"), "personnes_a_charge": 0},
    "P004": {"nom": "Haddad", "prenom": "Leila", "numero_assure": "1991011804",
             "regime": "CNSS", "filiere": "PRIVEE", "apci": None,
             "fin_droits": date(2027, 9, 30), "consomme": Decimal("0"), "personnes_a_charge": 0},
    "P005": {"nom": "Jaziri", "prenom": "Youssef", "numero_assure": "1981053005",
             "regime": "CNSS", "filiere": "PUBLIQUE", "apci": None,
             "fin_droits": date(2026, 6, 30), "consomme": Decimal("0"),
             "personnes_a_charge": 3},  # droits expirés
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

# Accords préalables délivrés (numéro → accord), vide au démarrage
ACCORDS: dict[str, dict] = {}
