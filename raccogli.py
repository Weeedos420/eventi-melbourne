#!/usr/bin/env python3
"""Raccoglie gli eventi di Melbourne e del Victoria per i prossimi 8 giorni
e li salva in eventi.json (letto da index.html).

Fonti: Eventbrite, Moshtix, Beat gig guide, Eventfinda, Concrete Playground,
e i cinema Astor, ACMI, Palace, Lido, Classic, Cameo.
Uso: python3 raccogli.py
"""
import html, json, re, sys, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Australia/Melbourne")
OGGI = datetime.now(TZ).date()
FINE = OGGI + timedelta(days=7)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
OUT = Path(__file__).with_name("eventi.json")
eventi, errori = [], []


def get(url, pausa=1.5):
    """Scarica una pagina; aspetta e riprova se il sito dice "troppe richieste". 404 = pagina vuota."""
    for tentativo in range(5):
        time.sleep(pausa)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-AU"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return ""
            if ex.code != 429 or tentativo == 4:
                raise
            time.sleep(30 * (tentativo + 1))


def testo(s):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or ""))).strip()


def aggiungi(src, titolo, inizio, fine=None, ora="", luogo="", zona="", prezzo="", url="", tag="",
             desc="", addr="", art=None, eta=""):
    """inizio/fine: date. Scarta ciò che non tocca la finestra OGGI..FINE.
    desc = descrizione breve, addr = indirizzo, art = artisti, eta = età minima."""
    fine = fine or inizio
    if fine < OGGI or inizio > FINE:
        return
    ev = {"t": testo(titolo), "d": inizio.isoformat(), "e": fine.isoformat(), "h": ora,
          "v": testo(luogo), "z": testo(zona), "p": prezzo, "u": url, "src": src, "tag": testo(tag)}
    for k, v in (("desc", testo(desc)[:400]), ("addr", testo(addr)), ("eta", eta)):
        if v:
            ev[k] = v
    if art:
        ev["a"] = [testo(a) for a in art][:6]
    eventi.append(ev)


def fonte(nome):
    def deco(f):
        def run():
            n = len(eventi)
            try:
                f()
            except Exception as ex:
                errori.append(f"{nome}: {ex}")
            print(f"{nome}: {len(eventi) - n} eventi", file=sys.stderr)
        return run
    return deco


@fonte("Eventbrite")
def eventbrite():
    visti = 0
    for pag in range(1, 60):
        h = get(f"https://www.eventbrite.com.au/d/australia--victoria/events--custom-date/"
                f"?start_date={OGGI}&end_date={FINE}&page={pag}", pausa=3)
        m = re.search(r"__SERVER_DATA__ = (\{.*?\});\n", h, re.S)
        if not m:
            break
        ev = json.loads(m.group(1))["search_data"]["events"]
        for x in ev["results"]:
            if x.get("is_online_event"):
                continue
            v = x.get("primary_venue") or {}
            ta = x.get("ticket_availability") or {}
            prezzo = "Gratis" if ta.get("is_free") else (ta.get("minimum_ticket_price") or {}).get("display", "")
            tags = " ".join(t.get("display_name", "") for t in x.get("tags", []))
            cat_eb = next((t["display_name"] for t in x.get("tags", []) if t.get("prefix") == "EventbriteCategory"), "")
            tags = f"EBCAT={cat_eb}| {tags}"
            aggiungi("Eventbrite", x["name"], date.fromisoformat(x["start_date"]),
                     date.fromisoformat(x.get("end_date") or x["start_date"]), x.get("start_time", ""),
                     v.get("name", ""), (v.get("address") or {}).get("city", ""), prezzo, x["url"], tags,
                     desc=x.get("summary") or "", addr=(v.get("address") or {}).get("localized_address_display", ""))
        visti += len(ev["results"])
        if pag >= ev["pagination"]["page_count"]:
            break


