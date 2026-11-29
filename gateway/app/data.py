"""Comptes de démonstration. On ne stocke que l'empreinte SHA-256 du mot de passe, jamais le mot de passe.

(En production : un algorithme lent et salé comme bcrypt ou argon2, et une vraie base d'utilisateurs.)
"""
import hashlib


def empreinte(mot_de_passe: str) -> str:
    return hashlib.sha256(mot_de_passe.encode()).hexdigest()


UTILISATEURS: dict[str, dict] = {
    "medecin": {"empreinte": empreinte("medecin123"), "role": "MEDECIN", "patient_id": None},
    "admin": {"empreinte": empreinte("admin123"), "role": "ADMIN", "patient_id": None},
    "P001": {"empreinte": empreinte("patient123"), "role": "PATIENT", "patient_id": "P001"},
}
