import logging
import logging.handlers
from pathlib import Path


def setup_logging(level: str = "INFO") -> None:
    """Настройка корневого логгера: консоль + ротирующий файл logs/tib.log."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    fmt = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(numeric_level)

    # Консольный обработчик
    console = logging.StreamHandler()
    console.setLevel(numeric_level)
    console.setFormatter(fmt)
    root.addHandler(console)

    # Ротирующий файловый обработчик
    try:
        logs_dir = Path("logs")
        logs_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            logs_dir / "tib.log",
            maxBytes=2_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setLevel(numeric_level)
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)
    except Exception:
        # Не удалось создать файловый логгер — продолжаем только с консолью
        pass


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
