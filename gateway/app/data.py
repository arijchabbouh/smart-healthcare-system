"""Comptes de démonstration : seul le hachage bcrypt (lent et salé) du mot de passe est stocké.

Nouveau hachage : python -c "import bcrypt; print(bcrypt.hashpw(b'...', bcrypt.gensalt(12)).decode())"
"""

UTILISATEURS: dict[str, dict] = {
    "medecin": {"hachage": "$2b$12$COx.nlJeojpyckYawRjzRuGMLMv9zJMT2pcNVWFd6az52hId4aNnu",
                "role": "MEDECIN", "patient_id": None},
    "admin": {"hachage": "$2b$12$UQEqXdbN/.S7dA0FsNmM2ujc6tW/c9/A8QaTkqUWOSueDDDUt83zy",
              "role": "ADMIN", "patient_id": None},
    "P001": {"hachage": "$2b$12$uA3wIYCohWghUL8CcByZtOapTyLJuKCo4BbvmWwLRqZlJ6AzMbInm",
             "role": "PATIENT", "patient_id": "P001"},
}
