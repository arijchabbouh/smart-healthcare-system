import os
import pathlib
import subprocess
import sys
from datetime import date
from decimal import Decimal

import pytest
from zeep import Client
from zeep.exceptions import Fault
from zeep.wsse.username import UsernameToken

from app import data, regles


def test_wsdl_expose_les_4_operations(client):
    operations = client.service._binding._operations.keys()
    assert {"verifierDroitsCNAM", "emettreFeuilleDeSoins", "consulterHistorique",
            "comparerGaranties", "demanderAccordPrealable"} <= set(operations)


def test_sans_ws_security_refuse(url):
    anonyme = Client(f"{url}?wsdl")
    with pytest.raises(Fault, match="WS-Security"):
        anonyme.service.verifierDroitsCNAM("P001")


def test_mauvais_mot_de_passe_refuse(url):
    pirate = Client(f"{url}?wsdl", wsse=UsernameToken("orchestrateur", "faux"))
    with pytest.raises(Fault):
        pirate.service.verifierDroitsCNAM("P001")


def test_droits_apci_100_si_acte_lie(client):
    r = client.service.verifierDroitsCNAM("P001", "CS", 1, True)
    assert r.droitsOuverts is True
    assert r.tauxPriseEnCharge == 100
    assert r.montantRembourse == Decimal("55.000")


def test_apci_acte_non_lie_taux_normal(client):
    # P001 est cardiaque : une radio du pied (Z 10) n'est pas liée à son APCI
    r = client.service.verifierDroitsCNAM("P001", "Z", 10)
    assert r.tauxPriseEnCharge == 75  # radiologie
    assert r.montantRembourse == Decimal("18.750")  # 75 % de 25 DT
    assert "non lié" in r.motif


def test_lie_apci_sans_effet_si_pas_d_apci(client):
    assert client.service.verifierDroitsCNAM("P004", "C", 1, True).tauxPriseEnCharge == 70


def test_feuille_medicament_apci_100(client):
    # P003 diabétique (APCI) : metformine à 100 % hors plafond, paracétamol (intermédiaire) à 40 %
    f = client.service.emettreFeuilleDeSoins(
        identifiantPatient="P003", codePrestataire="MED-M01",
        medicaments={"LigneMedicament": [{"codeVignette": "VG-220518", "quantite": 1},
                                         {"codeVignette": "VG-440129", "quantite": 1}]})
    taux = {l.code: l.taux for l in f.lignes.LigneFacturee}
    assert taux == {"VG-220518": 100, "VG-440129": 40}
    assert f.montantRembourse == Decimal("5.740")  # 4.900 + 40 % de 2.100


def test_feuille_acte_apci_hors_plafond(client):
    # P003, filière REMBOURSEMENT : l'acte lié n'est pas limité par le plafond, l'autre oui
    reste = regles.plafond_restant(data.ASSURES["P003"], "REMBOURSEMENT")
    accords = [accord(client, "P003", "K", c).numeroAccord for c in (200, 400)]
    f = client.service.emettreFeuilleDeSoins(
        identifiantPatient="P003", codePrestataire="MED-M01",
        actes={"Acte": [{"lettreCle": "K", "coefficient": 200, "lieAPCI": True, "numeroAccord": accords[0]},
                        {"lettreCle": "K", "coefficient": 400, "numeroAccord": accords[1]}]})
    assert f.montantRembourse == Decimal("700.000") + reste  # 80 % de 1 400 DT > reste du plafond


def test_droits_consultation_70(client):
    r = client.service.verifierDroitsCNAM("P004", "C", 1)
    assert r.tauxPriseEnCharge == 70
    assert r.montantRembourse == Decimal("31.500")  # 70 % de 45 DT
    assert r.plafondAnnuel == Decimal("450.000") and r.tiersPayant is True


def test_droits_expires(client):
    r = client.service.verifierDroitsCNAM("P005")
    assert r.droitsOuverts is False
    assert r.montantRembourse == Decimal("0")
    assert "expirés" in r.motif


def test_patient_inconnu(client):
    with pytest.raises(Fault, match="P999"):
        client.service.verifierDroitsCNAM("P999")