@fonte("Moshtix")
def moshtix():
    f = lambda d: d.strftime("%d %b %Y").replace(" ", "%20")
    for pag in range(1, 40):
        h = get(f"https://www.moshtix.com.au/v2/search?query=&StateId=7&FromDate={f(OGGI)}&ToDate={f(FINE)}&Page={pag}")
        lds = re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)
        if not lds:
            break
        for l in lds:
            for x in json.loads(l):
                s = datetime.fromisoformat(x["startDate"])
                e = datetime.fromisoformat(x["endDate"]) if x.get("endDate") else s
                loc = x.get("location") or {}
                off = (x.get("offers") or [{}])[0]
                prezzo = f"${float(off['price']):.0f}" if off.get("price") else ""
                aggiungi("Moshtix", x["name"], s.date(), max(s.date(), (e - timedelta(hours=6)).date()),
                         s.strftime("%H:%M"), loc.get("name", ""), (loc.get("address") or {}).get("addressLocality", ""),
                         prezzo, x.get("url", ""), x.get("@type", ""),
                         addr=", ".join(filter(None, [(loc.get("address") or {}).get("streetAddress"),
                                                      (loc.get("address") or {}).get("addressLocality")])),
                         art=[a["name"] for a in x.get("performers") or []
                              if a.get("name") and a["name"].lower() not in loc.get("name", "").lower()],
                         eta=x.get("typicalAgeRange") or "")
        if f"Page={pag + 1}" not in h:
            break


@fonte("Beat")
def beat():
    for pag in range(1, 25):
        h = get("https://beat.com.au/gig-guide/" + (f"page/{pag}/" if pag > 1 else ""))
        carte = h.split('<div class="gig-card">')[1:]
        if not carte:
            break
        oltre = 0
        for c in carte:
            dt = re.search(r'class="gig-date">(.*?)</div>', c)
            if not dt:
                continue
            ini = datetime.strptime(dt.group(1).strip().title(), "%a %d %b %Y").date()
            fe = re.search(r'class="gig-end-date">\s*-\s*(.*?)</div>', c)
            fin = datetime.strptime(fe.group(1).strip().title(), "%a %d %b %Y").date() if fe else ini
            t = re.search(r'class="gig-title"><a href="([^"]+)">(.*?)</a>', c, re.S)
            loc = re.search(r'class="gig-location">(.*?)</div>', c, re.S)
            pr = re.search(r'class="gig-price">(.*?)</div>', c, re.S)
            tags = " ".join(re.findall(r'<span class="badge">(.*?)</span>', c))
            gen = re.search(r'class="gig-genre">(.*?)</div>', c, re.S)
            if ini > FINE and "featured-badge" not in c:
                oltre += 1
            if t:
                aggiungi("Beat", t.group(2), ini, fin, "", testo(loc.group(1)) if loc else "", "",
                         testo(pr.group(1)) if pr else "", t.group(1), tags + " " + (testo(gen.group(1)) if gen else ""),
                         desc="Generi: " + ", ".join(testo(gen.group(1)).split()) if gen else "")
        if oltre > 10:
            break


@fonte("Eventfinda")
def eventfinda():
    for pag in range(1, 30):
        h = get("https://www.eventfinda.com.au/whatson/events/victoria" + (f"/page/{pag}" if pag > 1 else ""))
        carte = re.split(r'<div class="card h-event', h)[1:]
        if not carte:
            break
        oltre = 0
        for c in carte:
            t = re.search(r'<a href="([^"]+)" class="url summary">(.*?)</a>', c, re.S)
            ds = re.search(r'value-title" title="([^"]+)"', c)
            if not (t and ds):
                continue
            s = datetime.fromisoformat(ds.group(1)).astimezone(TZ)
            loc = re.search(r'class="location">(.*?)</a>,?\s*([^,<&]*)', c, re.S)
            cat = re.search(r'class="category">(.*?)</span>', c)
            if s.date() > FINE:
                oltre += 1
            # Eventfinda mostra la data d'inizio della serie: se è già iniziata la segniamo "in corso" per la settimana
            ini, fin, ora = (s.date(), s.date(), s.strftime("%H:%M")) if s.date() >= OGGI else (OGGI, FINE, "")
            aggiungi("Eventfinda", t.group(2), ini, fin, ora, loc.group(1) if loc else "", loc.group(2) if loc else "",
                     "", "https://www.eventfinda.com.au" + t.group(1), cat.group(1) if cat else "")
        if oltre > 15:
            break


