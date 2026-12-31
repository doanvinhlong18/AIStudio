"""Pose requirements shared by preparation, validation and scene editing."""


def requested_view(actor, scene, story=False):
    if actor.view != "auto":
        return actor.view
    if not story:
        return "unspecified"
    if actor.narrates:
        return "front"
    # Existing scenes keep their reviewed drawing. New storyboards explicitly
    # request three_quarter/profile when an actual new camera angle is needed.
    return "unspecified"


def matches_view(binding, view):
    return view == "unspecified" or (
        binding.view == view
        and (view not in {"three_quarter", "profile"} or binding.facing in {"left", "right"})
    )
