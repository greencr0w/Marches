"""Import every model so Base.metadata is complete (Alembic and tests rely on this)."""

from app.core.audit import AuditLog  # noqa: F401
from app.modules.adventures.models import Adventure, AdventureAttributeDef, Availability, Signup  # noqa: F401
from app.modules.apikeys.models import ApiKey  # noqa: F401
from app.modules.campaigns.models import Campaign, CampaignMember  # noqa: F401
from app.modules.catchup.models import CatchupMark  # noqa: F401
from app.modules.characters.models import (  # noqa: F401
    Character,
    CharacterAttributeDef,
    CharacterRoll,
    CharacterSheetImport,
)
from app.modules.discord.models import DiscordOutbox  # noqa: F401
from app.modules.downtime.models import DowntimeActivity, DowntimeRequest, Tradesman  # noqa: F401
from app.modules.economy.models import (  # noqa: F401
    EconomyTxn,
    InventoryEntry,
    Item,
    LootEntry,
    LootTable,
    Shop,
    ShopStock,
)
from app.modules.factions.models import Faction, ReputationEntry  # noqa: F401
from app.modules.handouts.models import Handout, HandoutRecipient  # noqa: F401
from app.modules.hubs.models import Hub, HubDM, Lead, SessionOutcome  # noqa: F401
from app.modules.journals.models import JournalEntry, JournalLink  # noqa: F401
from app.modules.ledger.models import Currency, LedgerEntry  # noqa: F401
from app.modules.maps.models import HexCell, HexMap, MapMarker, MarkerKnowledge, TileDefinition  # noqa: F401
from app.modules.media.models import MediaFile  # noqa: F401
from app.modules.notifications.models import Notification  # noqa: F401
from app.modules.proposals.models import AdventureProposal, ProposalInterest  # noqa: F401
from app.modules.safety.models import SafetyReport  # noqa: F401
from app.modules.scheduling.models import AdventureSeries, CalendarFeed, TimePoll, TimePollVote  # noqa: F401
from app.modules.tables.models import RandomRoll, RandomTable  # noqa: F401
from app.modules.users.models import User  # noqa: F401
from app.modules.wiki.models import WikiLink, WikiPage, WikiPageKnowledge, WikiRevision, WikiTemplate  # noqa: F401
