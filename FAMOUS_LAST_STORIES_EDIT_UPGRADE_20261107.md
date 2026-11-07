# FLS edit upgrade — 7 November 2026 (owner: "yes do all these please improve")

Applies to every NEW project from now on. It adds to the 3 November V4 rules;
where the two differ on hook timing, titles or effects, this document wins.
Truth, sourcing, captions style, novelty and all release gates are unchanged.

## 1. Story choice — what is working

Recent winners (lifetime Facebook plays, 7 Nov report): "Prince Offered
Questions. Then He Played." 219k; "George Harrison Wanted This Trick to Look
Fake" 228k; "Prince Had a Late-Night Test for His Real Fans" 136k; "Prince
Couldn't Believe Larry Graham's Hendrix Story" 133k.

- Default format: **question → answer**. Someone asks, challenges or tests the
  artist on camera; the artist's real answer, look, laugh or performance is the
  payoff. Prefer stories where the payoff is visible or audible, not narrated.
- Prefer moments that can become a recurring series (Prince interview moments,
  Beatles on-set jokes, Freddie studio secrets) and name the series in the
  post description, never as on-screen text.
- Prince is the strongest performer; the rotation now gives him half the slots.

## 2. The first two seconds

- Frame 1 = the most striking real frame of the story (the look, the laugh, the
  reaction), not a setup or establishing shot. Tell the setup after it.
- The artist's own voice or the recognizable song must be audible by **2
  seconds** where the source allows (hard limit stays 5 s).
- The opening spoken line is the hook in ≤ 7 words, kept together with
  `captionGroup`. It must promise one specific payoff that the reel delivers.

## 3. Edit craft (new kit features)

- **Punch-in zoom** (new, kit V4): on the reaction / punchline / reveal shot set
  `"punchIn": 1.04–1.08` and `"punchInReason"` on that shot in the edit plan.
  It is a slow eased push across the shot, captions are not scaled. Use it on at
  most 2–3 shots per reel; never on a shot whose subject is near the frame edge
  (the compiler rejects zooms that would cut a protected region or over-enlarge).
- **Colour grade** (new): set `"grade": "fls-warm"` at the top level of every new
  edit plan. One consistent subtle warm look for the channel; footage only.
- **Cut on the beat**: when the artist's music bed has a clear pulse, place
  ordinary cuts on strong beats. Find them from the actual mix with an onset /
  peak analysis of the audio (numpy on the decoded waveform is available) and
  move cut frames by at most ±3 frames; never move a native-speech or
  native-performance boundary to hit a beat.
- **Loop ending**: end on a frame and sound that flow naturally back into the
  opening hook where the story allows, so replays feel seamless. Never cut a
  real payoff short to loop.
- Not in scope yet: added sound-effect hits (no licensed library on the VPS)
  and AI upscaling (too slow on this 2-CPU server). Do not add them.

## 4. Packaging

- **Title (Facebook)**: curiosity, not summary. Tease the payoff without giving
  it away and without exaggerating ("Prince's two-word answer to the 'too racy'
  question" rather than "Prince Was Asked About Being Racy").
- **YouTube title**: may differ from Facebook — lead with searchable names and
  year (e.g. "Prince on Tavis Smiley 2004: 'it's old skin'") and keep #Shorts.
- **Cover**: choose the frame with the clearest close-up face and expression,
  with the hook caption visible. Still a real frame — no added text.
- **Description**: end with one genuine question to invite comments
  ("Which Prince era is your favourite?"). No fake claims, no engagement bait
  about likes/shares.

## 5. What not to change

Truthful sourcing, ≥90% real footage, exact claim mapping, novelty checks,
68px Noto Sans white/gold captions with 65ms opacity, watermark, loudness,
producer QA and every publisher gate stay exactly as before.
