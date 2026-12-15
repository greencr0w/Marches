import { Link } from "react-router-dom";
import { GameIconSvg } from "../art/MapArt";
import { type GameIcon, ICON_AUTHORS } from "../art/gameIcons.generated";

const AUTHORS: Record<string, { name: string; url: string }> = {
  lorc: { name: "Lorc", url: "https://lorcblog.blogspot.com" },
  delapouite: { name: "Delapouite", url: "https://delapouite.com" },
};

/** Attribution for the open-licence art and fonts bundled with Marches. Keep in step
 *  with CREDITS.md at the repository root. */
export default function CreditsPage() {
  const byAuthor = new Map<string, GameIcon[]>();
  for (const [icon, author] of Object.entries(ICON_AUTHORS) as [GameIcon, string][])
    byAuthor.set(author, [...(byAuthor.get(author) ?? []), icon]);

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <header className="flex items-center justify-between">
        <h1 className="text-3xl">Credits</h1>
        <Link to="/" className="btn">
          Back
        </Link>
      </header>

      <section className="card space-y-3">
        <h2 className="text-xl">Icons and map art</h2>
        <p className="text-sm">
          Terrain, marker and interface icons are from{" "}
          <a className="underline hover:text-moss-700" href="https://game-icons.net" target="_blank" rel="noreferrer">
            game-icons.net
          </a>
          , licensed under{" "}
          <a
            className="underline hover:text-moss-700"
            href="https://creativecommons.org/licenses/by/3.0/"
            target="_blank"
            rel="noreferrer"
          >
            CC BY 3.0
          </a>
          . Marches recolours them to match your theme.
        </p>
        {[...byAuthor.entries()].map(([author, icons]) => (
          <div key={author}>
            <h3 className="text-lg">
              {AUTHORS[author] ? (
                <a className="underline hover:text-moss-700" href={AUTHORS[author].url} target="_blank" rel="noreferrer">
                  {AUTHORS[author].name}
                </a>
              ) : (
                author
              )}
            </h3>
            <ul className="mt-1 flex flex-wrap gap-2">
              {icons.map((i) => (
                <li key={i} className="flex items-center gap-1 rounded border border-ink-700/20 px-1.5 py-0.5 text-xs" title={i}>
                  <GameIconSvg name={i} className="h-4 w-4" />
                  {i}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>

      <section className="card space-y-2">
        <h2 className="text-xl">Fonts</h2>
        <p className="text-sm">
          Headings use{" "}
          <a
            className="underline hover:text-moss-700"
            href="https://fonts.google.com/specimen/IM+Fell+English"
            target="_blank"
            rel="noreferrer"
          >
            IM Fell English
          </a>{" "}
          by Igino Marini, licensed under the{" "}
          <a className="underline hover:text-moss-700" href="https://openfontlicense.org" target="_blank" rel="noreferrer">
            SIL Open Font License 1.1
          </a>
          .
        </p>
      </section>

      <section className="card space-y-2">
        <h2 className="text-xl">Textures</h2>
        <p className="text-sm">The paper grain and engraved terrain hatching were made for Marches and ship under its own licence.</p>
      </section>
    </div>
  );
}
