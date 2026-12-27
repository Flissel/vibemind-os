"""Anrede im Sprechtext: gezaehlt wird nur Eindeutiges, ein Fehlalarm kostet eine zweite Frage an das Modell."""
import time

import pytest

from spaces.marketing.claw.video_anrede import ANFANG, TEXT_MAX, anrede_fehler, wunsch_nennt_anrede


@pytest.mark.parametrize("text", [
    "Du sparst Zeit.", "Das hilft dir.", "Prüfe deine Liste.", "Das gehört euch.", "Mit eurem Team.",
    "Das bringt dich weiter.", "Euer Team spart Zeit.", "Die Liste ist deins.", "Hier siehst du's.",
    "„Alles fertig?“ Dann hast du Zeit.", "Kannst du Excel?", "Wenn du Montag startest, reicht das.",
    "Das Programm, das Du nutzt.", "Das Programm, mit dem Du arbeitest.", "Das Programm, das du nutzt."])
def test_sie_verbietet_du(text):
    assert anrede_fehler(text, "sie")


@pytest.mark.parametrize("text", [
    "So sparen Sie Zeit.", "Das hilft Ihnen.", "Öffnen Sie Ihre Liste.", "Wir zeigen Ihrem Team den Weg.",
    "Das ist gut. So sparen Sie Zeit.", "Unser Tipp: Öffnen Sie die Liste.", "Das Programm, das Sie nutzen.",
    "Klicken Sie auf „Weiter“.", "Das Programm „Muster“ hilft Ihnen.", "Nehmen Sie z. B. die Liste.",
    "Das Team pflegt z. B. Ihre Liste.", "Das Team prüft alles, d.h. Ihre Liste und den Plan.",
    "Der Plan, mit dem Sie starten.", "Das spart Zeit; so haben Sie mehr davon.", "Das Beste – hier sparen Sie Zeit.",
    "Der 27\" große Schirm hilft. Er zeigt \"alles\" und nützt Ihnen."])
def test_du_verbietet_sie(text):
    assert anrede_fehler(text, "du")


@pytest.mark.parametrize("text,anrede", [
    ("Sie spart Zeit.", "du"), ("Das ist gut. Ihre Arbeit bleibt.", "du"), ("Fazit: Sie hält.", "du"),
    ("Er fragt: „Haben Sie Zeit?“", "du"), ("Sie fragt: „Hast du Zeit?“", "sie"),
    ("Die Firma und ihr Team.", "sie"), ("Das Duell dauert.", "sie"), ("Die Software deinstallieren.", "sie"),
    # Satzanfang nach jedem Zeichen, das einen Satz beenden oder eroeffnen kann
    ("Warum? Sie hält.", "du"), ("Fertig! Ihnen fehlt nichts.", "du"), ("Und dann … Sie hält.", "du"),
    ("Und dann... Sie hält.", "du"), ("Die Liste\nSie ist fertig.", "du"), ("- Sie ist fertig.", "du"),
    ("Das ist gut. – Sie hält.", "du"), ("Die Liste (Sie ist neu.) hält.", "du"), ("(Fertig.) Sie hält.", "du"),
    ("Er sagt „Fertig.“ Sie nickt.", "du"), ("Er sagt \"Fertig.\" Ihre Liste steht.", "du"),
    ("Das kostet nichts usw. Ihre Liste bleibt.", "du"), ("Im Plan steht sie, ihr Team und ihnen.", "du"),
    # woertliche Rede in jeder ueblichen Form, auch mit falschem oder fehlendem Schlusszeichen
    ("Er fragt: \"Haben Sie Zeit?\"", "du"), ("Er fragt: »Haben Sie Zeit?«", "du"),
    ("Er fragt: «Haben Sie Zeit?»", "du"),
    ("Er fragt: ‚Haben Sie Zeit?‘", "du"), ("Er fragt: „Haben Sie Zeit?\" Dann geht er.", "du"),
    ("Er fragt: “Haben Sie Zeit?” Dann geht er.", "du"), ("Er fragt: 'Haben Sie Zeit?' Dann geht er.", "du"),
    ("Er fragt: ‚Wie geht’s Ihnen?‘", "du"), ("Er fragt: „Haben Sie Zeit?", "du"),
    ("Er fragt: „Sagt Herr Muster ‚nein‘, wenn Sie fragen?“", "du"),
    ("Der 27\" große Schirm steht. Er fragt: \"Haben Sie Zeit?\"", "du"),
    # Woerter, Namen und feste Wendungen
    ("Die Produkte, das Studium und die Dusche.", "sie"), ("Der Direktor dirigiert mit Dirk.", "sie"),
    ("Europa und das Euter, neun Euro.", "sie"), ("Die Seite dein-konto.de und www.du.example öffnen.", "sie"),
    ("Schreib an info@dein.example.", "sie"), ("Im Kollegium gilt die Du-Form.", "sie"),
    ("Das Team ist per Du.", "sie"), ("Alle sind auf Du und Du.", "sie"), ("Wir bleiben beim Sie.", "du"),
    ("Das Team ist per Sie.", "du"), ("Es geht um Mein und Dein.", "sie"),
    ("Der Kurs im Café du Nord.", "sie"), ("Die Sieger und das Sieb.", "du"), ("In Ihringen steht das Haus.", "du"),
    ("Die DU-Versicherung zahlt.", "sie"),
    # du und Sie als Hauptwort
    ("Die Chefin will dem Team das Du anbieten.", "sie"), ("Aus dem Du wird ein Sie.", "sie"),
    ("Aus dem Du wird ein Sie.", "du"), ("Das Du ist hier üblich.", "sie"), ("Alle wollen, dass das Du gilt.", "sie"),
    ("Die Chefin will dem Team das Sie anbieten.", "du"),
    # nach Semikolon und freistehendem Strich schreibt das Modell auch falsch gross weiter
    ("Die Liste hilft; Sie spart Zeit.", "du"), ("Die Liste hilft – Sie spart Zeit.", "du"),
    ("Die Liste hilft - Ihre Pflege kostet wenig.", "du"), ("Die Liste hilft — Sie spart Zeit.", "du")])
