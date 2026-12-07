import logging
import re

TOKEN = re.compile(r"(token=)[^&\s\"]+")


class HideTokens(logging.Filter):
    """Replace ?token=... in log lines with ***: reset and verify links must not sit in the logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(TOKEN.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        if isinstance(record.msg, str):
            record.msg = TOKEN.sub(r"\1***", record.msg)
        return True
