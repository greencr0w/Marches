"""Ready-made tradesmen, loosely after the 2024 bastion facilities, in Marches' own words. Each
comes with downtime activities a DM approves; the DM writes what comes of it (a boon, an item, an
answer) and can hand out extra coins or items. Costs are suggestions for the DM to change."""

WEEK = 7

PRESETS: dict[str, dict] = {
    "smith": {"trade": "Smith", "description": "Works iron and steel: weapons, armour, horseshoes.", "activities": [
        ("Commission a weapon or armour", ("Name the piece. The smith works for a week per 50 gp of its price; "
         "you pay half its price in materials."), {}, WEEK),
        ("Mend and sharpen", ("Your gear is looked after. For your next adventure, the DM may let one weapon or "
         "armour shrug off its first mishap."), {"gp": 5}, WEEK),
    ]},
    "alchemist": {"trade": "Alchemist", "description": "Potions, acids, oils and the odd explosion.", "activities": [
        ("Brew a potion of healing", "A week at the alchemist's bench.", {"gp": 25}, WEEK),
        ("Identify a substance", "Bring a potion, poison or strange residue and learn what it is.", {"gp": 10}, 0),
    ]},
    "herbalist": {"trade": "Herbalist", "description": "Grows and gathers healing plants.", "activities": [
        ("Gather herbs", "Spend the week foraging with the herbalist. The DM decides what you find.", {}, WEEK),
        ("Buy a remedy", ("A poultice or tea for what ails you: disease, poison or a lingering curse, "
         "if the DM allows it."), {"gp": 15}, 0),
    ]},
    "scribe": {"trade": "Scribe", "description": "Copies books, scrolls, letters and, quietly, forgeries.", "activities": [
        ("Copy a spell scroll", "Bring a spell you know; the scribe makes a scroll of it.", {"gp": 25}, WEEK),
        ("Draft a document", "A deed, letter of introduction or convincing forgery.", {"gp": 10}, WEEK),
    ]},
    "sage": {"trade": "Sage", "description": "A library and someone who has read it.", "activities": [
        ("Research a topic", ("Ask a question about a person, place, creature or legend. The DM answers with "
         "what the books say, which may be true."), {"gp": 10}, WEEK),
    ]},
    "trainer": {"trade": "Weapons master", "description": "Drills fighters in the yard each morning.", "activities": [
        ("Train with the master", ("A week of drills. The DM may grant a boon for your next adventure, such as "
         "rerolling one attack."), {"gp": 20}, WEEK),
    ]},
    "temple": {"trade": "Temple", "description": "Priests who heal, bless and bury.", "activities": [
        ("Ask for a blessing", "Pray and give an offering. The DM may grant a boon for your next adventure.",
         {"gp": 10}, WEEK),
        ("Healing and cures", "Remove a disease, curse or lasting injury, if the priests can.", {"gp": 50}, 0),
    ]},
    "stable": {"trade": "Stablemaster", "description": "Horses, mules and the occasional stranger beast.", "activities": [
        ("Buy or train a mount", "Choose a mount, or have one you own trained for war or travel.", {}, WEEK),
    ]},
    "tavern": {"trade": "Tavern keeper", "description": "Ale, beds and everyone's business.", "activities": [
        ("Listen for rumours", "Buy rounds and keep your ears open. The DM may share a rumour.", {"gp": 5}, WEEK),
        ("Hire help", "Find a guide, porter or sellsword for your next adventure.", {"gp": 10}, WEEK),
    ]},
    "trader": {"trade": "Trading house", "description": "Buys and sells in bulk, and can get things in.", "activities": [
        ("Sell goods at a fair price", "Sell trade goods or treasure for their full value, not the usual half.",
         {}, WEEK),
        ("Order something rare", "Ask the house to send for an item. The DM says if, when and for how much.",
         {}, WEEK),
    ]},
    "observatory": {"trade": "Astrologer", "description": "Watches the sky from a crooked tower.", "activities": [
        ("Read the stars", "A night at the telescope. The DM may grant a vision or a boon.", {"gp": 10}, WEEK),
    ]},
}
