import { WORKSPACE_HTML_CSP } from '@x/shared/dist/konzept.js';
import { VIDEOKONZEPT_VORLAGE } from './vorlage.js';

// Instructions are in English like the neighbouring bundled skills; everything
// the user sees (example texts, the page template) stays German.
export const skill = `
# Concepts (single-file HTML pages)

Load this skill when the user asks for a **Konzept, Videokonzept, "als Seite", HTML-Seite or Konzept-Canvas** — a clickable page that lays out an idea, plan, structure or video concept visually. Writing ordinary notes stays with \`doc-collab\`.

A concept is ONE self-contained \`.html\` file in the knowledge folder. Rowboat shows it in a pane next to the chat and reloads it whenever the file changes. It is also a node in the knowledge graph, searchable and versioned.

## Hard rules

1. **Location:** \`knowledge/Konzepte/<Name>.html\` (create the folder with \`file-mkdir\` if needed). Short German name, no slashes. **Never** put a concept under \`knowledge/Kanal/\`.
2. **One file, at most 1 MB (1,048,576 bytes).** Nothing from the network: no external scripts, styles, fonts, images, iframes or fetches. Images only as \`data:\` URIs (keep them small — they count towards the 1 MB).
3. **The page runs sandboxed.** It is served with this rule: \`${WORKSPACE_HTML_CSP}\`. So: inline \`<script>\` and \`<style>\` only; no \`eval\`, no \`new Function\`; no forms that submit.
4. **Plain links do not work** — neither \`<a href>\` navigation nor \`target="_blank"\`. Links work only as messages from a click handler (see "Links" below).
5. **Order inside the file:** \`<title>\` → data block → \`<style>\` → content → \`<script>\`.
6. **Never invent people or details.** Use no names, contact data or customer details the user did not explicitly give you.
7. **Do not open the file yourself.** The pane opens and reloads by itself when you write or edit a \`knowledge/**.html\` file. Do not call \`app-navigation\`. After writing, say in ONE sentence what you made or changed. Never paste the HTML into the chat.
8. **No shell commands on concepts.** Never use \`executeCommand\` on anything under \`knowledge/Konzepte/\` — not to read, not to check, not to clean up. Use only \`file-readText\` and \`file-editText\`. A command on this folder needs the user's approval every time and stops the run. Do not create helper files (such as \`tmp/…\` scripts) for a concept.

## The data block

Every concept carries exactly one data block, right after \`<title>\`:

\`\`\`html
<script type="application/json" id="rowboat-konzept">
{ "art": "konzept", "bezuege": ["[[Marke/Marke]]"] }
</script>
\`\`\`

- \`art\` is \`"konzept"\` (general) or \`"videokonzept"\`.
- \`bezuege\` lists EVERY note the concept uses, as strings with double square brackets, written like wiki links: path relative to \`knowledge/\`, without \`.md\` (\`"[[Marke/Marke]]"\`). That is what puts the concept into the graph and keeps references alive on rename. An HTML target keeps its extension. No reference → \`[]\`.
- Maximum 20,000 characters. Valid JSON only.
- It sits inside a \`<script>\`, so write \`</script\` as \`<\\/script\` inside text; you may also write \`<\`, \`>\`, \`&\` as \`\\u003c\`, \`\\u003e\`, \`\\u0026\`. The page's own script reads the block with \`JSON.parse(document.getElementById('rowboat-konzept').textContent)\`.

## Links (click handlers only)

The page cannot navigate. It asks the viewer, which shows a confirmation the user must click. The page gets no answer.

- **Note:** \`parent.postMessage({ type: 'rowboat:notiz-oeffnen', pfad: 'knowledge/Marke/Marke.md' }, '*')\` — path under \`knowledge/\`, with extension. Add a button for every note in \`bezuege\`; turn \`[[Marke/Marke]]\` into \`knowledge/Marke/Marke.md\` (keep \`.html\`/\`.htm\`/\`.xhtml\` when the entry already has it).
- **Web address (http/https only):** \`parent.postMessage({ type: 'rowboat:link-oeffnen', url: 'https://…' }, '*')\` from a real \`<button>\` whose click handler sends it. Show the address as visible text so the user knows where it goes. Use web addresses only when the user gave them or they are well known.

Build these elements with a \`click\` listener, never with \`href\`.

## Look

- Take colours and typeface from the company's brand knowledge in the knowledge base (search for a brand / Marke note first). If there is none, use a calm default.
- Define colours as CSS variables at the top of \`<style>\` so they can be changed in one place.
- Light and dark via \`prefers-color-scheme\`. Readable from 320 px up to wide screens. System fonts only.

## General concepts (not video)

Write the skeleton yourself, in the order above: \`<title>\`, data block with \`"art": "konzept"\` and \`bezuege\`, \`<style>\`, content, a small \`<script>\` for interaction (tabs, collapsing, notes buttons). Keep the content real and scannable; no filler. No fixed template.

## Video concepts

A video concept has \`"art": "videokonzept"\` and a \`video\` object. **Use the template below and change ONLY the data block** and the title text. The title appears twice, in \`<title>\` and in the page heading \`<h1>\`; change both and keep them identical. Its script draws the whole page from the data block — stages as collapsible sections, scenes as cards, summary, warnings, references.

Limits (the app checks them):
- \`thema\` 3–300 characters; \`zielgruppe\` (at most 300 characters); \`minuten\` 3, 4 or 5 (a whole number); \`hook\`; \`kernaussage\` and \`abschluss\` (together at most 4,000 characters); \`auftrag\` is \`null\` or exactly 8 lowercase hex characters (\`0-9a-f\`, the order number the Werkbank gave back) — write \`null\` yourself and never invent a number.
- \`stufen\`: at most 8, each \`{ "name", "szenen": [...] }\`. Scenes **8 to 15 in total** across all stages.
- Scene: \`kurz\` (at most 300 characters), \`bildart\` one of \`slide\`, \`avatar_slide\`, \`avatar_gross\`, \`clip\`, optional \`notiz\` (free text shown under the scene — NOT a reference; a \`[[…]]\` in it stays plain text, so put notes that should be clickable into \`bezuege\`).
- A scene stands for 35–110 spoken words (about 15–45 seconds) that the video pipeline writes LATER — that length is only the planning basis, the words are not part of the concept. \`kurz\` stays a one-to-two sentence summary of at most 300 characters saying what the scene shows and says; never put the script into it. Plan roughly two scenes per minute: 3 min ≈ 8 scenes, 4 min ≈ 8–10, 5 min ≈ 10–12, never outside 8–15. The page shows the possible range against \`minuten\` and warns when the target is outside it.
- If the user wants more (over 15 scenes, over 8 stages, or longer than 5 minutes), stay inside the limits — merge scenes or stages — and name in your one sentence what you cut.

How to write it:
- **Hook:** the result or the surprise first — one or two sentences, no "Hallo und willkommen".
- **Stufen:** 3–5 stages that each move the viewer one step forward.
- **Ehrliche Grenzen:** say what the approach does NOT do or cannot promise.
- **Abschluss:** one clear next step the viewer can take.

### Template

Replace the title text and the JSON between the data-block tags; adapt \`bezuege\`.

` + '```html\n' + VIDEOKONZEPT_VORLAGE + '```' + `

## Changing a concept

- Use \`file-editText\` for every change — a targeted edit, never a full rewrite for a small change. If you did not just write the file yourself, re-read it with \`file-readText\` first (the user may have edited it).
- For a video concept, edit the JSON in the data block ONLY. The template's script redraws the page.
- Never remove or change the element \`id="rowboat-video-rueckweg"\` or a \`bezuege\` entry ending in \` – Video]]\`; they are written by the Werkbank.
- After an edit, re-read the file with \`file-readText\` and look at the data block yourself: still valid JSON, the limits above still hold. No script, no command.

## Handing over to the Werkbank (Übergabe an die Werkbank)

A finished video concept can be handed over to the Video-Werkbank, which builds its first outline straight from the concept. The order is created right away; the Werkbank builds a first video on its own. Do this **only when the user explicitly asks**. Every request to turn a concept into a video or an explainer video (Erklärvideo), or to give it to the Werkbank, counts as such an explicit request — for example "Lass eines der Konzepte als Erklärvideo erzeugen", "Mach aus dem Konzept X ein Video", "Gib das Konzept an die Werkbank". Without such a request, never offer it as a side effect of writing or changing a concept, and never hand a concept over on your own initiative.

The only way is the call through \`executeMcpTool\` to \`rowboat-auftraege\` / \`video_auftrag_aus_konzept\` (step 4). Never search the settings, the \`config/\` folder, \`mcp.json\` or anywhere else in the file system for "Werkbank" or for the tool — no \`file-grep\`, \`file-list\`, \`file-glob\` or \`executeCommand\` for that. Those folders need the user's approval by hand and stop the run.

**Which concept:** If the user names the concept unambiguously, use \`knowledge/Konzepte/<Name>.html\`. If it is unclear (for example "eines der Konzepte"), ask ONE question for the name; for that you may list \`knowledge/Konzepte/\` with \`file-list\` and offer the names. Never pick one yourself.

1. When you read the concept with \`file-readText\`, look whether it is a valid video concept (see the limits above) and saved at \`knowledge/Konzepte/<Name>.html\` — by looking, without any command. Do not check it further beforehand: the tool \`video_auftrag_aus_konzept\` reads and checks the file itself and, if something is wrong, answers with a \`fehler\` sentence that you show the user. So call the tool instead of checking with commands.
2. If \`video.auftrag\` is already set, the concept already has an order. Say so in one sentence BEFORE handing it over again, with the number, and note that a further handover would lead to a NEW order. Go on only if the user still wants that.
3. **Say it, then call.** Before the call, tell the user in ONE sentence, in their language, that the concept goes straight to the Werkbank without a further confirmation step and at once starts a paid video (German: "Das Konzept geht ohne weiteren Bestätigungsschritt direkt an die Werkbank und löst sofort ein kostenpflichtiges Video aus."). Then make the call right away; do not wait for a yes.
4. **How to reach the tool:** it is NOT one of your attached tools, so do not look for it there and do not conclude it is missing because it is not attached. It is a tool of the MCP server \`rowboat-auftraege\`. First load the MCP skill with \`loadSkill\` (id \`mcp-integration\`). Then call the builtin tool \`executeMcpTool\` with exactly this input: \`{ "serverName": "rowboat-auftraege", "toolName": "video_auftrag_aus_konzept", "arguments": { "pfad": "knowledge/Konzepte/<Name>.html" } }\`. If you are unsure the server or tool exists, check with \`listMcpTools\` (input \`{ "serverName": "rowboat-auftraege" }\`). If the server or the tool is not listed there, tell the user so in one sentence and do not claim a handover.
5. The tool is \`rowboat-auftraege:video_auftrag_aus_konzept\` and takes ONE parameter: the concept path in \`pfad\` (for example \`knowledge/Konzepte/KI im Alltag.html\`). The tool reads the file itself, so you only pass the path. Never put \`marke\` into the arguments yourself: the app sets it to the active brand, and whatever you write there is dropped. Its answer is either \`{ "status": "angelegt", "auftrag": "<8 hex>", "marke"?: "<short name>", "hinweis"?: "<sentence>", "link"?: "<URL>" }\` or \`{ "fehler": "<sentence>" }\` (the link may be missing; a \`fehler\` may also carry a \`"link"\`). On \`angelegt\`, name the brand from the result's \`marke\` to the user, and if there is a \`hinweis\`, give that sentence word for word. An older Sales may still answer \`{ "status": "vorbereitet", "link": "<URL>", "vorgang": "<id>" }\`: then, unlike what you announced, no order exists yet; tell the user that the order is created once they confirm the handover at the link, give the link, and do not say that an order exists.
6. On \`angelegt\`, tell the user in their language (German: "Auftrag angelegt. Die Werkbank baut ein erstes Video. Ansehen und verbessern in Marketing.") and give the link if there is one. Do not write anything into \`video.auftrag\` at this point.
7. On \`fehler\`, show the user the sentence, and give the link if there is one. If the tool is not available, say so in one sentence. If the call times out, returns no answer, returns anything that is neither \`{ "status": "angelegt", "auftrag" }\` nor \`{ "fehler" }\` (nor the older \`vorbereitet\` answer with a link), the result is unknown: say the result is unclear, do not claim an order was created, and tell the user to look at the Werkbank in Marketing. You have no URL in that case, so do not promise a link; say it in words: "die Werkbank in Marketing (Marketing → Lange Videos)". In every case never claim a handover happened, never retry on your own, and never try another way to reach the service. Never open Sales or Marketing yourself to act on the handover (no browser tool, no other route).
8. Only if the user later tells you the order number (exactly 8 lowercase hex characters) and asks you to, enter it in the data block with \`file-editText\`: change \`"auftrag": null\` (or the previous number) to \`"auftrag": "<8-character order number>"\` and touch nothing else. Re-read the file with \`file-readText\` first if you did not just write it.

Data protection: what is in the concept goes to the video model and may end up in the video. Never WRITE names, contact data or customer details into a video concept unless the user gave them. If the concept already contains such data, tell the user in one sentence what you found and ask before changing anything; do not edit the concept on your own and do not call the tool until the user has decided.

## Before you finish

- [ ] File is \`knowledge/Konzepte/<Name>.html\`, not under \`knowledge/Kanal/\`, one file under 1 MB.
- [ ] Order: \`<title>\` → data block → \`<style>\` → content → \`<script>\`.
- [ ] Data block: \`art\`, \`bezuege\` with \`[[…]]\` for every note used, valid JSON, \`</script\` escaped, at most 20,000 characters (counted as written, including escapes).
- [ ] Nothing external (no http(s) resource, no font, no image URL); images only as \`data:\`.
- [ ] Links and note references are click handlers with \`postMessage\`, no \`href\`/\`target\`.
- [ ] Video concept: template used, only the data block changed, 8–15 scenes, 3–5 minutes, at most 8 stages.
- [ ] No \`executeCommand\` on concepts: read and check only with \`file-readText\`, change only with \`file-editText\`; no helper scripts.
- [ ] Handover only on explicit request; \`video.auftrag\` is written only when the user gives you the order number.
- [ ] Video request: any request for a video or Erklärvideo from a concept counts as explicit; unclear concept → one question for the name, never pick one yourself; one sentence that it goes straight to the Werkbank and starts a paid video, then call \`executeMcpTool\` right away; never search settings, \`config/\` or \`mcp.json\` for the Werkbank.
- [ ] No names or customer details the user did not give; one sentence to the user, no HTML in the chat, no \`app-navigation\`.
`;

export default skill;
