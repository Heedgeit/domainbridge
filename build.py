"""Wire everything together from environment variables (.env)."""
from core import config
from core.audit import AuditLog
from core.engine import Engine
from core.live_resources import YouTubeClient
from core.llm import get_provider
from core.storage import Storage


def build_engine(storage=None):
    yt = YouTubeClient(config.YOUTUBE_API_KEY) if config.YOUTUBE_API_KEY else None
    engine = Engine(provider=get_provider(), yt=yt, storage=storage or Storage(), audit=AuditLog())
    if config.TELEGRAM_BOT_TOKEN:                      # lets the web app push buddy invitations to linked members
        from channels.telegram import TelegramSender, make_notifier
        engine.notifier = make_notifier(engine, TelegramSender(config.TELEGRAM_BOT_TOKEN))
    return engine
