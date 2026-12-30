"""Druckansicht eines Angebots: ein in sich geschlossenes HTML-Blatt im Format A4.

Das Blatt ist fuer den Kunden. Es traegt seine CSP selbst (`CSP_BLATT`), laedt nichts von aussen,
und jeder Wert kommt nur ueber `_text` hinein, also als Text, nie als HTML; kein Wert steht in einem
Attribut, im Stil oder in einer Adresse. Grund einer Abweichung, Listenpreis, Absage- und Rueckzugsgrund
stehen nicht drauf.
"""
from __future__ import annotations

import html
from datetime import date

from spaces.abrechnung.geld import euro, menge_text, summe, zeilenbetrag
from spaces.abrechnung.modell import Angebot, Aussteller, Einheit, Zeile
from spaces.abrechnung.regeln import geschaeftstag

# Die CSP steht im Blatt selbst (Pipeline Teil E, Entscheidung 3): Der Kopf der HTTP-Antwort reist nicht mit,
# wenn Sales das Blatt weiterreicht (sales-auge druckt es als PDF). So bleibt es ueberall ohne Skript und Netz.
CSP_BLATT = "default-src 'none'; style-src 'unsafe-inline'"
# Ein fester Wert, kein Datum: Er steht ohne `_text` im Attribut (ohne Anfuehrungszeichen, <, > und &).

_EINHEIT: dict[Einheit, str] = {"stunde": "Std.", "einmalig": "einmalig", "monat": "Monat(e)"}

_STIL = """
@page { size: A4; margin: 20mm 20mm 22mm 25mm; }
* { box-sizing: border-box; }
html { background: #e8e8e4; }
body {
  margin: 0; padding: 24px 0; color: #1d1d1b;
  font: 10.5pt/1.45 -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
.blatt {
  width: 210mm; min-height: 297mm; margin: 0 auto; padding: 20mm 20mm 22mm 25mm;
  background: #fff; box-shadow: 0 1px 4px rgba(0, 0, 0, 0.18);
}
.kopf { display: flex; justify-content: space-between; gap: 12mm; }
.aussteller { text-align: right; font-size: 9.5pt; color: #4a4a46; }
.aussteller .name { font-size: 12pt; font-weight: 600; color: #1d1d1b; }
.anschrift { margin-top: 18mm; min-height: 36mm; width: 85mm; }
.absender {
  font-size: 7.5pt; color: #6b6b66; border-bottom: 0.5pt solid #9a9a94;
  padding-bottom: 1mm; margin-bottom: 3mm;
}
.empfaenger .name { font-weight: 600; }
.mitte { display: flex; justify-content: space-between; align-items: flex-end; margin: 10mm 0 6mm; }
h1 { margin: 0; font-size: 20pt; font-weight: 600; letter-spacing: 0.01em; }
.marke {
  display: inline-block; margin-left: 3mm; padding: 0.5mm 2.5mm; vertical-align: middle;
  font-size: 9pt; font-weight: 600; color: #8a5a00; border: 0.75pt solid #c9a24a; border-radius: 2mm;
}
.angaben { border-collapse: collapse; font-size: 9.5pt; }
.angaben th { text-align: left; font-weight: normal; color: #6b6b66; padding: 0 5mm 0 0; }
.angaben td { text-align: right; padding: 0; }
.posten { width: 100%; border-collapse: collapse; }
.posten th {
  text-align: left; font-size: 8.5pt; font-weight: 600; color: #4a4a46;
  text-transform: uppercase; letter-spacing: 0.04em;
  border-bottom: 0.75pt solid #1d1d1b; padding: 0 0 1.5mm;
}
.posten td { vertical-align: top; padding: 2.5mm 0; border-bottom: 0.5pt solid #d6d6d0; }
.posten .nr { width: 9mm; color: #6b6b66; }
.posten .zahl { text-align: right; white-space: nowrap; padding-left: 5mm; }
.posten .leistung .name { font-weight: 600; }
.posten .leistung .text { font-size: 9pt; color: #4a4a46; margin-top: 0.5mm; }
.posten tfoot td { border-bottom: none; border-top: 0.75pt solid #1d1d1b; font-weight: 600; font-size: 11pt; }
.rueckzug {
  margin: 0 0 8mm; padding: 2.5mm 4mm; font-weight: 600; color: #8a1c14;
  border: 0.75pt solid #c4554c; border-radius: 2mm;
}
.hinweis { margin-top: 8mm; font-size: 9.5pt; color: #4a4a46; }
.fuss {
  margin-top: 14mm; padding-top: 2mm; border-top: 0.5pt solid #d6d6d0;
  font-size: 8pt; color: #6b6b66;
}
@media print {
  html { background: none; }
  body { padding: 0; }
  .blatt { width: auto; min-height: 0; margin: 0; padding: 0; box-shadow: none; }
  .posten thead { display: table-header-group; }
  .posten tr, .hinweis, .fuss { break-inside: avoid; }
}
"""


def _text(wert: str) -> str:
    """Die eine Stelle, an der Daten ins Blatt kommen: als Text, nie als HTML."""
    return html.escape(wert, quote=True)


def _mehrzeilig(wert: str) -> str:
    """Erst schuetzen, dann wird jeder Zeilenumbruch zu <br>."""
    return "<br>".join(_text(teil) for teil in wert.splitlines())