@fonte("Concrete Playground")
def concrete():
    for pag in range(1, 6):
        h = get("https://concreteplayground.com/melbourne/events" + (f"/page/{pag}" if pag > 1 else ""))
        lds = re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', h, re.S)
        n = 0
        for l in lds:
            try:
                x = json.loads(l)
            except ValueError:
                continue
            if not isinstance(x, dict) or x.get("@type") != "Event":
                continue
            n += 1
            s = x["startDate"][:10]
            ora = x["startDate"][11:16] if "T" in x["startDate"] else ""
            loc = x.get("location") or {}
            ad = loc.get("address") if isinstance(loc.get("address"), dict) else {}
            off = x.get("offers") if isinstance(x.get("offers"), dict) else {}
            prezzo = "Gratis" if str(off.get("price", "")) in ("0", "0.00") else (f"${off['price']}" if off.get("price") else "")
            aggiungi("Concrete Playground", x["name"], date.fromisoformat(s),
                     date.fromisoformat((x.get("endDate") or s)[:10]), ora, loc.get("name", ""),
                     ad.get("addressLocality", ""), prezzo, x.get("@id") or x.get("url", ""), "",
                     desc=x.get("description", ""), addr=ad.get("name") or ad.get("streetAddress", ""))
        if not n:
            break


# ---------- cinema ----------
CINEMA_SRC = ("Astor", "ACMI", "Palace", "Lido", "Classic", "Cameo")


@fonte("Astor")
def astor():
    ics = get("https://www.astortheatre.net.au/?feed=astor-calendar")
    for blocco in ics.split("BEGIN:VEVENT")[1:]:
        campo = lambda k: (re.search(rf"^{k}[^:\n]*:(.*)$", blocco, re.M) or [None, ""])[1].strip()
        s = datetime.strptime(campo("DTSTART"), "%Y%m%dT%H%M%S")
        titolo = campo("SUMMARY").replace("\\,", ",")
        mu = re.search(r"-(\d\d)(\d\d)$", campo("URL"))  # l'ora nell'indirizzo della sessione è quella giusta
        ora = f"{mu.group(1)}:{mu.group(2)}" if mu else s.strftime("%H:%M")
        aggiungi("Astor", titolo, s.date(), s.date(), ora, "The Astor Theatre", "St Kilda", "",
                 campo("URL"), "film", addr="Cnr Chapel St & Dandenong Rd, St Kilda",
                 desc="Proiezione al cinema Astor (sala storica del 1936)")


@fonte("ACMI")
def acmi():
    h = get(f"https://www.acmi.net.au/whats-on/?what=film&when_start={OGGI}&when_end={FINE}")
    i = h.find("window.__NUXT__")
    m = re.match(r"window\.__NUXT__=\(function\(([^)]*)\)\{return (.*)\}\((.*)\)\);?\s*$", h[i:h.find("</script>", i)], re.S)
    # dati compressi di Nuxt: i valori sono negli argomenti della funzione; li leggiamo senza eseguire codice
    V = dict(zip(m.group(1).split(","), json.loads("[" + m.group(3).replace("void 0", "null") + "]")))
    TOK = r'("(?:[^"\\]|\\.)*"|[\w$.\-]+)'
    val = lambda x: json.loads(x) if x.startswith('"') else V.get(x, x)
    for p in m.group(2).split("start_datetime:")[1:]:
        tipo = re.search(r"event_type:\{id:[^,]+,name:" + TOK, p)
        t = re.search(r"event:\{id:[^,]+,title:" + TOK + ",url:" + TOK, p)
        if not t or not tipo or val(tipo.group(1)) == "Exhibition":
            continue
        s = datetime.fromisoformat(val(re.match(TOK, p).group(1))).astimezone(TZ)
        pu = re.search(r"purchase_url:" + TOK, p)
        url = (val(pu.group(1)) if pu else "") or "https://www.acmi.net.au" + val(t.group(2))
        aggiungi("ACMI", val(t.group(1)), s.date(), s.date(), s.strftime("%H:%M"), "ACMI", "Federation Square", "",
                 url, "film" if val(tipo.group(1)) == "Film" else val(tipo.group(1)),
                 addr="Federation Square, Flinders St, Melbourne",
                 desc=f"{val(tipo.group(1))} · scheda: https://www.acmi.net.au{val(t.group(2))}")


