"""Pausar y retomar corridas desde otra ventana.

  * <base>.pausa: si existe, la corrida termina la entrada en curso y para.
  * <base>.corrida: lo tiene bloqueado el proceso que corre. El bloqueo es del
    sistema operativo: si el proceso muere o se corta la luz, desaparece solo.
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class YaCorriendo(RuntimeError):
    pass


def _archivo(base: Path, sufijo: str) -> Path:
    return base.with_name(base.name + sufijo)


def pedir_pausa(base: Path) -> None:
    _archivo(base, ".pausa").touch()


def quitar_pausa(base: Path) -> None:
    _archivo(base, ".pausa").unlink(missing_ok=True)


def pausa_pedida(base: Path) -> bool:
    return _archivo(base, ".pausa").exists()


def _bloquear(fd: int) -> None:
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def corrida(base: Path) -> Iterator[None]:
    """Garantiza una sola corrida por base."""
    base.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(_archivo(base, ".corrida"), os.O_RDWR | os.O_CREAT)
    try:
        try:
            _bloquear(fd)
        except OSError:
            raise YaCorriendo("ya hay una corrida en marcha sobre esta base") from None
        yield
    finally:
        os.close(fd)     # cerrar libera el bloqueo


def corriendo(base: Path) -> bool:
    if not _archivo(base, ".corrida").exists():
        return False
    try:
        with corrida(base):
            return False
    except YaCorriendo:
        return True


def esperar_que_pare(base: Path, limite: float) -> bool:
    hasta = time.monotonic() + limite
    while corriendo(base):
        if time.monotonic() >= hasta:
            return False
        time.sleep(0.3)
    return True
