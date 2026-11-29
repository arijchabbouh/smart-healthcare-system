"""Génère le code Python gRPC à partir de proto/telemetrie.proto.

Usage (depuis la racine du projet) :
    python scripts/generer_grpc.py services/grpc-telemetrie/app/generated
"""
import sys
from pathlib import Path

from grpc_tools import protoc

DOSSIER_PROTO = Path(__file__).resolve().parent.parent / "proto"


def generer(destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "__init__.py").touch()  # pour pouvoir faire « from app.generated import ... »

    code = protoc.main([
        "grpc_tools.protoc",
        f"-I{DOSSIER_PROTO}",
        f"--python_out={destination}",
        f"--grpc_python_out={destination}",
        str(DOSSIER_PROTO / "telemetrie.proto"),
    ])
    if code != 0:
        sys.exit(f"Échec de protoc (code {code})")

    # protoc écrit « import telemetrie_pb2 » : on le rend relatif au paquet « generated »
    fichier_grpc = destination / "telemetrie_pb2_grpc.py"
    texte = fichier_grpc.read_text(encoding="utf-8")
    fichier_grpc.write_text(texte.replace("import telemetrie_pb2 as", "from . import telemetrie_pb2 as"),
                            encoding="utf-8")
    print(f"Code gRPC généré dans {destination}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    generer(Path(sys.argv[1]))