PALACE_MELB = re.compile(r"Balwyn|Brighton Bay|Church Street|Como|Westgarth|Kino|Pentridge|Astor|Penny Lane|Dendy", re.I)


@fonte("Palace")
def palace():
    h = get("https://www.palacecinemas.com.au/events")
    d = json.loads(re.search(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S).group(1))
    evs = []

    def walk(o):
        if isinstance(o, dict):
            if "eventId" in o and "endDateTime" in o:
                evs.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(d)
    for e in evs:
        sale = [c for c in e.get("participatingCinemas") or [] if PALACE_MELB.search(c)]
        if not sale or not e.get("title") or not e.get("endDateTime") or e.get("isOffer") or e.get("isCompetition") \
                or re.search(r"giveaway|competition|offer", e["title"], re.I):
            continue
        fine = datetime.strptime(e["endDateTime"], "%d/%m/%Y %H:%M")
        aggiungi("Palace", e["title"], fine.date(), fine.date(), fine.strftime("%H:%M") if fine.hour else "",
                 sale[0] if len(sale) == 1 else f"{len(sale)} cinema Palace", "", "",
                 f"https://www.palacecinemas.com.au/events/{e['slug']}", "film",
                 desc=" · ".join(filter(None, [e.get("dates"), e.get("caption"), "Sale: " + ", ".join(sale)])))


SALE_MS = [("Lido", "https://www.lidocinemas.com.au", "Lido Cinemas", "Hawthorn", "675 Glenferrie Rd, Hawthorn"),
           ("Classic", "https://www.classiccinemas.com.au", "Classic Cinemas", "Elsternwick", "9 Gordon St, Elsternwick"),
           ("Cameo", "https://www.cameocinemas.com.au", "Cameo Cinemas", "Belgrave", "1628 Burwood Hwy, Belgrave")]


def moving_story(src, base, sala, zona, addr):
    h = get(base + "/events")
    for c in h.split('<div class="Markup Event')[1:]:
        a = re.search(r'<a href="(/events/[^"]+)"', c)
        dt = re.search(r'class="Date">\s*<span class="Text">([^<]+)</span>', c)
        t = re.search(r'class="Title">(.*?)</span>', c, re.S)
        if not (a and dt and t):
            continue
        try:
            g = datetime.strptime(dt.group(1).strip() + f" {OGGI.year}", "%d %b %Y").date()
        except ValueError:
            continue
        if g < OGGI - timedelta(days=60):
            g = g.replace(year=g.year + 1)
        att = re.search(r'class="Attribute">(.*?)</span>', c)
        ds = re.search(r'class="Description">(.*?)</p>', c, re.S)
        aggiungi(src, t.group(1), g, g, "", sala, zona, "", base + a.group(1),
                 "film " + (att.group(1) if att else ""), desc=ds.group(1) if ds else "", addr=addr)


def _crea_ms(args):
    @fonte(args[0])
    def f():
        moving_story(*args)
    return f


SALE_FUNZ = [_crea_ms(a) for a in SALE_MS]


