"""Prompt profiles are zero-shot hints, not trained game-specific classifiers."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Profile:
    events: tuple
    negatives: tuple
    direction: str

PROFILES = {
    "Generic": Profile(("a dramatic video game battle","a victory screen","a player completing an objective"),
        ("ordinary exploration","a video game menu or loading screen"),
        "Preserve the visible protagonist, environment and movement; use cinematic hand-drawn action anime."),
    "League of Legends": Profile(("League of Legends team fight","League of Legends enemy champion defeated notification","League of Legends objective secured or victory"),
        ("League of Legends farming minions or walking","League of Legends shop, lobby or loading screen"),
        "Fantasy anime battle on a lush magical arena; maintain champion silhouette, team colors and the visible spell motion."),
    "Path of Exile 2": Profile(("Path of Exile 2 boss battle","Path of Exile 2 boss defeated","Path of Exile 2 intense spell combat"),
        ("Path of Exile 2 ordinary exploration","Path of Exile 2 inventory or loading screen"),
        "Dark fantasy anime, preserve armor, weapons, creature silhouettes and spell trajectory."),
    "Kingdom Come: Deliverance II": Profile(("medieval sword fight in Kingdom Come Deliverance","medieval tournament victory","dramatic medieval confrontation"),
        ("ordinary walking in a medieval village","inventory or dialogue menu"),
        "Historical medieval anime, grounded armor and architecture, preserve visible action and period details."),
    "Counter-Strike 2": Profile(("Counter Strike round victory screen","Counter Strike elimination notification","Counter Strike bomb objective completed"),
        ("Counter Strike ordinary movement","Counter Strike buy menu or lobby"),
        "Stylized tactical action anime, preserve the visible location and action chronology, avoid inventing events."),
    "Fortnite": Profile(("Fortnite Victory Royale screen","Fortnite elimination notification","Fortnite intense building battle"),
        ("Fortnite ordinary traversal","Fortnite lobby or inventory"),
        "Colorful action anime, preserve recognizable outfits, landscape and visible movement."),
}
def profile(name):
    if name not in PROFILES:
        raise ValueError("Select a supported prompt profile.")
    return PROFILES[name]

def labels(name):
    p=profile(name)
    return list(p.events+p.negatives)

def direction(name, event, style):
    return (f"{style.strip() or 'Cinematic hand-drawn anime'}. Game: {name}. "
            f"Candidate scene: {event}. {profile(name).direction} "
            "Keep character appearance consistent, coherent motion, no HUD, no text or watermark. "
            "Do not invent an outcome not shown in the control footage.")
