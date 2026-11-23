// Erzeugt von analyse/beispiel_lauf.py: ein Lauf durch die echten Prüfungen von mcp_server.py.
// Antwortform wie GET /api/lauf des Lesedienstes. Nicht von Hand ändern.
window.BEISPIEL = {
 "fertig": {
  "lauf": {
   "run_id": "1ca98218-8abc-4d4a-a19d-cb9e8aadd600",
   "titel": "Helferschichten Sommerfestival",
   "zustand": "fertig",
   "aktuelle_stufe": null,
   "stufe_nr": 6,
   "stufen_gesamt": 6,
   "stufen": [
    {
     "name": "anforderung",
     "bezeichnung": "Anforderung aufgenommen",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    },
    {
     "name": "klaerung",
     "bezeichnung": "Klärung: Kontext, Zielnutzer, Annahmen",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    },
    {
     "name": "requirements",
     "bezeichnung": "Requirements mit Annahmekriterien",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    },
    {
     "name": "architektur",
     "bezeichnung": "Architektur: Technik, Bausteine, Daten, Schnittstellen",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    },
    {
     "name": "arbeitspakete",
     "bezeichnung": "Arbeitspakete mit Bezug zu den Requirements",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    },
    {
     "name": "entwurf",
     "bezeichnung": "Entwurf geprüft und übergabebereit",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    }
   ],
   "begonnen_am": "2026-01-01T00:00:01+00:00",
   "beendet_am": "2026-11-23T14:19:44+00:00",
   "anforderung": "Für unser Festival im Sommer brauchen wir eine Schichtplanung für die Helfer: Helfer tragen sich selbst in freie Schichten ein, die Orga sieht, wo noch Leute fehlen, und am Festivaltag sieht jeder auf dem Handy seine nächste Schicht.",
   "antworten": [],
   "herkunft": {
    "art": "satz"
   },
   "wartet_auf_freigabe": null,
   "uebergabe": null
  },
  "ergebnisse": {
   "klaerung": {
    "zusammenfassung": "Eine Web-Anwendung, in der Helferinnen und Helfer eines Festivals sich selbst in Schichten eintragen. Die Orga legt Bereiche und Schichten an und sieht Lücken. Am Festivaltag zeigt das Handy jedem die eigene nächste Schicht mit Ort und Ansprechperson.",
    "zielnutzer": [
     "Helferin oder Helfer",
     "Bereichsleitung (z. B. Bar, Einlass, Aufbau)",
     "Gesamt-Orga"
    ],
    "annahmen": [
     "Etwa 150 Helfer, 12 Bereiche, 3 Festivaltage plus Auf- und Abbau.",
     "Helfer haben ein Handy mit Browser; eine App aus dem Store ist nicht nötig.",
     "Anmeldung über einen Link per E-Mail reicht, Passwörter sind nicht gewünscht."
    ],
    "nicht_ziele": [
     "Keine Bezahlung oder Abrechnung von Helferstunden.",
     "Kein Ticketverkauf und keine Gästeliste."
    ],
    "offene_fragen": [
     "Sollen Helfer eine Schicht selbst wieder absagen dürfen, und bis wann?",
     "Braucht es eine Erinnerung vor der Schicht (E-Mail oder Push)?"
    ]
   },
   "requirements": {
    "anforderungen": [
     {
      "id": "REQ-001",
      "art": "funktional",
      "titel": "Schichten anlegen",
      "beschreibung": "Die Bereichsleitung legt für ihren Bereich Schichten an: Tag, Beginn, Ende, Zahl der benötigten Helfer.",
      "prioritaet": "muss",
      "annahmekriterien": [
       "Eine angelegte Schicht erscheint sofort in der Liste ihres Bereichs.",
       "Eine Schicht mit Ende vor Beginn wird abgelehnt."
      ]
     },
     {
      "id": "REQ-002",
      "art": "funktional",
      "titel": "Selbst eintragen",
      "beschreibung": "Ein Helfer sieht freie Schichten und trägt sich mit einem Klick ein.",
      "prioritaet": "muss",
      "annahmekriterien": [
       "Nach dem Eintragen zählt die Schicht einen Helfer mehr.",
       "Eine volle Schicht lässt sich nicht mehr wählen.",
       "Zwei Schichten, die sich zeitlich überschneiden, kann derselbe Helfer nicht beide nehmen."
      ]
     },
     {
      "id": "REQ-003",
      "art": "funktional",
      "titel": "Lücken sehen",
      "beschreibung": "Die Orga sieht je Bereich und Tag, wie viele Helfer noch fehlen.",
      "prioritaet": "muss",
      "annahmekriterien": [
       "Die Übersicht zeigt je Bereich die Summe der fehlenden Plätze über alle Schichten."
      ]
     },
     {
      "id": "REQ-004",
      "art": "funktional",
      "titel": "Meine nächste Schicht",
      "beschreibung": "Am Festivaltag zeigt die Startseite auf dem Handy die eigene nächste Schicht mit Ort und Ansprechperson.",
      "prioritaet": "muss",
      "annahmekriterien": [
       "Ein angemeldeter Helfer sieht ohne weiteren Klick Beginn, Bereich, Treffpunkt und Ansprechperson."
      ]
     },
     {
      "id": "REQ-005",
      "art": "funktional",
      "titel": "Anmeldung per Link",
      "beschreibung": "Helfer melden sich mit ihrer E-Mail-Adresse an und bekommen einen Anmeldelink.",
      "prioritaet": "soll",
      "annahmekriterien": [
       "Ein Link gilt 30 Minuten und nur einmal."
      ]
     },
     {
      "id": "REQ-006",
      "art": "nicht_funktional",
      "titel": "Handy zuerst",
      "beschreibung": "Alle Helfer-Ansichten sind für schmale Bildschirme gebaut und laden auch bei schwachem Netz auf dem Gelände.",
      "prioritaet": "soll",
      "annahmekriterien": [
       "Die Seite 'Meine nächste Schicht' ist bei gedrosseltem 3G-Netz nach 3 s lesbar."
      ]
     },
     {
      "id": "REQ-007",
      "art": "funktional",
      "titel": "Liste ausdrucken",
      "beschreibung": "Die Bereichsleitung druckt die Helferliste eines Tages für den Aushang.",
      "prioritaet": "kann",
      "annahmekriterien": [
       "Der Ausdruck passt je Bereich und Tag auf eine A4-Seite."
      ]
     }
    ]
   },
   "architektur": {
    "tech_stack": [
     {
      "bereich": "Oberfläche",
      "wahl": "Next.js mit React",
      "grund": "Server-Seiten laden schnell auf dem Handy; im Team bekannt."
     },
     {
      "bereich": "Daten",
      "wahl": "PostgreSQL (Supabase)",
      "grund": "Zählung freier Plätze und Überschneidungen sauber in SQL prüfbar; Anmeldung per Link ist eingebaut."
     },
     {
      "bereich": "Betrieb",
      "wahl": "ein Container auf dem vorhandenen Server",
      "grund": "Nur wenige hundert Nutzer an drei Tagen."
     }
    ],
    "bausteine": [
     {
      "id": "BST-01",
      "name": "Schichtverwaltung",
      "aufgabe": "Bereiche und Schichten anlegen, ändern, löschen; nur für Bereichsleitung und Orga."
     },
     {
      "id": "BST-02",
      "name": "Eintragung",
      "aufgabe": "Freie Schichten zeigen, eintragen, Überschneidung und volle Schicht verhindern."
     },
     {
      "id": "BST-03",
      "name": "Lageübersicht",
      "aufgabe": "Fehlende Plätze je Bereich und Tag zählen und anzeigen."
     },
     {
      "id": "BST-04",
      "name": "Helfer-Startseite",
      "aufgabe": "Nächste Schicht des angemeldeten Helfers mit Ort und Ansprechperson."
     },
     {
      "id": "BST-05",
      "name": "Anmeldung",
      "aufgabe": "Anmeldelink per E-Mail, Sitzung, Rollen (Helfer, Bereichsleitung, Orga)."
     }
    ],
    "datenmodell": [
     {
      "name": "bereich",
      "felder": [
       {
        "name": "name",
        "typ": "text"
       },
       {
        "name": "treffpunkt",
        "typ": "text"
       },
       {
        "name": "leitung_id",
        "typ": "uuid"
       }
      ]
     },
     {
      "name": "schicht",
      "felder": [
       {
        "name": "bereich_id",
        "typ": "uuid"
       },
       {
        "name": "beginn",
        "typ": "timestamptz"
       },
       {
        "name": "ende",
        "typ": "timestamptz"
       },
       {
        "name": "plaetze",
        "typ": "integer"
       }
      ]
     },
     {
      "name": "eintrag",
      "felder": [
       {
        "name": "schicht_id",
        "typ": "uuid"
       },
       {
        "name": "helfer_id",
        "typ": "uuid"
       }
      ]
     },
     {
      "name": "helfer",
      "felder": [
       {
        "name": "name",
        "typ": "text"
       },
       {
        "name": "email",
        "typ": "text"
       },
       {
        "name": "rolle",
        "typ": "text"
       }
      ]
     }
    ],
    "schnittstellen": [
     {
      "name": "GET /schichten?frei=1",
      "art": "HTTP",
      "beschreibung": "Freie Schichten für den angemeldeten Helfer."
     },
     {
      "name": "POST /eintraege",
      "art": "HTTP",
      "beschreibung": "Helfer trägt sich ein; prüft volle Schicht und Überschneidung."
     },
     {
      "name": "GET /lage",
      "art": "HTTP",
      "beschreibung": "Fehlende Plätze je Bereich und Tag."
     }
    ]
   },
   "arbeitspakete": {
    "arbeitspakete": [
     {
      "id": "AP-01",
      "titel": "Datenmodell und Anmeldung",
      "beschreibung": "Tabellen bereich, schicht, eintrag, helfer mit Regeln; Anmeldung per Link und drei Rollen.",
      "anforderungen": [
       "REQ-005"
      ],
      "bausteine": [
       "BST-05"
      ],
      "haengt_ab_von": [],
      "annahmekriterien": [
       "Ein neuer Helfer kann sich per Link anmelden und hat die Rolle Helfer.",
       "Ein Link ist nur einmal gültig."
      ]
     },
     {
      "id": "AP-02",
      "titel": "Schichten anlegen",
      "beschreibung": "Seiten und Schnittstelle für Bereichsleitung: Schichten im eigenen Bereich anlegen und ändern.",
      "anforderungen": [
       "REQ-001"
      ],
      "bausteine": [
       "BST-01"
      ],
      "haengt_ab_von": [
       "AP-01"
      ],
      "annahmekriterien": [
       "Eine Bereichsleitung legt eine Schicht an; sie erscheint in der Liste.",
       "Ende vor Beginn wird abgelehnt."
      ]
     },
     {
      "id": "AP-03",
      "titel": "Selbst eintragen",
      "beschreibung": "Liste freier Schichten und Eintragen mit Prüfung auf volle Schicht und Überschneidung.",
      "anforderungen": [
       "REQ-002",
       "REQ-006"
      ],
      "bausteine": [
       "BST-02"
      ],
      "haengt_ab_von": [
       "AP-02"
      ],
      "annahmekriterien": [
       "Eintragen erhöht die Zahl der Helfer der Schicht um eins.",
       "Eine volle oder überschneidende Schicht wird abgelehnt und sagt warum."
      ]
     },
     {
      "id": "AP-04",
      "titel": "Lageübersicht für die Orga",
      "beschreibung": "Übersicht fehlender Plätze je Bereich und Tag.",
      "anforderungen": [
       "REQ-003"
      ],
      "bausteine": [
       "BST-03"
      ],
      "haengt_ab_von": [
       "AP-03"
      ],
      "annahmekriterien": [
       "Die Summe fehlender Plätze stimmt mit den Schichten des Bereichs überein."
      ]
     },
     {
      "id": "AP-05",
      "titel": "Meine nächste Schicht",
      "beschreibung": "Startseite für Helfer auf dem Handy mit der nächsten Schicht.",
      "anforderungen": [
       "REQ-004",
       "REQ-006"
      ],
      "bausteine": [
       "BST-04"
      ],
      "haengt_ab_von": [
       "AP-03"
      ],
      "annahmekriterien": [
       "Ein eingetragener Helfer sieht Beginn, Bereich, Treffpunkt und Ansprechperson ohne Klick."
      ]
     }
    ]
   }
  },
  "entwurf": {
   "format": "vibemind.entwurf/1",
   "run_id": "1ca98218-8abc-4d4a-a19d-cb9e8aadd600",
   "titel": "Helferschichten Sommerfestival",
   "aufgabe": "Für unser Festival im Sommer brauchen wir eine Schichtplanung für die Helfer: Helfer tragen sich selbst in freie Schichten ein, die Orga sieht, wo noch Leute fehlen, und am Festivaltag sieht jeder auf dem Handy seine nächste Schicht.",
   "erstellt_am": "2026-11-23T14:19:44+00:00",
   "kontext": {
    "zusammenfassung": "Eine Web-Anwendung, in der Helferinnen und Helfer eines Festivals sich selbst in Schichten eintragen. Die Orga legt Bereiche und Schichten an und sieht Lücken. Am Festivaltag zeigt das Handy jedem die eigene nächste Schicht mit Ort und Ansprechperson.",
    "zielnutzer": [
     "Helferin oder Helfer",
     "Bereichsleitung (z. B. Bar, Einlass, Aufbau)",
     "Gesamt-Orga"
    ],
    "annahmen": [
     "Etwa 150 Helfer, 12 Bereiche, 3 Festivaltage plus Auf- und Abbau.",
     "Helfer haben ein Handy mit Browser; eine App aus dem Store ist nicht nötig.",
     "Anmeldung über einen Link per E-Mail reicht, Passwörter sind nicht gewünscht."
    ],
    "nicht_ziele": [
     "Keine Bezahlung oder Abrechnung von Helferstunden.",
     "Kein Ticketverkauf und keine Gästeliste."
    ],
    "offene_fragen": [
     "Sollen Helfer eine Schicht selbst wieder absagen dürfen, und bis wann?",
     "Braucht es eine Erinnerung vor der Schicht (E-Mail oder Push)?"
    ]
   },
   "anforderungen": [
    {
     "id": "REQ-001",
     "art": "funktional",
     "titel": "Schichten anlegen",
     "beschreibung": "Die Bereichsleitung legt für ihren Bereich Schichten an: Tag, Beginn, Ende, Zahl der benötigten Helfer.",
     "prioritaet": "muss",
     "annahmekriterien": [
      "Eine angelegte Schicht erscheint sofort in der Liste ihres Bereichs.",
      "Eine Schicht mit Ende vor Beginn wird abgelehnt."
     ]
    },
    {
     "id": "REQ-002",
     "art": "funktional",
     "titel": "Selbst eintragen",
     "beschreibung": "Ein Helfer sieht freie Schichten und trägt sich mit einem Klick ein.",
     "prioritaet": "muss",
     "annahmekriterien": [
      "Nach dem Eintragen zählt die Schicht einen Helfer mehr.",
      "Eine volle Schicht lässt sich nicht mehr wählen.",
      "Zwei Schichten, die sich zeitlich überschneiden, kann derselbe Helfer nicht beide nehmen."
     ]
    },
    {
     "id": "REQ-003",
     "art": "funktional",
     "titel": "Lücken sehen",
     "beschreibung": "Die Orga sieht je Bereich und Tag, wie viele Helfer noch fehlen.",
     "prioritaet": "muss",
     "annahmekriterien": [
      "Die Übersicht zeigt je Bereich die Summe der fehlenden Plätze über alle Schichten."
     ]
    },
    {
     "id": "REQ-004",
     "art": "funktional",
     "titel": "Meine nächste Schicht",
     "beschreibung": "Am Festivaltag zeigt die Startseite auf dem Handy die eigene nächste Schicht mit Ort und Ansprechperson.",
     "prioritaet": "muss",
     "annahmekriterien": [
      "Ein angemeldeter Helfer sieht ohne weiteren Klick Beginn, Bereich, Treffpunkt und Ansprechperson."
     ]
    },
    {
     "id": "REQ-005",
     "art": "funktional",
     "titel": "Anmeldung per Link",
     "beschreibung": "Helfer melden sich mit ihrer E-Mail-Adresse an und bekommen einen Anmeldelink.",
     "prioritaet": "soll",
     "annahmekriterien": [
      "Ein Link gilt 30 Minuten und nur einmal."
     ]
    },
    {
     "id": "REQ-006",
     "art": "nicht_funktional",
     "titel": "Handy zuerst",
     "beschreibung": "Alle Helfer-Ansichten sind für schmale Bildschirme gebaut und laden auch bei schwachem Netz auf dem Gelände.",
     "prioritaet": "soll",
     "annahmekriterien": [
      "Die Seite 'Meine nächste Schicht' ist bei gedrosseltem 3G-Netz nach 3 s lesbar."
     ]
    },
    {
     "id": "REQ-007",
     "art": "funktional",
     "titel": "Liste ausdrucken",
     "beschreibung": "Die Bereichsleitung druckt die Helferliste eines Tages für den Aushang.",
     "prioritaet": "kann",
     "annahmekriterien": [
      "Der Ausdruck passt je Bereich und Tag auf eine A4-Seite."
     ]
    }
   ],
   "annahmekriterien": [
    {
     "id": "AK-001",
     "anforderung": "REQ-001",
     "text": "Eine angelegte Schicht erscheint sofort in der Liste ihres Bereichs."
    },
    {
     "id": "AK-002",
     "anforderung": "REQ-001",
     "text": "Eine Schicht mit Ende vor Beginn wird abgelehnt."
    },
    {
     "id": "AK-003",
     "anforderung": "REQ-002",
     "text": "Nach dem Eintragen zählt die Schicht einen Helfer mehr."
    },
    {
     "id": "AK-004",
     "anforderung": "REQ-002",
     "text": "Eine volle Schicht lässt sich nicht mehr wählen."
    },
    {
     "id": "AK-005",
     "anforderung": "REQ-002",
     "text": "Zwei Schichten, die sich zeitlich überschneiden, kann derselbe Helfer nicht beide nehmen."
    },
    {
     "id": "AK-006",
     "anforderung": "REQ-003",
     "text": "Die Übersicht zeigt je Bereich die Summe der fehlenden Plätze über alle Schichten."
    },
    {
     "id": "AK-007",
     "anforderung": "REQ-004",
     "text": "Ein angemeldeter Helfer sieht ohne weiteren Klick Beginn, Bereich, Treffpunkt und Ansprechperson."
    },
    {
     "id": "AK-008",
     "anforderung": "REQ-005",
     "text": "Ein Link gilt 30 Minuten und nur einmal."
    },
    {
     "id": "AK-009",
     "anforderung": "REQ-006",
     "text": "Die Seite 'Meine nächste Schicht' ist bei gedrosseltem 3G-Netz nach 3 s lesbar."
    },
    {
     "id": "AK-010",
     "anforderung": "REQ-007",
     "text": "Der Ausdruck passt je Bereich und Tag auf eine A4-Seite."
    }
   ],
   "architektur": {
    "tech_stack": [
     {
      "bereich": "Oberfläche",
      "wahl": "Next.js mit React",
      "grund": "Server-Seiten laden schnell auf dem Handy; im Team bekannt."
     },
     {
      "bereich": "Daten",
      "wahl": "PostgreSQL (Supabase)",
      "grund": "Zählung freier Plätze und Überschneidungen sauber in SQL prüfbar; Anmeldung per Link ist eingebaut."
     },
     {
      "bereich": "Betrieb",
      "wahl": "ein Container auf dem vorhandenen Server",
      "grund": "Nur wenige hundert Nutzer an drei Tagen."
     }
    ],
    "bausteine": [
     {
      "id": "BST-01",
      "name": "Schichtverwaltung",
      "aufgabe": "Bereiche und Schichten anlegen, ändern, löschen; nur für Bereichsleitung und Orga."
     },
     {
      "id": "BST-02",
      "name": "Eintragung",
      "aufgabe": "Freie Schichten zeigen, eintragen, Überschneidung und volle Schicht verhindern."
     },
     {
      "id": "BST-03",
      "name": "Lageübersicht",
      "aufgabe": "Fehlende Plätze je Bereich und Tag zählen und anzeigen."
     },
     {
      "id": "BST-04",
      "name": "Helfer-Startseite",
      "aufgabe": "Nächste Schicht des angemeldeten Helfers mit Ort und Ansprechperson."
     },
     {
      "id": "BST-05",
      "name": "Anmeldung",
      "aufgabe": "Anmeldelink per E-Mail, Sitzung, Rollen (Helfer, Bereichsleitung, Orga)."
     }
    ],
    "datenmodell": [
     {
      "name": "bereich",
      "felder": [
       {
        "name": "name",
        "typ": "text"
       },
       {
        "name": "treffpunkt",
        "typ": "text"
       },
       {
        "name": "leitung_id",
        "typ": "uuid"
       }
      ]
     },
     {
      "name": "schicht",
      "felder": [
       {
        "name": "bereich_id",
        "typ": "uuid"
       },
       {
        "name": "beginn",
        "typ": "timestamptz"
       },
       {
        "name": "ende",
        "typ": "timestamptz"
       },
       {
        "name": "plaetze",
        "typ": "integer"
       }
      ]
     },
     {
      "name": "eintrag",
      "felder": [
       {
        "name": "schicht_id",
        "typ": "uuid"
       },
       {
        "name": "helfer_id",
        "typ": "uuid"
       }
      ]
     },
     {
      "name": "helfer",
      "felder": [
       {
        "name": "name",
        "typ": "text"
       },
       {
        "name": "email",
        "typ": "text"
       },
       {
        "name": "rolle",
        "typ": "text"
       }
      ]
     }
    ],
    "schnittstellen": [
     {
      "name": "GET /schichten?frei=1",
      "art": "HTTP",
      "beschreibung": "Freie Schichten für den angemeldeten Helfer."
     },
     {
      "name": "POST /eintraege",
      "art": "HTTP",
      "beschreibung": "Helfer trägt sich ein; prüft volle Schicht und Überschneidung."
     },
     {
      "name": "GET /lage",
      "art": "HTTP",
      "beschreibung": "Fehlende Plätze je Bereich und Tag."
     }
    ]
   },
   "arbeitspakete": [
    {
     "id": "AP-01",
     "titel": "Datenmodell und Anmeldung",
     "beschreibung": "Tabellen bereich, schicht, eintrag, helfer mit Regeln; Anmeldung per Link und drei Rollen.",
     "anforderungen": [
      "REQ-005"
     ],
     "bausteine": [
      "BST-05"
     ],
     "haengt_ab_von": [],
     "annahmekriterien": [
      "Ein neuer Helfer kann sich per Link anmelden und hat die Rolle Helfer.",
      "Ein Link ist nur einmal gültig."
     ]
    },
    {
     "id": "AP-02",
     "titel": "Schichten anlegen",
     "beschreibung": "Seiten und Schnittstelle für Bereichsleitung: Schichten im eigenen Bereich anlegen und ändern.",
     "anforderungen": [
      "REQ-001"
     ],
     "bausteine": [
      "BST-01"
     ],
     "haengt_ab_von": [
      "AP-01"
     ],
     "annahmekriterien": [
      "Eine Bereichsleitung legt eine Schicht an; sie erscheint in der Liste.",
      "Ende vor Beginn wird abgelehnt."
     ]
    },
    {
     "id": "AP-03",
     "titel": "Selbst eintragen",
     "beschreibung": "Liste freier Schichten und Eintragen mit Prüfung auf volle Schicht und Überschneidung.",
     "anforderungen": [
      "REQ-002",
      "REQ-006"
     ],
     "bausteine": [
      "BST-02"
     ],
     "haengt_ab_von": [
      "AP-02"
     ],
     "annahmekriterien": [
      "Eintragen erhöht die Zahl der Helfer der Schicht um eins.",
      "Eine volle oder überschneidende Schicht wird abgelehnt und sagt warum."
     ]
    },
    {
     "id": "AP-04",
     "titel": "Lageübersicht für die Orga",
     "beschreibung": "Übersicht fehlender Plätze je Bereich und Tag.",
     "anforderungen": [
      "REQ-003"
     ],
     "bausteine": [
      "BST-03"
     ],
     "haengt_ab_von": [
      "AP-03"
     ],
     "annahmekriterien": [
      "Die Summe fehlender Plätze stimmt mit den Schichten des Bereichs überein."
     ]
    },
    {
     "id": "AP-05",
     "titel": "Meine nächste Schicht",
     "beschreibung": "Startseite für Helfer auf dem Handy mit der nächsten Schicht.",
     "anforderungen": [
      "REQ-004",
      "REQ-006"
     ],
     "bausteine": [
      "BST-04"
     ],
     "haengt_ab_von": [
      "AP-03"
     ],
     "annahmekriterien": [
      "Ein eingetragener Helfer sieht Beginn, Bereich, Treffpunkt und Ansprechperson ohne Klick."
     ]
    }
   ],
   "pruefung": {
    "muss_gedeckt": true,
    "anforderungen_ohne_paket": [
     "REQ-007"
    ],
    "bausteine_ohne_paket": [],
    "offene_fragen": 2
   }
  }
 },
 "laufend": {
  "lauf": {
   "run_id": "9b9039bc-84fb-411c-823b-776f297e46cd",
   "titel": "Helferschichten Sommerfestival",
   "zustand": "laeuft",
   "aktuelle_stufe": "architektur",
   "stufe_nr": 3,
   "stufen_gesamt": 6,
   "stufen": [
    {
     "name": "anforderung",
     "bezeichnung": "Anforderung aufgenommen",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    },
    {
     "name": "klaerung",
     "bezeichnung": "Klärung: Kontext, Zielnutzer, Annahmen",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    },
    {
     "name": "requirements",
     "bezeichnung": "Requirements mit Annahmekriterien",
     "zustand": "fertig",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": "2026-11-23T14:19:44+00:00"
    },
    {
     "name": "architektur",
     "bezeichnung": "Architektur: Technik, Bausteine, Daten, Schnittstellen",
     "zustand": "laeuft",
     "begonnen_am": "2026-11-23T14:19:44+00:00",
     "beendet_am": null
    },
    {
     "name": "arbeitspakete",
     "bezeichnung": "Arbeitspakete mit Bezug zu den Requirements",
     "zustand": "wartet",
     "begonnen_am": null,
     "beendet_am": null
    },
    {
     "name": "entwurf",
     "bezeichnung": "Entwurf geprüft und übergabebereit",
     "zustand": "wartet",
     "begonnen_am": null,
     "beendet_am": null
    }
   ],
   "begonnen_am": "2026-01-01T00:00:01+00:00",
   "beendet_am": null,
   "anforderung": "Für unser Festival im Sommer brauchen wir eine Schichtplanung für die Helfer: Helfer tragen sich selbst in freie Schichten ein, die Orga sieht, wo noch Leute fehlen, und am Festivaltag sieht jeder auf dem Handy seine nächste Schicht.",
   "antworten": [],
   "herkunft": {
    "art": "satz"
   },
   "wartet_auf_freigabe": null,
   "uebergabe": null
  },
  "ergebnisse": {
   "klaerung": {
    "zusammenfassung": "Eine Web-Anwendung, in der Helferinnen und Helfer eines Festivals sich selbst in Schichten eintragen. Die Orga legt Bereiche und Schichten an und sieht Lücken. Am Festivaltag zeigt das Handy jedem die eigene nächste Schicht mit Ort und Ansprechperson.",
    "zielnutzer": [
     "Helferin oder Helfer",
     "Bereichsleitung (z. B. Bar, Einlass, Aufbau)",
     "Gesamt-Orga"
    ],
    "annahmen": [
     "Etwa 150 Helfer, 12 Bereiche, 3 Festivaltage plus Auf- und Abbau.",
     "Helfer haben ein Handy mit Browser; eine App aus dem Store ist nicht nötig.",
     "Anmeldung über einen Link per E-Mail reicht, Passwörter sind nicht gewünscht."
    ],
    "nicht_ziele": [
     "Keine Bezahlung oder Abrechnung von Helferstunden.",
     "Kein Ticketverkauf und keine Gästeliste."
    ],
    "offene_fragen": [
     "Sollen Helfer eine Schicht selbst wieder absagen dürfen, und bis wann?",
     "Braucht es eine Erinnerung vor der Schicht (E-Mail oder Push)?"
    ]
   },
   "requirements": {
    "anforderungen": [
     {
      "id": "REQ-001",
      "art": "funktional",
      "titel": "Schichten anlegen",
      "beschreibung": "Die Bereichsleitung legt für ihren Bereich Schichten an: Tag, Beginn, Ende, Zahl der benötigten Helfer.",
      "prioritaet": "muss",
      "annahmekriterien": [
       "Eine angelegte Schicht erscheint sofort in der Liste ihres Bereichs.",
       "Eine Schicht mit Ende vor Beginn wird abgelehnt."
      ]
     },
     {
      "id": "REQ-002",
      "art": "funktional",
      "titel": "Selbst eintragen",
      "beschreibung": "Ein Helfer sieht freie Schichten und trägt sich mit einem Klick ein.",
      "prioritaet": "muss",
      "annahmekriterien": [
       "Nach dem Eintragen zählt die Schicht einen Helfer mehr.",
       "Eine volle Schicht lässt sich nicht mehr wählen.",
       "Zwei Schichten, die sich zeitlich überschneiden, kann derselbe Helfer nicht beide nehmen."
      ]
     },
     {
      "id": "REQ-003",
      "art": "funktional",
      "titel": "Lücken sehen",
      "beschreibung": "Die Orga sieht je Bereich und Tag, wie viele Helfer noch fehlen.",
      "prioritaet": "muss",
      "annahmekriterien": [
       "Die Übersicht zeigt je Bereich die Summe der fehlenden Plätze über alle Schichten."
      ]
     },
     {
      "id": "REQ-004",
      "art": "funktional",
      "titel": "Meine nächste Schicht",
      "beschreibung": "Am Festivaltag zeigt die Startseite auf dem Handy die eigene nächste Schicht mit Ort und Ansprechperson.",
      "prioritaet": "muss",
      "annahmekriterien": [
       "Ein angemeldeter Helfer sieht ohne weiteren Klick Beginn, Bereich, Treffpunkt und Ansprechperson."
      ]
     },
     {
      "id": "REQ-005",
      "art": "funktional",
      "titel": "Anmeldung per Link",
      "beschreibung": "Helfer melden sich mit ihrer E-Mail-Adresse an und bekommen einen Anmeldelink.",
      "prioritaet": "soll",
      "annahmekriterien": [
       "Ein Link gilt 30 Minuten und nur einmal."
      ]
     },
     {
      "id": "REQ-006",
      "art": "nicht_funktional",
      "titel": "Handy zuerst",
      "beschreibung": "Alle Helfer-Ansichten sind für schmale Bildschirme gebaut und laden auch bei schwachem Netz auf dem Gelände.",
      "prioritaet": "soll",
      "annahmekriterien": [
       "Die Seite 'Meine nächste Schicht' ist bei gedrosseltem 3G-Netz nach 3 s lesbar."
      ]
     },
     {
      "id": "REQ-007",
      "art": "funktional",
      "titel": "Liste ausdrucken",
      "beschreibung": "Die Bereichsleitung druckt die Helferliste eines Tages für den Aushang.",
      "prioritaet": "kann",
      "annahmekriterien": [
       "Der Ausdruck passt je Bereich und Tag auf eine A4-Seite."
      ]
     }
    ]
   }
  },
  "entwurf": null
 }
};
