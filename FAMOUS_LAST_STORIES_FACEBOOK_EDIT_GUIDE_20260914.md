# Famous Last Stories: Facebook production guide, 14 September 2026

Apply alongside Reel Style V2 and the publishing playbook. These instructions govern new production; they do not authorize changes to existing public or scheduled posts.

## Evidence and decision

Audit: `analytics-facebook-editorial-20260914/findings.md` and its interactive report at http://localhost:53201/ . Owner metrics cover all 297 available video objects, including 291 Reels, with 89 complete daily Page dates through 12 September and lifetime metrics captured 14 September UTC. Comments: 1,045 top-level comments returned from 15 of 21 selected posts; six returned none. This is not a representative audience survey. Artist grouping includes four documented manual corrections after title/description review. Deleted videos are absent.

Top examples: Freddie Rio 1,529,659 plays; Brian May/Freddie 721,434; Prince/Stevie 676,976. These three account for 41.3% of available lifetime Reel plays. A Beatles joke added 355,575 plays in approximately 16 hours between saved snapshots. Some major winners gained heavily after 15–20 days, so a slow first day is insufficient evidence to delete or repost.

A familiar artist plus one specific surprise, human moment or musical payoff is the next editorial direction to test. Artist alone, duration alone and average watch alone do not explain distribution. Queen, Beatles and unexpected collaborations supply promising reference cases; use fresh, verified stories with strong source material.

## Story and script

1. Source before scripting. Write a clause-to-footage map with file, URL, exact time range and what the evidence supports. Match named songs, events, people and lineups. Revise unsupported clauses; avoid vivid invented transitions such as a musician simply walking into a meeting.
2. Default to 24–35 seconds for the next trial. Longer videos need multiple necessary developments or an original performance that earns the time. Under-40-second edits lead within four 14–30-day artist groups, but those small, unequal comparisons are observational.
3. Open with the artist and unusual situation in frame one. State a specific promise in one sentence. Deliver original evidence, dialogue or a meaningful musical moment within seven seconds when the material permits.
4. Narrate only context that the source cannot convey. For a 25–35-second test edit, try 45–65 narrator words and 6–10 purposeful seconds of original audio. These are test ranges, not proven optimal values; intelligibility and a complete thought take priority.
5. End with the artist's punchline, musical resolution or audience response. Remove the redundant emotional summary. Keep the ending on real footage.

## Edit and audio

- Preserve all existing V2 requirements: at least 90% source-tracked moving footage; opening shot no longer than 1.5 seconds; median shot no longer than 2.2 seconds; ordinary shot no longer than 2.8 seconds. Preserve phrases and coherent action across motivated cuts.
- Give the key quote or performance a listening window without competing narration. Review on ordinary speakers at normal speed. Seven explicit narration complaints on four sampled posts support addressing this, but they are a small minority signal.
- Structural references: `remotion-beatles-next-20260911` has 10.47 seconds of original interview sound in 24 seconds, first quote at 3.3 seconds. `remotion-oasis-liam-breakup-reedit-20260907` has 10 seconds of original interview/performance in 24.7 seconds, first interview at 5.53 seconds. These are examples, not causal proof.
- Show the exact performance for a named song. A generic celebrity montage does not support a specific claim. Inspect final exported media; older source timelines may differ from the published file.
- Keep one clean caption layer. The reviewed Prince no-bass delivery has overlapping lines around 8.2 seconds; inspect both added captions and embedded source subtitles on the final export. This visible defect does not establish why that post received only two plays.
- Only voice-synced captions and the faint watermark by default. Protect faces and evidence. No cards, kinetic typography, generic closing screen or decorative hook text.
- Select a clear natural cover frame. This audit does not establish a causal thumbnail or posting-time winner.

## Before release

Check the first three seconds silently; play the whole edit with sound; inspect the contact sheet and first/middle/final frames; match the final timeline to the evidence map; verify captions through the final word, sound, cover and exact delivery file. Existing V2 validation and platform approval requirements still apply.

## Next six-post trial

- Two Beatles human or funny moments.
- Two Queen performance or first-person recollection stories.
- One surprising collaboration.
- One wildcard with unusually strong original footage.

These are proposed slots, not approved scripts or uploads. Check topic novelty and sources before committing. Keep the short format and original-audio windows reasonably consistent and log every material change. A six-post observational trial cannot isolate causal effects.

## Measurement at 24 hours, 72 hours, seven days and 28 days

Record the exact capture age and timestamp, initial plays, replays, total plays, average watch seconds, duration, shares and estimated attributed follows. Compare similar-age posts and story types; separate barely distributed posts from posts with substantial exposure.

- Total plays include replays; initial plays exclude replays. Both start at one millisecond in the API definition.
- Shares per 1,000 initial plays = shares / initial plays × 1,000.
- Estimated follows per 1,000 initial plays = attributed follows / initial plays × 1,000.
- Average viewed percentage = reported average watch seconds / duration × 100. Includes replay time; never call it a completion rate.
- Reel follower attribution counts people following within 24 hours of viewing. Estimates may overlap across Reels. Never sum them as unique Page follower growth or incremental acquisition.
- Retention graph keys are not verified seconds. Do not reuse the older `retention_at(graph, second)` assumption or label bin 3/5/10 as three/five/ten-second retention without a validated mapping.
- Plays divided by post reach is not a validated swipe/CTR measure. Reach can include people who did not play.
- Page media views include all Page content and differ from Reel plays. Do not sum daily unique audiences as period-unique viewers. Label summed daily follows explicitly.
- Use complete reporting days anchored to the collection timestamp and Pacific boundaries. Preserve capture dates and compare actual saved lifetime snapshots when per-Reel daily history is unavailable.

Reference only: 53 Reels aged 3–30 days with at least 5,000 initial plays had medians of 57.6% average viewed, 1.74 shares and 2.06 estimated follows per 1,000 initial plays. They are selected on distribution and are not universal pass/fail thresholds. Track several comparable posts before scaling a format.

No evidence here establishes a best posting hour, a US proxy benefit, a shadowban, or recommendation eligibility. The owner connection lacks some per-Reel demographic, earnings, save and historical fields. Low-exposure posts alone cannot diagnose an editing problem. Do not create scheduled analytics jobs without a user request.
