"""
Logger Module - Logging configuration
"""
import logging
import sys
from ..config import settings


def setup_logging(name: str = None) -> logging.Logger:
    """Setup logging with consistent format"""
    logger = logging.getLogger(name)
    
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        ))
        logger.addHandler(handler)
        logger.setLevel(getattr(logging, settings.LOG_LEVEL))
    
    return logger


def get_logger(name: str) -> logging.Logger:
    """Get or create a logger"""
    return setup_logging(name)