def test_feuille_de_soins_et_historique(client):
    f = client.service.emettreFeuilleDeSoins(
        identifiantPatient="P004", codePrestataire="MED-M01",
        actes={"Acte": [{"lettreCle": "CS", "coefficient": 1}]},
        medicaments={"LigneMedicament": [{"codeVignette": "VG-330671", "quantite": 2}]})
    # CS = 55.000 à 70 % ; Salbutamol (essentiel) 2 × 9.750 = 19.500 à 85 %
    assert f.montantTotal == Decimal("74.500")
    assert f.montantRembourse == Decimal("55.075")
    assert f.ticketModerateur == Decimal("19.425")
    assert f.depassementHonoraires == Decimal("0") and f.resteACharge == Decimal("19.425")
    assert len(f.signature) == 64

    h = client.service.consulterHistorique("P004")
    assert f.numeroFeuille in [x.numeroFeuille for x in h.feuilles.FeuilleDeSoins]
    assert "Arythmie (2024)" in h.antecedents.string


def test_feuille_refusee_si_droits_expires(client):
    with pytest.raises(Fault, match="expirés"):
        client.service.emettreFeuilleDeSoins(
            identifiantPatient="P005", codePrestataire="MED-M02",
            actes={"Acte": [{"lettreCle": "C", "coefficient": 1}]})


def test_validation_xsd_lettre_cle(client):
    with pytest.raises(Fault):
        client.service.emettreFeuilleDeSoins(
            identifiantPatient="P004", codePrestataire="X",
            actes={"Acte": [{"lettreCle": "XX", "coefficient": 1}]})


def test_comparer_garanties(client):
    r = client.service.comparerGaranties("P002", "K", 20, "REMBOURSEMENT", "PRIVEE")
    # mêmes taux (80 % de 70 DT) et même plafond ; la filière privée évite l'avance de frais
    assert r.simulationA.montantRembourse == r.simulationB.montantRembourse == Decimal("56.000")
    assert r.simulationA.avanceFrais is True and r.simulationB.avanceFrais is False
    assert r.meilleureFiliere == "PRIVEE" and r.ecart == Decimal("0")
    assert r.simulationB.plafondRestant == Decimal("555.000")  # 450 + 225 (1 personne) - 120


def test_comparer_publique_sans_plafond(client):
    r = client.service.comparerGaranties("P002", "C", 1, "PUBLIQUE", "PRIVEE")
    assert r.simulationA.plafondRestant is None and r.simulationA.taux == 70


def test_health(url):
    import urllib.request
    base = url.rsplit("/", 1)[0]
    assert b"ok" in urllib.request.urlopen(f"{base}/health").read()


def test_historique_donne_l_apci(client):
    assert client.service.consulterHistorique("P001").apci == "Insuffisance cardiaque"
    assert client.service.consulterHistorique("P004").apci is None


@pytest.mark.parametrize("valeur", [None, "", "   "])
@pytest.mark.parametrize("nom", ["SOAP_PASSWORD", "CNAM_SECRET"])
def test_demarrage_refuse_sans_secret(nom, valeur):
    env = {k: v for k, v in os.environ.items() if k != nom}
    if valeur is not None:
        env[nom] = valeur
    r = subprocess.run([sys.executable, "-c", "import app.main"], env=env, capture_output=True,
                       cwd=pathlib.Path(__file__).parents[1])
    assert r.returncode != 0 and f"{nom} manquant".encode() in r.stderr


# ---------- Taux, plafonds familiaux ----------
@pytest.mark.parametrize("lettre, coef, taux", [("C", 1, 70), ("CS", 1, 70), ("V", 1, 70),
                                                ("K", 10, 80), ("Z", 10, 75), ("B", 100, 75)])
def test_taux_par_lettre_cle(client, lettre, coef, taux):
    assert client.service.verifierDroitsCNAM("P004", lettre, coef).tauxPriseEnCharge == taux


@pytest.mark.parametrize("personnes, plafond", [(0, "450"), (1, "675"), (2, "900"), (3, "1125"),
                                                (4, "1350"), (7, "1350")])
def test_plafond_familial(personnes, plafond):
    assure = {"personnes_a_charge": personnes, "consomme": Decimal("0")}
    assert regles.plafond_annuel(assure, "PRIVEE") == Decimal(plafond)
    assert regles.plafond_annuel(assure, "REMBOURSEMENT") == Decimal(plafond)
    assert regles.plafond_annuel(assure, "PUBLIQUE") is None


def test_droits_donnent_le_plafond(client):
    r = client.service.verifierDroitsCNAM("P001")  # filière publique : pas de plafond
    assert r.plafondAnnuel is None and r.personnesACharge == 2
    r = client.service.verifierDroitsCNAM("P003")  # remboursement : l'assuré avance les frais
    assert r.tiersPayant is False and r.plafondAnnuel == Decimal("450.000")


