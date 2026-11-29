"""Publication / abonnement en mémoire : chaque abonné a sa propre file d'attente."""
import queue
import threading


class Diffuseur:
    def __init__(self):
        self._abonnes: list[queue.Queue] = []
        self._verrou = threading.Lock()

    def abonner(self) -> queue.Queue:
        file = queue.Queue()
        with self._verrou:
            self._abonnes.append(file)
        return file

    def desabonner(self, file: queue.Queue) -> None:
        with self._verrou:
            self._abonnes.remove(file)

    def publier(self, element) -> None:
        """Dépose l'élément dans la file de chaque abonné (sans attendre qu'il le lise)."""
        with self._verrou:
            for file in self._abonnes:
                file.put(element)

    def nombre_abonnes(self) -> int:
        with self._verrou:
            return len(self._abonnes)
