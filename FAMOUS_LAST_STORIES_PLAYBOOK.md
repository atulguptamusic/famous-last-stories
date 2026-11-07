# Famous Last Stories Publishing Playbook

## Platform Cadence

- Facebook may publish or schedule approved Reels in batches.
- YouTube uploads may publish immediately when the user explicitly says to post
  or release now; do not enforce a local per-day or 24-hour waiting period.
- Private, scheduled, and public YouTube uploads all consume YouTube API quota.
- Do not preload a YouTube batch or run hourly YouTube upload retries.
- If YouTube returns `uploadLimitExceeded`, stop retrying and report the platform
  limit to the user.
- Verify the upload receipt, processing state, visibility, cover, and playlists
  before the next YouTube item is allowed to run.
- Every upload requires a deliberately selected natural cover frame. Do not
  accept a random platform-generated frame.

## Reel Style V2: Clean Archival Documentary

This is the mandatory default for every new Famous Last Stories vertical edit.
It is based on the channel's strongest recent clean edits:

- George Harrison / Ringo Starr: YouTube `W9bxHh13WMg`
- Vanessa Carlton / A Thousand Miles: YouTube `UZScW8s0Jhs`
- Michael Jackson / Princess Diana: YouTube `-M1hKGjNIk0`

Reference projects and review sheets:

- `remotion-george-ringo-last-words/`
- `remotion-vanessa-thousand-miles-v5-delivery/`
- `remotion-michael-diana-cancelled-concert/`

Do not use the recent Zara dolphin or Michael Victory Tour graphic-heavy edits
as visual references.

### Editorial shape

- Tell one verified, emotionally specific story in 24-45 seconds.
- Put the hook and the subject on screen in frame one. Never open on black.
- Deliver the premise in the first sentence and an early payoff by seven seconds.
- Use full-bleed, source-tracked real footage that directly illustrates the
  narration. Target at least 90% real moving-footage coverage.
- Prefer a new source shot every 1.0-2.2 seconds. The opening shot should last
  no more than 1.5 seconds, and an ordinary shot should not exceed 2.8 seconds.
- Use reframing, a genuine change of shot, natural sound, or a music beat as the
  pattern interrupt. Do not manufacture pattern interrupts with typography.
- Do not recycle a shot unless the return has a clear story purpose.
- Still photographs or documents may briefly support a beat, but may not become
  the visual backbone of the reel.

### Script-to-footage accuracy

- Source the visuals before locking the edit. Create a beat-by-beat map that
  pairs every narration clause with the exact source file, source URL, timecode,
  and the reason that shot supports the line.
- Footage must follow what the script is saying. A line naming a song should
  show that song's video or performance; a line naming an event or venue should
  show that event or venue; a line about another artist should show that artist;
  and a factual claim should show the strongest available primary visual
  evidence, interview, document, or directly relevant archival moment.
- Do not use a loosely related Prince, Beatles, Michael Jackson, or other
  celebrity montage to cover a specific claim. The presence of the main subject
  alone does not make a shot relevant.
- Search beyond the first available clip. Inspect long-form interviews,
  performances, broadcasts, official archives, documentaries, and reputable
  library collections; review contact sheets and exact time ranges before
  selecting a shot.
- When exact footage does not exist, use the closest truthful evidence and make
  that limitation explicit in the edit notes. If the substitute would mislead,
  revise the script to match the evidence or stop and source a better clip.
- Do not lock narration first and then fill gaps with generic B-roll. A script
  line without a defensible visual match is an unresolved production beat.

### Text policy

- By default, the only on-screen text is voice-synced captions and the faint
  `@famouslaststories` watermark.
- Captions use one or two short lines, usually four to seven words, around
  49-65 px, centered roughly 52-58% down the frame and moved only to protect a
  face or essential evidence.
- Captions may use white text with one active word in the established warm
  orange/red accent.
- Caption motion is limited to a subtle 45-90 ms opacity fade. No bouncing,
  sliding, scaling, rotation, word explosions, elastic motion, or kinetic type.
- No lower thirds, oversized headlines, date/location bars, card slides, quote
  cards, fake UI, timeline graphics, emoji bursts, or decorative phrases such
  as “pain became purpose.”
- No extra hook label or editorial text without the user's explicit approval.
  If evidence text is indispensable to understand a document, keep it static,
  brief, and subordinate to the footage.
- Crop or replace source footage containing unrelated embedded subtitles,
  headlines, or title cards.

### Sound and ending

- Use natural narration, restrained subject-relevant music, and only purposeful
  sound design. Do not cover weak edits with whooshes or constant impacts.
- Let the final story beat land on real footage. Do not add a branded follow
  screen or generic call-to-action card.
- Keep the watermark faint and inside the safe area.

### Mandatory review before release

- Review the first three seconds at normal speed and without sound.
- Inspect the full contact sheet plus first, middle, and final frames.
- Confirm captions match narration through the final spoken word.
- Audit the script-to-footage map against the final timeline. Every spoken beat
  must have a defensible visual match; replace any generic or unrelated shot.
