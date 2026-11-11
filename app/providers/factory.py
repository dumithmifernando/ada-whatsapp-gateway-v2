from app.models.entities import WhatsAppNumber
from app.providers.ada import AdaProvider
from app.providers import sprout
from app.core.config import settings


def get_provider(number: WhatsAppNumber):
    if number.provider == "ada":
        return AdaProvider()
    if number.provider == "sprout":
        if sprout._shared_client is None:
            raise RuntimeError("Sprout provider client has not been initialized")
        return sprout.SproutProvider(settings.sprout_base_url, sprout._shared_client)
    raise ValueError(f"Unsupported WhatsApp provider: {number.provider}")
