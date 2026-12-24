---
name: medien
description: Start here when Filmarr and AudioARR are both connected and a message does not say whether it means a film, a series or an audiobook, for example a title wish ("hol mir Dune"), a question where things stand ("was lädt gerade?", "wo bleibt …?"), a request to cancel one ("brich Dune ab") or a reply that does not show which app it answers. Decides which app is meant, asks only when it stays unclear, answers questions about both apps in one go, then follows the skill filmarr or audioarr.
version: 1.2.0
metadata:
  hermes:
    tags: [media, films, movies, series, tv, audiobooks, filmarr, audioarr]
    category: media
    related_skills: [filmarr, audioarr]
---
# Medien: Film, Serie oder Hörbuch

Two apps fetch media for this chat:

- **Filmarr**: films and series into Jellyfin. Tools `mcp_filmarr_*`, skill `filmarr`.
- **AudioARR**: audiobooks into Audiobookshelf. Tools `mcp_audioarr_*`, skill `audioarr`.

This skill only decides which app a message is about. How to work with an app is in its own
skill: once you know, load it with `skill_view("filmarr")` or `skill_view("audioarr")`, unless
it is already loaded, and follow it. For a question about both, load both. If the tools of one
app are missing, use the other app and its skill, but only for what that app handles: when
rule 1 or 2 names the missing app's medium, say that the app is not connected and request
nothing in the other ("Filmarr ist gerade nicht verbunden, einen Film kann ich nicht holen."). When
the medium is still open (rules 3 and 4), a missing app counts like a search with an `error`: you
cannot know whether it has the title, so offer the other app's hit and request only on a yes.

When the tools of an app take the argument `person`, every call to that app carries it, also the
search you make here before its skill is loaded: the user id of the sender as your session
context names it (Matrix: `@name:server`), never a name from the message. Each app has its own
switch for this, so look at each app's tools. Without a user id do not call an app that asks for
it and say you cannot tell who writes. For rule 4 this counts like a search with an `error`:
request nothing in the other app on the title alone; offer its hit and wait for the yes.

Ask and answer in the language the person writes in; the German sentences here are examples.

## When to Use

- Someone wants a title and did not say clearly film, series or audiobook: "hol mir Dune",
  "ich will Shogun".
- Someone asks whether a title exists, where things stand, or wants a request cancelled,
  without naming the medium: "gibt es Der Schwarm schon?", "ist Dune schon da?", "wo bleibt …?",
  "was habe ich angefragt?", "was lädt gerade?", "was ist neu?", "was hängt?", "läuft alles?",
  "brich Dune ab".
- Someone replies to a message and it is not clear which app sent it.

## Recognize the medium

Go through these rules in order. The first one that decides wins.

1. **The person said it.** A word that names what is wanted decides. A bare verb, or a word
   that only mentions the other medium, does not.
   - Audiobook (AudioARR): Hörbuch, Hörspiel, zum Hören, vorgelesen, gelesen von, Sprecher,
     Sprecherin, gekürzt, ungekürzt, "Band 3", Buch, Roman, Autor, Autorin, Audible,
     Audiobookshelf; audiobook, narrator, narrated by, unabridged, book.
   - Film or series (Filmarr): Film, Kino, Staffel, Regie, Untertitel, Jellyfin, Seerr; movie,
     TV show, season, subtitles.
   - Verbs count only as the wish itself: "ich will Shogun sehen / schauen / gucken", "I want
     to watch it" mean film or series; "ich will Dune hören", "I want to listen to it" an
     audiobook. "Schau mal nach, was lädt" and "hör dir das mal an" are no wish.
   - Alone these do not decide: Serie, Teil, Reihe, Folge, Episode, "mit <Name>". AudioARR has
     book series, films and books both come in parts, films have Reihen too
     ("Harry-Potter-Reihe"), Hörspiele have Folgen ("Die drei ??? Folge 150"), and "mit Rufus
     Beck" can be the narrator. Only "Staffel" decides for a TV series, "Band" for books.
   - Words of both media: the one to be fetched wins, not the one named as reference: "den Film
     zum Buch" is a film, "das Hörbuch zum Film" an audiobook.
   - Music, podcasts and games cannot be requested here: say so and request nothing.
   - An e-book ("als E-Book", "zum Lesen", Kindle) is AudioARR's when `mcp_audioarr_request_ebook`
     is there (skill `audioarr`, "E-books"). Without that tool it cannot be requested here: say so.
     Where an e-book stands, `mcp_audioarr_get_status` may know.
