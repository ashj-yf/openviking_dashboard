"""M3 任务测试的共享辅助件（文件名下划线开头，pytest 不会收集为用例）。"""

from collections.abc import Iterator
from contextlib import contextmanager

from app.core.logger import logger


@contextmanager
def captured_logs() -> Iterator[list[str]]:
    """捕获 loguru 日志文本（FA 的 logger 是 loguru，pytest 的 caplog 捕获不到）。

    loguru 的消息带结尾换行，这里统一去掉，便于按整行做断言。
    """
    sink: list[str] = []

    def _write(message: str) -> None:
        sink.append(message.rstrip("\n"))

    handler_id = logger.add(_write, level="DEBUG", format="{level} | {message}")
    try:
        yield sink
    finally:
        logger.remove(handler_id)