def test_kein_fehlalarm(text, anrede):
    assert anrede_fehler(text, anrede) == []


def test_hoechstens_ein_satz_mit_erstem_wort_und_form():
    f = anrede_fehler("Prüfe deine Liste. Das hilft dir.", "sie")
    assert len(f) == 1 and f[0].startswith(ANFANG) and "„deine“" in f[0] and "dir" not in f[0] and "Ihnen" in f[0]
    f = anrede_fehler("So hilft es Ihnen, wenn Sie warten.", "du")
    assert len(f) == 1 and f[0].startswith(ANFANG) and "„Ihnen“" in f[0] and "du, dich, dir und dein" in f[0]
    assert f[0].endswith("Wörtliche Rede gehört in Anführungszeichen.")


def test_zu_langer_text_wird_nicht_geprueft():
    """So lang ist kein Sprechtext (hoechstens 110 Woerter); die Laenge meldet eine andere Regel."""
    assert anrede_fehler("Das hilft dir. ".ljust(TEXT_MAX), "sie")
    assert anrede_fehler("Das hilft dir. ".ljust(TEXT_MAX + 1), "sie") == []


@pytest.mark.parametrize("text,anrede", [("", "du"), (None, "sie"), (5, "du"), ("Das hilft dir.", ""),
                                         ("Das hilft dir.", None), ("Das hilft dir.", "ihr")])
def test_anderes_ist_nie_ein_fehler(text, anrede):
    assert anrede_fehler(text, anrede) == []


@pytest.mark.parametrize("wunsch", [
    "bitte duzen", "Per Sie, bitte", "Sieze den Zuschauer", "Du-Form", "in der Du-Form schreiben", "mit Du ansprechen",
    "Bitte siezen!", "Er soll geduzt werden", "per du", "in Du Form", "Sie-Form nehmen", "Zuschauer mit Sie ansprechen",
    "Sprich die Leute mit „Du“ an", "Du statt Sie", "bitte Sie, nicht du", "Anrede ist so in Ordnung",
    "Die Anrede ändern", "lieber Du", "Bitte beim Sie bleiben", "auf Du umstellen", "Stell das auf Sie um",
    "die Zuschauer mit euch ansprechen", "Schreib \"du\"", "Ihr-Form", "Duzt die Leute",
    "Bitte du und nicht Sie", "lieber Sie als du", "Du bitte statt Sie", "Bitte Sie verwenden",
    "Bitte überall Sie verwenden", "Bitte du verwenden", "Bitte Sie sagen", "Das Du ist gewollt", "Du ist in Ordnung",
    "Bitte Du lassen", "Schreib in Du", "„dir“ ist in Ordnung", "du oder Sie ist egal", "nicht Sie, sondern du",
    "Nutze Du", "verwende bitte „Sie“", "nimm das Du", "Hier passt „Ihnen“ gut", "Das Sie bleibt", "\"dein\" lassen",
    "hier Du nehmen", "Lieber du benutzen", "‚dich‘ ist gut", "»Ihr« stehen lassen", "Bitte Du nutzen",
    "Sag Du", "Sag bitte Sie", "Schreib du", "Benutz bitte Du", "Bleib bei Du", "Bei du bleiben", "Wir wollen Du",
    "Kürzer. Du ist okay", "Sprich alle mit dir an", "Ändere du zu Sie", "Sie durch du ersetzen",
    "Mach aus dem Sie ein Du", "Nicht so förmlich, eher du", "Ich möchte lieber Sie.", "Sag überall Du statt Sie",
    "Bleib bitte beim „Du“", "Kürzer. Bitte Du", "Ersetze Du durch Sie", "Sie ist in Ordnung", "Wir wollen Sie, kein Du",
    "Ein Du wäre schöner", "Schreib Sie, nicht du",
    "Nicht Sie sagen", "Sag doch einfach du", "Bitte durchgehend Sie"])
