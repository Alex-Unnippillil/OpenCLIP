"""An allowlist of local color grades. User input never becomes filter syntax."""

STYLES = {
    "Auto": "",
    "Exciting": "eq=contrast=1.15:saturation=1.32,unsharp=5:5:0.6",
    "Funny": "hue=h=16:s=1.42,eq=brightness=0.04",
    "Anime": "hqdn3d=4:3:3:3,eq=contrast=1.2:saturation=1.4,unsharp=5:5:1",
    "Surreal": "hue=h=-40:s=1.6,eq=contrast=1.08",
    "Dreamy": "gblur=sigma=0.85,eq=brightness=0.06:contrast=0.90:saturation=0.82",
    "Retro": "eq=contrast=1.1:saturation=0.75,colorbalance=rs=0.11:bs=-0.13,vignette",
    "Geek": "hue=s=0,colorbalance=gm=0.25:gh=0.16:bs=0.1",
}


def grade(style):
    if style not in STYLES:
        raise ValueError("Unknown clip style")
    return "," + STYLES[style] if STYLES[style] else ""
