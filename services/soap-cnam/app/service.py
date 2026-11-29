"""Service SOAP : Dossier Patient Informatisé & facturation CNAM."""
from datetime import datetime, timezone
from decimal import Decimal

from spyne import Array, Boolean, Fault, Integer, ServiceBase, Unicode, rpc

from . import data, regles
from .types import (Acte, ComparaisonGaranties, FeuilleDeSoins, Historique, LigneFacturee,
                    LigneMedicament, ReponseDroits, Simulation)


def get_assure(identifiant: str) -> dict:
    assure = data.ASSURES.get(identifiant)
    if assure is None:
        raise Fault(faultcode="Client.PatientInconnu",
                    faultstring=f"Aucun assuré CNAM pour le patient {identifiant}")
    return assure


class DossierPatientCNAMService(ServiceBase):

    @rpc(Unicode(min_occurs=1), Unicode, Integer, Boolean, _returns=ReponseDroits)
    def verifierDroitsCNAM(ctx, identifiantPatient, lettreCle, coefficient, lieAPCI):
        """Vérifie les droits et estime la prise en charge d'un acte (par défaut : C 1)."""
        assure = get_assure(identifiantPatient)
        lettre, coef = lettreCle or "C", coefficient or 1
        if lettre not in data.LETTRES_CLES:
            raise Fault(faultcode="Client.LettreCleInconnue", faultstring=f"Lettre-clé {lettre}")

        ouverts = regles.droits_ouverts(assure)
        montant = regles.prix_acte(lettre, coef)
        apci = bool(assure["apci"] and lieAPCI)  # 100 % seulement pour les soins de l'APCI
        taux = regles.taux_acte(assure, lie_apci=apci) if ouverts else 0
        plafond = None if apci else regles.plafond_restant(assure, assure["filiere"])
        rembourse = regles.remboursement(montant, taux, plafond)
        if not ouverts:
            motif = f"Droits expirés depuis le {assure['fin_droits']:%d/%m/%Y}"
        elif apci:
            motif = f"APCI : {assure['apci']} (prise en charge intégrale)"
        elif assure["apci"]:
            motif = f"Acte non lié à l'APCI : taux normal, filière {assure['filiere']}"
        else:
            motif = f"Droits ouverts, filière {assure['filiere']}"

        return ReponseDroits(
            identifiantPatient=identifiantPatient, numeroAssure=assure["numero_assure"],
            regime=assure["regime"], filiere=assure["filiere"], droitsOuverts=ouverts,
            dateFinDroits=assure["fin_droits"], apci=assure["apci"], tauxPriseEnCharge=taux,
            montantActe=montant, montantRembourse=rembourse, motif=motif)

    @rpc(Unicode(min_occurs=1), Unicode(min_occurs=1), Array(Acte), Array(LigneMedicament),
         _returns=FeuilleDeSoins)
    def emettreFeuilleDeSoins(ctx, identifiantPatient, codePrestataire, actes, medicaments):
        """Enregistre les actes et médicaments, calcule le remboursement et signe la feuille."""
        assure = get_assure(identifiantPatient)
        if not regles.droits_ouverts(assure):
            raise Fault(faultcode="Client.DroitsInvalides",
                        faultstring="Droits CNAM expirés : feuille de soins refusée")
        if not actes and not medicaments:
            raise Fault(faultcode="Client.FeuilleVide", faultstring="Aucun acte ni médicament")

        plafond = regles.plafond_restant(assure, assure["filiere"])
        lignes = []
        for acte in actes or []:
            if acte.lettreCle not in data.LETTRES_CLES:
                raise Fault(faultcode="Client.LettreCleInconnue", faultstring=acte.lettreCle)
            montant = regles.prix_acte(acte.lettreCle, acte.coefficient)
            taux = regles.taux_acte(assure, lie_apci=bool(acte.lieAPCI))
            lignes.append(LigneFacturee(
                code=f"{acte.lettreCle} {acte.coefficient}",
                libelle=data.LETTRES_CLES[acte.lettreCle][0], quantite=1, montant=montant,
                taux=taux, rembourse=regles.remboursement(montant, taux, None)))
        for ligne in medicaments or []:
            if ligne.codeVignette not in data.VIGNETTES:
                raise Fault(faultcode="Client.VignetteInconnue", faultstring=ligne.codeVignette)
            nom, prix, _ = data.VIGNETTES[ligne.codeVignette]
            taux = regles.taux_medicament(assure, ligne.codeVignette)
            montant = prix * ligne.quantite
            lignes.append(LigneFacturee(
                code=ligne.codeVignette, libelle=nom, quantite=ligne.quantite, montant=montant,
                taux=taux, rembourse=regles.remboursement(montant, taux, None)))

        total = sum((l.montant for l in lignes), Decimal("0"))
        # Les soins APCI (100 %) sont hors plafond ; le plafond annuel s'applique au reste
        apci = sum((l.rembourse for l in lignes if l.taux == data.TAUX_APCI), Decimal("0"))
        soumis = sum((l.rembourse for l in lignes if l.taux != data.TAUX_APCI), Decimal("0"))
        if plafond is not None:
            soumis = min(soumis, plafond)
        assure["consomme"] += soumis
        rembourse = apci + soumis

        numero = f"FS-{datetime.now():%Y%m%d}-{len(data.FEUILLES) + 1:05d}"
        emission = datetime.now(timezone.utc)
        feuille = FeuilleDeSoins(
            numeroFeuille=numero, identifiantPatient=identifiantPatient,
            numeroAssure=assure["numero_assure"], codePrestataire=codePrestataire,
            dateEmission=emission, lignes=lignes, montantTotal=total,
            montantRembourse=rembourse, ticketModerateur=total - rembourse,
            signature=regles.signer(numero, identifiantPatient, total, rembourse,
                                    emission.isoformat()))
        data.FEUILLES[numero] = feuille
        return feuille

    @rpc(Unicode(min_occurs=1), _returns=Historique)
    def consulterHistorique(ctx, identifiantPatient):
        """Historique médical certifié : antécédents et feuilles de soins signées."""
        assure = get_assure(identifiantPatient)
        feuilles = [f for f in data.FEUILLES.values() if f.identifiantPatient == identifiantPatient]
        return Historique(
            identifiantPatient=identifiantPatient, nom=assure["nom"], prenom=assure["prenom"],
            numeroAssure=assure["numero_assure"], apci=assure["apci"],
            antecedents=data.ANTECEDENTS.get(identifiantPatient, []), feuilles=feuilles)

    @rpc(Unicode(min_occurs=1), Unicode(min_occurs=1), Integer(min_occurs=1),
         Unicode(min_occurs=1), Unicode(min_occurs=1), _returns=ComparaisonGaranties)
    def comparerGaranties(ctx, identifiantPatient, lettreCle, coefficient, filiereA, filiereB):
        """Compare la prise en charge d'un même acte dans deux filières de soins."""
        assure = get_assure(identifiantPatient)
        for f in (filiereA, filiereB):
            if f not in data.FILIERES:
                raise Fault(faultcode="Client.FiliereInconnue", faultstring=f)
        montant = regles.prix_acte(lettreCle, coefficient)

        def simuler(filiere: str) -> Simulation:
            taux = regles.taux_acte(assure, filiere)
            plafond = regles.plafond_restant(assure, filiere)
            rembourse = regles.remboursement(montant, taux, plafond)
            return Simulation(filiere=filiere, taux=taux, montantActe=montant,
                              montantRembourse=rembourse, resteACharge=montant - rembourse,
                              plafondRestant=plafond)

        a, b = simuler(filiereA), simuler(filiereB)
        return ComparaisonGaranties(
            identifiantPatient=identifiantPatient, acte=f"{lettreCle} {coefficient}",
            simulationA=a, simulationB=b,
            meilleureFiliere=a.filiere if a.montantRembourse >= b.montantRembourse else b.filiere,
            ecart=abs(a.montantRembourse - b.montantRembourse))
