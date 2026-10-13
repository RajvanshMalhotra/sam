// Selective hearing: is a line overheard in Trip/Date mode worth a closer listen? A fixed list of phrases we
// wrote (phrases.json), matched on the page's rough on-device transcript. A match only sends that line's
// audio to Prisma; Evon still decides. Cheap and predictable: a line with none of the phrases never leaves.
export class Hearing {
  static async load(url) { return new Hearing(await (await fetch(url)).json()); }

  constructor(phrases) {
    this.rules = ["occasion", "want", "preference"].map((kind) =>
      [kind, new RegExp(phrases[kind].join("|"), "iu")]);
  }

  // → { kind: "none" | "preference" | "want" | "occasion", trigger: bool, phrase: the words that matched }
  classify(text) {
    for (const [kind, rx] of this.rules) {
      const m = text.match(rx);
      if (m) return { kind, trigger: true, phrase: m[0] };
    }
    return { kind: "none", trigger: false, phrase: "" };
  }
}
