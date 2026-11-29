"""Petit client Zeep pour essayer le service à la main (serveur lancé avant, SOAP_PASSWORD défini)."""
import os

from zeep import Client
from zeep.wsse.username import UsernameToken

client = Client("http://localhost:8002/dpi?wsdl", wsse=UsernameToken("orchestrateur", os.environ["SOAP_PASSWORD"]))

print(client.service.verifierDroitsCNAM("P001", "CS", 1, True))
print(client.service.verifierDroitsCNAM("P005"))
print(client.service.comparerGaranties("P002", "K", 20, "PUBLIQUE", "REMBOURSEMENT"))
