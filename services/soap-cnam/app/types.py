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
    honoraires = Decimal(fraction_digits=3, ge=0)  # montant facturé, s'il dépasse le tarif
    numeroAccord = Unicode  # accord préalable, pour les actes qui l'exigent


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
    plafondAnnuel = Montant    # absent : pas de plafond (filière publique)
    plafondRestant = Montant
    personnesACharge = Integer
    tiersPayant = Boolean      # faux : l'assuré avance les frais (filière remboursement)


class AccordPrealable(Base):
    numeroAccord = Unicode     # absent si refusé ou non requis
    statut = Unicode           # ACCORDE, REFUSE, NON_REQUIS
    dateExpiration = Date
    motif = Unicode


class LigneFacturee(Base):
    code = Unicode
    libelle = Unicode
    quantite = Integer
    montant = Montant          # au tarif conventionnel
    taux = Integer
    rembourse = Montant
    depassement = Montant      # honoraires au-delà du tarif : jamais remboursés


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
    depassementHonoraires = Montant
    resteACharge = Montant     # ticket modérateur + dépassements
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
    avanceFrais = Boolean      # vrai : l'assuré paie d'abord, puis se fait rembourser


class ComparaisonGaranties(Base):
    identifiantPatient = Unicode
    acte = Unicode
    simulationA = Simulation
    simulationB = Simulation
    meilleureFiliere = Unicode
    ecart = Montant