- Confirm the edit contains zero decorative text layers, graphic cards, kinetic
  typography, and end screens.
- Confirm the machine-readable Reel Style V2 contract in
  `FAMOUS_LAST_STORIES_REEL_STYLE_V2.json` passes production validation.
- Do not publish an edit that fails any of these checks.

## Current YouTube Queue

The machine-readable queue is `youtube-publishing-queue.json`.

- Do not modify or remove existing public or scheduled uploads merely to apply
  a newer visual standard.
- Apply Reel Style V2 to every newly produced edit unless the user explicitly
  approves a documented exception.

## Facebook editorial evidence — 14 September 2026

Before the next Facebook production, read
[FAMOUS_LAST_STORIES_FACEBOOK_EDIT_GUIDE_20260914.md](FAMOUS_LAST_STORIES_FACEBOOK_EDIT_GUIDE_20260914.md).
It records the full available owner-data audit, the next six-post editorial trial,
and measurement rules. Use 24–35 seconds as the trial default, give the original
quote or musical payoff an audible window early, and verify the exact song and
event in every footage match. Preserve all Reel Style V2 requirements above.
Compare actual post ages and share/follower rates per initial play; average watch
percentage is not completion, and unverified retention-bin keys are not seconds.


## Artist music preference — 14 September 2026

The user explicitly wants familiar music by the featured artist in every reel so viewers connect immediately. Make a recognizable passage from one of that artist’s well-known recordings audible from the opening and underneath the narrated story. Use an instrumental passage where possible, keep narration clear, lower the music further during original spoken quotes, and give the featured performance its own louder listening window. When the story names or reveals a different song, transition to that exact recording for its footage. Source-track every recording and excerpt. This is the default for future reels; avoid leaving the narration section dry.

## Competitor story research — 17 September 2026

Before selecting the next reel, read
[FAMOUS_LAST_STORIES_COMPETITOR_GUIDE_20260917.md](/home/codexmobile/Documents/Codex/2026-07-10/update-yourself/FAMOUS_LAST_STORIES_COMPETITOR_GUIDE_20260917.md).
It records RockLegendsTales (610 public uploads, 550 verified Shorts), Jeff
Guitar Legends (497 verified Shorts), and Reliable Rocker (584 public uploads,
438 verified Shorts). The studies add compact quote-and-music stories, a small
related-topic series, and longer source-verified song histories as test ideas;
their public results do not establish a universal length or upload-frequency rule.
Use the studies' specific-incident and attributable-story patterns as
test ideas, verify original sources and novelty, and preserve our moving-footage
style and artist-music preference. Video playback was unavailable; do not
treat it as a verified soundtrack, pacing or retention audit. Keep the current
Facebook trial and Reel Style V2 requirements in force. Public lifetime views,
unequal post ages and competitor audience differences do not establish what
will cause more views on our page.


## Beyond The Beat study — 29 September 2026

Before selecting the next musical-surprise or artist-reaction reel, read
[FAMOUS_LAST_STORIES_BEYOND_THE_BEAT_STUDY_20260929.md](FAMOUS_LAST_STORIES_BEYOND_THE_BEAT_STUDY_20260929.md).
It covers 187 public Shorts with fresh lifetime counts and exact durations.
Prioritize a source-verifiable audible surprise, original reaction, or playing
detail; retain the existing footage, music, caption and evidence rules. The
study did not verify full competitor playback or retention. Its fresh leads
are Brian Johnson/ACDC, Steve Harris, Trent Reznor/Cash and Gwen Stefani.
Use them as sourcing candidates, not preverified scripts or guarantees.

## Zach Pyle study — 29 September 2026

Before selecting the next guitar demonstration or studio-process reel, read
[FAMOUS_LAST_STORIES_ZACH_PYLE_STUDY_20260929.md](FAMOUS_LAST_STORIES_ZACH_PYLE_STUDY_20260929.md).
It covers 146 public Shorts with exact counts and durations, plus four thumbnail
stills. Favor a source-verifiable musical demonstration, a specific studio
decision, or an observable performance reaction. The study proposes one longer
demonstration experiment when the original source sustains it; it does not
replace the current Facebook trial default or our footage, music and caption
rules. Full playback and competitor retention were unavailable. Fresh leads
include John Mayer at Albert King’s induction, Queen’s drum-fill session,
Jimmy Page/Kashmir and Knopfler/Money for Nothing. Verify original sources
and novelty before scripting.

## Owner-data editorial test — 1 October 2026

Before selecting a new reel, apply
[FAMOUS_LAST_STORIES_EDITORIAL_TEST_20261001.md](FAMOUS_LAST_STORIES_EDITORIAL_TEST_20261001.md).
The user approved its ten-reel editorial experiment after the complete
Facebook/YouTube audit. Keep the caption treatment and cadence steady, prioritize
early original evidence and a concise musical or human payoff, and evaluate
the two platforms separately at comparable post ages. This does not authorize
publishing, scheduling or changing existing uploads.
