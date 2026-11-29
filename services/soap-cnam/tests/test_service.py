import os
import pathlib
import subprocess
import sys
from decimal import Decimal

import pytest
from zeep import Client
from zeep.exceptions import Fault
from zeep.wsse.username import UsernameToken

from app import data


def test_wsdl_expose_les_4_operations(client):
    operations = client.service._binding._operations.keys()
    assert {"verifierDroitsCNAM", "emettreFeuilleDeSoins",
            "consulterHistorique", "comparerGaranties"} <= set(operations)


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
    assert r.tauxPriseEnCharge == 80
    assert r.montantRembourse == Decimal("20.000")  # 80 % de 25 DT
    assert "non lié" in r.motif


def test_lie_apci_sans_effet_si_pas_d_apci(client):
    assert client.service.verifierDroitsCNAM("P004", "C", 1, True).tauxPriseEnCharge == 80


def test_feuille_medicament_apci_100(client):
    # P003 diabétique (APCI) : metformine à 100 % hors plafond, paracétamol à 50 %
    f = client.service.emettreFeuilleDeSoins(
        identifiantPatient="P003", codePrestataire="MED-M01",
        medicaments={"LigneMedicament": [{"codeVignette": "VG-220518", "quantite": 1},
                                         {"codeVignette": "VG-440129", "quantite": 1}]})
    taux = {l.code: l.taux for l in f.lignes.LigneFacturee}
    assert taux == {"VG-220518": 100, "VG-440129": 50}
    assert f.montantRembourse == Decimal("5.950")  # 4.900 + 50 % de 2.100


def test_feuille_acte_apci_hors_plafond(client):
    # P003, filière REMBOURSEMENT : l'acte lié n'est pas limité par le plafond, l'autre oui
    reste = data.FILIERES["REMBOURSEMENT"]["plafond"] - data.ASSURES["P003"]["consomme"]
    f = client.service.emettreFeuilleDeSoins(
        identifiantPatient="P003", codePrestataire="MED-M01",
        actes={"Acte": [{"lettreCle": "K", "coefficient": 200, "lieAPCI": True},
                        {"lettreCle": "K", "coefficient": 400}]})
    assert f.montantRembourse == Decimal("700.000") + reste


def test_droits_filiere_80(client):
    r = client.service.verifierDroitsCNAM("P004", "C", 1)
    assert r.tauxPriseEnCharge == 80
    assert r.montantRembourse == Decimal("36.000")  # 80 % de 45 DT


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
    # CS = 55.000 à 80 % ; Salbutamol 2 × 9.750 = 19.500 à 50 %
    assert f.montantTotal == Decimal("74.500")
    assert f.montantRembourse == Decimal("53.750")
    assert f.ticketModerateur == Decimal("20.750")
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
    r = client.service.comparerGaranties("P002", "K", 20, "PUBLIQUE", "REMBOURSEMENT")
    assert r.simulationA.montantRembourse == Decimal("56.000")  # 80 % de 70 DT
    assert r.simulationB.montantRembourse == Decimal("35.000")  # 50 %
    assert r.meilleureFiliere == "PUBLIQUE"
    assert r.ecart == Decimal("21.000")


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