# ---------- categorie ----------
CATEGORIE = [  # (id, parole chiave) — vince la prima che combacia
    ("moda", r"fashion|runway|catwalk|couture|streetwear|sample sale|designer sale|warehouse sale|\bstylist|personal styling|\bmodelling|model casting|lookbook|thrift|vintage clothing|clothes swap|\bvamff\b"),
    ("crafting", r"jewell?ery|sewing|\bknit|crochet|embroider|macram|weaving|pottery|ceramic|\bclay\b|wheel throwing|hand.?building|candle.?making|candle (workshop|pouring)|soap making|wreath|floristry|flower arranging|terrarium|leather|woodwork|mosaic|printmaking|screen.?print|linocut|bookbinding|journal making|\bresin\b|tufting|calligraphy|origami|kintsugi|glass.?blowing|stained glass|\bdiy\b|\bcrafts\b|crafting|craft (workshop|class|night|session)|make your own"),
    ("club", r"techno|\bhouse\b|\brave\b|\bdj\b|\bdjs\b|nightclub|club night|\bedm\b|electronic|drum ?(and|&|n) ?bass|\bdnb\b|trance|\bb2b\b|warehouse|hardstyle|disco|afterparty|after party|day party|nightlife"),
    ("classica", r"orchestra|symphon|\bmso\b|quartet|philharmon|\bopera\b|choir|chamber music|chamber orchestra|classical|recital|baroque|concerto|chorale|carols|organ recital|piano trio"),
    ("cinema", r"\bfilm\b|cinema|screening|\bmovie|outdoor cinema|documentary|premiere"),
    ("vino", r"\bwine|tasting|\bvino\b|winery|vineyard|\bbeer|brewery|brewing|\bgin\b|whisk|cocktail|degustation|cellar door|\bsake\b|food|dinner|lunch|brunch|feast|supper|long table|food & drink|drink|distill|cheese|chef|bbq|barbecue|picnic"),
    ("teatro", r"theatre|theater|comedy|comedian|stand.?up|musical|improv|cabaret|burlesque|\bdrag\b|circus|\bdance\b|ballet|performing|spoken word|poetry|magic|panto"),
    ("arte", r"exhibition|gallery|\bart\b|\barts\b|museum|\bngv\b|design|photography|installation|visual|sculpture"),
    ("mercati", r"market|\bfair\b|\bexpo\b|bazaar|pop.?up|makers|vintage|sale\b"),
    ("sport", r"\brun\b|running|yoga|fitness|sport|cricket|football|\bafl\b|tennis|\bhike|walk|cycling|swim|pilates|boxing|marathon|surf|races?\b|racing|golf|basketball"),
    ("corsi", r"workshop|class\b|classes|course|lesson|masterclass|training|seminar|conference|networking|talk|forum|meetup|hobbies|business"),
    ("famiglia", r"kids|children|family|school holiday|play school|toddler"),
    ("live", r"music|\blive\b|\bgig|band|concert|\btour\b|acoustic|open mic|jazz|blues|rock|punk|metal|indie|folk|country|hip hop|soul|funk|r&b|singer|songwriter|album|launch|ep launch|karaoke|musicevent|festival"),
]


EB_CAT = {"Food & Drink": "vino", "Film, Media & Entertainment": "cinema", "Performing & Visual Arts": "teatro",
          "Sports & Fitness": "sport", "Travel & Outdoor": "sport", "Health & Wellness": "sport",
          "Family & Education": "famiglia", "School Activities": "famiglia", "Business & Professional": "corsi",
          "Science & Technology": "corsi", "Hobbies & Special Interest": "corsi", "Fashion & Beauty": "moda",
          "Community & Culture": "altro", "Charity & Causes": "altro", "Government & Politics": "corsi",
          "Religion & Spirituality": "altro", "Home & Lifestyle": "altro", "Seasonal & Holiday": "altro",
          "Auto, Boat & Air": "altro", "Other": "altro"}


