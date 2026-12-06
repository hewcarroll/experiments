# Shim: only the Language enum that ast_checker.py imports (values as in bfcl_eval.constants.enums).
from enum import Enum


class Language(Enum):
    PYTHON = "python"
    JAVA = "java"
    JAVASCRIPT = "javascript"