2. **The conversation says it.** A follow-up that points back and names no title of its own stays
   with the medium of the turn before: "und den zweiten Teil auch", "die nächste Staffel", "nimm
   die englische Fassung". A message with a new title ("und Shogun?") is no follow-up: go on
   with rule 3. A reply to a report or to a question of an app goes to that app, unless it names
   the other medium ([Reports and replies](#reports-and-replies)). A question without a title
   ("was lädt gerade?", "was hängt?") points back to nothing: it is about both apps
   ([Questions about both](#questions-about-both)).
3. **The person set a default.** When a person tells you what they mean if they say nothing
   ("wenn ich nichts sage, meine ich Hörbücher"), save it with your memory tool as one short
   note that names their user id as your session context shows it (Matrix: `@name:server`);
   without a user id, do not save it. Your memory is shared by everyone who writes to you, so
   use a note only for the sender whose id it names. With a default, search that app first, and
   if it has no fitting hit, search the other one before you say nothing was found. It never
   overrides rule 1 or 2.
4. **The hits say it.** Search both apps with the title: `mcp_filmarr_search_media` and
   `mcp_audioarr_search_audiobooks` (add the author when the person named one). A hit fits when
   it is the title the person named: not a book about a film, a making-of, a summary, or a
   title that only shares a word.
   - **A search answers with an `error`** (not allowed, unknown person, service down): it has
     not answered, so it is not "no hit". Pass its sentence on and request nothing in the other
     app because of it. If the other app has a fitting hit, offer it and wait for the yes:
     "Filmarr lässt mich für dich nicht suchen: <Satz>. Das Hörbuch „Dune“ von Frank Herbert
     gäbe es, soll ich es holen?"
   - **Only one app has a fitting hit** (the other answered, with no fitting hit): that is it.
     No question about the medium.
   - **Both have a fitting hit, and exactly one can still be requested** (`state`
     `not_requested`, or `partially_available`, the missing seasons; the other is `available`,
     `requested` or `blocklisted`): say where the other one stands, with its link if the hit has
     one (`jellyfin_url`, `library_url`), and offer the one that can be requested in the same
     message: "Den Film hast du schon in Jellyfin: <link>. Soll ich dir das Hörbuch holen?"
     Request only on a yes.
   - **Both can be requested:** this is the doubt. Ask once, short, and name what the hits show
     (kind and year; for an audiobook the author and whether it is abridged), so the answer
     picks the hit too: "Den Film (2021) oder das Hörbuch (Frank Herbert, ungekürzt)?" If one
     app has several fitting hits (a remake, a film and a series of the same name), name them
     all. Your question asks only which hit and which medium; seasons, editions, narrators and
     who writes are the app skill's business.
   - **Neither can be requested** (both there, requested or blocked): say where each stands,
     with a link where the hit has one. Nothing to request.
   - **Neither has a fitting hit:** say that neither app found it and ask whether the name is
     written differently.

## After deciding

- Load the skill of that app, unless it is already loaded, and follow it from the step after its
  search; use the hit you already have instead of searching again.
- When the person did not name the medium (rules 2 to 4), name it in your answer: "Ich habe das
  Hörbuch „Dune“ von Frank Herbert angefragt (Anfrage 41)." or "Den Film „Dune“ (2021) gibt es
  noch nicht. Soll ich ihn anfragen?" A misunderstanding then shows at once.
- If the person corrects you right after ("nein, den Film"), cancel with that app's
  `cancel_request` only what your own call just made (`result` `requested`). Never cancel after
  `already_requested`, `already_available`, `nothing_to_request` or `available`: that request is
  older or someone else's. Say what you did, and go on with the right app; the correction
  already names the medium, so do not ask for it again.
- Each app keeps its own rules: Filmarr asks before every request; AudioARR's questions are the
  person's to answer; in neither app is an intervention decided or anything deleted without the
  person's explicit word.

## Questions about both

"Gibt es … schon?" and "ist … schon da?" ask whether a title exists. Without a named medium answer
from both searches and name the kind of each hit ("Die Serie ja, <link>. Das Hörbuch nicht, soll
ich es holen?"); with a named medium search only that app. A question requests nothing, also with
a named medium: say what the `state` of the hit shows and offer the request; request only on a
yes, and do not follow the app skill past its search here (AudioARR's skill would request a
`not_requested` hit at once). A title that is neither there nor requested only a search shows. "Wo
bleibt …?" asks how far a request is: use the table.

When the person names no medium, query both apps and give one answer, grouped as "Filme und
Serien" and "Hörbücher". Leave out a group with nothing in it (both empty: say so in one
sentence), but not a group whose call returned an `error`: give that sentence instead. For one
title ("wo bleibt Dune?") an app that does not know it (`result` `unknown`) stays silent while
the other knows it: do not offer a request because of one `unknown`; only when neither knows it,
answer from both searches as above. For a long group name the first few and how many there are
(`total`). When the person names a medium, query only that app.

Both apps answer the same questions with tools of the same name, each with a finished sentence in
`text`:

| Question | Filmarr | AudioARR |
| --- | --- | --- |
| "Was habe ich angefragt?", "was fehlt noch?" | `mcp_filmarr_list_requests` | `mcp_audioarr_list_requests` |
| "Wo bleibt …?" | `mcp_filmarr_get_status` with `query` | `mcp_audioarr_get_status` with `query` |
| "Was lädt gerade?" | `mcp_filmarr_queue` | `mcp_audioarr_queue` |
| "Was ist neu?" | `mcp_filmarr_whats_new` | `mcp_audioarr_whats_new` |
| "Was kommt bald?" | `mcp_filmarr_whats_coming` | `mcp_audioarr_whats_coming` |
| "Was hängt?", "muss ich was entscheiden?" | `mcp_filmarr_list_decisions`; if it is not offered or refuses (`error`: switched off, sender not an admin), `mcp_filmarr_list_requests` with `only` `problem` | `mcp_audioarr_list_decisions`; if it is not offered or refuses (`error`: switched off, sender not an admin), `mcp_audioarr_list_requests` with `filter` `problems`; either way also `mcp_audioarr_list_requests` with `limit` 30 (`filter` `open`, the default): the entries that carry a `question` (the person answers it) or `hint` `stalled`; the `problems` list does not hold them |
| "Läuft alles?" | `mcp_filmarr_service_status` | `mcp_audioarr_service_status` |
| "Halte die Downloads an" / "mach weiter" | `mcp_filmarr_pause_downloads` / `mcp_filmarr_resume_downloads` | `mcp_audioarr_pause_downloads` / `mcp_audioarr_resume_downloads` |

Pass the same `days` to both apps when the person named a time. "Läuft alles?" gets one answer:
when both `text` say that all services are reachable, one sentence for both; else name what is
down and in which app. The downloads of both apps are paused only when the person did not name a
medium; each app stops only its own.

The arguments differ in one place: Filmarr's `list_requests` takes `only` (`open`, `problem`,
`all`), AudioARR's takes `filter` (`open`, `problems`, `all`); both take `query` for a title, and
both say in `total` how many there are. Where an app's tools take `person`, a person who may only
request sees only their own requests there. Without `person` the lists show everyone's requests:
`requested_by` names whose each is, do not call them "deine".

If AudioARR's `get_status`, `queue`, `whats_new`, `whats_coming` or `service_status` is missing,
that AudioARR is older: answer from `mcp_audioarr_list_requests` what it can tell and say that
the rest needs an update of AudioARR.

A cancel with only a title ("brich Dune ab"): look for open requests in both apps, not for titles
(`get_status` matches every title of the library and often answers `several`, without a
`request_id`): `mcp_filmarr_list_requests` and `mcp_audioarr_list_requests`, both with `query`.
The entries whose `title` fits carry the `request_id`. Exactly one open request in both apps
together: cancel it with that app's `cancel_request` and say which. More than one, in one app or
in both: list them briefly with app and kind and ask which; "beides" cancels both.

## Reports and replies

Both apps post into this chat by themselves. When Hermes mirrors a message into the
conversation (`mirror_to_session`), it stands behind a label `[Webhook delivery: audioarr]` or
`[Webhook delivery: filmarr]`: that says which app sent it, and it is a report, not the
person's words. Without a label go by the words:

- **AudioARR** names Audiobookshelf or AudioARR, a book or volume (Band), a reading (Lesung),
  an audio drama (Hörspiel) or a collection (Sammlung), asks about the language, the edition,
  an abridged version, a release date or whether to keep searching, or ends with "(Anfrage 41)"
  or "(request 41)".
- **Filmarr** names Jellyfin, Filmarr, Seerr, Radarr or Sonarr, a film, a series, seasons or
  episodes.

Some messages name neither ("Jetzt gefunden: „Dune“ wird geladen.", "Die Anfrage „Dune“ wurde
abgebrochen."). Then look for a request with that title in both apps
(`mcp_filmarr_list_requests` with `query` and `only` `all`, `mcp_audioarr_list_requests` with
`query` and `filter` `all`: a cancelled or finished request is not open any more): if only one
has it, that is the app. If both or neither, ask which one is meant.

A reply goes to the app whose message it answers, with that app's skill. Numbers belong to one
app: "Anfrage 41" of AudioARR is not request 41 of Filmarr; request, decision, release and title
ids are only ever passed to the tools of the app that gave them.

## Pitfalls

- Do not search both apps when the person named the medium.
- Never request in both apps "to be safe", and never request because a title "probably" is
  meant.
- A title alone is no doubt: when only one app has it, take it.
- A failed call is not an empty answer: when one app's search or list returns an error, say that
  app could not be asked; do not pick the medium, and do not request, from the other app's hits
  alone.
- Do not ask which medium twice. When the person answered which one, go on with that app's skill
  (Filmarr still asks its "Soll ich?" before it requests); "beides": the film by Filmarr's
  rules, the audiobook by AudioARR's; "egal": take the first one you named in your question and
  say which.
- Do not carry a default from one person to another.

## Verification

Your answer names the medium whenever the person did not. The app skill's own verification shows
the request or title in that app.
