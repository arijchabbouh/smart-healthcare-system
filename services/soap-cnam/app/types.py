"""Types SOAP (ComplexModel Spyne) : ils deviennent les types XSD du WSDL."""
from spyne import Array, Boolean, ComplexModel, Date, DateTime, Decimal, Integer, Unicode

NS = "http://cnam.sante.tn/dpi"
Montant = Decimal(fraction_digits=3)  # dinars avec millimes


class Base(ComplexModel):
    __namespace__ = NS


# ---------- Entrées ----------
class Acte(Base):
    lettreCle = Unicode(min_occurs=1, pattern="C|CS|V|K|Z|B")
    coefficient = Integer(min_occurs=1, ge=1)
    lieAPCI = Boolean(default=False)  # le médecin déclare que l'acte soigne l'APCI


class LigneMedicament(Base):
    codeVignette = Unicode(min_occurs=1)
    quantite = Integer(min_occurs=1, ge=1)


# ---------- Sorties ----------
class ReponseDroits(Base):
    identifiantPatient = Unicode
    numeroAssure = Unicode
    regime = Unicode
    filiere = Unicode
    droitsOuverts = Boolean
    dateFinDroits = Date
    apci = Unicode
    tauxPriseEnCharge = Integer
    montantActe = Montant
    montantRembourse = Montant
    motif = Unicode


class LigneFacturee(Base):
    code = Unicode
    libelle = Unicode
    quantite = Integer
    montant = Montant
    taux = Integer
    rembourse = Montant


class FeuilleDeSoins(Base):
    numeroFeuille = Unicode
    identifiantPatient = Unicode
    numeroAssure = Unicode
    codePrestataire = Unicode
    dateEmission = DateTime
    lignes = Array(LigneFacturee)
    montantTotal = Montant
    montantRembourse = Montant
    ticketModerateur = Montant
    signature = Unicode


class Historique(Base):
    identifiantPatient = Unicode
    nom = Unicode
    prenom = Unicode
    numeroAssure = Unicode
    antecedents = Array(Unicode)
    apci = Unicode  # APCI reconnue, absente sinon
    feuilles = Array(FeuilleDeSoins)


class Simulation(Base):
    filiere = Unicode
    taux = Integer
    montantActe = Montant
    montantRembourse = Montant
    resteACharge = Montant
    plafondRestant = Montant


class ComparaisonGaranties(Base):
    identifiantPatient = Unicode
    acte = Unicode
    simulationA = Simulation
    simulationB = Simulation
    meilleureFiliere = Unicode
    ecart = Montant