@pytest.mark.parametrize("vignette, taux", [("VG-550310", 100), ("VG-330671", 85),
                                            ("VG-440129", 40), ("VG-990001", 0)])
def test_taux_des_medicaments(vignette, taux):
    assert regles.taux_medicament(data.ASSURES["P004"], vignette) == taux


# ---------- Dépassement d'honoraires ----------
def test_depassement_d_honoraires_a_la_charge_du_patient(client):
    f = client.service.emettreFeuilleDeSoins(
        identifiantPatient="P004", codePrestataire="MED-M01",
        actes={"Acte": [{"lettreCle": "CS", "coefficient": 1, "honoraires": "80.000"}]})
    [ligne] = f.lignes.LigneFacturee
    assert (ligne.montant, ligne.rembourse, ligne.depassement) == (
        Decimal("55.000"), Decimal("38.500"), Decimal("25.000"))  # remboursé sur le tarif seulement
    assert f.ticketModerateur == Decimal("16.500") and f.resteACharge == Decimal("41.500")


def test_honoraires_sous_le_tarif(client):
    f = client.service.emettreFeuilleDeSoins(
        identifiantPatient="P004", codePrestataire="MED-M01",
        actes={"Acte": [{"lettreCle": "C", "coefficient": 1, "honoraires": "40.000"}]})
    assert f.montantTotal == Decimal("40.000") and f.depassementHonoraires == Decimal("0")


# ---------- Accord préalable ----------
def accord(client, patient, lettre, coef):
    return client.service.demanderAccordPrealable(patient, lettre, coef, "Chirurgie programmée")


def feuille_chirurgie(client, numero=None, patient="P004", coef=60):
    acte = {"lettreCle": "K", "coefficient": coef}
    if numero:
        acte["numeroAccord"] = numero
    return client.service.emettreFeuilleDeSoins(identifiantPatient=patient, codePrestataire="MED-M01",
                                                actes={"Acte": [acte]})


def test_chirurgie_sans_accord_refusee(client):
    with pytest.raises(Fault, match="accord préalable requis"):
        feuille_chirurgie(client)


def test_chirurgie_avec_accord_une_seule_fois(client):
    r = accord(client, "P004", "K", 60)
    assert r.statut == "ACCORDE" and r.numeroAccord.startswith("AP-")
    assert feuille_chirurgie(client, r.numeroAccord).montantTotal == Decimal("210.000")
    with pytest.raises(Fault, match="déjà été utilisé"):
        feuille_chirurgie(client, r.numeroAccord)


def test_accord_d_un_autre_patient_ou_trop_petit(client):
    r = accord(client, "P002", "K", 60)
    with pytest.raises(Fault, match="ne concerne pas"):
        feuille_chirurgie(client, r.numeroAccord, patient="P004")
    with pytest.raises(Fault, match="au plus K 60"):
        feuille_chirurgie(client, r.numeroAccord, patient="P002", coef=80)


def test_accord_expire(client):
    r = accord(client, "P004", "K", 60)
    data.ACCORDS[r.numeroAccord]["expiration"] = date(2020, 1, 1)
    with pytest.raises(Fault, match="expiré"):
        feuille_chirurgie(client, r.numeroAccord)


def test_accord_non_requis_ou_refuse(client):
    assert accord(client, "P004", "K", 10).statut == "NON_REQUIS"
    r = accord(client, "P005", "K", 60)  # droits expirés
    assert r.statut == "REFUSE" and r.numeroAccord is None
    assert feuille_chirurgie(client, coef=49).montantTotal == Decimal("171.500")  # sous le seuil


def test_accord_garde_si_la_feuille_est_refusee(client):
    r = accord(client, "P004", "K", 60)
    with pytest.raises(Fault):  # 2e ligne invalide : rien n'est émis
        client.service.emettreFeuilleDeSoins(
            identifiantPatient="P004", codePrestataire="MED-M01",
            actes={"Acte": [{"lettreCle": "K", "coefficient": 60, "numeroAccord": r.numeroAccord}]},
            medicaments={"LigneMedicament": [{"codeVignette": "VG-INCONNUE", "quantite": 1}]})
    with pytest.raises(Fault, match="déjà été utilisé"):  # pas deux fois dans la même feuille
        client.service.emettreFeuilleDeSoins(
            identifiantPatient="P004", codePrestataire="MED-M01",
            actes={"Acte": [{"lettreCle": "K", "coefficient": 60, "numeroAccord": r.numeroAccord}] * 2})
    assert feuille_chirurgie(client, r.numeroAccord).montantTotal == Decimal("210.000")
