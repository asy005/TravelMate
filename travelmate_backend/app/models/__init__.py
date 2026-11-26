# app/models/__init__.py
# Explicitly import all SQLAlchemy models so that Base.metadata and
# SQLAlchemy's class mapper registry know about all entity relationships
# (User, Favorite, SavedTrip, Review, Partner, Hotel, Package, Booking, etc.)
# regardless of which module is imported first.

from app.models.user import User
from app.models.favorites import Favorite
from app.models.saved_trip import SavedTrip
from app.models.review import Review
from app.models.destination import Destination
from app.models.partner import Partner, PARTNER_TYPES
from app.models.hotel import Hotel
from app.models.package import Package
from app.models.booking import Booking
from app.models.conversation import ConversationSession
from app.models.refresh_token import RefreshToken
from app.models.password_reset_token import PasswordResetToken

__all__ = [
    "User",
    "Favorite",
    "SavedTrip",
    "Review",
    "Destination",
    "Partner",
    "PARTNER_TYPES",
    "Hotel",
    "Package",
    "Booking",
    "ConversationSession",
    "RefreshToken",
    "PasswordResetToken",
]
