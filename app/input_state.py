"""Small pure helpers for safe virtual-input state transitions."""


def keyboard_should_remain_suspended(suspended: bool, pressed_buttons) -> bool:
    """Keep the emergency/release lock until every physical button is up."""
    return bool(suspended and pressed_buttons)
