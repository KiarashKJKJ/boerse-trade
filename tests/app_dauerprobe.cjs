// Zwei Handys kaufen und verkaufen dieselbe Aktie immer wieder, mit kleinen zufälligen Pausen. Findet, was nur selten schiefgeht.
//
//   node tests/app_dauerprobe.cjs [chromium|webkit] [Sekunden] [ausfaelle]
//
// ausfaelle: Unterwegs gehen Tipps und Stände verloren, und immer wieder reißen alle Leitungen ab. Ankommen muss trotzdem jeder Kauf.
const playwright = require("playwright");
const { GERAET, attrappen, lageZeigen, umgebung } = require("./app_hilfen.cjs");

const [art = "chromium", sekunden = "60", probe = "1"] = process.argv.slice(2);
const FRIST = probe === "ausfaelle" ? 17000 : 9000; // ms: Zweimal schickt die App nach, jeweils nach 5 Sekunden. Eine neue Leitung braucht 3
const pause = (s, hoechstens = 250) => s.waitForTimeout(Math.random() * hoechstens);
const tippe = (ziel) => ziel.click({ delay: Math.random() * 150 }); // so lange liegt ein Finger auf dem Knopf

let abbruch = () => {}; // was bei einem Abbruch noch zu zeigen ist
(async () => {
  process.env.DAUERPROBE = probe; // so viele Fragen stellt kein Mensch: Das System soll sie trotzdem alle annehmen
  const u = await umgebung(), ende = Date.now() + sekunden * 1000, zeiten = [];
  const browser = await playwright[art].launch(art === "chromium" ? { channel: "chromium", args: ["--no-proxy-server"] } : {});
  let gekauft = 0, fehlt = 0;
  abbruch = () => { console.log(`Nach ${gekauft} Käufen, ${((Date.now() / 1000) % 1000).toFixed(2)}:`); return lageZeigen(browser, u); };
  const handy = async (farbe) => {
    const s = await (await browser.newContext({ ...GERAET, colorScheme: farbe })).newPage();
    await s.context().addInitScript(attrappen, { standalone: true, push: false });
    await s.goto(u.adresse);
    await s.getByLabel("Dein Code").fill(u.code);
    await s.getByRole("button", { name: "Weiter" }).click();
    await s.getByRole("button", { name: /Später|Los geht/ }).click();
    await s.locator(".trade").first().waitFor();
    return s;
  };
  const knopf = (s, name) => s.locator("#inhalt").getByRole("button", { name, exact: true });
  /** Kam die Bestätigung schnell? Wenn nicht: zeigen, wo es hängt, und noch etwas warten. */
  const kommt = async (was, ziel) => {
    const beginn = Date.now();
    if (await ziel.waitFor({ timeout: FRIST }).then(() => true, () => false)) return zeiten.push(Date.now() - beginn);
    fehlt += 1;
    console.log(`❌ ${was}: nach ${FRIST / 1000} Sekunden nicht bestätigt`);
    await lageZeigen(browser, u);
    await ziel.waitFor({ timeout: 20000 });
  };
  const kaufen = async (s, wer, isin, text) => {
    if (Math.random() < 0.3) await s.reload(); // die App frisch geöffnet, und gleich geht es los
    const zu = (wohin) => s.evaluate((wohin) => { location.hash = wohin; }, wohin);
    await zu(Math.random() < 0.5 ? "start" : "aktien");
    await pause(s, 80);
    await zu("aktie=NVDA");
    await s.getByLabel("ISIN aus Trade Republic", { exact: true }).fill(isin);
    await s.getByText(text).waitFor({ timeout: 26000 });
    await pause(s);
    await tippe(knopf(s, "✅ Ich bin drin"));
    await kommt(`${wer}: Kauf`, knopf(s, "❌ Bin raus"));
    gekauft += 1;
  };
  const verkaufen = async (s, wer) => {
    await pause(s);
    await tippe(knopf(s, "❌ Bin raus"));
    await kommt(`${wer}: Verkauf`, s.getByRole("heading", { name: "Dein Schein" }));
  };
  const [ich, freund] = [await handy("light"), await handy("dark")];
  if (probe === "ausfaelle") setInterval(() => u.befehl("abreissen"), 11000);
  while (Date.now() < ende) {
    if (Math.random() < 0.5) await kaufen(freund, "Freund", "DE000TEST025", "Nvidia Short von UBS").then(() => kaufen(ich, "ich", "DE000TEST017", "Nvidia Long von HSBC"));
    else await Promise.all([kaufen(freund, "Freund", "DE000TEST025", "Nvidia Short von UBS"), kaufen(ich, "ich", "DE000TEST017", "Nvidia Long von HSBC")]);
    if (Math.random() < 0.5) await verkaufen(ich, "ich").then(() => verkaufen(freund, "Freund"));
    else await Promise.all([verkaufen(ich, "ich"), verkaufen(freund, "Freund")]);
  }
  zeiten.sort((a, b) => a - b);
  console.log(`${fehlt ? "❌" : "✅"} ${gekauft} Käufe und Verkäufe, ${fehlt} ohne Bestätigung · meist nach ${zeiten[zeiten.length >> 1]} ms, spätestens nach ${zeiten.at(-1)} ms`);
  await browser.close();
  process.exit(fehlt ? 1 : 0);
})().catch(async (e) => { console.error("ABBRUCH", e); await abbruch(); process.exit(2); });