def _datum(tag: date) -> str:
    return f"{tag.day:02d}.{tag.month:02d}.{tag.year:04d}"


def _menge(z: Zeile) -> str:
    """Einmalig mit Menge 1 heisst nur „einmalig“, mit anderer Menge „2 ×“; sonst Menge und Einheit."""
    if z.einheit == "einmalig":
        return "einmalig" if z.menge_hundertstel == 100 else f"{menge_text(z.menge_hundertstel)} ×"
    return f"{menge_text(z.menge_hundertstel)} {_EINHEIT[z.einheit]}"


def _posten(nr: int, z: Zeile) -> str:
    text = f'<div class="text">{_mehrzeilig(z.text)}</div>' if z.text.strip() else ""
    menge = _menge(z)
    betrag = zeilenbetrag(z.menge_hundertstel, z.einzelpreis_cent)
    return (
        "<tr>"
        f'<td class="nr">{_text(str(nr))}</td>'
        f'<td class="leistung"><div class="name">{_text(z.name)}</div>{text}</td>'
        f'<td class="zahl">{_text(menge)}</td>'
        f'<td class="zahl">{_text(euro(z.einzelpreis_cent))}</td>'
        f'<td class="zahl">{_text(euro(betrag))}</td>'
        "</tr>"
    )


def hinweis_html(text: str) -> str:
    """Eine kleine Seite mit nur diesem Satz: die Antwort der Druckansicht, wenn es kein Blatt gibt. Sie ist eine
    eigene Seite, kein Aufruf aus dem Skript, und braucht darum auch dann HTML."""
    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{CSP_BLATT}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Angebot</title>
<style>{_STIL}</style>
</head>
<body><main class="blatt"><p>{_text(text)}</p></main></body>
</html>
"""


def angebot_html(a: Angebot, aussteller: Aussteller, kunde_name: str, kunde_anschrift: str) -> str:
    """Das Angebot als vollstaendiges HTML-Dokument mit eingebettetem Stil.

    Ein Entwurf (noch ohne Nummer) zeigt den Kunden von heute aus `kunde_name` und
    `kunde_anschrift`; ein festgeschriebenes Angebot die beim Senden eingefrorenen Felder.
    """
    if a.nummer is None:
        name, anschrift = kunde_name, kunde_anschrift
        titel = "Angebot (Entwurf)"
        marke = '<span class="marke">Entwurf</span>'
        angaben = [("Nummer", "Entwurf"), ("Gültigkeit", f"{a.gueltig_tage} Tage ab Versand")]
    else:
        name, anschrift = a.empfaenger_name, a.empfaenger_anschrift
        titel = f"Angebot {a.nummer}"
        marke = ""
        angaben = [("Nummer", a.nummer)]
        if a.gesendet_am is not None:
            angaben.append(("Datum", _datum(geschaeftstag(a.gesendet_am))))
        if a.gueltig_bis is not None:
            angaben.append(("Gültig bis", _datum(a.gueltig_bis)))
    if aussteller.name.strip():
        titel = f"{titel} – {aussteller.name}"

    absender = " · ".join(
        _text(teil) for teil in [aussteller.name, *aussteller.anschrift.splitlines()] if teil.strip()
    )
    mail = f'<div class="mail">{_text(aussteller.mail)}</div>' if aussteller.mail.strip() else ""
    angaben_html = "".join(f"<tr><th>{_text(k)}</th><td>{_text(v)}</td></tr>" for k, v in angaben)
    posten = "".join(_posten(nr, z) for nr, z in enumerate(a.zeilen, start=1))
    rueckzug = ""
    if a.stand == "zurueckgezogen" and a.zurueckgezogen_am is not None:
        satz = f"Zurückgezogen am {_datum(geschaeftstag(a.zurueckgezogen_am))}. Dieses Angebot gilt nicht mehr."
        rueckzug = f'<p class="rueckzug">{_text(satz)}</p>\n'

    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{CSP_BLATT}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_text(titel)}</title>
<style>{_STIL}</style>
</head>
<body>
<main class="blatt">
{rueckzug}<header class="kopf">
<div class="anschrift">
<div class="absender">{absender}</div>
<div class="empfaenger"><div class="name">{_text(name)}</div><div>{_mehrzeilig(anschrift)}</div></div>
</div>
<div class="aussteller">
<div class="name">{_text(aussteller.name)}</div>
<div>{_mehrzeilig(aussteller.anschrift)}</div>
{mail}
</div>
</header>
<section class="mitte">
<h1>Angebot{marke}</h1>
<table class="angaben">{angaben_html}</table>
</section>
<table class="posten">
<thead><tr><th>Pos.</th><th>Leistung</th><th class="zahl">Menge</th><th class="zahl">Einzelpreis</th>\
<th class="zahl">Betrag</th></tr></thead>
<tbody>{posten}</tbody>
<tfoot><tr><td></td><td>Summe</td><td></td><td></td><td class="zahl">{_text(euro(summe(a.zeilen)))}</td></tr></tfoot>
</table>
<p class="hinweis">{_mehrzeilig(aussteller.hinweis)}</p>
<footer class="fuss">{absender}</footer>
</main>
</body>
</html>
"""
