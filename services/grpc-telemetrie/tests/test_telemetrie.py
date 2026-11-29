import time

import pytest

from app import regles, server
from app.generated import telemetrie_pb2 as pb2
from capteur_virtuel import creer_mesure, lire_scenario


def mesure(patient="P001", fc=80, spo2=97, chute=False, t=1_000):
    return pb2.Mesure(patient_id=patient, horodatage_ms=t, frequence_cardiaque=fc, spo2=spo2,
                      tension_systolique=120, tension_diastolique=80, temperature=36.8,
                      chute_detectee=chute)


def attendre_abonne(diffuseur):
    """Le serveur enregistre l'abonné dans un autre thread : on attend qu'il soit prêt."""
    fin = time.time() + 2
    while diffuseur.nombre_abonnes() == 0:
        assert time.time() < fin, "l'abonnement n'a pas démarré"
        time.sleep(0.01)


def test_regles_detection():
    assert regles.detecter(mesure()) == []
    [(type_, niveau, valeur, _)] = regles.detecter(mesure(fc=170))
    assert (type_, niveau, valeur) == (pb2.TACHYCARDIE, pb2.CRITIQUE, 170)
    assert regles.detecter(mesure(fc=120))[0][1] == pb2.ATTENTION
    assert regles.detecter(mesure(chute=True))[0][0] == pb2.CHUTE


def test_capteur_valeurs_normales_sans_alerte():
    for patient in ("P001", "P002", "P003", "P004", "P005"):
        assert regles.detecter(creer_mesure(patient, None)) == []
    assert regles.detecter(creer_mesure("P003", "CHUTE"))[0][0] == pb2.CHUTE


def test_lire_scenario():
    assert lire_scenario("P001=TACHYCARDIE@30, P003=CHUTE@60") == [
        ("P001", "TACHYCARDIE", 30), ("P003", "CHUTE", 60)]
    with pytest.raises(ValueError):
        lire_scenario("P001=GRIPPE@5")


def test_envoyer_mesures_client_streaming(stub):
    flux = iter([mesure(t=1), mesure(t=2), mesure(fc=170, t=3)])
    bilan = stub.EnvoyerMesures(flux)
    assert (bilan.mesures_recues, bilan.alertes_levees) == (3, 1)


def test_dernieres_mesures_plus_recente_d_abord(stub):
    stub.EnvoyerMesures(iter([mesure(fc=70 + i, t=i + 1) for i in range(5)]))
    r = stub.DernieresMesures(pb2.DemandePatient(patient_id="P001", limite=3))
    assert [m.frequence_cardiaque for m in r.mesures] == [74, 73, 72]


def test_anti_repetition_des_alertes(stub):
    # deux tachycardies à 10 s d'écart : une seule alerte ; 40 s plus tard : une nouvelle
    stub.EnvoyerMesures(iter([mesure(fc=170, t=1_000), mesure(fc=170, t=11_000),
                              mesure(fc=170, t=51_000)]))
    alertes = stub.AlertesRecentes(pb2.DemandePatient(patient_id="P001")).alertes
    assert len(alertes) == 2


def test_abonner_alertes_server_streaming_avec_filtre(stub):
    flux = stub.AbonnerAlertes(pb2.FiltreAlertes(niveau_minimum=pb2.CRITIQUE))
    attendre_abonne(server.alertes_en_direct)
    # une alerte ATTENTION (filtrée) puis une CRITIQUE (reçue)
    stub.EnvoyerMesures(iter([mesure("P002", fc=120), mesure("P003", chute=True)]))
    alerte = next(flux)
    flux.cancel()
    assert (alerte.patient_id, alerte.type, alerte.niveau) == ("P003", pb2.CHUTE, pb2.CRITIQUE)


def test_surveiller_patient_server_streaming(stub):
    flux = stub.SurveillerPatient(pb2.DemandePatient(patient_id="P004"))
    attendre_abonne(server.mesures_en_direct)
    stub.EnvoyerMesures(iter([mesure("P001", fc=81), mesure("P004", fc=99)]))
    recue = next(flux)
    flux.cancel()
    assert (recue.patient_id, recue.frequence_cardiaque) == ("P004", 99)
