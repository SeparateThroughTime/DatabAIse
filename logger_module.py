"""Module to create logger for each module."""

import os
from datetime import date
from logging import (
    CRITICAL,
    DEBUG,
    ERROR,
    INFO,
    WARNING,
    FileHandler,
    Formatter,
    Logger,
    StreamHandler,
    getLevelName,
    getLogger,
)
from typing import Any

LOGGING_LEVEL = WARNING
CONSOLE_LOGGING = True

class DatabAIseLogger:

    @property
    def debug_logger(self) -> Logger:
        return self._get_logger(DEBUG)

    @property
    def info_logger(self) -> Logger:
        return self._get_logger(INFO)

    @property
    def warning_logger(self) -> Logger:
        return self._get_logger(WARNING)

    @property
    def error_logger(self) -> Logger:
        return self._get_logger(ERROR)

    @property
    def critical_logger(self) -> Logger:
        return self._get_logger(CRITICAL)

    def __init__(self, name: str):
        self._logger: dict[int, Logger | None] = {
            DEBUG: None,
            INFO: None,
            WARNING: None,
            ERROR: None,
            CRITICAL: None
        }
        self.name: str = "databaise" if name == "" else f"databaise.{name}"
        self.formatter: Formatter = Formatter(
            fmt=f"%(asctime)s - {self.name}.%(funcName)s - %(levelname)s: %(message)s",
            datefmt="%H:%M:%S")


    def debug(self, msg: object, *args: Any, **kwargs: Any):
        if LOGGING_LEVEL <= DEBUG:
            self.debug_logger.debug(msg, *args, **kwargs)

    def info(self, msg: object, *args: Any, **kwargs: Any):
        if LOGGING_LEVEL <= INFO:
            self.debug_logger.info(msg, *args, **kwargs)

    def warning(self, msg: object, *args: Any, **kwargs: Any):
        if LOGGING_LEVEL <= WARNING:
            self.debug_logger.warning(msg, *args, **kwargs)

    def error(self, msg: object, *args: Any, **kwargs: Any):
        if LOGGING_LEVEL <= ERROR:
            self.debug_logger.error(msg, *args, **kwargs)

    def critical(self, msg: object, *args: Any, **kwargs: Any):
        if LOGGING_LEVEL <= CRITICAL:
            self.debug_logger.critical(msg, *args, **kwargs)


    def _get_logger(self, logging_level: int) -> Logger:
        logger = self._logger[logging_level]
        if logger is not None:
            return logger
        
        logger = getLogger(f"{self.name}.{getLevelName(logging_level)}")
        os.makedirs("logs", exist_ok=True)
        file_handler = FileHandler(fr"logs\{date.today().strftime("%Y_%m_%d")}_{getLevelName(logging_level)}.log")
        file_handler.setFormatter(self.formatter)
        file_handler.setLevel(logging_level)
        logger.addHandler(file_handler)

        if CONSOLE_LOGGING:
            console_handler = StreamHandler()
            console_handler.setFormatter(self.formatter)
            console_handler.setLevel(logging_level)
            logger.addHandler(console_handler)
    
        logger.setLevel(logging_level)
        logger.propagate = False

        self._logger[logging_level] = logger
        return logger
