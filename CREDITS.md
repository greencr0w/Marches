# Credits

Marches bundles the following open-licence art. The in-app **Credits** page
(`/credits`, linked from the theme picker and the campaigns page) shows the same list,
generated from `frontend/src/art/gameIcons.generated.ts`.

## Icons — game-icons.net (CC BY 3.0)

Terrain, map-marker and interface icons come from [game-icons.net](https://game-icons.net),
licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). They are
recoloured at runtime to match the active theme.

- **Lorc** (https://lorcblog.blogspot.com): wheat, dead-wood, pine-tree, oak, peaks,
  mountaintop, waves, big-wave, snowflake-2, stone-tower, compass, scroll-unfurled,
  campfire, treasure-map, anchor, wolf-head, dragon-head, spider-web, egg-clutch, coffin,
  maze, tower-fall, skull-crossed-bones, portal, crossed-swords, crystal-cluster, fairy,
  crystal-growth, evil-tree, flower-twirl, desert-skull, crystal-shine, wave-crest,
  stalagtite, mushroom-gills, hanging-spider, broken-skull, burning-embers, ghost, mountains,
  volcano, frozen-block, fountain, beech, meteor-impact, castle, trade, axe-in-stump,
  wizard-staff, magic-swirl, fizzing-flask, magic-gate, locked-fortress,
  cog, open-book, scales, checked-shield, crown, quill-ink, swap-bag, hourglass,
  black-flag, conversation, hood, holy-symbol, lyre, fist, battle-axe, potion-ball,
  gem-pendant, breastplate, broadsword, knapsack, ringing-bell, sunrise, anvil
- **Delapouite** (https://delapouite.com): high-grass, hills, stone-pile, smoking-volcano,
  swamp, reed, cactus, desert, village, tower-flag, castle-ruins, dungeon-gate, position-
  marker, medieval-gate, house, wood-cabin, barn, watchtower, fishing-boat, tipi, camping-
  tent, cave-entrance, goblin-head, ogre, mine-wagon, graveyard, ancient-ruins, evil-tower,
  ship-wreck, church, temple-gate, obelisk, dolmen, totem, stone-bridge, lighthouse,
  windmill, well, oasis, tavern-sign, mushrooms, mushroom-house, direction-sign, chest,
  palm-tree, jungle, tree-roots, bamboo, vines, mushrooms-cluster, falling-rocks, stone-stack,
  sea-cliff, coral, ice-cubes, underground-cave, waterfall, hole, steam, hill-fort,
  military-fort, camel, gold-mine, spell-book, observatory, crystal-shrine, greek-temple,
  byzantin-temple, viking-church, saint-basil-cathedral, circle-forest, star-altar,
  grave-flowers, crypt-entrance, orc-head, warlock-hood, spooky-house, broken-wall, air-balloon,
  scroll-quill, oak-leaf, bow-arrow, wizard-face, person, hamburger-menu, rolling-dices,
  calendar, histogram, three-friends, shaking-hands

To add an icon, list it with its author in `frontend/scripts/build-icons.mjs`, run
`npm run icons`, and add it here.

## Font — IM Fell English (SIL OFL 1.1)

Headings use [IM Fell English](https://fonts.google.com/specimen/IM+Fell+English) by
Igino Marini, under the [SIL Open Font License 1.1](https://openfontlicense.org),
bundled through `@fontsource/im-fell-english`.

## Textures

The painted hex tiles (`frontend/src/art/tiles/`, one per built-in terrain and river tile)
were made for Marches by the project owner.

The paper grain (`frontend/src/art/paper.png`, `grain.png`) and the engraved terrain
hatching (`frontend/src/art/MapArt.tsx`) were made for Marches.

Map tile art from westmarches.games is not used anywhere in Marches.
