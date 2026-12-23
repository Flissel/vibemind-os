"""Falsche Claude-CLI fuer die Shim-Tests (kein echtes Modell)."""
import json
import os
import stat
import sys
import time

argv = sys.argv[1:]
eingabe = sys.stdin.read()
modus = os.environ.get("FALSCH_MODUS")
START = '{"type":"stream_event","event":{"type":"message_start"}}'

protokoll = os.environ.get("FALSCH_PROTOKOLL")
if protokoll:
    # Haelt fest, was die CLI empfangen hat -- samt Inhalt des --add-dir-Ordners
    # ZUM ZEITPUNKT des Aufrufs (danach wird er vom Shim geloescht).
    ordner = argv[argv.index("--add-dir") + 1] if "--add-dir" in argv else None
    dateien = {}
    if ordner and os.path.isdir(ordner):
        for name in sorted(os.listdir(ordner)):
            with open(os.path.join(ordner, name), "rb") as f:
                dateien[name] = f.read().hex()
    with open(protokoll, "w", encoding="utf-8") as f:
        system = ""
        if "--system-prompt-file" in argv:
            with open(argv[argv.index("--system-prompt-file") + 1], encoding="utf-8") as sf:
                system = sf.read()
        json.dump({"argv": argv, "stdin": eingabe, "ordner": ordner, "dateien": dateien,
                   "system": system, "stdin_datei": stat.S_ISREG(os.fstat(0).st_mode)}, f)


def delta(text):
    print('{"type":"stream_event","event":{"type":"content_block_delta","index":0,'
          '"delta":{"type":"text_delta","text":"%s"}}}' % text, flush=True)


def denk_delta(text):
    print('{"type":"stream_event","event":{"type":"content_block_delta","index":0,'
          '"delta":{"type":"thinking_delta","thinking":"%s"}}}' % text, flush=True)


prioritaet = os.environ.get("FALSCH_PRIORITAET")
if prioritaet:
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    with open(prioritaet, "w", encoding="utf-8") as f:
        f.write(str(k32.GetPriorityClass(ctypes.c_void_p(k32.GetCurrentProcess()))))

zaehler = os.environ.get("FALSCH_ZAEHLER")
if zaehler:
    with open(zaehler, "a", encoding="utf-8") as f:
        f.write("lauf" + chr(10))

if '"mkchat"' in " ".join(argv) and "stream-json" in argv:
    # Chat-Runde: die Startmeldung nennt den Stand des Werkzeug-Servers. FALSCH_MKCHAT: je Lauf ein Stand (der letzte
    # gilt weiter), "ohne" = keine Startmeldung, "leer" = verbunden, aber ohne ein Werkzeug.
    staende = (os.environ.get("FALSCH_MKCHAT") or "connected").split(",")
    lauf = 0
    if zaehler:
        with open(zaehler, encoding="utf-8") as f:
            lauf = len(f.readlines()) - 1
    stand = staende[min(lauf, len(staende) - 1)]
    namen = [a for a in argv if a.startswith("mcp__mkchat__")] if stand == "connected" else []
    if stand != "ohne":
        print(json.dumps({"type": "system", "subtype": "init", "tools": namen, "mcp_servers": [
            {"name": "mkchat", "status": "connected" if stand == "leer" else stand}]}), flush=True)
    if modus == "zweite_startmeldung":
        print(json.dumps({"type": "system", "subtype": "init", "tools": [], "mcp_servers": [
            {"name": "mkchat", "status": "failed"}]}), flush=True)
    if modus == "haengen_mit_kind":
        time.sleep(120)
    if stand != "connected":
        time.sleep(3)                       # so lange "denkt" das Modell; die Tuer soll vorher abbrechen
    modell = os.environ.get("FALSCH_MODELL")
    if modell:
        with open(modell, "a", encoding="utf-8") as f:
            f.write(stand + chr(10))
    if modus == "exit":
        sys.stderr.write("kaputt" + chr(10))
        sys.exit(3)
    fehler = modus == "angemeldet_nicht"
    print(json.dumps({"type": "result", "subtype": "success", "is_error": fehler, "stop_reason": "end_turn",
                      "result": "Not logged in" if fehler else "Grüße: eins zwei drei",
                      "usage": {"input_tokens": 1, "output_tokens": 3}}), flush=True)
    sys.exit(0)
if modus == "websuche_abgelehnt" and "WebSearch" in argv:
    sys.stderr.write("error: tool WebSearch is not available\n")
    sys.exit(1)
if modus == "websuche_genutzt" and "stream-json" in argv and "WebSearch" in argv:
    print(START, flush=True)
    print('{"type":"stream_event","event":{"type":"content_block_start","index":0,'
          '"content_block":{"type":"server_tool_use","id":"s1","name":"web_search","input":{}}}}', flush=True)
    delta("Antwort")
    print('{"type":"result","subtype":"success","is_error":false,"result":"Antwort"}', flush=True)
    sys.exit(0)
if modus == "denken_wert_ungueltig" and "--thinking-display" in argv:
    sys.stderr.write("error: option '--thinking-display <mode>' argument 'summarized' is invalid\n")
    sys.exit(1)
if modus == "fehler_nach_stueck" and "stream-json" in argv:
    print(START, flush=True)
    delta("halb")
    sys.stderr.write("abgestuerzt\n")
    sys.exit(1)
if modus == "denken_abgelehnt" and "--thinking-display" in argv:
    sys.stderr.write("error: unknown option '--thinking-display'\n")
    sys.exit(1)
if "stream-json" in argv and "--thinking-display" in argv and modus not in ("denken_abgelehnt", "denken_wert_ungueltig"):
    print(START, flush=True)
    denk_delta("Let me think")
    denk_delta(" about it.")
    delta("Antwort")
    print('{"type":"result","subtype":"success","is_error":false,"result":"Antwort"}', flush=True)
    sys.exit(0)


if modus == "haengen_mit_kind":
    # Windows-Fall (18.10.2026): ein Unterprozess erbt stdout/stderr und haelt sie offen, die CLI selbst
    # haengt. subprocess.run(timeout=...) wartete danach endlos auf die Kanaele.
    import subprocess as _sp
    _sp.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    time.sleep(120)
if modus == "exit":
    sys.stderr.write("kaputt\n")
    sys.exit(3)
if "stream-json" in argv and modus == "zweiturns":
    print(START, flush=True)
    delta("Ich suche")
    print(START, flush=True)
    delta("Fertig")
    print('{"type":"result","subtype":"success","is_error":false,"result":"Fertig"}', flush=True)
elif "stream-json" in argv:
    print(START, flush=True)
    for text in ("eins", " zwei", " drei"):
        time.sleep(0.05)
        delta(text)
    time.sleep(0.3)
    print('{"type":"result","subtype":"success","is_error":false,"result":"eins zwei drei"}', flush=True)
else:
    print('{"type":"result","is_error":false,"result":"eins zwei drei","usage":{"input_tokens":1,"output_tokens":3}}')
