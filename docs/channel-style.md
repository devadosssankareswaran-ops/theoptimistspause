# Channel style spec — The Optimist's Pause (audited 2026-12-23)

Source: the channel's 12 published Shorts, incl. the Kabir story
"He Ran 10K, Ate One Big Lunch and Woke Up Heavier"
(https://www.youtube.com/watch?v=Z_7FEFl-GY8) and the multi-scene
"His Father Always Listened" (https://www.youtube.com/watch?v=UaajDEURFzE).

## What the existing theme actually is

- **3D-look stills, not true 3D animation.** Kabir is one glossy
  Pixar/DreamWorks-style rendered image held for the whole video:
  subsurface-style skin, large expressive eyes, sculpted hair, soft
  shadows, shallow depth of field, warm window light.
- Indian domestic settings/props (tiffin, sari, kurta, auto-rickshaw,
  biryani), teal + orange + warm cream palette, high saturation.
- Recurring protagonist look: young Indian man, tousled black hair,
  light stubble, glasses, teal hoodie (Arjun mascot in several videos).
- Bold headline text baked in (dark teal band, yellow condensed
  all-caps, black outline, curiosity gap) on Shorts/thumbnails.
- Father video adds the mechanics to copy: multiple scene stills,
  burned-in white bold captions with black outline in the lower third,
  small circular avatar watermark bottom-right, hard cuts on beats.
- Narration: English, ~135 wpm, hook in first seconds, story →
  moral → soft "Follow The Optimist's Pause" CTA; background music
  throughout. AI altered-content disclosure label is used.
- Likely previous technology (inference): AI image generation per
  scene + TTS/recorded narration + simple editor/script assembly.
  No evidence of Blender/rigging/lip-sync.

## Pipeline v2 (matching theme, long-form)

1. Muse sets context and writes compact story JSON (scene beats +
   narration + one image prompt per scene). Muse generates the
   scene frame images in this 3D-look style, reusing the same
   character description/reference for consistency.
2. Python pipeline does everything else: Kokoro offline narration, voice af_heart (Voice 1 Heart, chosen by Sankareswaran 2026-12-23 as permanent channel voice, matching Kabir lady-voice style)
   (voice constant across episodes), smooth animated motion per still (motion.py: subpixel
   camera, parallax, light sweep, particles, crossfades; never static,
   never shaky zoompan),
   burned-in captions + SRT, soft music bed ducked under voice,
   headline/thumbnail in channel style, MP4 + YouTube metadata.
3. Long-form: 1280×720, ~10–12 min, one scene image per narration
   beat (reuse/crop variants to keep image count sane, ~20–28).
   Shorts: 1080×1920 cut from the same assets with headline band.
4. No Blender, no Ollama, no Windows PC in the current phase;
   no paid tools. AI disclosure on upload.

## Pipeline v4: puppet character animation (2026-12-23)

Sankareswaran requires characters to ACTUALLY move — walk, gesture,
expressions — not static images changing. Muse video generation hit
its weekly limit, so `optimist_pause/puppet.py` animates the approved
3D-look frames as 2.5D puppets, entirely in the Python pipeline:

- Characters segmented from scene frames (rembg `u2net_human_seg`,
  free/CPU); background behind them inpainted (OpenCV Telea).
- Each character split into head/torso/arms/legs parts with manual
  joint coordinates per frame type (feathered polygon masks).
- Walk cycle: legs swing + lift in anti-phase, arms swing opposite,
  body bob/sway/lean, characters approach camera while the inpainted
  background scrolls (parallax). Gesture: eased arm raise to point /
  wave. Head: nod/tilt. Seated scenes use overlay mode (animated
  head/arm parts over the original frame: Amma serving, heads nodding).
- All motion is analytic sine/eased functions of time: smooth,
  shake-free, unit-tested (anti-phase, per-frame step limits).
- Sample: `outputs/ep01-v3-animated-sample.mp4`
  (`python -m optimist_pause.puppet`), beats 1+4+6, Heart voice,
  third-person narration, captions, music, branding.

Honest limits: puppet animation of a still, not true 3D. No lip-sync;
expressions are head nod/tilt, not facial morphs; front-facing walk
reads as stepping toward camera; large arm rotations can show sleeve
edges. Full-episode use needs a rig (joint coordinates) per distinct
frame (~24 frames, ~10-15 min each to tune) plus render time
(~2-4x the v2 still-motion render). Walking/standing frames rig best;
seated/occluded frames use overlay head/arm animation.

## Pipeline v5: pose-sequence animation (2026-12-23)

v4 puppet limb cutouts were REJECTED by Sankareswaran (detached-looking
arm, unnatural legs, characters too small) — do not reuse for limbs.
v5: generate full pose-sequence frames (same characters/style/setting,
characters large, progressive walk/gesture/expression poses, references
in every generation, EVERY frame visually QC'd for limbs/faces),
interpolate with bidirectional optical-flow warping
(`optimist_pause/pose_anim.py`, sharpened blend to minimise ghosting),
subtle push-in + particles. QC gate before sending ANY video: contact
sheet 1fps + full-size gesture/expression frames inspected visually.
Sample: outputs/ep01-v4-animated-sample.mp4 (43.6s, 8 poses).
Limits: morph transitions can briefly ghost on large pose changes;
no lip-sync; each new scene/action needs its own pose set (~4-8 frames).