def test_wunsch_nennt_die_anrede(wunsch):
    assert wunsch_nennt_anrede(wunsch)


@pytest.mark.parametrize("wunsch", [
    "mach du das kürzer", "können Sie das kürzen", "Kannst du Form und Farbe ändern?", "Prüfen Sie Form und Farbe",
    "Das wirkt auf Sie zu lang?", "Nimm das Bild, das du hast, damit sie es sehen", "Ein Dutzend Beispiele",
    "anderes Bild", "Bitte kürzer", "Machen Sie bitte weiter", "ohne sie zu erklären", "womit du anfängst",
    "Sag du mir, was fehlt", "Schreib du das kürzer", "Schreib sie um", "Nimm sie.", "Wir wollen Sie nicht langweilen",
    "Die Szene ist zu lang. Sie ist langweilig", "Fang mit dir an", "Bleiben Sie dabei",
    "Sie sollen lachen", "Nimm sie aus dem Bild", "Verwenden Sie ein anderes Bild", "Nimm das Bild, das Sie nutzen",
    "", None, 5])
def test_gewoehnlicher_wunsch_nennt_sie_nicht(wunsch):
    assert not wunsch_nennt_anrede(wunsch)


@pytest.mark.parametrize("text", [
    "Du kennst das: Die Liste ist voll, und du findest nichts. Wir zeigen dir, wie du in drei Schritten Ordnung "
    "schaffst. Was immer du nutzen willst, das Programm, das du verwendest, bleibt. Damit hast du mehr Zeit für dich, "
    "als du denkst. Sei einfach du. Das schaffst nur du. Jemand wie du passt zu uns.",
    "Sie verwenden noch Zettel? Dann ist das Video für Sie. Wir zeigen Ihnen ein Werkzeug, mit dem Sie Zeit sparen. "
    "Was immer Sie nutzen, das Programm, das Sie verwenden, bleibt. Es ist neu. Sie ist schnell, unsere Suche. "
    "Wir wollen Sie überzeugen. Wir investieren in Sie. Wer profitiert? Sie! Nur Sie nutzen Ihre Daten.",
    "Sie sagen: Das geht nicht. Sie nutzen, was da ist. Alle fragen dich oder deinen Chef.",
    "Wenn du nicht dein Passwort kennst, hilft dir die Liste. Wir fangen mit dir an.",
    "Der Raum, aus dem Sie kommen, spielt keine Rolle. Ihre Unterlagen werden durch Sie und Ihr Team gepflegt. "
    "Rufen Sie an, wir kommen auf Sie zu. Das entscheiden Sie. Ein Termin, das Angebot, das Ihnen passt."])
def test_auftragstext_in_du_oder_sie_form_nennt_sie_nicht(text):
    """Die Beschreibung eines Auftrags ist länger als ein Wunsch und spricht oft selbst jemanden an."""
    assert not wunsch_nennt_anrede(text)


@pytest.mark.parametrize("satz", ["Bitte die Zuschauer duzen.", "Sprich sie mit Du an.", "Ansprache: per Sie.",
                                  "Schreib Du.", "Wir wollen Du.", "Eher du als Sie."])
def test_auftragstext_mit_einem_satz_zur_anrede(satz):
    assert wunsch_nennt_anrede(f"Das Video zeigt die neue Liste. Sie spart Zeit. {satz} Es geht um kleine Firmen.")


def test_langer_unsinn_bleibt_schnell():
    beginn = time.perf_counter()
    for text in ("\n" * 20000, "bitte " * 8000, "du " * 8000, "sprich " * 2000):
        wunsch_nennt_anrede(text)
    assert time.perf_counter() - beginn < 5