def categoria(ev):
    # cinema: resta Cinema salvo serate comedy/jazz/musica dal vivo nelle sale
    if ev["src"] in CINEMA_SRC:
        segni = ev["tag"] + " " + ev["t"]
        if re.search(r"lido comedy|comedy night|stand.?up|comedian|trivia", segni, re.I):
            return "teatro"
        if re.search(r"jazz room|\bjazz\b|live music|in concert", segni, re.I):
            return "live"
        return "cinema"
    # 1) titolo  2) categoria ufficiale Eventbrite  3) altri tag  4) nome del locale
    for cid, rx in CATEGORIE:
        if re.search(rx, ev["t"].lower()):
            return cid
    m = re.match(r"EBCAT=([^|]*)\|", ev["tag"])
    if m and m.group(1):
        if m.group(1) == "Music":
            return "club" if re.search(dict(CATEGORIE)["club"], ev["tag"].lower()) else "live"
        if m.group(1) in EB_CAT:
            return EB_CAT[m.group(1)]
    for testo_ in (ev["tag"], ev["v"]):
        for cid, rx in CATEGORIE:
            if re.search(rx, testo_.lower()):
                return cid
    return "live" if ev["src"] in ("Moshtix", "Beat") else "altro"


NON_ARTISTA = re.compile(r"\b(tour|show|night|nights|party|presents?|launch|festival|christmas|xmas|melbourne|event|"
                         r"concert|celebration|edition|season|series|session|sessions|nye|new year|end of year|"
                         r"the best of|tribute to|live at|residency|club|special|anniversary|birthday|sunday|saturday|friday)\b", re.I)


def artisti_dal_titolo(t):
    t = re.sub(r"\((usa|uk|us|nz|aus|ger|fr|jpn|can|ita|nl|be|swe|ie)\)|[\[\]]|\b20\d\d\b", " ", t, flags=re.I)
    t = re.sub(r"^(an evening with|a night with|live:|presents:?)\s+", "", t.strip(), flags=re.I)
    t = re.split(r"\s[-–|:]\s|\s+(?:at|@|live at|in concert)\s+", t, flags=re.I)[0]
    pezzi = re.split(r"\s+(?:w/?|with|feat\.?|ft\.?|featuring|support(?:ed by)?|\+|x|b2b|&|and|vs\.?)\s+|\s*[,/+]\s*", t, flags=re.I)
    out = []
    for p in pezzi:
        p = re.sub(r"\s+", " ", NON_ARTISTA.sub(" ", p)).strip(" .!'\"")
        if 1 < len(p) <= 40 and len(p.split()) <= 5:
            out.append(p)
    return out[:4]


def chiave(ev):
    return re.sub(r"[^a-z0-9]", "", ev["t"].lower())[:28] + ev["d"]


if __name__ == "__main__":
    for f in (eventbrite, moshtix, beat, eventfinda, concrete, astor, acmi, palace, *SALE_FUNZ):
        f()
    unici = {}
    for ev in eventi:
        k = chiave(ev)
        if k not in unici or (not unici[k]["h"] and ev["h"]):
            unici[k] = ev
    out = []
    for ev in unici.values():
        ev["c"] = categoria(ev)
        if ev["c"] in ("live", "club", "classica") and not ev.get("a") and ev["src"] not in CINEMA_SRC:
            a = artisti_dal_titolo(ev["t"])
            if a:
                ev["a"] = a
        del ev["tag"]
        out.append(ev)
    out.sort(key=lambda e: (e["d"], e["h"] or "99", e["t"]))
    OUT.write_text(json.dumps({"aggiornato": datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), "dal": OGGI.isoformat(),
                               "al": FINE.isoformat(), "errori": errori, "eventi": out}, ensure_ascii=False, indent=0))
    print(f"Totale: {len(out)} eventi unici ({OGGI} → {FINE}). Errori: {errori or 'nessuno'}", file=sys.stderr)
