"""Register published profiles here. Experiments may pass a profile directly."""

from ..profile import OpticalProfile
from .ff3_64x import FF3_64X

DEFAULT = FF3_64X
PROFILES = {DEFAULT.name: DEFAULT}


def resolve(profile):
    if isinstance(profile, OpticalProfile):
        if profile.name in PROFILES and profile != PROFILES[profile.name]:
            raise ValueError("Use a new name for an experimental profile")
        if any(
            p.profile_id == profile.profile_id and p != profile
            for p in PROFILES.values()
        ):
            raise ValueError("Use a new profile ID")
        return profile
    try:
        return PROFILES[profile]
    except KeyError:
        raise ValueError(f"Unknown optical profile: {profile}") from None
